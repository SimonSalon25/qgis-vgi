"""Build the plugin ZIP for plugins.qgis.org.

    python tools/build.py dist

The ZIP contains only the plugin folder vgi_qgis/ (no tests, no caches, no binaries) and prints its SHA-256.
"""
import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "vgi_qgis"
out = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
out.mkdir(parents=True, exist_ok=True)
version = next(line.split("=", 1)[1].strip() for line in (ROOT / PLUGIN / "metadata.txt").read_text(
    encoding="utf-8").splitlines() if line.startswith("version="))
target = out / f"{PLUGIN}-{version}.zip"
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
    for f in sorted((ROOT / PLUGIN).rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc":
            z.write(f, f.relative_to(ROOT).as_posix())
size = target.stat().st_size
assert size < 25e6, f"{target.name} is {size / 1e6:.1f} MB - the QGIS repository allows 25 MB"
print(f"{target.name}: {size / 1e3:.0f} kB, sha256 {hashlib.sha256(target.read_bytes()).hexdigest()}")
