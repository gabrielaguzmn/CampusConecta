"""Servicio común de análisis de imágenes (C3, arquitectura A).

Flujo: validar → huella SHA-256 → caché por (huella, operación, versión del modelo) → una sola llamada al proveedor
principal → conmutación al respaldo si falla → guardar lo crudo reducido. Lo interpretado se deriva al leer.
Está pensado para cualquier operación de AnalisisIA; en CREATE-1 solo se expone `ocr`."""

import hashlib
import io
import logging
import warnings
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.exceptions import APIException

from vision.models import AnalisisIA
from vision.providers import ErrorProveedor, ProveedorVision, cadena_proveedores

log = logging.getLogger(__name__)

TAMANO_MAXIMO = 5 * 1024 * 1024  # G-07: 5 MB, igual que la imagen del evento.
FORMATOS = {"JPEG": "image/jpeg", "PNG": "image/png"}


class ArchivoInvalido(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "El archivo no es una imagen válida."
    default_code = "archivo_invalido"


class ArchivoDemasiadoGrande(APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_detail = "La imagen no puede superar 5 MB."
    default_code = "archivo_demasiado_grande"


class FormatoNoSoportado(APIException):
    status_code = status.HTTP_415_UNSUPPORTED_MEDIA_TYPE
    default_detail = "La imagen debe ser JPG o PNG."
    default_code = "formato_no_soportado"


class AnalisisNoDisponible(Exception):
    """Fallaron todos los proveedores (o no hay ninguno configurado). El usuario sigue en manual."""

    def __init__(self, codigo: str):
        super().__init__(codigo)
        self.codigo = codigo


@dataclass
class ResultadoAnalisis:
    huella: str
    resultados: dict  # {operacion: resultado reducido}
    desde_cache: bool


def validar_imagen(datos: bytes) -> str:
    """Comprueba tamaño, formato real (con Pillow, sin fiarse de la extensión ni del Content-Type) y píxeles.
    Devuelve el tipo MIME real."""
    if len(datos) > TAMANO_MAXIMO:
        raise ArchivoDemasiadoGrande()
    if not datos:
        raise ArchivoInvalido("El archivo está vacío.")
    try:
        with warnings.catch_warnings():
            # Pillow avisa (DecompressionBombWarning) antes de fallar; aquí se trata como error.
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(datos)) as imagen:
                formato = imagen.format
                ancho, alto = imagen.size
                if ancho * alto > settings.VISION_MAX_PIXELES:
                    raise ArchivoInvalido("La imagen tiene demasiados píxeles.", code="demasiados_pixeles")
                if formato not in FORMATOS:
                    raise FormatoNoSoportado()
                imagen.verify()
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ArchivoInvalido("La imagen tiene demasiados píxeles.", code="demasiados_pixeles") from None
    except APIException:
        raise
    except Exception:
        # No es una imagen que Pillow reconozca, o está truncada.
        raise ArchivoInvalido() from None
    return FORMATOS[formato]


def calcular_huella(datos: bytes) -> str:
    """SHA-256 de los bytes exactos recibidos (sin recomprimir ni reescalar)."""
    return hashlib.sha256(datos).hexdigest()


def _completados(huella: str, operaciones: list[str], versiones: list[str]) -> dict:
    """Resultados ya guardados para los modelos configurados, prefiriendo el orden de la cadena."""
    filas = AnalisisIA.objects.filter(
        huella=huella, operacion__in=operaciones, version_modelo__in=versiones, estado=AnalisisIA.COMPLETADO
    )
    encontrados = {}
    for fila in sorted(filas, key=lambda f: versiones.index(f.version_modelo)):
        encontrados.setdefault(fila.operacion, fila.resultado)
    return encontrados


def analizar(datos: bytes, operaciones: list[str], proveedores: list[ProveedorVision] | None = None) -> ResultadoAnalisis:
    """Analiza la imagen con las operaciones pedidas, reutilizando lo ya analizado.
    Lanza ArchivoInvalido/ArchivoDemasiadoGrande/FormatoNoSoportado o AnalisisNoDisponible."""
    mime = validar_imagen(datos)
    huella = calcular_huella(datos)
    proveedores = cadena_proveedores() if proveedores is None else proveedores
    if not proveedores:
        raise AnalisisNoDisponible(ErrorProveedor.NO_CONFIGURADO)
    versiones = [p.version_modelo for p in proveedores]
    operaciones = sorted(set(operaciones))  # orden fijo: los bloqueos se toman siempre en el mismo orden

    resultados = _completados(huella, operaciones, versiones)
    faltan = [op for op in operaciones if op not in resultados]
    if not faltan:
        return ResultadoAnalisis(huella, resultados, desde_cache=True)

    fallo = None
    llamo_proveedor = False
    with transaction.atomic():
        # Concurrencia: la fila del proveedor principal actúa de candado. Una segunda solicitud con la misma huella
        # espera aquí y, al entrar, encuentra el resultado ya guardado.
        candados = {}
        for op in faltan:
            fila, _ = AnalisisIA.objects.get_or_create(
                huella=huella,
                operacion=op,
                version_modelo=versiones[0],
                defaults={
                    "proveedor": proveedores[0].nombre,
                },
            )
            candados[op] = AnalisisIA.objects.select_for_update().get(pk=fila.pk)
        resultados.update(_completados(huella, faltan, versiones))
        faltan = [op for op in faltan if op not in resultados]
        if faltan:
            llamo_proveedor = True
            for op in faltan:
                candados[op].estado = AnalisisIA.EN_PROCESO
                candados[op].intentos += 1
            obtenido, proveedor, errores = _llamar_cadena(proveedores, datos, mime, faltan)
            ahora = timezone.now()
            for op in faltan:
                candado = candados[op]
                if obtenido is None:
                    candado.estado, candado.codigo_error = AnalisisIA.ERROR, ",".join(errores)[:40]
                    candado.save()
                    continue
                if proveedor.version_modelo == candado.version_modelo:
                    candado.estado, candado.resultado, candado.codigo_error = AnalisisIA.COMPLETADO, obtenido[op], ""
                    candado.completado_en = ahora
                    candado.save()
                else:
                    # Respondió un respaldo: el resultado queda con su versión y el principal registra su fallo.
                    candado.estado, candado.codigo_error = AnalisisIA.ERROR, errores[0][:40]
                    candado.save()
                    AnalisisIA.objects.update_or_create(
                        huella=huella,
                        operacion=op,
                        version_modelo=proveedor.version_modelo,
                        defaults={
                            "estado": AnalisisIA.COMPLETADO,
                            "resultado": obtenido[op],
                            "codigo_error": "",
                            "intentos": 1,
                            "completado_en": ahora,
                            "proveedor": proveedor.nombre,
                        },
                    )
                resultados[op] = obtenido[op]
            if obtenido is None:
                fallo = errores[-1] if errores else ErrorProveedor.NO_CONFIGURADO
    if fallo:
        raise AnalisisNoDisponible(fallo)
    return ResultadoAnalisis(huella, resultados, desde_cache=not llamo_proveedor)


def _llamar_cadena(proveedores, datos, mime, operaciones):
    """Prueba los proveedores en orden. Devuelve (resultado, proveedor que respondió, códigos de error previos)."""
    errores = []
    for proveedor in proveedores:
        try:
            return proveedor.analizar_imagen(datos, mime, operaciones), proveedor, errores
        except ErrorProveedor as error:
            # Solo el código: nunca llaves, contenido de la imagen ni la respuesta del proveedor.
            log.warning("El proveedor %s falló (%s); se intenta el siguiente.", proveedor.nombre, error.codigo)
            errores.append(error.codigo)
        except Exception:
            log.exception("Error inesperado en el proveedor %s; se intenta el siguiente.", proveedor.nombre)
            errores.append(ErrorProveedor.NO_DISPONIBLE)
    return None, None, errores
