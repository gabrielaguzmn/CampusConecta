from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from unittest import mock

from eventos.models import Categoria
from multimedia.models import VideoEvento
from multimedia import servicios


@override_settings(VIDEO={"MAX_BYTES": 52428800, "MAX_SEGUNDOS": 60, "ANALISIS_TIMEOUT_SEGUNDOS": 600,
                          "CONFIANZA_MINIMA": 0.6, "ANALISIS_EN_HILO": False})
class EstadoVideoTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("video@example.com", "clave-segura-123")

    def test_video_nuevo_inicia_pendiente(self):
        video = VideoEvento.objects.create(
            creador=self.usuario,
            archivo="videos/prueba.mp4",
            tipo_contenido="video/mp4",
        )
        self.assertEqual(video.estado, VideoEvento.PENDIENTE)
        self.assertIsNone(video.tipo_actividad)
        self.assertIsNone(video.confianza)

    def test_vencido_pasa_a_error(self):
        video = VideoEvento.objects.create(
            creador=self.usuario,
            archivo="videos/prueba.mp4",
            tipo_contenido="video/mp4",
        )
        video.subido_en = video.subido_en - __import__("datetime").timedelta(seconds=661)
        video.save(update_fields=["subido_en"])
        servicios.marcar_vencido(video)
        video.refresh_from_db()
        self.assertEqual(video.estado, VideoEvento.ERROR)

    @mock.patch("multimedia.servicios.extraer_fotogramas", return_value=[b"jpeg"])
    @mock.patch("multimedia.servicios.clasificador")
    @mock.patch("multimedia.servicios.categorias_sugeribles")
    def test_error_de_clasificacion_guarda_estado_error(self, categorias, clasificador, extraer):
        categoria, _ = Categoria.objects.get_or_create(nombre="Talleres", defaults={"activa": True})
        categorias.return_value = [categoria]
        clasificador.return_value.clasificar.side_effect = RuntimeError("modelo no disponible")
        video = VideoEvento.objects.create(
            creador=self.usuario,
            archivo="videos/prueba.mp4",
            tipo_contenido="video/mp4",
        )
        with mock.patch("multimedia.servicios.almacenamiento") as almacenamiento:
            almacenamiento.return_value.ruta.return_value = "/tmp/video.mp4"
            servicios.analizar(video.pk, video.token)
        video.refresh_from_db()
        self.assertEqual(video.estado, VideoEvento.ERROR)
