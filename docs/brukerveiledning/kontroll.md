# Merknader og kontroll

Funn fra reglene i spesifikasjonen, og påvisninger fra en kontroll.

## Merknader

Filer med AR5-flater vurderes mot spesifikasjonen `fkb-ar5` når de åpnes og mens du drar. [AR50-filer](../referanse/ar50.md) vurderes ikke, for ARDig har ingen regler for dem. Flater under minstearealet, eller med en ulovlig kombinasjon av egenskaper, får oransje omriss. Årsaken står i panelet når du peker på flaten. Merknadene stopper ingen endringer, og «Merknader» skjuler omrissene.

Listen «Merknader» i panelet har alle flatene med feil eller merknader, med regelbruddene først. Klikk på en linje for å gå til flaten, eller bruk F8 for den neste og Shift+F8 for den forrige. Når du har rettet en merknad, forsvinner den fra listen, og F8 fortsetter fra samme sted.

## Påvisninger fra en kontroll

Har objektene egenskaper fra en kontroll, tegnes de som i FYSAK, både med og uten flater. Tegnforklaringen viser dem som er i bruk, og «Merknader» skjuler dem.

| Egenskap | I kartet |
| --- | --- |
| `ARTYPE_VAR` | Sirkel når typen jordbruksareal er endret: rosa til fulldyrka, rød til overflatedyrka og blå til innmarksbeite. Grønn strek når arealet er blitt jordbruksareal, og svart når det ikke er det lenger |
| `ARTYPE_NY` og `ARTYPE_GML` | Gul flate for en annen type jordbruksareal, grønn for nytt og rød for tapt. Symbolet for den gamle typen står over den nye. Gjelder flater over 500 m² |
| `SJEKKET` | Rød firkant, og hvit skravur på flaten |
| `SIGNATURFEIL` 1 til 3 | Lilla firkant |
| `ARTYPE_DMK`, `AREALSJEKK`, `KARTID`, `INFO` | Tekst |
| `KP` 996 til 998 på en grense | Rosa sirkel eller rute |

## Signaturer og arealtall

Signaturen for arealtype, treslag, bonitet og grunnforhold står midt i hver flate, med tegnene fra FYSAK. I bøyde flater står den der det er mest plass. Er flaten for liten i kartet, kommer signaturen når du zoomer inn. Knappen «Signaturer» (Å) slår dem av og på.

Arealet i dekar står under signaturen eller et annet sted i flaten der det er plass, og for flaten under pekeren i panelet «Egenskaper». Panelet viser også treslag, bonitet og grunnforhold. Mens du drar, ser du nytt areal og endringen for flatene det gjelder.
