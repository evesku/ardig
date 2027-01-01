# Spørring, arbeidsliste og skanning

Slik går du gjennom en fil uten å hoppe over noe.

## Spørring

«Spørring» finner flater, grenser og punkter etter egenskaper og størrelse. Trykk **Ctrl+E**, og skriv det du leter etter. Treffene blir lilla i kartet mens du skriver, og panelet viser antallet og det samlede arealet:

| Du skriver | Du finner |
| --- | --- |
| `fulldyrka jord < 2 daa` | små flater med fulldyrka jord |
| `skog og bonitet høy eller særs høy` | skog med høy eller særs høy bonitet |
| `myr eller skog under 2 daa` | små flater av begge slag |
| `synbarhet > 0 og lengde > 200` | lange grenser som er dårlig synlige |
| `datafangstdato < 2015` | det som er registrert før 2015 |
| `mangler opphav` | objekter uten opphav, av typene som ellers har det |
| `nr 1843` | objektet med det nummeret |

- **Enter** går til det første treffet, **Ctrl+G** til det neste og **Ctrl+Shift+G** til det forrige. En flate blir valgt, så hurtigklassene virker med en gang.
- **Ctrl+A** velger alle flatene i treffene, så du kan endre dem samlet.
- **Tab** setter inn det første forslaget, og piltastene velger et annet. Er feltet tomt, står de siste spørringene øverst. Esc tømmer feltet.

Linjen under feltet viser hvordan spørringen ble forstått. Du kan bruke navnene på kodene eller kodene selv, og alle egenskapene i filen. Tegnene er `=`, `!=`, `<`, `<=`, `>` og `>=`, og du kan også skrive «under» og «over». `*` står for hva som helst i en verdi. «og» binder sterkere enn «eller», og parenteser virker. Areal er i dekar hvis du ikke skriver m² eller ha, og lengde er i meter. `ikke skog` gir de andre flatene, og ikke grensene, for de har ingen arealtype. Treffene følger med når du endrer noe.

`mangler påkrevd` finner alt som mangler minst én påkrevd egenskap, også arealtype, treslag, bonitet eller grunnforhold.

### Endre alle treff

Har du glemt datoene på det du har digitalisert, kan du fylle dem inn på alt samtidig:

1. Lag en spørring på det som skal endres, for eksempel `mangler datafangstdato`.
2. Trykk på «Endre alle treff» under «Lag arbeidsliste», eller **Ctrl+Shift+A**.
3. Fyll ut egenskapene. Tomme felt endres ikke. Knappen øverst sier hvor mange flater, grenser og punkter som endres, og under feltene står det for hver verdi.
4. Trykk på «Endre», eller **Enter**. **Esc** eller «Avbryt» lukker skjemaet uten å endre noe.

Bare objekter som mangler en verdi får den. Kryss av for «Overskriv verdier som finnes» for å gi alle verdien. Eldre filer kan ha hele `KVALITET` på én linje, og da kan målemetode, nøyaktighet og synbarhet ikke endres på de objektene. En egenskap som ikke hører til en objekttype, hoppes over, så en fiktiv grense får for eksempel ikke verifiseringsdato. Du kan fylle ut de påkrevde egenskapene, friteksten og informasjonen, men ikke arealtype, treslag, bonitet og grunnforhold. De endrer du for flatene med **Ctrl+A** og listene i egenskapspanelet. Initialene under «Registrering» settes foran friteksten, og fotodatoen brukes ikke her. Hele endringen angres med **Ctrl+Z**.

## Arbeidsliste

«Lag arbeidsliste» under treffene, eller **Ctrl+Enter**, gjør dem til en arbeidsliste, og går til det første. Så blar du deg gjennom:

- **Mellomrom** går til den neste, og **Shift+Mellomrom** til den forrige. Etter den siste kommer den første.
- **Z** godkjenner det du er på, eller fjerner godkjenningen. Kartet blir stående. Det er frivillig å bruke, og mellomrom hopper over det som er godkjent. Har du valgt flere flater i listen, gjelder det alle.
- Knappene i panelet gjør det samme. Der kan du også begynne på nytt.
- Under knappene står objektene i listen, med hake ved de godkjente. Klikk på et for å gå dit.

De godkjente merkes også i kartet: flater med tynn grønn skravur, punkter med en grønn hake ved siden av, og grenser i listen med en grønn strek. **Shift+Z** («Godkjente i kartet» under Arbeidsflyt) slår merkingen av og på. «Bare grenser» skjuler den.

«Jordbruksarealer» er en ferdig spørring på arealtype 21, 22 og 23. Knappen ligger i spørringen når feltet er tomt, og i fanen «Arbeidsliste» til du har laget en liste. Der lager den listen med en gang. Den står under `arbeidsliste` i spesifikasjonen.

Listen går i striper fram og tilbake fra nord mot sør, og kan også ha grenser og punkter. Kartet beholder målestokken din så lenge flaten får plass og ikke blir for liten. Flaten er valgt når du kommer til den, så hurtigklassene virker med en gang, også når «Tegn om» er på. Tegneverktøyet du bruker er på til du trykker Esc. Listen følger søket: det som ikke passer lenger etter en endring, går ut, og det som begynner å passe, kommer inn.

ARDig husker hvor du er og hva du har godkjent til neste gang du åpner filen, eller filen du har lagret endringene i. Hver spørring har sin egen framdrift, så du kan bytte liste og komme tilbake. Det ligger i en liten fil ved siden av SOSI-filen, `dinfil.sos.ardig.json`. Ta den med når du flytter filen til en annen maskin, så fortsetter du der du slapp. Kan ARDig ikke skrive i mappen, ligger det i en egen mappe på maskinen.

## Skanning

«Skanning» tar deg over hele kartet, rute for rute:

- Zoom til målestokken du vil bruke, og trykk **R**. Rutene går i striper fra nord mot sør, og overlapper litt.
- **Mellomrom** merker ruten som sett og går til den neste, og **Shift+Mellomrom** går tilbake. Har du zoomet inn for å se nærmere på noe, går den neste ruten tilbake til målestokken du skanner i.
- Vil du bruke en annen målestokk videre, zoomer du og trykker R igjen. R uten å ha zoomet avslutter.

Oversikten i panelet viser hva du har sett og hvor du er, og et klikk i den flytter kartet. Steder uten flater hoppes over. ARDig husker også hva du har sett til neste gang.
