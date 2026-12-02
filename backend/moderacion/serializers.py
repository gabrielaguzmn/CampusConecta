from rest_framework import serializers
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field

from cuentas.models import Usuario
from moderacion.models import CasoReporte, RegistroModeracion, Reporte
from moderacion.normas import Norma


class NormaSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()


class UsuarioBreveSerializer(serializers.ModelSerializer):
    class Meta:
        model = Usuario
        fields = ["id", "nombre", "email"]


class ReporteEntradaSerializer(serializers.ModelSerializer):
    """DISPLAY-3: causa obligatoria (una norma de uso, G-20) y detalles opcionales."""

    class Meta:
        model = Reporte
        fields = ["causa", "detalles"]


class ReporteSerializer(serializers.ModelSerializer):
    usuario = UsuarioBreveSerializer()

    class Meta:
        model = Reporte
        fields = ["id", "usuario", "causa", "detalles"]


class EventoBreveSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    nombre = serializers.CharField()
    oculto = serializers.BooleanField()
    creador = UsuarioBreveSerializer()
    imagen = serializers.SerializerMethodField()

    @extend_schema_field(OpenApiTypes.URI)
    def get_imagen(self, evento):
        if not evento.imagen:
            return None
        url = evento.imagen.url
        request = self.context.get("request")
        return request.build_absolute_uri(url) if request else url


class CasoSerializer(serializers.ModelSerializer):
    """ADMIN-2 · criterio 1: un caso por evento con todos sus reportes."""

    evento = EventoBreveSerializer()
    reportes = ReporteSerializer(many=True)
    fecha_retencion = serializers.SerializerMethodField()
    resultado_analisis = serializers.SerializerMethodField()

    class Meta:
        model = CasoReporte
        fields = [
            "id", "evento", "estado", "decision_ocultar", "reportes", "retencion_automatica",
            "fecha_retencion", "resultado_analisis",
        ]

    def _registro_retencion(self, caso):
        return (
            RegistroModeracion.objects.filter(evento=caso.evento, tipo_accion=RegistroModeracion.RETENER)
            .select_related("analisis")
            .order_by("-fecha_hora", "-pk")
            .first()
        )

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_fecha_retencion(self, caso):
        registro = self._registro_retencion(caso) if caso.retencion_automatica else None
        return registro.fecha_hora if registro else None

    @extend_schema_field(serializers.JSONField(allow_null=True))
    def get_resultado_analisis(self, caso):
        registro = self._registro_retencion(caso) if caso.retencion_automatica else None
        if not registro or not registro.analisis:
            return None
        return {
            "resultado": registro.analisis.resultado,
            "completado_en": registro.analisis.completado_en,
        }


class MotivoSerializer(serializers.Serializer):
    """RF-034, G-21: norma incumplida y explicación opcional."""

    norma = serializers.ChoiceField(choices=Norma.choices)
    explicacion = serializers.CharField(required=False, allow_blank=True, default="")


class CasoActualizacionSerializer(serializers.Serializer):
    """ADMIN-2 · criterios 2 y 3. Al pasar a "revisado" se decide si el evento se oculta; si se oculta, con su motivo."""

    # TODO(PENDIENTE G-25: transiciones permitidas entre estados; hoy se admite cualquier cambio)
    estado = serializers.ChoiceField(choices=CasoReporte.ESTADOS)
    decision_ocultar = serializers.BooleanField(required=False, allow_null=True, default=None)
    norma = serializers.ChoiceField(choices=Norma.choices, required=False)
    explicacion = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, datos):
        revisado = datos["estado"] == CasoReporte.REVISADO
        if revisado and datos["decision_ocultar"] is None:
            raise serializers.ValidationError({"decision_ocultar": "Al pasar a revisado hay que decidir si se oculta."})
        if not revisado and datos["decision_ocultar"] is not None:
            raise serializers.ValidationError({"decision_ocultar": "La decisión solo se toma al pasar a revisado."})
        if datos["decision_ocultar"] and "norma" not in datos:
            raise serializers.ValidationError({"norma": "Para ocultar hay que indicar la norma incumplida."})
        return datos


class RegistroModeracionSerializer(serializers.ModelSerializer):
    """ADMIN-4 · criterio 3: datos completos de cada acción."""

    administrador = UsuarioBreveSerializer(allow_null=True)
    cuenta_afectada = UsuarioBreveSerializer(allow_null=True)

    class Meta:
        model = RegistroModeracion
        fields = [
            "id", "fecha_hora", "administrador", "tipo_accion", "evento", "fecha", "cuenta_afectada",
            "norma", "explicacion", "reportes", "estado_anterior", "estado_posterior",
            "analisis",
        ]
