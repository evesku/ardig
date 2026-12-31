# ARDig

Skriv norsk (bokmål) i kode, commit-meldinger og dokumentasjon.

## Dokumentasjon

Hver pull request oppdaterer dokumentasjonen i samme omgang, etter tabellen i [docs/utvikling/dokumentasjon.md](docs/utvikling/dokumentasjon.md). Alle endringer i `src/` får en linje øverst i `docs/endringslogg.md`. `README.md` er bare en forside.

Les [docs/utvikling/arkitektur.md](docs/utvikling/arkitektur.md) og [docs/utvikling/beslutninger.md](docs/utvikling/beslutninger.md) før større endringer.

## Regler

- Lisensbelagte geodata, som AR5, skal aldri inn i repoet.
- Tester: `pytest`, med `QT_QPA_PLATFORM=offscreen` uten skjerm.
