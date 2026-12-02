from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError
from unittest import mock
import av

from multimedia.validacion import validar_video


def archivo(nombre, datos=b"datos"):
    tipos = {"mp4": "video/mp4", "mov": "video/quicktime", "webm": "video/webm"}
    extension = nombre.rsplit(".", 1)[-1]
    return SimpleUploadedFile(nombre, datos, content_type=tipos.get(extension))


class ValidacionVideoTests(SimpleTestCase):
    def test_rechaza_extension_no_permitida(self):
        with self.assertRaises(ValidationError):
            validar_video(archivo("video.avi", b"contenido"))

    def test_rechaza_archivo_vacio(self):
        with self.assertRaises(ValidationError):
            validar_video(archivo("video.mp4", b""))

    @mock.patch("multimedia.validacion.av.open")
    def test_rechaza_archivo_con_extension_pero_contenido_invalido(self, abrir):
        abrir.side_effect = av.FFmpegError(-2, "lectura simulada")
        with self.assertRaises(ValidationError):
            validar_video(archivo("video.mp4", b"texto plano"))

    def test_rechaza_archivo_mayor_a_50_mb(self):
        grande = archivo("video.mp4", b"0" * (50 * 1024 * 1024 + 1))
        with self.assertRaises(ValidationError):
            validar_video(grande)
