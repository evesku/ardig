"""Gjør QGIS fra conda-forge tilgjengelig for Python i samme miljø. Brukes bare av testene på GitHub."""

import os
import sys
import sysconfig
from pathlib import Path

settings = {}
if os.name == "nt":
    prefix = Path(sys.prefix, "Library")
    modules = prefix / "python"
    # Uten skjerm leter ikke Qt etter skriftene i Windows, og da blir all tekst til brede firkanter.
    settings["QT_QPA_FONTDIR"] = Path(os.environ["SYSTEMROOT"], "Fonts")
else:
    prefix = Path(sys.prefix)
    modules = prefix / "share/qgis/python"
settings["QGIS_PREFIX_PATH"] = prefix
if not (modules / "qgis").is_dir():
    raise SystemExit(f"Fant ikke QGIS i {modules}")
Path(sysconfig.get_path("purelib"), "qgis.pth").write_text(str(modules), encoding="utf-8")
with open(os.environ["GITHUB_ENV"], "a", encoding="utf-8") as file:
    file.writelines(f"{name}={value}\n" for name, value in settings.items())
