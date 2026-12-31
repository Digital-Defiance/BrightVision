"""
Headless I/O that emits structured events for web/API consumers.
"""

from __future__ import annotations

import json
import os
import re
import threading
import uuid
from collections import deque
from contextlib import contextmanager
from typing import Any, Callable, Iterator, TextIO

_DEBUG_EVENT_RING_MAX = 800

from rich.console import Console

from cecli.io import InputOutput

_UNDO_HINT = "You can use /undo to undo and discard each cecli commit."


def _headless_llm_test_mode() -> bool:
    return os.environ.get("BV_TEST_SUITE_ACTIVE") == "1" or os.environ.get("E2E_LLM") == "1"


_APPLIED_EDITS_RE = re.compile(r"Applied \d+ edits? in (.+)")


class EventIO(InputOutput):
    """
    InputOutput that records tool/assistant activity as JSON-serializable events.

    Token streaming is emitted by :meth:`Session.run_message` (not here) so chunks
    are not duplicated to stdout.
    """

    def __init__(
        self,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        echo_to_console: bool = False,
        **kwargs,
    ):
        kwargs.setdefault("fancy_input", False)
        kwargs.setdefault("pretty", False)
        self.on_event = on_event
        self.echo_to_console = echo_to_console
        self.events: list[dict[str, Any]] = []
        self.debug_event_ring: deque[dict[str, Any]] = deque(maxlen=_DEBUG_EVENT_RING_MAX)
        # Paths from "Applied N edits in <path>" this turn. cecli's Yield tool and turn end
        # clear coder.files_edited_by_tools, so the post-turn gates read this instead.
        self.turn_edited_paths: set[str] = set()
        self._confirm_lock = threading.Lock()
        self._confirm_events: dict[str, threading.Event] = {}
        self._confirm_answers: dict[str, bool] = {}
        self._confirm_timeout_s = 3600.0
        self._agent_auto_confirm_depth = 0
        self._agent_mode_active = False
        self._chat_rel_files: set[str] = set()
        self._null_sink: TextIO | None = None
        if not echo_to_console and kwargs.get("output") is None:
            self._null_sink = open(os.devnull, "w", encoding="utf-8")
            kwargs["output"] = self._null_sink
        super().__init__(**kwargs)
        sink = self.output if self.output is not None else self._null_sink
        if sink is None:
            self._null_sink = open(os.devnull, "w", encoding="utf-8")
            sink = self._null_sink
            self.output = sink
        # InputOutput attaches Console to stdout; when the desktop app spawns core with
        # stdout closed, Rich writes raise BrokenPipeError.
        self.console = Console(file=sink, force_terminal=False, no_color=True)

    @contextmanager
    def agent_auto_confirm(self) -> Iterator[None]:
        """Auto-answer confirms during ``/agent`` preproc (file mentions, shell, etc.)."""
        self._agent_auto_confirm_depth += 1
        try:
            yield
        finally:
            self._agent_auto_confirm_depth = max(0, self._agent_auto_confirm_depth - 1)

    def set_chat_rel_files(self, files: list[str] | set[str]) -> None:
        """Workspace-relative paths already in chat (for add-file confirm dedupe)."""
        self._chat_rel_files = {str(f).replace("\\", "/") for f in files}

    def emit(self, event_type: str, **payload: Any) -> dict[str, Any]:
        event = {"type": event_type, **payload}
        self.events.append(event)
        self.debug_event_ring.append(event)
        self._track_turn_edit(event)
        if self.on_event:
            self.on_event(event)
        return event

    def _track_turn_edit(self, event: dict[str, Any]) -> None:
        kind = event.get("type")
        if kind == "user_message":
            self.turn_edited_paths.clear()
        elif kind == "tool_output":
            match = _APPLIED_EDITS_RE.search(str(event.get("text") or ""))
            if match:
                self.turn_edited_paths.add(match.group(1).strip().replace("\\", "/"))
    def emit_progress(
        self,
        *,
        label: str,
        current: int | None = None,
        total: int | None = None,
        message: str | None = None,
        fraction: float | None = None,
    ) -> dict[str, Any]:
        from bright_vision_core.gui_progress import emit_progress

        emit_progress(
            self,
            label=label,
            current=current,
            total=total,
            message=message,
            fraction=fraction,
        )
        return self.events[-1] if self.events else {"type": "progress", "label": label}

    def drain_events(self) -> list[dict[str, Any]]:
        events = self.events
        self.events = []
        return events

    def write_event_line(self, event: dict[str, Any]) -> None:
        """Write one JSON line to ``self.output`` (for subprocess workers)."""
        line = json.dumps(event, ensure_ascii=False) + "\n"
        if self.output:
            self.output.write(line)
            self.output.flush()
        elif self.echo_to_console:
            print(line, end="")

    def tool_output(self, *messages, log_only=False, bold=False, **kwargs):
        kwargs.pop("coder_uuid", None)
        text = " ".join(str(m) for m in messages)
        if text.strip() == _UNDO_HINT:
            log_only = True
        event = None
        if not log_only:
            event = self.emit("tool_output", text=text)
        if self.echo_to_console:
            super().tool_output(*messages, log_only=log_only, bold=bold, **kwargs)
        return event

    def tool_error(self, message="", strip=True, **kwargs):
        kwargs.pop("coder_uuid", None)
        event = self.emit("tool_error", text=str(message))
        if self.echo_to_console:
            super().tool_error(message, strip=strip, **kwargs)
        return event

    def tool_warning(self, message="", strip=True, **kwargs):
        kwargs.pop("coder_uuid", None)
        event = self.emit("tool_warning", text=str(message))
        if self.echo_to_console:
            super().tool_warning(message, strip=strip, **kwargs)
        return event

    def resolve_confirm(self, confirm_id: str, accepted: bool) -> bool:
        """Answer a pending confirm (HTTP/UI). Returns False if unknown or already resolved."""
        with self._confirm_lock:
            event = self._confirm_events.get(confirm_id)
            if event is None:
                return False
            self._confirm_answers[confirm_id] = accepted
            event.set()
        return True

    async def confirm_ask(
        self,
        question,
        default="y",
        subject=None,
        explicit_yes=None,
        explicit_yes_required=False,
        group=None,
        group_response=None,
        allow_never=False,
        allow_tweak=False,
        acknowledge=False,
        **kwargs,
    ):
        """
        Headless confirm API compatible with cecli ``InputOutput._confirm_ask``.

        Unknown kwargs are ignored so newer cecli call sites do not break the HTTP UI.
        """
        _ = (default, group, allow_never, allow_tweak, acknowledge, kwargs)

        if group_response and group_response in self.group_responses:
            return self.group_responses[group_response]

        agent_auto = (
            self._agent_auto_confirm_depth > 0 or bool(getattr(self, "_agent_mode_active", False))
        )
        use_yes = explicit_yes if explicit_yes is not None else bool(self.yes)
        auto_yes = agent_auto or (self.yes is True and not explicit_yes_required)
        subject_norm = str(subject).replace("\\", "/") if subject else ""
        subject_base = subject_norm.rsplit("/", 1)[-1] if subject_norm else ""
        in_chat = subject_norm in self._chat_rel_files
        if not in_chat and subject_base:
            in_chat = any(f.rsplit("/", 1)[-1] == subject_base for f in self._chat_rel_files)
        if (
            not auto_yes
            and subject
            and "add file" in str(question).lower()
            and in_chat
        ):
            auto_yes = True
            use_yes = True

        if not auto_yes and not agent_auto and _headless_llm_test_mode():
            # llm:core pytest has no UI to answer confirms (shell, add-file, lint, …).
            self.emit(
                "confirm",
                confirm_id=None,
                question=str(question),
                subject=subject,
                default=False,
                auto_answered=True,
            )
            return False

        if auto_yes:
            self.emit(
                "confirm",
                confirm_id=None,
                question=str(question),
                subject=subject,
                default=use_yes,
                auto_answered=True,
            )
            if group_response:
                self.group_responses[group_response] = True
            return True

        confirm_id = uuid.uuid4().hex
        waiter = threading.Event()
        with self._confirm_lock:
            self._confirm_events[confirm_id] = waiter

        self.emit(
            "confirm",
            confirm_id=confirm_id,
            question=str(question),
            subject=subject,
            default=use_yes,
            auto_answered=False,
        )

        if not waiter.wait(timeout=self._confirm_timeout_s):
            with self._confirm_lock:
                self._confirm_events.pop(confirm_id, None)
                self._confirm_answers.pop(confirm_id, None)
            return False

        with self._confirm_lock:
            self._confirm_events.pop(confirm_id, None)
            answer = self._confirm_answers.pop(confirm_id, False)

        if group_response:
            self.group_responses[group_response] = answer

        return answer

    async def offer_url(
        self,
        url,
        prompt="Open URL for more info?",
        allow_never=True,
        acknowledge=False,
    ):
        """Never open docs in the browser during automated suite / LLM pytest runs."""
        if os.environ.get("BV_TEST_SUITE_ACTIVE") == "1" or os.environ.get("E2E_LLM") == "1":
            return False
        return await super().offer_url(
            url,
            prompt=prompt,
            allow_never=allow_never,
            acknowledge=acknowledge,
        )

    def get_input(self, root, rel_fnames, addable_rel_fnames, commands, abs_read_only_fnames, edit_format=""):
        raise RuntimeError(
            "EventIO does not support interactive input; send messages via Session.run_message()."
        )

    def _tool_message(self, message="", strip=True, color=None):
        if self.echo_to_console:
            try:
                super()._tool_message(message, strip, color)
            except BrokenPipeError:
                pass

    def print(self, message=""):
        if self.echo_to_console:
            try:
                super().print(message)
            except BrokenPipeError:
                pass

    def ai_output(self, content):
        self.emit("assistant_complete", text=content or "")
        if self.echo_to_console:
            try:
                super().ai_output(content)
            except BrokenPipeError:
                pass
