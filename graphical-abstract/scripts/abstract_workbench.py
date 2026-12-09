#!/usr/bin/env python3
"""Source-bound, editable scientific graphical abstracts.

The native model reads the real case materials and writes abstract_spec.json.
This program verifies evidence anchors and declared narrative/data semantics,
renders or edits real SVG, inspects actual PNG/PDF exports, and assembles every
output_contract field. It does not infer scientific facts or certify scientific
correctness.

Primary case command:
  python3 abstract_workbench.py run --case /input/case.json --task /input/task.md \
    --spec /app/work/abstract_spec.json --input-root /input \
    --work-dir /app/work --out-dir /app/output [--visual-review REVIEW.json]

Other commands: scaffold, validate, map, render, edit, check-exports.
No network, official case answer, whiteboard, or score is embedded here.
"""
from __future__ import annotations

import argparse
import copy
import datetime as _datetime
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

SCHEMA = "abstract-workbench/3.0"
SVG_NS = "http://www.w3.org/2000/svg"
PANEL_ROLES = ("inputs", "methods", "results", "conclusion")
ROLE_ALIASES = {"question": "inputs", "input": "inputs", "method": "methods",
                "result": "results", "takehome": "conclusion", "take_home": "conclusion"}
ENTITY_KINDS = ("molecule", "gene", "protein", "cell", "tissue", "organism", "material",
                "device", "sample", "method", "dataset", "process", "other")
REL_SPEC = {
    "activation": {"arrow": "-|>", "color": "#2e7d32", "label": "activation"},
    "inhibition": {"arrow": "-[", "color": "#c62828", "label": "inhibition"},
    "binding": {"arrow": "-", "color": "#455a64", "label": "binding"},
    "sequence": {"arrow": "-|>", "color": "#1565c0", "label": "sequence"},
    "flow": {"arrow": "-|>", "color": "#00838f", "label": "flow"},
    "transport": {"arrow": "-|>", "color": "#00838f", "label": "transport"},
    "containment": {"arrow": "-", "color": "#78909c", "label": "containment"},
    "measurement": {"arrow": "-|>", "color": "#6a1b9a", "label": "measurement"},
    "association": {"arrow": "-", "color": "#ad1457", "label": "association"},
}
DIRECTIONS = ("forward", "backward", "bidirectional", "none")
UNDIRECTED_RELATIONS = ("binding", "containment", "association")
CHANNELS = ("color", "length", "area", "brightness", "label")
PALETTES = ("viridis", "cividis", "magma", "okabe-ito")
REVIEW_ITEMS = ("central_message_and_narrative", "entities_and_relations", "data_and_legend",
                "typography_and_overlap", "source_alignment")
SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")


def utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat()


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
    """Extract the actual PDF; never assume a pre-extracted answer layer."""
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
    """Bind source IDs to actual bytes, exact anchors, locators and hashes."""

    def __init__(self, spec: Dict[str, Any], input_root: Path):
        self.input_root = input_root.resolve()
        raw = spec.get("sources") or spec.get("source_registry") or []
        if isinstance(raw, dict):
            records = []
            for key, value in raw.items():
                if isinstance(value, dict):
                    record = copy.deepcopy(value)
                    record.setdefault("id", key)
                    records.append(record)
        elif isinstance(raw, list):
            records = [copy.deepcopy(x) for x in raw if isinstance(x, dict)]
        else:
            records = []
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.results: Dict[str, Dict[str, Any]] = {}
        self.registry_errors: List[str] = []
        self._pdf_cache: Dict[str, Tuple[List[str], str]] = {}
        for index, original in enumerate(records, 1):
            record = original
            sid = str(record.get("id") or "S%d" % index)
            if sid in self.by_id:
                self.registry_errors.append("duplicate source id: %s" % sid)
                continue
            record["id"] = sid
            self.by_id[sid] = record

    def verify_all(self) -> Dict[str, Any]:
        for sid, record in self.by_id.items():
            if sid not in self.results:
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
            "quote": record.get("quote"), "observation": record.get("observation") or record.get("visual_note"),
            "page": record.get("page"), "locator": record.get("locator"), "json_pointer": record.get("json_pointer"),
            "verified": False, "status": "unverified",
        }
        try:
            path = safe_input_path(self.input_root, record.get("file"))
            out["resolved_path"] = str(path)
            out["sha256"] = sha256_file(path)
            out["bytes"] = path.stat().st_size
            declared = record.get("sha256") or record.get("version_sha256")
            if declared and declared != out["sha256"]:
                raise ValueError("declared SHA-256 does not match actual source bytes")
            suffix = path.suffix.lower()
            if suffix in (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"):
                # Visual evidence verifies actual bytes and an optional region, not the
                # model's biological interpretation. Numeric chart values still require
                # a textual/data quote and cannot be estimated from pixels by this path.
                observation = record.get("observation") or record.get("visual_note")
                if not norm_text(observation):
                    raise ValueError("image evidence requires a model-written observation/visual_note")
                try:
                    from PIL import Image
                    with Image.open(str(path)) as image:
                        width, height = image.size
                        image.verify()
                except ImportError:
                    raise RuntimeError("Pillow is required to inspect image evidence")
                out.update({"evidence_mode": "visual_observation", "image_pixels": [width, height]})
                locator = record.get("locator") or {}
                if not isinstance(locator, dict):
                    raise ValueError("locator must be an object")
                region = locator.get("region")
                if region is not None:
                    if not isinstance(region, list) or len(region) != 4 or not all(
                            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in region):
                        raise ValueError("image locator.region must be [x0,y0,x1,y1]")
                    x0, y0, x1, y1 = [float(v) for v in region]
                    if locator.get("normalized"):
                        x0, x1 = x0 * width, x1 * width
                        y0, y1 = y0 * height, y1 * height
                    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
                        raise ValueError("image region is outside actual pixels")
                    out["resolved_region_pixels"] = [x0, y0, x1, y1]
                out["verified"] = True
                out["status"] = "verified"
                out["match"] = "actual_image_bytes_and_optional_region"
                out["verified_scope"] = "image bytes/region only; observation and scientific interpretation require native visual/source review"
                return out
            quote = record.get("quote")
            if not isinstance(quote, str) or len(norm_text(quote)) < 3:
                raise ValueError("a verbatim quote of at least 3 non-space characters is required")
            pages: Optional[List[str]] = None
            if suffix == ".pdf":
                cache_key = str(path)
                if cache_key not in self._pdf_cache:
                    self._pdf_cache[cache_key] = extract_pdf(path)
                pages, extractor = self._pdf_cache[cache_key]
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
                raise ValueError("supported evidence types are UTF-8 text/CSV/JSON/SVG and PDF")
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
            out["verified_scope"] = "actual file bytes and exact text anchor; scientific selection/interpretation still require model review"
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


def normalise_spec(original: Dict[str, Any]) -> Dict[str, Any]:
    spec = copy.deepcopy(original)
    spec.setdefault("schema_version", SCHEMA)
    spec.setdefault("mode", "edit" if spec.get("source_svg") else "generate")
    for index, panel in enumerate(spec.get("panels") or [], 1):
        if not isinstance(panel, dict):
            continue
        panel.setdefault("id", "P%d" % index)
        role = ROLE_ALIASES.get(str(panel.get("role", "")).lower(), panel.get("role"))
        panel["role"] = role
        panel.setdefault("order", index)
        for j, entity in enumerate(panel.get("entities") or [], 1):
            if isinstance(entity, dict):
                entity.setdefault("id", "%s_E%d" % (panel["id"], j))
        for j, relation in enumerate(panel.get("relations") or [], 1):
            if isinstance(relation, dict):
                relation.setdefault("id", "%s_R%d" % (panel["id"], j))
        for j, finding in enumerate(panel.get("findings") or [], 1):
            if isinstance(finding, dict):
                finding.setdefault("id", "%s_F%d" % (panel["id"], j))
    for j, relation in enumerate(spec.get("relations") or [], 1):
        if isinstance(relation, dict):
            relation.setdefault("id", "R%d" % j)
    for j, data in enumerate(spec.get("data_encoding") or [], 1):
        if isinstance(data, dict):
            data.setdefault("id", "D%d" % j)
            data.setdefault("channel", "color")
            data.setdefault("palette", "viridis")
    for j, operation in enumerate(spec.get("operations") or [], 1):
        if isinstance(operation, dict):
            operation.setdefault("id", "O%d" % j)
    return spec


def build_scaffold(mode: str = "generate") -> Dict[str, Any]:
    sources = [{"id": "S1", "file": "<actual path relative to /input>",
                "quote": "<verbatim text copied from actual source>",
                "page": "<1-based PDF page, optional>", "json_pointer": "</rows/0, optional>",
                "locator": {"lines": "<[start,end], optional>"},
                "sha256": "<optional actual source SHA-256>"}]
    common: Dict[str, Any] = {
        "schema_version": SCHEMA, "mode": mode, "sources": sources,
        "contract_values": {"<exact output_contract key>": "<case-specific value if not automatic>"},
        "uncertainty": ["<missing, ambiguous or conflicting scientific fact>"],
        "human_confirmation": "not provided",
        "visual_review": {"passed": False, "reviewer": "<native model after opening PNG>",
                          "reviewed_png_sha256": "<actual current abstract.png SHA-256>",
                          "checks": {name: False for name in REVIEW_ITEMS}},
    }
    if mode == "edit":
        common.update({
            "source_svg": "<actual supplied SVG under /input>",
            "source_svg_sha256": "<optional actual supplied SVG SHA-256>", "atomic": True,
            "operations": [{"id": "O1", "op": "set_text", "target": "<unique existing XML id>",
                            "expected": "<exact old text>", "value": "<source-supported new text>",
                            "reason": "<scientific or layout reason>", "source": "S1"}],
        })
        return common
    common.update({
        "title": "<source-aligned figure title>",
        "research_question": {"text": "<actual research question>", "source": "S1"},
        "central_message": {"text": "<single source-supported take-home message>",
                            "source": "S1", "supported_by": ["finding1"]},
        "panels": [
            {"id": "inputs", "role": "inputs", "order": 1, "title": "Inputs & question",
             "text": "<study system / input context>", "source": "S1", "entities": [
                 {"id": "input1", "label": "<source-aligned input>", "kind": "sample", "source": "S1"}]},
            {"id": "methods", "role": "methods", "order": 2, "title": "Methods",
             "text": "<method route summary>", "source": "S1", "entities": [
                 {"id": "method1", "label": "<actual method/step>", "kind": "method", "source": "S1"}]},
            {"id": "results", "role": "results", "order": 3, "title": "Results",
             "text": "<core result summary>", "source": "S1", "entities": [
                 {"id": "result1", "label": "<measured entity>", "kind": "other", "source": "S1"}],
             "findings": [{"id": "finding1", "text": "<source-supported core finding>",
                           "data_ids": ["data1"], "source": "S1"}]},
            {"id": "conclusion", "role": "conclusion", "order": 4, "title": "Conclusion",
             "text": "<bounded conclusion, no stronger claim than evidence>", "source": "S1",
             "supported_by": ["finding1"], "entities": []},
        ],
        "relations": [{"id": "rel1", "from": "input1", "to": "method1", "type": "sequence",
                       "direction": "forward", "source": "S1"}],
        "data_encoding": [{"id": "data1", "entity": "result1", "group": "primary",
                           "channel": "color|length|area|brightness|label", "metric": "<actual metric>",
                           "value": "<actual observed value>", "unit": "<actual unit>", "source": "S1",
                           "palette": "viridis", "scale": {"domain_min": "<optional>", "domain_max": "<optional>"}}],
        "legend": [{"type": "sequence", "label": "sequence", "source": "S1"}],
        "layout": {"width": 16.0, "height": 9.0, "dpi": 300, "auto_expand": True,
                   "positions": {"optional_entity": {"x": "<panel-normalized 0..1>",
                                                       "y": "<panel-normalized 0..1>"}}},
    })
    return common


def _check(name: str, passed: bool, detail: str, items: Optional[Sequence[Any]] = None,
           severity: str = "error") -> Dict[str, Any]:
    return {"name": name, "pass": bool(passed), "severity": severity, "detail": detail,
            "items": list(items or [])[:60]}


def all_entities(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [e for p in spec.get("panels") or [] if isinstance(p, dict)
            for e in p.get("entities") or [] if isinstance(e, dict)]


def all_findings(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [f for p in spec.get("panels") or [] if isinstance(p, dict)
            for f in p.get("findings") or [] if isinstance(f, dict)]


def all_relations(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    values = [r for r in spec.get("relations") or [] if isinstance(r, dict)]
    values.extend(r for p in spec.get("panels") or [] if isinstance(p, dict)
                  for r in p.get("relations") or [] if isinstance(r, dict))
    return values


def _used_source_items(spec: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
    if spec.get("mode") == "edit" or spec.get("source_svg"):
        items = [("operations", x) for x in spec.get("operations") or [] if isinstance(x, dict)]
        for key in ("research_question", "central_message"):
            if isinstance(spec.get(key), dict):
                items.append((key, spec[key]))
        return items
    items: List[Tuple[str, Dict[str, Any]]] = []
    for key in ("research_question", "central_message"):
        if isinstance(spec.get(key), dict):
            items.append((key, spec[key]))
    for panel in spec.get("panels") or []:
        if not isinstance(panel, dict):
            continue
        items.append(("panels", panel))
        for collection in ("entities", "relations", "findings"):
            items.extend((collection, x) for x in panel.get(collection) or [] if isinstance(x, dict))
    for collection in ("relations", "data_encoding", "legend"):
        items.extend((collection, x) for x in spec.get(collection) or [] if isinstance(x, dict))
    return items


def duplicate_values(values: Sequence[Any]) -> List[Any]:
    seen, duplicates = set(), []
    for value in values:
        marker = json.dumps(value, sort_keys=True, ensure_ascii=False) if isinstance(value, (dict, list)) else value
        if marker in seen and value not in duplicates:
            duplicates.append(value)
        seen.add(marker)
    return duplicates


def _validate_data_values(spec: Dict[str, Any], binder: SourceBinder) -> List[str]:
    problems = []
    number_pattern = re.compile(r"[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")
    for data in spec.get("data_encoding") or []:
        did = data.get("id", "?")
        bindings = [b for b in binder.bindings_for(data) if b.get("verified")]
        if not bindings:
            problems.append("%s: no verified source quote for encoded value" % did)
            continue
        value = data.get("value")
        value_found = False
        unit_found = not data.get("unit")
        for binding in bindings:
            quote = str(binding.get("quote") or "")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                numbers = []
                for token in number_pattern.findall(quote):
                    try:
                        numbers.append(float(token.replace(",", "")))
                    except ValueError:
                        pass
                found = any(math.isclose(float(value), actual, rel_tol=1e-12, abs_tol=1e-12) for actual in numbers)
            else:
                found = norm_text(value) in norm_text(quote)
            value_found = value_found or found
            if data.get("unit") and norm_text(data["unit"]) in norm_text(quote):
                unit_found = True
        if not value_found:
            problems.append("%s: value %r not found in its own verified source quote" % (did, value))
        if not unit_found:
            problems.append("%s: unit %r not found in its own verified source quote" % (did, data.get("unit")))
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
                         "every used source ID must resolve to actual bytes and a verbatim text quote or declared visual observation",
                         missing_refs + unverified_refs + binder.registry_errors))
    unsourced = ["%s:%s" % (collection, item.get("id") or item.get("entity") or "statement")
                 for collection, item in used_items if not source_refs(item)]
    checks.append(_check("element_sources", not unsourced,
                         "every narrative statement, scientific element, encoding and edit needs a source ID", unsourced))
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
            source = safe_input_path(binder.input_root, spec.get("source_svg"))
            source_svg_ok = source.suffix.lower() == ".svg"
        except Exception as exc:
            source_svg_ok = False
            problems.append(str(exc))
        checks.append(_check("edit_operations", bool(operations) and not problems,
                             "ID-targeted SVG edits require old-value guards and reasons", problems))
        checks.append(_check("edit_source", source_svg_ok, "source_svg must be an actual supplied input SVG"))
        return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in checks),
                "checks": checks, "source_states": source_states,
                "scientific_correctness": "not assessed by deterministic validation"}

    panels = spec.get("panels") or []
    roles = [p.get("role") for p in panels if isinstance(p, dict)]
    orders = [p.get("order") for p in panels if isinstance(p, dict)]
    panel_problems = []
    if len(panels) != 4 or sorted(roles) != sorted(PANEL_ROLES):
        panel_problems.append("exactly one inputs, methods, results and conclusion panel is required")
    if sorted(orders, key=str) != [1, 2, 3, 4] or duplicate_values(orders):
        panel_problems.append("orders must be unique 1,2,3,4 matching inputs→methods→results→conclusion")
    for panel in panels:
        expected = PANEL_ROLES.index(panel.get("role")) + 1 if panel.get("role") in PANEL_ROLES else None
        if expected is not None and panel.get("order") != expected:
            panel_problems.append("%s: role/order mismatch" % panel.get("id"))
        if not norm_text(panel.get("text")):
            panel_problems.append("%s: non-empty source-bound panel text required" % panel.get("id"))
    checks.append(_check("narrative_panel_semantics", not panel_problems,
                         "inputs→methods→results→conclusion must be explicit and ordered", panel_problems))
    by_role = {p.get("role"): p for p in panels if isinstance(p, dict)}
    question = spec.get("research_question") or {}
    central = spec.get("central_message") or {}
    findings = all_findings(spec)
    finding_ids = {f.get("id") for f in findings}
    result_findings = [f for f in by_role.get("results", {}).get("findings") or []]
    narrative_problems = []
    if not norm_text(question.get("text")):
        narrative_problems.append("research_question.text is required")
    if not norm_text(central.get("text")):
        narrative_problems.append("central_message.text is required")
    if not by_role.get("methods", {}).get("entities"):
        narrative_problems.append("methods panel needs at least one declared method/step entity")
    if not result_findings:
        narrative_problems.append("results panel needs at least one source-bound finding")
    supported = central.get("supported_by") or []
    invalid_central = [x for x in supported if x not in {f.get("id") for f in result_findings}]
    if not supported or invalid_central:
        narrative_problems.append("central_message.supported_by must reference results findings; invalid/missing: " +
                                  (", ".join(invalid_central) if invalid_central else "none supplied"))
    conclusion_support = by_role.get("conclusion", {}).get("supported_by") or []
    invalid_conclusion = [x for x in conclusion_support if x not in {f.get("id") for f in result_findings}]
    if not conclusion_support or invalid_conclusion:
        narrative_problems.append("conclusion.supported_by must reference results findings; invalid/missing: " +
                                  (", ".join(invalid_conclusion) if invalid_conclusion else "none supplied"))
    if supported and conclusion_support and not set(supported) <= set(conclusion_support):
        narrative_problems.append("central_message support must be included in conclusion.supported_by")
    outside_results = [f.get("id") for p in panels if p.get("role") != "results" for f in p.get("findings") or []]
    if outside_results:
        narrative_problems.append("findings belong only in results panel: " + ", ".join(str(x) for x in outside_results))
    checks.append(_check("central_message_evidence_chain", not narrative_problems,
                         "question, methods, findings, conclusion and central message form an explicit evidence chain",
                         narrative_problems))

    entities = all_entities(spec)
    entity_ids = [e.get("id") for e in entities]
    id_set = set(entity_ids)
    bad_ids = [x for x in entity_ids if not isinstance(x, str) or not SAFE_ID.match(x)]
    checks.append(_check("entity_ids", bool(entities) and not bad_ids and not duplicate_values(entity_ids),
                         "entity IDs must be unique safe strings", bad_ids + duplicate_values(entity_ids)))
    bad_entities = [e.get("id") for e in entities
                    if not norm_text(e.get("label")) or e.get("kind") not in ENTITY_KINDS]
    checks.append(_check("entity_naming", not bad_entities,
                         "entities require source-aligned label and declared kind", bad_entities))
    finding_id_list = [f.get("id") for f in findings]
    bad_findings = [f.get("id") for f in findings if not norm_text(f.get("text"))]
    checks.append(_check("finding_ids_and_text", not duplicate_values(finding_id_list) and not bad_findings,
                         "finding IDs must be unique and finding text non-empty",
                         duplicate_values(finding_id_list) + bad_findings))
    relations = all_relations(spec)
    relation_ids = [r.get("id") for r in relations]
    bad_relations = []
    for relation in relations:
        label = str(relation.get("id"))
        if relation.get("from") not in id_set or relation.get("to") not in id_set:
            bad_relations.append(label + ": unknown entity endpoint")
        if relation.get("type") not in REL_SPEC:
            bad_relations.append(label + ": invalid relation type")
        if relation.get("direction") not in DIRECTIONS:
            bad_relations.append(label + ": explicit direction required")
        elif relation.get("type") in UNDIRECTED_RELATIONS and relation.get("direction") != "none":
            bad_relations.append(label + ": binding/containment/association require direction=none")
        elif relation.get("type") in REL_SPEC and relation.get("type") not in UNDIRECTED_RELATIONS and relation.get("direction") == "none":
            bad_relations.append(label + ": directed relation cannot use direction=none")
        if relation.get("from") == relation.get("to"):
            bad_relations.append(label + ": self relation requires explicit source-preserving custom editing, not auto-layout")
    checks.append(_check("relation_semantics", not bad_relations,
                         "typed relations need existing endpoints and explicit direction", bad_relations))
    checks.append(_check("relation_ids", not duplicate_values(relation_ids),
                         "relation IDs must be unique", duplicate_values(relation_ids)))

    data = spec.get("data_encoding") or []
    data_ids = [d.get("id") for d in data]
    bad_data = []
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for item in data:
        did = item.get("id")
        if item.get("entity") not in id_set:
            bad_data.append("%s: unknown entity" % did)
        if item.get("channel") not in CHANNELS:
            bad_data.append("%s: invalid channel" % did)
        value = item.get("value")
        if value is None or isinstance(value, (dict, list, bool)):
            bad_data.append("%s: source string or real numeric value required" % did)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if not math.isfinite(float(value)) or not norm_text(item.get("unit")):
                bad_data.append("%s: finite numeric value and source unit required" % did)
        if item.get("channel") != "label" and not isinstance(value, (int, float)):
            bad_data.append("%s: visual magnitude channels require numeric values" % did)
        if not norm_text(item.get("metric")):
            bad_data.append("%s: metric required" % did)
        if item.get("palette") not in PALETTES:
            bad_data.append("%s: palette must be viridis/cividis/magma/okabe-ito" % did)
        group = str(item.get("group") or "%s|%s|%s" % (item.get("metric"), item.get("unit"), item.get("channel")))
        groups.setdefault(group, []).append(item)
        scale = item.get("scale") or {}
        if scale:
            if not all(isinstance(scale.get(k), (int, float)) and not isinstance(scale.get(k), bool)
                       for k in ("domain_min", "domain_max")) or scale.get("domain_max") <= scale.get("domain_min"):
                bad_data.append("%s: scale needs numeric domain_max > domain_min" % did)
            elif isinstance(value, (int, float)) and not scale["domain_min"] <= value <= scale["domain_max"]:
                bad_data.append("%s: value lies outside declared scale domain" % did)
    for group, items in groups.items():
        signatures = {(x.get("channel"), x.get("metric"), x.get("unit"), x.get("palette")) for x in items}
        if len(signatures) != 1:
            bad_data.append("%s: one group cannot mix channels, metrics, units or palettes" % group)
    channel_targets = [(d.get("entity"), d.get("channel")) for d in data if d.get("channel") != "label"]
    for target in duplicate_values(channel_targets):
        bad_data.append("%s: duplicate entity/channel encoding would be visually ambiguous" % (target,))
    by_entity_channels: Dict[str, set] = {}
    for item in data:
        by_entity_channels.setdefault(str(item.get("entity")), set()).add(item.get("channel"))
    for entity_id, channels in by_entity_channels.items():
        if "color" in channels and "brightness" in channels:
            bad_data.append("%s: color and brightness cannot both control the same entity fill" % entity_id)
    if sum(1 for items in groups.values() if items[0].get("channel") in ("color", "brightness")) > 2:
        bad_data.append("at most two color/brightness groups fit the single-page legend; split or simplify the figure")
    checks.append(_check("data_encoding", not bad_data and not duplicate_values(data_ids),
                         "encodings require unique IDs, entity/channel/metric/value/unit and coherent groups",
                         bad_data + duplicate_values(data_ids)))
    data_id_set = set(data_ids)
    bad_finding_data = ["%s:%s" % (f.get("id"), d) for f in findings for d in f.get("data_ids") or []
                        if d not in data_id_set]
    checks.append(_check("finding_data_links", not bad_finding_data,
                         "finding.data_ids must reference declared data encodings", bad_finding_data))
    value_problems = _validate_data_values(spec, binder)
    checks.append(_check("data_value_binding", not value_problems,
                         "each displayed value and unit must occur in its own verified quote", value_problems))
    used_types = {r.get("type") for r in relations if r.get("type") in REL_SPEC}
    declared_types = {x.get("type") for x in spec.get("legend") or []}
    checks.append(_check("legend_consistency", not declared_types or used_types <= declared_types,
                         "renderer auto-generates used relation/data legends; optional declaration must cover relations",
                         sorted(used_types - declared_types) if declared_types else []))
    layout = spec.get("layout") or {}
    layout_problems = []
    for key, default in (("width", 16), ("height", 9), ("dpi", 300)):
        value = layout.get(key, default)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            layout_problems.append("%s must be positive numeric" % key)
    if isinstance(layout.get("dpi", 300), (int, float)) and not 72 <= layout.get("dpi", 300) <= 600:
        layout_problems.append("dpi must be between 72 and 600")
    positions = layout.get("positions") or {}
    if not isinstance(positions, dict):
        layout_problems.append("layout.positions must be an object")
    else:
        for eid, pos in positions.items():
            if eid not in id_set or not isinstance(pos, dict):
                layout_problems.append("%s: position target is not a declared entity" % eid)
            elif not all(isinstance(pos.get(k), (int, float)) and math.isfinite(pos[k]) for k in ("x", "y")):
                layout_problems.append("%s: position needs finite panel-normalized x/y" % eid)
            elif not all(0 <= float(pos[k]) <= 1 for k in ("x", "y")):
                layout_problems.append("%s: panel-normalized x/y must be within 0..1" % eid)
    checks.append(_check("layout_declaration", not layout_problems,
                         "positive canvas/dpi and valid optional entity positions", layout_problems))
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in checks),
            "checks": checks, "source_states": source_states,
            "scientific_correctness": "not assessed; native model/source comparison remains required"}


def build_mapping(spec: Dict[str, Any], binder: SourceBinder) -> Dict[str, Any]:
    if not binder.results:
        binder.verify_all()
    mapping: Dict[str, Any] = {
        "schema_version": SCHEMA, "step": "map", "spec_sha256": canonical_hash(spec),
        "sources": [binder.results[k] for k in sorted(binder.results)],
        "source_summary": binder.verify_all(),
        "scientific_review": "Source matching supports audit but does not prove central-message selection, relation direction or scientific correctness.",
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
        for key in ("research_question", "central_message"):
            if isinstance(spec.get(key), dict):
                mapping[key] = {**copy.deepcopy(spec[key]), "source_bindings": binder.bindings_for(spec[key])}
        return mapping
    for key in ("research_question", "central_message"):
        value = spec.get(key) or {}
        mapping[key] = {**copy.deepcopy(value), "source_bindings": binder.bindings_for(value)}
    mapping["narrative"] = []
    for panel in sorted(spec.get("panels") or [], key=lambda p: p.get("order", 0)):
        mapping["narrative"].append({
            **{k: panel.get(k) for k in ("id", "role", "order", "title", "text", "supported_by")},
            "source_bindings": binder.bindings_for(panel),
            "entities": [{**copy.deepcopy(e), "source_bindings": binder.bindings_for(e)}
                         for e in panel.get("entities") or []],
            "relations": [{**copy.deepcopy(r), "source_bindings": binder.bindings_for(r)}
                          for r in panel.get("relations") or []],
            "findings": [{**copy.deepcopy(f), "source_bindings": binder.bindings_for(f)}
                         for f in panel.get("findings") or []],
        })
    mapping["relations"] = [{**copy.deepcopy(r), "source_bindings": binder.bindings_for(r)}
                            for r in spec.get("relations") or []]
    mapping["data_encoding"] = [{**copy.deepcopy(d), "source_bindings": binder.bindings_for(d)}
                                 for d in spec.get("data_encoding") or []]
    mapping["legend"] = [{**copy.deepcopy(x), "source_bindings": binder.bindings_for(x)}
                          for x in spec.get("legend") or []]
    return mapping


# ---------------------------------------------------------------------------
# Deterministic narrative layout and generated figures
# ---------------------------------------------------------------------------

def weighted_len(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def wrap_text(text: Any, max_units: int, max_lines: Optional[int] = None) -> Tuple[str, List[str], bool]:
    """Whitespace-aware deterministic wrapping; never silently ellipsizes overflow."""
    raw = str(text or "")
    paragraphs = raw.splitlines() or [""]
    lines: List[str] = []
    for paragraph in paragraphs:
        if not paragraph:
            lines.append("")
            continue
        current = ""
        for char in paragraph:
            candidate = current + char
            if current and weighted_len(candidate) > max_units:
                split = current.rfind(" ")
                if split >= max(4, int(len(current) * 0.45)):
                    lines.append(current[:split].rstrip())
                    current = current[split + 1:].lstrip() + char
                else:
                    lines.append(current.rstrip())
                    current = char.lstrip() if char == " " else char
            else:
                current = candidate
        if current or not lines:
            lines.append(current.rstrip())
    overflow = max_lines is not None and len(lines) > max_lines
    return "\n".join(lines), lines, overflow


def source_suffix(item: Dict[str, Any], enabled: bool = True) -> str:
    return " [" + ",".join(source_refs(item)) + "]" if enabled and source_refs(item) else ""


def choose_font(texts: Iterable[str], requested: Optional[str]) -> Dict[str, Any]:
    import matplotlib.font_manager as fm
    from matplotlib import ft2font
    characters = {c for text in texts for c in str(text) if not c.isspace()}
    candidates = ([requested] if requested else []) + [
        "Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC", "WenQuanYi Zen Hei",
        "Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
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


def data_groups(spec: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for item in spec.get("data_encoding") or []:
        group = str(item.get("group") or "%s|%s|%s" % (item.get("metric"), item.get("unit"), item.get("channel")))
        groups.setdefault(group, []).append(item)
    return groups


def data_for_entity(spec: Dict[str, Any], entity_id: str, channel: Optional[str] = None) -> List[Dict[str, Any]]:
    return [d for d in spec.get("data_encoding") or []
            if d.get("entity") == entity_id and (channel is None or d.get("channel") == channel)]


def data_label(items: Sequence[Dict[str, Any]]) -> str:
    chunks = []
    for item in items:
        value = str(item.get("value", ""))
        if item.get("unit"):
            value += " " + str(item["unit"])
        chunks.append("%s: %s" % (item.get("metric", "value"), value))
    return "; ".join(chunks)


def normalized_value(item: Dict[str, Any], group: Sequence[Dict[str, Any]]) -> Tuple[float, bool]:
    value = float(item["value"])
    scale = item.get("scale") or {}
    if scale:
        lo, hi = float(scale["domain_min"]), float(scale["domain_max"])
    else:
        values = [float(x["value"]) for x in group]
        lo, hi = min(values), max(values)
    fraction = 0.5 if hi == lo else (value - lo) / (hi - lo)
    return max(0.0, min(1.0, fraction)), not 0.0 <= fraction <= 1.0


def _okabe_ito(fraction: float) -> Any:
    # Ordered blue→orange→green sequence; not a categorical rainbow.
    import matplotlib.colors as mcolors
    cmap = mcolors.LinearSegmentedColormap.from_list("okabe-ito-safe", ["#56B4E9", "#F0E442", "#E69F00", "#009E73"])
    return cmap(fraction)


def layer_svg(path: Path) -> None:
    """Add stable semantic layer containers without converting text to paths."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(str(path), parser=parser)
    root = tree.getroot()
    axes = next((e for e in root.iter() if e.attrib.get("id") == "axes_1"), None)
    if axes is None:
        return
    prefixes = ("panel", "panel-text", "entity", "entity-label", "relation", "relation-label",
                "finding", "central", "title", "legend", "data", "question")
    layers: Dict[str, ET.Element] = {}
    for child in list(axes):
        gid = child.attrib.get("id", "")
        prefix = gid.split("--", 1)[0]
        if prefix not in prefixes:
            continue
        layer_name = "layer-" + prefix
        if layer_name not in layers:
            layer = ET.Element("{%s}g" % SVG_NS, {"id": layer_name})
            layers[layer_name] = layer
            axes.append(layer)
        axes.remove(child)
        layers[layer_name].append(child)
    ET.register_namespace("", SVG_NS)
    tree.write(str(path), encoding="utf-8", xml_declaration=True)


def render_generated(spec: Dict[str, Any], out_prefix: Path) -> Dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    matplotlib.rcParams["svg.hashsalt"] = "abstract-workbench-3"
    import matplotlib.pyplot as plt
    import matplotlib.colors as mcolors
    from matplotlib.font_manager import FontProperties
    from matplotlib.patches import Circle, Ellipse, FancyArrowPatch, FancyBboxPatch, Rectangle

    layout = spec.get("layout") or {}
    W, H, dpi = float(layout.get("width", 16)), float(layout.get("height", 9)), int(layout.get("dpi", 300))
    auto_expand = layout.get("auto_expand", True)
    style = spec.get("style") or {}
    show_sources = style.get("show_source_tags", True)
    panels = sorted(spec.get("panels") or [], key=lambda p: p.get("order", 0))
    entities = all_entities(spec)
    relations = all_relations(spec)
    groups = data_groups(spec)
    central = spec.get("central_message") or {}
    question = spec.get("research_question") or {}
    texts = [spec.get("title", ""), central.get("text", ""), question.get("text", "")]
    texts += [p.get("title", "") + p.get("text", "") for p in panels]
    texts += [e.get("label", "") for e in entities]
    texts += [f.get("text", "") for f in all_findings(spec)]
    texts += [data_label([d]) for d in spec.get("data_encoding") or []]
    texts += [v["label"] for v in REL_SPEC.values()]
    font = choose_font(texts, style.get("font_family"))
    fp = FontProperties(fname=font["path"])

    margin = 0.42
    gap = 0.38
    panel_w = (W - 2 * margin - gap * 3) / 4
    central_text = central.get("text", "") + source_suffix(central, show_sources)
    central_units = max(30, int((W - 2.55) * 72 / (12.0 * 0.52)))
    central_wrapped, central_lines, central_overflow = wrap_text(central_text, central_units, 4)
    central_h = max(0.88, 0.38 + len(central_lines) * 0.29)
    legend_h = 0.58 if (relations or groups) else 0.22
    panel_bottom = 0.25 + legend_h + central_h + 0.27
    panel_top = H - 1.10
    panel_h = panel_top - panel_bottom

    # Precompute content heights so vertical expansion is based on real wrapped content,
    # not a fixed number of equally spaced nodes.
    content: Dict[str, Any] = {"panels": {}, "entity_boxes": {}, "finding_boxes": {}}
    max_required = 0.0
    for panel in panels:
        pid = panel["id"]
        statement = panel.get("text", "") + source_suffix(panel, show_sources)
        units = max(18, int((panel_w - 0.34) * 72 / (9.0 * 0.52)))
        swrapped, slines, _ = wrap_text(statement, units)
        entries = []
        for entity in panel.get("entities") or []:
            eid = entity["id"]
            labels = data_for_entity(spec, eid, "label")
            if style.get("show_data_values", True):
                # Keep source values visible for every visual channel. Length already
                # has a dedicated numeric label beside its bar, so do not duplicate it.
                labels = [d for d in data_for_entity(spec, eid) if d.get("channel") != "length"]
            extra = data_label(labels)
            label = entity.get("label", eid) + source_suffix(entity, show_sources)
            eunits = max(14, int((panel_w - 0.66) * 72 / (8.5 * 0.52)))
            wrapped, lines, _ = wrap_text(label, eunits)
            extra_lines: List[str] = []
            extra_wrapped = ""
            if extra:
                extra_refs = sorted({ref for d in labels for ref in source_refs(d)})
                extra_suffix = " [" + ",".join(extra_refs) + "]" if show_sources and extra_refs else ""
                extra_wrapped, extra_lines, _ = wrap_text(extra + extra_suffix, eunits)
            has_bar = bool(data_for_entity(spec, eid, "length"))
            height = max(0.72, 0.27 + (len(lines) + len(extra_lines)) * 0.205 + (0.28 if has_bar else 0.0))
            entries.append({"entity": entity, "height": height, "label": wrapped, "extra": extra_wrapped,
                            "line_count": len(lines) + len(extra_lines), "has_bar": has_bar})
        finding_entries = []
        for finding in panel.get("findings") or []:
            funits = max(16, int((panel_w - 0.44) * 72 / (8.5 * 0.52)))
            fw, flines, _ = wrap_text(finding.get("text", "") + source_suffix(finding, show_sources), funits)
            height = max(0.68, 0.30 + len(flines) * 0.21)
            finding_entries.append({"finding": finding, "height": height, "label": fw})
        q_lines: List[str] = []
        q_wrapped = ""
        if panel.get("role") == "inputs":
            q_wrapped, q_lines, _ = wrap_text("Question: " + question.get("text", "") + source_suffix(question, show_sources), units)
        support_lines = 0
        if panel.get("role") == "conclusion" and panel.get("supported_by"):
            support_lines = 1
        required = (0.58 + len(q_lines) * 0.22 + (0.20 if q_lines else 0.0) + len(slines) * 0.22 + 0.25 +
                    sum(e["height"] for e in entries) + 0.27 * max(0, len(entries) - 1) +
                    sum(f["height"] for f in finding_entries) + 0.24 * len(finding_entries) +
                    support_lines * 0.23 + 0.25)
        content["panels"][pid] = {"statement": swrapped, "statement_lines": len(slines),
                                  "question": q_wrapped, "question_lines": len(q_lines),
                                  "entities": entries, "findings": finding_entries, "required": required}
        max_required = max(max_required, required)
    if auto_expand and panel_h < max_required:
        H = min(20.0, H + (max_required - panel_h) + 0.20)
        panel_top = H - 1.10
        panel_h = panel_top - panel_bottom
    if panel_h <= 0:
        raise ValueError("canvas has no room for narrative panels")

    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor="white")
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
    ax.set_facecolor("white")
    report: Dict[str, Any] = {
        "schema_version": SCHEMA, "step": "render", "mode": "generate",
        "canvas": {"width": W, "height": H, "dpi": dpi, "panel_width": panel_w,
                   "panel_height": panel_h, "panel_bottom": panel_bottom, "panel_top": panel_top,
                   "positions": {}, "panel_bounds": {}, "entity_boxes": {}, "finding_boxes": {}},
        "font": font, "files": {ext: str(out_prefix) + "." + ext for ext in ("svg", "png", "pdf")},
        "exports": {}, "skipped_relations": [], "clipped_data": [], "content_overflow": [],
        "central_message_lines": len(central_lines), "min_font_size_pt": 7.5,
    }
    if central_overflow:
        report["content_overflow"].append("central_message exceeds four lines")
    if panel_h + 0.02 < max_required:
        report["content_overflow"].append("panel content exceeds auto-expanded canvas; provide shorter text or explicit layout")

    ax.text(W / 2, H - 0.43, spec.get("title", "Graphical Abstract"), ha="center", va="center",
            fontsize=16, fontproperties=fp, fontweight="bold", color="#263238", gid="title--main")
    role_colors = {"inputs": "#e3f2fd", "methods": "#e8f5e9", "results": "#fff3e0", "conclusion": "#f3e5f5"}
    role_edge = {"inputs": "#1565c0", "methods": "#2e7d32", "results": "#e65100", "conclusion": "#6a1b9a"}
    positions: Dict[str, Tuple[float, float]] = {}
    entity_boxes: Dict[str, List[float]] = {}
    finding_boxes: Dict[str, List[float]] = {}
    panel_origins: Dict[str, Tuple[float, float, float, float]] = {}

    for index, panel in enumerate(panels):
        pid = panel["id"]
        x0 = margin + index * (panel_w + gap)
        y0, ph = panel_bottom, panel_h
        panel_origins[pid] = (x0, y0, panel_w, ph)
        report["canvas"]["panel_bounds"][pid] = [x0, y0, x0 + panel_w, y0 + ph]
        role = panel.get("role")
        ax.add_patch(FancyBboxPatch((x0, y0), panel_w, ph, boxstyle="round,pad=0.018",
                                    fc=role_colors.get(role, "#eceff1"), ec=role_edge.get(role, "#455a64"),
                                    lw=1.4, alpha=0.97, zorder=0, gid="panel--%s" % pid))
        ax.text(x0 + 0.16, y0 + ph - 0.27, "%d  %s" % (panel.get("order"), panel.get("title") or role),
                ha="left", va="center", fontsize=11, fontproperties=fp, fontweight="bold",
                color=role_edge.get(role, "#263238"), gid="panel-text--%s-title" % pid)
        pc = content["panels"][pid]
        cursor = y0 + ph - 0.58
        if pc["question"]:
            qheight = len(pc["question"].splitlines()) * 0.22 + 0.16
            ax.add_patch(FancyBboxPatch((x0 + 0.13, cursor - qheight), panel_w - 0.26, qheight,
                                        boxstyle="round,pad=0.012", fc="white", ec="#64b5f6", lw=0.9,
                                        zorder=2, gid="question--%s" % pid))
            ax.text(x0 + 0.23, cursor - 0.10, pc["question"], ha="left", va="top", fontsize=9,
                    fontproperties=fp, color="#0d47a1", zorder=3, gid="question--%s-text" % pid)
            cursor -= qheight + 0.13
        ax.text(x0 + 0.17, cursor, pc["statement"], ha="left", va="top", fontsize=9,
                fontproperties=fp, color="#37474f", zorder=3, gid="panel-text--%s-statement" % pid)
        cursor -= pc["statement_lines"] * 0.22 + 0.22
        explicit = (layout.get("positions") or {})
        default_centers = []
        for entry in pc["entities"]:
            height = entry["height"]
            cy = cursor - height / 2
            default_centers.append((entry["entity"]["id"], x0 + panel_w / 2, cy, height))
            cursor -= height + 0.27
        for eid, cx, cy, height in default_centers:
            if eid in explicit:
                pos = explicit[eid]
                cx = x0 + 0.22 + float(pos["x"]) * (panel_w - 0.44)
                cy = y0 + 0.30 + float(pos["y"]) * max(0.2, cursor - y0 - 0.30)
            positions[eid] = (cx, cy)
            width = panel_w - 0.42
            entity_boxes[eid] = [cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2]
        for finding_entry in pc["findings"]:
            finding = finding_entry["finding"]
            height = finding_entry["height"]
            top = cursor
            box = [x0 + 0.14, top - height, x0 + panel_w - 0.14, top]
            finding_boxes[finding["id"]] = box
            ax.add_patch(FancyBboxPatch((box[0], box[1]), box[2] - box[0], height,
                                        boxstyle="round,pad=0.012", fc="#fffde7", ec="#f9a825", lw=1.0,
                                        zorder=2, gid="finding--%s" % finding["id"]))
            ax.text(box[0] + 0.12, box[3] - 0.12, finding_entry["label"], ha="left", va="top",
                    fontsize=8.5, fontproperties=fp, color="#4e342e", zorder=3,
                    gid="finding--%s-text" % finding["id"])
            cursor = box[1] - 0.24
        if panel.get("role") == "conclusion" and panel.get("supported_by"):
            ax.text(x0 + panel_w / 2, y0 + 0.18, "Evidence: " + ", ".join(panel["supported_by"]),
                    ha="center", va="center", fontsize=7.5, fontproperties=fp, color="#6a1b9a",
                    gid="panel-text--%s-evidence" % pid)
        if index < 3:
            start = (x0 + panel_w + 0.055, y0 + ph * 0.53)
            end = (x0 + panel_w + gap - 0.055, y0 + ph * 0.53)
            ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=19, lw=2.2,
                                         color="#607d8b", zorder=1, gid="relation--narrative-%d" % index))

    report["canvas"]["positions"] = positions
    report["canvas"]["entity_boxes"] = entity_boxes
    report["canvas"]["finding_boxes"] = finding_boxes

    # Relations are drawn after default geometry is known, but behind entity cards.
    pair_counts: Dict[Tuple[str, str], int] = {}
    for relation in relations:
        rid = relation.get("id")
        a, b = relation.get("from"), relation.get("to")
        if a not in entity_boxes or b not in entity_boxes:
            report["skipped_relations"].append({"id": rid, "reason": "unknown endpoint"}); continue
        rs = REL_SPEC.get(relation.get("type"))
        direction = relation.get("direction")
        if rs is None or direction not in DIRECTIONS:
            report["skipped_relations"].append({"id": rid, "reason": "invalid type/direction"}); continue
        if direction == "backward":
            a, b = b, a
        ba, bb = entity_boxes[a], entity_boxes[b]
        ca = ((ba[0] + ba[2]) / 2, (ba[1] + ba[3]) / 2)
        cb = ((bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2)
        dx, dy = cb[0] - ca[0], cb[1] - ca[1]
        if abs(dx) >= abs(dy):
            p0 = (ba[2] if dx >= 0 else ba[0], ca[1]); p1 = (bb[0] if dx >= 0 else bb[2], cb[1])
        else:
            p0 = (ca[0], ba[1] if dy < 0 else ba[3]); p1 = (cb[0], bb[3] if dy < 0 else bb[1])
        arrow = rs["arrow"]
        if direction == "bidirectional" and arrow != "-":
            arrow = "<|-|>"
        if direction == "none":
            arrow = "-"
        pair = (a, b); pair_counts[pair] = pair_counts.get(pair, 0) + 1
        rad = 0.12 * (pair_counts[pair] - 1)
        if p1[0] < p0[0] or a.split("_")[0] != b.split("_")[0] and abs(dx) > panel_w:
            rad += 0.08
        ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle=arrow, mutation_scale=13, lw=1.35,
                                     color=rs["color"], connectionstyle="arc3,rad=%s" % rad,
                                     shrinkA=1.0, shrinkB=1.0, zorder=1, gid="relation--%s" % rid))

    # Entity cards and explicit data glyphs.
    for panel in panels:
        for entry in content["panels"][panel["id"]]["entities"]:
            entity = entry["entity"]; eid = entity["id"]
            if eid not in entity_boxes:
                continue
            box = entity_boxes[eid]
            cx, cy = positions[eid]; width, height = box[2] - box[0], box[3] - box[1]
            face = "#f8fafc"
            color_items = data_for_entity(spec, eid, "color")
            brightness_items = data_for_entity(spec, eid, "brightness")
            for item in color_items:
                group = groups[str(item.get("group") or "%s|%s|%s" % (item.get("metric"), item.get("unit"), item.get("channel")))]
                fraction, clipped = normalized_value(item, group)
                if clipped:
                    report["clipped_data"].append(item.get("id"))
                if item.get("palette") == "okabe-ito":
                    face = _okabe_ito(fraction)
                else:
                    face = plt.get_cmap(item.get("palette", "viridis"))(fraction)
            if brightness_items:
                item = brightness_items[0]
                group = groups[str(item.get("group") or "%s|%s|%s" % (item.get("metric"), item.get("unit"), item.get("channel")))]
                fraction, _ = normalized_value(item, group)
                face = mcolors.to_rgba("#1565c0", 0.18 + 0.75 * fraction)
            shape = entity.get("kind")
            if shape in ("molecule", "gene", "protein", "cell"):
                patch = Ellipse((cx, cy), width, height, fc=face, ec="#37474f", lw=1.1,
                                zorder=3, gid="entity--%s" % eid)
            else:
                patch = FancyBboxPatch((box[0], box[1]), width, height, boxstyle="round,pad=0.018",
                                       fc=face, ec="#37474f", lw=1.1, zorder=3, gid="entity--%s" % eid)
            ax.add_patch(patch)
            area_items = data_for_entity(spec, eid, "area")
            if area_items:
                item = area_items[0]
                group = groups[str(item.get("group") or "%s|%s|%s" % (item.get("metric"), item.get("unit"), item.get("channel")))]
                fraction, _ = normalized_value(item, group)
                radius = 0.08 + 0.12 * math.sqrt(fraction)
                ax.add_patch(Circle((box[0] + 0.24, cy), radius, fc="#546e7a", ec="white", lw=0.7,
                                    zorder=4, gid="data--%s-area" % item["id"]))
            try:
                rgb = mcolors.to_rgb(face)
                luminance = 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
                text_color = "white" if luminance < 0.43 else "#212121"
            except Exception:
                text_color = "#212121"
            label = entry["label"] + (("\n" + entry["extra"]) if entry["extra"] else "")
            label_y = cy + (0.12 if entry["has_bar"] else 0)
            ax.text(cx + (0.12 if area_items else 0), label_y, label, ha="center", va="center",
                    fontsize=8.5, fontproperties=fp, color=text_color, zorder=5,
                    gid="entity-label--%s" % eid)
            for item in data_for_entity(spec, eid, "length"):
                group = groups[str(item.get("group") or "%s|%s|%s" % (item.get("metric"), item.get("unit"), item.get("channel")))]
                fraction, _ = normalized_value(item, group)
                x_start, full = box[0] + 0.20, width - 1.10
                y = box[1] + 0.12
                ax.add_patch(Rectangle((x_start, y), full, 0.10, fc="#eceff1", ec="none", zorder=4,
                                       gid="data--%s-track" % item["id"]))
                ax.add_patch(Rectangle((x_start, y), full * fraction, 0.10, fc="#00838f", ec="none", zorder=5,
                                       gid="data--%s-length" % item["id"]))
                ax.text(box[2] - 0.12, y + 0.05, "%s %s" % (item["value"], item.get("unit", "")),
                        ha="right", va="center", fontsize=7.5, fontproperties=fp, color="#004d40",
                        zorder=5, gid="data--%s-label" % item["id"])

    # Central message and compact, automatically generated legend.
    central_y = 0.25 + legend_h
    ax.add_patch(FancyBboxPatch((margin, central_y), W - 2 * margin, central_h,
                                boxstyle="round,pad=0.02", fc="#eceff1", ec="#37474f", lw=1.5,
                                zorder=2, gid="central--banner"))
    ax.text(margin + 0.20, central_y + central_h / 2, "CENTRAL\nMESSAGE", ha="left", va="center",
            fontsize=9, fontproperties=fp, fontweight="bold", color="#37474f", gid="central--label")
    ax.text(margin + 1.55, central_y + central_h / 2, central_wrapped, ha="left", va="center",
            fontsize=12, fontproperties=fp, fontweight="bold", color="#263238", zorder=3,
            gid="central--text")

    legend_y = 0.48
    x = margin
    used_types = [t for t in REL_SPEC if any(r.get("type") == t for r in relations)]
    if used_types:
        ax.text(x, legend_y, "Relations", fontsize=8, fontproperties=fp, fontweight="bold",
                va="center", color="#37474f", gid="legend--relations-heading")
        x += 0.86
        for rel_type in used_types:
            rs = REL_SPEC[rel_type]
            ax.plot([x, x + 0.34], [legend_y, legend_y], color=rs["color"], lw=1.5,
                    gid="legend--%s" % rel_type)
            ax.text(x + 0.40, legend_y, rs["label"], fontsize=8, fontproperties=fp, va="center",
                    color="#37474f", gid="legend--%s-label" % rel_type)
            x += 0.65 + 0.066 * weighted_len(rs["label"])
    color_groups = [(name, items) for name, items in groups.items() if items[0].get("channel") in ("color", "brightness")]
    for group_name, items in color_groups[:2]:
        first = items[0]
        x = max(x, W * (0.52 if len(color_groups) > 1 and group_name == color_groups[0][0] else 0.68))
        values = [float(v["value"]) for v in items]
        scale = first.get("scale") or {}
        lo = float(scale.get("domain_min", min(values))); hi = float(scale.get("domain_max", max(values)))
        bar_w = 1.25
        for step in range(32):
            fraction = step / 31
            color = _okabe_ito(fraction) if first.get("palette") == "okabe-ito" else plt.get_cmap(first.get("palette", "viridis"))(fraction)
            ax.add_patch(Rectangle((x + bar_w * step / 32, legend_y - 0.07), bar_w / 32 + 0.002, 0.14,
                                   fc=color, ec="none", gid="legend--%s-step%d" % (group_name, step)))
        domain_text = ("%g (single-value scale)" % lo) if hi == lo else ("%g–%g" % (lo, hi))
        group_prefix = "" if group_name == str(first.get("metric")) else group_name + ": "
        ax.text(x + bar_w + 0.10, legend_y, "%s%s (%s); %s" %
                (group_prefix, first.get("metric"), first.get("unit", ""), domain_text),
                fontsize=7.5, fontproperties=fp, va="center", color="#37474f", gid="legend--%s-data" % group_name)
    other_groups = [(name, items) for name, items in groups.items()
                    if items[0].get("channel") in ("length", "area", "label")]
    if other_groups:
        descriptions = []
        for group_name, items in other_groups:
            first = items[0]
            channel = first.get("channel")
            base = "%s: %s %s (%s)" % (group_name, channel, first.get("metric"), first.get("unit", ""))
            if channel in ("length", "area"):
                values = [float(v["value"]) for v in items]
                scale = first.get("scale") or {}
                lo = float(scale.get("domain_min", min(values))); hi = float(scale.get("domain_max", max(values)))
                base += ", normalized " + ("%g" % lo if lo == hi else "%g–%g" % (lo, hi))
            else:
                base += ", literal source value"
            descriptions.append(base)
        ax.text(W - margin, 0.18, "Data: " + "; ".join(descriptions),
                fontsize=7.5, fontproperties=fp, ha="right", va="center", color="#546e7a",
                gid="legend--channel-note")

    # Actual rendered text bounds and pairwise overlap checks. No shrinking below
    # the declared readable sizes is used to hide a failure.
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    figure_box = fig.bbox
    text_overflow, text_boxes = [], []
    for artist in ax.texts:
        box = artist.get_window_extent(renderer=renderer)
        gid = artist.get_gid() or "unlabelled"
        record = {"id": gid, "text": artist.get_text(), "bbox_px": [float(box.x0), float(box.y0), float(box.x1), float(box.y1)],
                  "fontsize_pt": float(artist.get_fontsize())}
        text_boxes.append(record)
        if box.x0 < -1 or box.y0 < -1 or box.x1 > figure_box.x1 + 1 or box.y1 > figure_box.y1 + 1:
            text_overflow.append(record)
    text_overlap = []
    for i, first in enumerate(text_boxes):
        a = first["bbox_px"]
        for second in text_boxes[i + 1:]:
            b = second["bbox_px"]
            ix = min(a[2], b[2]) - max(a[0], b[0]); iy = min(a[3], b[3]) - max(a[1], b[1])
            if ix > 1.5 and iy > 1.5:
                text_overlap.append({"a": first["id"], "b": second["id"], "intersection_px": [ix, iy]})
    label_overflow = []
    for eid, box in entity_boxes.items():
        matches = [t for t in text_boxes if t["id"] == "entity-label--%s" % eid]
        if not matches:
            continue
        tb = matches[0]["bbox_px"]
        p0 = ax.transData.transform((box[0] + 0.05, box[1] + 0.04)); p1 = ax.transData.transform((box[2] - 0.05, box[3] - 0.04))
        if tb[0] < p0[0] - 1 or tb[1] < p0[1] - 1 or tb[2] > p1[0] + 1 or tb[3] > p1[1] + 1:
            label_overflow.append(eid)
    report["text_boxes"] = text_boxes[:250]
    report["text_overflow"] = text_overflow[:50]
    report["text_overlap"] = text_overlap[:50]
    report["entity_label_overflow"] = sorted(label_overflow)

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
                    layer_svg(target)
                report["exports"][fmt] = {"attempted": True, "success": target.is_file() and target.stat().st_size > 0,
                                          "path": str(target), "seconds": round(time.monotonic() - started, 4)}
            except Exception as exc:
                report["exports"][fmt] = {"attempted": True, "success": False, "path": str(target),
                                          "error": "%s: %s" % (type(exc).__name__, exc),
                                          "seconds": round(time.monotonic() - started, 4)}
    finally:
        plt.close(fig)
    return report


def layout_validation(render_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    boxes = render_report.get("canvas", {}).get("entity_boxes", {})
    overlaps = []
    ids = sorted(boxes)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            aa, bb = boxes[a], boxes[b]
            ix = min(aa[2], bb[2]) - max(aa[0], bb[0]); iy = min(aa[3], bb[3]) - max(aa[1], bb[1])
            if ix > 0.01 and iy > 0.01:
                overlaps.append([a, b])
    small_text = [x["id"] for x in render_report.get("text_boxes", []) if x.get("fontsize_pt", 99) < 7.49]
    return [
        _check("content_fit", not render_report.get("content_overflow"),
               "all narrative content fits without silent truncation", render_report.get("content_overflow")),
        _check("entity_overlap", not overlaps, "entity boxes must not overlap", overlaps),
        _check("text_bounds", not render_report.get("text_overflow"),
               "measured text extents stay inside the actual canvas", render_report.get("text_overflow")),
        _check("text_overlap", not render_report.get("text_overlap"),
               "measured text bounding boxes must not overlap", render_report.get("text_overlap")),
        _check("entity_label_fit", not render_report.get("entity_label_overflow"),
               "entity labels fit their editable shapes", render_report.get("entity_label_overflow")),
        _check("readable_typography", not small_text,
               "all generated text is at least 7.5 pt; main narrative is larger", small_text),
        _check("rendered_relation_completeness", not render_report.get("skipped_relations"),
               "invalid/unrendered relations are explicit failures", render_report.get("skipped_relations")),
        _check("data_domain_completeness", not render_report.get("clipped_data"),
               "no source value is silently clipped by a visual scale", render_report.get("clipped_data")),
    ]


# ---------------------------------------------------------------------------
# Source-preserving edits of an actual supplied SVG
# ---------------------------------------------------------------------------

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
    result: Dict[str, ET.Element] = {}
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
    """Apply guarded operations in memory; failed atomic edits publish nothing."""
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
                change: Dict[str, Any] = {"id": oid, "op": kind, "target": target_id,
                                          "reason": op.get("reason"), "source_bindings": bindings}
                if kind == "set_text":
                    candidates = ([target] if local_tag(target) in ("text", "tspan") else
                                  [e for e in target.iter() if local_tag(e) in ("text", "tspan")])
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
            "unexpected_direct_node_changes": unexpected,
            "source_untouched": sha256_file(source_path) == report["source_sha256"],
            "pass": before_ids == after_ids and not unexpected and not report["errors"],
            "scope": "all non-target direct XML tags/attributes/text/tails preserved; serialization formatting may change",
        }
        if not report["preservation"]["pass"] and report["atomic"]:
            report["atomic_rollback"] = True
            report["applied_changes"] = []
            report["changes"] = []
            report["preservation"]["output_published"] = False
            return report
        output_svg.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(prefix=".abstract-edit-", suffix=".svg", dir=str(output_svg.parent))
        os.close(fd)
        try:
            working.write(temp_name, encoding="utf-8", xml_declaration=True)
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
        fd, temp_name = tempfile.mkstemp(prefix=".abstract-export-", suffix="." + fmt, dir=str(target.parent))
        os.close(fd); os.unlink(temp_name)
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
                    commands.append(("inkscape", [inkscape, str(svg_path), "--export-type=" + fmt,
                                                  "--export-filename=" + str(temp)]))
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
                            success = True; break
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


# ---------------------------------------------------------------------------
# Genuine export inspection (not existence-only checks)
# ---------------------------------------------------------------------------

def inspect_svg(path: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "svg", "path": str(path), "pass": False}
    try:
        root = parse_svg(path).getroot()
        texts = ["".join(e.itertext()).strip() for e in root.iter() if local_tag(e) == "text"]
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
            ew, eh = round(expected["width"] * expected["dpi"]), round(expected["height"] * expected["dpi"])
            result["expected_pixels"] = [ew, eh]
            expected_ok = abs(width - ew) <= 1 and abs(height - eh) <= 1
            actual_dpi = result.get("dpi")
            result["expected_dpi"] = expected["dpi"]
            result["dpi_as_declared"] = bool(
                isinstance(actual_dpi, (tuple, list)) and len(actual_dpi) >= 2 and
                all(abs(float(v) - float(expected["dpi"])) <= 0.05 for v in actual_dpi[:2]))
            expected_ok = expected_ok and result["dpi_as_declared"]
        result["dimensions_as_declared"] = expected_ok
        result["pass"] = bool(width > 1 and height > 1 and expected_ok and result.get("nonblank") is True)
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def inspect_pdf(path: Path, work_dir: Optional[Path] = None,
                expected: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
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
                result["font_note"] = "No PDF font resources; export may be raster/path-only, not editable PDF text."
        else:
            result["font_check_executed"] = False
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
        dimensions_ok = True
        if expected:
            dimensions_ok = False
            match = re.match(r"^([0-9.]+) x ([0-9.]+) pts", str(result.get("page_size", "")))
            if match:
                actual_w, actual_h = float(match.group(1)), float(match.group(2))
                expected_w, expected_h = float(expected["width"]) * 72, float(expected["height"]) * 72
                result["expected_page_points"] = [expected_w, expected_h]
                result["actual_page_points"] = [actual_w, actual_h]
                dimensions_ok = abs(actual_w - expected_w) <= 1 and abs(actual_h - expected_h) <= 1
        result["dimensions_as_declared"] = dimensions_ok
        fonts_ok = result.get("font_check_executed") is True and result.get("all_fonts_embedded") is not False
        preview_ok = result.get("pdf_preview_nonblank") is True if pdftoppm else False
        result["pass"] = bool(open_ok and dimensions_ok and fonts_ok and preview_ok)
        if not result["pass"]:
            result["warning"] = "PDF exists but full open/font/raster inspection did not pass; see individual checks."
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def check_exports(prefix: Path, render_report: Dict[str, Any], work_dir: Path, generated: bool) -> Dict[str, Any]:
    canvas = render_report.get("canvas") if generated else None
    result = {"svg": inspect_svg(Path(str(prefix) + ".svg")),
              "png": inspect_png(Path(str(prefix) + ".png"), canvas),
              "pdf": inspect_pdf(Path(str(prefix) + ".pdf"), work_dir, canvas)}
    result["pass"] = all(result[k].get("pass") is True for k in ("svg", "png", "pdf"))
    result["editable_text_pass"] = result["svg"].get("editable_text_present") is True
    if generated:
        font = render_report.get("font") or {}
        result["font_glyph_coverage_pass"] = not font.get("missing_glyphs")
        result["font_selected"] = font
        result["generated_pdf_fonts_embedded"] = result["pdf"].get("all_fonts_embedded") is True
        required_layers = {"layer-panel", "layer-entity", "layer-central", "layer-title"}
        result["required_layers_pass"] = required_layers <= set(result["svg"].get("layers") or [])
        result["pass"] = bool(result["pass"] and result["editable_text_pass"] and
                              result["font_glyph_coverage_pass"] and result["generated_pdf_fonts_embedded"] and
                              result["required_layers_pass"])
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
            "scope": "hash binding proves which bytes were reviewed, not that scientific judgement is correct"}


# ---------------------------------------------------------------------------
# Result contract and one-command pipeline
# ---------------------------------------------------------------------------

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
    names = ("abstract.svg", "abstract.png", "abstract.pdf", "abstract_spec.json", "mapping.json",
             "validate.json", "validation.json", "render_report.json", "export_checks.json",
             "source_manifest.json", "changes.json", "visual_review.json")
    return {name: str(out / name) if (out / name).is_file() else None for name in names}


def assemble_result(case: Dict[str, Any], spec: Dict[str, Any], status: str, out: Path,
                    sources: List[Dict[str, Any]], uncertainty: List[str], changes: List[str],
                    validation: Dict[str, Any], export_checks: Dict[str, Any], review: Dict[str, Any],
                    errors: List[Dict[str, Any]], started: float) -> Dict[str, Any]:
    artifacts = _artifacts(out)
    contract = case.get("output_contract") or case.get("outputContract") or {}
    uncertainties = list(dict.fromkeys(str(x) for x in uncertainty if str(x).strip()))
    base: Dict[str, Any] = {
        "case_id": case.get("case_id") or case.get("id"), "status": status,
        "main_result": artifacts.get("abstract.svg"), "editable_source": artifacts.get("abstract.svg"),
        "source_file": artifacts.get("abstract.svg"), "svg": artifacts.get("abstract.svg"),
        "png": artifacts.get("abstract.png"), "preview": artifacts.get("abstract.png"),
        "pdf": artifacts.get("abstract.pdf"),
        "export_files": {"png": artifacts.get("abstract.png"), "pdf": artifacts.get("abstract.pdf")},
        "exports": {"png": artifacts.get("abstract.png"), "pdf": artifacts.get("abstract.pdf")},
        "spec": artifacts.get("abstract_spec.json"),
        "abstract_spec": artifacts.get("abstract_spec.json"), "mapping": artifacts.get("mapping.json"),
        "evidence": artifacts.get("mapping.json"), "validation": validation,
        "validation_report": artifacts.get("validate.json") or artifacts.get("validation.json"),
        "render_report": artifacts.get("render_report.json"), "export_report": artifacts.get("export_checks.json"),
        "change_record": artifacts.get("changes.json"), "visual_review_record": artifacts.get("visual_review.json"),
        "artifacts": artifacts, "sources": sources, "evidence_sources": sources,
        "data_mapping": artifacts.get("mapping.json"), "modification_record": changes,
        "export_validation": export_checks,
        "source_summary": {state: sum(1 for x in sources if x.get("status") == state)
                           for state in ("verified", "unverified", "missing")},
        "uncertainty": uncertainties, "uncertainties": uncertainties,
        "changes": changes, "export_checks": export_checks, "visual_review": review,
        "validation_pass": bool(validation.get("pass")), "errors": errors,
        "central_message": copy.deepcopy(spec.get("central_message")),
        "research_question": copy.deepcopy(spec.get("research_question")),
        "human_confirmation": spec.get("human_confirmation", "not provided"),
        "scientific_judgement": {"performed_by": "native model / reviewer",
                                 "deterministic_scope": "source anchors, declared narrative/schema/data mapping, layout geometry, XML preservation and export inspection",
                                 "scientific_correctness_claimed_by_validation_or_export_pass": False},
    }
    result = dict(base)
    supplied = spec.get("contract_values") or spec.get("result_fields") or {}
    if not isinstance(supplied, dict):
        supplied = {}
    automatic, model_supplied, missing = [], [], []
    descriptors = dict(_contract_items(contract))
    for key, _ in _contract_items(contract):
        if key in base:
            result[key] = base[key]; automatic.append(key); continue
        if key in supplied:
            result[key] = supplied[key]; model_supplied.append(key); continue
        low = (key + " " + (descriptors[key] if isinstance(descriptors[key], str) else "")).lower()
        value, mapped = None, True
        if any(x in low for x in ("editable", "source_file", "源文件", "可编辑")) or ("svg" in low and "source" in low):
            value = artifacts.get("abstract.svg")
        elif "svg" in low:
            value = artifacts.get("abstract.svg")
        elif "png" in low or "preview" in low or "预览" in low:
            value = artifacts.get("abstract.png")
        elif "pdf" in low:
            value = artifacts.get("abstract.pdf")
        elif "mapping" in low or "evidence" in low or "数据映射" in low:
            value = artifacts.get("mapping.json")
        elif "export" in low or "导出" in low:
            value = export_checks
        elif "valid" in low or "audit" in low or "检查" in low:
            value = validation
        elif re.search(r"(^|_)spec($|_)", key.lower()) or "specification" in low:
            value = artifacts.get("abstract_spec.json")
        elif "change" in low or "history" in low or "修改" in low:
            value = changes
        elif "source" in low or "provenance" in low or "来源" in low:
            value = sources
        elif "uncertainty" in low or "uncertainties" in low or "limitation" in low or "不确定" in low:
            value = uncertainties
        elif "central" in low or "take_home" in low or "takeaway" in low or "主旨" in low:
            value = spec.get("central_message")
        elif "question" in low or "问题" in low:
            value = spec.get("research_question")
        elif "artifact" in low or "output" in low or "deliverable" in low or "交付" in low:
            value = artifacts
        else:
            mapped = False
        if mapped:
            result[key] = value; automatic.append(key)
        else:
            result[key] = None; missing.append(key)
    required = _contract_keys(contract)
    null_values = [k for k in required if k in result and result[k] is None]
    result["output_contract_fields"] = required
    result["output_contract_coverage"] = {"required_fields": required, "automatically_mapped": automatic,
                                          "model_supplied": model_supplied, "unmapped": missing,
                                          "null_values": null_values,
                                          "all_fields_present": all(k in result for k in required),
                                          "all_fields_meaningfully_populated": not missing and not null_values and bool(required)}
    result["run"] = {"schema_version": SCHEMA, "finished_utc": utc_now(),
                     "seconds": round(time.monotonic() - started, 4),
                     "tool": "abstract_workbench.py", "network_used": False}
    if missing:
        result["uncertainty"].append("Unmapped output_contract fields require explicit contract_values: " + ", ".join(missing))
        result["uncertainties"] = result["uncertainty"]
    if null_values:
        result["uncertainty"].append("Required output_contract fields have null values: " + ", ".join(null_values))
        result["uncertainties"] = result["uncertainty"]
    if not required:
        result["uncertainty"].append("Actual case.json has no output_contract fields; contract completeness cannot be demonstrated.")
        result["uncertainties"] = result["uncertainty"]
    return result


def input_manifest(root: Path) -> List[Dict[str, Any]]:
    records = []
    if not root.is_dir():
        return records
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            records.append({"path": str(path), "relative": str(path.relative_to(root)),
                            "bytes": path.stat().st_size, "sha256": sha256_file(path)})
        except OSError as exc:
            records.append({"path": str(path), "error": str(exc)})
    return records


def run_pipeline(spec: Dict[str, Any], case_path: str, out_dir: str, input_root: str = "/input",
                 work_dir: Optional[str] = None, visual_review_path: Optional[str] = None,
                 task_path: Optional[str] = None) -> Dict[str, Any]:
    """Run generation or actual-SVG editing while retaining honest partial artifacts."""
    started = time.monotonic()
    spec = normalise_spec(spec)
    out = Path(out_dir); work = Path(work_dir) if work_dir else out / "work"
    out.mkdir(parents=True, exist_ok=True); work.mkdir(parents=True, exist_ok=True)
    case: Dict[str, Any] = {}
    sources: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    uncertainty = [str(x) for x in spec.get("uncertainty") or []]
    changes: List[str] = []
    validation: Dict[str, Any] = {"pass": False, "checks": []}
    export_checks: Dict[str, Any] = {}
    review: Dict[str, Any] = {"pass": False, "status": "pending"}
    render_report: Dict[str, Any] = {"schema_version": SCHEMA, "exports": {}}
    try:
        loaded_case = read_json(Path(case_path))
        if not isinstance(loaded_case, dict):
            raise ValueError("case.json must contain an object")
        case = loaded_case
        if task_path:
            task = Path(task_path)
            task_bytes = task.read_bytes()
            write_json(work / "task_snapshot.json", {"path": str(task), "sha256": sha256_bytes(task_bytes)})
        write_json(out / "abstract_spec.json", spec)
        # Prevent stale artifacts from a prior run being reported as current.
        for name in ("abstract.svg", "abstract.png", "abstract.pdf", "render_report.json",
                     "export_checks.json", "visual_review.json"):
            stale = out / name
            if stale.exists():
                stale.unlink()
        binder = SourceBinder(spec, Path(input_root))
        binder.verify_all()
        sources = [binder.results[k] for k in sorted(binder.results)]
        known_source_ids = {x.get("id") for x in sources}
        for _, item in _used_source_items(spec):
            for binding in binder.bindings_for(item):
                if binding.get("id") not in known_source_ids:
                    sources.append(binding); known_source_ids.add(binding.get("id"))
        validation = build_validate(spec, binder)
        mapping = build_mapping(spec, binder)
        write_json(out / "validate.json", validation)
        write_json(out / "mapping.json", mapping)
        write_json(out / "source_manifest.json", {"input_root": str(Path(input_root).resolve()),
                                                  "files": input_manifest(Path(input_root)),
                                                  "source_registry": sources,
                                                  "registry_errors": binder.registry_errors})
        prefix = out / "abstract"
        if spec.get("unjudgeable"):
            reason = spec.get("unjudgeable_reason") or "The model marked the actual material insufficient for a defensible graphical abstract."
            uncertainty.append(reason)
            changes.append("No figure generated; material marked unjudgeable.")
            status = "unjudgeable"
        else:
            is_edit = spec.get("mode") == "edit" or bool(spec.get("source_svg"))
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
                    # Only fatal narrative/identity errors stop rendering; source and export
                    # defects still leave an inspectable partial SVG when safe to draw.
                    fatal_names = {"narrative_panel_semantics", "entity_ids", "relation_ids"}
                    fatal = any(c["name"] in fatal_names and not c["pass"] for c in validation["checks"])
                    if not fatal:
                        render_report = render_generated(spec, prefix)
                        validation["checks"].extend(layout_validation(render_report))
                        changes.append("Generated a four-stage graphical abstract from the declared source-bound specification.")
                    else:
                        changes.append("Rendering stopped because narrative panel or entity identity validation failed.")
                write_json(out / "render_report.json", render_report)
                if (Path(str(prefix) + ".svg")).is_file():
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
                                          validation, export_checks, review, errors, started)
            complete = (validation.get("pass") and export_checks.get("pass") and review.get("pass")
                        and not errors and not missing_case and bool(_contract_keys(case.get("output_contract") or case.get("outputContract") or {}))
                        and not provisional["output_contract_coverage"]["unmapped"]
                        and not provisional["output_contract_coverage"]["null_values"])
            status = "success" if complete else ("partial" if (out / "abstract.svg").is_file() else "failed")
        change_record = {"schema_version": SCHEMA, "spec_sha256": canonical_hash(spec), "actual_changes": changes,
                         "edit_operations": render_report.get("applied_changes", []),
                         "source_preservation": render_report.get("preservation"),
                         "human_confirmation": spec.get("human_confirmation", "not provided")}
        write_json(out / "changes.json", change_record)
        result = assemble_result(case, spec, status, out, sources, uncertainty, changes,
                                 validation, export_checks, review, errors, started)
        write_json(out / "result.json", result)
        return {"schema_version": SCHEMA, "step": "run", "status": status, "result": str(out / "result.json"),
                "validation_pass": result["validation_pass"], "export_pass": bool(export_checks.get("pass")),
                "visual_review_pass": bool(review.get("pass")),
                "missing_contract_fields": result["output_contract_coverage"]["unmapped"], "errors": errors}
    except Exception as exc:
        errors.append({"stage": "pipeline", "type": type(exc).__name__, "message": str(exc)})
        uncertainty.append("Pipeline exception: %s: %s" % (type(exc).__name__, exc))
        status = "partial" if (out / "abstract.svg").is_file() else "failed"
        write_json(out / "changes.json", {"schema_version": SCHEMA, "actual_changes": changes, "errors": errors})
        result = assemble_result(case, spec, status, out, sources, uncertainty, changes,
                                 validation, export_checks, review, errors, started)
        write_json(out / "result.json", result)
        if os.environ.get("ABSTRACT_WORKBENCH_DEBUG"):
            traceback.print_exc()
        return {"schema_version": SCHEMA, "step": "run", "status": status, "result": str(out / "result.json"),
                "validation_pass": False, "export_pass": False, "visual_review_pass": False,
                "missing_contract_fields": result["output_contract_coverage"]["unmapped"], "errors": errors}


def _load_spec(path: str) -> Dict[str, Any]:
    spec = normalise_spec(read_json(Path(path)))
    if not isinstance(spec, dict):
        raise ValueError("specification must be a JSON object")
    return spec


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Source-bound editable scientific graphical-abstract workbench")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scaffold"); p.add_argument("--mode", choices=("generate", "edit"), default="generate"); p.add_argument("--out")
    p = sub.add_parser("render"); p.add_argument("spec"); p.add_argument("--out-prefix", default="abstract"); p.add_argument("--input-root", default="/input"); p.add_argument("--report")
    p = sub.add_parser("validate"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("map"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("edit"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="abstract"); p.add_argument("--report")
    p = sub.add_parser("check-exports"); p.add_argument("--prefix", default="abstract"); p.add_argument("--work-dir", default="."); p.add_argument("--generated", action="store_true"); p.add_argument("--out")
    p = sub.add_parser("run"); p.add_argument("--spec", default="/app/work/abstract_spec.json")
    p.add_argument("--case", default="/input/case.json"); p.add_argument("--task", default="/input/task.md")
    p.add_argument("--out-dir", default="/app/output"); p.add_argument("--input-root", default="/input")
    p.add_argument("--work-dir", default="/app/work"); p.add_argument("--visual-review")
    args = parser.parse_args(argv)
    started = time.monotonic()
    try:
        if args.cmd == "scaffold":
            payload: Any = build_scaffold(args.mode); code = 0
        elif args.cmd == "render":
            spec = _load_spec(args.spec)
            if spec.get("mode") == "edit":
                raise ValueError("render requires generate mode; use edit for supplied SVG")
            payload = render_generated(spec, Path(args.out_prefix)); code = 0
        elif args.cmd in ("validate", "map"):
            spec = _load_spec(args.spec); binder = SourceBinder(spec, Path(args.input_root))
            if args.cmd == "validate":
                payload = build_validate(spec, binder); code = 0 if payload["pass"] else 3
            else:
                binder.verify_all(); payload = build_mapping(spec, binder); code = 0
        elif args.cmd == "edit":
            spec = _load_spec(args.spec)
            if spec.get("mode") != "edit":
                raise ValueError("edit requires edit mode and actual source_svg")
            prefix = Path(args.out_prefix)
            payload = edit_svg(spec, SourceBinder(spec, Path(args.input_root)), Path(str(prefix) + ".svg"))
            if payload.get("success"):
                export_edited_svg(Path(str(prefix) + ".svg"), prefix, payload)
            code = 0 if payload.get("success") else 3
        elif args.cmd == "check-exports":
            payload = check_exports(Path(args.prefix), {"canvas": {}}, Path(args.work_dir), args.generated)
            code = 0 if payload.get("pass") else 3
        else:
            spec = _load_spec(args.spec)
            payload = run_pipeline(spec, args.case, args.out_dir, args.input_root, args.work_dir,
                                   args.visual_review, args.task)
            code = {"success": 0, "partial": 3, "unjudgeable": 4}.get(payload.get("status"), 2)
            print(json.dumps({"ok": code == 0, "status": payload.get("status"),
                              "result": str(Path(args.out_dir) / "result.json"), "exit_code": code}, ensure_ascii=False))
            return code
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        out = getattr(args, "out", None) or getattr(args, "report", None)
        if out:
            atomic_text(Path(out), text)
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
                                     {"pass": False, "status": "pending"}, [error], started)
            write_json(out / "result.json", result)
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
