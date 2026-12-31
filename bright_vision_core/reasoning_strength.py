"""Per-tier ``Reasoning strength: N.`` system-prompt line for Muse Glimmer.

LM Studio ignores request-level reasoning controls (``reasoning_effort``,
``chat_template_kwargs``, ``reasoning.effort``) for this model. Its chat template
appends its own ``Reasoning strength: 512.`` line only when the system/developer text
does not already contain ``reasoning strength:``. We therefore put the line into
``Model.system_prompt_prefix`` (prepended to the system message by cecli).

Config (process env first, then the local-llm env file chain), values
``low|medium|high|xhigh``; unset adds nothing:

* ``CODE_MODEL_N_REASONING_STRENGTH`` / ``CODE_MODEL_REASONING_STRENGTH`` (per slot)
* ``CODE_REASONING_STRENGTH`` (tier fallback); same for ``FAST`` and ``THINK``
* ``REASONING_STRENGTH_MODELS``: comma-separated model-name substrings that accept
  the line (default ``glimmer``) so other models (Qwen etc.) never receive it.
"""
from __future__ import annotations

import os
import re
from typing import Any

LEVELS: dict[str, int] = {"low": 8, "medium": 32, "high": 256, "xhigh": 512}
_TIERS = ("fast", "code", "think")
_DEFAULT_MODEL_MATCH = ("glimmer",)
_LINE_RE = re.compile(r"Reasoning strength: \d+\.[ \t]*\n?", re.IGNORECASE)


def parse_level(raw: str | None) -> str | None:
    val = (raw or "").strip().strip("'\"").lower()
    return val if val in LEVELS else None


def _env_value(key: str) -> str | None:
    val = os.environ.get(key)
    if val is not None and val.strip():
        return val
    # Fall back to the local-llm env file chain (last file wins), as the hopper does.
    from cecli.hopper.router import _local_llm_env_paths

    result: str | None = None
    for path in _local_llm_env_paths():
        try:
            if not path.is_file():
                continue
            for line in path.read_text().splitlines():
                line = line.strip()
                if line.startswith("#") or "=" not in line:
                    continue
                k, _, v = line.partition("=")
                if k.strip() == key:
                    result = v.split("#", 1)[0].strip()
        except OSError:
            continue
    return result


def model_accepts_strength(model_name: str) -> bool:
    raw = os.environ.get("REASONING_STRENGTH_MODELS")
    needles = (
        tuple(p.strip().lower() for p in raw.split(",") if p.strip())
        if raw is not None
        else _DEFAULT_MODEL_MATCH
    )
    name = (model_name or "").lower()
    return any(n in name for n in needles)


def resolve_reasoning_strength(
    tier: str | None, model_name: str, slot: int | None = None
) -> str | None:
    """Level name for this tier/slot/model, or None when nothing is configured."""
    tier_key = (tier or "").strip().lower()
    if tier_key == "heavy":
        tier_key = "code"
    if tier_key not in _TIERS or not model_accepts_strength(model_name):
        return None
    prefix = tier_key.upper()
    keys = []
    if slot is not None and slot > 0:
        keys.append(f"{prefix}_MODEL_{slot}_REASONING_STRENGTH")
    else:
        keys.append(f"{prefix}_MODEL_REASONING_STRENGTH")
    keys.append(f"{prefix}_REASONING_STRENGTH")
    for key in keys:
        level = parse_level(_env_value(key))
        if level:
            return level
    return None


def strength_line(level: str) -> str:
    return f"Reasoning strength: {LEVELS[level]}."


def apply_reasoning_strength(model: Any, tier: str | None, slot: int | None = None) -> str | None:
    """Set/clear the strength line on ``model.system_prompt_prefix``. Returns the level."""
    existing = getattr(model, "system_prompt_prefix", None)
    if not isinstance(existing, str):
        existing = ""
    cleaned = _LINE_RE.sub("", existing)
    name = getattr(model, "name", "")
    level = resolve_reasoning_strength(tier, name if isinstance(name, str) else "", slot)
    if level:
        cleaned = f"{strength_line(level)}\n{cleaned}" if cleaned else strength_line(level)
    if cleaned != existing:
        model.system_prompt_prefix = cleaned
    return level
