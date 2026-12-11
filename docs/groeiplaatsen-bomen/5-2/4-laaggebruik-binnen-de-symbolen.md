# Laaggebruik binnen de symbolen

## Afzonderlijke entiteiten

De verschillende geometrische onderdelen worden als afzonderlijke entiteiten en op de daarvoor vastgestelde lagen opgenomen.

| Onderdeel | Laagnaamopbouw |
| --- | --- |
| Boomkroon | [NLCSstatus]-GV-GR-BOOM_KROON-G |
| Boomkroon (arcering) | [NLCSstatus]-GV-GR-BOOM_KROON-V |
| Obstakelvrije ruimte bovengronds | [NLCSstatus]-GV-GR-BOOM_OBSTAKELVRIJ_BOVENGRONDS-G |
| Obstakelvrije ruimte ondergronds (arcering) | [NLCSstatus]-GV-GR-BOOM_OBSTAKELVRIJ_ONDERGRONDS-A |
| Obstakelvrije ruimte ondergronds | [NLCSstatus]-GV-GR-BOOM_OBSTAKELVRIJ_ONDERGRONDS-G |
| Stabiliteitskluit (arcering) | [NLCSstatus]-GV-GR-BOOM_STABILITEITSKLUIT-A |
| Stabiliteitskluit | [NLCSstatus]-GV-GR-BOOM_STABILITEITSKLUIT-G |
| Stampositie | [NLCSstatus]-GV-GR-BOOM_STAMPOSITIE-G |
| Attribuutinformatie | [NLCSstatus]-GV-GR-BOOM_ATT-T[Grootte] |
| Gebruiker specifieke attributen | Gebruiker specifieke attributen |
| Boomnummer | [NLCSstatus]-GV-GR-BOOM_NUMMER_ATT-T[Grootte] |
| Boomsoort | [NLCSstatus]- GV-GR-BOOM_SOORT_ATT-T[Grootte] |
| Boomkroondiameter actueel | [NLCSstatus]-GV-GR-BOOM_KROONDIAMETER_ACTUEEL_ATT-T[Grootte] |

De lagenstructuur moet het selectief tonen van bovengrondse, ondergrondse en tekstuele informatie ondersteunen.

## Laag voor attribuutinformatie

Attribuutinformatie wordt opgenomen op specifiek daarvoor bedoelde [=NLCS=]-lagen, herkenbaar aan de toevoeging _ATT. Hiermee wordt voorkomen dat attribuutinformatie conflicteert met reguliere tekstuele informatie. Afhankelijk van de [=NLCS-status=] wordt de elementcode T18 of T25 toegepast.

De elementcode T[Grootte] blijft gehandhaafd. De toepassing van de toevoeging _ATT dient formeel te worden vastgelegd in de Formele beschrijving [=NLCS=].

Hierdoor kan aanvullende boom gerelateerde informatie in een ontwerptekening centraal worden in- of uitgeschakeld.

## Kleurgebruik en plotpresentatie

Voor **vlakvullingen** worden RGB-kleuren toegepast om een correcte plotpresentatie in combinatie met de standaard gecombineerde [=NLCS=] color/non-color-pentabel mogelijk te maken.

Voor de overige geometrische onderdelen blijven de bestaande [=NLCS=]-kleurinstellingen gehandhaafd.
