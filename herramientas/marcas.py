import json, html, re
from pathlib import Path

_MARCAS_LOCAL = Path(__file__).with_suffix(".json")
_MARCAS_EJEMPLO = Path(__file__).with_name("marcas.ejemplo.json")
MARCAS = json.loads(
    (_MARCAS_LOCAL if _MARCAS_LOCAL.is_file() else _MARCAS_EJEMPLO).read_text(
        encoding="utf-8-sig"
    )
)


def obtener(marca):
    if isinstance(marca, str):
        if marca not in MARCAS:
            raise ValueError(
                "Marca desconocida. Usa un objeto con nombre y logo local."
            )
        return MARCAS[marca]
    if (
        not isinstance(marca, dict)
        or not marca.get("nombre")
        or not re.fullmatch(r"assets/[\w ./-]+\.(svg|png|webp)", marca.get("logo", ""))
        or ".." in marca["logo"]
    ):
        raise ValueError("Marca personalizada inválida")
    return {"nombre": marca["nombre"], "logo": marca["logo"]}


def capas(m, w, h, total, inicio=0):
    fin = round(total - m.get("segundos", 0), 3)
    if fin <= 0:
        raise ValueError("Duración insuficiente")

    def comp(cid, archivo, t, d, track):
        return f'<div id="{cid}" class="scene-host clip" data-composition-id="{cid}" data-composition-src="compositions/{archivo}.html" data-start="{t:.3f}" data-duration="{d:.3f}" data-track-index="{track}" data-track-kind="graphics" data-width="{w}" data-height="{h}" style="z-index:50"></div>'

    if "logo" in m:
        return f'<img id="logo_cliente" class="clip" src="{html.escape(m["logo"])}" alt="{html.escape(m["nombre"])}" data-start="0" data-duration="{total}" data-track-index="5" style="position:absolute;left:6%;top:10%;width:14%;max-height:10%;object-fit:contain;z-index:50">'
    if not m:
        return ""
    dur = m.get("duracion", fin)
    if inicio < 0 or inicio + dur > fin + 0.001:
        raise ValueError("Marca fuera del contenido")
    return comp(m["capa"], m["archivo"], inicio, dur, 5) + comp(
        m["outro"], "outro_marca", fin, m["segundos"], 6
    )
