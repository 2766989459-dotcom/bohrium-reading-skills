#!/usr/bin/env python3
"""
nanopub_workbench.py — deterministic helpers for extracting Nanopublications
from a scientific paper. Three subcommands:

  scaffold  parse.json -> nanoscaffold.json
             Emits the four-component Nanopublication record template (assertion /
             provenance / pubinfo / evidence), the controlled relation vocabulary,
             and pre-fills provenance deterministically from the parsed paper.
  validate  nanopubs.json -> validate.json
             Mechanical checks: atomicity hints, evidence quote + anchor validity,
             relation vocabulary, provenance-chain completeness.
  export    nanopubs.json -> nanopubs.trig
             Serializes records to TriG (four named graphs per nanopublication)
             so downstream RDF parsers can read them without manual cleanup.

These helpers build structure, verify anchors and serialize. They do NOT write the
assertions; the model splits the claims and must mark what it cannot verify.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "nanopub-workbench/1.0"

# controlled relation vocabulary: human label -> IRI suffix under the npr: namespace
CONTROLLED_RELATIONS = {
    "reports": "npr:reports",
    "asserts": "npr:asserts",
    "usesMethod": "npr:usesMethod",
    "usesData": "npr:usesData",
    "reportsFinding": "npr:reportsFinding",
    "supports": "npr:supports",
    "contradicts": "npr:contradicts",
    "isA": "rdf:type",
    "causes": "npr:causes",
    "hasLimitation": "npr:hasLimitation",
    "hasCondition": "npr:hasCondition",
}

# atomicity hint patterns (a single assertion should not contain these joins)
_ATOMICITY_BREAKERS = re.compile(r",\s*(and|but|which|while|although)|;\s+[A-Z]|\s+but\s+|\s+whereas\s+")

REQUIRED_PROVENANCE = {"paper_title", "authors", "source_file"}
RECOMMENDED_PROVENANCE = {"year", "doi", "version", "identifiers"}


def _load(path: str) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# scaffold
# --------------------------------------------------------------------------- #

def build_scaffold(parse_json: Dict[str, Any]) -> Dict[str, Any]:
    doc = parse_json.get("document", {})
    sections = [{"no": i + 1, "heading": s.get("heading"), "page": s.get("page"),
                 "anchor": f"sec-{i + 1}"} for i, s in enumerate(doc.get("sections", []))]
    meta = {
        "paper_title": (doc.get("title") or {}).get("text") if isinstance(doc.get("title"), dict) else doc.get("title"),
        "authors": doc.get("authors"),
        "page_count": len(parse_json.get("page_meta", [])),
        "table_count": len(doc.get("tables", [])),
        "formula_count": len(doc.get("formulas", [])),
        "reference_count": len(doc.get("references", [])),
    }
    record_template = {
        "id": "<np-1>",
        "assertion": {
            "subject": "<the thing the claim is about>",
            "predicate": "<one of the controlled relation labels>",
            "object": "<the claim's value; mark object_type accordingly>",
            "object_type": "<xsd:string | xsd:decimal | xsd:boolean | iri>",
            "condition": "<qualifier/scope when present, else null>",
        },
        "evidence": {
            "source_quote": "<verbatim minimal supporting quote>",
            "section": "<sec-N>", "page": 1, "bbox": "[x0,y0,x1,y1]",
            "evidence_kind": "<direct | indirect>",
        },
        "provenance": {
            "paper_title": meta["paper_title"], "authors": meta["authors"],
            "year": None, "doi": None, "version": "v1",
            "source_file": "<pdf filename>", "identifiers": [],
        },
        "pubinfo": {"creator": "<agent or person>", "created": "<ISO8601>", "license": "CC-BY-4.0"},
        "confidence": "<high|medium|low>", "needs_review": False,
    }
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "meta": meta, "sections": sections,
        "record_template": record_template,
        "controlled_relations": CONTROLLED_RELATIONS,
        "required_provenance": sorted(REQUIRED_PROVENANCE),
        "recommended_provenance": sorted(RECOMMENDED_PROVENANCE),
        "namespaces": {
            "np": "http://www.nanopub.org/nschema#",
            "prov": "http://www.w3.org/ns/prov#",
            "dcterms": "http://purl.org/dc/terms/",
            "oa": "http://www.w3.org/ns/oa#",
            "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
            "xsd": "http://www.w3.org/2001/XMLSchema#",
            "npr": "https://example.org/nanopub-reading/vocab#",
        },
    }


# --------------------------------------------------------------------------- #
# validate
# --------------------------------------------------------------------------- #

def _sanitize_iri_part(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_\-]", "_", (s or "").strip().replace(" ", "_"))


def build_validate(nanopubs_json: Dict[str, Any], parse_json: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    records = nanopubs_json.get("nanopublications") if isinstance(nanopubs_json, dict) else nanopubs_json
    records = records or []

    assert_keys = {"subject", "predicate", "object"}
    anchor_i_ds = None
    page_count = 0
    if parse_json:
        doc = parse_json.get("document", {})
        anchor_i_ds = {f"sec-{i + 1}" for i in range(len(doc.get("sections", [])))}
        page_count = len(parse_json.get("page_meta", []))

    checks: List[Dict[str, Any]] = []

    # 1) assertion atomicity & completeness
    missing, non_atomic = [], []
    for r in records:
        rid = r.get("id")
        a = r.get("assertion", {})
        if any(not str(a.get(k) or "").strip() for k in assert_keys):
            missing.append(rid)
        joined = " ".join(str(a.get(k) or "") for k in ("subject", "object", "condition"))
        if _ATOMICITY_BREAKERS.search(joined) or len(a.get("object", "") or "") > 200:
            non_atomic.append(rid)
    checks.append({"name": "assertion_completeness", "pass": not missing,
                   "detail": f"{len(records)} records; {len(missing)} missing subject/predicate/object",
                   "missing": missing[:20]})
    checks.append({"name": "atomicity_hint", "pass": not non_atomic,
                   "detail": f"{len(non_atomic)} assertions look non-atomic (conjunction/length)",
                   "missing": non_atomic[:20]})

    # 2) evidence quote + anchor
    bad_evidence = []
    for r in records:
        ev = r.get("evidence", {})
        if not str(ev.get("source_quote") or "").strip():
            bad_evidence.append(r.get("id"))
            continue
        page = ev.get("page")
        sec = ev.get("section")
        if page is None or (page_count and not (1 <= int(page) <= page_count)):
            bad_evidence.append(r.get("id"))
            continue
        if anchor_i_ds is not None and sec and sec not in anchor_i_ds:
            bad_evidence.append(r.get("id"))
    checks.append({"name": "evidence_binding", "pass": not bad_evidence,
                   "detail": f"{len(bad_evidence)} records missing quote or resolvable anchor",
                   "missing": bad_evidence[:20]})

    # 3) relation vocabulary
    unknown_rel = [r.get("id") for r in records
                   if r.get("assertion", {}).get("predicate") not in CONTROLLED_RELATIONS]
    checks.append({"name": "relation_vocabulary", "pass": not unknown_rel,
                   "detail": f"{len(unknown_rel)} predicates outside the controlled vocabulary",
                   "missing": unknown_rel[:20]})

    # 4) provenance chain (assertion -> evidence -> paper/authors/year/version)
    lack_chain, lack_meta = [], []
    for r in records:
        p = r.get("provenance", {})
        if any(not p.get(k) for k in REQUIRED_PROVENANCE):
            lack_chain.append(r.get("id"))
        if not all(p.get(k) for k in ("year", "doi")):
            lack_meta.append(r.get("id"))
    checks.append({"name": "provenance_chain", "pass": not lack_chain,
                   "detail": f"{len(lack_chain)} records missing required provenance (title/authors/source_file)",
                   "missing": lack_chain[:20]})

    human_review = [
        "subject/predicate direction (agent vs theme) reversed?",
        "minimal 'fully supporting' quote, not a whole paragraph",
        "condition preserved (scope, units, dataset, time)",
        "conflicting assertions flagged with npr:contradicts",
        "identifiers (DOI/arXiv) verified, not invented",
    ]
    return {
        "schema_version": SCHEMA, "step": "validate",
        "entries": len(records),
        "pass": all(c["pass"] for c in checks),
        "warnings": {"missing_recommended_meta": lack_meta[:20]},
        "checks": checks, "human_review": human_review,
    }


# --------------------------------------------------------------------------- #
# export (TriG, four named graphs per nanopublication)
# --------------------------------------------------------------------------- #

def build_trig(nanopubs_json: Dict[str, Any]) -> str:
    ns = nanopubs_json.get("namespaces") or {}
    base = nanopubs_json.get("namespace") or "urn:nanopub:case"
    records = nanopubs_json.get("nanopublications") or []

    def np_uri(rid: str, part: str = "") -> str:
        tail = f"#{part}" if part else ""
        return f"<{base}:{rid}{tail}>"

    lines: List[str] = []
    lines.append("@prefix np: <http://www.nanopub.org/nschema#> .")
    lines.append("@prefix prov: <http://www.w3.org/ns/prov#> .")
    lines.append("@prefix dcterms: <http://purl.org/dc/terms/> .")
    lines.append("@prefix oa: <http://www.w3.org/ns/oa#> .")
    lines.append("@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .")
    lines.append("@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .")
    lines.append("@prefix npr: <https://example.org/nanopub-reading/vocab#> .")
    lines.append("")

    for r in records:
        rid = _sanitize_iri_part(str(r.get("id") or f"np{len(lines)}"))
        a = r.get("assertion", {})
        ev = r.get("evidence", {})
        p = r.get("provenance", {})
        pi = r.get("pubinfo", {})
        subj_raw = a.get("subject", "")
        obj_raw = str(a.get("object", ""))
        obj_type = a.get("object_type", "xsd:string")

        # subject: treat as IRI if it looks like one, else mint a blank-node-ish IRI
        if str(subj_raw).startswith(("http://", "https://", "urn:")):
            s = f"<{subj_raw}>"
        else:
            s = f"<{base}:{rid}:subject:{_sanitize_iri_part(str(subj_raw)[:40])}>"
        # predicate
        pred_label = a.get("predicate", "asserts")
        pred = CONTROLLED_RELATIONS.get(pred_label, f"npr:{_sanitize_iri_part(pred_label)}")
        # object
        if obj_type == "iri" or str(obj_raw).startswith(("http://", "https://", "urn:")):
            o = f"<{obj_raw}>"
        elif obj_type in ("xsd:decimal", "xsd:boolean", "xsd:integer"):
            o = f"\"{obj_raw}\"^^{obj_type}"
        else:
            esc = obj_raw.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
            o = f"\"{esc}\""

        head_h = np_uri(rid, "head")
        lines.append(f"{np_uri(rid)} {{")
        lines.append(f"  {np_uri(rid)} a np:Nanopublication ;")
        lines.append(f"    np:hasAssertion {np_uri(rid, 'assertion')} ;")
        lines.append(f"    np:hasProvenance {np_uri(rid, 'provenance')} ;")
        lines.append(f"    np:hasPublicationInfo {np_uri(rid, 'pubinfo')} .")
        lines.append(f"  {np_uri(rid, 'assertion')} a np:Assertion .")
        lines.append(f"  {np_uri(rid, 'provenance')} a np:Provenance .")
        lines.append(f"  {np_uri(rid, 'pubinfo')} a np:PublicationInfo .")
        lines.append("}")
        lines.append(f"{np_uri(rid, 'assertion')} {{ {s} {pred} {o} . }}")
        # provenance graph
        lines.append(f"{np_uri(rid, 'provenance')} {{")
        lines.append(f"  {np_uri(rid, 'assertion')} prov:wasDerivedFrom <{base}:{rid}:source> ;")
        quote = (ev.get("source_quote") or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")[:200]
        lines.append(f"    oa:hasSource <{base}:{rid}:source> ;")
        lines.append(f"    prov:hadPrimarySource <{base}:{rid}:source> .")
        lines.append(f"  <{base}:{rid}:source> rdf:type prov:Entity ;")
        if p.get("paper_title"):
            t = str(p["paper_title"]).replace("\\", "\\\\").replace('"', '\\"')[:200]
            lines.append(f"    dcterms:title \"{t}\" ;")
        if p.get("doi"):
            lines.append(f"    dcterms:identifier \"{p['doi']}\" ;")
        if p.get("year"):
            lines.append(f"    dcterms:date \"{p['year']}\" ;")
        sec = ev.get("section")
        page = ev.get("page")
        if sec or page:
            loc = f"{sec or ''} p{page or ''}".strip()
            lines.append(f"    npr:evidenceLocation \"{loc}\" .")
        else:
            lines[-1] = lines[-1].rstrip(" ;") + " ."
        lines.append("}")
        # pubinfo graph
        lines.append(f"{np_uri(rid, 'pubinfo')} {{")
        lines.append(f"  {np_uri(rid)} dcterms:creator \"{_sanitize_iri_part(str(pi.get('creator') or 'agent'))}\" ;")
        lines.append(f"    dcterms:license \"{pi.get('license') or 'CC-BY-4.0'}\" .")
        lines.append("}")
        lines.append("")

    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic nanopub-workbench helpers.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scaffold")
    p.add_argument("parse_json")
    p.add_argument("--out", default=None)
    p = sub.add_parser("validate")
    p.add_argument("nanopubs_json")
    p.add_argument("--parse", default=None)
    p.add_argument("--out", default=None)
    p = sub.add_parser("export")
    p.add_argument("nanopubs_json")
    p.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "scaffold":
            result = build_scaffold(_load(args.parse_json))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
            if args.out:
                Path(args.out).write_text(payload, encoding="utf-8")
                print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
            else:
                print(payload)
        elif args.cmd == "validate":
            n = _load(args.nanopubs_json)
            pp = _load(args.parse) if args.parse else None
            result = build_validate(n, pp)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
            if args.out:
                Path(args.out).write_text(payload, encoding="utf-8")
                print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
            else:
                print(payload)
        else:
            n = _load(args.nanopubs_json)
            trig = build_trig(n)
            if args.out:
                Path(args.out).write_text(trig, encoding="utf-8")
                print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
            else:
                print(trig)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())