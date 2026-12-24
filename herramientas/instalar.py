"""Instalador modular de Windows. No lee bancos de voz ni material de proyectos."""
from pathlib import Path
import sys,os,shutil,hashlib,subprocess,argparse,urllib.request,venv,json
ROOT=Path(__file__).resolve().parents[1]
R=Path(os.environ["LOCALAPPDATA"])/"FabricaVideo"/"runtime-v1"
H=ROOT/"herramientas"
FONTS={'Montserrat-Variable.ttf':('montserrat/Montserrat%5Bwght%5D.ttf','0f7b311b2f3279e4eef9b2f968bcdbab6e28f4daeb1f049f4f278a902bcd82f7'),
'Oswald-Variable.ttf':('oswald/Oswald%5Bwght%5D.ttf','5b38c246e255a12f5712d640d56bcced0472466fc68983d2d0410ec0457c2817'),
'Cinzel-Variable.ttf':('cinzel/Cinzel%5Bwght%5D.ttf','f4d83d34d1f6c741193e4acf4b3dff9531e5a67b6aa65228d00a7db72a4e0f34'),
'BebasNeue-Regular.ttf':('bebasneue/BebasNeue-Regular.ttf','08e4623805102d819f58601e46e345648846075e363b2ceb23313c2d1c83ec73')}
def run(*a,cwd=None):subprocess.run(list(map(str,a)),cwd=cwd,check=True)
def entorno(nombre,*req):
    dest=R/nombre
    py=dest/"Scripts/python.exe"
    if not py.exists():venv.create(dest,with_pip=True)
    run(py,"-m","pip","install","--disable-pip-version-check",*req)
    return py
def base():
    for tool,package in [('node','OpenJS.NodeJS.LTS'),('ffmpeg','Gyan.FFmpeg'),('ffprobe','Gyan.FFmpeg')]:
        if not shutil.which(tool):raise SystemExit(f"Falta {tool}. Ejecuta winget install -e --id {package} y abre otra consola.")
    npm=shutil.which("npm.cmd")
    if not npm:raise SystemExit("Falta npm.cmd")
    npmroot=R/"hyperframes"
    npmroot.mkdir(parents=True,exist_ok=True)
    for file in ("package.json","package-lock.json"):shutil.copy2(H/"hyperframes"/file,npmroot/file)
    run(npm,"ci","--no-audit","--no-fund",cwd=npmroot)
    run(npm,"install","--prefix",R/"three","three@0.187.0","--ignore-scripts","--no-audit","--no-fund")
    vendor=R/"vendor"
    vendor.mkdir(exist_ok=True)
    shutil.copy2(npmroot/"node_modules/gsap/dist/gsap.min.js",vendor)
    three=R/"three/node_modules/three"
    for name in ("three.module.js","three.core.js"):shutil.copy2(three/"build"/name,vendor)
    shutil.copytree(three/"examples/jsm",vendor/"addons",dirs_exist_ok=True)
    fonts=R/"fuentes"
    fonts.mkdir(exist_ok=True)
    for name,(path,sha) in FONTS.items():
        file=fonts/name
        if not file.exists() or hashlib.sha256(file.read_bytes()).hexdigest()!=sha:
            data=urllib.request.urlopen("https://raw.githubusercontent.com/google/fonts/main/ofl/"+path,timeout=45).read()
            if hashlib.sha256(data).hexdigest()!=sha:raise ValueError("Fuente no verificada: "+name)
            file.write_bytes(data)
        license=fonts/(name+".OFL.txt")
        if not license.exists():license.write_bytes(urllib.request.urlopen("https://raw.githubusercontent.com/google/fonts/main/ofl/"+path.split("/")[0]+"/OFL.txt",timeout=30).read())
    py=entorno("vision","-r",H/"vision_requirements.txt")
    run(py,"-c","import cv2,numpy,yaml;print('OpenCV',cv2.__version__)")
    run(npmroot/"node_modules/.bin/hyperframes.cmd","--version")
    for p in ("proyectos","recursos/voces_referencia"): (ROOT/p).mkdir(parents=True,exist_ok=True)
    run(sys.executable,"-B",H/"test_estudio.py")

def portables():
    print("Sin portables externos configurados en portables.json.")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("modulo",nargs="?",choices=["base","audio","voz","whisper","estado","portables"],default="base")
    opt=parser.parse_args().modulo
    print("Dependencias externas",R,flush=True)
    if opt=="base":base()
    if opt=="portables":portables()
    if opt=="audio":entorno("audio","pedalboard==0.9.26","numpy==2.5.5","scipy==1.18.1","pyloudnorm==0.2.0","soundfile==0.14.0")
    if opt=="voz":
        entorno("voz","torch==2.11.0","torchaudio==2.11.0","--index-url","https://download.pytorch.org/whl/cu128")
        entorno("voz","qwen-tts==0.1.1","transformers==4.57.3","soundfile==0.14.0")
    if opt=="whisper":
        if (R/"voz/Scripts/python.exe").exists():
            entorno("voz","--no-deps","faster-whisper==1.2.1","ctranslate2==4.9.2","av==19.0.2")
        else:
            entorno("whisper","faster-whisper==1.2.1","numpy==2.5.5")
    if opt=="estado":
        for f in ("hyperframes/node_modules/.bin/hyperframes.cmd","vendor/three.module.js","vendor/gsap.min.js","vision/Scripts/python.exe","voz/Scripts/python.exe","audio/Scripts/python.exe","whisper/Scripts/python.exe"):
            print(f,"OK" if (R/f).exists() else "sin instalar aquí")
if __name__=="__main__":main()
