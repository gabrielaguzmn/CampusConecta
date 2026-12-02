from django.utils import timezone
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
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
)
from vision.services import analisis
from vision.throttles import AnalisisPorDiaThrottle, AnalisisPorMinutoThrottle


class AnalizarImagenView(APIView):
    parser_classes = [MultiPartParser]
    throttle_classes = [AnalisisPorMinutoThrottle, AnalisisPorDiaThrottle]

    @extend_schema(
        request={"multipart/form-data": AnalisisImagenEntradaSerializer},
        responses={
            200: AnalisisImagenSerializer,
            400: OpenApiResponse(description="Archivo u operación inválidos"),
            413: OpenApiResponse(description="La imagen supera 5 MB"),
            415: OpenApiResponse(description="Formato no soportado (solo JPG o PNG)"),
            429: OpenApiResponse(description="Límite de uso: 10 por minuto y 30 por día por usuario"),
            503: AnalisisNoDisponibleSerializer,
        },
    )
    def post(self, request):
        """CREATE-1 (E1): prellenar desde afiche. Devuelve sugerencias editables; la IA solo sugiere.
        Si los proveedores fallan, 503 con `puede_continuar_manual` y el usuario completa el formulario a mano."""
        entrada = AnalisisImagenEntradaSerializer(data=request.data)
        entrada.is_valid(raise_exception=True)
        archivo = entrada.validated_data["imagen"]
        if archivo.size > analisis.TAMANO_MAXIMO:
            raise analisis.ArchivoDemasiadoGrande()
        operaciones = entrada.validated_data.get("operaciones") or [AnalisisIA.OCR]
        try:
            # Bytes exactos recibidos: la huella identifica el archivo original. El nombre del cliente no se usa.
            resultado = analisis.analizar(archivo.read(), operaciones)
        except analisis.AnalisisNoDisponible:
            return Response(
                {
                    "detail": "No se pudo leer el afiche; puedes completar los campos manualmente.",
                    "code": "analisis_no_disponible",
                    "puede_continuar_manual": True,
                },
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        datos = {"huella": resultado.huella, "desde_cache": resultado.desde_cache}
        if AnalisisIA.OCR in resultado.resultados:
            # Guardar lo crudo, derivar al leer: la interpretación se calcula en cada respuesta.
            catalogo = list(Ubicacion.objects.values("id", "nombre", "codigo"))
            texto = resultado.resultados[AnalisisIA.OCR].get("texto", "")
            datos["ocr"] = {"campos": interpretar_afiche(texto, catalogo, hoy=timezone.localdate())}
        return Response(datos)
