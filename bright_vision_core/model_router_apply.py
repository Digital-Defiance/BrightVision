"""Re-export from cecli.hopper.apply (BrightVision compatibility shim)."""

from cecli import models  # noqa: F401 — unittest.mock patch path
from cecli.hopper.apply import (  # noqa: F401
    apply_hopper_extra_params,
    apply_thinking_extra_params,
    merge_extra_params,
)
from cecli.hopper.apply import apply_route_to_coder as _cecli_apply_route_to_coder
from cecli.hopper.router import find_pool_entry, normalize_route_role

from bright_vision_core.reasoning_strength import apply_reasoning_strength


def apply_route_to_coder(coder, decision, router) -> None:
    """cecli route apply + per-tier ``Reasoning strength`` system-prompt line."""
    _cecli_apply_route_to_coder(coder, decision, router)
    role = decision.role or normalize_route_role(decision.tier) or "code"
    pool_entry = (
        find_pool_entry(router.model_pool, decision.model_name, role)
        if getattr(router, "model_pool", None)
        else None
    )
    slot = pool_entry.priority_rank if pool_entry is not None else None
    apply_reasoning_strength(coder.main_model, role, slot)


__all__ = [
    "apply_hopper_extra_params",
    "apply_route_to_coder",
    "apply_thinking_extra_params",
    "merge_extra_params",
    "models",
]
