from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from eventos.models import Evento
from eventos.serializers import EventoSerializer
from eventos.views import evento_propio, eventos_visibles, exigir_vigente, rechazar_si_oculto, respuesta_evento
from multimedia import servicios
from multimedia.models import VideoEvento
from multimedia.serializers import VideoEventoSerializer, VideoSerializer


def evento_visible(request, pk):
    """Misma visibilidad que el detalle del evento (G-38); el creador además ve sus eventos ocultos o en historial."""
    evento = eventos_visibles().filter(pk=pk).first() or Evento.objects.filter(pk=pk, creador=request.user).first()
    if evento is None:
        raise Http404
    return evento


class VideoView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(responses=VideoEventoSerializer)
    def get(self, request, pk):
        """MVP3 · video del evento: estado de la clasificación del tipo de actividad. El frontend lo consulta cada
        pocos segundos mientras el estado es `pendiente` o `procesando`. Misma visibilidad que el detalle del
        evento (para el creador, también sus eventos ocultos); 404 si no es visible o no tiene video."""
        evento = evento_visible(request, pk)
        video = VideoEvento.objects.select_related("tipo_actividad").filter(evento=evento).first()
        if video is None:
            raise Http404
        servicios.marcar_vencido(video)
        return Response(VideoEventoSerializer(video, context={"request": request}).data)

    @extend_schema(request=VideoSerializer, responses={202: EventoSerializer})
    @transaction.atomic
    def put(self, request, pk):
        """MVP3 · video corto opcional del evento: MP4, WebM o MOV, 50 MB y 60 segundos como máximo. Solo el creador.
        Guarda el archivo y responde de inmediato con el video en estado `pendiente`; la clasificación del tipo
        de actividad corre en segundo plano y no bloquea la publicación. Si ya había un video, lo reemplaza y
        reinicia la clasificación. Si el archivo no cumple los límites responde 400 con { "video": ["mensaje"] }."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        exigir_vigente(evento)
        serializer = VideoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        servicios.reemplazar_video(evento, serializer.validated_data["video"])
        return respuesta_evento(request, evento, status.HTTP_202_ACCEPTED)

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, pk):
        """MVP3: quitar el video del evento. Solo el creador."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        exigir_vigente(evento)
        servicios.quitar_video(evento)
        return Response(status=status.HTTP_204_NO_CONTENT)
