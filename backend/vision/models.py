from django.db import models


class AnalisisIA(models.Model):
    MODERACION = "moderacion"
    ETIQUETAS = "etiquetas"
    OCR = "ocr"
    ETIQUETAS_VIDEO = "etiquetas_video"
    OPERACIONES = [
        (MODERACION, "Moderación de imagen"),
        (ETIQUETAS, "Etiquetas de imagen"),
        (OCR, "OCR"),
        (ETIQUETAS_VIDEO, "Etiquetas de video"),
    ]

    PENDIENTE = "pendiente"
    EN_PROCESO = "en_proceso"
    COMPLETADO = "completado"
    ERROR = "error"
    ESTADOS = [
        (PENDIENTE, "Pendiente"),
        (EN_PROCESO, "En proceso"),
        (COMPLETADO, "Completado"),
        (ERROR, "Error"),
    ]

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
        constraints = [
            models.UniqueConstraint(
                fields=["huella", "operacion", "version_modelo"],
                name="analisis_unico_por_version",
            ),
        ]

    def __str__(self):
        return f"{self.operacion} {self.huella[:12]} ({self.estado})"