# Dokumentasjon for ARDig

## Brukerveiledning

1. [Kom i gang](brukerveiledning/kom-i-gang.md)
2. [Tegne og endre](brukerveiledning/redigere.md)
3. [Klasser og egenskaper](brukerveiledning/egenskaper.md)
4. [Data uten flater](brukerveiledning/flater.md)
5. [Topologi](brukerveiledning/topologi.md)
6. [Merknader og kontroll](brukerveiledning/kontroll.md)
7. [Spørring, arbeidsliste og skanning](brukerveiledning/arbeidsflyt.md)
8. [Kartlag og visninger](brukerveiledning/kartlag-og-visninger.md)
9. [Paneler og oppsett](brukerveiledning/paneler.md)
10. [Lagring og logg](brukerveiledning/filer.md)
11. [Hurtigtaster](brukerveiledning/hurtigtaster.md)

## Referanse

- [Kommandolinjen](referanse/kommandolinjen.md)
- [Kontrollregler og spesifikasjon](referanse/spesifikasjon.md)
- [Pluginer](referanse/plugin.md)
- [AR50](referanse/ar50.md)

## Utvikling

- [Oppbygningen](utvikling/arkitektur.md)
- [Testing og pakking](utvikling/testing.md)
- [Beslutninger](utvikling/beslutninger.md)
- [Dokumentasjonsrutinen](utvikling/dokumentasjon.md)
- [Endringsloggen](endringslogg.md)

## Begrensninger

- Kartvinduet tegner ikke omriss for nye kontroller og funn fra pluginer. De vises når noe endres.
- Bare `.KURVE` og `.LINJE` kan redigeres. Buer og andre kurvetyper gir en feilmelding.
- Kurver med høyder (`..NØH`) kan ikke deles eller tegnes om.
- `endre` kan bare gi ny verdi til egenskaper som finnes på objektet og har én verdi.
- Koordinater må være heltall, og `ENHET` må stå i filhodet.
- Samme koordinat regnes som samme sted, også når kurvene hører til ulike temaer.
