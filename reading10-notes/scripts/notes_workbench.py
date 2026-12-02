#!/usr/bin/env python3
"""
notes_workbench.py — deterministic helpers for literature summarization and
structured notes. Three subcommands:

  sections  parse.json -> sections.json
             Ordered chapter skeleton aligned to the paper's own sections, plus an
             anchor index (section / table / formula / figure / reference -> page+bbox).
  scaffold  parse.json -> scaffold.json
             Unified paper-card fields and note schema, pre-filled with what the
             parser can derive deterministically (title, structure, counts).
  validate  notes.json -> validate.json
             Mechanical checks: field completeness, anchor validity, kind coverage,
             source-quote presence and duplicate/conflict hints.

These helpers build structure and verify anchors. They do NOT write the summary;
the model fills the slots and must mark what it cannot verify.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "notes-workbench/1.0"

NOTE_KINDS = {"research_question", "hypothesis", "data", "method", "finding",
              "limitation", "term", "concept", "conclusion"}
CARD_REQUIRED = {"research_question", "method", "data", "main_findings", "limitations"}
NOTE_REQUIRED_FIELDS = {"note_id", "kind", "heading", "content", "source_quote"}


def _load(path: str) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# sections
# --------------------------------------------------------------------------- #

def build_sections(parse_json: Dict[str, Any]) -> Dict[str, Any]:
    doc = parse_json.get("document", {})

    sections: List[Dict[str, Any]] = []
    for no, s in enumerate(doc.get("sections", []), start=1):
        sections.append({
            "no": no, "level": s.get("level", 1), "heading": s.get("heading"),
            "page": s.get("page"), "bbox": s.get("bbox"), "anchor": f"sec-{no}",
        })

    meta = {
        "title": doc.get("title") or "", "authors": doc.get("authors"),
        "page_count": len(parse_json.get("page_meta", [])) or _max_page(doc),
    }
    meta["table_count"] = len(doc.get("tables", []))
    meta["formula_count"] = len(doc.get("formulas", []))
    meta["figure_count"] = len(doc.get("figures", []))
    meta["reference_count"] = len(doc.get("references", []))
    meta["section_count"] = len(sections)

    # anchor index
    anchors: List[Dict[str, Any]] = [
        {"id": s["anchor"], "kind": "section", "label": s["heading"],
         "page": s["page"], "bbox": s["bbox"]} for s in sections
    ]
    for i, t in enumerate(doc.get("tables", []), start=1):
        anchors.append({"id": f"tab-{i}", "kind": "table", "label": f"Table {i}",
                        "page": t.get("page"), "bbox": t.get("bbox")})
    for i, f in enumerate(doc.get("formulas", []), start=1):
        anchors.append({"id": f"eq-{i}", "kind": "formula", "label": f"Eq {i}",
                        "page": f.get("page"), "bbox": f.get("bbox")})
    for i, f in enumerate(doc.get("figures", []), start=1):
        anchors.append({"id": f"fig-{i}", "kind": "figure", "label": f"Fig {i}",
                        "page": f.get("page"), "bbox": f.get("bbox")})
    for i, r in enumerate(doc.get("references", []), start=1):
        anchors.append({"id": f"ref-{i}", "kind": "reference", "label": f"Ref {i}",
                        "page": r.get("page"), "bbox": r.get("bbox")})

    # assign each body block to a section (章节对齐)
    idx: Dict[int, List[Dict[str, Any]]] = {}
    for si, s in enumerate(sections):
        idx.setdefault(s["page"], []).append((si, s))
    blocks = sorted(doc.get("blocks", []), key=lambda b: (b.get("page", 0), b.get("reading_order", 0)))
    block_sec: List[Dict[str, Any]] = []
    for b in blocks:
        if b.get("role") in ("header", "footer"):
            continue
        # last section whose page <= block.page; refine by top on same page
        si = None
        for si_candidate in range(len(sections) - 1, -1, -1):
            s = sections[si_candidate]
            if s["page"] < b.get("page", 0) or (s["page"] == b.get("page", 0)
               and (s.get("bbox") or [0, 0, 0, 0])[1] <= (b.get("bbox") or [0, 0, 0, 0])[1]):
                si = si_candidate
                break
        block_sec.append({
            "page": b.get("page"), "reading_order": b.get("reading_order"),
            "role": b.get("role"), "text": (b.get("text") or "")[:160],
            "bbox": b.get("bbox"),
            "section": sections[si]["anchor"] if si is not None else None,
        })

    return {"schema_version": SCHEMA, "step": "sections",
            "meta": meta, "sections": sections, "anchors": anchors,
            "block_section_map": block_sec}


def _max_page(doc: Dict[str, Any]) -> int:
    pages = []
    for key in ("blocks", "sections", "tables", "formulas", "references"):
        for it in doc.get(key, []):
            if isinstance(it, dict) and isinstance(it.get("page"), int):
                pages.append(it["page"])
    return max(pages) if pages else 0


# --------------------------------------------------------------------------- #
# scaffold
# --------------------------------------------------------------------------- #

def build_scaffold(parse_json: Dict[str, Any]) -> Dict[str, Any]:
    doc = parse_json.get("document", {})
    sections = [{"no": i + 1, "heading": s.get("heading"), "page": s.get("page"),
                 "anchor": f"sec-{i + 1}"} for i, s in enumerate(doc.get("sections", []))]
    paper_card = {
        "paper_id": None, "field": None, "title": doc.get("title"), "authors": doc.get("authors"),
        "research_question": None, "hypothesis": None, "data": None, "method": None,
        "main_findings": [], "limitations": [], "terms": [], "keywords": [],
    }
    note_schema = {
        "note_id": "<str, e.g. N01>",
        "kind": "<research_question|hypothesis|data|method|finding|limitation|term|concept|conclusion>",
        "heading": "<short heading>",
        "content": "<the point, in the paper's own terms>",
        "section": "<sec-N | null for front matter>",
        "page": "<int>", "bbox": "[x0,y0,x1,y1] | null",
        "source_quote": "<verbatim quote from source>",
        "confidence": "<high|medium|low>",
        "needs_review": "<true when the point cannot be verified mechanically>",
        "related": "<[note_id,...] merge/dedup hints>",
    }
    return {"schema_version": SCHEMA, "step": "scaffold",
            "paper_card": paper_card, "note_schema": note_schema,
            "sections": sections,
            "required_card_fields": sorted(CARD_REQUIRED),
            "required_note_fields": sorted(NOTE_REQUIRED_FIELDS)}


# --------------------------------------------------------------------------- #
# validate
# --------------------------------------------------------------------------- #

def build_validate(notes_json: Dict[str, Any], sections_json: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    notes = notes_json.get("notes") if isinstance(notes_json, dict) else notes_json
    if notes is None and isinstance(notes_json, list):
        notes = notes_json
    notes = notes or []
    card = (notes_json or {}).get("paper_card", {}) if isinstance(notes_json, dict) else {}

    anchor_ids = None
    page_count = 0
    if sections_json:
        anchor_ids = {a["id"] for a in sections_json.get("anchors", [])}
        page_count = sections_json.get("meta", {}).get("page_count") or 0

    checks: List[Dict[str, Any]] = []
    # 1) note field completeness
    missing_fields = [n.get("note_id") for n in notes if any(f not in n or not str(n.get(f) or "").strip() for f in NOTE_REQUIRED_FIELDS)]
    checks.append({"name": "note_fields", "pass": not missing_fields,
                   "detail": f"{len(notes)} notes; {len(missing_fields)} missing required fields",
                   "missing": missing_fields[:20]})

    # 2) anchor validity: a real section anchor and/or an in-range page
    bad_anchor = []
    for n in notes:
        nid = n.get("note_id")
        sec = n.get("section")
        page = n.get("page")
        if anchor_ids is not None and sec and sec not in anchor_ids:
            bad_anchor.append(nid)
        elif page is not None and page_count and not (1 <= int(page) <= page_count):
            bad_anchor.append(nid)
        elif sec is None and page is None:
            bad_anchor.append(nid)
    checks.append({"name": "anchor_validity", "pass": not bad_anchor,
                   "detail": f"{len(bad_anchor)} notes without a resolvable source anchor",
                   "missing": bad_anchor[:20]})

    # 3) source quote present
    no_quote = [n.get("note_id") for n in notes if not str(n.get("source_quote") or "").strip()]
    checks.append({"name": "source_quote", "pass": not no_quote,
                   "detail": f"{len(no_quote)} notes lack a verbatim source quote",
                   "missing": no_quote[:20]})

    # 4) kind coverage vs card required fields
    kinds = {n.get("kind") for n in notes}
    card_missing = [k for k in CARD_REQUIRED
                    if (not card.get(k)) and k.replace("main_findings", "finding") not in kinds]
    checks.append({"name": "kind_coverage", "pass": not card_missing,
                   "detail": f"missing coverage for: {card_missing or 'none'}",
                   "missing": card_missing[:10]})

    # 5) duplicate heading (dedup hint)
    from collections import Counter
    heads = Counter(n.get("heading", "").strip().lower() for n in notes if n.get("heading"))
    dups = [h for h, c in heads.items() if c > 1 and h]
    checks.append({"name": "duplicate_hints", "pass": not dups,
                   "detail": f"{len(dups)} repeated headings to merge/check", "duplicates": dups[:20]})

    human_review = [
        "values/numbers copied verbatim from source (no silent rounding)",
        "conditions that make a conclusion hold (scope, assumptions)",
        "terminology / abbreviations unified across notes",
        "any note with needs_review=true or confidence=low",
    ]
    return {"schema_version": SCHEMA, "step": "validate",
            "entries": len(notes), "pass": all(c["pass"] for c in checks),
            "checks": checks, "human_review": human_review}


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic notes-workbench helpers.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sections")
    p.add_argument("parse_json")
    p.add_argument("--out", default=None)
    p = sub.add_parser("scaffold")
    p.add_argument("parse_json")
    p.add_argument("--out", default=None)
    p = sub.add_parser("validate")
    p.add_argument("notes_json")
    p.add_argument("--sections", default=None)
    p.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "sections":
            result = build_sections(_load(args.parse_json))
        elif args.cmd == "scaffold":
            result = build_scaffold(_load(args.parse_json))
        else:
            n = _load(args.notes_json)
            s = _load(args.sections) if args.sections else None
            result = build_validate(n, s)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())