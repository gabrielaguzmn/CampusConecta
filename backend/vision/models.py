from django.db import models
from django.utils import timezone


class AnalisisIA(models.Model):
    MODERACION = "moderacion"
    ETIQUETAS = "etiquetas"
    OCR = "ocr"
    ETIQUETAS_VIDEO = "etiquetas_video"
    OPERACIONES = [(MODERACION, "Moderación de imagen"), (ETIQUETAS, "Etiquetas de imagen"), (OCR, "OCR"), (ETIQUETAS_VIDEO, "Etiquetas de video")]
    PENDIENTE, EN_PROCESO, COMPLETADO, ERROR = "pendiente", "en_proceso", "completado", "error"
    ESTADOS = [(PENDIENTE, "Pendiente"), (EN_PROCESO, "En proceso"), (COMPLETADO, "Completado"), (ERROR, "Error")]
    huella = models.CharField(max_length=64)
    operacion = models.CharField(max_length=20, choices=OPERACIONES)
    version_modelo = models.CharField(max_length=200)
    proveedor = models.CharField(max_length=40, blank=True, default="")
    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE)
    resultado = models.JSONField(null=True, blank=True)
    codigo_error = models.CharField(max_length=40, blank=True)
    intentos = models.PositiveSmallIntegerField(default=0)
    creado_en = models.DateTimeField(auto_now_add=True)
    completado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-creado_en", "-pk"]
        constraints = [models.UniqueConstraint(fields=["huella", "operacion", "version_modelo"], name="analisis_unico_por_version")]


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
