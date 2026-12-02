"""Análisis común de imágenes: validación, SHA-256, caché y decisión de moderación."""

import hashlib
import logging
from io import BytesIO

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from vision.models import AnalisisIA
from vision.proveedores import ErrorProveedor, RespuestaNoConcluyente, analizar

registro = logging.getLogger(__name__)

NIVELES = ("UNKNOWN", "VERY_UNLIKELY", "UNLIKELY", "POSSIBLE", "LIKELY", "VERY_LIKELY")
CATEGORIAS = ("adult", "spoof", "medical", "violence", "racy")


class ImagenInvalida(Exception):
    pass


def _contenido_y_formato(archivo):
    if archivo.size > 5 * 1024 * 1024:
        raise ImagenInvalida("La imagen no puede superar 5 MB.")
    archivo.seek(0)
    contenido = archivo.read()
    archivo.seek(0)
    try:
        imagen = Image.open(BytesIO(contenido))
        formato = imagen.format
        imagen.verify()
    except (UnidentifiedImageError, OSError, ValueError):
        raise ImagenInvalida("La imagen debe ser un archivo JPG o PNG válido.")
    if formato not in ("JPEG", "PNG"):
        raise ImagenInvalida("La imagen debe ser JPG o PNG.")
    return contenido, "image/jpeg" if formato == "JPEG" else "image/png"


def _version_pipeline():
    return (
        f"groq:{settings.GROQ_MODEL}|openrouter:{settings.OPENROUTER_MODEL}|"
        f"prompt:{settings.VISION['PROMPT_VERSION']}"
    )


def _prompt_moderacion():
    return (
        "Analiza únicamente el contenido visual de esta imagen para moderación de eventos. "
        "Devuelve exclusivamente un objeto JSON con exactamente las claves adult, spoof, medical, violence y racy. "
        "Cada valor debe ser uno de UNKNOWN, VERY_UNLIKELY, UNLIKELY, POSSIBLE, LIKELY o VERY_LIKELY. "
        "No incluyas explicaciones, texto adicional ni otras claves. No decidas acciones administrativas."
    )


def _validar_resultado(resultado):
    if set(resultado) != set(CATEGORIAS):
        raise RespuestaNoConcluyente("categorias_invalidas")
    if any(not isinstance(resultado[categoria], str) or resultado[categoria] not in NIVELES for categoria in CATEGORIAS):
        raise RespuestaNoConcluyente("nivel_invalido")
    return {categoria: resultado[categoria] for categoria in CATEGORIAS}


def _guardar_error(analisis, codigo):
    analisis.estado = AnalisisIA.ERROR
    analisis.codigo_error = codigo[:80]
    analisis.completado_en = timezone.now()
    analisis.save(update_fields=["estado", "codigo_error", "completado_en", "intentos"])


def analizar_moderacion(archivo):
    contenido, mime = _contenido_y_formato(archivo)
    huella = hashlib.sha256(contenido).hexdigest()
    version = _version_pipeline()

    with transaction.atomic():
        analisis, _ = AnalisisIA.objects.get_or_create(
            huella=huella,
            operacion=AnalisisIA.MODERACION,
            version_modelo=version,
            defaults={"estado": AnalisisIA.PENDIENTE},
        )
        analisis = AnalisisIA.objects.select_for_update().get(pk=analisis.pk)
        if analisis.estado == AnalisisIA.COMPLETADO:
            return huella, analisis

        analisis.estado = AnalisisIA.EN_PROCESO
        analisis.codigo_error = ""
        analisis.completado_en = None
        analisis.intentos += 1
        analisis.save(update_fields=["estado", "codigo_error", "completado_en", "intentos"])
        try:
            respuesta, proveedor, modelo = analizar(contenido, mime, _prompt_moderacion())
            resultado = _validar_resultado(respuesta)
        except RespuestaNoConcluyente as error:
            _guardar_error(analisis, str(error))
            return huella, analisis
        except ErrorProveedor as error:
            _guardar_error(analisis, error.codigo)
            registro.warning("El análisis de moderación terminó sin verificación confiable: %s.", error.codigo)
            return huella, analisis

        if any(nivel == "UNKNOWN" for nivel in resultado.values()):
            analisis.proveedor = proveedor
            analisis.resultado = resultado
            analisis.estado = AnalisisIA.ERROR
            analisis.codigo_error = "resultado_no_concluyente"
            analisis.completado_en = timezone.now()
            analisis.save(
                update_fields=["proveedor", "resultado", "estado", "codigo_error", "completado_en", "intentos"]
            )
            return huella, analisis

        analisis.proveedor = proveedor
        analisis.resultado = resultado
        analisis.estado = AnalisisIA.COMPLETADO
        analisis.codigo_error = ""
        analisis.completado_en = timezone.now()
        analisis.save(
            update_fields=["proveedor", "resultado", "estado", "codigo_error", "completado_en", "intentos"]
        )
        return huella, analisis


def requiere_retencion(resultado):
    orden = {nivel: indice for indice, nivel in enumerate(NIVELES)}
    return any(
        orden[resultado[categoria]] >= orden[settings.VISION[clave]]
        for categoria, clave in (
            ("adult", "UMBRAL_ADULTO"),
            ("violence", "UMBRAL_VIOLENCIA"),
            ("racy", "UMBRAL_SUGERENTE"),
        )
    )

