"""Acciones de moderación (ADMIN-1, ADMIN-2, ADMIN-3). Cada una cambia el estado, escribe el registro (RF-034) y,
cuando corresponde, envía el correo (RNF-007) una vez confirmada la transacción."""

from django.db import transaction

from config.excepciones import Conflicto
from eventos import servicios as servicios_eventos
from eventos.models import IMAGEN_APROBADA, IMAGEN_RETENIDA
from moderacion import correos
from moderacion.models import CasoReporte
from moderacion.models import RegistroModeracion as Registro

VISIBLE, OCULTO, ELIMINADO = "visible", "oculto", "eliminado"
ACTIVA, SUSPENDIDA = "activa", "suspendida"


def _registrar(administrador, accion, anterior, posterior, reportes=(), **campos):
    registro = Registro.objects.create(
        administrador=administrador, tipo_accion=accion, estado_anterior=anterior, estado_posterior=posterior, **campos
    )
    registro.reportes.set(reportes)
    return registro


@transaction.atomic
def retener_automaticamente(evento, analisis):
    """Registra una retención del sistema sin crear un usuario o Reporte ficticio."""
    anterior = evento.verificacion_imagen
    evento.verificacion_imagen = IMAGEN_RETENIDA
    evento.imagen_huella = analisis.huella
    evento.save(update_fields=["verificacion_imagen", "imagen_huella"])

    caso, creado = CasoReporte.objects.get_or_create(
        evento=evento,
        defaults={"retencion_automatica": True},
    )
    actualizaciones = []
    if not caso.retencion_automatica:
        caso.retencion_automatica = True
        actualizaciones.append("retencion_automatica")
    if not creado and caso.estado == CasoReporte.REVISADO:
        caso.estado = CasoReporte.PENDIENTE
        caso.decision_ocultar = None
        actualizaciones.extend(["estado", "decision_ocultar"])
    if actualizaciones:
        caso.save(update_fields=actualizaciones)

    return _registrar(
        None,
        Registro.RETENER,
        anterior,
        IMAGEN_RETENIDA,
        evento=evento,
        cuenta_afectada=evento.creador,
        analisis=analisis,
    )


@transaction.atomic
def aprobar_retencion(administrador, caso):
    """Aprueba una retención automática conservando análisis, caso y registro previo."""
    evento = caso.evento
    if not caso.retencion_automatica or evento.verificacion_imagen != IMAGEN_RETENIDA:
        raise Conflicto("El caso ya no tiene una retención automática pendiente.", code="retencion_resuelta")

    retencion = Registro.objects.filter(
        evento=evento, tipo_accion=Registro.RETENER, analisis__isnull=False
    ).order_by("-fecha_hora", "-pk").first()
    anterior = evento.verificacion_imagen
    evento.verificacion_imagen = IMAGEN_APROBADA
    evento.save(update_fields=["verificacion_imagen"])
    caso.estado = CasoReporte.REVISADO
    caso.decision_ocultar = False
    caso.save(update_fields=["estado", "decision_ocultar"])
    return _registrar(
        administrador,
        Registro.APROBAR,
        anterior,
        IMAGEN_APROBADA,
        evento=evento,
        cuenta_afectada=evento.creador,
        analisis=retencion.analisis if retencion else None,
    )


@transaction.atomic
def ocultar(administrador, evento, norma, explicacion="", fecha=None, reportes=()):
    """RF-032: ocultar un evento completo o una de sus fechas."""
    objeto = fecha or evento
    if fecha is None:
        evento.oculto = True
    else:
        fecha.oculta = True
    objeto.norma_ocultamiento = norma
    objeto.explicacion_ocultamiento = explicacion
    objeto.save()
    _registrar(administrador, Registro.OCULTAR, VISIBLE, OCULTO, reportes, evento=evento, fecha=fecha,
               cuenta_afectada=evento.creador, norma=norma, explicacion=explicacion)
    transaction.on_commit(lambda: correos.enviar_ocultamiento(evento, fecha, norma, explicacion))


@transaction.atomic
def restaurar(administrador, evento, fecha=None):
    """RF-032: el administrador restaura lo ocultado."""
    # TODO(PENDIENTE G-04: condiciones de restauración; hoy basta con que el contenido esté oculto y no finalizado)
    # TODO(PENDIENTE G-22: si se notifica por correo al restaurar)
    objeto = fecha or evento
    if fecha is None:
        evento.oculto = False
    else:
        fecha.oculta = False
    objeto.norma_ocultamiento = None
    objeto.explicacion_ocultamiento = ""
    objeto.save()
    _registrar(administrador, Registro.RESTAURAR, OCULTO, VISIBLE, evento=evento, fecha=fecha,
               cuenta_afectada=evento.creador)


@transaction.atomic
def suspender(administrador, usuario, norma, explicacion=""):
    """RF-033: la cuenta no inicia sesión ni publica, y sus fechas vigentes dejan de mostrarse (T-3, T-4)."""
    # TODO(PENDIENTE G-27: duración de la suspensión; hoy dura hasta que un administrador la reactiva)
    usuario.is_active = False
    usuario.save(update_fields=["is_active"])
    _registrar(administrador, Registro.SUSPENDER, ACTIVA, SUSPENDIDA, cuenta_afectada=usuario,
               norma=norma, explicacion=explicacion)
    transaction.on_commit(lambda: correos.enviar_suspension(usuario, norma, explicacion))


@transaction.atomic
def eliminar(administrador, evento, norma, explicacion="", fecha=None, reportes=()):
    """G-24: el administrador elimina un evento completo o una de sus fechas. Es un borrado lógico (el contenido deja
    de estar disponible en toda la plataforma) para que el registro (RF-034) siga apuntando a él.
    """
    anterior = (
        OCULTO if (fecha.oculta if fecha is not None else evento.oculto) else VISIBLE
    )
    if fecha is None:
        servicios_eventos.eliminar_evento(evento)
        # Eliminar el evento es la decisión sobre sus reportes: el caso abierto se cierra.
        casos = CasoReporte.objects.filter(evento=evento).exclude(
            estado=CasoReporte.REVISADO
        )
        reportes = reportes or [r for caso in casos for r in caso.reportes.all()]
        casos.update(estado=CasoReporte.REVISADO, decision_ocultar=True)
    else:
        servicios_eventos.eliminar_fecha(fecha)
    _registrar(
        administrador,
        Registro.ELIMINAR,
        anterior,
        ELIMINADO,
        reportes,
        evento=evento,
        fecha=fecha,
        cuenta_afectada=evento.creador,
        norma=norma,
        explicacion=explicacion,
    )
    transaction.on_commit(
        lambda: correos.enviar_eliminacion(evento, fecha, norma, explicacion)
    )


@transaction.atomic
def reactivar(administrador, usuario):
    """RF-033: al reactivar, la cuenta vuelve a iniciar sesión y sus fechas se restablecen (G-06: lo ocultado
    individualmente sigue oculto)."""
    suspension = Registro.objects.filter(
        cuenta_afectada=usuario, tipo_accion=Registro.SUSPENDER
    ).order_by("-fecha_hora", "-pk").first()
    usuario.is_active = True
    usuario.save(update_fields=["is_active"])
    _registrar(administrador, Registro.REACTIVAR, SUSPENDIDA, ACTIVA, cuenta_afectada=usuario)
    transaction.on_commit(lambda: correos.enviar_reactivacion(usuario, suspension))
