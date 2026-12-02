from rest_framework import serializers
from vision.interpretadores.afiche import CONFIANZAS, ESTADOS_SUGERENCIA
from vision.models import AnalisisIA


class AnalisisImagenEntradaSerializer(serializers.Serializer):
    imagen = serializers.FileField()
    operaciones = serializers.ListField(
        child=serializers.ChoiceField(choices=[AnalisisIA.OCR]), required=False, allow_empty=False
    )


class SugerenciaBaseSerializer(serializers.Serializer):
    confianza = serializers.ChoiceField(choices=CONFIANZAS, required=False)
    estado = serializers.ChoiceField(choices=ESTADOS_SUGERENCIA, required=False)


class SugerenciaTextoSerializer(SugerenciaBaseSerializer):
    valor = serializers.CharField(allow_null=True)


class SugerenciaFechaSerializer(SugerenciaBaseSerializer):
    valor = serializers.DateField(allow_null=True)
    anio_inferido = serializers.BooleanField(required=False)
    rango = serializers.BooleanField(required=False)


class HoraSugeridaSerializer(serializers.Serializer):
    inicio = serializers.CharField()
    fin = serializers.CharField(allow_null=True)


class SugerenciaHoraSerializer(SugerenciaBaseSerializer):
    valor = HoraSugeridaSerializer(allow_null=True)


class UbicacionSugeridaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class SugerenciaUbicacionSerializer(SugerenciaBaseSerializer):
    valor = UbicacionSugeridaSerializer(allow_null=True)


class CamposAficheSerializer(serializers.Serializer):
    titulo = SugerenciaTextoSerializer()
    fecha = SugerenciaFechaSerializer()
    hora = SugerenciaHoraSerializer()
    ubicacion = SugerenciaUbicacionSerializer()
    descripcion = SugerenciaTextoSerializer()


class OcrAficheSerializer(serializers.Serializer):
    campos = CamposAficheSerializer()


class ResultadoOcrSerializer(serializers.Serializer):
    huella = serializers.CharField()
    ocr = OcrAficheSerializer(required=False)
    desde_cache = serializers.BooleanField()


class AnalisisNoDisponibleSerializer(serializers.Serializer):
    detail = serializers.CharField()
    code = serializers.CharField()
    puede_continuar_manual = serializers.BooleanField()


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
