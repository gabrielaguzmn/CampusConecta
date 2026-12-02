from datetime import date

from django.test import SimpleTestCase

from vision.interpretadores.afiche import interpretar_afiche
from vision.tests.utiles import CATALOGO

HOY = date(2026, 12, 1)


def interpretar(texto):
    return interpretar_afiche(texto, CATALOGO, hoy=HOY)


class FechaTests(SimpleTestCase):
    """CREATE-1 · C5: fechas en español, con y sin año."""

    def test_fechas_en_espanol(self):
        casos = [
            ("15 de noviembre de 2027", "2027-11-15"),
            ("Sábado 3 de Abril del 2027", "2027-04-03"),
            ("15 nov. 2027", "2027-11-15"),
            ("noviembre 15, 2027", "2027-11-15"),
            ("15/11/2027", "2027-11-15"),
            ("15-11-27", "2027-11-15"),
            ("15.11.2027", "2027-11-15"),
            ("1° de septiembre de 2027", None),  # el símbolo de ordinal rompe el patrón: no se inventa
        ]
        for texto, esperado in casos:
            with self.subTest(texto=texto):
                fecha = interpretar(texto)["fecha"]
                self.assertEqual(fecha["valor"], esperado)
                if esperado:
                    self.assertEqual(fecha["confianza"], "alta")
                    self.assertNotIn("anio_inferido", fecha)

    def test_fecha_sin_anio_se_marca_y_usa_la_proxima_ocurrencia(self):
        for texto, esperado in [("15 de noviembre", "2027-11-15"), ("viernes 5 dic", "2026-12-05"), ("15/11", "2027-11-15")]:
            with self.subTest(texto=texto):
                fecha = interpretar(texto)["fecha"]
                self.assertEqual(fecha["valor"], esperado)
                self.assertTrue(fecha["anio_inferido"])
                self.assertEqual(fecha["confianza"], "baja")

    def test_rango_de_dias_sugiere_el_primero_con_menos_confianza(self):
        fecha = interpretar("del 15 al 17 de noviembre de 2027")["fecha"]
        self.assertEqual(fecha["valor"], "2027-11-15")
        self.assertTrue(fecha["rango"])
        self.assertEqual(fecha["confianza"], "media")

    def test_fecha_imposible_no_se_sugiere(self):
        self.assertEqual(interpretar("31 de febrero de 2027")["fecha"]["estado"], "no_identificado")
        self.assertEqual(interpretar("45/13/2027")["fecha"]["estado"], "no_identificado")


class HoraTests(SimpleTestCase):
    """CREATE-1 · C5: horas en 12 y 24 h, con rangos."""

    def test_horas(self):
        casos = [
            ("4:00 p.m. a 6:00 p.m.", "16:00", "18:00", "alta"),
            ("de 2 a 4 pm", "14:00", "16:00", "alta"),
            ("10 a.m. a 12 m", "10:00", "12:00", "alta"),
            ("14:00 - 16:30 h", "14:00", "16:30", "alta"),
            ("14:00 a 16:00", "14:00", "16:00", "alta"),
            ("6 p.m.", "18:00", None, "alta"),
            ("12 m", "12:00", None, "alta"),
            ("18h30", "18:30", None, "alta"),
            ("9:30 AM", "09:30", None, "alta"),
            ("4:00", "04:00", None, "baja"),  # sin a.m./p.m. no se adivina la tarde
        ]
        for texto, inicio, fin, confianza in casos:
            with self.subTest(texto=texto):
                hora = interpretar(texto)["hora"]
                self.assertEqual(hora["valor"], {"inicio": inicio, "fin": fin})
                self.assertEqual(hora["confianza"], confianza)

    def test_numeros_que_no_son_horas(self):
        for texto in ["Cupo 30 personas", "Salón 2001", "Tel 3001234567", "15 de noviembre de 2027", "25:00", "15/11"]:
            with self.subTest(texto=texto):
                self.assertEqual(interpretar(texto)["hora"]["estado"], "no_identificado")


class UbicacionTests(SimpleTestCase):
    """CREATE-1 · C5: coincidencia con el catálogo de ubicaciones."""

    def test_nombre_exacto_y_con_error_ortografico(self):
        for texto, esperado in [
            ("Plazoleta Central", 1),
            ("plazoleta centrl", 1),
            ("En el Hall de los pasos perdido", 5),
            ("LAGO CENTRAL", 4),
        ]:
            with self.subTest(texto=texto):
                ubicacion = interpretar(texto)["ubicacion"]
                self.assertEqual(ubicacion["valor"]["id"], esperado)
                self.assertIn(ubicacion["confianza"], ["alta", "media", "baja"])

    def test_codigo_de_edificio(self):
        self.assertEqual(interpretar("Edificio E-28, salón 2001")["ubicacion"]["valor"], {"id": 3, "nombre": "Edificios E27 y E28"})
        self.assertEqual(interpretar("Edif. D12")["ubicacion"]["confianza"], "alta")
        self.assertEqual(interpretar("Salón 102 · E1")["ubicacion"]["valor"]["id"], 2)

    def test_lugar_inexistente_no_se_sugiere(self):
        for texto in ["Auditorio Ángel Zapata", "Edificio Z9", "Edificio E2", "Cafetería central", "de 2 a 4 pm"]:
            with self.subTest(texto=texto):
                self.assertEqual(interpretar(texto)["ubicacion"]["estado"], "no_identificado")


class AficheCompletoTests(SimpleTestCase):
    def test_afiche_tipico(self):
        campos = interpretar(
            "Univalle presenta\nFESTIVAL DE\nJAZZ\n15 de noviembre de 2027\n4:00 p.m. a 6:00 p.m.\n"
            "Plazoleta Central\nConcierto abierto con grupos estudiantiles."
        )
        self.assertEqual(campos["titulo"], {"valor": "FESTIVAL DE JAZZ", "confianza": "media"})
        self.assertEqual(campos["fecha"]["valor"], "2027-11-15")
        self.assertEqual(campos["hora"]["valor"], {"inicio": "16:00", "fin": "18:00"})
        self.assertEqual(campos["ubicacion"]["valor"]["id"], 1)
        self.assertEqual(campos["descripcion"]["valor"], "Concierto abierto con grupos estudiantiles.")

    def test_ningun_campo_inventado(self):
        """Sin fecha, hora ni lugar en el texto, esos campos quedan vacíos y señalados."""
        campos = interpretar("Club de lectura\nTrae tu libro favorito y comparte con la comunidad.")
        self.assertEqual(campos["titulo"]["valor"], "Club de lectura")
        for campo in ["fecha", "hora", "ubicacion"]:
            self.assertEqual(campos[campo], {"valor": None, "estado": "no_identificado"}, campo)

    def test_texto_vacio_o_ruidoso_no_falla(self):
        for texto in [None, "", "   \n  ", "@@##$$ %%\n..;;\n~~~", "lll|||", "1\n2\n3", "ñ" * 5000, "15 de\n\nnoviembre", 123]:
            with self.subTest(texto=repr(texto)[:30]):
                campos = interpretar_afiche(texto, CATALOGO, hoy=HOY)
                self.assertEqual(set(campos), {"titulo", "fecha", "hora", "ubicacion", "descripcion"})

    def test_catalogo_vacio(self):
        self.assertEqual(interpretar_afiche("Plazoleta Central", [], hoy=HOY)["ubicacion"]["estado"], "no_identificado")
