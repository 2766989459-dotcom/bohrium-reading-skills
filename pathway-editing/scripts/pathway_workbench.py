#!/usr/bin/env python3
"""
pathway_workbench.py — deterministic helpers for biological mechanism & pathway diagrams.

  scaffold  -> pathway.schema.json
  render    spec.json -> pathway.{svg,png,pdf}  (compartment bands + layered editable SVG)
  validate  spec.json -> validate.json
  map       spec.json -> mapping.json  (entity/edge -> source traceability)

Distinguishing features vs a generic schematic: biological entity kinds (gene/protein/
complex/family/cell_type), rich interaction semantics (activation/inhibition/phosphorylation/
ubiquitination/binding/recruitment/transport), compartment topology (membrane/cytoplasm/
nucleus bands), and node data encoding (expression/confidence -> color). The model makes
the scientific reading; these helpers enforce structure, naming, semantics and export.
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
from matplotlib.patches import Ellipse, FancyBboxPatch, FancyArrowPatch, Rectangle

SCHEMA = "pathway-workbench/1.0"
REL_SPEC = {
    "activation": {"arrow": "-|>", "color": "#2e7d32", "label": None},
    "inhibition": {"arrow": "-[", "color": "#c62828", "label": None},
    "phosphorylation": {"arrow": "-|>", "color": "#1565c0", "label": "P"},
    "ubiquitination": {"arrow": "-|>", "color": "#6a1b9a", "label": "Ub"},
    "binding": {"arrow": "-", "color": "#455a64", "label": None},
    "recruitment": {"arrow": "-|>", "color": "#e65100", "label": None, "linestyle": "--"},
    "transport": {"arrow": "-|>", "color": "#00838f", "label": None},
}
KIND_SPEC = {
    "gene": {"shape": "ellipse", "italic": True, "color": "#e3f2fd"},
    "protein": {"shape": "round", "italic": False, "color": "#e8f5e9"},
    "complex": {"shape": "square", "italic": False, "color": "#fff3e0"},
    "family": {"shape": "round", "italic": False, "color": "#fce4ec", "dashed": True},
    "cell_type": {"shape": "round", "italic": False, "color": "#f3e5f5"},
    "other": {"shape": "round", "italic": False, "color": "#fafafa"},
}


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "entity": {"id": "<unique>", "label": "<display>", "canonical": "<canonical name>",
                   "aliases": ["<synonym>"], "species": "<Hs|Mm|...>",
                   "kind": "gene|protein|complex|family|cell_type|other",
                   "compartment": "<membrane|cytoplasm|nucleus|extracellular|...>",
                   "source": "<quote ref>"},
        "relation": {"from": "<entity id>", "to": "<entity id>",
                     "type": "activation|inhibition|phosphorylation|ubiquitination|binding|recruitment|transport",
                     "direction": "forward|backward|bidirectional", "source": "<quote ref>"},
        "compartment": {"id": "<unique>", "label": "<display>", "order": "<int, top->bottom>"},
        "data_encoding": [{"entity": "<entity id>", "metric": "<expression|confidence|...>",
                           "value": "<number>", "source": "<quote ref>"}],
        "legend": [{"label": "<display>", "symbol": "<arrow|bar|line|P|Ub>", "source": "<quote ref>"}],
        "layout": {"width": 8.0, "height": 5.5, "dpi": 300},
        "rules": [
            "gene entities italicized and distinct from proteins; canonical + alias + species recorded",
            "interaction types map to distinct arrow endpoints (activation arrow, inhibition T-bar, P/Ub labels)",
            "entities placed in their compartment; receptors on membrane, transcription factors in nucleus",
            "cross-compartment movement uses 'transport'; node color encodes data and matches legend",
            "editable SVG keeps real <text>; PNG/PDF are exports",
        ],
    }


def build_mapping(spec: Dict[str, Any]) -> Dict[str, Any]:
    ents = {e.get("id"): e for e in spec.get("entities") or []}
    edges = []
    for r in spec.get("relations") or []:
        edges.append({"from": r.get("from"), "to": r.get("to"), "type": r.get("type"),
                      "source": r.get("source")})
    return {"schema_version": SCHEMA, "step": "map",
            "entities": [{"id": e.get("id"), "canonical": e.get("canonical"), "source": e.get("source")}
                         for e in spec.get("entities") or []],
            "edges": edges}


def build_validate(spec: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    ents = spec.get("entities") or []
    rels = spec.get("relations") or []
    comps = spec.get("compartments") or []
    comp_ids = {c.get("id") for c in comps}
    ids = {e.get("id") for e in ents}

    # naming / kind / compartment / source
    bad_ent = [e.get("id") for e in ents
               if not e.get("source") or e.get("kind") not in KIND_SPEC]
    checks.append({"name": "entity_naming", "pass": not bad_ent,
                   "detail": f"{len(ents)} entities; {len(bad_ent)} missing source or bad kind",
                   "missing": bad_ent[:20]})
    if comps:
        misplaced = [e.get("id") for e in ents if e.get("compartment") not in comp_ids]
        checks.append({"name": "compartment_placement", "pass": not misplaced,
                       "detail": f"{len(misplaced)} entities in undeclared compartment", "missing": misplaced[:20]})

    # relation semantics
    bad_rel = []
    for r in rels:
        if r.get("from") not in ids or r.get("to") not in ids:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} unknown id")
        elif r.get("type") not in REL_SPEC:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} bad type {r.get('type')}")
        elif r.get("direction") not in ("forward", "backward", "bidirectional"):
            bad_rel.append(f"{r.get('from')}->{r.get('to')} bad direction")
        elif not r.get("source"):
            bad_rel.append(f"{r.get('from')}->{r.get('to')} no source")
    checks.append({"name": "relation_semantics", "pass": not bad_rel,
                   "detail": f"{len(rels)} relations; {len(bad_rel)} invalid", "missing": bad_rel[:20]})

    # cross-compartment movement should be 'transport'
    if comps:
        ecomp = {e.get("id"): e.get("compartment") for e in ents}
        cross = [f"{r.get('from')}->{r.get('to')}" for r in rels
                 if ecomp.get(r.get("from")) != ecomp.get(r.get("to")) and r.get("type") != "transport"]
        checks.append({"name": "translocation_semantics", "pass": True,
                       "detail": f"{len(cross)} cross-compartment non-transport edges (review)",
                       "warnings": cross[:20]})

    # data encoding
    denc = spec.get("data_encoding") or []
    bad_denc = [d.get("entity") for d in denc
                if d.get("entity") not in ids or not d.get("source") or d.get("value") is None]
    checks.append({"name": "data_encoding", "pass": not bad_denc,
                   "detail": f"{len(denc)} encodings; {len(bad_denc)} missing entity/source/value",
                   "missing": bad_denc[:20]})

    # legend covers relation types used
    used = {r.get("type") for r in rels}
    legend_symbols = {l.get("symbol") for l in (spec.get("legend") or [])}
    missing_leg = [t for t in used if REL_SPEC[t]["arrow"] not in legend_symbols]
    checks.append({"name": "legend_consistency", "pass": not missing_leg,
                   "detail": f"{len(used)} types used; {len(missing_leg)} missing legend symbol",
                   "missing": missing_leg[:10]})

    hard = [c for c in checks if c["name"] in ("entity_naming", "relation_semantics", "data_encoding")]
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in hard), "checks": checks}


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #

def _layout(entities, compartments, W, H):
    order = sorted(compartments, key=lambda c: c.get("order", 0))
    n = max(len(order), 1)
    band_h = H / n
    bands = {}
    for i, c in enumerate(order):
        y_top = H - band_h * (i + 1)
        bands[c["id"]] = (y_top, band_h)
    from collections import defaultdict
    by_comp = defaultdict(list)
    for e in entities:
        by_comp[e.get("compartment") or ""].append(e)
    pos = {}
    for cid, es in by_comp.items():
        y_top, bh = bands.get(cid, (0, H))
        yc = y_top + bh / 2
        for k, e in enumerate(es):
            if e.get("x") is not None and e.get("y") is not None:
                pos[e["id"]] = (float(e["x"]), float(e["y"]))
            elif e.get("x") is not None:
                pos[e["id"]] = (float(e["x"]), yc)
            else:
                pos[e["id"]] = (W * 0.15 + W * 0.7 * ((k + 1) / (len(es) + 1)), yc)
    return pos, bands, band_h


def build_render(spec: Dict[str, Any], out_prefix: str) -> Dict[str, Any]:
    entities = spec.get("entities") or []
    rels = spec.get("relations") or []
    comps = spec.get("compartments") or []
    denc = spec.get("data_encoding") or []
    layout = spec.get("layout") or {}
    W = float(layout.get("width", 8)); H = float(layout.get("height", 5.5))
    dpi = int(layout.get("dpi", 300))

    pos, bands, _ = _layout(entities, comps, W, H)

    # data encoding -> color map
    denc_map = {d.get("entity"): float(d.get("value")) for d in denc if d.get("entity")}
    vmin = min(denc_map.values()) if denc_map else 0
    vmax = max(denc_map.values()) if denc_map else 1

    fig, ax = plt.subplots(figsize=(W, H))
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.set_aspect("equal"); ax.axis("off")

    # compartment bands
    for c in comps:
        y_top, bh = bands.get(c["id"], (0, H))
        ax.add_patch(Rectangle((0.08 * W, y_top), 0.84 * W, bh, fill=False, linestyle="--",
                               edgecolor="#b0bec5", linewidth=1.0, gid="layer-compartment"))
        ax.text(0.1 * W, y_top + bh - 0.12, c.get("label", ""), ha="left", va="top",
                fontsize=9, color="#607d8b", style="italic", gid="layer-compartment")

    # relations (feedback/backward edges are curved to avoid overlapping the forward edge)
    edge_set = {(r.get("from"), r.get("to")) for r in rels}
    for r in rels:
        if r.get("from") not in pos or r.get("to") not in pos:
            continue
        a, b = pos[r["from"]], pos[r["to"]]
        spec_r = REL_SPEC.get(r.get("type"), REL_SPEC["binding"])
        kw = dict(arrowstyle=spec_r["arrow"], mutation_scale=16, lw=1.6,
                  color=spec_r["color"], shrinkA=24, shrinkB=24, gid="layer-relation")
        if "linestyle" in spec_r:
            kw["linestyle"] = spec_r["linestyle"]
        backward = b[0] < a[0]
        mutual = (r.get("to"), r.get("from")) in edge_set
        if backward or mutual:
            kw["connectionstyle"] = "arc3,rad=0.35"
        ax.add_patch(FancyArrowPatch(a, b, **kw))
        if spec_r.get("label"):
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            ax.text(mx, my + 0.1, spec_r["label"], ha="center", va="bottom", fontsize=7,
                    color=spec_r["color"], fontweight="bold", gid="layer-relation")

    # entities
    cmap = plt.cm.coolwarm
    for e in entities:
        x, y = pos[e["id"]]
        ks = KIND_SPEC.get(e.get("kind"), KIND_SPEC["other"])
        if denc_map and e["id"] in denc_map:
            t = (denc_map[e["id"]] - vmin) / (vmax - vmin) if vmax > vmin else 0.5
            fc = cmap(t)
        else:
            fc = ks["color"]
        ec = "#37474f"
        if ks.get("dashed"):
            ec, ls = "#ad1457", "--"
        else:
            ls = "-"
        if ks["shape"] == "ellipse":
            ax.add_patch(Ellipse((x, y), 1.3, 0.55, fc=fc, ec=ec, lw=1.1, linestyle=ls, gid="layer-entity"))
        else:
            box = FancyBboxPatch((x - 0.65, y - 0.28), 1.3, 0.56,
                                 boxstyle="round,pad=0.02" if ks["shape"] == "round" else "square,pad=0.02",
                                 fc=fc, ec=ec, lw=1.1, linestyle=ls, gid="layer-entity")
            ax.add_patch(box)
        ax.text(x, y, e.get("label", e["id"]), ha="center", va="center", fontsize=8.5,
                color="#212121", style="italic" if ks["italic"] else "normal", gid="layer-entity-label")

    # legend
    lx = W - 0.15
    items = [("Activation", "-|>", "#2e7d32"), ("Inhibition", "-[", "#c62828"),
             ("Phosphorylation", "-|>", "#1565c0"), ("Binding", "-", "#455a64")]
    for i, (lab, sym, col) in enumerate(items):
        yy = H - 0.25 - i * 0.28
        ax.annotate("", xy=(lx, yy), xytext=(lx - 0.4, yy),
                    arrowprops=dict(arrowstyle=sym, color=col, lw=1.5), gid="layer-legend")
        ax.text(lx + 0.08, yy, lab, ha="left", va="center", fontsize=7.5, color="#37474f", gid="layer-legend")

    fig.savefig(out_prefix + ".svg", format="svg", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf", bbox_inches="tight")
    plt.close(fig)
    return {"schema_version": SCHEMA, "step": "render",
            "entities": len(entities), "relations": len(rels), "compartments": len(comps),
            "files": {"svg": out_prefix + ".svg", "png": out_prefix + ".png", "pdf": out_prefix + ".pdf"}}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic biological-pathway workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("spec"); s.add_argument("--out-prefix", default="pathway")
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