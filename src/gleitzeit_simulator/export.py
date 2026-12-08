#!/usr/bin/env python3
"""
Export CES runs - for the comparison page and as a provenance graph.

    python export.py            # the demo: exports/demo_*.json -> exports/

Writes to exports/:
  demo_data.json          trajectories per scenario, for the comparison page
  ces_graph.json          the provenance graph, node-link JSON (networkx, D3)
  ces_graph.graphml       the same graph as GraphML (Gephi, Cytoscape, yEd)
  ces_nodes.csv,          the same graph for Neo4j's importer
  ces_relationships.csv

The graph: states are nodes identified by their hash - a checkpoint shared by
an original and its branches is one node, so the branching tree is in the
graph by itself. A decision connects the state it was taken in to the state
it led to; it has the events it processed (ticks left out), the MRI
allocations it caused and - for a model agent - the model calls behind it.
Runs connect to their decisions and to the run they branch from or continue.
"""
import asyncio
import csv
import json
import os
import sys
from typing import Dict, List
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
from gleitzeit_simulator.branch import task_results
from gleitzeit_simulator import core
from gleitzeit_simulator.scenarios import spondylodiscitis as engine             # noqa: E402

OUT = os.path.join(HERE, "exports")
SKIP_EVENTS = {"tick"}


def h(minutes) -> float:
    return round(minutes / 60, 2)


def load(run_id: str) -> Dict:
    """A run's task results, its records in order, its lineage (if any)."""
    results, ids = asyncio.run(task_results(run_id, with_ids=True))
    records, i = [], 1
    while f"advance#{i}" in results:
        records.append((i, results[f"advance#{i}"]))
        i += 1
    return {"id": run_id, "results": results, "ids": ids, "records": records, "lineage": results.get("lineage")}


def timeline(state: Dict) -> Dict:
    """Per patient, what happened and when (hours) - from the final state."""
    out = {}
    for pid, p in sorted(state["patients"].items()):
        items = []
        for o in p["orders"]:
            items.append({"t": h(o["at"]), "kind": "order", "what": f"{o['what']} ordered"})
        for r in p["results"]:
            label = "labs released" if r["what"] == "labs" else "MRI report released"
            detail = (f"CRP {r['crp_mg_l']} mg/l" if r["what"] == "labs" else r["report"])
            items.append({"t": h(r["released_at"]), "kind": "result", "what": label, "detail": detail})
        for t in p["treatments"]:
            items.append({"t": h(t["at"]), "kind": "treatment", "what": t["what"]})
        for e in p["events"]:
            kind = ("deterioration" if "deterioration" in e["what"] or "sepsis grade" in e["what"]
                    else "event")
            if e["what"] in ("decompression",):
                continue                                     # shown as a treatment
            items.append({"t": h(e["at"]), "kind": kind, "what": e["what"]})
        items.sort(key=lambda x: (x["t"], x["kind"]))
        out[pid] = {"arrived": h(p["arrived"] or 0), "items": items, "outcome": engine.outcome(state, pid)}
    return out


def trajectory(label: str, runs: List[Dict], start_hash: str, start_clock: int = 0) -> Dict:
    """One course - over one run or several (continuations). A decision's
    time is the clock it was taken at: the start's, then each previous record's."""
    decisions, mri = [], []
    clock = start_clock
    for run in runs:
        for n, result in run["records"]:
            r = result["record"]
            decisions.append({"t": h(clock), "decision": r["decision"], "actions": r["applied_actions"],
                              "invalid": r["invalid_actions"], "run": run["id"]})
            clock = r["clock"]
            for a in r["allocations"]:
                mri.append({"patient": a["patient"], "ordered": h(a["ordered_at"]), "start": h(a["slot_start"]),
                            "rank": a["rank"], "competing": a["competing"]})
    final = runs[-1]["records"][-1][1]["state"]
    return {"label": label, "runs": [r["id"] for r in runs], "start_hash": start_hash,
            "final_hash": core.digest(final), "end": final["end"], "horizon_h": h(final["horizon"]),
            "decisions": decisions, "mri": mri, "patients": timeline(final),
            "scan_min": final["scenario"]["mri"]["scan_min"]}


# ---------------------------------------------------------------- the graph

class Graph:
    def __init__(self):
        self.nodes: Dict[str, Dict] = {}
        self.edges: List[Dict] = []

    def node(self, nid: str, label: str, **attrs):
        if nid not in self.nodes:
            self.nodes[nid] = {"id": nid, "label": label, **attrs}
        else:
            self.nodes[nid].update({k: v for k, v in attrs.items() if v is not None})
        return nid

    def edge(self, source: str, target: str, kind: str, **attrs):
        self.edges.append({"source": source, "target": target, "kind": kind, **attrs})


def add_run(g: Graph, run: Dict, kind: str, scenario: str, agent: str):
    rid = g.node(f"run:{run['id']}", "Run", name=run["id"], kind=kind, scenario=scenario, agent=agent)
    lin = run["lineage"]
    if lin:
        g.edge(rid, f"run:{lin['branch_of']}", "CONTINUES" if lin.get("kind") == "continuation" else "BRANCH_OF",
               after_decision=lin["after_decision"], at_state=lin["checkpoint_hash"])
    pending_by_round = {}
    for name, result in run["results"].items():
        if name.startswith("due#"):
            pending_by_round[int(name.split("#")[1])] = [x["patient"] for x in result]
    for n, result in run["records"]:
        r = result["record"]
        before = g.node(f"state:{r['previous_state_hash']}", "State", hash=r["previous_state_hash"])
        after = g.node(f"state:{r['resulting_state_hash']}", "State", hash=r["resulting_state_hash"],
                       clock_h=h(r["clock"]), decisions=r["decision"], done=result["done"])
        did = g.node(f"decision:{run['id']}:{n}", "Decision", run=run["id"], round=n, decision=r["decision"],
                     actions=json.dumps(r["applied_actions"], sort_keys=True),
                     proposed=json.dumps(r["proposed_actions"], sort_keys=True),
                     invalid=json.dumps(r["invalid_actions"], sort_keys=True), action_hash=r["action_hash"],
                     agents=json.dumps(r.get("agents"), sort_keys=True), task_id=run.get("ids", {}).get(f"advance#{n}"),
                     engine_commit=(r.get("engine") or {}).get("commit"), engine_dirty=(r.get("engine") or {}).get("dirty"),
                     scenario_hash=r.get("scenario_hash"))
        g.edge(rid, did, "CONTAINS")
        g.edge(before, did, "DECIDED_IN")
        g.edge(did, after, "LED_TO", clock_h=h(r["clock"]))
        for i, e in enumerate(r["processed_events"]):
            if e["kind"] in SKIP_EVENTS or (e["kind"] == "decision" and e.get("reason") == "reassessment"):
                continue
            eid = g.node(f"event:{run['id']}:{n}:{i}", "Event", kind=e["kind"], patient=e.get("patient"),
                         at_h=h(e["at"]), reason=e.get("reason"))
            g.edge(did, eid, "PROCESSED")
        for a in r["allocations"]:
            aid = g.node(f"allocation:{run['id']}:{n}:{a['patient']}", "Allocation", resource="MRI",
                         patient=a["patient"], slot_start_h=h(a["slot_start"]), rank=a["rank"],
                         competing=a["competing"], rule=a["rule"])
            g.edge(did, aid, "ALLOCATED")
        for i, pid in enumerate(pending_by_round.get(n, [])):
            call = run["results"].get(f"agent#{n}[{i}]")
            if call is not None:
                cid = g.node(f"modelcall:{run['id']}:{n}:{i}", "ModelCall", patient=pid,
                             model=call.get("model"), model_digest=call.get("model_digest"),
                             options=json.dumps(call.get("options"), sort_keys=True),
                             model_parameters=json.dumps(call.get("model_parameters"), sort_keys=True),
                             answer=(call.get("response") or "")[:300],
                             tokens_in=call.get("prompt_eval_count"), tokens_out=call.get("eval_count"),
                             task_id=run.get("ids", {}).get(f"agent#{n}[{i}]"))
                g.edge(cid, did, "PROPOSED")


def write_graph(g: Graph, stem: str):
    nodes = list(g.nodes.values())
    with open(os.path.join(OUT, f"{stem}.json"), "w") as f:
        json.dump({"directed": True, "multigraph": True, "graph": {"name": "CES provenance"},
                   "nodes": nodes, "links": g.edges}, f, indent=1)
    # GraphML: every attribute a string key (types kept simple for every reader)
    node_keys = sorted({k for n in nodes for k in n if k != "id"})
    edge_keys = sorted({k for e in g.edges for k in e if k not in ("source", "target")})
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">']
    lines += [f'  <key id="n_{k}" for="node" attr.name="{k}" attr.type="string"/>' for k in node_keys]
    lines += [f'  <key id="e_{k}" for="edge" attr.name="{k}" attr.type="string"/>' for k in edge_keys]
    lines.append('  <graph id="ces" edgedefault="directed">')
    for n in nodes:
        lines.append(f'    <node id="{escape(n["id"], {chr(34): "&quot;"})}">')
        lines += [f'      <data key="n_{k}">{escape(str(v))}</data>' for k, v in n.items() if k != "id" and v is not None]
        lines.append("    </node>")
    for i, e in enumerate(g.edges):
        lines.append(f'    <edge id="e{i}" source="{escape(e["source"], {chr(34): "&quot;"})}" '
                     f'target="{escape(e["target"], {chr(34): "&quot;"})}">')
        lines += [f'      <data key="e_{k}">{escape(str(v))}</data>' for k, v in e.items()
                  if k not in ("source", "target") and v is not None]
        lines.append("    </edge>")
    lines += ["  </graph>", "</graphml>"]
    with open(os.path.join(OUT, f"{stem}.graphml"), "w") as f:
        f.write("\n".join(lines) + "\n")
    # Neo4j admin import: nodes with :ID and :LABEL, relationships with :START_ID, :END_ID, :TYPE
    props = [k for k in node_keys if k != "label"]
    with open(os.path.join(OUT, "ces_nodes.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id:ID", ":LABEL"] + props)
        for n in nodes:
            w.writerow([n["id"], n["label"]] + ["" if n.get(k) is None else n.get(k) for k in props])
    rel_props = [k for k in edge_keys if k != "kind"]
    with open(os.path.join(OUT, "ces_relationships.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow([":START_ID", ":END_ID", ":TYPE"] + rel_props)
        for e in g.edges:
            w.writerow([e["source"], e["target"], e["kind"]] + ["" if e.get(k) is None else e.get(k) for k in rel_props])


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    branches = json.load(open(os.path.join(OUT, "demo_branch_runs.json")))
    two = json.load(open(os.path.join(OUT, "demo_two_patients_runs.json")))
    model_runs = sys.argv[1:] or json.load(open(os.path.join(OUT, "demo_model_runs.json")))["runs"]

    g = Graph()
    original = load(branches["original"])
    add_run(g, original, "original", "branches", "mri_now")
    checkpoint = original["records"][branches["after"] - 1][1]["record"]["resulting_state_hash"]
    course = [trajectory("Original (MRI now)", [original], original["records"][0][1]["record"]["previous_state_hash"])]
    names = {"mri_now": "Branch: MRI now", "mri_12h": "Branch: MRI after 12 h", "no_mri": "Branch: no MRI"}
    for policy, rid in branches["branches"].items():
        run = load(rid)
        add_run(g, run, "branch", "branches", policy)
        course.append(trajectory(names[policy], [run], checkpoint,
                                 original["records"][branches["after"] - 1][1]["record"]["clock"]))

    two_runs = [load(r) for r in two["runs"]]
    for i, run in enumerate(two_runs):
        add_run(g, run, "original" if i == 0 else "continuation", "two_patients", "mri_now")
    model = [load(r) for r in model_runs]
    for i, run in enumerate(model):
        add_run(g, run, "original" if i == 0 else "continuation", "model_agent", "ollama:qwen3.5:4b")

    data = {
        "scenario": engine.SCENARIO["name"], "scenario_version": engine.SCENARIO["version"],
        "allocation_rule": engine.ALLOCATION_RULE,
        "branching": {"original": branches["original"], "after_decision": branches["after"],
                      "checkpoint_hash": checkpoint, "checkpoint_h": None, "trajectories": course},
        "two_patients": trajectory("Two patients, one MRI (MRI now)", two_runs,
                                   two_runs[0]["records"][0][1]["record"]["previous_state_hash"]),
        "model_agent": trajectory("Two patients, qwen3.5:4b as the agent", model,
                                  model[0]["records"][0][1]["record"]["previous_state_hash"]),
        "graph": {"nodes": len(g.nodes), "edges": len(g.edges),
                  "by_label": {lab: sum(1 for n in g.nodes.values() if n["label"] == lab)
                               for lab in sorted({n["label"] for n in g.nodes.values()})}},
    }
    data["branching"]["checkpoint_h"] = h(original["records"][branches["after"] - 1][1]["record"]["clock"])
    with open(os.path.join(OUT, "demo_data.json"), "w") as f:
        json.dump(data, f, indent=1)
    write_graph(g, "ces_graph")
    shared = sum(1 for e in g.edges if e["kind"] == "DECIDED_IN" and e["source"] == f"state:{checkpoint}")
    print(json.dumps({"graph": data["graph"], "checkpoint_node_has_decisions_from_runs": shared,
                      "files": sorted(os.listdir(OUT))}, indent=1))
