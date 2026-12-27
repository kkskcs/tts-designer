"""Backend registry, environment resolution, and model-default injection."""

from __future__ import annotations

import logging
from collections.abc import Callable
from importlib.metadata import entry_points
from typing import TYPE_CHECKING

from tts_designer.backends.base import BackendModels, InferenceBackend
from tts_designer.backends.mlx import MLXBackend

if TYPE_CHECKING:
    from tts_designer.config import Settings

logger = logging.getLogger(__name__)

BackendFactory = Callable[[], InferenceBackend]

_BACKEND_FACTORIES: dict[str, BackendFactory] = {
    "mlx": MLXBackend,
}
_ENTRY_POINTS_LOADED = False


def _ensure_entry_points_loaded() -> None:
    global _ENTRY_POINTS_LOADED
    if _ENTRY_POINTS_LOADED:
        return
    _ENTRY_POINTS_LOADED = True
    try:
        eps = entry_points(group="tts_designer.backends")
    except Exception:
        logger.debug("Entry-point discovery skipped", exc_info=True)
        return
    for ep in eps:
        key = ep.name.strip().lower()
        if not key or key in _BACKEND_FACTORIES:
            continue
        try:
            loaded = ep.load()
            if isinstance(loaded, type) and issubclass(loaded, InferenceBackend):
                _BACKEND_FACTORIES[key] = loaded
            elif callable(loaded):
                _BACKEND_FACTORIES[key] = loaded
        except Exception:
            logger.warning("Failed to load backend entry point '%s'", ep.name, exc_info=True)


def register_backend(name: str, factory: BackendFactory) -> None:
    """Register (or replace) a named inference backend factory."""
    key = name.strip().lower()
    if not key or key == "auto":
        raise ValueError("Backend name must be non-empty and cannot be 'auto'.")
    _BACKEND_FACTORIES[key] = factory


def unregister_backend(name: str) -> None:
    """Remove a registered backend by name (mainly for tests)."""
    _BACKEND_FACTORIES.pop(name.strip().lower(), None)


def list_backends() -> dict[str, InferenceBackend]:
    """Instantiate and return all registered backends keyed by normalized name."""
    _ensure_entry_points_loaded()
    return {name: factory() for name, factory in _BACKEND_FACTORIES.items()}


def resolve_backend(
    requested: str = "auto",
    *,
    allow_unavailable: bool = False,
) -> InferenceBackend:
    """Resolve the active ``InferenceBackend`` for ``requested`` ('auto' or name)."""
    _ensure_entry_points_loaded()
    key = (requested or "auto").strip().lower()

    if key != "auto":
        factory = _BACKEND_FACTORIES.get(key)
        if factory is None:
            registered = ", ".join(sorted(_BACKEND_FACTORIES)) or "(none)"
            raise RuntimeError(
                f"Unknown TTS backend '{requested}'. Registered backends: {registered}. "
                "See docs/backends.md to implement and register a backend for your environment."
            )
        backend = factory()
        if not allow_unavailable and not backend.is_available():
            raise RuntimeError(
                f"TTS backend '{backend.name}' is registered but not available in this environment. "
                "Check installed runtime packages or see docs/backends.md."
            )
        return backend

    candidates = [factory() for factory in _BACKEND_FACTORIES.values()]
    candidates.sort(key=lambda b: b.priority, reverse=True)
    for candidate in candidates:
        if candidate.is_available():
            return candidate

    if allow_unavailable and candidates:
        return candidates[0]

    registered = ", ".join(b.name for b in candidates) or "(none)"
    raise RuntimeError(
        f"No available TTS inference backend found (checked: {registered}). "
        "Apple Silicon MLX is built-in; see docs/backends.md to add a backend for your platform."
    )


def apply_backend_model_defaults(cfg: Settings, backend: InferenceBackend) -> None:
    """Populate model IDs from ``backend.default_models()`` unless explicitly overridden."""
    defaults = backend.default_models()
    explicit = getattr(cfg, "model_fields_set", set())
    for field_name in (
        "tts_custom_voice_model",
        "tts_base_model",
        "tts_voice_design_model",
        "whisper_model",
    ):
        if field_name not in explicit:
            setattr(cfg, field_name, getattr(defaults, field_name))


__all__ = [
    "BackendFactory",
    "BackendModels",
    "InferenceBackend",
    "MLXBackend",
    "apply_backend_model_defaults",
    "list_backends",
    "register_backend",
    "resolve_backend",
    "unregister_backend",
]
