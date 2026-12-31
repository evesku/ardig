# Dokumentasjonsrutinen

Dokumentasjonen er en del av funksjonen. En endring er godkjent når den slås sammen i `main`, og da skal dokumentasjonen følge med i **samme pull request**.

## Hva som skal oppdateres

| Endringen | Oppdater |
| --- | --- |
| Alle endringer i `src/` | en linje øverst i [endringsloggen](../endringslogg.md) |
| Ny eller endret funksjon i vinduet | siden i [brukerveiledningen](../README.md#brukerveiledning) |
| Ny eller endret hurtigtast | [hurtigtastene](../brukerveiledning/hurtigtaster.md) |
| Ny eller endret kommando | [kommandolinjen](../referanse/kommandolinjen.md) |
| Regler og felt i YAML | [spesifikasjonen](../referanse/spesifikasjon.md) |
| API-et for pluginer | [pluginer](../referanse/plugin.md) |
| Ny fil i kjernen eller ny modul | [oppbygningen](arkitektur.md) |
| Et valg som ikke går fram av koden | [beslutningene](beslutninger.md) |

Funksjoner som ikke er ferdig prøvd, merkes med «(beta)». En funksjon som fjernes, fjernes også fra dokumentasjonen.

## Slik skriver du

- Norsk bokmål, med korte og hele setninger. Skriv til den som bruker programmet.
- Beskriv hva noe gjør nå, ikke hvordan det var før. Historikken hører hjemme i endringsloggen.
- Bruk navnene slik de står i programmet, i «anførselstegn», og tastene i **fet skrift**.
- Nye sider legges i [oversikten](../README.md).

## Kontroll

[test_docs.py](../../tests/test_docs.py) stopper lenker som er brutt, sider som mangler i oversikten, og hurtigtaster, kommandoer og filer i kjernen som ikke er dokumentert.

GitHub stopper dessuten en pull request som endrer `src/` uten å ha en linje i endringsloggen. Har endringen ingenting å si for noen, for eksempel en ren opprydding, skriver du en linje med `Uten-dokumentasjon: grunnen` nederst i en commit-melding.

Testene kan ikke se om teksten er riktig. Det må den som lager endringen, lese gjennom.
