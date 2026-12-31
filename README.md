# ARDig

ARDig skal bli et selvstendig, modulært digitaliseringsprogram basert på QGIS, med SOSI som primært dataformat. I dag kan det lese en SOSI-fil, redigere grenser, flater, punkter og egenskaper, finne og rette feil, og skrive filen tilbake uten å røre det du ikke har endret.

## Start

Kartvinduet krever QGIS 3.34 eller nyere, og bruker Python som følger med QGIS.

- **Windows:** Last ned repoet og dobbeltklikk på `ardig.bat`. Du kan også dra en SOSI-fil og slippe den på `ardig.bat`.
- **Linux:** Installer QGIS med Python-støtte, og kjør `python3 src/start_ardig.py dinfil.sos`.

## Dokumentasjon

- **[Brukerveiledningen](docs/README.md#brukerveiledning):** slik bruker du ARDig.
- **[Referansen](docs/README.md#referanse):** kommandolinjen, kontrollreglene og pluginer.
- **[Utvikling](docs/README.md#utvikling):** oppbygningen, testene og beslutningene.
- **[Endringsloggen](docs/endringslogg.md):** hva som er nytt.

Lisensbelagte geodata, som AR5, skal ikke legges i dette repoet.
