# Kom i gang

Slik starter du ARDig og finner fram i vinduet.

## Installere og starte

Kartvinduet krever QGIS 3.34 eller nyere, og bruker Python som følger med QGIS.

- **Windows:** Last ned repoet og dobbeltklikk på `ardig.bat`. Du kan også dra en SOSI-fil og slippe den på `ardig.bat`.
- **Linux:** Installer QGIS med Python-støtte, og kjør `python3 src/start_ardig.py dinfil.sos`.

## Flytte kartet og punkter

Dra i kartet for å flytte det, også når du begynner på en grense. Med **Shift** nede velger du i stedet et område, se [Endre klassen](egenskaper.md#endre-klassen). Skal et punkt på en grense flyttes, klikker du først på grensen, så den blir valgt, og drar i punktet etterpå. Grensen er valgt til du klikker et annet sted eller trykker Esc, så du kan flytte flere punkter på den. Pekeren blir en hånd med pekefinger der et klikk velger en grense, og et kryss med en ring rundt punktet der du kan dra i det. Alle kurvene som møtes i punktet følger med. Drar du punktet inntil et punkt på en annen grense, hopper det dit og markøren blir en firkant. Slipper du der, får grensene et felles knutepunkt, og den andre grensen deles om punktet lå midt på den. Vil du sette punktet like ved uten å knytte, zoomer du inn. Linjen er blå der flyttingen er lov, og rød og stiplet der den blir avvist. Årsaken står nederst i vinduet. Hurtigtasten står dempet ved hver funksjon: under navnet i verktøylinjene over kartet, under ikonet når knappen ikke har tekst, og ellers til høyre. «Hurtigtaster» i modulen «Innstillinger» viser alle, og der kan du endre dem. Feltet øverst søker både på navnet på funksjonen og på tasten, som «flate», «S» eller «Ctrl+F». Knappen «Punkter» skjuler punktene, men du kan fortsatt dra i dem på grensen som er valgt. «Bare grenser» (B) skjuler flatene, punktene, symbolene, arealtallene og merknadene i kartet, så bare svarte grenser ligger over flybildet. Du kan fortsatt velge og endre alt, og B viser alt igjen. Esc avbryter en flytting.

Når et tegneverktøy er på, setter venstre museknapp bare punkter, der du trykker den ned. Da kan du klikke mens musen er i bevegelse, uten at kartet flytter seg. Dra med midtre museknapp for å flytte kartet mens du tegner, eller hold Shift og dra med venstre. Linjen du holder på med, blir stående. Midtre museknapp flytter kartet også ellers.

## Funksjonene og modulene

Alle funksjonene ligger i raden til venstre, samlet i ni moduler: Filer, Kartlag, Visning, Redigering, Topologi, Kontroll, Arbeidsflyt, Visualisering og Innstillinger. Klikk på en modul for å åpne den. Da ligger funksjonene som en verktøylinje over kartet, med hurtigtasten under navnet på hver av dem. Et nytt klikk lukker den. Tastene **1** til **9** gjør det samme fra tastaturet, og tasten står ved hver modul. Står du i et felt du kan skrive i, skriver tallene tall som vanlig. Flere moduler kan være åpne samtidig, med hver sin linje, og ARDig husker hvilke til neste gang. Hurtigtastene virker enten modulen er åpen eller lukket. Høyreklikk på en modul for å få funksjonene og panelene i den som en meny. En strek til venstre viser at modulen er åpen. Modulen er framhevet mens et verktøy fra den er på.

Nederst til høyre står navnet på filen, om den er endret, og et kryss som lukker den. I hjørnet av kartet er det bare zoom. **Page Up** zoomer inn og **Page Down** zoomer ut, i tillegg til Ctrl++ og Ctrl+-.

## Hjelp og dokumentasjon

Nederst i raden til venstre ligger to knapper:

- **«Hjelp» (F9)** åpner et lite vindu om verktøyet du har på: hva det gjør, tasten og avsnittet om det i brukerveiledningen. Har du ikke noe verktøy på, viser vinduet hvordan du kommer i gang. Verktøyet er fortsatt på.
- **«Søk» (Mellomrom eller Ctrl+F)** finner en funksjon etter navnet. Knappen står nederst til venstre, over «Hjelp». Feltet åpnes øverst i kartet. Skriv for eksempel «spørring» eller «flate», velg med piltastene og trykk **Enter**, så brukes funksjonen. Hver rad viser modulen og hurtigtasten, og funksjoner som ikke kan brukes nå, er grå. **Esc** lukker feltet.
- **«Dokumentasjon» (Shift+F9)** åpner brukerveiledningen og referansen, med innholdsliste og søk. Søket viser sidene som har alle ordene, og merker stedene på siden.

Begge vinduene kan stå oppe mens du arbeider, og lukkes med **Esc** når du er i dem.

## Lyst og mørkt, og zoom

Arealet regnes i kartplanet, uten øyer. Knappen øverst til høyre bytter mellom lyst og mørkt vindu.
