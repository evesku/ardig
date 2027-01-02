# Tegne og endre

Grenser, flater og punkter. Tastene står samlet i [hurtigtastene](hurtigtaster.md).

## Tegn om

«Tegn om» bytter ut en del av grensen. Tegn den nye linjen rett over den gamle: klikk ved siden av grensen eller på den, klikk ut linjen, og høyreklikk der den skal slutte. Dobbeltklikk og Enter virker også. Delen mellom det første og det siste stedet linjen møter grensen blir byttet ut, og det som stikker utenfor klippes bort. Kartet viser den nye grensen med hel strek og den som forsvinner med stiplet rød. Linjen kan gå forbi punkter der flere grenser møtes, og de andre grensene blir da kortet inn eller forlenget til den. Hele linjen er rød når den krysser en grense den ikke kan. Panelet viser det nye arealet av flatene. Backspace fjerner det siste punktet. Verktøyet er på til du trykker Esc, så du kan rette flere grenser etter hverandre.

Med «Tegn om» kan du også **forlenge en grense**. Klikk på en løs ende, klikk ut fortsettelsen, og høyreklikk der den skal slutte. Det er fortsatt den samme grensen, med de samme egenskapene og datoene, også når du har valgt noe under «Registrering». Møter linjen en annen grense, slutter den der og får knutepunkt. Går linjen tilbake til grensen den startet på, tegnes den om som ellers. Grensen rundt en flate har ingen løs ende.

## Funksjoner i par

Det du kan gjøre i «Redigering», kan du også gjøre motsatt vei. De to står ved siden av hverandre, skilt fra resten med en strek, og ikonene ligner: det ene har pluss og det andre minus, eller pilene går fra og mot hverandre.

| Funksjon | Motsatt | Hvor |
| --- | --- | --- |
| «Dann flate» | «Fjern flate» | Topologi |
| «Dann flater» | «Fjern flater» (samme knapp) | Topologi |
| «Knytt sammen ender» | «Løsne ender» | Redigering |
| «Sett knutepunkt» | «Fjern knutepunkt» | Redigering |
| «Del flate» | «Slå sammen flater» | Redigering |
| «Splitt grense» | «Slå sammen grenser» | Redigering |
| «Legg til knekkpunkt» | «Fjern knekkpunkt» | Redigering |
| «Ny grense» | «Slett grense» | Redigering |
| «Nytt punkt» | «Slett punkt» | Redigering |

«Ny flate» reverseres med «Slå sammen flater». «Tegn om» og endring av egenskaper angres med **Ctrl+Z**.

## Knekkpunkt

«Legg til knekkpunkt» setter inn et punkt på en grense. Pek på grensen, så viser en ring hvor det kommer, og klikk. Flatene på begge sider følger med. Etterpå kan du velge grensen og dra i punktet. En grense med høyder kan ikke få nye punkt ennå.

## Fjern knekkpunkt

«Fjern knekkpunkt» (**Shift+N**) tar bort ett punkt på en grense. Pek på punktet, så blir det markert rødt. Den nye linjen vises med hel strek, den som forsvinner stiplet rød, og panelet viser arealet flatene får. Klikk for å fjerne det. Flatene på begge sider følger med. Verktøyet er på til du trykker Esc, og **Ctrl+Z** angrer. Du trenger ikke å velge grensen først.

- Møtes to grenser ende mot ende i punktet, fjernes det, og skjøten flyttes til nabopunktet.
- Møtes tre eller flere grenser der, kan punktet ikke fjernes. Flytt knutepunktet eller bruk «Tegn om».
- Punktet blir også stående når den nye linjen ville krysset en grense eller ødelagt en flate, og når grensen ville fått for få punkter.

Fjernes punktet mens noe under «Registrering» er valgt, gjelder verdiene bare den nye delen av grensen, som ved flytting.

## Splitt grense

«Splitt grense» (**Shift+D**) deler en grense i to. Pek på grensen, så viser en ring hvor den deles, med den ene delen heltrukken og den andre stiplet. Klikk for å dele den. Begge delene får de samme egenskapene, den første beholder IDENT, og flatene på begge sider er de samme. Nær et punkt på grensen deles den i punktet. Ellers settes det inn et nytt punkt på linjen. Verktøyet er på til du trykker Esc, og **Ctrl+Z** angrer.

En grense kan ikke deles der den allerede slutter, og en grense med høyder kan ikke deles ennå.

**Alt+klikk** deler uten knutepunkt, så de to endene kan flyttes hver for seg. Velg den ene delen og dra i enden, så blir den andre liggende. «Fjern knekkpunkt» på en slik ende korter inn bare den linjen. Alt+klikk virker også der to grenser allerede møtes ende mot ende, og løsner dem fra hverandre. Endene merkes som lovlige løse ender (`KP` 999), så «Topologi» melder dem ikke. Slipper du en løs ende på en annen grense, får den knutepunkt igjen. Grensen rundt en flate kan ikke deles slik, for da ville flaten blitt åpen.

## Slå sammen og løsne grenser

«Slå sammen grenser» gjør to grenser som møtes ende mot ende, om til én. Pek på skjøten og klikk. Grensene må ha de samme egenskapene og gå rundt de samme flatene, og grenser med høyder eller kommentarer kan ikke slås sammen ennå. Grensen med IDENT beholder objektet.

«Løsne ender» i modulen «Redigering» gjør det samme som Alt+klikk på en skjøt: klikk der to grenser møtes, så kan endene flyttes hver for seg.

## Sett og fjern knutepunkt

Et knutepunkt er der to eller flere grenseender møtes. Når punktene vises i kartet, er knutepunktene mørke, runde prikker, og de andre punktene små, hvite firkanter. En lovlig løs ende er ikke et knutepunkt.

«Sett knutepunkt» brukes der to grenser ligger over hverandre uten å være delt. Pek på krysset, så viser en ring hvor knutepunktet kommer, og klikk. Begge grensene deles der, med de samme egenskapene som før. Det virker også der en grense ender midt på en annen. En grense med høyder kan ikke deles ennå.

«Fjern knutepunkt» gjør det motsatte. Klikk på knutepunktet, så slås grensene sammen tvers over det, og de krysser hverandre uten å være delt. Møtes tre grenser der, slås de to som går rettest fram sammen. Grensene som slås sammen, må ha de samme egenskapene og gå rundt de samme flatene. Derfor kan du ikke fjerne et knutepunkt der dannede flater møtes. Møtes bare to grenser ende mot ende, bruker du «Slå sammen grenser».

## Deling av verktøylinjen

Verktøylinjen til modulen «Redigering», og menyen den har, er delt etter hva filen må ha:

- **Alle filer:** virker både med og uten flater, som «Tegn om», «Splitt grense», «Legg til knekkpunkt», kopiering og klasser.
- **Krever flater:** «Del flate», «Slå sammen flater» og «Ny flate».
- **Uten flater:** «Ny grense», «Nytt punkt», «Slett grense» og «Slett punkt», der flatene ikke er dannet.

En del som ikke gjelder filen du har åpen, vises ikke i verktøylinjen.

## Del flate, ny flate og slå sammen

«Del flate» deler flaten du tegner en linje over. Du trenger ikke å velge den først. Klikk ut linjen fra grense til grense, og høyreklikk der den skal slutte. Dobbeltklikk og Enter virker også. Linjen festes til grensen når du klikker like ved den, og du kan også begynne og slutte utenfor flaten. Går linjen over flere flater, deles den som har mest av linjen. Linjen er stiplet til den deler flaten, og da viser panelet arealet av delene. Backspace fjerner det siste punktet. Den største delen beholder objektet, og den minste er den nye flaten.

«Ny flate» lager en flate over dem som finnes, for eksempel et tun på et jorde eller et byggefelt over både jorde og skog. Klikk ut hjørnene, og avslutt med høyreklikk, dobbeltklikk eller Enter. Linjen lukkes av seg selv, og festes til grenser du klikker like ved. Panelet viser arealet av den nye flaten, og hva som er igjen av de andre. Flater som ligger helt innenfor linjen er urørt, og du kan slå dem sammen med den nye etterpå. Skal den nye flaten følge en grense som finnes, bruker du «Del flate».

Begge verktøyene er på til du trykker Esc, så du kan tegne flere flater etter hverandre. Du kan gi de nye flatene klasse på to måter:

- **Klassen først:** Trykk Alt+1 til Alt+9, C eller V før eller mens du tegner. Alle flatene du tegner etterpå får klassen, til du velger en annen, trykker samme tast igjen eller avslutter verktøyet. Klassen står nederst til høyre i vinduet, og minstearealet vurderes etter den mens du tegner.
- **Klassen etterpå:** Den nye flaten er valgt, så tastene gjelder bare den. Uten en klasse får den egenskapene til flaten den tar mest av.

Er flere flater valgt, slår **«Slå sammen flater»** dem sammen med en gang, i ett steg. De må henge sammen, og den nye flaten får egenskapene til den du valgte først. Ellers utvider verktøyet en flate med en naboflate. Den valgte flaten utvides, eller den under pekeren når ingen er valgt eller pekeren er over en flate som ikke er nabo. Pek på naboen for å se det nye arealet, og klikk for å slå sammen. Flaten beholder egenskapene sine, og naboen og den felles grensen fjernes. Esc avbryter.

**Lange linjer.** Linjen følger pekeren like raskt uansett hvor lang den er. Er det mye å kontrollere, kommer fargen, arealene og meldingene først når pekeren hviler et øyeblikk. Klikk og godta som vanlig.

## Foreslå videre

**Foreslå videre.** Forslagene er på fra start, og slås av og på med knappen «Foreslå videre» eller **Shift+G**. Knappen står øverst i verktøylinjen til «Redigering», ved «Angre» og «Gjør om», eller i menyen til modulen. Knappen er markert når forslagene er på. Ha et flybilde eller en av høydemodellene på. Forslagene leser det øverste av dem. Når du tegner med «Ny grense», «Del flate», «Ny flate» eller «Tegn om», vises et gult, stiplet forslag til hvordan linjen går videre langs kanten i bildet, fra det andre punktet. Tasten over Tab (**|**) godtar det, og neste forslag kommer derfra. Vises det flere forslag, velger **Tab** det neste. Det valgte er tykkest og har tasten i enden, og det gule er valgt først. Du kan velge andre taster til «Godta forslag» og «Neste forslag» i «Hurtigtaster». Passer det ikke, klikker du selv, og forslaget regnes på nytt fra punktet ditt. Går det nye samme vei som det du lot være å godta, vises det ikke, men det kommer igjen etter neste klikk hvis kanten fortsatt er tydelig. Backspace tar bort et godtatt forslag i ett. Passer ingen av forslagene, gir **Q** nye: ARDig regner dem ut på andre måter, blant annet fra et kortere stykke av linjen din og med utydelige kanter, og viser bare de du ikke har sett her. De er ofte mer usikre enn de første. Finnes det ikke flere, vises de første igjen. Mens «Sammenlign» vises, blar Q i flybildene i stedet. Ved et veiskille, som en avkjøring, vises to forslag når ARDig finner begge veiene: det gule holder mest rett fram, og det blå svinger. Finner ARDig bare den ene veien, vises bare den gule, og i skyggerelieff og med forslag fra bildemodellen finnes det ikke noe blått. ARDig ser på de siste 30 meterne av linjen hvordan det ser ut på hver side, og følger skillet mellom de to videre, også gjennom svinger. Ligger linjen din litt til siden for kanten, holder forslaget samme avstand. Forslaget går høyst rundt 60 meter, glattes så småhakk forsvinner, så skarpe hjørner kan bli litt avrundet, og stopper der kanten blir utydelig, der flybildet mangler, og der det møter en grense (ikke i «Tegn om»). En grense som går ved siden av, som på andre siden av en grøft, stopper det ikke. Glir forslaget over mot den, kuttes det før det skjer. Møter linjen en grense i en veldig spiss vinkel, kan det hende at du må klikke på grensen selv. Finner ARDig ingenting rett fram, for eksempel fordi grensen svinger skarpt, leter den én gang til på skrå til begge sider. Disse forslagene bommer oftere enn de andre, så se over dem før du godtar. I skyggerelieff letes det ikke til siden. Gir verken bildet eller det lærte noe, og linjen din har gått de siste 8 meterne parallelt med en grense 0,5 til 3 meter unna, foreslår ARDig å gå 8 meter videre langs den med samme avstand. Det forslaget er gult som de andre, men kommer fra nabogrensen og ikke fra bildet, så se over det før du godtar. I «Tegn om» følges ingen nabogrense. I enden av en vei stopper forslaget først, og det neste går rundt enden og tilbake på den andre siden. Det samme gjelder andre krappe svinger, som i et veikryss eller rundt en smal tange. Fortsetter veien bak en skygge, kan forslaget en sjelden gang snu der, og da klikker du selv videre. Flybildet rundt enden av forslaget hentes på forhånd, så det neste som regel kommer med en gang. Det virker best langs veier, vann og jorder. I skog og myr er kanten ofte utydelig, og da blir forslaget oransje eller uteblir. Punktene settes slik de vanligvis er satt i grensene innen 500 m: ARDig måler avstanden mellom punktene og knekken i dem da filen ble åpnet. Har filen for få grenser, settes så få punkt som mulig. Der forslaget går i skygge, leser ARDig også en kopi av flybildet der skyggene er lyset opp, og bruker det forslaget når det kommer omtrent like langt eller lenger. Kartet ser ut som før. Metoden bruker ingen KI-modell, så dype eller urolige skygger kan fortsatt lure den. I skyggerelieffet fra høydemodellene ser ARDig også på hvor ujevn overflaten er, fordi skog, åker og vei ofte har samme gråtone der. Bildemodellen brukes ikke der.

**Logg over forslagene.** Når du bruker en linje der ARDig har prøvd å foreslå noe, skrives det til filen `forslag.jsonl`: linjen slik den ble, slutten av linjen der hvert forsøk ble gjort, alle forslagene med farge, hvilket du godtok, og hvilket kartlag som lå på. Bilder, passord og token lagres ikke, og ingenting sendes ut. Filen ligger i `%LOCALAPPDATA%\ardig\forslag` på Windows og `~/.local/share/ardig/forslag` på Linux. Den inneholder koordinater fra grensene dine, så del den bare med noen som kan få se dem. Du kan slette den når du vil. Ingenting logges når forslagene er slått av, eller når du avbryter linjen. Loggen brukes til å [prøve andre verdier](../utvikling/testing.md#måle-forslagene).

**Bildemodellen.** Der fargene ikke gir noe forslag, leter en liten KI-modell, DINOv2 small fra Meta (24 MB, lisens Apache 2.0). Forslagene fra den er gule som de andre. Du får flere forslag, men også noen flere som bommer, og i skog og myr hjelper den lite. Forslagene fra modellen kan komme litt senere, vanligvis under et halvt sekund. Mangler modellen på maskinen, spør ARDig om å hente den fra huggingface.co når du slår på «Foreslå videre» med en åpen fil. Den går på din egen maskin, og ingen bilder eller data sendes ut. Den trenger Python-pakken onnxruntime, som ikke følger med QGIS. På Windows åpner du «OSGeo4W Shell» og kjører `python -m pip install --user onnxruntime`. På Linux installerer du pakken for systemet, for eksempel `python-onnxruntime-cpu` på Arch. Uten modellen virker forslagene ellers som før.

**Utydelige kanter.** Gir verken fargene, modellen, det lærte eller nabogrensen noe, foreslår ARDig også der kanten er utydelig, som i overganger mellom myr og skog. Disse forslagene er **oransje** og godtas som de andre. Vent deg flere bom enn ellers, så se over dem.

**Lærte forslag.** Når ARDig har lært nok av linjene du har tegnet, vises også et **rosa** forslag fra det lærte, ved siden av det gule og det blå. Velg det med **Tab** og godta det som de andre. Går det nesten samme vei som et av de andre, vises bare det andre. ARDig lærer av det du tegner mens «Foreslå videre» er på og et flybilde vises, også der det ikke kom noe forslag, og uansett hvilket forslag du velger. Det må være tegnet minst 25 linjer med omtrent 800 steder før det rosa kommer. Siden trenes det på nytt i bakgrunnen for hver femte linje, og det nye brukes bare når det ikke er dårligere enn det forrige. De rosa forslagene er ofte kortere enn de vanlige, og i skarpe svinger bommer de fortsatt ofte. Det som er lært, ligger i mappen `laering` ved siden av `forslag.jsonl`. Det er tall om farger og kanter, uten bilder og koordinater, og ingenting sendes ut. Slett mappen for å begynne på nytt.

**Taster til venstre hånd.** Mens du tegner, setter **1** et punkt der pekeren er, og **2** tar bort det siste punktet eller forslaget. Har du ikke begynt på en linje, angrer 2 den siste endringen. Tastene kan byttes i «Hurtigtaster».

**Følg siste punkt.** Knappen ved «Foreslå videre», eller **Shift+C**, sentrerer kartet på det nyeste punktet mens du tegner med «Ny grense», «Del flate», «Ny flate» eller «Tegn om», i samme målestokk. Det skjer både når du klikker og når du godtar et forslag, og Backspace går tilbake til forrige punkt. Valget er av fra start og huskes.

## Registrering: dato, opphav og metode

Under «Registrering» i panelet «Egenskaper» velger du verdier som settes på alt du endrer etterpå: datoen til flybildet, opphav og klassifiseringsmetode. Flytter du et punkt eller tegner om, gjelder de bare den nye delen av grensen, som da blir en egen grense med målemetoden `dig`, nøyaktighet 200 og synbarhet 0. «Behold» lar den gamle verdien stå. Alt er av når du åpner en fil. Under datoen står forslag fra Norge i bilder: de nyeste flybildene som dekker midten av kartet, høyst fem i bakgrunnskartet og fem andre. Du kan fortsatt velge hvilken som helst dato i kalenderen. Listen hentes bare mens «Registrering» er åpen, og krever ingen innlogging. Et prosjekt har bare én dato i listen, og noen gamle har trolig bare årstall.
