#!/usr/bin/env python3
"""
abstract_workbench.py — deterministic helpers for editable scientific graphical abstracts.

  scaffold -> abstract.schema.json
  render   spec.json -> abstract.{svg,png,pdf}  (single-page paneled layout)
  validate spec.json -> validate.json
  map      spec.json -> mapping.json  (panel/entity/relation/encoding -> source)

A graphical abstract is a single page with the narrative panels
question -> method -> result -> conclusion, each holding entities, relations and a
key-point text, plus a data encoding (visual channel -> color) and a legend/colorbar.
The same spec yields a structurally identical figure (reproducibility), and the SVG keeps
real <text> with gid layers for editing. The model supplies the scientific reading.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["svg.fonttype"] = "none"
matplotlib.rcParams["pdf.fonttype"] = 42
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyBboxPatch, FancyArrowPatch

SCHEMA = "abstract-workbench/1.0"
PANEL_ROLES = ("question", "method", "result", "conclusion")
ENTITY_KINDS = ("molecule", "cell", "tissue", "material", "device", "sample", "other")
CHANNELS = ("color", "length", "area", "brightness")
PALETTES = ("viridis", "cividis", "magma", "okabe-ito")


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "panels": [{"id": "<unique>", "role": "question|method|result|conclusion", "order": "<int>",
                    "title": "<display>", "text": "<key point>", "source": "<quote ref>",
                    "entities": [{"id": "<unique>", "label": "<display>",
                                  "kind": "molecule|cell|tissue|material|device|sample|other",
                                  "source": "<quote ref>"}],
                    "relations": [{"from": "<entity>", "to": "<entity>",
                                   "type": "activation|inhibition|containment|flow", "source": "<quote ref>"}]}],
        "data_encoding": [{"entity": "<entity id>", "channel": "color|length|area|brightness",
                           "value": "<number>", "unit": "<unit>", "source": "<quote ref>", "palette": "viridis"}],
        "legend": [{"channel": "color", "meaning": "<metric>", "unit": "<unit>", "source": "<quote ref>"}],
        "layout": {"width": 10.0, "height": 7.5, "dpi": 300, "reading_order": "LTR|TTB"},
        "rules": [
            "single page covers question->method->result->conclusion in fixed reading order",
            "every entity/relation/encoding traces to a source; no invented numbers or units",
            "visual channels map to color (colorblind-safe palette) with a legend/colorbar matching unit",
            "same spec -> structurally identical figure (reproducible layout)",
            "editable SVG keeps real <text> and gid layers; PNG/PDF are exports",
        ],
    }


def build_mapping(spec: Dict[str, Any]) -> Dict[str, Any]:
    panels = []
    for p in spec.get("panels") or []:
        panels.append({"id": p.get("id"), "role": p.get("role"), "order": p.get("order"),
                       "source": p.get("source"),
                       "entities": [e.get("id") for e in p.get("entities") or []]})
    return {"schema_version": SCHEMA, "step": "map", "panels": panels,
            "data_encoding": spec.get("data_encoding") or []}


def build_validate(spec: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    panels = spec.get("panels") or []
    roles = [p.get("role") for p in panels]
    missing_roles = [r for r in PANEL_ROLES if r not in roles]
    orders = [p.get("order") for p in panels]
    dup_order = len(orders) != len(set(orders))
    checks.append({"name": "panel_coverage", "pass": (not missing_roles) and (not dup_order),
                   "detail": f"{len(panels)} panels; roles {set(roles)}",
                   "missing": missing_roles[:4] + (["duplicate order"] if dup_order else [])})

    all_ids = {e.get("id") for p in panels for e in p.get("entities") or []}
    bad_ent = [e.get("id") for p in panels for e in p.get("entities") or []
               if not e.get("source") or e.get("kind") not in ENTITY_KINDS]
    checks.append({"name": "entity_sources", "pass": not bad_ent,
                   "detail": f"{len(all_ids)} entities; {len(bad_ent)} missing source or bad kind",
                   "missing": bad_ent[:20]})

    bad_rel = []
    for p in panels:
        for r in p.get("relations") or []:
            if r.get("from") not in all_ids or r.get("to") not in all_ids:
                bad_rel.append(f"{p.get('id')}:{r.get('from')}->{r.get('to')} unknown id")
            elif not r.get("source"):
                bad_rel.append(f"{p.get('id')}:{r.get('from')}->{r.get('to')} no source")
    checks.append({"name": "relation_validity", "pass": not bad_rel,
                   "detail": f"{len(bad_rel)} invalid relations", "missing": bad_rel[:20]})

    denc = spec.get("data_encoding") or []
    bad_denc = [d.get("entity") for d in denc
                if d.get("entity") not in all_ids or d.get("channel") not in CHANNELS
                or d.get("value") is None or not d.get("unit") or not d.get("source")]
    checks.append({"name": "data_encoding", "pass": not bad_denc,
                   "detail": f"{len(denc)} encodings; {len(bad_denc)} missing entity/channel/value/unit/source",
                   "missing": bad_denc[:20]})
    bad_palette = [d.get("palette") for d in denc if d.get("palette") and d.get("palette") not in PALETTES]
    checks.append({"name": "palette_safety", "pass": not bad_palette,
                   "detail": f"{len(bad_palette)} non-colorblind-safe palettes", "missing": bad_palette[:10]})

    used_channels = {d.get("channel") for d in denc}
    legend_channels = {g.get("channel") for g in (spec.get("legend") or [])}
    checks.append({"name": "legend_consistency", "pass": used_channels <= legend_channels,
                   "detail": f"channels used {used_channels} vs legend {legend_channels}",
                   "missing": list(used_channels - legend_channels)[:10]})

    hard = [c for c in checks if c["name"] in ("panel_coverage", "entity_sources", "data_encoding")]
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in hard), "checks": checks}


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #

def _draw_panel(ax, panel, entities, denc_map, vmin, vmax, cmap):
    ax.set_xlim(0, 10); ax.set_ylim(0, 6); ax.axis("off")
    role_labels = {"question": "Question", "method": "Method", "result": "Result", "conclusion": "Conclusion"}
    role_display = role_labels.get(panel.get("role"), panel.get("role"))
    title = (panel.get("title") or "").strip()
    header = f"{panel.get('order')}. {role_display}" + (f": {title}" if title and title.lower() != role_display.lower() else "")
    ax.set_title(header, fontsize=10, loc="left", gid="layer-panel")
    ents = panel.get("entities") or []
    pos = {}
    for k, e in enumerate(ents):
        x = 2 + 6 * ((k + 0.5) / max(len(ents), 1))
        y = 3
        pos[e["id"]] = (x, y)
        t = (denc_map[e["id"]] - vmin) / (vmax - vmin) if denc_map and e["id"] in denc_map and vmax > vmin else 0.5
        fc = cmap(t) if denc_map and e["id"] in denc_map else "#eceff1"
        if e.get("kind") in ("cell", "molecule"):
            ax.add_patch(Ellipse((x, y), 1.4, 0.7, fc=fc, ec="#37474f", lw=1.0, gid="layer-entity"))
        else:
            ax.add_patch(FancyBboxPatch((x - 0.7, y - 0.32), 1.4, 0.64, boxstyle="round,pad=0.02",
                                        fc=fc, ec="#37474f", lw=1.0, gid="layer-entity"))
        ax.text(x, y, e.get("label", e["id"]), ha="center", va="center", fontsize=7, gid="layer-entity-label")
    for r in panel.get("relations") or []:
        if r.get("from") in pos and r.get("to") in pos:
            kw = dict(arrowstyle="-|>" if r.get("type") != "inhibition" else "-[",
                      mutation_scale=12, lw=1.2, color="#455a64", shrinkA=16, shrinkB=16, gid="layer-relation")
            ax.add_patch(FancyArrowPatch(pos[r["from"]], pos[r["to"]], **kw))
    if panel.get("text"):
        ax.text(5, 0.7, panel["text"], ha="center", va="center", fontsize=7, color="#37474f",
                wrap=True, gid="layer-panel")


def build_render(spec: Dict[str, Any], out_prefix: str) -> Dict[str, Any]:
    panels = sorted(spec.get("panels") or [], key=lambda p: p.get("order", 0))
    layout = spec.get("layout") or {}
    W = float(layout.get("width", 10)); H = float(layout.get("height", 7.5))
    dpi = int(layout.get("dpi", 300))
    denc = spec.get("data_encoding") or []
    denc_map = {d.get("entity"): float(d.get("value")) for d in denc if d.get("entity")}
    vmin = min(denc_map.values()) if denc_map else 0
    vmax = max(denc_map.values()) if denc_map else 1
    cmap = plt.cm.viridis
    n = len(panels) or 1
    ncols = 2 if n >= 4 else 1
    nrows = (n + ncols - 1) // ncols
    fig, axes = plt.subplots(nrows, ncols, figsize=(W, H))
    axes = [axes] if not hasattr(axes, "__len__") else list(axes.flat)
    for ax in axes[n:]:
        ax.axis("off")
    for ax, p in zip(axes, panels):
        _draw_panel(ax, p, p.get("entities") or [], denc_map, vmin, vmax, cmap)
    if denc_map:
        sm = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(vmin, vmax))
        sm.set_array([])
        unit = (denc[0].get("unit") if denc else "")
        cbar = fig.colorbar(sm, ax=axes, fraction=0.02, pad=0.02)
        cbar.set_label(f"{denc[0].get('channel')} ({unit})" if denc else "color", gid="layer-legend")
    fig.suptitle(spec.get("title", "Graphical Abstract"), fontsize=12, y=0.99)
    fig.savefig(out_prefix + ".svg", format="svg", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf", bbox_inches="tight")
    plt.close(fig)
    return {"schema_version": SCHEMA, "step": "render", "panels": len(panels),
            "entities": len(denc_map) or sum(len(p.get('entities') or []) for p in panels),
            "files": {"svg": out_prefix + ".svg", "png": out_prefix + ".png", "pdf": out_prefix + ".pdf"}}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic graphical-abstract workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("spec"); s.add_argument("--out-prefix", default="abstract")
    s = sub.add_parser("validate"); s.add_argument("spec"); s.add_argument("--out", default=None)
    s = sub.add_parser("map"); s.add_argument("spec"); s.add_argument("--out", default=None)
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
            result = build_validate(json.loads(Path(args.spec).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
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