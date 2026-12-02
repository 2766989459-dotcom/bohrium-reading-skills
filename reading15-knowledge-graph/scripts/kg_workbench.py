#!/usr/bin/env python3
"""
kg_workbench.py — deterministic helpers for building an evidence-backed knowledge
graph from paper paragraph corpora (the 阅读15 material is two papers' text, not a
PDF). Subcommands:

  load     INPUT_DIR -> corpus.json
             Normalize corpus-manifest.json (paper metadata) plus primary-material.json
             and secondary-material.json (paragraph text with JATS paragraph ids).
  scaffold -> kgscaffold.json
             KG schema, controlled entity/relation vocabularies, merge-governance
             rules and query templates.
  validate graph.json --corpus corpus.json -> validate.json
             Structural checks: node/edge evidence (source_id + paragraph_id + quote),
             vocabularies, cross-paper merge decisions and no illegal value-merging.
  query    graph.json --corpus corpus.json -> query-results.json
             Run the built-in queries (by-type / node-neighbours / cross-paper /
             evidence) and return result subgraphs with their evidence.
  export   graph.json -> graph.mmd | graph.graphml | graph.nt
             Emit a readable, machine-parseable graph file.

These helpers manage structure, evidence and queries. The model extracts entities
and relations and must mark what it cannot verify.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "kg-workbench/1.0"

ENTITY_TYPES = {"researcher", "material", "method", "task", "metric", "conclusion", "other"}
RELATION_TYPES = {"uses", "compares", "outperforms", "supports", "contradicts", "related"}


def _load(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


# --------------------------------------------------------------------------- #
# load: corpus normalization (defensive field discovery)
# --------------------------------------------------------------------------- #

def _as_list(v: Any) -> List[Any]:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _find_paragraphs(obj: Any, out: List[Dict[str, Any]]) -> None:
    """Recursively collect dicts that look like paragraphs (id-like + text-like)."""
    if isinstance(obj, dict):
        ids = [obj.get(k) for k in ("paragraph_id", "id", "pid", "para_id") if obj.get(k) is not None]
        texts = [obj.get(k) for k in ("text", "body", "content", "paragraph") if obj.get(k)]
        if ids and texts and isinstance(texts[0], str):
            out.append({"rid": str(ids[0]), "text": str(texts[0])})
            return
        for v in obj.values():
            _find_paragraphs(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _find_paragraphs(v, out)


def build_corpus(input_dir: str) -> Dict[str, Any]:
    d = Path(input_dir)
    papers: List[Dict[str, Any]] = []
    # manifest
    manifest_path = d / "corpus-manifest.json"
    if manifest_path.exists():
        m = _load(str(manifest_path))
        rows = m.get("papers") or m.get("documents") or (m if isinstance(m, list) else [])
        if isinstance(m, dict) and not rows:
            rows = [m]
        for i, p in enumerate(rows, start=1):
            if not isinstance(p, dict):
                continue
            sid = p.get("source_id") or p.get("id") or p.get("paper_id") or f"P{i}"
            papers.append({
                "source_id": str(sid),
                "doi": p.get("doi"), "title": p.get("title"),
                "authors": p.get("authors"), "license": p.get("license"),
                "manifest_order": i,
            })
    # paragraphs from the two material files
    paragraph_rows: List[Dict[str, Any]] = []
    for fname, fallback in (("primary-material.json", "P1"), ("secondary-material.json", "P2")):
        fp = d / fname
        if not fp.exists():
            continue
        raw = _load(str(fp))
        # the file itself may carry a source_id / paper reference
        own_sid = None
        if isinstance(raw, dict):
            own_sid = raw.get("source_id") or raw.get("paper_id") or raw.get("paper")
        found: List[Dict[str, Any]] = []
        _find_paragraphs(raw, found)
        for q in found:
            q["source_id"] = str(own_sid or (papers[0]["source_id"] if fname.startswith("primary") and papers else
                                              papers[1]["source_id"] if len(papers) > 1 and fname.startswith("secondary") else fallback))
            paragraph_rows.append(q)
    if not paragraph_rows:
        # fall back to the aggregated index
        for fname in ("material.json",):
            fp = d / fname
            if fp.exists():
                found: List[Dict[str, Any]] = []
                _find_paragraphs(_load(str(fp)), found)
                for q in found:
                    q["source_id"] = q.get("source_id") or "P1"
                    paragraph_rows.append(q)

    return {
        "schema_version": SCHEMA, "step": "load",
        "papers": papers,
        "paragraph_count": len(paragraph_rows),
        "paragraphs": paragraph_rows,
        "paragraph_ids": sorted({q["rid"] for q in paragraph_rows}),
    }


# --------------------------------------------------------------------------- #
# scaffold
# --------------------------------------------------------------------------- #

def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "entity_types": sorted(ENTITY_TYPES),
        "relation_types": sorted(RELATION_TYPES),
        "node": {
            "id": "<n1>", "label": "<surface name>", "type": "<entity type>",
            "mentions": [{"source_id": "<P1>", "paragraph_id": "<JATS para id>",
                          "quote": "<verbatim short quote>", "form": "<alias/abbrev/full>"}],
        },
        "edge": {
            "id": "<e1>", "source": "<n1>", "target": "<n2>",
            "relation": "<uses|compares|outperforms|supports|contradicts>",
            "condition": "<scope/conditions when present, else null>",
            "evidence": [{"source_id": "<P1>", "paragraph_id": "<JATS para id>",
                          "quote": "<verbatim quote>", "strength": "<direct|indirect>"}],
        },
        "merge": {"source_id": "<paper id>", "nodes": ["<n1>", "<n2>"],
                  "same_as": "<true only if same physical instance>",
                  "basis": "<abbrev expansion | same DOI | ... >",
                  "note": "<why merge or why NOT merge>"},
        "governance_rules": [
            "every node/edge evidence uses source_id + JATS paragraph_id + verbatim quote; do NOT invent PDF page numbers",
            "root DOI/title/authors belong to the first (primary) paper only",
            "same generic method/material term is NOT the same sample/model/dataset unless a merge record says same_as=true",
            "do NOT merge two papers' conditions, samples or numeric results into one conclusion",
            "cross-paper same-name candidates must get an explicit merge OR not-merge record",
            "same-paper multiple file formats is not cross-paper evidence",
        ],
        "query_templates": [
            {"id": "q1", "label": "entities-by-type", "usage": "--type method"},
            {"id": "q2", "label": "node-neighbours", "usage": "--node n1"},
            {"id": "q3", "label": "cross-paper", "usage": "--cross"},
            {"id": "q4", "label": "relations-by-type", "usage": "--rel outperforms"},
        ],
    }


# --------------------------------------------------------------------------- #
# validate
# --------------------------------------------------------------------------- #

def _ids(graph: Dict[str, Any]) -> List[str]:
    if isinstance(graph.get("papers"), list):
        return [str(p.get("source_id") or p.get("id") or "") for p in graph["papers"]]
    return []


def build_validate(graph: Dict[str, Any], corpus: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    pid_set = None
    papers = graph.get("papers") or (corpus or {}).get("papers") or []
    paper_ids = {str(p.get("source_id") or p.get("id") or "") for p in papers}
    if corpus:
        pid_set = set(corpus.get("paragraph_ids") or [])

    checks: List[Dict[str, Any]] = []

    # 1) node fields + type + evidence
    bad_nodes = []
    for n in nodes:
        if not (n.get("id") and n.get("label") and n.get("type") in ENTITY_TYPES):
            bad_nodes.append(n.get("id"))
        m = (n.get("mentions") or [])
        if not m or not all(x.get("quote") and x.get("paragraph_id") for x in m):
            bad_nodes.append(n.get("id"))
    checks.append({"name": "node_validity", "pass": not bad_nodes,
                   "detail": f"{len(nodes)} nodes; {len(bad_nodes)} invalid", "missing": bad_nodes[:20]})

    # 2) evidence: source_id in papers, paragraph_id in corpus, quote present, no page index
    bad_ev, page_ref = [], []
    for n in nodes:
        for x in (n.get("mentions") or []):
            if x.get("source_id") not in paper_ids or not x.get("quote"):
                bad_ev.append(n.get("id"))
            if x.get("page") or x.get("pdf_page"):
                page_ref.append(n.get("id"))
            if pid_set is not None and x.get("paragraph_id") and x.get("paragraph_id") not in pid_set:
                bad_ev.append(n.get("id"))
    for e in edges:
        for x in (e.get("evidence") or []):
            if x.get("source_id") not in paper_ids or not x.get("quote"):
                bad_ev.append(e.get("id"))
            if pid_set is not None and x.get("paragraph_id") and x.get("paragraph_id") not in pid_set:
                bad_ev.append(e.get("id"))
    checks.append({"name": "evidence_binding", "pass": not bad_ev,
                   "detail": f"{len(bad_ev)} entities with missing/out-of-corpus evidence",
                   "missing": bad_ev[:20]})

    # 3) edges: relation type + endpoints exist
    node_ids = {n.get("id") for n in nodes}
    bad_edges = [e.get("id") for e in edges
                 if e.get("relation") not in RELATION_TYPES
                 or e.get("source") not in node_ids or e.get("target") not in node_ids]
    checks.append({"name": "edge_validity", "pass": not bad_edges,
                   "detail": f"{len(edges)} edges; {len(bad_edges)} invalid", "missing": bad_edges[:20]})

    # 4) cross-paper merge governance: identical normalized label across papers needs a decision
    from collections import defaultdict
    label_map = defaultdict(list)
    for n in nodes:
        key = _norm(n.get("label")).lower()
        srcs = {(x.get("source_id")) for x in (n.get("mentions") or []) if x.get("source_id")}
        label_map[key].append({"id": n.get("id"), "sources": srcs})
    undecided = []
    merges = {(tuple(sorted(str(x) for x in m.get("nodes", [])))) for m in (graph.get("merges") or [])}
    merged_pairs = set()
    for m in merges:
        merged_pairs.add(m)
    for key, hits in label_map.items():
        for i in range(len(hits)):
            for j in range(i + 1, len(hits)):
                a, b = hits[i], hits[j]
                if a["sources"] & b["sources"]:
                    continue  # same paper occurrence is not a cross-paper merge question
                pair = tuple(sorted([a["id"], b["id"]]))
                if pair not in merged_pairs and (a["sources"], b["sources"]) != (set(), set()):
                    undecided.append({"nodes": [a["id"], b["id"]], "label": key})
    checks.append({"name": "cross_paper_merge_decision", "pass": not undecided,
                   "detail": f"{len(undecided)} cross-paper same-name pairs without an explicit merge/not-merge record",
                   "missing": undecided[:10]})

    # 5) illegal value-merging heuristic: one node spans both papers with numeric evidence
    illegal = []
    for n in nodes:
        srcs = {(x.get("source_id")) for x in (n.get("mentions") or []) if x.get("source_id")}
        if len(srcs) > 1:
            quotes = " ".join(x.get("quote", "") for x in (n.get("mentions") or []))
            has_num = bool(re.search(r"\d", quotes))
            merged_same = any(n.get("id") in m.get("nodes", []) and m.get("same_as") is True
                              for m in (graph.get("merges") or []))
            if has_num and not merged_same:
                illegal.append(n.get("id"))
    checks.append({"name": "no_illegal_value_merge", "pass": not illegal,
                   "detail": f"{len(illegal)} cross-paper nodes hold numeric evidence without same_as=true merge basis",
                   "missing": illegal[:20]})

    human_review = [
        "relation direction vs. original text (谁使用谁/谁优于谁)",
        "co-occurrence vs. direct evidence (区分综述转述与作者自述)",
        "alias/normalization: don't force-merge every alias; keep conflicts",
        "conditions/samples/numerical results must NOT be merged across papers",
    ]
    return {"schema_version": SCHEMA, "step": "validate",
            "entries": len(nodes), "edges": len(edges),
            "pass": all(c["pass"] for c in checks),
            "checks": checks, "human_review": human_review}


# --------------------------------------------------------------------------- #
# query
# --------------------------------------------------------------------------- #

def build_query(graph: Dict[str, Any]) -> Dict[str, Any]:
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    node_by_id = {n.get("id"): n for n in nodes}
    paper_ids = {str(p.get("source_id") or p.get("id") or "") for p in (graph.get("papers") or [])}

    def evidence_of(item: Dict[str, Any]) -> List[Dict[str, Any]]:
        return (item.get("mentions") or item.get("evidence") or [])

    results: Dict[str, Any] = {}
    # q1: entities by type
    by_type: Dict[str, List[str]] = {}
    for n in nodes:
        by_type.setdefault(n.get("type"), []).append(n.get("id"))
    results["entities_by_type"] = {k: {"count": len(v), "nodes": v[:20]} for k, v in by_type.items()}

    # q2: neighbours of first two nodes (subgraph + evidence)
    neighbours: Dict[str, List[Dict[str, Any]]] = {}
    for edge in edges:
        for endpoint in (edge.get("source"), edge.get("target")):
            other = edge.get("target") if endpoint == edge.get("source") else edge.get("source")
            neighbours.setdefault(endpoint, []).append({
                "other": other, "relation": edge.get("relation"),
                "edge_id": edge.get("id"), "condition": edge.get("condition"),
                "evidence": evidence_of(edge),
            })
    sample_nodes = [n.get("id") for n in nodes[:2]]
    results["neighbours"] = {nid: neighbours.get(nid, []) for nid in sample_nodes}

    # q3: cross-paper edges
    cross = []
    for e in edges:
        src_nodes = {n.get("id") for n in nodes if n.get("id") in (e.get("source"), e.get("target"))}
        ev = [x for x in evidence_of(e) if x.get("source_id") in paper_ids]
        srcs = {x.get("source_id") for x in ev}
        if len(srcs) > 1:
            cross.append({"edge_id": e.get("id"), "relation": e.get("relation"),
                          "sources": sorted(srcs), "evidence": ev})
    results["cross_paper"] = {"count": len(cross), "edges": cross[:20]}

    # q4: relations by type
    by_rel: Dict[str, int] = {}
    for e in edges:
        by_rel[e.get("relation")] = by_rel.get(e.get("relation"), 0) + 1
    results["relations_by_type"] = by_rel

    return {"schema_version": SCHEMA, "step": "query",
            "node_count": len(nodes), "edge_count": len(edges), "results": results,
            "sources": [{"source_id": p} for p in sorted(paper_ids)]}


# --------------------------------------------------------------------------- #
# export
# --------------------------------------------------------------------------- #

def _mmd_id(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", str(s or ""))


def build_mermaid(graph: Dict[str, Any]) -> str:
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    lines = ["graph LR"]
    for n in nodes:
        lines.append(f'  {_mmd_id(n.get("id"))}["{_norm(n.get("label"))} ({n.get("type")})"]')
    for e in edges:
        lines.append(f'  {_mmd_id(e.get("source"))} -- "{e.get("relation")}" --> {_mmd_id(e.get("target"))}')
    return "\n".join(lines)


def build_nt(graph: Dict[str, Any]) -> str:
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    base = graph.get("namespace") or "urn:kg:case"
    out = []
    for n in nodes:
        s = f"<{base}:{_mmd_id(n.get('id'))}>"
        out.append(f'{s} <{base}#type> "{n.get("type")}" .')
        out.append(f'{s} <{base}#label> "{_norm(n.get("label"))}" .')
        for x in (n.get("mentions") or []):
            out.append(f'{s} <{base}#sourceId> "{x.get("source_id")}" .')
            out.append(f'{s} <{base}#paragraphId> "{x.get("paragraph_id")}" .')
            out.append(f'{s} <{base}#quote> "{_norm(x.get("quote")).replace(chr(34), chr(39))[:120]}" .')
    for e in edges:
        out.append(f'<{base}:{_mmd_id(e.get("source"))}> <{base}#{e.get("relation")}> <{base}:{_mmd_id(e.get("target"))}> .')
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic knowledge-graph workbench helpers.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("load")
    s.add_argument("input_dir")
    s.add_argument("--out", default=None)
    s = sub.add_parser("scaffold")
    s.add_argument("--out", default=None)
    s = sub.add_parser("validate")
    s.add_argument("graph_json")
    s.add_argument("--corpus", default=None)
    s.add_argument("--out", default=None)
    s = sub.add_parser("query")
    s.add_argument("graph_json")
    s.add_argument("--corpus", default=None)
    s.add_argument("--out", default=None)
    s = sub.add_parser("export")
    s.add_argument("graph_json")
    s.add_argument("--out", default=None)
    s.add_argument("--fmt", choices=["mmd", "nt"], default="mmd")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "load":
            result = build_corpus(args.input_dir)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "scaffold":
            result = build_scaffold()
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "validate":
            g = _load(args.graph_json)
            c = _load(args.corpus) if args.corpus else None
            result = build_validate(g, c)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "query":
            g = _load(args.graph_json)
            result = build_query(g)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            g = _load(args.graph_json)
            payload = build_mermaid(g) if args.fmt == "mmd" else build_nt(g)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    if args.out:
        Path(args.out).write_text(payload if isinstance(payload, str) else payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())