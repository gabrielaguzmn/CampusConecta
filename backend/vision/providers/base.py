"""Puerto (C4) de los proveedores de análisis de imagen y utilidades comunes de los adaptadores."""

import json
import re
from typing import Protocol


class ErrorProveedor(Exception):
    """Fallo recuperable de un proveedor: el servicio común conmuta al siguiente.

    `codigo` es estable y se guarda en `AnalisisIA.codigo_error`; nunca contiene llaves ni la respuesta del proveedor."""

    CUOTA = "cuota"
    NO_DISPONIBLE = "no_disponible"
    TIMEOUT = "timeout"
    MODELO_RETIRADO = "modelo_retirado"
    AUTENTICACION = "autenticacion"
    RESPUESTA_INVALIDA = "respuesta_invalida"
    NO_CONFIGURADO = "no_configurado"

    def __init__(self, codigo: str, mensaje: str = ""):
        super().__init__(mensaje or codigo)
        self.codigo = codigo


class ProveedorVision(Protocol):
    """Interfaz común de los adaptadores (Groq, OpenRouter, Fake)."""

    nombre: str

    @property
    def version_modelo(self) -> str:
        """Proveedor y modelo, p. ej. "groq:<modelo>". Forma parte de la clave de la caché."""
        ...

    def analizar_imagen(self, imagen_bytes: bytes, mime: str, operaciones: list[str]) -> dict:
        """Una sola llamada al modelo. Devuelve {operacion: resultado_reducido} ya validado.
        Lanza ErrorProveedor si falla de forma recuperable."""
        ...


# --- Prompt y esquema por operación ---

INSTRUCCIONES = {
    "ocr": (
        '"ocr": {"texto": "<todo el texto visible del afiche, en orden de lectura, con saltos de línea>", '
        '"lineas": ["<cada línea de texto, en orden>"]}'
    ),
}


def construir_prompt(operaciones: list[str]) -> str:
    """Pide solo JSON con un esquema fijo; sin preámbulo ni backticks."""
    claves = ", ".join(INSTRUCCIONES[op] for op in operaciones)
    return (
        "Analiza la imagen adjunta (un afiche de un evento universitario en español). "
        "Transcribe el texto tal como aparece, sin corregirlo, traducirlo ni inventar contenido. "
        "Si no hay texto legible, usa cadenas y listas vacías. "
        "Responde ÚNICAMENTE con un objeto JSON válido, sin texto adicional, sin explicaciones y sin bloques ```. "
        f"Esquema exacto: {{{claves}}}"
    )


_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


def extraer_json(contenido: str) -> dict:
    """Parsea la respuesta del modelo de forma segura: quita fences ```json y texto alrededor del objeto."""
    if not isinstance(contenido, str):
        raise ErrorProveedor(ErrorProveedor.RESPUESTA_INVALIDA)
    texto = _FENCE.sub("", contenido.strip())
    try:
        datos = json.loads(texto)
    except ValueError:
        inicio, fin = texto.find("{"), texto.rfind("}")
        if inicio == -1 or fin <= inicio:
            raise ErrorProveedor(ErrorProveedor.RESPUESTA_INVALIDA) from None
        try:
            datos = json.loads(texto[inicio : fin + 1])
        except ValueError:
            raise ErrorProveedor(ErrorProveedor.RESPUESTA_INVALIDA) from None
    if not isinstance(datos, dict):
        raise ErrorProveedor(ErrorProveedor.RESPUESTA_INVALIDA)
    return datos


def validar_ocr(datos) -> dict:
    """Reduce la respuesta de `ocr` a {"texto": str, "lineas": [str]}; cualquier otra forma es inválida."""
    if not isinstance(datos, dict) or not isinstance(datos.get("texto", ""), str):
        raise ErrorProveedor(ErrorProveedor.RESPUESTA_INVALIDA)
    texto = datos.get("texto", "")
    lineas = datos.get("lineas")
    if lineas is None:
        lineas = texto.splitlines()
    if not isinstance(lineas, list) or not all(isinstance(linea, str) for linea in lineas):
        raise ErrorProveedor(ErrorProveedor.RESPUESTA_INVALIDA)
    if not texto and lineas:
        texto = "\n".join(lineas)
    return {"texto": texto, "lineas": [linea.strip() for linea in lineas if linea.strip()]}


VALIDADORES = {"ocr": validar_ocr}


def validar_respuesta(datos: dict, operaciones: list[str]) -> dict:
    """Comprueba que estén todas las operaciones pedidas y las reduce a lo que se guarda."""
    return {op: VALIDADORES[op](datos.get(op)) for op in operaciones}
