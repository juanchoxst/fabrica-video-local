"""Control editorial en CPU sobre la lista de planos, sin producir medios."""

from collections import Counter
import math
import json
from pathlib import Path
from marcas import obtener


def cargar_plan(ruta):
    """Carga una única vista del plan para revisión, caché y compilación."""
    ruta = Path(ruta)
    plan = json.loads(ruta.read_text(encoding="utf-8-sig"))
    lateral = ruta.with_suffix(".parametros.json")
    if not lateral.exists():
        return plan
    perfiles = json.loads(lateral.read_text(encoding="utf-8-sig"))
    if not isinstance(perfiles, dict):
        raise ValueError(f"{lateral.name} debe contener un objeto por ID de escena")
    for numero, escena in enumerate(plan["escenas"], 1):
        clave = escena.get("id", f"S{numero:02d}")
        if clave not in perfiles:
            continue
        extra = perfiles[clave]
        local = escena.get("params", {})
        if not isinstance(extra, dict) or not isinstance(local, dict):
            raise ValueError(f"Parámetros inválidos en la escena {clave}")
        escena["params"] = {**extra, **local}
    return plan


def analizar(plan):
    dur = float(plan["duracion_total"])
    fin = dur - obtener(plan.get("marca", "ninguna")).get("segundos", 0)
    if not math.isfinite(fin) or fin <= 0:
        raise ValueError("Duración inválida")
    lista = plan["escenas"]
    if not lista:
        raise ValueError("Plan vacío")
    alertas = []
    motores = Counter()
    planos = []
    secuencia = []
    capas = []

    def avisar(i, c):
        alertas.append({"plano": i, "aviso": c})

    anterior = ""
    seguidos = 0
    for i, sc in enumerate(lista, 1):
        a, b = float(sc["start"]), float(sc["duration"])
        if not (0 <= a < a + b <= fin + 0.001):
            raise ValueError(f"Tiempos inválidos en plano {i}")
        motor = sc.get("motor", "visual_engine")
        if motor not in (
            "video",
            "blender",
            "cel3d",
            "mapa",
            "visual_engine",
            "svg",
            "gsap",
            "threejs",
            "custom",
        ):
            motor = "otro"
        motores[motor] += 1
        comp = sc.get("componente", "")
        params = sc.get("params", {})
        if not isinstance(comp, str):
            raise ValueError("Componente no válido")
        if comp and comp == anterior:
            seguidos += 1
        else:
            seguidos = 1
        if seguidos == 3:
            avisar(i, "componente repetido tres veces")
        anterior = comp
        if b < 0.45 and comp != "blackout":
            avisar(i, "corte inferior a 0,45 s")
        letras = sum(
            len(v)
            for k, v in params.items()
            if isinstance(v, str)
            and k
            in (
                "titulo",
                "subtitulo",
                "texto",
                "mensaje",
                "resumen_principal",
                "resumen_sub",
                "linea_1",
                "linea_2",
            )
        )
        if letras > max(25, b * 18):
            avisar(i, "texto denso para la duración")
        if params.get("imagen") and not str(params.get("credito") or "").strip():
            avisar(i, "imagen sin crédito")
        planos.append((a, a + b, i))
        capas.extend([(a, 1, i), (a + b, -1, i)])
        secuencia.append(
            {
                "n": i,
                "inicio": round(a, 3),
                "duracion": round(b, 3),
                "motor": motor,
                "componente": comp if comp.isidentifier() and len(comp) <= 45 else "",
            }
        )
    cursor = 0
    for a, z, i in sorted(planos):
        if a - cursor > 1 / 30:
            avisar(i, "hueco temporal antes del plano")
        cursor = max(cursor, z)
    if fin - cursor > 1 / 30:
        avisar(len(lista), "hueco antes del cierre")
    n = 0
    for _, delta, i in sorted(capas):
        n += delta
        if n == 4 and delta > 0:
            avisar(i, "cuatro o más capas simultáneas")
    return dict(
        paleta=plan.get("paleta", "oceano")
        if plan.get("paleta", "oceano")
        in (
            "oceano",
            "marfil",
            "tinta",
            "glaciar",
            "carbon",
            "pergamino",
            "vanguardia",
            "cel_pizarra",
        )
        else "otra",
        look_pack=plan.get("look_pack") or "prensa_archivo",
        duracion_s=dur,
        planos=len(lista),
        motores=dict(motores),
        secuencia=secuencia,
        avisos=alertas,
    )


def mostrar(plan):
    info = analizar(plan)
    for a in info["avisos"]:
        print(f"[AVISO] Plano {a['plano']}: {a['aviso']}")
    return info
