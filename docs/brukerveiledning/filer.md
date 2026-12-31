# Lagring og logg

Lagring, sikkerhetskopi og loggen ARDig skriver.

## Lagring

Er en fil skadet, for eksempel med en ufullstendig koordinat eller en referanse som ikke kan leses, sier ARDig fra og åpner den ikke. Filen du hadde åpen, blir stående.

**Ctrl+S** lagrer. Den første gangen velger du navnet på en ny fil, og etter det skriver ARDig rett til den. «Lagre som» (**Ctrl+Shift+S**) lagrer med et annet navn. Filen du åpnet blir aldri overskrevet. Har et annet program endret den nye filen siden sist, spør ARDig hvor du vil lagre.

Krysset ved siden av filnavnet (**Ctrl+W**) lukker filen uten å avslutte ARDig. Er det endringer som ikke er lagret, spør ARDig først om du vil lagre dem.

Endringer som ikke er lagret, blir kopiert til en egen mappe noen sekunder etter hver endring: `~/.local/share/ardig/sikkerhetskopier` på Linux, og `%LOCALAPPDATA%\ardig\sikkerhetskopier` på Windows. Krasjer programmet, spør ARDig neste gang om du vil hente dem fram. Kopien slettes når du lagrer, angrer alt eller lukker uten å lagre.

Går noe galt i en funksjon, tar ARDig kopien med en gang, viser en melding og fortsetter. Feilen skrives i loggen.

## Loggen

ARDig lager en ny logg hver gang programmet starter, i mappen `logg` ved siden av sikkerhetskopiene. «Vis loggene» i modulen «Innstillinger» åpner mappen. De siste 30 beholdes. Loggen har:

- **Hva du gjorde:** funksjoner, verktøy, klikk i kartet, hva som ble valgt og endret, og meldingene ARDig ga.
- **Hva som gikk galt:** feil i ARDig, feil og advarsler fra Qt, QGIS og GDAL, nettfeil, hvor mye minne ARDig bruker, og hvor i koden programmet sto når det krasjet eller hang i mer enn 20 sekunder. Ved harde krasj står også bibliotekene og funksjonene i C++, i tråden som feilet. Stanser Qt programmet på Windows, står bare meldingen fra Qt der.
- **Hva kartet gjorde:** lagene som vises med kilden deres, hver gang det tegnes og hvor lang tid det tok.
- **Hvordan det sluttet:** siste linje sier om ARDig ble avsluttet riktig, krasjet eller ble stanset utenfra. Linjen for en ARDig som ble borte, skrives neste gang programmet starter.

**F12** noterer en feil eller mangel mens du jobber, og notatet står rett etter det du nettopp gjorde. Har ARDig krasjet, spør det neste gang hva du gjorde rett før.

Loggen blir på maskinen din. Den har filnavn, nummeret på objekter og teksten i meldingene, men ikke koordinater fra klikkene. Passord og token i adresser blir fjernet fra det ARDig og QGIS skriver. Se likevel gjennom den før du deler den.
