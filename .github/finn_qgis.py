"""Gjør QGIS fra conda-forge tilgjengelig for Python i samme miljø. Brukes bare av testene på GitHub."""

import os
import sys
import sysconfig
from pathlib import Path

if os.name == "nt":
    prefix = Path(sys.prefix, "Library")
    modules = prefix / "python"
else:
    prefix = Path(sys.prefix)
    modules = prefix / "share/qgis/python"
if not (modules / "qgis").is_dir():
    raise SystemExit(f"Fant ikke QGIS i {modules}")
Path(sysconfig.get_path("purelib"), "qgis.pth").write_text(str(modules), encoding="utf-8")
with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as file:
    file.write(f"QGIS_PREFIX_PATH={prefix}\n")
