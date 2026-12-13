"""Tek dosyalık kurulumu üretir: python kurulum/derle.py

Uygulamayı ve onu çalıştıran Python'un gerekli parçalarını "FM Kariyer Kur.exe" içine koyar;
kullanıcının ayrıca bir şey indirmesi gerekmez.
"""

import argparse
import os
from pathlib import Path
import platform
import py_compile
import subprocess
import sys
import tempfile
import zipfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--layout", type=Path, help="MSIX için yükleyicisiz uygulama dosyalarını boş bir klasöre çıkar.")
args = parser.parse_args()
if args.layout is not None:
    args.layout = args.layout.resolve()
    if args.layout.exists() and (not args.layout.is_dir() or any(args.layout.iterdir())):
        parser.error("--layout boş veya henüz mevcut olmayan bir klasör olmalı.")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
HOME = Path(sys.base_prefix)
VERSION = f"python{sys.version_info.major}{sys.version_info.minor}"
if args.layout is not None:
    if sys.platform != "win32" or sys.version_info[:2] != (3, 14) or sys.maxsize <= 2**32 or platform.machine().upper() != "AMD64":
        parser.error("MSIX için Windows x64 üzerinde 64 bit Python 3.14 gerekli.")
    try:
        import _tkinter
        from compression import zstd
    except ImportError as error:
        parser.error(f"Python kurulumu Tcl/Tk ve Zstandard bileşenlerini içermeli: {error}")

WINDOW_FILES = ("FM Kariyer.exe", "Microsoft.Web.WebView2.Core.dll", "Microsoft.Web.WebView2.WinForms.dll", "WebView2Loader.dll")
# Uygulamanın kullanmadığı büyük parçalar.
SKIP_LIB = {"site-packages", "test", "idlelib", "ensurepip", "turtledemo", "venv", "pydoc_data", "lib2to3", "__pycache__"}
SKIP_DLL = {"_ssl.pyd", "_hashlib.pyd", "_sqlite3.pyd", "libcrypto-3.dll", "libssl-3.dll", "sqlite3.dll", "python.cat"}

subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "pencere/derle.ps1")], check=True)


def build(target, *extra):
    compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([str(compiler), "/nologo", "/target:winexe", "/platform:x64", "/optimize+", "/codepage:65001", f"/out:{target}",
                    f"/win32icon:{ROOT / 'assets/fm-kariyer.ico'}", f"/win32manifest:{ROOT / 'pencere/uygulama.manifest'}",
                    "/r:System.IO.Compression.dll", "/r:System.IO.Compression.FileSystem.dll", "/r:Microsoft.CSharp.dll",
                    "/r:System.Core.dll", "/r:System.Windows.Forms.dll", *extra, str(HERE / "Kur.cs")], check=True)


with tempfile.TemporaryDirectory() as temp:
    library = Path(temp) / "lib.zip"
    with zipfile.ZipFile(library, "w", zipfile.ZIP_STORED) as out:
        for source in (HOME / "Lib").rglob("*.py"):
            name = source.relative_to(HOME / "Lib")
            if not SKIP_LIB & set(name.parts):
                compiled = py_compile.compile(str(source), cfile=str(Path(temp) / "module.pyc"), dfile=str(name), doraise=True)
                out.write(compiled, name.with_suffix(".pyc"))

    remover = Path(temp) / "Kaldir.exe"
    if args.layout is None:
        build(remover)

    package = Path(temp) / "paket.zip"
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        if args.layout is None:
            out.write(remover, "Kaldir.exe")
        out.write(library, f"python/{VERSION}.zip")
        # Bu dosya, bilgisayarda başka bir Python varsa ona karışılmasını önler.
        out.writestr(f"python/{VERSION}._pth", f"{VERSION}.zip\n.\n")
        for name in ("pythonw.exe", "python3.dll", f"{VERSION}.dll", "vcruntime140.dll", "vcruntime140_1.dll", "LICENSE.txt"):
            out.write(HOME / name, f"python/{name}")
        for file in (HOME / "DLLs").iterdir():
            if file.name not in SKIP_DLL:
                out.write(file, f"python/{file.name}")
        # Bazı Python 3.14 dağıtımları Tcl/Tk betiklerini ayrı bir klasörde tutar.
        for file in (HOME / "tcl").rglob("*"):
            if file.is_file():
                out.write(file, Path("python") / file.relative_to(HOME))
        for name in ("app.py", "index.html"):
            out.write(ROOT / name, name)
        for folder in ("assets", "arayuz", "core", "veri", "vendor"):
            for file in (ROOT / folder).rglob("*"):
                if file.is_file() and "__pycache__" not in file.parts:
                    out.write(file, file.relative_to(ROOT))
        window = ROOT / "pencere"
        files = ((window / name for name in WINDOW_FILES) if args.layout is not None
                 else (file for file in window.iterdir() if file.suffix in (".exe", ".dll")))
        for file in files:
            out.write(file, file.relative_to(ROOT))

    if args.layout is not None:
        args.layout.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(package) as archive:
            archive.extractall(args.layout)
        print(f"MSIX layout: {args.layout}")
    else:
        target = HERE / "FM Kariyer Kur.exe"
        build(target, f"/resource:{package},paket.zip")
        print(f"{target} ({target.stat().st_size / 1e6:.0f} MB)")
