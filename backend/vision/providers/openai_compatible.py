"""Adaptadores reales (C4). Groq y OpenRouter exponen la misma API de chat compatible con OpenAI,
así que comparten la implementación; solo cambian la URL, la llave y el modelo."""

import base64
import json
import logging
import socket
import urllib.error
import urllib.request

from django.conf import settings

from vision.providers.base import ErrorProveedor, construir_prompt, extraer_json, validar_respuesta

log = logging.getLogger(__name__)


class AdaptadorOpenAICompatible:
    nombre = ""
    url = ""

    def __init__(self, api_key: str, modelo: str, timeout: float):
        self.api_key = api_key
        self.modelo = modelo
        self.timeout = timeout

    @property
    def version_modelo(self) -> str:
        return f"{self.nombre}:{self.modelo}"

    @property
    def configurado(self) -> bool:
        return bool(self.api_key and self.modelo)

    def cabeceras(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def analizar_imagen(self, imagen_bytes: bytes, mime: str, operaciones: list[str]) -> dict:
        if not self.configurado:
            raise ErrorProveedor(ErrorProveedor.NO_CONFIGURADO)
        # JSON inválido es recuperable: un reintento con el mismo proveedor y luego se conmuta al respaldo.
        for intento in range(2):
            contenido = self._llamar(imagen_bytes, mime, operaciones)
            try:
                return validar_respuesta(extraer_json(contenido), operaciones)
            except ErrorProveedor:
                if intento == 1:
                    raise
                log.warning("Respuesta JSON inválida de %s; se reintenta una vez.", self.nombre)
        raise AssertionError("inalcanzable")

    def _llamar(self, imagen_bytes: bytes, mime: str, operaciones: list[str]) -> str:
        datos_url = f"data:{mime};base64,{base64.b64encode(imagen_bytes).decode('ascii')}"
        cuerpo = {
            "model": self.modelo,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": construir_prompt(operaciones)},
                        {"type": "image_url", "image_url": {"url": datos_url}},
                    ],
                }
            ],
        }
        peticion = urllib.request.Request(
            self.url, data=json.dumps(cuerpo).encode("utf-8"), headers=self.cabeceras(), method="POST"
        )
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as respuesta:
                datos = json.loads(respuesta.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise self._clasificar_http(error) from None
        except (TimeoutError, socket.timeout):
            raise ErrorProveedor(ErrorProveedor.TIMEOUT) from None
        except urllib.error.URLError as error:
            codigo = ErrorProveedor.TIMEOUT if isinstance(error.reason, (TimeoutError, socket.timeout)) else ErrorProveedor.NO_DISPONIBLE
            raise ErrorProveedor(codigo) from None
        except (ValueError, OSError):
            raise ErrorProveedor(ErrorProveedor.NO_DISPONIBLE) from None
        try:
            return datos["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise ErrorProveedor(ErrorProveedor.RESPUESTA_INVALIDA) from None

    def _clasificar_http(self, error: urllib.error.HTTPError) -> ErrorProveedor:
        """Traduce el estado HTTP a un código estable. El cuerpo se lee solo para detectar un modelo retirado."""
        try:
            cuerpo = error.read(2048).decode("utf-8", "replace").lower()
        except Exception:
            cuerpo = ""
        if error.code == 429:
            return ErrorProveedor(ErrorProveedor.CUOTA)
        if error.code in (401, 403):
            return ErrorProveedor(ErrorProveedor.AUTENTICACION)
        if error.code == 404 or "decommission" in cuerpo or "model_not_found" in cuerpo or "does not exist" in cuerpo:
            return ErrorProveedor(ErrorProveedor.MODELO_RETIRADO)
        if error.code == 408:
            return ErrorProveedor(ErrorProveedor.TIMEOUT)
        return ErrorProveedor(ErrorProveedor.NO_DISPONIBLE)


class GroqAdapter(AdaptadorOpenAICompatible):
    """Proveedor principal (nivel gratuito). Admite hasta 3 imágenes por solicitud; aquí se envía 1."""

    nombre = "groq"
    url = "https://api.groq.com/openai/v1/chat/completions"

    @classmethod
    def desde_settings(cls):
        return cls(settings.GROQ_API_KEY, settings.GROQ_VISION_MODEL, settings.VISION_TIMEOUT_SECONDS)


class OpenRouterAdapter(AdaptadorOpenAICompatible):
    """Proveedor de respaldo (modelos gratuitos)."""

    nombre = "openrouter"
    url = "https://openrouter.ai/api/v1/chat/completions"

    @classmethod
    def desde_settings(cls):
        return cls(settings.OPENROUTER_API_KEY, settings.OPENROUTER_VISION_MODEL, settings.VISION_TIMEOUT_SECONDS)

    def cabeceras(self) -> dict:
        # OpenRouter usa X-Title para identificar la aplicación en su panel (opcional).
        return {**super().cabeceras(), "X-Title": "CampusConecta"}
