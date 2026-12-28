# ARDig

ARDig skal bli et selvstendig, modulært digitaliseringsprogram basert på QGIS, med SOSI som primært dataformat.

Foreløpig finnes bare SOSI-kjernen. Den leser en SOSI-fil, flytter et punkt på en grense og skriver filen tilbake. Brukergrensesnitt og YAML-spesifikasjoner er ikke laget ennå.

## Prøv den

Krever Python 3.10 eller nyere og ingen andre pakker.

```
pip install -e .
ardig-sosi kontroll tests/data/to_flater.sos
ardig-sosi flytt tests/data/to_flater.sos ny.sos --kurve 1 --punkt 3 --til 6600060 100090
```

`flytt` skriver alltid en ny fil og overskriver aldri en som finnes.

## Slik virker den

- **Teksten er fasiten.** En endring bytter bare ut tallene som flyttes. Kommentarer, ukjente egenskaper, tegnsett og linjeskift står urørt.
- **Knutepunkt flyttes samlet.** Alle kurver med et punkt på nøyaktig samme sted følger med. Punktobjekter på stedet flyttes ikke, men blir meldt.
- **Ugyldige endringer avvises.** Flatene som berøres kontrolleres for brudd i avgrensningen, kryssende grenser, øyer utenfor flaten og feilplassert representasjonspunkt.

## Begrensninger

- Bare `.KURVE` og `.LINJE` kan redigeres. Buer og andre kurvetyper gir en feilmelding.
- Hele filen tolkes på nytt ved hver endring. Det må bli raskere før kontroll kan gå fortløpende i store filer.
- Koordinater må være heltall, og `ENHET` må stå i filhodet.
- Samme koordinat regnes som samme sted, også når kurvene hører til ulike temaer.

## Tester

```
pip install -e ".[test]"
pytest
```

Med GDAL installert leser en av testene også resultatet med FYBA, Kartverkets eget SOSI-bibliotek. Testdataene er syntetiske.

Lisensbelagte geodata, som AR5, skal ikke legges i dette repoet.
