# Query's NLCS Objectgericht (ontologie)

Deze map bevat de SPARQL-query's die bij **NLCS Objectgericht** horen. Vanuit de
objectgericht-ontologie worden **vier publicaties** gemaakt; per publicatie staat
hieronder welke query('s) de inhoud ophalen. Deze koppeling is de werkafspraak
"de juiste query bij de juiste publicatie" en wordt in de query-skills gebruikt.

> De **klassieke** GWSW↔NLCS-mapping (incl. `classificatie-export.rq`) staat apart in
> [`../gwsw-nlcs/`](../gwsw-nlcs/).

## Publicaties → query's

| Publicatie | Query('s) | Haalt op |
|---|---|---|
| **Vocabulaire** | `retrieve-concepts.rq` | alle `owl:Class`-concepten: prefLabel, seeAlso, bovenliggend concept, exactMatch |
| **Ontologie: Concepten** | `retrievePhysicalObjects.rq` (+ `retrieveObjectenZonderStelsel.rq`) | de fysieke objecten (NEN2660 `RealObject`) met matter/activity/aspect + de NLCS-object- en symboolkoppeling |
| **Ontologie: Kenmerken** | `retrieveAspectDomeinwaardelijsten.rq` + `retrieveMaterialen.rq` + `retrieveActiviteiten.rq` | aspecten + hun waardelijsten, materialen (`nen2660:Matter`), activiteiten (`nen2660:Activity`) |
| **Ontologie: Domeinwaarden** | `retrieveDomeinwaarden.rq` | de enumeratie-waardelijsten (`nen2660:EnumerationType`) met hun waarden |

> De indeling is een **werkhypothese**: bij het testen tegen de echte publicaties kan
> blijken dat bv. materialen/activiteiten beter bij *Concepten* passen. De koppeling
> ligt daarom in de skill-/tool-config (makkelijk bij te stellen), niet in de mapstructuur.

## Overige query

- `query objects laagnaam-uri.rq` — NLCS-objecten: de **laagnaam + concept-URI** per
  hoofdgroep (werkt ook rechtstreeks op het NLCS-endpoint). Hoort bij de tekenstandaard-
  objecten, niet bij een van de vier publicaties.

## Let op

- GWSW-labels worden (net als in de klassieke mapping) niet uit de graph gehaald maar uit
  de leesbare URI's geparseerd.
- Login voor het endpoint loopt via de Windows-kluis (`/nlcs-token`).
