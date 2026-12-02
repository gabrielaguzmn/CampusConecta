from copy import copy

from django.db import transaction
from django.db.models import ProtectedError
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from config.excepciones import Conflicto
from cuentas.permissions import EsAdministrador
from eventos import servicios
from eventos.models import EN_VIVO, PROXIMA, Categoria, Evento, Fecha, Ubicacion
from eventos.serializers import (
    CategoriaSerializer,
    EventoCreacionSerializer,
    EventoEdicionSerializer,
    EventoPublicoSerializer,
    EventoSerializer,
    ExtensionSerializer,
    FechaEdicionSerializer,
    FechaEntradaSerializer,
    FechaSerializer,
    ImagenSerializer,
    UbicacionMapaSerializer,
    UbicacionSerializer,
    VerificacionPendienteSerializer,
    intervalos,
    se_solapan,
)
from moderacion import servicios as servicios_moderacion
from vision.models import AnalisisIA
from vision.servicios import ImagenInvalida, analizar_moderacion, requiere_retencion


def evento_propio(request, pk):
    """RF-018, RNF-004: las acciones de gestión son exclusivas del creador. Bloquea la fila hasta fin de la transacción."""
    evento = get_object_or_404(Evento.objects.select_for_update(), pk=pk)
    if evento.creador_id != request.user.pk:
        raise PermissionDenied("Solo el creador del evento puede realizar esta acción.")
    return evento


def fecha_propia(request, pk):
    fecha = get_object_or_404(Fecha.objects.select_related("evento"), pk=pk)
    evento_propio(request, fecha.evento_id)
    return fecha


def rechazar_si_oculto(evento, fecha=None):
    # TODO(PENDIENTE G-23: qué puede hacer el creador sobre contenido oculto por moderación)
    if evento.oculto or (fecha is not None and fecha.oculta):
        raise Conflicto("El contenido está oculto por moderación.", code="contenido_oculto")


def exigir_estado(fecha, *estados):
    if fecha.estado() not in estados:
        raise Conflicto()


def exigir_vigente(evento):
    # G-30: el evento se edita (y admite fechas nuevas) mientras no pase al historial.
    if not evento.es_vigente():
        raise Conflicto("El evento está en el historial y solo admite consulta.", code="evento_en_historial")


def prefetch_fechas(**filtros):
    return Prefetch("fechas", queryset=Fecha.objects.filter(**filtros))


def eventos_visibles(estado=None):
    """Feed, mapa y detalle: solo lo vigente y no moderado, con sus fechas no ocultas (RF-032)."""
    return (
        Evento.objects.visibles(estado=estado)
        .select_related("categoria", "ubicacion", "video__tipo_actividad")
        .prefetch_related(prefetch_fechas(oculta=False))
    )


#def borrar_o_conflicto(objeto):
#    try:
#        with transaction.atomic():
#            objeto.delete()
#    except ProtectedError:
#        # TODO(PENDIENTE G-24: borrado lógico; el registro de moderación (RF-034) debe seguir apuntando al contenido)
#        raise Conflicto("El contenido figura en el registro de moderación y no se puede eliminar.", code="pendiente_g24")


def respuesta_evento(request, evento, codigo=status.HTTP_200_OK):
    evento = (
        Evento.objects.select_related("categoria", "ubicacion", "video__tipo_actividad")
        .prefetch_related(prefetch_fechas())
        .get(pk=evento.pk)
    )
    # Con `request` en el contexto, `imagen` es una URL absoluta, igual que en "Mis eventos".
    return Response(EventoSerializer(evento, context={"request": request}).data, status=codigo)


# --- Categorías y ubicaciones ---


class CategoriasView(generics.ListAPIView):
    """CATEGORY-1 · criterio 1: categorías disponibles para publicar."""

    serializer_class = CategoriaSerializer
    pagination_class = None
    # TODO(PENDIENTE G-29: si los usuarios ven también las categorías inactivas)
    queryset = Categoria.objects.filter(activa=True)


class AdminCategoriasView(generics.ListCreateAPIView):
    """CATEGORY-1 · criterio 2, RF-023."""

    serializer_class = CategoriaSerializer
    permission_classes = [EsAdministrador]
    pagination_class = None
    queryset = Categoria.objects.all()


class AdminCategoriaView(generics.UpdateAPIView):
    """CATEGORY-1 · criterios 2 y 3: renombrar, activar o desactivar."""

    serializer_class = CategoriaSerializer
    permission_classes = [EsAdministrador]
    queryset = Categoria.objects.all()
    http_method_names = ["patch"]


class UbicacionesView(generics.ListAPIView):
    """RF-009: catálogo fijo de ubicaciones."""

    serializer_class = UbicacionSerializer
    pagination_class = None
    queryset = Ubicacion.objects.all()


# --- Eventos ---


class EventosView(APIView):
    parser_classes = [JSONParser, MultiPartParser]

    @extend_schema(
        parameters=[
            OpenApiParameter("categoria", int, description="Id de la categoría (DISPLAY-2 · criterio 1)"),
            OpenApiParameter("estado", enum=[PROXIMA, EN_VIVO], description="DISPLAY-2 · criterio 3, G-33"),
        ],
        responses=EventoPublicoSerializer(many=True),
    )
    def get(self, request):
        """DISPLAY-1, DISPLAY-2: feed de eventos vigentes, del más reciente al más antiguo (G-37).
        No hay filtro por fecha (G-19, decisión 2026-10-07)."""
        estado = request.query_params.get("estado")
        if estado not in (None, PROXIMA, EN_VIVO):
            raise ValidationError({"estado": f"Debe ser '{PROXIMA}' o '{EN_VIVO}'."})
        eventos = eventos_visibles(estado)
        categoria = request.query_params.get("categoria")
        if categoria is not None:
            if not categoria.isdigit():
                raise ValidationError({"categoria": "Debe ser el id de una categoría."})
            # TODO(PENDIENTE G-29: si los eventos de una categoría desactivada siguen en el feed)
            eventos = eventos.filter(categoria_id=categoria)
        # G-37: "más reciente" = publicado más recientemente; el id crece con cada publicación.
        eventos = eventos.order_by("-pk")
        return Response(EventoPublicoSerializer(eventos, many=True, context={"request": request}).data)

    @extend_schema(
        request=EventoCreacionSerializer,
        responses={201: EventoSerializer, 503: VerificacionPendienteSerializer},
    )
    def post(self, request):
        """PUBLICATION-1, MOD-1: verificar la imagen antes de que el evento sea visible."""
        serializer = EventoCreacionSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        evento = serializer.save(creador=request.user)
        if evento.imagen:
            analisis, error = verificar_imagen_evento(evento)
            if error:
                return respuesta_analisis_pendiente(request, evento)
        return respuesta_evento(request, evento, status.HTTP_201_CREATED)


class EventoView(APIView):
    parser_classes = [JSONParser, MultiPartParser]

    @extend_schema(responses=EventoPublicoSerializer)
    def get(self, request, pk):
        """INTERACTIVITY-2 · criterio 2, INTERACTIVITY-3: detalle completo. G-38: misma regla que el feed; si no, 404."""
        evento = get_object_or_404(eventos_visibles(), pk=pk)
        return Response(EventoPublicoSerializer(evento, context={"request": request}).data)

    @extend_schema(
        request=EventoEdicionSerializer,
        responses={200: EventoSerializer, 503: VerificacionPendienteSerializer},
    )
    @transaction.atomic
    def patch(self, request, pk):
        """G-30: editar los datos del evento."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        exigir_vigente(evento)
        serializer = EventoEdicionSerializer(evento, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        imagen_nueva = serializer.validated_data.get("imagen")
        imagen_anterior = evento.imagen
        serializer.save()
        if imagen_nueva:
            if imagen_anterior and imagen_anterior.name != evento.imagen.name:
                transaction.on_commit(lambda: imagen_anterior.delete(save=False))
            _, error = verificar_imagen_evento(evento)
            if error:
                return respuesta_analisis_pendiente(request, evento)
        return respuesta_evento(request, evento)

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, pk):
        """PUBLICATION-8 · criterio 2 (RF-017: "el evento completo junto con todas sus fechas próximas").
        Decisión 2026-10-12 (G-24): si todas sus fechas son próximas, se elimina el evento completo; si además tiene
        fechas en vivo, finalizadas o canceladas, solo se retiran las próximas y el evento sigue con las demás."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        if not any(fecha.estado() == PROXIMA for fecha in evento.fechas.all()):
            raise Conflicto("El evento no tiene fechas próximas que eliminar.", code="sin_fechas_proximas")
        servicios.eliminar_fechas_proximas(evento)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EventoImagenView(APIView):
    parser_classes = [MultiPartParser]

    @extend_schema(request=ImagenSerializer, responses={200: EventoSerializer, 503: VerificacionPendienteSerializer})
    @transaction.atomic
    def put(self, request, pk):
        """RF-010: imagen opcional del evento (JPG o PNG, 5 MB como máximo)."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        exigir_vigente(evento)
        serializer = ImagenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        evento.imagen.delete(save=False)
        evento.imagen = serializer.validated_data["imagen"]
        evento.verificacion_imagen = "pendiente"
        evento.save(update_fields=["imagen", "verificacion_imagen"])
        _, error = verificar_imagen_evento(evento)
        if error:
            return respuesta_analisis_pendiente(request, evento)
        return respuesta_evento(request, evento)

    @extend_schema(responses=EventoSerializer)
    @transaction.atomic
    def delete(self, request, pk):
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        exigir_vigente(evento)
        evento.imagen.delete(save=False)
        evento.imagen = None
        evento.imagen_huella = ""
        evento.verificacion_imagen = "aprobada"
        evento.save(update_fields=["imagen", "imagen_huella", "verificacion_imagen"])
        return respuesta_evento(request, evento)


class VerificarImagenView(APIView):
    @extend_schema(request=None, responses={200: EventoSerializer, 503: VerificacionPendienteSerializer})
    @transaction.atomic
    def post(self, request, pk):
        """E4: reintentar el análisis de la imagen pendiente, solo por el creador."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        if not evento.imagen:
            raise Conflicto("El evento no tiene una imagen para verificar.", code="imagen_ausente")
        _, error = verificar_imagen_evento(evento)
        if error:
            return respuesta_analisis_pendiente(request, evento)
        return respuesta_evento(request, evento)


def verificar_imagen_evento(evento):
    """Actualiza el estado desde el archivo recibido; el cliente no aporta huellas ni resultados."""
    try:
        huella, analisis = analizar_moderacion(evento.imagen)
    except ImagenInvalida as error:
        raise ValidationError({"imagen": str(error)})

    evento.imagen_huella = huella
    if analisis.estado != AnalisisIA.COMPLETADO:
        evento.verificacion_imagen = "pendiente"
        evento.save(update_fields=["imagen_huella", "verificacion_imagen"])
        return analisis, True

    if requiere_retencion(analisis.resultado):
        servicios_moderacion.retener_automaticamente(evento, analisis)
    else:
        evento.verificacion_imagen = "aprobada"
        evento.save(update_fields=["imagen_huella", "verificacion_imagen"])
    return analisis, False


def respuesta_analisis_pendiente(request, evento):
    evento = Evento.objects.select_related("categoria", "ubicacion").prefetch_related(prefetch_fechas()).get(pk=evento.pk)
    return Response(
        {
            "detail": "No pudimos verificar la imagen. El evento sigue sin publicarse; puedes reintentar.",
            "evento_id": evento.pk,
            "verificacion_imagen": evento.verificacion_imagen,
            "puede_reintentar": True,
        },
        status=status.HTTP_503_SERVICE_UNAVAILABLE,
    )


class EventoFechasView(APIView):
    @extend_schema(request=FechaEntradaSerializer, responses={201: EventoSerializer})
    @transaction.atomic
    def post(self, request, pk):
        """G-30: añadir una fecha a un evento ya publicado."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        exigir_vigente(evento)
        serializer = FechaEntradaSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        datos = serializer.validated_data
        if se_solapan(datos["inicio"], datos["fin"], intervalos(evento.fechas.all())):
            raise ValidationError("Dos fechas del mismo evento no pueden solaparse.")
        Fecha.objects.create(evento=evento, **datos)
        return respuesta_evento(request, evento, status.HTTP_201_CREATED)


class CancelarTodasView(APIView):
    @extend_schema(request=None, responses=EventoSerializer)
    @transaction.atomic
    def post(self, request, pk):
        """PUBLICATION-5: cancelar de una vez todas las fechas próximas o en vivo."""
        evento = evento_propio(request, pk)
        rechazar_si_oculto(evento)
        vigentes = [f.pk for f in evento.fechas.all() if f.estado() in (PROXIMA, EN_VIVO)]
        if not vigentes:
            raise Conflicto("El evento no tiene fechas próximas o en vivo.")
        Fecha.objects.filter(pk__in=vigentes).update(cancelada=True)
        return respuesta_evento(request, evento)


class MapaView(APIView):
    @extend_schema(responses=UbicacionMapaSerializer(many=True))
    def get(self, request):
        """INTERACTIVITY-1, INTERACTIVITY-2 · criterio 1: eventos vigentes agrupados por ubicación del catálogo.
        Cada evento aparece en la ubicación del evento, solo con sus fechas próximas o en vivo."""
        grupos = {}
        for evento in eventos_visibles().order_by("-pk"):
            fechas = [f for f in evento.fechas.all() if f.estado() in (PROXIMA, EN_VIVO)]
            if not fechas:
                continue
            copia = copy(evento)
            copia.fechas_mapa = fechas
            grupos.setdefault(evento.ubicacion.pk, {"ubicacion": evento.ubicacion, "eventos": []})["eventos"].append(copia)
        datos = sorted(grupos.values(), key=lambda g: g["ubicacion"].nombre)
        return Response(UbicacionMapaSerializer(datos, many=True, context={"request": request}).data)


class MisEventosView(generics.ListAPIView):
    """PUBLICATION-2: eventos propios, separados en vigentes e historial."""

    serializer_class = EventoSerializer
    pagination_class = None

    @extend_schema(parameters=[OpenApiParameter("vista", enum=["vigentes", "historial"], default="vigentes")])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        vista = self.request.query_params.get("vista", "vigentes")
        if vista not in ("vigentes", "historial"):
            raise ValidationError({"vista": "Debe ser 'vigentes' o 'historial'."})
        eventos = Evento.objects.filter(creador=self.request.user)
        eventos = eventos.vigentes() if vista == "vigentes" else eventos.historial()
        return (
            eventos.select_related("categoria", "ubicacion", "video__tipo_actividad")
            .prefetch_related(prefetch_fechas())
            .order_by("pk")
        )


# --- Fechas ---


class FechaView(APIView):
    @extend_schema(request=FechaEdicionSerializer, responses=EventoSerializer)
    @transaction.atomic
    def patch(self, request, pk):
        """PUBLICATION-3: editar el horario de una fecha próxima."""
        fecha = fecha_propia(request, pk)
        rechazar_si_oculto(fecha.evento, fecha)
        exigir_estado(fecha, PROXIMA)
        serializer = FechaEdicionSerializer(fecha, data=request.data)
        serializer.is_valid(raise_exception=True)
        Fecha.objects.filter(pk=fecha.pk).update(**serializer.validated_data)
        return respuesta_evento(request, fecha.evento)

    @extend_schema(responses={204: None})
    @transaction.atomic
    def delete(self, request, pk):
        """PUBLICATION-8 · criterio 1: eliminar una fecha próxima."""
        fecha = fecha_propia(request, pk)
        rechazar_si_oculto(fecha.evento, fecha)
        exigir_estado(fecha, PROXIMA)
        if not fecha.evento.fechas.exclude(pk=fecha.pk).exists():
            # Decisión 2026-10-12: la única fecha no se elimina sola; se usa "Eliminar evento".
            raise Conflicto("Es la única fecha del evento; elimina el evento completo.", code="unica_fecha")
        #borrar_o_conflicto(fecha)
        servicios.eliminar_fecha(fecha)
        return Response(status=status.HTTP_204_NO_CONTENT)


class CancelarFechaView(APIView):
    @extend_schema(request=None, responses=EventoSerializer)
    @transaction.atomic
    def post(self, request, pk):
        """PUBLICATION-4: cancelar una fecha próxima o en vivo (G-32: queda cancelada de forma permanente)."""
        fecha = fecha_propia(request, pk)
        rechazar_si_oculto(fecha.evento, fecha)
        exigir_estado(fecha, PROXIMA, EN_VIVO)
        Fecha.objects.filter(pk=fecha.pk).update(cancelada=True)
        return respuesta_evento(request, fecha.evento)


class FinalizarFechaView(APIView):
    @extend_schema(request=None, responses=EventoSerializer)
    @transaction.atomic
    def post(self, request, pk):
        """PUBLICATION-6: finalizar antes de tiempo una fecha en vivo."""
        fecha = fecha_propia(request, pk)
        rechazar_si_oculto(fecha.evento, fecha)
        exigir_estado(fecha, EN_VIVO)
        Fecha.objects.filter(pk=fecha.pk).update(finalizada_en=timezone.now())
        return respuesta_evento(request, fecha.evento)


class ExtenderFechaView(APIView):
    @extend_schema(request=ExtensionSerializer, responses=EventoSerializer)
    @transaction.atomic
    def post(self, request, pk):
        """PUBLICATION-7: extender una fecha en vivo con un nuevo fin."""
        fecha = fecha_propia(request, pk)
        rechazar_si_oculto(fecha.evento, fecha)
        exigir_estado(fecha, EN_VIVO)
        serializer = ExtensionSerializer(fecha, data=request.data)
        serializer.is_valid(raise_exception=True)
        Fecha.objects.filter(pk=fecha.pk).update(fin=serializer.validated_data["fin"])
        return respuesta_evento(request, fecha.evento)
