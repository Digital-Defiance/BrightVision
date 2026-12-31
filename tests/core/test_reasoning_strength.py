"""Per-tier ``Reasoning strength: N.`` injection (Muse Glimmer on LM Studio)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from bright_vision_core.model_router import ModelPoolEntry, ModelRouterConfig, RouteDecision
from bright_vision_core.model_router_apply import apply_route_to_coder
from bright_vision_core.reasoning_strength import (
    apply_reasoning_strength,
    resolve_reasoning_strength,
)

GLIMMER = "openai/muse-glimmer-1.5-30b"
_KEYS = [
    f"{t}{m}_REASONING_STRENGTH"
    for t in ("FAST", "CODE", "THINK")
    for m in ("", "_MODEL", "_MODEL_1", "_MODEL_2")
] + ["REASONING_STRENGTH_MODELS"]


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    for k in _KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("CECLI_LLM_ENV", str(tmp_path / "none.env"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("CECLI_REPO_ROOT", str(tmp_path / "root"))
    monkeypatch.chdir(tmp_path)


def test_tier_mapping(monkeypatch):
    monkeypatch.setenv("CODE_REASONING_STRENGTH", "high")
    monkeypatch.setenv("THINK_REASONING_STRENGTH", "xhigh")
    assert resolve_reasoning_strength("code", GLIMMER) == "high"
    assert resolve_reasoning_strength("heavy", GLIMMER) == "high"
    assert resolve_reasoning_strength("think", GLIMMER) == "xhigh"
    assert resolve_reasoning_strength("fast", GLIMMER) is None


def test_slot_override_beats_tier(monkeypatch):
    monkeypatch.setenv("CODE_REASONING_STRENGTH", "high")
    monkeypatch.setenv("CODE_MODEL_REASONING_STRENGTH", "low")
    monkeypatch.setenv("CODE_MODEL_1_REASONING_STRENGTH", "medium")
    assert resolve_reasoning_strength("code", GLIMMER, 0) == "low"
    assert resolve_reasoning_strength("code", GLIMMER, None) == "low"
    assert resolve_reasoning_strength("code", GLIMMER, 1) == "medium"
    assert resolve_reasoning_strength("code", GLIMMER, 2) == "high"


def test_invalid_value_falls_back_to_tier(monkeypatch):
    monkeypatch.setenv("CODE_REASONING_STRENGTH", "high")
    monkeypatch.setenv("CODE_MODEL_REASONING_STRENGTH", "max")
    assert resolve_reasoning_strength("code", GLIMMER, 0) == "high"


def test_unset_adds_nothing():
    model = SimpleNamespace(name=GLIMMER, system_prompt_prefix=None)
    assert apply_reasoning_strength(model, "code", 0) is None
    assert model.system_prompt_prefix is None


def test_other_models_never_receive_line(monkeypatch):
    monkeypatch.setenv("CODE_REASONING_STRENGTH", "high")
    model = SimpleNamespace(name="openai/qwen/qwen3-coder-30b", system_prompt_prefix="/no_think")
    assert apply_reasoning_strength(model, "code", 0) is None
    assert model.system_prompt_prefix == "/no_think"


def test_models_override(monkeypatch):
    monkeypatch.setenv("CODE_REASONING_STRENGTH", "low")
    monkeypatch.setenv("REASONING_STRENGTH_MODELS", "qwen3.8")
    assert resolve_reasoning_strength("code", GLIMMER) is None
    assert resolve_reasoning_strength("code", "openai/qwen/qwen3.8-27b") == "low"


def test_injects_numeric_line_and_replaces_previous(monkeypatch):
    monkeypatch.setenv("CODE_REASONING_STRENGTH", "high")
    monkeypatch.setenv("THINK_REASONING_STRENGTH", "xhigh")
    model = SimpleNamespace(name=GLIMMER, system_prompt_prefix=None)
    apply_reasoning_strength(model, "code")
    assert model.system_prompt_prefix == "Reasoning strength: 256."
    apply_reasoning_strength(model, "think")
    assert model.system_prompt_prefix == "Reasoning strength: 512."
    apply_reasoning_strength(model, "fast")
    assert model.system_prompt_prefix == ""


def test_keeps_existing_prefix(monkeypatch):
    monkeypatch.setenv("CODE_REASONING_STRENGTH", "medium")
    model = SimpleNamespace(name=GLIMMER, system_prompt_prefix="Formatting re-enabled. ")
    apply_reasoning_strength(model, "code")
    assert model.system_prompt_prefix == "Reasoning strength: 32.\nFormatting re-enabled. "


def test_reads_local_llm_env_file(monkeypatch, tmp_path):
    f = tmp_path / "x.env"
    f.write_text("THINK_MODEL_REASONING_STRENGTH=xhigh  # coding\nCODE_REASONING_STRENGTH=high\n")
    monkeypatch.setenv("CECLI_LLM_ENV", str(f))
    assert resolve_reasoning_strength("think", GLIMMER, 0) == "xhigh"
    assert resolve_reasoning_strength("code", GLIMMER, 0) == "high"


def test_apply_route_to_coder_sets_prefix(monkeypatch):
    monkeypatch.setenv("THINK_REASONING_STRENGTH", "xhigh")
    prev = MagicMock()
    prev.name = GLIMMER

    def _ctor(name, from_model=None):
        return SimpleNamespace(
            name=name,
            system_prompt_prefix=None,
            extra_params={},
            is_ollama=lambda: False,
            _ensure_extra_params_dict=lambda: None,
        )

    coder = MagicMock()
    coder.main_model = prev
    router = ModelRouterConfig(
        enabled=True,
        model_pool=[ModelPoolEntry(model="muse-glimmer-1.5-30b", tier="think")],
    )
    decision = RouteDecision(tier="think", role="think", model_name=GLIMMER, estimated_tokens=1)
    with patch("cecli.hopper.apply.models.Model", side_effect=_ctor):
        apply_route_to_coder(coder, decision, router)
    assert coder.main_model.system_prompt_prefix == "Reasoning strength: 512."
