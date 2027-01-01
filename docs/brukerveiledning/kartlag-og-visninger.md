# Kartlag og visninger

Flybilder, høydemodeller, egne lag, Street View og 3D. Flybildet, høydemodellene og lagene hører til modulen «Kartlag» (**2**). «Sammenlign», 3D og Street View hører til «Visualisering».

## Visningene og tastene deres

Visningene har hver sin tast på Ctrl og et tall:

| Tast | Viser og skjuler |
| --- | --- |
| **Ctrl+1** | Flybildet fra Norge i bilder i kartet |
| **Ctrl+2** (eller W) | «Sammenlign», med eldre og nyere flybilder. Q og E blar mellom dem |
| **Ctrl+3** | Kartet i 3D |
| **Ctrl+4** | Kartene du har lagt til med «WMS/WMTS …». Er det ingen, åpnes dialogen |
| **Ctrl+5** (eller Æ) | Street View på stedet under pekeren |
| **Ctrl+6** | Skyggerelieff av terrengmodellen (DTM) i kartet |
| **Ctrl+7** | Skyggerelieff av overflatemodellen (DOM) i kartet |

## Kartlag

Under «Kartlag» kan du slå på flybilder fra Norge i bilder, og legge til egne lag å støtte deg til: datasett fra filer med «Legg til fil …», og kart fra andre tjenester med «WMS/WMTS …». Lagene er bare til å se på, og ARDig endrer dem aldri. SOSI-filen du redigerer, må oppgi EUREF89 UTM som koordinatsystem.

- **Økonomisk kartverk:** «Økonomisk kartverk» står alltid i listen. Det er det skannede kartet fra kartjenesten til NIBIO, og krever ikke innlogging. Det vises fra målestokk 1:1 000 til 1:20 000. Zoomer du lenger inn eller ut, blir laget borte.
- **Høydemodeller:** «Terrengmodell (DTM)» og «Overflatemodell (DOM)» står alltid i listen. De viser skyggerelieff fra den nasjonale høydemodellen til Kartverket, som er åpen og ikke krever innlogging. Terrengmodellen er bakken, så veier, grøfter og bekkefar kommer fram også under skog. Overflatemodellen har også trær og bygninger. Slår du på en av dem eller flybildet med knappen eller tasten, legges det over de andre innebygde kartene. Kartverket kan si nei en kort stund hvis det hentes svært mange bilder på kort tid.
- **Filer:** GeoPackage, Shape, GeoJSON, GML, SOSI, GeoTIFF og andre formater QGIS kan lese. Har filen flere lag, velger du hvilke du vil ha. Lagene flyttes til koordinatsystemet i SOSI-filen din. Buer i SOSI-filer vises ikke.
- **Filen du jobber i** står i listen med filnavnet. Fjern haken, eller trykk **H**, for å skjule alt som er tegnet fra den. Mens den er skjult, kan du flytte kartet og se på de andre lagene, men ikke velge, endre eller godkjenne noe. Den vises alltid når du åpner en fil. Vil du bare ha bort fargene, bruker du «Bare grenser» (B).
- **Velge digitaliseringsfil:** Har du flere SOSI-filer i listen, velger du den du vil jobbe i, og trykker «Bruk som digitaliseringsfil». Filen du jobbet i, blir støttelag på plassen til den andre, og kartet blir stående der du er. Er det endringer som ikke er lagret, spør ARDig først. Bytter du tilbake til en fil ARDig har lagret siden du startet programmet, skriver Ctrl+S rett til den igjen. Andre formater enn SOSI kan bare være støttelag.
- **«Slå kartlag av og på med tall»:** Trykk **X**, og slå lagene av og på med **1 til 9**. Tallene følger rekkefølgen i listen, med det øverste laget som 1, og filen din er med. Mens modusen er på, står det et merke øverst midt i kartet, og en boks øverst til høyre viser hvilke lag som er på. Modusen slutter av seg selv når du trykker en annen tast eller klikker, og tasten eller klikket virker som vanlig. Da åpner tallene modulene igjen. X eller Esc avslutter også. Zooming med hjulet og panorering med midtknappen avslutter ikke.
- **Rekkefølge:** Listen viser det øverste laget først. Dra et lag over filen din for å vise det oppå flatene, og under for å vise det bak. Grensene dine ligger alltid øverst.
- **Dekkevne:** Velg et lag i listen, og dra i «Dekkevne for laget». «Dekkevne for flatene» gjelder når noe ligger under dem.
- **Stil:** «Stil …» åpner symbolene fra QGIS, der du for eksempel kan gi hver verdi sin egen farge. Har laget en stil fra QGIS, i en `.qml`-fil ved siden av eller i GeoPackage-filen, brukes den.
- **Under pekeren:** Boksen nede til venstre viser hva lagene fra filer sier der pekeren er. Kodene for AR5 vises med navn. **I** slår boksen av og på.
- **L** skjuler alle lagene du har lagt til, og viser dem igjen.

ARDig husker lagene, rekkefølgen og stilen til neste gang. Dialogen for WMS og WMTS kommer fra QGIS, og viser tilkoblingene du har lagret i standardprofilen der. Kartene fra Kartverket finner du på `https://cache.kartverket.no/v1/wmts/1.0.0/WMTSCapabilities.xml`.

«Norge i bilder» krever en GeoID-bruker med tilgang. Slå på kartet, og skriv inn GeoID og passord i vinduet som kommer opp. ARDig henter et token som varer i ett døgn, og fornyer det selv. Velger du «Husk innloggingen», lagres passordet kryptert i QGIS, som kan spørre om hovedpassordet sitt. Knappen «GeoID …» bytter eller glemmer innloggingen.

## Flybilder fra andre år

«Sammenlign» viser et flybilde fra et annet år, fra starten til venstre for kartet, på samme sted og i samme målestokk. Grensene er gule, og et kors viser hvor pekeren er i kartet. Du tegner bare i kartet, men kan dra og zoome i begge. Bildene er prosjektene i Norge i bilder, med samme innlogging som bakgrunnskartet:

- **W** viser og skjuler bildet, **Q** går til et eldre og **E** til et nyere. Du kan også velge fra listen over bildet.
- Listen har prosjektene som dekker midten av kartet, med fotodato, uten satellittbilder og infrarøde bilder. Først vises bildet før det nyeste. Dekker ikke bildet du valgte stedet du går til, vises det som er nærmest i tid.
- «Bruk fotodatoen» setter datoen til bildet under «Registrering». Et prosjekt har bare én dato i listen, også når det er fløyet over flere dager.

## Street View

**Ctrl+5** (eller Æ) åpner Google Street View i nettleseren på stedet under pekeren. Knappen «Street View» på linjen for visning venter på et klikk i kartet i stedet, og Esc eller høyreklikk avbryter. Det du tegner, blir stående.

Det trengs ingen konto eller nøkkel. Google får koordinaten til stedet. Bildene finnes stort sett bare langs veier, og viser stedet slik det var da de ble tatt.

## Kartet i 3D

Knappen «3D» på linjen for visning viser kartet i 3D, fra starten til venstre. **Ctrl+3** gjør det samme. Flybildet, flatene og grensene ligger over terrenget slik de vises i kartet, og endringer du gjør, kommer med. Det er det samme stedet i begge, og et kors viser hvor pekeren er i den andre. Signaturer, arealtall og fritekster vises bare i kartet.

- **Dra** for å flytte, og rull for å zoome. **Høyreklikk og dra** for å snu og vippe. Pilen øverst til høyre ser mot nord igjen.
- **Klikk** på en flate eller en grense for å velge den. Du endrer klassen og egenskapene som ellers, men tegner bare i kartet.
- **«Terreng»** er bakken, og **«Overflate»** har også trær og bygninger. «Høyde ×2» og de andre valgene overdriver høydene.

Høydene kommer fra den nasjonale høydemodellen til Kartverket, som er åpen og ikke krever innlogging. De hentes for stedet du ser på, og på nytt når du har flyttet deg et stykke. Er området større enn 800 meter, blir det lengre enn én meter mellom høydene. Filen må oppgi EUREF89 UTM 32, 33 eller 35. Skjermkortet må ha OpenGL 2.1. 3D og «Sammenlign» kan være oppe samtidig. Fra starten ligger flybildet øverst og 3D under, og du kan dra i streken mellom dem.

Kartet, flybildene og 3D kan bytte plass. Når mer enn én av dem er oppe, har hver en overskrift. Dra den over på en annen visning, så bytter de to plass. De tre prikkene i overskriften har det samme valget. Plassene og størrelsene står stille, og ARDig husker hvem som lå hvor. «Standardoppsett» under «Paneler» legger kartet til høyre igjen.
