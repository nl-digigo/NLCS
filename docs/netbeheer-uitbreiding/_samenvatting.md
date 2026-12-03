# Samenvatting

Binnen de [=NLCS=] bestaat behoefte aan een eenduidig onderscheid tussen **nieuw** toe te voegen objecten en **wijzigingen** aan bestaande objecten. 
Vanuit netbeheer is hieraan de wens toegevoegd om ontwerp en [=deelrevisie=] binnen één [=CAD-model=] te kunnen onderscheiden, zonder aanvullende objectidentificatie als voorwaarde voor selectie op laagniveau. 

De gekozen oplossingsrichting is een **beperkte uitbreiding** van de [=NLCS=] met [=status=] **G**, in combinatie met een **aangescherpte toepassing** van [=status=] R en de positie [=BEWERKING=]. De bestaande laagstructuur en de functie van [=DISCIPLINE=] blijven behouden. 

De aard van de uitgevoerde mutatie wordt in de [=revisie=] afgeleid uit de combinatie van [=status=] en uitgevoerde [=bewerking=].

<style>
  /* Stijlen voor tabel 3 met class "tabel3" */
  .tabel3 {
    border-collapse: collapse;
  }
  .tabel3 th, .tabel3 td {
    border: 1px solid black;
    padding: 8px;
  }
  .tabel3 tr:nth-child(1) {
    background-color: lightblue;
  }
</style>

<table class="tabel3">
  <tr>
    <th>Mutatie</th>
    <th>Ontwerp</th>
    <th>Revisie</th>
  </tr>
  <tr>
    <td>Handhaven</td>
    <td>B</td>
    <td>B</td>
  </tr>
  <tr>
    <td>Toevoegen</td>
    <td>N</td>
    <td>R zonder bewerking</td>
  </tr>
  <tr>
    <td>Wijzigen</td>
    <td>G + bewerking</td>
    <td>R + uitgevoerde bewerking</td>
  </tr>
  <tr>
    <td>Verwijderen</td>
    <td>V</td>
    <td>R + VERWIJDERD</td>
  </tr>
</table>

De uitbreiding wordt technisch ondersteund door **[=bedrijfstoestandgroepen=]** (*[=btg=]*), **[=bewerkinggroepen=]** (*[=bwg=]*) en vastgelegde wisselregels. Daarmee wordt het dupliceren van objectdefinities beperkt en kan software geldige lagen genereren, valideren en selectief omzetten.

De oplossing is gekozen vanuit **minimale impact op de bestaande gebruikers**. De technische impact op software, de omgang met bestaande R-, N- en T-lagen en enkele uitzonderingssituaties moeten nog worden gevalideerd. 
Dit eindrapport legt de gekozen richting vast; het is geen formeel goedgekeurde wijziging van de [=NLCS=].
