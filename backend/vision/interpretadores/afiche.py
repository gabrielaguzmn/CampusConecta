"""Interpretador de afiches (C5): del texto OCR a sugerencias para los campos del evento.

Solo reglas (expresiones regulares y difflib), sin más IA. Regla de oro: no inventar. Lo que no se identifica
se devuelve como {"valor": None, "estado": "no_identificado"}; lo sugerido lleva confianza alta, media o baja.

Decisión documentada para fechas sin año: se sugiere la próxima ocurrencia a partir de hoy (incluido), con confianza
baja y `anio_inferido: true`, para que el usuario la confirme."""

import difflib
import logging
import re
import unicodedata
from datetime import date

log = logging.getLogger(__name__)

ALTA, MEDIA, BAJA = "alta", "media", "baja"
CONFIANZAS = [ALTA, MEDIA, BAJA]
NO_IDENTIFICADO = "no_identificado"
ESTADOS_SUGERENCIA = [NO_IDENTIFICADO]
CAMPOS = ["titulo", "fecha", "hora", "ubicacion", "descripcion"]

MESES = {
    "enero": 1, "ene": 1, "febrero": 2, "feb": 2, "marzo": 3, "mar": 3, "abril": 4, "abr": 4, "mayo": 5, "may": 5,
    "junio": 6, "jun": 6, "julio": 7, "jul": 7, "agosto": 8, "ago": 8, "septiembre": 9, "setiembre": 9, "sept": 9,
    "sep": 9, "set": 9, "octubre": 10, "oct": 10, "noviembre": 11, "nov": 11, "diciembre": 12, "dic": 12,
}
_MES = "|".join(sorted(MESES, key=len, reverse=True))
_SEP_RANGO = r"[ \t]*(?:-|–|—|y|al|a|hasta)[ \t]*"

# 15 de noviembre de 2027 · 15 noviembre · 15 y 16 de nov. · del 15 al 17 de noviembre
FECHA_DIA_MES = re.compile(
    rf"\b(?P<dia>\d{{1,2}})(?P<rango>{_SEP_RANGO}\d{{1,2}})?[ \t]*(?:de[ \t]+)?(?P<mes>{_MES})\.?"
    rf"(?:[ \t]*(?:de|del|,)?[ \t]*(?P<anio>\d{{4}}))?(?![a-z])"
)
# noviembre 15, 2027
FECHA_MES_DIA = re.compile(rf"\b(?P<mes>{_MES})\.?[ \t]+(?P<dia>\d{{1,2}})(?:[ \t]*(?:,|de|del)[ \t]*(?P<anio>\d{{4}}))?(?!\d)")
_NO_HORA = r"(?![ \t]*(?:[ap]\.?[ \t]?m|h(?![a-z])|hrs?(?![a-z])|horas))"
# 15/11/2027 · 15-11-27 · 15/11 · 15.11.2027 (con punto solo si trae año)
FECHA_NUMERICA = re.compile(
    rf"(?<![\d/.-])(?P<dia>\d{{1,2}})(?P<sep>[/-])(?P<mes>\d{{1,2}})(?:(?P=sep)(?P<anio>\d{{4}}|\d{{2}}))?(?![\d/])" + _NO_HORA
    + rf"|(?<![\d.])(?P<dia2>\d{{1,2}})\.(?P<mes2>\d{{1,2}})\.(?P<anio2>\d{{4}})(?!\d)"
)

_SUFIJO = r"(?:[ap]\.?[ \t]?m\.?|m\.?(?![a-z])|hrs?\.?(?![a-z])|horas|h(?![a-z\d]))"
_HORA = r"(?P<h{n}>\d{{1,2}})(?:[ \t]?(?P<sep{n}>[:h.])[ \t]?(?P<m{n}>\d{{2}}))?[ \t]?(?P<s{n}>" + _SUFIJO + ")?"
HORA_RANGO = re.compile(
    r"(?<![\d:])" + _HORA.format(n=1) + r"[ \t]*(?:-|–|—|a|al|hasta)[ \t]*" + _HORA.format(n=2) + r"(?![\d:])"
)
HORA_SOLA = re.compile(r"(?<![\d:])" + _HORA.format(n=1) + r"(?![\d:])")

CODIGO_CON_PREFIJO = re.compile(r"\b(?:edificio|edif\.?|bloque)\s*(?P<letra>[a-e])\s?-?(?P<num>\d{1,2})\b")
CODIGO_SOLO = re.compile(r"(?<![a-z\d])(?P<letra>[a-e])-?(?P<num>\d{1,2})(?![a-z\d])")
CORTE_DIFFLIB = 0.8

# Líneas que solo anuncian (institución, "presenta", "te invita"...): no son título ni descripción.
_PREAMBULO = (
    r"la|el|y|universidad del valle|univalle|bienestar universitario|presentan?|te invitan?|invitan?|"
    r"los invitan?|les invitan?|nos vemos|no te lo pierdas|entrada libre|evento gratuito"
)
PREAMBULO = re.compile(rf"^(?:(?:{_PREAMBULO})\W*)+$")


# --- Utilidades ---


def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes (los índices se conservan: un carácter de entrada → un carácter de salida)."""
    salida = []
    for c in texto:
        base = unicodedata.normalize("NFD", c.lower())[0]
        salida.append(base if base.isascii() else c.lower()[0])
    return "".join(salida)


def sugerido(valor, confianza: str, **extra) -> dict:
    return {"valor": valor, "confianza": confianza, **extra}


def no_identificado() -> dict:
    return {"valor": None, "estado": NO_IDENTIFICADO}


def _bajar(confianza: str) -> str:
    return {ALTA: MEDIA, MEDIA: BAJA, BAJA: BAJA}[confianza]


def _es_ruido(linea: str) -> bool:
    letras = sum(c.isalpha() for c in linea)
    utiles = sum(c.isalnum() or c.isspace() for c in linea)
    return letras < 3 or utiles / max(len(linea), 1) < 0.6


def _enmascarar(texto: str, tramos: list[tuple[int, int]]) -> str:
    caracteres = list(texto)
    for inicio, fin in tramos:
        caracteres[inicio:fin] = " " * (fin - inicio)
    return "".join(caracteres)


# --- Fecha ---


def _anio(valor: str | None) -> int | None:
    if not valor:
        return None
    anio = int(valor)
    return anio + 2000 if anio < 100 else anio


def _proxima_ocurrencia(dia: int, mes: int, hoy: date) -> date | None:
    for anio in (hoy.year, hoy.year + 1):
        try:
            candidata = date(anio, mes, dia)
        except ValueError:
            continue  # 29 de febrero en un año no bisiesto
        if candidata >= hoy:
            return candidata
    return None


def extraer_fecha(texto_norm: str, hoy: date) -> tuple[dict, list[tuple[int, int]]]:
    """Devuelve el campo `fecha` y los tramos del texto que son fechas (para no confundirlos con horas)."""
    candidatos = []  # (prioridad, posición, dia, mes, anio, es_rango, tramo)
    for m in FECHA_DIA_MES.finditer(texto_norm):
        candidatos.append((0, m.start(), int(m["dia"]), MESES[m["mes"]], _anio(m["anio"]), bool(m["rango"]), m.span()))
    for m in FECHA_MES_DIA.finditer(texto_norm):
        candidatos.append((0, m.start(), int(m["dia"]), MESES[m["mes"]], _anio(m["anio"]), False, m.span()))
    for m in FECHA_NUMERICA.finditer(texto_norm):
        if m["dia2"]:
            dia, mes, anio = int(m["dia2"]), int(m["mes2"]), _anio(m["anio2"])
        else:
            dia, mes, anio = int(m["dia"]), int(m["mes"]), _anio(m["anio"])
        candidatos.append((1, m.start(), dia, mes, anio, False, m.span()))
    tramos = [c[6] for c in candidatos]
    for prioridad, _pos, dia, mes, anio, es_rango, _tramo in sorted(candidatos, key=lambda c: (c[0], c[1])):
        if not 1 <= mes <= 12 or not 1 <= dia <= 31:
            continue
        if anio is not None:
            try:
                valor = date(anio, mes, dia)
            except ValueError:
                continue
            confianza = ALTA
            extra = {}
        else:
            valor = _proxima_ocurrencia(dia, mes, hoy)
            if valor is None:
                continue
            confianza = BAJA
            extra = {"anio_inferido": True}
        if es_rango:
            confianza = _bajar(confianza)
            extra["rango"] = True
        if prioridad == 1 and anio is None:
            confianza = BAJA
        return sugerido(valor.isoformat(), confianza, **extra), tramos
    return no_identificado(), tramos


# --- Hora ---


def _a_24h(hora: int, minutos: int, sufijo: str | None) -> tuple[int, int] | None:
    s = (sufijo or "").replace(".", "").replace(" ", "")
    if s in ("pm",) and hora < 12:
        hora += 12
    elif s == "am" and hora == 12:
        hora = 0
    if not (0 <= hora <= 23 and 0 <= minutos <= 59):
        return None
    if s in ("am", "pm") and not 1 <= (hora % 12 or 12) <= 12:
        return None
    return hora, minutos


def _token_hora(m, n: int, sufijo_heredado: str | None = None):
    """Valida un token de hora. Exige minutos (con ':' o 'h') o un sufijo (am/pm/m/h); si no, no es una hora."""
    hora, sep, minutos, sufijo = m[f"h{n}"], m[f"sep{n}"], m[f"m{n}"], m[f"s{n}"]
    sufijo = sufijo or sufijo_heredado
    if sep == "." and not sufijo:
        return None
    if not (minutos and sep in (":", "h", ".")) and not sufijo:
        return None
    s = (sufijo or "").replace(".", "").replace(" ", "")
    if s == "m" and int(hora) != 12:
        return None  # "m" solo es mediodía (12 m)
    convertida = _a_24h(int(hora), int(minutos or 0), sufijo)
    if convertida is None:
        return None
    explicita = s in ("am", "pm", "m", "h", "hr", "hrs", "horas") or convertida[0] >= 13 or convertida[0] == 0
    return convertida, explicita


def _formato(hm: tuple[int, int]) -> str:
    return f"{hm[0]:02d}:{hm[1]:02d}"


def extraer_hora(texto_norm: str) -> tuple[dict, list[tuple[int, int]]]:
    for m in HORA_RANGO.finditer(texto_norm):
        fin = _token_hora(m, 2)
        if not fin:
            continue
        inicio = _token_hora(m, 1, sufijo_heredado=m["s2"])
        if not inicio:
            continue
        (hi, exp_i), (hf, exp_f) = inicio, fin
        # "de 2 a 4 p.m.": si el inicio hereda p.m. pero quedaría después del fin, no se hereda.
        if hi > hf and not m["s1"]:
            sin_herencia = _token_hora(m, 1)
            if sin_herencia and sin_herencia[0] < hf:
                hi, exp_i = sin_herencia
        if hi >= hf:
            continue
        confianza = ALTA if exp_i and exp_f else MEDIA
        return sugerido({"inicio": _formato(hi), "fin": _formato(hf)}, confianza), [m.span()]
    for m in HORA_SOLA.finditer(texto_norm):
        token = _token_hora(m, 1)
        if not token:
            continue
        hm, explicita = token
        return sugerido({"inicio": _formato(hm), "fin": None}, ALTA if explicita else BAJA), [m.span()]
    return no_identificado(), []


# --- Ubicación ---


def _codigos(ubicacion: dict) -> list[str]:
    """"E:E27-E28" → ["e27", "e28"]. Solo códigos de edificio con letra de zona y número."""
    codigo = (ubicacion.get("codigo") or "").split(":")[-1]
    return [c.lower() for c in codigo.split("-") if re.fullmatch(r"[A-Ea-e]\d{1,2}", c)]


def extraer_ubicacion(texto_norm: str, catalogo: list[dict]) -> tuple[dict, list[tuple[int, int]]]:
    por_codigo = {}
    por_nombre = {}
    for ubicacion in catalogo:
        codigos = _codigos(ubicacion)
        for c in codigos:
            por_codigo.setdefault(c, ubicacion)
        nombre = normalizar(ubicacion["nombre"]).strip()
        # Los nombres genéricos ("Edificio E1") se resuelven por código: por similitud, E1 y E2 se confundirían.
        if not codigos and nombre:
            por_nombre.setdefault(nombre, ubicacion)

    def valor(ubicacion):
        return {"id": ubicacion["id"], "nombre": ubicacion["nombre"]}

    for m in CODIGO_CON_PREFIJO.finditer(texto_norm):
        ubicacion = por_codigo.get(f"{m['letra']}{int(m['num'])}")
        if ubicacion:
            return sugerido(valor(ubicacion), ALTA), [m.span()]

    mejor = None  # (ratio, ubicacion, tramo)
    nombres = list(por_nombre)
    for linea in re.finditer(r"[^\n]+", texto_norm):
        palabras = list(re.finditer(r"[a-z0-9ñ]+", linea.group()))
        for i in range(len(palabras)):
            for j in range(i + 1, min(i + 7, len(palabras) + 1)):
                inicio, fin = palabras[i].start(), palabras[j - 1].end()
                ventana = " ".join(p.group() for p in palabras[i:j])
                for nombre in difflib.get_close_matches(ventana, nombres, n=1, cutoff=CORTE_DIFFLIB):
                    ratio = difflib.SequenceMatcher(None, ventana, nombre).ratio()
                    if mejor is None or ratio > mejor[0]:
                        mejor = (ratio, por_nombre[nombre], (linea.start() + inicio, linea.start() + fin))
    if mejor:
        ratio, ubicacion, tramo = mejor
        confianza = ALTA if ratio >= 0.95 else MEDIA if ratio >= 0.87 else BAJA
        return sugerido(valor(ubicacion), confianza), [tramo]

    for m in CODIGO_SOLO.finditer(texto_norm):
        ubicacion = por_codigo.get(f"{m['letra']}{int(m['num'])}")
        if ubicacion:
            return sugerido(valor(ubicacion), MEDIA), [m.span()]
    return no_identificado(), []


# --- Título y descripción ---


def _lineas(texto: str) -> list[tuple[int, int, str]]:
    """(inicio, fin, texto limpio) de cada línea no vacía."""
    return [(m.start(), m.end(), " ".join(m.group().split())) for m in re.finditer(r"[^\n]+", texto) if m.group().strip()]


def _toca(linea: tuple[int, int, str], tramos: list[tuple[int, int]]) -> bool:
    return any(inicio < linea[1] and linea[0] < fin for inicio, fin in tramos)


def extraer_titulo_y_descripcion(texto: str, tramos_datos: list[tuple[int, int]]) -> tuple[dict, dict]:
    candidatas = []
    for linea in _lineas(texto):
        contenido = linea[2]
        normal = normalizar(contenido)
        if _es_ruido(contenido) or PREAMBULO.match(normal):
            continue
        if _toca(linea, tramos_datos):
            # La línea tiene fecha, hora o lugar: solo cuenta lo que sobre si es texto sustancial.
            inicio = linea[0]
            sobrante = _enmascarar(texto[linea[0] : linea[1]], [(max(a - inicio, 0), max(b - inicio, 0)) for a, b in tramos_datos])
            sobrante = re.sub(r"[\W\d_]+", " ", sobrante).strip()
            if len(sobrante.split()) < 4:
                continue
        candidatas.append(contenido)

    if not candidatas:
        return no_identificado(), no_identificado()

    titulo = candidatas[0]
    usadas = 1
    # Títulos partidos en dos líneas en mayúsculas: "FESTIVAL DE" / "JAZZ".
    if len(candidatas) > 1 and titulo.isupper() and candidatas[1].isupper() and len(titulo) + len(candidatas[1]) <= 80:
        titulo = f"{titulo} {candidatas[1]}"
        usadas = 2
    titulo = titulo[:200]
    confianza_titulo = MEDIA if len(titulo.split()) >= 2 else BAJA
    campo_titulo = sugerido(titulo, confianza_titulo)

    resto = candidatas[usadas:]
    campo_descripcion = sugerido("\n".join(resto)[:2000], BAJA if len(resto) == 1 and len(resto[0]) < 20 else MEDIA) if resto else no_identificado()
    return campo_titulo, campo_descripcion


# --- Punto de entrada ---


def interpretar_afiche(texto_ocr: str | None, catalogo_ubicaciones: list[dict], hoy: date | None = None) -> dict:
    """Función pura: texto OCR + catálogo [{id, nombre, codigo}] → {campo: sugerencia}. Nunca lanza excepciones."""
    hoy = hoy or date.today()
    campos = {campo: no_identificado() for campo in CAMPOS}
    texto = texto_ocr if isinstance(texto_ocr, str) else ""
    if not texto.strip():
        return campos
    texto_norm = normalizar(texto)
    tramos = []
    try:
        campos["fecha"], tramos_fecha = extraer_fecha(texto_norm, hoy)
        tramos += tramos_fecha
        enmascarado = _enmascarar(texto_norm, tramos_fecha)
        campos["hora"], tramos_hora = extraer_hora(enmascarado)
        tramos += tramos_hora
        enmascarado = _enmascarar(enmascarado, tramos_hora)
        campos["ubicacion"], tramos_lugar = extraer_ubicacion(enmascarado, catalogo_ubicaciones)
        tramos += tramos_lugar
        campos["titulo"], campos["descripcion"] = extraer_titulo_y_descripcion(texto, tramos)
    except Exception:
        # OCR muy ruidoso: se devuelve lo que se haya podido identificar, nunca un error.
        log.exception("No se pudo interpretar el afiche; se devuelven los campos identificados hasta el momento.")
    return campos
