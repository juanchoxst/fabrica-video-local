"""Pruebas automatizadas del estudio: 4 Formatos Oficiales, 4 Look Packs, Audio Humano, Video Real, DaVinci y Mapas Neón."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parent
ROOT = BASE.parent
sys.path.insert(0, str(BASE))
sys.path.insert(0, str(BASE / "visual_engine"))

from compilar import cargar_catalogo, compilar_plan
from estilo import comprobar
from look_packs import FUENTES_ESTUDIO, LOOK_PACKS, TRANSICIONES_VALIDAS, animar_transicion, obtener_look_pack
from verificar_recursos import verificar_proyecto


class TestMejorasEstudio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)

    def test_look_packs_y_fuentes_sin_bangers(self):
        self.assertEqual(len(LOOK_PACKS), 4)
        archivos = [f["archivo"] for f in FUENTES_ESTUDIO]
        self.assertNotIn("Bangers-Regular.ttf", archivos)
        self.assertGreaterEqual(len(archivos), 16)
        for clave in LOOK_PACKS:
            pack = obtener_look_pack(clave)
            self.assertIn(pack["transicion"], TRANSICIONES_VALIDAS)
            ent, sal = animar_transicion("esc1", 0.0, 3.0, pack["transicion"])
            self.assertIn("esc1", ent)
            self.assertIn("esc1", sal)
        # Alias legados resuelven sin romper proyectos previos
        self.assertEqual(obtener_look_pack("cronica_ilustrada")["id"], "editorial_claro")
        self.assertEqual(obtener_look_pack("estudio_nocturno")["id"], "prensa_archivo")
        self.assertEqual(obtener_look_pack("impacto_viral")["id"], "prensa_archivo")
        with self.assertRaises(ValueError):
            obtener_look_pack("pack_inexistente")

    def test_componentes_nuevos_y_look_pack_compilacion(self):
        catalogo = cargar_catalogo()
        for nuevo in ("nota_manuscrita", "ficha_expediente", "cortinilla_chicote"):
            self.assertIn(nuevo, catalogo)
        hf = self.p / "hf_video"
        (hf / "assets" / "fonts").mkdir(parents=True)
        (hf / "assets" / "fonts" / "Montserrat-Variable.ttf").write_bytes(b"f")
        (hf / "assets" / "fonts" / "PlayfairDisplay-Variable.ttf").write_bytes(b"f")
        (hf / "compositions").mkdir(parents=True)
        (hf / "compositions" / "custom_hero.html").write_text(
            '<template><div id="root" data-composition-id="hero_custom"></div></template>',
            encoding="utf-8",
        )
        plan_p = self.p / "plan_escenas.json"
        plan = {
            "estilo": 1,
            "look_pack": "prensa_archivo",
            "duracion_total": 14.0,
            "width": 1080,
            "height": 1920,
            "subtitulos": False,
            "audio": None,
            "escenas": [
                {
                    "id": "S01_Custom",
                    "motor": "custom",
                    "src": "compositions/custom_hero.html",
                    "start": 0.0,
                    "duration": 3.0,
                },
                {
                    "id": "S02_Nota",
                    "componente": "nota_manuscrita",
                    "start": 3.0,
                    "duration": 3.0,
                    "params": {"texto": "Observa la fecha", "subtexto": "Detalle clave"},
                },
                {
                    "id": "S03_Chicote",
                    "componente": "cortinilla_chicote",
                    "start": 6.0,
                    "duration": 0.7,
                    "params": {"titular": "ACTO II", "etiqueta": "ARCHIVO"},
                },
                {
                    "id": "S04_Expediente",
                    "componente": "ficha_expediente",
                    "start": 6.7,
                    "duration": 4.3,
                    "params": {
                        "codigo": "EXP-2026-01",
                        "titulo": "Resumen de hallazgos",
                        "datos": [
                            {"etiqueta": "Año", "valor": "1903"},
                            {"etiqueta": "Fuente", "valor": "Archivo Oficial"},
                        ],
                    },
                },
                {
                    "id": "S05_Foto25D",
                    "componente": "foto_25d",
                    "start": 11.0,
                    "duration": 3.0,
                    "params": {
                        "fondo": "assets/fotos/a.jpg",
                        "credito": "Archivo",
                        "direccion": "dolly_out",
                        "nota_margen": "Ver margen",
                    },
                },
            ],
        }
        plan_p.write_text(json.dumps(plan), encoding="utf-8")
        compilar_plan(plan_p, hf, dry_run=False)
        idx = (hf / "index.html").read_text(encoding="utf-8")
        ed = (hf / "compositions" / "editorial.html").read_text(encoding="utf-8")
        self.assertIn("JV_Playfair", idx)
        self.assertIn('data-composition-id="hero_custom"', idx)
        self.assertIn("--lp-accent: #E0483E", ed)
        self.assertIn("dp-exp-card", ed)
        self.assertIn("dp-hand-svg", ed)
        self.assertIn("dp-whip-panel", ed)
        self.assertNotIn("drop-shadow(", ed)

    def test_catalogo_4_formatos_y_animacion_explicita(self):
        cat_dir = ROOT / "recursos" / "catalogo_estilos"
        cat_path = cat_dir / "catalogo_maestro.json"
        cat = json.loads(cat_path.read_text(encoding="utf-8"))
        self.assertEqual([e["id"] for e in cat["estilos_maestros"]], [1, 2, 3, 4])
        self.assertEqual(cat["estilos_maestros"][2]["codigo"], "animacion_pro")
        self.assertEqual(list(cat_dir.glob("catalogo_*_estilos.png")), [])
        self.assertFalse((cat_dir / "index.html").exists())

        hf = self.p / "hf_hib"
        (hf / "assets" / "clips").mkdir(parents=True)
        (hf / "assets" / "clips" / "toma1.mp4").write_bytes(b"mp4data")
        (hf / "index.html").write_text(
            '<video src="assets/clips/toma1.mp4" data-start="0" data-duration="8"></video>',
            encoding="utf-8",
        )
        plan = {
            "estilo": 2,
            "look_pack": "codice_sacro",
            "duracion_total": 10.0,
            "escenas": [
                {
                    "id": "S01",
                    "motor": "video",
                    "src": "assets/clips/toma1.mp4",
                    "start": 0.0,
                    "duration": 8.0,
                }
            ],
        }
        res = comprobar(plan, hf)
        self.assertEqual(res["estilo"], 2)
        self.assertEqual(res["look_pack"], "codice_sacro")
        self.assertEqual(res["cobertura_pct"], 80.0)

    def test_verificar_recursos_sin_error_por_blender_string(self):
        # Valida la corrección del bug cuando archivos["blender"] es str o None
        from verificar_recursos import auditar_carpeta_proyecto

        (self.p / "hechos.json").write_text(
            json.dumps({"realidad_visual": [{"lugar": "Bosque", "que_no_hay": ["desierto"]}]}),
            encoding="utf-8",
        )
        (self.p / "escenas_blender.py").write_text("ASSET = 'tree_oak'\n", encoding="utf-8")
        (self.p / "plan_escenas.json").write_text(
            json.dumps(
                {
                    "estilo": 1,
                    "duracion_total": 5.0,
                    "escenas": [
                        {
                            "id": "S01",
                            "componente": "documento_resaltado",
                            "start": 0.0,
                            "duration": 5.0,
                            "params": {"fuente": "Oficial", "frase_clave": "Verificado"},
                        }
                    ],
                }
            ),
            encoding="utf-8",
        )
        res = auditar_carpeta_proyecto(self.p)
        self.assertTrue(res["ok"])

    def test_gestor_slug_y_estado(self):
        import gestor

        self.assertEqual(gestor._validar_slug_proyecto("2026-12-18_prueba"), "2026-12-18_prueba")
        with self.assertRaises(ValueError):
            gestor._validar_slug_proyecto("../hack")
        st = gestor.estado_estudio()
        self.assertEqual(len(st["estilos_maestros"]), 4)
        self.assertEqual(len(st["look_packs"]), 4)
        ids_lp = [lp["id"] for lp in st["look_packs"]]
        self.assertIn("codice_sacro", ids_lp)
        self.assertIn("radar_tecnico", ids_lp)
        self.assertIn("sculta", st["herramientas"])
        self.assertIn("gsap_plugins", st["herramientas"])
        self.assertTrue(st["herramientas"]["buscar_video_real"])
        self.assertTrue(st["herramientas"]["exportar_davinci"])
        self.assertTrue(st["herramientas"]["audio_humano_pro"])

    def test_sculta_compilacion_real_y_plano_svg(self):
        import sculta_prop

        st = sculta_prop.estado_sculta()
        if not st["disponible"]:
            self.skipTest("sculta.exe no instalado en este entorno")
        sc_file = self.p / "pieza.sculta"
        sc_file.write_text(
            'units("m")\npieza = box(0.2, 0.1, 0.05) | bevel(vertical, 0.01) | cut(cyl(0.02, 0.1))\n',
            encoding="utf-8",
        )
        res = sculta_prop.compilar_sculta(sc_file, salida_dir=self.p / "out", generar_png=True, generar_svg=True)
        self.assertTrue(res["ok"])
        self.assertGreater(res["glb_bytes"], 500)
        self.assertTrue(Path(res["preview_png"]).is_file())
        self.assertTrue(Path(res["blueprint_svg"]).is_file())

    def test_estilo_2_hibrido_y_siluetas_mapa(self):
        plan_hibrido = {
            "estilo": 2,
            "look_pack": "radar_tecnico",
            "duracion_total": 10.0,
            "escenas": [
                {"id": "S01", "motor": "mapa", "src": "assets/mapa.mp4", "start": 0.0, "duration": 5.0},
                {"id": "S02", "motor": "custom", "visual": "ilustracion", "src": "compositions/esc.html", "start": 5.0, "duration": 5.0},
            ],
        }
        res = comprobar(plan_hibrido)
        self.assertEqual(res["estilo"], 2)
        self.assertEqual(res["cobertura_pct"], 100.0)
        with self.assertRaises(ValueError):
            comprobar({**plan_hibrido, "estilo": 8})

        import buscar_silueta_mapa as bsm

        self.assertEqual(bsm.slugify("Departamento del Amazonas, Colombia"), "departamento_del_amazonas_colombia")
        geom = {
            "type": "Polygon",
            "coordinates": [[[0.0, 0.0], [1.0, 0.001], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0], [0.0, 0.0]]],
        }
        simp = bsm.simplificar_geometria(geom, 0.01)
        self.assertEqual(simp["type"], "Polygon")
        self.assertLessEqual(bsm._contar_vertices(simp), bsm._contar_vertices(geom))
        self.assertEqual(bsm._bbox_geometria(simp), [0.0, 0.0, 2.0, 2.0])
        self.assertTrue((ROOT / "herramientas" / "mapa_pro.mjs").is_file())

    def test_gsap_plugins_y_plano_tecnico_svg_compilar(self):
        hf = self.p / "hf_gsap"
        (hf / "assets" / "vendor" / "gsap_plugins").mkdir(parents=True)
        (hf / "assets" / "vendor" / "gsap_plugins" / "DrawSVGPlugin.min.js").write_text("// ok", encoding="utf-8")
        (hf / "assets" / "vendor" / "gsap_plugins" / "SplitText.min.js").write_text("// ok", encoding="utf-8")
        (hf / "assets" / "fotos").mkdir(parents=True)
        (hf / "assets" / "fotos" / "plano.svg").write_text("<svg></svg>", encoding="utf-8")
        plan_p = self.p / "plan_bp.json"
        plan = {
            "estilo": 1,
            "look_pack": "radar_tecnico",
            "duracion_total": 5.0,
            "width": 1080,
            "height": 1920,
            "subtitulos": False,
            "audio": None,
            "escenas": [
                {
                    "id": "S01_Plano",
                    "componente": "plano_tecnico_svg",
                    "start": 0.0,
                    "duration": 5.0,
                    "params": {
                        "svg": "assets/fotos/plano.svg",
                        "titulo": "Sección del mecanismo",
                        "credito": "Plano propio · Sculta",
                        "escala": "1:10",
                    },
                }
            ],
        }
        plan_p.write_text(json.dumps(plan), encoding="utf-8")
        compilar_plan(plan_p, hf, dry_run=False)
        idx = (hf / "index.html").read_text(encoding="utf-8")
        ed = (hf / "compositions" / "editorial.html").read_text(encoding="utf-8")
        self.assertIn("assets/vendor/gsap_plugins/DrawSVGPlugin.min.js", idx)
        self.assertIn("gsap.registerPlugin", idx)
        self.assertIn("dp-bp-canvas", ed)
        self.assertEqual(comprobar(plan, hf)["cobertura_pct"], 100.0)

    def test_ingerir_youtube_limpieza_vtt(self):
        import ingerir_youtube as iy

        self.assertEqual(iy.validar_url_youtube("https://youtu.be/dQw4w9WgXcQ"), "https://youtu.be/dQw4w9WgXcQ")
        with self.assertRaises(ValueError):
            iy.validar_url_youtube("https://example.com/video")
        vtt = (
            "WEBVTT\nKind: captions\n\n"
            "00:00:01.000 --> 00:00:03.000\nHola <c>mundo</c>\n\n"
            "00:00:03.000 --> 00:00:05.000\nHola mundo\nEsto es una prueba.\n"
        )
        limpio = iy.limpiar_vtt(vtt)
        self.assertIn("Hola mundo", limpio)
        self.assertIn("Esto es una prueba.", limpio)
        self.assertEqual(limpio.count("Hola mundo"), 1)

    def test_estilo_1_cine_ilustrado_y_objetos_diegeticos(self):
        catalogo = cargar_catalogo()
        for cid in (
            "narrativa_escena_svg",
            "narrativa_nivel",
            "narrativa_ticket",
            "narrativa_factura_split",
            "narrativa_reloj",
            "narrativa_pantalla_datos",
        ):
            self.assertIn(cid, catalogo)
        hf = self.p / "hf_n2d"
        (hf / "assets" / "escenas").mkdir(parents=True)
        (hf / "assets" / "escenas" / "casa.svg").write_text("<svg viewBox='0 0 100 100'></svg>", encoding="utf-8")
        plan_p = self.p / "plan_n2d.json"
        plan = {
            "estilo": 2,
            "look_pack": "editorial_claro",
            "duracion_total": 24.0,
            "width": 1080,
            "height": 1920,
            "subtitulos": False,
            "audio": None,
            "escenas": [
                {
                    "id": "S01_Nivel",
                    "componente": "narrativa_nivel",
                    "start": 0.0,
                    "duration": 3.0,
                    "params": {"numero": "1", "titulo": "Pobreza", "subtitulo": "$1.300.000 al mes"},
                },
                {
                    "id": "S02_Escena",
                    "componente": "narrativa_escena_svg",
                    "start": 3.0,
                    "duration": 4.0,
                    "params": {
                        "escena_svg": "assets/escenas/casa.svg",
                        "atmosfera": "lluvia",
                        "pastillas": [{"etiqueta": "Ingreso", "valor": "$1.300.000"}],
                    },
                },
                {
                    "id": "S03_Factura",
                    "componente": "narrativa_factura_split",
                    "start": 7.0,
                    "duration": 5.0,
                    "params": {
                        "titulo": "Contraste real",
                        "doc_a": {"cabecera": "Estrato 6", "sello": "CONTRIBUCIÓN", "filas": [{"etiqueta": "Recargo", "valor": "+20 %", "destacado": True}]},
                        "doc_b": {"cabecera": "Estrato 1", "sello": "SUBSIDIO", "filas": [{"etiqueta": "Ayuda", "valor": "-60 %", "destacado": True}]},
                    },
                },
                {
                    "id": "S04_Reloj",
                    "componente": "narrativa_reloj",
                    "start": 12.0,
                    "duration": 3.0,
                    "params": {"hora": "4:00", "etiqueta": "ALARMA", "subtitulo": "A hacer el tinto"},
                },
                {
                    "id": "S05_Pantalla",
                    "componente": "narrativa_pantalla_datos",
                    "start": 15.0,
                    "duration": 4.0,
                    "params": {
                        "titulo": "Ingreso del hogar",
                        "barras": [
                            {"etiqueta": "Nivel 1", "valor_num": 1.3, "valor_texto": "$1,3M"},
                            {"etiqueta": "Nivel 7", "valor_num": 55, "valor_texto": "$55M"},
                        ],
                    },
                },
                {
                    "id": "S06_Ticket",
                    "componente": "narrativa_ticket",
                    "start": 19.0,
                    "duration": 5.0,
                    "params": {
                        "titulo": "TU TICKET DEL MES",
                        "filas": [{"etiqueta": "Comida", "valor": "-650.000"}],
                        "sello_texto": "$0",
                    },
                },
            ],
        }
        plan_p.write_text(json.dumps(plan), encoding="utf-8")
        compilar_plan(plan_p, hf, dry_run=False)
        ed = (hf / "compositions" / "editorial.html").read_text(encoding="utf-8")
        self.assertIn("n2d-tk-stamp", ed)
        self.assertIn("n2d-doc-card", ed)
        self.assertIn("n2d-pill", ed)
        self.assertNotIn("drop-shadow(", ed)
        res = comprobar(plan, hf)
        self.assertEqual(res["estilo"], 2)
        self.assertEqual(res["look_pack"], "editorial_claro")
        self.assertEqual(res["cobertura_pct"], 100.0)

    def test_formato_1_objetos_3d_y_camara_cine(self):
        import blender_camara_cine as bcc

        self.assertIn("retrato_85", bcc.LENTES_CINE)
        self.assertEqual(bcc.obtener_lente("retrato_85")["lens_mm"], 85.0)

        hf = self.p / "hf_3d"
        (hf / "assets" / "clips_3d").mkdir(parents=True)
        (hf / "assets" / "clips_3d" / "plano_cine.mp4").write_bytes(b"mp4data")
        (hf / "index.html").write_text(
            '<video src="assets/clips_3d/plano_cine.mp4" data-start="0" data-duration="10"></video>',
            encoding="utf-8",
        )
        plan = {
            "estilo": 3,
            "look_pack": "radar_tecnico",
            "duracion_total": 10.0,
            "escenas": [
                {
                    "id": "S01_Objeto3D",
                    "motor": "blender",
                    "visual": "cine3d",
                    "src": "assets/clips_3d/plano_cine.mp4",
                    "start": 0.0,
                    "duration": 10.0,
                }
            ],
        }
        res = comprobar(plan, hf)
        self.assertEqual(res["estilo"], 3)
        self.assertEqual(res["look_pack"], "radar_tecnico")
        self.assertEqual(res["cobertura_pct"], 100.0)

    def test_blender_assets_loader_ambientcg_color_y_normalgl(self):
        from unittest.mock import patch
        import blender_assets_loader as bal

        base = self.p / "assets_3d"
        tex = base / "texturas" / "acg_BricksTest"
        tex.mkdir(parents=True)
        for name in (
            "BricksTest.png",
            "BricksTest_2K-JPG_Color.jpg",
            "BricksTest_2K-JPG_NormalDX.jpg",
            "BricksTest_2K-JPG_NormalGL.jpg",
            "BricksTest_2K-JPG_Roughness.jpg",
            "BricksTest_2K-JPG_Displacement.jpg",
        ):
            (tex / name).write_bytes(b"img")

        with patch.multiple(
            bal,
            ROOT=self.p,
            ASSETS_DIR=base,
            CATALOG_PATH=base / "catalogo_assets.json",
        ):
            cat = bal.indexar_catalogo(guardar=False)
        entry = cat["texturas"]["acg_BricksTest"]
        self.assertTrue(entry["diffuse"].endswith("BricksTest_2K-JPG_Color.jpg"))
        self.assertTrue(entry["normal"].endswith("BricksTest_2K-JPG_NormalGL.jpg"))
        self.assertTrue(entry["roughness"].endswith("BricksTest_2K-JPG_Roughness.jpg"))
        self.assertTrue(entry["displacement"].endswith("BricksTest_2K-JPG_Displacement.jpg"))

    def test_escena_25d_cine_frustum_y_modos(self):
        import escena_25d_cine as e25

        self.assertEqual(e25.MODOS_VALIDOS, ("cine", "relieve", "capas"))
        self.assertIn("respiracion", e25.MOVIMIENTOS_VALIDOS)
        self.assertIn("dolly_in", e25.MOVIMIENTOS_VALIDOS)
        self.assertIn("arco_suave", e25.MOVIMIENTOS_VALIDOS)

        args_def = e25._parse_args(["--entrada", "obra.jpg", "--salida", "out.mp4"])
        self.assertEqual(args_def.modo, "cine")
        self.assertEqual(args_def.movimiento, "respiracion")
        self.assertFalse(args_def.sin_optica_35mm)
        self.assertAlmostEqual(args_def.profundidad_capas, 0.42)

        args = e25._parse_args(
            [
                "--modo",
                "capas",
                "--sujeto",
                "s.png",
                "--fondo",
                "f.jpg",
                "--salida",
                "out.mp4",
                "--duracion",
                "3.5",
                "--polvo",
                "10",
                "--sin-optica-35mm",
            ]
        )
        self.assertEqual(args.modo, "capas")
        self.assertEqual(args.duracion, 3.5)
        self.assertEqual(args.polvo, 10)
        self.assertTrue(args.sin_optica_35mm)

        enc_916 = e25.calcular_encuadre_frustum(1080, 1920, 1080, 1920, altura_plano=4.0, lente_mm=42.0, overscan=1.10)
        self.assertGreater(enc_916["dist"], 4.0)
        self.assertLess(enc_916["vis_h"], 4.0)
        self.assertGreater(enc_916["margen_x"], 0.05)
        self.assertGreater(enc_916["margen_z"], 0.15)

        enc_169 = e25.calcular_encuadre_frustum(1920, 1080, 1920, 1080, altura_plano=4.0, lente_mm=42.0, overscan=1.12)
        self.assertLess(enc_169["vis_w"], enc_169["ancho_plano"])

    def test_acabado_cine_35mm_y_macro_qa_1a1(self):
        import subprocess

        vpy = ROOT / "herramientas" / "vision_env" / "Scripts" / "python.exe"
        if not vpy.is_file():
            self.skipTest("vision_env no presente en este equipo")

        img_in = self.p / "hero_test.png"
        img_out = self.p / "hero_35mm.png"
        macro_out = self.p / "hero_macro_qa.png"
        snippet = "\n".join(
            [
                "import sys, cv2, numpy as np",
                "from pathlib import Path",
                f"sys.path.insert(0, r'{ROOT / 'herramientas'}')",
                "import acabado_cine as ac",
                "img = np.zeros((720, 640, 3), dtype=np.uint8)",
                "img[:, :] = (90, 120, 150)",
                "img[100:260, 200:440] = (240, 245, 252)",
                "img[500:680, 120:520] = (40, 55, 70)",
                f"cv2.imwrite(r'{img_in}', img)",
                "out1 = ac.aplicar_optica_35mm(img, seed=42, frame_idx=0)",
                "out2 = ac.aplicar_optica_35mm(img, seed=42, frame_idx=0)",
                "out3 = ac.aplicar_optica_35mm(img, seed=42, frame_idx=1)",
                "assert out1.shape == img.shape and out1.dtype == np.uint8",
                "assert np.array_equal(out1, out2)",
                "assert not np.array_equal(out1, out3)",
                f"ac.procesar_imagen_35mm(Path(r'{img_in}'), Path(r'{img_out}'), seed=42)",
                f"info = ac.generar_hoja_macro_1a1(Path(r'{img_out}'), Path(r'{macro_out}'), crop_w=320, crop_h=240)",
                "assert info['ancho'] == 640 and info['alto'] == 720",
                "assert len(info['recortes']) == 3",
                "assert 60.0 < info['yavg_255'] < 200.0",
                f"sheet = cv2.imread(r'{macro_out}')",
                "assert sheet is not None and sheet.shape[0] > 480 and sheet.shape[1] > 640",
            ]
        )
        chk = subprocess.run([str(vpy), "-c", snippet], capture_output=True, text=True, check=False)
        self.assertEqual(chk.returncode, 0, chk.stderr)
        self.assertTrue(img_out.is_file())
        self.assertTrue(macro_out.is_file())

    def test_pack1_motion_pro_datos_transiciones_y_anclas(self):
        from look_packs import resolver_ritmo_motion
        from motion_pro import mapear_tiempos_voz

        for tr in ("mask_wipe", "match_cut", "iris_reveal"):
            self.assertIn(tr, TRANSICIONES_VALIDAS)
            ent, sal = animar_transicion("esc_mp", 1.0, 4.0, tr)
            self.assertIn("esc_mp", ent)
            self.assertIn("esc_mp", sal)

        self.assertGreater(resolver_ritmo_motion("bajo")["dur_mul"], resolver_ritmo_motion("alto")["dur_mul"])
        with self.assertRaises(ValueError):
            resolver_ritmo_motion("extremo")

        self.assertAlmostEqual(mapear_tiempos_voz(5.0, [(0.0, 0.0), (10.0, 12.0)]), 6.0)

        catalogo = cargar_catalogo()
        self.assertEqual(len(catalogo), 30)
        hf = self.p / "hf_mp"
        (hf / "assets" / "fotos").mkdir(parents=True)
        (hf / "assets" / "fotos" / "antes.jpg").write_bytes(b"a")
        (hf / "assets" / "fotos" / "despues.jpg").write_bytes(b"b")
        plan_p = self.p / "plan_mp.json"
        plan = {
            "estilo": 1,
            "look_pack": "radar_tecnico",
            "duracion_total": 31.0,
            "width": 1080,
            "height": 1920,
            "subtitulos": False,
            "audio": None,
            "escenas": [
                {
                    "id": "S01_Cnt",
                    "componente": "contador_pro",
                    "start": 0.0,
                    "duration": 4.0,
                    "params": {
                        "valor": 84,
                        "sufijo": "%",
                        "etiqueta": "AHORA",
                        "comparar_valor": 12,
                        "comparar_etiqueta": "ANTES",
                        "transicion": "match_cut",
                    },
                },
                {
                    "id": "S02_Bars",
                    "componente": "barras_anotadas",
                    "start": 4.0,
                    "duration": 5.0,
                    "params": {
                        "titulo": "Crecimiento real",
                        "barras": [
                            {"etiqueta": "2023", "valor": 20},
                            {"etiqueta": "2024", "valor": 48},
                            {"etiqueta": "2026", "valor": 95, "destacado": True},
                        ],
                        "apunte_titulo": "Salto clave",
                        "apunte_detalle": "Multiplicó x4.7 en tres años",
                        "transicion": "mask_wipe",
                    },
                },
                {
                    "id": "S03_Line",
                    "componente": "grafico_linea_vivo",
                    "start": 9.0,
                    "duration": 5.0,
                    "params": {
                        "titulo": "Evolución mensual",
                        "unidad": "%",
                        "puntos": [
                            {"etiqueta": "Ene", "valor": 12},
                            {"etiqueta": "Mar", "valor": 35},
                            {"etiqueta": "Jun", "valor": 78},
                        ],
                    },
                },
                {
                    "id": "S04_Donut",
                    "componente": "grafico_donut",
                    "start": 14.0,
                    "duration": 4.0,
                    "params": {
                        "titulo": "Distribución",
                        "centro_valor": "100%",
                        "centro_etiqueta": "TOTAL",
                        "segmentos": [
                            {"etiqueta": "A", "valor": 60},
                            {"etiqueta": "B", "valor": 25},
                            {"etiqueta": "C", "valor": 15},
                        ],
                    },
                },
                {
                    "id": "S05_Strike",
                    "componente": "tachar_reemplazar",
                    "start": 18.0,
                    "duration": 4.0,
                    "params": {
                        "etiqueta": "MITO VS REALIDAD",
                        "antes": "El dinero era el problema",
                        "despues": "La mentira fue el problema",
                    },
                },
                {
                    "id": "S06_Flow",
                    "componente": "diagrama_flujo_vivo",
                    "start": 22.0,
                    "duration": 5.0,
                    "params": {
                        "titulo": "Ciclo completo",
                        "modo": "ciclo",
                        "nodos": [
                            {"titulo": "Idea", "detalle": "Guion"},
                            {"titulo": "Pruebas", "detalle": "QA 1:1"},
                            {"titulo": "Entrega", "detalle": "MP4 30fps"},
                        ],
                    },
                },
                {
                    "id": "S07_Wipe",
                    "componente": "cortina_antes_despues",
                    "start": 27.0,
                    "duration": 4.0,
                    "params": {
                        "etiqueta_a": "ANTES",
                        "etiqueta_b": "DESPUÉS",
                        "imagen_a": "assets/fotos/antes.jpg",
                        "imagen_b": "assets/fotos/despues.jpg",
                        "credito": "Archivo propio",
                        "transicion": "iris_reveal",
                    },
                },
            ],
        }
        plan_p.write_text(json.dumps(plan), encoding="utf-8")
        compilar_plan(plan_p, hf, dry_run=False)
        ed = (hf / "compositions" / "editorial.html").read_text(encoding="utf-8")
        self.assertIn("getPointAtLength", ed)
        self.assertIn("mp-sr-bar", ed)
        self.assertIn("mp-wipe-div", ed)
        self.assertIn("mp-donut-row", ed)
        self.assertIn("mp-annot-line", ed)
        self.assertNotIn("drop-shadow(", ed)
        res = comprobar(plan, hf)
        self.assertEqual(res["cobertura_pct"], 100.0)

    def test_pack2_aroll_efectos_hf_y_gpu_validacion(self):
        import importlib.util

        hf = self.p / "hf_aroll"
        plan_p = self.p / "plan_aroll.json"
        plan = {
            "estilo": 4,
            "look_pack": "editorial_claro",
            "duracion_total": 24.0,
            "width": 1080,
            "height": 1920,
            "subtitulos": False,
            "audio": None,
            "escenas": [
                {"id": "A01_Chk", "componente": "aroll_checklist", "start": 0.0, "duration": 4.0, "params": {"items": ["Paso 1", "Paso 2"]}},
                {"id": "A02_Stamp", "componente": "aroll_sello_impacto", "start": 4.0, "duration": 2.5, "params": {"texto": "CLAVE"}},
                {"id": "A03_Arr", "componente": "aroll_apunte_flecha", "start": 6.5, "duration": 3.0, "params": {"texto": "Mira aquí"}},
                {"id": "A04_Flip", "componente": "aroll_cuenta_flip", "start": 9.5, "duration": 3.0, "params": {"pasos": ["3", "2", "1"]}},
                {"id": "A05_Glass", "componente": "aroll_tarjeta_cristal", "start": 12.5, "duration": 4.0, "params": {"titulo": "Retención", "valor": 78, "sufijo": "%", "delta": "+22%"}},
                {"id": "A06_Cmt", "componente": "aroll_comentario_pop", "start": 16.5, "duration": 4.0, "params": {"autor": "@espectador", "texto": "¿Cómo lo lograste?"}},
                {"id": "A07_Hed", "componente": "aroll_titular_split", "start": 20.5, "duration": 3.5, "params": {"titular": "El error invisible"}},
            ],
        }
        plan_p.write_text(json.dumps(plan), encoding="utf-8")
        compilar_plan(plan_p, hf, dry_run=False)
        ed = (hf / "compositions" / "editorial.html").read_text(encoding="utf-8")
        self.assertIn("ae-stamp", ed)
        self.assertIn("ae-flip-card", ed)
        self.assertIn("ae-lg-card", ed)
        self.assertNotIn("drop-shadow(", ed)
        self.assertEqual(comprobar(plan, hf)["cobertura_pct"], 100.0)

        # Validar módulo GPU sin requerir PyTorch en el Python del sistema
        fx_script = ROOT / "herramientas" / "mejora-aroll" / "efectos_aroll_gpu.py"
        spec = importlib.util.spec_from_file_location("efectos_aroll_gpu", fx_script)
        fx_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fx_mod)

        norm = fx_mod.validar_efectos(
            [
                {"tipo": "spotlight", "inicio": 1.0, "fin": 4.0, "oscuridad": 0.75},
                {"tipo": "backdrop_word", "inicio": 1.0, "fin": 4.0, "texto": "VERDAD"},
                {"tipo": "lean_in", "inicio": 5.0, "fin": 6.5, "zoom": 1.18},
                {"tipo": "pause_point", "inicio": 7.0, "fin": 9.0, "texto": "Detalle"},
            ]
        )
        self.assertEqual(len(norm), 4)
        self.assertEqual(fx_mod.evaluar_envelope(0.5, 1.0, 4.0), 0.0)
        self.assertEqual(fx_mod.evaluar_envelope(2.5, 1.0, 4.0), 1.0)
        self.assertGreater(fx_mod.evaluar_envelope(1.1, 1.0, 4.0), 0.0)
        self.assertLess(fx_mod.evaluar_envelope(1.1, 1.0, 4.0), 1.0)
        with self.assertRaises(ValueError):
            fx_mod.validar_efectos([{"tipo": "backdrop_word", "inicio": 1.0, "fin": 2.0}])

    def test_pack3_paralaje_nativo_ecc_pixel_grafting_y_homografia(self):
        import subprocess

        vpy = ROOT / "herramientas" / "vision_env" / "Scripts" / "python.exe"
        if not vpy.is_file():
            self.skipTest("vision_env no presente en este equipo")

        out_dir = self.p / "par25d_test"
        snippet = "\n".join(
            [
                "import sys, cv2, numpy as np",
                "from pathlib import Path",
                f"sys.path.insert(0, r'{ROOT / 'herramientas'}')",
                "import paralaje_nativo_25d as p25",
                f"base = Path(r'{out_dir}')",
                "base.mkdir(parents=True, exist_ok=True)",
                "rng = np.random.default_rng(7)",
                "h, w = 360, 270",
                "orig = np.zeros((h, w, 3), dtype=np.uint8)",
                "for y in range(h):",
                "    orig[y, :, 0] = int(40 + 110 * y / h)",
                "    orig[y, :, 1] = int(60 + 90 * y / h)",
                "    orig[y, :, 2] = int(80 + 70 * y / h)",
                "cv2.rectangle(orig, (20, 20), (250, 150), (180, 145, 100), -1)",
                "cv2.circle(orig, (135, 200), 62, (60, 110, 210), -1)",
                "cv2.circle(orig, (120, 185), 14, (235, 230, 220), -1)",
                "cv2.circle(orig, (152, 185), 14, (235, 230, 220), -1)",
                "orig = np.clip(orig.astype(np.int16) + rng.integers(-12, 13, orig.shape), 0, 255).astype(np.uint8)",
                "p_orig = base / 'hero.png'",
                "cv2.imwrite(str(p_orig), orig)",
                "l1 = cv2.cvtColor(orig, cv2.COLOR_BGR2BGRA)",
                "l1[:, :, :3] = np.clip(l1[:, :, :3].astype(np.int16) - 10, 0, 255).astype(np.uint8)",
                "l2 = np.zeros((h, w, 4), dtype=np.uint8)",
                "mask = np.zeros((h, w), dtype=np.uint8)",
                "cv2.circle(mask, (135, 200), 64, 255, -1)",
                "l2[:, :, :3] = np.clip(orig.astype(np.int16) + 18, 0, 255).astype(np.uint8)",
                "l2[:, :, 3] = cv2.GaussianBlur(mask, (5, 5), 0)",
                "M_shift = np.array([[1.0, 0.0, 5.0], [0.0, 1.0, -3.0]], dtype=np.float32)",
                "l2_bad = cv2.warpAffine(l2, M_shift, (w, h), borderMode=cv2.BORDER_CONSTANT, borderValue=(0,0,0,0))",
                "p_l1, p_l2 = base / 'L1.png', base / 'L2.png'",
                "cv2.imwrite(str(p_l1), l1)",
                "cv2.imwrite(str(p_l2), l2_bad)",
                "rep = p25.verificar_y_reparar_capas(p_orig, [p_l1, p_l2], base / 'qa_out', generar_macro=True)",
                "assert rep['despues']['sujeto']['ssim'] > rep['antes']['sujeto']['ssim']",
                "assert rep['despues']['sujeto']['ssim'] >= 0.95, rep",
                "assert rep['despues']['sujeto']['mae'] < rep['antes']['sujeto']['mae']",
                "assert Path(rep['qa_diff_heatmap']).is_file()",
                "assert Path(rep['qa_macro_1a1']).is_file()",
                "for preset in p25.PRESETS_CAMARA:",
                "    ov = p25._calcular_overscan_seguro(w, h, [1.85, 1.0], preset, 1.0)",
                "    assert 1.04 <= ov <= 1.40",
                "    H = p25.calcular_homografia_plano(w, h, 1.4, 0.02, -0.01, 0.08, 1.0, ov)",
                "    assert H.shape == (3, 3)",
            ]
        )
        chk = subprocess.run([str(vpy), "-c", snippet], capture_output=True, text=True, check=False)
        self.assertEqual(chk.returncode, 0, chk.stderr)

    def test_museos_cc0_y_buscar_3d_libre(self):
        import io
        from unittest.mock import patch
        import buscar_3d_libre as b3d
        import buscar_evidencia as be

        class _FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        cleveland_payload = json.dumps(
            {
                "data": [
                    {
                        "title": "The Tribute Money",
                        "creators": [{"description": "Rembrandt (Dutch)"}],
                        "creation_date": "1655",
                        "technique": "Oil on canvas",
                        "url": "https://openaccess.clevelandart.org/1",
                        "images": {"print": {"url": "https://img/1.jpg", "width": 2400, "height": 1800}},
                    }
                ]
            }
        ).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=_FakeResp(cleveland_payload)):
            res_cl = be.buscar_cleveland("tribute", limite=2)
        self.assertEqual(len(res_cl), 1)
        self.assertTrue(res_cl[0]["licencia_libre"])
        self.assertIn("Cleveland Museum of Art", res_cl[0]["credito_corto"])

        artic_payload = json.dumps(
            {
                "config": {"iiif_url": "https://www.artic.edu/iiif/2"},
                "data": [
                    {
                        "id": 99,
                        "title": "Saint Peter",
                        "artist_title": "El Greco",
                        "date_display": "1600",
                        "image_id": "abc-123",
                        "medium_display": "Oil",
                        "is_public_domain": True,
                    }
                ],
            }
        ).encode("utf-8")
        with patch("urllib.request.urlopen", return_value=_FakeResp(artic_payload)):
            res_ar = be.buscar_artic("peter", limite=2)
        self.assertEqual(len(res_ar), 1)
        self.assertIn("/abc-123/full/1600,/0/default.jpg", res_ar[0]["download_url"])

        with patch.object(
            b3d,
            "_get_json",
            return_value={
                "foundAssets": [
                    {
                        "assetId": "Bricks097",
                        "displayName": "Bricks 097",
                        "dataType": "Material",
                        "downloadFolders": {
                            "default": {
                                "downloadFiletypeCategories": {
                                    "zip": {"downloads": [{"attribute": "2K-JPG", "downloadLink": "https://x/z.zip"}]}
                                }
                            }
                        },
                    }
                ]
            },
        ):
            res_acg = b3d.buscar_ambientcg("brick", limite=2)
        self.assertEqual(len(res_acg), 1)
        self.assertEqual(res_acg[0]["id"], "Bricks097")
        self.assertEqual(res_acg[0]["licencia"], "CC0")

    def test_administrar_limpiar_pruebas_y_mezcla_banda(self):
        import subprocess
        from unittest.mock import patch
        import administrar as adm

        proy = self.p / "proyectos" / "demo_p"
        snaps = proy / "snapshots"
        snaps.mkdir(parents=True)
        (proy / "guion.json").write_text("[]", encoding="utf-8")
        (proy / "probe_test.py").write_text("x=1", encoding="utf-8")
        (snaps / "probe_frame.png").write_bytes(b"p")
        (snaps / "hero_final.png").write_bytes(b"h")

        with patch.object(adm, "ROOT", self.p):
            sim = adm.limpiar_pruebas("demo_p", aplicar=False)
            self.assertEqual(sim, 2)
            self.assertTrue((proy / "probe_test.py").exists())
            real = adm.limpiar_pruebas("demo_p", aplicar=True)
            self.assertEqual(real, 2)
            self.assertFalse((proy / "probe_test.py").exists())
            self.assertFalse((snaps / "probe_frame.png").exists())
            self.assertTrue((proy / "guion.json").exists())
            self.assertTrue((snaps / "hero_final.png").exists())

        mix_py = ROOT / "herramientas" / "mezcla_audio" / ".venv" / "Scripts" / "python.exe"
        if mix_py.is_file():
            snippet = "\n".join(
                [
                    "import sys, tempfile, numpy as np",
                    "from pathlib import Path",
                    f"sys.path.insert(0, r'{ROOT / 'herramientas' / 'mezcla_audio'}')",
                    "import mezclar as m",
                    "buf = np.ones((2, m.SR * 4), dtype=np.float32)",
                    "out = m.aplicar_dinamica_musica(buf, [",
                    "    {'tipo': 'corte_musica', 't': 1.0, 'duracion': 1.0, 'nivel_db': -40},",
                    "    {'tipo': 'subida_musica', 't': 2.5, 'duracion': 1.0, 'boost_db': 3.0},",
                    "])",
                    "assert out[:, int(1.5 * m.SR)].max() < 0.05",
                    "assert out[:, int(3.0 * m.SR)].max() > 1.3",
                    "with tempfile.TemporaryDirectory() as d:",
                    "    td = Path(d)",
                    "    (td / 'pista_demo.mp3').write_bytes(b'x')",
                    "    m.MUSICA_DIR = td",
                    "    r = m.resolver_musica('pista_demo.wav')",
                    "    assert r.name == 'pista_demo.mp3' and r.is_file()",
                ]
            )
            chk = subprocess.run(
                [str(mix_py), "-c", snippet],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(chk.returncode, 0, chk.stderr)

    def test_fase2_y_fase3_audio_humano_video_real_y_davinci(self):
        import audio_humano_pro as ahp
        import buscar_video_real as bvr
        import exportar_davinci as edav
        import xml.etree.ElementTree as ET

        # 1. Pipeline voz humana real (dry-run + filtro de silencios)
        filtro = ahp.construir_filtro_silencios(umbral_db=-42.0, max_pausa_s=0.55, conservar_s=0.20)
        self.assertIn("silenceremove", filtro)
        self.assertIn("-42.0dB", filtro)
        plan_voz = ahp.planificar_pipeline_humano(
            self.p / "cruda.wav", self.p / "proy", limpiar="dereverb", recortar_silencios=True, transcribir=True
        )
        self.assertIn("uvr_dereverb", plan_voz["pasos"])
        self.assertIn("recortar_silencios_naturales", plan_voz["pasos"])
        with self.assertRaises(ValueError):
            ahp.planificar_pipeline_humano(self.p / "cruda.wav", self.p / "proy", limpiar="invalido")

        # 2. Normalización de vídeo real seek-exacto (30 fps, gop 15, sin B-frames)
        from unittest.mock import patch

        with patch.object(bvr, "find_ffmpeg", return_value="ffmpeg"):
            cmd = bvr.construir_cmd_normalizar_clip(self.p / "in.webm", self.p / "out.mp4", fps=30, max_duracion=5.0, inicio=1.5)
        self.assertIn("-bf", cmd)
        self.assertIn("0", cmd)
        self.assertIn("yuv420p", cmd)
        self.assertIn("-an", cmd)

        # 3. Exportador FCPXML 1.9 válido para DaVinci Resolve 21
        proy = self.p / "demo_davinci"
        hf = proy / "hf_video"
        (hf / "assets" / "clips").mkdir(parents=True)
        (hf / "assets" / "clips" / "toma1.mp4").write_bytes(b"mp4")
        (hf / "assets" / "audio_master.wav").write_bytes(b"wav")
        (proy / "locucion_completa.srt").write_text("1\n00:00:00,000 --> 00:00:02,000\nHola\n", encoding="utf-8")
        (proy / "plan_escenas.json").write_text(
            json.dumps(
                {
                    "estilo": 1,
                    "look_pack": "prensa_archivo",
                    "duracion_total": 10.0,
                    "width": 1080,
                    "height": 1920,
                    "audio": "assets/audio_master.wav",
                    "escenas": [
                        {"id": "S01_Real", "motor": "video", "src": "assets/clips/toma1.mp4", "start": 0.0, "duration": 6.0},
                        {"id": "S02_Doc", "componente": "documento_resaltado", "start": 6.0, "duration": 4.0, "params": {"fuente": "Oficial", "frase_clave": "Dato"}},
                    ],
                }
            ),
            encoding="utf-8",
        )
        res_dav = edav.exportar_paquete_davinci(proy)
        self.assertTrue(res_dav["ok"])
        xml_path = Path(res_dav["fcpxml"])
        self.assertTrue(xml_path.is_file())
        self.assertIn("locucion_completa.srt", res_dav["srts"])
        tree = ET.fromstring(xml_path.read_text(encoding="utf-8"))
        self.assertEqual(tree.tag, "fcpxml")
        self.assertEqual(tree.attrib.get("version"), "1.9")
        self.assertIn("S01_Real", xml_path.read_text(encoding="utf-8"))
        self.assertIn("S02_Doc", xml_path.read_text(encoding="utf-8"))

        # 4. Detector de perfiles vocales duplicados y piso de sala en generar_guion.py
        import subprocess

        qpy = ROOT / "herramientas" / "qwen-tts" / ".venv" / "Scripts" / "python.exe"
        if qpy.is_file():
            chk_q = subprocess.run(
                [
                    str(qpy),
                    "-c",
                    "\n".join(
                        [
                            "import sys",
                            f"sys.path.insert(0, r'{ROOT / 'herramientas' / 'qwen-tts'}')",
                            "import generar_guion as gg",
                            "avisos = gg.detectar_perfiles_duplicados([{'perfil':'narrador','ref_audio':'a.wav'},{'perfil':'documental','ref_audio':'a.wav'}])",
                            "assert len(avisos) == 1 and 'MISMO audio' in avisos[0]",
                            "p = gg.generar_pausa_natural(24000, 0.3, piso_db=-68.0)",
                            "assert len(p) == 7200 and float(abs(p).max()) > 0.0 and float(abs(p).max()) < 0.01",
                        ]
                    ),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(chk_q.returncode, 0, chk_q.stderr)

    def test_candado_nucleo_solo_lectura_e_integridad(self):
        import candado_nucleo as cn

        # Crear mini-estudio temporal aislado para probar bloqueo, rechazo de escritura y detección
        fake = self.p / "mini_estudio"
        (fake / "herramientas").mkdir(parents=True)
        (fake / "proyectos" / "mi_video").mkdir(parents=True)
        (fake / "AGENTS.md").write_text("# Reglas\n", encoding="utf-8")
        (fake / "herramientas" / "motor.py").write_text("x = 1\n", encoding="utf-8")
        (fake / "proyectos" / "mi_video" / "guion.json").write_text("[]", encoding="utf-8")

        try:
            res = cn.bloquear_nucleo(fake)
            self.assertEqual(res["total_archivos"], 2)
            rep = cn.verificar_nucleo(fake)
            self.assertTrue(rep["ok"], rep)

            # Los archivos del núcleo deben bloquear escritura directa con PermissionError
            with self.assertRaises(PermissionError):
                (fake / "herramientas" / "motor.py").write_text("hack = True\n", encoding="utf-8")

            # proyectos/ sigue 100 % escribible
            (fake / "proyectos" / "mi_video" / "nuevo.txt").write_text("ok", encoding="utf-8")
            self.assertTrue((fake / "proyectos" / "mi_video" / "nuevo.txt").is_file())

            # Si alguien crea un archivo no autorizado en herramientas/, verificar_nucleo lo detecta
            (fake / "herramientas" / "intruso.py").write_text("y = 2\n", encoding="utf-8")
            rep2 = cn.verificar_nucleo(fake)
            self.assertFalse(rep2["ok"])
            self.assertIn("herramientas/intruso.py", rep2["nuevos_no_autorizados"])
        finally:
            cn.desbloquear_nucleo(fake)

    def test_qa_short_no_bloquea_por_encima_de_45_mib(self):
        from unittest.mock import patch, MagicMock
        import qa_local

        mp4 = self.p / "short_65mb.mp4"
        mp4.write_bytes(b"fake")
        fake_stat = MagicMock()
        fake_stat.st_size = int(65.0 * 1024 * 1024)

        probe_res = MagicMock(
            returncode=0,
            stdout=json.dumps(
                {
                    "format": {"duration": "74.5", "size": str(fake_stat.st_size)},
                    "streams": [
                        {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "30/1", "pix_fmt": "yuv420p"},
                        {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000"},
                    ],
                }
            ),
            stderr="",
        )
        ff_res = MagicMock(
            returncode=0,
            stdout="lavfi.signalstats.YAVG=110.0\n",
            stderr="  I:         -14.0 LUFS\n",
        )
        with (
            patch.object(Path, "stat", return_value=fake_stat),
            patch("subprocess.run", side_effect=[probe_res, ff_res]),
            patch.object(qa_local, "anotar"),
        ):
            ok, errs = qa_local.verificar_mp4(mp4, "short")
        self.assertTrue(ok, errs)
        self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
