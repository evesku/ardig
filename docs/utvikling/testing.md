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

## Måle forslagene

Når det er tegnet med «Foreslå videre», kan forslagene spilles av på nytt med andre verdier fra [edges.py](../../src/ardig/edges.py). Kjør det på maskinen loggen ligger på, med Python fra QGIS og fra mappen til ARDig:

```
PYTHONPATH=src python3 -m ardig.gui.replay
PYTHONPATH=src python3 -m ardig.gui.replay --sett DOUBTFUL=0.75 --sett BAND=2.0
```

Først kommer en tabell over hver farge (gul, blå og rosa): hvor mange forslag som er laget, hvor mange du valgte, og hvor mange som traff linjen slik den ble. Et godtatt forslag ligger på linjen av seg selv, så sammenlign fargene med kolonnen der du klikket selv.

Flybildene hentes på nytt, og for Norge i bilder brukes den lagrede innloggingen. Tabellene viser hvor mange meter av forslagene som traff linjen slik den ble, og hvor mange som bommet. Den første gjelder stedene der du klikket selv, og er den det skal læres av. Den andre gjelder forslagene du godtok, og viser om en ny verdi gjør det som virker, dårligere. Logger fra flere maskiner kan oppgis etter hverandre.

Øverst står hvor mange veiskiller med to forslag som er målt, hvor ofte det blå ble valgt, og hvor ofte linjen gikk en annen vei enn begge. Et sted med to forslag teller i tabellene med det beste av dem.

Tallene må leses med to forbehold. Et godtatt forslag er en del av linjen, så verdiene som gjelder nå, får en fordel i den andre tabellen. Forslagene kuttes heller ikke ved grenser her, og forslagene fra en nabogrense måles ikke.

## Pakke til Windows

Pakken bruker QGIS som er installert på maskinen, og startes med `ardig.bat`:

```
git archive --format=zip --prefix=NAVN/ -o NAVN.zip origin/main ardig.bat README.md docs src examples
```

`NAVN` er `ardig-windows-DATO-COMMIT`.

## Testdata

Lisensbelagte geodata, som AR5, og utdrag og avledede data, skal aldri inn i repoet, pull requests eller testdata.
