#!/usr/bin/env python3
"""
pathway_workbench.py 2.0 — biological mechanism/pathway drawing, checking and source-preserving edit.

  scaffold -> pathway.schema.json
  render   spec.json --out-prefix pathway  (editable layered SVG + PNG/PDF + export checks)
  validate spec.json --out validate.json
  map      spec.json --out mapping.json
  edit     base_spec.json edits.json --out edited_spec.json

The model reads the actual material and supplies entities, relations, compartments, evidence
and layout. This script handles deterministic rendering and structural checks. It never infers
missing biological facts or numbers. SVG text remains editable; every entity/relation/encoding
keeps a source. `edit` changes a JSON spec only, recording before/after and requiring a reason;
the edited spec can be rendered again without losing its evidence chain.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import matplotlib
matplotlib.use("Agg")
matplotlib.rcParams["svg.fonttype"] = "none"
matplotlib.rcParams["pdf.fonttype"] = 42
import matplotlib.pyplot as plt
from matplotlib.patches import Ellipse, FancyBboxPatch, FancyArrowPatch, Rectangle
from matplotlib.lines import Line2D

SCHEMA = "pathway-workbench/2.0"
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


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "entity": {"id": "<unique>", "label": "<display>", "canonical": "<canonical name>",
                   "aliases": ["<synonym>"], "species": "<Hs|Mm|...>", "role": "<receptor|kinase|transcription_factor|...>",
                   "kind": "gene|protein|complex|family|cell_type|other",
                   "compartment": "<declared compartment id>", "source": "<quote ref>",
                   "rank": "<optional layout rank>", "x": "<optional>", "y": "<optional>"},
        "relation": {"from": "<entity id>", "to": "<entity id>", "type": "|".join(REL_SPEC),
                     "direction": "forward|backward|bidirectional", "evidence_strength": "direct|inferential|uncertain",
                     "source": "<quote ref>"},
        "compartment": {"id": "<unique>", "label": "<display>", "order": "<int top->bottom>", "source": "<quote ref>"},
        "data_encoding": [{"entity": "<entity id>", "metric": "<expression|confidence|...>",
                           "value": "<number>", "unit": "<unit>", "source": "<quote ref>"}],
        "legend": [{"type": "<relation type>", "label": "<display>", "source": "<quote ref>"}],
        "layout": {"width": 8.0, "height": 5.5, "dpi": 300},
        "edit_operation": {"op": "update_entity|update_relation|add_entity|add_relation|remove_relation|update_encoding|update_compartment|update_legend|update_layout",
                            "reason": "<why this edit is justified>", "source": "<new evidence if changed>"},
        "rules": [
            "canonical names, aliases, species and gene/protein kinds are recorded; genes are italicized",
            "each relation type has a distinct visual semantic; backward/bidirectional directions are rendered explicitly",
            "compartment membership and cross-compartment transport are checked; receptor/TF placement is reviewed",
            "data encoding has numeric value, unit and source and is shown with a colorbar",
            "legend is generated from used relation types and data encoding, not from a fixed subset",
            "every edit records reason and before/after while preserving the original source unless replaced by new evidence",
            "editable SVG keeps real <text> and layer ids; PNG/PDF are checked exports"
        ],
    }


def build_mapping(spec: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "map",
        "entities": [{k: e.get(k) for k in ("id", "label", "canonical", "aliases", "species", "kind", "role", "compartment", "source")}
                     for e in spec.get("entities") or []],
        "relations": [{k: r.get(k) for k in ("from", "to", "type", "direction", "evidence_strength", "source")}
                      for r in spec.get("relations") or []],
        "compartments": [{k: c.get(k) for k in ("id", "label", "order", "source")}
                         for c in spec.get("compartments") or []],
        "data_encoding": spec.get("data_encoding") or [],
        "legend": spec.get("legend") or [],
        "edit_history": spec.get("edit_history") or [],
    }


def _legend_has_type(legend: List[Dict[str, Any]], rel_type: str) -> bool:
    spec = REL_SPEC[rel_type]
    for item in legend:
        if item.get("type") == rel_type:
            return True
        # backward compatibility with the 1.0 symbol-based schema
        if item.get("symbol") == spec["arrow"] and rel_type in ("activation", "inhibition", "binding"):
            return True
        if item.get("label", "").lower() == rel_type.lower():
            return True
    return False


def build_validate(spec: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    ents = spec.get("entities") or []
    rels = spec.get("relations") or []
    comps = spec.get("compartments") or []
    ids = {e.get("id") for e in ents}
    comp_ids = {c.get("id") for c in comps}

    bad_ent = []
    for e in ents:
        if not e.get("id") or not e.get("label") or not e.get("canonical") or not e.get("source") or e.get("kind") not in KIND_SPEC:
            bad_ent.append(e.get("id"))
    checks.append({"name": "entity_naming", "pass": not bad_ent,
                   "detail": f"{len(ents)} entities; require id/label/canonical/kind/source", "missing": bad_ent[:20]})
    if comps:
        misplaced = [e.get("id") for e in ents if e.get("compartment") not in comp_ids]
        checks.append({"name": "compartment_placement", "pass": not misplaced,
                       "detail": f"{len(misplaced)} entities in undeclared compartment", "missing": misplaced[:20]})
        unsourced_comp = [c.get("id") for c in comps if not c.get("source")]
        checks.append({"name": "compartment_sources", "pass": not unsourced_comp,
                       "detail": f"{len(unsourced_comp)} compartments lack source", "missing": unsourced_comp[:20]})
        role_warnings = []
        for e in ents:
            role = (e.get("role") or "").lower()
            comp = str(e.get("compartment") or "").lower()
            if role == "receptor" and "membrane" not in comp:
                role_warnings.append(f"{e.get('id')}: receptor not in membrane")
            if role == "transcription_factor" and "nucleus" not in comp:
                role_warnings.append(f"{e.get('id')}: transcription factor not in nucleus")
        checks.append({"name": "role_compartment_review", "pass": True,
                       "detail": f"{len(role_warnings)} role/compartment pairs require review", "warnings": role_warnings[:20]})

    bad_rel = []
    seen = set()
    duplicates = []
    for r in rels:
        key = (r.get("from"), r.get("to"), r.get("type"), r.get("direction"))
        if key in seen:
            duplicates.append(str(key))
        seen.add(key)
        if r.get("from") not in ids or r.get("to") not in ids:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} unknown id")
        elif r.get("type") not in REL_SPEC:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} bad type {r.get('type')}")
        elif r.get("direction") not in DIRECTIONS:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} bad direction")
        elif not r.get("source"):
            bad_rel.append(f"{r.get('from')}->{r.get('to')} no source")
        elif r.get("evidence_strength") and r.get("evidence_strength") not in EVIDENCE_STRENGTHS:
            bad_rel.append(f"{r.get('from')}->{r.get('to')} bad evidence_strength")
    checks.append({"name": "relation_semantics", "pass": not bad_rel,
                   "detail": f"{len(rels)} relations; {len(bad_rel)} invalid", "missing": bad_rel[:20]})
    checks.append({"name": "relation_uniqueness", "pass": not duplicates,
                   "detail": f"{len(duplicates)} duplicate directed typed edges", "missing": duplicates[:20]})

    if comps:
        ecomp = {e.get("id"): e.get("compartment") for e in ents}
        cross = [f"{r.get('from')}->{r.get('to')}" for r in rels
                 if ecomp.get(r.get("from")) != ecomp.get(r.get("to")) and r.get("type") != "transport"]
        checks.append({"name": "translocation_semantics", "pass": True,
                       "detail": f"{len(cross)} cross-compartment non-transport edges require biological review",
                       "warnings": cross[:20]})

    denc = spec.get("data_encoding") or []
    bad_denc = []
    for d in denc:
        try:
            numeric = float(d.get("value"))
            finite = math.isfinite(numeric)
        except (TypeError, ValueError):
            finite = False
        if d.get("entity") not in ids or not d.get("metric") or not d.get("unit") or not d.get("source") or not finite:
            bad_denc.append(d.get("entity"))
    checks.append({"name": "data_encoding", "pass": not bad_denc,
                   "detail": f"{len(denc)} encodings; require entity/metric/finite value/unit/source", "missing": bad_denc[:20]})

    used = {r.get("type") for r in rels if r.get("type") in REL_SPEC}
    legend = spec.get("legend") or []
    missing_leg = [t for t in sorted(used) if not _legend_has_type(legend, t)]
    checks.append({"name": "legend_consistency", "pass": not missing_leg,
                   "detail": f"{len(used)} used relation types; legend must cover each type", "missing": missing_leg[:20]})
    hard_names = {"entity_naming", "compartment_placement", "compartment_sources", "relation_semantics",
                  "relation_uniqueness", "data_encoding", "legend_consistency"}
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in checks if c["name"] in hard_names),
            "checks": checks}


def _layout(entities: List[Dict[str, Any]], compartments: List[Dict[str, Any]], W: float, H: float):
    ordered = sorted(compartments, key=lambda c: c.get("order", 0))
    n = max(len(ordered), 1)
    band_h = H / n
    bands = {}
    for i, c in enumerate(ordered):
        bands[c["id"]] = (H - band_h * (i + 1), band_h)
    grouped = defaultdict(list)
    for e in entities:
        grouped[e.get("compartment") or (ordered[0]["id"] if ordered else "")].append(e)
    pos = {}
    for cid, items in grouped.items():
        items = sorted(items, key=lambda e: (e.get("rank", 0), str(e.get("id"))))
        y_top, bh = bands.get(cid, (0, H))
        count = len(items)
        cols = max(1, math.ceil(math.sqrt(count)))
        rows = max(1, math.ceil(count / cols))
        for k, e in enumerate(items):
            col, row = k % cols, k // cols
            x = W * 0.18 + W * 0.64 * ((col + 0.5) / cols)
            y = y_top + bh * (1 - (row + 0.5) / rows)
            if e.get("x") is not None:
                x = float(e["x"])
            if e.get("y") is not None:
                y = float(e["y"])
            pos[e["id"]] = (x, y)
    return pos, bands


def _draw_compartments(ax, comps, bands, W, H):
    for c in comps:
        y_top, bh = bands.get(c["id"], (0, H))
        cid = str(c.get("id", "")).lower()
        if "membrane" in cid:
            for offset in (0.05, 0.12):
                ax.plot([0.08 * W, 0.92 * W], [y_top + bh / 2 + offset, y_top + bh / 2 + offset],
                        color="#90a4ae", lw=1.0, gid="layer-compartment")
        else:
            ax.add_patch(Rectangle((0.08 * W, y_top), 0.84 * W, bh, fill=False, linestyle="--",
                                   edgecolor="#b0bec5", linewidth=1.0, gid="layer-compartment"))
        ax.text(0.1 * W, y_top + bh - 0.12, c.get("label", ""), ha="left", va="top",
                fontsize=8.5, color="#607d8b", style="italic", gid="layer-compartment")


def _draw_relation(ax, r, pos, mutual):
    if r.get("from") not in pos or r.get("to") not in pos:
        return
    a, b = pos[r["from"]], pos[r["to"]]
    if r.get("direction") == "backward":
        a, b = b, a
    spec = REL_SPEC.get(r.get("type"), REL_SPEC["binding"])
    arrow = spec["arrow"]
    if r.get("direction") == "bidirectional" and spec["directed"]:
        arrow = "<|-|>"
    kw = dict(arrowstyle=arrow, mutation_scale=15, lw=1.5, color=spec["color"],
              shrinkA=25, shrinkB=25, gid="layer-relation")
    if "linestyle" in spec:
        kw["linestyle"] = spec["linestyle"]
    if r.get("evidence_strength") == "uncertain":
        kw["alpha"] = 0.5
    if mutual or r.get("direction") == "backward" or b[0] < a[0]:
        kw["connectionstyle"] = "arc3,rad=0.28"
    ax.add_patch(FancyArrowPatch(a, b, **kw))
    label = spec.get("label")
    if r.get("evidence_strength") == "uncertain":
        label = (label + "?" if label else "?")
    if label:
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = max(math.hypot(dx, dy), 1e-6)
        ax.text(mx - dy / length * 0.13, my + dx / length * 0.13, label,
                ha="center", va="center", fontsize=6.5, color=spec["color"],
                fontweight="bold", bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.75, "pad": 0.15},
                gid="layer-relation")


def _label_color(face_color: Any) -> str:
    try:
        r, g, b = face_color[:3]
        luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
        return "#ffffff" if luminance < 0.45 else "#212121"
    except (TypeError, ValueError, IndexError):
        return "#212121"


def build_render(spec: Dict[str, Any], out_prefix: str) -> Dict[str, Any]:
    entities = spec.get("entities") or []
    rels = spec.get("relations") or []
    comps = spec.get("compartments") or []
    denc = spec.get("data_encoding") or []
    layout = spec.get("layout") or {}
    W, H = float(layout.get("width", 8)), float(layout.get("height", 5.5))
    dpi = int(layout.get("dpi", 300))
    pos, bands = _layout(entities, comps, W, H)
    denc_map = {}
    for d in denc:
        try:
            denc_map[d.get("entity")] = float(d.get("value"))
        except (TypeError, ValueError):
            pass
    vmin = min(denc_map.values()) if denc_map else 0.0
    vmax = max(denc_map.values()) if denc_map else 1.0
    cmap = plt.cm.viridis

    fig, ax = plt.subplots(figsize=(W, H))
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.set_aspect("equal"); ax.axis("off")
    _draw_compartments(ax, comps, bands, W, H)
    edge_pairs = {(r.get("from"), r.get("to")) for r in rels}
    for r in rels:
        _draw_relation(ax, r, pos, (r.get("to"), r.get("from")) in edge_pairs)

    for e in entities:
        x, y = pos[e["id"]]
        ks = KIND_SPEC.get(e.get("kind"), KIND_SPEC["other"])
        if e["id"] in denc_map:
            t = (denc_map[e["id"]] - vmin) / (vmax - vmin) if vmax > vmin else 0.5
            fc = cmap(t)
        else:
            fc = ks["color"]
        ec, ls = ("#ad1457", "--") if ks.get("dashed") else ("#37474f", "-")
        if ks["shape"] == "ellipse":
            ax.add_patch(Ellipse((x, y), 1.35, 0.58, fc=fc, ec=ec, lw=1.1, linestyle=ls, gid="layer-entity"))
        else:
            ax.add_patch(FancyBboxPatch((x - 0.68, y - 0.29), 1.36, 0.58,
                                        boxstyle="round,pad=0.02" if ks["shape"] == "round" else "square,pad=0.02",
                                        fc=fc, ec=ec, lw=1.1, linestyle=ls, gid="layer-entity"))
        ax.text(x, y, e.get("label", e["id"]), ha="center", va="center", fontsize=8.2,
                color=_label_color(fc), style="italic" if ks["italic"] else "normal", gid="layer-entity-label")

    # Relation legend is generated from all used types, including modifications and transport.
    used = [t for t in REL_SPEC if any(r.get("type") == t for r in rels)]
    custom = {l.get("type"): l.get("label") for l in spec.get("legend") or [] if l.get("type")}
    handles = []
    for rel_type in used:
        rs = REL_SPEC[rel_type]
        marker = "|" if rel_type == "inhibition" else (">" if rs["directed"] else None)
        handles.append(Line2D([0, 1], [0, 0], color=rs["color"], lw=1.5,
                              linestyle=rs.get("linestyle", "-"), marker=marker, markevery=[1],
                              markersize=7, markeredgewidth=1.5, markerfacecolor=rs["color"],
                              label=custom.get(rel_type) or rel_type))
    if handles:
        leg = ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.02, 1.0),
                        frameon=False, fontsize=7, title="Relations", title_fontsize=8)
        leg.set_gid("layer-legend")

    if denc_map:
        sm = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(vmin, vmax))
        sm.set_array([])
        cbar = fig.colorbar(sm, ax=ax, orientation="horizontal", fraction=0.045, pad=0.12)
        first = denc[0]
        cbar.set_label(f"{first.get('metric', 'value')} ({first.get('unit', '')})", fontsize=7)
        cbar.ax.xaxis.label.set_gid("layer-legend")
        cbar.ax.tick_params(labelsize=6)
    if spec.get("title"):
        ax.set_title(spec["title"], fontsize=11, pad=12, gid="layer-title")

    fig.savefig(out_prefix + ".svg", format="svg", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf", bbox_inches="tight")
    plt.close(fig)
    svg_path = Path(out_prefix + ".svg")
    svg = svg_path.read_text(encoding="utf-8")
    files = {ext: Path(out_prefix + "." + ext) for ext in ("svg", "png", "pdf")}
    return {"schema_version": SCHEMA, "step": "render", "entities": len(entities),
            "relations": len(rels), "compartments": len(comps),
            "files": {k: str(v) for k, v in files.items()},
            "file_bytes": {k: v.stat().st_size for k, v in files.items()},
            "svg_text_elements": svg.count("<text"),
            "svg_layers": sorted(set(part.split('"', 1)[0] for part in svg.split('id="layer-')[1:]))}


def _history_entry(op: Dict[str, Any], before: Any, after: Any) -> Dict[str, Any]:
    return {"op": op.get("op"), "reason": op.get("reason"), "source": op.get("source"),
            "before": before, "after": after}


def edit_spec(base: Dict[str, Any], edits: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    spec = copy.deepcopy(base)
    history = list(spec.get("edit_history") or [])
    changes = []
    for op in edits.get("operations") or []:
        kind = op.get("op")
        if not op.get("reason"):
            raise ValueError(f"{kind}: every edit needs a reason")
        if kind == "update_entity":
            target = next((e for e in spec.get("entities", []) if e.get("id") == op.get("id")), None)
            if target is None:
                raise ValueError(f"unknown entity {op.get('id')}")
            fields = op.get("fields") or {}
            allowed = {"label", "canonical", "aliases", "species", "kind", "role", "compartment", "rank", "x", "y", "source"}
            if set(fields) - allowed:
                raise ValueError(f"unsupported entity fields {sorted(set(fields) - allowed)}")
            before = copy.deepcopy(target)
            target.update(fields)
            changes.append(_history_entry(op, before, copy.deepcopy(target)))
        elif kind == "add_entity":
            entity = op.get("entity") or {}
            if not entity.get("id") or not entity.get("source"):
                raise ValueError("add_entity requires id and source")
            if any(e.get("id") == entity["id"] for e in spec.get("entities", [])):
                raise ValueError(f"duplicate entity {entity['id']}")
            spec.setdefault("entities", []).append(copy.deepcopy(entity))
            changes.append(_history_entry(op, None, entity))
        elif kind == "update_relation":
            relations = spec.get("relations", [])
            target = next((r for r in relations if all(r.get(k) == op.get(k) for k in ("from", "to", "type"))), None)
            if target is None:
                raise ValueError("relation not found; match from/to/type")
            fields = op.get("fields") or {}
            allowed = {"type", "direction", "evidence_strength", "source"}
            if set(fields) - allowed:
                raise ValueError(f"unsupported relation fields {sorted(set(fields) - allowed)}")
            before = copy.deepcopy(target)
            target.update(fields)
            changes.append(_history_entry(op, before, copy.deepcopy(target)))
        elif kind == "add_relation":
            relation = op.get("relation") or {}
            if not relation.get("source"):
                raise ValueError("add_relation requires source")
            spec.setdefault("relations", []).append(copy.deepcopy(relation))
            changes.append(_history_entry(op, None, relation))
        elif kind == "remove_relation":
            relations = spec.get("relations", [])
            kept = [r for r in relations if not all(r.get(k) == op.get(k) for k in ("from", "to", "type"))]
            if len(kept) == len(relations):
                raise ValueError("relation to remove not found")
            removed = [r for r in relations if r not in kept]
            spec["relations"] = kept
            changes.append(_history_entry(op, removed, None))
        elif kind == "update_encoding":
            items = spec.get("data_encoding", [])
            target = next((d for d in items if d.get("entity") == op.get("entity") and d.get("metric") == op.get("metric")), None)
            if target is None:
                raise ValueError("data encoding not found")
            before = copy.deepcopy(target)
            target.update(op.get("fields") or {})
            changes.append(_history_entry(op, before, copy.deepcopy(target)))
        elif kind == "update_compartment":
            target = next((c for c in spec.get("compartments", []) if c.get("id") == op.get("id")), None)
            if target is None:
                raise ValueError("compartment not found")
            before = copy.deepcopy(target)
            target.update(op.get("fields") or {})
            changes.append(_history_entry(op, before, copy.deepcopy(target)))
        elif kind == "update_legend":
            legend = op.get("legend")
            if not isinstance(legend, list):
                raise ValueError("update_legend requires a legend list")
            before = copy.deepcopy(spec.get("legend") or [])
            spec["legend"] = copy.deepcopy(legend)
            changes.append(_history_entry(op, before, copy.deepcopy(legend)))
        elif kind == "update_layout":
            before = copy.deepcopy(spec.get("layout") or {})
            spec.setdefault("layout", {}).update(op.get("fields") or {})
            changes.append(_history_entry(op, before, copy.deepcopy(spec["layout"])))
        else:
            raise ValueError(f"unsupported edit operation {kind}")
    spec["edit_history"] = history + changes
    validation = build_validate(spec)
    report = {"schema_version": SCHEMA, "step": "edit", "changes": changes, "validation": validation}
    return spec, report


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Biological pathway drawing and source-preserving edit workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("spec"); s.add_argument("--out-prefix", default="pathway")
    s = sub.add_parser("validate"); s.add_argument("spec"); s.add_argument("--out", default=None)
    s = sub.add_parser("map"); s.add_argument("spec"); s.add_argument("--out", default=None)
    s = sub.add_parser("edit"); s.add_argument("spec"); s.add_argument("edits"); s.add_argument("--out", required=True)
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
        elif args.cmd == "edit":
            base = json.loads(Path(args.spec).read_text(encoding="utf-8"))
            edits = json.loads(Path(args.edits).read_text(encoding="utf-8"))
            edited, report = edit_spec(base, edits)
            Path(args.out).write_text(json.dumps(edited, ensure_ascii=False, indent=2), encoding="utf-8")
            result = report; payload = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            result = build_validate(json.loads(Path(args.spec).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)); return 2
    out_path = getattr(args, "out", None)
    if out_path and args.cmd != "edit":
        Path(out_path).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": out_path, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())