"""Adaptadores HTTP para los proveedores multimodales configurados en el backend."""

import base64
import json
import logging

import requests
from django.conf import settings

registro = logging.getLogger(__name__)

URL_GROQ = "https://api.groq.com/openai/v1/chat/completions"
URL_OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"


class ErrorProveedor(Exception):
    def __init__(self, codigo, recuperable=False):
        super().__init__(codigo)
        self.codigo = codigo
        self.recuperable = recuperable


class RespuestaNoConcluyente(Exception):
    pass


def _solicitar(nombre, url, api_key, modelo, imagen, mime, prompt):
    if not api_key:
        raise ErrorProveedor("credencial_no_configurada")

    contenido = [
        {"type": "text", "text": prompt},
        {
            "type": "image_url",
            "image_url": {"url": f"data:{mime};base64,{base64.b64encode(imagen).decode('ascii')}"},
        },
    ]
    carga = {
        "model": modelo,
        "messages": [{"role": "user", "content": contenido}],
        "temperature": 0,
        "max_completion_tokens": 512,
        "response_format": {"type": "json_object"},
    }
    try:
        respuesta = requests.post(
            url,
            json=carga,
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=(3, settings.VISION["TIMEOUT_SEGUNDOS"]),
        )
    except requests.Timeout:
        raise ErrorProveedor("timeout", recuperable=True)
    except requests.RequestException:
        raise ErrorProveedor("error_conexion", recuperable=True)

    if respuesta.status_code != 200:
        codigo = respuesta.status_code
        registro.warning("Proveedor de visión %s respondió HTTP %s.", nombre, codigo)
        raise ErrorProveedor(
            "proveedor_no_disponible" if codigo in (404, 429) or codigo >= 500 else "solicitud_rechazada",
            recuperable=codigo in (404, 429) or codigo >= 500,
        )

    try:
        cuerpo = respuesta.json()
        mensaje = cuerpo["choices"][0]["message"]
    except (ValueError, KeyError, IndexError, TypeError):
        raise RespuestaNoConcluyente("respuesta_invalida")

    if mensaje.get("refusal") or cuerpo["choices"][0].get("finish_reason") == "content_filter":
        raise RespuestaNoConcluyente("refusal")
    texto = mensaje.get("content")
    if not isinstance(texto, str) or not texto.strip():
        raise RespuestaNoConcluyente("respuesta_vacia")
    try:
        resultado = json.loads(texto)
    except ValueError:
        raise RespuestaNoConcluyente("json_invalido")
    if not isinstance(resultado, dict):
        raise RespuestaNoConcluyente("estructura_invalida")
    return resultado


def analizar(imagen, mime, prompt):
    """Llama a Groq y conmuta a OpenRouter solo ante fallos recuperables."""
    proveedores = []
    if settings.GROQ_API_KEY:
        proveedores.append(
            ("groq", URL_GROQ, settings.GROQ_API_KEY, settings.GROQ_MODEL)
        )
    if settings.OPENROUTER_API_KEY:
        proveedores.append(
            ("openrouter", URL_OPENROUTER, settings.OPENROUTER_API_KEY, settings.OPENROUTER_MODEL)
        )
    if not proveedores:
        raise ErrorProveedor("proveedores_no_configurados")

    ultimo_error = None
    for indice, (nombre, url, clave, modelo) in enumerate(proveedores):
        try:
            resultado = _solicitar(nombre, url, clave, modelo, imagen, mime, prompt)
            return resultado, nombre, modelo
        except RespuestaNoConcluyente:
            raise
        except ErrorProveedor as error:
            ultimo_error = error
            hay_respaldo = indice + 1 < len(proveedores)
            if not hay_respaldo or not error.recuperable:
                raise
            registro.info("Se conmuta al proveedor de respaldo tras un fallo recuperable de %s.", nombre)
    raise ultimo_error or ErrorProveedor("proveedores_no_disponibles")