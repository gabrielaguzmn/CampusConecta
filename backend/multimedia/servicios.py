"""Video del evento (MEDIA-1) y clasificación en segundo plano (MEDIA-2)."""

import logging
import threading
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import connections, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException

from eventos.sugerencias import categorias_sugeribles, interpretar_respuesta
from multimedia import validacion
from multimedia.almacenamiento import almacenamiento
from multimedia.clasificador import clasificador
from multimedia.fotogramas import extraer_fotogramas
from multimedia.models import VideoEvento

registro = logging.getLogger(__name__)


class AlmacenamientoNoDisponible(APIException):
    status_code = 503
    default_detail = "El almacenamiento de videos no está disponible. Intenta de nuevo más tarde."
    default_code = "almacenamiento_no_disponible"


def _eliminar_objeto(nombre):
    """El borrado del archivo es de mejor esfuerzo: si falla no debe deshacer lo que ya se confirmó en la base."""
    try:
        almacenamiento().eliminar(nombre)
    except Exception:
        registro.exception("No se pudo eliminar el video %s del almacenamiento.", nombre)


def reemplazar_video(evento, archivo):
    """MEDIA-1 · CA-1 y CA-3. Guarda el archivo (ya validado con `validacion.validar_video`), deja el video en
    «pendiente» y programa su análisis cuando la transacción se confirme. Si el evento ya tenía video lo reemplaza:
    se descarta la sugerencia anterior (MEDIA-2 · CA-6) y se borra el archivo viejo. Va dentro de una transacción."""
    ext = validacion.extension(archivo)
    tipo = validacion.FORMATOS[ext][0]
    nombre = f"videos/evento-{evento.pk}/{uuid.uuid4().hex}.{ext}"
    try:
        almacenamiento().subir(archivo, nombre, tipo)
    except Exception:
        registro.exception("No se pudo guardar el video del evento %s.", evento.pk)
        raise AlmacenamientoNoDisponible()
    video = VideoEvento.objects.filter(evento=evento).first() or VideoEvento(evento=evento)
    archivo_previo = video.archivo
    try:
        video.archivo, video.tipo_contenido = nombre, tipo
        video.estado, video.tipo_actividad, video.confianza = VideoEvento.PENDIENTE, None, None
        video.detalle_analisis = {}
        video.token, video.subido_en = uuid.uuid4(), timezone.now()
        video.save()
    except Exception:
        _eliminar_objeto(nombre)
        raise
    if archivo_previo:
        transaction.on_commit(lambda: _eliminar_objeto(archivo_previo))
    transaction.on_commit(lambda: lanzar_analisis(video.pk, video.token))
    return video


def quitar_video(evento):
    """MEDIA-1 · CA-3: quita el video del evento (no falla si no tenía)."""
    video = VideoEvento.objects.filter(evento=evento).first()
    if video is None:
        return
    nombre = video.archivo
    video.delete()
    transaction.on_commit(lambda: _eliminar_objeto(nombre))


def eliminar_con_evento(evento):
    """MEDIA-1 · CA-6: cuando el evento se elimina, su video se retira también (fila y archivo)."""
    quitar_video(evento)


# --- Análisis en segundo plano (MEDIA-2) ---


def lanzar_analisis(video_id, token):
    """Corre el análisis en un hilo de este proceso (sin infraestructura nueva) para no bloquear la publicación. Si el
    proceso se reinicia con un análisis en curso, `marcar_vencido` lo cierra como «error» al consultarlo."""
    if not settings.VIDEO["ANALISIS_EN_HILO"]:
        analizar(video_id, token)
        return

    def correr():
        try:
            analizar(video_id, token)
        finally:
            connections.close_all()  # el hilo abrió su propia conexión a la base

    threading.Thread(target=correr, name=f"analisis-video-{video_id}", daemon=True).start()


def analizar(video_id, token):
    """Clasifica el video una sola vez. Solo actúa si el video sigue «pendiente» y es el mismo que se subió: si se
    reemplazó, se quitó o ya se analizó, no hace nada. El resultado también se guarda solo si el token sigue vigente,
    así el análisis de un video reemplazado nunca pisa al del nuevo (MEDIA-2 · CA-6)."""
    iniciado = VideoEvento.objects.filter(pk=video_id, token=token, estado=VideoEvento.PENDIENTE).update(
        estado=VideoEvento.PROCESANDO
    )
    if not iniciado:
        return
    video = VideoEvento.objects.get(pk=video_id)
    vigente = VideoEvento.objects.filter(pk=video_id, token=token, estado=VideoEvento.PROCESANDO)
    try:
        fotogramas = extraer_fotogramas(almacenamiento().ruta(video.archivo))
        categorias = categorias_sugeribles()
        respuesta = clasificador().clasificar(fotogramas, categorias) if categorias else {}
        # Las categorías activas se consultan de nuevo: una desactivada mientras se analizaba no se sugiere (CA-7).
        sugerencia = interpretar_respuesta(respuesta, categorias_sugeribles(), settings.VIDEO["CONFIANZA_MINIMA"])
    except Exception:
        registro.exception("Falló el análisis del video %s.", video_id)
        vigente.update(estado=VideoEvento.ERROR)
        return
    # Sin sugerencia (resultado no concluyente) el video queda «listo» con tipo_actividad y confianza en null.
    vigente.update(
        estado=VideoEvento.LISTO,
        tipo_actividad=sugerencia.categoria if sugerencia else None,
        confianza=sugerencia.confianza if sugerencia else None,
        detalle_analisis={"modelo": settings.GROQ_MODEL, "fotogramas": len(fotogramas), "respuesta": respuesta},
    )


def marcar_vencido(video):
    """Un análisis que lleva más del tiempo máximo (p. ej. porque el proceso se reinició y el hilo murió) se cierra como
    «error» para que el frontend deje de esperar. Cada video se analiza una sola vez: no se reintenta."""
    if video.estado not in (VideoEvento.PENDIENTE, VideoEvento.PROCESANDO):
        return
    limite = timedelta(seconds=settings.VIDEO["ANALISIS_TIMEOUT_SEGUNDOS"] + 60)
    if timezone.now() - video.subido_en > limite:
        cerrado = VideoEvento.objects.filter(pk=video.pk, token=video.token, estado=video.estado).update(
            estado=VideoEvento.ERROR
        )
        if cerrado:
            video.estado = VideoEvento.ERROR
