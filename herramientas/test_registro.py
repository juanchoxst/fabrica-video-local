"""Pruebas aisladas, sin sintetizar voz ni renderizar."""

import json, os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import registro
from revision_plan import analizar
from visual_engine.editorial import panel, PALETAS


class Pruebas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.p = self.root / "proyectos" / "ejemplo"
        self.p.mkdir(parents=True)
        self.log = self.p / registro.NOMBRE

    def test_ruta(self):
        self.assertEqual(registro.proyecto(self.p / "hf_video", self.root), self.p)
        self.assertIsNone(registro.proyecto(self.p.parent / "../datos", self.root))

    def test_fallo_sin_mensaje(self):
        with patch.dict(os.environ, ESTUDIO_LOG="1"):
            with self.assertRaises(ValueError):
                with registro.etapa(self.p, "voz"):
                    raise ValueError("transcripción privada")
        raw = self.log.read_text(encoding="utf-8")
        self.assertNotIn("privada", raw)
        eventos = list(map(json.loads, raw.splitlines()))
        self.assertEqual(eventos[0]["id"], eventos[1]["id"])
        self.assertEqual(eventos[1]["estado"], "error")

    def test_silencio(self):
        with patch.dict(os.environ, ESTUDIO_LOG="0"):
            with registro.etapa(self.p, "montaje"):
                pass
        self.assertFalse(self.log.exists())

    def test_privacidad_y_avisos(self):
        escena = dict(
            componente="titulo",
            params={"titulo": "PRIVADO" * 15},
            start=1,
            duration=0.3,
        )
        info = analizar(dict(duracion_total=3, escenas=[escena]))
        self.assertNotIn("PRIVADO", json.dumps(info))
        self.assertGreaterEqual(len(info["avisos"]), 3)

    def test_paletas(self):
        for nombre in PALETAS:
            panel("titulo", dict(titulo="A", subtitulo="B", paleta=nombre), "x", 0, 3)
        with self.assertRaises(ValueError):
            panel(
                "titulo", dict(titulo="A", subtitulo="B", acento="#101010"), "x", 0, 3
            )

    def test_montaje_cli(self):
        import shutil, subprocess

        tools = self.root / "herramientas"
        tools.mkdir()
        for f in ("registro.py", "preparar_montaje.py", "marcas.py"):
            shutil.copyfile(Path(__file__).parent / f, tools / f)
        src_marcas = (
            Path(__file__).parent / "marcas.json"
            if (Path(__file__).parent / "marcas.json").is_file()
            else Path(__file__).parent / "marcas.ejemplo.json"
        )
        shutil.copyfile(src_marcas, tools / src_marcas.name)
        tomas = self.p / "tomas.json"
        tomas.write_text(
            json.dumps(
                {
                    "formato": "9:16",
                    "tomas": [
                        {
                            "componente": "titulo",
                            "duration": 3,
                            "params": {"titulo": "PRIVADO", "subtitulo": "X"},
                        }
                    ],
                }
            )
        )
        env = dict(os.environ, ESTUDIO_LOG="1")
        cmd = [
            sys.executable,
            "-B",
            str(tools / "preparar_montaje.py"),
            str(tomas),
            "--hf",
            str(self.p / "hf_video"),
            "--guardar",
            str(self.p / "plan.json"),
        ]
        subprocess.run(cmd, check=True, env=env)
        rows = self.log.read_text(encoding="utf-8")
        self.assertNotIn("PRIVADO", rows)
        self.assertEqual(json.loads(rows.splitlines()[-1])["tomas"], 1)
        self.assertEqual(
            subprocess.run(cmd, capture_output=True, env=env).returncode, 1
        )
        self.assertEqual(
            json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])["estado"],
            "error",
        )

    def test_qa_importado(self):
        import qa_local

        self.assertTrue(callable(qa_local.anotar))
        with patch.object(sys, "argv", ["qa_local", "--hf", str(self.p)]):
            with self.assertRaises(SystemExit) as salida:
                qa_local.main()
        self.assertEqual(salida.exception.code, 1)

    def test_formato_imagen(self):
        params = {"imagen": "foto.jpg", "credito": "Fuente"}
        for horizontal, inset, alto in [
            (True, "10% 8% 22% 8%", 56),
            (False, "12% 13% 35% 9%", 39),
        ]:
            html, _, _ = panel(
                "imagen", params, "imagen_1", 0, 3, horizontal=horizontal
            )
            self.assertIn("inset:" + inset, html)
            self.assertIn(f"height:{alto}cqh", html)

    def test_pasos_numericos(self):
        html, _, _ = panel(
            "secuencia", {"pasos": [2024, 2025, "<texto>"]}, "secuencia_1", 0, 3
        )
        self.assertIn("2024", html)
        self.assertIn("&lt;texto&gt;", html)

    def test_rutas_con_igual(self):
        ruta = str(self.p / "plan = prueba.json")
        for flag, etapa in [("--guardar", "montaje"), ("--plan", "composicion")]:
            original = ["cli", flag + "=" + ruta]
            with (
                patch.object(sys, "argv", original),
                patch.object(registro, "proyecto", return_value=self.p) as detectar,
                patch.dict(os.environ, ESTUDIO_LOG="1"),
            ):
                registro.ejecutar(etapa, lambda: self.assertEqual(sys.argv, original))
                detectar.assert_called_once_with(ruta)
        self.assertEqual(len(self.log.read_text(encoding="utf-8").splitlines()), 4)

    def test_cli_seco(self):
        with (
            patch.object(
                sys, "argv", ["ejemplo", "--dry-run", "--salida", str(self.p)]
            ),
            patch.object(registro, "proyecto", return_value=self.p),
        ):
            registro.ejecutar("montaje", lambda: None)
        self.assertFalse(self.log.exists())


if __name__ == "__main__":
    unittest.main()
