# Oppbygningen

ARDig er delt i en kjerne som virker uten QGIS, og et kartvindu som bygger på den. Hver fil har en beskrivelse øverst, og den er det første stedet å lese.

## Slik virker den

- **Teksten er fasiten.** En endring bytter bare ut tallene som flyttes. Kommentarer, ukjente egenskaper, tegnsett og linjeskift står urørt.
- **Knutepunkt flyttes samlet.** Alle kurver med et punkt på nøyaktig samme sted følger med. Punktobjekter på stedet flyttes ikke, men blir meldt.
- **Ugyldige endringer avvises.** Flatene som berøres kontrolleres for brudd i avgrensningen, kryssende grenser, øyer utenfor flaten og feilplassert representasjonspunkt.
- **Bare det som endres kontrolleres.** En flytting tolker bare de berørte gruppene på nytt, og en flate som var gyldig kontrolleres bare rundt punktet. Kjør `check` når filen åpnes, så er alle flatene kontrollert på forhånd. Kartvinduet kaller også `gc.freeze()` da, ellers kan Pythons minneopprydding gi korte stopp i store filer.

## Kjernen

Ligger i [src/ardig](../../src/ardig), og bruker bare Python og PyYAML.

| Fil | Innhold |
| --- | --- |
| [builtin.py](../../src/ardig/builtin.py) | Verktøyene, regeltypene og spesifikasjonene som følger med ARDig. |
| [cli.py](../../src/ardig/cli.py) | Kommandolinje for å prøve ARDig på egne filer. |
| [copying.py](../../src/ardig/copying.py) | Kopier egenskaper fra en gruppe til andre, også mellom punkt, kurver og flater. |
| [details.py](../../src/ardig/details.py) | Egenskapene et objekt har i tillegg til klassen: datoer, opphav, metode, kvalitet og informasjon. |
| [edges.py](../../src/ardig/edges.py) | En linje som følger den synlige kanten i et bilde. |
| [habits.py](../../src/ardig/habits.py) | Punktavstanden og knekkene i grensene som er tegnet fra før. |
| [evaluation.py](../../src/ardig/evaluation.py) | Kontroll av et dokument, og av det et verktøy har endret. |
| [extensions.py](../../src/ardig/extensions.py) | Pluginer: nye verktøy, kontroller, regeltyper og spesifikasjoner. |
| [faults.py](../../src/ardig/faults.py) | Finne feil i topologien: det som hindrer at flatene kan dannes, eller som er galt i dem. |
| [form.py](../../src/ardig/form.py) | Danne flater av grenser og punkt, og gå tilbake igjen. |
| [fysak.py](../../src/ardig/fysak.py) | Tegnereglene i FYSAK for AR5-data uten flater. |
| [island.py](../../src/ardig/island.py) | Tegne en ny flate over dem som finnes. |
| [learned.py](../../src/ardig/learned.py) | Forslag som er lært av linjene brukeren har tegnet før: eksemplene, nettet og søket. |
| [loose.py](../../src/ardig/loose.py) | Redigere grenser og punkt der flatene ikke er dannet. |
| [merge.py](../../src/ardig/merge.py) | Sammenslåing av to naboflater. |
| [node.py](../../src/ardig/node.py) | Sette og fjerne knutepunkt der grenser krysser hverandre. |
| [newparts.py](../../src/ardig/newparts.py) | Gi bare den nye delen av en grense nye verdier. |
| [patterns.py](../../src/ardig/patterns.py) | Mønstrene i et flybilde, sett av en ferdigtrent bildemodell. Valgfritt. |
| [properties.py](../../src/ardig/properties.py) | Endring av egenskaper, med reglene i en spesifikasjon kontrollert samtidig. |
| [query.py](../../src/ardig/query.py) | Spørringer: finn objektene som passer med det brukeren skriver. |
| [redraw.py](../../src/ardig/redraw.py) | Tegne en del av grensen på nytt. |
| [repair.py](../../src/ardig/repair.py) | Rette topologien i små steg, som kan vises før de utføres. |
| [rules.py](../../src/ardig/rules.py) | Kontroll av objekter mot regler i en YAML-spesifikasjon. |
| [scan.py](../../src/ardig/scan.py) | Skanning av hele kartet, rute for rute, og hva som er sett. |
| [session.py](../../src/ardig/session.py) | En åpen fil med angring og lagring, uten brukergrensesnitt. |
| [shadows.py](../../src/ardig/shadows.py) | Skyggene i et flybilde løftet, så forslagene kjenner igjen bakken i dem. |
| [sosi.py](../../src/ardig/sosi.py) | Tapsfri lesing og redigering av SOSI-filer. |
| [split.py](../../src/ardig/split.py) | Deling av en flate langs en linje, og av en grense i to. |
| [suggestion_log.py](../../src/ardig/suggestion_log.py) | Loggen over forslagene til videre grenseføring, og hvor godt de traff. |
| [topology.py](../../src/ardig/topology.py) | Felles grenser: kontroll av flater, og flytting og fjerning av punkt. |
| [worklist.py](../../src/ardig/worklist.py) | Arbeidsliste: treffene i et søk, som brukeren blar seg gjennom ett etter ett. |

Reglene for FKB-AR5 står i [fkb-ar5.yaml](../../src/ardig/specs/fkb-ar5.yaml). Kartvinduet ligger i [gui](../../src/ardig/gui).

## Modulene i kartvinduet

Raden til venstre har en knapp for hver modul. Et klikk viser funksjonene og panelene i den. Knappene i panelene og hurtigtastene gjør det samme.

| Modul | Innhold | Kode |
| --- | --- | --- |
| Filer | Åpne, lagre, sikkerhetskopi og fremdrift | [gui/files](../../src/ardig/gui/files) |
| Kartlag | Flybilde, høydemodeller, WMS/WMTS og støttelag | [gui/visualisation](../../src/ardig/gui/visualisation) |
| Visning | Hvordan filen vises, tegnforklaring og zoom | [gui/view](../../src/ardig/gui/view) |
| Redigering | Tegneverktøy, egenskaper, hurtigklasser og registrering | [gui/editing](../../src/ardig/gui/editing) |
| Topologi | Flatedanning, og feil i geometrien og flatene | [gui/topology](../../src/ardig/gui/topology) |
| Kontroll | Merknader på egenskaper og verdier | [gui/control](../../src/ardig/gui/control) |
| Arbeidsflyt | Spørring, arbeidsliste og skanning | [gui/workflow](../../src/ardig/gui/workflow) |
| Visualisering | Eldre og nyere flybilder, 3D og Street View | [gui/visualisation](../../src/ardig/gui/visualisation) |
| Innstillinger | Paneler, hurtigtaster, utseende og pluginer | [gui/settings](../../src/ardig/gui/settings) |
| Hjelp | «Hjelp» og «Dokumentasjon» nederst i raden, med sidene fra `docs` | [gui/guide](../../src/ardig/gui/guide) |

- **[Arbeidsflaten](../../src/ardig/gui/workspace.py)** har filen som er åpen, kartet og det som er valgt. Modulene kjenner den, men ikke hverandre.
- **[Module](../../src/ardig/gui/module.py)** er formen en modul har. Den melder inn funksjoner med ikon og hurtigtast, og paneler, og får vite når en fil åpnes, endres eller lukkes.
- **[Vinduet](../../src/ardig/gui/window.py)** setter modulene sammen, og bestemmer hvor panelene ligger.
- **[test_modules.py](../../tests/test_modules.py)** sier hvilken modul hver fil hører til, og stopper avhengigheter på tvers.

En ny modul legges til i `self.modules` og `in_bar` i vinduet, og panelene får plass i `PLACES`. Da kommer den også i raden til venstre.
