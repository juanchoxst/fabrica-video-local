import tempfile, unittest, json, copy, sys
from pathlib import Path
from pipeline_incremental import (
    calcular_estado_actual as estado,
    comparar_estados as diff,
)
from marcas import capas, obtener, MARCAS

sys.path.insert(0, str(Path(__file__).parent / "visual_engine"))
from compilar import compilar_plan, cargar_catalogo, render_overlay_item


class Estudio(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name)
        for v in [2, 3, 10]:
            (self.p / f"plan_escenas_v{v}.json").write_text(
                json.dumps(
                    {
                        "duracion_total": 6,
                        "escenas": [
                            {
                                "id": "S1",
                                "start": 0,
                                "duration": 2,
                                "componente": "nota_manuscrita",
                                "params": {"texto": "A", "subtexto": "B"},
                            }
                        ],
                    }
                )
            )
        (self.p / "guion.json").write_text('[{"texto":"Hola"}]')
        self.a = estado(self.p)

    def test_parametros_revisados(self):
        from revision_plan import analizar, cargar_plan
        from unittest.mock import patch

        ruta = self.p / "plan_escenas_v10.json"
        plan = json.loads(ruta.read_text())
        plan["escenas"][0]["params"] = {"texto": "local"}
        ruta.write_text(json.dumps(plan))
        lateral = ruta.with_suffix(".parametros.json")
        lateral.write_text(
            json.dumps(
                {
                    "S1": {
                        "texto": "externo",
                        "subtitulo": "x" * 100,
                        "imagen": "foto.png",
                    }
                }
            )
        )
        datos = cargar_plan(ruta)
        self.assertEqual(datos["escenas"][0]["params"]["texto"], "local")
        avisos = [a["aviso"] for a in analizar(datos)["avisos"]]
        self.assertIn("texto denso para la duración", avisos)
        self.assertIn("imagen sin crédito", avisos)
        # Añade crédito para comprobar que el compilador dry-run también pasa por analizar()
        lateral.write_text(json.dumps({"S1": {"texto": "externo", "subtitulo": "x" * 100, "imagen": "foto.png", "credito": "Archivo"}}))
        datos_ok = cargar_plan(ruta)
        with patch("revision_plan.analizar", wraps=analizar) as revisar:
            compilar_plan(ruta, self.p / "hf", True)
            revisar.assert_called_once_with(datos_ok)

    def test_cache_efectiva(self):
        ruta = self.p / "plan_escenas_v10.parametros.json"
        ruta.write_text(json.dumps({"S1": {"texto": "oculto"}}))
        self.assertEqual(self.a["escenas"], estado(self.p)["escenas"])
        ruta.write_text(json.dumps({"S1": {"acento": "#FFDD44"}}))
        self.assertNotEqual(self.a["escenas"], estado(self.p)["escenas"])

    def test_estilo(self):
        from estilo import comprobar

        plan = {
            "estilo": 2,
            "duracion_total": 10,
            "escenas": [
                {"motor": "gsap", "componente": "nota_manuscrita", "start": 0, "duration": 10}
            ],
        }
        with self.assertRaises(ValueError):
            comprobar(plan)
        self.assertEqual(comprobar(dict(plan, estilo="texto_2d"))["estilo"], "texto_2d")
        sc = dict(
            motor="blender",
            visual="capas",
            capas=["suelo", "figura", "fondo"],
            paralaje="avance",
            render="eevee",
            src="escena.mp4",
            start=0,
            duration=6,
        )
        plan["escenas"] = [sc, sc]
        self.assertEqual(comprobar(plan)["cobertura_pct"], 60)
        (self.p / "escena.mp4").write_bytes(b"test")
        index = self.p / "index.html"
        index.write_text('<video src="escena.mp4" data-start="0" data-duration="2">')
        with self.assertRaises(ValueError):
            comprobar(plan, self.p)
        index.write_text('<video src="escena.mp4" data-start="0" data-duration="6">')
        self.assertEqual(comprobar(plan, self.p)["cobertura_pct"], 60)
        sc["capas"] = ["fondo"] * 3
        with self.assertRaises(ValueError):
            comprobar(plan)

    def test_montaje(self):
        from preparar_montaje import preparar

        (self.p / "foto.png").touch()
        d = dict(
            formato="16:9",
            tomas=[
                dict(src="foto.png", credito="Propia", duration=2),
                dict(
                    componente="nota_manuscrita",
                    params={"texto": "A", "subtexto": "B"},
                    duration=3,
                ),
            ],
        )
        plan = preparar(d, self.p)
        self.assertEqual(
            (plan["width"], plan["duracion_total"], plan["escenas"][1]["start"]),
            (3840, 5, 2),
        )
        d["tomas"][0].pop("credito")
        with self.assertRaises(ValueError):
            preparar(d, self.p)

    def test_version(self):
        self.assertEqual(self.a["archivos"]["plan_escenas"], "plan_escenas_v10.json")
        self.assertEqual(diff(self.a, estado(self.p))["montaje_final"], "REUTILIZADO")

    def test_fijar_version(self):
        (self.p / "produccion.json").write_text(
            '{"archivos":{"plan_escenas":"plan_escenas_v2.json"}}'
        )
        self.assertEqual(
            estado(self.p)["archivos"]["plan_escenas"], "plan_escenas_v2.json"
        )

    def test_eliminaciones(self):
        for k in ("escenas", "bloques_voz", "clips_existentes"):
            b = copy.deepcopy(self.a)
            b[k]["adicional"] = {}
            self.assertEqual(diff(b, self.a)["montaje_final"], "ACTUALIZAR")

    def test_marca(self):
        for perfil in MARCAS.values():
            if perfil:
                html = capas(perfil, 1080, 1920, 10)
                for key in ("capa", "outro"):
                    self.assertIn(perfil[key], html)
        for m, c in [({"nombre": "Otra", "logo": "assets/logo.png"}, "logo_cliente")]:
            self.assertIn(c, capas(obtener(m), 1080, 1920, 10))
        self.assertEqual(capas(obtener("ninguna"), 1080, 1920, 10), "")
        with self.assertRaises(ValueError):
            obtener("no_registrada")

    def test_perfiles_instalables(self):
        import importlib.util

        script = Path(__file__).parent / "hyperframes/kit_estudio/nuevo_proyecto_hf.py"
        spec = importlib.util.spec_from_file_location("kit_local", script)
        kit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kit)
        for nombre, perfil in MARCAS.items():
            dest = self.p / nombre
            kit.instalar_marca(perfil, dest)
            if perfil:
                for key, archivo in (
                    ("outro", "outro_marca"),
                    ("capa", perfil["archivo"]),
                ):
                    plantilla = (dest / "compositions" / (archivo + ".html")).read_text(
                        encoding="utf-8"
                    )
                    self.assertIn(
                        'data-composition-id="' + perfil[key] + '"', plantilla
                    )
            else:
                self.assertFalse(dest.exists())

    def test_datos(self):
        with self.assertRaises(ValueError):
            render_overlay_item(
                1, {"start": 0, "componente": "documento_resaltado"}, cargar_catalogo()
            )
        with self.assertRaises(ValueError):
            render_overlay_item(
                1, {"start": 0, "componente": "historical_date"}, cargar_catalogo()
            )

    def test_plan(self):
        for w, h in [(1080, 1920), (3840, 2160)]:
            plan = self.p / "plan_escenas_v10.json"
            d = json.loads(plan.read_text())
            d.update(width=w, height=h)
            plan.write_text(json.dumps(d))
            compilar_plan(plan, self.p / "hf", True)
            self.assertFalse((self.p / "hf").exists())

    def test_malformado(self):
        (self.p / "guion.json").write_text("{")
        with self.assertRaises(ValueError):
            estado(self.p)

    def test_componentes_activos_sin_legados(self):
        cat = cargar_catalogo()
        for retirado in ("titulo", "cita", "historical_date", "route_overlay", "dramatic_counter"):
            self.assertNotIn(retirado, cat)
        for activo in ("documento_resaltado", "foto_25d", "contador_pro", "aroll_checklist", "narrativa_ticket"):
            self.assertIn(activo, cat)

    def test_documental_pro_y_threejs(self):
        catalogo = cargar_catalogo()
        escenas_pro = [
            dict(
                id="P1",
                componente="foto_25d",
                start=0,
                duration=4,
                params=dict(
                    fondo="assets/fotos/a.jpg",
                    sujeto="assets/fotos/a_fg.png",
                    credito="Archivo",
                    etiqueta="LUGAR REAL",
                    titular="Paralaje real",
                ),
            ),
            dict(
                id="P2",
                componente="documento_resaltado",
                start=4,
                duration=4,
                params=dict(
                    fuente="Informe oficial",
                    frase_clave="dato verificado",
                    extracto_antes="Según el expediente",
                ),
            ),
            dict(
                id="P3",
                componente="evidencia_split",
                start=8,
                duration=4,
                params=dict(
                    imagen_a="assets/fotos/a.jpg",
                    etiqueta_a="Antes",
                    credito_a="Fuente A",
                    imagen_b="assets/fotos/b.jpg",
                    etiqueta_b="Después",
                    credito_b="Fuente B",
                ),
            ),
            dict(
                id="P4",
                componente="dato_sobre_evidencia",
                start=12,
                duration=4,
                params=dict(
                    imagen="assets/fotos/a.jpg",
                    credito="Archivo",
                    valor="2.300 m",
                    contexto="Distancia oficial verificada",
                ),
            ),
            dict(
                id="P5",
                componente="cronologia_visual",
                start=16,
                duration=4,
                params=dict(
                    hitos=[
                        {"fecha": "1930", "texto": "Inicio"},
                        {"fecha": "2026", "texto": "Actualidad"},
                    ],
                    titulo="Cronología",
                ),
            ),
            dict(
                id="P6",
                motor="threejs",
                src="compositions/escena_25d_threejs.html",
                start=20,
                duration=4,
            ),
        ]
        for w, h in [(1080, 1920), (3840, 2160)]:
            plan_p = self.p / f"plan_pro_{w}.json"
            hf_dir = self.p / f"hf_pro_{w}"
            plan_p.write_text(
                json.dumps(
                    dict(
                        estilo=1,
                        duracion_total=24,
                        width=w,
                        height=h,
                        subtitulos=False,
                        audio=None,
                        escenas=escenas_pro,
                    )
                ),
                encoding="utf-8",
            )
            compilar_plan(plan_p, hf_dir, dry_run=False)
            idx_txt = (hf_dir / "index.html").read_text(encoding="utf-8")
            ed_txt = (hf_dir / "compositions" / "editorial.html").read_text(encoding="utf-8")
            self.assertIn("importmap", idx_txt)
            self.assertIn('data-composition-src="compositions/escena_25d_threejs.html"', idx_txt)
            self.assertNotIn("drop-shadow(", ed_txt)
            self.assertNotIn("dp-grain", ed_txt)
            self.assertIn("dp-hl-inline", ed_txt)
            self.assertIn("dp-25d-fg", ed_txt)

    def test_factcheck_visual_y_faltantes(self):
        from verificar_recursos import verificar_proyecto

        hechos = {
            "realidad_visual": [
                {
                    "lugar": "Selva baja amazónica",
                    "que_hay": ["selva densa", "río barroso"],
                    "que_no_hay": ["rocas costeras", "acantilados", "pinos"],
                }
            ]
        }
        plan_malo = {
            "estilo": 2,
            "duracion_total": 10,
            "escenas": [
                {
                    "id": "S01",
                    "motor": "blender",
                    "src": "assets/clips_3d/escena.mp4",
                    "assets_3d": ["coastal_cliff_01", "pine_tree_01"],
                    "start": 0,
                    "duration": 5,
                },
                {
                    "id": "S02",
                    "componente": "foto_25d",
                    "params": {"fondo": "assets/fotos/no_existe.jpg", "credito": ""},
                    "start": 5,
                    "duration": 5,
                },
            ],
        }
        res = verificar_proyecto(plan_malo, hf_dir=self.p, hechos=hechos, root=self.p)
        self.assertFalse(res["ok"])
        self.assertGreaterEqual(len(res["contradicciones_visuales"]), 2)
        self.assertGreaterEqual(len(res["faltantes"]), 2)
        self.assertEqual(len(res["sin_credito"]), 1)

    def test_estilo_4_maestros_y_null(self):
        from estilo import comprobar, validar_exportacion

        hf = self.p / "hf_25d"
        (hf / "assets/fotos").mkdir(parents=True)
        (hf / "assets/fotos/f.jpg").write_bytes(b"img")
        (hf / "assets/fotos/s.png").write_bytes(b"png")
        (hf / "index.html").write_text("<html></html>", encoding="utf-8")
        plan_25d = {
            "estilo": 1,
            "duracion_total": 10,
            "escenas": [
                {
                    "id": "S1",
                    "componente": "foto_25d",
                    "params": {
                        "fondo": "assets/fotos/f.jpg",
                        "sujeto": "assets/fotos/s.png",
                        "credito": "Archivo",
                    },
                    "start": 0,
                    "duration": 6,
                }
            ],
        }
        self.assertEqual(comprobar(plan_25d, hf)["cobertura_pct"], 60.0)
        # produccion.json con plan_escenas: null no debe lanzar TypeError
        (self.p / "produccion.json").write_text('{"archivos":{"plan_escenas":null}}')
        with self.assertRaises(ValueError):
            validar_exportacion(self.p, hf)


if __name__ == "__main__":
    unittest.main()
