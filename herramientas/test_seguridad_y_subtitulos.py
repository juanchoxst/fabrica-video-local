"""Pruebas unitarias para auditar_repo, generar_subtitulos_hf, _entorno, _comun, gestor UI y catalogo único."""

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
if str(HERR / "visual_engine") not in sys.path:
    sys.path.insert(0, str(HERR / "visual_engine"))
if str(HERR / "hyperframes" / "kit_estudio") not in sys.path:
    sys.path.insert(0, str(HERR / "hyperframes" / "kit_estudio"))

import auditar_repo
import _entorno
import blender_lookdev_pro
import estudio
import gestor
import profundidad_3d
import generar_subtitulos_hf as subhf
from _comun import _color, _esc


class TestAuditarRepo(unittest.TestCase):
    def test_detecta_secretos_binarios_env_y_privacidad(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            (r / ".privacidad_local.txt").write_text("marca_secreta_xyz\n[regex_invalido\n", encoding="utf-8")
            (r / "ok.py").write_text("print('hola')\n", encoding="utf-8")
            (r / "con_google_key.py").write_text("K = '" + "AIza" + "SyA1234567890abcdefghijklmnopqrstuvwx'\n", encoding="utf-8")
            (r / "con_ruta.py").write_text("P = r'" + "C:\\" + "Users\\alguien\\archivo.txt'\n", encoding="utf-8")
            (r / "con_priv.py").write_text("X = 'marca_secreta_xyz'\n", encoding="utf-8")
            (r / ".env.local").write_text("SECRET=1\n", encoding="utf-8")
            (r / ".env.example").write_text("SECRET=\n", encoding="utf-8")
            (r / "clip.mp4").write_bytes(b"\x00\x01\x02")
            (r / "pesado.txt").write_bytes(b"a" * (auditar_repo.MAX_BYTES + 10))

            self.assertEqual(auditar_repo.auditar_rutas(["ok.py", ".env.example"], root=r), [])

            err_key = auditar_repo.auditar_rutas(["con_google_key.py"], root=r)
            self.assertTrue(any("[SECRETO]" in e for e in err_key), err_key)

            err_ruta = auditar_repo.auditar_rutas(["con_ruta.py"], root=r)
            self.assertTrue(any("[SECRETO]" in e for e in err_ruta), err_ruta)

            err_priv = auditar_repo.auditar_rutas(["con_priv.py"], root=r)
            self.assertTrue(any("[PRIVACIDAD]" in e for e in err_priv), err_priv)

            err_env = auditar_repo.auditar_rutas([".env.local"], root=r)
            self.assertTrue(any("[PRIVADO]" in e for e in err_env), err_env)

            err_bin = auditar_repo.auditar_rutas(["clip.mp4"], root=r)
            self.assertTrue(any("[BINARIO]" in e for e in err_bin), err_bin)

            err_peso = auditar_repo.auditar_rutas(["pesado.txt"], root=r)
            self.assertTrue(any("[PESO]" in e for e in err_peso), err_peso)

    def test_precommit_lee_blob_en_staging_no_disco(self):
        with tempfile.TemporaryDirectory() as td:
            r = Path(td)
            subprocess.run(["git", "init", "-q", "-b", "main"], cwd=r, check=True)
            f = r / "modulo.py"
            f.write_text("TOKEN = '" + "ghp_" + "1234567890abcdefghijklmnop'\n", encoding="utf-8")
            subprocess.run(["git", "add", "modulo.py"], cwd=r, check=True)
            # Se limpia el archivo en disco SIN re-stagear: el secreto sigue en el índice
            f.write_text("TOKEN = ''\n", encoding="utf-8")

            errs_disco = auditar_repo.auditar_rutas(["modulo.py"], root=r, desde_staging=False)
            errs_stage = auditar_repo.auditar_rutas(["modulo.py"], root=r, desde_staging=True)
            self.assertEqual(errs_disco, [])
            self.assertTrue(any("[SECRETO]" in e for e in errs_stage), errs_stage)


class TestSubtitulosHF(unittest.TestCase):
    def test_agrupar_evita_conectores_colgados_y_sin_solapes(self):
        palabras = [
            {"word": "La", "start": 0.00, "end": 0.15},
            {"word": "torre", "start": 0.16, "end": 0.42},
            {"word": "de", "start": 0.43, "end": 0.55},
            {"word": "marfil", "start": 0.56, "end": 0.90},
            {"word": "brilla", "start": 0.92, "end": 1.20},
            {"word": "<hoy>", "start": 1.22, "end": 1.50},
        ]
        grupos = subhf.agrupar_palabras(palabras, max_palabras=3, max_chars=20)
        self.assertGreaterEqual(len(grupos), 2)
        # "de" no debe quedar colgado al final del primer grupo
        self.assertNotEqual(grupos[0][-1]["t"].lower(), "de")

        html_doc, solapes = subhf.construir_html(grupos, formato="9x16")
        self.assertEqual(solapes, 0)
        self.assertIn("top: 1288px;", html_doc)
        self.assertIn("&lt;hoy&gt;", html_doc)
        self.assertNotIn("drop-shadow", html_doc)
        self.assertIn('data-estilo="cine_editorial"', html_doc)
        self.assertIn("sub-scrim", html_doc)

        for est in subhf.ESTILOS_SUBTITULOS:
            doc_e, s_e = subhf.construir_html(grupos, formato="9x16", estilo=est)
            self.assertEqual(s_e, 0)
            self.assertIn(f'data-estilo="{est}"', doc_e)
            self.assertNotIn("drop-shadow", doc_e)

        # Estilo tech_editorial con temas oscuro/claro y palabras clave con color propio
        claves = subhf.parsear_palabras_clave("marfil:#7C3AED,brilla:#15803D")
        temas = subhf.parsear_temas_tiempo("0:oscuro,0.8:claro")
        doc_te, s_te = subhf.construir_html(
            grupos, formato="9x16", estilo="tech_editorial", palabras_clave=claves, temas_tiempo=temas
        )
        self.assertEqual(s_te, 0)
        self.assertIn("tema-oscuro", doc_te)
        self.assertIn("tema-claro", doc_te)
        self.assertIn("sub-w-serif", doc_te)
        self.assertIn("#7C3AED", doc_te)

        # Generador de banners-capítulo
        import generar_banners_hf as banhf
        bhtml = banhf.construir_banners_html(
            [
                {"inicio": 0.0, "fin": 5.0, "linea1": "IA de 30 GB", "linea2": "EN 8 GB DE GPU", "color_caja": "#7C3AED", "tema": "oscuro"},
                {"inicio": 5.0, "fin": 10.0, "linea1": "Local", "linea2": "EN TU PC", "color_caja": "#15803D", "tema": "claro"},
            ],
            formato="9x16",
        )
        self.assertIn('data-composition-id="banners"', bhtml)
        self.assertNotIn("drop-shadow", bhtml)
        self.assertIn("#141418", bhtml)

    def test_profundidad_3d_curvas_y_particulas(self):
        self.assertAlmostEqual(profundidad_3d.suavizar_curva_cine(0.0), 0.0, places=6)
        self.assertAlmostEqual(profundidad_3d.suavizar_curva_cine(1.0), 1.0, places=6)
        self.assertAlmostEqual(profundidad_3d.suavizar_curva_cine(0.5), 0.5, places=6)
        for preset in profundidad_3d.PRESETS_CAMARA:
            c0 = profundidad_3d.calcular_camara_frame(0.0, preset=preset)
            c1 = profundidad_3d.calcular_camara_frame(1.0, preset=preset)
            self.assertGreater(c0["zoom"], 0.9)
            self.assertGreater(c1["zoom"], 0.9)
            self.assertTrue(0.05 <= c0["focus_z"] <= 0.95)
        pts = profundidad_3d.generar_particulas_3d(40, seed=7)
        self.assertEqual(len(pts), 40)
        self.assertTrue(all(0.0 < p["z"] < 1.0 for p in pts))

    def test_estandar_grafico_local_blender_y_threejs(self):
        # Ningún preset oficial de Blender Lookdev Pro puede salir oscuro/subexpuesto
        self.assertGreaterEqual(len(blender_lookdev_pro.ESTUDIO_PRESETS), 5)
        for nombre, cfg in blender_lookdev_pro.ESTUDIO_PRESETS.items():
            self.assertGreaterEqual(cfg["exposure"], 0.0, f"Preset oscuro: {nombre}")
            self.assertGreaterEqual(cfg["ibl_strength"], 0.30, f"IBL muy bajo: {nombre}")
        self.assertGreaterEqual(len(blender_lookdev_pro.MATERIALES_CINE), 7)

        # Plantilla oficial Three.js debe incluir IBL real + Post-Procesado ACES + Bloom + Material físico
        t3 = (ROOT / "herramientas/hyperframes/kit_estudio/componentes/escena_25d_threejs.html").read_text(encoding="utf-8")
        for token in ("RoomEnvironment", "PMREMGenerator", "EffectComposer", "UnrealBloomPass", "OutputPass", "MeshPhysicalMaterial", "RoundedBoxGeometry"):
            self.assertIn(token, t3, f"Falta {token} en plantilla Three.js Pro")

        # El estándar gráfico permanente debe existir
        self.assertTrue((ROOT / "documentacion/ESTANDAR_GRAFICO_PRO.md").is_file())

    def test_nuevo_proyecto_hf_default_threejs_y_manim_y_qa_estandar(self):
        import qa_local
        sys.path.insert(0, str(HERR / "manim"))
        import grafica_pro

        # 1. nuevo_proyecto_hf.py no debe crashear con sus defaults (look-pack válido) y debe inyectar plugins GSAP + importmap
        import os

        with tempfile.TemporaryDirectory() as td:
            hf_dir = Path(td) / "hf_demo"
            env = dict(os.environ)
            tiene_vendor_local = (HERR / "hyperframes/kit_estudio/vendor/gsap.min.js").is_file()
            tiene_fuente_local = (ROOT / "recursos/fuentes/Montserrat-Variable.ttf").is_file()
            if not tiene_vendor_local or not tiene_fuente_local:
                fake_local = Path(td) / "fake_local"
                rt = fake_local / "FabricaVideo" / "runtime-v1"
                (rt / "vendor" / "gsap_plugins").mkdir(parents=True, exist_ok=True)
                (rt / "vendor" / "addons" / "environments").mkdir(parents=True, exist_ok=True)
                (rt / "fuentes").mkdir(parents=True, exist_ok=True)
                (rt / "vendor" / "gsap.min.js").write_text("window.gsap={};", encoding="utf-8")
                (rt / "vendor" / "three.module.js").write_text("export {};", encoding="utf-8")
                (rt / "vendor" / "three.core.js").write_text("export {};", encoding="utf-8")
                (rt / "vendor" / "gsap_plugins" / "SplitText.min.js").write_text("window.SplitText={};", encoding="utf-8")
                (rt / "vendor" / "addons" / "environments" / "RoomEnvironment.js").write_text("export class RoomEnvironment {}", encoding="utf-8")
                (rt / "fuentes" / "Montserrat-Variable.ttf").write_bytes(b"ttf")
                env["LOCALAPPDATA"] = str(fake_local)
            proc = subprocess.run(
                [sys.executable, "-B", str(HERR / "hyperframes/kit_estudio/nuevo_proyecto_hf.py"), "--dir", str(hf_dir), "--threejs"],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
                env=env,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            idx_html = (hf_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn('type="importmap"', idx_html)
            self.assertIn("SplitText.min.js", idx_html)
            self.assertTrue((hf_dir / "assets/vendor/addons/environments/RoomEnvironment.js").is_file())

        # 2. catalogo.json eliminó widgets legados y diapositivas editoriales planas
        cat = json.loads((HERR / "visual_engine/catalogo.json").read_text(encoding="utf-8"))
        by_id = {c["id"]: c for c in cat["componentes"]}
        self.assertNotIn("route_overlay", by_id)
        self.assertNotIn("distance_marker", by_id)
        self.assertNotIn("titulo", by_id)
        self.assertIn("contador_pro", by_id)

        # 3. Plantilla Manim Pro conectada a los 5 Look Packs
        pal = grafica_pro.paleta_manim_desde_pack("radar_tecnico")
        self.assertEqual(pal["id"], "radar_tecnico")
        code = grafica_pro.construir_codigo_escena(
            {"titulo": "Prueba", "unidad": "%", "items": [{"etiqueta": "A", "valor": 40}, {"etiqueta": "B", "valor": 85}]},
            pal,
            formato="9x16",
        )
        self.assertIn("class GraficaEstudioPro", code)

        # 4. qa_local.verificar_hf detecta regresiones de Estándar Gráfico Pro
        with tempfile.TemporaryDirectory() as td:
            hf_bad = Path(td)
            (hf_bad / "index.html").write_text(
                '<div id="root"><script>new THREE.WebGLRenderer()</script></div>', encoding="utf-8"
            )
            # Debe ejecutarse sin excepción (capturamos salida)
            qa_local.verificar_hf(hf_bad)


class TestModulosComunesYCatalogo(unittest.TestCase):
    def test_comun_esc_y_color(self):
        self.assertEqual(_esc('<a "x">'), "&lt;a &quot;x&quot;&gt;")
        self.assertEqual(_color("#aabbcc"), "#aabbcc")
        self.assertEqual(_color("", "#112233"), "#112233")
        with self.assertRaises(ValueError):
            _color("rojo")

    def test_entorno_helpers(self):
        self.assertEqual(_entorno.ROOT, ROOT)
        vpy = _entorno.buscar_python_vision(ROOT)
        if vpy is not None:
            self.assertTrue(vpy.is_file())
        cpy = _entorno.buscar_python_cuda(ROOT)
        if cpy is not None:
            self.assertTrue(cpy.is_file())

    def test_gestor_ui_externa_y_catalogo_unico(self):
        html = gestor._html_dashboard("tok_demo_123")
        self.assertIn("<!doctype html>", html.lower())
        self.assertIn('"tok_demo_123"', html)
        self.assertNotIn("__CSRF_TOKEN__", html)
        self.assertNotIn("__FONT_FACES__", html)

        # catalogo_maestro.json debe ser la única fuente (sin estilos.json duplicado)
        self.assertFalse((ROOT / "recursos/catalogo_estilos/estilos.json").exists())
        with tempfile.TemporaryDirectory() as td:
            m = Path(td) / "mezcla.json"
            m.write_text(
                json.dumps(
                    {
                        "estilo": 1,
                        "duracion_contenido": 60,
                        "formato": "9:16",
                        "mezcla": [{"id": 1, "porcentaje": 100}],
                    }
                ),
                encoding="utf-8",
            )
            estudio.mezcla(m)


if __name__ == "__main__":
    unittest.main()
