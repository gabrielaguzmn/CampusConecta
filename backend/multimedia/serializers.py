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
    """MEDIA-1 y MEDIA-2: video del evento y categoría que sugiere su análisis."""

    url = serializers.SerializerMethodField()
    # MEDIA-2 · CA-1: la sugerencia es una categoría del catálogo. En el modelo se guarda en `tipo_actividad`.
    categoria_sugerida = serializers.SerializerMethodField()

    class Meta:
        model = VideoEvento
        fields = ["url", "estado", "categoria_sugerida", "confianza"]
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.URI)
    def get_url(self, video):
        return almacenamiento().url(video.archivo, self.context.get("request"))

    # Se referencia el esquema «Categoria» en vez de importar CategoriaSerializer, porque eventos.serializers
    # importa este módulo (la importación sería circular).
    @extend_schema_field(
        {
            "allOf": [{"$ref": "#/components/schemas/Categoria"}],
            "nullable": True,
            "description": "Categoría activa del catálogo que sugiere el análisis del video. Es null mientras el "
            "estado no sea `listo` y también si el análisis no fue concluyente. Nunca se asigna sola al evento "
            "(MEDIA-2).",
        }
    )
    def get_categoria_sugerida(self, video):
        from eventos.serializers import CategoriaSerializer

        # MEDIA-2 · CA-7: una categoría desactivada nunca se muestra como sugerencia.
        categoria = video.tipo_actividad
        return CategoriaSerializer(categoria).data if categoria is not None and categoria.activa else None


class VideoPrevioSerializer(VideoEventoSerializer):
    """MEDIA-2 · CA-2 y CA-3: video subido al crear un evento, antes de publicarlo. Su `id` se envía al crear el
    evento (campo `video`) para asociarlo."""

    class Meta(VideoEventoSerializer.Meta):
        fields = ["id", "url", "estado", "categoria_sugerida", "confianza"]
        read_only_fields = fields
