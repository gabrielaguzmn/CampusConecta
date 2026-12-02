"""MEDIA-2: clasificación del video con un modelo de visión alojado en Groq (API compatible con OpenAI). Recibe los
fotogramas extraídos con OpenCV y la lista de categorías activas, y devuelve el JSON que respondió el modelo; convertirlo
en una sugerencia válida es trabajo de `eventos.sugerencias`."""

import base64
import json
import logging
import re
import time
from functools import lru_cache

import requests
from django.conf import settings
from django.utils.module_loading import import_string

from eventos.sugerencias import construir_indicaciones
from multimedia.errores import ErrorAnalisis

registro = logging.getLogger(__name__)

URL_GROQ = "https://api.groq.com/openai/v1/chat/completions"
INTENTOS = 2
ESPERA_MAXIMA_SEGUNDOS = 10
ESTADOS_REINTENTABLES = {429, 500, 502, 503, 504}


def extraer_json(texto):
    """El objeto JSON de la respuesta del modelo, tolerando bloques de razonamiento o cercas de código."""
    texto = re.sub(r"<think>.*?</think>", "", texto or "", flags=re.DOTALL)
    inicio, fin = texto.find("{"), texto.rfind("}")
    if inicio == -1 or fin < inicio:
        raise ErrorAnalisis("La respuesta del modelo no contiene un objeto JSON.")
    try:
        datos = json.loads(texto[inicio : fin + 1])
    except ValueError:
        raise ErrorAnalisis("La respuesta del modelo no es un JSON válido.")
    if not isinstance(datos, dict):
        raise ErrorAnalisis("La respuesta del modelo no es un objeto JSON.")
    return datos


class ClasificadorGroq:
    def clasificar(self, fotogramas, categorias):
        """`fotogramas`: bytes JPEG (Groq admite hasta 3 por petición). Devuelve el JSON del modelo (dict)."""
        if not settings.GROQ_API_KEY:
            raise ErrorAnalisis("Falta GROQ_API_KEY.")
        contenido = [{"type": "text", "text": construir_indicaciones(categorias, len(fotogramas))}]
        for jpeg in fotogramas:
            url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
            contenido.append({"type": "image_url", "image_url": {"url": url}})
        carga = {
            "model": settings.GROQ_MODEL,
            "messages": [{"role": "user", "content": contenido}],
            "temperature": 0.2,
            "max_completion_tokens": 300,
            "response_format": {"type": "json_object"},
            "reasoning_effort": "none",  # modo «instruct» de Qwen: responde directo, sin razonar
        }
        respuesta = self._enviar(carga)
        try:
            return extraer_json(respuesta["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError):
            raise ErrorAnalisis("La respuesta de Groq no trae el formato esperado.")

    def _enviar(self, carga):
        cabeceras = {"Authorization": f"Bearer {settings.GROQ_API_KEY}"}
        for intento in range(1, INTENTOS + 1):
            try:
                respuesta = requests.post(URL_GROQ, json=carga, headers=cabeceras, timeout=(5, settings.GROQ_TIMEOUT_SEGUNDOS))
            except requests.RequestException as error:
                if intento == INTENTOS:
                    raise ErrorAnalisis(f"No se pudo conectar con Groq: {type(error).__name__}.")
                time.sleep(1)
                continue
            if respuesta.status_code == 200:
                try:
                    return respuesta.json()
                except ValueError:
                    raise ErrorAnalisis("Groq respondió algo que no es JSON.")
            if respuesta.status_code in ESTADOS_REINTENTABLES and intento < INTENTOS:
                espera = respuesta.headers.get("retry-after", "1")
                time.sleep(min(float(espera) if espera.replace(".", "", 1).isdigit() else 1, ESPERA_MAXIMA_SEGUNDOS))
                continue
            registro.warning("Groq respondió %s: %s", respuesta.status_code, respuesta.text[:300])
            raise ErrorAnalisis(f"Groq respondió con el estado {respuesta.status_code}.")


@lru_cache
def _instancia(ruta):
    return import_string(ruta)()


def clasificador():
    return _instancia(settings.VIDEO_CLASIFICADOR)
