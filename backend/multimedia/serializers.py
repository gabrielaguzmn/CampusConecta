from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from multimedia import validacion
from multimedia.almacenamiento import almacenamiento
from multimedia.models import VideoEvento


class VideoSerializer(serializers.Serializer):
    # Cuerpo de PUT eventos/{id}/video/: el archivo se valida (formato, tamaño y duración) al guardarlo.
    # El archivo vacío lo rechaza `validar_video`, con un mensaje propio.
    video = serializers.FileField(allow_empty_file=True)

    def validate_video(self, archivo):
        validacion.validar_video(archivo)  # MEDIA-1 · CA-2: el rechazo sale como {"video": ["motivo"]}
        return archivo


class VideoEventoSerializer(serializers.ModelSerializer):
    """MVP3: video del evento y resultado de la clasificación del tipo de actividad."""

    url = serializers.SerializerMethodField()
    tipo_actividad = serializers.SerializerMethodField()

    class Meta:
        model = VideoEvento
        fields = ["url", "estado", "tipo_actividad", "confianza"]
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.URI)
    def get_url(self, video):
        return almacenamiento().url(video.archivo, self.context.get("request"))

    @extend_schema_field(
        serializers.CharField(
            allow_null=True,
            help_text="Nombre legible del tipo de actividad (p. ej. «Taller»). Es null mientras el estado no sea "
            "`listo` y también si la clasificación no fue concluyente.",
        )
    )
    def get_tipo_actividad(self, video):
        # MEDIA-2 · CA-7: una categoría desactivada nunca se muestra como sugerencia.
        categoria = video.tipo_actividad
        return categoria.nombre if categoria is not None and categoria.activa else None
