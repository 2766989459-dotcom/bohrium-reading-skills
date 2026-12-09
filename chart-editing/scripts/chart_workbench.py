#!/usr/bin/env python3
"""Source-bound scientific chart generation and source-preserving SVG editing.

The model reads the case and writes chart_spec.json.  This program reads the
actual CSV/JSON cells, uses those cells (never copied spec values) for drawing,
checks rendered geometry against the cells, writes editable SVG + real PNG/PDF,
inspects the exports, and assembles a Harbor-contract-complete result.json.

Primary command:
  python3 chart_workbench.py run --case /input/case.json --task /input/task.md \
    --spec /app/work/chart_spec.json --input-root /input \
    --work-dir /app/work --out-dir /app/output

No official case, whiteboard, score, or pre-generated answer is embedded here.
"""
from __future__ import annotations

import argparse
import copy
import csv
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

SCHEMA = "chart-workbench/2.0"
CHART_TYPES = ("bar", "line", "scatter", "boxplot", "heatmap")
MODES = ("chart", "edit")
PALETTE = ("#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00",
           "#56B4E9", "#F0E442", "#000000")
HEX_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
SAFE_ID = re.compile(r"^[A-Za-z0-9_.-]+$")
SVG_NS = "http://www.w3.org/2000/svg"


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


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(tmp_name, path)
    finally:
        tmp = Path(tmp_name)
        if tmp.exists():
            tmp.unlink()


def json_default(value: Any) -> Any:
    # Matplotlib/NumPy artists may expose scalar subclasses; preserve their value.
    if hasattr(value, "item") and callable(value.item):
        return value.item()
    if isinstance(value, Path):
        return str(value)
    raise TypeError("Object of type %s is not JSON serializable" % type(value).__name__)


def write_json(path: Path, value: Any) -> None:
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, default=json_default) + "\n")


def norm_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def finite_number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def numeric_equal(a: Any, b: Any, tolerance: float = 1e-10) -> bool:
    aa, bb = finite_number(a), finite_number(b)
    return aa is not None and bb is not None and math.isclose(aa, bb, rel_tol=tolerance, abs_tol=tolerance)


def source_refs(item: Dict[str, Any]) -> List[str]:
    value = item.get("source_ids", item.get("evidence_source"))
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(x, str) for x in value):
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


def pointer_child(pointer: str, token: Any) -> str:
    escaped = str(token).replace("~", "~0").replace("/", "~1")
    base = "" if pointer in ("", "/") else pointer
    return base + "/" + escaped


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
    """Verify verbatim evidence quotes against actual input bytes."""

    def __init__(self, spec: Dict[str, Any], input_root: Path):
        self.input_root = input_root.resolve()
        raw = spec.get("sources") or []
        if isinstance(raw, dict):
            records = []
            for key, value in raw.items():
                record = dict(value or {})
                record.setdefault("id", key)
                records.append(record)
        else:
            records = [dict(x) for x in raw if isinstance(x, dict)]
        self.records = records
        self.by_id: Dict[str, Dict[str, Any]] = {}
        self.results: Dict[str, Dict[str, Any]] = {}
        self.registry_errors: List[str] = []
        for index, record in enumerate(records, 1):
            sid = str(record.get("id") or "S%d" % index)
            if sid in self.by_id:
                self.registry_errors.append("duplicate source id: %s" % sid)
            else:
                record["id"] = sid
                self.by_id[sid] = record

    def verify_all(self) -> None:
        for sid, record in self.by_id.items():
            self.results[sid] = self._verify(record)

    def _verify(self, record: Dict[str, Any]) -> Dict[str, Any]:
        out: Dict[str, Any] = {"id": record["id"], "file": record.get("file"),
                               "quote": record.get("quote"), "page": record.get("page"),
                               "locator": record.get("locator"), "json_pointer": record.get("json_pointer"),
                               "verified": False}
        try:
            path = safe_input_path(self.input_root, record.get("file"))
            out["sha256"] = sha256_file(path)
            out["bytes"] = path.stat().st_size
            declared = record.get("version") or record.get("sha256")
            if declared and declared != out["sha256"]:
                raise ValueError("declared source version does not match actual SHA-256")
            quote = record.get("quote")
            if not isinstance(quote, str) or len(norm_text(quote)) < 2:
                raise ValueError("a verbatim quote of at least 2 non-space characters is required")
            pages = None
            if path.suffix.lower() == ".pdf":
                pages, extractor = extract_pdf(path)
                out["extractor"] = extractor
                out["page_count"] = len(pages)
                page = record.get("page")
                if page is not None:
                    if not isinstance(page, int) or not (1 <= page <= len(pages)):
                        raise ValueError("PDF page is outside the actual document")
                    text = pages[page - 1]
                else:
                    text = "\n".join(pages)
            else:
                text = path.read_bytes().decode("utf-8-sig")
                if path.suffix.lower() == ".json" and record.get("json_pointer"):
                    selected = json_pointer(json.loads(text), str(record["json_pointer"]))
                    text = selected if isinstance(selected, str) else json.dumps(selected, ensure_ascii=False)
            locator = record.get("locator") or {}
            lines = locator.get("lines") if isinstance(locator, dict) else None
            if lines is not None:
                if (not isinstance(lines, list) or len(lines) != 2 or
                        not all(isinstance(x, int) and x > 0 for x in lines) or lines[0] > lines[1]):
                    raise ValueError("locator.lines must be [start,end], one-based")
                actual = text.splitlines()
                if lines[1] > len(actual):
                    raise ValueError("line locator is outside the actual source")
                text = "\n".join(actual[lines[0] - 1:lines[1]])
            if norm_text(quote) not in norm_text(text):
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
        bindings = []
        for ref in source_refs(item):
            bindings.append(copy.deepcopy(self.results.get(ref, {"id": ref, "verified": False,
                                                                  "error": "source id is not registered"})))
        return bindings

    def refs_valid(self, item: Dict[str, Any]) -> bool:
        refs = source_refs(item)
        return bool(refs) and all(self.results.get(ref, {}).get("verified") for ref in refs)


# ---------------------------------------------------------------------------
# Actual CSV/JSON cell binding
# ---------------------------------------------------------------------------

def parse_rows(value: Any, available: int) -> List[int]:
    if value is None or value == "all":
        return list(range(1, available + 1))
    if isinstance(value, int) and not isinstance(value, bool):
        rows = [value]
    elif isinstance(value, str):
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", value)
        if not match:
            raise ValueError("rows must be 'all', an integer, [integers], or 'start-end'")
        start = int(match.group(1)); end = int(match.group(2) or start)
        rows = list(range(start, end + 1))
    elif isinstance(value, list) and all(isinstance(x, int) and not isinstance(x, bool) for x in value):
        rows = list(value)
    else:
        raise ValueError("rows must be 'all', an integer, [integers], or 'start-end'")
    if not rows or any(x < 1 or x > available for x in rows) or len(set(rows)) != len(rows):
        raise ValueError("rows contain duplicate or out-of-range one-based record indices")
    return rows


def parse_csv_number(raw: Any) -> float:
    if raw is None or isinstance(raw, bool):
        raise ValueError("missing/non-numeric cell")
    text = str(raw).strip()
    if not text:
        raise ValueError("empty numeric cell")
    # Commas are accepted only as conventional thousands separators.
    if "," in text:
        if not re.fullmatch(r"[-+]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:[eE][-+]?\d+)?", text):
            raise ValueError("non-numeric cell %r" % raw)
        text = text.replace(",", "")
    number = finite_number(text)
    if number is None:
        raise ValueError("non-finite/non-numeric cell %r" % raw)
    return number


class DataBinder:
    """Load values from real CSV/JSON; rows are one-based data records.

    CSV record 1 is the first row after the header; its physical line is also
    recorded. JSON records are one-based entries in the selected array (or in a
    selected column array). No value is inferred from a filename or chart label.
    """

    def __init__(self, input_root: Path):
        self.input_root = input_root.resolve()
        self.files: Dict[str, Dict[str, Any]] = {}
        self.cache: Dict[str, Any] = {}

    def _load(self, ref: Dict[str, Any]) -> Tuple[str, Path, Any]:
        if not isinstance(ref, dict):
            raise ValueError("data source must be an object with file/column/rows")
        path = safe_input_path(self.input_root, ref.get("file"))
        rel = str(path.relative_to(self.input_root))
        if rel not in self.files:
            self.files[rel] = {"file": rel, "sha256": sha256_file(path), "bytes": path.stat().st_size}
        if rel not in self.cache:
            if path.suffix.lower() == ".csv":
                with path.open("r", encoding="utf-8-sig", newline="") as handle:
                    sample = handle.read(4096); handle.seek(0)
                    try:
                        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
                    except csv.Error:
                        dialect = csv.excel
                    reader = csv.reader(handle, dialect)
                    try:
                        header = next(reader)
                    except StopIteration:
                        raise ValueError("CSV has no header")
                    if not header or any(not str(x).strip() for x in header) or len(set(header)) != len(header):
                        raise ValueError("CSV header must be non-empty and unique")
                    records = []
                    for values in reader:
                        if not values or all(not str(x).strip() for x in values):
                            continue
                        if len(values) != len(header):
                            raise ValueError("CSV record ending at line %d has %d fields, expected %d" %
                                             (reader.line_num, len(values), len(header)))
                        records.append({"values": dict(zip(header, values)), "csv_line": reader.line_num})
                    self.cache[rel] = {"kind": "csv", "header": header, "records": records}
            elif path.suffix.lower() == ".json":
                self.cache[rel] = {"kind": "json", "document": json.loads(path.read_text(encoding="utf-8-sig"))}
            else:
                raise ValueError("numeric data binding supports only .csv and .json: %s" % rel)
        return rel, path, self.cache[rel]

    def extract(self, ref: Dict[str, Any], numeric: bool = True) -> List[Dict[str, Any]]:
        rel, _, loaded = self._load(ref)
        column = ref.get("column")
        pointer = str(ref.get("json_pointer", ""))
        bindings = []
        if loaded["kind"] == "csv":
            if not isinstance(column, str) or column not in loaded["header"]:
                raise ValueError("CSV column %r not found in %s" % (column, rel))
            records = loaded["records"]
            for record_index in parse_rows(ref.get("rows"), len(records)):
                record = records[record_index - 1]
                raw = record["values"][column]
                value = parse_csv_number(raw) if numeric else str(raw)
                bindings.append({"value": value, "raw": raw,
                                 "source": {"file": rel, "sha256": self.files[rel]["sha256"],
                                            "column": column, "record": record_index,
                                            "csv_line": record["csv_line"]}})
            return bindings
        selected = json_pointer(loaded["document"], pointer)
        if isinstance(selected, dict):
            if column not in selected or not isinstance(selected[column], list):
                raise ValueError("JSON pointer must select an array, or an object containing the column array")
            array = selected[column]
            base_pointer = pointer_child(pointer, column)
            object_records = False
        elif isinstance(selected, list):
            array = selected
            base_pointer = "" if pointer == "/" else pointer
            object_records = bool(array) and all(isinstance(x, dict) for x in array)
            if object_records and not isinstance(column, str):
                raise ValueError("column is required for a JSON array of objects")
        else:
            raise ValueError("JSON pointer must select an array or an object of arrays")
        for record_index in parse_rows(ref.get("rows"), len(array)):
            item = array[record_index - 1]
            if object_records:
                if column not in item:
                    raise ValueError("JSON column %r missing at record %d" % (column, record_index))
                raw = item[column]
                full_pointer = pointer_child(pointer_child(base_pointer, record_index - 1), column)
            else:
                if column is not None and not isinstance(selected, dict):
                    raise ValueError("a scalar JSON array does not take a column")
                raw = item
                full_pointer = pointer_child(base_pointer, record_index - 1)
            value = parse_csv_number(raw) if numeric else str(raw)
            bindings.append({"value": value, "raw": raw,
                             "source": {"file": rel, "sha256": self.files[rel]["sha256"],
                                        "column": column, "record": record_index,
                                        "json_pointer": full_pointer}})
        return bindings

    def extract_matrix(self, ref: Dict[str, Any]) -> Tuple[List[List[Dict[str, Any]]], List[str]]:
        columns = ref.get("columns")
        if not isinstance(columns, list) or not columns or not all(isinstance(x, str) for x in columns):
            raise ValueError("matrix_source.columns must be a non-empty list of actual column names")
        column_values = []
        for column in columns:
            one = dict(ref); one.pop("columns", None); one["column"] = column
            column_values.append(self.extract(one, numeric=True))
        lengths = {len(x) for x in column_values}
        if len(lengths) != 1:
            raise ValueError("matrix columns resolve to different row counts")
        matrix = []
        for row_index in range(next(iter(lengths))):
            matrix.append([column_values[col_index][row_index] for col_index in range(len(columns))])
        return matrix, columns


# ---------------------------------------------------------------------------
# Specification normalisation and resolution
# ---------------------------------------------------------------------------
def build_scaffold(mode: str = "chart", chart_type: str = "bar") -> Dict[str, Any]:
    if mode == "edit":
        return {"schema_version": SCHEMA, "mode": "edit", "source_svg": "original.svg", "atomic": True,
                "sources": [{"id": "T1", "file": "task.md", "quote": "<verbatim requested edit>"}],
                "operations": [{"id": "O1", "op": "set_style", "target": "<unique XML id>",
                                "name": "fill", "expected": "#0072B2", "value": "#D55E00",
                                "evidence_source": "T1"}],
                "contract_values": {}, "uncertainty": [], "human_confirmation": "not provided"}
    base: Dict[str, Any] = {
        "schema_version": SCHEMA, "mode": "chart", "chart_type": chart_type,
        "title": "<figure title>",
        "sources": [{"id": "M1", "file": "methods.md", "quote": "<verbatim axis/error/sample-size evidence>"}],
        "style": {"width": 7.0, "height": 4.8, "dpi": 300, "font_family": None,
                  "font_size": 9, "line_width": 0.8, "png_color_mode": "RGB", "transparent": False},
        "x_axis": {"label": "<x label>", "unit": None, "scale": "linear", "evidence_source": "M1"},
        "y_axis": {"label": "<y label>", "unit": "<unit or null>", "scale": "linear", "evidence_source": "M1"},
        "contract_values": {}, "uncertainty": [], "blocking_uncertainty": [],
        "human_confirmation": "not provided"
    }
    if chart_type in ("bar", "line"):
        base.update({"category_source": {"file": "data.csv", "column": "time", "rows": [1, 2, 3]},
                     "categories": ["<optional copied values; verified, never used as authority>"],
                     "series": [{"id": "s1", "name": "Control", "color": PALETTE[0],
                                 "source": {"file": "data.csv", "column": "control_mean", "rows": [1, 2, 3]},
                                 "error_source": {"file": "data.csv", "column": "control_sem", "rows": [1, 2, 3]},
                                 "error_type": "sem"}],
                     "sample_size": {"n": 3, "evidence_source": "M1"}, "legend": ["Control"]})
    elif chart_type == "scatter":
        base.update({"series": [{"id": "s1", "name": "Cohort A", "color": PALETTE[0],
                                  "x_source": {"file": "data.json", "json_pointer": "/records", "column": "x", "rows": "all"},
                                  "y_source": {"file": "data.json", "json_pointer": "/records", "column": "y", "rows": "all"}}],
                     "legend": ["Cohort A"]})
    elif chart_type == "boxplot":
        base["distributions"] = [{"id": "d1", "label": "Control",
                                  "source": {"file": "data.json", "json_pointer": "/control", "rows": "all"}}]
    else:
        base.update({"matrix_source": {"file": "data.csv", "columns": ["geneA", "geneB"], "rows": "all"},
                     "row_label_source": {"file": "data.csv", "column": "sample", "rows": "all"},
                     "color_scale": {"label": "Expression", "unit": "a.u.", "scale": "linear",
                                     "cmap": "viridis", "vmin": None, "vmax": None, "evidence_source": "M1"}})
    return base


def normalise_spec(original: Dict[str, Any]) -> Dict[str, Any]:
    spec = copy.deepcopy(original)
    spec.setdefault("schema_version", SCHEMA)
    spec.setdefault("mode", "chart")
    categories = spec.get("categories")
    if isinstance(categories, dict):
        spec["categories"] = categories.get("values") or []
        spec.setdefault("category_source", categories.get("source"))
    for index, series in enumerate(spec.get("series") or [], 1):
        if not isinstance(series, dict):
            continue
        series.setdefault("id", "s%d" % index)
        series.setdefault("color", PALETTE[(index - 1) % len(PALETTE)])
        source = series.get("source") or {}
        if not series.get("name"):
            series["name"] = source.get("column") or "Series %d" % index
        if spec.get("chart_type") == "scatter":
            if not series.get("x_source") and source.get("x_column"):
                series["x_source"] = {**source, "column": source["x_column"]}
            if not series.get("y_source") and source.get("y_column"):
                series["y_source"] = {**source, "column": source["y_column"]}
    for index, dist in enumerate(spec.get("distributions") or [], 1):
        if isinstance(dist, dict):
            dist.setdefault("id", "d%d" % index)
    for index, operation in enumerate(spec.get("operations") or [], 1):
        if isinstance(operation, dict):
            operation.setdefault("id", "O%d" % index)
    return spec


def compare_provided(provided: Any, actual: List[Dict[str, Any]], label: str,
                     numeric: bool, mismatches: List[Dict[str, Any]]) -> None:
    if provided is None:
        return
    if not isinstance(provided, list) or len(provided) != len(actual):
        mismatches.append({"field": label, "reason": "length/type differs from resolved source",
                           "provided": provided, "actual_count": len(actual)})
        return
    for index, (given, bound) in enumerate(zip(provided, actual), 1):
        same = numeric_equal(given, bound["value"], 1e-12) if numeric else norm_text(given) == norm_text(bound["value"])
        if not same:
            mismatches.append({"field": label, "index": index, "provided": given,
                               "actual_source_value": bound["value"], "source": bound["source"]})


def resolve_chart(spec: Dict[str, Any], binder: DataBinder) -> Tuple[Dict[str, Any], List[str], List[Dict[str, Any]]]:
    resolved = copy.deepcopy(spec)
    errors: List[str] = []
    mismatches: List[Dict[str, Any]] = []
    ctype = spec.get("chart_type")

    # Use original objects for provided-value comparisons; resolution always overwrites the working copy.
    original_series = spec.get("series") or []
    for index, series in enumerate(resolved.get("series") or []):
        original = original_series[index] if index < len(original_series) else {}
        sid = series.get("id", "s%d" % (index + 1))
        fields = [("values", "source")] if ctype in ("bar", "line") else []
        if ctype == "scatter":
            fields = [("x", "x_source"), ("y", "y_source")]
        for key, source_key in fields:
            try:
                bound = binder.extract(series.get(source_key), numeric=True)
                series["_" + key + "_bindings"] = bound
                compare_provided(original.get(key), bound, sid + "." + key, True, mismatches)
                series[key] = [x["value"] for x in bound]
            except Exception as exc:
                errors.append("%s.%s: %s" % (sid, source_key, exc))
        if series.get("color_source") is not None:
            try:
                bound = binder.extract(series.get("color_source"), numeric=True)
                series["_color_value_bindings"] = bound
                compare_provided(original.get("color_values"), bound, sid + ".color_values", True, mismatches)
                series["color_values"] = [x["value"] for x in bound]
            except Exception as exc:
                errors.append("%s.color_source: %s" % (sid, exc))
        # Symmetric or asymmetric measured errors must also be bound to cells.
        try:
            if series.get("error_source") is not None:
                bound = binder.extract(series.get("error_source"), numeric=True)
                series["_error_bindings"] = bound
                compare_provided(original.get("errors"), bound, sid + ".errors", True, mismatches)
                series["errors"] = [x["value"] for x in bound]
            elif series.get("lower_error_source") is not None or series.get("upper_error_source") is not None:
                lower = binder.extract(series.get("lower_error_source"), numeric=True)
                upper = binder.extract(series.get("upper_error_source"), numeric=True)
                series["_lower_error_bindings"] = lower; series["_upper_error_bindings"] = upper
                provided = original.get("errors")
                if provided is not None:
                    if not isinstance(provided, list) or any(not isinstance(x, list) or len(x) != 2 for x in provided):
                        mismatches.append({"field": sid + ".errors", "reason": "asymmetric errors need [[lower,upper], ...]"})
                    else:
                        compare_provided([x[0] for x in provided], lower, sid + ".errors.lower", True, mismatches)
                        compare_provided([x[1] for x in provided], upper, sid + ".errors.upper", True, mismatches)
                series["error_lower"] = [x["value"] for x in lower]
                series["error_upper"] = [x["value"] for x in upper]
                series.pop("errors", None)
            elif original.get("errors") is not None:
                errors.append("%s.errors: copied error values without error_source are not drawable" % sid)
        except Exception as exc:
            errors.append("%s.error_source: %s" % (sid, exc))

    if ctype in ("bar", "line"):
        try:
            bound = binder.extract(spec.get("category_source"), numeric=False)
            resolved["_category_bindings"] = bound
            compare_provided(spec.get("categories"), bound, "categories", False, mismatches)
            resolved["categories"] = [x["value"] for x in bound]
        except Exception as exc:
            errors.append("category_source: %s" % exc)
    elif ctype == "boxplot":
        resolved_distributions = copy.deepcopy(spec.get("distributions") or [])
        for index, dist in enumerate(resolved_distributions):
            try:
                bound = binder.extract(dist.get("source"), numeric=True)
                dist["_value_bindings"] = bound
                compare_provided((spec.get("distributions") or [])[index].get("values"), bound,
                                 dist.get("id", "d%d" % index) + ".values", True, mismatches)
                dist["values"] = [x["value"] for x in bound]
            except Exception as exc:
                errors.append("%s.source: %s" % (dist.get("id", index), exc))
        resolved["distributions"] = resolved_distributions
    elif ctype == "heatmap":
        try:
            matrix, columns = binder.extract_matrix(spec.get("matrix_source"))
            resolved["_matrix_bindings"] = matrix
            compare_provided([v for row in (spec.get("matrix") or []) for v in row] if spec.get("matrix") is not None else None,
                             [v for row in matrix for v in row], "matrix", True, mismatches)
            resolved["matrix"] = [[x["value"] for x in row] for row in matrix]
            resolved["col_labels"] = columns
            if spec.get("col_labels") is not None and [str(x) for x in spec["col_labels"]] != columns:
                mismatches.append({"field": "col_labels", "provided": spec["col_labels"], "actual_source_value": columns})
        except Exception as exc:
            errors.append("matrix_source: %s" % exc)
        try:
            labels = binder.extract(spec.get("row_label_source"), numeric=False)
            resolved["_row_label_bindings"] = labels
            compare_provided(spec.get("row_labels"), labels, "row_labels", False, mismatches)
            resolved["row_labels"] = [x["value"] for x in labels]
        except Exception as exc:
            errors.append("row_label_source: %s" % exc)
    return resolved, errors, mismatches


# ---------------------------------------------------------------------------
# Deterministic scientific-chart checks (not a substitute for model judgement)
# ---------------------------------------------------------------------------
def check(name: str, passed: bool, detail: str, items: Optional[List[Any]] = None,
          severity: str = "error") -> Dict[str, Any]:
    if items is None:
        bounded: List[Any] = []
    elif isinstance(items, list):
        bounded = items[:100]
    else:
        bounded = [items]
    return {"name": name, "pass": bool(passed), "severity": severity,
            "detail": detail, "items": bounded}


def duplicates(values: Sequence[Any]) -> List[Any]:
    seen, result = set(), []
    for value in values:
        if value in seen and value not in result:
            result.append(value)
        seen.add(value)
    return result


def axis_unit_problems(spec: Dict[str, Any], binder: SourceBinder) -> List[str]:
    problems = []
    axes = [("x_axis", spec.get("x_axis") or {}), ("y_axis", spec.get("y_axis") or {})]
    if spec.get("chart_type") == "heatmap":
        axes.append(("color_scale", spec.get("color_scale") or {}))
    for name, axis in axes:
        unit = axis.get("unit")
        if unit in (None, ""):
            continue
        bindings = binder.bindings_for(axis)
        if not bindings or not all(x.get("verified") for x in bindings):
            problems.append("%s.unit %r lacks a verified evidence_source" % (name, unit))
        elif not any(norm_text(unit) in norm_text(x.get("quote")) for x in bindings):
            problems.append("%s.unit %r not found in its evidence quote" % (name, unit))
    return problems


def legend_declaration(spec: Dict[str, Any]) -> Tuple[bool, Optional[List[str]]]:
    legend = spec.get("legend")
    if legend is False or (isinstance(legend, dict) and legend.get("show") is False):
        return False, None
    if isinstance(legend, list):
        labels = [x.get("label") if isinstance(x, dict) else x for x in legend]
        return True, [str(x) for x in labels]
    if isinstance(legend, dict) and isinstance(legend.get("labels"), list):
        return True, [str(x) for x in legend["labels"]]
    return True, None


def sample_n(spec: Dict[str, Any], series: Dict[str, Any]) -> Any:
    sample = series.get("sample_size", spec.get("sample_size"))
    if isinstance(sample, dict):
        return sample.get("n")
    return sample


def quote_has_number(bindings: List[Dict[str, Any]], value: Any) -> bool:
    pattern = re.compile(r"[-+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")
    for binding in bindings:
        for token in pattern.findall(str(binding.get("quote") or "")):
            if numeric_equal(value, token.replace(",", ""), 1e-12):
                return True
    return False


def validate_chart(spec: Dict[str, Any], resolved: Dict[str, Any], binder: SourceBinder,
                   resolution_errors: List[str], mismatches: List[Dict[str, Any]]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    ctype = spec.get("chart_type")
    checks.append(check("mode", spec.get("mode") == "chart", "mode must be chart for data rendering"))
    checks.append(check("chart_type", ctype in CHART_TYPES, "supported: " + ", ".join(CHART_TYPES), [str(ctype)]))
    checks.append(check("source_data_resolution", not resolution_errors,
                        "actual CSV/JSON cells resolved; copied values are never authoritative", resolution_errors))
    checks.append(check("provided_value_fidelity", not mismatches,
                        "optional copied values/labels match actual source cells", mismatches))
    binder.verify_all()
    registry_bad = [sid for sid, rec in binder.results.items() if not rec.get("verified")]
    checks.append(check("evidence_registry", not registry_bad and not binder.registry_errors,
                        "%d registered evidence quotes; empty registry is allowed for data-only charts" % len(binder.results),
                        registry_bad + binder.registry_errors))
    unit_problems = axis_unit_problems(spec, binder)
    checks.append(check("axis_unit_binding", not unit_problems,
                        "declared units occur in their own verified evidence quotes", unit_problems))
    axis_missing = []
    if ctype != "heatmap":
        for key in ("x_axis", "y_axis"):
            if not norm_text((spec.get(key) or {}).get("label")):
                axis_missing.append(key + ".label")
    else:
        if not norm_text((spec.get("color_scale") or {}).get("label")):
            axis_missing.append("color_scale.label")
    checks.append(check("axis_labels", not axis_missing, "axis/colorbar labels required", axis_missing))
    if ctype == "heatmap":
        checks.append(check("colorbar_declaration", bool((spec.get("color_scale") or {}).get("cmap")),
                            "heatmap needs explicit cmap and color-scale label"))
    shape_problems: List[str] = []
    error_problems: List[str] = []
    scale_problems: List[str] = []
    names: List[str] = []
    style_problems: List[str] = []
    series = resolved.get("series") or []
    if ctype in ("bar", "line"):
        categories = resolved.get("categories") or []
        if not categories:
            shape_problems.append("categories are empty")
        for item in series:
            sid = item.get("id")
            if len(item.get("values") or []) != len(categories):
                shape_problems.append("%s value count != category count" % sid)
    if ctype == "scatter":
        for item in series:
            if not item.get("x") or len(item.get("x") or []) != len(item.get("y") or []):
                shape_problems.append("%s x/y are empty or have different lengths" % item.get("id"))
    if ctype in ("bar", "line", "scatter"):
        if not series:
            shape_problems.append("at least one series is required")
        ids = [x.get("id") for x in series]
        if any(not isinstance(x, str) or not SAFE_ID.match(x) for x in ids) or duplicates(ids):
            shape_problems.append("series ids must be unique safe strings")
        names = [str(x.get("name", "")) for x in series]
        if any(not norm_text(x) for x in names) or duplicates(names):
            style_problems.append("series names must be non-empty and unique")
        for item in series:
            sid = item.get("id")
            if not HEX_COLOR.match(str(item.get("color", ""))):
                style_problems.append("%s color must be #RRGGBB" % sid)
            count = len(item.get("values") or []) if ctype in ("bar", "line") else len(item.get("x") or [])
            errors = item.get("errors")
            lower, upper = item.get("error_lower"), item.get("error_upper")
            if errors is not None and (len(errors) != count or any(finite_number(x) is None or float(x) < 0 for x in errors)):
                error_problems.append("%s symmetric errors must be finite, nonnegative and match values" % sid)
            if lower is not None or upper is not None:
                if (lower is None or upper is None or len(lower) != count or len(upper) != count or
                        any(finite_number(x) is None or float(x) < 0 for x in lower + upper)):
                    error_problems.append("%s asymmetric errors must be finite, nonnegative and match values" % sid)
            if errors is not None or lower is not None:
                if not norm_text(item.get("error_type", spec.get("error_type"))):
                    error_problems.append("%s error_type is required (never infer SEM/SD/CI)" % sid)
                n = sample_n(spec, item)
                n_values = n if isinstance(n, list) else [n]
                if not n_values or any(not isinstance(x, int) or isinstance(x, bool) or x <= 0 for x in n_values):
                    error_problems.append("%s positive sample_size n is required with error bars" % sid)
                sample = item.get("sample_size", spec.get("sample_size"))
                sample_bindings = binder.bindings_for(sample) if isinstance(sample, dict) else []
                if not isinstance(sample, dict) or not binder.refs_valid(sample):
                    error_problems.append("%s sample_size needs verified evidence_source" % sid)
                elif not all(quote_has_number(sample_bindings, x) for x in n_values):
                    error_problems.append("%s sample_size n does not occur in its own evidence quote" % sid)
                error_type = item.get("error_type", spec.get("error_type"))
                error_bindings = binder.bindings_for(item)
                if not error_bindings or not all(x.get("verified") for x in error_bindings):
                    error_problems.append("%s error_type needs series evidence_source" % sid)
                elif not any(norm_text(error_type).lower() in norm_text(x.get("quote")).lower() for x in error_bindings):
                    error_problems.append("%s error_type %r does not occur in its evidence quote" % (sid, error_type))
            if item.get("color_values") is not None and len(item.get("color_values") or []) != count:
                shape_problems.append("%s color value count != point count" % sid)
        show_legend, declared = legend_declaration(spec)
        if len(series) > 1 and not show_legend:
            style_problems.append("multiple series require a legend")
        if declared is not None and declared != names:
            style_problems.append("legend labels/order must exactly equal series names/order")
        for i, first in enumerate(series):
            for second in series[i + 1:]:
                if (first.get("color") == second.get("color") and
                        first.get("marker", "o") == second.get("marker", "o") and
                        first.get("linestyle", "-") == second.get("linestyle", "-")):
                    style_problems.append("series %s/%s need distinct color or redundant marker/linestyle" %
                                          (first.get("id"), second.get("id")))
    if ctype == "boxplot":
        distributions = resolved.get("distributions") or []
        if not distributions or any(not x.get("values") for x in distributions):
            shape_problems.append("boxplot needs one or more non-empty bound distributions")
        labels = [str(x.get("label", "")) for x in distributions]
        if any(not norm_text(x) for x in labels) or duplicates(labels):
            shape_problems.append("distribution labels must be non-empty and unique")
    if ctype == "heatmap":
        matrix = resolved.get("matrix") or []
        rows, cols = resolved.get("row_labels") or [], resolved.get("col_labels") or []
        if not matrix or len(matrix) != len(rows) or any(len(row) != len(cols) for row in matrix):
            shape_problems.append("matrix shape must equal row_label count × source column count")
    # Actual scales are also audited after rendering. Reject invalid domains before silent clipping.
    for axis_name in ("x_axis", "y_axis"):
        axis = spec.get(axis_name) or {}
        scale = axis.get("scale", "linear")
        if scale not in ("linear", "log", "symlog"):
            scale_problems.append("%s scale must be linear/log/symlog" % axis_name)
        if scale == "symlog" and finite_number(axis.get("linthresh", 1)) is not None and float(axis.get("linthresh", 1)) <= 0:
            scale_problems.append("%s linthresh must be positive" % axis_name)
        lo, hi = finite_number(axis.get("min")), finite_number(axis.get("max"))
        if axis.get("min") is not None and lo is None or axis.get("max") is not None and hi is None:
            scale_problems.append("%s limits must be finite numbers" % axis_name)
        if lo is not None and hi is not None and lo >= hi:
            scale_problems.append("%s min must be below max" % axis_name)
        if scale == "log" and ((lo is not None and lo <= 0) or (hi is not None and hi <= 0)):
            scale_problems.append("%s log limits must be positive" % axis_name)
    if ctype == "bar" and (spec.get("y_axis") or {}).get("scale", "linear") == "log":
        scale_problems.append("zero-baseline bar charts on a log y scale are not meaningful; use line/scatter or a declared positive-baseline design")
    for item in series:
        values = item.get("values") or item.get("y") or []
        if (spec.get("y_axis") or {}).get("scale", "linear") == "log":
            if any(float(x) <= 0 for x in values):
                scale_problems.append("%s has nonpositive y on log scale" % item.get("id"))
            if item.get("errors") is not None and any(y - e <= 0 for y, e in zip(values, item["errors"])):
                scale_problems.append("%s error bar crosses zero on log scale" % item.get("id"))
            if item.get("error_lower") is not None and any(y - e <= 0 for y, e in zip(values, item["error_lower"])):
                scale_problems.append("%s error bar crosses zero on log scale" % item.get("id"))
        if ctype == "scatter" and (spec.get("x_axis") or {}).get("scale", "linear") == "log":
            if any(float(x) <= 0 for x in item.get("x") or []):
                scale_problems.append("%s has nonpositive x on log scale" % item.get("id"))
        if item.get("color_values") is not None:
            color_scale = item.get("color_scale", spec.get("color_scale") or {})
            if color_scale.get("scale", "linear") == "log" and any(float(x) <= 0 for x in item["color_values"]):
                scale_problems.append("%s has nonpositive color value on log scale" % item.get("id"))
            if color_scale.get("scale", "linear") == "log" and any(finite_number(color_scale.get(k)) is not None and float(color_scale[k]) <= 0 for k in ("vmin", "vmax")):
                scale_problems.append("%s color scale log limits must be positive" % item.get("id"))
    if ctype == "heatmap" and (spec.get("color_scale") or {}).get("scale", "linear") == "log":
        color_scale = spec.get("color_scale") or {}
        if any(float(x) <= 0 for row in resolved.get("matrix") or [] for x in row):
            scale_problems.append("heatmap has nonpositive value on log color scale")
        if any(finite_number(color_scale.get(k)) is not None and float(color_scale[k]) <= 0 for k in ("vmin", "vmax")):
            scale_problems.append("heatmap color scale log limits must be positive")
    significance_problems = []
    for index, sig in enumerate(spec.get("significance") or [], 1):
        pair = sig.get("categories", sig.get("pairs")) or []
        if ctype not in ("bar", "line") or len(pair) != 2 or any(x not in (resolved.get("categories") or []) for x in pair):
            significance_problems.append("significance %d needs two existing category labels" % index)
        if not norm_text(sig.get("level")) or not binder.refs_valid(sig):
            significance_problems.append("significance %d needs a level and verified evidence_source; never compute it here" % index)
        elif not any(norm_text(sig.get("level")) in norm_text(x.get("quote")) for x in binder.bindings_for(sig)):
            significance_problems.append("significance %d level does not occur in its evidence quote" % index)
    checks.append(check("array_shapes", not shape_problems, "counts and matrix dimensions", shape_problems))
    checks.append(check("error_bars_and_sample_size", not error_problems,
                        "error values are bound, nonnegative, typed, and n is sourced", error_problems))
    checks.append(check("scale_domain", not scale_problems,
                        "declared linear/log/symlog domains and positive error endpoints", scale_problems))
    checks.append(check("legend_color_style", not style_problems,
                        "exact legend order/names, unique series IDs, distinct redundant encodings", style_problems))
    checks.append(check("significance_binding", not significance_problems,
                        "only source-supplied significance is drawn", significance_problems))
    failed = [x for x in checks if not x["pass"] and x["severity"] == "error"]
    return {"schema_version": SCHEMA, "step": "validate", "pass": not failed,
            "error_count": len(failed), "checks": checks,
            "sources": [binder.results[k] for k in sorted(binder.results)],
            "scientific_correctness": "not assessed; native model/source comparison remains required"}


# ---------------------------------------------------------------------------
# Expected mark ledger and actual data-to-mark audit
# ---------------------------------------------------------------------------
def error_expectations(series: Dict[str, Any], index: int, value: float) -> Dict[str, float]:
    if series.get("errors") is not None:
        error = float(series["errors"][index])
        return {"lower": value - error, "upper": value + error}
    if series.get("error_lower") is not None:
        return {"lower": value - float(series["error_lower"][index]),
                "upper": value + float(series["error_upper"][index])}
    return {}


def source_key(binding: Dict[str, Any]) -> str:
    source = binding.get("source") or {}
    locator = source.get("json_pointer") or "record=%s&column=%s" % (source.get("record"), source.get("column"))
    return "%s|%s" % (source.get("file"), locator)


def linear_quantile(values: List[float], probability: float) -> float:
    ordered = sorted(values)
    if not ordered:
        raise ValueError("quantile of empty distribution")
    position = (len(ordered) - 1) * probability
    lower = int(math.floor(position)); upper = int(math.ceil(position)); fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def expected_marks(spec: Dict[str, Any]) -> List[Dict[str, Any]]:
    result: List[Dict[str, Any]] = []
    ctype = spec.get("chart_type")
    if ctype in ("bar", "line", "scatter"):
        categories = spec.get("categories") or []
        category_bindings = spec.get("_category_bindings") or []
        numeric_x = ctype == "line" and all(finite_number(x) is not None for x in categories)
        for series in spec.get("series") or []:
            sid = series["id"]
            values = series.get("values") if ctype in ("bar", "line") else series.get("y")
            required = ("_values_bindings",) if ctype in ("bar", "line") else ("_x_bindings", "_y_bindings")
            if any(key not in series for key in required):
                continue
            if ctype in ("bar", "line") and (len(categories) != len(values or []) or len(category_bindings) != len(categories)):
                continue
            for index, value in enumerate(values or []):
                key = "%s:%d" % (sid, index)
                mark_id = ("mark--%s--%d" % (sid, index)) if ctype == "bar" else ("series--%s" % sid)
                item: Dict[str, Any] = {"key": key, "mark_id": mark_id, "vertex": None if ctype == "bar" else index,
                                        "chart_type": ctype, "series_id": sid, "series": series.get("name"),
                                        "color": series.get("color"), "index": index}
                if ctype in ("bar", "line"):
                    item["category"] = categories[index]
                    item["category_binding"] = category_bindings[index]
                    item["value"] = value
                    item["value_binding"] = series["_values_bindings"][index]
                    x = float(categories[index]) if numeric_x else float(index)
                    if ctype == "bar":
                        count = len(spec.get("series") or []); width = 0.8 / max(1, count)
                        series_index = (spec.get("series") or []).index(series)
                        x = index + (series_index - (count - 1) / 2) * width
                    item["expected"] = {"x": x, "y": float(value)}
                    if ctype == "bar":
                        item["expected"]["height"] = float(value); item["expected"]["bottom"] = 0.0
                else:
                    item["x"] = series["_x_bindings"][index]["value"]
                    item["y"] = value
                    item["x_binding"] = series["_x_bindings"][index]
                    item["y_binding"] = series["_y_bindings"][index]
                    item["expected"] = {"x": float(item["x"]), "y": float(value)}
                    if series.get("_color_value_bindings") is not None:
                        item["color_value_binding"] = series["_color_value_bindings"][index]
                        item["color_value"] = item["color_value_binding"]["value"]
                expected_error = error_expectations(series, index, float(value))
                if expected_error:
                    item["expected_error"] = expected_error
                    if series.get("_error_bindings") is not None:
                        item["error_binding"] = series["_error_bindings"][index]
                    elif series.get("_lower_error_bindings") is not None and series.get("_upper_error_bindings") is not None:
                        item["lower_error_binding"] = series["_lower_error_bindings"][index]
                        item["upper_error_binding"] = series["_upper_error_bindings"][index]
                result.append(item)
    elif ctype == "boxplot":
        for index, dist in enumerate(spec.get("distributions") or []):
            values = [float(x) for x in dist.get("values") or []]
            if not values or "_value_bindings" not in dist:
                continue
            result.append({"key": dist["id"], "mark_id": "box--" + dist["id"], "chart_type": ctype,
                           "series_id": dist["id"], "series": dist.get("label"), "index": index,
                           "observations": dist.get("_value_bindings") or [],
                           "expected": {"q1": linear_quantile(values, 0.25), "median": linear_quantile(values, 0.5),
                                        "q3": linear_quantile(values, 0.75), "n": len(values)}})
    elif ctype == "heatmap":
        if not spec.get("row_labels") or not spec.get("col_labels") or not spec.get("_row_label_bindings"):
            return result
        for i, row in enumerate(spec.get("_matrix_bindings") or []):
            for j, binding in enumerate(row):
                result.append({"key": "%d:%d" % (i, j), "mark_id": "mark--cell--%d--%d" % (i, j),
                               "chart_type": ctype, "row": i, "column": j,
                               "row_label": spec["row_labels"][i], "column_label": spec["col_labels"][j],
                               "value": binding["value"], "value_binding": binding,
                               "row_label_binding": spec["_row_label_bindings"][i],
                               "expected": {"value": float(binding["value"])}})
    return result


def numeric_check(name: str, expected: Any, actual: Any) -> Dict[str, Any]:
    passed = numeric_equal(expected, actual, 1e-9)
    return {"channel": name, "expected": expected, "actual": actual, "pass": passed,
            "tolerance": "relative/absolute 1e-9 in native data coordinates"}


def draw_errorbars(ax: Any, x: List[float], y: List[float], series: Dict[str, Any],
                   color: str, capsize: float = 3.0) -> Dict[int, Dict[str, float]]:
    if series.get("errors") is None and series.get("error_lower") is None:
        return {}
    if series.get("errors") is not None:
        yerr: Any = series["errors"]
    else:
        yerr = [series["error_lower"], series["error_upper"]]
    container = ax.errorbar(x, y, yerr=yerr, fmt="none", ecolor=color, elinewidth=1.0,
                            capsize=capsize, capthick=1.0, zorder=3)
    sid = series["id"]
    segments = container.lines[1] if len(container.lines) > 1 and container.lines[1] else []
    actual: Dict[int, Dict[str, float]] = {}
    # Matplotlib >=3.8 uses two Line2D artists (all lower/all upper endpoints);
    # older releases use one two-point Line2D per observation.
    vector_layout = (len(segments) == 2 and
                     all(len(line.get_ydata()) == len(x) and list(line.get_xdata()) == list(x) for line in segments))
    if vector_layout:
        lower_y, upper_y = [list(line.get_ydata()) for line in segments]
        segments[0].set_gid("error--%s--lower" % sid); segments[1].set_gid("error--%s--upper" % sid)
        for index in range(len(x)):
            actual[index] = {"lower": float(lower_y[index]), "upper": float(upper_y[index])}
    else:
        for index, segment in enumerate(segments):
            segment.set_gid("error--%s--%d" % (sid, index))
            yy = list(segment.get_ydata())
            if len(yy) >= 2:
                actual[index] = {"lower": float(min(yy[0], yy[-1])), "upper": float(max(yy[0], yy[-1]))}
    for line in container.lines[2] if len(container.lines) > 2 and container.lines[2] else []:
        line.set_gid("error-cap--%s" % sid)
    return actual


def layer_svg(path: Path, mark_ledger: List[Dict[str, Any]]) -> None:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    tree = ET.parse(str(path), parser=parser)
    root = tree.getroot()
    axes = next((e for e in root.iter() if e.attrib.get("id") == "axes_1"), None)
    if axes is not None:
        categories = {"mark": "layer-series", "series": "layer-series", "error": "layer-series",
                      "error-cap": "layer-series", "box": "layer-series", "axis": "layer-axis",
                      "legend": "layer-legend", "title": "layer-title", "significance": "layer-annotation"}
        layers: Dict[str, ET.Element] = {}
        for child in list(axes):
            gid = child.attrib.get("id", "")
            prefix = gid.split("--", 1)[0]
            if gid.startswith("matplotlib.axis"):
                layer_name = "layer-axis"
            elif prefix in categories:
                layer_name = categories[prefix]
            else:
                continue
            if layer_name not in layers:
                layers[layer_name] = ET.Element("{%s}g" % SVG_NS, {"id": layer_name})
                axes.append(layers[layer_name])
            axes.remove(child); layers[layer_name].append(child)
    metadata = {x["mark_id"]: x for x in mark_ledger if x.get("value_binding")}
    for element in root.iter():
        mid = element.attrib.get("id")
        if mid in metadata:
            item = metadata[mid]; source = item["value_binding"].get("source") or {}
            element.set("data-source-file", str(source.get("file", "")))
            element.set("data-source-column", str(source.get("column", "")))
            element.set("data-source-record", str(source.get("record", "")))
            element.set("data-value", str(item.get("value", "")))
    ET.register_namespace("", SVG_NS)
    tree.write(str(path), encoding="utf-8", xml_declaration=True)


def choose_font(texts: Iterable[str], requested: Optional[str]) -> Dict[str, Any]:
    import matplotlib.font_manager as fm
    from matplotlib import ft2font
    characters = {c for text in texts for c in str(text) if not c.isspace()}
    candidates = ([requested] if requested else []) + ["Noto Sans CJK SC", "Noto Sans CJK JP",
                  "Source Han Sans SC", "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei",
                  "Arial Unicode MS", "DejaVu Sans"]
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


def weighted_len(text: Any) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def all_display_text(spec: Dict[str, Any]) -> List[str]:
    texts = [spec.get("title", "")]
    for key in ("x_axis", "y_axis", "color_scale"):
        axis = spec.get(key) or {}; texts.extend([axis.get("label", ""), axis.get("unit", "")])
    texts += [str(x) for x in spec.get("categories") or []]
    texts += [str(x) for x in spec.get("row_labels") or []] + [str(x) for x in spec.get("col_labels") or []]
    texts += [str(x.get("name", "")) for x in spec.get("series") or []]
    texts += [str(x.get("label", "")) for x in spec.get("distributions") or []]
    return [str(x) for x in texts if x is not None]


def axis_label(axis: Dict[str, Any]) -> str:
    label = str(axis.get("label", ""))
    return label + (" (%s)" % axis["unit"] if axis.get("unit") not in (None, "") else "")


def apply_axis(ax: Any, axis: Dict[str, Any], which: str) -> None:
    scale = axis.get("scale", "linear")
    setter = ax.set_xscale if which == "x" else ax.set_yscale
    if scale == "symlog":
        setter(scale, linthresh=float(axis.get("linthresh", 1)))
    else:
        setter(scale)
    if axis.get("min") is not None or axis.get("max") is not None:
        current = ax.get_xlim() if which == "x" else ax.get_ylim()
        (ax.set_xlim if which == "x" else ax.set_ylim)(axis.get("min", current[0]), axis.get("max", current[1]))
    if scale == "linear":
        try:
            ax.ticklabel_format(axis=which, style="plain", useOffset=False)
        except Exception:
            pass


def render_chart(spec: Dict[str, Any], out_prefix: Path) -> Dict[str, Any]:
    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    import matplotlib.pyplot as plt
    import matplotlib.colors as mcolors
    import numpy as np
    from matplotlib.cm import ScalarMappable
    from matplotlib.font_manager import FontProperties
    from matplotlib.lines import Line2D
    from matplotlib.patches import Rectangle

    ctype = spec["chart_type"]
    style = spec.get("style") or {}
    width, height, dpi = float(style.get("width", 7.0)), float(style.get("height", 4.8)), int(style.get("dpi", 300))
    font = choose_font(all_display_text(spec), style.get("font_family"))
    fp = FontProperties(fname=font["path"])
    font_size = float(style.get("font_size", 9))
    transparent = bool(style.get("transparent", False))
    fig, ax = plt.subplots(figsize=(width, height), dpi=dpi, constrained_layout=True)
    fig.patch.set_alpha(0 if transparent else 1); ax.set_facecolor("none" if transparent else "white")
    expected = expected_marks(spec)
    audits: List[Dict[str, Any]] = []
    series_reports: List[Dict[str, Any]] = []
    legend_artists: List[Tuple[str, Any]] = []

    def audit_for(item: Dict[str, Any]) -> Dict[str, Any]:
        return {"key": item["key"], "mark_id": item["mark_id"], "checks": [], "pass": True}

    def finish(audit: Dict[str, Any]) -> None:
        audit["pass"] = all(x["pass"] for x in audit["checks"])
        audits.append(audit)

    if ctype in ("bar", "line", "scatter"):
        categories = spec.get("categories") or []
        numeric_line_x = ctype == "line" and all(finite_number(x) is not None for x in categories)
        xbase = [float(x) for x in categories] if numeric_line_x else list(range(len(categories)))
        series = spec.get("series") or []
        for series_index, item in enumerate(series):
            sid, name, color = item["id"], item["name"], item["color"]
            values = item.get("values") if ctype in ("bar", "line") else item.get("y")
            if ctype == "bar":
                nseries = len(series); bar_width = 0.8 / max(1, nseries)
                centers = [i + (series_index - (nseries - 1) / 2) * bar_width for i in range(len(categories))]
                container = ax.bar(centers, values, width=bar_width, label=name, facecolor=color,
                                   edgecolor=style.get("bar_edgecolor", "#263238"),
                                   linewidth=float(style.get("line_width", 0.8)), zorder=2)
                for patch in container.patches:
                    index = container.patches.index(patch); patch.set_gid("mark--%s--%d" % (sid, index))
                error_actual = draw_errorbars(ax, centers, values, item, color)
                artist = container
                series_reports.append({"series_id": sid, "requested_color": color,
                                       "actual_color": mcolors.to_hex(container.patches[0].get_facecolor())})
            elif ctype == "line":
                line, = ax.plot(xbase, values, label=name, color=color, marker=item.get("marker", "o"),
                                linestyle=item.get("linestyle", "-"), linewidth=float(item.get("line_width", 1.5)),
                                markersize=float(item.get("marker_size", 4.5)), zorder=3)
                line.set_gid("series--" + sid)
                error_actual = draw_errorbars(ax, xbase, values, item, color)
                artist = line
                series_reports.append({"series_id": sid, "requested_color": color, "actual_color": mcolors.to_hex(line.get_color())})
            else:
                xbase = [float(x) for x in item["x"]]
                kwargs: Dict[str, Any] = {"label": name, "s": float(item.get("marker_size", 32)),
                                          "marker": item.get("marker", "o"), "edgecolors": "none", "zorder": 3}
                color_mappable = None
                if item.get("color_values") is not None:
                    cs = item.get("color_scale", spec.get("color_scale") or {})
                    cmap = plt.get_cmap(cs.get("cmap", "viridis"))
                    norm = make_norm(cs, item["color_values"], mcolors)
                    kwargs.update({"c": item["color_values"], "cmap": cmap, "norm": norm})
                    color_mappable = ScalarMappable(norm=norm, cmap=cmap); color_mappable.set_array(item["color_values"])
                else:
                    kwargs["color"] = color
                collection = ax.scatter(xbase, values, **kwargs)
                collection.set_gid("series--" + sid)
                if item.get("color_values") is not None:
                    collection.update_scalarmappable()
                error_actual = draw_errorbars(ax, xbase, values, item, color)
                artist = collection
                if color_mappable is not None:
                    cbar = fig.colorbar(color_mappable, ax=ax)
                    cs = item.get("color_scale", spec.get("color_scale") or {})
                    cbar.set_label(axis_label(cs), fontproperties=fp, fontsize=font_size)
                    if getattr(cbar, "solids", None) is not None:
                        cbar.solids.set_rasterized(False); cbar.solids.set_gid("series--colorbar")
                    # A colormap endpoint is not a categorical series color.
                    artist = Line2D([], [], marker=item.get("marker", "o"), linestyle="none",
                                    markerfacecolor="#9E9E9E", markeredgecolor="#616161", label=name)
                actual_color = None if item.get("color_values") is not None else mcolors.to_hex(collection.get_facecolors()[0])
                series_reports.append({"series_id": sid, "requested_color": None if actual_color is None else color,
                                       "actual_color": actual_color})
            legend_artists.append((name, artist))
            offsets = collection.get_offsets() if ctype == "scatter" else None
            line_data = line if ctype == "line" else None
            for index, value in enumerate(values or []):
                ledger = next(x for x in expected if x["key"] == "%s:%d" % (sid, index))
                audit = audit_for(ledger)
                if ctype == "bar":
                    patch = container.patches[index]
                    audit["checks"] = [numeric_check("x", ledger["expected"]["x"], patch.get_x() + patch.get_width() / 2),
                                       numeric_check("height", ledger["expected"]["height"], patch.get_height()),
                                       numeric_check("bottom", 0.0, patch.get_y())]
                elif ctype == "line":
                    audit["checks"] = [numeric_check("x", ledger["expected"]["x"], list(line_data.get_xdata())[index]),
                                       numeric_check("y", ledger["expected"]["y"], list(line_data.get_ydata())[index])]
                else:
                    xy = offsets[index]
                    audit["checks"] = [numeric_check("x", ledger["expected"]["x"], float(xy[0])),
                                       numeric_check("y", ledger["expected"]["y"], float(xy[1]))]
                    if item.get("color_values") is not None:
                        audit["checks"].append(numeric_check("color_value", ledger["color_value"],
                                                              float(collection.get_array()[index])))
                        expected_rgba = cmap(norm(float(ledger["color_value"])))
                        actual_rgba = tuple(float(x) for x in collection.get_facecolors()[index])
                        color_error = max(abs(float(a) - float(b)) for a, b in zip(expected_rgba, actual_rgba))
                        audit["checks"].append({"channel": "color_rgba", "expected": list(expected_rgba),
                                                "actual": list(actual_rgba), "max_abs_error": color_error,
                                                "pass": color_error <= 1e-12})
                if ledger.get("expected_error"):
                    actual = error_actual.get(index)
                    if actual is None:
                        audit["checks"].append({"channel": "error_bar", "pass": False, "actual": None,
                                                "expected": ledger["expected_error"]})
                    else:
                        audit["checks"].extend([numeric_check("error_lower", ledger["expected_error"]["lower"], actual["lower"]),
                                                numeric_check("error_upper", ledger["expected_error"]["upper"], actual["upper"])])
                audit["actual_native_geometry"] = {x["channel"]: x.get("actual") for x in audit["checks"]}
                finish(audit)
        # Setting a scale resets Matplotlib locators; declare scales before fixed category ticks.
        apply_axis(ax, spec.get("x_axis") or {}, "x"); apply_axis(ax, spec.get("y_axis") or {}, "y")
        if ctype in ("bar", "line") and not numeric_line_x:
            ax.set_xticks(list(range(len(categories)))); ax.set_xticklabels([str(x) for x in categories])
        elif ctype == "line":
            ax.set_xticks(xbase); ax.set_xticklabels([str(x) for x in categories])
        ax.set_xlabel(axis_label(spec.get("x_axis") or {}), fontproperties=fp, fontsize=font_size, gid="axis--x-label")
        ax.set_ylabel(axis_label(spec.get("y_axis") or {}), fontproperties=fp, fontsize=font_size, gid="axis--y-label")
        show_legend, _ = legend_declaration(spec)
        if show_legend and legend_artists:
            legend = ax.legend([x[1] for x in legend_artists], [x[0] for x in legend_artists],
                               frameon=False, prop=fp, loc=(spec.get("legend") or {}).get("location", "best")
                               if isinstance(spec.get("legend"), dict) else "best")
            legend.set_gid("legend--main")
    elif ctype == "boxplot":
        distributions = spec.get("distributions") or []
        values = [x["values"] for x in distributions]
        try:
            bp = ax.boxplot(values, tick_labels=[x["label"] for x in distributions], patch_artist=True)
        except TypeError:
            bp = ax.boxplot(values, labels=[x["label"] for x in distributions], patch_artist=True)
        for index, dist in enumerate(distributions):
            bp["boxes"][index].set_gid("box--" + dist["id"])
            bp["boxes"][index].set_facecolor(PALETTE[index % len(PALETTE)]); bp["boxes"][index].set_alpha(0.35)
            actual_median = float(bp["medians"][index].get_ydata()[0])
            box_y = [float(point[1]) for point in bp["boxes"][index].get_path().vertices]
            actual_q1, actual_q3 = min(box_y), max(box_y)
            ledger = next(x for x in expected if x["key"] == dist["id"])
            audit = audit_for(ledger)
            audit["checks"] = [numeric_check("q1", ledger["expected"]["q1"], actual_q1),
                               numeric_check("median", ledger["expected"]["median"], actual_median),
                               numeric_check("q3", ledger["expected"]["q3"], actual_q3)]
            audit["actual_native_geometry"] = {"q1": actual_q1, "median": actual_median, "q3": actual_q3}
            audit["observation_count"] = len(dist["values"]); finish(audit)
        apply_axis(ax, spec.get("y_axis") or {}, "y")
        ax.set_xlabel(axis_label(spec.get("x_axis") or {}), fontproperties=fp, fontsize=font_size, gid="axis--x-label")
        ax.set_ylabel(axis_label(spec.get("y_axis") or {}), fontproperties=fp, fontsize=font_size, gid="axis--y-label")
    elif ctype == "heatmap":
        matrix = spec["matrix"]; nr, nc = len(matrix), len(spec["col_labels"])
        cs = spec.get("color_scale") or {}
        cmap = plt.get_cmap(cs.get("cmap", "viridis")); norm = make_norm(cs, [x for row in matrix for x in row], mcolors)
        for i in range(nr):
            for j in range(nc):
                patch = Rectangle((j - 0.5, i - 0.5), 1, 1, facecolor=cmap(norm(matrix[i][j])),
                                  edgecolor=style.get("heatmap_grid_color", "white"),
                                  linewidth=float(style.get("heatmap_grid_width", 0.5)))
                patch.set_gid("mark--cell--%d--%d" % (i, j)); ax.add_patch(patch)
                ledger = next(x for x in expected if x["key"] == "%d:%d" % (i, j))
                expected_rgba = cmap(norm(float(ledger["value"]))); actual_rgba = patch.get_facecolor()
                color_error = max(abs(float(a) - float(b)) for a, b in zip(expected_rgba, actual_rgba))
                audit = audit_for(ledger)
                audit["checks"] = [numeric_check("x", j, patch.get_x() + 0.5),
                                   numeric_check("y", i, patch.get_y() + 0.5),
                                   {"channel": "color_rgba", "expected": list(expected_rgba), "actual": list(actual_rgba),
                                    "max_abs_error": color_error, "pass": color_error <= 1e-12}]
                audit["actual_native_geometry"] = {"x": j, "y": i, "rgba": list(actual_rgba)}; finish(audit)
        ax.set_xlim(-0.5, nc - 0.5); ax.set_ylim(nr - 0.5, -0.5)
        ax.set_xticks(range(nc)); ax.set_xticklabels([str(x) for x in spec["col_labels"]])
        ax.set_yticks(range(nr)); ax.set_yticklabels([str(x) for x in spec["row_labels"]])
        mappable = ScalarMappable(norm=norm, cmap=cmap); mappable.set_array(matrix)
        cbar = fig.colorbar(mappable, ax=ax); cbar.set_label(axis_label(cs), fontproperties=fp, fontsize=font_size)
        if getattr(cbar, "solids", None) is not None:
            cbar.solids.set_rasterized(False); cbar.solids.set_gid("series--colorbar")
        ax.set_xlabel(axis_label(spec.get("x_axis") or {}), fontproperties=fp, fontsize=font_size, gid="axis--x-label")
        ax.set_ylabel(axis_label(spec.get("y_axis") or {}), fontproperties=fp, fontsize=font_size, gid="axis--y-label")

    rotation = style.get("x_tick_rotation", "auto")
    if rotation == "auto":
        labels = [x.get_text() for x in ax.get_xticklabels()]
        categorical_layout = ctype in ("bar", "boxplot", "heatmap") or (ctype == "line" and (spec.get("x_axis") or {}).get("scale", "linear") == "linear")
        rotation = 30 if categorical_layout and labels and max(weighted_len(x) for x in labels) > 12 else 0
    if rotation:
        plt.setp(ax.get_xticklabels(), rotation=float(rotation), ha=style.get("x_tick_ha", "right"),
                 rotation_mode="anchor")
    ax.set_title(str(spec.get("title", "")), fontproperties=fp, fontsize=font_size + 2,
                 fontweight="bold", gid="title--main")
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)
    for label in list(ax.get_xticklabels()) + list(ax.get_yticklabels()):
        label.set_fontproperties(fp); label.set_fontsize(font_size - 0.5)
    ax.tick_params(width=float(style.get("line_width", 0.8)), labelsize=font_size - 0.5)
    draw_significance(ax, spec, fp, font_size)

    # Automatic error/sample-size note; it never invents missing semantics.
    notes = []
    for item in spec.get("series") or []:
        if item.get("errors") is not None or item.get("error_lower") is not None:
            meaning = item.get("error_type", spec.get("error_type")) or "meaning not provided"
            n = sample_n(spec, item)
            notes.append("%s error bars: %s; n=%s" % (item.get("name"), meaning, n if n is not None else "not provided"))
    if notes:
        fig.text(0.01, 0.005, "; ".join(notes), fontproperties=fp, fontsize=max(6, font_size - 2),
                 ha="left", va="bottom", gid="axis--error-note")
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer(); figure_box = fig.bbox
    text_overflow = []
    def rendered_ticklabels(current_ax: Any, which: str) -> List[Any]:
        locations = current_ax.get_xticks() if which == "x" else current_ax.get_yticks()
        labels = current_ax.get_xticklabels() if which == "x" else current_ax.get_yticklabels()
        limits = current_ax.get_xlim() if which == "x" else current_ax.get_ylim()
        low, high = sorted(limits)
        return [label for location, label in zip(locations, labels) if low - 1e-9 <= location <= high + 1e-9]
    text_artists: List[Any] = list(fig.texts)
    for current_ax in fig.axes:
        text_artists += list(current_ax.texts) + [current_ax.title, current_ax.xaxis.label, current_ax.yaxis.label]
        text_artists += rendered_ticklabels(current_ax, "x") + rendered_ticklabels(current_ax, "y")
        current_legend = current_ax.get_legend()
        if current_legend:
            text_artists += list(current_legend.get_texts())
    text_artists = list({id(x): x for x in text_artists}.values())
    text_artists = [x for x in text_artists if x.get_visible() and norm_text(x.get_text())]
    for artist in text_artists:
        box = artist.get_window_extent(renderer=renderer)
        if box.x0 < -1 or box.y0 < -1 or box.x1 > figure_box.x1 + 1 or box.y1 > figure_box.y1 + 1:
            text_overflow.append({"id": artist.get_gid(), "text": artist.get_text(),
                                  "bbox_px": [float(box.x0), float(box.y0), float(box.x1), float(box.y1)]})
    def label_overlaps(labels: List[Any]) -> List[List[str]]:
        boxes = [(x, x.get_window_extent(renderer=renderer)) for x in labels if x.get_visible() and norm_text(x.get_text())]
        found = []
        for index, (first, a) in enumerate(boxes):
            for second, b in boxes[index + 1:]:
                ix = min(a.x1, b.x1) - max(a.x0, b.x0); iy = min(a.y1, b.y1) - max(a.y0, b.y0)
                if ix > 1 and iy > 1:
                    found.append([first.get_text(), second.get_text()])
        return found[:30]
    tick_label_overlap = {"x": label_overlaps(rendered_ticklabels(ax, "x")),
                          "y": label_overlaps(rendered_ticklabels(ax, "y"))}
    legend_labels = []
    legend = ax.get_legend()
    if legend:
        legend_labels = [x.get_text() for x in legend.get_texts()]
    axis_audit = {"x": {"requested": (spec.get("x_axis") or {}).get("scale", "linear"), "actual": ax.get_xscale()},
                  "y": {"requested": (spec.get("y_axis") or {}).get("scale", "linear"), "actual": ax.get_yscale()}}
    axis_audit["pass"] = all(axis_name not in axis_audit or axis_audit[axis_name]["requested"] == axis_audit[axis_name]["actual"]
                             for axis_name in ("x", "y")) if ctype != "heatmap" else True
    report: Dict[str, Any] = {
        "schema_version": SCHEMA, "step": "render", "chart_type": ctype,
        "canvas": {"width": width, "height": height, "dpi": dpi,
                   "transparent": transparent, "png_color_mode": style.get("png_color_mode", "RGB")},
        "font": font, "files": {"svg": str(out_prefix) + ".svg", "png": str(out_prefix) + ".png",
                                "pdf": str(out_prefix) + ".pdf"}, "exports": {},
        "mark_audits": audits, "series_audits": series_reports,
        "legend_audit": {"expected": [x.get("name") for x in spec.get("series") or []],
                         "actual": legend_labels, "pass": ctype not in ("bar", "line", "scatter") or
                         not legend_labels or legend_labels == [x.get("name") for x in spec.get("series") or []]},
        "axis_scale_audit": axis_audit, "text_overflow": text_overflow, "tick_label_overlap": tick_label_overlap,
        "expected_mark_count": len(expected), "actual_mark_audit_count": len(audits)
    }
    out_prefix.parent.mkdir(parents=True, exist_ok=True)
    try:
        for fmt in ("svg", "png", "pdf"):
            target = Path(str(out_prefix) + "." + fmt); started = time.monotonic()
            try:
                kwargs: Dict[str, Any] = {"format": fmt, "transparent": transparent}
                if fmt in ("svg", "png"):
                    kwargs["dpi"] = dpi
                if fmt == "svg":
                    kwargs["metadata"] = {"Date": None}
                elif fmt == "pdf":
                    kwargs["metadata"] = {"CreationDate": None, "ModDate": None}
                fig.savefig(str(target), **kwargs)
                if fmt == "svg":
                    layer_svg(target, expected)
                if fmt == "png":
                    normalise_png(target, style.get("png_color_mode", "RGB"), transparent)
                report["exports"][fmt] = {"attempted": True, "success": target.is_file() and target.stat().st_size > 0,
                                          "path": str(target), "seconds": round(time.monotonic() - started, 4)}
            except Exception as exc:
                report["exports"][fmt] = {"attempted": True, "success": False, "path": str(target),
                                          "error": "%s: %s" % (type(exc).__name__, exc),
                                          "seconds": round(time.monotonic() - started, 4)}
    finally:
        plt.close(fig)
    return report


def make_norm(scale: Dict[str, Any], values: List[float], mcolors: Any) -> Any:
    vmin = finite_number(scale.get("vmin")); vmax = finite_number(scale.get("vmax"))
    if vmin is None:
        vmin = min(values)
    if vmax is None:
        vmax = max(values)
    if vmax == vmin:
        vmax = vmin + 1.0
    if scale.get("scale", "linear") == "log":
        return mcolors.LogNorm(vmin=vmin, vmax=vmax)
    return mcolors.Normalize(vmin=vmin, vmax=vmax)


def normalise_png(path: Path, mode: str, transparent: bool) -> None:
    if mode not in ("RGB", "RGBA"):
        raise ValueError("style.png_color_mode must be RGB or RGBA")
    if transparent and mode != "RGBA":
        raise ValueError("transparent PNG requires RGBA")
    from PIL import Image
    with Image.open(str(path)) as image:
        if image.mode == mode:
            return
        if mode == "RGB":
            background = Image.new("RGB", image.size, "white")
            if "A" in image.getbands():
                background.paste(image.convert("RGBA"), mask=image.convert("RGBA").getchannel("A"))
            else:
                background.paste(image.convert("RGB"))
            dpi = image.info.get("dpi", (300, 300))
            background.save(str(path), dpi=dpi)
        else:
            image.convert("RGBA").save(str(path), dpi=image.info.get("dpi", (300, 300)))


def draw_significance(ax: Any, spec: Dict[str, Any], fp: Any, font_size: float) -> None:
    significance = spec.get("significance") or []
    if not significance:
        return
    categories = spec.get("categories") or []
    values = [float(v) for s in spec.get("series") or [] for v in s.get("values") or []]
    if not values:
        return
    tops = []
    for series in spec.get("series") or []:
        for index, value in enumerate(series.get("values") or []):
            endpoints = error_expectations(series, index, float(value))
            tops.append(endpoints.get("upper", float(value)))
    high = max(tops or values); low = min(values); span = high - low or max(abs(high), 1.0)
    log_y = (spec.get("y_axis") or {}).get("scale", "linear") == "log"
    numeric_x = spec.get("chart_type") == "line" and all(finite_number(x) is not None for x in categories)
    for index, sig in enumerate(significance):
        pair = sig.get("categories", sig.get("pairs")) or []
        if len(pair) != 2 or pair[0] not in categories or pair[1] not in categories:
            continue
        x1 = float(pair[0]) if numeric_x else categories.index(pair[0])
        x2 = float(pair[1]) if numeric_x else categories.index(pair[1])
        y = high * (1.15 + 0.12 * index) if log_y else high + span * (0.10 + 0.10 * index)
        tick = y * 0.025 if log_y else span * 0.025
        line, = ax.plot([x1, x1, x2, x2], [y - tick, y, y, y - tick],
                        color="#37474f", lw=0.8, clip_on=False)
        line.set_gid("significance--%d" % index)
        label_y = y * 1.015 if log_y else y + span * 0.015
        ax.text((x1 + x2) / 2, label_y, str(sig.get("level")), ha="center", va="bottom",
                fontproperties=fp, fontsize=font_size, gid="significance--%d-label" % index)
    top = high * (1.25 + 0.15 * len(significance)) if log_y else high + span * (0.18 + 0.10 * len(significance))
    ax.set_ylim(top=top)


# ---------------------------------------------------------------------------
# Mapping ledger after real renderer measurements
# ---------------------------------------------------------------------------
def build_mapping(spec: Dict[str, Any], binder: SourceBinder, data_binder: DataBinder,
                  render_report: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    marks = expected_marks(spec)
    audits = {x.get("key"): x for x in (render_report or {}).get("mark_audits", [])}
    reverse: Dict[str, List[str]] = {}

    def register(binding: Any, key: str) -> None:
        if isinstance(binding, dict) and binding.get("source"):
            reverse.setdefault(source_key(binding), []).append(key)
        elif isinstance(binding, list):
            for item in binding:
                register(item, key)

    for mark in marks:
        audit = audits.get(mark["key"])
        mark["data_to_mark_verified"] = bool(audit and audit.get("pass"))
        mark["numeric_checks"] = audit.get("checks") if audit else None
        mark["actual_native_geometry"] = audit.get("actual_native_geometry") if audit else None
        for field in ("category_binding", "value_binding", "x_binding", "y_binding", "error_binding",
                      "lower_error_binding", "upper_error_binding", "color_value_binding", "row_label_binding", "observations"):
            if field in mark:
                register(mark[field], mark["key"])
    return {"schema_version": SCHEMA, "chart_type": spec.get("chart_type"), "spec_sha256": canonical_hash(spec),
            "data_files": [data_binder.files[k] for k in sorted(data_binder.files)],
            "sources": [binder.results[k] for k in sorted(binder.results)],
            "marks": marks, "reverse_source_index": {k: sorted(set(v)) for k, v in sorted(reverse.items())},
            "verification": {"expected_marks": len(marks), "audited_marks": len(audits),
                             "all_marks_verified": bool(marks) and len(marks) == len(audits) and
                             all(x["data_to_mark_verified"] for x in marks)},
            "human_confirmation": spec.get("human_confirmation", "not provided"),
            "scientific_review": "Cell binding and geometry checks do not prove the model selected the correct variables or scientific meaning."}


def mark_validation(mapping: Dict[str, Any], render_report: Dict[str, Any]) -> List[Dict[str, Any]]:
    verification = mapping.get("verification") or {}
    series_bad = [x for x in render_report.get("series_audits", [])
                  if x.get("requested_color") is not None and str(x.get("actual_color")).lower() != str(x.get("requested_color")).lower()]
    return [check("data_to_mark_verification", verification.get("all_marks_verified") is True,
                  "each bar/point/cell/error endpoint measured in native data coordinates",
                  [x.get("key") for x in mapping.get("marks", []) if not x.get("data_to_mark_verified")]),
            check("rendered_series_color", not series_bad, "actual artist RGB equals declared series RGB", series_bad),
            check("rendered_legend", render_report.get("legend_audit", {}).get("pass") is True,
                  "actual legend labels/order match series", render_report.get("legend_audit")),
            check("rendered_axis_scales", render_report.get("axis_scale_audit", {}).get("pass") is True,
                  "Matplotlib actual axis scales match declaration"),
            check("text_bounds", not render_report.get("text_overflow"),
                  "measured title/axis/tick/legend extents stay inside canvas", render_report.get("text_overflow")),
            check("tick_label_overlap", not any((render_report.get("tick_label_overlap") or {}).values()),
                  "adjacent tick labels must not overlap", render_report.get("tick_label_overlap"))]


# ---------------------------------------------------------------------------
# Source-preserving SVG editing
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
            walk(child, path + "/%d" % index)
    walk(root, "0")
    return result


def element_by_id(root: ET.Element, target: str) -> Optional[ET.Element]:
    matches = [e for e in root.iter() if e.attrib.get("id") == target]
    return matches[0] if len(matches) == 1 else None


def direct_fingerprints(root: ET.Element) -> Dict[str, str]:
    return {path: canonical_hash([str(element.tag), sorted(element.attrib.items()), element.text, element.tail])
            for path, element in element_paths(root).items()}


def svg_ids(root: ET.Element) -> List[str]:
    return sorted(e.attrib["id"] for e in root.iter() if "id" in e.attrib)


def edit_svg(spec: Dict[str, Any], binder: SourceBinder, output_svg: Path) -> Dict[str, Any]:
    report: Dict[str, Any] = {"schema_version": SCHEMA, "step": "edit", "atomic": spec.get("atomic", True),
                              "changes": [], "errors": [], "files": {"svg": str(output_svg)}, "exports": {}}
    try:
        source_path = safe_input_path(binder.input_root, spec.get("source_svg"))
        source_bytes = source_path.read_bytes(); original = parse_svg(source_path); working = copy.deepcopy(original)
        root = working.getroot(); original_paths = element_paths(original.getroot())
        original_fps = direct_fingerprints(original.getroot()); changed_paths = set()
        path_by_id = {e.attrib.get("id"): p for p, e in original_paths.items() if e.attrib.get("id")}
        for op in spec.get("operations") or []:
            oid = op.get("id", "?")
            try:
                target_id = op.get("target"); target = element_by_id(root, target_id)
                if target is None:
                    raise ValueError("target id must exist exactly once: %s" % target_id)
                kind = op.get("op"); change: Dict[str, Any] = {"id": oid, "op": kind, "target": target_id,
                                                                  "source_bindings": binder.bindings_for(op)}
                if kind == "set_text":
                    candidates = [target] if local_tag(target) in ("text", "tspan") else [e for e in target.iter() if local_tag(e) in ("text", "tspan")]
                    if len(candidates) != 1 or list(candidates[0]):
                        raise ValueError("set_text target must contain exactly one non-nested text/tspan leaf")
                    text_el = candidates[0]; old = text_el.text or ""
                    if "expected" in op and old != op.get("expected"):
                        raise ValueError("expected old text %r, actual %r" % (op.get("expected"), old))
                    if not isinstance(op.get("value"), str):
                        raise ValueError("set_text value must be a string")
                    text_el.text = op["value"]; change.update({"old": old, "new": op["value"]})
                    changed_paths.add(next(p for p, e in element_paths(root).items() if e is text_el))
                elif kind == "set_attribute":
                    name, value = op.get("name"), op.get("value")
                    if not isinstance(name, str) or not name or name.lower().endswith("href") or not isinstance(value, str):
                        raise ValueError("set_attribute needs a non-href name and string value")
                    if name in ("d", "width", "height", "x", "y", "x1", "x2", "y1", "y2", "points"):
                        raise ValueError("geometry attribute edits are not source-bound numeric chart regeneration; use chart mode")
                    old = target.attrib.get(name)
                    if "expected" in op and old != op.get("expected"):
                        raise ValueError("expected old attribute %r, actual %r" % (op.get("expected"), old))
                    target.attrib[name] = value; change.update({"name": name, "old": old, "new": value})
                    changed_paths.add(path_by_id[target_id])
                elif kind == "set_style":
                    name, value = op.get("name"), op.get("value")
                    if not isinstance(name, str) or not re.match(r"^[A-Za-z-]+$", name) or not isinstance(value, str):
                        raise ValueError("set_style needs a CSS property and string value")
                    declarations = [x.strip() for x in target.attrib.get("style", "").split(";") if x.strip()]
                    styles = {}
                    for declaration in declarations:
                        if ":" in declaration:
                            key, val = declaration.split(":", 1); styles[key.strip()] = val.strip()
                    old = styles.get(name)
                    if "expected" in op and old != op.get("expected"):
                        raise ValueError("expected old style %r, actual %r" % (op.get("expected"), old))
                    styles[name] = value; target.attrib["style"] = ";".join("%s:%s" % (k, styles[k]) for k in sorted(styles))
                    change.update({"name": name, "old": old, "new": value}); changed_paths.add(path_by_id[target_id])
                elif kind == "move":
                    dx, dy = op.get("dx"), op.get("dy")
                    if not all(finite_number(v) is not None and not isinstance(v, bool) for v in (dx, dy)):
                        raise ValueError("move needs finite numeric dx/dy")
                    old = target.attrib.get("transform", "")
                    target.attrib["transform"] = (old + " translate(%s %s)" % (dx, dy)).strip()
                    change.update({"old_transform": old or None, "new_transform": target.attrib["transform"]})
                    changed_paths.add(path_by_id[target_id])
                else:
                    raise ValueError("unsupported operation %r" % kind)
                report["changes"].append(change)
            except Exception as exc:
                report["errors"].append({"id": oid, "error": "%s: %s" % (type(exc).__name__, exc)})
        if report["errors"] and report["atomic"]:
            working = original; report["applied_changes"] = []; report["changes"] = []; report["atomic_rollback"] = True
        else:
            report["applied_changes"] = copy.deepcopy(report["changes"]); report["atomic_rollback"] = False
        output_svg.parent.mkdir(parents=True, exist_ok=True)
        working.write(str(output_svg), encoding="utf-8", xml_declaration=True)
        after = parse_svg(output_svg); before_ids, after_ids = svg_ids(original.getroot()), svg_ids(after.getroot())
        after_fps = direct_fingerprints(after.getroot()); unexpected = []
        if not report["atomic_rollback"]:
            for path, old_fp in original_fps.items():
                if path not in changed_paths and after_fps.get(path) != old_fp:
                    unexpected.append(path)
        report["preservation"] = {"source_sha256": sha256_bytes(source_bytes), "output_sha256": sha256_file(output_svg),
                                  "source_element_count": len(original_fps), "output_element_count": len(after_fps),
                                  "ids_preserved": before_ids == after_ids, "unexpected_direct_node_changes": unexpected,
                                  "pass": before_ids == after_ids and not unexpected and not report["errors"],
                                  "scope": "XML nodes/attributes/text preserved except explicit targets; byte formatting may change"}
        report["success"] = not report["errors"] and report["preservation"]["pass"]
    except Exception as exc:
        report["errors"].append({"error": "%s: %s" % (type(exc).__name__, exc)}); report["success"] = False
    return report


def export_edited_svg(svg_path: Path, out_prefix: Path, report: Dict[str, Any]) -> None:
    for fmt in ("png", "pdf"):
        target = Path(str(out_prefix) + "." + fmt); attempts = []; success = False
        try:
            import cairosvg  # type: ignore
            try:
                if fmt == "png":
                    cairosvg.svg2png(url=str(svg_path), write_to=str(target))
                else:
                    cairosvg.svg2pdf(url=str(svg_path), write_to=str(target))
                success = target.is_file() and target.stat().st_size > 0
                attempts.append({"converter": "cairosvg", "success": success})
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
                    attempts.append({"converter": name, "success": False, "error": str(exc)})
        report["exports"][fmt] = {"attempted": True, "success": success, "path": str(target), "attempts": attempts}
    report["exports"]["svg"] = {"attempted": False, "success": svg_path.is_file(), "path": str(svg_path),
                                "reason": "edited source SVG, not a conversion"}


# ---------------------------------------------------------------------------
# Genuine export inspection
# ---------------------------------------------------------------------------
def inspect_svg(path: Path, generated: bool = False) -> Dict[str, Any]:
    result: Dict[str, Any] = {"format": "svg", "path": str(path), "pass": False}
    try:
        tree = parse_svg(path); root = tree.getroot(); ids = svg_ids(root)
        texts = ["".join(e.itertext()).strip() for e in root.iter() if local_tag(e) == "text"]
        texts = [x for x in texts if x]; images = [e for e in root.iter() if local_tag(e) == "image"]
        result.update({"bytes": path.stat().st_size, "sha256": sha256_file(path), "root_tag": local_tag(root),
                       "viewBox": root.attrib.get("viewBox"), "width": root.attrib.get("width"),
                       "height": root.attrib.get("height"), "text_count": len(texts),
                       "text_inventory": texts[:200], "id_count": len(ids),
                       "unique_ids": len(ids) == len(set(ids)),
                       "layers": sorted(x for x in ids if x.startswith("layer-")),
                       "raster_image_count": len(images), "editable_text_present": bool(texts)})
        result["pass"] = bool(result["root_tag"] == "svg" and result["bytes"] > 100 and result["unique_ids"] and
                              (result["viewBox"] or (result["width"] and result["height"])) and texts)
        if generated:
            required = {"layer-series", "layer-axis", "layer-title"}
            result["semantic_layers_pass"] = required <= set(result["layers"])
            result["vector_only_pass"] = not images
            result["pass"] = result["pass"] and result["semantic_layers_pass"] and result["vector_only_pass"]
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
        from PIL import Image, ImageStat
        with Image.open(str(path)) as image:
            image.verify()
        with Image.open(str(path)) as image:
            rgb = image.convert("RGB"); stat = ImageStat.Stat(rgb); extrema = rgb.getextrema()
            result.update({"mode": image.mode, "dpi": image.info.get("dpi"), "channel_extrema": extrema,
                           "stddev": stat.stddev,
                           "nonblank": any(lo != hi for lo, hi in extrema) and max(stat.stddev) > 0.1})
        expected_ok = True; dpi_ok = True; mode_ok = True
        if expected:
            ew, eh = round(expected["width"] * expected["dpi"]), round(expected["height"] * expected["dpi"])
            result["expected_pixels"] = [ew, eh]; expected_ok = abs(width - ew) <= 1 and abs(height - eh) <= 1
            actual_dpi = result.get("dpi"); dpi_ok = bool(actual_dpi and all(abs(float(x) - expected["dpi"]) <= 1 for x in actual_dpi))
            mode_ok = result.get("mode") == expected.get("png_color_mode", "RGB")
        result.update({"dimensions_as_declared": expected_ok, "dpi_as_declared": dpi_ok, "color_mode_as_declared": mode_ok})
        result["pass"] = bool(width > 1 and height > 1 and expected_ok and dpi_ok and mode_ok and result["nonblank"])
    except ImportError:
        result["error"] = "Pillow unavailable: pixel/DPI/color-mode verification incomplete"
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
            text = proc.stdout.decode("utf-8", errors="replace"); result["pdfinfo_returncode"] = proc.returncode
            for line in text.splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    if key.strip() in ("Pages", "Page size", "PDF version"):
                        result[key.strip().lower().replace(" ", "_")] = value.strip()
            result["opens_with_pdfinfo"] = proc.returncode == 0
            if expected:
                match = re.search(r"([\d.]+)\s+x\s+([\d.]+)\s+pts", result.get("page_size", ""))
                if match:
                    actual = [float(match.group(1)), float(match.group(2))]
                    wanted = [expected["width"] * 72, expected["height"] * 72]
                    result["expected_points"] = wanted
                    result["page_size_as_declared"] = all(abs(a - b) <= 1 for a, b in zip(actual, wanted))
                else:
                    result["page_size_as_declared"] = False
        else:
            result["opens_with_pdfinfo"] = None
        fonts = shutil.which("pdffonts")
        if fonts:
            proc = subprocess.run([fonts, str(path)], capture_output=True, timeout=30)
            rows = []
            for line in proc.stdout.decode("utf-8", errors="replace").splitlines():
                match = re.search(r"\s(yes|no)\s+(yes|no)\s+(yes|no)\s+\d+\s+\d+\s*$", line)
                if match:
                    rows.append({"row": line.strip(), "embedded": match.group(1) == "yes",
                                 "subset": match.group(2) == "yes", "unicode": match.group(3) == "yes"})
            result["fonts"] = rows; result["all_fonts_embedded"] = bool(rows) and all(x["embedded"] for x in rows)
        else:
            result["all_fonts_embedded"] = None
        pdftoppm = shutil.which("pdftoppm")
        if pdftoppm and work_dir:
            work_dir.mkdir(parents=True, exist_ok=True); prefix = work_dir / (path.stem + "_pdf_rendercheck")
            proc = subprocess.run([pdftoppm, "-f", "1", "-singlefile", "-r", "96", "-png", str(path), str(prefix)],
                                  capture_output=True, timeout=90)
            preview = Path(str(prefix) + ".png"); result["pdf_rasterizer_returncode"] = proc.returncode
            if proc.returncode == 0 and preview.is_file():
                result["rendered_preview"] = inspect_png(preview)
                result["pdf_preview_nonblank"] = result["rendered_preview"].get("nonblank")
        size_ok = result.get("page_size_as_declared", True) is not False
        single_page = result.get("pages") == "1"
        result["single_page"] = single_page
        result["pass"] = bool(result.get("opens_with_pdfinfo") is True and result.get("all_fonts_embedded") is True and
                              result.get("pdf_preview_nonblank") is True and size_ok and single_page)
    except Exception as exc:
        result["error"] = "%s: %s" % (type(exc).__name__, exc)
    return result


def check_exports(prefix: Path, render_report: Dict[str, Any], work_dir: Path, generated: bool) -> Dict[str, Any]:
    canvas = render_report.get("canvas") if generated else None
    results = {"svg": inspect_svg(Path(str(prefix) + ".svg"), generated),
               "png": inspect_png(Path(str(prefix) + ".png"), canvas),
               "pdf": inspect_pdf(Path(str(prefix) + ".pdf"), work_dir, canvas)}
    results["pass"] = all(results[k].get("pass") is True for k in ("svg", "png", "pdf"))
    attempts = render_report.get("exports") or {}
    results["current_export_attempts_pass"] = all((attempts.get(fmt) or {}).get("success") is True for fmt in ("svg", "png", "pdf"))
    results["pass"] = results["pass"] and results["current_export_attempts_pass"]
    if generated:
        font = render_report.get("font") or {}
        results["font_glyph_coverage_pass"] = not font.get("missing_glyphs")
        results["font_selected"] = font
        results["pass"] = results["pass"] and results["font_glyph_coverage_pass"]
    return results


# ---------------------------------------------------------------------------
# Harbor result contract and one-command pipeline
# ---------------------------------------------------------------------------
def contract_fields(contract: Any) -> List[str]:
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return [str(k) for k in contract["properties"]]
        if isinstance(contract.get("fields"), list):
            return contract_fields(contract["fields"])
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


ARTIFACT_NAMES = ("chart.svg", "chart.png", "chart.pdf", "chart_spec.json", "resolved_data.json", "mapping.json",
                  "validation.json", "render_report.json", "export_checks.json", "source_manifest.json", "changes.json")


def artifact_paths(out_dir: Path) -> Dict[str, Optional[str]]:
    return {name: str(out_dir / name) if (out_dir / name).is_file() else None for name in ARTIFACT_NAMES}


def clear_previous_run_outputs(out_dir: Path, work_dir: Path) -> None:
    # A rerun must never mistake an earlier chart/export for the current result.
    for name in ARTIFACT_NAMES + ("result.json",):
        path = out_dir / name
        if path.is_file() or path.is_symlink():
            path.unlink()
    preview = work_dir / "chart_pdf_rendercheck.png"
    if preview.is_file() or preview.is_symlink():
        preview.unlink()


def semantic_contract_value(key: str, descriptor: Any, base: Dict[str, Any]) -> Tuple[Any, bool]:
    if key in base:
        return base[key], True
    low = (key + " " + (descriptor if isinstance(descriptor, str) else "")).lower()
    artifacts = base["artifacts"]; exports = [x for x in (artifacts.get("chart.png"), artifacts.get("chart.pdf")) if x]
    if any(x in low for x in ("editable", "source_file", "源文件", "可编辑")) or ("svg" in low and "source" in low):
        return artifacts.get("chart.svg"), artifacts.get("chart.svg") is not None
    if any(x in low for x in ("validation", "check", "qa", "核验", "检查")):
        return {"validation": artifacts.get("validation.json"), "exports": base["export_checks"]}, True
    if any(x in low for x in ("export", "png", "pdf", "preview", "导出", "预览")):
        if "png" in low and "pdf" not in low:
            return artifacts.get("chart.png"), artifacts.get("chart.png") is not None
        if "pdf" in low and "png" not in low:
            return artifacts.get("chart.pdf"), artifacts.get("chart.pdf") is not None
        return exports, bool(exports)
    if any(x in low for x in ("uncertainty", "limitations", "不确定", "限制")):
        return base["uncertainty"], True
    if any(x in low for x in ("change", "modification", "history", "修改", "变更")):
        return base["changes"], True
    if "mapping" in low or "数据映射" in low:
        return artifacts.get("mapping.json"), artifacts.get("mapping.json") is not None
    if any(x in low for x in ("source", "evidence", "provenance", "trace", "来源", "证据")):
        return {"evidence": base["sources"], "data_files": base.get("data_files", []),
                "manifest": artifacts.get("source_manifest.json")}, True
    if any(x in low for x in ("artifact", "deliverable", "output", "result", "交付", "结果")):
        return artifacts, True
    return None, False


def assemble_result(case: Dict[str, Any], contract: Any, spec: Dict[str, Any], status: str,
                    out_dir: Path, binder: Optional[SourceBinder], data_binder: Optional[DataBinder],
                    validation: Dict[str, Any], export_checks: Dict[str, Any], uncertainties: List[str],
                    changes: List[str], started: float, extra_error: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    artifacts = artifact_paths(out_dir)
    base: Dict[str, Any] = {"case_id": case.get("case_id") or spec.get("case_id") or "unknown", "status": status,
                            "main_result": artifacts.get("chart.svg"), "artifacts": artifacts,
                            "sources": [binder.results[k] for k in sorted(binder.results)] if binder else [],
                            "data_files": [data_binder.files[k] for k in sorted(data_binder.files)] if data_binder else [],
                            "uncertainty": list(dict.fromkeys(str(x) for x in uncertainties if str(x).strip())),
                            "changes": changes, "validation": validation, "export_checks": export_checks,
                            "human_confirmation": spec.get("human_confirmation", "not provided"),
                            "scientific_judgement": {"performed_by": "native model / reviewer",
                                "deterministic_script_scope": "actual cell binding, schema/style checks, native mark geometry/color audits, rendering and export inspection only",
                                "scientific_correctness_claimed_by_export_pass": False}}
    if extra_error:
        base["error"] = extra_error
    result = dict(base); values = spec.get("contract_values") if isinstance(spec.get("contract_values"), dict) else {}
    missing, automatic, supplied = [], [], []
    for key in contract_fields(contract):
        if key in base:
            result[key] = base[key]; automatic.append(key); continue
        if key in values:
            result[key] = values[key]; supplied.append(key); continue
        value, mapped = semantic_contract_value(key, contract.get(key) if isinstance(contract, dict) else None, base)
        if mapped:
            result[key] = value; automatic.append(key)
        else:
            result[key] = None; missing.append(key)
    result["output_contract_coverage"] = {"required_fields": contract_fields(contract), "automatically_mapped": automatic,
                                          "model_supplied": supplied, "unmapped": missing,
                                          "all_fields_present": all(k in result for k in contract_fields(contract)),
                                          "all_fields_meaningfully_populated": not missing}
    result["run"] = {"schema_version": SCHEMA, "finished_utc": utc_now(), "seconds": round(time.monotonic() - started, 4),
                     "tool": "chart_workbench.py", "network_used": False}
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
    result = assemble_result(case, contract, spec, "failed", out_dir, None, None,
                             {"pass": False, "checks": [check("pipeline", False, message)]}, {},
                             [message], [], started, error)
    write_json(out_dir / "result.json", result)
    return result


def run_pipeline(case_path: Path, task_path: Path, spec_path: Path, input_root: Path,
                 work_dir: Path, out_dir: Path) -> Tuple[Dict[str, Any], int]:
    started = time.monotonic(); out_dir.mkdir(parents=True, exist_ok=True); work_dir.mkdir(parents=True, exist_ok=True)
    clear_previous_run_outputs(out_dir, work_dir)
    case: Dict[str, Any] = {}; original: Dict[str, Any] = {}; binder = None; data_binder = None
    prefix = out_dir / "chart"
    try:
        case = read_json(case_path)
        if not isinstance(case, dict):
            raise ValueError("case.json must contain an object")
        if not task_path.is_file():
            raise FileNotFoundError("task.md not found: %s" % task_path)
        task_text = task_path.read_text(encoding="utf-8")
        original = normalise_spec(read_json(spec_path))
        if not isinstance(original, dict):
            raise ValueError("chart_spec.json must contain an object")
    except Exception as exc:
        return failure_result(out_dir, case, original, started, "Unable to read actual case/task/spec: %s" % exc, exc), 2
    contract = case.get("output_contract") or case.get("outputContract") or {}
    write_json(out_dir / "chart_spec.json", original)
    write_json(work_dir / "task_snapshot.json", {"path": str(task_path), "sha256": sha256_bytes(task_text.encode("utf-8"))})
    binder = SourceBinder(original, input_root); data_binder = DataBinder(input_root)
    render_report: Dict[str, Any] = {"exports": {}}
    changes: List[str] = []; uncertainties = [str(x) for x in original.get("uncertainty") or []]
    uncertainties += [str(x) for x in original.get("blocking_uncertainty") or []]
    if not contract_fields(contract):
        uncertainties.append("output_contract is missing or contains no identifiable fields; contract completeness cannot be demonstrated.")
    try:
        if not case.get("case_id"):
            uncertainties.append("case_id missing from actual case.json; using spec value or 'unknown'")
        if original.get("mode") == "chart":
            resolved, resolution_errors, mismatches = resolve_chart(original, data_binder)
            validation = validate_chart(original, resolved, binder, resolution_errors, mismatches)
            write_json(out_dir / "resolved_data.json", resolved)
            mapping = build_mapping(resolved, binder, data_binder)
        else:
            resolved = copy.deepcopy(original); binder.verify_all()
            problems = list(binder.registry_errors)
            problems += [sid + ": evidence quote is not verified" for sid, rec in binder.results.items() if not rec.get("verified")]
            if original.get("mode") != "edit":
                problems.append("mode must be chart or edit")
            if not original.get("operations"):
                problems.append("edit mode requires operations")
            for op in original.get("operations") or []:
                if op.get("op") not in ("set_text", "set_attribute", "set_style", "move") or not op.get("target"):
                    problems.append("%s needs supported op and target" % op.get("id"))
                if not binder.refs_valid(op):
                    problems.append("%s needs verified evidence_source" % op.get("id"))
            try:
                safe_input_path(input_root, original.get("source_svg"))
            except Exception as exc:
                problems.append(str(exc))
            validation = {"schema_version": SCHEMA, "pass": not problems,
                          "checks": [check("edit_preflight", not problems, "source-bound ID-targeted edits", problems)],
                          "sources": [binder.results[k] for k in sorted(binder.results)]}
            mapping = {"schema_version": SCHEMA, "mode": "edit", "spec_sha256": canonical_hash(original),
                       "operations": [{**op, "source_bindings": binder.bindings_for(op)} for op in original.get("operations") or []]}
        write_json(out_dir / "mapping.json", mapping); write_json(out_dir / "validation.json", validation)
        write_json(out_dir / "source_manifest.json", {"input_root": str(input_root), "files": input_manifest(input_root),
                                                       "source_registry": validation.get("sources", []),
                                                       "data_files": [data_binder.files[k] for k in sorted(data_binder.files)]})
        if original.get("unjudgeable"):
            reason = original.get("unjudgeable_reason") or "Model marked the material insufficient/ambiguous for a defensible chart."
            uncertainties.append(reason); changes.append("No chart generated: source material marked unjudgeable.")
            status = "unjudgeable"; export_checks = {}
        else:
            fatal_names = {"mode", "chart_type", "source_data_resolution", "array_shapes", "scale_domain"}
            fatal = any(c["name"] in fatal_names and not c["pass"] for c in validation.get("checks", []))
            generated = original.get("mode") == "chart"
            if not fatal:
                if generated:
                    render_report = render_chart(resolved, prefix)
                    write_json(out_dir / "render_report.json", render_report)
                    mapping = build_mapping(resolved, binder, data_binder, render_report)
                    validation["checks"].extend(mark_validation(mapping, render_report))
                    write_json(out_dir / "mapping.json", mapping)
                    changes.append("Generated chart exclusively from resolved CSV/JSON source cells.")
                else:
                    render_report = edit_svg(original, binder, Path(str(prefix) + ".svg"))
                    if Path(str(prefix) + ".svg").is_file():
                        export_edited_svg(Path(str(prefix) + ".svg"), prefix, render_report)
                    changes.extend("Applied %s to #%s" % (x["op"], x["target"]) for x in render_report.get("applied_changes", []))
                    if render_report.get("atomic_rollback"):
                        changes.append("Edit preflight failed; atomic rollback preserved original SVG content.")
                    if render_report.get("errors"):
                        validation["checks"].append(check("edit_execution", False, "one or more edits failed",
                                                          [x.get("error") for x in render_report["errors"]]))
                    if render_report.get("preservation"):
                        preservation = render_report["preservation"]
                        validation["checks"].append(check("source_preservation", preservation.get("pass") is True,
                                                          "IDs and all non-target direct XML content retained",
                                                          preservation.get("unexpected_direct_node_changes")))
                write_json(out_dir / "render_report.json", render_report)
                export_checks = check_exports(prefix, render_report, work_dir, generated)
                write_json(out_dir / "export_checks.json", export_checks)
            else:
                export_checks = {}; changes.append("Rendering stopped because fatal source-data/shape/scale checks failed.")
            failed_checks = [c for c in validation["checks"] if not c["pass"] and c.get("severity") == "error"]
            for item in failed_checks:
                uncertainties.append("Validation %s: %s" % (item["name"], item["detail"]))
            for fmt in ("svg", "png", "pdf"):
                rec = export_checks.get(fmt) if isinstance(export_checks, dict) else None
                if isinstance(rec, dict) and not rec.get("pass"):
                    uncertainties.append("%s export inspection failed/incomplete: %s" %
                                         (fmt.upper(), rec.get("error") or "see export_checks"))
            validation["error_count"] = len(failed_checks); validation["pass"] = not failed_checks
            write_json(out_dir / "validation.json", validation)
            required = contract_fields(contract); supplied = original.get("contract_values") if isinstance(original.get("contract_values"), dict) else {}
            base_for_mapping = {"artifacts": artifact_paths(out_dir), "sources": validation.get("sources", []),
                                "data_files": [data_binder.files[k] for k in sorted(data_binder.files)],
                                "uncertainty": uncertainties, "changes": changes, "export_checks": export_checks}
            protected = set(base_for_mapping) | {"case_id", "status", "main_result", "human_confirmation", "scientific_judgement"}
            unmapped = []
            for key in required:
                if key in supplied or key in protected:
                    continue
                _, mapped = semantic_contract_value(key, contract.get(key) if isinstance(contract, dict) else None, base_for_mapping)
                if not mapped:
                    unmapped.append(key)
            complete = (bool(case.get("case_id")) and bool(required) and validation["pass"] and
                        bool(export_checks.get("pass")) and not unmapped and not original.get("blocking_uncertainty"))
            status = "success" if complete else ("partial" if Path(str(prefix) + ".svg").is_file() else "failed")
        change_record = {"schema_version": SCHEMA, "spec_sha256": canonical_hash(original), "actual_changes": changes,
                         "edit_operations": render_report.get("applied_changes", []),
                         "source_preservation": render_report.get("preservation"),
                         "human_confirmation": original.get("human_confirmation", "not provided")}
        write_json(out_dir / "changes.json", change_record)
        result = assemble_result(case, contract, original, status, out_dir, binder, data_binder,
                                 validation, export_checks, uncertainties, changes, started)
        write_json(out_dir / "result.json", result)
        return result, 0 if status == "success" else (4 if status == "unjudgeable" else (3 if status == "partial" else 2))
    except Exception as exc:
        status = "partial" if Path(str(prefix) + ".svg").is_file() else "failed"
        uncertainties.append("Pipeline exception: %s: %s" % (type(exc).__name__, exc))
        result = assemble_result(case, contract, original, status, out_dir, binder, data_binder,
                                 locals().get("validation", {"pass": False}), locals().get("export_checks", {}),
                                 uncertainties, changes, started, {"type": type(exc).__name__, "message": str(exc)})
        write_json(out_dir / "result.json", result)
        if os.environ.get("CHART_WORKBENCH_DEBUG"):
            traceback.print_exc()
        return result, 3 if status == "partial" else 2


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def load_for_debug(path: Path, input_root: Path) -> Tuple[Dict[str, Any], Dict[str, Any], SourceBinder, DataBinder, List[str], List[Dict[str, Any]]]:
    original = normalise_spec(read_json(path)); binder = SourceBinder(original, input_root); data = DataBinder(input_root)
    resolved, errors, mismatches = resolve_chart(original, data) if original.get("mode") == "chart" else (original, [], [])
    return original, resolved, binder, data, errors, mismatches


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Source-bound editable scientific chart workbench")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scaffold"); p.add_argument("--mode", choices=MODES, default="chart"); p.add_argument("--chart-type", choices=CHART_TYPES, default="bar"); p.add_argument("--out")
    p = sub.add_parser("validate"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("map"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out")
    p = sub.add_parser("render"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="chart"); p.add_argument("--report")
    p = sub.add_parser("edit"); p.add_argument("spec"); p.add_argument("--input-root", default="/input"); p.add_argument("--out-prefix", default="chart"); p.add_argument("--report")
    p = sub.add_parser("check-exports"); p.add_argument("--prefix", default="chart"); p.add_argument("--report"); p.add_argument("--out"); p.add_argument("--work-dir", default="."); p.add_argument("--generated", action="store_true")
    p = sub.add_parser("run")
    p.add_argument("--case", default="/input/case.json"); p.add_argument("--task", default="/input/task.md")
    p.add_argument("--spec", default="/app/work/chart_spec.json"); p.add_argument("--input-root", default="/input")
    p.add_argument("--work-dir", default="/app/work"); p.add_argument("--out-dir", default="/app/output")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "scaffold":
            payload: Any = build_scaffold(args.mode, args.chart_type); code = 0
        elif args.cmd == "validate":
            original, resolved, binder, _, errors, mismatches = load_for_debug(Path(args.spec), Path(args.input_root))
            if original.get("mode") != "chart":
                raise ValueError("validate debug command requires chart mode; use run for edit mode")
            payload = validate_chart(original, resolved, binder, errors, mismatches); code = 0 if payload["pass"] else 3
        elif args.cmd == "map":
            original, resolved, binder, data, _, _ = load_for_debug(Path(args.spec), Path(args.input_root)); binder.verify_all()
            payload = build_mapping(resolved, binder, data); code = 0
        elif args.cmd in ("render", "edit"):
            original, resolved, binder, _, errors, _ = load_for_debug(Path(args.spec), Path(args.input_root)); binder.verify_all()
            prefix = Path(args.out_prefix)
            if args.cmd == "render":
                if original.get("mode") != "chart" or errors:
                    raise ValueError("render requires chart mode and fully resolved source data: " + "; ".join(errors))
                payload = render_chart(resolved, prefix)
            else:
                if original.get("mode") != "edit":
                    raise ValueError("edit requires edit mode")
                payload = edit_svg(original, binder, Path(str(prefix) + ".svg"))
                if Path(str(prefix) + ".svg").is_file():
                    export_edited_svg(Path(str(prefix) + ".svg"), prefix, payload)
            code = 0 if (payload.get("success", True) and not payload.get("errors")) else 3
        elif args.cmd == "check-exports":
            report = read_json(Path(args.report)) if args.report else {"exports": {}}
            payload = check_exports(Path(args.prefix), report, Path(args.work_dir), args.generated); code = 0 if payload.get("pass") else 3
        else:
            result, code = run_pipeline(Path(args.case), Path(args.task), Path(args.spec), Path(args.input_root),
                                        Path(args.work_dir), Path(args.out_dir))
            print(json.dumps({"ok": code == 0, "status": result.get("status"), "case_id": result.get("case_id"),
                              "result": str(Path(args.out_dir) / "result.json"), "exit_code": code}, ensure_ascii=False))
            return code
        text = json.dumps(payload, ensure_ascii=False, indent=2, default=json_default) + "\n"
        if args.cmd == "check-exports":
            out = args.out
        elif args.cmd in ("render", "edit"):
            out = args.report
        else:
            out = getattr(args, "out", None)
        if out:
            atomic_text(Path(out), text); print(json.dumps({"ok": code == 0, "out": out, "step": args.cmd}, ensure_ascii=False))
        else:
            print(text, end="")
        return code
    except Exception as exc:
        print(json.dumps({"ok": False, "error": "%s: %s" % (type(exc).__name__, exc)}, ensure_ascii=False))
        if os.environ.get("CHART_WORKBENCH_DEBUG"):
            traceback.print_exc()
        return 2


if __name__ == "__main__":
    sys.exit(main())
