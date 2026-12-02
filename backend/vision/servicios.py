import hashlib
import logging
import io

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from PIL import Image
from rest_framework.exceptions import ValidationError

from eventos.sugerencias import categorias_sugeribles, interpretar_respuesta
from multimedia.errores import ErrorAnalisis
from multimedia.fotogramas import extraer_fotogramas
from vision.adaptadores import AdaptadorGroq, AdaptadorOpenRouter
from vision.models import AnalisisVisual
from vision.models import AnalisisIA
from vision.proveedores import ErrorProveedor, RespuestaNoConcluyente, analizar
from django.utils import timezone

NIVELES = ("UNKNOWN", "VERY_UNLIKELY", "UNLIKELY", "POSSIBLE", "LIKELY", "VERY_LIKELY")
_CATEGORIAS_MODERACION = ("adult", "spoof", "medical", "violence", "racy")


class ImagenInvalida(Exception):
    """Imagen que no cumple el formato o límites aceptados por los flujos de visión."""


def analizar_moderacion(archivo):
    """Flujo de moderación existente, conservado junto a la sugerencia de categoría."""
    try:
        contenido = procesar_imagen(archivo)
    except ValidationError as error:
        detalle = error.detail.get("imagen", ["La imagen no es válida."])
        raise ImagenInvalida(str(detalle[0])) from error
    huella = huella_sha256(contenido)
    version = f"groq:{settings.GROQ_MODEL}|openrouter:{settings.OPENROUTER_MODEL}|prompt:{settings.VISION['PROMPT_VERSION']}"
    with transaction.atomic():
        registro_ia, _ = AnalisisIA.objects.get_or_create(huella=huella, operacion=AnalisisIA.MODERACION, version_modelo=version)
        if registro_ia.estado == AnalisisIA.COMPLETADO:
            return huella, registro_ia
        registro_ia.estado, registro_ia.intentos = AnalisisIA.EN_PROCESO, registro_ia.intentos + 1
        registro_ia.save(update_fields=["estado", "intentos"])
        prompt = "Devuelve JSON con adult, spoof, medical, violence y racy; cada valor debe ser UNKNOWN, VERY_UNLIKELY, UNLIKELY, POSSIBLE, LIKELY o VERY_LIKELY."
        try:
            resultado, proveedor, _modelo = analizar(contenido, "image/jpeg", prompt)
            if set(resultado) != set(_CATEGORIAS_MODERACION) or any(resultado[k] not in NIVELES for k in _CATEGORIAS_MODERACION):
                raise RespuestaNoConcluyente("resultado_invalido")
            registro_ia.estado, registro_ia.resultado, registro_ia.proveedor = AnalisisIA.COMPLETADO, resultado, proveedor
            registro_ia.codigo_error = ""
        except (ErrorProveedor, RespuestaNoConcluyente) as error:
            registro_ia.estado, registro_ia.codigo_error = AnalisisIA.ERROR, getattr(error, "codigo", str(error))[:40]
        registro_ia.completado_en = timezone.now()
        registro_ia.save()
        return huella, registro_ia


def requiere_retencion(resultado):
    orden = {nivel: indice for indice, nivel in enumerate(NIVELES)}
    return any(orden[resultado[categoria]] >= orden[settings.VISION[clave]] for categoria, clave in (("adult", "UMBRAL_ADULTO"), ("violence", "UMBRAL_VIOLENCIA"), ("racy", "UMBRAL_SUGERENTE")))

registro = logging.getLogger(__name__)


def huella_sha256(contenido):
    return hashlib.sha256(contenido).hexdigest()


def procesar_imagen(archivo):
    if archivo.size == 0:
        raise ValidationError({"imagen": ["El archivo está vacío."]})
    if archivo.size > settings.VISION["MAX_BYTES"]:
        raise ValidationError({"imagen": [f"La imagen debe pesar {settings.VISION['MAX_BYTES'] // 1024 // 1024} MB como máximo."]})
    archivo.seek(0)
    contenido = archivo.read()
    archivo.seek(0)
    try:
        imagen = Image.open(io.BytesIO(contenido))
        imagen.verify()
    except Exception:
        raise ValidationError({"imagen": ["La imagen no es válida."]})
    formato = None
    try:
        with Image.open(io.BytesIO(contenido)) as imagen_real:
            formato = (imagen_real.format or "").upper()
    except Exception:
        formato = None
    if formato not in {"JPEG", "PNG"}:
        raise ValidationError({"imagen": ["La imagen debe ser JPG, JPEG o PNG."]})
    return contenido


def versiones():
    return (
        settings.VISION["CLASIFICADOR_VERSION"],
        settings.VISION["MAPEO_VERSION"],
    )


def modelo_respuesta(respuesta, tipo_archivo, sha256):
    clasificador_version, mapeo_version = versiones()
    try:
        analisis = AnalisisVisual.objects.select_for_update().get(
            sha256=sha256,
            tipo_archivo=tipo_archivo,
            clasificador_version=clasificador_version,
            mapeo_version=mapeo_version,
        )
    except AnalisisVisual.DoesNotExist:
        analisis = None
    if analisis is not None:
        if analisis.estado == AnalisisVisual.COMPLETADO:
            return respuesta_analisis(analisis)
        if analisis.estado in {AnalisisVisual.PROCESANDO, AnalisisVisual.PENDIENTE}:
            return respuesta_analisis(analisis)
    return None


def respuesta_analisis(analisis):
    categoria = analisis.categoria
    if categoria is not None and not categoria.activa:
        categoria = None
    disponible = analisis.estado == AnalisisVisual.COMPLETADO and categoria is not None
    if disponible:
        return {
            "status": AnalisisVisual.COMPLETADO,
            "suggestion_available": True,
            "media_type": analisis.tipo_archivo,
            "suggested_category": {"id": categoria.pk, "name": categoria.nombre},
            "confidence": analisis.confianza,
        }
    if analisis.estado == AnalisisVisual.SIN_SUGERENCIA:
        return {
            "status": AnalisisVisual.SIN_SUGERENCIA,
            "suggestion_available": False,
            "media_type": analisis.tipo_archivo,
            "suggested_category": None,
            "confidence": None,
            "message": "No se encontró una categoría suficientemente confiable.",
        }
    if analisis.estado == AnalisisVisual.FALLIDO:
        return {
            "status": AnalisisVisual.FALLIDO,
            "suggestion_available": False,
            "media_type": analisis.tipo_archivo,
            "suggested_category": None,
            "confidence": None,
            "message": "El servicio de análisis no está disponible. Puedes seleccionar una categoría manualmente.",
        }
    return {
        "status": analisis.estado,
        "suggestion_available": False,
        "media_type": analisis.tipo_archivo,
        "suggested_category": None,
        "confidence": None,
    }


@transaction.atomic
def analizar_imagen(archivo):
    contenido = procesar_imagen(archivo)
    sha256 = huella_sha256(contenido)
    clasificador_version, mapeo_version = versiones()

    analisis = AnalisisVisual.objects.select_for_update().filter(
        sha256=sha256,
        tipo_archivo="image",
        clasificador_version=clasificador_version,
        mapeo_version=mapeo_version,
    ).first()
    if analisis is not None:
        return respuesta_analisis(analisis)

    analisis = AnalisisVisual.objects.create(
        sha256=sha256,
        tipo_archivo="image",
        estado=AnalisisVisual.PROCESANDO,
        clasificador_version=clasificador_version,
        mapeo_version=mapeo_version,
    )
    imagenes = [normalizar_imagen(contenido)]
    categorias = categorias_sugeribles()
    respuesta = None
    proveedor = None
    modelo = None

    proveedores = [AdaptadorGroq()]
    if settings.OPENROUTER_API_KEY:
        proveedores.append(AdaptadorOpenRouter())

    try:
        if not categorias:
            respuesta = {}
        else:
            for adaptador in proveedores:
                try:
                    respuesta = adaptador.clasificar(imagenes, categorias)
                    proveedor = adaptador.nombre
                    modelo = settings.GROQ_MODEL if proveedor == "groq" else settings.OPENROUTER_MODEL
                    break
                except ErrorAnalisis as error:
                    registro.warning("El proveedor %s no pudo analizar la imagen: %s", adaptador.nombre, error)
    except Exception:
        registro.exception("Fallo inesperado al analizar una imagen")
        respuesta = None

    if respuesta is None:
        analisis.estado = AnalisisVisual.FALLIDO
        analisis.mensaje = "El servicio de análisis no está disponible."
        analisis.proveedor = proveedor or ""
        analisis.modelo = modelo or ""
        analisis.save(update_fields=["estado", "mensaje", "proveedor", "modelo", "actualizado_en"])
        return respuesta_analisis(analisis)

    sugerencia = interpretar_respuesta(
        respuesta,
        categorias_sugeribles(),
        settings.VISION["CONFIANZA_MINIMA"],
    )
    if sugerencia is None:
        analisis.estado = AnalisisVisual.SIN_SUGERENCIA
        analisis.respuesta_normalizada = respuesta
        analisis.proveedor = proveedor or ""
        analisis.modelo = modelo or ""
        analisis.save(update_fields=["estado", "respuesta_normalizada", "proveedor", "modelo", "actualizado_en"])
    else:
        analisis.estado = AnalisisVisual.COMPLETADO
        analisis.categoria = sugerencia.categoria
        analisis.confianza = sugerencia.confianza
        analisis.respuesta_normalizada = respuesta
        analisis.proveedor = proveedor or ""
        analisis.modelo = modelo or ""
        analisis.save(update_fields=[
            "estado", "categoria", "confianza", "respuesta_normalizada", "proveedor", "modelo", "actualizado_en"
        ])
    return respuesta_analisis(analisis)


def normalizar_imagen(contenido):
    with Image.open(io.BytesIO(contenido)) as imagen:
        rgb = imagen.convert("RGB")
        maximo = settings.VISION["LADO_MAXIMO"]
        escala = min(1, maximo / max(rgb.size))
        if escala < 1:
            rgb = rgb.resize((round(rgb.width * escala), round(rgb.height * escala)))
        salida = io.BytesIO()
        rgb.save(salida, format="JPEG", quality=settings.VISION["CALIDAD_JPEG"])
        return salida.getvalue()
