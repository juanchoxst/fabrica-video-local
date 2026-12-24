"""Look Packs de dirección de arte, banco tipográfico OFL y transiciones GSAP seek-safe.

Separa el MOTOR técnico (Estilo Maestro 1..5) de la DIRECCIÓN DE ARTE (Look Pack),
evitando que todos los vídeos compartan la misma paleta, fuentes y transiciones.

Todas las fuentes son SIL OFL (locales en recursos/fuentes/ -> hf_video/assets/fonts/).
Prohibida Bangers; nunca usa filter: drop-shadow().
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

# Banco oficial de fuentes aprobadas del estudio (OFL / Apache, sin Bangers)
FUENTES_ESTUDIO: tuple[dict[str, str], ...] = (
    {"familia": "JV_Montserrat", "archivo": "Montserrat-Variable.ttf", "peso": "100 900", "rol": "cuerpo"},
    {"familia": "JV_Oswald", "archivo": "Oswald-Variable.ttf", "peso": "200 700", "rol": "titular"},
    {"familia": "JV_Cinzel", "archivo": "Cinzel-Variable.ttf", "peso": "400 900", "rol": "epico"},
    {"familia": "JV_Bebas", "archivo": "BebasNeue-Regular.ttf", "peso": "400", "rol": "display"},
    {"familia": "JV_Anton", "archivo": "Anton-Regular.ttf", "peso": "400", "rol": "impacto"},
    {"familia": "JV_Playfair", "archivo": "PlayfairDisplay-Variable.ttf", "peso": "400 900", "rol": "editorial_serif"},
    {"familia": "JV_Lora", "archivo": "Lora-Variable.ttf", "peso": "400 700", "rol": "lectura_serif"},
    {"familia": "JV_SpaceGrotesk", "archivo": "SpaceGrotesk-Variable.ttf", "peso": "300 700", "rol": "tecnico"},
    {"familia": "JV_Syne", "archivo": "Syne-Variable.ttf", "peso": "400 800", "rol": "vanguardia"},
    {"familia": "JV_JetBrainsMono", "archivo": "JetBrainsMono-Variable.ttf", "peso": "100 800", "rol": "mono"},
    {"familia": "JV_PlusJakarta", "archivo": "PlusJakartaSans-Variable.ttf", "peso": "200 800", "rol": "ui_cuerpo"},
    {"familia": "JV_Bricolage", "archivo": "BricolageGrotesque-Variable.ttf", "peso": "200 800", "rol": "narrativo"},
    {"familia": "JV_Caveat", "archivo": "Caveat-Variable.ttf", "peso": "400 700", "rol": "manuscrita"},
    {"familia": "JV_Cormorant", "archivo": "CormorantGaramond-Variable.ttf", "peso": "300 700", "rol": "clasica_serif"},
    {"familia": "JV_Unbounded", "archivo": "Unbounded-Variable.ttf", "peso": "300 900", "rol": "display_moderno"},
    {"familia": "JV_ArchivoBlack", "archivo": "ArchivoBlack-Regular.ttf", "peso": "400", "rol": "impacto_viral"},
)

TRANSICIONES_VALIDAS = (
    "crossfade",
    "whip_izq",
    "whip_der",
    "zoom_snap",
    "cortina_luz",
    "mask_wipe",
    "match_cut",
    "iris_reveal",
    "corte_seco",
)

NIVELES_MOTION: dict[str, dict[str, float]] = {
    "bajo": {"dur_mul": 1.25, "stagger_mul": 1.30, "anticipo_pct": 0.0, "overshoot": 1.0},
    "medio": {"dur_mul": 1.00, "stagger_mul": 1.00, "anticipo_pct": 0.0, "overshoot": 1.35},
    "alto": {"dur_mul": 0.85, "stagger_mul": 0.80, "anticipo_pct": 4.0, "overshoot": 1.75},
}


def resolver_ritmo_motion(nivel: str | None = "medio") -> dict[str, float]:
    """Devuelve factores deterministas de ritmo/anticipación según dial bajo|medio|alto."""
    clave = (nivel or "medio").strip().lower()
    if clave not in NIVELES_MOTION:
        raise ValueError(f"Nivel de motion inválido '{clave}'. Usa: bajo, medio o alto.")
    return {"nivel": clave, **NIVELES_MOTION[clave]}

LOOK_PACKS: dict[str, dict[str, Any]] = {
    "codice_sacro": {
        "nombre": "Códice & Historia Épica",
        "descripcion": "Solemnidad cinematográfica para relatos bíblicos e historia antigua: Cinzel + Cormorant, obsidiana cálida, oro envejecido y pergamino.",
        "ideal_para": [1, 2, 3],
        "paleta_editorial": "tinta",
        "fuente_titulo": '"JV_Cinzel", "JV_Playfair", serif',
        "fuente_cuerpo": '"JV_PlusJakarta", "JV_Montserrat", sans-serif',
        "fuente_serif": '"JV_Cormorant", "JV_Lora", Georgia, serif',
        "fuente_mono": '"JV_JetBrainsMono", monospace',
        "fuente_mano": '"JV_Caveat", cursive',
        "fondo": "#0A0806",
        "fondo_sec": "#1A140E",
        "tinta": "#F8F3E6",
        "tinta_suave": "#D4C6AE",
        "acento": "#E5C169",
        "acento_2": "#B9382C",
        "papel": "#F3E8D0",
        "papel_fin": "#E3D1AE",
        "papel_tinta": "#1C160E",
        "resaltado": "#F3C95B",
        "transicion": "cortina_luz",
        "grano": 0.05,
        "vineta": 0.88,
        "radio": "0.45cqmin",
    },
    "prensa_archivo": {
        "nombre": "Prensa & Archivo Investigativo",
        "descripcion": "Editorial documental estilo prensa de investigación: Playfair + Lora + JetBrains Mono, carbón cálido, papel y rojo editorial.",
        "ideal_para": [3, 2, 5],
        "paleta_editorial": "tinta",
        "fuente_titulo": '"JV_Playfair", "JV_Oswald", Georgia, serif',
        "fuente_cuerpo": '"JV_PlusJakarta", "JV_Montserrat", sans-serif',
        "fuente_serif": '"JV_Lora", Georgia, serif',
        "fuente_mono": '"JV_JetBrainsMono", monospace',
        "fuente_mano": '"JV_Caveat", cursive',
        "fondo": "#0C0B0A",
        "fondo_sec": "#171411",
        "tinta": "#F6F1E7",
        "tinta_suave": "#C7BEB0",
        "acento": "#E0483E",
        "acento_2": "#E5B85C",
        "papel": "#F5EFE1",
        "papel_fin": "#E8DEC6",
        "papel_tinta": "#171411",
        "resaltado": "#F6CF57",
        "transicion": "zoom_snap",
        "grano": 0.055,
        "vineta": 0.84,
        "radio": "0.55cqmin",
    },
    "radar_tecnico": {
        "nombre": "Radar Técnico & Datos",
        "descripcion": "Precisión cartográfica, ciencia, escalas 3D y finanzas: Space Grotesk + JetBrains Mono, azul abismo, cian táctico y cortes limpios.",
        "ideal_para": [4],
        "paleta_editorial": "oceano",
        "fuente_titulo": '"JV_SpaceGrotesk", "JV_Oswald", sans-serif',
        "fuente_cuerpo": '"JV_PlusJakarta", "JV_Montserrat", sans-serif',
        "fuente_serif": '"JV_Lora", Georgia, serif',
        "fuente_mono": '"JV_JetBrainsMono", monospace',
        "fuente_mano": '"JV_Caveat", cursive',
        "fondo": "#050B14",
        "fondo_sec": "#0C1829",
        "tinta": "#F1F5F9",
        "tinta_suave": "#94A3B8",
        "acento": "#38BDF8",
        "acento_2": "#22C55E",
        "papel": "#ECF4FB",
        "papel_fin": "#DAE8F5",
        "papel_tinta": "#0B1626",
        "resaltado": "#7DD3FC",
        "transicion": "whip_izq",
        "grano": 0.032,
        "vineta": 0.78,
        "radio": "0.7cqmin",
    },
    "editorial_claro": {
        "nombre": "Editorial Limpio (Luz de Día)",
        "descripcion": "Alternativa luminosa sobre marfil limpio: Playfair + Plus Jakarta, grafito nítido y terracota editorial de revista.",
        "ideal_para": [1, 3, 4],
        "paleta_editorial": "marfil",
        "fuente_titulo": '"JV_Playfair", "JV_Oswald", serif',
        "fuente_cuerpo": '"JV_PlusJakarta", "JV_Montserrat", sans-serif',
        "fuente_serif": '"JV_Lora", Georgia, serif',
        "fuente_mono": '"JV_JetBrainsMono", monospace',
        "fuente_mano": '"JV_Caveat", cursive',
        "fondo": "#F5F0E6",
        "fondo_sec": "#E9E0CE",
        "tinta": "#16181D",
        "tinta_suave": "#4A4F5A",
        "acento": "#C84B31",
        "acento_2": "#1D4E89",
        "papel": "#FFFDF8",
        "papel_fin": "#F3EBDC",
        "papel_tinta": "#16181D",
        "resaltado": "#F9D65C",
        "transicion": "crossfade",
        "grano": 0.03,
        "vineta": 0.32,
        "radio": "0.65cqmin",
    },
    "impacto_viral": {
        "nombre": "Alto Impacto Viral",
        "descripcion": "Ritmo veloz para A-roll, opinión y ganchos de retención: Archivo Black + Montserrat, antracita oscuro y naranja/ámbar.",
        "ideal_para": [5, 1, 2],
        "paleta_editorial": "oceano",
        "fuente_titulo": '"JV_ArchivoBlack", "JV_Anton", "JV_Oswald", sans-serif',
        "fuente_cuerpo": '"JV_Montserrat", "JV_PlusJakarta", sans-serif',
        "fuente_serif": '"JV_Lora", Georgia, serif',
        "fuente_mono": '"JV_JetBrainsMono", monospace',
        "fuente_mano": '"JV_Caveat", cursive',
        "fondo": "#090B10",
        "fondo_sec": "#151923",
        "tinta": "#FFFFFF",
        "tinta_suave": "#CBD5E1",
        "acento": "#FF5A1F",
        "acento_2": "#FACC15",
        "papel": "#F9F5EB",
        "papel_fin": "#EDE5D2",
        "papel_tinta": "#121318",
        "resaltado": "#FACC15",
        "transicion": "zoom_snap",
        "grano": 0.04,
        "vineta": 0.85,
        "radio": "0.5cqmin",
    },
}

# Alias de compatibilidad para proyectos antiguos (no aparecen en el catálogo activo)
LOOK_PACK_ALIASES: dict[str, str] = {
    "cronica_ilustrada": "editorial_claro",
    "cine_3d_puro": "radar_tecnico",
    "vanguardia_cine": "impacto_viral",
    "cel_narrativo": "editorial_claro",
    "estudio_nocturno": "prensa_archivo",
}


def obtener_look_pack(nombre: str | None) -> dict[str, Any]:
    clave = (nombre or "prensa_archivo").strip()
    clave = LOOK_PACK_ALIASES.get(clave, clave)
    if clave not in LOOK_PACKS:
        validos = ", ".join(sorted(LOOK_PACKS))
        raise ValueError(f"Look Pack desconocido '{clave}'. Disponibles: {validos}")
    return {"id": clave, **LOOK_PACKS[clave]}


def css_variables_look_pack(pack: dict[str, Any]) -> str:
    """Devuelve bloque CSS :root / #root con variables del Look Pack activo."""
    return (
        f"    #root {{\n"
        f"      --lp-font-title: {pack['fuente_titulo']};\n"
        f"      --lp-font-body: {pack['fuente_cuerpo']};\n"
        f"      --lp-font-serif: {pack['fuente_serif']};\n"
        f"      --lp-font-mono: {pack['fuente_mono']};\n"
        f"      --lp-font-hand: {pack['fuente_mano']};\n"
        f"      --lp-bg: {pack['fondo']};\n"
        f"      --lp-bg-sec: {pack['fondo_sec']};\n"
        f"      --lp-ink: {pack['tinta']};\n"
        f"      --lp-ink-soft: {pack['tinta_suave']};\n"
        f"      --lp-accent: {pack['acento']};\n"
        f"      --lp-accent-2: {pack['acento_2']};\n"
        f"      --lp-paper: {pack['papel']};\n"
        f"      --lp-paper-end: {pack['papel_fin']};\n"
        f"      --lp-paper-ink: {pack['papel_tinta']};\n"
        f"      --lp-highlight: {pack['resaltado']};\n"
        f"      --lp-grain: {pack['grano']};\n"
        f"      --lp-vignette: {pack['vineta']};\n"
        f"      --lp-radius: {pack['radio']};\n"
        f"    }}\n"
    )


def generar_font_faces(fonts_dir: Path | None = None, *, incluir_todas_si_falta_dir: bool = True) -> str:
    """Genera reglas @font-face solo para fuentes realmente disponibles (cero 404)."""
    reglas: list[str] = []
    for f in FUENTES_ESTUDIO:
        if fonts_dir is not None and fonts_dir.is_dir():
            if not (fonts_dir / f["archivo"]).is_file():
                continue
        elif not incluir_todas_si_falta_dir and f["archivo"] not in (
            "Montserrat-Variable.ttf",
            "Oswald-Variable.ttf",
        ):
            continue
        reglas.append(
            f'      @font-face {{ font-family: "{f["familia"]}"; '
            f'src: url("assets/fonts/{f["archivo"]}") format("truetype"); '
            f'font-weight: {f["peso"]}; font-display: block; }}'
        )
    if not reglas:
        # Fallback mínimo garantizado para dry-run o montajes sin carpeta creada aún
        for f in FUENTES_ESTUDIO[:2]:
            reglas.append(
                f'      @font-face {{ font-family: "{f["familia"]}"; '
                f'src: url("assets/fonts/{f["archivo"]}") format("truetype"); '
                f'font-weight: {f["peso"]}; font-display: block; }}'
            )
    return "\n".join(reglas)


def animar_transicion(
    dom_id: str,
    start: float,
    dur: float,
    transicion: str = "crossfade",
    *,
    fade_in: float | None = None,
    fade_out: float | None = None,
) -> tuple[str, str]:
    """Devuelve (entrada_tl, salida_tl) GSAP seek-safe para el contenedor de escena."""
    tr = (transicion or "crossfade").strip().lower()
    if tr not in TRANSICIONES_VALIDAS:
        raise ValueError(f"Transición desconocida '{tr}'. Válidas: {', '.join(TRANSICIONES_VALIDAS)}")

    fi = round(fade_in if fade_in is not None else min(0.24, dur * 0.14), 3)
    fo = round(fade_out if fade_out is not None else min(0.20, dur * 0.12), 3)
    t_out = round(start + dur + 0.02, 3)

    if tr == "corte_seco":
        ent = f'tl.to("#{dom_id}",{{opacity:1,duration:0.04,ease:"none"}},{start:.3f})'
        sal = f'.to("#{dom_id}",{{opacity:0,duration:0.04,ease:"none"}},{t_out:.3f});'
        return ent, sal

    if tr == "whip_izq":
        t_whip = round(min(0.28, dur * 0.18), 3)
        ent = (
            f'tl.fromTo("#{dom_id}",{{opacity:0,xPercent:16,scale:1.04}},'
            f'{{opacity:1,xPercent:0,scale:1,duration:{t_whip},ease:"power4.out"}},{start:.3f})'
        )
        sal = f'.to("#{dom_id}",{{opacity:0,xPercent:-8,duration:{fo},ease:"power2.in"}},{t_out:.3f});'
        return ent, sal

    if tr == "whip_der":
        t_whip = round(min(0.28, dur * 0.18), 3)
        ent = (
            f'tl.fromTo("#{dom_id}",{{opacity:0,xPercent:-16,scale:1.04}},'
            f'{{opacity:1,xPercent:0,scale:1,duration:{t_whip},ease:"power4.out"}},{start:.3f})'
        )
        sal = f'.to("#{dom_id}",{{opacity:0,xPercent:8,duration:{fo},ease:"power2.in"}},{t_out:.3f});'
        return ent, sal

    if tr == "zoom_snap":
        t_snap = round(min(0.30, dur * 0.18), 3)
        ent = (
            f'tl.fromTo("#{dom_id}",{{opacity:0,scale:1.08}},'
            f'{{opacity:1,scale:1,duration:{t_snap},ease:"power4.out"}},{start:.3f})'
        )
        sal = f'.to("#{dom_id}",{{opacity:0,duration:{fo},ease:"power2.out"}},{t_out:.3f});'
        return ent, sal

    if tr == "cortina_luz":
        t_wipe = round(min(0.38, dur * 0.22), 3)
        ent = (
            f'tl.fromTo("#{dom_id}",{{opacity:1,clipPath:"inset(0% 0% 100% 0%)"}},'
            f'{{opacity:1,clipPath:"inset(0% 0% 0% 0%)",duration:{t_wipe},ease:"power3.out"}},{start:.3f})'
        )
        sal = f'.to("#{dom_id}",{{opacity:0,duration:{fo},ease:"power2.out"}},{t_out:.3f});'
        return ent, sal

    if tr == "mask_wipe":
        t_wipe = round(min(0.36, dur * 0.20), 3)
        ent = (
            f'tl.fromTo("#{dom_id}",{{opacity:1,clipPath:"inset(0% 100% 0% 0%)"}},'
            f'{{opacity:1,clipPath:"inset(0% 0% 0% 0%)",duration:{t_wipe},ease:"power3.out"}},{start:.3f})'
        )
        sal = (
            f'.to("#{dom_id}",{{clipPath:"inset(0% 0% 0% 100%)",opacity:0,duration:{fo},ease:"power2.in"}},{t_out:.3f});'
        )
        return ent, sal

    if tr == "match_cut":
        t_mc = round(min(0.26, dur * 0.16), 3)
        ent = (
            f'tl.fromTo("#{dom_id}",{{opacity:0,scale:0.93,y:18}},'
            f'{{opacity:1,scale:1,y:0,duration:{t_mc},ease:"power4.out"}},{start:.3f})'
        )
        sal = f'.to("#{dom_id}",{{opacity:0,scale:1.05,duration:{fo},ease:"power2.in"}},{t_out:.3f});'
        return ent, sal

    if tr == "iris_reveal":
        t_ir = round(min(0.42, dur * 0.24), 3)
        ent = (
            f'tl.fromTo("#{dom_id}",{{opacity:1,clipPath:"circle(0% at 50% 45%)"}},'
            f'{{opacity:1,clipPath:"circle(95% at 50% 45%)",duration:{t_ir},ease:"power3.out"}},{start:.3f})'
        )
        sal = f'.to("#{dom_id}",{{opacity:0,duration:{fo},ease:"power2.out"}},{t_out:.3f});'
        return ent, sal

    # crossfade por defecto
    ent = f'tl.to("#{dom_id}",{{opacity:1,duration:{fi},ease:"power2.out"}},{start:.3f})'
    sal = f'.to("#{dom_id}",{{opacity:0,duration:{fo},ease:"power2.out"}},{t_out:.3f});'
    return ent, sal
