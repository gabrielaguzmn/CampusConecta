import io
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APIClient, APITestCase

from eventos.models import Categoria
from vision.models import AnalisisVisual


def imagen_png(nombre="foto.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(buffer, "PNG")
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type="image/png")


@override_settings(
    VISION={
        "PROVEEDOR_PRINCIPAL": "groq",
        "PROVEEDOR_RESPALDO": "openrouter",
        "TIMEOUT_SEGUNDOS": 5,
        "MAX_REINTENTOS": 2,
        "CONFIANZA_MINIMA": 0.6,
        "MAX_BYTES": 5 * 1024 * 1024,
        "FORMATOS_PERMITIDOS": ("JPEG", "PNG"),
        "LADO_MAXIMO": 640,
        "CALIDAD_JPEG": 80,
        "CLASIFICADOR_VERSION": "test",
        "MAPEO_VERSION": "test",
    },
    GROQ_API_KEY="prueba",
    GROQ_MODEL="modelo-prueba",
    OPENROUTER_API_KEY="",
)
class AnalisisImagenTests(APITestCase):
    def setUp(self):
        self.usuario = None
        from cuentas.models import Usuario

        self.usuario = Usuario.objects.create_user(
            email="vision@campus.edu",
            password="clavesegura",
            nombre="Usuario Vision",
        )
        self.client.force_authenticate(self.usuario)
        self.categoria, _ = Categoria.objects.get_or_create(
            nombre="Cultura y arte",
            defaults={"activa": True},
        )

    def test_clasificacion_exitosa_y_reutilizacion_sha256(self):
        respuesta_modelo = {"categoria_id": self.categoria.pk, "confianza": 0.89, "motivo": "Obra visual"}
        with patch("vision.adaptadores.AdaptadorGroq.clasificar", return_value=respuesta_modelo) as clasificar:
            respuesta = self.client.post("/api/vision/analizar-imagen/", {"imagen": imagen_png()}, format="multipart")
            self.assertEqual(respuesta.status_code, 200)
            self.assertTrue(respuesta.data["suggestion_available"])
            self.assertEqual(respuesta.data["suggested_category"]["id"], self.categoria.pk)
            segunda = self.client.post(
                "/api/vision/analizar-imagen/",
                {"imagen": imagen_png("otra-foto.png")},
                format="multipart",
            )
            self.assertEqual(segunda.status_code, 200)
            self.assertEqual(clasificar.call_count, 1)

    def test_categoria_desactivada_no_se_sugiere(self):
        self.categoria.activa = False
        self.categoria.save()
        respuesta_modelo = {"categoria_id": self.categoria.pk, "confianza": 0.89, "motivo": "Actividad"}
        with patch("vision.adaptadores.AdaptadorGroq.clasificar", return_value=respuesta_modelo):
            respuesta = self.client.post("/api/vision/analizar-imagen/", {"imagen": imagen_png()}, format="multipart")
        self.assertEqual(respuesta.status_code, 200)
        self.assertFalse(respuesta.data["suggestion_available"])
        self.assertEqual(respuesta.data["status"], "NO_SUGGESTION")

    def test_confianza_baja_no_sugiere(self):
        respuesta_modelo = {"categoria_id": self.categoria.pk, "confianza": 0.2, "motivo": "No concluyente"}
        with patch("vision.adaptadores.AdaptadorGroq.clasificar", return_value=respuesta_modelo):
            respuesta = self.client.post("/api/vision/analizar-imagen/", {"imagen": imagen_png()}, format="multipart")
        self.assertFalse(respuesta.data["suggestion_available"])

    def test_fallo_del_proveedor_no_bloquea_la_publicacion(self):
        from multimedia.errores import ErrorAnalisis

        with patch("vision.adaptadores.AdaptadorGroq.clasificar", side_effect=ErrorAnalisis("Fallo")):
            respuesta = self.client.post("/api/vision/analizar-imagen/", {"imagen": imagen_png()}, format="multipart")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["status"], "FAILED")

    def test_requiere_autenticacion(self):
        cliente = APIClient()
        respuesta = cliente.post("/api/vision/analizar-imagen/", {"imagen": imagen_png()}, format="multipart")
        self.assertEqual(respuesta.status_code, 401)

    def test_archivo_invalido(self):
        archivo = SimpleUploadedFile("texto.png", b"esto no es una imagen", content_type="image/png")
        respuesta = self.client.post("/api/vision/analizar-imagen/", {"imagen": archivo}, format="multipart")
        self.assertEqual(respuesta.status_code, 400)
