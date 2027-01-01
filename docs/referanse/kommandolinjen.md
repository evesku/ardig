# Kommandolinjen

`ardig-sosi` gjør det meste av det kartvinduet gjør, uten QGIS.

Krever Python 3.10 eller nyere. PyYAML installeres samtidig.

```
pip install -e .
ardig-sosi kontroll tests/data/to_flater.sos
ardig-sosi flytt tests/data/to_flater.sos ny.sos --kurve 1 --punkt 3 --til 6600060 100090
```

Kommandoer som endrer noe skriver alltid en ny fil, og overskriver aldri en som finnes.

## Kommandoene

`ardig-sosi KOMMANDO --help` viser valgene til en kommando.

| Kommando | Gjør |
| --- | --- |
| `kontroll` | les filen og kontroller den |
| `topologi` | finn feil i topologien, og rettingene som er mulige |
| `pluginer` | vis verktøy, kontroller og spesifikasjoner |
| `flytt` | flytt et punkt på en grense |
| `endre` | endre egenskaper på ett eller flere objekter |
| `streng` | skriv en fritekst på flater, til kontrollen i produksjonen |
| `påkrevd` | sett påkrevde egenskaper og informasjon, også der de mangler |
| `rediger` | endre eller fjern en hvilken som helst egenskap som står i filen |
| `ny-egenskap` | legg til en egenskap med et hvilket som helst navn |
| `del` | del en flate langs en linje |
| `slå-sammen` | slå sammen to naboflater |
| `tegn-om` | tegn en del av en grense på nytt |
| `fjern-punkt` | fjern et punkt på en grense |
| `del-grense` | del en grense i to, uten å endre flatene |
| `del-grense-løs` | del en grense i to uten knutepunkt, så endene kan flyttes for seg |
| `slå-sammen-grenser` | slå sammen to grenser som møtes ende mot ende |
| `sett-knutepunkt` | sett knutepunkt der grenser krysser hverandre |
| `fjern-knutepunkt` | slå grensene sammen tvers over et knutepunkt |
| `legg-til-punkt` | sett inn et punkt på en grense |
| `ny-flate` | tegn en ny flate over dem som finnes |
| `kopier` | kopier egenskaper fra en gruppe til andre, også mellom punkt, kurver og flater |
| `dann-flater` | dann flater av grenser og punkt med egenskaper |
| `fjern-flater` | gjør flatene om til punkt med de samme egenskapene |
| `dann-flate` | dann flaten rundt ett sted, av punktet i området |
| `fjern-flate` | gjør valgte flater om til punkt |
| `knytt` | knytt sammen de løse endene nær et sted |
| `rett-topologi` | utfør rettinger som kontrollen topologi foreslår |
| `ny-grense` | tegn en grense der flatene ikke er dannet |
| `nytt-punkt` | sett et punkt med egenskaper der flatene ikke er dannet |
| `flytt-punkt` | flytt et punkt med egenskaper |
| `slett` | slett grenser og punkt som ikke hører til en flate |

`kontroll` kan også prøve objektene mot en [spesifikasjon](spesifikasjon.md) i YAML:

```
ardig-sosi kontroll dinfil.sos --spesifikasjon fkb-ar5
```

## Endre filer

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

`fjern-punkt` tar bort ett punkt, så linjen går rett mellom naboene. Punktene nummereres fra 1:

```
ardig-sosi fjern-punkt dinfil.sos ny.sos --kurve 1 --punkt 3
```

`del-grense` deler en grense i to med de samme egenskapene, der den går nærmest stedet. Stedet må ligge innenfor en meter fra grensen:

```
ardig-sosi del-grense dinfil.sos ny.sos --kurve 1 --sted 6600030 100102
```

`del-grense-løs` har de samme valgene, men gir delene hver sin lovlige løse ende (`KP` 999) i stedet for et knutepunkt. Grensen rundt en flate kan ikke deles slik:

```
ardig-sosi del-grense-løs dinfil.sos ny.sos --kurve 1 --sted 6600030 100102
```

`slå-sammen-grenser` gjør to grenser som møtes ende mot ende om til én. De må ha de samme egenskapene og gå rundt de samme flatene:

```
ardig-sosi slå-sammen-grenser dinfil.sos ny.sos --sted 6600030 100102
```

`sett-knutepunkt` deler grensene som krysser hverandre innenfor en meter fra stedet, og `fjern-knutepunkt` slår dem sammen igjen:

```
ardig-sosi sett-knutepunkt dinfil.sos ny.sos --sted 6600030 100102
ardig-sosi fjern-knutepunkt ny.sos tilbake.sos --sted 6600030 100102
```

`legg-til-punkt` setter inn et punkt på en grense, der den går nærmest stedet:

```
ardig-sosi legg-til-punkt dinfil.sos ny.sos --kurve 1 --sted 6600030 100102
```

`tegn-om` bytter ut en del av grensen med en ny linje, tegnet over den gamle. Linjen må krysse eller berøre grensen minst to steder:

```
ardig-sosi tegn-om dinfil.sos ny.sos --linje 6600030 100102 6600050 100120 6600100 100100
```

- Begynner linjen i en løs ende av en grense uten flate, og møter den ikke grensen igjen, forlenges grensen. Den slutter på den første grensen den møter, og får knutepunkt der. Grensen beholder egenskapene og datoene sine, og deles ikke.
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
