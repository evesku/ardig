# Endringslogg
Det som er slått sammen i ARDig, nyest først. Hver endring får en linje her i samme pull request, se [dokumentasjonsrutinen](utvikling/dokumentasjon.md).
## 02.01.2027

- Mens du tegner, setter **2** et punkt igjen, **Tab** velger neste forslag og **1** gir nye forslag
- **Tab** og **2** har byttet plass mens du tegner: Tab setter et punkt, og 2 gir nye forslag
- Nye taster mens du tegner: **2** setter et punkt, **Q** angrer, **1** velger neste forslag og **Tab** gir nye forslag. Tasten over Tab godtar som før
- Mens du tegner en grense, setter **1** et punkt der pekeren er, og **2** angrer
- **Q** gir nye forslag når de du har fått, ikke passer. Mens «Sammenlign» vises, blar Q til et eldre bilde som før
- «Foreslå videre» viser det lærte forslaget (rosa) samtidig med det gule og det blå. **Tab** velger neste forslag, og tasten over Tab (|) godtar det valgte. Knappen «Lærte forslag» og «Godta det blå forslaget» på Shift+Tab er borte
- Forslag som kommer fra «Lærte forslag», vises i rosa, så du ser dem fra de vanlige

## 01.01.2027
- «Lærte forslag» (beta) lar «Foreslå videre» lære av linjene du tegner, også der det ikke kom noe forslag. Av fra start
- «Søk» åpnes med Mellomrom (Ctrl+F virker fortsatt). I arbeidslisten og skanningen er F7 neste, F5 forrige og F6 godkjenn
- F1 til F4 brukes ikke lenger som hurtigtaster: «Neste treff» har Ctrl+G og «Forrige treff» Ctrl+Shift+G

- Velg flere med et område: hold Shift og dra en boks, eller klikk ut et polygon og slipp Shift. Alt som overlapper blir valgt, også grenser, og flere grenser kan nå være valgt samtidig. Shift+klikk legger ikke lenger til ett objekt, bruk Ctrl+klikk
- «Søk» har fått en knapp nederst til venstre, over «Hjelp», med tasten Ctrl+F ved siden av
- «Følg siste punkt» (Shift+C) sentrerer kartet på det nyeste punktet mens du tegner
- «Foreslå videre» er ikke lenger beta. Det er én av/på-knapp (Shift+G), og bildemodellen og forslag ved utydelige kanter er alltid med
- Rett at egenskapspanelet viste «Mangler» for målemetode, nøyaktighet og synbarhet når filen har hele `KVALITET` på én linje
- Nytt «Søk» (Ctrl+F) finner en funksjon etter navnet og bruker den. Det tidligere «Søk» i objektene heter nå «Spørring» og har tasten Ctrl+E
- «Endre alle treff» (Ctrl+Shift+A) i «Søk» gir alle flatene, grensene og punktene i treffene de samme egenskapene, i ett steg
- Søket «mangler påkrevd» finner alt som mangler en påkrevd egenskap
- «Foreslå videre» (beta) følger en nabogrense parallelt når flybildet ikke gir noe forslag
- «Hjelp» har fått tasten F9 og «Dokumentasjon» Shift+F9, i stedet for F1 og Shift+F1
- To nye knapper nederst til venstre: «Hjelp» (F1) forteller om verktøyet du bruker, og «Dokumentasjon» (Shift+F1) åpner brukerveiledningen og referansen med søk
- «Forslag ved utydelige kanter» (beta) foreslår grenseføring også der kanten er utydelig, med oransje strek
- «Foreslå videre» (beta) følger kanten videre gjennom skygger i flybildet. Kartet ser ut som før
- «Foreslå videre» (beta) leter på skrå til sidene når det ikke er noe forslag rett fram, så det kommer flere forslag i skarpe svinger
- Rett at `ardig.gui.replay` ikke fikk hentet flybildene fra Norge i bilder, og derfor ikke målte noe
- Forlenge en grense fra en løs ende med «Tegn om», uten at det blir en ny grense
- «Økonomisk kartverk» fra NIBIO står alltid i «Kartlag»
- Rett kilden til «Terrengmodell (DTM)» og «Overflatemodell (DOM)», som QGIS 3.44 ikke klarte å åpne
- Vis to forslag til videre grenseføring (beta) ved et veiskille, et gult med Tab og et blått med Shift+Tab, og tell i `ardig.gui.replay` hvor ofte ingen av dem passet
- Vis arealtype 10 og 20 i AR50 med fargene til bebygd og fulldyrka jord, i stedet for grått
- Kjenn igjen AR50-filer, og vurder dem ikke mot AR5-reglene
- Når du åpner en modul, kommer panelene dens fram, får plassen i kolonnen og merkes, og en knapp først på linjen viser og skjuler hvert av dem. Lukker du modulen, blir oppsettet som før
- Vis knutepunktene i kartet som mørke, runde prikker, så de skiller seg fra de andre punktene
- Nytt i «Redigering»: «Sett knutepunkt» deler grenser som krysser uten knutepunkt, og «Fjern knutepunkt» slår dem sammen igjen
- Flytt «Knytt sammen ender» og «Løsne ender» fra «Topologi» til «Redigering», side om side
- Ta med i loggen over forslagene også stedene du klikker videre fra før flybildet er hentet, og mål stedene du klikker selv for seg
- Logg lokalt hvordan det gikk med forslagene til videre grenseføring (beta), og prøv andre verdier mot loggen med `python -m ardig.gui.replay`
- Tegn en grense som krysser seg selv med «Ny grense»: den får knutepunkt i krysset og deles der, som mot andre grenser
- Rett at et punkt kunne flyttes, knyttes eller fjernes slik at to like punkt ble stående etter hverandre på grensen
- Rett at «Ny flate», «Slå sammen flater» og «Tegn om» kunne stoppe med en programfeil i stedet for en forklaring
- Rett at klassen fra forrige fil ga en programfeil med «Nytt punkt» i en fil uten AR5-klasser, og at «Endre hurtigklasser» gjorde det uten en AR5-fil
- Ny rekkefølge i modulraden: Filer, Kartlag, Visning, Redigering, Topologi, Kontroll, Arbeidsflyt, Visualisering og Innstillinger, og tallene 1 til 9 følger den
- Gjør det meste i «Redigering» mulig begge veier, med parene ved siden av hverandre: nytt er «Slå sammen grenser», «Legg til knekkpunkt», «Løsne ender», «Slett grense» og «Slett punkt», og «Flate til punkt» heter «Fjern flate»
- Del en grense uten knutepunkt med Alt+klikk i «Splitt grense», så endene kan flyttes og kortes inn hver for seg
- Vis alle forslag til videre grenseføring (beta) i gult, også dem fra bildemodellen

## 31.12.2026

- Rett at kartet av og til viste et lag slik det var før endringen, til det ble tegnet på nytt
- La filer beholde rettighetene sine når du lagrer, så andre fortsatt kan åpne dem på en delt mappe, og skriv dem trygt til disken før den gamle byttes ut
- Splitt en grense i to med et klikk, med «Splitt grense» (Shift+D), uten at flatene endres
- La forslagene til videre grenseføring (beta) komme lenger gjennom svinger og veikryss
- Ikke fest forslaget til en grense som går ved siden av, som på andre siden av en grøft
- Slå «Foreslå videre» (beta) av og på med en egen knapp øverst i «Redigering», med bildemodellen under pilen
- Samle flybildet og lagene i en egen modul, «Kartlag» (tast 9)
- Slå på skyggerelieff av terrengmodellen (Ctrl+6) og overflatemodellen (Ctrl+7) fra Kartverket, og få forslag til videre grenseføring (beta) i dem
- Fjern ett punkt på en grense med «Fjern punkt» (Shift+N)
- Del verktøylinjen til «Redigering» i «Alle filer», «Krever flater» og «Uten flater», og skjul det som ikke gjelder filen
- Ikke gjenta et forslag til videre grenseføring (beta) som du nettopp klikket i stedet for å godta
- Hold tegningen rask uansett hvor lang linjen er: linjen følger pekeren med en gang, og tar kontrollen tid, venter den til pekeren hviler
- Velg selv tasten som godtar et forslag til videre grenseføring, og endre begge tastene for funksjoner som har to, som «Zoom inn»
- La forslagene til videre grenseføring (beta) følge krappe svinger tilbake, som rundt enden av en vei
- Slå på en liten bildemodell i forslagene til videre grenseføring med Shift+G (beta, av fra start)
- Bedre forslag til videre grenseføring (beta): de følger svinger, går lenger, holder avstanden du har til kanten, og det neste kommer som regel med en gang
- Rett krasj ved bytte mellom lyst og mørkt, «Endre hurtigklasser» som ikke åpnet, og feil ved åpning av skadede eller uvanlige filer
- Åpne og lukk modulene med 1 til 8, og sett hurtigklassene med Alt+1 til Alt+9
- Snapp «Ny grense» til eget startpunkt, så den kan lukkes til en ring (#92)
- Form forslaget som grensene som er tegnet fra før (#90)
- Etabler dokumentasjonen i `docs/`, og krev at den følger med hver endring

- Glatt ut forslaget til videre grenseføring (#89)
- Ha forslag på fra start, og valget under pilen på «Ny grense» (#88)
- Ikke krev punkt i områder utenfor kommunen (#87)
- Foreslå hvordan en linje går videre langs kanten mens den tegnes (beta) (#86)
- Gi visningene hurtigtaster på Ctrl og et tall (#85)
- La «Dann flate» og «Slå sammen» gjelde hele utvalget (#84)

## 30.12.2026

- Ikke vis halvferdige bakgrunnskart, som kunne krasje QGIS, og skjul tokenet i loggen (#83)
- Fest og knytt dratte punkt til nabogrensenes punkter (#82)
- Ikke tegn en ny grense oppå den den forlenger (#81)
- «Rett alt» i topologien (#80)
- Tette punkt og spisser, lovlig løs ende, og knytt sammen ender (#79)
- La X-modusen slutte av seg selv, og skriv minnebruken i loggen (#78)
- Skriv i loggen hva kartet gjorde, og stedet i C++ ved krasj (#77)
- Dann flate for ett punkt, og ny modul Topologi (#76)
- La kartet, flybildene og 3D bytte plass, og ikke la paneler løsnes (#75)
- Foreslå fotodatoer fra Norge i bilder under Registrering (#74)
- Vis informasjon overalt i kartet, sammen med strengen (#73)
- List opp objektene i arbeidslisten, og merk de godkjente i kartet (#72)
- Gjør teksten fra INFORMASJON like lesbar som strengene (#71)
- Vis hurtigtasten under navnet i verktøylinjene over kartet (#70)
- Skriv en logg som også viser harde krasj (#69)
- Vis funksjonene i åpne moduler som verktøylinje over kartet (#68)
- Tegn strenger på grenser og punkt uten arealtype i kartet (#67)
- Kopier egenskaper mellom punkt, kurver og flater (#66)
- Vis koden først, og gi full redigering av egenskapene (#63)
- La hurtigtastene virke mens en modulmeny er åpen (#62)
- Vis signaturen til den valgte klassen når et nytt punkt settes (#64)
- Velg hvilken fil det skal digitaliseres i (#65)

## 29.12.2026

- Fortsett etter en uventet feil, og lagre med ett trykk (#61)
- Fjern verktøylinjene øverst, og gi modulene hurtigtaster (#60)
- Skill ut alle modulene, og vis dem i en rad til venstre (#59)
- Kall utvidelser for plugin (#58)
- Skill ut Arbeidsflyt som første modul (#57)
- La venstre museknapp bare tegne når et tegneverktøy er på (#56)
- Gjør det raskere å avslutte en linje og sette klassen (#55)
- Åpne Google Street View fra kartet (#54)
- Gi knappene lik skrift, og zoom med Page Up og Page Down (#52)
- Flytt kartet når det dras, og bare valgte grenser etter et klikk (#53)
- Samle verktøyene etter hva de gjør (#51)
- Gi bare den nye delen av en grense ny dato (#49)
- La «Sammenlign» og 3D vises samtidig (#50)
- Gi strengene egen bryter og hvit kant (#48)
- Rett 3D på Wayland med NVIDIA (#47)
- Vis kartet i 3D over terrenget fra Kartverket (#46)
- Bytt visning av flatene, og vis signaturer og hele fritekster i dem (#45)
- Søk etter navn eller tast i «Hurtigtaster» (#44)
- Finn og rett feil i topologien før flatene dannes (#43)
- La panelene flyttes, minimeres og skjules (#42)
- Ta Kartverkets to kart ut av «Kartlag» som standard (#41)
- Skill påkrevde og valgfrie egenskaper i menyen (#40)
