"""Pruebas automatizadas del seguidor de rostros 9:16, lote de clips, guardia térmica y fixes del núcleo."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERR = ROOT / "herramientas"
if str(HERR) not in sys.path:
    sys.path.insert(0, str(HERR))


def _tiene_ffmpeg_local() -> bool:
    try:
        from _entorno import find_ffmpeg, find_ffprobe

        return bool(find_ffmpeg() and find_ffprobe())
    except Exception:
        return False


def _tiene_pil_o_vision() -> bool:
    try:
        import PIL  # noqa: F401

        return True
    except ImportError:
        from _entorno import buscar_python_vision

        return buscar_python_vision(ROOT) is not None


class TestGpuGuardYEntorno(unittest.TestCase):
    @unittest.skipUnless(_tiene_ffmpeg_local(), "FFmpeg/FFprobe no disponible en entorno CI")
    def test_find_ffprobe_y_probe_media_sintetico(self):
        from _entorno import find_ffmpeg, find_ffprobe, probe_media

        ff = find_ffmpeg()
        fp = find_ffprobe()
        self.assertTrue(Path(ff).name.lower().startswith("ffmpeg"))
        self.assertTrue(Path(fp).name.lower().startswith("ffprobe"))

        with tempfile.TemporaryDirectory() as td:
            mp4 = Path(td) / "clip.mp4"
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#203040:s=640x360:r=30:d=1.5",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "48000",
                    str(mp4),
                ],
                check=True,
            )
            info = probe_media(mp4)
            self.assertTrue(info["has_video"])
            self.assertTrue(info["has_audio"])
            self.assertEqual(info["width"], 640)
            self.assertEqual(info["height"], 360)
            self.assertAlmostEqual(info["duration"], 1.5, delta=0.15)
            self.assertEqual(info["sample_rate"], 48000)

    def test_guardia_termica_pausa_y_reanuda(self):
        from _gpu_guard import GuardiaTermica, TurnoGPU

        lecturas = iter([75, 72, 68])
        g = GuardiaTermica(
            temp_parar=74,
            temp_seguir=69,
            cada_s=0.25,
            etiqueta="test",
            desactivada=False,
            lector_temp=lambda: next(lecturas, 65),
            max_espera_s=10.0,
        )
        pauso = g.revisar(forzar=True)
        self.assertTrue(pauso)
        self.assertEqual(g.pausas, 1)
        self.assertEqual(g.temp_max, 75)

        with TurnoGPU("test_lock") as t:
            self.assertGreaterEqual(t.espera_s, 0.0)


class TestReencuadreInteligente(unittest.TestCase):
    def test_dimensiones_crop_9x16_y_zoom(self):
        from reencuadre_inteligente import calcular_dimensiones_crop

        cw, ch = calcular_dimensiones_crop(1920, 1080, target_ar=9 / 16, zoom_extra=1.0)
        self.assertEqual(ch, 1080)
        self.assertEqual(cw, 608)
        self.assertEqual(cw % 2, 0)

        cw_z, ch_z = calcular_dimensiones_crop(3840, 2160, target_ar=9 / 16, zoom_extra=1.2)
        self.assertLess(cw_z, 1216)
        self.assertEqual(cw_z % 2, 0)
        self.assertEqual(ch_z % 2, 0)

    def test_camara_virtual_sigue_caminata_completa_sin_recortar_extremos(self):
        from reencuadre_inteligente import planificar_camara_virtual

        # Persona caminando desde izquierda (16%) hasta derecha (84%) en 6 segundos
        muestras = []
        for i in range(37):
            t = i / 6.0
            cx = 0.16 + (0.84 - 0.16) * (i / 36.0)
            muestras.append(
                {
                    "t": round(t, 3),
                    "corte": False,
                    "rostros": [
                        {
                            "cx_norm": cx,
                            "cy_norm": 0.35,
                            "eye_y_norm": 0.32,
                            "area_norm": 0.025,
                            "conf": 0.92,
                            "lip_activity": 0.2,
                        }
                    ],
                    "motion_cx_norm": None,
                }
            )
        plan = planificar_camara_virtual(
            muestras,
            src_w=1920,
            src_h=1080,
            crop_w=608,
            crop_h=1080,
            fps_salida=30.0,
            duracion_s=6.0,
            modo="principal",
        )
        self.assertEqual(plan["modo_efectivo"], "principal")
        # Debe empezar cerca del borde izquierdo permitido (~304..420) y llegar al derecho (~1450..1616)
        self.assertLess(plan["cx"][0], 450.0)
        self.assertGreater(plan["cx"][-1], 1420.0)

    def test_deadzone_elimina_microtemblor_y_cortes_saltan_limpio(self):
        from reencuadre_inteligente import planificar_camara_virtual

        # 2 s con micro-jitter de +/- 12 px en el centro, luego corte de cámara a la derecha (82%)
        muestras = []
        for i in range(25):
            t = i / 6.0
            if i < 12:
                cx = 0.50 + (0.006 if i % 2 == 0 else -0.006)
                corte = False
            else:
                cx = 0.82
                corte = (i == 12)
            muestras.append(
                {
                    "t": round(t, 3),
                    "corte": corte,
                    "rostros": [{"cx_norm": cx, "cy_norm": 0.35, "eye_y_norm": 0.32, "area_norm": 0.03, "conf": 0.9, "lip_activity": 0.1}],
                    "motion_cx_norm": None,
                }
            )
        plan = planificar_camara_virtual(
            muestras, src_w=1920, src_h=1080, crop_w=608, crop_h=1080, fps_salida=30.0, duracion_s=4.0, modo="principal"
        )
        # Durante los primeros 1.5 s (frames 0..45) la cámara apenas se mueve por deadzone
        tramo1 = plan["cx"][:45]
        self.assertLess(max(tramo1) - min(tramo1), 12.0)
        # Tras el corte (frame ~60) debe saltar de inmediato al sujeto derecho (> 1450)
        self.assertGreater(plan["cx"][62], 1450.0)

    def test_podcast_corte_y_split_50_50(self):
        from reencuadre_inteligente import construir_sendcmd, escapar_ruta_filtro_ffmpeg, planificar_camara_virtual

        muestras = []
        for i in range(30):
            t = i / 6.0
            habla_izq = t < 2.5
            muestras.append(
                {
                    "t": round(t, 3),
                    "corte": False,
                    "rostros": [
                        {"cx_norm": 0.25, "cy_norm": 0.36, "eye_y_norm": 0.33, "area_norm": 0.03, "conf": 0.9, "lip_activity": 0.65 if habla_izq else 0.02},
                        {"cx_norm": 0.78, "cy_norm": 0.36, "eye_y_norm": 0.33, "area_norm": 0.03, "conf": 0.9, "lip_activity": 0.02 if habla_izq else 0.68},
                    ],
                    "motion_cx_norm": None,
                }
            )
        pod = planificar_camara_virtual(
            muestras, src_w=1920, src_h=1080, crop_w=608, crop_h=1080, fps_salida=30.0, duracion_s=5.0, modo="auto"
        )
        self.assertEqual(pod["modo_efectivo"], "podcast_corte")
        self.assertLess(pod["cx"][10], 700.0)
        self.assertGreater(pod["cx"][-10], 1250.0)

        spl = planificar_camara_virtual(
            muestras, src_w=1920, src_h=1080, crop_w=608, crop_h=1080, fps_salida=30.0, duracion_s=5.0, modo="split_50_50"
        )
        self.assertEqual(spl["modo_efectivo"], "split_50_50")
        self.assertIsNotNone(spl["split_top_cx"])
        self.assertIsNotNone(spl["split_bot_cx"])

        cmd = construir_sendcmd([600.0, 600.0, 610.0], [540.0, 540.0, 540.0], src_w=1920, src_h=1080, crop_w=608, crop_h=1080)
        self.assertIn("0.0000 crop@rc x 296, crop@rc y 0;", cmd)
        self.assertEqual(len(cmd.strip().splitlines()), 2)  # comprime el frame estático
        esc = escapar_ruta_filtro_ffmpeg(Path("C:/tmp/test.cmd"))
        self.assertIn("\\:", esc)


class TestLoteClipsYFisesNucleo(unittest.TestCase):
    def test_lote_clips_tiempos_rebanado_y_diccionario(self):
        from lote_clips import (
            aplicar_diccionario_palabra,
            exportar_srt_desde_palabras,
            parsear_tiempo_s,
            rebanar_palabras_clip,
        )

        self.assertAlmostEqual(parsear_tiempo_s("02:15.5"), 135.5)
        self.assertAlmostEqual(parsear_tiempo_s("01:02:03"), 3723.0)
        self.assertEqual(aplicar_diccionario_palabra(" finees,", {"finees": "Finees"}), " Finees,")

        globales = [
            {"word": " antes", "start": 8.0, "end": 8.4},
            {"word": " hola", "start": 10.2, "end": 10.5},
            {"word": " finees.", "start": 10.6, "end": 11.1},
            {"word": " fuera", "start": 25.0, "end": 25.4},
        ]
        reb = rebanar_palabras_clip(globales, 10.0, 15.0, diccionario={"finees": "Finees"})
        self.assertEqual(len(reb), 2)
        self.assertAlmostEqual(reb[0]["start"], 0.2)
        self.assertEqual(reb[1]["word"].strip(), "Finees.")

        with tempfile.TemporaryDirectory() as td:
            srt = Path(td) / "c.srt"
            exportar_srt_desde_palabras(reb, srt)
            txt = srt.read_text(encoding="utf-8")
            self.assertIn("hola Finees.", txt)
            self.assertIn("00:00:00,200 -->", txt)

    def test_evita_doble_procesado_voz_en_mezclar(self):
        # Verifica la existencia de la protección en código y su ejecución real cuando existe mezcla_audio/.venv
        src = (HERR / "mezcla_audio" / "mezclar.py").read_text(encoding="utf-8")
        self.assertIn("_es_voz_ya_procesada", src)
        self.assertIn("--voz-procesada", src)
        py_mezcla = HERR / "mezcla_audio" / ".venv" / "Scripts" / "python.exe"
        if not py_mezcla.is_file():
            return
        with tempfile.TemporaryDirectory() as td:
            wav = Path(td) / "locucion.wav"
            wav.write_bytes(b"RIFF0000WAVE")
            code = (
                f"import sys; sys.path.insert(0, {str(HERR / 'mezcla_audio')!r}); "
                f"from pathlib import Path; import mezclar; p = Path({str(wav)!r}); "
                "assert not mezclar._es_voz_ya_procesada(p); "
                "mezclar._marcar_voz_procesada(p); "
                "assert mezclar._es_voz_ya_procesada(p)"
            )
            proc = subprocess.run([str(py_mezcla), "-c", code], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_fcpxml_ancla_marcadores_en_clip_correcto_y_soporta_v2(self):
        from exportar_davinci import construir_fcpxml

        with tempfile.TemporaryDirectory() as td:
            hf = Path(td) / "hf_video"
            (hf / "assets").mkdir(parents=True)
            c1 = hf / "assets" / "c1.mp4"
            c2 = hf / "assets" / "c2.mp4"
            ov = hf / "assets" / "ov.mov"
            for f in (c1, c2, ov):
                f.write_bytes(b"0000")
            plan = {
                "width": 1080,
                "height": 1920,
                "duracion_total": 10.0,
                "escenas": [
                    {"id": "S01", "motor": "video", "src": "assets/c1.mp4", "start": 0.0, "duration": 4.0},
                    {"id": "S02", "motor": "video", "src": "assets/c2.mp4", "start": 4.0, "duration": 6.0, "trim_start": 2.0},
                    {"id": "G01", "motor": "visual_engine", "componente": "contador_pro", "start": 7.0, "duration": 2.0},
                ],
            }
            xml = construir_fcpxml("Demo", plan, hf, overlays_v2=[{"ruta": ov, "start": 1.0, "duration": 3.0}])
            # El marcador en t=7.0 debe caer dentro de S02 (offset 4.0, trim_start 2.0 -> start local 5.0 = 150/30s)
            self.assertIn('name="S02"', xml)
            self.assertIn('start="60/30s"', xml)
            self.assertIn('marker start="150/30s"', xml)
            self.assertIn('lane="1"', xml)

    def test_retakes_protege_enfasis_retorico_corto(self):
        sys.path.insert(0, str(HERR / "mejora-aroll"))
        import limpiar_tomas_aroll as lta

        utts = [
            {"id": 0, "start": 0.0, "end": 1.0, "text": "Escúchame bien.", "tokens": ["escuchame", "bien"], "keep": True, "reason": "ok"},
            {"id": 1, "start": 1.6, "end": 4.0, "text": "Escúchame bien, esto cambia todo.", "tokens": ["escuchame", "bien", "esto", "cambia", "todo"], "keep": True, "reason": "ok"},
        ]
        res = lta.detect_retakes(utts, conservar_enfasis=True)
        self.assertTrue(res[0]["keep"])
        self.assertIn("enfasis", res[0]["reason"])

    def test_subtitulos_diccionario_claves_y_top_px(self):
        sys.path.insert(0, str(HERR / "hyperframes" / "kit_estudio"))
        import generar_subtitulos_hf as sub

        pals = [
            {"word": " finees", "start": 0.0, "end": 0.4},
            {"word": " actuó", "start": 0.45, "end": 0.8},
            {"word": " hoy", "start": 0.85, "end": 1.2},
        ]
        corr = sub.aplicar_diccionario(pals, {"finees": "Finees"})
        self.assertEqual(corr[0]["word"].strip(), "Finees")
        grupos = sub.agrupar_palabras(corr)
        doc, sol = sub.construir_html(grupos, formato="9x16", top_px=1120, palabras_clave={"Finees"}, color_clave="#FF5533")
        self.assertEqual(sol, 0)
        self.assertIn("top: 1120px;", doc)
        self.assertIn("sub-w-clave", doc)
        self.assertIn("#FF5533", doc)

    def test_qa_zonas_seguras_y_limpiar_pruebas_conserva_blender(self):
        # Verificar siempre (incluso en CI sin FFmpeg/PIL) que limpiar_pruebas conserva fuentes y qa_local valida atributos en cualquier orden
        src_adm = (HERR / "administrar.py").read_text(encoding="utf-8")
        self.assertNotIn('("__pycache__", "arte_2d", "blender")', src_adm)
        src_qa = (HERR / "qa_local.py").read_text(encoding="utf-8")
        self.assertIn("yavg_p10", src_qa)
        self.assertIn("--zonas-seguras", src_qa)

        if _tiene_ffmpeg_local() and _tiene_pil_o_vision():
            from _entorno import find_ffmpeg
            import qa_local

            ff = find_ffmpeg()
            with tempfile.TemporaryDirectory() as td:
                img_p = Path(td) / "hero.png"
                subprocess.run(
                    [
                        ff, "-y", "-hide_banner", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=c=#1e2832:s=1080x1920:d=0.1",
                        "-frames:v", "1", str(img_p),
                    ],
                    check=True,
                )
                ok, out_p = qa_local.generar_guia_zonas_seguras(img_p)
                self.assertTrue(ok)
                self.assertTrue(out_p.is_file())


if __name__ == "__main__":
    unittest.main()
