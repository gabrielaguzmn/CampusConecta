"""MEDIA-1: almacenamiento de los videos. Por defecto, en disco bajo MEDIA_ROOT (carpeta `videos/`), igual que las
imágenes de los eventos: en producción hay que montar MEDIA_ROOT en un volumen persistente y servir `/media` con un
servidor web que admita peticiones Range (para poder adelantar el video). Se cambia con VIDEO_ALMACENAMIENTO."""

import os
from functools import lru_cache

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.module_loading import import_string


class AlmacenamientoLocal:
    @property
    def _almacen(self):
        # Se crea en cada uso (es barato) para respetar MEDIA_ROOT si cambia, p. ej. en las pruebas.
        return FileSystemStorage(location=settings.MEDIA_ROOT, base_url=settings.MEDIA_URL)

    def subir(self, archivo, nombre, tipo_contenido):
        archivo.seek(0)
        self._almacen.save(nombre, archivo)

    def eliminar(self, nombre):
        self._almacen.delete(nombre)  # no falla si el archivo ya no existe
        carpeta = os.path.dirname(self._almacen.path(nombre))
        try:
            os.rmdir(carpeta)  # la carpeta del evento, si quedó vacía
        except OSError:
            pass

    def ruta(self, nombre):
        """Ruta en disco del archivo (OpenCV necesita una ruta para extraer los fotogramas)."""
        return self._almacen.path(nombre)

    def url(self, nombre, request=None):
        ruta = self._almacen.url(nombre)
        return request.build_absolute_uri(ruta) if request is not None else ruta


@lru_cache
def _instancia(ruta):
    return import_string(ruta)()


def almacenamiento():
    """El backend de almacenamiento configurado (VIDEO_ALMACENAMIENTO)."""
    return _instancia(settings.VIDEO_ALMACENAMIENTO)
