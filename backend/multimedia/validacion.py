"""MEDIA-1 · CA-2: formato, tamaño y duración del video. Los límites vienen de settings.VIDEO (propuesta: MP4, WebM o MOV,
50 MB y 60 segundos). El contenido se abre de verdad con PyAV: la extensión sola no basta."""

import os

import av
from django.conf import settings
from rest_framework.exceptions import ValidationError

# Extensión → (tipo de contenido, nombre del contenedor que reporta FFmpeg).
FORMATOS = {
    "mp4": ("video/mp4", "mov,mp4,m4a,3gp,3g2,mj2"),
    "mov": ("video/quicktime", "mov,mp4,m4a,3gp,3g2,mj2"),
    "webm": ("video/webm", "matroska,webm"),
}
MENSAJE_FORMATO = "El video debe ser MP4, WebM o MOV."
# El frontend mide la duración con el navegador y deja pasar hasta 0,5 s de margen; aquí se hace igual.
MARGEN_SEGUNDOS = 0.5


def extension(archivo):
    return os.path.splitext(archivo.name or "")[1].lstrip(".").lower()


def duracion_en_segundos(contenedor, limite):
    """Duración declarada por el contenedor. Algunos WebM (grabados en el navegador) no la traen: entonces se recorren
    los paquetes de video, sin decodificarlos, hasta superar el límite o llegar al final."""
    if contenedor.duration:
        return contenedor.duration / av.time_base
    flujo = contenedor.streams.video[0]
    fin = 0.0
    for paquete in contenedor.demux(flujo):
        if paquete.pts is None:
            continue
        fin = max(fin, float((paquete.pts + (paquete.duration or 0)) * paquete.time_base))
        if fin > limite:
            break
    return fin


def validar_video(archivo):
    """Devuelve (extensión, tipo de contenido) o lanza ValidationError con el motivo del rechazo."""
    limites = settings.VIDEO
    ext = extension(archivo)
    if ext not in FORMATOS:
        raise ValidationError(MENSAJE_FORMATO)
    if archivo.size == 0:
        raise ValidationError("El archivo está vacío.")
    if archivo.size > limites["MAX_BYTES"]:
        raise ValidationError(f"El video debe pesar {limites['MAX_BYTES'] // (1024 * 1024)} MB como máximo.")
    tipo, nombre_contenedor = FORMATOS[ext]
    archivo.seek(0)
    try:
        with av.open(archivo) as contenedor:
            if nombre_contenedor != contenedor.format.name or not contenedor.streams.video:
                raise ValidationError(f"El archivo no es un video {ext.upper()} válido.")
            segundos = duracion_en_segundos(contenedor, limites["MAX_SEGUNDOS"] + MARGEN_SEGUNDOS)
    except av.FFmpegError:
        raise ValidationError(f"No se pudo leer el video. Usa un archivo {ext.upper()} válido.")
    finally:
        archivo.seek(0)
    if segundos <= 0:
        raise ValidationError("No se pudo determinar la duración del video.")
    if segundos > limites["MAX_SEGUNDOS"] + MARGEN_SEGUNDOS:
        raise ValidationError(f"El video debe durar {limites['MAX_SEGUNDOS']} segundos como máximo.")
    return ext, tipo
