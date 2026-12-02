from rest_framework import serializers


class AnalisisImagenSerializer(serializers.Serializer):
    imagen = serializers.FileField(required=False)
    image = serializers.FileField(required=False)
    file = serializers.FileField(required=False)

    def validate(self, datos):
        archivo = datos.get("imagen") or datos.get("image") or datos.get("file")
        if archivo is None:
            raise serializers.ValidationError({"imagen": "Adjunta una imagen JPG, JPEG o PNG."})
        datos["archivo"] = archivo
        return datos
