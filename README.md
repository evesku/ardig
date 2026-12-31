# ARDig

ARDig skal bli et selvstendig, modulært digitaliseringsprogram basert på QGIS, med SOSI som primært dataformat.

Foreløpig finnes SOSI-kjernen, de første kontrollreglene, et API for pluginer og et enkelt kartvindu. Kjernen leser en SOSI-fil, flytter punkt på grenser, tegner grenser på nytt, lager nye flater, deler og slår sammen flater, endrer egenskaper og skriver filen tilbake.

## Kartvinduet

Kartvinduet krever QGIS 3.34 eller nyere, og bruker Python som følger med QGIS.

- **Windows:** Last ned repoet og dobbeltklikk på `ardig.bat`. Du kan også dra en SOSI-fil og slippe den på `ardig.bat`.
- **Linux:** Installer QGIS med Python-støtte, og kjør `python3 src/start_ardig.py dinfil.sos`.

Dra i kartet for å flytte det, også når du begynner på en grense. Skal et punkt på en grense flyttes, klikker du først på grensen, så den blir valgt, og drar i punktet etterpå. Grensen er valgt til du klikker et annet sted eller trykker Esc, så du kan flytte flere punkter på den. Pekeren blir en hånd med pekefinger der et klikk velger en grense, og et kryss med en ring rundt punktet der du kan dra i det. Alle kurvene som møtes i punktet følger med. Drar du punktet inntil et punkt på en annen grense, hopper det dit og markøren blir en firkant. Slipper du der, får grensene et felles knutepunkt, og den andre grensen deles om punktet lå midt på den. Vil du sette punktet like ved uten å knytte, zoomer du inn. Linjen er blå der flyttingen er lov, og rød og stiplet der den blir avvist. Årsaken står nederst i vinduet. Hurtigtasten står dempet ved hver funksjon: under navnet i verktøylinjene over kartet, under ikonet når knappen ikke har tekst, og ellers til høyre. Knappen «Hurtigtaster» øverst til høyre viser alle, og der kan du endre dem. Feltet øverst søker både på navnet på funksjonen og på tasten, som «flate», «S» eller «Ctrl+F». Knappen «Punkter» skjuler punktene, men du kan fortsatt dra i dem på grensen som er valgt. «Bare grenser» (B) skjuler flatene, punktene, symbolene, arealtallene og merknadene i kartet, så bare svarte grenser ligger over flybildet. Du kan fortsatt velge og endre alt, og B viser alt igjen. Esc avbryter en flytting.

Når et tegneverktøy er på, setter venstre museknapp bare punkter, der du trykker den ned. Da kan du klikke mens musen er i bevegelse, uten at kartet flytter seg. Dra med midtre museknapp for å flytte kartet mens du tegner, eller hold Shift og dra med venstre. Linjen du holder på med, blir stående. Midtre museknapp flytter kartet også ellers.

«Tegn om» bytter ut en del av grensen. Tegn den nye linjen rett over den gamle: klikk ved siden av grensen eller på den, klikk ut linjen, og høyreklikk der den skal slutte. Dobbeltklikk og Enter virker også. Delen mellom det første og det siste stedet linjen møter grensen blir byttet ut, og det som stikker utenfor klippes bort. Kartet viser den nye grensen med hel strek og den som forsvinner med stiplet rød. Linjen kan gå forbi punkter der flere grenser møtes, og de andre grensene blir da kortet inn eller forlenget til den. Hele linjen er rød når den krysser en grense den ikke kan. Panelet viser det nye arealet av flatene. Backspace fjerner det siste punktet. Verktøyet er på til du trykker Esc, så du kan rette flere grenser etter hverandre.

Klikk på en flate for å velge den. Da kan du endre arealtype, treslag, bonitet og grunnforhold i panelet. Koden slik den står i filen kommer alltid først, med navnet i parentes, som «23 (Innmarksbeite)». Det gjelder også i søk, tegnforklaring og meldinger. Listene viser bare verdier som er lovlige sammen med dem over. Verdiene som fortsatt er lovlige beholdes, og flaten endres først når alle er valgt. Egenskaper filen har i tillegg til dem i menyen, som `LTEMA` eller `REGISTRERINGSVERSJON`, står nederst under «Andre egenskaper», for både flater, grenser og punkter. Alle kan endres, også `OBJTYPE` og `LOKALID`. Verdien skrives uten kontroll, og en egenskap fjernes når feltet tømmes. På kommandolinjen heter verktøyet `rediger`. Nederst kan du legge til en egenskap med hvilket som helst navn: skriv navnet, Enter, verdien og Enter. `KVALITET.SYNBARHET` blir en underegenskap. Verktøyet heter `ny-egenskap`. Klikk utenfor flatene eller trykk Esc for å avslutte. Navnene på kodene står under `koder` i spesifikasjonen, og navnene på egenskapene som søket bruker, under `egenskaper`. Uten en regel for lovlige kombinasjoner, eller når en flate mangler en av egenskapene, vises flaten uten lister.

Tastene 1 til 9 setter hele klassen med ett trykk. De gjelder de valgte flatene, eller flaten under pekeren når ingen er valgt:

- **1 til 9** gir flaten hurtigklassen med det nummeret. Listen «Hurtigklasser» i panelet viser dem med kodene for arealtype, treslag, bonitet og grunnforhold, og et kort navn i parentes, og blyanten endrer dem. Hold pekeren over en for å se hele klassen.
- **C** henter klassen fra flaten under pekeren, og gir den til de valgte flatene.
- **V** gjentar klassen du sist satte eller hentet.

ARDig begynner med klassene under `hurtigklasser` i spesifikasjonen.

Under klassen står resten av egenskapene FKB-AR5 krever. En påkrevd egenskap uten verdi får rød ramme og teksten «Mangler». Det gjelder også klassen, og er flere flater valgt, står det «Mangler på noen» når bare noen av dem har verdien.

- **På en flate**, og på et punkt der flaten ikke er dannet: metode, datafangstdato, verifiseringsdato og opphav.
- **På en grense:** avgrensningstype, målemetode, nøyaktighet, synbarhet, datafangstdato, verifiseringsdato og opphav. Klikk rett på linjen for å velge grensen. En fiktiv grense har bare datafangstdato og opphav.

Datoer skrives som 31.12.2026. Hver egenskap endres for seg, og fotodatoen og de andre valgene under «Registrering» settes ikke samtidig. `IDENT` og `OPPDATERINGSDATO` er også påkrevd, men dem setter forvaltningsbasen. Hvilke egenskaper som er med, står under `paakrevd` i spesifikasjonen.

Nederst, under «Valgfritt», står fritekst og informasjon. De får aldri rød ramme. Flater, grenser og punkter har begge feltene. Informasjonen kan ha høyst 255 tegn, og lagres i `INFORMASJON` uten initialer foran. Objekter uten tekst får ikke egenskapen, og den tas bort når feltet tømmes. Den står under `valgfri` i spesifikasjonen. På kommandolinjen heter verktøyet `påkrevd`.

«Kopier alle egenskaper fra …» (Ctrl+C) henter egenskaper fra en annen gruppe, også mellom punkt, kurver og flater:

1. Velg det som skal få egenskapene: en grense, eller én eller flere flater eller punkt. Er ingenting valgt, gjelder det under pekeren.
2. Trykk **Ctrl+C**, og klikk på gruppen du vil kopiere fra. Den blir grønn når du peker på den.

**Ctrl+Shift+C** gjør det samme, men lar deg velge hva som skal med. Listen viser alle egenskapene på gruppen, og hva målet har nå. Alt er krysset av første gang, og valgene dine huskes. **Ctrl+V** kopierer de samme egenskapene fra den samme gruppen til det du velger etterpå. I et tekstfelt kopierer og limer tastene inn tekst som vanlig.

Egenskaper som ikke kan kopieres, blir ikke med, og står dempet med årsaken i listen. Det gjelder for eksempel `IDENT` og `OBJTYPE`, og arealtypen når målet er en grense. Fotodatoen og de andre valgene under «Registrering» settes ikke, for verdiene skal være som på kilden. På kommandolinjen heter verktøyet `kopier`:

```
ardig-sosi kopier dinfil.sos ny.sos --fra 5 --til 1 3 --egenskap OPPHAV DATAFANGSTDATO --spesifikasjon fkb-ar5
```

Hold Shift eller Ctrl og klikk for å velge flere flater. Et nytt klikk tar flaten bort igjen. Panelet viser samlet areal, og det du velger gjelder alle flatene. Listene viser bare verdier som er lovlige på alle, og «Flere verdier» betyr at de er ulike nå. Hver flate beholder verdiene du ikke har valgt, så lenge de fortsatt er lovlige. Hele endringen angres i ett steg.

**Foreslå videre (beta).** Forslagene er på fra start, og slås av og på med «Foreslå videre (beta)» under pilen på «Ny grense», eller i menyen til modulen «Redigering». Ha et flybilde på. Når du tegner med «Ny grense», «Del flate», «Ny flate» eller «Tegn om», vises et gult, stiplet forslag til hvordan linjen går videre langs kanten i bildet, fra det andre punktet. **Tab** godtar det, og neste forslag kommer derfra. Passer det ikke, klikker du selv, og forslaget regnes på nytt fra punktet ditt. Backspace tar bort et godtatt forslag i ett. Forslaget går høyst 37 meter, glattes så småhakk forsvinner, så skarpe hjørner kan bli litt avrundet, og stopper der kanten blir utydelig eller svinger brått, og der det møter en grense (ikke i «Tegn om»). Metoden bruker ingen KI-modell, så skygger kan lure den.

«Del flate» deler flaten du tegner en linje over. Du trenger ikke å velge den først. Klikk ut linjen fra grense til grense, og høyreklikk der den skal slutte. Dobbeltklikk og Enter virker også. Linjen festes til grensen når du klikker like ved den, og du kan også begynne og slutte utenfor flaten. Går linjen over flere flater, deles den som har mest av linjen. Linjen er stiplet til den deler flaten, og da viser panelet arealet av delene. Backspace fjerner det siste punktet. Den største delen beholder objektet, og den minste er den nye flaten.

«Ny flate» lager en flate over dem som finnes, for eksempel et tun på et jorde eller et byggefelt over både jorde og skog. Klikk ut hjørnene, og avslutt med høyreklikk, dobbeltklikk eller Enter. Linjen lukkes av seg selv, og festes til grenser du klikker like ved. Panelet viser arealet av den nye flaten, og hva som er igjen av de andre. Flater som ligger helt innenfor linjen er urørt, og du kan slå dem sammen med den nye etterpå. Skal den nye flaten følge en grense som finnes, bruker du «Del flate».

Begge verktøyene er på til du trykker Esc, så du kan tegne flere flater etter hverandre. Du kan gi de nye flatene klasse på to måter:

- **Klassen først:** Trykk 1 til 9, C eller V før eller mens du tegner. Alle flatene du tegner etterpå får klassen, til du velger en annen, trykker samme tast igjen eller avslutter verktøyet. Klassen står nederst til høyre i vinduet, og minstearealet vurderes etter den mens du tegner.
- **Klassen etterpå:** Den nye flaten er valgt, så tastene gjelder bare den. Uten en klasse får den egenskapene til flaten den tar mest av.

Er flere flater valgt, slår **«Slå sammen»** dem sammen med en gang, i ett steg. De må henge sammen, og den nye flaten får egenskapene til den du valgte først. Ellers utvider verktøyet en flate med en naboflate. Den valgte flaten utvides, eller den under pekeren når ingen er valgt eller pekeren er over en flate som ikke er nabo. Pek på naboen for å se det nye arealet, og klikk for å slå sammen. Flaten beholder egenskapene sine, og naboen og den felles grensen fjernes. Esc avbryter.

### Data uten flater

«Vis uten flater» (Ø) bytter mellom flatene og visningen uten flater, også når alle flatene er dannet. Da ser du bare grensene og signaturene, tegnet etter reglene i FYSAK. Dataene er de samme, og du kan velge og endre alt som før. Trykk Ø igjen for å få tilbake flatene. Knappen «Uten flater» ligger på linjen for visning over kartet. Valget huskes ikke når du åpner en ny fil. «Fjern flater» er noe annet, for den endrer dataene.

Filer med bare grenser og punkt, der hvert punkt har egenskapene til området det ligger i, kan åpnes og redigeres uten å danne flater først. Da tegnes grensene og punktene etter reglene i FYSAK for AR5, på grå bakgrunn. Tegnforklaringen viser strekene som er i bruk.

- **Endre klassen:** Klikk på et punkt for å velge det. Panelet, hurtigklassene, arbeidslisten og skanningen virker som for flater.
- **Flytte:** Klikk på punktet eller grensen først, og dra etterpå i punktet, eller i et punkt på grensen.
- **«Ny grense» (G)** tegner en grense. Klikker du på startpunktet etter minst tre punkt, lukkes den til en ring og er ferdig. Grensene den møter, deles der. «Tegn om» virker også.
- **«Nytt punkt» (N)** setter et punkt med klassen du velger med 1 til 9, C eller V. Signaturen til klassen står ved siden av pekeren, og klassen er framhevet blant hurtigklassene, så du ser hva du setter før du klikker. Verktøyet begynner med klassen du brukte sist.
- **Delete** sletter grensen eller punktet du har klikket på.

«Dann flater» lager en flate rundt hvert punkt. Grenser som krysser eller treffer hverandre, deles først. Et område uten punkt, eller med flere, blir stående. Et område som bare er omgitt av grenser med `LTEMA` 9101 eller `KantUtsnitt` hører ikke til kommunen, og skal ikke ha punkt. Er det noe som må rettes, åpnes «Topologi» med feilene. Rett dem, og trykk «Dann flater» en gang til. Arealer og minstearealer vises først når flatene er dannet.

Du kan også ta ett område om gangen:

- **«Dann flate» (Shift+F)** danner flatene rundt punktene som er valgt, i ett steg. Er ingen punkt valgt, danner den bare flaten du klikker i, av punktet der. Bare grensene rundt området deles, og flaten blir valgt, så hurtigklassene gjelder den. Kan den ikke dannes, får du vite hvorfor, og ingenting endres.
- **«Flate til punkt»** gjør de valgte flatene, eller den under pekeren, om til punktet sitt igjen. Punktene står igjen som valgt. Den har ingen hurtigtast før du velger en selv.

Er alle flatene dannet, heter funksjonen «Fjern flater». Den gjør hver flate om til punktet sitt igjen, med samme serienummer og egenskaper. Grensene er urørt. Begge deler kan angres, og ingen av dem har en hurtigtast før du velger en selv.

Symbolene ved punktene er tegn i skriften ARsymboler. Den kommer [fra NIBIO](src/ardig/gui/fonts/LESMEG.md) og følger med ARDig.

Tegnereglene ligger i [fysak.py](src/ardig/fysak.py).

### Topologi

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

En ende som er lovlig, får KP 999 i filen, slik FYSAK merker den, og meldes ikke igjen. FYSAK regner merket som internt, så ta det bort før filen leveres. **«Knytt sammen ender» (Shift+H)** flytter de løse endene innenfor «Glippe til» fra der du klikker, sammen til ett knutepunkt. Ligger det et knutepunkt eller en grense der, møtes de på den.

«Glippe til» er den største avstanden en løs ende kan ha til en annen grense, og er 1 m til du endrer den. En løs ende festes helst til et punkt som finnes, og aldri tvers over en annen grense. Et område uten punkt er en smal rest når det er under 10 m², eller i snitt smalere enn «Glippe til».

En retting som ville laget en ny feil i en flate, blir avvist. Hører en grense som slettes til en flate, blir flaten til punkt, og det står på valget. Fotodatoen settes ikke av en retting. Endrer du filen på en annen måte, letes feilene opp på nytt neste gang du trykker J eller O.

På kommandolinjen skriver `ardig-sosi topologi fil.sos` ut feilene og rettingene, og `rett-topologi` utfører dem du velger. Kontrollen ligger i [faults.py](src/ardig/faults.py), og rettingene i [repair.py](src/ardig/repair.py).

### Påvisninger fra en kontroll

Har objektene egenskaper fra en kontroll, tegnes de som i FYSAK, både med og uten flater. Tegnforklaringen viser dem som er i bruk, og «Merknader» skjuler dem.

| Egenskap | I kartet |
| --- | --- |
| `ARTYPE_VAR` | Sirkel når typen jordbruksareal er endret: rosa til fulldyrka, rød til overflatedyrka og blå til innmarksbeite. Grønn strek når arealet er blitt jordbruksareal, og svart når det ikke er det lenger |
| `ARTYPE_NY` og `ARTYPE_GML` | Gul flate for en annen type jordbruksareal, grønn for nytt og rød for tapt. Symbolet for den gamle typen står over den nye. Gjelder flater over 500 m² |
| `SJEKKET` | Rød firkant, og hvit skravur på flaten |
| `SIGNATURFEIL` 1 til 3 | Lilla firkant |
| `ARTYPE_DMK`, `AREALSJEKK`, `KARTID`, `INFO` | Tekst |
| `KP` 996 til 998 på en grense | Rosa sirkel eller rute |

### Resten av vinduet

De vanligste tastene ligger til venstre på tastaturet: T tegner om, D deler, F lager ny flate, S slår sammen, C, V og 1 til 5 setter klassen, W, Q og E er for flybilder ved siden av kartet, L skjuler støttelagene, H skjuler filen din, X lar tallene slå kartlag av og på, og mellomrom går videre. Taster du har endret selv, blir ikke rørt.

Under «Registrering» i panelet «Egenskaper» velger du verdier som settes på alt du endrer etterpå: datoen til flybildet, opphav og klassifiseringsmetode. Flytter du et punkt eller tegner om, gjelder de bare den nye delen av grensen, som da blir en egen grense med målemetoden `dig`, nøyaktighet 200 og synbarhet 0. «Behold» lar den gamle verdien stå. Alt er av når du åpner en fil. Under datoen står forslag fra Norge i bilder: de nyeste flybildene som dekker midten av kartet, høyst fem i bakgrunnskartet og fem andre. Du kan fortsatt velge hvilken som helst dato i kalenderen. Listen hentes bare mens «Registrering» er åpen, og krever ingen innlogging. Et prosjekt har bare én dato i listen, og noen gamle har trolig bare årstall.

Alle funksjonene ligger i raden til venstre, samlet i åtte moduler: Filer, Redigering, Topologi, Kontroll, Arbeidsflyt, Visning, Visualisering og Innstillinger. Klikk på en modul for å åpne den. Da ligger funksjonene som en verktøylinje over kartet, med hurtigtasten under navnet på hver av dem. Et nytt klikk lukker den. **Alt+1** til **Alt+8** gjør det samme fra tastaturet, og tasten står ved hver modul. Flere moduler kan være åpne samtidig, med hver sin linje, og ARDig husker hvilke til neste gang. Hurtigtastene virker enten modulen er åpen eller lukket. Høyreklikk på en modul for å få funksjonene og panelene i den som en meny. En strek til venstre viser at modulen er åpen. Modulen er framhevet mens et verktøy fra den er på.

Nederst til høyre står navnet på filen, om den er endret, og et kryss som lukker den. I hjørnet av kartet er det bare zoom. **Page Up** zoomer inn og **Page Down** zoomer ut, i tillegg til Ctrl++ og Ctrl+-.

Panelene ligger på begge sider av kartet, og du kan ordne dem som du vil:

- **Minimere:** Klikk på overskriften, så er bare den igjen. Et nytt klikk åpner panelet.
- **Flytte:** Dra i overskriften. Et felt viser hvor panelet havner. Slipp det over eller under et annet panel, midt på det for å få det som fane, eller langs en kant av kartet. Esc avbryter.
- **Endre størrelse:** Dra i streken mellom panelene, eller mellom panelene og kartet.
- **Vise og skjule:** Krysset skjuler panelet. «Paneler» i modulen «Innstillinger» viser hvilke som er framme, og henter dem tilbake. **Ctrl+Tab** skjuler alle, og viser dem igjen.
- **Uten å dra:** De tre prikkene i overskriften har de samme valgene. Ingen paneler kan løsnes til egne vinduer.

Oppsettet huskes når du lukker ARDig. «Standardoppsett» under «Paneler» henter det første tilbake.

Fra starten ligger arbeidslisten, skanningen, merknadene, søket og topologien som faner til venstre. Fanene viser hvor mye som gjenstår, eller antall treff. Fanen skifter selv når du bruker tastene til en av dem, og et panel som er skjult, kommer fram når du trenger det. «Kartlag» ligger under. Til høyre ligger «Egenskaper», med flaten du peker på eller har valgt, og «Registrering» nederst, som viser hva som settes på det du endrer. Under ligger hurtigklassene. Tegnforklaringen slår du på med knappen på linjen for visning.

Signaturen for arealtype, treslag, bonitet og grunnforhold står midt i hver flate, med tegnene fra FYSAK. I bøyde flater står den der det er mest plass. Er flaten for liten i kartet, kommer signaturen når du zoomer inn. Knappen «Signaturer» (Å) slår dem av og på.

Arealet i dekar står under signaturen eller et annet sted i flaten der det er plass, og for flaten under pekeren i panelet «Egenskaper». Panelet viser også treslag, bonitet og grunnforhold. Mens du drar, ser du nytt areal og endringen for flatene det gjelder. Knappen øverst til høyre bytter mellom lyst og mørkt vindu. Arealet regnes i kartplanet, uten øyer.

Filer med AR5-flater vurderes mot spesifikasjonen `fkb-ar5` når de åpnes og mens du drar. Flater under minstearealet, eller med en ulovlig kombinasjon av egenskaper, får oransje omriss. Årsaken står i panelet når du peker på flaten. Merknadene stopper ingen endringer, og «Merknader» skjuler omrissene.

Under «Valgfritt» kan du skrive en fritekst på flaten, til kontrollen i produksjonen. Den lagres i egenskapen `STRENG` på samme nivå som arealtypen:

- Trykk **K**, skriv, og trykk **Enter**. Er ingen flate valgt, gjelder det flaten under pekeren. Er flere valgt, får alle den samme teksten.
- Går du videre uten Enter, blir teksten også skrevet. **Esc** angrer den, og et tomt felt fjerner egenskapen fra filen.
- Skriv initialene dine under «Registrering», så settes de foran all tekst du skriver, for eksempel `EVE usikker grense`. ARDig husker dem til neste gang.
- Hele teksten står i kartet, delt i linjer og alltid inne i flaten den hører til. Får den ikke plass sammen med signaturen og arealet, står den alene. Er flaten for liten i kartet, blir signaturen lilla, eller det kommer en lilla prikk, til du zoomer inn. Knappen «Strenger» (Shift+K) slår tekstene av og på. De vises også når «Merknader» er av. En streng på en grense står ved en lilla prikk midt på den. Punkt uten arealtype, som fastmerker og tekster, er mørke prikker med strengen ved siden av, og kan velges, redigeres og slettes som andre objekter. Søket `streng = *` finner alle flatene som har en.
- Teksten i `INFORMASJON` vises på samme måte, i blått, og under strengen når objektet har begge. Knappen «Strenger» gjelder begge.

Datoen, opphavet og metoden under «Registrering» settes ikke når du bare skriver en tekst. Deler du flaten, får alle delene teksten. Slår du sammen to flater, beholder den nye bare teksten til flaten som blir igjen, og ARDig viser den som ble fjernet. Hvilken egenskap teksten lagres i, står under `fritekst` i spesifikasjonen.

Listen «Merknader» i panelet har alle flatene med feil eller merknader, med regelbruddene først. Klikk på en linje for å gå til flaten, eller bruk F8 for den neste og Shift+F8 for den forrige. Når du har rettet en merknad, forsvinner den fra listen, og F8 fortsetter fra samme sted.

«Søk» finner flater, grenser og punkter etter egenskaper og størrelse. Trykk **Ctrl+F**, og skriv det du leter etter. Treffene blir lilla i kartet mens du skriver, og panelet viser antallet og det samlede arealet:

| Du skriver | Du finner |
| --- | --- |
| `fulldyrka jord < 2 daa` | små flater med fulldyrka jord |
| `skog og bonitet høy eller særs høy` | skog med høy eller særs høy bonitet |
| `myr eller skog under 2 daa` | små flater av begge slag |
| `synbarhet > 0 og lengde > 200` | lange grenser som er dårlig synlige |
| `datafangstdato < 2015` | det som er registrert før 2015 |
| `mangler opphav` | objekter uten opphav, av typene som ellers har det |
| `nr 1843` | objektet med det nummeret |

- **Enter** går til det første treffet, **F3** til det neste og **Shift+F3** til det forrige. En flate blir valgt, så hurtigklassene virker med en gang.
- **Ctrl+A** velger alle flatene i treffene, så du kan endre dem samlet.
- **Tab** setter inn det første forslaget, og piltastene velger et annet. Er feltet tomt, står de siste søkene øverst. Esc tømmer feltet.

Linjen under feltet viser hvordan søket ble forstått. Du kan bruke navnene på kodene eller kodene selv, og alle egenskapene i filen. Tegnene er `=`, `!=`, `<`, `<=`, `>` og `>=`, og du kan også skrive «under» og «over». `*` står for hva som helst i en verdi. «og» binder sterkere enn «eller», og parenteser virker. Areal er i dekar hvis du ikke skriver m² eller ha, og lengde er i meter. `ikke skog` gir de andre flatene, og ikke grensene, for de har ingen arealtype. Treffene følger med når du endrer noe.

«Lag arbeidsliste» under treffene, eller **Ctrl+Enter**, gjør dem til en arbeidsliste, og går til det første. Så blar du deg gjennom:

- **Mellomrom** går til den neste, og **Shift+Mellomrom** til den forrige. Etter den siste kommer den første.
- **Z** godkjenner det du er på, eller fjerner godkjenningen. Kartet blir stående. Det er frivillig å bruke, og mellomrom hopper over det som er godkjent. Har du valgt flere flater i listen, gjelder det alle.
- Knappene i panelet gjør det samme. Der kan du også begynne på nytt.
- Under knappene står objektene i listen, med hake ved de godkjente. Klikk på et for å gå dit.

De godkjente merkes også i kartet: flater med tynn grønn skravur, punkter med en grønn hake ved siden av, og grenser i listen med en grønn strek. **Shift+Z** («Godkjente i kartet» under Arbeidsflyt) slår merkingen av og på. «Bare grenser» skjuler den.

«Jordbruksarealer» er et ferdig søk etter arealtype 21, 22 og 23. Knappen ligger i søket når feltet er tomt, og i fanen «Arbeidsliste» til du har laget en liste. Der lager den listen med en gang. Søket står under `arbeidsliste` i spesifikasjonen.

Listen går i striper fram og tilbake fra nord mot sør, og kan også ha grenser og punkter. Kartet beholder målestokken din så lenge flaten får plass og ikke blir for liten. Flaten er valgt når du kommer til den, så hurtigklassene virker med en gang, også når «Tegn om» er på. Tegneverktøyet du bruker er på til du trykker Esc. Listen følger søket: det som ikke passer lenger etter en endring, går ut, og det som begynner å passe, kommer inn.

ARDig husker hvor du er og hva du har godkjent til neste gang du åpner filen, eller filen du har lagret endringene i. Hvert søk har sin egen framdrift, så du kan bytte liste og komme tilbake. Det ligger i en liten fil ved siden av SOSI-filen, `dinfil.sos.ardig.json`. Ta den med når du flytter filen til en annen maskin, så fortsetter du der du slapp. Kan ARDig ikke skrive i mappen, ligger det i en egen mappe på maskinen.

«Skanning» tar deg over hele kartet, rute for rute:

- Zoom til målestokken du vil bruke, og trykk **R**. Rutene går i striper fra nord mot sør, og overlapper litt.
- **Mellomrom** merker ruten som sett og går til den neste, og **Shift+Mellomrom** går tilbake. Har du zoomet inn for å se nærmere på noe, går den neste ruten tilbake til målestokken du skanner i.
- Vil du bruke en annen målestokk videre, zoomer du og trykker R igjen. R uten å ha zoomet avslutter.

Oversikten i panelet viser hva du har sett og hvor du er, og et klikk i den flytter kartet. Steder uten flater hoppes over. ARDig husker også hva du har sett til neste gang.

### Kartlag

Visningene har hver sin tast på Ctrl og et tall:

| Tast | Viser og skjuler |
| --- | --- |
| **Ctrl+1** | Flybildet fra Norge i bilder i kartet |
| **Ctrl+2** (eller W) | «Sammenlign», med eldre og nyere flybilder. Q og E blar mellom dem |
| **Ctrl+3** | Kartet i 3D |
| **Ctrl+4** | Kartene du har lagt til med «WMS/WMTS …». Er det ingen, åpnes dialogen |
| **Ctrl+5** (eller Æ) | Street View på stedet under pekeren |

Under «Kartlag» kan du slå på flybilder fra Norge i bilder, og legge til egne lag å støtte deg til: datasett fra filer med «Legg til fil …», og kart fra andre tjenester med «WMS/WMTS …». Lagene er bare til å se på, og ARDig endrer dem aldri. SOSI-filen du redigerer, må oppgi EUREF89 UTM som koordinatsystem.

- **Filer:** GeoPackage, Shape, GeoJSON, GML, SOSI, GeoTIFF og andre formater QGIS kan lese. Har filen flere lag, velger du hvilke du vil ha. Lagene flyttes til koordinatsystemet i SOSI-filen din. Buer i SOSI-filer vises ikke.
- **Filen du jobber i** står i listen med filnavnet. Fjern haken, eller trykk **H**, for å skjule alt som er tegnet fra den. Mens den er skjult, kan du flytte kartet og se på de andre lagene, men ikke velge, endre eller godkjenne noe. Den vises alltid når du åpner en fil. Vil du bare ha bort fargene, bruker du «Bare grenser» (B).
- **Velge digitaliseringsfil:** Har du flere SOSI-filer i listen, velger du den du vil jobbe i, og trykker «Bruk som digitaliseringsfil». Filen du jobbet i, blir støttelag på plassen til den andre, og kartet blir stående der du er. Er det endringer som ikke er lagret, spør ARDig først. Bytter du tilbake til en fil ARDig har lagret siden du startet programmet, skriver Ctrl+S rett til den igjen. Andre formater enn SOSI kan bare være støttelag.
- **Av og på med tall:** Trykk **X**, og slå lagene av og på med **1 til 9**. Tallene følger rekkefølgen i listen, med det øverste laget som 1, og filen din er med. Mens modusen er på, står det et merke øverst midt i kartet, og en boks øverst til høyre viser hvilke lag som er på. Modusen slutter av seg selv når du trykker en annen tast eller klikker, og tasten eller klikket virker som vanlig. Da setter tallene klassen igjen. X eller Esc avslutter også. Zooming med hjulet og panorering med midtknappen avslutter ikke.
- **Rekkefølge:** Listen viser det øverste laget først. Dra et lag over filen din for å vise det oppå flatene, og under for å vise det bak. Grensene dine ligger alltid øverst.
- **Dekkevne:** Velg et lag i listen, og dra i «Dekkevne for laget». «Dekkevne for flatene» gjelder når noe ligger under dem.
- **Stil:** «Stil …» åpner symbolene fra QGIS, der du for eksempel kan gi hver verdi sin egen farge. Har laget en stil fra QGIS, i en `.qml`-fil ved siden av eller i GeoPackage-filen, brukes den.
- **Under pekeren:** Boksen nede til venstre viser hva lagene fra filer sier der pekeren er. Kodene for AR5 vises med navn. **I** slår boksen av og på.
- **L** skjuler alle lagene du har lagt til, og viser dem igjen.

ARDig husker lagene, rekkefølgen og stilen til neste gang. Dialogen for WMS og WMTS kommer fra QGIS, og viser tilkoblingene du har lagret i standardprofilen der. Kartene fra Kartverket finner du på `https://cache.kartverket.no/v1/wmts/1.0.0/WMTSCapabilities.xml`.

«Norge i bilder» krever en GeoID-bruker med tilgang. Slå på kartet, og skriv inn GeoID og passord i vinduet som kommer opp. ARDig henter et token som varer i ett døgn, og fornyer det selv. Velger du «Husk innloggingen», lagres passordet kryptert i QGIS, som kan spørre om hovedpassordet sitt. Knappen «GeoID …» bytter eller glemmer innloggingen.

### Flybilder fra andre år

«Sammenlign» viser et flybilde fra et annet år, fra starten til venstre for kartet, på samme sted og i samme målestokk. Grensene er gule, og et kors viser hvor pekeren er i kartet. Du tegner bare i kartet, men kan dra og zoome i begge. Bildene er prosjektene i Norge i bilder, med samme innlogging som bakgrunnskartet:

- **W** viser og skjuler bildet, **Q** går til et eldre og **E** til et nyere. Du kan også velge fra listen over bildet.
- Listen har prosjektene som dekker midten av kartet, med fotodato, uten satellittbilder og infrarøde bilder. Først vises bildet før det nyeste. Dekker ikke bildet du valgte stedet du går til, vises det som er nærmest i tid.
- «Bruk fotodatoen» setter datoen til bildet under «Registrering». Et prosjekt har bare én dato i listen, også når det er fløyet over flere dager.

### Street View

**Ctrl+5** (eller Æ) åpner Google Street View i nettleseren på stedet under pekeren. Knappen «Street View» på linjen for visning venter på et klikk i kartet i stedet, og Esc eller høyreklikk avbryter. Det du tegner, blir stående.

Det trengs ingen konto eller nøkkel. Google får koordinaten til stedet. Bildene finnes stort sett bare langs veier, og viser stedet slik det var da de ble tatt.

### Kartet i 3D

Knappen «3D» på linjen for visning viser kartet i 3D, fra starten til venstre. **Ctrl+3** gjør det samme. Flybildet, flatene og grensene ligger over terrenget slik de vises i kartet, og endringer du gjør, kommer med. Det er det samme stedet i begge, og et kors viser hvor pekeren er i den andre. Signaturer, arealtall og fritekster vises bare i kartet.

- **Dra** for å flytte, og rull for å zoome. **Høyreklikk og dra** for å snu og vippe. Pilen øverst til høyre ser mot nord igjen.
- **Klikk** på en flate eller en grense for å velge den. Du endrer klassen og egenskapene som ellers, men tegner bare i kartet.
- **«Terreng»** er bakken, og **«Overflate»** har også trær og bygninger. «Høyde ×2» og de andre valgene overdriver høydene.

Høydene kommer fra den nasjonale høydemodellen til Kartverket, som er åpen og ikke krever innlogging. De hentes for stedet du ser på, og på nytt når du har flyttet deg et stykke. Er området større enn 800 meter, blir det lengre enn én meter mellom høydene. Filen må oppgi EUREF89 UTM 32, 33 eller 35. Skjermkortet må ha OpenGL 2.1. 3D og «Sammenlign» kan være oppe samtidig. Fra starten ligger flybildet øverst og 3D under, og du kan dra i streken mellom dem.

Kartet, flybildene og 3D kan bytte plass. Når mer enn én av dem er oppe, har hver en overskrift. Dra den over på en annen visning, så bytter de to plass. De tre prikkene i overskriften har det samme valget. Plassene og størrelsene står stille, og ARDig husker hvem som lå hvor. «Standardoppsett» under «Paneler» legger kartet til høyre igjen.

### Lagring

**Ctrl+S** lagrer. Den første gangen velger du navnet på en ny fil, og etter det skriver ARDig rett til den. «Lagre som» (**Ctrl+Shift+S**) lagrer med et annet navn. Filen du åpnet blir aldri overskrevet. Har et annet program endret den nye filen siden sist, spør ARDig hvor du vil lagre.

Krysset ved siden av filnavnet (**Ctrl+W**) lukker filen uten å avslutte ARDig. Er det endringer som ikke er lagret, spør ARDig først om du vil lagre dem.

Endringer som ikke er lagret, blir kopiert til en egen mappe noen sekunder etter hver endring: `~/.local/share/ardig/sikkerhetskopier` på Linux, og `%LOCALAPPDATA%\ardig\sikkerhetskopier` på Windows. Krasjer programmet, spør ARDig neste gang om du vil hente dem fram. Kopien slettes når du lagrer, angrer alt eller lukker uten å lagre.

Går noe galt i en funksjon, tar ARDig kopien med en gang, viser en melding og fortsetter. Feilen skrives i loggen.

### Loggen

ARDig lager en ny logg hver gang programmet starter, i mappen `logg` ved siden av sikkerhetskopiene. «Vis loggene» i modulen «Innstillinger» åpner mappen. De siste 30 beholdes. Loggen har:

- **Hva du gjorde:** funksjoner, verktøy, klikk i kartet, hva som ble valgt og endret, og meldingene ARDig ga.
- **Hva som gikk galt:** feil i ARDig, feil og advarsler fra Qt, QGIS og GDAL, nettfeil, hvor mye minne ARDig bruker, og hvor i koden programmet sto når det krasjet eller hang i mer enn 20 sekunder. Ved harde krasj står også bibliotekene og funksjonene i C++, i tråden som feilet. Stanser Qt programmet på Windows, står bare meldingen fra Qt der.
- **Hva kartet gjorde:** lagene som vises med kilden deres, hver gang det tegnes og hvor lang tid det tok.
- **Hvordan det sluttet:** siste linje sier om ARDig ble avsluttet riktig, krasjet eller ble stanset utenfra. Linjen for en ARDig som ble borte, skrives neste gang programmet starter.

**F12** noterer en feil eller mangel mens du jobber, og notatet står rett etter det du nettopp gjorde. Har ARDig krasjet, spør det neste gang hva du gjorde rett før.

Loggen blir på maskinen din. Den har filnavn, nummeret på objekter og teksten i meldingene, men ikke koordinater fra klikkene. Passord og token i adresser blir fjernet fra det ARDig og QGIS skriver. Se likevel gjennom den før du deler den.

## Kommandolinjen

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
- **Bare det som endres kontrolleres.** En flytting tolker bare de berørte gruppene på nytt, og en flate som var gyldig kontrolleres bare rundt punktet. Kjør `check` når filen åpnes, så er alle flatene kontrollert på forhånd. Kartvinduet kaller også `gc.freeze()` da, ellers kan Pythons minneopprydding gi korte stopp i store filer.

### Moduler i kartvinduet

Raden til venstre har en knapp for hver modul. Et klikk viser funksjonene og panelene i den. Knappene i panelene og hurtigtastene gjør det samme.

| Modul | Innhold | Kode |
| --- | --- | --- |
| Filer | Åpne, lagre, sikkerhetskopi og fremdrift | [gui/files](src/ardig/gui/files) |
| Redigering | Tegneverktøy, egenskaper, hurtigklasser og registrering | [gui/editing](src/ardig/gui/editing) |
| Topologi | Flatedanning, og feil i geometrien og flatene | [gui/topology](src/ardig/gui/topology) |
| Kontroll | Merknader på egenskaper og verdier | [gui/control](src/ardig/gui/control) |
| Arbeidsflyt | Søk, arbeidsliste og skanning | [gui/workflow](src/ardig/gui/workflow) |
| Visning | Hvordan filen vises, tegnforklaring og zoom | [gui/view](src/ardig/gui/view) |
| Visualisering | Kartlag, flybilder, 3D og Street View | [gui/visualisation](src/ardig/gui/visualisation) |
| Innstillinger | Paneler, hurtigtaster, utseende og pluginer | [gui/settings](src/ardig/gui/settings) |

- **[Arbeidsflaten](src/ardig/gui/workspace.py)** har filen som er åpen, kartet og det som er valgt. Modulene kjenner den, men ikke hverandre.
- **[Module](src/ardig/gui/module.py)** er formen en modul har. Den melder inn funksjoner med ikon og hurtigtast, og paneler, og får vite når en fil åpnes, endres eller lukkes.
- **[Vinduet](src/ardig/gui/window.py)** setter modulene sammen, og bestemmer hvor panelene ligger.
- **[test_modules.py](tests/test_modules.py)** sier hvilken modul hver fil hører til, og stopper avhengigheter på tvers.

En ny modul legges til i `self.modules` i vinduet, og panelene får plass i `PLACES`. Da kommer den også i raden til venstre.

## Kontrollregler

`kontroll` kan også prøve objektene mot en spesifikasjon i YAML:

```
ardig-sosi kontroll dinfil.sos --spesifikasjon fkb-ar5
```

[fkb-ar5](src/ardig/specs/fkb-ar5.yaml) følger med. Den har de 106 lovlige kombinasjonene av arealtype, treslag, skogbonitet og grunnforhold i FKB-AR5 5.0.1 og 5.1, og minstearealene i AR5-instruksen fra 2019. Du kan også oppgi stien til din egen YAML-fil:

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
    hurtigklasser:       # klassene på tastene 1 til 9 i kartvinduet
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

Minstearealene er veiledende, så en flate under grensen blir vist som et funn og ikke som et regelbrudd. Samferdsel, ferskvann og hav har en grense på 0,5 daa, men flater fra offisielle data skal normalt beholdes. ARDig kjenner dem på opphavet `samf` eller `vann`. En flate som ligger inni samme arealtype, og bare skiller seg ut med bonitet, treslag eller grunnforhold, har egne grenser. Grensene som avhenger av om området er lite produktivt eller ligger i fjellet, er ikke med.

`endre` gir egenskaper nye verdier, på ett eller flere objekter. Alle verdiene settes samlet, og bryter resultatet en regel, blir ingen fil skrevet:

```
ardig-sosi endre dinfil.sos ny.sos --objekt 5 --sett ARTYPE=23 ARTRESLAG=39 --spesifikasjon fkb-ar5
```

`del` deler en flate langs en linje. Linjen må gå fra grense til grense, og punktene oppgis som nord og øst:

```
ardig-sosi del dinfil.sos ny.sos --flate 5 --linje 6600030 99990 6600030 100110 --spesifikasjon fkb-ar5
```

- Kurvene linjen treffer deles der, og naboflatene viser til begge delene. Øyer følger med den delen de ligger i.
- Krysser linjen flaten flere steder, kan den bli til mer enn to deler.
- Den nye flaten får alle egenskapene til den gamle, men ikke `IDENT`. Det samme gjelder den nye delen av en delt kurve.
- Den nye grensen får egenskapene under `ny_grense` i spesifikasjonen. Uten spesifikasjon kopieres de fra en av grensene rundt flaten.
- Krysningspunktet avrundes til enheten i filen, så en grense kan flyttes med opptil én enhet der den deles.

For FKB-AR5 kopieres datoene og opphavet til den nye grensen fra flaten. Datoene blir likevel fotodatoen når du oppgir den.

Med `--fotodato 20250614` får det du endrer denne datoen i egenskapene under `fotodato` i spesifikasjonen. For FKB-AR5 er det `DATAFANGSTDATO` og `VERIFISERINGSDATO`. Datoen settes på:

- den nye delen av en grense som har fått et punkt flyttet, eller er tegnet om. Grensen deles der den nye linjen skiller lag med den gamle, og resten beholder dato, opphav, kvalitet og `IDENT`. Kurver som bare er kortet inn eller forlenget, beholder datoen
- objektet som har fått nye egenskaper
- den nye grensen og alle delene når en flate deles
- flaten som blir igjen når to slås sammen
- en ny flate inni en annen og grensen rundt den, men ikke flaten rundt

Den nye delen får også egenskapene under `tegnet_paa_nytt` i spesifikasjonen, som for FKB-AR5 er målemetoden `dig`, nøyaktighet 200 og synbarhet 0. Nye deler som ligger inntil hverandre og er like, slås sammen. En kurve med høyder kan ikke deles, så der gjelder verdiene hele kurven. Er ingenting valgt, deles ikke grensen.

Naboflater og andre grenser beholder datoene sine, og et objekt som mangler en av egenskapene får den ikke lagt til.

`slå-sammen` lar flaten ta over en naboflate. Flaten etter `--med` og alle grensene mellom de to fjernes:

```
ardig-sosi slå-sammen dinfil.sos ny.sos --flate 5 --med 6
```

Punktene der den felles grensen møtte de andre grensene blir stående, så grensene rundt er urørt.

`tegn-om` bytter ut en del av grensen med en ny linje, tegnet over den gamle. Linjen må krysse eller berøre grensen minst to steder:

```
ardig-sosi tegn-om dinfil.sos ny.sos --linje 6600030 100102 6600050 100120 6600100 100100
```

- Grensen byttes ut mellom det første og det siste stedet linjen møter den. Det av linjen som stikker utenfor, klippes bort.
- Finnes det flere veier langs grensene mellom de to stedene, byttes den som ligger nærmest linjen. Ligger begge stedene på samme kurve, er det alltid den.
- Linjen kan gå forbi punkter der flere grenser møtes. De andre grensene der blir kortet inn hvis linjen krysser dem, og ellers forlenget til linjen.
- Kurvene beholder serienumrene og egenskapene sine, og flatene viser til de samme kurvene.
- Linjen kan ikke gå forbi en hel flate. Slå den sammen med naboen først.
- Et representasjonspunkt som havner utenfor flaten sin, blir flyttet inn i den.

`ny-flate` lager en ny flate over dem som finnes. Punktene er hjørnene i den nye flaten, og linjen lukkes av seg selv:

```
ardig-sosi ny-flate dinfil.sos ny.sos --linje 6600020 100020 6600020 100040 6600040 100040 --spesifikasjon fkb-ar5
```

- Linjen kan gå over flere flater. Hver av dem deles, og grensene mellom dem fjernes innenfor linjen. Er noe igjen på flere sider av den nye flaten, blir den største delen den gamle flaten, og de andre nye flater.
- Flater som ligger helt innenfor linjen er urørt, og blir øyer i den nye flaten.
- Det som stikker utenfor alle flatene blir ikke med.
- Den nye flaten får egenskapene til flaten den tar mest av, men uten `IDENT`.

`dann-flater` lager flater av grensene og punktene i en fil uten flater, og `fjern-flater` gjør det motsatte:

```
ardig-sosi dann-flater uten.sos med.sos
ardig-sosi fjern-flater med.sos uten.sos
```

- Et punkt blir en flate når det er alene i området og har `ARTYPE`. Serienummeret og egenskapene er de samme.
- Flater som finnes fra før, beholdes. Områdene som ikke kan bli flater, blir listet opp med koordinater.

`ny-grense`, `nytt-punkt`, `flytt-punkt` og `slett` endrer data uten flater. En ny grense får også egenskapene under `uten_flate` i `ny_grense`, og et nytt punkt får dem under `nytt_punkt`:

```yaml
ny_grense:
  egenskaper: {OBJTYPE: ArealressursGrense}
  uten_flate: {OPPHAV: nibio}
nytt_punkt: {OBJTYPE: ArealressursFlate, OPPHAV: nibio}
```

`--registrering` setter faste verdier på de samme objektene som fotodatoen:

```
ardig-sosi flytt dinfil.sos ny.sos --kurve 1 --punkt 3 --til 6600060 100090 --spesifikasjon fkb-ar5 --fotodato 20250614 --registrering OPPHAV=komm
```

Egenskapene står under `registrering` i spesifikasjonen, og verdiene de kan ha står under `koder`. For FKB-AR5 er det `OPPHAV` og `KLASSIFISERINGSMETODE`, med kodene fra [kodelistene i Geonorge](https://register.geonorge.no/sosi-kodelister/fkb/ar5/5.0). Grenser har ikke klassifiseringsmetode.

## Pluginer

En plugin er en Python-modul med funksjonen `register(registry)`. Den kan legge til:

- **Verktøy** som endrer dokumentet. Hvert verktøy blir en egen kommando.
- **Kontroller** som ser på ett objekt om gangen, for eksempel arealet til en flate.
- **Regeltyper** og **spesifikasjoner** i YAML.

I kartvinduet ligger verktøyene under «Plugin» i modulen «Innstillinger». «Legg til plugin …» laster en Python-fil, og husker den til neste gang. ARDig lager et skjema av parameterne til verktøyet. Med `pick` kan en verdi hentes ved å klikke i kartet:

| `pick` | Brukeren klikker på | `count` | Verdien |
| --- | --- | --- | --- |
| `flate` | en flate | 1 | serienummeret |
| `kurve` | en grense | 1 | serienummeret |
| `sted` | et sted | 2 | nord og øst |
| `linje` | punktene på en linje | `None` | nord og øst for hvert punkt |
| `ny grense` | en ny linje over den gamle grensen | `None` | nord og øst for hvert punkt |

Sted og linje festes til punkt på grensene like ved. Med `ny grense` festes bare endene, og endringen vises for hvert klikk. Skjemaet er åpent etter kjøringen, så verktøyet kan brukes på neste objekt. Du kan angre som ellers, og gi verktøyet en egen hurtigtast. Når du starter vinduet med `--plugin FIL`, blir filen bare lastet den ene gangen.

ARDig kontrollerer det et verktøy har endret. Feil i geometrien blir alltid avvist, regelbrudd blir avvist når en spesifikasjon er valgt, og funn fra kontroller blir bare vist. `flytt`, `endre`, `del`, `slå-sammen`, `tegn-om`, `ny-flate` og verktøyene for data uten flater er selv laget med dette API-et, se [builtin.py](src/ardig/builtin.py).

[Eksempelet](examples/ardig-smaflater/ardig_smaflater.py) har én kontroll og ett verktøy. Prøv det uten å installere det:

```
ardig-sosi --plugin examples/ardig-smaflater/ardig_smaflater.py pluginer
ardig-sosi --plugin examples/ardig-smaflater/ardig_smaflater.py kontroll dinfil.sos
```

### Beta: følge kanten i flybildet

[ardig_kantfolging.py](examples/ardig-kantfolging/ardig_kantfolging.py) er en beta av en linje som legger seg langs den synlige kanten i flybildet. Den leser bildet rett fra bakgrunnskartet som er på, enten det er WMS eller WMTS, og lagrer eller sender det ikke. Metoden bruker ingen KI-modell. Legg til filen under «Pluginer», og slå på et flybilde:

- **Tegn om grensen langs kanten i bildet:** Klikk på grensen der den nye delen skal begynne, så langs kanten, og til slutt på grensen igjen. Etter hvert klikk vises den nye linjen blå og den gamle rød. Høyreklikk eller Enter bruker den, og Backspace fjerner det siste punktet. Er det ingen tydelig fargeforskjell der, blir linjen rett.
- **Tell klikk for grensene i kartutsnittet:** Endrer ingenting. Verktøyet regner ut hvor mange klikk grensene i utsnittet krever med rette linjer og med kantfølging, når linjen skal ligge innenfor 2 m. Resultatet er delt etter arealtypene på hver side.

Kanten av en skygge er ofte tydeligere enn kanten av skogen, så der må linjen kontrolleres.

Installerte pakker blir funnet automatisk gjennom inngangspunktet `ardig.extensions`, slik eksempelet gjør i [pyproject.toml](examples/ardig-smaflater/pyproject.toml). Pluginer er vanlig Python-kode med samme tilgang til maskinen som ARDig, så bruk bare dem du stoler på.

## Begrensninger

- Kartvinduet kan flytte punkt, tegne om grenser, lage nye flater, dele og slå sammen flater, og endre egenskapene til én flate om gangen. Nye kontroller og funn fra pluginer vises når noe endres, men ikke som omriss i kartet.
- Egenskapene til en grense, for eksempel avgrensningstypen, kan ikke endres i kartvinduet, bare med `endre`.
- Bare `.KURVE` og `.LINJE` kan redigeres. Buer og andre kurvetyper gir en feilmelding.
- Kurver med høyder (`..NØH`) kan ikke deles eller tegnes om.
- `endre` kan bare gi ny verdi til egenskaper som finnes på objektet og har én verdi.
- Koordinater må være heltall, og `ENHET` må stå i filhodet.
- Samme koordinat regnes som samme sted, også når kurvene hører til ulike temaer.

## Tester

```
pip install -e ".[test]"
pytest
```

Testene av kartvinduet hoppes over uten QGIS. Med GDAL installert leser en av testene også resultatet med FYBA, Kartverkets eget SOSI-bibliotek. Testdataene er syntetiske.

GitHub kjører testene for hver pull request, på Linux og Windows, med QGIS 3.44 og 4.4. På Linux kjøres de også med QGIS 3.34, som er den eldste versjonen ARDig støtter.

Lisensbelagte geodata, som AR5, skal ikke legges i dette repoet.
