"""Puerto y adaptadores de proveedores de visión (C4)."""

from django.conf import settings

from vision.providers.base import ErrorProveedor, ProveedorVision
from vision.providers.fake import FakeAdapter
from vision.providers.openai_compatible import GroqAdapter, OpenRouterAdapter

ADAPTADORES = {"groq": GroqAdapter, "openrouter": OpenRouterAdapter, "fake": FakeAdapter}


def cadena_proveedores() -> list[ProveedorVision]:
    """Proveedores en orden (principal y respaldos) según VISION_PROVEEDORES."""
    return [ADAPTADORES[nombre].desde_settings() for nombre in settings.VISION_PROVEEDORES if nombre in ADAPTADORES]


__all__ = ["ADAPTADORES", "ErrorProveedor", "FakeAdapter", "GroqAdapter", "OpenRouterAdapter", "ProveedorVision", "cadena_proveedores"]
