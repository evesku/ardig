# Klasser og egenskaper

Arealtype, treslag, bonitet, grunnforhold og de andre egenskapene.

## Endre klassen

Klikk på en flate for å velge den. Da kan du endre arealtype, treslag, bonitet og grunnforhold i panelet. Koden slik den står i filen kommer alltid først, med navnet i parentes, som «23 (Innmarksbeite)». Det gjelder også i søk, tegnforklaring og meldinger. Listene viser bare verdier som er lovlige sammen med dem over. Verdiene som fortsatt er lovlige beholdes, og flaten endres først når alle er valgt. Egenskaper filen har i tillegg til dem i menyen, som `LTEMA` eller `REGISTRERINGSVERSJON`, står nederst under «Andre egenskaper», for både flater, grenser og punkter. Alle kan endres, også `OBJTYPE` og `LOKALID`. Verdien skrives uten kontroll, og en egenskap fjernes når feltet tømmes. På kommandolinjen heter verktøyet `rediger`. Nederst kan du legge til en egenskap med hvilket som helst navn: skriv navnet, Enter, verdien og Enter. `KVALITET.SYNBARHET` blir en underegenskap. Verktøyet heter `ny-egenskap`. Klikk utenfor flatene eller trykk Esc for å avslutte. Navnene på kodene står under `koder` i spesifikasjonen, og navnene på egenskapene som søket bruker, under `egenskaper`. Uten en regel for lovlige kombinasjoner, eller når en flate mangler en av egenskapene, vises flaten uten lister.

Hold Ctrl og klikk for å velge flere flater, punkter eller grenser. Et nytt klikk tar objektet bort igjen. Hold Shift for å velge et område:

- **Boks:** Hold **Shift** og dra.
- **Polygon:** Hold **Shift** og klikk ut minst tre hjørner. Det velges når du slipper **Shift**. **Backspace** fjerner det siste hjørnet, og **Esc** avbryter.

Alt som overlapper området legges til det som alt er valgt, også en flate du tegner boksen inni. Med «Bare grenser» (**B**) er det bare grensene som blir med. Det gjelder når ingen tegneverktøy er på. Er flater eller punkter valgt sammen med grenser, gjelder egenskapene flatene og punktene. Er bare grenser valgt, gjelder de grensene. «Slett grense» sletter de valgte grensene i begge tilfeller. Et punkt på en grense kan bare dras når grensen er valgt alene.

Panelet viser samlet areal, og det du velger gjelder alle flatene. Listene viser bare verdier som er lovlige på alle, og «Flere verdier» betyr at de er ulike nå. Hver flate beholder verdiene du ikke har valgt, så lenge de fortsatt er lovlige. Hele endringen angres i ett steg.

## Hurtigklasser

Alt og tallene 1 til 9 setter hele klassen med ett trykk. De gjelder de valgte flatene, eller flaten under pekeren når ingen er valgt:

- **Alt+1 til Alt+9** gir flaten hurtigklassen med det nummeret. Listen «Hurtigklasser» i panelet viser dem med kodene for arealtype, treslag, bonitet og grunnforhold, og et kort navn i parentes, og blyanten endrer dem. Hold pekeren over en for å se hele klassen.
- **C** henter klassen fra flaten under pekeren, og gir den til de valgte flatene.
- **V** gjentar klassen du sist satte eller hentet.

ARDig begynner med klassene under `hurtigklasser` i spesifikasjonen.

## Påkrevde og valgfrie egenskaper

Under klassen står resten av egenskapene FKB-AR5 krever. En påkrevd egenskap uten verdi får rød ramme og teksten «Mangler». Det gjelder også klassen, og er flere flater valgt, står det «Mangler på noen» når bare noen av dem har verdien.

- **På en flate**, og på et punkt der flaten ikke er dannet: metode, datafangstdato, verifiseringsdato og opphav.
- **På en grense:** avgrensningstype, målemetode, nøyaktighet, synbarhet, datafangstdato, verifiseringsdato og opphav. Klikk rett på linjen for å velge grensen. En fiktiv grense har bare datafangstdato og opphav.

Datoer skrives som 31.12.2026. Hver egenskap endres for seg, og fotodatoen og de andre valgene under «Registrering» settes ikke samtidig. `IDENT` og `OPPDATERINGSDATO` er også påkrevd, men dem setter forvaltningsbasen. Hvilke egenskaper som er med, står under `paakrevd` i spesifikasjonen.

Nederst, under «Valgfritt», står fritekst og informasjon. De får aldri rød ramme. Flater, grenser og punkter har begge feltene. Informasjonen kan ha høyst 255 tegn, og lagres i `INFORMASJON` uten initialer foran. Objekter uten tekst får ikke egenskapen, og den tas bort når feltet tømmes. Den står under `valgfri` i spesifikasjonen. På kommandolinjen heter verktøyet `påkrevd`.

## Kopiere egenskaper

«Kopier alle egenskaper fra …» (Ctrl+C) henter egenskaper fra en annen gruppe, også mellom punkt, kurver og flater:

1. Velg det som skal få egenskapene: en grense, eller én eller flere flater eller punkt. Er ingenting valgt, gjelder det under pekeren.
2. Trykk **Ctrl+C**, og klikk på gruppen du vil kopiere fra. Den blir grønn når du peker på den.

**«Velg egenskaper å kopiere fra …» (Ctrl+Shift+C)** gjør det samme, men lar deg velge hva som skal med. Listen viser alle egenskapene på gruppen, og hva målet har nå. Alt er krysset av første gang, og valgene dine huskes. **Ctrl+V** kopierer de samme egenskapene fra den samme gruppen til det du velger etterpå. I et tekstfelt kopierer og limer tastene inn tekst som vanlig.

Egenskaper som ikke kan kopieres, blir ikke med, og står dempet med årsaken i listen. Det gjelder for eksempel `IDENT` og `OBJTYPE`, og arealtypen når målet er en grense. Fotodatoen og de andre valgene under «Registrering» settes ikke, for verdiene skal være som på kilden. På kommandolinjen heter verktøyet `kopier`:

```
ardig-sosi kopier dinfil.sos ny.sos --fra 5 --til 1 3 --egenskap OPPHAV DATAFANGSTDATO --spesifikasjon fkb-ar5
```

## Fritekst og informasjon

Under «Valgfritt» kan du skrive en fritekst på flaten, til kontrollen i produksjonen. Den lagres i egenskapen `STRENG` på samme nivå som arealtypen:

- Trykk **K**, skriv, og trykk **Enter**. Er ingen flate valgt, gjelder det flaten under pekeren. Er flere valgt, får alle den samme teksten.
- Går du videre uten Enter, blir teksten også skrevet. **Esc** angrer den, og et tomt felt fjerner egenskapen fra filen.
- Skriv initialene dine under «Registrering», så settes de foran all tekst du skriver, for eksempel `EVE usikker grense`. ARDig husker dem til neste gang.
- Hele teksten står i kartet, delt i linjer og alltid inne i flaten den hører til. Får den ikke plass sammen med signaturen og arealet, står den alene. Er flaten for liten i kartet, blir signaturen lilla, eller det kommer en lilla prikk, til du zoomer inn. Knappen «Strenger» (Shift+K) slår tekstene av og på. De vises også når «Merknader» er av. En streng på en grense står ved en lilla prikk midt på den. Punkt uten arealtype, som fastmerker og tekster, er mørke prikker med strengen ved siden av, og kan velges, redigeres og slettes som andre objekter. Søket `streng = *` finner alle flatene som har en.
- Teksten i `INFORMASJON` vises på samme måte, i blått, og under strengen når objektet har begge. Knappen «Strenger» gjelder begge.

Datoen, opphavet og metoden under «Registrering» settes ikke når du bare skriver en tekst. Deler du flaten, får alle delene teksten. Slår du sammen to flater, beholder den nye bare teksten til flaten som blir igjen, og ARDig viser den som ble fjernet. Hvilken egenskap teksten lagres i, står under `fritekst` i spesifikasjonen.
