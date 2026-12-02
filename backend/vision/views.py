from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from eventos.models import Ubicacion
from vision.interpretadores.afiche import interpretar_afiche
from vision.models import AnalisisIA
from vision.serializers import (
    AnalisisImagenEntradaSerializer,
    AnalisisImagenSerializer,
    AnalisisNoDisponibleSerializer,
    ResultadoOcrSerializer,
)
from vision.servicios import ImagenInvalida, analizar_imagen
from vision.services import analisis
from vision.throttles import AnalisisPorDiaThrottle, AnalisisPorMinutoThrottle


class AnalizarOcrImagenView(APIView):
    """CREATE-1: OCR para prellenar el formulario sin publicar ni modificar un evento."""

    parser_classes = [MultiPartParser]
    throttle_classes = [AnalisisPorMinutoThrottle, AnalisisPorDiaThrottle]

    @extend_schema(
        request={"multipart/form-data": AnalisisImagenEntradaSerializer},
        responses={
            200: ResultadoOcrSerializer,
            400: OpenApiResponse(description="Archivo u operación inválidos"),
            413: OpenApiResponse(description="La imagen supera 5 MB"),
            415: OpenApiResponse(description="Formato no soportado (solo JPG o PNG)"),
            503: AnalisisNoDisponibleSerializer,
        },
    )
    def post(self, request):
        entrada = AnalisisImagenEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        archivo = entrada.validated_data["imagen"]
        if archivo.size > analisis.TAMANO_MAXIMO:
            raise analisis.ArchivoDemasiadoGrande()
        try:
            resultado = analisis.analizar(
                archivo.read(), entrada.validated_data.get("operaciones") or [AnalisisIA.OCR]
            )
        except analisis.AnalisisNoDisponible:
            return Response(
                {"detail": "No se pudo leer el afiche; puedes completar los campos manualmente.", "code": "analisis_no_disponible", "puede_continuar_manual": True},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        datos = {"huella": resultado.huella, "desde_cache": resultado.desde_cache}
        if AnalisisIA.OCR in resultado.resultados:
            catalogo = list(Ubicacion.objects.values("id", "nombre", "codigo"))
            texto = resultado.resultados[AnalisisIA.OCR].get("texto", "")
            datos["ocr"] = {"campos": interpretar_afiche(texto, catalogo, hoy=timezone.localdate())}
        return Response(datos)


class AnalizarImagenView(APIView):
    parser_classes = [MultiPartParser]
    throttle_classes = [AnalisisPorMinutoThrottle, AnalisisPorDiaThrottle]

    @extend_schema(request=AnalisisImagenSerializer, responses={200: dict})
    def post(self, request):
        serializer = AnalisisImagenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            resultado = analizar_imagen(serializer.validated_data["archivo"])
        except ImagenInvalida as error:
            raise ValidationError({"imagen": str(error)}) from error
        return Response(resultado)
