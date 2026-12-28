import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "nlcs_token"))
import nlcs_sparql
EP = "https://hub.laces.tech/digitalbuildingdata/nlcs/test/nlcs-objectstandaard-ri-minimale-dataset-revisie-test/versions/5-0"
Q = r'''PREFIX owl: <http://www.w3.org/2002/07/owl#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX skos: <http://www.w3.org/2004/02/skos/core#>

SELECT DISTINCT ?concept ?conceptName ?soort ?kenmerk ?waarde ?minimum
WHERE {
  ?concept a owl:Class ; skos:prefLabel ?conceptName .
  FILTER(CONTAINS(STR(?concept), "http://digitalbuildingdata.tech/nlcs-class/revisie/"))
  {
    ?concept rdfs:subClassOf ?r .
    ?r owl:onClass ?doel ; owl:minQualifiedCardinality ?minimum .
    FILTER(?minimum > 0)
    OPTIONAL { ?r owl:onProperty ?prop . ?prop skos:prefLabel ?propName }
    OPTIONAL { ?doel skos:prefLabel ?doelName }
    BIND("materiaal" AS ?soort)
    BIND(COALESCE(?propName, "") AS ?kenmerk)
    BIND(COALESCE(?doelName, STR(?doel)) AS ?waarde)
  } UNION {
    ?concept rdfs:subClassOf ?r2 .
    ?r2 owl:onProperty ?prop2 ; owl:hasValue ?val .
    OPTIONAL { ?prop2 skos:prefLabel ?propName2 }
    OPTIONAL { ?val skos:prefLabel ?valName2 }
    BIND("kenmerk" AS ?soort)
    BIND(COALESCE(?propName2, STR(?prop2)) AS ?kenmerk)
    BIND(COALESCE(?valName2, STR(?val)) AS ?waarde)
    BIND("" AS ?minimum)
  }
}
ORDER BY ?conceptName ?soort ?kenmerk'''
ep = nlcs_sparql.normalize_endpoint(EP)
k, s = nlcs_sparql.get_credentials(ep)
csv = nlcs_sparql.run_sparql(ep, Q, k, s)
rows = [r for r in csv.splitlines() if r.strip()]
print("rijen:", len(rows)-1)
for r in rows[:24]: print("  ", r)
