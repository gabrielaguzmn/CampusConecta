import io
import json
import threading
import urllib.error
from unittest import mock

from django.db import connection
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings

from vision.models import AnalisisIA
from vision.providers import ErrorProveedor, FakeAdapter, GroqAdapter, OpenRouterAdapter, cadena_proveedores
from vision.services import analisis
from vision.tests.utiles import imagen_bytes


class ValidacionTests(SimpleTestCase):
    """CREATE-1 · C3 paso 1: tamaño, formato real y píxeles."""

    def test_acepta_png_y_jpeg_reales(self):
        self.assertEqual(analisis.validar_imagen(imagen_bytes("PNG")), "image/png")
        self.assertEqual(analisis.validar_imagen(imagen_bytes("JPEG")), "image/jpeg")

    def test_archivo_falso_con_extension_png(self):
        with self.assertRaises(analisis.ArchivoInvalido):
            analisis.validar_imagen(b"esto no es una imagen, aunque se llame afiche.png")

    def test_png_truncado(self):
        with self.assertRaises(analisis.ArchivoInvalido):
            analisis.validar_imagen(imagen_bytes("PNG", (200, 200))[:120])

    def test_mas_de_5_mb(self):
        with self.assertRaises(analisis.ArchivoDemasiadoGrande):
            analisis.validar_imagen(b"\x89PNG" + b"0" * (5 * 1024 * 1024))

    def test_formato_no_soportado(self):
        for formato in ["GIF", "BMP", "WEBP"]:
            with self.subTest(formato=formato), self.assertRaises(analisis.FormatoNoSoportado):
                analisis.validar_imagen(imagen_bytes(formato))

    @override_settings(VISION_MAX_PIXELES=100)
    def test_demasiados_pixeles(self):
        with self.assertRaises(analisis.ArchivoInvalido) as error:
            analisis.validar_imagen(imagen_bytes("PNG", (20, 20)))
        self.assertEqual(error.exception.get_codes(), "demasiados_pixeles")

    def test_huella_es_sha256_de_los_bytes_exactos(self):
        datos = imagen_bytes()
        self.assertEqual(analisis.calcular_huella(datos), analisis.calcular_huella(bytes(datos)))
        self.assertEqual(len(analisis.calcular_huella(datos)), 64)
        self.assertNotEqual(analisis.calcular_huella(datos), analisis.calcular_huella(datos[:-1] + b"\x00"))


class CacheYConmutacionTests(TestCase):
    """CREATE-1 · C3 pasos 2–6."""

    def test_misma_imagen_una_sola_llamada(self):
        groq = FakeAdapter("groq")
        datos = imagen_bytes()
        primero = analisis.analizar(datos, ["ocr"], [groq])
        segundo = analisis.analizar(datos, ["ocr"], [groq])
        self.assertEqual(groq.llamadas, 1)
        self.assertFalse(primero.desde_cache)
        self.assertTrue(segundo.desde_cache)
        self.assertEqual(primero.resultados, segundo.resultados)
        fila = AnalisisIA.objects.get()
        self.assertEqual((fila.estado, fila.version_modelo, fila.intentos), (AnalisisIA.COMPLETADO, "groq:ocr-demo", 1))
        self.assertEqual(set(fila.resultado), {"texto", "lineas"})  # solo lo reducido

    def test_un_byte_distinto_es_otra_llamada(self):
        groq = FakeAdapter("groq")
        analisis.analizar(imagen_bytes(color="red"), ["ocr"], [groq])
        analisis.analizar(imagen_bytes(color=(255, 0, 1)), ["ocr"], [groq])
        self.assertEqual(groq.llamadas, 2)

    def test_otro_modelo_configurado_no_reutiliza_la_cache(self):
        datos = imagen_bytes()
        analisis.analizar(datos, ["ocr"], [FakeAdapter("groq", modelo="v1")])
        nuevo = FakeAdapter("groq", modelo="v2")
        analisis.analizar(datos, ["ocr"], [nuevo])
        self.assertEqual(nuevo.llamadas, 1)

    def test_cuota_de_groq_conmuta_a_openrouter(self):
        groq = FakeAdapter("groq", error=ErrorProveedor.CUOTA)
        openrouter = FakeAdapter("openrouter", texto="Texto del respaldo")
        datos = imagen_bytes()
        resultado = analisis.analizar(datos, ["ocr"], [groq, openrouter])
        self.assertEqual(resultado.resultados["ocr"]["texto"], "Texto del respaldo")
        self.assertEqual((groq.llamadas, openrouter.llamadas), (1, 1))
        filas = {f.version_modelo: f for f in AnalisisIA.objects.all()}
        self.assertEqual((filas["groq:ocr-demo"].estado, filas["groq:ocr-demo"].codigo_error), (AnalisisIA.ERROR, "cuota"))
        self.assertEqual(filas["openrouter:ocr-demo"].estado, AnalisisIA.COMPLETADO)
        # El resultado del respaldo también evita gastar cuota después.
        analisis.analizar(datos, ["ocr"], [groq, openrouter])
        self.assertEqual((groq.llamadas, openrouter.llamadas), (1, 1))

    def test_cada_fallo_recuperable_conmuta(self):
        codigos = [ErrorProveedor.NO_DISPONIBLE, ErrorProveedor.TIMEOUT, ErrorProveedor.MODELO_RETIRADO, ErrorProveedor.RESPUESTA_INVALIDA]
        for i, codigo in enumerate(codigos):
            with self.subTest(codigo=codigo):
                respaldo = FakeAdapter("openrouter")
                # Una imagen distinta en cada caso para no reutilizar la caché.
                analisis.analizar(imagen_bytes(tamano=(10 + i, 10)), ["ocr"], [FakeAdapter("groq", error=codigo), respaldo])
                self.assertEqual(respaldo.llamadas, 1)

    def test_ambos_fallan_registra_error_y_se_puede_reintentar(self):
        groq = FakeAdapter("groq", error=ErrorProveedor.CUOTA)
        openrouter = FakeAdapter("openrouter", error=ErrorProveedor.TIMEOUT)
        datos = imagen_bytes()
        with self.assertRaises(analisis.AnalisisNoDisponible):
            analisis.analizar(datos, ["ocr"], [groq, openrouter])
        fila = AnalisisIA.objects.get()
        self.assertEqual((fila.estado, fila.codigo_error, fila.intentos), (AnalisisIA.ERROR, "cuota,timeout", 1))
        groq.error = None
        self.assertFalse(analisis.analizar(datos, ["ocr"], [groq, openrouter]).desde_cache)
        fila.refresh_from_db()
        self.assertEqual((fila.estado, fila.intentos), (AnalisisIA.COMPLETADO, 2))

    def test_sin_proveedores_configurados(self):
        with self.assertRaises(analisis.AnalisisNoDisponible):
            analisis.analizar(imagen_bytes(), ["ocr"], [])

    def test_imagen_invalida_no_llama_al_proveedor(self):
        groq = FakeAdapter("groq")
        with self.assertRaises(analisis.ArchivoInvalido):
            analisis.analizar(b"no es imagen", ["ocr"], [groq])
        self.assertEqual(groq.llamadas, 0)
        self.assertFalse(AnalisisIA.objects.exists())


class ConcurrenciaTests(TransactionTestCase):
    """CREATE-1 · C3: dos solicitudes simultáneas con la misma huella no duplican la llamada."""

    def test_solicitudes_simultaneas(self):
        groq = FakeAdapter("groq", demora=0.5)
        datos = imagen_bytes()
        barrera = threading.Barrier(2)
        resultados, errores = [], []

        def solicitar():
            try:
                barrera.wait()
                resultados.append(analisis.analizar(datos, ["ocr"], [groq]))
            except Exception as error:  # pragma: no cover - se reporta abajo
                errores.append(error)
            finally:
                connection.close()

        hilos = [threading.Thread(target=solicitar) for _ in range(2)]
        for hilo in hilos:
            hilo.start()
        for hilo in hilos:
            hilo.join(timeout=30)
        self.assertEqual(errores, [])
        self.assertEqual(groq.llamadas, 1)
        self.assertEqual(sorted(r.desde_cache for r in resultados), [False, True])
        self.assertEqual(AnalisisIA.objects.count(), 1)


class RespuestaHTTP:
    def __init__(self, cuerpo):
        self.cuerpo = json.dumps(cuerpo).encode()

    def read(self):
        return self.cuerpo

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def respuesta_chat(contenido):
    return RespuestaHTTP({"choices": [{"message": {"content": contenido}}]})


def error_http(codigo, cuerpo=b"{}"):
    return urllib.error.HTTPError("https://proveedor.test", codigo, "error", {}, io.BytesIO(cuerpo))


@mock.patch("vision.providers.openai_compatible.urllib.request.urlopen")
class AdaptadoresTests(SimpleTestCase):
    """CREATE-1 · C4: sin red; urlopen está simulado."""

    def adaptador(self):
        return GroqAdapter("llave-secreta", "modelo-x", timeout=12)

    def test_respuesta_con_fences_se_parsea(self, urlopen):
        urlopen.return_value = respuesta_chat('```json\n{"ocr": {"texto": "Hola\\nMundo"}}\n```')
        self.assertEqual(self.adaptador().analizar_imagen(b"img", "image/png", ["ocr"]), {"ocr": {"texto": "Hola\nMundo", "lineas": ["Hola", "Mundo"]}})
        peticion = urlopen.call_args.args[0]
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 12)
        cuerpo = json.loads(peticion.data)
        self.assertEqual(cuerpo["model"], "modelo-x")
        self.assertEqual(len([c for c in cuerpo["messages"][0]["content"] if c["type"] == "image_url"]), 1)

    def test_json_invalido_un_reintento_y_luego_error(self, urlopen):
        urlopen.side_effect = [respuesta_chat("no es json"), respuesta_chat('{"ocr": {"texto": "ok"}}')]
        self.assertEqual(self.adaptador().analizar_imagen(b"img", "image/png", ["ocr"])["ocr"]["texto"], "ok")
        urlopen.reset_mock()
        urlopen.side_effect = [respuesta_chat("no es json"), respuesta_chat('{"otra": 1}')]
        with self.assertRaises(ErrorProveedor) as error:
            self.adaptador().analizar_imagen(b"img", "image/png", ["ocr"])
        self.assertEqual(error.exception.codigo, ErrorProveedor.RESPUESTA_INVALIDA)
        self.assertEqual(urlopen.call_count, 2)

    def test_clasificacion_de_errores(self, urlopen):
        casos = [
            (error_http(429), ErrorProveedor.CUOTA),
            (error_http(503), ErrorProveedor.NO_DISPONIBLE),
            (error_http(401), ErrorProveedor.AUTENTICACION),
            (error_http(404), ErrorProveedor.MODELO_RETIRADO),
            (error_http(400, b'{"error": {"code": "model_decommissioned"}}'), ErrorProveedor.MODELO_RETIRADO),
            (TimeoutError(), ErrorProveedor.TIMEOUT),
            (urllib.error.URLError(TimeoutError()), ErrorProveedor.TIMEOUT),
            (urllib.error.URLError("sin red"), ErrorProveedor.NO_DISPONIBLE),
        ]
        for excepcion, codigo in casos:
            with self.subTest(codigo=codigo, excepcion=type(excepcion).__name__):
                urlopen.side_effect = excepcion
                with self.assertRaises(ErrorProveedor) as error:
                    self.adaptador().analizar_imagen(b"img", "image/png", ["ocr"])
                self.assertEqual(error.exception.codigo, codigo)
                self.assertNotIn("llave-secreta", str(error.exception))

    def test_sin_llave_o_modelo_no_llama(self, urlopen):
        for adaptador in [GroqAdapter("", "modelo", 10), OpenRouterAdapter("llave", "", 10)]:
            with self.assertRaises(ErrorProveedor) as error:
                adaptador.analizar_imagen(b"img", "image/png", ["ocr"])
            self.assertEqual(error.exception.codigo, ErrorProveedor.NO_CONFIGURADO)
        urlopen.assert_not_called()

    @override_settings(
        VISION_PROVEEDORES=["groq", "openrouter"],
        GROQ_API_KEY="g",
        GROQ_VISION_MODEL="modelo-groq",
        OPENROUTER_API_KEY="o",
        OPENROUTER_VISION_MODEL="modelo-libre:free",
        VISION_TIMEOUT_SECONDS=11,
    )
    def test_cadena_desde_settings(self, urlopen):
        cadena = cadena_proveedores()
        self.assertEqual([p.version_modelo for p in cadena], ["groq:modelo-groq", "openrouter:modelo-libre:free"])
        self.assertEqual(cadena[0].timeout, 11)
