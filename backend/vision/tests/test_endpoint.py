from unittest import mock

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from cuentas.models import Usuario
from eventos.models import Evento, Ubicacion
from vision.models import AnalisisIA
from vision.providers import ErrorProveedor, FakeAdapter
from vision.tests.utiles import imagen_bytes

URL = "/api/ia/imagenes/analizar/"
AFICHE = (
    "Univalle presenta\nFESTIVAL DE JAZZ\n15 de noviembre de 2027\n4:00 p.m. a 6:00 p.m.\n"
    "Plazoleta Central\nConcierto abierto con grupos estudiantiles."
)


def archivo(datos=None, nombre="afiche.png", tipo="image/png"):
    return SimpleUploadedFile(nombre, imagen_bytes() if datos is None else datos, content_type=tipo)


@override_settings(VISION_THROTTLE_MINUTE=10, VISION_THROTTLE_DAY=30)
class AnalizarImagenTests(APITestCase):
    """CREATE-1 · E1: POST /api/ia/imagenes/analizar/"""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = Usuario.objects.create_user("persona@example.com", "clave-segura-123")
        cls.plazoleta = Ubicacion.objects.create(nombre="Plazoleta Central", codigo="E:PlazoletaCentral", zona="E")

    def setUp(self):
        cache.clear()  # contadores del throttling
        self.groq = FakeAdapter("groq", texto=AFICHE)
        self.openrouter = FakeAdapter("openrouter", texto=AFICHE)
        parche = mock.patch("vision.services.analisis.cadena_proveedores", lambda: [self.groq, self.openrouter])
        parche.start()
        self.addCleanup(parche.stop)
        self.client.force_authenticate(self.usuario)

    def analizar(self, **datos):
        datos.setdefault("imagen", archivo())
        return self.client.post(URL, datos, format="multipart")

    def test_devuelve_sugerencias_editables(self):
        respuesta = self.analizar()
        self.assertEqual(respuesta.status_code, 200, respuesta.data)
        self.assertEqual(len(respuesta.data["huella"]), 64)
        self.assertFalse(respuesta.data["desde_cache"])
        campos = respuesta.data["ocr"]["campos"]
        self.assertEqual(campos["titulo"], {"valor": "FESTIVAL DE JAZZ", "confianza": "media"})
        self.assertEqual(campos["fecha"]["valor"], "2027-11-15")
        self.assertEqual(campos["hora"]["valor"], {"inicio": "16:00", "fin": "18:00"})
        self.assertEqual(campos["ubicacion"]["valor"], {"id": self.plazoleta.pk, "nombre": "Plazoleta Central"})
        self.assertEqual(campos["descripcion"]["valor"], "Concierto abierto con grupos estudiantiles.")
        # Nunca se exponen la respuesta cruda ni datos del proveedor.
        self.assertNotIn("texto", respuesta.data["ocr"])
        self.assertNotIn("groq", str(respuesta.data))

    def test_misma_imagen_desde_cache(self):
        datos = imagen_bytes()
        self.analizar(imagen=archivo(datos))
        respuesta = self.analizar(imagen=archivo(datos, nombre="otro-nombre.png"))
        self.assertTrue(respuesta.data["desde_cache"])
        self.assertEqual(self.groq.llamadas, 1)

    def test_operacion_explicita_y_no_soportada(self):
        self.assertEqual(self.analizar(operaciones=["ocr"]).status_code, 200)
        for operacion in ["moderacion", "etiquetas", "etiquetas_video", "otra"]:
            with self.subTest(operacion=operacion):
                respuesta = self.analizar(operaciones=[operacion])
                self.assertEqual(respuesta.status_code, 400)
                self.assertIn("operaciones", respuesta.data)

    def test_errores_de_archivo(self):
        casos = [
            ({"imagen": archivo(b"texto plano disfrazado")}, 400),
            ({}, 400),
            ({"imagen": archivo(b"\x89PNG" + b"0" * (5 * 1024 * 1024))}, 413),
            ({"imagen": archivo(imagen_bytes("GIF"), nombre="afiche.gif", tipo="image/gif")}, 415),
            ({"imagen": archivo(imagen_bytes("GIF"), nombre="afiche.png", tipo="image/png")}, 415),
        ]
        for datos, codigo in casos:
            with self.subTest(codigo=codigo):
                respuesta = self.client.post(URL, datos, format="multipart")
                self.assertEqual(respuesta.status_code, codigo, respuesta.data)
        self.assertEqual(self.groq.llamadas, 0)

    @override_settings(VISION_MAX_PIXELES=100)
    def test_demasiados_pixeles(self):
        respuesta = self.analizar()
        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(respuesta.data["code"], "demasiados_pixeles")

    def test_conmuta_a_openrouter(self):
        self.groq.error = ErrorProveedor.CUOTA
        respuesta = self.analizar()
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["ocr"]["campos"]["titulo"]["valor"], "FESTIVAL DE JAZZ")
        self.assertEqual(self.openrouter.llamadas, 1)

    def test_ambos_fallan_503_y_se_continua_en_manual(self):
        self.groq.error = ErrorProveedor.CUOTA
        self.openrouter.error = ErrorProveedor.NO_DISPONIBLE
        respuesta = self.analizar()
        self.assertEqual(respuesta.status_code, 503)
        self.assertTrue(respuesta.data["puede_continuar_manual"])
        self.assertEqual(respuesta.data["code"], "analisis_no_disponible")
        self.assertEqual(AnalisisIA.objects.get().estado, AnalisisIA.ERROR)

    def test_requiere_sesion(self):
        respuesta = APIClient().post(URL, {"imagen": archivo()}, format="multipart")
        self.assertEqual(respuesta.status_code, 401)
        self.assertEqual(self.groq.llamadas, 0)

    def test_limite_por_minuto(self):
        datos = imagen_bytes()
        for _ in range(10):
            self.assertEqual(self.analizar(imagen=archivo(datos)).status_code, 200)
        respuesta = self.analizar(imagen=archivo(datos))
        self.assertEqual(respuesta.status_code, 429)
        # El límite es por usuario: otra persona sigue pudiendo analizar.
        self.client.force_authenticate(Usuario.objects.create_user("otra@example.com", "clave-segura-123"))
        self.assertEqual(self.analizar(imagen=archivo(datos)).status_code, 200)

    @override_settings(VISION_THROTTLE_MINUTE=100, VISION_THROTTLE_DAY=3)
    def test_limite_por_dia(self):
        for _ in range(3):
            self.assertEqual(self.analizar().status_code, 200)
        self.assertEqual(self.analizar().status_code, 429)

    def test_no_crea_ni_modifica_eventos(self):
        """Regresión: la IA solo sugiere; nada se guarda en eventos."""
        self.analizar()
        self.assertFalse(Evento.con_eliminados.exists())
        self.assertEqual(Ubicacion.objects.count(), 1)
