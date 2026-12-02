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
from multimedia.serializers import VideoEventoSerializer, VideoPrevioSerializer, VideoSerializer


def evento_visible(request, pk):
    """Misma visibilidad que el detalle del evento (G-38); el creador además ve sus eventos ocultos o en historial."""
    evento = eventos_visibles().filter(pk=pk).first() or Evento.objects.filter(pk=pk, creador=request.user).first()
    if evento is None:
        raise Http404
    return evento


class VideosPreviosView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(request=VideoSerializer, responses={202: VideoPrevioSerializer})
    @transaction.atomic
    def post(self, request):
        """MEDIA-2 · CA-2 y CA-3: sube el video al crear un evento, antes de publicarlo, para que la categoría se sugiera
        mientras se llena el formulario. Responde de inmediato con el video en estado `pendiente` y lo analiza en
        segundo plano. Al crear el evento se envía su `id` en el campo `video`. Mismas validaciones que
        PUT /api/eventos/{id}/video/: si el archivo no cumple los límites responde 400 con { "video": ["mensaje"] }."""
        serializer = VideoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        video = servicios.subir_video_previo(request.user, serializer.validated_data["video"])
        return Response(VideoPrevioSerializer(video, context={"request": request}).data, status=status.HTTP_202_ACCEPTED)


class VideoPrevioView(APIView):
    def _video(self, request, pk):
        video = servicios.videos_previos_de(request.user).select_related("tipo_actividad").filter(pk=pk).first()
        if video is None:
            raise Http404
        return video

    @extend_schema(responses=VideoPrevioSerializer)
    def get(self, request, pk):
        """MEDIA-2: estado del análisis y categoría sugerida de un video aún sin evento. Solo quien lo subió; 404 si no
        existe o ya pertenece a un evento (desde ahí se consulta con GET /api/eventos/{id}/video/)."""
        video = self._video(request, pk)
        servicios.marcar_vencido(video)
        return Response(VideoPrevioSerializer(video, context={"request": request}).data)

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, pk):
        """Descarta un video aún sin evento: quien lo subió eligió otro o canceló la creación."""
        servicios.quitar_video_previo(self._video(request, pk))
        return Response(status=status.HTTP_204_NO_CONTENT)


class VideoView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(responses=VideoEventoSerializer)
    def get(self, request, pk):
        """MEDIA-2: estado del análisis del video y categoría sugerida. El frontend lo consulta cada pocos
        segundos mientras el estado es `pendiente` o `procesando`. Misma visibilidad que el detalle del evento
        (para el creador, también sus eventos ocultos); 404 si no es visible o no tiene video."""
        evento = evento_visible(request, pk)
        video = VideoEvento.objects.select_related("tipo_actividad").filter(evento=evento).first()
        if video is None:
            raise Http404
        servicios.marcar_vencido(video)
        return Response(VideoEventoSerializer(video, context={"request": request}).data)

    @extend_schema(request=VideoSerializer, responses={202: EventoSerializer})
    @transaction.atomic
    def put(self, request, pk):
        """MEDIA-1: video corto opcional del evento (MP4, WebM o MOV, 50 MB y 60 segundos como máximo). Solo el
        creador. Guarda el archivo y responde de inmediato con el video en estado `pendiente`; el análisis
        (MEDIA-2) corre en segundo plano y no bloquea la publicación. Si ya había un video, lo reemplaza, descarta
        la sugerencia anterior y analiza el nuevo. Si el archivo no cumple los límites responde 400 con
        { "video": ["mensaje"] }."""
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
        """MEDIA-1: quitar el video del evento (y su sugerencia). Solo el creador."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        exigir_vigente(evento)
        servicios.quitar_video(evento)
        return Response(status=status.HTTP_204_NO_CONTENT)
