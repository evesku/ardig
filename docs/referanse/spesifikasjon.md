# Kontrollregler og spesifikasjon

Reglene ligger i en YAML-fil. ARDig følger med en for FKB-AR5.

`kontroll` kan også prøve objektene mot en spesifikasjon i YAML:

```
ardig-sosi kontroll dinfil.sos --spesifikasjon fkb-ar5
```

[fkb-ar5](../../src/ardig/specs/fkb-ar5.yaml) følger med. Den har de 106 lovlige kombinasjonene av arealtype, treslag, skogbonitet og grunnforhold i FKB-AR5 5.0.1 og 5.1, og minstearealene i AR5-instruksen fra 2019. Du kan også oppgi stien til din egen YAML-fil:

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
    hurtigklasser:       # klassene på Alt+1 til Alt+9 i kartvinduet
      - [21, 44]
  - id: MINSTEAREAL
    type: minsteareal
    objekttype: ArealressursFlate
    egenskap: ARTYPE
    daa: {21: 0.5, 30: 2}
    inni: {21: 0.2}      # for andre flater som ligger helt inni denne typen
    unntak:              # flater som aldri er for små
      egenskap: OPPHAV
      for: {12: samf}
    naboer:              # for flater som ligger inni samme type
      se_bort_fra: [12]  # typer langs flaten som ikke teller
      grenser:           # den første som passer for hver egenskap, og den laveste av dem
        - {verdi: 30, egenskap: ARSKOGBON, er: 11, nabo: [13, 14, 15], daa: 0.5}
        - {verdi: 30, egenskap: ARSKOGBON, daa: 5}
```

Med `ikke_for: [AR50]` øverst i filen velges ikke spesifikasjonen for filer fra det datasettet, se [AR50](ar50.md). `fkb-ar5` har det slik.

Minstearealene er veiledende, så en flate under grensen blir vist som et funn og ikke som et regelbrudd. Samferdsel, ferskvann og hav har en grense på 0,5 daa, men flater fra offisielle data skal normalt beholdes. ARDig kjenner dem på opphavet `samf` eller `vann`. En flate som ligger inni samme arealtype, og bare skiller seg ut med bonitet, treslag eller grunnforhold, har egne grenser. Grensene som avhenger av om området er lite produktivt eller ligger i fjellet, er ikke med.
