#!/usr/bin/env python3
"""Source-bound scientific relationship-diagram generation and SVG editing.

The native model reads the actual case/materials and writes diagram_spec.json.
This program does not infer biology. It verifies exact evidence anchors, checks
object/relation/group/data declarations, creates layered editable SVG plus real
PNG/PDF, performs geometry and export inspection, applies guarded atomic SVG
edits, and assembles a contract-complete honest result.json.

Primary per-case command:
  python3 diagram_workbench.py run --case /input/case.json --task /input/task.md \
    --spec /app/work/diagram_spec.json --input-root /input \
    --work-dir /app/work --out-dir /app/output

No official case, answer, whiteboard, benchmark result, or network resource is
embedded. All scientific meaning remains a native-model/reviewer responsibility.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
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
import time
import traceback
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA = "diagram-workbench/2.0"
MODES = ("generate", "edit")
SVG_NS = "http://www.w3.org/2000/svg"
SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
NUMBER = re.compile(r"[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")

# from means the actor/upstream/source; to means the affected/downstream/target.
# A bar is always at the target. Containment is deliberately not an edge type.
REL_SPEC: Dict[str, Dict[str, Any]] = {
    "activation": {"glyph": "arrow", "color": "#2e7d32", "dash": "-", "label": "Activation"},
    "inhibition": {"glyph": "bar", "color": "#c62828", "dash": "-", "label": "Inhibition / repression"},
    "binding": {"glyph": "none", "color": "#455a64", "dash": "-", "label": "Binding / association"},
    "catalysis": {"glyph": "arrow", "color": "#6a1b9a", "dash": "--", "label": "Catalysis"},
    "phosphorylation": {"glyph": "arrow", "color": "#ef6c00", "dash": "-", "label": "Phosphorylation"},
    "dephosphorylation": {"glyph": "arrow", "color": "#00838f", "dash": "-", "label": "Dephosphorylation"},
    "transport": {"glyph": "arrow", "color": "#1565c0", "dash": "-", "label": "Transport"},
    "translocation": {"glyph": "arrow", "color": "#1565c0", "dash": "--", "label": "Translocation"},
    "flow": {"glyph": "arrow", "color": "#37474f", "dash": "-", "label": "Flow"},
    "temporal": {"glyph": "arrow", "color": "#5e35b1", "dash": "-", "label": "Temporal sequence"},
    "production": {"glyph": "arrow", "color": "#00796b", "dash": "-", "label": "Production"},
    "degradation": {"glyph": "arrow", "color": "#6d4c41", "dash": "--", "label": "Degradation"},
    "cleavage": {"glyph": "arrow", "color": "#8d6e63", "dash": "-", "label": "Cleavage"},
}
BIDIRECTIONAL_TYPES = {"flow", "transport"}
KIND_SPEC = {
    "gene": {"color": "#e3f2fd", "label": "Gene / nucleic acid"},
    "protein": {"color": "#e8f5e9", "label": "Protein"},
    "complex": {"color": "#fff3e0", "label": "Complex"},
    "process": {"color": "#f3e5f5", "label": "Process"},
    "condition": {"color": "#eceff1", "label": "Condition"},
    "small_molecule": {"color": "#fffde7", "label": "Small molecule"},
    "compartment": {"color": "#eceff1", "label": "Compartment"},
    "other": {"color": "#fafafa", "label": "Other declared object"},
}


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_hash(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(raw)


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp_name, path)
    finally:
        tmp = Path(tmp_name)
        if tmp.exists():
            tmp.unlink()


def write_json(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def norm_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def source_refs(item: Dict[str, Any]) -> List[str]:
    value = item.get("source_ids", item.get("source"))
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return list(value)
    return []


def safe_input_path(root: Path, name: Any) -> Path:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("source.file must be a non-empty path")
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
        current = current[int(token)] if isinstance(current, list) else current[token]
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
    exe = shutil.which("pdftotext")
    if exe:
        proc = subprocess.run([exe, "-layout", str(path), "-"], capture_output=True, timeout=60)
        if proc.returncode == 0:
            return proc.stdout.decode("utf-8", errors="replace").split("\f"), "pdftotext"
        pypdf_error += "; pdftotext: " + proc.stderr.decode("utf-8", errors="replace")[:300]
    raise RuntimeError("PDF text extraction unavailable/failed: " + pypdf_error)


class SourceBinder:
    """Bind references to actual input bytes and verbatim evidence spans."""
    def __init__(self, spec: Dict[str, Any], input_root: Path):
        self.input_root = input_root.resolve()
        raw = spec.get("sources") or spec.get("source_registry") or []
        if isinstance(raw, dict):
            records = []
            for key, value in raw.items():
                record = dict(value or {})
                record.setdefault("id", key)
                records.append(record)
        elif isinstance(raw, list):
            records = [dict(x) for x in raw if isinstance(x, dict)]
        else:
            records = []
        self.records = records
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.results: Dict[str, Dict[str, Any]] = {}
        self.registry_errors: List[str] = []
        for i, record in enumerate(records, 1):
            sid = str(record.get("id") or "S%d" % i)
            if sid in self.by_id:
                self.registry_errors.append("duplicate source id: %s" % sid)
                continue
            record["id"] = sid
            self.by_id[sid] = record

    def verify_all(self) -> Dict[str, Any]:
        for sid, record in self.by_id.items():
            self.results[sid] = self._verify(record)
        return {
            "sources": [self.results[k] for k in sorted(self.results)],
            "all_verified": bool(self.results) and not self.registry_errors and all(x.get("verified") for x in self.results.values()),
            "registry_errors": list(self.registry_errors),
        }

    def _verify(self, record: Dict[str, Any]) -> Dict[str, Any]:
        sid = record["id"]
        out: Dict[str, Any] = {
            "id": sid, "file": record.get("file"), "quote": record.get("quote"),
            "page": record.get("page"), "locator": record.get("locator"),
            "json_pointer": record.get("json_pointer"), "verified": False,
        }
        try:
            path = safe_input_path(self.input_root, record.get("file"))
            out["sha256"] = sha256_file(path)
            out["bytes"] = path.stat().st_size
            declared = record.get("version") or record.get("sha256")
            if declared and declared != out["sha256"]:
                raise ValueError("declared source version does not match actual SHA-256")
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
                    if not isinstance(page, int) or isinstance(page, bool) or not (1 <= page <= len(pages)):
                        raise ValueError("PDF page is outside the actual document")
                    text = pages[page - 1]
                else:
                    text = "\n".join(pages)
            else:
                raw = path.read_bytes()
                text = raw.decode("utf-8-sig")
                if suffix == ".json" and record.get("json_pointer"):
                    selected = json_pointer(json.loads(text), str(record["json_pointer"]))
                    text = selected if isinstance(selected, str) else json.dumps(selected, ensure_ascii=False)
            locator = record.get("locator") or {}
            lines = locator.get("lines") if isinstance(locator, dict) else None
            if lines is not None:
                if not isinstance(lines, list) or len(lines) != 2 or not all(isinstance(x, int) and not isinstance(x, bool) and x > 0 for x in lines):
                    raise ValueError("locator.lines must be [start,end], one-based")
                actual = text.splitlines()
                if lines[0] > lines[1] or lines[1] > len(actual):
                    raise ValueError("line locator is outside the actual source")
                text = "\n".join(actual[lines[0] - 1:lines[1]])
            if norm_text(quote) not in norm_text(text):
                out["match"] = "not_found"
                raise ValueError("verbatim quote not found in selected actual source span")
            out["verified"] = True
            out["match"] = "normalized_whitespace_exact_substring"
            if pages is not None and record.get("page") is None:
                out["matched_pages"] = [i + 1 for i, page_text in enumerate(pages) if norm_text(quote) in norm_text(page_text)]
        except Exception as exc:
            out["error"] = "%s: %s" % (type(exc).__name__, exc)
        return out

    def bindings_for(self, item: Dict[str, Any]) -> List[Dict[str, Any]]:
        result = []
        for ref in source_refs(item):
            if ref in self.results:
                result.append(copy.deepcopy(self.results[ref]))
            else:
                result.append({"id": ref, "verified": False, "error": "source id is not registered"})
        return result


def normalise_spec(original: Dict[str, Any]) -> Dict[str, Any]:
    spec = copy.deepcopy(original)
    spec.setdefault("schema_version", SCHEMA)
    if spec.get("mode") == "schematic":
        spec["mode"] = "generate"
    for collection, prefix in (("entities", "N"), ("relations", "R"), ("groups", "G"),
                               ("annotations", "A"), ("data_mappings", "D"), ("operations", "O")):
        values = spec.get(collection) or []
        if isinstance(values, list):
            for i, item in enumerate(values, 1):
                if isinstance(item, dict):
                    item.setdefault("id", "%s%d" % (prefix, i))
                    if collection == "relations" and item.get("type") == "repression":
                        item["type"] = "inhibition"
    return spec


def build_scaffold(mode: str = "generate") -> Dict[str, Any]:
    common = {
        "schema_version": SCHEMA,
        "mode": mode,
        "title": "<optional exact display title>",
        "title_source": "<source id if title is used>",
        "sources": [{"id": "S1", "file": "<path relative to /input>", "quote": "<verbatim source span>",
                     "page": "<1-based PDF page, optional>", "locator": {"lines": "<[start,end], optional>"},
                     "version": "<optional actual SHA-256>"}],
        "layout": {"width": 12.0, "height": 7.5, "dpi": 300, "auto_expand": True,
                   "node_width": 2.15, "node_height": 0.9,
                   "positions": {"<optional entity id>": {"x": 2.0, "y": 3.0, "normalized": False}}},
        "style": {"font_family": "<optional installed font>", "show_source_tags": False, "wrap_characters": 24},
        "data_mappings": [{"id": "D1", "target": "<entity/relation id>", "channel": "node_color|edge_color|label|edge_label|stroke_width",
                           "category": "<source category for color legend>", "name": "<display name>", "value": "<actual source value>",
                           "unit": "<actual unit>", "color": "<#RRGGBB for color channels>", "source": "S1"}],
        "contract_values": {"<exact unmapped output_contract key>": "<case-specific value>"},
        "uncertainty": ["<scientific/source limitation; keep tool failures separate>"],
        "human_confirmation": "not provided",
        "scientific_review": {"performed_by": "native model", "checked": ["entities", "relation direction/sign", "groups", "labels/units", "rendered previews"],
                              "notes": "<actual review, not an export-pass substitute>"},
    }
    if mode == "generate":
        common.update({
            "entities": [{"id": "a", "label": "<verbatim object name>", "kind": "protein", "source": "S1"}],
            "relations": [{"id": "r1", "from": "a", "to": "<existing entity id>", "type": "activation",
                           "direction": "forward", "source": "S1"}],
            "groups": [{"id": "g1", "label": "<source compartment/pathway name>", "kind": "compartment",
                        "contains": ["a"], "parent": "<optional parent group id>", "source": "S1"}],
            "annotations": [{"id": "a1", "text": "<source/task-bound panel label, unit or note>", "role": "panel_label|note|unit",
                             "x": 0.3, "y": 7.1, "source": "S1"}],
            "legend": [{"relation_type": "activation"}, {"category": "<only if explicitly declaring expected legend>"}],
        })
    else:
        common = {
            "schema_version": SCHEMA, "mode": "edit", "source_svg": "<existing SVG under /input>",
            "sources": common["sources"], "atomic": True,
            "operations": [
                {"id": "O1", "op": "set_text", "target": "<existing XML id>", "expected": "<old text>", "value": "<source-bound new text>", "source": "S1"},
                {"id": "O2", "op": "set_relation_type", "target": "relation--<generated relation id>",
                 "expected": "activation", "value": "inhibition", "direction": "forward", "source": "S1"},
                {"id": "O3", "op": "set_attribute|set_style|move", "target": "<existing XML id>", "source": "S1"}
            ],
            "contract_values": common["contract_values"], "uncertainty": common["uncertainty"],
            "human_confirmation": common["human_confirmation"], "scientific_review": common["scientific_review"],
        }
    return common


def check(name: str, passed: bool, detail: str, items: Optional[List[Any]] = None,
          severity: str = "error") -> Dict[str, Any]:
    return {"name": name, "pass": bool(passed), "severity": severity, "detail": detail, "items": (items or [])[:60]}


def duplicates(values: Sequence[Any]) -> List[Any]:
    seen, found = set(), []
    for value in values:
        marker = json.dumps(value, sort_keys=True, ensure_ascii=False) if isinstance(value, (dict, list)) else value
        if marker in seen and value not in found:
            found.append(value)
        seen.add(marker)
    return found


def _own_quote_contains(item: Dict[str, Any], binder: SourceBinder, text: Any) -> bool:
    bindings = [b for b in binder.bindings_for(item) if b.get("verified")]
    return bool(bindings) and any(norm_text(text) in norm_text(b.get("quote")) for b in bindings)


def validate_display_text(spec: Dict[str, Any], binder: SourceBinder) -> List[str]:
    problems = []
    if spec.get("mode") == "generate":
        for collection, field in (("entities", "label"), ("groups", "label"), ("relations", "label"), ("annotations", "text")):
            for item in spec.get(collection) or []:
                if item.get(field) and not _own_quote_contains(item, binder, item[field]):
                    problems.append("%s:%s display %s=%r not found in its verified quote" % (collection, item.get("id"), field, item.get(field)))
        if spec.get("title"):
            item = {"source": spec.get("title_source")}
            if not source_refs(item) or not _own_quote_contains(item, binder, spec["title"]):
                problems.append("title must occur in the quote named by title_source; omit a paraphrased title")
    else:
        for op in spec.get("operations") or []:
            if op.get("op") == "set_text" and not _own_quote_contains(op, binder, op.get("value")):
                problems.append("%s: replacement text %r not found in its own verified quote" % (op.get("id"), op.get("value")))
    return problems


def validate_data_values(spec: Dict[str, Any], binder: SourceBinder) -> List[str]:
    problems = []
    for data in spec.get("data_mappings") or []:
        did = data.get("id", "?")
        bindings = [b for b in binder.bindings_for(data) if b.get("verified")]
        if not bindings:
            problems.append("%s: no verified source quote" % did)
            continue
        value = data.get("value")
        if value is not None:
            value_found = False
            for binding in bindings:
                quote = str(binding.get("quote") or "")
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    actual = []
                    for token in NUMBER.findall(quote):
                        try:
                            actual.append(float(token.replace(",", "")))
                        except ValueError:
                            pass
                    found = any(math.isclose(float(value), x, rel_tol=1e-12, abs_tol=1e-12) for x in actual)
                else:
                    found = norm_text(value) in norm_text(quote)
                value_found = value_found or found
            if not value_found:
                problems.append("%s: value %r absent from its own quote" % (did, value))
        for field in ("unit", "category"):
            if data.get(field) and not any(norm_text(data[field]) in norm_text(b.get("quote")) for b in bindings):
                problems.append("%s: %s %r absent from its own quote" % (did, field, data[field]))
        if data.get("name") and not any(norm_text(data["name"]) in norm_text(b.get("quote")) for b in bindings):
            problems.append("%s: display name %r absent from its own quote" % (did, data["name"]))
    return problems


def validate_layout_decl(spec: Dict[str, Any]) -> List[str]:
    if spec.get("mode") == "edit":
        return []
    layout = spec.get("layout") or {}
    problems = []
    for key, default in (("width", 12), ("height", 7.5), ("dpi", 300), ("node_width", 2.15), ("node_height", 0.9)):
        value = layout.get(key, default)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
            problems.append("%s must be positive finite numeric" % key)
    dpi = layout.get("dpi", 300)
    if isinstance(dpi, (int, float)) and not isinstance(dpi, bool) and not (72 <= dpi <= 600):
        problems.append("dpi must be between 72 and 600")
    positions = layout.get("positions") or {}
    if not isinstance(positions, dict):
        problems.append("layout.positions must be an object")
    else:
        for nid, pos in positions.items():
            if not isinstance(pos, dict) or not all(isinstance(pos.get(k), (int, float)) and not isinstance(pos.get(k), bool) and math.isfinite(pos[k]) for k in ("x", "y")):
                problems.append("%s: explicit position needs finite x/y" % nid)
    return problems


def validate_spec(spec: Dict[str, Any], binder: SourceBinder) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    mode = spec.get("mode")
    if mode not in MODES:
        return {"schema_version": SCHEMA, "pass": False, "checks": [check("mode", False, "mode must be generate or edit")],
                "scientific_correctness": "not assessed by deterministic validation"}
    binder.verify_all()
    collections = ["entities", "relations", "groups", "annotations", "data_mappings", "operations"]
    used_refs: List[str] = []
    for collection in collections:
        for item in spec.get(collection) or []:
            if isinstance(item, dict):
                used_refs.extend(source_refs(item))
    if spec.get("title"):
        used_refs.extend(source_refs({"source": spec.get("title_source")}))
    missing = sorted(set(used_refs) - set(binder.by_id))
    unverified = sorted(ref for ref in set(used_refs) if ref in binder.results and not binder.results[ref].get("verified"))
    source_ok = bool(used_refs) and not missing and not unverified and not binder.registry_errors
    checks.append(check("source_binding", source_ok,
                        "%d references; %d unregistered; %d unverified" % (len(used_refs), len(missing), len(unverified)),
                        missing + unverified + binder.registry_errors))
    unsourced = []
    for collection in collections:
        if mode == "generate" and collection == "operations" or mode == "edit" and collection != "operations":
            continue
        for item in spec.get(collection) or []:
            if isinstance(item, dict) and not source_refs(item):
                unsourced.append("%s:%s" % (collection, item.get("id", "?")))
    checks.append(check("element_sources", not unsourced, "every scientific object, relation, group, annotation, mapping and edit needs evidence", unsourced))
    text_problems = validate_display_text(spec, binder)
    checks.append(check("display_text_binding", not text_problems, "displayed object labels, notes and replacement text must be verbatim in their own evidence", text_problems))

    if mode == "generate":
        entities = spec.get("entities") or []
        relations = spec.get("relations") or []
        groups = spec.get("groups") or []
        annotations = spec.get("annotations") or []
        entity_ids = [x.get("id") for x in entities if isinstance(x, dict)]
        relation_ids = [x.get("id") for x in relations if isinstance(x, dict)]
        group_ids = [x.get("id") for x in groups if isinstance(x, dict)]
        annotation_ids = [x.get("id") for x in annotations if isinstance(x, dict)]
        all_ids = entity_ids + relation_ids + group_ids + annotation_ids
        bad_ids = [x for x in all_ids if not isinstance(x, str) or not SAFE_ID.match(x)]
        checks.append(check("object_ids", bool(entities) and not bad_ids and not duplicates(all_ids),
                            "non-empty entities and globally unique stable safe ids", bad_ids + duplicates(all_ids)))
        checks.append(check("entity_kinds", all(x.get("kind", "other") in KIND_SPEC for x in entities),
                            "declared object kinds use the controlled visual vocabulary",
                            ["%s:%s" % (x.get("id"), x.get("kind")) for x in entities if x.get("kind", "other") not in KIND_SPEC]))
        id_set = set(entity_ids)
        relation_problems = []
        seen_semantic = []
        for rel in relations:
            rid = rel.get("id", "?")
            a, b, typ, direction = rel.get("from"), rel.get("to"), rel.get("type"), rel.get("direction")
            if a not in id_set or b not in id_set:
                relation_problems.append("%s: unknown endpoint %r -> %r" % (rid, a, b))
            if a == b:
                relation_problems.append("%s: self-loop requires an explicit separate representation; not silently drawn" % rid)
            if typ == "contains":
                relation_problems.append("%s: containment must be groups[].contains, never an arrow" % rid)
            elif typ not in REL_SPEC:
                relation_problems.append("%s: unsupported/ambiguous relation type %r" % (rid, typ))
            else:
                if typ == "binding" and direction != "none":
                    relation_problems.append("%s: symmetric binding requires direction=none; use two sourced directed edges for reciprocal regulation" % rid)
                if typ != "binding" and direction not in ("forward", "bidirectional"):
                    relation_problems.append("%s: directed relation requires direction=forward (or explicitly sourced bidirectional flow/transport)" % rid)
                if direction == "bidirectional" and typ not in BIDIRECTIONAL_TYPES:
                    relation_problems.append("%s: bidirectional is limited to sourced flow/transport; reciprocal mechanism needs separate edges" % rid)
            if "curve" in rel and (not isinstance(rel["curve"], (int, float)) or isinstance(rel["curve"], bool) or not math.isfinite(rel["curve"])):
                relation_problems.append("%s: curve must be finite numeric" % rid)
            marker = (a, b, typ)
            if marker in seen_semantic:
                relation_problems.append("%s: duplicate from/to/type declaration" % rid)
            seen_semantic.append(marker)
        checks.append(check("relation_semantics", not relation_problems,
                            "from=actor/source, to=target; arrow vs target T-bar vs undirected binding is explicit", relation_problems))
        group_problems = []
        group_set = set(group_ids)
        for group in groups:
            gid = group.get("id", "?")
            members = group.get("contains")
            if not isinstance(members, list) or not members:
                group_problems.append("%s: non-empty contains list required" % gid)
                continue
            unknown = [x for x in members if x not in id_set]
            if unknown or duplicates(members):
                group_problems.append("%s: unknown/duplicate members %s" % (gid, unknown + duplicates(members)))
            if group.get("parent") and group.get("parent") not in group_set:
                group_problems.append("%s: unknown parent group" % gid)
            if group.get("parent") == gid:
                group_problems.append("%s: group cannot parent itself" % gid)
        # Detect all parent cycles, not only self-parenting.
        for group in groups:
            seen, cur = set(), group.get("id")
            while cur:
                if cur in seen:
                    group_problems.append("%s: group parent cycle" % group.get("id")); break
                seen.add(cur)
                parent = next((g.get("parent") for g in groups if g.get("id") == cur), None)
                cur = parent
        checks.append(check("group_semantics", not group_problems, "group boundaries encode containment; parent links encode nesting", group_problems))
        annotation_problems = []
        for annotation in annotations:
            aid = annotation.get("id", "?")
            if annotation.get("role", "note") not in ("panel_label", "note", "unit"):
                annotation_problems.append("%s: invalid annotation role" % aid)
            if not all(isinstance(annotation.get(k), (int, float)) and not isinstance(annotation.get(k), bool) and math.isfinite(annotation[k]) for k in ("x", "y")):
                annotation_problems.append("%s: finite x/y required; annotations are never silently dropped" % aid)
        checks.append(check("annotation_geometry", not annotation_problems, "panel labels, notes and units have explicit finite coordinates", annotation_problems))
        targets = set(all_ids)
    else:
        targets = set()
        operations = spec.get("operations") or []
        problems = []
        for op in operations:
            if op.get("op") not in ("set_text", "set_attribute", "set_style", "move", "set_relation_type"):
                problems.append("%s: unsupported op" % op.get("id"))
            if not op.get("target"):
                problems.append("%s: target required" % op.get("id"))
            if op.get("op") == "set_relation_type":
                typ, direction = op.get("value"), op.get("direction", "forward")
                if typ not in REL_SPEC or typ == "contains":
                    problems.append("%s: invalid target relation type" % op.get("id"))
                elif typ == "binding" and direction != "none":
                    problems.append("%s: binding requires direction=none" % op.get("id"))
                elif typ != "binding" and direction not in ("forward", "bidirectional"):
                    problems.append("%s: invalid relation direction" % op.get("id"))
        checks.append(check("edit_operations", bool(operations) and not problems,
                            "explicit id-targeted guarded edits; relation edits work on this tool's semantic SVG groups", problems))
        try:
            safe_input_path(binder.input_root, spec.get("source_svg"))
            source_ok = True
        except Exception as exc:
            source_ok = False
            problems.append(str(exc))
        checks.append(check("edit_source", source_ok, "existing SVG must be an actual file under input root", problems))

    data_problems = []
    allowed_channels = ("label", "edge_label", "node_color", "edge_color", "stroke_width")
    entity_set = {x.get("id") for x in spec.get("entities") or []}
    relation_set = {x.get("id") for x in spec.get("relations") or []}
    for data in spec.get("data_mappings") or []:
        did, target, channel = data.get("id", "?"), data.get("target"), data.get("channel")
        if mode == "edit":
            data_problems.append("%s: data mappings belong to generate mode; edit the generated spec for data-driven redraw" % did)
            continue
        if target not in targets:
            data_problems.append("%s: unknown target %r" % (did, target))
        if channel not in allowed_channels:
            data_problems.append("%s: invalid channel %r" % (did, channel))
        if channel in ("label", "edge_label", "stroke_width") and data.get("value") is None:
            data_problems.append("%s: %s requires a source value" % (did, channel))
        if channel in ("label", "node_color") and target not in entity_set:
            data_problems.append("%s: %s requires an entity target" % (did, channel))
        if channel in ("edge_label", "edge_color", "stroke_width") and target not in relation_set:
            data_problems.append("%s: %s requires a relation target" % (did, channel))
        if channel in ("node_color", "edge_color"):
            if not data.get("category"):
                data_problems.append("%s: color channel requires source category" % did)
            if not isinstance(data.get("color"), str) or not HEX_COLOR.match(data["color"]):
                data_problems.append("%s: explicit #RRGGBB color required" % did)
        if channel == "stroke_width":
            if not isinstance(data.get("value"), (int, float)) or isinstance(data.get("value"), bool):
                data_problems.append("%s: numeric source value required" % did)
            scale = data.get("scale") or {}
            if not all(isinstance(scale.get(k), (int, float)) and not isinstance(scale.get(k), bool) for k in ("domain_min", "domain_max", "min", "max")):
                data_problems.append("%s: stroke_width scale needs numeric domain_min/domain_max/min/max" % did)
    checks.append(check("data_mapping", not data_problems, "visual channel, target, value/category and scale are explicit", data_problems))
    value_problems = validate_data_values(spec, binder)
    checks.append(check("data_value_binding", not value_problems, "each displayed value, category, name and unit is bound to its own actual quote", value_problems))
    # A declared legend is an expectation, not a second independently drawn mapping.
    legend_problems = []
    if mode == "generate" and spec.get("legend"):
        declared_rel = {x.get("relation_type") for x in spec["legend"] if isinstance(x, dict) and x.get("relation_type")}
        declared_cat = {x.get("category") for x in spec["legend"] if isinstance(x, dict) and x.get("category")}
        used_rel = {x.get("type") for x in spec.get("relations") or []}
        used_cat = {x.get("category") for x in spec.get("data_mappings") or [] if x.get("channel") in ("node_color", "edge_color")}
        if declared_rel != used_rel:
            legend_problems.append("declared relation legend differs from used relation types: %r vs %r" % (sorted(declared_rel), sorted(used_rel)))
        if declared_cat != used_cat:
            legend_problems.append("declared category legend differs from data mappings: %r vs %r" % (sorted(declared_cat), sorted(used_cat)))
    category_colors: Dict[str, str] = {}
    for data in spec.get("data_mappings") or []:
        if data.get("category") and data.get("color"):
            cat = data["category"]
            if cat in category_colors and category_colors[cat] != data["color"]:
                legend_problems.append("category %r has conflicting colors" % cat)
            category_colors[cat] = data["color"]
    checks.append(check("legend_consistency", not legend_problems,
                        "renderer derives symbols/colors from used relations and mappings; optional declared legend must match exactly", legend_problems))
    layout_problems = validate_layout_decl(spec)
    checks.append(check("layout_declaration", not layout_problems, "positive canvas/dpi/node dimensions and finite positions", layout_problems))
    errors = sum(1 for c in checks if not c["pass"] and c["severity"] == "error")
    return {"schema_version": SCHEMA, "pass": errors == 0, "error_count": errors, "checks": checks,
            "sources": [binder.results[k] for k in sorted(binder.results)],
            "scientific_correctness": "not assessed; exact quote matching and glyph checks do not prove the selected biological claim"}


def build_mapping(spec: Dict[str, Any], binder: SourceBinder) -> Dict[str, Any]:
    result: Dict[str, Any] = {
        "schema_version": SCHEMA, "mode": spec.get("mode"), "spec_sha256": canonical_hash(spec),
        "sources": [binder.results[k] for k in sorted(binder.results)],
        "human_confirmation": spec.get("human_confirmation", "not provided"),
        "scientific_review": spec.get("scientific_review", "not recorded"),
        "note": "Bindings support independent review; they do not automate scientific judgement.",
    }
    for key in ("entities", "relations", "groups", "annotations", "data_mappings", "operations"):
        values = []
        for item in spec.get(key) or []:
            record = copy.deepcopy(item)
            record["source_bindings"] = binder.bindings_for(item)
            values.append(record)
        result[key] = values
    if spec.get("mode") == "edit":
        try:
            path = safe_input_path(binder.input_root, spec.get("source_svg"))
            result["source_svg"] = {"path": str(path), "sha256": sha256_file(path)}
        except Exception as exc:
            result["source_svg"] = {"path": spec.get("source_svg"), "error": str(exc)}
    return result


# ---------------------------------------------------------------------------
# Generated relationship schematics and geometry
# ---------------------------------------------------------------------------

def weighted_len(text: Any) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def wrap_text(text: Any, limit: int = 24) -> str:
    text = str(text)
    lines, current, width = [], "", 0
    for ch in text:
        if ch == "\n":
            lines.append(current); current, width = "", 0
            continue
        w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if current and width + w > limit:
            lines.append(current); current, width = ch, w
        else:
            current += ch; width += w
    if current or not lines:
        lines.append(current)
    return "\n".join(lines)  # never silently truncate scientific labels


def compute_ranks(entities: List[Dict[str, Any]], relations: List[Dict[str, Any]]) -> Dict[str, int]:
    ids = [x.get("id") for x in entities]
    index = {nid: i for i, nid in enumerate(ids)}
    ranks = {nid: 0 for nid in ids}
    remaining = set(ids)
    while remaining:
        candidates = []
        for nid in remaining:
            predecessors = 0
            for rel in relations:
                if rel.get("to") != nid or rel.get("from") not in remaining:
                    continue
                if rel.get("type") == "binding" or rel.get("role") == "feedback" or rel.get("direction") == "bidirectional":
                    continue
                predecessors += 1
            if predecessors == 0:
                candidates.append(nid)
        nid = sorted(candidates or list(remaining), key=lambda x: index[x])[0]
        remaining.remove(nid)
        for rel in relations:
            if rel.get("from") != nid or rel.get("to") not in remaining:
                continue
            if rel.get("type") == "binding" or rel.get("role") == "feedback" or rel.get("direction") == "bidirectional":
                continue
            ranks[rel["to"]] = max(ranks[rel["to"]], ranks[nid] + 1)
    return ranks


def auto_layout(spec: Dict[str, Any]) -> Dict[str, Any]:
    entities = spec.get("entities") or []
    relations = spec.get("relations") or []
    declared = copy.deepcopy(spec.get("layout") or {})
    width, height = float(declared.get("width", 12)), float(declared.get("height", 7.5))
    node_w, node_h = float(declared.get("node_width", 2.15)), float(declared.get("node_height", 0.9))
    ranks = compute_ranks(entities, relations)
    columns: Dict[int, List[str]] = {}
    for entity in entities:
        columns.setdefault(ranks.get(entity.get("id"), 0), []).append(entity.get("id"))
    rank_count = max(columns) + 1 if columns else 1
    max_rows = max((len(v) for v in columns.values()), default=1)
    if declared.get("auto_expand", True):
        width = min(30.0, max(width, (node_w + 1.15) * rank_count + 2.2))
        height = min(24.0, max(height, (node_h + 0.75) * max_rows + 2.4))
    positions: Dict[str, Tuple[float, float]] = {}
    for rank, ids in columns.items():
        x = width / 2 if rank_count == 1 else 1.3 + (width - 2.6) * rank / (rank_count - 1)
        for row, nid in enumerate(ids):
            y = height - 1.25 - (height - 2.55) * (row + 1) / (len(ids) + 1)
            positions[nid] = (x, y)
    for entity in entities:
        if entity.get("x") is not None and entity.get("y") is not None:
            positions[entity["id"]] = (float(entity["x"]), float(entity["y"]))
    for nid, pos in (declared.get("positions") or {}).items():
        if nid in positions:
            x, y = float(pos["x"]), float(pos["y"])
            if pos.get("normalized"):
                x, y = x * width, y * height
            positions[nid] = (x, y)
    return {"width": width, "height": height, "dpi": int(declared.get("dpi", 300)),
            "node_width": node_w, "node_height": node_h, "positions": positions,
            "ranks": ranks, "columns": {str(k): v for k, v in columns.items()}, "layout": declared}


def choose_font(texts: Iterable[Any], requested: Optional[str]) -> Dict[str, Any]:
    import matplotlib.font_manager as fm
    from matplotlib import ft2font
    characters = {c for text in texts for c in str(text) if not c.isspace()}
    candidates = ([requested] if requested else []) + ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
                   "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
    fonts, seen = [], set()
    for family in candidates:
        try:
            path = fm.findfont(fm.FontProperties(family=family), fallback_to_default=False)
        except Exception:
            continue
        if path not in seen:
            fonts.append((family, path)); seen.add(path)
    if not fonts:
        for entry in fm.fontManager.ttflist:
            if entry.fname not in seen:
                fonts.append((entry.name, entry.fname)); seen.add(entry.fname)
    best = None
    for family, path in fonts:
        try:
            face = ft2font.FT2Font(path)
            missing = sorted(c for c in characters if face.get_char_index(ord(c)) == 0)
        except Exception:
            continue
        score = (len(missing), 0 if requested and family == requested else 1)
        if best is None or score < best[0]:
            best = (score, family, path, missing)
    if best is None:
        path = fm.findfont("DejaVu Sans")
        return {"requested": requested, "family": "DejaVu Sans", "path": path,
                "fallback": bool(requested), "missing_glyphs": sorted(characters)}
    return {"requested": requested, "family": best[1], "path": best[2],
            "fallback": bool(requested and best[1] != requested), "missing_glyphs": best[3]}


def data_for_target(spec: Dict[str, Any], target: str) -> List[Dict[str, Any]]:
    return [x for x in spec.get("data_mappings") or [] if x.get("target") == target]


def data_label(items: List[Dict[str, Any]]) -> str:
    chunks = []
    for item in items:
        value = str(item.get("value", ""))
        if item.get("unit"):
            value += " " + str(item["unit"])
        if item.get("name"):
            value = str(item["name"]) + ": " + value
        chunks.append(value)
    return "; ".join(chunks)


def resolved_stroke_width(item: Dict[str, Any]) -> float:
    scale = item.get("scale") or {}
    d0, d1 = float(scale["domain_min"]), float(scale["domain_max"])
    lo, hi = float(scale["min"]), float(scale["max"])
    value = float(item["value"])
    if d1 == d0:
        return (lo + hi) / 2
    f = max(0.0, min(1.0, (value - d0) / (d1 - d0)))
    return lo + f * (hi - lo)


def boundary_points(a: Tuple[float, float], b: Tuple[float, float], w: float, h: float) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    distance = math.hypot(dx, dy)
    if distance == 0:
        return a, b
    ux, uy = dx / distance, dy / distance
    def ray(center: Tuple[float, float], vx: float, vy: float) -> Tuple[float, float]:
        candidates = []
        if abs(vx) > 1e-12:
            candidates.append((w / 2) / abs(vx))
        if abs(vy) > 1e-12:
            candidates.append((h / 2) / abs(vy))
        t = min(candidates)
        return center[0] + vx * t, center[1] + vy * t
    return ray(a, ux, uy), ray(b, -ux, -uy)


def arrow_polygon(tip: Tuple[float, float], tangent: Tuple[float, float], length: float = 0.17, width: float = 0.13) -> List[Tuple[float, float]]:
    norm = math.hypot(*tangent) or 1.0
    ux, uy = tangent[0] / norm, tangent[1] / norm
    nx, ny = -uy, ux
    base = (tip[0] - ux * length, tip[1] - uy * length)
    return [tip, (base[0] + nx * width / 2, base[1] + ny * width / 2),
            (base[0] - nx * width / 2, base[1] - ny * width / 2)]


def bar_points(tip: Tuple[float, float], tangent: Tuple[float, float], width: float = 0.22) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    norm = math.hypot(*tangent) or 1.0
    ux, uy = tangent[0] / norm, tangent[1] / norm
    nx, ny = -uy, ux
    return (tip[0] - nx * width / 2, tip[1] - ny * width / 2), (tip[0] + nx * width / 2, tip[1] + ny * width / 2)


def register_svg_namespaces(path: Path) -> None:
    try:
        for _, item in ET.iterparse(str(path), events=("start-ns",)):
            prefix, uri = item
            ET.register_namespace(prefix or "", uri)
    except Exception:
        ET.register_namespace("", SVG_NS)


def parse_svg(path: Path) -> ET.ElementTree:
    register_svg_namespaces(path)
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    return ET.parse(str(path), parser=parser)


def local_tag(element: ET.Element) -> str:
    return str(element.tag).split("}", 1)[-1]


def _set_hidden(element: ET.Element, hidden: bool) -> None:
    declarations = [x.strip() for x in element.attrib.get("style", "").split(";") if x.strip()]
    styles = {}
    for declaration in declarations:
        if ":" in declaration:
            k, v = declaration.split(":", 1); styles[k.strip()] = v.strip()
    if hidden:
        # Redundant SVG attributes/styles are intentional: some real converters
        # ignore CSS display:none on a group. Opacity/visibility prevent a hidden
        # arrow from reappearing in the inspected PNG/PDF after an atomic edit.
        element.attrib["opacity"] = "0"
        element.attrib["display"] = "none"
        element.attrib["visibility"] = "hidden"
        styles.update({"display": "none", "opacity": "0", "visibility": "hidden"})
    else:
        for name in ("display", "opacity", "visibility"):
            styles.pop(name, None)
            element.attrib.pop(name, None)
    if styles:
        element.attrib["style"] = ";".join("%s:%s" % (k, styles[k]) for k in sorted(styles))
    else:
        element.attrib.pop("style", None)


def layer_svg(path: Path, spec: Dict[str, Any]) -> None:
    """Create stable semantic layers/per-relation groups without pathifying text."""
    tree = parse_svg(path)
    root = tree.getroot()
    axes = next((e for e in root.iter() if e.attrib.get("id") == "axes_1"), None)
    if axes is None:
        return
    categories = {
        "group": "layer-group", "group-label": "layer-group-label",
        "relation-label": "layer-relation-label", "entity": "layer-entity", "entity-label": "layer-entity-label",
        "annotation": "layer-annotation", "legend": "layer-legend", "title": "layer-title",
    }
    relation_parts = {"relation-line", "relation-arrow-end", "relation-arrow-start", "relation-bar-end", "relation-bar-start"}
    layers: Dict[str, ET.Element] = {}
    rel_groups: Dict[str, ET.Element] = {}
    for child in list(axes):
        gid = child.attrib.get("id", "")
        prefix = gid.split("--", 1)[0]
        if prefix in relation_parts:
            rid = gid.split("--", 1)[1]
            if "layer-relation" not in layers:
                layer = ET.Element("{%s}g" % SVG_NS, {"id": "layer-relation"}); layers["layer-relation"] = layer; axes.append(layer)
            if rid not in rel_groups:
                group = ET.Element("{%s}g" % SVG_NS, {"id": "relation--%s" % rid})
                rel_groups[rid] = group; layers["layer-relation"].append(group)
            axes.remove(child); rel_groups[rid].append(child)
        elif prefix in categories:
            layer_name = categories[prefix]
            if layer_name not in layers:
                layer = ET.Element("{%s}g" % SVG_NS, {"id": layer_name}); layers[layer_name] = layer; axes.append(layer)
            axes.remove(child); layers[layer_name].append(child)
    by_id = {x.get("id"): x for x in spec.get("relations") or []}
    for required_layer in ("layer-relation", "layer-entity", "layer-entity-label", "layer-legend"):
        if required_layer not in layers:
            layer = ET.Element("{%s}g" % SVG_NS, {"id": required_layer})
            layers[required_layer] = layer
            axes.append(layer)
    for rid, group in rel_groups.items():
        rel = by_id.get(rid, {})
        typ, direction = rel.get("type"), rel.get("direction")
        group.attrib.update({"data-relation-type": str(typ), "data-direction": str(direction),
                             "data-from": str(rel.get("from")), "data-to": str(rel.get("to"))})
        glyph = REL_SPEC.get(typ, {}).get("glyph")
        for suffix in ("arrow-end", "arrow-start", "bar-end", "bar-start"):
            element = next((e for e in group.iter() if e.attrib.get("id") == "relation-%s--%s" % (suffix, rid)), None)
            if element is None:
                continue
            active = (suffix == "arrow-end" and glyph == "arrow") or (suffix == "bar-end" and glyph == "bar") or \
                     (suffix == "arrow-start" and glyph == "arrow" and direction == "bidirectional")
            _set_hidden(element, not active)
            if not active:
                _glyph_paint(element, "#000000", False, suffix.startswith("arrow"))
    ET.register_namespace("", SVG_NS)
    tree.write(str(path), encoding="utf-8", xml_declaration=True)


def render_generated(spec: Dict[str, Any], out_prefix: Path) -> Dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle

    geom = auto_layout(spec)
    W, H, dpi = geom["width"], geom["height"], geom["dpi"]
    positions = geom["positions"]
    w, h = geom["node_width"], geom["node_height"]
    entities = spec.get("entities") or []
    relations = spec.get("relations") or []
    groups = spec.get("groups") or []
    style = spec.get("style") or {}
    texts: List[Any] = [spec.get("title", "")]
    texts += [x.get("label", "") for x in entities + groups]
    texts += [x.get("label", "") for x in relations]
    texts += [x.get("text", "") for x in spec.get("annotations") or []]
    texts += [str(x.get(k, "")) for x in spec.get("data_mappings") or [] for k in ("name", "value", "unit", "category")]
    texts += [x["label"] for x in REL_SPEC.values()] + [x["label"] for x in KIND_SPEC.values()]
    font = choose_font(texts, style.get("font_family"))
    # Set both family and file: SVG fonttype=none must name the actual selected
    # editable font, while PDF still embeds the font loaded from its real path.
    matplotlib.rcParams["font.family"] = font["family"]
    fp = FontProperties(family=font["family"], fname=font["path"])
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor="white")
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off"); ax.set_facecolor("white")
    report: Dict[str, Any] = {
        "schema_version": SCHEMA, "step": "render", "mode": "generate", "canvas": geom, "font": font,
        "files": {"svg": str(out_prefix) + ".svg", "png": str(out_prefix) + ".png", "pdf": str(out_prefix) + ".pdf"},
        "exports": {}, "skipped_edges": [], "resolved_data_mappings": [], "edge_paths": {}, "group_boxes": {},
    }
    if spec.get("title"):
        ax.text(W / 2, H - 0.38, spec["title"], ha="center", va="center", fontsize=15, fontproperties=fp,
                fontweight="bold", color="#263238", gid="title--main")

    # Calculate containment rectangles from actual entity boxes, including nested groups.
    group_boxes: Dict[str, Tuple[float, float, float, float]] = {}
    for _ in range(len(groups) + 1):
        changed = False
        for group in groups:
            gid = group.get("id")
            if gid in group_boxes:
                continue
            members = [positions[x] for x in group.get("contains", []) if x in positions]
            children = [group_boxes[g.get("id")] for g in groups if g.get("parent") == gid and g.get("id") in group_boxes]
            pending_child = any(g.get("parent") == gid and g.get("id") not in group_boxes for g in groups)
            if not members or pending_child:
                continue
            x0 = min([p[0] - w / 2 for p in members] + [b[0] for b in children]) - 0.22
            x1 = max([p[0] + w / 2 for p in members] + [b[2] for b in children]) + 0.22
            y0 = min([p[1] - h / 2 for p in members] + [b[1] for b in children]) - 0.22
            y1 = max([p[1] + h / 2 for p in members] + [b[3] for b in children]) + 0.34
            group_boxes[gid] = (x0, y0, x1, y1); changed = True
        if not changed:
            break
    report["group_boxes"] = {k: list(v) for k, v in group_boxes.items()}
    for group in sorted(groups, key=lambda g: len([x for x in groups if x.get("id") == g.get("parent")])):
        gid = group.get("id")
        if gid not in group_boxes:
            continue
        x0, y0, x1, y1 = group_boxes[gid]
        patch = FancyBboxPatch((x0, y0), x1 - x0, y1 - y0, boxstyle="round,pad=0.02",
                               fc="none", ec="#78909c", lw=1.1, linestyle="--", zorder=0, gid="group--%s" % gid)
        ax.add_patch(patch)
        ax.text(x0 + 0.12, y1 - 0.08, group.get("label", gid), ha="left", va="top", fontsize=7.5,
                fontproperties=fp, color="#455a64", zorder=2, gid="group-label--%s" % gid,
                bbox=dict(facecolor="white", edgecolor="none", alpha=0.9, pad=0.5))

    # Relations use separate line/arrow/T-bar artists. The SVG retains all glyphs
    # in a semantic group so set_relation_type can edit without redrawing labels.
    pair_counts: Dict[Tuple[str, str], int] = {}
    for rel in relations:
        rid, a, b = rel.get("id"), rel.get("from"), rel.get("to")
        if a not in positions or b not in positions or a == b or positions[a] == positions[b]:
            report["skipped_edges"].append({"id": rid, "reason": "unknown/coincident endpoint"}); continue
        typ = rel.get("type")
        if typ not in REL_SPEC:
            report["skipped_edges"].append({"id": rid, "reason": "invalid relation type"}); continue
        p0, p1 = boundary_points(positions[a], positions[b], w, h)
        pair = (a, b); pair_counts[pair] = pair_counts.get(pair, 0) + 1
        reverse = positions[b][0] < positions[a][0]
        rad = 0.0
        if "curve" in rel:
            try:
                rad = float(rel["curve"])
                if not math.isfinite(rad):
                    rad = 0.0
            except (TypeError, ValueError):
                rad = 0.0
        elif rel.get("role") == "feedback" or reverse:
            rad = 0.24 + 0.06 * (pair_counts[pair] - 1)
        elif pair_counts[pair] > 1:
            rad = 0.09 * (pair_counts[pair] - 1)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        dist = math.hypot(dx, dy) or 1.0
        normal = (-dy / dist, dx / dist)
        control = ((p0[0] + p1[0]) / 2 + normal[0] * rad * dist,
                   (p0[1] + p1[1]) / 2 + normal[1] * rad * dist)
        end_tangent = (p1[0] - control[0], p1[1] - control[1])
        start_tangent = (p0[0] - control[0], p0[1] - control[1])
        rs = REL_SPEC[typ]
        color, linewidth = rs["color"], 1.6
        for data in data_for_target(spec, rid):
            try:
                if data.get("channel") == "edge_color" and HEX_COLOR.match(str(data.get("color", ""))):
                    color = data["color"]; report["resolved_data_mappings"].append({"id": data["id"], "edge_color": color})
                if data.get("channel") == "stroke_width":
                    linewidth = resolved_stroke_width(data); report["resolved_data_mappings"].append({"id": data["id"], "stroke_width": linewidth})
            except Exception:
                pass
        line = FancyArrowPatch(p0, p1, arrowstyle="-", connectionstyle="arc3,rad=%s" % rad,
                               lw=linewidth, linestyle=rs["dash"], color=color, shrinkA=0, shrinkB=0,
                               zorder=1, gid="relation-line--%s" % rid)
        ax.add_patch(line)
        glyph = rs["glyph"]
        direction = rel.get("direction")
        glyphs = {
            "arrow-end": Polygon(arrow_polygon(p1, end_tangent), closed=True, fc=color, ec=color, lw=0.5,
                                 alpha=1 if glyph == "arrow" else 0, zorder=2, gid="relation-arrow-end--%s" % rid),
            "bar-end": None,
            "arrow-start": Polygon(arrow_polygon(p0, start_tangent), closed=True, fc=color, ec=color, lw=0.5,
                                   alpha=1 if glyph == "arrow" and direction == "bidirectional" else 0,
                                   zorder=2, gid="relation-arrow-start--%s" % rid),
        }
        ax.add_patch(glyphs["arrow-end"]); ax.add_patch(glyphs["arrow-start"])
        for suffix, point, tangent, active in (("bar-end", p1, end_tangent, glyph == "bar"),
                                               ("bar-start", p0, start_tangent, False)):
            q0, q1 = bar_points(point, tangent)
            ax.plot([q0[0], q1[0]], [q0[1], q1[1]], color=color, lw=max(1.8, linewidth), solid_capstyle="butt",
                    alpha=1 if active else 0, zorder=5, gid="relation-%s--%s" % (suffix, rid))
        samples = []
        for i in range(25):
            t = i / 24
            x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * control[0] + t ** 2 * p1[0]
            y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * control[1] + t ** 2 * p1[1]
            samples.append((x, y))
        report["edge_paths"][rid] = {"from": a, "to": b, "points": samples}
        labels = []
        if rel.get("label"):
            labels.append(str(rel["label"]))
        extra = data_label([d for d in data_for_target(spec, rid) if d.get("channel") == "edge_label"])
        if extra:
            labels.append(extra)
        if style.get("show_source_tags", False) and source_refs(rel):
            labels.append("[" + ",".join(source_refs(rel)) + "]")
        if labels:
            t = 0.5
            mx = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * control[0] + t ** 2 * p1[0]
            my = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * control[1] + t ** 2 * p1[1]
            ax.text(mx, my + 0.1, "\n".join(labels), ha="center", va="bottom", fontsize=7.2, fontproperties=fp,
                    color=color, zorder=5, gid="relation-label--%s" % rid,
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.9, pad=0.6))

    for entity in entities:
        nid = entity.get("id")
        if nid not in positions:
            continue
        x, y = positions[nid]
        face = KIND_SPEC.get(entity.get("kind", "other"), KIND_SPEC["other"])["color"]
        for data in data_for_target(spec, nid):
            if data.get("channel") == "node_color" and HEX_COLOR.match(str(data.get("color", ""))):
                face = data["color"]; report["resolved_data_mappings"].append({"id": data["id"], "node_color": face})
        patch = FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.025",
                               fc=face, ec="#37474f", lw=1.2, zorder=3, gid="entity--%s" % nid)
        ax.add_patch(patch)
        label = str(entity.get("label", nid))
        if style.get("show_source_tags", False) and source_refs(entity):
            label += " [" + ",".join(source_refs(entity)) + "]"
        label = wrap_text(label, int(style.get("wrap_characters", 24)))
        extra = data_label([d for d in data_for_target(spec, nid) if d.get("channel") == "label"])
        if extra:
            label += "\n" + wrap_text(extra, int(style.get("wrap_characters", 24)))
        ax.text(x, y, label, ha="center", va="center", fontsize=8.7, fontproperties=fp,
                color="#212121", zorder=4, gid="entity-label--%s" % nid)

    for annotation in spec.get("annotations") or []:
        x, y = annotation.get("x"), annotation.get("y")
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            continue
        if annotation.get("normalized"):
            x, y = x * W, y * H
        role = annotation.get("role", "note")
        size = 14 if role == "panel_label" else 8
        weight = "bold" if role == "panel_label" else "normal"
        ax.text(x, y, annotation.get("text", ""), ha="left", va="top", fontsize=size, fontweight=weight,
                fontproperties=fp, color="#263238", zorder=7, gid="annotation--%s" % annotation.get("id"))

    # Legend is derived from the exact same encodings used above.
    used_rel = []
    for rel in relations:
        if rel.get("type") in REL_SPEC and rel["type"] not in used_rel:
            used_rel.append(rel["type"])
    category_colors: Dict[str, str] = {}
    for data in spec.get("data_mappings") or []:
        if data.get("channel") in ("node_color", "edge_color") and data.get("category") and data.get("color"):
            category_colors[data["category"]] = data["color"]
    used_kinds = []
    for entity in entities:
        kind = entity.get("kind", "other")
        if kind in KIND_SPEC and kind not in used_kinds:
            used_kinds.append(kind)
    if used_rel or category_colors or used_kinds:
        ax.text(0.4, 0.48, "Legend", fontsize=7.5, fontproperties=fp, fontweight="bold", color="#37474f", gid="legend--heading")
        x0 = 1.25
        for typ in used_rel:
            rs = REL_SPEC[typ]
            ax.plot([x0, x0 + 0.34], [0.48, 0.48], color=rs["color"], linestyle=rs["dash"], lw=1.6, gid="legend--relation-%s" % typ)
            if rs["glyph"] == "arrow":
                ax.add_patch(Polygon(arrow_polygon((x0 + 0.34, 0.48), (1, 0), 0.12, 0.1), closed=True,
                                     fc=rs["color"], ec=rs["color"], gid="legend--relation-%s-arrow" % typ))
            elif rs["glyph"] == "bar":
                ax.plot([x0 + 0.34, x0 + 0.34], [0.41, 0.55], color=rs["color"], lw=1.8, gid="legend--relation-%s-bar" % typ)
            ax.text(x0 + 0.43, 0.48, rs["label"], fontsize=6.5, fontproperties=fp, va="center", color="#37474f",
                    gid="legend--relation-%s-label" % typ)
            x0 += 0.65 + 0.035 * weighted_len(rs["label"])
        if category_colors or used_kinds:
            ax.text(0.4, 0.17, "Objects / data", fontsize=6.5, fontproperties=fp, color="#455a64", gid="legend--categories-heading")
            x0 = 1.45
            swatches = [("kind-" + kind, KIND_SPEC[kind]["label"], KIND_SPEC[kind]["color"]) for kind in used_kinds]
            swatches += [("category-" + category, category, color) for category, color in category_colors.items()]
            for key, label, color in swatches:
                ax.add_patch(Rectangle((x0, 0.11), 0.16, 0.12, fc=color, ec="#546e7a", lw=0.5, gid="legend--%s" % key))
                ax.text(x0 + 0.22, 0.17, label, fontsize=6.2, fontproperties=fp, va="center", color="#455a64",
                        gid="legend--%s-label" % key)
                x0 += 0.48 + 0.035 * weighted_len(label)

    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    figure_box = fig.bbox
    text_overflow, text_boxes = [], {}
    node_label_overflow = []
    for artist in ax.texts:
        box = artist.get_window_extent(renderer=renderer)
        gid = artist.get_gid() or "unlabelled"
        text_boxes[gid] = [float(box.x0), float(box.y0), float(box.x1), float(box.y1)]
        if box.x0 < -1 or box.y0 < -1 or box.x1 > figure_box.x1 + 1 or box.y1 > figure_box.y1 + 1:
            text_overflow.append({"id": gid, "text": artist.get_text(), "bbox_px": text_boxes[gid]})
        if gid.startswith("entity-label--"):
            nid = gid.split("--", 1)[1]
            if nid in positions:
                nx, ny = positions[nid]
                p0 = ax.transData.transform((nx - w / 2 + 0.06, ny - h / 2 + 0.04))
                p1 = ax.transData.transform((nx + w / 2 - 0.06, ny + h / 2 - 0.04))
                if box.x0 < p0[0] - 1 or box.x1 > p1[0] + 1 or box.y0 < p0[1] - 1 or box.y1 > p1[1] + 1:
                    node_label_overflow.append(nid)
    text_overlaps = []
    keys = sorted(text_boxes)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            aa, bb = text_boxes[a], text_boxes[b]
            ix, iy = min(aa[2], bb[2]) - max(aa[0], bb[0]), min(aa[3], bb[3]) - max(aa[1], bb[1])
            if ix > 2 and iy > 2:
                text_overlaps.append({"a": a, "b": b, "intersection_px": [ix, iy]})
    report["text_overflow"] = text_overflow
    report["text_boxes"] = text_boxes
    report["text_overlaps"] = text_overlaps
    report["node_label_overflow"] = sorted(set(node_label_overflow))

    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    try:
        for fmt in ("svg", "png", "pdf"):
            target = Path(str(out_prefix) + "." + fmt)
            started = time.monotonic()
            try:
                kwargs: Dict[str, Any] = {"format": fmt}
                if fmt in ("svg", "png"):
                    kwargs["dpi"] = dpi
                if fmt == "svg":
                    kwargs["metadata"] = {"Date": None}
                elif fmt == "pdf":
                    kwargs["metadata"] = {"CreationDate": None, "ModDate": None}
                fig.savefig(str(target), **kwargs)
                if fmt == "svg":
                    layer_svg(target, spec)
                report["exports"][fmt] = {"attempted": True, "success": target.is_file() and target.stat().st_size > 0,
                                          "path": str(target), "seconds": round(time.monotonic() - started, 4)}
            except Exception as exc:
                report["exports"][fmt] = {"attempted": True, "success": False, "path": str(target),
                                          "error": "%s: %s" % (type(exc).__name__, exc), "seconds": round(time.monotonic() - started, 4)}
    finally:
        plt.close(fig)
    return report


# ---------------------------------------------------------------------------
# Guarded source-preserving SVG edits
# ---------------------------------------------------------------------------

def element_paths(root: ET.Element) -> Dict[str, ET.Element]:
    result: Dict[str, ET.Element] = {}
    def walk(element: ET.Element, path: str) -> None:
        result[path] = element
        for i, child in enumerate(list(element)):
            walk(child, "%s/%d" % (path, i))
    walk(root, "0")
    return result


def element_by_id(root: ET.Element, target: Any) -> Optional[ET.Element]:
    matches = [e for e in root.iter() if e.attrib.get("id") == target]
    return matches[0] if len(matches) == 1 else None


def direct_fingerprints(root: ET.Element) -> Dict[str, str]:
    return {path: canonical_hash([str(e.tag), sorted(e.attrib.items()), e.text, e.tail]) for path, e in element_paths(root).items()}


def svg_ids(root: ET.Element) -> List[str]:
    return sorted(e.attrib["id"] for e in root.iter() if "id" in e.attrib)


def _mark_subtree(root: ET.Element, element: ET.Element, changed_paths: set) -> None:
    paths = element_paths(root)
    for path, candidate in paths.items():
        if any(candidate is x for x in element.iter()):
            changed_paths.add(path)


def _recolor(element: ET.Element, color: str) -> None:
    for child in element.iter():
        if "stroke" in child.attrib:
            child.attrib["stroke"] = color
        if "fill" in child.attrib and child.attrib["fill"] != "none":
            child.attrib["fill"] = color
        declarations = [x.strip() for x in child.attrib.get("style", "").split(";") if x.strip()]
        styles = {}
        for declaration in declarations:
            if ":" in declaration:
                k, v = declaration.split(":", 1); styles[k.strip()] = v.strip()
        if "stroke" in styles:
            styles["stroke"] = color
        if "fill" in styles and styles["fill"] != "none":
            styles["fill"] = color
        if styles:
            child.attrib["style"] = ";".join("%s:%s" % (k, styles[k]) for k in sorted(styles))


def _glyph_paint(element: ET.Element, color: str, visible: bool, filled: bool) -> None:
    """Paint semantic glyph geometry explicitly for strict and lenient renderers."""
    for child in element.iter():
        if local_tag(child) not in ("path", "polygon", "line", "polyline", "rect", "circle", "ellipse"):
            continue
        declarations = [x.strip() for x in child.attrib.get("style", "").split(";") if x.strip()]
        styles = {}
        for declaration in declarations:
            if ":" in declaration:
                k, v = declaration.split(":", 1); styles[k.strip()] = v.strip()
        if visible:
            child.attrib["stroke"] = color
            child.attrib["fill"] = color if filled else "none"
            styles["stroke"] = color
            styles["fill"] = color if filled else "none"
        else:
            # ImageMagick's built-in MSVG renderer can ignore group display and
            # opacity. Paint none on the actual geometry is renderer-independent.
            child.attrib["stroke"] = "none"
            child.attrib["fill"] = "none"
            styles["stroke"] = "none"
            styles["fill"] = "none"
        child.attrib["style"] = ";".join("%s:%s" % (k, styles[k]) for k in sorted(styles))


def _edit_relation(root: ET.Element, target: ET.Element, op: Dict[str, Any], changed_paths: set) -> Dict[str, Any]:
    rid = target.attrib.get("id", "").split("--", 1)[-1]
    if not target.attrib.get("id", "").startswith("relation--") or not rid:
        raise ValueError("set_relation_type target must be a generated relation--ID group")
    old = target.attrib.get("data-relation-type")
    if "expected" in op and old != op.get("expected"):
        raise ValueError("expected old relation type %r, actual %r" % (op.get("expected"), old))
    typ, direction = op.get("value"), op.get("direction", "forward")
    if typ not in REL_SPEC:
        raise ValueError("invalid relation type %r" % typ)
    if typ == "binding" and direction != "none":
        raise ValueError("binding requires direction=none")
    if typ != "binding" and direction not in ("forward", "bidirectional"):
        raise ValueError("invalid direction")
    if direction == "bidirectional" and typ not in BIDIRECTIONAL_TYPES:
        raise ValueError("bidirectional only supported for flow/transport")
    glyph = REL_SPEC[typ]["glyph"]
    for suffix in ("arrow-end", "arrow-start", "bar-end", "bar-start"):
        element = element_by_id(root, "relation-%s--%s" % (suffix, rid))
        if element is None:
            raise ValueError("semantic SVG glyph missing: relation-%s--%s" % (suffix, rid))
        active = (suffix == "arrow-end" and glyph == "arrow") or (suffix == "bar-end" and glyph == "bar") or \
                 (suffix == "arrow-start" and glyph == "arrow" and direction == "bidirectional")
        _set_hidden(element, not active)
        if active:
            for child in element.iter():
                _set_hidden(child, False)
        _glyph_paint(element, REL_SPEC[typ]["color"], active, suffix.startswith("arrow"))
        _mark_subtree(root, element, changed_paths)
    line = element_by_id(root, "relation-line--%s" % rid)
    if line is None:
        raise ValueError("semantic SVG relation line missing")
    _recolor(line, REL_SPEC[typ]["color"])
    _mark_subtree(root, line, changed_paths)
    old_direction = target.attrib.get("data-direction")
    target.attrib["data-relation-type"] = typ
    target.attrib["data-direction"] = direction
    _mark_subtree(root, target, changed_paths)
    return {"old": old, "new": typ, "old_direction": old_direction, "new_direction": direction}


def edit_svg(spec: Dict[str, Any], binder: SourceBinder, output_svg: Path) -> Dict[str, Any]:
    report: Dict[str, Any] = {"schema_version": SCHEMA, "step": "edit", "mode": "edit", "atomic": spec.get("atomic", True),
                              "changes": [], "errors": [], "files": {"svg": str(output_svg)}, "exports": {}}
    try:
        source_path = safe_input_path(binder.input_root, spec.get("source_svg"))
        source_bytes = source_path.read_bytes()
        original = parse_svg(source_path)
        working = copy.deepcopy(original)
        root = working.getroot()
        original_fps = direct_fingerprints(original.getroot())
        changed_paths: set = set()
        path_by_id = {e.attrib.get("id"): p for p, e in element_paths(original.getroot()).items() if e.attrib.get("id")}
        for op in spec.get("operations") or []:
            oid = op.get("id", "?")
            try:
                target_id = op.get("target")
                target = element_by_id(root, target_id)
                if target is None:
                    raise ValueError("target id must exist exactly once: %s" % target_id)
                kind = op.get("op")
                change: Dict[str, Any] = {"id": oid, "op": kind, "target": target_id, "source_bindings": binder.bindings_for(op)}
                if kind == "set_text":
                    candidates = [target] if local_tag(target) in ("text", "tspan") else [e for e in target.iter() if local_tag(e) in ("text", "tspan")]
                    if len(candidates) != 1:
                        raise ValueError("set_text target must contain exactly one text/tspan leaf")
                    text_el = candidates[0]
                    if list(text_el):
                        raise ValueError("nested text children are not implicitly edited; target a leaf tspan")
                    old = text_el.text or ""
                    if "expected" in op and old != op.get("expected"):
                        raise ValueError("expected old text %r, actual %r" % (op.get("expected"), old))
                    value = op.get("value")
                    if not isinstance(value, str):
                        raise ValueError("set_text value must be a string")
                    text_el.text = value
                    change.update({"old": old, "new": value})
                    text_path = next(p for p, e in element_paths(root).items() if e is text_el)
                    changed_paths.add(text_path)
                elif kind == "set_attribute":
                    name, value = op.get("name"), op.get("value")
                    if not isinstance(name, str) or not name or name.lower().endswith("href") or name == "id":
                        raise ValueError("a non-href, non-id attribute name is required")
                    if not isinstance(value, str):
                        raise ValueError("set_attribute value must be a string")
                    old = target.attrib.get(name)
                    if "expected" in op and old != op.get("expected"):
                        raise ValueError("expected old attribute %r, actual %r" % (op.get("expected"), old))
                    target.attrib[name] = value
                    change.update({"name": name, "old": old, "new": value})
                    changed_paths.add(path_by_id[target_id])
                elif kind == "set_style":
                    name, value = op.get("name"), op.get("value")
                    if not isinstance(name, str) or not re.match(r"^[A-Za-z-]+$", name) or not isinstance(value, str):
                        raise ValueError("set_style needs a CSS property name and string value")
                    declarations = [x.strip() for x in target.attrib.get("style", "").split(";") if x.strip()]
                    styles = {}
                    for declaration in declarations:
                        if ":" in declaration:
                            k, v = declaration.split(":", 1); styles[k.strip()] = v.strip()
                    old = styles.get(name)
                    if "expected" in op and old != op.get("expected"):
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
                    addition = "translate(%s %s)" % (dx, dy)
                    target.attrib["transform"] = (old + " " + addition).strip()
                    change.update({"old_transform": old or None, "new_transform": target.attrib["transform"],
                                   "warning": "moves existing geometry only; incident edges are not rerouted"})
                    changed_paths.add(path_by_id[target_id])
                elif kind == "set_relation_type":
                    change.update(_edit_relation(root, target, op, changed_paths))
                else:
                    raise ValueError("unsupported operation %r" % kind)
                report["changes"].append(change)
            except Exception as exc:
                report["errors"].append({"id": oid, "error": "%s: %s" % (type(exc).__name__, exc)})
        if report["errors"] and report["atomic"]:
            working = original
            report["applied_changes"], report["changes"], report["atomic_rollback"] = [], [], True
        else:
            report["applied_changes"], report["atomic_rollback"] = copy.deepcopy(report["changes"]), False
        output_svg.parent.mkdir(parents=True, exist_ok=True)
        working.write(str(output_svg), encoding="utf-8", xml_declaration=True)
        after = parse_svg(output_svg)
        before_ids, after_ids = svg_ids(original.getroot()), svg_ids(after.getroot())
        after_fps = direct_fingerprints(after.getroot())
        unexpected = []
        if not report["atomic_rollback"]:
            for path, old_fp in original_fps.items():
                if path not in changed_paths and after_fps.get(path) != old_fp:
                    unexpected.append(path)
        report["preservation"] = {
            "source_sha256": sha256_bytes(source_bytes), "output_sha256": sha256_file(output_svg),
            "source_element_count": len(original_fps), "output_element_count": len(after_fps),
            "source_id_count": len(before_ids), "output_id_count": len(after_ids),
            "ids_preserved": before_ids == after_ids, "unexpected_direct_node_changes": unexpected,
            "pass": before_ids == after_ids and not unexpected and not report["errors"],
            "scope": "XML nodes/attributes/text preserved except explicit targets; serialization whitespace/namespace prefixes may change",
        }
        report["success"] = not report["errors"] and report["preservation"]["pass"]
    except Exception as exc:
        report["errors"].append({"error": "%s: %s" % (type(exc).__name__, exc)})
        report["success"] = False
    return report


def export_edited_svg(svg_path: Path, out_prefix: Path, report: Dict[str, Any]) -> None:
    for fmt in ("png", "pdf"):
        target = Path(str(out_prefix) + "." + fmt)
        attempts, success = [], False
        try:
            import cairosvg  # type: ignore
            try:
                if fmt == "png":
                    cairosvg.svg2png(url=str(svg_path), write_to=str(target))
                else:
                    cairosvg.svg2pdf(url=str(svg_path), write_to=str(target))
                attempts.append({"converter": "cairosvg", "success": target.is_file()})
                success = target.is_file() and target.stat().st_size > 0
            except Exception as exc:
                attempts.append({"converter": "cairosvg", "success": False, "error": str(exc)})
        except ImportError:
            attempts.append({"converter": "cairosvg", "available": False})
        if not success:
            commands = []
            inkscape = shutil.which("inkscape")
            if inkscape:
                commands.append(("inkscape", [inkscape, str(svg_path), "--export-type=" + fmt, "--export-filename=" + str(target)]))
            rsvg = shutil.which("rsvg-convert")
            if rsvg:
                commands.append(("rsvg-convert", [rsvg, "-f", fmt, "-o", str(target), str(svg_path)]))
            convert = shutil.which("convert")
            if convert:
                commands.append(("imagemagick", [convert, "-background", "white", str(svg_path), str(target)]))
            for name, command in commands:
                try:
                    proc = subprocess.run(command, capture_output=True, timeout=90)
                    attempts.append({"converter": name, "command": command, "returncode": proc.returncode,
                                     "stderr": proc.stderr.decode("utf-8", errors="replace")[-1000:]})
                    if proc.returncode == 0 and target.is_file() and target.stat().st_size > 0:
                        success = True; break
                except Exception as exc:
                    attempts.append({"converter": name, "success": False, "error": "%s: %s" % (type(exc).__name__, exc)})
        report["exports"][fmt] = {"attempted": True, "success": success, "path": str(target), "attempts": attempts}
    report["exports"]["svg"] = {"attempted": False, "success": svg_path.is_file(), "path": str(svg_path),
                                "reason": "edited source XML, not a conversion"}


# ---------------------------------------------------------------------------
# Actual SVG/PNG/PDF inspection and geometric QA
# ---------------------------------------------------------------------------

def inspect_svg(path: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "svg", "path": str(path), "pass": False}
    try:
        tree = parse_svg(path); root = tree.getroot()
        texts = ["".join(e.itertext()).strip() for e in root.iter() if local_tag(e) in ("text", "tspan")]
        texts = [x for x in texts if x]
        ids = svg_ids(root)
        layers = sorted(x for x in ids if x.startswith("layer-"))
        relations = [{"id": e.attrib.get("id"), "type": e.attrib.get("data-relation-type"),
                      "direction": e.attrib.get("data-direction"), "from": e.attrib.get("data-from"), "to": e.attrib.get("data-to")}
                     for e in root.iter() if e.attrib.get("id", "").startswith("relation--")]
        result.update({"bytes": path.stat().st_size, "sha256": sha256_file(path), "root_tag": local_tag(root),
                       "viewBox": root.attrib.get("viewBox"), "width": root.attrib.get("width"), "height": root.attrib.get("height"),
                       "text_count": len(texts), "text_inventory": texts[:250], "id_count": len(ids), "layers": layers,
                       "unique_ids": len(ids) == len(set(ids)), "semantic_relations": relations})
        result["editable_text_present"] = bool(texts)
        result["pass"] = bool(result["root_tag"] == "svg" and result["bytes"] > 100 and result["unique_ids"] and
                              (result["viewBox"] or (result["width"] and result["height"])))
        if not texts:
            result["warning"] = "No editable SVG text found; path-only source is not text-editable."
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
            from PIL import Image, ImageChops, ImageStat
            with Image.open(str(path)) as image:
                image.verify()
            with Image.open(str(path)) as image:
                rgb = image.convert("RGB")
                stat = ImageStat.Stat(rgb)
                extrema = rgb.getextrema()
                result["mode"] = image.mode
                result["dpi"] = image.info.get("dpi")
                result["channel_extrema"] = extrema
                result["stddev"] = stat.stddev
                result["nonblank"] = any(lo != hi for lo, hi in extrema) and max(stat.stddev) > 0.1
                background = Image.new("RGB", rgb.size, "white")
                bbox = ImageChops.difference(rgb, background).getbbox()
                result["nonwhite_bbox"] = list(bbox) if bbox else None
                result["content_touches_edge"] = bool(bbox and (bbox[0] <= 1 or bbox[1] <= 1 or bbox[2] >= width - 1 or bbox[3] >= height - 1))
        except ImportError:
            result["nonblank"] = None
            result["warning"] = "Pillow unavailable: structure decoded but pixel content not inspected"
        expected_ok, dpi_ok = True, True
        if expected:
            ew, eh = round(expected["width"] * expected["dpi"]), round(expected["height"] * expected["dpi"])
            result["expected_pixels"] = [ew, eh]
            expected_ok = abs(width - ew) <= 1 and abs(height - eh) <= 1
            actual_dpi = result.get("dpi")
            dpi_ok = bool(actual_dpi and len(actual_dpi) >= 2 and all(abs(actual_dpi[i] - expected["dpi"]) <= 1 for i in (0, 1)))
            result["dpi_as_declared"] = dpi_ok
            result["no_raster_edge_clipping"] = result.get("content_touches_edge") is False
        result["dimensions_as_declared"] = expected_ok
        result["pass"] = bool(width > 1 and height > 1 and expected_ok and dpi_ok and result.get("nonblank") is True and
                              (not expected or result.get("content_touches_edge") is False))
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def inspect_pdf(path: Path, work_dir: Optional[Path] = None, expected: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "pdf", "path": str(path), "pass": False}
    try:
        data = path.read_bytes()
        if not data.startswith(b"%PDF-"):
            raise ValueError("invalid PDF header")
        result.update({"bytes": len(data), "sha256": sha256_bytes(data), "header": data[:8].decode("ascii", errors="replace")})
        info = shutil.which("pdfinfo")
        if info:
            proc = subprocess.run([info, str(path)], capture_output=True, timeout=30)
            text = proc.stdout.decode("utf-8", errors="replace")
            result["pdfinfo_returncode"] = proc.returncode
            for line in text.splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    if k.strip() in ("Pages", "Page size", "PDF version"):
                        result[k.strip().lower().replace(" ", "_")] = v.strip()
            result["opens_with_pdfinfo"] = proc.returncode == 0
            match = re.search(r"Page size:\s+([0-9.]+)\s+x\s+([0-9.]+)\s+pts", text)
            if match:
                points = [float(match.group(1)), float(match.group(2))]
                result["page_size_points"] = points
                if expected:
                    wanted = [expected["width"] * 72, expected["height"] * 72]
                    result["expected_page_size_points"] = wanted
                    result["page_size_as_declared"] = all(abs(points[i] - wanted[i]) <= 1 for i in (0, 1))
        else:
            result["opens_with_pdfinfo"] = None
        fonts = shutil.which("pdffonts")
        if fonts:
            proc = subprocess.run([fonts, str(path)], capture_output=True, timeout=30)
            lines = proc.stdout.decode("utf-8", errors="replace").splitlines()
            rows = []
            for line in lines:
                match = re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
                if match:
                    rows.append({"row": line.strip(), "embedded": match.group(1) == "yes",
                                 "subset": match.group(2) == "yes", "unicode": match.group(3) == "yes"})
            result["fonts"] = rows
            result["all_fonts_embedded"] = bool(rows) and all(x["embedded"] for x in rows)
        else:
            result["all_fonts_embedded"] = None
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm and work_dir:
            work_dir.mkdir(parents=True, exist_ok=True)
            prefix = work_dir / (path.stem + "_pdf_rendercheck")
            proc = subprocess.run([pdftoppm, "-f", "1", "-singlefile", "-r", "120", "-png", str(path), str(prefix)],
                                  capture_output=True, timeout=90)
            preview = Path(str(prefix) + ".png")
            result["pdf_rasterizer_returncode"] = proc.returncode
            if proc.returncode == 0 and preview.is_file():
                result["rendered_preview"] = inspect_png(preview)
                result["pdf_preview_nonblank"] = result["rendered_preview"].get("nonblank")
        open_ok = result.get("opens_with_pdfinfo") is True
        fonts_ok = result.get("all_fonts_embedded") is True
        preview_ok = result.get("pdf_preview_nonblank") is True
        size_ok = result.get("page_size_as_declared", True) is True
        result["pass"] = bool(open_ok and fonts_ok and preview_ok and size_ok)
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def check_exports(prefix: Path, render_report: Dict[str, Any], work_dir: Path, generated: bool) -> Dict[str, Any]:
    canvas = render_report.get("canvas") if generated else None
    result = {
        "svg": inspect_svg(Path(str(prefix) + ".svg")),
        "png": inspect_png(Path(str(prefix) + ".png"), canvas),
        "pdf": inspect_pdf(Path(str(prefix) + ".pdf"), work_dir, canvas),
    }
    result["pass"] = all(result[k].get("pass") is True for k in ("svg", "png", "pdf"))
    if generated:
        required = {"layer-entity", "layer-entity-label", "layer-relation", "layer-legend"}
        result["editable_text_pass"] = result["svg"].get("editable_text_present") is True
        result["semantic_layers_pass"] = required <= set(result["svg"].get("layers") or [])
        font = render_report.get("font") or {}
        result["font_glyph_coverage_pass"] = not font.get("missing_glyphs")
        result["font_selected"] = font
        result["pass"] = bool(result["pass"] and result["editable_text_pass"] and result["semantic_layers_pass"] and result["font_glyph_coverage_pass"])
    return result


def _inside(point: Tuple[float, float], box: Sequence[float], inset: float = 0.0) -> bool:
    return box[0] + inset < point[0] < box[2] - inset and box[1] + inset < point[1] < box[3] - inset


def _orient(a: Sequence[float], b: Sequence[float], c: Sequence[float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_cross(a: Sequence[float], b: Sequence[float], c: Sequence[float], d: Sequence[float]) -> bool:
    """Closed-segment intersection, including an intersection at sampled endpoints."""
    eps = 1e-9
    o1, o2, o3, o4 = _orient(a, b, c), _orient(a, b, d), _orient(c, d, a), _orient(c, d, b)
    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)):
        return True
    def on_segment(p: Sequence[float], q: Sequence[float], r: Sequence[float]) -> bool:
        return min(p[0], r[0]) - eps <= q[0] <= max(p[0], r[0]) + eps and min(p[1], r[1]) - eps <= q[1] <= max(p[1], r[1]) + eps
    return ((abs(o1) <= eps and on_segment(a, c, b)) or (abs(o2) <= eps and on_segment(a, d, b)) or
            (abs(o3) <= eps and on_segment(c, a, d)) or (abs(o4) <= eps and on_segment(c, b, d)))


def _segment_rect(a: Sequence[float], b: Sequence[float], box: Sequence[float]) -> bool:
    if _inside(a, box, 0.025) or _inside(b, box, 0.025):
        return True
    corners = [(box[0], box[1]), (box[2], box[1]), (box[2], box[3]), (box[0], box[3])]
    return any(_segments_cross(a, b, corners[i], corners[(i + 1) % 4]) for i in range(4))


def layout_validation(render_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    canvas = render_report.get("canvas") or {}
    positions = canvas.get("positions") or {}
    w, h = canvas.get("node_width", 2.15), canvas.get("node_height", 0.9)
    W, H = canvas.get("width", 0), canvas.get("height", 0)
    boxes = {nid: (p[0] - w / 2, p[1] - h / 2, p[0] + w / 2, p[1] + h / 2) for nid, p in positions.items()}
    overflow = [nid for nid, b in boxes.items() if b[0] < 0 or b[1] < 0 or b[2] > W or b[3] > H]
    overlaps = []
    ids = sorted(boxes)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            aa, bb = boxes[a], boxes[b]
            if min(aa[2], bb[2]) - max(aa[0], bb[0]) > 0.01 and min(aa[3], bb[3]) - max(aa[1], bb[1]) > 0.01:
                overlaps.append([a, b])
    containment = []
    # Compare each declared group box with actual member boxes using render-time group boxes.
    # Membership is attached to the report by run_pipeline before this function is called.
    for gid, members in (render_report.get("group_members") or {}).items():
        box = (render_report.get("group_boxes") or {}).get(gid)
        if not box:
            containment.append({"group": gid, "problem": "boundary not rendered"}); continue
        for nid in members:
            if nid not in boxes:
                containment.append({"group": gid, "entity": nid, "problem": "entity not positioned"})
            elif not (box[0] <= boxes[nid][0] and box[1] <= boxes[nid][1] and box[2] >= boxes[nid][2] and box[3] >= boxes[nid][3]):
                containment.append({"group": gid, "entity": nid, "problem": "entity box escapes boundary"})
    edge_node = []
    crossings = []
    paths = render_report.get("edge_paths") or {}
    for rid, record in paths.items():
        points = record.get("points") or []
        for nid, box in boxes.items():
            if nid in (record.get("from"), record.get("to")):
                continue
            if any(_segment_rect(points[i], points[i + 1], box) for i in range(len(points) - 1)):
                edge_node.append({"relation": rid, "unrelated_entity": nid})
    edge_ids = sorted(paths)
    for i, a in enumerate(edge_ids):
        for b in edge_ids[i + 1:]:
            ra, rb = paths[a], paths[b]
            if {ra.get("from"), ra.get("to")} & {rb.get("from"), rb.get("to")}:
                continue
            pa, pb = ra.get("points") or [], rb.get("points") or []
            found = False
            for j in range(len(pa) - 1):
                for k in range(len(pb) - 1):
                    if _segments_cross(pa[j], pa[j + 1], pb[k], pb[k + 1]):
                        crossings.append([a, b]); found = True; break
                if found:
                    break
    skipped = render_report.get("skipped_edges") or []
    return [
        check("canvas_bounds", not overflow, "entity boxes stay inside declared canvas", overflow),
        check("node_overlap", not overlaps, "entity boxes do not overlap", overlaps),
        check("group_containment", not containment, "rendered group boundaries contain their declared members", containment),
        check("text_bounds", not render_report.get("text_overflow"), "measured text extents stay inside canvas", render_report.get("text_overflow")),
        check("text_overlap", not render_report.get("text_overlaps"), "measured text bounding boxes do not collide", render_report.get("text_overlaps")),
        check("entity_label_fit", not render_report.get("node_label_overflow"), "full untruncated labels fit their editable shapes", render_report.get("node_label_overflow")),
        check("rendered_relation_completeness", not skipped, "invalid or unrendered relations are hard failures", skipped),
        check("edge_node_collision", not edge_node, "relation paths do not cross unrelated entities", edge_node),
        check("edge_crossing", not crossings, "non-incident sampled relation paths do not cross", crossings),
    ]


# ---------------------------------------------------------------------------
# One-command case pipeline and original output-contract preservation
# ---------------------------------------------------------------------------

def contract_fields(contract: Any) -> List[str]:
    if isinstance(contract, dict):
        return [str(k) for k in contract]
    if isinstance(contract, list):
        result = []
        for item in contract:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    result.append(str(name))
        return result
    return []


def artifact_paths(out_dir: Path) -> Dict[str, Optional[str]]:
    names = ("figure.svg", "figure.png", "figure.pdf", "figure_spec.json", "mapping.json", "validation.json",
             "render_report.json", "export_checks.json", "source_manifest.json", "changes.json")
    return {name: str(out_dir / name) if (out_dir / name).is_file() else None for name in names}


def semantic_contract_value(key: str, descriptor: Any, base: Dict[str, Any]) -> Tuple[Any, bool]:
    if key in base:
        return base[key], True
    low = (key + " " + (descriptor if isinstance(descriptor, str) else "")).lower()
    artifacts = base["artifacts"]
    svg, png, pdf = artifacts.get("figure.svg"), artifacts.get("figure.png"), artifacts.get("figure.pdf")
    if any(x in low for x in ("editable", "source_file", "source_svg", "可编辑", "源文件")) or ("svg" in low and "evidence" not in low and "来源" not in low):
        return svg, svg is not None
    if any(x in low for x in ("export_validation", "export_check", "导出检查", "导出验证")):
        return base["export_checks"], bool(base["export_checks"])
    if any(x in low for x in ("validation", "check", "qa", "核验", "检查")):
        return {"validation": artifacts.get("validation.json"), "exports": base["export_checks"]}, True
    if any(x in low for x in ("export", "png", "pdf", "preview", "导出", "预览")):
        if "png" in low and "pdf" not in low:
            return png, png is not None
        if "pdf" in low and "png" not in low:
            return pdf, pdf is not None
        exports = [x for x in (png, pdf) if x]
        return exports, bool(exports)
    if any(x in low for x in ("uncertainty", "limitations", "不确定", "限制")):
        return base["uncertainty"], True
    if any(x in low for x in ("change", "modification", "history", "修改", "变更")):
        return base["changes"], True
    if any(x in low for x in ("mapping", "数据映射")):
        return artifacts.get("mapping.json"), artifacts.get("mapping.json") is not None
    if any(x in low for x in ("source", "evidence", "provenance", "trace", "来源", "证据")):
        return base["sources"], True
    if any(x in low for x in ("specification", "schema", "规格")) or re.search(r"(?:^|[^a-z])spec(?:$|[^a-z])", low):
        return artifacts.get("figure_spec.json"), artifacts.get("figure_spec.json") is not None
    if any(x in low for x in ("artifact", "deliverable", "output", "result", "交付", "结果")):
        return artifacts, True
    return None, False


def assemble_result(case: Dict[str, Any], contract: Any, spec: Dict[str, Any], status: str,
                    out_dir: Path, binder: Optional[SourceBinder], validation: Dict[str, Any],
                    export_checks: Dict[str, Any], uncertainties: List[str], changes: List[str],
                    started: float, extra_error: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    artifacts = artifact_paths(out_dir)
    base: Dict[str, Any] = {
        "case_id": case.get("case_id") or spec.get("case_id") or "unknown",
        "status": status,
        "main_result": artifacts.get("figure.svg"),
        "artifacts": artifacts,
        "sources": [binder.results[k] for k in sorted(binder.results)] if binder else [],
        "uncertainty": list(dict.fromkeys(str(x) for x in uncertainties if str(x).strip())),
        "changes": changes,
        "validation": validation,
        "export_checks": export_checks,
        "human_confirmation": spec.get("human_confirmation", "not provided"),
        "scientific_judgement": {
            "performed_by": "native model / reviewer",
            "declared_review": spec.get("scientific_review", "not recorded"),
            "deterministic_script_scope": "evidence anchoring, schema/topology/glyph declarations, geometry, rendering and real export inspection",
            "scientific_correctness_claimed_by_export_pass": False,
        },
    }
    if extra_error:
        base["error"] = extra_error
    result = dict(base)
    values = spec.get("contract_values") if isinstance(spec.get("contract_values"), dict) else {}
    missing, automatic, overridden = [], [], []
    for key in contract_fields(contract):
        if key in base:
            result[key] = base[key]; automatic.append(key); continue
        if key in values:
            result[key] = values[key]; overridden.append(key); continue
        value, mapped = semantic_contract_value(key, contract.get(key) if isinstance(contract, dict) else None, base)
        if mapped:
            result[key] = value; automatic.append(key)
        else:
            result[key] = None; missing.append(key)
    result["output_contract_coverage"] = {
        "required_fields": contract_fields(contract), "automatically_mapped": automatic,
        "model_supplied": overridden, "unmapped": missing,
        "all_fields_present": all(k in result for k in contract_fields(contract)),
        "all_fields_meaningfully_populated": not missing,
    }
    result["run"] = {"schema_version": SCHEMA, "finished_utc": utc_now(), "seconds": round(time.monotonic() - started, 4),
                     "tool": "diagram_workbench.py", "network_used": False}
    if missing:
        result["uncertainty"].append("Unmapped output_contract fields require model-supplied contract_values: " + ", ".join(missing))
    return result


def input_manifest(root: Path) -> List[Dict[str, Any]]:
    records = []
    if not root.is_dir():
        return records
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            records.append({"path": str(path), "relative": str(path.relative_to(root)), "bytes": path.stat().st_size, "sha256": sha256_file(path)})
        except OSError as exc:
            records.append({"path": str(path), "error": str(exc)})
    return records


def failure_result(out_dir: Path, case: Dict[str, Any], spec: Dict[str, Any], started: float,
                   message: str, exc: Optional[Exception] = None) -> Dict[str, Any]:
    contract = case.get("output_contract") or case.get("outputContract") or {}
    error = {"type": type(exc).__name__ if exc else "InputError", "message": message}
    result = assemble_result(case, contract, spec, "failed", out_dir, None,
                             {"pass": False, "checks": [check("pipeline", False, message)]}, {},
                             [message], [], started, error)
    write_json(out_dir / "result.json", result)
    return result


def run_pipeline(case_path: Path, task_path: Path, spec_path: Path, input_root: Path,
                 work_dir: Path, out_dir: Path) -> Tuple[Dict[str, Any], int]:
    started = time.monotonic()
    out_dir.mkdir(parents=True, exist_ok=True); work_dir.mkdir(parents=True, exist_ok=True)
    case: Dict[str, Any] = {}; spec: Dict[str, Any] = {}
    binder = None
    prefix = out_dir / "figure"
    try:
        case = read_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json must contain an object")
        if not task_path.is_file():
            raise FileNotFoundError("task.md not found: %s" % task_path)
        task_text = task_path.read_text(encoding="utf-8")
        spec = normalise_spec(read_json(spec_path))
        if not isinstance(spec, dict):
            raise ValueError("diagram_spec.json must contain an object")
    except Exception as exc:
        result = failure_result(out_dir, case, spec, started, "Unable to read actual case/task/spec: %s" % exc, exc)
        return result, 2
    contract = case.get("output_contract") or case.get("outputContract") or {}
    write_json(out_dir / "figure_spec.json", spec)
    write_json(work_dir / "task_snapshot.json", {"path": str(task_path), "sha256": sha256_bytes(task_text.encode("utf-8"))})
    binder = SourceBinder(spec, input_root)
    try:
        validation = validate_spec(spec, binder)
        mapping = build_mapping(spec, binder)
        write_json(out_dir / "mapping.json", mapping)
        write_json(out_dir / "validation.json", validation)
        write_json(out_dir / "source_manifest.json", {"input_root": str(input_root), "files": input_manifest(input_root),
                                                       "source_registry": validation.get("sources", []), "registry_errors": binder.registry_errors})
        render_report: Dict[str, Any] = {"exports": {}}
        changes: List[str] = []
        uncertainties = [str(x) for x in spec.get("uncertainty") or []]
        if not case.get("case_id"):
            uncertainties.append("case_id missing from actual case.json; using spec value or 'unknown'")
        if spec.get("unjudgeable"):
            reason = spec.get("unjudgeable_reason") or "Native model marked actual materials insufficient/conflicting for a defensible figure."
            uncertainties.append(reason)
            changes.append("No figure generated: material marked unjudgeable; see uncertainty.")
            status, export_checks = "unjudgeable", {}
        else:
            fatal = any(c["name"] in ("mode", "object_ids") and not c["pass"] for c in validation["checks"])
            if not fatal:
                if spec.get("mode") == "generate":
                    render_report = render_generated(spec, prefix)
                    render_report["group_members"] = {x.get("id"): x.get("contains", []) for x in spec.get("groups") or []}
                    generated = True
                    changes.append("Generated a layered relationship schematic from the source-bound specification.")
                    changes.extend("%s export %s" % (fmt, "succeeded" if rec.get("success") else "failed") for fmt, rec in render_report.get("exports", {}).items())
                elif spec.get("mode") == "edit":
                    render_report = edit_svg(spec, binder, Path(str(prefix) + ".svg"))
                    generated = False
                    if Path(str(prefix) + ".svg").is_file():
                        export_edited_svg(Path(str(prefix) + ".svg"), prefix, render_report)
                    changes.extend("Applied %s to #%s" % (c["op"], c["target"]) for c in render_report.get("applied_changes", []))
                    if render_report.get("atomic_rollback"):
                        changes.append("Edit preflight failed; atomic rollback retained original scientific content.")
                else:
                    generated = False
                write_json(out_dir / "render_report.json", render_report)
                if generated:
                    validation["checks"].extend(layout_validation(render_report))
                if render_report.get("errors"):
                    validation["checks"].append(check("edit_execution", False, "one or more edits failed", [x.get("error") for x in render_report["errors"]]))
                if render_report.get("preservation") is not None:
                    preservation = render_report["preservation"]
                    validation["checks"].append(check("source_preservation", preservation.get("pass") is True,
                                                      "IDs and all non-target direct XML content retained", preservation.get("unexpected_direct_node_changes", [])))
                export_checks = check_exports(prefix, render_report, work_dir, generated)
                write_json(out_dir / "export_checks.json", export_checks)
                write_json(work_dir / "export_checks.json", export_checks)
            else:
                export_checks = {}
                changes.append("Rendering stopped because mode/object ids were fatally invalid; see validation.json.")
            failed_checks = [c for c in validation["checks"] if not c["pass"] and c.get("severity") == "error"]
            for c in failed_checks:
                uncertainties.append("Validation %s: %s" % (c["name"], c["detail"]))
            for fmt in ("svg", "png", "pdf"):
                rec = export_checks.get(fmt) if isinstance(export_checks, dict) else None
                if isinstance(rec, dict) and not rec.get("pass"):
                    uncertainties.append("%s export inspection failed/incomplete: %s" % (fmt.upper(), rec.get("error") or rec.get("warning") or "see export_checks"))
            validation["error_count"] = len(failed_checks)
            validation["pass"] = not failed_checks
            write_json(out_dir / "validation.json", validation)
            required = contract_fields(contract)
            supplied = spec.get("contract_values") if isinstance(spec.get("contract_values"), dict) else {}
            unmapped = []
            for key in required:
                if key in supplied or key in ("case_id", "status", "main_result", "artifacts", "sources", "uncertainty", "changes",
                                               "validation", "export_checks", "human_confirmation", "scientific_judgement"):
                    continue
                _, mapped = semantic_contract_value(key, contract.get(key) if isinstance(contract, dict) else None,
                                                    {"artifacts": artifact_paths(out_dir), "sources": [], "uncertainty": uncertainties,
                                                     "changes": changes, "export_checks": export_checks})
                if not mapped:
                    unmapped.append(key)
            complete = validation["pass"] and bool(export_checks.get("pass")) and not unmapped
            status = "success" if complete else "partial"
        change_record = {"schema_version": SCHEMA, "spec_sha256": canonical_hash(spec), "actual_changes": changes,
                         "edit_operations": render_report.get("applied_changes", []), "source_preservation": render_report.get("preservation"),
                         "human_confirmation": spec.get("human_confirmation", "not provided")}
        write_json(out_dir / "changes.json", change_record)
        result = assemble_result(case, contract, spec, status, out_dir, binder, validation, export_checks, uncertainties, changes, started)
        write_json(out_dir / "result.json", result)
        return result, 0 if status == "success" else (4 if status == "unjudgeable" else 3)
    except Exception as exc:
        status = "partial" if Path(str(prefix) + ".svg").is_file() else "failed"
        uncertainties = [str(x) for x in spec.get("uncertainty") or []]
        uncertainties.append("Pipeline exception: %s: %s" % (type(exc).__name__, exc))
        result = assemble_result(case, contract, spec, status, out_dir, binder,
                                 locals().get("validation", {"pass": False}), locals().get("export_checks", {}),
                                 uncertainties, locals().get("changes", []), started, {"type": type(exc).__name__, "message": str(exc)})
        write_json(out_dir / "result.json", result)
        if os.environ.get("DIAGRAM_WORKBENCH_DEBUG"):
            traceback.print_exc()
        return result, 3 if status == "partial" else 2


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def load_spec_and_binder(path: Path, input_root: Path) -> Tuple[Dict[str, Any], SourceBinder]:
    spec = normalise_spec(read_json(path))
    if not isinstance(spec, dict):
        raise ValueError("specification must be a JSON object")
    return spec, SourceBinder(spec, input_root)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Source-bound editable scientific relationship-diagram workbench")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scaffold"); p.add_argument("--mode", choices=MODES, default="generate"); p.add_argument("--out")
    p = sub.add_parser("validate"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("map"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("render"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="figure"); p.add_argument("--report")
    p = sub.add_parser("edit"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="figure"); p.add_argument("--report")
    p = sub.add_parser("check-exports"); p.add_argument("--prefix", default="figure"); p.add_argument("--report"); p.add_argument("--work-dir", default="."); p.add_argument("--out")
    p = sub.add_parser("run")
    p.add_argument("--case", default="/input/case.json"); p.add_argument("--task", default="/input/task.md")
    p.add_argument("--spec", default="/app/work/diagram_spec.json"); p.add_argument("--input-root", default="/input")
    p.add_argument("--work-dir", default="/app/work"); p.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args()
    try:
        if args.cmd == "scaffold":
            payload: Any = build_scaffold(args.mode); code = 0
        elif args.cmd == "validate":
            spec, binder = load_spec_and_binder(Path(args.spec), Path(args.input_root)); payload = validate_spec(spec, binder); code = 0 if payload["pass"] else 3
        elif args.cmd == "map":
            spec, binder = load_spec_and_binder(Path(args.spec), Path(args.input_root)); binder.verify_all(); payload = build_mapping(spec, binder); code = 0
        elif args.cmd in ("render", "edit"):
            spec, binder = load_spec_and_binder(Path(args.spec), Path(args.input_root)); binder.verify_all()
            prefix = Path(args.out_prefix)
            if args.cmd == "render":
                if spec.get("mode") != "generate":
                    raise ValueError("render requires generate mode")
                payload = render_generated(spec, prefix)
                payload["group_members"] = {x.get("id"): x.get("contains", []) for x in spec.get("groups") or []}
            else:
                if spec.get("mode") != "edit":
                    raise ValueError("edit requires edit mode")
                payload = edit_svg(spec, binder, Path(str(prefix) + ".svg"))
                if Path(str(prefix) + ".svg").is_file():
                    export_edited_svg(Path(str(prefix) + ".svg"), prefix, payload)
            code = 0
        elif args.cmd == "check-exports":
            report = read_json(Path(args.report)) if args.report else {"exports": {}}
            payload = check_exports(Path(args.prefix), report, Path(args.work_dir), report.get("mode") == "generate")
            code = 0 if payload.get("pass") else 3
        else:
            result, code = run_pipeline(Path(args.case), Path(args.task), Path(args.spec), Path(args.input_root), Path(args.work_dir), Path(args.out_dir))
            print(json.dumps({"ok": code == 0, "status": result.get("status"), "case_id": result.get("case_id"),
                              "result": str(Path(args.out_dir) / "result.json"), "exit_code": code}, ensure_ascii=False))
            return code
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        out = getattr(args, "out", None)
        if not out and args.cmd in ("render", "edit"):
            out = getattr(args, "report", None)
        if out:
            atomic_text(Path(out), text)
            print(json.dumps({"ok": code == 0, "out": out, "step": args.cmd}, ensure_ascii=False))
        else:
            print(text, end="")
        return code
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        if os.environ.get("DIAGRAM_WORKBENCH_DEBUG"):
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
