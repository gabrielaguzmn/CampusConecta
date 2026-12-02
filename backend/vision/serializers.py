"""Entrada y respuesta de E1. Las respuestas solo documentan el contrato (OpenAPI); la vista arma el JSON."""

from rest_framework import serializers

from vision.interpretadores.afiche import CONFIANZAS, ESTADOS_SUGERENCIA
from vision.models import AnalisisIA

# CREATE-1 solo expone `ocr`; las demás operaciones del modelo se rechazan con 400 hasta implementarse.
OPERACIONES_DISPONIBLES = [AnalisisIA.OCR]


class AnalisisImagenEntradaSerializer(serializers.Serializer):
    # Se valida con Pillow en el servicio (formato real, tamaño y píxeles), no por extensión ni Content-Type.
    imagen = serializers.FileField()
    operaciones = serializers.ListField(
        child=serializers.ChoiceField(choices=OPERACIONES_DISPONIBLES), required=False, allow_empty=False
    )


class SugerenciaBase(serializers.Serializer):
    confianza = serializers.ChoiceField(choices=CONFIANZAS, required=False)
    estado = serializers.ChoiceField(choices=ESTADOS_SUGERENCIA, required=False)


class SugerenciaTextoSerializer(SugerenciaBase):
    valor = serializers.CharField(allow_null=True)


class SugerenciaFechaSerializer(SugerenciaBase):
    valor = serializers.DateField(allow_null=True)
    anio_inferido = serializers.BooleanField(required=False, help_text="El afiche no traía año: es la próxima ocurrencia.")
    rango = serializers.BooleanField(required=False, help_text="El afiche indica varios días; se sugiere el primero.")


class HoraSugeridaSerializer(serializers.Serializer):
    inicio = serializers.CharField(help_text="HH:MM, 24 h")
    fin = serializers.CharField(allow_null=True, help_text="HH:MM, 24 h")


class SugerenciaHoraSerializer(SugerenciaBase):
    valor = HoraSugeridaSerializer(allow_null=True)


class UbicacionSugeridaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class SugerenciaUbicacionSerializer(SugerenciaBase):
    valor = UbicacionSugeridaSerializer(allow_null=True)


class CamposAficheSerializer(serializers.Serializer):
    titulo = SugerenciaTextoSerializer()
    fecha = SugerenciaFechaSerializer()
    hora = SugerenciaHoraSerializer()
    ubicacion = SugerenciaUbicacionSerializer()
    descripcion = SugerenciaTextoSerializer()


class OcrAficheSerializer(serializers.Serializer):
    campos = CamposAficheSerializer()


class AnalisisImagenSerializer(serializers.Serializer):
    huella = serializers.CharField(help_text="SHA-256 de los bytes recibidos")
    ocr = OcrAficheSerializer(required=False)
    desde_cache = serializers.BooleanField()


class AnalisisNoDisponibleSerializer(serializers.Serializer):
    detail = serializers.CharField()
    code = serializers.CharField()
    puede_continuar_manual = serializers.BooleanField()
