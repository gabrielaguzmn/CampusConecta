import base64
import json
import logging
import re
import time

import requests
from django.conf import settings

from eventos.sugerencias import construir_indicaciones
from multimedia.errores import ErrorAnalisis
from vision.puertos import ProveedorVision

registro = logging.getLogger(__name__)


def extraer_json(texto):
    texto = re.sub(r"<think>.*?</think>", "", texto or "", flags=re.DOTALL)
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fin < inicio:
        raise ErrorAnalisis("La respuesta del modelo no contiene un objeto JSON.")
    try:
        datos = json.loads(texto[inicio:fin + 1])
    except (json.JSONDecodeError, TypeError):
        raise ErrorAnalisis("La respuesta del modelo no es un JSON válido.")
    if not isinstance(datos, dict):
        raise ErrorAnalisis("La respuesta del modelo no es un objeto JSON.")
    return datos


class AdaptadorGroq(ProveedorVision):
    nombre = "groq"

    def clasificar(self, imagenes, categorias):
        clave = settings.GROQ_API_KEY
        if not clave:
            raise ErrorAnalisis("Falta GROQ_API_KEY.")
        contenido = [{"type": "text", "text": construir_indicaciones(categorias, len(imagenes))}]
        for jpeg in imagenes:
            contenido.append({
                "type": "image_url",
                "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()},
            })
        carga = {
            "model": settings.GROQ_MODEL,
            "messages": [{"role": "user", "content": contenido}],
            "temperature": 0.2,
            "max_completion_tokens": 300,
            "response_format": {"type": "json_object"},
            "reasoning_effort": "none",
        }
        respuesta = self._enviar(clave, carga)
        try:
            return extraer_json(respuesta["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            raise ErrorAnalisis("La respuesta de Groq no trae el formato esperado.")

    def _enviar(self, clave, carga):
        cabeceras = {"Authorization": f"Bearer {clave}"}
        url = "https://api.groq.com/openai/v1/chat/completions"
        for intento in range(1, settings.VISION["MAX_REINTENTOS"] + 1):
            try:
                respuesta = requests.post(
                    url,
                    json=carga,
                    headers=cabeceras,
                    timeout=(5, settings.VISION["TIMEOUT_SEGUNDOS"]),
                )
            except requests.RequestException as error:
                if intento == settings.VISION["MAX_REINTENTOS"]:
                    raise ErrorAnalisis(f"No se pudo conectar con Groq: {type(error).__name__}.")
                time.sleep(1)
                continue
            if respuesta.status_code == 200:
                try:
                    return respuesta.json()
                except ValueError:
                    raise ErrorAnalisis("Groq respondió algo que no es JSON.")
            if respuesta.status_code in {429, 500, 502, 503, 504} and intento < settings.VISION["MAX_REINTENTOS"]:
                time.sleep(1)
                continue
            raise ErrorAnalisis(f"Groq respondió con el estado {respuesta.status_code}.")


class AdaptadorOpenRouter(ProveedorVision):
    nombre = "openrouter"

    def clasificar(self, imagenes, categorias):
        clave = settings.OPENROUTER_API_KEY
        if not clave:
            raise ErrorAnalisis("OPENROUTER_API_KEY no está configurada.")
        contenido = [{"type": "text", "text": construir_indicaciones(categorias, len(imagenes))}]
        for jpeg in imagenes:
            contenido.append({
                "type": "image_url",
                "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()},
            })
        carga = {
            "model": settings.OPENROUTER_MODEL,
            "messages": [{"role": "user", "content": contenido}],
            "temperature": 0.2,
            "max_tokens": 300,
            "response_format": {"type": "json_object"},
        }
        cabeceras = {
            "Authorization": f"Bearer {clave}",
            "HTTP-Referer": settings.OPENROUTER_SITE_URL,
            "X-Title": "CampusConecta",
        }
        for intento in range(1, settings.VISION["MAX_REINTENTOS"] + 1):
            try:
                respuesta = requests.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    json=carga,
                    headers=cabeceras,
                    timeout=(5, settings.VISION["TIMEOUT_SEGUNDOS"]),
                )
            except requests.RequestException as error:
                if intento == settings.VISION["MAX_REINTENTOS"]:
                    raise ErrorAnalisis(f"No se pudo conectar con OpenRouter: {type(error).__name__}.")
                time.sleep(1)
                continue
            if respuesta.status_code == 200:
                try:
                    datos = respuesta.json()
                    return extraer_json(datos["choices"][0]["message"]["content"])
                except (ValueError, KeyError, IndexError, TypeError):
                    raise ErrorAnalisis("OpenRouter respondió con un formato inesperado.")
            if respuesta.status_code in {429, 500, 502, 503, 504} and intento < settings.VISION["MAX_REINTENTOS"]:
                time.sleep(1)
                continue
            raise ErrorAnalisis(f"OpenRouter respondió con el estado {respuesta.status_code}.")
