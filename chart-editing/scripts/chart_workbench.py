#!/usr/bin/env python3
"""
chart_workbench.py — deterministic helpers for scientific data-chart generation/editing.

  scaffold  -> chart.schema.json   (chart spec schema)
  render    spec.json -> chart.{svg,png,pdf}  (editable SVG + previews)
  map       spec.json -> mapping.json  (glyph -> source field/row traceability)
  validate  spec.json [--data data.json] -> validate.json

matplotlib renders the chart; SVG keeps real <text> (editable) and gid layers.
The model supplies the scientific reading (which column/row means what); these
helpers make the data->glyph mapping explicit, editable, exportable and checkable.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["svg.fonttype"] = "none"
matplotlib.rcParams["pdf.fonttype"] = 42
import matplotlib.pyplot as plt
import numpy as np

SCHEMA = "chart-workbench/1.0"
CHART_TYPES = ("bar", "line", "scatter", "boxplot", "heatmap")


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "chart": {
            "chart_type": "bar|line|scatter|boxplot|heatmap",
            "title": "<display>",
            "categories": ["<x-axis category>"],
            "series": [{"name": "<series>", "values": ["<number>"], "errors": ["<number or null>"],
                        "error_type": "<std|sem|ci95|null>",
                        "source": {"file": "<data file>", "column": "<column>", "rows": "<range>"}}],
            "x_axis": {"label": "<label>", "unit": "<unit|null>", "source": "<quote ref>"},
            "y_axis": {"label": "<label>", "unit": "<unit|null>", "source": "<quote ref>"},
            "significance": [{"pairs": ["<seriesA>", "<seriesB>"], "level": "*|**|ns", "source": "<quote ref>"}],
            "sample_size": {"n": "<int>", "source": "<quote ref>"},
            "style": {"width": 6.0, "height": 4.5, "dpi": 300},
            "export": {"formats": ["svg", "png", "pdf"]},
        },
        "rules": [
            "every series has a source (file + column + rows); every plotted value traces to source data",
            "x/y axes have label + unit + source; magnitude and unit written as in the source",
            "error bars declare their meaning (std/sem/ci95) and the sample size",
            "legend/color mapping matches the series exactly (count and names)",
            "editable source is SVG with real <text>; PNG/PDF are exports for inspection",
        ],
    }


# --------------------------------------------------------------------------- #
# validation & mapping
# --------------------------------------------------------------------------- #

def _num(v: Any) -> Optional[float]:
    if v is None or v == "":
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def build_mapping(spec: Dict[str, Any]) -> Dict[str, Any]:
    ctype = spec.get("chart_type")
    rows: List[Dict[str, Any]] = []
    if ctype in ("bar", "line"):
        cats = spec.get("categories") or []
        for s in spec.get("series") or []:
            vals = s.get("values") or []
            src = s.get("source") or {}
            for i, v in enumerate(vals):
                rows.append({"series": s.get("name"), "category": cats[i] if i < len(cats) else i,
                             "value": v, "source_file": src.get("file"), "source_column": src.get("column"),
                             "source_rows": src.get("rows")})
    elif ctype == "scatter":
        for s in spec.get("series") or []:
            xs = s.get("x") or []; ys = s.get("y") or []
            src = s.get("source") or {}
            for x, y in zip(xs, ys):
                rows.append({"series": s.get("name"), "x": x, "y": y,
                             "source_file": src.get("file"), "source_column": src.get("column")})
    elif ctype == "boxplot":
        labels = spec.get("labels") or []
        for i, arr in enumerate(spec.get("data") or []):
            rows.append({"category": labels[i] if i < len(labels) else i, "values": arr,
                         "source": (spec.get("source") or {}).get("file")})
    elif ctype == "heatmap":
        rows.append({"matrix": spec.get("matrix"), "row_labels": spec.get("row_labels"),
                     "col_labels": spec.get("col_labels"), "source": (spec.get("source") or {}).get("file")})
    return {"schema_version": SCHEMA, "step": "map", "chart_type": ctype, "mapping": rows}


def build_validate(spec: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    ctype = spec.get("chart_type")

    if ctype not in CHART_TYPES:
        checks.append({"name": "chart_type", "pass": False, "detail": f"unknown type {ctype}"})
    else:
        checks.append({"name": "chart_type", "pass": True, "detail": ctype})

    # series sources
    if ctype in ("bar", "line", "scatter"):
        series = spec.get("series") or []
        unsourced = [s.get("name") for s in series if not (s.get("source") or {}).get("file")]
        checks.append({"name": "series_sources", "pass": not unsourced,
                       "detail": f"{len(series)} series; {len(unsourced)} without source file", "missing": unsourced[:10]})
        bad_values = [s.get("name") for s in series if any(_num(v) is None for v in (s.get("values") or []))]
        checks.append({"name": "value_integrity", "pass": not bad_values,
                       "detail": f"{len(bad_values)} series with non-numeric/missing values", "missing": bad_values[:10]})
        has_err = any((s.get("errors") or []) for s in series)
        if has_err:
            no_err_type = [s.get("name") for s in series if (s.get("errors") or []) and not s.get("error_type")]
            checks.append({"name": "error_type", "pass": not no_err_type,
                           "detail": f"{len(no_err_type)} series with errors but no error_type", "missing": no_err_type[:10]})
            checks.append({"name": "sample_size", "pass": bool((spec.get("sample_size") or {}).get("n")),
                           "detail": "sample_size present" if (spec.get("sample_size") or {}).get("n") else "sample_size missing"})
        else:
            checks.append({"name": "error_type", "pass": True, "detail": "no error bars"})
            checks.append({"name": "sample_size", "pass": True, "detail": "n/a (no errors)"})

    # axes
    xa, ya = spec.get("x_axis") or {}, spec.get("y_axis") or {}
    missing_axis = []
    if not (xa.get("label")): missing_axis.append("x label")
    if not (ya.get("label")): missing_axis.append("y label")
    checks.append({"name": "axis_labels", "pass": not missing_axis,
                   "detail": f"{2 - len(missing_axis)}/2 axis labels present", "missing": missing_axis})

    # legend == series names (bar/line/scatter)
    if ctype in ("bar", "line", "scatter"):
        names = [s.get("name") for s in (spec.get("series") or [])]
        legend = spec.get("legend") or []
        legend_names = [l.get("label") if isinstance(l, dict) else l for l in legend]
        mismatch = [n for n in names if n not in legend_names] if legend else []
        checks.append({"name": "legend_consistency", "pass": not mismatch if legend else True,
                       "detail": f"{len(names)} series; legend {'present' if legend else 'absent (will use series names)'}",
                       "missing": mismatch[:10]})

    # data table vs categories (optional)
    if data:
        dcols = list(data.keys())
        cats = spec.get("categories") or []
        missing_cat = [c for c in cats if c not in dcols]
        checks.append({"name": "data_categories", "pass": not missing_cat,
                       "detail": f"categories {len(cats)} vs data columns {len(dcols)}", "missing": missing_cat[:10]})
    else:
        checks.append({"name": "data_categories", "pass": True, "detail": "no data table provided; skipped"})

    hard = [c for c in checks if c["name"] in ("chart_type", "series_sources", "value_integrity", "axis_labels")]
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in hard), "checks": checks}


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #

def _render_bar_line(spec, out, is_line=False):
    cats = spec.get("categories") or []
    series = spec.get("series") or []
    x = np.arange(len(cats))
    fig, ax = plt.subplots(figsize=(spec.get("style", {}).get("width", 6), spec.get("style", {}).get("height", 4.5)))
    n = len(series) or 1
    width = 0.8 / n
    for j, s in enumerate(series):
        vals = [_num(v) for v in (s.get("values") or [])]
        errs = [_num(e) for e in (s.get("errors") or [])] if any(s.get("errors") or []) else None
        off = (j - (n - 1) / 2) * width
        if is_line:
            ax.errorbar(x, vals, yerr=errs, label=s.get("name"), marker="o", capsize=3, linewidth=1.5, gid="layer-series")
        else:
            ax.bar(x + off, vals, yerr=errs, width=width, label=s.get("name"),
                   capsize=3, edgecolor="#37474f", linewidth=0.8, gid="layer-series")
    ax.set_xticks(x); ax.set_xticklabels(cats, gid="layer-axis")
    _style_axes(ax, spec)


def _render_scatter(spec, out):
    fig, ax = plt.subplots(figsize=(spec.get("style", {}).get("width", 6), spec.get("style", {}).get("height", 4.5)))
    for s in spec.get("series") or []:
        xs = [_num(v) for v in (s.get("x") or [])]; ys = [_num(v) for v in (s.get("y") or [])]
        ax.scatter(xs, ys, label=s.get("name"), s=28, gid="layer-series")
    _style_axes(ax, spec)


def _render_boxplot(spec, out):
    fig, ax = plt.subplots(figsize=(spec.get("style", {}).get("width", 6), spec.get("style", {}).get("height", 4.5)))
    ax.boxplot(spec.get("data") or [], tick_labels=spec.get("labels") or [], gid="layer-series")
    ax.set_xticklabels(spec.get("labels") or [], gid="layer-axis")
    _style_axes(ax, spec)


def _render_heatmap(spec, out):
    fig, ax = plt.subplots(figsize=(spec.get("style", {}).get("width", 6), spec.get("style", {}).get("height", 4.5)))
    mat = np.array(spec.get("matrix") or [], dtype=float)
    im = ax.imshow(mat, aspect="auto", cmap="viridis", gid="layer-series")
    ax.set_xticks(range(len(spec.get("col_labels") or [])))
    ax.set_xticklabels(spec.get("col_labels") or [], gid="layer-axis")
    ax.set_yticks(range(len(spec.get("row_labels") or [])))
    ax.set_yticklabels(spec.get("row_labels") or [], gid="layer-axis")
    fig.colorbar(im, ax=ax)


def _style_axes(ax, spec):
    xa = spec.get("x_axis") or {}; ya = spec.get("y_axis") or {}
    xu = f" ({xa['unit']})" if xa.get("unit") else ""
    yu = f" ({ya['unit']})" if ya.get("unit") else ""
    ax.set_xlabel(f"{xa.get('label','')}{xu}", gid="layer-axis")
    ax.set_ylabel(f"{ya.get('label','')}{yu}", gid="layer-axis")
    if ax.get_legend_handles_labels()[0]:
        leg = ax.legend(frameon=False)
        leg.set_gid("layer-legend")
    ax.set_title(spec.get("title", ""), gid="layer-title")
    ax.spines["top"].set_visible(False); ax.spines["right"].set_visible(False)


def build_render(spec: Dict[str, Any], out_prefix: str) -> Dict[str, Any]:
    ctype = spec.get("chart_type")
    if ctype == "bar":
        _render_bar_line(spec, out_prefix, is_line=False)
    elif ctype == "line":
        _render_bar_line(spec, out_prefix, is_line=True)
    elif ctype == "scatter":
        _render_scatter(spec, out_prefix)
    elif ctype == "boxplot":
        _render_boxplot(spec, out_prefix)
    elif ctype == "heatmap":
        _render_heatmap(spec, out_prefix)
    else:
        raise ValueError(f"unsupported chart_type {ctype}")
    dpi = int(spec.get("style", {}).get("dpi", 300))
    fig = plt.gcf()
    fig.savefig(out_prefix + ".svg", format="svg", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf", bbox_inches="tight")
    plt.close(fig)
    return {"schema_version": SCHEMA, "step": "render", "chart_type": ctype,
            "files": {"svg": out_prefix + ".svg", "png": out_prefix + ".png", "pdf": out_prefix + ".pdf"}}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic data-chart workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("spec"); s.add_argument("--out-prefix", default="chart")
    s = sub.add_parser("map"); s.add_argument("spec"); s.add_argument("--out", default=None)
    s = sub.add_parser("validate"); s.add_argument("spec"); s.add_argument("--data", default=None); s.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "scaffold":
            result = build_scaffold(); payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "render":
            result = build_render(json.loads(Path(args.spec).read_text(encoding="utf-8")), args.out_prefix)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "map":
            result = build_mapping(json.loads(Path(args.spec).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            spec = json.loads(Path(args.spec).read_text(encoding="utf-8"))
            data = json.loads(Path(args.data).read_text(encoding="utf-8")) if args.data else None
            result = build_validate(spec, data); payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)); return 2
    out_path = getattr(args, "out", None)
    if out_path:
        Path(out_path).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": out_path, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())