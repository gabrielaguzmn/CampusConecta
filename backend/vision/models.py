from django.db import models


class AnalisisIA(models.Model):
    """Resultado de analizar una imagen con un modelo externo (C3, arquitectura A).

    Guarda solo lo crudo y reducido (p. ej. el texto OCR); lo interpretado se deriva al leer, para poder ajustar
    las reglas sin volver a gastar cuota. La huella SHA-256 de los bytes exactos permite reutilizar el análisis."""

    OCR = "ocr"
    MODERACION = "moderacion"
    ETIQUETAS = "etiquetas"
    ETIQUETAS_VIDEO = "etiquetas_video"
    # Solo `ocr` se implementa en CREATE-1; las demás quedan previstas para MOD-1/2, CREATE-2 y MEDIA-1/2.
    OPERACIONES = [
        (OCR, "Texto del afiche (OCR)"),
        (MODERACION, "Moderación de imagen"),
        (ETIQUETAS, "Etiquetas de imagen"),
        (ETIQUETAS_VIDEO, "Etiquetas de video"),
    ]

    PENDIENTE = "pendiente"
    EN_PROCESO = "en_proceso"
    COMPLETADO = "completado"
    ERROR = "error"
    ESTADOS = [(PENDIENTE, "Pendiente"), (EN_PROCESO, "En proceso"), (COMPLETADO, "Completado"), (ERROR, "Error")]

    huella = models.CharField(max_length=64)
    operacion = models.CharField(max_length=20, choices=OPERACIONES)
    # Proveedor y modelo, p. ej. "groq:<modelo>"; si cambia el modelo configurado, se vuelve a analizar.
    proveedor = models.CharField(max_length=50)
    version_modelo = models.CharField(max_length=200)
    estado = models.CharField(max_length=12, choices=ESTADOS, default=PENDIENTE)
    resultado = models.JSONField(null=True, blank=True)
    codigo_error = models.CharField(max_length=40, blank=True)
    intentos = models.PositiveIntegerField(default=0)
    creado_en = models.DateTimeField(auto_now_add=True)
    completado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["huella", "operacion", "version_modelo"], name="analisis_unico_por_version"),
        ]

    def __str__(self):
        return f"{self.operacion} {self.huella[:12]} ({self.version_modelo}, {self.estado})"
