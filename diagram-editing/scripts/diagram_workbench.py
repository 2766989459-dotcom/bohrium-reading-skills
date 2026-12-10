#!/usr/bin/env python3
"""
diagram_workbench.py — deterministic helpers for scientific diagram generation/editing.

  scaffold  -> spec.schema.json    (entity/relation/layout/legend/data-mapping schema)
  render    spec.json -> figure.{svg,png,pdf}  (layered editable SVG + previews)
  validate  spec.json [--data data.json] -> validate.json  (traceability & consistency)

Rendering uses matplotlib (editable SVG text; SVG groups via gid for layers).
The model does the scientific judgement (extracting entities/relations from source);
these helpers make the drawing deterministic, editable, exportable and checkable.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["svg.fonttype"] = "none"   # real <text> elements -> editable SVG
matplotlib.rcParams["pdf.fonttype"] = 42       # embed TrueType fonts (journal-friendly)
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle

SCHEMA = "diagram-workbench/1.0"
REL_TYPES = ("activation", "repression", "binding", "flow", "temporal", "contains")
ARROWSTYLE = {"activation": "-|>", "repression": "-[", "binding": "-",
              "flow": "-|>", "temporal": "-|>"}
REL_COLOR = {"activation": "#2e7d32", "repression": "#c62828", "binding": "#455a64",
             "flow": "#1565c0", "temporal": "#6a1b9a"}
KIND_COLOR = {"gene": "#e3f2fd", "protein": "#e8f5e9", "complex": "#fff3e0",
              "process": "#f3e5f5", "condition": "#eceff1", "other": "#fafafa"}


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "entity": {"id": "<unique>", "label": "<display>", "kind": "<gene|protein|complex|process|condition|other>",
                   "source": "<quote ref, e.g. fig3_para2 / table1>", "x": "<float, optional>", "y": "<float, optional>"},
        "relation": {"from": "<entity id>", "to": "<entity id>", "type": list(REL_TYPES),
                     "direction": "<forward|backward|bidirectional>", "source": "<quote ref>"},
        "group": {"id": "<unique>", "label": "<display>", "contains": ["<entity ids>"], "source": "<quote ref>"},
        "legend": [{"label": "<display>", "symbol": "<arrow|bar|line|box>", "source": "<quote ref>"}],
        "data_mapping": [{"category": "<category>", "color": "<#hex>", "count": "<int, optional>", "source": "<quote ref>"}],
        "layout": {"width": 8.0, "height": 5.0, "dpi": 300},
        "export": {"formats": ["svg", "png", "pdf"], "dpi": 300},
        "rules": [
            "every entity/relation/group has a non-empty source (no invented elements)",
            "relation.from/to must reference existing entity ids; direction must be explicit",
            "legend symbols must match the relation types and entity kinds actually used",
            "data_mapping categories must match the data table (names and counts) exactly",
            "editable source is SVG with real <text> elements; PNG/PDF are exports for inspection",
        ],
    }


# --------------------------------------------------------------------------- #
# validation
# --------------------------------------------------------------------------- #

def build_validate(spec: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    ents = spec.get("entities") or []
    rels = spec.get("relations") or []
    groups = spec.get("groups") or []
    ids = {e.get("id") for e in ents}

    no_src_ent = [e.get("id") for e in ents if not e.get("source")]
    checks.append({"name": "entity_sources", "pass": not no_src_ent,
                   "detail": f"{len(ents)} entities; {len(no_src_ent)} without source", "missing": no_src_ent[:20]})

    bad_rel = []
    for r in rels:
        if r.get("from") not in ids or r.get("to") not in ids:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} (unknown id)")
        elif not r.get("source"):
            bad_rel.append(f"{r.get('from')}->{r.get('to')} (no source)")
        elif r.get("type") not in REL_TYPES:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} (bad type {r.get('type')})")
        elif r.get("direction") not in ("forward", "backward", "bidirectional"):
            bad_rel.append(f"{r.get('from')}->{r.get('to')} (bad direction)")
    checks.append({"name": "relation_validity", "pass": not bad_rel,
                   "detail": f"{len(rels)} relations; {len(bad_rel)} invalid", "missing": bad_rel[:20]})

    used_types = {r.get("type") for r in rels}
    legend_symbols = {l.get("symbol") for l in (spec.get("legend") or [])}
    missing_legend = [t for t in used_types if t != "contains" and ARROWSTYLE.get(t) not in legend_symbols]
    checks.append({"name": "legend_consistency", "pass": not missing_legend,
                   "detail": f"{len(used_types)} relation types used; {len(missing_legend)} missing a legend symbol",
                   "missing": missing_legend[:10]})

    no_src_g = [g.get("id") for g in groups if not g.get("source")]
    checks.append({"name": "group_sources", "pass": not no_src_g,
                   "detail": f"{len(groups)} groups; {len(no_src_g)} without source", "missing": no_src_g[:10]})

    # data mapping vs actual data (if provided)
    if data:
        cats = list(data.keys())
        map_cats = [m.get("category") for m in (spec.get("data_mapping") or [])]
        mismatch = [c for c in cats if c not in map_cats] + [c for c in map_cats if c not in cats]
        checks.append({"name": "data_mapping", "pass": not mismatch,
                       "detail": f"data categories {len(cats)} vs mapped {len(map_cats)}", "missing": mismatch[:10]})
    else:
        checks.append({"name": "data_mapping", "pass": True, "detail": "no data table provided; skipped"})

    hard = [c for c in checks if c["name"] in ("entity_sources", "relation_validity", "group_sources")]
    return {"schema_version": SCHEMA, "step": "validate",
            "pass": all(c["pass"] for c in hard), "checks": checks}


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #

def _place(entities: List[Dict[str, Any]], rels: List[Dict[str, Any]], W: float, H: float):
    """Simple layout: honor explicit x/y; otherwise layered by relation order."""
    pos: Dict[str, tuple] = {}
    has_coords = all(e.get("x") is not None and e.get("y") is not None for e in entities)
    if has_coords:
        for e in entities:
            pos[e["id"]] = (float(e["x"]), float(e["y"]))
        return pos
    # layered left->right by topological-ish order from relations
    layer = {}
    for r in rels:
        layer[r["to"]] = max(layer.get(r["to"], 0), layer.get(r["from"], 0) + 1)
    for e in entities:
        layer.setdefault(e["id"], 0)
    depth = max(layer.values()) + 1
    # group entities by layer, stack vertically
    from collections import defaultdict
    by_layer = defaultdict(list)
    for e in entities:
        by_layer[layer[e["id"]]].append(e["id"])
    max_stack = max(len(v) for v in by_layer.values()) or 1
    for lvl, eids in by_layer.items():
        x = W * 0.15 + (W * 0.7) * (lvl / max(depth - 1, 1))
        for i, eid in enumerate(eids):
            y = H * 0.85 - (H * 0.7) * (i / max(max_stack - 1, 1))
            pos[eid] = (x, y)
    return pos


def build_render(spec: Dict[str, Any], out_prefix: str) -> Dict[str, Any]:
    entities = spec.get("entities") or []
    rels = spec.get("relations") or []
    groups = spec.get("groups") or []
    layout = spec.get("layout") or {}
    W = float(layout.get("width", 8)); H = float(layout.get("height", 5))
    dpi = int(spec.get("export", {}).get("dpi", 300))

    pos = _place(entities, rels, W, H)

    fig, ax = plt.subplots(figsize=(W, H))
    ax.set_xlim(0, W); ax.set_ylim(0, H)
    ax.set_aspect("equal"); ax.axis("off")

    # groups (containment boundaries)
    for g in groups:
        members = [pos[i] for i in g.get("contains", []) if i in pos]
        if members:
            xs = [p[0] for p in members]; ys = [p[1] for p in members]
            x0, x1 = min(xs) - 0.7, max(xs) + 0.7
            y0, y1 = min(ys) - 0.55, max(ys) + 0.55
            rect = Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, linestyle="--",
                             edgecolor="#78909c", linewidth=1.2, gid="layer-group")
            ax.add_patch(rect)
            ax.text((x0 + x1) / 2, y1 + 0.12, g.get("label", ""), ha="center", va="bottom",
                    fontsize=9, color="#37474f", style="italic", gid="layer-group")

    # relations (draw first, under entities)
    for r in rels:
        if r.get("from") not in pos or r.get("to") not in pos:
            continue
        a = pos[r["from"]]; b = pos[r["to"]]
        rtype = r.get("type", "binding")
        style = ARROWSTYLE.get(rtype, "-")
        color = REL_COLOR.get(rtype, "#455a64")
        arr = FancyArrowPatch(a, b, arrowstyle=style, mutation_scale=16, lw=1.6,
                              color=color, shrinkA=22, shrinkB=22, gid="layer-relation")
        ax.add_patch(arr)

    # entities
    for e in entities:
        x, y = pos[e["id"]]
        kind = e.get("kind", "other")
        fc = KIND_COLOR.get(kind, "#fafafa")
        box = FancyBboxPatch((x - 0.55, y - 0.28), 1.1, 0.56, boxstyle="round,pad=0.02",
                             fc=fc, ec="#37474f", lw=1.1, gid="layer-entity")
        ax.add_patch(box)
        ax.text(x, y, e.get("label", e["id"]), ha="center", va="center", fontsize=9,
                color="#212121", gid="layer-entity-label")

    # legend
    lx = W - 0.15
    items = [("Activation", "-|>", "#2e7d32"), ("Repression", "-[", "#c62828"),
             ("Binding", "-", "#455a64")]
    for i, (lab, sym, col) in enumerate(items):
        yy = H - 0.25 - i * 0.3
        ax.annotate("", xy=(lx, yy), xytext=(lx - 0.4, yy),
                    arrowprops=dict(arrowstyle=sym, color=col, lw=1.5), gid="layer-legend")
        ax.text(lx + 0.08, yy, lab, ha="left", va="center", fontsize=8, color="#37474f", gid="layer-legend")

    out = Path(out_prefix)
    fig.savefig(str(out) + ".svg", format="svg", bbox_inches="tight", dpi=dpi)
    fig.savefig(str(out) + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(str(out) + ".pdf", format="pdf", bbox_inches="tight")
    plt.close(fig)

    return {"schema_version": SCHEMA, "step": "render",
            "entities": len(entities), "relations": len(rels), "groups": len(groups),
            "files": {"svg": str(out) + ".svg", "png": str(out) + ".png", "pdf": str(out) + ".pdf"}}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic scientific-diagram workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("spec"); s.add_argument("--out-prefix", default="figure")
    s = sub.add_parser("validate"); s.add_argument("spec"); s.add_argument("--data", default=None); s.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "scaffold":
            result = build_scaffold(); payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "render":
            result = build_render(json.loads(Path(args.spec).read_text(encoding="utf-8")), args.out_prefix)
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