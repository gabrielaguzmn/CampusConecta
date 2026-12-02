from drf_spectacular.utils import extend_schema
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from vision.serializers import AnalisisImagenSerializer
from vision.servicios import analizar_imagen


class AnalizarImagenView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(request=AnalisisImagenSerializer, responses={200: dict})
    def post(self, request):
        serializer = AnalisisImagenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        resultado = analizar_imagen(serializer.validated_data["archivo"])
        return Response(resultado)
