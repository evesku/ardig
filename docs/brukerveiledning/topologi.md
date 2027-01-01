# Topologi

Finne og rette feil i geometrien og flatene.

Panelet «Topologi» finner feilene som hindrer at flatene kan dannes, og feil i flater som er dannet. Den virker på begge slags filer, og endrer ingenting før du ber om det.

- **O** leter gjennom filen. Hver feil får en rød ring i kartet, og listen viser dem samlet etter slag, i den rekkefølgen de bør rettes.
- **J** går til den neste feilen, og **Shift+J** til den forrige. Kartet viser rettingen før den er gjort: det nye i blått, og det som forsvinner i rødt og stiplet.
- **Y** utfører rettingen og går videre til den neste. Er det flere måter å rette på, bytter **U** mellom dem.
- **«Rett alt» (Shift+Y)** retter alle feilene der rettingen er gitt, også dem som først kan rettes etter en annen. Feil der du må velge, står igjen.
- **Klikk på en overskrift** i listen for å se alle av samme slag i kartet, og rette dem samlet. Det gjelder bare feil der rettingen er gitt.
- **Ctrl+Z** angrer en retting, eller alle som ble rettet samlet eller med «Rett alt», i ett steg.

| Feil | Retting | Samlet |
| --- | --- | --- |
| Stikker forbi | enden kuttes ved grensen den går forbi | ja |
| Glippe | enden flyttes bort til den andre grensen, og de får et knutepunkt | ja |
| Grenser krysser hverandre, eller mangler knutepunkt | grensene deles der de møtes | ja |
| Løs ende | den løse delen slettes, du merker enden som lovlig, eller du tegner resten selv | nei |
| Spiss | punktet ytterst i spissen fjernes | ja |
| Tette punkt | det ene punktet fjernes. Er begge knutepunkt, velger du hvor de samles | når bare ett av dem er knutepunkt |
| Dobbel grense | bare den ene beholdes. Du velger når egenskapene er ulike | når de er like |
| Gjentatte punkt, og grense uten lengde | det overflødige fjernes | ja |
| Smal rest | en av grensene rundt slettes | nei |
| Skiller ingenting | grensen slettes | nei |
| Feil i flate | representasjonspunktet flyttes inn, eller flaten blir til punkt og kan dannes på nytt | bare punktet |
| Flater overlapper | en av flatene blir til punkt | nei |
| Flere punkt i området | du velger punktet som blir igjen | når de er like |
| Punkt utenfor område | punktet slettes, eller du flytter det selv | nei |
| Område uten punkt | sett et punkt med N | nei |

En spiss er et punkt der grensen snur mer enn nesten helt tilbake, med under 10 grader mellom linjene. «Tette punkt under» er 0,10 m til du endrer den.

En ende som er lovlig, får KP 999 i filen, slik FYSAK merker den, og meldes ikke igjen. FYSAK regner merket som internt, så ta det bort før filen leveres. **«Knytt sammen ender» (Shift+H)** flytter de løse endene innenfor «Glippe til» fra der du klikker, sammen til ett knutepunkt. Ligger det et knutepunkt eller en grense der, møtes de på den. Knappen står i modulen «Redigering». Det motsatte er **«Løsne ender»**: klikk der to grenser møtes ende mot ende, så kan de flyttes hver for seg.

«Glippe til» er den største avstanden en løs ende kan ha til en annen grense, og er 1 m til du endrer den. En løs ende festes helst til et punkt som finnes, og aldri tvers over en annen grense. Et område uten punkt er en smal rest når det er under 10 m², eller i snitt smalere enn «Glippe til».

En retting som ville laget en ny feil i en flate, blir avvist. Hører en grense som slettes til en flate, blir flaten til punkt, og det står på valget. Fotodatoen settes ikke av en retting. Endrer du filen på en annen måte, letes feilene opp på nytt neste gang du trykker J eller O.

På kommandolinjen skriver `ardig-sosi topologi fil.sos` ut feilene og rettingene, og `rett-topologi` utfører dem du velger. Kontrollen ligger i [faults.py](../../src/ardig/faults.py), og rettingene i [repair.py](../../src/ardig/repair.py).
