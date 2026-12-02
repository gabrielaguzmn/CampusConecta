from rest_framework import serializers


class AnalisisImagenSerializer(serializers.Serializer):
    imagen = serializers.FileField(required=False)
    image = serializers.FileField(required=False)
    file = serializers.FileField(required=False)
    operaciones = serializers.ListField(
        child=serializers.CharField(),
        required=False,
        default=["ocr"],
    )

    def validate(self, datos):
        archivo = datos.get("imagen") or datos.get("image") or datos.get("file")
        if archivo is None:
            raise serializers.ValidationError({"imagen": "Adjunta una imagen JPG, JPEG o PNG."})
        operaciones = datos["operaciones"]
        no_soportadas = [operacion for operacion in operaciones if operacion != "ocr"]
        if no_soportadas:
            raise serializers.ValidationError({"operaciones": "Solo se admite la operación ocr."})
        datos["archivo"] = archivo
        return datos
