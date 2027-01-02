# Beslutninger

Valgene som styrer utviklingen, og hvorfor. Legg til en linje når noe bestemmes som ikke går fram av koden.

## Mål og avgrensning

- SOSI er det primære dataformatet. GDAL og QGIS kan lese SOSI, men ikke skrive, så ARDig har egen skriver.
- ARDig skal være styrt av en produktspesifikasjon og kontrollere fortløpende, med moduler og pluginer uten endring i kjernen.
- FYSAK er inspirasjon og funksjonskatalog, ikke noe som skal kopieres.
- Effektiv bruk er viktigst: få trykk og klikk per oppgave.
- Støtte for buer er strøket inntil videre.
- Arealtall er viktige, fordi minstearealet vurderes fortløpende.

## Brukergrensesnittet

- Verktøy av samme type ligger på samme sted. Alle funksjoner ligger i modulene i raden til venstre, og det er ingen faste verktøylinjer øverst.
- Visningene har hurtigtaster på Ctrl og et tall. En ny visning får neste tall.
- En handling gjelder alt som er valgt. Shift velger et område, med boks eller polygon, og Ctrl ett og ett objekt. Et område tar alt som overlapper det, også grensene. Egenskapene gjelder flatene og punktene når noen er valgt, og grensene når bare grenser er valgt, fordi en boks nesten alltid treffer begge deler, og en tekst ellers ville blitt skrevet på alle grensene rundt flatene. Med «Bare grenser» velges bare grenser. Bare én grense alene kan dras i, så et utvalg ikke flyttes ved et uhell.
- Paneler kan flyttes og skjules, men ikke løsnes til egne vinduer.
- Utvidelser heter «plugin» for brukeren. I koden heter de fortsatt `extensions`.
- Koden i filen vises alltid først, med navnet i parentes.

## Data og redigering

- Bare den nye delen av en flyttet eller omtegnet grense får ny dato.
- SOSI har ikke noe eget objekt for knutepunkt, så kurver på samme sted henger sammen. En ende delt med Alt+klikk merkes med KP 999, og en slik ende på en grense uten flate flyttes og fjernes for seg.
- Modulen «Topologi» har geometri, flater og flatedanning. Modulen «Kontroll» har egenskaper og verdier.
- Forslag til videre grenseføring er en beta, og bruker ingen KI-modell med mindre brukeren slår den på. Fargene på hver side læres av slutten på linjen hver gang, så ingenting trenes på forhånd, og det går på en vanlig PC.
- Utfallet av forslagene logges lokalt, uten bilder, og verdiene i `edges.py` justeres ved å spille av loggen, ikke av ARDig selv. Hver linje i loggen står for seg selv, så logger fra flere brukere kan slås sammen senere.
- Bildemodellen i forslagene (DINOv2 small, Apache 2.0) er av fra start, fordi den bare gir litt flere forslag og noen flere bom. Den prøves bare der fargene ikke gir noe, så resten er likt med og uten. Filen ligger ikke i repoet, men hentes av brukeren og kontrolleres med SHA-256. Modellen trenes ikke videre her.
- Forslagene følges både med rette etapper og med korte buer. Etappene er sikrest der kanten er nokså rett, og buene kommer lenger i svinger. Går de hver sin vei, og begge kommer minst 8 m videre og ender minst 4 m fra hverandre, vises begge, så brukeren velger. Ellers kuttes forslaget der de skilles. Det vises aldri mer enn to, for søket har bare to metoder, og om det trengs flere, ses av hvor ofte brukeren går en annen vei enn begge. Med bildemodellen og i skyggerelieff brukes bare etappene, for buene er ikke prøvd der.
- Et forslag festes bare til en grense det er på vei mot. Går de ved siden av hverandre, er det oftere to sider av en grøft eller vei enn et møte, og et forslag på feil side kan ikke brukes. Noen møter i spiss vinkel må derfor klikkes.
- Krappe svinger tilbake prøves bare der det ikke er noe forslag rett fram, så de andre forslagene er like med og uten. En skygge over veien ligner på en veiende, så svingen droppes når det er tydelig blåere forbi den.
- Høydemodellene hentes som ferdige skyggerelieff fra den åpne WMS-en til Kartverket. I dem får forslagene forsterket gråtone og ujevnheten på to avstander som «farger», for gråtonen alene skiller sidene dårlig. Skyggekontrollen i krappe svinger og bildemodellen er laget for flybilder, og brukes ikke der.
- Der det ikke er noe forslag rett fram, letes det med buer på skrå til sidene. Da er de andre forslagene like med og uten. Kravet til kanten er mye strengere enn ellers, fordi en romsligere grense ga flere gale forslag. Bredere siktevinkel, lavere pris for å svinge og slakere svinger i søket etter veiender ga ingen gevinst mot loggen.
- Skygger løftes bare i en kopi av bildet som forslagene leser. Forholdet mellom sol og skygge anslås for hver farge i hvert bilde, for skyggen er blåere enn sola. Det løftede bildet brukes bare der forslaget går i skygge, for brukt overalt ga det færre forslag i bilder uten skyggeproblemer. Målt på 201 forsøk i åpne flybilder med kunstig skygge, og ikke mot brukte linjer. `IN_SHADE=1` i avspillingen viser forslagene uten skyggehjelpen.
- Gir bildet ingenting, følges en nabogrense linjen allerede går parallelt med, 8 m om gangen. Mot loggen ga det rundt to nyttige forslag for hvert unyttig, der det ellers ikke kom noe. Å lære av flere grenser, grovere bilde, tekstur og terrengmodellen ga lite eller mest bom.
- «Lærte forslag» trenes på det brukeren tegnet, også der det ikke kom noe forslag, og vises i rosa ved siden av det vanlige forslaget, så brukeren kan velge. Loggen får alle forslagene og valget, så fargene kan sammenlignes. Hver femte linje holdes utenfor treningen, og et nytt nett brukes bare når det ikke er dårligere enn det forrige på dem. Slik kan ARDig lære uten at forslagene blir dårligere i det stille. Nettet er skrevet i numpy, for andre pakker følger ikke med QGIS på Windows. Det følger ikke med noe ferdig trent nett.
- Loggen alene er en skjev fasit for å sammenligne metoder, for linjene er delvis godtatte forslag. Nye metoder måles derfor også langs grenser som ingen av dem har vært med på å tegne, og mot like korte forslag.
- Et forslag som bommer, koster mer enn et som mangler. Er kanten utydelig, vises forslaget derfor i oransje.
- «Foreslå videre» er én bryter. Bildemodellen og forslag ved utydelige kanter er alltid med (valgt av brukeren da funksjonen gikk ut av beta). Modellen hentes bare etter et ja, og ARDig spør når bryteren slås på, ikke av seg selv ved oppstart.
- ARDig setter ikke synbarhet 3 selv. En prøve på 01.01.2027 vurderte kanten i flybildet og merket mer på grenser med 0 enn på grenser med 3, så vurderingen kan ikke brukes.
- Linjen som tegnes, følger alltid pekeren med en gang. Tar kontrollen av den mer enn 30 ms, venter den til pekeren har hvilt et øyeblikk. Et klikk kontrollerer alltid med en gang, og alt kontrolleres når linjen brukes.
- «Nye forslag» regner på andre måter (kortere stykke av linjen, uten skygger, skrå retninger, utydelig kant, nabogrensen og det lærte), for den vanlige utregningen gir samme svar hver gang. Hvor ofte de nye er til nytte, er ikke målt. Loggen får dem under `nye`.
- Talltastene 1 og 2 går til tegneverktøyet mens det tegnes, og «Nye forslag» deler Q med «Eldre bilde», som bare virker mens «Sammenlign» vises. Brukeren valgte tastene, til venstre hånd.
- Et forslag som brukeren klikket i stedet for å godta, vises ikke en gang til med det samme, for gjentakelser er som regel like gale. Det huskes bare til neste forslag, og ingenting lagres.
- En åpen modul henter fram panelene sine og gir dem kolonnen. Det er midlertidig: oppsettet settes tilbake når modulen lukkes og før det lagres, så å bruke modulene ikke endrer oppsettet. Det brukeren selv ordner mens modulen er åpen, settes ikke tilbake.
- Hjelpen og dokumentasjonen i programmet leses rett fra `docs`, så de ikke kan gå fra hverandre. Hjelpen finner avsnittet om verktøyet ut fra navnet i «anførselstegn», og en test krever at alle verktøy har et. Knappene har bare navnet, så raden får plass på en lav skjerm.
