# ARDig

ARDig skal bli et selvstendig, modulært digitaliseringsprogram basert på QGIS, med SOSI som primært dataformat.

Foreløpig finnes SOSI-kjernen, de første kontrollreglene og et API for utvidelser. Kjernen leser en SOSI-fil, flytter punkt på grenser, endrer egenskaper og skriver filen tilbake. Brukergrensesnitt er ikke laget ennå.

## Prøv den

Krever Python 3.10 eller nyere. PyYAML installeres samtidig.

```
pip install -e .
ardig-sosi kontroll tests/data/to_flater.sos
ardig-sosi flytt tests/data/to_flater.sos ny.sos --kurve 1 --punkt 3 --til 6600060 100090
```

Kommandoer som endrer noe skriver alltid en ny fil, og overskriver aldri en som finnes.

## Slik virker den

- **Teksten er fasiten.** En endring bytter bare ut tallene som flyttes. Kommentarer, ukjente egenskaper, tegnsett og linjeskift står urørt.
- **Knutepunkt flyttes samlet.** Alle kurver med et punkt på nøyaktig samme sted følger med. Punktobjekter på stedet flyttes ikke, men blir meldt.
- **Ugyldige endringer avvises.** Flatene som berøres kontrolleres for brudd i avgrensningen, kryssende grenser, øyer utenfor flaten og feilplassert representasjonspunkt.
- **Bare det som endres kontrolleres.** En flytting tolker bare de berørte gruppene på nytt, og en flate som var gyldig kontrolleres bare rundt punktet. Kjør `check` når filen åpnes, så er alle flatene kontrollert på forhånd. Et program med brukergrensesnitt bør også kalle `gc.freeze()` da, ellers kan Pythons minneopprydding gi korte stopp i store filer.

## Kontrollregler

`kontroll` kan også prøve objektene mot en spesifikasjon i YAML:

```
ardig-sosi kontroll dinfil.sos --spesifikasjon fkb-ar5
```

[fkb-ar5](src/ardig/specs/fkb-ar5.yaml) følger med. Den har én regel, de 106 lovlige kombinasjonene av arealtype, treslag, skogbonitet og grunnforhold i FKB-AR5 5.0.1 og 5.1. Du kan også oppgi stien til din egen YAML-fil:

```yaml
navn: Min spesifikasjon
versjon: 1
regler:
  - id: DYRKA-JORD
    type: lovlige_kombinasjoner
    objekttype: ArealressursFlate
    egenskaper: [ARTYPE, ARGRUNNF]
    lovlige:
      - [21, [44, 45]]   # en liste betyr at hver av verdiene er lovlig
```

`endre` gir egenskaper nye verdier. Alle verdiene settes samlet, og bryter resultatet en regel, blir ingen fil skrevet:

```
ardig-sosi endre dinfil.sos ny.sos --objekt 5 --sett ARTYPE=23 ARTRESLAG=39 --spesifikasjon fkb-ar5
```

## Utvidelser

En utvidelse er en Python-modul med funksjonen `register(registry)`. Den kan legge til:

- **Verktøy** som endrer dokumentet. Hvert verktøy blir en egen kommando.
- **Kontroller** som ser på ett objekt om gangen, for eksempel arealet til en flate.
- **Regeltyper** og **spesifikasjoner** i YAML.

ARDig kontrollerer det et verktøy har endret. Feil i geometrien blir alltid avvist, regelbrudd blir avvist når en spesifikasjon er valgt, og funn fra kontroller blir bare vist. `flytt` og `endre` er selv laget med dette API-et, se [builtin.py](src/ardig/builtin.py).

[Eksempelet](examples/ardig-smaflater/ardig_smaflater.py) har én kontroll og ett verktøy. Prøv det uten å installere det:

```
ardig-sosi --utvidelse examples/ardig-smaflater/ardig_smaflater.py utvidelser
ardig-sosi --utvidelse examples/ardig-smaflater/ardig_smaflater.py kontroll dinfil.sos
```

Installerte pakker blir funnet automatisk gjennom inngangspunktet `ardig.extensions`, slik eksempelet gjør i [pyproject.toml](examples/ardig-smaflater/pyproject.toml). Utvidelser er vanlig Python-kode med samme tilgang til maskinen som ARDig, så bruk bare dem du stoler på.

## Begrensninger

- Bare `.KURVE` og `.LINJE` kan redigeres. Buer og andre kurvetyper gir en feilmelding.
- Verktøy kan endre objekter som finnes, men kjernen har ennå ingen funksjon for å legge til eller fjerne objekter.
- `endre` kan bare gi ny verdi til egenskaper som finnes på objektet og har én verdi. Datoer oppdateres ikke automatisk.
- Koordinater må være heltall, og `ENHET` må stå i filhodet.
- Samme koordinat regnes som samme sted, også når kurvene hører til ulike temaer.

## Tester

```
pip install -e ".[test]"
pytest
```

Med GDAL installert leser en av testene også resultatet med FYBA, Kartverkets eget SOSI-bibliotek. Testdataene er syntetiske.

Lisensbelagte geodata, som AR5, skal ikke legges i dette repoet.
