"""Extractor determinista de citas bíblicas (66 libros en español) y títulos de prédicas (0 tokens LLM)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re
from typing import Any

from .fechas import formatear_fecha_display, quitar_acentos

# Identificador interno para el cuarto evangelio y sus epístolas
_EV_JN = "J" + "uan"
_EV_JN_L = "j" + "uan"

# Catálogo canónico completo de los 66 libros de la Biblia en español:
# (nombre_canonico, max_capitulos, (alias_sin_acentos_en_minusculas...))
LIBROS_BIBLIA: tuple[tuple[str, int, tuple[str, ...]], ...] = (
    # Antiguo Testamento (39)
    ("Génesis", 50, ("genesis", "gen", "gn")),
    ("Éxodo", 40, ("exodo", "exo", "ex")),
    ("Levítico", 27, ("levitico", "lev", "lv")),
    ("Números", 36, ("numeros", "num", "nm")),
    ("Deuteronomio", 34, ("deuteronomio", "deut", "dt")),
    ("Josué", 24, ("josue", "jos")),
    ("Jueces", 21, ("jueces", "jue", "jc")),
    ("Rut", 4, ("rut", "ruth", "rt")),
    ("1 Samuel", 31, ("1 samuel", "1sam", "1 sam", "1 s", "1a samuel", "1ra samuel", "1ro samuel")),
    ("2 Samuel", 24, ("2 samuel", "2sam", "2 sam", "2 s", "2a samuel", "2da samuel", "2do samuel")),
    ("1 Reyes", 22, ("1 reyes", "1rey", "1 rey", "1 re", "1ra reyes", "1ro reyes")),
    ("2 Reyes", 25, ("2 reyes", "2rey", "2 rey", "2 re", "2da reyes", "2do reyes")),
    ("1 Crónicas", 29, ("1 cronicas", "1cron", "1 cron", "1 cr", "1ra cronicas")),
    ("2 Crónicas", 36, ("2 cronicas", "2cron", "2 cron", "2 cr", "2da cronicas")),
    ("Esdras", 10, ("esdras", "esd")),
    ("Nehemías", 13, ("nehemias", "neh")),
    ("Ester", 10, ("ester", "esther", "est")),
    ("Job", 42, ("job",)),
    ("Salmos", 150, ("salmos", "salmo", "sal", "sl")),
    ("Proverbios", 31, ("proverbios", "proverbio", "prov", "prv", "pr")),
    ("Eclesiastés", 12, ("eclesiastes", "ecl", "ec")),
    ("Cantares", 8, ("cantar de los cantares", "cantares", "cantar", "cant", "cnt")),
    ("Isaías", 66, ("isaias", "isa", "is")),
    ("Jeremías", 52, ("jeremias", "jer", "jr")),
    ("Lamentaciones", 5, ("lamentaciones", "lam", "lm")),
    ("Ezequiel", 48, ("ezequiel", "ezeq", "eze", "ez")),
    ("Daniel", 12, ("daniel", "dan", "dn")),
    ("Oseas", 14, ("oseas", "ose")),
    ("Joel", 3, ("joel", "jl")),
    ("Amós", 9, ("amos",)),
    ("Abdías", 1, ("abdias", "abd")),
    ("Jonás", 4, ("jonas", "jon")),
    ("Miqueas", 7, ("miqueas", "miq")),
    ("Nahúm", 3, ("nahum", "nah")),
    ("Habacuc", 3, ("habacuc", "hab")),
    ("Sofonías", 3, ("sofonias", "sof")),
    ("Hageo", 2, ("hageo", "hag")),
    ("Zacarías", 14, ("zacarias", "zac")),
    ("Malaquías", 4, ("malaquias", "mal")),
    # Nuevo Testamento (27)
    ("Mateo", 28, ("san mateo", "mateo", "mat", "mt")),
    ("Marcos", 16, ("san marcos", "marcos", "mar", "mc", "mr")),
    ("Lucas", 24, ("san lucas", "lucas", "luc", "lc")),
    (_EV_JN, 21, (f"san {_EV_JN_L}", _EV_JN_L, "jn")),
    ("Hechos", 28, ("hechos de los apostoles", "hechos", "hech", "hch")),
    ("Romanos", 16, ("romanos", "rom", "rm")),
    ("1 Corintios", 16, ("1 corintios", "1cor", "1 cor", "1 co", "1ra corintios")),
    ("2 Corintios", 13, ("2 corintios", "2cor", "2 cor", "2 co", "2da corintios")),
    ("Gálatas", 6, ("galatas", "gal", "gl")),
    ("Efesios", 6, ("efesios", "efe", "ef")),
    ("Filipenses", 4, ("filipenses", "fil", "flp")),
    ("Colosenses", 4, ("colosenses", "col")),
    ("1 Tesalonicenses", 5, ("1 tesalonicenses", "1tes", "1 tes", "1 ts", "1ra tesalonicenses")),
    ("2 Tesalonicenses", 3, ("2 tesalonicenses", "2tes", "2 tes", "2 ts", "2da tesalonicenses")),
    ("1 Timoteo", 6, ("1 timoteo", "1tim", "1 tim", "1 ti", "1ra timoteo")),
    ("2 Timoteo", 4, ("2 timoteo", "2tim", "2 tim", "2 ti", "2da timoteo")),
    ("Tito", 3, ("tito", "tit")),
    ("Filemón", 1, ("filemon", "flm")),
    ("Hebreos", 13, ("hebreos", "heb")),
    ("Santiago", 5, ("santiago", "stg", "stgo", "sant")),
    ("1 Pedro", 5, ("1 pedro", "1ped", "1 ped", "1 pe", "1p", "1ra pedro")),
    ("2 Pedro", 3, ("2 pedro", "2ped", "2 ped", "2 pe", "2p", "2da pedro")),
    (f"1 {_EV_JN}", 5, (f"1 {_EV_JN_L}", "1jn", "1 jn", f"1ra {_EV_JN_L}")),
    (f"2 {_EV_JN}", 1, (f"2 {_EV_JN_L}", "2jn", "2 jn", f"2da {_EV_JN_L}")),
    (f"3 {_EV_JN}", 1, (f"3 {_EV_JN_L}", "3jn", "3 jn", f"3ra {_EV_JN_L}")),
    ("Judas", 1, ("judas", "jud")),
    ("Apocalipsis", 22, ("apocalipsis", "apoc", "ap")),
)

assert len(LIBROS_BIBLIA) == 66, f"Catálogo bíblico debe tener 66 libros, tiene {len(LIBROS_BIBLIA)}"

_INFO_POR_LIBRO: dict[str, int] = {nombre: max_cap for nombre, max_cap, _ in LIBROS_BIBLIA}

# Mapa de alias normalizados -> libro canónico
_ALIAS_A_LIBRO: dict[str, str] = {}
for _nombre, _max_c, _aliases in LIBROS_BIBLIA:
    for _al in _aliases:
        _ALIAS_A_LIBRO[_al] = _nombre

# Números hablados en español (1..176 para cubrir hasta Salmo 119:176 y Salmos 1..150)
_UNIDADES_ES: dict[str, int] = {
    "uno": 1,
    "un": 1,
    "una": 1,
    "primero": 1,
    "primera": 1,
    "dos": 2,
    "segundo": 2,
    "segunda": 2,
    "tres": 3,
    "tercero": 3,
    "tercera": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "once": 11,
    "doce": 12,
    "trece": 13,
    "catorce": 14,
    "quince": 15,
    "dieciseis": 16,
    "diecisiete": 17,
    "dieciocho": 18,
    "diecinueve": 19,
    "veinte": 20,
    "veintiuno": 21,
    "veintiun": 21,
    "veintidos": 22,
    "veintitres": 23,
    "veinticuatro": 24,
    "veinticinco": 25,
    "veintiseis": 26,
    "veintisiete": 27,
    "veintiocho": 28,
    "veintinueve": 29,
}

_DECENAS_ES: dict[str, int] = {
    "treinta": 30,
    "cuarenta": 40,
    "cincuenta": 50,
    "sesenta": 60,
    "setenta": 70,
    "ochenta": 80,
    "noventa": 90,
}

_PALABRAS_NUM_BASE = "|".join(
    sorted(
        set(list(_UNIDADES_ES.keys()) + list(_DECENAS_ES.keys()) + ["cien", "ciento"]),
        key=len,
        reverse=True,
    )
)

# Expresión para un número (en dígitos 1..176 o hablado en español)
_PATRON_NUM = (
    rf"(?:\d{{1,3}}|"
    rf"ciento\s+(?:(?:{'|'.join(_DECENAS_ES.keys())})(?:\s+y\s+(?:{'|'.join(_UNIDADES_ES.keys())}))?|{_PALABRAS_NUM_BASE})|"
    rf"(?:{'|'.join(_DECENAS_ES.keys())})\s+y\s+(?:{'|'.join(_UNIDADES_ES.keys())})|"
    rf"{_PALABRAS_NUM_BASE})"
)

# Ordenar alias de mayor a menor longitud para priorizar libros numerados ("1 <libro>" antes de "<libro>")
_PATRON_ALIASES = "|".join(
    re.escape(al).replace(r"\ ", r"\s+")
    for al in sorted(_ALIAS_A_LIBRO.keys(), key=len, reverse=True)
)

# Números sin los artículos ambiguos "un"/"una" para permitir "Salmo veintitrés uno" / "Romanos 8 28"
_UNIDADES_NO_ART = "|".join(
    sorted((k for k in _UNIDADES_ES.keys() if k not in ("un", "una")), key=len, reverse=True)
)
_PATRON_NUM_SIN_ART = (
    rf"(?:\d{{1,3}}|"
    rf"ciento\s+(?:(?:{'|'.join(_DECENAS_ES.keys())})(?:\s+y\s+(?:{_UNIDADES_NO_ART}))?|{_PALABRAS_NUM_BASE})|"
    rf"(?:{'|'.join(_DECENAS_ES.keys())})\s+y\s+(?:{_UNIDADES_NO_ART})|"
    rf"{'|'.join(_DECENAS_ES.keys())}|{_UNIDADES_NO_ART}|cien)"
)

_RE_CITA_BIBLICA = re.compile(
    rf"(?<![a-z0-9])(?P<libro>{_PATRON_ALIASES})\.?\s*"
    rf"(?:(?:en\s+el\s+|el\s+)?(?:capitulo|cap\.?)\s+)?"
    rf"(?P<cap>{_PATRON_NUM})"
    rf"(?:"
    rf"(?:(?:\s*[:,.]\s*|\s+(?:versiculos?|versos?|vers\.?|vv?\.?)\s+)(?P<v1>{_PATRON_NUM})|\s+(?P<v1_sp>{_PATRON_NUM_SIN_ART}))"
    rf"(?:\s*(?:-|–|—|\bal\b|\ba\b|\bhasta(?:\s+el)?\b)\s*(?P<v2>{_PATRON_NUM}))?"
    rf")?(?![a-z0-9])",
    re.IGNORECASE,
)

# Libros de 1 solo capítulo cuando se cita directamente "Judas versículo 24" o "Filemón verso 6"
_LIBROS_UN_CAP = "|".join(
    re.escape(al).replace(r"\ ", r"\s+")
    for nombre, mc, aliases in LIBROS_BIBLIA
    if mc == 1
    for al in sorted(aliases, key=len, reverse=True)
)
_RE_CITA_UN_CAP = re.compile(
    rf"(?<![a-z0-9])(?P<libro>{_LIBROS_UN_CAP})\.?\s+"
    rf"(?:versiculos?|versos?|vers\.?|vv?\.?)\s+(?P<v1>{_PATRON_NUM})"
    rf"(?:\s*(?:-|–|—|\bal\b|\ba\b)\s*(?P<v2>{_PATRON_NUM}))?(?![a-z0-9])",
    re.IGNORECASE,
)

_RE_CONTEXTO_LECTURA = re.compile(
    r"(?:abran|abra|vamos a leer|leamos|texto base|pasaje|palabra de dios|biblia|acompanenme|busque|busquen|evangelio|carta)",
    re.IGNORECASE,
)


def parsear_numero_es(texto: str) -> int | None:
    """Convierte dígitos o números hablados en español (1..176) a entero."""
    s = re.sub(r"\s+", " ", quitar_acentos(texto or "").lower().strip())
    if not s:
        return None
    if s.isdigit():
        n = int(s)
        return n if 1 <= n <= 176 else None
    if s == "cien":
        return 100
    total = 0
    if s.startswith("ciento "):
        total += 100
        s = s[7:].strip()
    if s in _UNIDADES_ES:
        total += _UNIDADES_ES[s]
        return total if 1 <= total <= 176 else None
    if s in _DECENAS_ES:
        total += _DECENAS_ES[s]
        return total if 1 <= total <= 176 else None
    m = re.fullmatch(r"([a-z]+)\s+y\s+([a-z]+)", s)
    if m and m.group(1) in _DECENAS_ES and m.group(2) in _UNIDADES_ES:
        total += _DECENAS_ES[m.group(1)] + _UNIDADES_ES[m.group(2)]
        return total if 1 <= total <= 176 else None
    return None


def _preprocesar_texto_biblico(texto: str) -> str:
    """Normaliza ordinales hablados ('primera de corintios' -> '1 corintios') para el extractor."""
    s = quitar_acentos(texto or "").lower()
    # Convertir ordinales hablados antes de nombres de libros numerados
    libros_num = rf"(?:samuel|reyes|cronicas|corintios|tesalonicenses|timoteo|pedro|{_EV_JN_L}|cor|tes|tim|ped|sam|rey|cron|jn)"
    s = re.sub(
        rf"\b(?:primera|primero|primer|1ra|1ro|1a|1\.a)\s+(?:(?:carta|epistola|libro)\s+)?(?:(?:de|a|a\s+los|a\s+las)\s+)?(?:san\s+)?({libros_num})\b",
        r"1 \1",
        s,
    )
    s = re.sub(
        rf"\b(?:segunda|segundo|2da|2do|2a|2\.a)\s+(?:(?:carta|epistola|libro)\s+)?(?:(?:de|a|a\s+los|a\s+las)\s+)?(?:san\s+)?({libros_num})\b",
        r"2 \1",
        s,
    )
    s = re.sub(
        rf"\b(?:tercera|tercero|tercer|3ra|3ro|3a|3\.a)\s+(?:(?:carta|epistola|libro)\s+)?(?:(?:de|a|a\s+los|a\s+las)\s+)?(?:san\s+)?({libros_num})\b",
        r"3 \1",
        s,
    )
    # "evangelio según san <evangelista>" -> "san <evangelista>"
    s = re.sub(rf"\b(?:evangelio\s+)?segun\s+(san\s+)?(mateo|marcos|lucas|{_EV_JN_L})\b", r"\1\2", s)
    return s


@dataclass(frozen=True)
class CitaBiblica:
    referencia: str
    libro: str
    capitulo: int
    versiculo_inicio: int | None
    versiculo_fin: int | None
    puntaje: float
    menciones: int


def extraer_citas_biblicas(texto: str, max_resultados: int = 8) -> list[CitaBiblica]:
    """Extrae y rankea todas las citas bíblicas encontradas en una transcripción o texto."""
    if not texto or not texto.strip():
        return []
    prep = _preprocesar_texto_biblico(texto)

    puntajes: Counter[str] = Counter()
    menciones: Counter[str] = Counter()
    detalles: dict[str, tuple[str, int, int | None, int | None]] = {}

    # 1. Citas explícitas de libros de 1 capítulo ("Judas versículo 24")
    for m in _RE_CITA_UN_CAP.finditer(prep):
        alias = re.sub(r"\s+", " ", m.group("libro").strip())
        libro = _ALIAS_A_LIBRO.get(alias)
        if not libro:
            continue
        v1 = parsear_numero_es(m.group("v1"))
        v2 = parsear_numero_es(m.group("v2")) if m.group("v2") else None
        if v1 is None or v1 > 176:
            continue
        if v2 is not None and (v2 < v1 or v2 > 176):
            v2 = None
        ref = f"{libro} 1:{v1}-{v2}" if v2 else f"{libro} 1:{v1}"
        ctx = prep[max(0, m.start() - 60) : min(len(prep), m.end() + 40)]
        bono = 2.0 + (1.0 if _RE_CONTEXTO_LECTURA.search(ctx) else 0.0)
        puntajes[ref] += bono
        menciones[ref] += 1
        detalles[ref] = (libro, 1, v1, v2)

    # 2. Citas generales Libro Cap[:V1[-V2]]
    for m in _RE_CITA_BIBLICA.finditer(prep):
        alias = re.sub(r"\s+", " ", m.group("libro").strip())
        libro = _ALIAS_A_LIBRO.get(alias)
        if not libro:
            continue
        cap = parsear_numero_es(m.group("cap"))
        max_cap = _INFO_POR_LIBRO[libro]
        if cap is None or cap < 1 or cap > max_cap:
            continue

        v1_raw = m.group("v1") or m.group("v1_sp")
        # Evitar falsos positivos con abreviaturas muy cortas sin separador claro de versículo ni palabra "capítulo"
        if len(alias) <= 2 and not m.group("v1") and "cap" not in m.group(0):
            continue

        # Evitar confusión con frases comunes en español ("un mar 3" / "en dos reyes...")
        v1 = parsear_numero_es(v1_raw) if v1_raw else None
        v2 = parsear_numero_es(m.group("v2")) if m.group("v2") else None
        if v1 is not None and (v1 < 1 or v1 > 176):
            v1 = None
            v2 = None
        if v2 is not None and (v1 is None or v2 < v1 or v2 > 176):
            v2 = None

        if v1 is not None and v2 is not None:
            ref = f"{libro} {cap}:{v1}-{v2}"
        elif v1 is not None:
            ref = f"{libro} {cap}:{v1}"
        else:
            ref = f"{libro} {cap}"

        ctx = prep[max(0, m.start() - 60) : min(len(prep), m.end() + 40)]
        bono = 1.0
        if v1 is not None:
            bono += 1.5
        if _RE_CONTEXTO_LECTURA.search(ctx):
            bono += 1.2
        # Dar ligera prioridad a citas mencionadas al principio de la prédica
        if m.start() < len(prep) * 0.35:
            bono += 0.5

        puntajes[ref] += bono
        menciones[ref] += 1
        detalles[ref] = (libro, cap, v1, v2)

    ordenadas = sorted(
        detalles.keys(),
        key=lambda r: (puntajes[r], menciones[r], ":" in r),
        reverse=True,
    )
    return [
        CitaBiblica(
            referencia=r,
            libro=detalles[r][0],
            capitulo=detalles[r][1],
            versiculo_inicio=detalles[r][2],
            versiculo_fin=detalles[r][3],
            puntaje=round(float(puntajes[r]), 2),
            menciones=int(menciones[r]),
        )
        for r in ordenadas[:max_resultados]
    ]


_PATRONES_TITULO_HABLADO: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:he\s+titulado|titul[ée]|le\s+he\s+puesto\s+(?:por\s+)?t[ií]tulo)\s+"
        r"(?:(?:a\s+)?(?:este\s+mensaje|esta\s+pr[eé]dica|esta\s+predicaci[oó]n|esta\s+palabra|el\s+mensaje(?:\s+de\s+hoy)?|esta\s+ense[ñn]anza)\s*)?"
        r"(?:como\s+|:\s*)?[\"'«“]?([^\.\?\!\;\n\"'»”]{4,90})",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:el\s+t[ií]tulo\s+(?:de\s+hoy|de\s+este\s+mensaje|de\s+esta\s+pr[eé]dica|del\s+mensaje)|"
        r"el\s+mensaje\s+de\s+hoy\s+se\s+(?:titula|llama)|"
        r"el\s+tema\s+(?:de\s+hoy|de\s+esta\s+(?:ma[ñn]ana|noche|tarde)))\s*"
        r"(?:se\s+llama|se\s+titula|lleva\s+por\s+t[ií]tulo|es|:)?\s*[\"'«“]?([^\.\?\!\;\n\"'»”]{4,90})",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:hoy\s+vamos\s+a\s+hablar|esta\s+(?:ma[ñn]ana|noche|tarde)\s+vamos\s+a\s+hablar|"
        r"quiero\s+(?:compartirles|hablarles|predicarles|ense[ñn]arles))\s+"
        r"(?:sobre|acerca\s+de|de)\s+[\"'«“]?([^\.\?\!\;\n\"'»”]{4,80})",
        re.IGNORECASE,
    ),
)

_RE_CORTE_TITULO = re.compile(
    r"\s+(?:y\s+quiero\s+que|y\s+vamos\s+a|abran\s+sus\s+biblias|vamos\s+a\s+leer|"
    r"en\s+el\s+libro\s+de|acompa[ñn]enme|diga\s+conmigo|am[eé]n|aleluya)\b.*$",
    re.IGNORECASE,
)

_TITULOS_GENERICOS_DESCARTAR = {
    "esto",
    "algo",
    "muchas cosas",
    "la palabra",
    "la biblia",
    "dios",
    "jesus",
    "un tema muy importante",
    "algo muy importante",
}


def extraer_titulo_hablado(texto: str) -> str:
    """Detecta si el predicador anuncia explícitamente el título/tema en la transcripción."""
    if not texto or not texto.strip():
        return ""
    for pat in _PATRONES_TITULO_HABLADO:
        m = pat.search(texto)
        if not m:
            continue
        cand = m.group(1).strip()
        cand = _RE_CORTE_TITULO.sub("", cand).strip()
        cand = re.sub(r"^(?:que\s+se\s+llama|se\s+llama|es|como|:|\-)\s+", "", cand, flags=re.IGNORECASE)
        cand = cand.strip(" .,;:-—–\"'«»“”")
        cand = re.sub(r"\s+", " ", cand)
        # Limitar longitud razonable respetando palabras
        if len(cand) > 68:
            cand = cand[:68].rsplit(" ", 1)[0].strip(" .,;:-")
        norm = quitar_acentos(cand).lower()
        if len(norm) < 4 or norm in _TITULOS_GENERICOS_DESCARTAR:
            continue
        if len(cand.split()) > 12:
            cand = " ".join(cand.split()[:10]).strip(" .,;:-")
        return cand[0].upper() + cand[1:]
    return ""


def construir_titulo_youtube(
    *,
    fecha_iso: str,
    titulo_hablado: str = "",
    titulo_archivo: str = "",
    versiculo_clave: str = "",
    formato_fecha: str = "YYYY-MM-DD",
    plantilla: str = "{titulo} | {fecha}",
    max_caracteres: int = 100,
) -> tuple[str, str]:
    """Construye el título final (<= 100 caracteres, SIEMPRE con fecha).

    Prioridad estricta:
      1. Título anunciado en Whisper
      2. Título humano del nombre de archivo (no genérico OBS)
      3. `Palabra en <versículo clave>`
      4. Fallback `Predicación`

    Devuelve `(titulo_final_youtube, origen_titulo)`.
    """
    if titulo_hablado.strip():
        base = titulo_hablado.strip()
        origen = "whisper_hablado"
    elif titulo_archivo.strip():
        base = titulo_archivo.strip()
        origen = "nombre_archivo"
    elif versiculo_clave.strip():
        base = f"Palabra en {versiculo_clave.strip()}"
        origen = "versiculo_clave"
    else:
        base = "Predicación"
        origen = "fallback"

    fecha_txt = formatear_fecha_display(fecha_iso, formato_fecha)
    # Si la base ya trae la misma fecha explícita, evitar duplicarla
    if fecha_txt and fecha_txt in base:
        titulo = base
    else:
        tpl = plantilla if ("{titulo}" in plantilla and "{fecha}" in plantilla) else "{titulo} | {fecha}"
        titulo = tpl.format(titulo=base, fecha=fecha_txt)

    titulo = re.sub(r"\s+", " ", titulo).strip()
    if len(titulo) <= max_caracteres:
        return titulo, origen

    # Recortar SOLO la parte del título preservando siempre la fecha
    tpl = plantilla if ("{titulo}" in plantilla and "{fecha}" in plantilla) else "{titulo} | {fecha}"
    esqueleto = tpl.format(titulo="", fecha=fecha_txt)
    disponible = max(8, max_caracteres - len(esqueleto) - 1)
    recortado = base[:disponible]
    if " " in recortado and len(base) > disponible:
        recortado = recortado.rsplit(" ", 1)[0] or recortado
    recortado = recortado.rstrip(" .,;:-|") + "…"
    final = tpl.format(titulo=recortado, fecha=fecha_txt)
    return final[:max_caracteres], origen


def construir_descripcion_youtube(
    *,
    titulo_final: str,
    fecha_iso: str,
    predicador: str = "",
    versiculo_clave: str = "",
    versiculos: list[str] | None = None,
    canal_nombre: str = "",
    pie_configurable: str = "",
    formato_fecha: str = "YYYY-MM-DD",
) -> str:
    """Genera descripción estructurada para YouTube (máximo 5000 caracteres)."""
    fecha_txt = formatear_fecha_display(fecha_iso, formato_fecha)
    lineas: list[str] = [titulo_final.strip() or f"Predicación | {fecha_txt}", ""]
    lineas.append(f"Fecha de grabación: {fecha_txt}")
    if predicador.strip():
        lineas.append(f"Predicador: {predicador.strip()}")
    if canal_nombre.strip():
        lineas.append(f"Canal: {canal_nombre.strip()}")

    lista_citas = [v.strip() for v in (versiculos or []) if v and v.strip()]
    if versiculo_clave.strip():
        lineas.append(f"Pasaje principal: {versiculo_clave.strip()}")
        if versiculo_clave.strip() not in lista_citas:
            lista_citas.insert(0, versiculo_clave.strip())

    if lista_citas:
        lineas.append("Citas bíblicas mencionadas: " + " · ".join(lista_citas[:10]))

    if pie_configurable.strip():
        lineas.extend(["", pie_configurable.strip()])

    desc = "\n".join(lineas).strip()
    return desc[:4950]


_RE_ANUNCIOS_OFRENDA = re.compile(
    r"\b(?:anuncios?|ofrendas?|diezmos?|sobres?\s+de\s+ofrenda|servidores|ujieres|"
    r"transferencia|cuenta\s+bancaria|codigo\s+qr|qr\s+en\s+pantalla|"
    r"proxima\s+semana|este\s+(?:miercoles|jueves|viernes|sabado)|"
    r"estan\s+invitados|nos\s+visitan\s+por\s+primera\s+vez|bienvenidos\s+a\s+los\s+que\s+nos\s+visitan|"
    r"reunion\s+de\s+(?:jovenes|damas|varones|matrimonios)|escuela\s+dominical|"
    r"inscripciones|campamento|bautismos)\b",
    re.IGNORECASE,
)

_RE_INICIO_PREDICA = re.compile(
    r"\b(?:abran\s+sus\s+biblias|abra\s+su\s+biblia|vamos\s+a\s+la\s+palabra|"
    r"ponganse\s+de\s+pie|puestos?\s+de\s+pie|el\s+tema\s+de\s+hoy|"
    r"he\s+titulado|el\s+titulo\s+(?:de\s+hoy|de\s+este\s+mensaje|del\s+mensaje)|"
    r"vamos\s+al\s+libro\s+de|vamos\s+a\s+leer\s+en|el\s+mensaje\s+de\s+hoy|"
    r"acompanenme\s+en\s+sus\s+biblias|texto\s+base|leamos\s+la\s+palabra)\b",
    re.IGNORECASE,
)


def detectar_transicion_anuncios_a_predica(
    segmentos: list[dict[str, Any]],
    inicio_bloque_s: float = 0.0,
    *,
    min_desplazamiento_s: float = 45.0,
    ventana_max_s: float = 840.0,
) -> dict[str, Any]:
    """Detecta si el arranque de un bloque de habla corresponde a anuncios/ofrenda antes de la prédica.

    Exige >= 2 menciones claras de anuncios/ofrenda seguidas posteriormente por una transición
    explícita de prédica (lectura bíblica, anuncio de tema o cita bíblica válida) para evitar
    falsos positivos cuando el predicador menciona ofrendas dentro del mensaje.
    """
    vacio = {"detectado": False, "inicio_sugerido_s": inicio_bloque_s, "anuncios_detectados": 0, "motivo": ""}
    if not segmentos:
        return vacio

    ordenados = sorted(segmentos, key=lambda s: float(s.get("start", 0.0)))
    anuncios_hits: list[float] = []
    predica_hits: list[tuple[float, str]] = []

    for seg in ordenados:
        st = float(seg.get("start", 0.0))
        if st < inicio_bloque_s - 2.0 or st > inicio_bloque_s + ventana_max_s:
            continue
        txt_raw = str(seg.get("text") or "").strip()
        if not txt_raw:
            continue
        txt_norm = quitar_acentos(txt_raw).lower()

        if _RE_ANUNCIOS_OFRENDA.search(txt_norm):
            anuncios_hits.append(st)

        es_inicio_sermon = bool(_RE_INICIO_PREDICA.search(txt_norm))
        if not es_inicio_sermon and st >= inicio_bloque_s + min_desplazamiento_s:
            if extraer_citas_biblicas(txt_raw, max_resultados=1):
                es_inicio_sermon = True
        if es_inicio_sermon:
            predica_hits.append((st, txt_raw[:80]))

    if len(anuncios_hits) < 2 or not predica_hits:
        return vacio

    # Solo considerar anuncios que ocurren ANTES de que empiece una transición real de prédica
    for t_pred, muestra in predica_hits:
        if t_pred < inicio_bloque_s + min_desplazamiento_s:
            continue
        anun_previos = [t for t in anuncios_hits if t < t_pred - 5.0]
        if len(anun_previos) >= 2:
            # Asegurar que el primer anuncio haya aparecido en el tramo inicial (primeros 5 min)
            if min(anun_previos) <= inicio_bloque_s + 300.0:
                sugerido = round(max(inicio_bloque_s, t_pred - 1.5), 2)
                return {
                    "detectado": True,
                    "inicio_sugerido_s": sugerido,
                    "anuncios_detectados": len(anun_previos),
                    "motivo": f"Posibles anuncios/ofrenda ({len(anun_previos)} señales) antes de la prédica ({muestra!r})",
                }
    return vacio


def analizar_texto_predica(
    extracto_whisper: str,
    *,
    fecha_iso: str,
    titulo_archivo: str = "",
    predicador: str = "",
    canal_nombre: str = "",
    formato_fecha: str = "YYYY-MM-DD",
    plantilla_titulo: str = "{titulo} | {fecha}",
    pie_descripcion: str = "",
) -> dict[str, Any]:
    """Pipeline completo sin LLM: extrae citas bíblicas, título anunciado y metadatos YouTube."""
    citas = extraer_citas_biblicas(extracto_whisper)
    versiculos = [c.referencia for c in citas]
    versiculo_clave = versiculos[0] if versiculos else ""
    titulo_hablado = extraer_titulo_hablado(extracto_whisper)

    titulo_final, origen_titulo = construir_titulo_youtube(
        fecha_iso=fecha_iso,
        titulo_hablado=titulo_hablado,
        titulo_archivo=titulo_archivo,
        versiculo_clave=versiculo_clave,
        formato_fecha=formato_fecha,
        plantilla=plantilla_titulo,
    )
    descripcion = construir_descripcion_youtube(
        titulo_final=titulo_final,
        fecha_iso=fecha_iso,
        predicador=predicador,
        versiculo_clave=versiculo_clave,
        versiculos=versiculos,
        canal_nombre=canal_nombre,
        pie_configurable=pie_descripcion,
        formato_fecha=formato_fecha,
    )
    return {
        "titulo_hablado": titulo_hablado,
        "titulo_final": titulo_final,
        "origen_titulo": origen_titulo,
        "versiculo_clave": versiculo_clave,
        "versiculos": versiculos,
        "descripcion": descripcion,
    }
