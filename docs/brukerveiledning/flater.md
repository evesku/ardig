# Data uten flater

Filer med bare grenser og punkter, og flatedanning.

«Vis uten flater» (Ø) bytter mellom flatene og visningen uten flater, også når alle flatene er dannet. Da ser du bare grensene og signaturene, tegnet etter reglene i FYSAK. Dataene er de samme, og du kan velge og endre alt som før. Trykk Ø igjen for å få tilbake flatene. Knappen «Uten flater» ligger på linjen for visning over kartet. Valget huskes ikke når du åpner en ny fil. «Fjern flater» er noe annet, for den endrer dataene.

Filer med bare grenser og punkt, der hvert punkt har egenskapene til området det ligger i, kan åpnes og redigeres uten å danne flater først. Da tegnes grensene og punktene etter reglene i FYSAK for AR5, på grå bakgrunn. Tegnforklaringen viser strekene som er i bruk.

- **Endre klassen:** Klikk på et punkt for å velge det. Panelet, hurtigklassene, arbeidslisten og skanningen virker som for flater.
- **Flytte:** Klikk på punktet eller grensen først, og dra etterpå i punktet, eller i et punkt på grensen.
- **«Ny grense» (G)** tegner en grense. Klikker du på startpunktet etter minst tre punkt, lukkes den til en ring og er ferdig. Grensene den møter, deles der. Krysser streken seg selv, blir det knutepunkt i krysset også der. Går den tilbake oppå seg selv, blir den avvist. «Tegn om» virker også.
- **«Nytt punkt» (N)** setter et punkt med klassen du velger med Alt+1 til Alt+9, C eller V. Signaturen til klassen står ved siden av pekeren, og klassen er framhevet blant hurtigklassene, så du ser hva du setter før du klikker. Verktøyet begynner med klassen du brukte sist.
- **«Slett grense»** og **«Slett punkt»** sletter det du har klikket på. Tasten **Delete** gjør det samme.

«Dann flater» lager en flate rundt hvert punkt. Grenser som krysser eller treffer hverandre, deles først. Et område uten punkt, eller med flere, blir stående. Et område som bare er omgitt av grenser med `LTEMA` 9101 eller `KantUtsnitt` hører ikke til kommunen, og skal ikke ha punkt. Er det noe som må rettes, åpnes «Topologi» med feilene. Rett dem, og trykk «Dann flater» en gang til. Arealer og minstearealer vises først når flatene er dannet.

Du kan også ta ett område om gangen:

- **«Dann flate» (Shift+F)** danner flatene rundt punktene som er valgt, i ett steg. Er ingen punkt valgt, danner den bare flaten du klikker i, av punktet der. Bare grensene rundt området deles, og flaten blir valgt, så hurtigklassene gjelder den. Kan den ikke dannes, får du vite hvorfor, og ingenting endres.
- **«Fjern flate»** gjør de valgte flatene, eller den under pekeren, om til punktet sitt igjen. Punktene står igjen som valgt. Den har ingen hurtigtast før du velger en selv.

Er alle flatene dannet, heter funksjonen «Fjern flater». Den gjør hver flate om til punktet sitt igjen, med samme serienummer og egenskaper. Grensene er urørt. Begge deler kan angres, og ingen av dem har en hurtigtast før du velger en selv.

Symbolene ved punktene er tegn i skriften ARsymboler. Den kommer [fra NIBIO](../../src/ardig/gui/fonts/LESMEG.md) og følger med ARDig.

Tegnereglene ligger i [fysak.py](../../src/ardig/fysak.py).
