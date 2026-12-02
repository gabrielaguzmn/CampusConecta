import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class VideoEvento(models.Model):
    """MEDIA-1: el video corto opcional de un evento (uno por evento). MEDIA-2: resultado de su clasificación.

    Al crear un evento, el video se sube y se analiza ANTES de publicarlo, para sugerir la categoría mientras se llena
    el formulario (MEDIA-2 · CA-2 y CA-3): en ese lapso no tiene `evento` y lo identifica su `creador`. Al publicar, el
    evento lo toma; los que nunca se asocian los borra el comando `limpiar_videos_huerfanos`."""

    PENDIENTE = "pendiente"
    PROCESANDO = "procesando"
    LISTO = "listo"
    ERROR = "error"
    ESTADOS = [
        (PENDIENTE, "Pendiente"),
        (PROCESANDO, "Procesando"),
        (LISTO, "Listo"),
        (ERROR, "Error"),
    ]

    evento = models.OneToOneField(
        "eventos.Evento", on_delete=models.CASCADE, related_name="video", null=True, blank=True
    )
    # Quien lo subió: solo esa persona lo consulta o lo asocia a su evento mientras no tiene evento.
    creador = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+", null=True, blank=True
    )
    archivo = models.CharField(max_length=255)
    tipo_contenido = models.CharField(max_length=50)
    # El análisis es asíncrono: pendiente → procesando → listo (con o sin sugerencia) o error.
    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE)
    # MEDIA-2: categoría sugerida (siempre activa al generarse). La IA solo sugiere: nunca se asigna al evento.
    tipo_actividad = models.ForeignKey(
        "eventos.Categoria",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    confianza = models.FloatField(null=True, blank=True)
    # Lo que respondió el modelo (modelo usado, fotogramas enviados y su JSON), para auditar las sugerencias.
    detalle_analisis = models.JSONField(default=dict, blank=True)
    # Identifica cada subida: si el video se reemplaza o se quita, el resultado de un análisis anterior se descarta.
    token = models.UUIDField(default=uuid.uuid4, editable=False)
    subido_en = models.DateTimeField(default=timezone.now)

    def __str__(self):
        return f"Video del evento {self.evento_id} ({self.estado})"
