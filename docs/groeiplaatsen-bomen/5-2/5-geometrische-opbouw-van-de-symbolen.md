# Geometrische opbouw van de symbolen

Ieder statisch CAD-symbool bevat de hieronder beschreven geometrische onderdelen.

<figure>
<img src="../../media/boomsymbool-geometrische-opbouw.png" alt="Boomsymbool met een centraal kruis als stampositie, een gearceerd centraal cirkeltje, een groen gevulde boomkroon en een dunne buitenste contourcirkel.">
<figcaption>Geometrische opbouw van een statisch boomsymbool: de stampositie (kruis in het hart), de boomkroon (groene vlakvulling), de centrale ondergrondse ruimte en de obstakelvrije ruimte (buitenste cirkel).</figcaption>
</figure>

## Stampositie

Het hart van de stam wordt weergegeven door middel van een kruis.

Dit punt geldt als:

* invoegpunt van het symbool;

* middelpunt van de boomkroon;

* referentiepunt voor de boven- en ondergrondse ruimtereserveringen.

## Boomkroondiameter

De geometrische boomkroondiameter wordt bepaald op basis van de waarden uit

**Bijlage 1.2 Kengetallen bomenontwerp, Handboek Bomen 2026****.**

Wanneer in de brontabel een diameterklasse als bereik is opgenomen, wordt voor het CAD-symbool de **vastgestelde gemiddelde waarde** uit de gevalideerde brontabel toegepast.

Deze waarde bepaalt de diameter van de weergegeven boomkroon in het symbool.

Voor gesloten diameterklassen wordt het rekenkundig gemiddelde van de onder- en bovengrens toegepast. Voor waarden met uitsluitend een bovengrens wordt deze bovengrens als representatieve waarde toegepast. Voor waarden met uitsluitend een ondergrens wordt deze ondergrens als representatieve waarde toegepast.

Daarbij geldt als voorbeeld:

* (10–15) wordt 12,5;

* ≥25 wordt 25;

* <5 wordt 5.

De **geometrisch** weergegeven boomkroondiameter heeft uitsluitend betrekking op het beoogde **eindbeeld**. Actuele boomkroondiameter wordt enkel als attribuut informatie en onafhankelijk van de eindbeeldsymboliek vastgelegd.

## Obstakelvrije ruimte bovengronds

De obstakelvrije ruimte bovengronds wordt afgeleid van de boomkroondiameter volgens de formule:

**Obstakelvrije ruimte bovengronds = boomkroondiameter × 0,6**

De uitkomst wordt vanuit het hart van de stam geometrisch in het symbool verwerkt.

De ruimte bovengronds wordt weergegeven met een continuous lijntype.

<figure>
<img src="../../media/boomsymbool-geometrische-opbouw.png" alt="Boomsymbool waarbij de buitenste cirkel de obstakelvrije ruimte bovengronds markeert rondom de groen gevulde boomkroon.">
<figcaption>De obstakelvrije ruimte bovengronds (buitenste cirkel), afgeleid van de boomkroondiameter en weergegeven met een continuous lijntype.</figcaption>
</figure>

## Stabiliteitskluit

De afmeting van de stabiliteitskluit wordt rechtstreeks overgenomen uit de gevalideerde brontabel.

De stabiliteitskluit wordt als afzonderlijke geometrische entiteit opgenomen, zodat deze onafhankelijk zichtbaar kan worden gemaakt.

## Obstakelvrije ruimte ondergronds

De straal van de ondergrondse obstakelvrije ruimte is gelijk aan de straal van de stabiliteitskluit.
