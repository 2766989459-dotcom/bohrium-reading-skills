#!/usr/bin/env python3
"""Source-bound, editable experimental-setup and technical-route workbench.

The language model reads the scientific material and writes a setup_spec.json.
This program deliberately does NOT infer scientific entities or relations.  It
verifies verbatim source anchors, validates the declared topology/data mapping,
lays out and renders editable SVG + PNG + PDF, preserves existing SVG during
explicit edits, inspects the real exports, and emits a contract-complete result.

Primary case command:
  python3 setup_workbench.py run --case /input/case.json --task /input/task.md \
      --spec /app/work/setup_spec.json --input-root /input \
      --work-dir /app/work --out-dir /app/output

Other commands (scaffold/validate/map/render/edit/check-exports) are useful for
debugging.  No network access, hidden answer, benchmark score, or formal-case
result is embedded here.
"""

from __future__ import annotations

import argparse
import copy
import datetime as _datetime
import hashlib
import heapq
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

SCHEMA = "setup-workbench/2.0"
MODES = ("apparatus", "route", "edit")
# All default text/line colours meet WCAG 2.2's 4.5:1 normal-text
# threshold on white.  Line style remains a redundant encoding.
FLOW_SPEC = {
    "material": {"color": "#263238", "linestyle": "-", "label": "Material / 物料"},
    "energy": {"color": "#9a3400", "linestyle": "--", "label": "Energy / 能量"},
    "info": {"color": "#0d47a1", "linestyle": ":", "label": "Information / 信息"},
}
STEP_LINK_SPEC = {
    "sequence": {"color": "#263238", "linestyle": "-", "label": "Sequence / 顺序"},
    "branch": {"color": "#9a3400", "linestyle": "-", "label": "Branch / 分支"},
    "merge": {"color": "#6a1b9a", "linestyle": "-", "label": "Merge / 合流"},
    "recycle": {"color": "#1b5e20", "linestyle": "--", "label": "Recycle / 回流"},
    "waste": {"color": "#b71c1c", "linestyle": "--", "label": "Waste / 废弃"},
}
RANK_DIRECTIONS = ("LR", "RL", "TB", "BT")
SPLINE_MODES = ("spline", "polyline", "ortho", "curved", "true", "false")
TEXT_COLOR = "#111827"
DIRECTIONS = ("forward", "bidirectional")
SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
SVG_NS = "http://www.w3.org/2000/svg"


def utc_now() -> str:
    return _datetime.datetime.now(_datetime.timezone.utc).isoformat()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical_hash(value: Any) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(payload)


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


def relative_luminance(color: str) -> float:
    """WCAG sRGB relative luminance for a #RRGGBB colour."""
    if not isinstance(color, str) or not HEX_COLOR.match(color):
        raise ValueError("expected #RRGGBB colour, got %r" % color)
    channels = [int(color[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(foreground: str, background: str = "#ffffff") -> float:
    a, b = relative_luminance(foreground), relative_luminance(background)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def readable_text_color(background: str) -> str:
    """Choose dark or white text deterministically, preferring dark on ties."""
    candidates = (TEXT_COLOR, "#ffffff")
    return max(candidates, key=lambda c: (round(contrast_ratio(c, background), 12), c == TEXT_COLOR))


def source_refs(item: Dict[str, Any]) -> List[str]:
    value = item.get("source_ids", item.get("source"))
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
        return list(value)
    return []


def safe_input_path(root: Path, name: str) -> Path:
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
        if isinstance(current, list):
            current = current[int(token)]
        else:
            current = current[token]
    return current


def extract_pdf(path: Path) -> Tuple[List[str], str]:
    """Return page texts and the actual extractor name; never invent text."""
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
            text = proc.stdout.decode("utf-8", errors="replace")
            return text.split("\f"), "pdftotext"
        pypdf_error += "; pdftotext: " + proc.stderr.decode("utf-8", errors="replace")[:300]
    raise RuntimeError("PDF text extraction unavailable/failed: " + pypdf_error)


class SourceBinder:
    """Resolve registry entries to actual input bytes and exact quote matches."""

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
        for index, record in enumerate(records, 1):
            sid = str(record.get("id") or "S%d" % index)
            if sid in self.by_id:
                self.registry_errors.append("duplicate source id: %s" % sid)
                continue
            record["id"] = sid
            self.by_id[sid] = record

    def verify_all(self) -> Dict[str, Any]:
        for sid, record in self.by_id.items():
            self.results[sid] = self._verify(record)
        return {"sources": [self.results[k] for k in sorted(self.results)],
                "all_verified": (not self.registry_errors and bool(self.results)
                                 and all(x.get("verified") for x in self.results.values())),
                "registry_errors": list(self.registry_errors)}

    def _verify(self, record: Dict[str, Any]) -> Dict[str, Any]:
        sid = record["id"]
        out: Dict[str, Any] = {
            "id": sid, "file": record.get("file"), "quote": record.get("quote"),
            "page": record.get("page"), "locator": record.get("locator"),
            "json_pointer": record.get("json_pointer"), "verified": False,
        }
        try:
            path = safe_input_path(self.input_root, record.get("file"))
            digest = sha256_file(path)
            out["sha256"] = digest
            out["bytes"] = path.stat().st_size
            declared_version = record.get("version") or record.get("sha256")
            if declared_version and declared_version != digest:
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
                    if not isinstance(page, int) or page < 1 or page > len(pages):
                        raise ValueError("PDF page is outside the actual document")
                    text = pages[page - 1]
                else:
                    text = "\n".join(pages)
            else:
                raw = path.read_bytes()
                try:
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError:
                    text = raw.decode("utf-8", errors="strict")
                if suffix == ".json" and record.get("json_pointer"):
                    selected = json_pointer(json.loads(text), str(record["json_pointer"]))
                    text = selected if isinstance(selected, str) else json.dumps(selected, ensure_ascii=False)
            locator = record.get("locator") or {}
            lines = locator.get("lines") if isinstance(locator, dict) else None
            if lines is not None:
                if (not isinstance(lines, list) or len(lines) != 2 or
                        not all(isinstance(x, int) and x > 0 for x in lines)):
                    raise ValueError("locator.lines must be [start,end], one-based")
                actual_lines = text.splitlines()
                if lines[0] > lines[1] or lines[1] > len(actual_lines):
                    raise ValueError("line locator is outside the actual source")
                text = "\n".join(actual_lines[lines[0] - 1:lines[1]])
            if norm_text(quote) not in norm_text(text):
                out["match"] = "not_found"
                raise ValueError("verbatim quote not found in the selected actual source span")
            out["verified"] = True
            out["match"] = "normalized_whitespace_exact_substring"
            if pages is not None and record.get("page") is None:
                out["matched_pages"] = [i + 1 for i, page_text in enumerate(pages)
                                        if norm_text(quote) in norm_text(page_text)]
        except Exception as exc:
            out["error"] = "%s: %s" % (type(exc).__name__, exc)
        return out

    def bindings_for(self, item: Dict[str, Any]) -> List[Dict[str, Any]]:
        refs = source_refs(item)
        bindings = []
        for ref in refs:
            if ref in self.results:
                bindings.append(copy.deepcopy(self.results[ref]))
            else:
                bindings.append({"id": ref, "verified": False, "error": "source id is not registered"})
        return bindings


def normalise_spec(original: Dict[str, Any]) -> Dict[str, Any]:
    spec = copy.deepcopy(original)
    spec.setdefault("schema_version", SCHEMA)
    mode = spec.get("mode")
    for collection, prefix in (("links", "L"), ("step_links", "E"), ("milestones", "M"),
                               ("data_mappings", "D"), ("operations", "O")):
        values = spec.get(collection) or []
        if isinstance(values, list):
            for i, item in enumerate(values, 1):
                if isinstance(item, dict):
                    item.setdefault("id", "%s%d" % (prefix, i))
    if mode == "apparatus":
        for i, component in enumerate(spec.get("components") or [], 1):
            if isinstance(component, dict):
                component.setdefault("id", "C%d" % i)
    if mode == "route":
        for i, step in enumerate(spec.get("steps") or [], 1):
            if isinstance(step, dict):
                step.setdefault("id", "S%d" % i)
    return spec


def build_scaffold(mode: str = "apparatus") -> Dict[str, Any]:
    common: Dict[str, Any] = {
        "schema_version": SCHEMA,
        "mode": mode,
        "title": "<figure title; no invented scientific claim>",
        "sources": [{"id": "S1", "file": "<path relative to /input>",
                     "quote": "<verbatim source text>", "page": "<PDF page, optional>",
                     "locator": {"lines": "<[start,end], optional>"}}],
        "layout": {"width": 12.0, "height": 7.5, "dpi": 300, "auto_expand": True,
                   "rankdir": "LR", "splines": "ortho", "normalized": False,
                   "positions": {"<optional element id>": {"x": 2.0, "y": 3.0}}},
        "data_mappings": [{"id": "D1", "target": "<component/step/link id>",
                           "channel": "label|edge_label|node_color|stroke_width",
                           "name": "<display name>", "value": "<actual source value>",
                           "unit": "<actual unit, optional>", "source": "S1"}],
        "contract_values": {"<exact output_contract key>": "<case-specific value when automatic mapping is insufficient>"},
        "uncertainty": ["<missing/ambiguous/conflicting fact; separate tool failures>"],
        "human_confirmation": "not provided",
    }
    if mode == "apparatus":
        common.update({
            "components": [{"id": "pump1", "label": "<exact component name>", "kind": "pump",
                            "ports": [{"id": "in", "side": "left"}, {"id": "out", "side": "right"}],
                            "source": "S1"}],
            "links": [{"id": "L1", "from": "pump1", "to": "<other component>", "from_port": "out",
                       "to_port": "in", "flow": "material", "direction": "forward", "source": "S1"}],
        })
    elif mode == "route":
        common.update({
            "steps": [{"id": "step1", "label": "<exact step>", "order": 1,
                       "stage": "<phase>", "source": "S1"}],
            "step_links": [{"id": "E1", "from": "step1", "to": "<other step>",
                            "type": "sequence|branch|merge|recycle|waste", "source": "S1"}],
            "milestones": [{"id": "M1", "at": "step1", "label": "<source-bound milestone>", "source": "S1"}],
        })
    else:
        common = {
            "schema_version": SCHEMA, "mode": "edit", "source_svg": "<existing SVG under /input>",
            "sources": common["sources"], "atomic": True,
            "operations": [{"id": "O1", "op": "set_text", "target": "<existing XML id>",
                            "expected": "<old text>", "value": "<source-bound new text>", "source": "S1"}],
            "contract_values": common["contract_values"], "uncertainty": common["uncertainty"],
            "human_confirmation": "not provided",
        }
    return common


def check(name: str, passed: bool, detail: str, items: Optional[List[Any]] = None,
          severity: str = "error") -> Dict[str, Any]:
    return {"name": name, "pass": bool(passed), "severity": severity,
            "detail": detail, "items": (items or [])[:50]}


def duplicate_values(values: Sequence[Any]) -> List[Any]:
    seen = set()
    duplicates = []
    for value in values:
        marker = json.dumps(value, sort_keys=True, ensure_ascii=False) if isinstance(value, (dict, list)) else value
        if marker in seen and value not in duplicates:
            duplicates.append(value)
        seen.add(marker)
    return duplicates


def validate_spec(spec: Dict[str, Any], binder: SourceBinder) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    mode = spec.get("mode")
    if mode not in MODES:
        checks.append(check("mode", False, "unknown mode %r" % mode))
        return {"schema_version": SCHEMA, "pass": False, "checks": checks,
                "scientific_correctness": "not assessed by deterministic validation"}
    binder.verify_all()
    used_refs: List[str] = []
    collections = ["components", "links", "steps", "step_links", "milestones", "data_mappings", "operations"]
    for collection in collections:
        for item in spec.get(collection) or []:
            if isinstance(item, dict):
                used_refs.extend(source_refs(item))
                if collection == "components":
                    for port in item.get("ports") or []:
                        if isinstance(port, dict):
                            used_refs.extend(source_refs(port))
    missing_refs = sorted(set(used_refs) - set(binder.by_id))
    bad_sources = sorted(ref for ref in set(used_refs)
                         if ref in binder.results and not binder.results[ref].get("verified"))
    source_ok = bool(used_refs) and not missing_refs and not bad_sources and not binder.registry_errors
    checks.append(check("source_binding", source_ok,
                        "%d references; %d unregistered; %d unverified; %d registry errors" %
                        (len(used_refs), len(missing_refs), len(bad_sources), len(binder.registry_errors)),
                        missing_refs + bad_sources + binder.registry_errors))
    unsourced: List[str] = []
    for collection in collections:
        if mode == "edit" and collection != "operations":
            continue
        if mode == "apparatus" and collection not in ("components", "links", "data_mappings"):
            continue
        if mode == "route" and collection not in ("steps", "step_links", "milestones", "data_mappings"):
            continue
        for item in spec.get(collection) or []:
            if isinstance(item, dict) and not source_refs(item):
                unsourced.append("%s:%s" % (collection, item.get("id", "?")))
    checks.append(check("element_sources", not unsourced, "elements without a source reference", unsourced))

    if mode in ("apparatus", "route"):
        collection = "components" if mode == "apparatus" else "steps"
        nodes = spec.get(collection) or []
        ids = [n.get("id") for n in nodes if isinstance(n, dict)]
        id_set = set(ids)
        bad_ids = [x for x in ids if not isinstance(x, str) or not SAFE_ID.match(x)]
        duplicates = duplicate_values(ids)
        checks.append(check("node_ids", bool(nodes) and not bad_ids and not duplicates,
                            "%d nodes; ids must be unique safe strings" % len(nodes), bad_ids + duplicates))
        checks.append(check("node_labels", all(isinstance(n, dict) and norm_text(n.get("label", n.get("id"))) for n in nodes),
                            "every displayed node needs a non-empty label"))
        edge_collection = "links" if mode == "apparatus" else "step_links"
        edges = spec.get(edge_collection) or []
        edge_ids = [e.get("id") for e in edges if isinstance(e, dict)]
        checks.append(check("edge_ids", len(edge_ids) == len(edges) and not duplicate_values(edge_ids),
                            "edge ids must be unique", duplicate_values(edge_ids)))
        all_targets = id_set | set(edge_ids) | {m.get("id") for m in spec.get("milestones") or []}
    else:
        nodes, edges, id_set, all_targets = [], [], set(), set()

    if mode == "apparatus":
        components = spec.get("components") or []
        ports: Dict[str, set] = {}
        port_problems: List[str] = []
        for component in components:
            cid = component.get("id")
            values = component.get("ports") or []
            pids = [p if isinstance(p, str) else p.get("id") for p in values if isinstance(p, (str, dict))]
            ports[cid] = set(pids)
            if len(pids) != len(values) or duplicate_values(pids) or any(not isinstance(p, str) or not p for p in pids):
                port_problems.append("%s: missing/duplicate port ids" % cid)
            for p in values:
                if isinstance(p, dict) and p.get("side", "auto") not in ("auto", "left", "right", "top", "bottom"):
                    port_problems.append("%s.%s: invalid side" % (cid, p.get("id")))
        checks.append(check("port_definitions", not port_problems, "named, unique ports and valid sides", port_problems))
        bad_links: List[str] = []
        for link in spec.get("links") or []:
            label = link.get("id", "?")
            if link.get("from") not in id_set or link.get("to") not in id_set:
                bad_links.append("%s: unknown component" % label)
            elif link.get("from_port") not in ports.get(link.get("from"), set()) or link.get("to_port") not in ports.get(link.get("to"), set()):
                bad_links.append("%s: port mismatch %s.%s -> %s.%s" %
                                 (label, link.get("from"), link.get("from_port"), link.get("to"), link.get("to_port")))
            if link.get("flow") not in FLOW_SPEC:
                bad_links.append("%s: invalid flow" % label)
            if link.get("direction") not in DIRECTIONS:
                bad_links.append("%s: direction must be forward or bidirectional" % label)
        checks.append(check("port_to_port_links", not bad_links,
                            "%d declared links; invalid links are never silently accepted" % len(edges), bad_links))
        used = {x.get("flow") for x in edges if x.get("flow") in FLOW_SPEC}
        declared = {x.get("flow") for x in spec.get("legend") or []}
        checks.append(check("legend_consistency", not declared or used <= declared,
                            "renderer auto-generates used-flow legend; optional declared legend must cover it",
                            sorted(used - declared) if declared else []))
        checks.extend(topology_checks(nodes, edges, "apparatus"))
    elif mode == "route":
        steps = spec.get("steps") or []
        orders = [s.get("order") for s in steps]
        bad_orders = [s.get("id") for s in steps if not isinstance(s.get("order"), int) or s.get("order") <= 0]
        checks.append(check("step_order", not bad_orders and not duplicate_values(orders),
                            "positive unique source-aligned order required", bad_orders + duplicate_values(orders)))
        by_order = {s.get("id"): s.get("order") for s in steps}
        bad_edges: List[str] = []
        for edge in edges:
            if edge.get("from") not in id_set or edge.get("to") not in id_set:
                bad_edges.append("%s: unknown step" % edge.get("id"))
                continue
            if edge.get("type") not in STEP_LINK_SPEC:
                bad_edges.append("%s: invalid edge type" % edge.get("id"))
                continue
            a, b = by_order.get(edge.get("from")), by_order.get(edge.get("to"))
            if isinstance(a, int) and isinstance(b, int):
                if edge.get("type") in ("sequence", "branch", "merge", "waste") and b <= a:
                    bad_edges.append("%s: %s must advance source order" % (edge.get("id"), edge.get("type")))
                if edge.get("type") == "recycle" and b >= a:
                    bad_edges.append("%s: recycle must point back in source order" % edge.get("id"))
        checks.append(check("route_edge_validity", not bad_edges,
                            "typed edges, existing endpoints and order direction", bad_edges))
        bad_ms = [m.get("id") for m in spec.get("milestones") or [] if m.get("at") not in id_set]
        checks.append(check("milestones", not bad_ms, "milestones reference existing steps", bad_ms))
        used = {x.get("type") for x in edges if x.get("type") in STEP_LINK_SPEC}
        declared = {x.get("type") for x in spec.get("legend") or []}
        checks.append(check("legend_consistency", not declared or used <= declared,
                            "renderer auto-generates used-edge legend", sorted(used - declared) if declared else []))
        checks.extend(topology_checks(steps, edges, "route"))
    elif mode == "edit":
        operations = spec.get("operations") or []
        allowed = ("set_text", "set_attribute", "set_style", "move")
        problems = []
        for op in operations:
            if op.get("op") not in allowed:
                problems.append("%s: unsupported op" % op.get("id"))
            if not op.get("target"):
                problems.append("%s: target required" % op.get("id"))
        checks.append(check("edit_operations", bool(operations) and not problems,
                            "explicit id-targeted, source-bound edits only", problems))
        try:
            safe_input_path(binder.input_root, spec.get("source_svg"))
            source_ok = True
        except Exception as exc:
            source_ok = False
            problems.append(str(exc))
        checks.append(check("edit_source", source_ok, "existing SVG must be inside the actual input root", problems))

    data_problems = validate_data_mappings(spec, all_targets)
    checks.append(check("data_mapping", not data_problems,
                        "targets/channels/values are explicit; displayed values stay source-bound", data_problems))
    value_problems = validate_data_values(spec, binder)
    checks.append(check("data_value_binding", not value_problems,
                        "each displayed value and unit must occur in its own verified source quote", value_problems))
    layout_problems = validate_layout_decl(spec)
    checks.append(check("layout_declaration", not layout_problems,
                        "positive canvas/dpi and finite explicit positions", layout_problems))
    error_count = sum(1 for c in checks if not c["pass"] and c["severity"] == "error")
    return {"schema_version": SCHEMA, "pass": error_count == 0, "error_count": error_count,
            "checks": checks, "sources": [binder.results[k] for k in sorted(binder.results)],
            "scientific_correctness": "not assessed; native model/source comparison remains required"}


def topology_checks(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], mode: str) -> List[Dict[str, Any]]:
    isolated = []
    connected = set()
    for edge in edges:
        connected.add(edge.get("from")); connected.add(edge.get("to"))
    for node in nodes:
        if node.get("id") not in connected and len(nodes) > 1:
            isolated.append(node.get("id"))
    forward = []
    for edge in edges:
        if edge.get("type") == "recycle" or edge.get("role") == "recycle":
            continue
        forward.append((edge.get("from"), edge.get("to"), edge.get("id")))
    cycles = find_cycles([n.get("id") for n in nodes], forward)
    return [
        check("topology_isolated_nodes", not isolated,
              "nodes without a declared connection (review; may be intentional)", isolated, "warning"),
        check("topology_cycles", not cycles,
              "non-recycle cycles require explicit recycle/back-edge roles", cycles),
    ]


def find_cycles(node_ids: List[Any], edges: List[Tuple[Any, Any, Any]]) -> List[List[Any]]:
    adjacency: Dict[Any, List[Tuple[Any, Any]]] = {n: [] for n in node_ids}
    for a, b, eid in edges:
        if a in adjacency and b in adjacency:
            adjacency[a].append((b, eid))
    state = {n: 0 for n in node_ids}
    stack: List[Any] = []
    found: List[List[Any]] = []

    def visit(node: Any) -> None:
        state[node] = 1; stack.append(node)
        for nxt, eid in adjacency.get(node, []):
            if state.get(nxt) == 0:
                visit(nxt)
            elif state.get(nxt) == 1:
                try:
                    cycle = stack[stack.index(nxt):] + [nxt]
                except ValueError:
                    cycle = [node, nxt]
                signature = [str(x) for x in cycle]
                if signature not in found:
                    found.append(signature)
        stack.pop(); state[node] = 2

    for node in node_ids:
        if state.get(node) == 0:
            visit(node)
    return found[:10]


def validate_data_mappings(spec: Dict[str, Any], targets: set) -> List[str]:
    problems = []
    allowed = ("label", "edge_label", "node_color", "stroke_width")
    for data in spec.get("data_mappings") or []:
        did = data.get("id", "?")
        if data.get("target") not in targets:
            problems.append("%s: unknown target %s" % (did, data.get("target")))
        if data.get("channel") not in allowed:
            problems.append("%s: invalid channel" % did)
        if "value" not in data or data.get("value") is None:
            problems.append("%s: source value required" % did)
        elif isinstance(data.get("value"), (dict, list, bool)):
            problems.append("%s: value must be a source string or real number" % did)
        if data.get("channel") == "node_color":
            color = data.get("color")
            if not isinstance(color, str) or not HEX_COLOR.match(color):
                problems.append("%s: node_color requires explicit #RRGGBB color" % did)
        if data.get("channel") == "stroke_width":
            if not isinstance(data.get("value"), (int, float)) or isinstance(data.get("value"), bool):
                problems.append("%s: stroke_width requires a numeric source value" % did)
            scale = data.get("scale") or {}
            if scale and not all(isinstance(scale.get(k), (int, float)) for k in ("domain_min", "domain_max", "min", "max")):
                problems.append("%s: stroke_width scale needs numeric domain_min/domain_max/min/max" % did)
        if data.get("channel") == "label" and data.get("target") in {e.get("id") for e in spec.get("links") or []}:
            problems.append("%s: use edge_label for an edge target" % did)
    return problems


def validate_data_values(spec: Dict[str, Any], binder: SourceBinder) -> List[str]:
    """Bind the encoded value itself, not merely the existence of a cited file."""
    problems = []
    number_pattern = re.compile(r"[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")
    for data in spec.get("data_mappings") or []:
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
            problems.append("%s: value %r not found in its verified source quote" % (did, value))
        if not unit_found:
            problems.append("%s: unit %r not found in its verified source quote" % (did, data.get("unit")))
    return problems


def validate_layout_decl(spec: Dict[str, Any]) -> List[str]:
    if spec.get("mode") == "edit":
        return []
    layout = spec.get("layout") or {}
    problems = []
    for key, default in (("width", 12), ("height", 7.5), ("dpi", 300)):
        value = layout.get(key, default)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
            problems.append("%s must be positive numeric" % key)
    if isinstance(layout.get("dpi", 300), (int, float)) and not (72 <= layout.get("dpi", 300) <= 600):
        problems.append("dpi must be between 72 and 600")
    for key, default in (("node_width", 2.05), ("node_height", 0.88)):
        value = layout.get(key, default)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value) or value <= 0:
            problems.append("%s must be positive finite numeric" % key)
    rankdir = str(layout.get("rankdir", "LR")).upper()
    if rankdir not in RANK_DIRECTIONS:
        problems.append("rankdir must be one of LR/RL/TB/BT")
    if str(layout.get("splines", "ortho")).lower() not in SPLINE_MODES:
        problems.append("splines must be spline/polyline/ortho/curved/true/false")
    positions = layout.get("positions") or {}
    if not isinstance(positions, dict):
        problems.append("layout.positions must be an object")
    else:
        for nid, pos in positions.items():
            if not isinstance(pos, dict) or not all(isinstance(pos.get(k), (int, float)) and math.isfinite(pos[k]) for k in ("x", "y")):
                problems.append("%s: explicit position needs finite x/y" % nid)
    return problems


def normalise_ports(component: Dict[str, Any]) -> List[Dict[str, Any]]:
    result = []
    for value in component.get("ports") or []:
        if isinstance(value, str):
            result.append({"id": value, "side": "auto"})
        elif isinstance(value, dict):
            item = dict(value)
            item.setdefault("side", "auto")
            result.append(item)
    return result


def build_mapping(spec: Dict[str, Any], binder: SourceBinder) -> Dict[str, Any]:
    mode = spec.get("mode")
    mapping: Dict[str, Any] = {
        "schema_version": SCHEMA, "mode": mode, "spec_sha256": canonical_hash(spec),
        "sources": [binder.results[k] for k in sorted(binder.results)],
        "scientific_review": "Mapping supports review; source matching does not prove that the model selected the correct relations.",
        "human_confirmation": spec.get("human_confirmation", "not provided"),
    }
    if mode == "apparatus":
        mapping["nodes"] = [{**{k: c.get(k) for k in ("id", "label", "kind")},
                             "ports": normalise_ports(c), "source_bindings": binder.bindings_for(c)}
                            for c in spec.get("components") or []]
        mapping["edges"] = [{**{k: e.get(k) for k in ("id", "from", "from_port", "to", "to_port", "flow", "direction", "role")},
                             "source_bindings": binder.bindings_for(e)} for e in spec.get("links") or []]
    elif mode == "route":
        mapping["nodes"] = [{**{k: s.get(k) for k in ("id", "label", "order", "stage")},
                             "source_bindings": binder.bindings_for(s)} for s in spec.get("steps") or []]
        mapping["edges"] = [{**{k: e.get(k) for k in ("id", "from", "to", "type")},
                             "source_bindings": binder.bindings_for(e)} for e in spec.get("step_links") or []]
        mapping["milestones"] = [{**{k: m.get(k) for k in ("id", "at", "label")},
                                  "source_bindings": binder.bindings_for(m)} for m in spec.get("milestones") or []]
    elif mode == "edit":
        try:
            path = safe_input_path(binder.input_root, spec.get("source_svg"))
            mapping["source_svg"] = {"path": str(path), "sha256": sha256_file(path)}
        except Exception as exc:
            mapping["source_svg"] = {"path": spec.get("source_svg"), "error": str(exc)}
        mapping["operations"] = [{**{k: op.get(k) for k in ("id", "op", "target", "expected", "value")},
                                  "source_bindings": binder.bindings_for(op)} for op in spec.get("operations") or []]
    mapping["data_mappings"] = [{**{k: d.get(k) for k in ("id", "target", "channel", "name", "value", "unit", "color", "scale")},
                                 "source_bindings": binder.bindings_for(d)} for d in spec.get("data_mappings") or []]
    return mapping


# ---------------------------------------------------------------------------
# Topology layout and generated figures
# ---------------------------------------------------------------------------

def weighted_len(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def wrap_text(text: str, limit: int = 28) -> str:
    """Wrap whole whitespace-delimited words; split only overlong tokens/CJK runs."""
    text = str(text)
    if weighted_len(text) <= limit:
        return text
    lines: List[str] = []
    for paragraph in text.split("\n"):
        current = ""
        for original_token in re.findall(r"\S+", paragraph):
            token = original_token
            candidate = (current + " " + token) if current else token
            if current and weighted_len(candidate) <= limit:
                current = candidate
                continue
            if current:
                lines.append(current); current = ""
            while weighted_len(token) > limit:
                width, take = 0, 0
                for ch in token:
                    w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
                    if take and width + w > limit:
                        break
                    width += w; take += 1
                    if width >= limit:
                        break
                lines.append(token[:take]); token = token[take:]
            current = token
        if current:
            lines.append(current)
        elif not paragraph and not lines:
            lines.append("")
    return "\n".join(lines)


def compute_ranks(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]], mode: str) -> Dict[str, int]:
    ids = [n.get("id") for n in nodes]
    index = {nid: i for i, nid in enumerate(ids)}
    adjacency: Dict[str, List[str]] = {nid: [] for nid in ids}
    indegree = {nid: 0 for nid in ids}
    for edge in edges:
        a, b = edge.get("from"), edge.get("to")
        if a not in index or b not in index or a == b:
            continue
        if edge.get("type") == "recycle" or edge.get("role") == "recycle":
            continue
        adjacency[a].append(b); indegree[b] += 1
    ranks = {nid: 0 for nid in ids}
    remaining = set(ids)
    processed = set()
    while remaining:
        # Compute current in-degree from unprocessed predecessors; cycles are
        # broken deterministically only after validation has reported them.
        candidates = []
        for nid in remaining:
            pred_count = 0
            for edge in edges:
                if edge.get("to") != nid or edge.get("from") not in remaining:
                    continue
                if edge.get("type") == "recycle" or edge.get("role") == "recycle":
                    continue
                pred_count += 1
            if pred_count == 0:
                candidates.append(nid)
        nid = sorted(candidates or list(remaining), key=lambda x: index[x])[0]
        remaining.remove(nid); processed.add(nid)
        for nxt in adjacency[nid]:
            if nxt in remaining:
                ranks[nxt] = max(ranks[nxt], ranks[nid] + 1)
    return ranks


def order_rank_columns(nodes: List[Dict[str, Any]], edges: List[Dict[str, Any]],
                       ranks: Dict[str, int]) -> Dict[int, List[str]]:
    """Barycentric ordering reduces branch/merge crossings without changing topology."""
    columns: Dict[int, List[str]] = {}
    declaration_index = {n.get("id"): i for i, n in enumerate(nodes)}
    for node in nodes:
        columns.setdefault(ranks.get(node.get("id"), 0), []).append(node.get("id"))
    forward = [e for e in edges if e.get("type") != "recycle" and e.get("role") != "recycle"]
    neighbours: Dict[str, List[str]] = {n.get("id"): [] for n in nodes}
    for edge in forward:
        a, b = edge.get("from"), edge.get("to")
        if a in neighbours and b in neighbours:
            neighbours[a].append(b); neighbours[b].append(a)
    for values in columns.values():
        values.sort(key=lambda n: declaration_index.get(n, 0))
    for sweep in range(8):
        rank_values = sorted(columns, reverse=bool(sweep % 2))
        for rank in rank_values:
            ids = columns[rank]
            if len(ids) < 2:
                continue
            positions = {nid: i for values in columns.values() for i, nid in enumerate(values)}
            def key(nid: str) -> Tuple[float, int, str]:
                adjacent = [positions[x] for x in neighbours.get(nid, []) if x in positions]
                barycenter = sum(adjacent) / len(adjacent) if adjacent else positions.get(nid, 0)
                return (barycenter, declaration_index.get(nid, 0), str(nid))
            ids.sort(key=key)
    return columns


def auto_layout(spec: Dict[str, Any]) -> Dict[str, Any]:
    mode = spec["mode"]
    nodes = spec.get("components") if mode == "apparatus" else spec.get("steps")
    nodes = nodes or []
    edges = spec.get("links") if mode == "apparatus" else spec.get("step_links")
    edges = edges or []
    layout = copy.deepcopy(spec.get("layout") or {})
    width, height = float(layout.get("width", 12.0)), float(layout.get("height", 7.5))
    rankdir = str(layout.get("rankdir", "LR")).upper()
    ranks = compute_ranks(nodes, edges, mode)
    columns = order_rank_columns(nodes, edges, ranks)
    rank_count = max(columns) + 1 if columns else 1
    max_rows = max((len(x) for x in columns.values()), default=1)
    node_w = float(layout.get("node_width", 2.05))
    node_h = float(layout.get("node_height", 0.88))
    style = spec.get("style") or {}
    wrap_limit = int(style.get("wrap_characters", 28))
    max_lines = 1
    for node in nodes:
        main = str(node.get("label", node.get("id", "")))
        if mode == "route":
            main = "%s. %s" % (node.get("order"), main)
        if style.get("show_source_tags", False) and source_refs(node):
            main += " [" + ",".join(source_refs(node)) + "]"
        count = len(wrap_text(main, wrap_limit).splitlines())
        extra = data_label([d for d in data_for_target(spec, node.get("id")) if d.get("channel") == "label"])
        if extra:
            count += len(wrap_text(extra, wrap_limit).splitlines())
        max_lines = max(max_lines, count)
    node_h = max(node_h, 0.38 + 0.205 * max_lines)
    horizontal = rankdir in ("LR", "RL")
    if layout.get("auto_expand", True):
        rank_span = (node_w + 1.15) if horizontal else (node_h + 1.25)
        row_span = (node_h + 0.85) if horizontal else (node_w + 0.65)
        primary = rank_span * max(0, rank_count - 1) + (node_w if horizontal else node_h) + 2.6
        secondary = row_span * max_rows + 2.3
        if horizontal:
            width = min(30.0, max(width, primary)); height = min(24.0, max(height, secondary))
        else:
            height = min(30.0, max(height, primary)); width = min(30.0, max(width, secondary))
    margin_x, margin_top, margin_bottom = 1.3, 1.25, 1.4
    positions: Dict[str, Tuple[float, float]] = {}
    for rank, ids in columns.items():
        if horizontal:
            fraction = rank / (rank_count - 1) if rank_count > 1 else 0.5
            if rankdir == "RL":
                fraction = 1.0 - fraction
            x = margin_x + (width - 2 * margin_x) * fraction
            usable = height - margin_top - margin_bottom
            for row, nid in enumerate(ids):
                y = height - margin_top - usable * (row + 1) / (len(ids) + 1)
                positions[nid] = (x, y)
        else:
            fraction = rank / (rank_count - 1) if rank_count > 1 else 0.5
            if rankdir == "TB":
                fraction = 1.0 - fraction
            y = margin_bottom + (height - margin_top - margin_bottom) * fraction
            usable = width - 2 * margin_x
            for row, nid in enumerate(ids):
                x = margin_x + usable * (row + 1) / (len(ids) + 1)
                positions[nid] = (x, y)
    explicit = layout.get("positions") or {}
    for nid, pos in explicit.items():
        if nid in positions:
            x, y = float(pos["x"]), float(pos["y"])
            if layout.get("normalized") or pos.get("normalized"):
                x, y = x * width, y * height
            positions[nid] = (x, y)
    return {"width": width, "height": height, "dpi": int(layout.get("dpi", 300)),
            "node_width": node_w, "node_height": node_h, "positions": positions,
            "ranks": ranks, "columns": {str(k): v for k, v in sorted(columns.items())},
            "rankdir": rankdir, "splines": str(layout.get("splines", "ortho")).lower(),
            "layout": layout}


def port_geometry(layout: Dict[str, Any], spec: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    result: Dict[str, Dict[str, Any]] = {}
    if spec.get("mode") != "apparatus":
        return result
    positions = layout["positions"]; w, h = layout["node_width"], layout["node_height"]
    for component in spec.get("components") or []:
        cid = component["id"]
        if cid not in positions:
            continue
        cx, cy = positions[cid]
        ports = normalise_ports(component)
        sides: Dict[str, List[Dict[str, Any]]] = {"left": [], "right": [], "top": [], "bottom": []}
        for i, port in enumerate(ports):
            name = str(port.get("id", ""))
            side = port.get("side", "auto")
            if side == "auto":
                low = name.lower()
                if any(x in low for x in ("in", "feed", "inlet", "entrance")):
                    side = "left"
                elif any(x in low for x in ("out", "exit", "effluent", "product")):
                    side = "right"
                else:
                    side = ("left", "right", "top", "bottom")[i % 4]
            port = dict(port); port["resolved_side"] = side
            sides[side].append(port)
        for side, items in sides.items():
            for i, port in enumerate(items):
                fraction = (i + 1) / (len(items) + 1)
                if side in ("left", "right"):
                    x = cx - w / 2 if side == "left" else cx + w / 2
                    y = cy + h / 2 - h * fraction
                else:
                    x = cx - w / 2 + w * fraction
                    y = cy + h / 2 if side == "top" else cy - h / 2
                key = "%s.%s" % (cid, port["id"])
                result[key] = {"x": x, "y": y, "side": side, "component": cid, "port": port["id"]}
    return result


def outward_vector(side: str) -> Tuple[int, int]:
    return {"left": (-1, 0), "right": (1, 0), "top": (0, 1), "bottom": (0, -1)}.get(side, (1, 0))


def simplify_polyline(points: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    result: List[Tuple[float, float]] = []
    for point in points:
        p = (round(float(point[0]), 6), round(float(point[1]), 6))
        if result and math.hypot(p[0] - result[-1][0], p[1] - result[-1][1]) < 1e-7:
            continue
        if len(result) >= 2:
            a, b = result[-2], result[-1]
            if abs((b[0] - a[0]) * (p[1] - b[1]) - (b[1] - a[1]) * (p[0] - b[0])) < 1e-7:
                result[-1] = p
                continue
        result.append(p)
    return result


def segment_box_hit(p: Tuple[float, float], q: Tuple[float, float],
                    box: Tuple[float, float, float, float]) -> bool:
    """Liang–Barsky test: True only for a positive-length box intersection."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    t0, t1 = 0.0, 1.0
    for pp, qq in ((-dx, p[0] - box[0]), (dx, box[2] - p[0]),
                   (-dy, p[1] - box[1]), (dy, box[3] - p[1])):
        if abs(pp) < 1e-12:
            if qq < 0:
                return False
            continue
        ratio = qq / pp
        if pp < 0:
            t0 = max(t0, ratio)
        else:
            t1 = min(t1, ratio)
        if t0 > t1:
            return False
    return t1 - max(t0, 0.0) > 1e-7


def orientation(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def on_segment(a: Tuple[float, float], b: Tuple[float, float], p: Tuple[float, float]) -> bool:
    return (min(a[0], b[0]) - 1e-7 <= p[0] <= max(a[0], b[0]) + 1e-7 and
            min(a[1], b[1]) - 1e-7 <= p[1] <= max(a[1], b[1]) + 1e-7)


def segments_intersect(a: Tuple[float, float], b: Tuple[float, float],
                       c: Tuple[float, float], d: Tuple[float, float]) -> bool:
    o1, o2, o3, o4 = orientation(a, b, c), orientation(a, b, d), orientation(c, d, a), orientation(c, d, b)
    eps = 1e-7
    if ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps)) and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps)):
        return True
    return ((abs(o1) <= eps and on_segment(a, b, c)) or (abs(o2) <= eps and on_segment(a, b, d)) or
            (abs(o3) <= eps and on_segment(c, d, a)) or (abs(o4) <= eps and on_segment(c, d, b)))


def polyline_segments(points: List[Tuple[float, float]]) -> List[Tuple[Tuple[float, float], Tuple[float, float]]]:
    return list(zip(points, points[1:]))


def path_crossings(points: List[Tuple[float, float]],
                   previous: List[List[Tuple[float, float]]]) -> Tuple[int, int]:
    crossings, overlaps = 0, 0
    for a, b in polyline_segments(points):
        for other in previous:
            for c, d in polyline_segments(other):
                if not segments_intersect(a, b, c, d):
                    continue
                collinear = abs(orientation(a, b, c)) < 1e-7 and abs(orientation(a, b, d)) < 1e-7
                if collinear:
                    overlaps += 1
                else:
                    crossings += 1
    return crossings, overlaps


def orthogonal_route(p0: Tuple[float, float], p1: Tuple[float, float],
                     start_side: str, end_side: str,
                     boxes: Dict[str, Tuple[float, float, float, float]],
                     source: str, target: str, width: float, height: float,
                     previous: List[List[Tuple[float, float]]]) -> List[Tuple[float, float]]:
    """Deterministic visibility-grid A* with bend/crossing/overlap costs.

    Only non-incident nodes are hard obstacles. Named source/target ports remain
    exact, and their first/last segments are constrained to the declared sides.
    """
    clearance = 0.12
    # Adjacent-rank edges normally need only one dogleg. Accept it immediately
    # when it clears every non-incident node and earlier routed edge.
    simple: Optional[List[Tuple[float, float]]] = None
    if start_side in ("left", "right") and end_side in ("left", "right"):
        mid_x = (p0[0] + p1[0]) / 2
        simple = simplify_polyline([p0, (mid_x, p0[1]), (mid_x, p1[1]), p1])
    elif start_side in ("top", "bottom") and end_side in ("top", "bottom"):
        mid_y = (p0[1] + p1[1]) / 2
        simple = simplify_polyline([p0, (p0[0], mid_y), (p1[0], mid_y), p1])
    if simple:
        blocked = False
        for nid, box in boxes.items():
            if nid in (source, target):
                continue
            inflated = (box[0] - clearance, box[1] - clearance, box[2] + clearance, box[3] + clearance)
            if any(segment_box_hit(a, b, inflated) for a, b in polyline_segments(simple)):
                blocked = True; break
        if not blocked and path_crossings(simple, previous) == (0, 0):
            return simple
    # Deterministic visibility-grid A* with bend/crossing/overlap costs.
    xs = {round(v, 6) for v in (p0[0], p1[0], 0.25, width - 0.25)}
    ys = {round(v, 6) for v in (p0[1], p1[1], 0.65, height - 0.75)}
    obstacles: Dict[str, Tuple[float, float, float, float]] = {}
    for nid, box in boxes.items():
        inflated = (box[0] - clearance, box[1] - clearance, box[2] + clearance, box[3] + clearance)
        xs.update((round(inflated[0] - 0.04, 6), round(inflated[2] + 0.04, 6)))
        ys.update((round(inflated[1] - 0.04, 6), round(inflated[3] + 0.04, 6)))
        if nid not in (source, target):
            obstacles[nid] = inflated
    # Mid-rank lanes give branches and merges direct, low-bend paths.
    for nid, box in boxes.items():
        if nid not in (source, target):
            xs.add(round((box[0] + box[2]) / 2, 6)); ys.add(round((box[1] + box[3]) / 2, 6))
    xvalues, yvalues = sorted(xs), sorted(ys)
    vertices = [(x, y) for y in yvalues for x in xvalues]
    vertex_set = set(vertices)
    start = (round(p0[0], 6), round(p0[1], 6)); goal = (round(p1[0], 6), round(p1[1], 6))
    initial_dir = outward_vector(start_side)
    final_dir = tuple(-v for v in outward_vector(end_side))

    def allowed(a: Tuple[float, float], b: Tuple[float, float]) -> bool:
        return not any(segment_box_hit(a, b, box) for box in obstacles.values())

    def step_cost(a: Tuple[float, float], b: Tuple[float, float], bend: bool) -> float:
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        cross, overlap = path_crossings([a, b], previous)
        return length + (0.32 if bend else 0.0) + 5.0 * cross + 8.0 * overlap

    heap: List[Tuple[float, int, Tuple[float, float], Tuple[int, int]]] = []
    serial = 0
    distances: Dict[Tuple[Tuple[float, float], Tuple[int, int]], float] = {}
    parent: Dict[Tuple[Tuple[float, float], Tuple[int, int]], Tuple[Tuple[float, float], Tuple[int, int]]] = {}
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if (dx, dy) != initial_dir:
            continue
        candidates = [(x, start[1]) for x in xvalues] if dx else [(start[0], y) for y in yvalues]
        for nxt in candidates:
            if nxt == start or (nxt[0] - start[0]) * dx + (nxt[1] - start[1]) * dy <= 0:
                continue
            if allowed(start, nxt):
                state = (nxt, (dx, dy)); cost = step_cost(start, nxt, False)
                distances[state] = cost; heapq.heappush(heap, (cost, serial, nxt, (dx, dy))); serial += 1
    final_state = None
    while heap:
        cost, _, point, direction = heapq.heappop(heap)
        state = (point, direction)
        if cost > distances.get(state, float("inf")) + 1e-9:
            continue
        dx, dy = direction
        candidates = [(x, point[1]) for x in xvalues] if dx else [(point[0], y) for y in yvalues]
        for nxt in candidates:
            if nxt == point or nxt not in vertex_set:
                continue
            nd = (1 if nxt[0] > point[0] else -1 if nxt[0] < point[0] else 0,
                  1 if nxt[1] > point[1] else -1 if nxt[1] < point[1] else 0)
            if nd != direction:
                continue
            # Turn by expanding both horizontal and vertical neighbours below.
            for turn in ((dx, dy), (-dy, dx), (dy, -dx)):
                txs = xvalues if turn[0] else [point[0]]
                tys = [point[1]] if turn[0] else yvalues
                for tx in txs:
                    for ty in tys:
                        q = (tx, ty)
                        if q == point:
                            continue
                        travel = (1 if q[0] > point[0] else -1 if q[0] < point[0] else 0,
                                  1 if q[1] > point[1] else -1 if q[1] < point[1] else 0)
                        if travel != turn or not allowed(point, q):
                            continue
                        new_cost = cost + step_cost(point, q, turn != direction)
                        ns = (q, turn)
                        if new_cost + 1e-9 < distances.get(ns, float("inf")):
                            distances[ns] = new_cost; parent[ns] = state
                            heapq.heappush(heap, (new_cost, serial, q, turn)); serial += 1
            break
        # Goal may be approached only from outside its declared target side.
        if direction == final_dir:
            travel = (goal[0] - point[0], goal[1] - point[1])
            aligned = ((direction[0] and abs(travel[1]) < 1e-7 and travel[0] * direction[0] >= 0) or
                       (direction[1] and abs(travel[0]) < 1e-7 and travel[1] * direction[1] >= 0))
            if aligned and allowed(point, goal):
                final_state = state
                break
    if final_state is None:
        # Honest deterministic fallback; subsequent geometry checks report any hit.
        mid = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
        if start_side in ("left", "right"):
            return simplify_polyline([p0, (mid[0], p0[1]), (mid[0], p1[1]), p1])
        return simplify_polyline([p0, (p0[0], mid[1]), (p1[0], mid[1]), p1])
    rev = [goal, final_state[0]]
    state = final_state
    while state in parent:
        state = parent[state]; rev.append(state[0])
    rev.append(start)
    return simplify_polyline(list(reversed(rev)))


def arc_points(p0: Tuple[float, float], p1: Tuple[float, float], rad: float,
               samples: int = 32) -> List[Tuple[float, float]]:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    control = ((p0[0] + p1[0]) / 2 + rad * dy, (p0[1] + p1[1]) / 2 - rad * dx)
    points = []
    for i in range(samples + 1):
        t = i / samples
        u = 1 - t
        points.append((u * u * p0[0] + 2 * u * t * control[0] + t * t * p1[0],
                       u * u * p0[1] + 2 * u * t * control[1] + t * t * p1[1]))
    return points


def route_mode_ports(spec: Dict[str, Any], geom: Dict[str, Any],
                     edges: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Assign separated boundary attachment points to route edges."""
    rankdir = geom["rankdir"]; horizontal = rankdir in ("LR", "RL")
    attachments: Dict[Tuple[str, str], List[Tuple[str, str]]] = {}
    assignments: Dict[str, Tuple[str, str, str]] = {}
    for edge in edges:
        eid = edge.get("id"); a, b = edge.get("from"), edge.get("to")
        back = edge.get("type") == "recycle" or edge.get("role") == "recycle"
        if back:
            if horizontal:
                mean_y = sum(xy[1] for xy in geom["positions"].values()) / max(1, len(geom["positions"]))
                side = "bottom" if geom["positions"].get(a, (0, 0))[1] <= mean_y else "top"
                start_side, end_side = side, side
            else:
                mean_x = sum(xy[0] for xy in geom["positions"].values()) / max(1, len(geom["positions"]))
                side = "left" if geom["positions"].get(a, (0, 0))[0] <= mean_x else "right"
                start_side, end_side = side, side
        elif horizontal:
            forward = geom["positions"].get(b, (0, 0))[0] >= geom["positions"].get(a, (0, 0))[0]
            start_side, end_side = ("right", "left") if forward else ("left", "right")
        else:
            forward = geom["positions"].get(b, (0, 0))[1] >= geom["positions"].get(a, (0, 0))[1]
            start_side, end_side = ("top", "bottom") if forward else ("bottom", "top")
        assignments[eid] = (start_side, end_side, "back" if back else "forward")
        attachments.setdefault((a, start_side), []).append((eid, "from"))
        attachments.setdefault((b, end_side), []).append((eid, "to"))
    offsets: Dict[Tuple[str, str], float] = {}
    for key, values in attachments.items():
        nid, side = key
        by_id = {e.get("id"): e for e in edges}
        def attachment_key(value: Tuple[str, str]) -> Tuple[float, str]:
            eid, endpoint = value; edge = by_id[eid]
            other = edge.get("from") if endpoint == "to" else edge.get("to")
            xy = geom["positions"].get(other, (0, 0))
            coordinate = -xy[1] if side in ("left", "right") else xy[0]
            return (coordinate, eid)
        values.sort(key=attachment_key)
        for i, value in enumerate(values, 1):
            offsets[(value[0], value[1])] = i / (len(values) + 1)
    result = {}
    w, h = geom["node_width"], geom["node_height"]
    for edge in edges:
        eid = edge.get("id"); start_side, end_side, role = assignments[eid]
        for endpoint, nid, side in (("from", edge.get("from"), start_side), ("to", edge.get("to"), end_side)):
            if nid not in geom["positions"]:
                continue
            cx, cy = geom["positions"][nid]; fraction = offsets[(eid, endpoint)]
            if side in ("left", "right"):
                x = cx - w / 2 if side == "left" else cx + w / 2
                y = cy + h / 2 - h * fraction
            else:
                x = cx - w / 2 + w * fraction
                y = cy + h / 2 if side == "top" else cy - h / 2
            result["%s.%s" % (eid, endpoint)] = {"x": x, "y": y, "side": side,
                                                "component": nid, "route_edge": eid, "role": role}
    return result


def build_edge_routes(spec: Dict[str, Any], geom: Dict[str, Any],
                      apparatus_ports: Dict[str, Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    mode = spec["mode"]; positions = geom["positions"]
    edges = spec.get("links") if mode == "apparatus" else spec.get("step_links")
    edges = edges or []
    route_ports = route_mode_ports(spec, geom, edges) if mode == "route" else {}
    w, h = geom["node_width"], geom["node_height"]
    boxes = {nid: (xy[0] - w / 2, xy[1] - h / 2, xy[0] + w / 2, xy[1] + h / 2)
             for nid, xy in positions.items()}
    routes: List[Dict[str, Any]] = []; skipped: List[Dict[str, Any]] = []
    previous: List[List[Tuple[float, float]]] = []
    pair_counts: Dict[Tuple[str, str], int] = {}
    back_count = 0
    spline = geom.get("splines", "ortho")
    if spline == "true":
        spline = "spline"
    elif spline == "false":
        spline = "polyline"
    for edge in edges:
        eid = edge.get("id"); a, b = edge.get("from"), edge.get("to")
        if a not in positions or b not in positions:
            skipped.append({"id": eid, "reason": "unknown endpoint"}); continue
        if mode == "apparatus":
            start = apparatus_ports.get("%s.%s" % (a, edge.get("from_port")))
            end = apparatus_ports.get("%s.%s" % (b, edge.get("to_port")))
            if start is None or end is None:
                skipped.append({"id": eid, "reason": "unknown named port"}); continue
        else:
            start = route_ports.get("%s.from" % eid); end = route_ports.get("%s.to" % eid)
            if start is None or end is None:
                skipped.append({"id": eid, "reason": "route boundary port unavailable"}); continue
        p0, p1 = (start["x"], start["y"]), (end["x"], end["y"])
        pair = (a, b); pair_counts[pair] = pair_counts.get(pair, 0) + 1
        rankdir = geom["rankdir"]
        if rankdir in ("LR", "RL"):
            geometric_back = positions[b][0] < positions[a][0] if rankdir == "LR" else positions[b][0] > positions[a][0]
        else:
            geometric_back = positions[b][1] < positions[a][1] if rankdir == "BT" else positions[b][1] > positions[a][1]
        back = edge.get("type") == "recycle" or edge.get("role") == "recycle" or geometric_back
        rad = 0.0
        if back:
            rad = 0.28 + 0.06 * (pair_counts[pair] - 1)
        elif pair_counts[pair] > 1:
            rad = 0.08 * (pair_counts[pair] - 1)
        if spline in ("spline", "curved"):
            points = arc_points(p0, p1, rad)
        elif spline == "polyline":
            points = simplify_polyline([p0, p1])
        else:
            external_recycle = (back and start["side"] == end["side"] and
                                start["side"] in ("top", "bottom", "left", "right"))
            if external_recycle:
                lane_offset = 0.45 + 0.22 * back_count; back_count += 1
                side = start["side"]
                if side == "top":
                    lane = max(box[3] for box in boxes.values()) + lane_offset
                    points = simplify_polyline([p0, (p0[0], lane), (p1[0], lane), p1])
                elif side == "bottom":
                    lane = min(box[1] for box in boxes.values()) - lane_offset
                    points = simplify_polyline([p0, (p0[0], lane), (p1[0], lane), p1])
                elif side == "left":
                    lane = min(box[0] for box in boxes.values()) - lane_offset
                    points = simplify_polyline([p0, (lane, p0[1]), (lane, p1[1]), p1])
                else:
                    lane = max(box[2] for box in boxes.values()) + lane_offset
                    points = simplify_polyline([p0, (lane, p0[1]), (lane, p1[1]), p1])
            else:
                points = orthogonal_route(p0, p1, start["side"], end["side"], boxes, a, b,
                                          geom["width"], geom["height"], previous)
        previous.append(points)
        segments = polyline_segments(points)
        longest = max(segments, key=lambda pq: math.hypot(pq[1][0] - pq[0][0], pq[1][1] - pq[0][1])) if segments else (p0, p1)
        label = ((longest[0][0] + longest[1][0]) / 2, (longest[0][1] + longest[1][1]) / 2)
        if spline in ("spline", "curved") and back:
            label = points[len(points) // 2]
        routes.append({"edge": edge, "id": eid, "from": a, "to": b, "p0": p0, "p1": p1,
                       "start_port": start, "end_port": end, "points": points, "label_point": label,
                       "rad": rad, "spline": spline, "back": bool(back)})
    return routes, skipped


def route_geometry_findings(routes: List[Dict[str, Any]], geom: Dict[str, Any]) -> Dict[str, Any]:
    """Report actual edge/node hits and crossings; crossings alone are warnings."""
    w, h = geom["node_width"], geom["node_height"]
    boxes = {nid: (xy[0] - w / 2, xy[1] - h / 2, xy[0] + w / 2, xy[1] + h / 2)
             for nid, xy in geom["positions"].items()}
    node_hits = []
    for route in routes:
        for nid, box in boxes.items():
            if nid in (route["from"], route["to"]):
                continue
            if any(segment_box_hit(a, b, box) for a, b in polyline_segments(route["points"])):
                node_hits.append({"edge": route["id"], "node": nid})
    crossings = []
    for i, first in enumerate(routes):
        for second in routes[i + 1:]:
            hit = False
            for a, b in polyline_segments(first["points"]):
                for c, d in polyline_segments(second["points"]):
                    if segments_intersect(a, b, c, d):
                        # Shared endpoints and their immediate stubs are intentional merges.
                        shared = set((a, b)) & set((c, d))
                        if shared and (first["from"] in (second["from"], second["to"]) or first["to"] in (second["from"], second["to"])):
                            continue
                        hit = True; break
                if hit:
                    break
            if hit:
                crossings.append([first["id"], second["id"]])
    return {"edge_node_intersections": node_hits, "edge_crossings": crossings,
            "crossing_severity": "warning", "node_intersection_severity": "warning",
            "note": "Residual geometric findings are review diagnostics, not standalone completeness gates."}


def choose_font(texts: Iterable[str], requested: Optional[str]) -> Dict[str, Any]:
    import matplotlib.font_manager as fm
    from matplotlib import ft2font
    characters = {c for text in texts for c in str(text) if not c.isspace()}
    candidates = []
    if requested:
        candidates.append(requested)
    candidates.extend(["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
                       "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"])
    fonts = []
    seen_paths = set()
    for family in candidates:
        try:
            path = fm.findfont(fm.FontProperties(family=family), fallback_to_default=False)
        except Exception:
            continue
        if path not in seen_paths:
            fonts.append((family, path)); seen_paths.add(path)
    if not fonts:
        for entry in fm.fontManager.ttflist:
            if entry.fname not in seen_paths:
                fonts.append((entry.name, entry.fname)); seen_paths.add(entry.fname)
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
    return [d for d in spec.get("data_mappings") or [] if d.get("target") == target]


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
    value = float(item["value"])
    scale = item.get("scale") or {}
    if not scale:
        return 1.6
    d0, d1 = float(scale["domain_min"]), float(scale["domain_max"])
    lo, hi = float(scale["min"]), float(scale["max"])
    if d1 == d0:
        return (lo + hi) / 2
    fraction = max(0.0, min(1.0, (value - d0) / (d1 - d0)))
    return lo + fraction * (hi - lo)


def layer_svg(path: Path) -> None:
    """Add stable semantic layer containers without converting text to paths."""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(str(path), parser=parser)
    root = tree.getroot()
    axes = None
    for element in root.iter():
        if element.attrib.get("id") == "axes_1":
            axes = element; break
    if axes is None:
        return
    categories = {
        "link": "layer-link", "link-label": "layer-link-label",
        "component": "layer-component", "component-label": "layer-component-label",
        "port": "layer-port", "step": "layer-step", "step-label": "layer-step-label",
        "milestone": "layer-milestone", "legend": "layer-legend", "data": "layer-data",
        "title": "layer-title",
    }
    layers: Dict[str, ET.Element] = {}
    children = list(axes)
    for child in children:
        gid = child.attrib.get("id", "")
        prefix = gid.split("--", 1)[0]
        if prefix not in categories:
            continue
        layer_name = categories[prefix]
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
    matplotlib.rcParams["svg.hashsalt"] = "setup-workbench-2.0"
    matplotlib.rcParams["path.simplify"] = False
    import matplotlib.pyplot as plt
    from matplotlib.font_manager import FontProperties
    from matplotlib.path import Path as MplPath
    from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon

    mode = spec["mode"]
    geom = auto_layout(spec)
    W, H, dpi = geom["width"], geom["height"], geom["dpi"]
    positions = geom["positions"]
    nodes = spec.get("components") if mode == "apparatus" else spec.get("steps")
    nodes = nodes or []
    edges = spec.get("links") if mode == "apparatus" else spec.get("step_links")
    edges = edges or []
    texts = [spec.get("title", "")] + [n.get("label", "") for n in nodes]
    texts += [str(d.get("value", "")) + str(d.get("unit", "")) + str(d.get("name", "")) for d in spec.get("data_mappings") or []]
    texts += [v["label"] for v in (FLOW_SPEC if mode == "apparatus" else STEP_LINK_SPEC).values()]
    style = spec.get("style") or {}
    font = choose_font(texts, style.get("font_family"))
    fp = FontProperties(fname=font["path"])
    fig = plt.figure(figsize=(W, H), dpi=dpi, facecolor="white")
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(0, H); ax.axis("off")
    ax.set_facecolor("white")
    report: Dict[str, Any] = {
        "schema_version": SCHEMA, "step": "render", "mode": mode, "canvas": geom,
        "font": font, "files": {"svg": str(out_prefix) + ".svg", "png": str(out_prefix) + ".png",
                                "pdf": str(out_prefix) + ".pdf"},
        "exports": {}, "skipped_edges": [], "resolved_data_mappings": [],
    }
    title = spec.get("title")
    if title:
        ax.text(W / 2, H - 0.38, title, ha="center", va="center", fontsize=15,
                fontproperties=fp, fontweight="bold", color="#263238", gid="title--main")

    w, h = geom["node_width"], geom["node_height"]
    ports = port_geometry(geom, spec) if mode == "apparatus" else {}
    report["port_positions"] = ports
    # Route actual named ports before drawing nodes. Orthogonal A* avoids
    # non-incident nodes and prices crossings/overlaps with earlier routes.
    routes, skipped = build_edge_routes(spec, geom, ports)
    report["skipped_edges"] = skipped
    report["route_ports"] = {route["id"]: {"from": route["start_port"], "to": route["end_port"]} for route in routes}
    report["edge_routes"] = []
    contrast_records = []
    for route in routes:
        edge, eid = route["edge"], route["id"]
        if mode == "apparatus":
            fs = FLOW_SPEC.get(edge.get("flow"))
            if fs is None:
                report["skipped_edges"].append({"id": eid, "reason": "invalid flow"}); continue
            direction = edge.get("direction")
            if direction not in DIRECTIONS:
                report["skipped_edges"].append({"id": eid, "reason": "invalid direction"}); continue
            arrowstyle = "<|-|>" if direction == "bidirectional" else "-|>"
        else:
            fs = STEP_LINK_SPEC.get(edge.get("type"))
            if fs is None:
                report["skipped_edges"].append({"id": eid, "reason": "invalid edge type"}); continue
            arrowstyle = "-|>"
        color, linestyle, linewidth = fs["color"], fs["linestyle"], 1.8
        for data in data_for_target(spec, eid):
            if data.get("channel") == "stroke_width":
                try:
                    linewidth = resolved_stroke_width(data)
                    report["resolved_data_mappings"].append({"id": data["id"], "stroke_width": linewidth})
                except Exception:
                    pass
        points = route["points"]
        if route["spline"] in ("spline", "curved"):
            arrow = FancyArrowPatch(route["p0"], route["p1"], arrowstyle=arrowstyle, mutation_scale=15,
                                    lw=linewidth, color=color, linestyle=linestyle,
                                    connectionstyle="arc3,rad=%s" % route["rad"], shrinkA=2, shrinkB=2,
                                    zorder=1, gid="link--%s" % eid)
        else:
            path = MplPath(points, [MplPath.MOVETO] + [MplPath.LINETO] * (len(points) - 1))
            arrow = FancyArrowPatch(path=path, arrowstyle=arrowstyle, mutation_scale=15,
                                    lw=linewidth, color=color, linestyle=linestyle,
                                    shrinkA=0, shrinkB=0, zorder=1, gid="link--%s" % eid)
        ax.add_patch(arrow)
        labels = []
        if edge.get("label"):
            labels.append(str(edge["label"]))
        extra = data_label([d for d in data_for_target(spec, eid) if d.get("channel") == "edge_label"])
        if extra:
            labels.append(extra)
        if style.get("show_source_tags", False) and source_refs(edge):
            labels.append("[" + ",".join(source_refs(edge)) + "]")
        ratio = contrast_ratio(color, "#ffffff")
        contrast_records.append({"id": "link-label--%s" % eid, "foreground": color,
                                 "background": "#ffffff", "ratio": round(ratio, 3), "minimum": 4.5,
                                 "pass": ratio >= 4.5})
        if labels:
            mx, my = route["label_point"]
            # Place the white-backed label beside the longest actual segment.
            ax.text(mx, my + 0.12, "\n".join(labels), ha="center", va="bottom", fontsize=7.5,
                    fontproperties=fp, color=color, zorder=5, gid="link-label--%s" % eid,
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.94, pad=1.0))
        report["edge_routes"].append({"id": eid, "from": route["from"], "to": route["to"],
                                      "from_port": edge.get("from_port") if mode == "apparatus" else "from",
                                      "to_port": edge.get("to_port") if mode == "apparatus" else "to",
                                      "start": route["p0"], "end": route["p1"], "spline": route["spline"],
                                      "waypoints": route["points"], "label_point": route["label_point"]})
    report["geometry"] = route_geometry_findings(routes, geom)
    report["contrast"] = {"method": "WCAG 2.2 relative luminance; normal text minimum 4.5:1",
                          "records": contrast_records}

    stage_colors = ["#e8eaf6", "#e0f2f1", "#fff3e0", "#f3e5f5", "#e8f5e9", "#eceff1"]
    stages = []
    for node in nodes:
        if node.get("stage") and node.get("stage") not in stages:
            stages.append(node.get("stage"))
    for node in nodes:
        nid = node["id"]
        if nid not in positions:
            continue
        x, y = positions[nid]
        face = "#eceff1" if mode == "apparatus" else stage_colors[stages.index(node.get("stage")) % len(stage_colors)] if node.get("stage") in stages else "#e8eaf6"
        for data in data_for_target(spec, nid):
            if data.get("channel") == "node_color" and HEX_COLOR.match(str(data.get("color", ""))):
                face = data["color"]
                report["resolved_data_mappings"].append({"id": data["id"], "node_color": face})
        prefix = "component" if mode == "apparatus" else "step"
        edge_color = "#37474f" if mode == "apparatus" else "#3949ab"
        patch = FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.025",
                               fc=face, ec=edge_color, lw=1.25, zorder=3, gid="%s--%s" % (prefix, nid))
        ax.add_patch(patch)
        main = str(node.get("label", nid))
        if mode == "route":
            main = "%s. %s" % (node.get("order"), main)
        if style.get("show_source_tags", False) and source_refs(node):
            main += " [" + ",".join(source_refs(node)) + "]"
        label_lines = wrap_text(main, int(style.get("wrap_characters", 28)))
        extra = data_label([d for d in data_for_target(spec, nid) if d.get("channel") == "label"])
        if extra:
            label_lines += "\n" + wrap_text(extra, int(style.get("wrap_characters", 28)))
        node_text_color = readable_text_color(face)
        ratio = contrast_ratio(node_text_color, face)
        report["contrast"]["records"].append({"id": "%s-label--%s" % (prefix, nid),
                    "foreground": node_text_color, "background": face, "ratio": round(ratio, 3),
                    "minimum": 4.5, "pass": ratio >= 4.5})
        ax.text(x, y + (0.07 if extra else 0), label_lines, ha="center", va="center",
                fontsize=9, fontproperties=fp, color=node_text_color, zorder=4,
                gid="%s-label--%s" % (prefix, nid))
        if node.get("stage"):
            vertical_layout = geom["rankdir"] in ("TB", "BT")
            stage_x = x - w / 2 if vertical_layout else x
            stage_ha = "left" if vertical_layout else "center"
            ax.text(stage_x, y + h / 2 + 0.11, str(node["stage"]), ha=stage_ha, va="bottom", fontsize=7.2,
                    fontproperties=fp, color="#4a148c", gid="%s--%s-stage" % (prefix, nid))
        if mode == "apparatus":
            for port in normalise_ports(node):
                pg = ports.get("%s.%s" % (nid, port.get("id")))
                if not pg:
                    continue
                px, py, side = pg["x"], pg["y"], pg["side"]
                ax.add_patch(Circle((px, py), 0.045, fc="white", ec="#263238", lw=1.0,
                                    zorder=5, gid="port--%s-%s" % (nid, port["id"])))
                if side == "left":
                    tx, ty, ha, va = px + 0.08, py, "left", "center"
                elif side == "right":
                    tx, ty, ha, va = px - 0.08, py, "right", "center"
                elif side == "top":
                    tx, ty, ha, va = px, py - 0.08, "center", "top"
                else:
                    tx, ty, ha, va = px, py + 0.08, "center", "bottom"
                ax.text(tx, ty, str(port["id"]), ha=ha, va=va, fontsize=6.8, fontproperties=fp,
                        color="#37474f", zorder=6, gid="port--%s-%s-label" % (nid, port["id"]))

    if mode == "route":
        milestone_counts: Dict[str, int] = {}
        for milestone in spec.get("milestones") or []:
            at = milestone.get("at")
            if at not in positions:
                report.setdefault("skipped_milestones", []).append(milestone.get("id")); continue
            x, y = positions[at]
            # Keep the marker inside its node and its wrapped label centred below;
            # placing markers to the right clips terminal/rightmost milestones.
            cx, cy, r = x + w / 2 - 0.18, y + h / 2 - 0.17, 0.12
            diamond = Polygon([(cx, cy + r), (cx + r, cy), (cx, cy - r), (cx - r, cy)],
                              closed=True, fc="#fdd835", ec="#f9a825", lw=1.1, zorder=6,
                              gid="milestone--%s" % milestone["id"])
            ax.add_patch(diamond)
            label = str(milestone.get("label", ""))
            if style.get("show_source_tags", False) and source_refs(milestone):
                label += " [" + ",".join(source_refs(milestone)) + "]"
            stack = milestone_counts.get(at, 0); milestone_counts[at] = stack + 1
            ax.text(x, y - h / 2 - 0.12 - 0.24 * stack, wrap_text(label, 28), ha="center", va="top", fontsize=7.2,
                    fontproperties=fp, color="#6d4c00", gid="milestone--%s-label" % milestone["id"],
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.85, pad=0.5))

    # Only actually used encodings appear; route legends are no longer omitted.
    used = sorted({e.get("flow") for e in edges if e.get("flow") in FLOW_SPEC}) if mode == "apparatus" else sorted({e.get("type") for e in edges if e.get("type") in STEP_LINK_SPEC})
    specs = FLOW_SPEC if mode == "apparatus" else STEP_LINK_SPEC
    if used:
        x0 = 0.45
        ax.text(x0, 0.38, "Legend / 图例", fontsize=8, fontproperties=fp, fontweight="bold",
                color="#263238", gid="legend--heading")
        x0 += 1.25
        for key in used:
            fs = specs[key]
            ax.plot([x0, x0 + 0.42], [0.38, 0.38], color=fs["color"], linestyle=fs["linestyle"], lw=1.6,
                    gid="legend--%s" % key)
            ax.text(x0 + 0.50, 0.38, fs["label"], fontsize=7.4, fontproperties=fp, va="center",
                    color="#263238", gid="legend--%s-label" % key)
            x0 += 1.85
    if stages:
        ax.text(0.45, 0.13, "Stages / 阶段", fontsize=6.2, fontproperties=fp,
                color="#616161", gid="legend--stages-heading")
        stage_x = 1.35
        for i, stage in enumerate(stages):
            ax.add_patch(FancyBboxPatch((stage_x, 0.065), 0.20, 0.13, boxstyle="round,pad=0.005",
                                        fc=stage_colors[i % len(stage_colors)], ec="#7986cb", lw=0.6,
                                        gid="legend--stage-%d" % i))
            ax.text(stage_x + 0.27, 0.13, str(stage), fontsize=6.2, fontproperties=fp,
                    va="center", color="#616161", gid="legend--stage-%d-label" % i)
            stage_x += 0.45 + 0.032 * weighted_len(str(stage))

    # Complete the contrast inventory for title, ports, stages, milestones and
    # legends. Node/edge labels already have explicit measured backgrounds.
    covered_contrast = {r["id"] for r in report["contrast"]["records"]}
    for text_artist in ax.texts:
        gid = text_artist.get_gid() or "unlabelled"
        color = str(text_artist.get_color())
        if gid in covered_contrast or not HEX_COLOR.match(color):
            continue
        ratio = contrast_ratio(color, "#ffffff")
        report["contrast"]["records"].append({"id": gid, "foreground": color,
                    "background": "#ffffff", "ratio": round(ratio, 3),
                    "minimum": 4.5, "pass": ratio >= 4.5})

    # Measure real text extents before export; logical node boxes alone cannot
    # reveal clipped titles, milestones, legends, or long labels.
    fig.canvas.draw()
    figure_box = fig.bbox
    text_overflow = []
    node_label_overflow = []
    measured_texts = []
    for text_artist in ax.texts:
        box = text_artist.get_window_extent(renderer=fig.canvas.get_renderer())
        gid = text_artist.get_gid() or "unlabelled"
        measured_texts.append((gid, box, text_artist.get_text()))
        if box.x0 < -1 or box.y0 < -1 or box.x1 > figure_box.x1 + 1 or box.y1 > figure_box.y1 + 1:
            text_overflow.append({"id": gid, "text": text_artist.get_text(),
                                  "bbox_px": [float(box.x0), float(box.y0), float(box.x1), float(box.y1)]})
        if gid.startswith("component-label--") or gid.startswith("step-label--"):
            nid = gid.split("--", 1)[1]
            if nid in positions:
                nx, ny = positions[nid]
                p0 = ax.transData.transform((nx - w / 2 + 0.06, ny - h / 2 + 0.04))
                p1 = ax.transData.transform((nx + w / 2 - 0.06, ny + h / 2 - 0.04))
                if box.x0 < p0[0] - 1 or box.x1 > p1[0] + 1 or box.y0 < p0[1] - 1 or box.y1 > p1[1] + 1:
                    node_label_overflow.append(nid)
    text_overlaps = []
    for i, (aid, aa, _) in enumerate(measured_texts):
        for bid, bb, _ in measured_texts[i + 1:]:
            # Multiline artists have one measured extent; distinct artists that
            # overlap by >2 px in both dimensions need visual review.
            ix = min(aa.x1, bb.x1) - max(aa.x0, bb.x0)
            iy = min(aa.y1, bb.y1) - max(aa.y0, bb.y0)
            if ix > 2 and iy > 2:
                text_overlaps.append({"a": aid, "b": bid, "intersection_px": [round(ix, 2), round(iy, 2)]})
    label_node_overlaps = []
    for gid, box, _ in measured_texts:
        if not (gid.startswith("link-label--") or gid.startswith("milestone--") and gid.endswith("-label")):
            continue
        for nid, (nx, ny) in positions.items():
            p0 = ax.transData.transform((nx - w / 2, ny - h / 2))
            p1 = ax.transData.transform((nx + w / 2, ny + h / 2))
            ix = min(box.x1, p1[0]) - max(box.x0, p0[0])
            iy = min(box.y1, p1[1]) - max(box.y0, p0[1])
            if ix > 2 and iy > 2:
                label_node_overlaps.append({"label": gid, "node": nid})
    report["text_overlaps"] = text_overlaps
    report["label_node_overlaps"] = label_node_overlaps
    report["text_overflow"] = text_overflow
    report["node_label_overflow"] = sorted(set(node_label_overflow))

    svg_path = Path(str(out_prefix) + ".svg")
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
                if report["exports"][fmt]["success"]:
                    report["exports"][fmt]["sha256"] = sha256_file(target)
            except Exception as exc:
                report["exports"][fmt] = {"attempted": True, "success": False, "path": str(target),
                                          "error": "%s: %s" % (type(exc).__name__, exc),
                                          "seconds": round(time.monotonic() - started, 4)}
    finally:
        plt.close(fig)
    return report


# ---------------------------------------------------------------------------
# Source-preserving SVG edits
# ---------------------------------------------------------------------------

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


def element_paths(root: ET.Element) -> Dict[str, ET.Element]:
    result: Dict[str, ET.Element] = {}

    def walk(element: ET.Element, path: str) -> None:
        result[path] = element
        for i, child in enumerate(list(element)):
            walk(child, "%s/%d" % (path, i))
    walk(root, "0")
    return result


def element_by_id(root: ET.Element, target: str) -> Optional[ET.Element]:
    matches = [e for e in root.iter() if e.attrib.get("id") == target]
    if len(matches) != 1:
        return None
    return matches[0]


def direct_fingerprints(root: ET.Element) -> Dict[str, str]:
    result = {}
    for path, element in element_paths(root).items():
        value = [str(element.tag), sorted(element.attrib.items()), element.text, element.tail]
        result[path] = canonical_hash(value)
    return result


def svg_ids(root: ET.Element) -> List[str]:
    return sorted(e.attrib["id"] for e in root.iter() if "id" in e.attrib)


def edit_svg(spec: Dict[str, Any], binder: SourceBinder, output_svg: Path) -> Dict[str, Any]:
    report: Dict[str, Any] = {"schema_version": SCHEMA, "step": "edit", "atomic": spec.get("atomic", True),
                              "changes": [], "errors": [], "files": {"svg": str(output_svg)}, "exports": {}}
    try:
        source_path = safe_input_path(binder.input_root, spec.get("source_svg"))
        source_bytes = source_path.read_bytes()
        original = parse_svg(source_path)
        working = copy.deepcopy(original)
        root = working.getroot()
        original_paths = element_paths(original.getroot())
        original_fps = direct_fingerprints(original.getroot())
        changed_paths = set()
        path_by_id = {e.attrib.get("id"): p for p, e in original_paths.items() if e.attrib.get("id")}
        for op in spec.get("operations") or []:
            oid = op.get("id", "?")
            try:
                target_id = op.get("target")
                target = element_by_id(root, target_id)
                if target is None:
                    raise ValueError("target id must exist exactly once: %s" % target_id)
                kind = op.get("op")
                change: Dict[str, Any] = {"id": oid, "op": kind, "target": target_id,
                                          "source_bindings": binder.bindings_for(op)}
                if kind == "set_text":
                    candidates = [target] if local_tag(target) in ("text", "tspan") else [e for e in target.iter() if local_tag(e) in ("text", "tspan")]
                    if len(candidates) != 1:
                        raise ValueError("set_text target must contain exactly one text/tspan leaf")
                    text_el = candidates[0]
                    if list(text_el):
                        raise ValueError("nested text children are not edited implicitly; target a leaf tspan")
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
                    name = op.get("name")
                    if not isinstance(name, str) or not name or name.lower().endswith("href"):
                        raise ValueError("a non-href attribute name is required")
                    value = op.get("value")
                    if not isinstance(value, str):
                        raise ValueError("set_attribute value must be a string")
                    old = target.attrib.get(name)
                    if "expected" in op and old != op.get("expected"):
                        raise ValueError("expected old attribute %r, actual %r" % (op.get("expected"), old))
                    target.attrib[name] = value
                    change.update({"name": name, "old": old, "new": value})
                    changed_paths.add(path_by_id[target_id])
                elif kind == "set_style":
                    name = op.get("name"); value = op.get("value")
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
                    change.update({"old_transform": old or None, "new_transform": target.attrib["transform"]})
                    changed_paths.add(path_by_id[target_id])
                else:
                    raise ValueError("unsupported operation %r" % kind)
                report["changes"].append(change)
            except Exception as exc:
                report["errors"].append({"id": oid, "error": "%s: %s" % (type(exc).__name__, exc)})
        if report["errors"] and report["atomic"]:
            working = original
            report["applied_changes"] = []
            report["changes"] = []
            report["atomic_rollback"] = True
        else:
            report["applied_changes"] = copy.deepcopy(report["changes"])
            report["atomic_rollback"] = False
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
            "scope": "XML nodes/attributes/text preserved except explicit operation targets; byte formatting may change",
        }
        report["success"] = not report["errors"] and report["preservation"]["pass"]
    except Exception as exc:
        report["errors"].append({"error": "%s: %s" % (type(exc).__name__, exc)})
        report["success"] = False
    return report


def export_edited_svg(svg_path: Path, out_prefix: Path, report: Dict[str, Any]) -> None:
    """Convert real edited XML with an available renderer; record every attempt."""
    for fmt in ("png", "pdf"):
        target = Path(str(out_prefix) + "." + fmt)
        attempts = []
        success = False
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
                    attempt = {"converter": name, "command": command, "returncode": proc.returncode,
                               "stderr": proc.stderr.decode("utf-8", errors="replace")[-1000:]}
                    attempts.append(attempt)
                    if proc.returncode == 0 and target.is_file() and target.stat().st_size > 0:
                        success = True; break
                except Exception as exc:
                    attempts.append({"converter": name, "success": False, "error": "%s: %s" % (type(exc).__name__, exc)})
        report["exports"][fmt] = {"attempted": True, "success": success, "path": str(target), "attempts": attempts}
        if success:
            report["exports"][fmt]["sha256"] = sha256_file(target)
    report["exports"]["svg"] = {"attempted": False, "success": svg_path.is_file(), "path": str(svg_path),
                                "reason": "edited source SVG, not a conversion"}
    if svg_path.is_file():
        report["exports"]["svg"]["sha256"] = sha256_file(svg_path)


# ---------------------------------------------------------------------------
# Genuine export inspection (not existence-only checks)
# ---------------------------------------------------------------------------

def inspect_svg(path: Path) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "svg", "path": str(path), "pass": False}
    try:
        tree = parse_svg(path); root = tree.getroot()
        texts = ["".join(e.itertext()).strip() for e in root.iter() if local_tag(e) in ("text", "tspan")]
        texts = [x for x in texts if x]
        ids = svg_ids(root)
        layers = sorted(x for x in ids if x.startswith("layer-"))
        result.update({"bytes": path.stat().st_size, "sha256": sha256_file(path), "root_tag": local_tag(root),
                       "viewBox": root.attrib.get("viewBox"), "width": root.attrib.get("width"),
                       "height": root.attrib.get("height"), "text_count": len(texts),
                       "text_inventory": texts[:200], "id_count": len(ids), "layers": layers,
                       "unique_ids": len(ids) == len(set(ids))})
        result["pass"] = (result["root_tag"] == "svg" and result["bytes"] > 100 and result["unique_ids"]
                          and bool(result["viewBox"] or (result["width"] and result["height"])))
        result["editable_text_present"] = bool(texts)
        if not texts:
            result["warning"] = "No editable SVG text found; source may legitimately be path-only but text editing is unavailable."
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
                result["mode"] = image.mode
                result["dpi"] = image.info.get("dpi")
                result["channel_extrema"] = extrema
                result["stddev"] = stat.stddev
                result["nonblank"] = any(lo != hi for lo, hi in extrema) and max(stat.stddev) > 0.1
        except ImportError:
            result["nonblank"] = None
            result["warning"] = "Pillow unavailable: PNG structure decoded, pixel content not independently inspected"
        expected_ok = True
        if expected:
            ew, eh = round(expected["width"] * expected["dpi"]), round(expected["height"] * expected["dpi"])
            result["expected_pixels"] = [ew, eh]
            expected_ok = abs(width - ew) <= 1 and abs(height - eh) <= 1
        result["dimensions_as_declared"] = expected_ok
        result["pass"] = bool(width > 1 and height > 1 and expected_ok and result.get("nonblank") is not False)
        if result.get("nonblank") is None:
            result["pass"] = False
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def inspect_pdf(path: Path, work_dir: Optional[Path] = None) -> Dict[str, Any]:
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
        else:
            result["opens_with_pdfinfo"] = None
        fonts = shutil.which("pdffonts")
        if fonts:
            proc = subprocess.run([fonts, str(path)], capture_output=True, timeout=30)
            lines = proc.stdout.decode("utf-8", errors="replace").splitlines()
            font_rows = []
            for line in lines:
                match = re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
                if match:
                    font_rows.append({"row": line.strip(), "embedded": match.group(1) == "yes",
                                      "subset": match.group(2) == "yes", "unicode": match.group(3) == "yes"})
            result["fonts"] = font_rows
            result["all_fonts_embedded"] = bool(font_rows) and all(x["embedded"] for x in font_rows)
        else:
            result["all_fonts_embedded"] = None
        # Rasterize the actual PDF, then decode it, to catch blank/broken exports.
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
                result["rendered_preview"]["path"] = str(preview)
        open_ok = result.get("opens_with_pdfinfo") is not False
        fonts_ok = result.get("all_fonts_embedded") is not False
        preview_ok = result.get("pdf_preview_nonblank") is not False
        # If inspection tools are absent, do not call the export verified.
        inspected = result.get("opens_with_pdfinfo") is True and result.get("all_fonts_embedded") is not None
        result["pass"] = bool(open_ok and fonts_ok and preview_ok and inspected)
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def check_exports(prefix: Path, render_report: Dict[str, Any], work_dir: Path,
                  generated: bool) -> Dict[str, Any]:
    canvas = render_report.get("canvas") if generated else None
    results = {
        "svg": inspect_svg(Path(str(prefix) + ".svg")),
        "png": inspect_png(Path(str(prefix) + ".png"), canvas),
        "pdf": inspect_pdf(Path(str(prefix) + ".pdf"), work_dir),
    }
    if not generated:
        pdf = results["pdf"]
        # A raster PDF has no font objects by construction. For an edited SVG,
        # editable text is preserved in setup.svg; do not turn a valid, opened,
        # nonblank raster PDF into partial merely because pdffonts returns no rows.
        if (pdf.get("opens_with_pdfinfo") is True and pdf.get("pdf_preview_nonblank") is True and
                pdf.get("fonts") == [] and pdf.get("all_fonts_embedded") is False):
            pdf["all_fonts_embedded"] = None
            pdf["font_requirement"] = "not applicable: raster PDF; editable SVG supplied separately"
            pdf["raster_pdf_accepted"] = True
            pdf["warning"] = "PDF is raster-only; editable SVG remains the text/vector source."
            pdf["pass"] = True
            results.setdefault("warnings", []).append(pdf["warning"])
    results["pass"] = all(results[k].get("pass") is True for k in ("svg", "png", "pdf"))
    if generated:
        results["editable_text_pass"] = results["svg"].get("editable_text_present") is True
        font = render_report.get("font") or {}
        results["font_glyph_coverage_pass"] = not font.get("missing_glyphs")
        results["font_selected"] = font
        results["pass"] = results["pass"] and results["editable_text_pass"] and results["font_glyph_coverage_pass"]
    return results


def layout_validation(render_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    canvas = render_report.get("canvas") or {}
    positions = canvas.get("positions") or {}
    w, h = canvas.get("node_width", 2.05), canvas.get("node_height", 0.88)
    W, H = canvas.get("width", 0), canvas.get("height", 0)
    overflow = []
    boxes = {}
    for nid, pos in positions.items():
        x, y = pos
        box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        boxes[nid] = box
        if box[0] < 0 or box[1] < 0 or box[2] > W or box[3] > H:
            overflow.append(nid)
    overlaps = []
    ids = sorted(boxes)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            aa, bb = boxes[a], boxes[b]
            ix = min(aa[2], bb[2]) - max(aa[0], bb[0])
            iy = min(aa[3], bb[3]) - max(aa[1], bb[1])
            if ix > 0.01 and iy > 0.01:
                overlaps.append([a, b])
    skipped = render_report.get("skipped_edges") or []
    text_overflow = render_report.get("text_overflow") or []
    label_overflow = render_report.get("node_label_overflow") or []
    geometry = render_report.get("geometry") or {}
    edge_hits = geometry.get("edge_node_intersections") or []
    crossings = geometry.get("edge_crossings") or []
    contrast_records = (render_report.get("contrast") or {}).get("records") or []
    low_contrast = [r for r in contrast_records if not r.get("pass")]
    text_overlaps = render_report.get("text_overlaps") or []
    label_node_overlaps = render_report.get("label_node_overlaps") or []
    return [
        check("canvas_bounds", not overflow, "all node boxes must lie inside declared canvas", overflow),
        check("node_overlap", not overlaps, "node boxes must not overlap", overlaps),
        check("text_bounds", not text_overflow, "measured text extents must stay inside the canvas", text_overflow),
        check("node_label_fit", not label_overflow, "measured node labels must fit their editable shapes", label_overflow),
        check("text_overlap_review", not text_overlaps, "measured text overlaps require preview review but are not standalone completeness failures", text_overlaps, "warning"),
        check("label_node_overlap_review", not label_node_overlaps, "edge/milestone labels overlapping nodes require preview review", label_node_overlaps, "warning"),
        check("text_contrast", not low_contrast, "all measured text/background pairs meet WCAG 4.5:1", low_contrast),
        check("edge_node_clearance", not edge_hits, "review residual routed-edge intersections with non-incident nodes", edge_hits, "warning"),
        check("edge_crossing_review", not crossings, "residual edge crossings are visible review diagnostics, not completeness failures", crossings, "warning"),
        check("rendered_edge_completeness", not skipped, "invalid/unrendered edges are explicit failures", skipped),
    ]


# ---------------------------------------------------------------------------
# Result contract and one-command pipeline
# ---------------------------------------------------------------------------

def contract_fields(contract: Any) -> List[str]:
    if isinstance(contract, dict):
        return [str(k) for k in contract]
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append(item)
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if name:
                    fields.append(str(name))
        return fields
    return []


def artifact_paths(out_dir: Path) -> Dict[str, Optional[str]]:
    result = {}
    for name in ("setup.svg", "setup.png", "setup.pdf", "setup_spec.json", "mapping.json",
                 "validation.json", "render_report.json", "export_checks.json", "source_manifest.json", "changes.json"):
        path = out_dir / name
        result[name] = str(path) if path.is_file() else None
    return result


def semantic_contract_value(key: str, descriptor: Any, base: Dict[str, Any]) -> Tuple[Any, bool]:
    if key in base:
        return base[key], True
    low = (key + " " + (descriptor if isinstance(descriptor, str) else "")).lower()
    artifacts = base["artifacts"]
    svg = artifacts.get("setup.svg")
    exports = [artifacts.get("setup.png"), artifacts.get("setup.pdf")]
    exports = [x for x in exports if x]
    if any(x in low for x in ("editable", "source_file", "源文件", "可编辑")) or ("svg" in low and "source" in low):
        return svg, svg is not None
    if any(x in low for x in ("validation", "check", "qa", "核验", "检查")):
        return {"validation": artifacts.get("validation.json"), "exports": base["export_checks"]}, True
    if any(x in low for x in ("export", "png", "pdf", "preview", "导出", "预览")):
        if "png" in low and "pdf" not in low:
            return artifacts.get("setup.png"), artifacts.get("setup.png") is not None
        if "pdf" in low and "png" not in low:
            return artifacts.get("setup.pdf"), artifacts.get("setup.pdf") is not None
        return exports, bool(exports)
    if any(x in low for x in ("uncertainty", "limitations", "不确定", "限制")):
        return base["uncertainty"], True
    if any(x in low for x in ("change", "modification", "history", "修改", "变更")):
        return base["changes"], True
    if any(x in low for x in ("mapping", "数据映射")):
        return artifacts.get("mapping.json"), artifacts.get("mapping.json") is not None
    if any(x in low for x in ("source", "evidence", "provenance", "trace", "来源", "证据")):
        return base["sources"], True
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
        "main_result": artifacts.get("setup.svg"),
        "artifacts": artifacts,
        "sources": ([binder.results[k] for k in sorted(binder.results)] if binder else []),
        "uncertainty": list(dict.fromkeys(str(x) for x in uncertainties if str(x).strip())),
        "changes": changes,
        "validation": validation,
        "export_checks": export_checks,
        "human_confirmation": spec.get("human_confirmation", "not provided"),
        "scientific_judgement": {
            "performed_by": "native model / reviewer",
            "deterministic_script_scope": "source quote binding, topology/schema checks, declared data encoding, rendering and export inspection only",
            "scientific_correctness_claimed_by_export_pass": False,
        },
    }
    if extra_error:
        base["error"] = extra_error
    result = dict(base)
    values = spec.get("contract_values") or {}
    if not isinstance(values, dict):
        values = {}
    missing = []
    automatic = []
    overridden = []
    for key in contract_fields(contract):
        if key in ("case_id", "status"):
            result[key] = base[key]; automatic.append(key); continue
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
    result["run"] = {"schema_version": SCHEMA, "finished_utc": utc_now(),
                     "seconds": round(time.monotonic() - started, 4),
                     "tool": "setup_workbench.py", "network_used": False}
    if missing:
        result["uncertainty"].append("Unmapped output_contract fields need model-supplied contract_values: " + ", ".join(missing))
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
    prefix = out_dir / "setup"
    try:
        case = read_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json must contain an object")
        if not task_path.is_file():
            raise FileNotFoundError("task.md not found: %s" % task_path)
        task_text = task_path.read_text(encoding="utf-8")
        spec = normalise_spec(read_json(spec_path))
        if not isinstance(spec, dict):
            raise ValueError("setup_spec.json must contain an object")
    except Exception as exc:
        result = failure_result(out_dir, case, spec, started, "Unable to read actual case/task/spec: %s" % exc, exc)
        return result, 2
    contract = case.get("output_contract") or case.get("outputContract") or {}
    write_json(out_dir / "setup_spec.json", spec)
    write_json(work_dir / "task_snapshot.md.json", json.dumps({"path": str(task_path), "sha256": sha256_bytes(task_text.encode("utf-8"))}))
    binder = SourceBinder(spec, input_root)
    try:
        validation = validate_spec(spec, binder)
        mapping = build_mapping(spec, binder)
        write_json(out_dir / "mapping.json", mapping)
        write_json(out_dir / "validation.json", validation)
        write_json(out_dir / "source_manifest.json", {"input_root": str(input_root), "files": input_manifest(input_root),
                                                       "source_registry": validation.get("sources", []),
                                                       "registry_errors": binder.registry_errors})
        render_report: Dict[str, Any] = {"exports": {}}
        changes: List[str] = []
        uncertainties = [str(x) for x in spec.get("uncertainty") or []]
        if not case.get("case_id"):
            uncertainties.append("case_id missing from actual case.json; using spec value or 'unknown'")
        unjudgeable = bool(spec.get("unjudgeable"))
        if unjudgeable:
            reason = spec.get("unjudgeable_reason") or "Model marked the material insufficient/ambiguous for a defensible figure."
            uncertainties.append(reason)
            changes.append("No figure generated: source material marked unjudgeable; see uncertainty.")
            status = "unjudgeable"
            export_checks = {}
        else:
            fatal = any(c["name"] in ("mode", "node_ids") and not c["pass"] for c in validation["checks"])
            if not fatal:
                if spec.get("mode") in ("apparatus", "route"):
                    render_report = render_generated(spec, prefix)
                    generated = True
                    changes.append("Generated a new %s diagram from the declared source-bound specification." % spec["mode"])
                    changes.extend("%s export %s" % (fmt, "succeeded" if rec.get("success") else "failed")
                                   for fmt, rec in render_report.get("exports", {}).items())
                elif spec.get("mode") == "edit":
                    render_report = edit_svg(spec, binder, Path(str(prefix) + ".svg"))
                    generated = False
                    if Path(str(prefix) + ".svg").is_file():
                        export_edited_svg(Path(str(prefix) + ".svg"), prefix, render_report)
                    changes.extend("Applied %s to #%s" % (c["op"], c["target"]) for c in render_report.get("applied_changes", []))
                    if render_report.get("atomic_rollback"):
                        changes.append("Edit preflight failed; atomic rollback preserved the original SVG content.")
                else:
                    generated = False
                write_json(out_dir / "render_report.json", render_report)
                if generated:
                    validation["checks"].extend(layout_validation(render_report))
                if render_report.get("errors"):
                    validation["checks"].append(check("edit_execution", False, "one or more edits failed",
                                                      [x.get("error") for x in render_report["errors"]]))
                if render_report.get("preservation") is not None:
                    preservation = render_report["preservation"]
                    validation["checks"].append(check("source_preservation", preservation.get("pass") is True,
                                                      "IDs and all non-target direct XML content retained", preservation.get("unexpected_direct_node_changes", [])))
                export_checks = check_exports(prefix, render_report, work_dir, generated)
                write_json(out_dir / "export_checks.json", export_checks)
                write_json(work_dir / "export_checks.json", export_checks)
            else:
                export_checks = {}
                changes.append("Rendering stopped because fatal node/mode identifiers were invalid; see validation.json.")
            failed_checks = [c for c in validation["checks"] if not c["pass"] and c.get("severity") == "error"]
            for c in failed_checks:
                uncertainties.append("Validation %s: %s" % (c["name"], c["detail"]))
            for fmt in ("svg", "png", "pdf"):
                rec = export_checks.get(fmt) if isinstance(export_checks, dict) else None
                if isinstance(rec, dict) and not rec.get("pass"):
                    uncertainties.append("%s export inspection failed/incomplete: %s" %
                                         (fmt.upper(), rec.get("error") or rec.get("warning") or "see export_checks"))
            validation["error_count"] = len(failed_checks)
            validation["pass"] = not failed_checks
            write_json(out_dir / "validation.json", validation)
            contract = case.get("output_contract") or case.get("outputContract") or {}
            required = contract_fields(contract)
            supplied = spec.get("contract_values") if isinstance(spec.get("contract_values"), dict) else {}
            unmapped = []
            for key in required:
                if key in supplied or key in ("case_id", "status", "main_result", "artifacts", "sources", "uncertainty",
                                               "changes", "validation", "export_checks", "human_confirmation", "scientific_judgement"):
                    continue
                value, mapped = semantic_contract_value(key, contract.get(key) if isinstance(contract, dict) else None,
                                                        {"artifacts": artifact_paths(out_dir), "sources": [],
                                                         "uncertainty": uncertainties, "changes": changes, "export_checks": export_checks})
                if not mapped:
                    unmapped.append(key)
            complete = validation["pass"] and bool(export_checks.get("pass")) and not unmapped
            status = "success" if complete else "partial"
        change_record = {"schema_version": SCHEMA, "spec_sha256": canonical_hash(spec),
                         "actual_changes": changes, "edit_operations": render_report.get("applied_changes", []),
                         "source_preservation": render_report.get("preservation"),
                         "human_confirmation": spec.get("human_confirmation", "not provided")}
        write_json(out_dir / "changes.json", change_record)
        result = assemble_result(case, contract, spec, status, out_dir, binder, validation,
                                 export_checks, uncertainties, changes, started)
        write_json(out_dir / "result.json", result)
        return result, 0 if status == "success" else (4 if status == "unjudgeable" else 3)
    except Exception as exc:
        # A rendering/export bug must not erase honest partial artifacts.
        artifacts = artifact_paths(out_dir)
        status = "partial" if artifacts.get("setup.svg") else "failed"
        uncertainties = [str(x) for x in spec.get("uncertainty") or []]
        uncertainties.append("Pipeline exception: %s: %s" % (type(exc).__name__, exc))
        result = assemble_result(case, contract, spec, status, out_dir, binder,
                                 locals().get("validation", {"pass": False}), locals().get("export_checks", {}),
                                 uncertainties, locals().get("changes", []), started,
                                 {"type": type(exc).__name__, "message": str(exc)})
        write_json(out_dir / "result.json", result)
        if os.environ.get("SETUP_WORKBENCH_DEBUG"):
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
    parser = argparse.ArgumentParser(description="Source-bound editable apparatus/route diagram workbench")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scaffold"); p.add_argument("--mode", choices=MODES, default="apparatus"); p.add_argument("--out")
    p = sub.add_parser("validate"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("map"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("render"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="setup"); p.add_argument("--report")
    p = sub.add_parser("edit"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="setup"); p.add_argument("--report")
    p = sub.add_parser("check-exports"); p.add_argument("--prefix", default="setup"); p.add_argument("--report"); p.add_argument("--work-dir", default=".")
    p = sub.add_parser("run")
    p.add_argument("--case", default="/input/case.json"); p.add_argument("--task", default="/input/task.md")
    p.add_argument("--spec", default="/app/work/setup_spec.json"); p.add_argument("--input-root", default="/input")
    p.add_argument("--work-dir", default="/app/work"); p.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args(argv)
    started = time.monotonic()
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
                if spec.get("mode") not in ("apparatus", "route"):
                    raise ValueError("render requires apparatus/route mode")
                payload = render_generated(spec, prefix)
            else:
                if spec.get("mode") != "edit":
                    raise ValueError("edit requires edit mode")
                payload = edit_svg(spec, binder, Path(str(prefix) + ".svg"))
                if Path(str(prefix) + ".svg").is_file():
                    export_edited_svg(Path(str(prefix) + ".svg"), prefix, payload)
            code = 0
        elif args.cmd == "check-exports":
            report = read_json(Path(args.report)) if args.report else {"exports": {}}
            payload = check_exports(Path(args.prefix), report, Path(args.work_dir),
                                    bool(report.get("mode") in ("apparatus", "route")))
            code = 0 if payload.get("pass") else 3
        else:
            result, code = run_pipeline(Path(args.case), Path(args.task), Path(args.spec), Path(args.input_root),
                                        Path(args.work_dir), Path(args.out_dir))
            print(json.dumps({"ok": code == 0, "status": result.get("status"), "case_id": result.get("case_id"),
                              "result": str(Path(args.out_dir) / "result.json"), "exit_code": code}, ensure_ascii=False))
            return code
        text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
        out = getattr(args, "out", None) or getattr(args, "report", None) if args.cmd in ("render", "edit", "check-exports") else getattr(args, "out", None)
        if out:
            atomic_text(Path(out), text)
            print(json.dumps({"ok": code == 0, "out": out, "step": args.cmd}, ensure_ascii=False))
        else:
            print(text, end="")
        return code
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        if os.environ.get("SETUP_WORKBENCH_DEBUG"):
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
