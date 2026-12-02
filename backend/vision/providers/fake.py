"""Adaptador simulado (C4): respuestas deterministas, sin red. Lo usan todas las pruebas y el modo local
VISION_PROVEEDORES=fake."""

import time

from vision.providers.base import ErrorProveedor, validar_respuesta

TEXTO_DEMO = (
    "FESTIVAL DE JAZZ UNIVALLE\n"
    "15 de noviembre de 2027\n"
    "4:00 p.m. a 6:00 p.m.\n"
    "Plazoleta Central\n"
    "Concierto abierto con grupos estudiantiles de la Facultad de Artes."
)


class FakeAdapter:
    def __init__(self, nombre="fake", modelo="ocr-demo", texto=TEXTO_DEMO, respuesta=None, error=None, demora=0.0):
        """`respuesta`: dict crudo que devolvería el modelo (por defecto, un OCR con `texto`).
        `error`: código de ErrorProveedor que se lanza en cada llamada. `demora`: segundos de espera simulada."""
        self.nombre = nombre
        self.modelo = modelo
        self.texto = texto
        self.respuesta = respuesta
        self.error = error
        self.demora = demora
        self.llamadas = 0

    @property
    def version_modelo(self) -> str:
        return f"{self.nombre}:{self.modelo}"

    def analizar_imagen(self, imagen_bytes: bytes, mime: str, operaciones: list[str]) -> dict:
        self.llamadas += 1
        if self.demora:
            time.sleep(self.demora)
        if self.error:
            raise ErrorProveedor(self.error)
        crudo = self.respuesta if self.respuesta is not None else {"ocr": {"texto": self.texto}}
        return validar_respuesta(crudo, operaciones)

    @classmethod
    def desde_settings(cls):
        return cls()
