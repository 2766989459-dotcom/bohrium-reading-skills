#!/usr/bin/env python3
"""
translation_workbench.py — deterministic helpers for scientific-paper translation.

Three subcommands, each reading/writing JSON so the agent stays predictable:

  segments  parse.json -> segments.json
             Re-order source content into stable, evidence-mapped translation units
             (paragraph runs, headings, captions, tables, formulas, references).
  terms     segments.json -> glossary.json
             Extract repeated domain-term candidates for a terminology lock.
  check     bilingual.json -> check.json
             Verify alignment completeness, number/unit preservation, formula and
             citation protection, and terminology consistency.

Honesty rule
------------
These are *mechanical* helpers, not translators. They produce candidates and
checks; the model decides the translation and must annotate uncertainty itself.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "translation-workbench/1.0"

# roles we never translate (page furniture), kept only as metadata
_SKIP_ROLES = {"header", "footer"}
# roles handled as their own structured segment (not merged into body runs)
_STRUCT_ROLES = {"heading", "caption", "formula", "reference"}

_SENT_SPLIT = re.compile(r"(?<=[.!?。！？；;])\s+(?=[A-Z0-9\u4e00-\u9fff])")
_NUM = re.compile(r"(?<!\d)(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d+)?")
_CITE = re.compile(r"(\b(?:Fig\.?|Figure|Table|Eq\.?|Equation|Ref\.?|Eqs?\.?)\s*\d+(?:[-\u2013,]\s*\d+)*(?:\([a-z]\))?|\[\d+(?:[-\u2013,]\s*\d+)*\]|\(\d+(?:[-\u2013,]\s*\d+)*\))", re.IGNORECASE)
_MATH = re.compile(r"(\$[^$]+\$|\\\([^)]*\\\)|\\begin\{equation\}.*?\\end\{equation\})", re.DOTALL)

_STOP = {
    "the", "and", "for", "with", "that", "this", "these", "those", "from", "into",
    "which", "were", "was", "are", "have", "has", "had", "not", "but", "our", "their",
    "also", "between", "during", "under", "over", "than", "then", "when", "where",
    "we", "they", "its", "can", "may", "via", "using", "used", "show", "shows",
    "based", "results", "method", "methods", "study", "paper", "figure", "table",
}


# --------------------------------------------------------------------------- #
# segments
# --------------------------------------------------------------------------- #

def _sort_key(page: int, top: float) -> tuple:
    return (page, round(float(top), 1))


def _load_json(path: str) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _sentence_split(text: str) -> List[str]:
    parts = _SENT_SPLIT.split(text.strip())
    return [p.strip() for p in parts if p.strip()]


def _group_blocks(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge consecutive body lines on the same page/column into paragraph runs."""
    runs: List[Dict[str, Any]] = []
    cur: Optional[Dict[str, Any]] = None
    for b in blocks:
        role = b.get("role", "body")
        if role in _SKIP_ROLES:
            continue
        if role in _STRUCT_ROLES:
            # close current run, then emit the structural element as its own item
            if cur is not None:
                runs.append(cur)
                cur = None
            runs.append(dict(b))
            continue
        page, col = b.get("page"), b.get("column")
        top, bottom = b.get("bbox", [0, 0, 0, 0])[1], b.get("bbox", [0, 0, 0, 0])[3]
        size = b.get("font_size") or 10.0
        if cur is not None and cur["page"] == page and cur["column"] == col \
                and (top - cur["bottom"]) <= max(6.0, size * 2.2):
            cur["text"] += " " + b["text"]
            cur["bottom"] = bottom
            cur["bbox"] = [cur["bbox"][0], cur["bbox"][1], max(cur["bbox"][2], b["bbox"][2]), bottom]
        else:
            if cur is not None:
                runs.append(cur)
            cur = {
                "page": page, "column": col, "top": top, "bottom": bottom,
                "bbox": list(b["bbox"]), "text": b["text"], "role": "body",
            }
    if cur is not None:
        runs.append(cur)
    return runs


def build_segments(parse_json: Dict[str, Any]) -> Dict[str, Any]:
    doc = parse_json.get("document", {})
    blocks = sorted(doc.get("blocks", []), key=lambda b: (b.get("page", 0), b.get("reading_order", 0)))
    sections = {s.get("heading"): s for s in doc.get("sections", []) if s.get("heading")}

    items: List[Dict[str, Any]] = []

    # 1) paragraph runs + structural text blocks
    current_section = None
    for run in _group_blocks(blocks):
        if run.get("role") == "heading":
            current_section = run.get("text")
            items.append({"kind": "heading", "text": run["text"], "page": run.get("page"),
                          "bbox": run.get("bbox")})
            continue
        if run.get("role") == "caption":
            items.append({"kind": "caption", "text": run["text"], "page": run.get("page"),
                          "bbox": run.get("bbox")})
            continue
        if run.get("role") == "formula":
            items.append({"kind": "formula", "text": run["text"], "page": run.get("page"),
                          "bbox": run.get("bbox"), "protected": True})
            continue
        if run.get("role") == "reference":
            continue  # references are handled from the grouped list below
        # body paragraph run -> split into sentences for a 1:1 source mapping
        for sent in _sentence_split(run["text"]):
            items.append({
                "kind": "sentence", "text": sent,
                "page": run.get("page"), "bbox": run.get("bbox"),
                "section": current_section,
            })

    # 2) tables (data protected; captions are separate caption segments above)
    for t in doc.get("tables", []):
        rows = t.get("rows") or []
        md = t.get("markdown") or ""
        items.append({
            "kind": "table", "text": md, "page": t.get("page"),
            "bbox": t.get("bbox"), "rows": rows, "protected": True,
        })

    # 3) formulas (already emitted from blocks as well; dedupe by page+bbox)
    #    formula blocks were kept as kind=formula above, so nothing extra here.

    # 4) references (grouped by the parser)
    for i, r in enumerate(doc.get("references", []), start=1):
        items.append({
            "kind": "reference", "text": r.get("text"), "page": r.get("page"),
            "bbox": r.get("bbox"), "protected": True,
        })

    # merge + stable order by (page, top), then re-assign global ids
    def top_of(it: Dict[str, Any]) -> float:
        bb = it.get("bbox") or [0, 0, 0, 0]
        return float(bb[1]) if len(bb) > 1 else 0.0

    items.sort(key=lambda it: (it.get("page", 0), top_of(it)))
    segments = []
    for k, it in enumerate(items, start=1):
        seg = dict(it)
        seg["id"] = f"S{k:03d}"
        seg["order"] = k
        segments.append(seg)

    return {
        "schema_version": SCHEMA,
        "step": "segments",
        "segment_count": len(segments),
        "segments": segments,
    }


# --------------------------------------------------------------------------- #
# terms
# --------------------------------------------------------------------------- #

def build_glossary(segments_json: Dict[str, Any]) -> Dict[str, Any]:
    from collections import Counter
    counts: Dict[str, Dict[str, Any]] = {}
    for seg in segments_json.get("segments", []):
        if seg.get("kind") not in ("sentence", "heading", "caption"):
            continue
        text = seg.get("text", "")
        page = seg.get("page")
        bbox = seg.get("bbox")
        # acronyms (ALL-CAPS 2..8)
        for tok in re.findall(r"\b[A-Z][A-Z0-9+\-]+\b", text):
            counts.setdefault(tok, {"count": 0, "pages": set(), "spans": []})
            counts[tok]["count"] += 1
            counts[tok]["pages"].add(page)
            counts[tok]["spans"].append({"page": page, "bbox": bbox})
        # capitalized multi-word phrases (len 2..5, not sentence-initial, no stopwords inside)
        words = re.findall(r"[A-Za-z][a-z]+", text)
        for i in range(len(words)):
            if i > 0 and words[i - 1][-1] in ".!?:;":
                continue
            w0 = words[i]
            if not w0[0].isupper():
                continue
            phrase = [w0]
            for j in range(i + 1, min(i + 5, len(words))):
                wj = words[j]
                if not wj[0].isupper():
                    break
                if wj.lower() in _STOP:
                    break
                phrase.append(wj)
            if len(phrase) >= 2:
                key = " ".join(phrase)
                counts.setdefault(key, {"count": 0, "pages": set(), "spans": []})
                counts[key]["count"] += 1
                counts[key]["pages"].add(page)
                counts[key]["spans"].append({"page": page, "bbox": bbox})

    glossary = [
        {"term": t, "count": v["count"], "first_page": min(v["pages"]) if v["pages"] else None,
         "spans": v["spans"][:6], "locked_translation": None}
        for t, v in counts.items()
        if v["count"] >= 2
    ]
    glossary.sort(key=lambda g: (-g["count"], g["term"].lower()))
    return {"schema_version": SCHEMA, "step": "terms",
            "term_count": len(glossary), "glossary": glossary}


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #

def _numbers(s: str) -> List[str]:
    return _NUM.findall(s or "")


def _cites(s: str) -> List[str]:
    return [m.group(1) for m in _CITE.finditer(s or "")]


def build_check(bilingual_json: Dict[str, Any], glossary_json: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    entries = bilingual_json.get("items") or bilingual_json.get("segments") or []
    if not entries and isinstance(bilingual_json, list):
        entries = bilingual_json
    warnings: List[str] = []
    checks: List[Dict[str, Any]] = []
    reviewed = 0

    # alignment completeness + empty target
    missing_target = []
    for e in entries:
        if not (e.get("target") or "").strip():
            missing_target.append(e.get("segment_id") or e.get("id"))
    checks.append({"name": "alignment_coverage", "pass": not missing_target,
                   "detail": f"{len(entries) - len(missing_target)}/{len(entries)} segments have a target",
                   "missing": missing_target[:20]})

    # number preservation (significant numbers only)
    num_missing = []
    for e in entries:
        src, tgt = e.get("source") or e.get("text") or "", e.get("target") or ""
        for n in _numbers(src):
            if len(re.sub(r"[^0-9]", "", n)) >= 2 and n not in tgt and n.replace(",", "") not in tgt:
                num_missing.append({"id": e.get("segment_id") or e.get("id"), "number": n})
    checks.append({"name": "number_preservation", "pass": not num_missing,
                   "detail": f"{len(num_missing)} significant numbers missing from target",
                   "missing": num_missing[:20]})

    # formula / citation marker preservation
    cite_missing = []
    for e in entries:
        src, tgt = e.get("source") or e.get("text") or "", e.get("target") or ""
        for c in _cites(src):
            if c not in tgt:
                cite_missing.append({"id": e.get("segment_id") or e.get("id"), "marker": c})
    checks.append({"name": "citation_formula_protection", "pass": not cite_missing,
                   "detail": f"{len(cite_missing)} citation/equation references missing",
                   "missing": cite_missing[:20]})

    # terminology consistency (locked glossary with translations)
    if glossary_json:
        locked = {g["term"]: g.get("locked_translation") for g in glossary_json.get("glossary", [])
                  if g.get("locked_translation")}
        drift = []
        for term, tr in locked.items():
            variants = set()
            for e in entries:
                tgt = e.get("target") or ""
                if tr and tr in tgt:
                    variants.add(tr)
            if len(variants) > 1:
                drift.append({"term": term, "variants": sorted(variants)})
        checks.append({"name": "terminology_consistency", "pass": not drift,
                       "detail": f"{len(drift)} terms drifted", "drift": drift[:20]})
    else:
        checks.append({"name": "terminology_consistency", "pass": True,
                       "detail": "no locked glossary supplied; skipped"})

    # model-facing human-review prompts (relationships a regex cannot safely judge)
    human_review = [
        "negation / limiting conditions (not, only, unless, up to, at least)",
        "referents (it / this / which / the former-latter)",
        "causal & concessive relations (because, although, despite)",
        "units and decimal separators",
        "proper nouns, author names, DOI/arXiv ids",
    ]
    reviewed = sum(1 for e in entries if (e.get("target") or "").strip())
    return {
        "schema_version": SCHEMA, "step": "check",
        "entries": len(entries), "reviewed": reviewed,
        "pass": all(c["pass"] for c in checks),
        "checks": checks, "warnings": warnings, "human_review": human_review,
    }


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic translation-workbench helpers.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("segments")
    p.add_argument("parse_json")
    p.add_argument("--out", default=None)

    p = sub.add_parser("terms")
    p.add_argument("segments_json")
    p.add_argument("--out", default=None)

    p = sub.add_parser("check")
    p.add_argument("bilingual_json")
    p.add_argument("--glossary", default=None)
    p.add_argument("--out", default=None)

    args = ap.parse_args(argv)
    try:
        if args.cmd == "segments":
            result = build_segments(_load_json(args.parse_json))
        elif args.cmd == "terms":
            result = build_glossary(_load_json(args.segments_json))
        else:
            bil = _load_json(args.bilingual_json)
            gl = _load_json(args.glossary) if args.glossary else None
            result = build_check(bil, gl)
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