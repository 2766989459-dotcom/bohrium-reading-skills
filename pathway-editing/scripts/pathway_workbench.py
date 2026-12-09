#!/usr/bin/env python3
"""Source-bound biological pathway drawing and source-preserving SVG editing.

Commands:
  scaffold [--mode generate|edit]
  render SPEC --out-prefix PATH [--input-root /input]
  validate SPEC --input-root /input --out validate.json
  map SPEC --input-root /input --out mapping.json
  edit EDIT_SPEC --input-root /input --out-prefix pathway
  import-data TABLE ... (observed CSV/JSON values plus verifiable source records)
  check-exports --prefix pathway --work-dir WORK
  run SPEC --case case.json --out-dir output [--input-root /input]

The native model reads the scientific material and declares the biology.  This
program verifies source anchors, checks the declared graph, renders or edits real
SVG, converts that SVG to PNG/PDF, and records limitations.  Structural, source
and export checks never constitute a claim of scientific correctness.
"""
from __future__ import annotations

import argparse
import copy
import csv
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["svg.fonttype"] = "none"
matplotlib.rcParams["pdf.fonttype"] = 42
matplotlib.rcParams["svg.hashsalt"] = "pathway-workbench-4"
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Ellipse, FancyArrowPatch, FancyBboxPatch, Rectangle

SCHEMA = "pathway-workbench/4.0"
SVG_NS = "http://www.w3.org/2000/svg"
REL_SPEC = {
    "activation": {"arrow": "-|>", "color": "#2e7d32", "label": None, "directed": True},
    "inhibition": {"arrow": "-[", "color": "#c62828", "label": None, "directed": True},
    "phosphorylation": {"arrow": "-|>", "color": "#1565c0", "label": "P", "directed": True},
    "dephosphorylation": {"arrow": "-|>", "color": "#0277bd", "label": "deP", "directed": True},
    "ubiquitination": {"arrow": "-|>", "color": "#6a1b9a", "label": "Ub", "directed": True},
    "acetylation": {"arrow": "-|>", "color": "#8e24aa", "label": "Ac", "directed": True},
    "methylation": {"arrow": "-|>", "color": "#ad1457", "label": "Me", "directed": True},
    "binding": {"arrow": "-", "color": "#455a64", "label": None, "directed": False},
    "recruitment": {"arrow": "-|>", "color": "#e65100", "label": "recruit", "directed": True, "linestyle": "--"},
    "transport": {"arrow": "-|>", "color": "#00838f", "label": "transport", "directed": True},
    "containment": {"arrow": "-", "color": "#78909c", "label": "part of", "directed": False, "linestyle": ":"},
    "cleavage": {"arrow": "-|>", "color": "#5d4037", "label": "cleave", "directed": True},
    "degradation": {"arrow": "-|>", "color": "#616161", "label": "deg", "directed": True},
}
KIND_SPEC = {
    "gene": {"shape": "ellipse", "italic": True, "color": "#e3f2fd"},
    "protein": {"shape": "round", "italic": False, "color": "#e8f5e9"},
    "complex": {"shape": "square", "italic": False, "color": "#fff3e0"},
    "family": {"shape": "round", "italic": False, "color": "#fce4ec", "dashed": True},
    "cell_type": {"shape": "round", "italic": False, "color": "#f3e5f5"},
    "other": {"shape": "round", "italic": False, "color": "#fafafa"},
}
DIRECTIONS = ("forward", "backward", "bidirectional")
EVIDENCE_STRENGTHS = ("direct", "inferential", "uncertain")
REVIEW_ITEMS = ("entities_and_relations", "direction_and_compartments", "legend_and_data", "labels_and_overlap")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def norm_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(name, str(path))
    finally:
        if os.path.exists(name):
            os.unlink(name)


def write_json(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def source_refs(item: Dict[str, Any]) -> List[str]:
    value = item.get("source_ids", item.get("source"))
    if isinstance(value, str) and value:
        return [value]
    if isinstance(value, list) and all(isinstance(x, str) and x for x in value):
        return list(value)
    return []


def safe_input_path(root: Path, name: Any) -> Path:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("source file must be a non-empty path")
    root = root.resolve()
    candidate = Path(name)
    path = (candidate if candidate.is_absolute() else root / candidate).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        raise ValueError("source path escapes input root: %s" % name)
    if not path.is_file():
        raise FileNotFoundError("source file not found: %s" % name)
    return path


def json_pointer(document: Any, pointer: str) -> Any:
    if pointer in ("", "/"):
        return document
    if not pointer.startswith("/"):
        raise ValueError("json_pointer must start with '/'")
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            current = current[int(token)]
        else:
            current = current[token]
    return current


def extract_pdf(path: Path) -> Tuple[List[str], str]:
    pypdf_error = "pypdf unavailable"
    try:
        from pypdf import PdfReader  # type: ignore
        reader = PdfReader(str(path))
        return [(page.extract_text() or "") for page in reader.pages], "pypdf"
    except ImportError:
        pass
    except Exception as exc:
        pypdf_error = "%s: %s" % (type(exc).__name__, exc)
    executable = shutil.which("pdftotext")
    if executable:
        proc = subprocess.run([executable, "-layout", str(path), "-"], capture_output=True, timeout=60)
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", errors="replace").split("\f"), "pdftotext"
        pypdf_error += "; pdftotext: " + proc.stderr.decode("utf-8", errors="replace")[:300]
    raise RuntimeError("PDF text extraction unavailable/failed: " + pypdf_error)


class SourceBinder:
    """Bind source IDs to actual files, exact anchors, locators and content hashes."""

    def __init__(self, spec: Dict[str, Any], input_root: Path):
        self.input_root = input_root.resolve()
        raw = spec.get("sources") or spec.get("source_registry") or []
        if isinstance(raw, dict):
            records = []
            for key, value in raw.items():
                if isinstance(value, dict):
                    record = dict(value)
                    record.setdefault("id", key)
                    records.append(record)
        elif isinstance(raw, list):
            records = [dict(x) for x in raw if isinstance(x, dict)]
        else:
            records = []
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.results: Dict[str, Dict[str, Any]] = {}
        self.registry_errors: List[str] = []
        for index, original in enumerate(records, 1):
            record = copy.deepcopy(original)
            sid = str(record.get("id") or "S%d" % index)
            if sid in self.by_id:
                self.registry_errors.append("duplicate source id: %s" % sid)
                continue
            record["id"] = sid
            self.by_id[sid] = record

    def verify_all(self) -> Dict[str, Any]:
        for sid, record in self.by_id.items():
            self.results[sid] = self._verify(record)
        values = list(self.results.values())
        return {
            "sources": [self.results[k] for k in sorted(self.results)],
            "verified": sorted(k for k, v in self.results.items() if v.get("status") == "verified"),
            "unverified": sorted(k for k, v in self.results.items() if v.get("status") == "unverified"),
            "missing": sorted(k for k, v in self.results.items() if v.get("status") == "missing"),
            "all_verified": bool(values) and not self.registry_errors and all(v.get("verified") for v in values),
            "registry_errors": list(self.registry_errors),
        }

    def _verify(self, record: Dict[str, Any]) -> Dict[str, Any]:
        sid = record["id"]
        out: Dict[str, Any] = {
            "id": sid, "file": record.get("file"), "version": record.get("version"),
            "quote": record.get("quote"), "page": record.get("page"),
            "locator": record.get("locator"), "json_pointer": record.get("json_pointer"),
            "verified": False, "status": "unverified",
        }
        try:
            path = safe_input_path(self.input_root, record.get("file"))
            out["resolved_path"] = str(path)
            out["sha256"] = sha256_file(path)
            out["bytes"] = path.stat().st_size
            declared = record.get("sha256")
            if declared and declared != out["sha256"]:
                raise ValueError("declared SHA-256 does not match actual source bytes")
            quote = record.get("quote")
            if not isinstance(quote, str) or len(norm_text(quote)) < 3:
                raise ValueError("a verbatim quote of at least 3 non-space characters is required")
            suffix = path.suffix.lower()
            pages: Optional[List[str]] = None
            if suffix == ".pdf":
                pages, extractor = extract_pdf(path)
                out["extractor"] = extractor
                out["page_count"] = len(pages)
                page = record.get("page")
                if page is not None:
                    if not isinstance(page, int) or isinstance(page, bool) or page < 1 or page > len(pages):
                        raise ValueError("PDF page is outside the actual document")
                    text = pages[page - 1]
                else:
                    text = "\n".join(pages)
            elif suffix in (".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".svg"):
                text = path.read_bytes().decode("utf-8-sig")
                if suffix == ".json" and record.get("json_pointer") is not None:
                    selected = json_pointer(json.loads(text), str(record["json_pointer"]))
                    text = selected if isinstance(selected, str) else json.dumps(selected, ensure_ascii=False)
            else:
                raise ValueError("supported source types are UTF-8 text/CSV/JSON and PDF")
            locator = record.get("locator") or {}
            if not isinstance(locator, dict):
                raise ValueError("locator must be an object")
            lines = locator.get("lines")
            if locator.get("row") is not None:
                row = locator.get("row")
                if not isinstance(row, int) or isinstance(row, bool) or row < 1:
                    raise ValueError("locator.row must be a positive one-based integer")
                lines = [row, row]
            if lines is not None:
                if (not isinstance(lines, list) or len(lines) != 2 or
                        not all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in lines)):
                    raise ValueError("locator.lines must be [start,end], one-based")
                actual_lines = text.splitlines()
                if lines[0] > lines[1] or lines[1] > len(actual_lines):
                    raise ValueError("line locator is outside the actual source")
                text = "\n".join(actual_lines[lines[0] - 1:lines[1]])
            if norm_text(quote) not in norm_text(text):
                out["match"] = "not_found"
                raise ValueError("verbatim quote not found in the selected actual source span")
            out["verified"] = True
            out["status"] = "verified"
            out["match"] = "normalized_whitespace_exact_substring"
            if pages is not None and record.get("page") is None:
                out["matched_pages"] = [i + 1 for i, page_text in enumerate(pages)
                                        if norm_text(quote) in norm_text(page_text)]
        except FileNotFoundError as exc:
            out["status"] = "missing"
            out["error"] = "%s: %s" % (type(exc).__name__, exc)
        except Exception as exc:
            out["status"] = "unverified"
            out["error"] = "%s: %s" % (type(exc).__name__, exc)
        return out

    def bindings_for(self, item: Dict[str, Any]) -> List[Dict[str, Any]]:
        bindings = []
        for ref in source_refs(item):
            if ref in self.results:
                bindings.append(copy.deepcopy(self.results[ref]))
            elif ref in self.by_id:
                bindings.append(copy.deepcopy(self._verify(self.by_id[ref])))
            else:
                bindings.append({"id": ref, "verified": False, "status": "missing",
                                 "error": "source id is not registered"})
        return bindings


def build_scaffold(mode: str = "generate") -> Dict[str, Any]:
    sources = [{"id": "S1", "file": "<actual path relative to input root>",
                "quote": "<verbatim source text>", "sha256": "<optional actual SHA-256>",
                "page": "<PDF page, optional>", "json_pointer": "</rows/0, optional>",
                "locator": {"lines": "<[start,end], optional>"}, "version": "<source version, optional>"}]
    common = {
        "schema_version": SCHEMA, "mode": mode, "sources": sources,
        "result_fields": {"<case-specific output_contract key>": "<explicit value>"},
        "uncertainty": ["<missing or ambiguous scientific fact>"],
        "visual_review": {"passed": False, "reviewer": "<native model or human>",
                          "reviewed_png_sha256": "<hash of actually inspected pathway.png>",
                          "checks": {key: False for key in REVIEW_ITEMS}},
    }
    if mode == "edit":
        common.update({
            "source_svg": "<actual existing SVG under input root>",
            "source_svg_sha256": "<optional expected source SHA-256>", "atomic": True,
            "operations": [{"id": "O1", "op": "set_text", "target": "<existing unique XML id>",
                            "expected": "<exact old text>", "value": "<source-bound new text>",
                            "reason": "<scientific reason>", "source": "S1"}],
        })
        return common
    common.update({
        "title": "<figure title>",
        "entities": [{"id": "<unique>", "label": "<display>", "canonical": "<canonical name>",
                      "aliases": ["<synonym>"], "species": "<Hs|Mm|...>", "kind": "protein",
                      "role": "<receptor|kinase|transcription_factor|...>", "compartment": "<declared id>",
                      "source": "S1", "rank": "<optional>", "x": "<optional>", "y": "<optional>"}],
        "relations": [{"from": "<entity id>", "to": "<entity id>", "type": "|".join(REL_SPEC),
                       "direction": "forward|backward|bidirectional", "evidence_strength": "direct",
                       "source": "S1"}],
        "compartments": [{"id": "<unique>", "label": "<display>", "order": 1, "source": "S1"}],
        "data_encoding": [{"entity": "<entity id>", "metric": "expression", "value": 1.0,
                           "unit": "<actual unit>", "source": "S1"}],
        "legend": [{"type": "activation", "label": "activation", "source": "S1"}],
        "layout": {"width": 8.0, "height": 5.5, "dpi": 300},
    })
    return common


def _check(name: str, passed: bool, detail: str, items: Optional[Sequence[Any]] = None,
           severity: str = "error") -> Dict[str, Any]:
    return {"name": name, "pass": bool(passed), "severity": severity, "detail": detail,
            "items": list(items or [])[:50]}


def _used_source_items(spec: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    if spec.get("mode") == "edit" or spec.get("source_svg"):
        return [("operations", x) for x in spec.get("operations") or [] if isinstance(x, dict)]
    items = []
    for collection in ("entities", "relations", "compartments", "data_encoding", "legend"):
        items.extend((collection, x) for x in spec.get(collection) or [] if isinstance(x, dict))
    return items


def build_mapping(spec: Dict[str, Any], binder: SourceBinder) -> Dict[str, Any]:
    if not binder.results:
        binder.verify_all()
    mapping: Dict[str, Any] = {
        "schema_version": SCHEMA, "step": "map", "spec_sha256": canonical_hash(spec),
        "sources": [binder.results[k] for k in sorted(binder.results)],
        "source_summary": binder.verify_all(),
        "scientific_review": "Source matching supports audit but does not prove entity selection, relation direction or biological correctness.",
        "human_confirmation": spec.get("human_confirmation", "not provided"),
    }
    if spec.get("mode") == "edit" or spec.get("source_svg"):
        try:
            path = safe_input_path(binder.input_root, spec.get("source_svg"))
            mapping["source_svg"] = {"path": str(path), "sha256": sha256_file(path)}
        except Exception as exc:
            mapping["source_svg"] = {"path": spec.get("source_svg"), "status": "missing", "error": str(exc)}
        mapping["operations"] = [{**{k: op.get(k) for k in ("id", "op", "target", "expected", "value", "reason")},
                                   "source_bindings": binder.bindings_for(op)} for op in spec.get("operations") or []]
        return mapping
    mapping["entities"] = [{**{k: e.get(k) for k in ("id", "label", "canonical", "aliases", "species", "kind", "role", "compartment")},
                             "source_bindings": binder.bindings_for(e)} for e in spec.get("entities") or []]
    mapping["relations"] = [{**{k: r.get(k) for k in ("from", "to", "type", "direction", "evidence_strength")},
                              "source_bindings": binder.bindings_for(r)} for r in spec.get("relations") or []]
    mapping["compartments"] = [{**{k: c.get(k) for k in ("id", "label", "order")},
                                 "source_bindings": binder.bindings_for(c)} for c in spec.get("compartments") or []]
    mapping["data_encoding"] = [{**copy.deepcopy(d), "source_bindings": binder.bindings_for(d)}
                                 for d in spec.get("data_encoding") or []]
    mapping["legend"] = [{**copy.deepcopy(x), "source_bindings": binder.bindings_for(x)}
                          for x in spec.get("legend") or []]
    mapping["edit_history"] = spec.get("edit_history") or []
    return mapping


def _legend_has_type(legend: List[Dict[str, Any]], rel_type: str) -> bool:
    for item in legend:
        if item.get("type") == rel_type or norm_text(item.get("label")).lower() == rel_type:
            return True
        if item.get("symbol") == REL_SPEC[rel_type]["arrow"] and rel_type in ("activation", "inhibition", "binding"):
            return True
    return False


def _validate_data_values(spec: Dict[str, Any], binder: SourceBinder) -> List[str]:
    problems = []
    number_pattern = re.compile(r"[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")
    for data in spec.get("data_encoding") or []:
        name = "%s/%s" % (data.get("entity"), data.get("metric"))
        bindings = [b for b in binder.bindings_for(data) if b.get("verified")]
        if not bindings:
            problems.append(name + ": no verified source quote for encoded value")
            continue
        value = data.get("value")
        value_found = False
        unit_found = False
        for binding in bindings:
            quote = str(binding.get("quote") or "")
            try:
                numbers = [float(x.replace(",", "")) for x in number_pattern.findall(quote)]
                found = any(math.isclose(float(value), actual, rel_tol=1e-12, abs_tol=1e-12) for actual in numbers)
            except (TypeError, ValueError):
                found = False
            value_found = value_found or found
            unit_found = unit_found or norm_text(data.get("unit")) in norm_text(quote)
        if not value_found:
            problems.append("%s: value %r not found in verified source quote" % (name, value))
        if not unit_found:
            problems.append("%s: unit %r not found in verified source quote" % (name, data.get("unit")))
    return problems


def build_validate(spec: Dict[str, Any], binder: SourceBinder) -> Dict[str, Any]:
    binder.verify_all()
    checks: List[Dict[str, Any]] = []
    used_items = _used_source_items(spec)
    used_refs = [ref for _, item in used_items for ref in source_refs(item)]
    missing_refs = sorted(set(used_refs) - set(binder.by_id))
    unverified_refs = sorted(ref for ref in set(used_refs)
                             if ref in binder.results and not binder.results[ref].get("verified"))
    source_ok = bool(used_refs) and not missing_refs and not unverified_refs and not binder.registry_errors
    checks.append(_check("source_binding", source_ok,
                         "every used source ID must resolve to actual bytes and a verbatim quote",
                         missing_refs + unverified_refs + binder.registry_errors))
    unsourced = ["%s:%s" % (collection, item.get("id") or item.get("entity") or item.get("from") or "?")
                 for collection, item in used_items if not source_refs(item)]
    checks.append(_check("element_sources", not unsourced, "every scientific element/edit needs a source ID", unsourced))
    source_states = {state: sorted(k for k, v in binder.results.items() if v.get("status") == state)
                     for state in ("verified", "unverified", "missing")}
    source_states["missing"] = sorted(set(source_states["missing"] + missing_refs))

    if spec.get("mode") == "edit" or spec.get("source_svg"):
        problems = []
        operations = spec.get("operations") or []
        for index, op in enumerate(operations, 1):
            oid = op.get("id") or "O%d" % index
            if op.get("op") not in ("set_text", "set_attribute", "set_style", "move"):
                problems.append("%s: unsupported op" % oid)
            if not op.get("target") or not op.get("reason"):
                problems.append("%s: target and reason required" % oid)
            expected_key = "expected_transform" if op.get("op") == "move" else "expected"
            if expected_key not in op:
                problems.append("%s: %s old-value guard required" % (oid, expected_key))
        try:
            safe_input_path(binder.input_root, spec.get("source_svg"))
            source_svg_ok = True
        except Exception as exc:
            source_svg_ok = False
            problems.append(str(exc))
        checks.append(_check("edit_operations", bool(operations) and not problems,
                             "ID-targeted source SVG edits require old-value guards and reasons", problems))
        checks.append(_check("edit_source", source_svg_ok, "source_svg must be an actual input SVG"))
        return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in checks),
                "checks": checks, "source_states": source_states,
                "scientific_correctness": "not assessed by deterministic validation"}

    ents = spec.get("entities") or []
    rels = spec.get("relations") or []
    comps = spec.get("compartments") or []
    ids = {e.get("id") for e in ents}
    comp_ids = {c.get("id") for c in comps}
    entity_ids = [e.get("id") for e in ents]
    duplicate_entities = sorted({str(x) for x in entity_ids if entity_ids.count(x) > 1})
    checks.append(_check("entity_id_uniqueness", bool(ents) and not duplicate_entities,
                         "entity IDs must be present and unique", duplicate_entities))
    layout = spec.get("layout") or {}
    try:
        width, height = float(layout.get("width", 8)), float(layout.get("height", 5.5))
        bad_bounds = [e.get("id") for e in ents
                      if (e.get("x") is not None and not 0 <= float(e["x"]) <= width)
                      or (e.get("y") is not None and not 0 <= float(e["y"]) <= height)]
    except (TypeError, ValueError):
        bad_bounds = ["<invalid layout or coordinate>"]
    checks.append(_check("layout_bounds", not bad_bounds,
                         "explicit entity coordinates must lie within the declared canvas", bad_bounds))
    bad_ent = [e.get("id") for e in ents
               if not e.get("id") or not e.get("label") or not e.get("canonical")
               or e.get("kind") not in KIND_SPEC]
    checks.append(_check("entity_naming", not bad_ent,
                         "entities require id/label/canonical/kind; source IDs checked separately", bad_ent))
    if comps:
        misplaced = [e.get("id") for e in ents if e.get("compartment") not in comp_ids]
        checks.append(_check("compartment_placement", not misplaced,
                             "entities must use declared compartments", misplaced))
        role_warnings = []
        for entity in ents:
            role = norm_text(entity.get("role")).lower()
            comp = norm_text(entity.get("compartment")).lower()
            if role == "receptor" and "membrane" not in comp:
                role_warnings.append("%s: receptor not in membrane" % entity.get("id"))
            if role == "transcription_factor" and "nucleus" not in comp:
                role_warnings.append("%s: transcription factor not in nucleus" % entity.get("id"))
        checks.append(_check("role_compartment_review", True,
                             "role/compartment warnings require native scientific review", role_warnings, "warning"))
    bad_rel = []
    seen = set()
    duplicates = []
    for relation in rels:
        key = (relation.get("from"), relation.get("to"), relation.get("type"), relation.get("direction"))
        if key in seen:
            duplicates.append(str(key))
        seen.add(key)
        label = "%s->%s" % (relation.get("from"), relation.get("to"))
        if relation.get("from") not in ids or relation.get("to") not in ids:
            bad_rel.append(label + " unknown endpoint")
        elif relation.get("type") not in REL_SPEC:
            bad_rel.append(label + " invalid type")
        elif relation.get("direction") not in DIRECTIONS:
            bad_rel.append(label + " invalid direction")
        elif relation.get("evidence_strength") and relation.get("evidence_strength") not in EVIDENCE_STRENGTHS:
            bad_rel.append(label + " invalid evidence strength")
    checks.append(_check("relation_semantics", not bad_rel, "typed relations need existing endpoints and directions", bad_rel))
    checks.append(_check("relation_uniqueness", not duplicates, "duplicate typed directed edges", duplicates))
    if comps:
        ecomp = {e.get("id"): e.get("compartment") for e in ents}
        cross = ["%s->%s" % (r.get("from"), r.get("to")) for r in rels
                 if ecomp.get(r.get("from")) != ecomp.get(r.get("to")) and r.get("type") != "transport"]
        checks.append(_check("translocation_semantics", True,
                             "cross-compartment non-transport edges require biological review", cross, "warning"))
    bad_data = []
    for data in spec.get("data_encoding") or []:
        try:
            finite = math.isfinite(float(data.get("value")))
        except (TypeError, ValueError):
            finite = False
        if data.get("entity") not in ids or not data.get("metric") or not data.get("unit") or not finite:
            bad_data.append(str(data.get("entity")))
    checks.append(_check("data_encoding", not bad_data,
                         "encodings require entity/metric/finite value/unit; source values checked separately", bad_data))
    encoding_keys = [(d.get("entity"), d.get("metric")) for d in spec.get("data_encoding") or []]
    duplicate_encodings = sorted({str(k) for k in encoding_keys if encoding_keys.count(k) > 1})
    checks.append(_check("data_uniqueness", not duplicate_encodings,
                         "one value per entity/metric", duplicate_encodings))
    value_problems = _validate_data_values(spec, binder)
    checks.append(_check("data_value_binding", not value_problems,
                         "each displayed value and unit must occur in its own verified quote", value_problems))
    used = {r.get("type") for r in rels if r.get("type") in REL_SPEC}
    legend = spec.get("legend") or []
    missing_legend = [t for t in sorted(used) if not _legend_has_type(legend, t)]
    checks.append(_check("legend_consistency", not missing_legend,
                         "declared legend must cover every used relation type", missing_legend))
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in checks),
            "checks": checks, "source_states": source_states,
            "scientific_correctness": "not assessed; native model/source comparison remains required"}


def import_table(path: str, entity_column: str, value_column: str, metric: str, unit: Optional[str],
                 source: str, entity_map_path: Optional[str] = None,
                 unit_column: Optional[str] = None) -> Dict[str, Any]:
    """Import observed cells and emit one hash/quote/locator-bound source per row."""
    if not source or not metric or (not unit and not unit_column):
        raise ValueError("import-data requires source, metric and unit or unit-column")
    source_path = Path(path).resolve()
    digest = sha256_file(source_path)
    if source_path.suffix.lower() == ".csv":
        text = source_path.read_text(encoding="utf-8-sig")
        rows = list(csv.DictReader(text.splitlines()))
        json_rows = False
    elif source_path.suffix.lower() == ".json":
        payload = json.loads(source_path.read_text(encoding="utf-8-sig"))
        rows = payload.get("rows") if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            raise ValueError("JSON table must be a list or an object containing rows[]")
        json_rows = True
    else:
        raise ValueError("import-data supports CSV and JSON tables")
    entity_map = read_json(Path(entity_map_path)) if entity_map_path else {}
    encodings, registry, skipped = [], [], []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError("row %d is not an object" % (index + 2))
        raw_entity, raw_value = row.get(entity_column), row.get(value_column)
        if raw_entity in (None, "") and raw_value in (None, ""):
            skipped.append({"row": index + 2, "reason": "empty entity and value"})
            continue
        if raw_entity in (None, "") or raw_value in (None, ""):
            raise ValueError("row %d has an incomplete entity/value pair" % (index + 2))
        actual_unit = row.get(unit_column) if unit_column else unit
        if actual_unit in (None, ""):
            raise ValueError("row %d has no unit" % (index + 2))
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            raise ValueError("row %d value is not numeric: %r" % (index + 2, raw_value))
        if not math.isfinite(value):
            raise ValueError("row %d value is not finite" % (index + 2))
        sid = "%s_row%d" % (source, index + 2)
        record: Dict[str, Any] = {"id": sid, "file": str(source_path), "sha256": digest}
        if json_rows:
            pointer = "/rows/%d" % index if isinstance(payload, dict) else "/%d" % index
            record.update({"json_pointer": pointer, "quote": json.dumps(row, ensure_ascii=False)})
        else:
            physical = text.splitlines()
            if index + 1 >= len(physical):
                raise ValueError("CSV row locator is outside the actual source")
            record.update({"locator": {"lines": [index + 2, index + 2]}, "quote": physical[index + 1]})
        registry.append(record)
        encodings.append({"entity": entity_map.get(str(raw_entity), str(raw_entity)), "metric": metric,
                          "value": value, "unit": str(actual_unit), "source": sid})
    return {"schema_version": SCHEMA, "step": "import-data", "source_table": str(source_path),
            "source_sha256": digest, "entity_column": entity_column, "value_column": value_column,
            "rows_read": len(rows), "rows_skipped": skipped, "sources": registry, "data_encoding": encodings}


def _layout(entities: List[Dict[str, Any]], compartments: List[Dict[str, Any]], width: float, height: float,
            relations: List[Dict[str, Any]]):
    ordered = sorted(compartments, key=lambda c: c.get("order", 0))
    band_h = height / max(len(ordered), 1)
    bands = {c["id"]: (height - band_h * (i + 1), band_h) for i, c in enumerate(ordered)}
    grouped = defaultdict(list)
    for entity in entities:
        grouped[entity.get("compartment") or (ordered[0]["id"] if ordered else "")].append(entity)
    ranks = {e.get("id"): 0 for e in entities}
    if not any(e.get("rank") is not None for e in entities):
        for _ in range(max(len(entities), 1)):
            changed = False
            for relation in relations:
                if relation.get("type") in ("binding", "containment") or relation.get("direction") == "bidirectional":
                    continue
                source, target = relation.get("from"), relation.get("to")
                if relation.get("direction") == "backward":
                    source, target = target, source
                if source in ranks and target in ranks and ranks[target] < ranks[source] + 1:
                    ranks[target] = ranks[source] + 1
                    changed = True
            if not changed:
                break
    positions = {}
    for cid, original_items in grouped.items():
        items = sorted(original_items, key=lambda e: (e.get("rank", ranks.get(e.get("id"), 0)), str(e.get("id"))))
        y_top, bh = bands.get(cid, (0, height))
        cols = max(1, math.ceil(math.sqrt(len(items))))
        rows = max(1, math.ceil(len(items) / cols))
        for k, entity in enumerate(items):
            col, row = k % cols, k // cols
            x = width * 0.18 + width * 0.64 * ((col + 0.5) / cols)
            y = y_top + bh * (1 - (row + 0.5) / rows)
            if entity.get("x") is not None:
                x = float(entity["x"])
            if entity.get("y") is not None:
                y = float(entity["y"])
            positions[entity["id"]] = (x, y)
    return positions, bands


def _draw_compartments(ax, comps, bands, width, height):
    for c in comps:
        y_top, bh = bands.get(c["id"], (0, height))
        gid = "layer-compartment--%s" % c.get("id")
        if "membrane" in str(c.get("id", "")).lower():
            for line_index, offset in enumerate((0.05, 0.12)):
                ax.plot([0.08 * width, 0.92 * width], [y_top + bh / 2 + offset] * 2,
                        color="#90a4ae", lw=1.0, gid="%s--%d" % (gid, line_index))
        else:
            ax.add_patch(Rectangle((0.08 * width, y_top), 0.84 * width, bh, fill=False, linestyle="--",
                                   edgecolor="#b0bec5", linewidth=1.0, gid=gid))
        ax.text(0.1 * width, y_top + bh - 0.12, c.get("label", ""), ha="left", va="top",
                fontsize=8.5, color="#607d8b", style="italic", gid="layer-compartment-label--%s" % c.get("id"))


def _draw_relation(ax, relation, positions, mutual, index):
    if relation.get("from") not in positions or relation.get("to") not in positions:
        return
    a, b = positions[relation["from"]], positions[relation["to"]]
    if relation.get("direction") == "backward":
        a, b = b, a
    style = REL_SPEC.get(relation.get("type"), REL_SPEC["binding"])
    arrow = "<|-|>" if relation.get("direction") == "bidirectional" and style["directed"] else style["arrow"]
    kwargs = dict(arrowstyle=arrow, mutation_scale=15, lw=1.5, color=style["color"],
                  shrinkA=25, shrinkB=25, gid="layer-relation--%d" % index)
    if "linestyle" in style:
        kwargs["linestyle"] = style["linestyle"]
    if relation.get("evidence_strength") == "uncertain":
        kwargs["alpha"] = 0.5
    if mutual or relation.get("direction") == "backward" or b[0] < a[0]:
        kwargs["connectionstyle"] = "arc3,rad=0.28"
    ax.add_patch(FancyArrowPatch(a, b, **kwargs))
    label = style.get("label")
    if relation.get("evidence_strength") == "uncertain":
        label = (label + "?" if label else "?")
    if label:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = max(math.hypot(dx, dy), 1e-6)
        ax.text(mx - dy / length * 0.13, my + dx / length * 0.13, label,
                ha="center", va="center", fontsize=6.5, color=style["color"], fontweight="bold",
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.75, "pad": 0.15},
                gid="layer-relation-label--%d" % index)


def _label_color(face_color: Any) -> str:
    try:
        r, g, b = face_color[:3]
        luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
        return "#ffffff" if luminance < 0.45 else "#212121"
    except (TypeError, ValueError, IndexError):
        return "#212121"


def build_render(spec: Dict[str, Any], out_prefix: str) -> Dict[str, Any]:
    entities, rels = spec.get("entities") or [], spec.get("relations") or []
    comps, denc = spec.get("compartments") or [], spec.get("data_encoding") or []
    layout = spec.get("layout") or {}
    width, height, dpi = float(layout.get("width", 8)), float(layout.get("height", 5.5)), int(layout.get("dpi", 300))
    positions, bands = _layout(entities, comps, width, height, rels)
    values = {}
    for data in denc:
        try:
            values[data.get("entity")] = float(data.get("value"))
        except (TypeError, ValueError):
            pass
    vmin, vmax = (min(values.values()), max(values.values())) if values else (0.0, 1.0)
    cmap = plt.cm.viridis
    Path(out_prefix).parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(width, height))
    ax.set_xlim(0, width); ax.set_ylim(0, height); ax.set_aspect("equal"); ax.axis("off")
    _draw_compartments(ax, comps, bands, width, height)
    pairs = {(r.get("from"), r.get("to")) for r in rels}
    for index, relation in enumerate(rels, 1):
        _draw_relation(ax, relation, positions, (relation.get("to"), relation.get("from")) in pairs, index)
    for entity in entities:
        x, y = positions[entity["id"]]
        kind = KIND_SPEC.get(entity.get("kind"), KIND_SPEC["other"])
        if entity["id"] in values:
            fraction = (values[entity["id"]] - vmin) / (vmax - vmin) if vmax > vmin else 0.5
            face = cmap(fraction)
        else:
            face = kind["color"]
        edge, line_style = ("#ad1457", "--") if kind.get("dashed") else ("#37474f", "-")
        gid = "layer-entity--%s" % entity["id"]
        if kind["shape"] == "ellipse":
            ax.add_patch(Ellipse((x, y), 1.35, 0.58, fc=face, ec=edge, lw=1.1, linestyle=line_style, gid=gid))
        else:
            ax.add_patch(FancyBboxPatch((x - 0.68, y - 0.29), 1.36, 0.58,
                                        boxstyle="round,pad=0.02" if kind["shape"] == "round" else "square,pad=0.02",
                                        fc=face, ec=edge, lw=1.1, linestyle=line_style, gid=gid))
        ax.text(x, y, entity.get("label", entity["id"]), ha="center", va="center", fontsize=8.2,
                color=_label_color(face), style="italic" if kind["italic"] else "normal",
                gid="layer-entity-label--%s" % entity["id"])
    used = [t for t in REL_SPEC if any(r.get("type") == t for r in rels)]
    custom = {x.get("type"): x.get("label") for x in spec.get("legend") or [] if x.get("type")}
    handles = []
    for rel_type in used:
        style = REL_SPEC[rel_type]
        marker = "|" if rel_type == "inhibition" else (">" if style["directed"] else None)
        handles.append(Line2D([0, 1], [0, 0], color=style["color"], lw=1.5,
                              linestyle=style.get("linestyle", "-"), marker=marker, markevery=[1], markersize=7,
                              markeredgewidth=1.5, markerfacecolor=style["color"], label=custom.get(rel_type) or rel_type))
    if handles:
        legend = ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.02, 1.0),
                           frameon=False, fontsize=7, title="Relations", title_fontsize=8)
        legend.set_gid("layer-legend")
    if values:
        scalar = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(vmin, vmax))
        scalar.set_array([])
        colorbar = fig.colorbar(scalar, ax=ax, orientation="horizontal", fraction=0.045, pad=0.12)
        first = denc[0]
        colorbar.set_label("%s (%s)" % (first.get("metric", "value"), first.get("unit", "")), fontsize=7)
        colorbar.ax.xaxis.label.set_gid("layer-legend-colorbar")
        colorbar.ax.tick_params(labelsize=6)
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=11, pad=12, gid="layer-title")
    fig.savefig(out_prefix + ".svg", format="svg", bbox_inches="tight", dpi=dpi, metadata={"Date": None})
    fig.savefig(out_prefix + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf", bbox_inches="tight", metadata={"CreationDate": None})
    plt.close(fig)
    svg_path = Path(out_prefix + ".svg")
    inspection = inspect_svg(svg_path)
    files = {ext: Path(out_prefix + "." + ext) for ext in ("svg", "png", "pdf")}
    layers = sorted({x.split("--", 1)[0] for x in inspection.get("layers", [])})
    return {"schema_version": SCHEMA, "step": "render", "mode": "generate",
            "entities": len(entities), "relations": len(rels), "compartments": len(comps),
            "canvas": {"width": width, "height": height, "dpi": dpi},
            "files": {k: str(v) for k, v in files.items()},
            "file_bytes": {k: v.stat().st_size for k, v in files.items()},
            "sha256": {k: sha256_file(v) for k, v in files.items()},
            "svg_text_elements": inspection.get("text_count", 0), "svg_layers": layers,
            "export_checks": {"all_nonempty": all(v.stat().st_size > 0 for v in files.values()),
                              "svg_real_text": bool(inspection.get("editable_text_present")),
                              "svg_unique_ids": bool(inspection.get("unique_ids")),
                              "required_layers": all(layer in layers for layer in (["entity"] + (["relation", "legend"] if rels else [])))}}


# Source-preserving edits of an actual supplied SVG.
def register_svg_namespaces(path: Path) -> None:
    try:
        for _, item in ET.iterparse(str(path), events=("start-ns",)):
            ET.register_namespace(item[0] or "", item[1])
    except Exception:
        ET.register_namespace("", SVG_NS)


def parse_svg(path: Path) -> ET.ElementTree:
    register_svg_namespaces(path)
    return ET.parse(str(path), parser=ET.XMLParser(target=ET.TreeBuilder(insert_comments=True)))


def local_tag(element: ET.Element) -> str:
    return str(element.tag).split("}", 1)[-1]


def element_paths(root: ET.Element) -> Dict[str, ET.Element]:
    result = {}
    def walk(element: ET.Element, path: str) -> None:
        result[path] = element
        for index, child in enumerate(list(element)):
            walk(child, "%s/%d" % (path, index))
    walk(root, "0")
    return result


def element_by_id(root: ET.Element, target: Any) -> Optional[ET.Element]:
    matches = [e for e in root.iter() if e.attrib.get("id") == target]
    return matches[0] if len(matches) == 1 else None


def direct_fingerprints(root: ET.Element) -> Dict[str, str]:
    return {path: canonical_hash([str(element.tag), sorted(element.attrib.items()), element.text, element.tail])
            for path, element in element_paths(root).items()}


def svg_ids(root: ET.Element) -> List[str]:
    return sorted(e.attrib["id"] for e in root.iter() if "id" in e.attrib)


def edit_svg(spec: Dict[str, Any], binder: SourceBinder, output_svg: Path) -> Dict[str, Any]:
    """Apply all guarded operations in memory; failed atomic edits publish nothing."""
    report: Dict[str, Any] = {"schema_version": SCHEMA, "step": "edit", "mode": "edit",
                              "atomic": spec.get("atomic", True), "changes": [], "applied_changes": [],
                              "errors": [], "files": {"svg": str(output_svg)}, "exports": {},
                              "atomic_rollback": False, "success": False}
    if not binder.results:
        binder.verify_all()
    try:
        source_path = safe_input_path(binder.input_root, spec.get("source_svg"))
        if not spec.get("operations"):
            raise ValueError("actual SVG edit requires at least one explicit operation")
        if source_path.suffix.lower() != ".svg":
            raise ValueError("source_svg must have .svg extension")
        source_bytes = source_path.read_bytes()
        report["source_svg"] = str(source_path)
        report["source_sha256"] = sha256_bytes(source_bytes)
        if spec.get("source_svg_sha256") and spec["source_svg_sha256"] != report["source_sha256"]:
            raise ValueError("source_svg_sha256 does not match actual supplied SVG")
        original = parse_svg(source_path)
        working = copy.deepcopy(original)
        root = working.getroot()
        original_paths = element_paths(original.getroot())
        original_fps = direct_fingerprints(original.getroot())
        changed_paths = set()
        path_by_id = {e.attrib.get("id"): p for p, e in original_paths.items() if e.attrib.get("id")}
        for index, op in enumerate(spec.get("operations") or [], 1):
            oid = op.get("id") or "O%d" % index
            try:
                if not op.get("reason"):
                    raise ValueError("every edit needs a scientific/layout reason")
                bindings = binder.bindings_for(op)
                if not bindings or not all(b.get("verified") for b in bindings):
                    raise ValueError("every edit needs registered, verified source bindings")
                kind = op.get("op")
                if kind in ("set_text", "set_attribute", "set_style"):
                    value = op.get("value")
                    if not isinstance(value, str) or not any(norm_text(value) in norm_text(b.get("quote")) for b in bindings):
                        raise ValueError("new text/attribute/style value must occur in a verified source quote")
                target_id = op.get("target")
                target = element_by_id(root, target_id)
                if target is None:
                    raise ValueError("target id must exist exactly once: %s" % target_id)
                kind = op.get("op")
                change: Dict[str, Any] = {"id": oid, "op": kind, "target": target_id,
                                          "reason": op.get("reason"), "source_bindings": bindings}
                if kind == "set_text":
                    candidates = [target] if local_tag(target) in ("text", "tspan") else [e for e in target.iter() if local_tag(e) in ("text", "tspan")]
                    if len(candidates) != 1:
                        raise ValueError("set_text target must contain exactly one text/tspan leaf")
                    text_el = candidates[0]
                    if list(text_el):
                        raise ValueError("nested text children require an explicit leaf tspan target")
                    old = text_el.text or ""
                    if "expected" not in op or old != op.get("expected"):
                        raise ValueError("expected old text %r, actual %r" % (op.get("expected"), old))
                    value = op.get("value")
                    if not isinstance(value, str):
                        raise ValueError("set_text value must be a string")
                    text_el.text = value
                    change.update({"old": old, "new": value})
                    changed_paths.add(next(p for p, e in element_paths(root).items() if e is text_el))
                elif kind == "set_attribute":
                    name, value = op.get("name"), op.get("value")
                    if not isinstance(name, str) or not name or name.lower().endswith("href") or name == "id":
                        raise ValueError("a non-href, non-id attribute name is required")
                    if not isinstance(value, str):
                        raise ValueError("set_attribute value must be a string")
                    old = target.attrib.get(name)
                    if "expected" not in op or old != op.get("expected"):
                        raise ValueError("expected old attribute %r, actual %r" % (op.get("expected"), old))
                    target.attrib[name] = value
                    change.update({"name": name, "old": old, "new": value})
                    changed_paths.add(path_by_id[target_id])
                elif kind == "set_style":
                    name, value = op.get("name"), op.get("value")
                    if not isinstance(name, str) or not re.match(r"^[A-Za-z-]+$", name) or not isinstance(value, str):
                        raise ValueError("set_style needs a CSS property and string value")
                    styles = {}
                    for declaration in target.attrib.get("style", "").split(";"):
                        if ":" in declaration:
                            key, old_value = declaration.split(":", 1)
                            styles[key.strip()] = old_value.strip()
                    old = styles.get(name)
                    if "expected" not in op or old != op.get("expected"):
                        raise ValueError("expected old style %r, actual %r" % (op.get("expected"), old))
                    styles[name] = value
                    target.attrib["style"] = ";".join("%s:%s" % (k, styles[k]) for k in sorted(styles))
                    change.update({"name": name, "old": old, "new": value})
                    changed_paths.add(path_by_id[target_id])
                elif kind == "move":
                    dx, dy = op.get("dx"), op.get("dy")
                    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in (dx, dy)):
                        raise ValueError("move needs finite numeric dx/dy")
                    old = target.attrib.get("transform", "")
                    if "expected_transform" not in op or old != op.get("expected_transform"):
                        raise ValueError("expected old transform %r, actual %r" % (op.get("expected_transform"), old))
                    addition = "translate(%s %s)" % (dx, dy)
                    target.attrib["transform"] = (old + " " + addition).strip()
                    change.update({"old_transform": old, "new_transform": target.attrib["transform"]})
                    changed_paths.add(path_by_id[target_id])
                else:
                    raise ValueError("unsupported operation %r" % kind)
                report["changes"].append(change)
            except Exception as exc:
                report["errors"].append({"id": oid, "error": "%s: %s" % (type(exc).__name__, exc)})
        if report["errors"] and report["atomic"]:
            report["changes"] = []
            report["atomic_rollback"] = True
            report["preservation"] = {"source_sha256": report["source_sha256"], "source_untouched": True,
                                      "output_published": False, "pass": False,
                                      "scope": "all operations rolled back in memory; original SVG bytes unchanged"}
            return report
        report["applied_changes"] = copy.deepcopy(report["changes"])
        after_fps = direct_fingerprints(working.getroot())
        before_ids, after_ids = svg_ids(original.getroot()), svg_ids(working.getroot())
        unexpected = [path for path, old_fp in original_fps.items()
                      if path not in changed_paths and after_fps.get(path) != old_fp]
        report["preservation"] = {
            "source_sha256": report["source_sha256"], "source_element_count": len(original_fps),
            "output_element_count": len(after_fps), "source_id_count": len(before_ids),
            "output_id_count": len(after_ids), "ids_preserved": before_ids == after_ids,
            "unexpected_direct_node_changes": unexpected, "source_untouched": sha256_file(source_path) == report["source_sha256"],
            "pass": before_ids == after_ids and not unexpected and not report["errors"],
            "scope": "all non-target direct XML tags/attributes/text/tails preserved; serialization formatting may change",
        }
        if not report["preservation"]["pass"]:
            if report["atomic"]:
                report["atomic_rollback"] = True
                report["applied_changes"] = []
                report["changes"] = []
                report["preservation"]["output_published"] = False
                return report
        output_svg.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".pathway-edit-", suffix=".svg", dir=str(output_svg.parent))
        os.close(fd)
        try:
            working.write(temp_name, encoding="utf-8", xml_declaration=True)
            # Reparse the real bytes before atomically publishing them.
            reparsed = parse_svg(Path(temp_name))
            if svg_ids(reparsed.getroot()) != before_ids:
                raise ValueError("serialized SVG did not preserve IDs")
            os.replace(temp_name, str(output_svg))
        finally:
            if os.path.exists(temp_name):
                os.unlink(temp_name)
        report["output_sha256"] = sha256_file(output_svg)
        report["preservation"]["output_sha256"] = report["output_sha256"]
        report["preservation"]["output_published"] = True
        report["success"] = not report["errors"] and bool(report["preservation"]["pass"])
    except Exception as exc:
        report["errors"].append({"error": "%s: %s" % (type(exc).__name__, exc)})
        if report["atomic"]:
            report["atomic_rollback"] = True
            report["applied_changes"] = []
            report["changes"] = []
        report["success"] = False
    return report


def export_edited_svg(svg_path: Path, out_prefix: Path, report: Dict[str, Any]) -> None:
    """Convert the actual edited XML; never substitute a regenerated figure."""
    for fmt in ("png", "pdf"):
        target = Path(str(out_prefix) + "." + fmt)
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".pathway-export-", suffix="." + fmt, dir=str(target.parent))
        os.close(fd)
        os.unlink(temp_name)
        temp = Path(temp_name)
        attempts, success = [], False
        try:
            try:
                import cairosvg  # type: ignore
                try:
                    if fmt == "png":
                        cairosvg.svg2png(url=str(svg_path), write_to=str(temp))
                    else:
                        cairosvg.svg2pdf(url=str(svg_path), write_to=str(temp))
                    attempts.append({"converter": "cairosvg", "success": temp.is_file()})
                    success = temp.is_file() and temp.stat().st_size > 0
                except Exception as exc:
                    attempts.append({"converter": "cairosvg", "success": False, "error": str(exc)})
            except ImportError:
                attempts.append({"converter": "cairosvg", "available": False})
            if not success:
                commands = []
                inkscape = shutil.which("inkscape")
                if inkscape:
                    commands.append(("inkscape", [inkscape, str(svg_path), "--export-type=" + fmt, "--export-filename=" + str(temp)]))
                rsvg = shutil.which("rsvg-convert")
                if rsvg:
                    commands.append(("rsvg-convert", [rsvg, "-f", fmt, "-o", str(temp), str(svg_path)]))
                convert = shutil.which("convert")
                if convert:
                    commands.append(("imagemagick", [convert, "-background", "white", str(svg_path), "-strip", str(temp)]))
                for name, command in commands:
                    try:
                        proc = subprocess.run(command, capture_output=True, timeout=90)
                        attempts.append({"converter": name, "returncode": proc.returncode,
                                         "stderr": proc.stderr.decode("utf-8", errors="replace")[-500:]})
                        if proc.returncode == 0 and temp.is_file() and temp.stat().st_size > 0:
                            success = True
                            break
                    except Exception as exc:
                        attempts.append({"converter": name, "success": False, "error": str(exc)})
            if success:
                os.replace(str(temp), str(target))
        finally:
            if temp.exists():
                temp.unlink()
        record = {"attempted": True, "success": success and target.is_file(), "path": str(target), "attempts": attempts}
        if target.is_file() and record["success"]:
            record["sha256"] = sha256_file(target)
        report["exports"][fmt] = record
    report["exports"]["svg"] = {"attempted": False, "success": svg_path.is_file(), "path": str(svg_path),
                                "sha256": sha256_file(svg_path) if svg_path.is_file() else None,
                                "reason": "actual edited source SVG, not a conversion"}


def inspect_svg(path: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "svg", "path": str(path), "pass": False}
    try:
        root = parse_svg(path).getroot()
        texts = ["".join(e.itertext()).strip() for e in root.iter() if local_tag(e) in ("text", "tspan")]
        texts = [x for x in texts if x]
        ids = svg_ids(root)
        layers = sorted(x for x in ids if x.startswith("layer-"))
        result.update({"bytes": path.stat().st_size, "sha256": sha256_file(path), "root_tag": local_tag(root),
                       "viewBox": root.attrib.get("viewBox"), "width": root.attrib.get("width"),
                       "height": root.attrib.get("height"), "text_count": len(texts),
                       "text_inventory": texts[:200], "id_count": len(ids), "layers": layers,
                       "unique_ids": len(ids) == len(set(ids)), "editable_text_present": bool(texts)})
        result["pass"] = bool(result["root_tag"] == "svg" and result["bytes"] > 100 and result["unique_ids"]
                              and (result["viewBox"] or (result["width"] and result["height"])))
        if not texts:
            result["warning"] = "No editable text; a path-only supplied SVG can be preserved but labels cannot be edited as text."
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def inspect_png(path: Path, expected: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "png", "path": str(path), "pass": False}
    try:
        data = path.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("invalid PNG signature")
        width, height = struct.unpack(">II", data[16:24])
        result.update({"bytes": len(data), "sha256": sha256_bytes(data), "width": width, "height": height})
        try:
            from PIL import Image, ImageStat
            with Image.open(str(path)) as image:
                image.verify()
            with Image.open(str(path)) as image:
                rgb = image.convert("RGB")
                stat = ImageStat.Stat(rgb)
                extrema = rgb.getextrema()
                result.update({"mode": image.mode, "dpi": image.info.get("dpi"), "channel_extrema": extrema,
                               "stddev": stat.stddev,
                               "nonblank": any(lo != hi for lo, hi in extrema) and max(stat.stddev) > 0.1})
        except ImportError:
            result["nonblank"] = None
            result["warning"] = "Pillow unavailable; pixel content was not independently inspected"
        expected_ok = True
        if expected:
            # bbox_inches=tight can crop, so exact canvas dimensions are informational.
            result["nominal_canvas_pixels"] = [round(expected["width"] * expected["dpi"]),
                                                round(expected["height"] * expected["dpi"])]
        result["pass"] = bool(width > 1 and height > 1 and expected_ok and result.get("nonblank") is True)
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def inspect_pdf(path: Path, work_dir: Optional[Path] = None) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "pdf", "path": str(path), "pass": False}
    try:
        data = path.read_bytes()
        if not data.startswith(b"%PDF-"):
            raise ValueError("invalid PDF header")
        result.update({"bytes": len(data), "sha256": sha256_bytes(data),
                       "header": data[:8].decode("ascii", errors="replace")})
        info = shutil.which("pdfinfo")
        if info:
            proc = subprocess.run([info, str(path)], capture_output=True, timeout=30)
            text = proc.stdout.decode("utf-8", errors="replace")
            result["pdfinfo_returncode"] = proc.returncode
            for line in text.splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    if key.strip() in ("Pages", "Page size", "PDF version"):
                        result[key.strip().lower().replace(" ", "_")] = value.strip()
            result["opens_with_pdfinfo"] = proc.returncode == 0
        else:
            result["opens_with_pdfinfo"] = None
        fonts = shutil.which("pdffonts")
        if fonts:
            proc = subprocess.run([fonts, str(path)], capture_output=True, timeout=30)
            result["font_check_executed"] = proc.returncode == 0
            rows = []
            for line in proc.stdout.decode("utf-8", errors="replace").splitlines():
                match = re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
                if match:
                    rows.append({"row": line.strip(), "embedded": match.group(1) == "yes",
                                 "subset": match.group(2) == "yes", "unicode": match.group(3) == "yes"})
            result["fonts"] = rows
            result["font_resources_absent"] = not rows
            result["all_fonts_embedded"] = all(x["embedded"] for x in rows) if rows else None
            if not rows:
                result["font_note"] = "No PDF font resources; export may be raster/path-only. Font embedding is not applicable, not evidence of editable PDF text."
        else:
            result["font_check_executed"] = False
            result["all_fonts_embedded"] = None
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm and work_dir:
            work_dir.mkdir(parents=True, exist_ok=True)
            prefix = work_dir / (path.stem + "_pdf_rendercheck")
            proc = subprocess.run([pdftoppm, "-f", "1", "-singlefile", "-r", "96", "-png", str(path), str(prefix)],
                                  capture_output=True, timeout=90)
            preview = Path(str(prefix) + ".png")
            result["pdf_rasterizer_returncode"] = proc.returncode
            if proc.returncode == 0 and preview.is_file():
                result["rendered_preview"] = inspect_png(preview)
                result["pdf_preview_nonblank"] = result["rendered_preview"].get("nonblank")
        open_ok = result.get("opens_with_pdfinfo") is True
        fonts_ok = result.get("font_check_executed") is True and result.get("all_fonts_embedded") is not False
        preview_ok = result.get("pdf_preview_nonblank") is True if pdftoppm else False
        result["pass"] = bool(open_ok and fonts_ok and preview_ok)
        if not result["pass"]:
            result["warning"] = "PDF exists but full open/font/raster inspection did not pass; see individual checks."
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def check_exports(prefix: Path, render_report: Dict[str, Any], work_dir: Path, generated: bool) -> Dict[str, Any]:
    canvas = render_report.get("canvas") if generated else None
    result = {"svg": inspect_svg(Path(str(prefix) + ".svg")),
              "png": inspect_png(Path(str(prefix) + ".png"), canvas),
              "pdf": inspect_pdf(Path(str(prefix) + ".pdf"), work_dir)}
    result["pass"] = all(result[k].get("pass") is True for k in ("svg", "png", "pdf"))
    result["editable_text_pass"] = result["svg"].get("editable_text_present") is True
    if generated:
        result["pass"] = result["pass"] and result["editable_text_pass"]
    return result


def visual_review_gate(spec: Dict[str, Any], export_checks: Dict[str, Any],
                       review_path: Optional[Path] = None) -> Dict[str, Any]:
    try:
        review = read_json(review_path) if review_path else copy.deepcopy(spec.get("visual_review") or {})
    except Exception as exc:
        return {"pass": False, "status": "unverified", "error": str(exc)}
    if not isinstance(review, dict):
        return {"pass": False, "status": "unverified", "error": "visual review must be an object"}
    actual = {fmt: (export_checks.get(fmt) or {}).get("sha256") for fmt in ("svg", "png", "pdf")}
    checks = review.get("checks") or {}
    missing_checks = [x for x in REVIEW_ITEMS if checks.get(x) is not True]
    problems = []
    if review.get("passed") is not True:
        problems.append("visual_review.passed is not true")
    if not norm_text(review.get("reviewer")):
        problems.append("reviewer is required")
    if not review.get("reviewed_png_sha256"):
        problems.append("reviewed_png_sha256 is required")
    elif review.get("reviewed_png_sha256") != actual.get("png"):
        problems.append("reviewed PNG hash does not match the current export")
    for fmt in ("svg", "pdf"):
        key = "reviewed_%s_sha256" % fmt
        if review.get(key) and review[key] != actual.get(fmt):
            problems.append("reviewed %s hash does not match current export" % fmt.upper())
    if missing_checks:
        problems.append("visual checks not confirmed: " + ", ".join(missing_checks))
    return {"pass": not problems, "status": "verified" if not problems else "pending",
            "reviewer": review.get("reviewer"), "review": review, "actual_sha256": actual,
            "problems": problems,
            "scope": "hash binding proves which bytes were reviewed, not that the scientific judgement is correct"}


def _contract_items(contract: Any) -> List[Tuple[str, Any]]:
    if isinstance(contract, dict):
        return [(str(k), v) for k, v in contract.items()]
    result = []
    if isinstance(contract, list):
        for item in contract:
            if isinstance(item, str):
                result.append((item, None))
            elif isinstance(item, dict):
                key = item.get("name") or item.get("field") or item.get("key") or item.get("id")
                if key:
                    result.append((str(key), item))
    return result


def _contract_keys(contract: Any) -> List[str]:
    return [key for key, _ in _contract_items(contract)]


def _artifacts(out: Path) -> Dict[str, Optional[str]]:
    names = ("pathway.svg", "pathway.png", "pathway.pdf", "pathway_spec.json", "mapping.json", "validate.json",
             "render_report.json", "export_checks.json", "source_manifest.json", "changes.json", "visual_review.json")
    return {name: name if (out / name).is_file() else None for name in names}


def assemble_result(case: Dict[str, Any], spec: Dict[str, Any], status: str, out: Path,
                    sources: List[Dict[str, Any]], uncertainty: List[str], changes: List[str],
                    validation: Dict[str, Any], export_checks: Dict[str, Any], review: Dict[str, Any],
                    errors: List[Dict[str, Any]]) -> Dict[str, Any]:
    artifacts = _artifacts(out)
    contract = case.get("output_contract") or case.get("outputContract") or {}
    base: Dict[str, Any] = {
        "case_id": case.get("case_id") or case.get("id"), "status": status,
        "main_result": artifacts.get("pathway.svg"), "editable_source": artifacts.get("pathway.svg"),
        "source_file": artifacts.get("pathway.svg"), "svg": artifacts.get("pathway.svg"),
        "png": artifacts.get("pathway.png"), "preview": artifacts.get("pathway.png"), "pdf": artifacts.get("pathway.pdf"),
        "spec": artifacts.get("pathway_spec.json"), "pathway_spec": artifacts.get("pathway_spec.json"),
        "mapping": artifacts.get("mapping.json"), "evidence": artifacts.get("mapping.json"),
        "validation": artifacts.get("validate.json"), "audit": artifacts.get("validate.json"),
        "render_report": artifacts.get("render_report.json"), "export_report": artifacts.get("export_checks.json"),
        "change_record": artifacts.get("changes.json"), "visual_review_record": artifacts.get("visual_review.json"),
        "artifacts": artifacts, "sources": sources,
        "source_summary": {state: sum(1 for x in sources if x.get("status") == state)
                           for state in ("verified", "unverified", "missing")},
        "uncertainty": list(dict.fromkeys(str(x) for x in uncertainty if str(x).strip())),
        "changes": changes, "export_checks": export_checks, "visual_review": review,
        "validation_pass": bool(validation.get("pass")), "errors": errors,
        "human_confirmation": spec.get("human_confirmation", "not provided"),
        "scientific_judgement": {"performed_by": "native model / reviewer",
                                 "deterministic_scope": "source anchors, schema, declared mapping, XML preservation and export inspection",
                                 "scientific_correctness_claimed_by_validation_or_export_pass": False},
    }
    result = dict(base)
    supplied = spec.get("result_fields") or spec.get("contract_values") or {}
    if not isinstance(supplied, dict):
        supplied = {}
    automatic, model_supplied, missing = [], [], []
    descriptors = dict(_contract_items(contract))
    for key, _ in _contract_items(contract):
        if key in base:
            result[key] = base[key]
            automatic.append(key)
            continue
        if key in supplied:
            result[key] = supplied[key]
            model_supplied.append(key)
            continue
        low = (key + " " + (descriptors[key] if isinstance(descriptors[key], str) else "")).lower()
        value, mapped = None, True
        if any(x in low for x in ("editable", "source_file", "源文件", "可编辑")) or ("svg" in low and "source" in low):
            value = artifacts.get("pathway.svg")
        elif "svg" in low:
            value = artifacts.get("pathway.svg")
        elif "png" in low or "preview" in low or "预览" in low:
            value = artifacts.get("pathway.png")
        elif "pdf" in low:
            value = artifacts.get("pathway.pdf")
        elif "mapping" in low or "evidence" in low or "数据映射" in low:
            value = artifacts.get("mapping.json")
        elif "valid" in low or "audit" in low or "检查" in low:
            value = artifacts.get("validate.json")
        elif "spec" in low:
            value = artifacts.get("pathway_spec.json")
        elif "change" in low or "history" in low or "修改" in low:
            value = changes
        elif "source" in low or "provenance" in low or "来源" in low:
            value = sources
        elif "uncertainty" in low or "limitation" in low or "不确定" in low:
            value = base["uncertainty"]
        elif "artifact" in low or "output" in low or "deliverable" in low or "交付" in low:
            value = artifacts
        else:
            mapped = False
        if mapped:
            result[key] = value
            automatic.append(key)
        else:
            result[key] = None
            missing.append(key)
    result["output_contract_fields"] = _contract_keys(contract)
    result["output_contract_coverage"] = {"required_fields": _contract_keys(contract), "automatically_mapped": automatic,
                                          "model_supplied": model_supplied, "unmapped": missing,
                                          "all_fields_present": all(k in result for k in _contract_keys(contract)),
                                          "all_fields_meaningfully_populated": not missing}
    if missing:
        result["uncertainty"].append("Unmapped output_contract fields require explicit result_fields: " + ", ".join(missing))
    return result


def run_pipeline(spec: Dict[str, Any], case_path: str, out_dir: str, input_root: str = "/input",
                 work_dir: Optional[str] = None, visual_review_path: Optional[str] = None,
                 task_path: Optional[str] = None) -> Dict[str, Any]:
    """Run generation or actual-SVG editing while retaining honest partial artifacts."""
    out = Path(out_dir)
    work = Path(work_dir) if work_dir else out / "work"
    out.mkdir(parents=True, exist_ok=True); work.mkdir(parents=True, exist_ok=True)
    case: Dict[str, Any] = {}
    sources: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    uncertainty = [str(x) for x in spec.get("uncertainty") or []]
    changes: List[str] = []
    validation: Dict[str, Any] = {"pass": False, "checks": []}
    export_checks: Dict[str, Any] = {}
    review: Dict[str, Any] = {"pass": False, "status": "pending"}
    try:
        loaded_case = read_json(Path(case_path))
        if not isinstance(loaded_case, dict):
            raise ValueError("case.json must contain an object")
        case = loaded_case
        if task_path:
            task = Path(task_path)
            task_bytes = task.read_bytes()
            write_json(work / "task_snapshot.json", {"path": str(task), "sha256": sha256_bytes(task_bytes)})
        write_json(out / "pathway_spec.json", spec)
        binder = SourceBinder(spec, Path(input_root))
        source_report = binder.verify_all()
        sources = [binder.results[k] for k in sorted(binder.results)]
        known_source_ids = {x.get("id") for x in sources}
        for _, item in _used_source_items(spec):
            for binding in binder.bindings_for(item):
                if binding.get("id") not in known_source_ids:
                    sources.append(binding)
                    known_source_ids.add(binding.get("id"))
        validation = build_validate(spec, binder)
        mapping = build_mapping(spec, binder)
        write_json(out / "validate.json", validation)
        write_json(out / "mapping.json", mapping)
        write_json(out / "source_manifest.json", {"input_root": str(Path(input_root).resolve()),
                                                   "source_registry": sources, "registry_errors": binder.registry_errors})
        prefix = out / "pathway"
        for name in ("pathway.svg", "pathway.png", "pathway.pdf", "render_report.json",
                     "export_checks.json", "visual_review.json"):
            stale = out / name
            if stale.exists():
                stale.unlink()
        if spec.get("unjudgeable"):
            reason = spec.get("unjudgeable_reason") or "The model marked the actual material insufficient for a defensible figure."
            uncertainty.append(reason)
            changes.append("No figure generated; material marked unjudgeable.")
            status = "unjudgeable"
        else:
            is_edit = spec.get("mode") == "edit" or bool(spec.get("source_svg"))
            render_report: Dict[str, Any] = {"schema_version": SCHEMA, "exports": {}}
            try:
                if is_edit:
                    render_report = edit_svg(spec, binder, Path(str(prefix) + ".svg"))
                    if render_report.get("success"):
                        export_edited_svg(Path(str(prefix) + ".svg"), prefix, render_report)
                    changes.extend("%s %s: %s" % (c.get("op"), c.get("target"), c.get("reason"))
                                   for c in render_report.get("applied_changes", []))
                    if render_report.get("atomic_rollback"):
                        changes.append("Atomic rollback: no edited SVG or derived exports were published; supplied SVG remains unchanged.")
                    if render_report.get("errors"):
                        validation["checks"].append(_check("edit_execution", False,
                                                           "one or more source-preserving edits failed",
                                                           [x.get("error") for x in render_report["errors"]]))
                    preservation = render_report.get("preservation")
                    if preservation:
                        validation["checks"].append(_check("source_preservation", preservation.get("pass") is True,
                                                           "IDs and every non-target direct XML node must be unchanged",
                                                           preservation.get("unexpected_direct_node_changes") or []))
                else:
                    render_report = build_render(spec, str(prefix))
                    changes.append("Generated a pathway figure from the declared source-bound specification.")
                    changes.extend("%s: %s" % (h.get("op"), h.get("reason")) for h in spec.get("edit_history") or [])
                write_json(out / "render_report.json", render_report)
                export_checks = check_exports(prefix, render_report, work, not is_edit)
                write_json(out / "export_checks.json", export_checks)
                if not export_checks.get("pass"):
                    validation["checks"].append(_check("export_inspection", False,
                                                       "real SVG/PNG/PDF inspection did not fully pass"))
            except Exception as exc:
                errors.append({"stage": "render_or_edit", "type": type(exc).__name__, "message": str(exc)})
                render_report["error"] = str(exc)
                write_json(out / "render_report.json", render_report)
                uncertainty.append("Rendering/editing exception: %s" % exc)
            review = visual_review_gate(spec, export_checks, Path(visual_review_path) if visual_review_path else None)
            if review.get("review"):
                write_json(out / "visual_review.json", review)
            if not review.get("pass"):
                uncertainty.append("Hash-bound visual review is absent, incomplete or stale; success is not claimed.")
            validation["pass"] = all(c.get("pass") for c in validation.get("checks") or [])
            write_json(out / "validate.json", validation)
            for check in validation.get("checks") or []:
                if not check.get("pass") and check.get("severity") == "error":
                    uncertainty.append("Validation %s: %s" % (check.get("name"), check.get("detail")))
            for state in ("unverified", "missing"):
                ids = [x["id"] for x in sources if x.get("status") == state]
                if ids:
                    uncertainty.append("%s source bindings: %s" % (state.capitalize(), ", ".join(ids)))
            missing_case = not (case.get("case_id") or case.get("id"))
            if missing_case:
                uncertainty.append("case_id is missing from actual case.json")
            provisional = assemble_result(case, spec, "partial", out, sources, uncertainty, changes,
                                          validation, export_checks, review, errors)
            complete = (validation.get("pass") and export_checks.get("pass") and review.get("pass")
                        and not errors and not missing_case
                        and not provisional["output_contract_coverage"]["unmapped"])
            status = "success" if complete else ("partial" if (out / "pathway.svg").is_file() else "failed")
        change_record = {"schema_version": SCHEMA, "spec_sha256": canonical_hash(spec), "actual_changes": changes,
                         "edit_operations": render_report.get("applied_changes", []) if 'render_report' in locals() else [],
                         "source_preservation": render_report.get("preservation") if 'render_report' in locals() else None,
                         "human_confirmation": spec.get("human_confirmation", "not provided")}
        write_json(out / "changes.json", change_record)
        result = assemble_result(case, spec, status, out, sources, uncertainty, changes,
                                 validation, export_checks, review, errors)
        write_json(out / "result.json", result)
        return {"schema_version": SCHEMA, "step": "run", "status": status, "result": str(out / "result.json"),
                "validation_pass": result["validation_pass"], "export_pass": bool(export_checks.get("pass")),
                "visual_review_pass": bool(review.get("pass")), "missing_contract_fields":
                    result["output_contract_coverage"]["unmapped"], "errors": errors}
    except Exception as exc:
        errors.append({"stage": "pipeline", "type": type(exc).__name__, "message": str(exc)})
        uncertainty.append("Pipeline exception: %s: %s" % (type(exc).__name__, exc))
        status = "partial" if (out / "pathway.svg").is_file() else "failed"
        write_json(out / "changes.json", {"schema_version": SCHEMA, "actual_changes": changes, "errors": errors})
        result = assemble_result(case, spec, status, out, sources, uncertainty, changes,
                                 validation, export_checks, review, errors)
        write_json(out / "result.json", result)
        return {"schema_version": SCHEMA, "step": "run", "status": status, "result": str(out / "result.json"),
                "validation_pass": False, "export_pass": False, "visual_review_pass": False,
                "missing_contract_fields": result["output_contract_coverage"]["unmapped"], "errors": errors}


def _load_spec(path: str) -> Dict[str, Any]:
    spec = read_json(Path(path))
    if not isinstance(spec, dict):
        raise ValueError("specification must be a JSON object")
    return spec


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Source-bound biological pathway and actual-SVG edit workbench")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scaffold"); p.add_argument("--mode", choices=("generate", "edit"), default="generate"); p.add_argument("--out")
    p = sub.add_parser("render"); p.add_argument("spec"); p.add_argument("--out-prefix", default="pathway"); p.add_argument("--input-root", default="/input")
    p = sub.add_parser("validate"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("map"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("edit"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="pathway"); p.add_argument("--report")
    p = sub.add_parser("import-data"); p.add_argument("table")
    p.add_argument("--entity-column", required=True); p.add_argument("--value-column", required=True)
    p.add_argument("--metric", required=True); p.add_argument("--unit"); p.add_argument("--unit-column")
    p.add_argument("--source", required=True, help="source ID prefix, not a free-form citation label")
    p.add_argument("--entity-map"); p.add_argument("--out")
    p = sub.add_parser("check-exports"); p.add_argument("--prefix", default="pathway"); p.add_argument("--work-dir", default=".")
    p.add_argument("--generated", action="store_true"); p.add_argument("--out")
    p = sub.add_parser("run"); p.add_argument("spec"); p.add_argument("--case", required=True); p.add_argument("--out-dir", required=True)
    p.add_argument("--input-root", default="/input"); p.add_argument("--work-dir"); p.add_argument("--visual-review"); p.add_argument("--task")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "scaffold":
            payload: Any = build_scaffold(args.mode); code = 0
        elif args.cmd == "render":
            spec = _load_spec(args.spec)
            binder = SourceBinder(spec, Path(args.input_root)); binder.verify_all()
            payload = build_render(spec, args.out_prefix); code = 0
        elif args.cmd in ("validate", "map"):
            spec = _load_spec(args.spec); binder = SourceBinder(spec, Path(args.input_root))
            if args.cmd == "validate":
                payload = build_validate(spec, binder); code = 0 if payload["pass"] else 3
            else:
                binder.verify_all(); payload = build_mapping(spec, binder); code = 0
        elif args.cmd == "edit":
            spec = _load_spec(args.spec); binder = SourceBinder(spec, Path(args.input_root)); binder.verify_all()
            prefix = Path(args.out_prefix)
            payload = edit_svg(spec, binder, Path(str(prefix) + ".svg"))
            if payload.get("success"):
                export_edited_svg(Path(str(prefix) + ".svg"), prefix, payload)
            code = 0 if payload.get("success") else 3
        elif args.cmd == "import-data":
            payload = import_table(args.table, args.entity_column, args.value_column, args.metric,
                                   args.unit, args.source, args.entity_map, args.unit_column); code = 0
        elif args.cmd == "check-exports":
            payload = check_exports(Path(args.prefix), {"canvas": {}}, Path(args.work_dir), args.generated)
            code = 0 if payload.get("pass") else 3
        else:
            spec = _load_spec(args.spec)
            payload = run_pipeline(spec, args.case, args.out_dir, args.input_root, args.work_dir,
                                   args.visual_review, args.task)
            code = 0
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        out = getattr(args, "out", None) or getattr(args, "report", None)
        if out:
            write_json(Path(out), payload)
            print(json.dumps({"ok": code == 0, "out": out, "step": args.cmd, "status": payload.get("status")}, ensure_ascii=False))
        else:
            print(text, end="")
        return code
    except Exception as exc:
        if args.cmd == "run":
            spec = locals().get("spec") if isinstance(locals().get("spec"), dict) else {}
            case = {}
            try:
                case = read_json(Path(args.case))
            except Exception:
                pass
            out = Path(args.out_dir); out.mkdir(parents=True, exist_ok=True)
            error = {"stage": "input", "type": type(exc).__name__, "message": str(exc)}
            result = assemble_result(case, spec, "failed", out, [], [str(exc)], [], {"pass": False}, {},
                                     {"pass": False, "status": "pending"}, [error])
            write_json(out / "result.json", result)
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
