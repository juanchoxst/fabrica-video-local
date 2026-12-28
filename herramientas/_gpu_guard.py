"""Guardia térmica GPU, cola de exclusión mutua y liberación de VRAM para todo el estudio.

Diseñado especialmente para portátiles NVIDIA (ej. RTX 5070 Laptop 8 GB VRAM):
  - `TurnoGPU`: garantiza que solo corre 1 proceso GPU intensivo a la vez en toda la máquina.
  - `GuardiaTermica`: consulta `nvidia-smi` periódicamente; si llega a `temp_parar` (74 °C),
    pausa hasta enfriar a `temp_seguir` (69 °C) para evitar throttling o desgaste térmico.
  - `liberar_vram()`: vacía caché CUDA y ejecuta GC tras terminar modelos pesados.
"""

from __future__ import annotations

import gc
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any


def leer_temp_gpu() -> int | None:
    """Lee la temperatura actual de la GPU NVIDIA en °C (o None si no aplica)."""
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        if proc.returncode != 0:
            return None
        linea = (proc.stdout or "").strip().splitlines()[0].strip()
        return int(float(linea))
    except Exception:
        return None


def liberar_vram() -> None:
    """Libera memoria de Python y caché de PyTorch CUDA si está cargado."""
    gc.collect()
    torch_mod = sys.modules.get("torch")
    if torch_mod is not None:
        try:
            if torch_mod.cuda.is_available():
                torch_mod.cuda.empty_cache()
                torch_mod.cuda.ipc_collect()
        except Exception:
            pass


class TurnoGPU:
    """Cerrojo de cola entre procesos: garantiza 1 trabajo GPU activo a la vez."""

    def __init__(self, etiqueta: str = "gpu", desactivado: bool = False) -> None:
        self.etiqueta = etiqueta
        self.desactivado = desactivado or os.environ.get("ESTUDIO_SIN_COLA_GPU") == "1"
        self.cola = Path(tempfile.gettempdir()) / "estudio-gpu-cola"
        self.mio: Path | None = None
        self._fh: Any = None
        self.espera_s: float = 0.0

    @staticmethod
    def _bloquear(fh: Any) -> None:
        if os.name == "nt":
            import msvcrt

            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _soltar(fh: Any) -> None:
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except Exception:
            pass

    def _vivo(self, ruta: Path) -> bool:
        try:
            fh = ruta.open("a+")
        except OSError:
            return True
        try:
            self._bloquear(fh)
        except OSError:
            fh.close()
            return True
        self._soltar(fh)
        fh.close()
        try:
            ruta.unlink(missing_ok=True)
        except OSError:
            pass
        return False

    def __enter__(self) -> "TurnoGPU":
        if self.desactivado:
            return self
        t0 = time.monotonic()
        self.cola.mkdir(parents=True, exist_ok=True)
        self.mio = self.cola / f"{time.time_ns():020d}-{os.getpid()}.turno"
        self._fh = self.mio.open("a+")
        self._bloquear(self._fh)
        avisado = False
        while True:
            delante = [r for r in sorted(self.cola.glob("*.turno")) if r.name < self.mio.name]
            vivos = [r for r in delante if self._vivo(r)]
            if not vivos:
                break
            if not avisado:
                print(
                    f"[Turno GPU · {self.etiqueta}] Hay {len(vivos)} proceso(s) GPU activo(s); esperando turno...",
                    flush=True,
                )
                avisado = True
            time.sleep(1.2)
        self.espera_s = round(time.monotonic() - t0, 2)
        return self

    def __exit__(self, *args: Any) -> None:
        if self.desactivado:
            return
        try:
            if self._fh is not None:
                self._soltar(self._fh)
                self._fh.close()
            if self.mio is not None:
                self.mio.unlink(missing_ok=True)
        except Exception:
            pass


class GuardiaTermica:
    """Supervisa temperatura NVIDIA periódicamente y pausa si supera `temp_parar`."""

    def __init__(
        self,
        *,
        temp_parar: int = 74,
        temp_seguir: int = 69,
        cada_s: float = 1.5,
        etiqueta: str = "GPU",
        desactivada: bool = False,
        lector_temp: Any = None,
        max_espera_s: float = 180.0,
    ) -> None:
        self.temp_parar = int(temp_parar)
        self.temp_seguir = min(int(temp_seguir), self.temp_parar - 1)
        self.cada_s = max(0.25, float(cada_s))
        self.etiqueta = etiqueta
        self.desactivada = desactivada or os.environ.get("ESTUDIO_SIN_GUARDIA_TERMICA") == "1"
        self._lector = lector_temp or leer_temp_gpu
        self.max_espera_s = max(5.0, float(max_espera_s))
        self._ultimo_check = 0.0
        self.temp_max: int | None = None
        self.pausas: int = 0
        self.segundos_pausa: float = 0.0

    def revisar(self, forzar: bool = False) -> bool:
        """Comprueba temperatura y pausa si excede límite. Devuelve True si pausó."""
        if self.desactivada:
            return False
        ahora = time.monotonic()
        if not forzar and (ahora - self._ultimo_check) < self.cada_s:
            return False
        self._ultimo_check = ahora

        temp = self._lector()
        if temp is None:
            return False
        if self.temp_max is None or temp > self.temp_max:
            self.temp_max = temp
        if temp < self.temp_parar:
            return False

        self.pausas += 1
        t_ini = time.monotonic()
        print(
            f"[Guardia Térmica · {self.etiqueta}] GPU a {temp} °C (>= {self.temp_parar} °C). "
            f"Pausando hasta enfriar a <= {self.temp_seguir} °C...",
            flush=True,
        )
        while True:
            time.sleep(0.8)
            t_cur = self._lector()
            if t_cur is not None and (self.temp_max is None or t_cur > self.temp_max):
                self.temp_max = t_cur
            if t_cur is None or t_cur <= self.temp_seguir:
                dur = time.monotonic() - t_ini
                self.segundos_pausa += dur
                self._ultimo_check = time.monotonic()
                print(
                    f"[Guardia Térmica · {self.etiqueta}] GPU enfriada a {t_cur} °C ({dur:.1f} s). Reanudando.",
                    flush=True,
                )
                return True
            if (time.monotonic() - t_ini) >= self.max_espera_s:
                dur = time.monotonic() - t_ini
                self.segundos_pausa += dur
                self._ultimo_check = time.monotonic()
                print(
                    f"[Guardia Térmica · {self.etiqueta}] Tiempo máximo de espera alcanzado ({t_cur} °C). Continuando.",
                    flush=True,
                )
                return True

    def resumen(self) -> dict[str, Any]:
        return {
            "temp_max_c": self.temp_max,
            "pausas": self.pausas,
            "segundos_pausa": round(self.segundos_pausa, 2),
        }
