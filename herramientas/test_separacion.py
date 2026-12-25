import tempfile, unittest, io
from pathlib import Path
from unittest.mock import patch
import administrar as a


class Separacion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        cambios = patch.multiple(a, ROOT=base / "code", OUT=base / "salidas")
        cambios.start()
        self.addCleanup(cambios.stop)
        self.proy = a.ROOT / "proyectos/prueba"
        self.ref = a.ROOT / a.BANK / "ejemplo.wav"
        self.bank = self.ref.with_name("banco_voces.json")
        self.cache = self.proy / "bloques_voz/cache_1234567890abcdef.wav"
        self.vid = self.proy / "final.mp4"
        self.model = a.ROOT / "herramientas/qwen-tts/modelos_hf/pesos.bin"
        self.snap = (
            self.proy
            / "hf_video/.hyperframes/artifacts/snapshots/12345678-1234-1234-1234-123456789abc/frame-00-at-1.0s.png"
        )
        for f in [self.bank, self.cache, self.ref, self.vid, self.model, self.snap]:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"prueba")
        self.bank.write_text('{"p":{"archivo":"ejemplo.wav"}}')
        self.legacy = self.ref.with_name("referencias_legacy.json")
        self.legacy.write_text("{}")

    def test_mapa(self):
        d = self.proy / "hf_video/assets/clips_3d"
        frames = d / "frames-ciudad"
        frames.mkdir(parents=True)
        f = frames / "f0001.png"
        f.touch()
        (frames / "original.png").touch()
        self.assertEqual(list(a.cache_mapa()), [])
        (d / "ciudad.mp4").write_bytes(b"test")
        (d / "ciudad-coords.json").touch()
        self.assertEqual(list(a.cache_mapa()), [f])
        self.assertNotIn(f, list(a.cache(True)))

    def test_vaciar(self):
        with patch("builtins.input", return_value="VACIAR"):
            salida = a.copiar(self.vid, "prueba")
            a.limpiar(False, True)
        self.assertTrue(
            all(f.exists() for f in (salida, self.vid, self.ref, self.bank, self.model))
        )
        self.assertFalse(self.cache.exists() or self.snap.exists())

    def test_olvidar(self):
        with patch("builtins.input", return_value="BORRAR BANCO"):
            a.limpiar(True, True)
        self.assertTrue(all(f.exists() for f in (self.vid, self.snap, self.model)))
        self.assertFalse(
            self.bank.exists()
            or self.legacy.exists()
            or self.ref.exists()
            or self.cache.exists()
        )

    def test_cancelar(self):
        with patch("builtins.input", return_value=""):
            a.limpiar(True, True)
        self.assertTrue(self.ref.exists() and self.cache.exists())

    def test_escape(self):
        with self.assertRaises(ValueError):
            a.carpeta("..")
        self.bank.write_text('{"p":{"archivo":"../otro.wav"}}')
        with self.assertRaises(ValueError):
            a.voces()

    def test_ultima_entrega(self):
        final = a.carpeta("prueba") / "prueba_short.mp4"
        final.write_bytes(b"anterior")

        def simular(cmd, check, **kwargs):
            if "--output" in cmd:
                Path(cmd[-1]).write_bytes(b"nueva")
            if "--mp4" in cmd and falla:
                raise RuntimeError("QA")

        with (
            patch("estilo.validar_exportacion", return_value={}),
            patch("subprocess.run", side_effect=simular),
        ):
            falla = True
            with self.assertRaises(RuntimeError):
                a.render("prueba", "hf_video", "short")
            self.assertEqual(final.read_bytes(), b"anterior")
            rescate = self.proy / "prueba_short_revision.mp4"
            self.assertTrue(rescate.is_file())
            self.assertEqual(rescate.read_bytes(), b"nueva")
            falla = False
            a.render("prueba", "hf_video", "short")
            self.assertEqual(final.read_bytes(), b"nueva")
            self.assertEqual(list(final.parent.iterdir()), [final])

    def test_no_sobrescribir(self):
        out = a.copiar(self.vid, "prueba")
        self.vid.write_bytes(b"otra version")
        with self.assertRaises(FileExistsError):
            a.copiar(self.vid, "prueba")
        self.assertEqual(out.read_bytes(), b"prueba")

    def test_limpiar_proyectos_conserva_exportaciones(self):
        out = a.copiar(self.vid, "prueba")
        otro = a.ROOT / "proyectos/otro_video/borrador.txt"
        otro.parent.mkdir(parents=True, exist_ok=True)
        otro.write_text("hola", encoding="utf-8")
        # Simulación no borra nada
        a.limpiar_proyectos(nombres=["prueba"], incluir_cache=False, aplicar=False)
        self.assertTrue(self.proy.exists() and otro.exists() and out.exists())
        # Confirmación incorrecta cancela
        with patch("builtins.input", return_value="no"):
            res = a.limpiar_proyectos(nombres=["prueba"], incluir_cache=False, aplicar=True)
        self.assertTrue(res.get("cancelado"))
        self.assertTrue(self.proy.exists())
        # Borrar solo 'prueba' conserva 'otro_video', exportaciones externas, voces y modelos
        res = a.limpiar_proyectos(
            nombres=["prueba"],
            incluir_cache=False,
            aplicar=True,
            confirmar="BORRAR PROYECTOS",
        )
        self.assertEqual(res["eliminados_proyectos"], 1)
        self.assertFalse(self.proy.exists())
        self.assertTrue(otro.exists() and out.exists() and self.ref.exists() and self.model.exists())
        # Escape bloqueado
        with self.assertRaises(ValueError):
            a.limpiar_proyectos(nombres=["../salidas"], aplicar=True, confirmar="BORRAR PROYECTOS")

    def test_limpiar_todo_conserva_exportaciones_voces_y_modelos(self):
        out = a.copiar(self.vid, "prueba")
        pyc = a.ROOT / "herramientas/__pycache__/modulo.cpython-312.pyc"
        pyc.parent.mkdir(parents=True, exist_ok=True)
        pyc.write_bytes(b"bytecode")
        res = a.limpiar_proyectos(
            nombres=None,
            incluir_cache=True,
            aplicar=True,
            confirmar="LIMPIAR TODO",
        )
        self.assertEqual(res["eliminados_proyectos"], 1)
        self.assertGreaterEqual(res["eliminados_cache"], 1)
        self.assertFalse(self.proy.exists())
        self.assertFalse(pyc.exists())
        self.assertTrue(all(f.exists() for f in (out, self.ref, self.bank, self.model)))

    def test_menu_estudio_ayuda(self):
        import menu_estudio

        buf = io.StringIO()
        with patch("sys.stdout", buf):
            code = menu_estudio.main(["ayuda"])
        self.assertEqual(code, 0)
        self.assertIn("Estudio.cmd", buf.getvalue())


if __name__ == "__main__":
    unittest.main(buffer=True)
