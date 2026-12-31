# Pluginer

Egne verktøy, kontroller, regeltyper og spesifikasjoner.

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

ARDig kontrollerer det et verktøy har endret. Feil i geometrien blir alltid avvist, regelbrudd blir avvist når en spesifikasjon er valgt, og funn fra kontroller blir bare vist. `flytt`, `endre`, `del`, `slå-sammen`, `tegn-om`, `ny-flate` og verktøyene for data uten flater er selv laget med dette API-et, se [builtin.py](../../src/ardig/builtin.py).

[Eksempelet](../../examples/ardig-smaflater/ardig_smaflater.py) har én kontroll og ett verktøy. Prøv det uten å installere det:

```
ardig-sosi --plugin examples/ardig-smaflater/ardig_smaflater.py pluginer
ardig-sosi --plugin examples/ardig-smaflater/ardig_smaflater.py kontroll dinfil.sos
```

## Beta: følge kanten i flybildet

[ardig_kantfolging.py](../../examples/ardig-kantfolging/ardig_kantfolging.py) er en beta av en linje som legger seg langs den synlige kanten i flybildet. Den leser bildet rett fra bakgrunnskartet som er på, enten det er WMS eller WMTS, og lagrer eller sender det ikke. Metoden bruker ingen KI-modell. Legg til filen under «Pluginer», og slå på et flybilde:

- **Tegn om grensen langs kanten i bildet:** Klikk på grensen der den nye delen skal begynne, så langs kanten, og til slutt på grensen igjen. Etter hvert klikk vises den nye linjen blå og den gamle rød. Høyreklikk eller Enter bruker den, og Backspace fjerner det siste punktet. Er det ingen tydelig fargeforskjell der, blir linjen rett.
- **Tell klikk for grensene i kartutsnittet:** Endrer ingenting. Verktøyet regner ut hvor mange klikk grensene i utsnittet krever med rette linjer og med kantfølging, når linjen skal ligge innenfor 2 m. Resultatet er delt etter arealtypene på hver side.

Kanten av en skygge er ofte tydeligere enn kanten av skogen, så der må linjen kontrolleres.

Installerte pakker blir funnet automatisk gjennom inngangspunktet `ardig.extensions`, slik eksempelet gjør i [pyproject.toml](../../examples/ardig-smaflater/pyproject.toml). Pluginer er vanlig Python-kode med samme tilgang til maskinen som ARDig, så bruk bare dem du stoler på.
