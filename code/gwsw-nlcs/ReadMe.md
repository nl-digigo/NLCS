De query's in deze map horen bij de **klassieke GWSW↔NLCS-mapping** (NLCS Rioleringen).

> De query's voor de **objectgericht-ontologie** (de vier publicaties Vocabulaire /
> Ontologie: Concepten / Kenmerken / Domeinwaarden), waaronder `retrieve-concepts.rq`,
> zijn verplaatst naar [`../nlcs-object/`](../nlcs-object/). Zie de ReadMe daar.

## Inhoud

- `GWSW-NLCS mapping tabel.rq` — de GWSW→NLCS-mappingtabel (Stelsel/Type/Laagnaam/Symbool).
- `GWSW-NLCS mapping tabel met NLCS-ID.rq` — idem, met de NLCS-ID erbij.
- `GWSW-NLCS mapping via classificatie-RI (overerving).rq` — mapping via de classificatie-RI,
  mét overerving langs de objectboom.
- `classificatie-export.rq` — export van de classificatie-RI.

## GWSW-NLCS mapping tabel.rq

Output voorbeeld:

|  nameGWSWStelselType  |  "GwswStelselType"  |  "nameGWSWType"  |  "GwswType"  |  "nameStelselType"  |  "nameNLCSLaagnaam" | "NLCSLaagnaam" | "nameNLCSSymbool"  | "NLCSSymbool"  |
|  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |  ---  |
| Drainagestelsel	| http://data.gwsw.nl/1.6/totaal/Drainagestelsel |	Hulpstuk |	http://data.gwsw.nl/1.6/totaal/Hulpstuk |	DRAINAGE |	DRAINAGE_HULPSTUK |	http://digitalbuildingdata.tech/nlcs/def/69a1128e-1a85-4d08-97db-2abc6d313804 |	SRI-HULP |	http://digitalbuildingdata.tech/nlcs/def/47df2747-2f14-478d-a38b-78850d160fe4 |

* Let op: GWSW-labels worden niet via de graph opgehaald maar uit de leesbare URI's geparseerd.
