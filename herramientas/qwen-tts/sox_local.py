"""Selecciona SoX antes de importar Qwen. Solo modifica el entorno del proceso."""
import os
import shutil
import subprocess
from pathlib import Path

def configurar():
    carpeta=Path(__file__).resolve().parents[1]/"sox"
    opciones=sorted(carpeta.glob("sox-*/sox.exe"),reverse=True)
    opciones.append(carpeta/"sox.exe")
    if shutil.which("sox.exe"):
        opciones.append(Path(shutil.which("sox.exe")))
    for exe in opciones:
        if not exe.is_file():
            continue
        try:
            prueba=subprocess.run([str(exe),"--version"],capture_output=True,timeout=5)
        except (OSError,subprocess.TimeoutExpired):
            continue
        if prueba.returncode==0 and b"SoX" in prueba.stdout+prueba.stderr:
            rutas=os.environ.get("PATH","").split(os.pathsep)
            os.environ["PATH"]=os.pathsep.join([str(exe.parent)]+[r for r in rutas if os.path.normcase(r)!=os.path.normcase(str(exe.parent))])
            return exe
    raise RuntimeError("No se pudo ejecutar SoX. Instala sox.exe con sus DLL en herramientas/sox/sox-14.4.2 o agrega su carpeta al PATH.")

if __name__=="__main__":
    print(configurar().parent)
