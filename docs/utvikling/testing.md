# Testing og pakking

## Tester

```
pip install -e ".[test]"
pytest
```

Testene av kartvinduet hoppes over uten QGIS. Med GDAL installert leser en av testene også resultatet med FYBA, Kartverkets eget SOSI-bibliotek. Testdataene er syntetiske.

Uten skjerm kjøres testene med `QT_QPA_PLATFORM=offscreen`. Visningen i 3D trenger OpenGL, og blir bare testet med en skjerm, for eksempel `xvfb-run`.

Noen tester krasjer ARDig med vilje, og det kan gi et varsel på maskinen. De hoppes over hvis du ikke kjører `pytest --krasj`. GitHub kjører dem alltid.

GitHub kjører testene for hver pull request, på Linux og Windows, med QGIS 3.44 og 4.4. På Linux kjøres de også med QGIS 3.34, som er den eldste versjonen ARDig støtter. På Windows mellomlagres QGIS, så det ikke installeres hver gang. Nye utgaver av pakkene hentes når tallet i `cache-environment-key` økes i [tester.yml](../../.github/workflows/tester.yml). GitHub sjekker også at [dokumentasjonen](dokumentasjon.md) følger med.

## Pakke til Windows

Pakken bruker QGIS som er installert på maskinen, og startes med `ardig.bat`:

```
git archive --format=zip --prefix=NAVN/ -o NAVN.zip origin/main ardig.bat README.md docs src examples
```

`NAVN` er `ardig-windows-DATO-COMMIT`.

## Testdata

Lisensbelagte geodata, som AR5, og utdrag og avledede data, skal aldri inn i repoet, pull requests eller testdata.
