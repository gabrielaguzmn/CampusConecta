from django.db import models
from django.utils import timezone


class AnalisisVisual(models.Model):
    PENDIENTE = "PENDING"
    PROCESANDO = "PROCESSING"
    COMPLETADO = "COMPLETED"
    SIN_SUGERENCIA = "NO_SUGGESTION"
    FALLIDO = "FAILED"

    sha256 = models.CharField(max_length=64)
    tipo_archivo = models.CharField(max_length=10)
    estado = models.CharField(max_length=20, default=PENDIENTE)
    categoria = models.ForeignKey(
        "eventos.Categoria",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    confianza = models.FloatField(null=True, blank=True)
    respuesta_normalizada = models.JSONField(default=dict, blank=True)
    proveedor = models.CharField(max_length=30, blank=True)
    modelo = models.CharField(max_length=100, blank=True)
    clasificador_version = models.CharField(max_length=30, blank=True)
    mapeo_version = models.CharField(max_length=30, blank=True)
    mensaje = models.TextField(blank=True)
    creado_en = models.DateTimeField(default=timezone.now)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=[
                    "sha256",
                    "tipo_archivo",
                    "clasificador_version",
                    "mapeo_version",
                ],
                name="vision_unico_contenido_version",
            )
        ]
        indexes = [
            models.Index(fields=["sha256", "tipo_archivo"], name="vision_anal_sha256_03bcfa_idx"),
        ]
