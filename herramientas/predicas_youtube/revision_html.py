"""Generador de reporte visual + auditivo 100 % offline (`reporte_revision.html`, 0 tokens IA).

Permite verificar en 2–3 minutos los bordes de corte (inicio y fin) de 50+ prédicas en el
navegador SIN abrir VLC ni cargar archivos MKV de varios GB:
  - 2 miniaturas JPEG (inicio y fin del corte) para ver si sigue la banda o ya está el predicador.
  - 2 micro-clips de audio de 8 s (`-2 s .. +6 s` en inicio y `-6 s .. +2 s` en fin).
  - Primeras y últimas frases de Whisper + alertas + botones de 1 clic para subida manual.
"""

from __future__ import annotations

import html
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

_HERR_DIR = Path(__file__).resolve().parents[1]
if str(_HERR_DIR) not in sys.path:
    sys.path.insert(0, str(_HERR_DIR))
from _entorno import find_ffmpeg  # noqa: E402
from .db import RepositorioPredicas  # noqa: E402
from .fechas import formatear_mmss  # noqa: E402


def generar_preview_predica(
    predica: dict[str, Any],
    previews_dir: str | Path,
    *,
    forzar: bool = False,
) -> dict[str, str]:
    """Genera 2 miniaturas JPEG y 2 micro-audios M4A (8 s) para verificar inicio y fin en 1 segundo."""
    origen = Path(str(predica.get("ruta_origen") or ""))
    if not origen.is_file():
        return {}

    dest = Path(previews_dir)
    dest.mkdir(parents=True, exist_ok=True)
    pid = int(predica["id"])
    ini_s = max(0.0, float(predica.get("inicio_s") or 0.0))
    fin_s = max(ini_s + 1.0, float(predica.get("fin_s") or predica.get("duracion_origen_s") or 1.0))
    dur_orig = max(fin_s, float(predica.get("duracion_origen_s") or fin_s))

    f_ini_jpg = dest / f"p{pid:04d}_ini.jpg"
    f_fin_jpg = dest / f"p{pid:04d}_fin.jpg"
    f_ini_m4a = dest / f"p{pid:04d}_ini.m4a"
    f_fin_m4a = dest / f"p{pid:04d}_fin.m4a"

    try:
        ffmpeg = find_ffmpeg()
    except FileNotFoundError:
        return {}

    t_jpg_ini = min(max(0.0, dur_orig - 0.3), ini_s + min(1.5, max(0.2, (fin_s - ini_s) * 0.2)))
    t_jpg_fin = max(ini_s, fin_s - min(2.0, max(0.2, (fin_s - ini_s) * 0.2)))

    t_aud_ini = max(0.0, ini_s - 2.0)
    d_aud_ini = min(8.0, max(1.0, dur_orig - t_aud_ini))
    t_aud_fin = max(0.0, fin_s - 6.0)
    d_aud_fin = min(8.0, max(1.0, dur_orig - t_aud_fin))

    tareas_img = [
        (f_ini_jpg, t_jpg_ini),
        (f_fin_jpg, t_jpg_fin),
    ]
    for ruta_img, t_s in tareas_img:
        if ruta_img.is_file() and not forzar:
            continue
        subprocess.run(
            [
                ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-ss", f"{t_s:.3f}", "-i", str(origen),
                "-frames:v", "1", "-vf", "scale=320:-2", "-q:v", "6",
                str(ruta_img),
            ],
            capture_output=True,
            check=False,
        )

    tareas_aud = [
        (f_ini_m4a, t_aud_ini, d_aud_ini),
        (f_fin_m4a, t_aud_fin, d_aud_fin),
    ]
    for ruta_aud, t_s, dur_s in tareas_aud:
        if ruta_aud.is_file() and not forzar:
            continue
        subprocess.run(
            [
                ffmpeg, "-y", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-ss", f"{t_s:.3f}", "-t", f"{dur_s:.3f}", "-i", str(origen),
                "-vn", "-ac", "1", "-ar", "24000", "-c:a", "aac", "-b:a", "48k",
                str(ruta_aud),
            ],
            capture_output=True,
            check=False,
        )

    return {
        "ini_jpg": f_ini_jpg.name if f_ini_jpg.is_file() else "",
        "fin_jpg": f_fin_jpg.name if f_fin_jpg.is_file() else "",
        "ini_m4a": f_ini_m4a.name if f_ini_m4a.is_file() else "",
        "fin_m4a": f_fin_m4a.name if f_fin_m4a.is_file() else "",
    }


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def generar_reporte_revision_html(
    repo: RepositorioPredicas,
    lote_dir: str | Path,
    *,
    generar_medios: bool = True,
    forzar_medios: bool = False,
    ids: list[int] | None = None,
) -> Path:
    """Construye `proyectos/<lote>/reporte_revision.html` 100 % offline."""
    lote = Path(lote_dir).resolve()
    previews_dir = lote / "cache_analisis" / "previews"
    filas = repo.listar(ids=ids)
    resumen = repo.resumen_estados()
    est = resumen["por_estado"]

    rel_prev = "cache_analisis/previews"
    tarjetas: list[str] = []

    for r in filas:
        pid = int(r["id"])
        if generar_medios:
            generar_preview_predica(r, previews_dir, forzar=forzar_medios)

        ini_jpg = f"{rel_prev}/p{pid:04d}_ini.jpg" if (previews_dir / f"p{pid:04d}_ini.jpg").is_file() else ""
        fin_jpg = f"{rel_prev}/p{pid:04d}_fin.jpg" if (previews_dir / f"p{pid:04d}_fin.jpg").is_file() else ""
        ini_m4a = f"{rel_prev}/p{pid:04d}_ini.m4a" if (previews_dir / f"p{pid:04d}_ini.m4a").is_file() else ""
        fin_m4a = f"{rel_prev}/p{pid:04d}_fin.m4a" if (previews_dir / f"p{pid:04d}_fin.m4a").is_file() else ""

        tiene_alerta = bool(r.get("alerta_fecha") or r.get("alerta_alabanza") or r.get("estado") == "ERROR")
        dur_corte = max(0.0, float(r["fin_s"]) - float(r["inicio_s"]))
        titulo = r.get("titulo_final") or r.get("titulo_sugerido") or r.get("nombre_origen")
        desc = r.get("descripcion") or ""

        badges_alerta: list[str] = []
        if r.get("alerta_fecha"):
            badges_alerta.append(f'<div class="alerta">Fecha: {_esc(r["alerta_fecha"])}</div>')
        if r.get("alerta_alabanza"):
            badges_alerta.append(f'<div class="alerta">Corte/Alabanza: {_esc(r["alerta_alabanza"])}</div>')
        if r.get("ultimo_error"):
            badges_alerta.append(f'<div class="alerta err">Error: {_esc(r["ultimo_error"])}</div>')
        if r.get("canal_audio_corregido"):
            badges_alerta.append(f'<div class="info-pill">Audio corregido: {_esc(r["canal_audio_corregido"])}</div>')

        media_ini = (
            (f'<img src="{_esc(ini_jpg)}" alt="Inicio #{pid}" loading="lazy">' if ini_jpg else '<div class="sin-img">Sin miniatura</div>')
            + (f'<audio controls preload="none" src="{_esc(ini_m4a)}"></audio>' if ini_m4a else "")
            + (f'<p class="frase">“{_esc(r.get("texto_inicio"))}”</p>' if r.get("texto_inicio") else "")
        )
        media_fin = (
            (f'<img src="{_esc(fin_jpg)}" alt="Fin #{pid}" loading="lazy">' if fin_jpg else '<div class="sin-img">Sin miniatura</div>')
            + (f'<audio controls preload="none" src="{_esc(fin_m4a)}"></audio>' if fin_m4a else "")
            + (f'<p class="frase">“{_esc(r.get("texto_fin"))}”</p>' if r.get("texto_fin") else "")
        )

        # Escapar JSON para atributo data-*
        tit_js = _esc(json.dumps(titulo, ensure_ascii=False))
        desc_js = _esc(json.dumps(desc, ensure_ascii=False))
        mp4_info = ""
        if r.get("ruta_render"):
            mib = float(r.get("tamano_render_bytes") or 0) / (1024 * 1024)
            mp4_info = f' · MP4: <code>{_esc(Path(r["ruta_render"]).name)}</code> ({mib:.1f} MiB)'

        tarjetas.append(
            f"""
            <article class="card {'has-alert' if tiene_alerta else ''}" data-estado="{_esc(r['estado'])}" data-alerta="{'1' if tiene_alerta else '0'}">
              <header class="card-h">
                <div>
                  <span class="id">#{pid:03d}</span>
                  <span class="fecha">{_esc(r['fecha_grabacion'])}</span>
                  <span class="meta-dim">({_esc(r['origen_fecha'])})</span>
                  <strong class="titulo">{_esc(titulo)}</strong>
                </div>
                <span class="badge st-{_esc(r['estado'].lower())}">{_esc(r['estado'])}</span>
              </header>
              <div class="meta-bar">
                <span>Archivo: <code>{_esc(r['nombre_origen'])}</code></span>
                <span>Corte: <strong>{formatear_mmss(r['inicio_s'])} → {formatear_mmss(r['fin_s'])}</strong> ({formatear_mmss(dur_corte)} / orig {formatear_mmss(r['duracion_origen_s'])})</span>
                <span>Confianza: <strong>{float(r['confianza_corte']):.2f}</strong></span>
                {f"<span>Pasaje: <strong>{_esc(r['versiculo_clave'])}</strong></span>" if r.get('versiculo_clave') else ""}
                <span>{mp4_info}</span>
              </div>
              {''.join(badges_alerta)}
              <div class="grid2">
                <div class="borde">
                  <div class="borde-tit">INICIO ({formatear_mmss(r['inicio_s'])} · audio -2s/+6s)</div>
                  {media_ini}
                </div>
                <div class="borde">
                  <div class="borde-tit">FIN ({formatear_mmss(r['fin_s'])} · audio -6s/+2s)</div>
                  {media_fin}
                </div>
              </div>
              <footer class="card-f">
                <button type="button" onclick='copiarTexto({tit_js}, this)'>Copiar título</button>
                <button type="button" onclick='copiarTexto({desc_js}, this)'>Copiar descripción</button>
                {f'<a href="{_esc(r["youtube_url"])}" target="_blank" rel="noopener">Ver en YouTube</a>' if r.get("youtube_url") else ""}
              </footer>
            </article>
            """
        )

    doc = f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Revisión Rápida de Prédicas · {_esc(lote.name)}</title>
<style>
  :root {{ --bg:#0f1419; --card:#171f27; --bd:#273340; --txt:#e6edf3; --dim:#94a3b8; --acc:#f59e0b; --ok:#22c55e; --err:#ef4444; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:Segoe UI,system-ui,sans-serif; background:var(--bg); color:var(--txt); padding:20px; }}
  .top {{ max-width:1280px; margin:0 auto 18px; display:flex; flex-wrap:wrap; gap:12px; align-items:center; justify-content:space-between; }}
  h1 {{ margin:0; font-size:20px; }}
  .kpis {{ display:flex; flex-wrap:wrap; gap:8px; font-size:13px; }}
  .kpi {{ background:var(--card); border:1px solid var(--bd); padding:6px 10px; border-radius:8px; }}
  .filtros {{ max-width:1280px; margin:0 auto 16px; display:flex; flex-wrap:wrap; gap:8px; }}
  button {{ background:#1f2a36; color:var(--txt); border:1px solid var(--bd); border-radius:7px; padding:6px 12px; cursor:pointer; font-size:13px; }}
  button:hover, button.activo {{ border-color:var(--acc); color:#fff; }}
  .lista {{ max-width:1280px; margin:0 auto; display:grid; gap:14px; }}
  .card {{ background:var(--card); border:1px solid var(--bd); border-radius:12px; padding:14px; }}
  .card.has-alert {{ border-color:#d97706; }}
  .card-h {{ display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:8px; }}
  .id {{ color:var(--acc); font-weight:700; margin-right:6px; }}
  .fecha {{ font-weight:600; margin-right:4px; }}
  .meta-dim {{ color:var(--dim); font-size:12px; margin-right:8px; }}
  .titulo {{ font-size:15px; }}
  .badge {{ font-size:11px; font-weight:700; padding:3px 8px; border-radius:999px; background:#273340; }}
  .st-approved {{ background:#1d4ed8; }}
  .st-rendered {{ background:#0f766e; }}
  .st-uploaded, .st-verified {{ background:#15803d; }}
  .st-error {{ background:#b91c1c; }}
  .st-skipped {{ background:#475569; }}
  .meta-bar {{ display:flex; flex-wrap:wrap; gap:12px; font-size:12.5px; color:var(--dim); margin-bottom:8px; }}
  .meta-bar strong {{ color:var(--txt); }}
  .alerta {{ background:rgba(245,158,11,.14); border-left:3px solid var(--acc); padding:6px 10px; font-size:12.5px; margin:6px 0; border-radius:4px; }}
  .alerta.err {{ background:rgba(239,68,68,.16); border-left-color:var(--err); }}
  .info-pill {{ display:inline-block; background:rgba(34,197,94,.14); border-left:3px solid var(--ok); padding:4px 9px; font-size:12px; margin:4px 0; border-radius:4px; }}
  .grid2 {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:12px; margin-top:10px; }}
  .borde {{ background:#11171d; border:1px solid var(--bd); border-radius:8px; padding:10px; }}
  .borde-tit {{ font-size:11.5px; font-weight:700; color:var(--acc); margin-bottom:6px; }}
  .borde img {{ width:100%; max-width:320px; height:auto; border-radius:6px; display:block; margin-bottom:6px; border:1px solid #26313d; }}
  .borde audio {{ width:100%; height:34px; margin-bottom:4px; }}
  .sin-img {{ color:var(--dim); font-size:12px; padding:18px 8px; text-align:center; border:1px dashed var(--bd); border-radius:6px; margin-bottom:6px; }}
  .frase {{ margin:6px 0 0; font-size:12px; color:#cbd5e1; line-height:1.4; }}
  .card-f {{ margin-top:10px; display:flex; gap:8px; align-items:center; flex-wrap:wrap; }}
  .card-f a {{ color:#60a5fa; font-size:12.5px; margin-left:auto; }}
  .oculto {{ display:none !important; }}
</style>
</head>
<body>
  <div class="top">
    <div>
      <h1>Revisión Rápida de Cortes · {_esc(lote.name)}</h1>
      <div class="meta-dim">Edita tiempos/títulos en <code>plan_predicas.csv</code> y corre <code>importar-plan</code> → <code>renderizar</code>.</div>
    </div>
    <div class="kpis">
      <span class="kpi">Total: <strong>{resumen['total']}</strong></span>
      <span class="kpi">Alertas: <strong>{resumen['alertas_fecha'] + resumen['alertas_alabanza']}</strong></span>
      <span class="kpi">Aprobados: <strong>{est['APPROVED']}</strong></span>
      <span class="kpi">Renderizados: <strong>{est['RENDERED']}</strong></span>
      <span class="kpi">Subidos: <strong>{est['UPLOADED'] + est['VERIFIED']}</strong></span>
    </div>
  </div>
  <div class="filtros">
    <button type="button" class="activo" onclick="filtrar('todos', this)">Todos ({len(filas)})</button>
    <button type="button" onclick="filtrar('alertas', this)">Solo Alertas [!]</button>
    <button type="button" onclick="filtrar('ANALYZED', this)">Por revisar (ANALYZED)</button>
    <button type="button" onclick="filtrar('APPROVED', this)">Aprobados</button>
    <button type="button" onclick="filtrar('RENDERED', this)">Renderizados (listos)</button>
  </div>
  <main class="lista">
    {''.join(tarjetas) if tarjetas else '<p class="meta-dim">Sin registros en SQLite todavía.</p>'}
  </main>
<script>
function filtrar(modo, btn) {{
  document.querySelectorAll('.filtros button').forEach(b => b.classList.remove('activo'));
  if (btn) btn.classList.add('activo');
  document.querySelectorAll('.card').forEach(c => {{
    const est = c.dataset.estado;
    const al = c.dataset.alerta === '1';
    const mostrar = (modo === 'todos') || (modo === 'alertas' && al) || (est === modo);
    c.classList.toggle('oculto', !mostrar);
  }});
}}
async function copiarTexto(txt, btn) {{
  try {{
    await navigator.clipboard.writeText(txt);
    const prev = btn.textContent;
    btn.textContent = '¡Copiado!';
    setTimeout(() => btn.textContent = prev, 1200);
  }} catch (e) {{
    prompt('Copia este texto:', txt);
  }}
}}
</script>
</body>
</html>
"""
    salida = lote / "reporte_revision.html"
    salida.write_text(doc, encoding="utf-8")
    return salida
