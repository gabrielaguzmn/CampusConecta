from drf_spectacular.utils import extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import status

from vision.serializers import AnalisisImagenSerializer
from vision.services.analisis import analizar, AnalisisNoDisponible
from vision.interpretadores.afiche import interpretar_afiche
from vision.throttles import AnalisisPorDiaThrottle, AnalisisPorMinutoThrottle
from eventos.models import Ubicacion


class AnalizarImagenView(APIView):
    parser_classes = [MultiPartParser]
    throttle_classes = [AnalisisPorMinutoThrottle, AnalisisPorDiaThrottle]

    @extend_schema(request=AnalisisImagenSerializer, responses={200: dict})
    def post(self, request):
        serializer = AnalisisImagenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        archivo = serializer.validated_data["archivo"]
        try:
            resultado = analizar(
                archivo.read(),
                operaciones=serializer.validated_data["operaciones"],
            )
        except AnalisisNoDisponible as error:
            return Response(
                {
                    "detail": "El análisis no está disponible en este momento.",
                    "code": "analisis_no_disponible",
                    "puede_continuar_manual": True,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        texto = resultado.resultados.get("ocr", {}).get("texto")
        catalogo = list(
            Ubicacion.objects.values("id", "nombre", "codigo")
        )
        campos = interpretar_afiche(texto, catalogo)
        return Response(
            {
                "huella": resultado.huella,
                "desde_cache": resultado.desde_cache,
                "ocr": {"campos": campos},
            }
        )
