# Definities

<!-- Gegenereerd uit begrippen-en-definities.md: alleen de begrippen die in dit document voorkomen. Niet handmatig bijwerken — pas het centrale brondocument aan en draai /respec-nieuw opnieuw. -->

<dl data-sort>

<dt><dfn data-lt="NLCS|Nederlandse CAD Standaard|Nederlandse CAD-standaard">NLCS</dfn></dt>
<dd>
De <abbr title="Nederlandse CAD Standaard">NLCS</abbr> is een 2D-tekenstandaard voor de openbare ruimte en infrastructuur. Deze open standaard bevat afspraken voor het omgaan met metadata, digitaal tekenen, het uiterlijk van de tekening en de coderingssystematiek en lagenstructuur van tekenwerk.
</dd>

<dt><dfn data-lt="CAD-model|CAD model|CAD-modellen">CAD-model</dfn></dt>
<dd>
Een digitaal model waarin de informatie van een tekening in een lagenstructuur volgens de [=NLCS=] is geordend.
</dd>

<dt><dfn data-lt="STATUS|Status|NLCS-status|NLCS-statussen|NLCS_Status|statusletter">NLCS-status</dfn></dt>
<dd>
De NLCS-status geeft per object de situatie binnen het project aan. Waarden: B (Bestaand) — bestaande situatie die binnen het project ongewijzigd wordt gehandhaafd; N (Nieuw) — nieuwe situatie ten opzichte van de startsituatie, nog niet als gerealiseerd vastgelegd; G (Te wijzigen) — bestaande situatie met een voorgenomen wijziging, met behoud van objectidentiteit; V (Te verwijderen) — bestaande situatie waarvan verwijdering is voorgenomen; R (Revisie) — vastgestelde en vastgelegde toevoeging, wijziging of verwijdering; T (Tijdelijk) — situatie die tijdelijk binnen het project wordt aangebracht; X (Onafhankelijk) — onafhankelijk van status of fase. Status G is in de netbeheer-uitbreiding ([=NLCS++=]) toegevoegd; een numerieke substatus (01–99) is toegestaan.
</dd>

<dt><dfn data-lt="Revisie">Revisie</dfn></dt>
<dd>
De vastlegging van de feitelijke situatie na uitvoering van werkzaamheden, gerelateerd aan de startsituatie van het project. Een revisie als informatieproduct kan zowel B- als R-objecten bevatten.
</dd>

<dt><dfn data-lt="Deelrevisie">Deelrevisie</dfn></dt>
<dd>
Revisie van een gedeelte van de werkzaamheden; ontwerp- en revisie-informatie kunnen gelijktijdig in één [=CAD-model=] aanwezig zijn. Alleen het object of objectdeel waarvan de feitelijke situatie is vastgesteld wordt naar de revisiecombinatie omgezet.
</dd>

<dt><dfn data-lt="Bedrijfstoestand|bedrijfstoestanden">Bedrijfstoestand</dfn></dt>
<dd>
De bekende functionele toestand van een object, zoals IN BEDRIJF, RESERVE, VERLATEN of GEEN. In het ontwerp blijft bij bestaande objecten de oorspronkelijke bedrijfstoestand behouden; in de revisie wordt de feitelijke bedrijfstoestand vastgelegd.
</dd>

<dt><dfn data-lt="Bedrijfstoestandgroep|bedrijfstoestandgroepen|btg">Bedrijfstoestandgroep</dfn></dt>
<dd>
Een herbruikbare koppeltabel (kolom btg in de NLCS-objectentabel) die de toegestane combinaties van [=NLCS-status=] en [=Bedrijfstoestand=] en de bijbehorende presentatie-eigenschappen voor een object vastlegt.
</dd>

<dt><dfn data-lt="Bewerkinggroep|bewerkinggroepen|bwg">Bewerkinggroep</dfn></dt>
<dd>
Een herbruikbare koppeltabel (kolom bwg in de NLCS-objectentabel) die de toegestane bewerkingen, de bijbehorende uitgevoerde bewerkingen (voltooid deelwoord) en de presentatie-eigenschappen voor een object vastlegt.
</dd>

<dt><dfn data-lt="Bewerking|bewerkingen">Bewerking</dfn></dt>
<dd>
Positie in de NLCS-laagnaam die aangeeft welke bewerking een object ondergaat (bv. RELINEN, VERPLAATSEN). In de revisie wordt de uitgevoerde bewerking vastgelegd als voltooid deelwoord (bv. GERELINED, VERPLAATST), volgens een centraal beheerde mapping.
</dd>

<dt><dfn data-lt="DISCIPLINE|Discipline">DISCIPLINE</dfn></dt>
<dd>
Positie in de NLCS-laagnaam die het vakgebied aanduidt (Formele Beschrijving NLCS § 5.1.2). De functie van DISCIPLINE blijft in de netbeheer-uitbreiding ongewijzigd.
</dd>

<dt><dfn data-lt="NLCS++|NLCS Netbeheer-uitbreiding">NLCS++</dfn></dt>
<dd>
Werktitel voor de harmonisatie van NLCS Drinkwater en NLCS Netbeheer, waarin de [=NLCS-status=] wordt uitgebreid met status G en met [=Bedrijfstoestandgroep=]en en [=Bewerkinggroep=]en.
</dd>

<dt><dfn data-lt="IMKL">IMKL</dfn></dt>
<dd>
Het Informatiemodel Kabel en Leidingen (<abbr title="Informatiemodel Kabel en Leidingen">IMKL</abbr>) biedt een gemeenschappelijk begrippenkader voor gegevensuitwisseling voor werkzaamheden aan Kabels en Leidingen. De bijbehorende gegevens worden gedeeld via het KLIC portaal. Het informatiemodel is gebaseerd op NEN 3610 en daarmee onderdeel van de NEN 3610 familie. In beheer bij Geonovum.
</dd>

</dl>
