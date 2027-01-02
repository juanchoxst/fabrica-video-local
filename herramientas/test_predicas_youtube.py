"""Pruebas automatizadas del pipeline local de prédicas OBS -> YouTube (v1.2.0).

Compatible al 100 % con Python 3.12 estándar en CI (sin requerir NumPy, Whisper ni Google API).
"""

from __future__ import annotations

from array import array
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
HERR = ROOT / "herramientas"
if str(HERR) not in sys.path:
    sys.path.insert(0, str(HERR))

import auditar_repo
import _entorno
import predicas_lote
from predicas_youtube import (
    biblia_titulos,
    compresor,
    config,
    db,
    detector_alabanza,
    fechas,
    subidor_youtube,
    whisper_parcial,
)


def _tiene_ffmpeg_local() -> bool:
    try:
        return bool(_entorno.find_ffmpeg() and _entorno.find_ffprobe())
    except Exception:
        return False


def _generar_pcm_alabanza(segundos: int, sr: int = 16000, seed: int = 7) -> bytes:
    """Genera señal sintética estilo banda/alabanza: sub-graves + acordes sostenidos + brillo agudo sin pausas."""
    rng = random.Random(seed)
    out = array("h")
    twopi = 2.0 * math.pi
    for i in range(segundos * sr):
        t = i / sr
        # Bombo/bajo continuo (65 Hz + 110 Hz) + pad armónico + brillo agudo (4800/6200 Hz)
        val = (
            0.34 * math.sin(twopi * 65.0 * t)
            + 0.28 * math.sin(twopi * 110.0 * t)
            + 0.14 * math.sin(twopi * 220.0 * t)
            + 0.10 * math.sin(twopi * 330.0 * t)
            + 0.18 * math.sin(twopi * 4800.0 * t)
            + 0.16 * math.sin(twopi * 6200.0 * t)
            + 0.08 * (rng.random() * 2.0 - 1.0)
        )
        muestra = max(-32000, min(32000, int(val * 18000)))
        out.append(muestra)
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


def _generar_pcm_predicador(segundos: int, sr: int = 16000) -> bytes:
    """Genera señal sintética estilo predicación: formantes vocales 350–2100 Hz con micropausas naturales."""
    out = array("h")
    twopi = 2.0 * math.pi
    for i in range(segundos * sr):
        t = i / sr
        ciclo = t % 1.0
        # 65 % habla con envolvente silábica rápida + 35 % micropausa respiratoria por segundo
        if ciclo < 0.30 or (0.45 <= ciclo < 0.80):
            env = 0.55 + 0.45 * math.sin(twopi * 5.0 * t) ** 2
            val = env * (
                0.45 * math.sin(twopi * 340.0 * t)
                + 0.38 * math.sin(twopi * 760.0 * t)
                + 0.24 * math.sin(twopi * 1420.0 * t)
                + 0.12 * math.sin(twopi * 2100.0 * t)
            )
            muestra = max(-32000, min(32000, int(val * 20000)))
        else:
            muestra = 0
        out.append(muestra)
    if sys.byteorder != "little":
        out.byteswap()
    return out.tobytes()


class TestFechasOBS(unittest.TestCase):
    def test_prioridad_ffprobe_y_conversion_zona_horaria(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "2024-03-17 10-30-15.mkv"
            f.write_bytes(b"0000")
            meta = {
                "format": {"tags": {"creation_time": "2024-03-18T02:30:00.000000Z"}},
                "streams": [],
            }
            # En UTC-5, 2024-03-18 02:30 UTC corresponde al domingo 2024-03-17 21:30 local
            info = fechas.obtener_fecha_grabacion(f, metadata_probe=meta, tz_name="-05:00")
            self.assertEqual(info.fecha_iso, "2024-03-17")
            self.assertEqual(info.origen_fecha, "ffprobe:format_tags.creation_time")
            self.assertEqual(info.alerta_fecha, "")

    def test_discrepancia_remux_tardio_genera_alerta(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "2024-03-17 10-30-15.mp4"
            f.write_bytes(b"0000")
            meta = {
                "format": {"tags": {}},
                "streams": [{"tags": {"creation_time": "2024-06-20T14:00:00Z"}}],
            }
            info = fechas.obtener_fecha_grabacion(f, metadata_probe=meta, tz_name="UTC")
            self.assertEqual(info.fecha_iso, "2024-06-20")
            self.assertEqual(info.origen_fecha, "ffprobe:stream_tags.creation_time")
            self.assertIn("Discrepancia", info.alerta_fecha)
            self.assertIn("2024-03-17", info.alerta_fecha)
            self.assertIn("2024-06-20", info.alerta_fecha)

    def test_formatos_nombre_obs_espanol_y_fallback_mtime(self):
        casos = [
            ("2024-03-17 10-30-15.mkv", "2024-03-17"),
            ("Culto_17-03-2024_final.mp4", "2024-03-17"),
            ("OBS_20240317_103000.mkv", "2024-03-17"),
            ("Domingo 5 de mayo de 2024 - La fe.mp4", "2024-05-05"),
            ("17-mar-2024_predica.mkv", "2024-03-17"),
            ("Octubre 12, 2025 Mensaje.mp4", "2025-10-12"),
        ]
        for nombre, esperado in casos:
            dt = fechas.extraer_fecha_nombre(nombre)
            self.assertIsNotNone(dt, nombre)
            self.assertEqual(dt.strftime("%Y-%m-%d"), esperado, nombre)

        # Fallback a mtime cuando no hay ffprobe ni fecha en nombre
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "video_sin_fecha.mkv"
            f.write_bytes(b"1234")
            ts = datetime(2025, 8, 10, 12, 0, tzinfo=timezone.utc).timestamp()
            os.utime(f, (ts, ts))
            info = fechas.obtener_fecha_grabacion(f, metadata_probe={}, tz_name="UTC")
            self.assertEqual(info.fecha_iso, "2025-08-10")
            self.assertEqual(info.origen_fecha, "mtime")
            self.assertTrue(bool(info.alerta_fecha))

    def test_titulo_humano_slug_y_mmss(self):
        self.assertEqual(fechas.extraer_titulo_humano_de_nombre("2024-03-17 10-30-15.mkv"), "")
        self.assertEqual(fechas.extraer_titulo_humano_de_nombre("OBS_20240317_103000_1080p.mp4"), "")
        self.assertEqual(
            fechas.extraer_titulo_humano_de_nombre("2024-03-17 El poder de la fe.mkv"),
            "El poder de la fe",
        )
        self.assertEqual(
            fechas.nombre_archivo_mp4("2024-03-17", "La Fe que Mueve Montañas | 2024-03-17"),
            "2024-03-17__la-fe-que-mueve-montanas.mp4",
        )
        self.assertEqual(fechas.formatear_mmss(754), "12:34")
        self.assertEqual(fechas.formatear_mmss(3723), "01:02:03")
        self.assertAlmostEqual(fechas.parsear_mmss("12:34.5"), 754.5)
        self.assertAlmostEqual(fechas.parsear_mmss("01:02:03"), 3723.0)


class TestBibliaYTitulos(unittest.TestCase):
    def test_catalogo_completo_66_libros(self):
        self.assertEqual(len(biblia_titulos.LIBROS_BIBLIA), 66)
        nombres = [n for n, _, _ in biblia_titulos.LIBROS_BIBLIA]
        self.assertEqual(len(set(nombres)), 66)
        # Verificar detección de todos los 66 libros por su nombre canónico
        for nombre, _max_c, _aliases in biblia_titulos.LIBROS_BIBLIA:
            citas = biblia_titulos.extraer_citas_biblicas(f"Vamos a leer en {nombre} 1:1 esta mañana.")
            self.assertTrue(any(c.libro == nombre for c in citas), f"No detectó libro: {nombre}")

    def test_citas_habladas_abreviaturas_un_capitulo_y_filtro_falsos_positivos(self):
        ev4 = "J" + "uan"
        texto = (
            "Abran sus Biblias en primera de Corintios capítulo trece versículo cuatro al siete. "
            "También recordemos Romanos 8:28, Fil 4:13, Judas versículo 24 y Salmo veintitrés uno. "
            f"En el año {ev4} 2024 no es una cita válida porque {ev4} tiene 21 capítulos."
        )
        citas = biblia_titulos.extraer_citas_biblicas(texto)
        refs = [c.referencia for c in citas]
        self.assertIn("1 Corintios 13:4-7", refs)
        self.assertIn("Romanos 8:28", refs)
        self.assertIn("Filipenses 4:13", refs)
        self.assertIn("Judas 1:24", refs)
        self.assertIn("Salmos 23:1", refs)
        self.assertFalse(any("2024" in r for r in refs), refs)
        # 1 Corintios 13:4-7 con contexto de lectura al inicio debe rankear #1
        self.assertEqual(refs[0], "1 Corintios 13:4-7")

    def test_titulo_hablado_prioridades_tope_100_y_descripcion(self):
        t1 = biblia_titulos.extraer_titulo_hablado(
            "Buenos días iglesia. El tema de hoy se llama La paz en medio de la tormenta. Abran sus Biblias en Marcos 4:35."
        )
        self.assertEqual(t1, "La paz en medio de la tormenta")

        t2 = biblia_titulos.extraer_titulo_hablado(
            "He titulado este mensaje Caminando en victoria sobre el temor."
        )
        self.assertEqual(t2, "Caminando en victoria sobre el temor")

        # Prioridad: hablado -> archivo -> versículo -> fallback
        tit_h, ori_h = biblia_titulos.construir_titulo_youtube(
            fecha_iso="2024-03-17",
            titulo_hablado="Gracia abundante",
            titulo_archivo="Archivo humano",
            versiculo_clave="Romanos 8:28",
        )
        self.assertEqual(ori_h, "whisper_hablado")
        self.assertEqual(tit_h, "Gracia abundante | 2024-03-17")

        tit_a, ori_a = biblia_titulos.construir_titulo_youtube(
            fecha_iso="2024-03-17",
            titulo_archivo="Fe inquebrantable",
            versiculo_clave="Hebreos 11:1",
        )
        self.assertEqual(ori_a, "nombre_archivo")
        self.assertIn("2024-03-17", tit_a)

        tit_v, ori_v = biblia_titulos.construir_titulo_youtube(
            fecha_iso="2024-03-17",
            versiculo_clave="Salmos 23:1",
        )
        self.assertEqual(ori_v, "versiculo_clave")
        self.assertEqual(tit_v, "Palabra en Salmos 23:1 | 2024-03-17")

        tit_f, ori_f = biblia_titulos.construir_titulo_youtube(fecha_iso="2024-03-17")
        self.assertEqual(ori_f, "fallback")
        self.assertEqual(tit_f, "Predicación | 2024-03-17")

        # Tope estricto 100 caracteres preservando siempre la fecha
        largo = "Una enseñanza extraordinariamente extensa sobre la perseverancia y la fidelidad diaria en cada temporada de la vida"
        tit_largo, _ = biblia_titulos.construir_titulo_youtube(fecha_iso="2024-03-17", titulo_hablado=largo)
        self.assertLessEqual(len(tit_largo), 100)
        self.assertIn("2024-03-17", tit_largo)

        desc = biblia_titulos.construir_descripcion_youtube(
            titulo_final=tit_h,
            fecha_iso="2024-03-17",
            predicador="Predicador Invitado",
            versiculo_clave="Romanos 8:28",
            versiculos=["Romanos 8:28", "Salmos 23:1"],
            pie_configurable="Suscríbete al canal.",
        )
        self.assertIn("2024-03-17", desc)
        self.assertIn("Predicador Invitado", desc)
        self.assertIn("Romanos 8:28", desc)
        self.assertIn("Suscríbete al canal.", desc)


class TestDetectorAlabanzaYWhisper(unittest.TestCase):
    def test_detector_recorta_alabanza_inicial_y_final_stdlib(self):
        # 16 s alabanza + 38 s predicación + 16 s alabanza = 70 s
        pcm = (
            _generar_pcm_alabanza(16)
            + _generar_pcm_predicador(38)
            + _generar_pcm_alabanza(16)
        )
        res = detector_alabanza.analizar_pcm_stream(
            [pcm],
            usar_numpy=False,
            margen_inicio_anti_alabanza_s=3.0,
            margen_fin_anti_alabanza_s=3.0,
            min_duracion_predica_s=20.0,
        )
        self.assertEqual(res.motor, "stdlib")
        self.assertTrue(res.tuvo_alabanza_inicial)
        self.assertTrue(res.tuvo_alabanza_final)
        # NUNCA debe invadir ni la alabanza inicial (0..16) ni la final (54..70)
        self.assertGreaterEqual(res.inicio_predica_s, 16.0)
        self.assertLessEqual(res.fin_predica_s, 54.0)
        self.assertGreater(res.fin_predica_s - res.inicio_predica_s, 22.0)
        self.assertGreaterEqual(res.confianza, 0.70)

        # Si NumPy está instalado en el entorno actual, verificar paridad
        if detector_alabanza._np is not None:
            res_np = detector_alabanza.analizar_pcm_stream(
                [pcm],
                usar_numpy=True,
                margen_inicio_anti_alabanza_s=3.0,
                margen_fin_anti_alabanza_s=3.0,
                min_duracion_predica_s=20.0,
            )
            self.assertEqual(res_np.motor, "numpy")
            self.assertGreaterEqual(res_np.inicio_predica_s, 16.0)
            self.assertLessEqual(res_np.fin_predica_s, 54.0)

    def test_detector_alerta_bloque_musical_intermedio(self):
        pcm = (
            _generar_pcm_alabanza(10)
            + _generar_pcm_predicador(26)
            + _generar_pcm_alabanza(18)
            + _generar_pcm_predicador(24)
        )
        res = detector_alabanza.analizar_pcm_stream(
            [pcm],
            usar_numpy=False,
            margen_inicio_anti_alabanza_s=2.0,
            margen_fin_anti_alabanza_s=2.0,
            min_duracion_predica_s=15.0,
            bloque_musica_intermedia_alerta_s=15.0,
        )
        self.assertTrue(bool(res.alerta_alabanza), "Debe alertar cuando hay música intermedia")
        self.assertTrue(len(res.bloques_musica_intermedios) >= 1)

    def test_refinamiento_bordes_whisper_nunca_retrocede_a_alabanza(self):
        segs_ini = [
            {"start": 115.0, "end": 122.0, "text": "♪ Aleluya cantemos al Señor ♪"},
            {"start": 123.0, "end": 125.0, "text": "[Música]"},
            {"start": 128.5, "end": 133.0, "text": "Muy buenos días a toda la congregación."},
        ]
        ini = whisper_parcial.refinar_inicio_con_segmentos(
            segs_ini, inicio_acustico_s=124.0, fin_acustico_s=1800.0, tuvo_alabanza_inicial=True
        )
        self.assertGreaterEqual(ini, 124.0)
        self.assertAlmostEqual(ini, 128.1, delta=0.2)

        segs_fin = [
            {"start": 1788.0, "end": 1794.5, "text": "Que Dios les bendiga grandemente esta semana."},
            {"start": 1796.0, "end": 1805.0, "text": "♪ Te adoramos Señor ♪"},
        ]
        fin = whisper_parcial.refinar_fin_con_segmentos(
            segs_fin, inicio_refinado_s=128.1, fin_acustico_s=1798.0, duracion_total_s=2100.0, tuvo_alabanza_final=True
        )
        self.assertLessEqual(fin, 1798.0)
        self.assertAlmostEqual(fin, 1795.1, delta=0.2)


class TestSQLiteYPlanCSV(unittest.TestCase):
    def test_huella_rapida_dedup_orden_cronologico_y_csv_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            # Archivo > 3 MiB para ejercitar lectura de primer/medio/último MiB
            grande = base / "2024-03-17.mkv"
            payload = bytearray(b"A" * (3 * 1024 * 1024 + 4096))
            grande.write_bytes(payload)
            h1 = db.calcular_huella_rapida(grande, duracion_s=3600.0)
            h1_b = db.calcular_huella_rapida(grande, duracion_s=3600.0)
            self.assertEqual(h1, h1_b)
            # Cambiar un byte exactamente en el bloque central cambia la huella
            payload[len(payload) // 2] = ord("Z")
            grande.write_bytes(payload)
            h2 = db.calcular_huella_rapida(grande, duracion_s=3600.0)
            self.assertNotEqual(h1, h2)

            with db.RepositorioPredicas(base / "estado_predicas.sqlite") as repo:
                id_mayo, nuevo1 = repo.registrar_descubierto(
                    huella="h_mayo",
                    ruta_origen=base / "2024-05-05.mkv",
                    tamano_bytes=1000,
                    duracion_origen_s=3000.0,
                    fecha_grabacion="2024-05-05",
                    fecha_hora_grabacion="2024-05-05T10:00:00",
                    origen_fecha="nombre_archivo",
                )
                id_ene, nuevo2 = repo.registrar_descubierto(
                    huella="h_ene",
                    ruta_origen=base / "2024-01-14.mkv",
                    tamano_bytes=1200,
                    duracion_origen_s=2800.0,
                    fecha_grabacion="2024-01-14",
                    fecha_hora_grabacion="2024-01-14T10:00:00",
                    origen_fecha="ffprobe:format_tags.creation_time",
                )
                # Deduplicación exacta por huella
                id_dup, nuevo_dup = repo.registrar_descubierto(
                    huella="h_ene",
                    ruta_origen=base / "movido/2024-01-14.mkv",
                    tamano_bytes=1200,
                    duracion_origen_s=2800.0,
                    fecha_grabacion="2024-01-14",
                    fecha_hora_grabacion="2024-01-14T10:00:00",
                    origen_fecha="ffprobe:format_tags.creation_time",
                )
                self.assertTrue(nuevo1 and nuevo2)
                self.assertFalse(nuevo_dup)
                self.assertEqual(id_dup, id_ene)

                # Orden cronológico estricto
                lista = repo.listar()
                self.assertEqual([r["fecha_grabacion"] for r in lista], ["2024-01-14", "2024-05-05"])

                repo.actualizar_analisis(
                    id_ene,
                    inicio_s=600.0,
                    fin_s=2400.0,
                    confianza_corte=0.91,
                    alerta_alabanza="",
                    titulo_sugerido="Gracia | 2024-01-14",
                    titulo_final="Gracia | 2024-01-14",
                    versiculo_clave="Efesios 2:8",
                    versiculos=["Efesios 2:8"],
                    descripcion="Desc inicial",
                )
                repo.actualizar_analisis(
                    id_mayo,
                    inicio_s=500.0,
                    fin_s=2200.0,
                    confianza_corte=0.85,
                    alerta_alabanza="",
                    titulo_sugerido="Esperanza | 2024-05-05",
                    titulo_final="Esperanza | 2024-05-05",
                    versiculo_clave="Romanos 15:13",
                    versiculos=["Romanos 15:13"],
                    descripcion="Desc inicial",
                )

                csv_p = repo.exportar_plan_csv(base / "plan_predicas.csv")
                crudo_bytes = csv_p.read_bytes()
                self.assertTrue(crudo_bytes.startswith(b"\xef\xbb\xbf"), "CSV debe llevar UTF-8 con BOM para Excel")

                # Simular edición manual en Excel con delimitador ';' en español
                lineas = csv_p.read_text(encoding="utf-8-sig").splitlines()
                header = lineas[0].replace(",", ";")
                fila1 = lineas[1].replace(",", ";").replace(";NO;", ";SI;").replace("10:00", "11:00")
                fila2 = lineas[2].replace(",", ";").replace(";NO;", ";OMITIR;")
                csv_p.write_text("\n".join([header, fila1, fila2]) + "\n", encoding="utf-8-sig")

                imp = repo.importar_plan_csv(csv_p)
                self.assertEqual(imp["errores"], [])
                self.assertEqual(imp["aprobados"], 1)
                self.assertEqual(imp["omitidos"], 1)

                r_ene = repo.obtener(id_ene)
                r_mayo = repo.obtener(id_mayo)
                self.assertEqual(r_ene["estado"], "APPROVED")
                self.assertAlmostEqual(r_ene["inicio_s"], 660.0)
                self.assertEqual(r_mayo["estado"], "SKIPPED")


class TestCompresorFFmpeg(unittest.TestCase):
    def test_helpers_compresor_sin_ffmpeg(self):
        self.assertEqual(compresor.calcular_dimensiones_salida(3840, 2160, 1920, 1080), (1920, 1080))
        self.assertEqual(compresor.calcular_dimensiones_salida(1280, 720, 1920, 1080), (1280, 720))
        self.assertEqual(compresor.calcular_dimensiones_salida(1920, 1080, 1280, 720), (1280, 720))
        esc = compresor.escapar_drawtext("Mateo 5:14 · 100% 'Fe'")
        self.assertIn("\\:", esc)
        self.assertIn("\\%", esc)
        self.assertNotIn("'", esc)
        med = compresor._parsear_json_loudnorm(
            'log...\n{\n"input_i" : "-20.5",\n"input_tp" : "-3.1",\n"input_lra" : "6.2",\n"input_thresh" : "-30.8",\n"target_offset" : "0.4"\n}'
        )
        self.assertIsNotNone(med)
        self.assertEqual(med["input_i"], "-20.5")

    @unittest.skipUnless(_tiene_ffmpeg_local(), "FFmpeg/FFprobe no disponible en entorno CI")
    def test_render_real_sintetico_con_intro_sin_audio_logo_y_overlays(self):
        ff = _entorno.find_ffmpeg()
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            src = base / "2024-03-17 10-00-00.mp4"
            intro = base / "intro_sin_audio.mp4"
            logo = base / "logo.png"
            out = base / "renderizados" / "2024-03-17__prueba-real.mp4"

            # Vídeo principal sintético (5 s, 640x360, vídeo + audio)
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=5.0",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5.0",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-ar", "48000", str(src),
                ],
                check=True,
            )
            # Intro SIN pista de audio (1.2 s) -> valida generación automática de silencio
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#1b263b:s=640x360:r=30:d=1.2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    str(intro),
                ],
                check=True,
            )
            # Logo PNG sintético
            subprocess.run(
                [
                    ff, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#e0a458:s=120x60:d=0.1",
                    "-frames:v", "1", str(logo),
                ],
                check=True,
            )

            bytes_original = src.read_bytes()
            rend_cfg = {
                "perfil": "compatible_h264",
                "forzar_cpu": True,
                "fps_max": 30,
                "audio_lufs": -14.0,
                "audio_tp": -1.5,
                "audio_lra": 11.0,
                "audio_bitrate": "128k",
                "intro_video": str(intro),
                "cierre_video": "",
                "logo_png": str(logo),
                "logo_posicion": "top-right",
                "logo_opacidad": 0.8,
                "logo_ancho_px": 90,
                "lower_third_activo": True,
                "lower_third_inicio_s": 0.6,
                "lower_third_duracion_s": 2.0,
                "mostrar_fecha_overlay": True,
                "fuente_overlay": "",
                "sin_guardia_termica": True,
            }

            res = compresor.renderizar_predica(
                ruta_origen=src,
                ruta_salida=out,
                inicio_s=1.0,
                fin_s=4.0,
                render_cfg=rend_cfg,
                titulo_overlay="Palabra en Mateo 5:14",
                predicador_overlay="Predicador Demo",
                fecha_iso="2024-03-17",
            )
            self.assertTrue(res.ruta_salida.is_file())
            self.assertFalse(out.with_name(out.stem + ".tmp.mp4").exists())
            self.assertTrue(res.loudnorm_dos_pasadas)
            self.assertEqual(res.codec_usado, "libx264")
            # 3.0 s recorte + 1.2 s intro ≈ 4.2 s
            self.assertAlmostEqual(res.duracion_s, 4.2, delta=0.5)
            info_out = _entorno.probe_media(out)
            self.assertTrue(info_out["has_video"] and info_out["has_audio"])
            self.assertEqual(info_out["sample_rate"], 48000)
            self.assertEqual(info_out["channels"], 2)
            # Jamás tocar el archivo original OBS
            self.assertEqual(src.read_bytes(), bytes_original)


class _FakeHttpError(Exception):
    def __init__(self, status: int, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.resp = type("Resp", (), {"status": status})()
        self.content = json.dumps({"error": {"errors": [{"reason": reason, "message": message or reason}]}}).encode()


class _FakeUploadRequest:
    def __init__(self, video_id: str, fallos_antes: list[Exception] | None = None) -> None:
        self.video_id = video_id
        self.fallos = list(fallos_antes or [])
        self.paso = 0

    def next_chunk(self):
        if self.fallos:
            raise self.fallos.pop(0)
        self.paso += 1
        if self.paso == 1:
            return (type("St", (), {"progress": lambda self: 0.5})(), None)
        return (None, {"id": self.video_id})


class _FakeYouTubeService:
    def __init__(
        self,
        *,
        existentes: list[tuple[str, str]] | None = None,
        fallo_en_subida_idx: dict[int, list[Exception]] | None = None,
    ) -> None:
        self.existentes = list(existentes or [])
        self.fallo_en_subida_idx = dict(fallo_en_subida_idx or {})
        self.subidas: list[dict] = []
        self.playlists_insert: list[dict] = []
        self.miniaturas_set: list[str] = []

    def channels(self):
        class _Ch:
            def list(self_inner, **kwargs):
                return type(
                    "Exec",
                    (),
                    {
                        "execute": lambda _s: {
                            "items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU_DEMO"}}}]
                        }
                    },
                )()

        return _Ch()

    def playlistItems(self):
        parent = self

        class _Pl:
            def list(self_inner, **kwargs):
                items = [
                    {"snippet": {"title": tit, "resourceId": {"videoId": vid}}}
                    for vid, tit in parent.existentes
                ]
                return type("Exec", (), {"execute": lambda _s: {"items": items}})()

            def insert(self_inner, **kwargs):
                parent.playlists_insert.append(kwargs.get("body") or {})
                return type("Exec", (), {"execute": lambda _s: {"id": "PLI_OK"}})()

        return _Pl()

    def videos(self):
        parent = self

        class _Vid:
            def insert(self_inner, **kwargs):
                idx = len(parent.subidas) + 1
                parent.subidas.append(kwargs.get("body") or {})
                fallos = parent.fallo_en_subida_idx.get(idx, [])
                return _FakeUploadRequest(f"YT_{idx:04d}", fallos_antes=fallos)

        return _Vid()

    def thumbnails(self):
        parent = self

        class _Th:
            def set(self_inner, **kwargs):
                parent.miniaturas_set.append(str(kwargs.get("videoId") or ""))
                return type("Exec", (), {"execute": lambda _s: {"items": []}})()

        return _Th()


class TestSubidorYouTubeMock(unittest.TestCase):
    def _poblar_renderizados(self, base: Path, cantidad: int) -> tuple[db.RepositorioPredicas, Path, list[Path]]:
        rend_dir = base / "renderizados"
        raw_dir = base / "obs_raw"
        rend_dir.mkdir(parents=True, exist_ok=True)
        raw_dir.mkdir(parents=True, exist_ok=True)
        repo = db.RepositorioPredicas(base / "estado_predicas.sqlite")
        crudos: list[Path] = []

        for i in range(1, cantidad + 1):
            fecha = f"2024-03-{i:02d}"
            raw = raw_dir / f"{fecha}.mkv"
            raw.write_bytes(b"RAW_OBS_INTACTO")
            crudos.append(raw)
            mp4 = rend_dir / f"{fecha}__mensaje-{i:02d}.mp4"
            mp4.write_bytes(b"MP4_RENDERIZADO")
            pid, _ = repo.registrar_descubierto(
                huella=f"h_{i:02d}",
                ruta_origen=raw,
                tamano_bytes=15,
                duracion_origen_s=1800.0,
                fecha_grabacion=fecha,
                fecha_hora_grabacion=f"{fecha}T10:00:00",
                origen_fecha="nombre_archivo",
            )
            repo.actualizar_analisis(
                pid,
                inicio_s=100.0,
                fin_s=1600.0,
                confianza_corte=0.95,
                alerta_alabanza="",
                titulo_sugerido=f"Mensaje {i:02d} | {fecha}",
                titulo_final=f"Mensaje {i:02d} | {fecha}",
                versiculo_clave="Romanos 8:28",
                versiculos=["Romanos 8:28"],
                descripcion=f"Descripción {i}",
            )
            repo.registrar_render(pid, mp4, mp4.stat().st_size, 1500.0)
        return repo, rend_dir, crudos

    def test_limite_diario_15_dedup_canal_backoff_programacion_y_limpieza_segura(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo, rend_dir, crudos = self._poblar_renderizados(base, 17)
            with repo:
                mini = base / "thumb.jpg"
                mini.write_bytes(b"JPG")

                # Vídeo #1 ya existe en el canal -> debe detectarse como duplicado y NO subirse
                # Vídeo #2 sufre un 503 transitorio -> backoff exponencial y éxito
                fake_yt = _FakeYouTubeService(
                    existentes=[("YT_EXISTENTE_01", "Mensaje 01 | 2024-03-01")],
                    fallo_en_subida_idx={1: [_FakeHttpError(503, "backendError")]},
                )
                esperas: list[float] = []
                res = subidor_youtube.subir_lote_youtube(
                    repo,
                    config.DEFAULT_CONFIG,
                    renderizados_dir=rend_dir,
                    client_secret_path=base / "client_secret.json",
                    token_path=base / "token_youtube.json",
                    limite=15,
                    privacidad="unlisted",
                    programar_desde="2026-06-01T18:00:00Z",
                    cada_horas=24.0,
                    playlist_id="PL_DEMO",
                    miniatura_path=mini,
                    limpiar_al_subir=True,
                    servicio_inyectado=fake_yt,
                    media_factory=lambda *a, **kw: {"fake_media": a[0]},
                    sleep_fn=lambda s: esperas.append(s),
                )

                self.assertEqual(res.duplicados_canal, 1)
                self.assertEqual(res.subidos, 15)
                self.assertEqual(res.errores, 0)
                self.assertFalse(res.pausado_por_cupo)
                self.assertEqual(len(fake_yt.subidas), 15)
                self.assertEqual(len(esperas), 1)
                self.assertEqual(len(fake_yt.playlists_insert), 15)
                self.assertEqual(len(fake_yt.miniaturas_set), 15)

                # Programación escalonada UTC -> privacyStatus=private + publishAt
                self.assertEqual(fake_yt.subidas[0]["status"]["privacyStatus"], "private")
                self.assertEqual(fake_yt.subidas[0]["status"]["publishAt"], "2026-06-01T18:00:00Z")
                self.assertEqual(fake_yt.subidas[1]["status"]["publishAt"], "2026-06-02T18:00:00Z")

                # Queda exactamente 1 vídeo pendiente en RENDERED (17 - 1 dup - 15 subidos = 1)
                est = repo.resumen_estados()["por_estado"]
                self.assertEqual(est["VERIFIED"], 16)
                self.assertEqual(est["RENDERED"], 1)

                # Limpieza segura: borró SOLO los 16 MP4 confirmados y JAMÁS tocó los 17 crudos OBS
                self.assertEqual(res.limpiados, 16)
                self.assertTrue(all(c.is_file() and c.read_bytes() == b"RAW_OBS_INTACTO" for c in crudos))
                mp4_restantes = list(rend_dir.glob("*.mp4"))
                self.assertEqual(len(mp4_restantes), 1)

    def test_upload_limit_exceeded_pausa_sin_marcar_error_y_dry_run(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo, rend_dir, crudos = self._poblar_renderizados(base, 3)
            with repo:
                # Dry-run no toca DB ni sube nada
                res_dry = subidor_youtube.subir_lote_youtube(
                    repo,
                    config.DEFAULT_CONFIG,
                    renderizados_dir=rend_dir,
                    client_secret_path=base / "cs.json",
                    token_path=base / "tk.json",
                    limite=15,
                    dry_run=True,
                    verificar_duplicados_canal=False,
                )
                self.assertEqual(res_dry.subidos, 3)
                self.assertEqual(repo.resumen_estados()["por_estado"]["RENDERED"], 3)

                # Al 2º vídeo YouTube devuelve uploadLimitExceeded -> pausa limpia
                fake_yt = _FakeYouTubeService(
                    fallo_en_subida_idx={2: [_FakeHttpError(400, "uploadLimitExceeded", "Daily upload limit exceeded")]}
                )
                res = subidor_youtube.subir_lote_youtube(
                    repo,
                    config.DEFAULT_CONFIG,
                    renderizados_dir=rend_dir,
                    client_secret_path=base / "cs.json",
                    token_path=base / "tk.json",
                    limite=15,
                    servicio_inyectado=fake_yt,
                    media_factory=lambda *a, **kw: {"fake_media": a[0]},
                    sleep_fn=lambda _s: None,
                )
                self.assertTrue(res.pausado_por_cupo)
                self.assertEqual(res.subidos, 1)
                self.assertEqual(res.errores, 0)
                est = repo.resumen_estados()["por_estado"]
                self.assertEqual(est["VERIFIED"], 1)
                self.assertEqual(est["RENDERED"], 2)
                self.assertEqual(est["ERROR"], 0)

                # Bloqueo estricto si alguien intenta apuntar ruta_render al crudo OBS
                repo.marcar_estado(1, "VERIFIED", ruta_render=str(crudos[0]))
                with self.assertRaises(ValueError):
                    subidor_youtube.limpiar_render_seguro(repo.obtener(1), repo, renderizados_dir=rend_dir)
                self.assertTrue(crudos[0].is_file())


class TestSeguridadYCLI(unittest.TestCase):
    def test_auditar_repo_bloquea_oauth_sqlite_config_y_gocspx(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            (r / "client_secret.json").write_text("{}", encoding="utf-8")
            (r / "sub").mkdir()
            (r / "sub" / "client_secret_12345.apps.googleusercontent.com.json").write_text("{}", encoding="utf-8")
            (r / "sub" / "token_youtube.json").write_text("{}", encoding="utf-8")
            (r / "sub" / "predicas_config.json").write_text("{}", encoding="utf-8")
            (r / "estado.sqlite").write_bytes(b"SQLite format 3\x00")
            (r / "datos.sqlite3").write_bytes(b"SQLite format 3\x00")
            (r / "cache.db").write_bytes(b"db")
            # Construir token OAuth de prueba concatenado para que este test no active el detector
            (r / "fuga_oauth.py").write_text(
                "S = '" + "GOCSPX-" + "aBcDeFgHiJkLmNoPqRsTuVwXyZ'\n",
                encoding="utf-8",
            )
            (r / "predicas_config.ejemplo.json").write_text('{"lote_dir": "proyectos/demo"}\n', encoding="utf-8")

            for priv in (
                "client_secret.json",
                "sub/client_secret_12345.apps.googleusercontent.com.json",
                "sub/token_youtube.json",
                "sub/predicas_config.json",
            ):
                errs = auditar_repo.auditar_rutas([priv], root=r)
                self.assertTrue(any("[PRIVADO]" in e for e in errs), (priv, errs))

            for bdf in ("estado.sqlite", "datos.sqlite3", "cache.db"):
                errs = auditar_repo.auditar_rutas([bdf], root=r)
                self.assertTrue(any("[BINARIO]" in e for e in errs), (bdf, errs))

            errs_sec = auditar_repo.auditar_rutas(["fuga_oauth.py"], root=r)
            self.assertTrue(any("[SECRETO]" in e for e in errs_sec), errs_sec)

            # La plantilla ejemplo pública debe estar permitida
            self.assertEqual(auditar_repo.auditar_rutas(["predicas_config.ejemplo.json"], root=r), [])

    def test_cli_init_config_estado_y_buscar_python_predicas(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            lote = base / "proyectos" / "mi_lote"
            cfg_p = lote / "predicas_config.json"
            with patch.object(predicas_lote, "ROOT", base):
                rc1 = predicas_lote.main(
                    [
                        "--lote",
                        str(lote),
                        "--config",
                        str(cfg_p),
                        "init-config",
                        "--carpeta-entrada",
                        str(base / "obs"),
                        "--canal",
                        "Canal Demo",
                    ]
                )
                self.assertEqual(rc1, 0)
                self.assertTrue(cfg_p.is_file())
                self.assertTrue((lote / "renderizados").is_dir())
                self.assertTrue((lote / "credenciales").is_dir())

                rc2 = predicas_lote.main(["--lote", str(lote), "--config", str(cfg_p), "estado"])
                self.assertEqual(rc2, 0)

        # Helper de entorno
        ppy = _entorno.buscar_python_predicas(ROOT)
        if ppy is not None:
            self.assertTrue(ppy.is_file())


if __name__ == "__main__":
    unittest.main()
