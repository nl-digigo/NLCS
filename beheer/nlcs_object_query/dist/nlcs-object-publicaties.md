# NLCS Objectgericht — publicaties & CSV-locaties

Dit bestand houdt bij **per hoofdgroep** welke publicaties er zijn, tegen **welk endpoint**
de bijbehorende query('s) draaien en **waar de CSV-uitvoer** komt. `/query-ontologie-*`
toont dit bestand en vraagt of het nog klopt voordat er gequeryd wordt.

* **Versie-label** (in de bestandsnamen, bv. `concepten-RI-5-0.csv`): `5-0`
* Een **http**-endpoint mag (wordt automatisch `https` + `/sparql`).
* **CSV-uitvoermap** per rij; leeg = je moet `--out-dir` meegeven.
* **Per hoofdgroep** vier regels (Vocabulaire, Concepten, Kenmerken, Domeinwaarden).
  Een nieuwe hoofdgroep = vier regels erbij met die hoofdgroepcode.

| Hoofdgroep | Publicatie | Query('s) | Endpoint | CSV-uitvoermap |
|---|---|---|---|---|
| RI | Vocabulaire | retrieve-concepts.rq | http://hub.laces.tech/digitalbuildingdata/nlcs/test/nlcs-objectstandaard-ri-vocabulaire-test/versions/5-0 | C:/Users/100289/OneDrive - CROW/Documents/GitHub/NLCSdev/tabellen/objectgericht |
| RI | Ontologie: Concepten | kern/retrievePhysicalObjects.rq | http://hub.laces.tech/digitalbuildingdata/nlcs/test/nlcs-objectstandaard-ri-kern-test/versions/5-0 | C:/Users/100289/OneDrive - CROW/Documents/GitHub/NLCSdev/tabellen/objectgericht |
| RI | Ontologie: Kenmerken | ...Aspect... + Materialen + Activiteiten | http://hub.laces.tech/digitalbuildingdata/nlcs/test/nlcs-objectstandaard-ri-kern-test/versions/5-0 | C:/Users/100289/OneDrive - CROW/Documents/GitHub/NLCSdev/tabellen/objectgericht |
| RI | Ontologie: Domeinwaarden | retrieveDomeinwaarden.rq | http://hub.laces.tech/digitalbuildingdata/nlcs/test/nlcs-objectstandaard-ri-domeinwaarden-test/versions/5-0 | C:/Users/100289/OneDrive - CROW/Documents/GitHub/NLCSdev/tabellen/objectgericht |

> De query-koppeling is een **werkhypothese**; schuift een query bij het testen naar een
> andere publicatie, pas dan de tool-config (PUBLICATIONS) aan. Dit bestand houdt de
> hoofdgroepen, publicaties, endpoints en uitvoerlocaties bij.

## Tekenstandaard-publicatie per hoofdgroep (controle 'laagnamen zonder objectlink')

De kwaliteitscontrole **laagnamen zonder objectlink** vergelijkt de NLCS-objecten
(laagnamen) in de **tekenstandaard** met de objecten in de objectstandaard. Daarvoor is de
**publicatie-URI van de tekenstandaard** nodig (de hoofdgroep-publicatie waaruit de
objectstandaard is afgeleid). Laat de regel leeg om die controle over te slaan.

| Hoofdgroep | Tekenstandaard-endpoint |
|---|---|
| RI | http://hub.laces.tech/digitalbuildingdata/nlcs/test/nlcs-test/versions/5-0-3 |
