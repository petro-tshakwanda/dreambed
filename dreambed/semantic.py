"""Semantic view of the shop floor: twin state as SOSA/QUDT triples, answered through a read-only SPARQL gate."""
import time
from rdflib import Graph, Literal, Namespace, RDF, RDFS, URIRef
from rdflib.namespace import XSD, SOSA
from rdflib.plugins.sparql import prepareQuery

AM = Namespace("http://semantic-iot.org/am/ontology#"); D = Namespace("urn:dream:"); QUDT = Namespace("http://qudt.org/schema/qudt/"); UNIT = Namespace("http://qudt.org/vocab/unit/")
UNITS = dict(hot="DEG_C", bed="DEG_C", temp="DEG_C", melt="DEG_C", vib="MilliM-PER-SEC", rh="PERCENT", energy="J", spindle="REV-PER-MIN", laser="W")
CQ = {
    "jobs_with_hot_nozzle": """SELECT ?job ?m ?v WHERE { ?j a am:BuildJob; rdfs:label ?job; am:usesMachine ?m . ?s am:isAttachedToMachine ?m; sosa:observes <urn:dream:prop/hot> .
        ?o sosa:madeBySensor ?s; sosa:hasSimpleResult ?v . FILTER(?v > 240) }""",
    "idle_printers": "SELECT ?m WHERE { ?m a am:Printer; am:state ?s . FILTER(?s IN ('Operational','READY')) }",
    "sensor_inventory": "SELECT ?m (COUNT(?s) AS ?n) WHERE { ?s am:isAttachedToMachine ?m } GROUP BY ?m"}


def build(twins, kinds):
    g = Graph(); g.bind("am", AM); g.bind("sosa", SOSA); g.add((AM.Printer, RDFS.subClassOf, AM.Machine))
    for n, t in twins.items():
        m = D[n]; g.add((m, RDF.type, AM.Printer if kinds[n] in ("printer", "lpbf") else AM.Machine)); g.add((m, AM.state, Literal(t["v"].get("state", "?"))))
        if t["v"].get("job"): j = D["job/" + t["v"]["job"]]; g.add((j, RDF.type, AM.BuildJob)); g.add((j, RDFS.label, Literal(t["v"]["job"]))); g.add((j, AM.usesMachine, m))
        for k, u in UNITS.items():
            if isinstance(t["v"].get(k), (int, float)):
                s, o = D[f"{n}/{k}"], D[f"{n}/{k}/{t['seq']}"]
                for x in ((s, RDF.type, SOSA.Sensor), (s, AM.isAttachedToMachine, m), (s, SOSA.observes, D["prop/" + k]), (o, RDF.type, SOSA.Observation), (o, SOSA.madeBySensor, s), (o, SOSA.hasSimpleResult, Literal(float(t["v"][k]))), (o, QUDT.unit, UNIT[u]),
                          (o, SOSA.resultTime, Literal(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t["t"])), datatype=XSD.dateTime))): g.add(x)
    return g


def query(g, q):
    """prepareQuery accepts queries only: an update, LOAD or CLEAR fails to parse and never reaches the store. SERVICE is refused."""
    if len(q) > 4000 or "SERVICE" in q.upper(): raise ValueError("query refused")
    r = g.query(prepareQuery(q, initNs=dict(am=AM, sosa=SOSA, rdfs=RDFS, qudt=QUDT)))
    return [[str(c) for c in row] for i, row in zip(range(1000), r)] if r.type == "SELECT" else bool(r.askAnswer) if r.type == "ASK" else "unsupported"
