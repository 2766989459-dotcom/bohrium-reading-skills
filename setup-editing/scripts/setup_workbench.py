#!/usr/bin/env python3
"""
setup_workbench.py — deterministic helpers for experimental-setup and technical-route diagrams.

  scaffold -> setup.schema.json
  render   spec.json -> setup.{svg,png,pdf}  (apparatus or route mode)
  validate spec.json -> validate.json
  map      spec.json -> mapping.json

Two modes:
  * apparatus: components with named ports, links between ports, material/energy/info flow
    (solid/dashed/dotted, direction-coded) — checks interface alignment and no broken arrows.
  * route: numbered steps, main sequence, parallel branches, recycle loops, waste outlets and
    milestones — numbering matches the source text order.

The model makes the scientific reading; these helpers enforce structure, direction, source
traceability and export.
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
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Rectangle

SCHEMA = "setup-workbench/1.0"
MODES = ("apparatus", "route")
FLOW_SPEC = {
    "material": {"color": "#37474f", "linestyle": "-"},
    "energy": {"color": "#e65100", "linestyle": "--"},
    "info": {"color": "#1565c0", "linestyle": ":"},
}
STEP_LINK_TYPES = ("sequence", "branch", "merge", "recycle", "waste")


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "apparatus": {
            "mode": "apparatus",
            "components": [{"id": "<unique>", "label": "<display>", "kind": "<pump|vessel|valve|sensor|meter|...>",
                            "ports": ["<in>", "<out>"], "source": "<quote ref>"}],
            "links": [{"from": "<component>", "to": "<component>", "from_port": "<port>", "to_port": "<port>",
                       "flow": "material|energy|info", "direction": "forward|bidirectional", "source": "<quote ref>"}],
            "legend": [{"label": "<display>", "flow": "material|energy|info", "source": "<quote ref>"}],
        },
        "route": {
            "mode": "route",
            "steps": [{"id": "<unique>", "label": "<display>", "order": "<int>", "stage": "<phase>", "source": "<quote ref>"}],
            "step_links": [{"from": "<step>", "to": "<step>", "type": "sequence|branch|merge|recycle|waste", "source": "<quote ref>"}],
            "milestones": [{"label": "<display>", "at": "<step>", "source": "<quote ref>"}],
            "legend": [{"label": "<display>", "type": "sequence|branch|merge|recycle|waste", "source": "<quote ref>"}],
        },
        "layout": {"width": 8.0, "height": 5.5, "dpi": 300},
        "rules": [
            "every component/step/link has a source; same-type components distinguished by id numbering",
            "apparatus links run port-to-port with an explicit flow type and direction (no broken/reversed arrows)",
            "route steps are numbered in source order; branches/merge/recycle/waste are explicit edge types",
            "legend matches the flow/edge types actually used",
            "editable SVG keeps real <text>; PNG/PDF are exports",
        ],
    }


def build_mapping(spec: Dict[str, Any]) -> Dict[str, Any]:
    mode = spec.get("mode")
    if mode == "apparatus":
        nodes = [{"id": c.get("id"), "label": c.get("label"), "source": c.get("source")}
                 for c in spec.get("components") or []]
        edges = [{"from": l.get("from"), "to": l.get("to"), "flow": l.get("flow"), "source": l.get("source")}
                 for l in spec.get("links") or []]
    else:
        nodes = [{"id": s.get("id"), "label": s.get("label"), "order": s.get("order"), "source": s.get("source")}
                 for s in spec.get("steps") or []]
        edges = [{"from": l.get("from"), "to": l.get("to"), "type": l.get("type"), "source": l.get("source")}
                 for l in spec.get("step_links") or []]
    return {"schema_version": SCHEMA, "step": "map", "mode": mode, "nodes": nodes, "edges": edges}


def build_validate(spec: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    mode = spec.get("mode")
    if mode not in MODES:
        checks.append({"name": "mode", "pass": False, "detail": f"unknown mode {mode}"})
        return {"schema_version": SCHEMA, "step": "validate", "pass": False, "checks": checks}

    if mode == "apparatus":
        comps = spec.get("components") or []
        ids = {c.get("id") for c in comps}
        ports = {c.get("id"): set(c.get("ports") or []) for c in comps}
        unsourced = [c.get("id") for c in comps if not c.get("source")]
        checks.append({"name": "component_sources", "pass": not unsourced,
                       "detail": f"{len(comps)} components; {len(unsourced)} without source", "missing": unsourced[:20]})
        bad_link = []
        for l in spec.get("links") or []:
            if l.get("from") not in ids or l.get("to") not in ids:
                bad_link.append(f"{l.get('from')}->{l.get('to')} unknown component")
            elif l.get("from_port") not in ports.get(l.get("from"), set()) or l.get("to_port") not in ports.get(l.get("to"), set()):
                bad_link.append(f"{l.get('from')}.{l.get('from_port')}->{l.get('to')}.{l.get('to_port')} port mismatch")
            elif l.get("flow") not in FLOW_SPEC:
                bad_link.append(f"{l.get('from')}->{l.get('to')} bad flow {l.get('flow')}")
            elif l.get("direction") not in ("forward", "bidirectional"):
                bad_link.append(f"{l.get('from')}->{l.get('to')} bad direction")
            elif not l.get("source"):
                bad_link.append(f"{l.get('from')}->{l.get('to')} no source")
        checks.append({"name": "link_validity", "pass": not bad_link,
                       "detail": f"{len(spec.get('links') or [])} links; {len(bad_link)} invalid", "missing": bad_link[:20]})
        used_flow = {l.get("flow") for l in (spec.get("links") or [])}
        legend_flow = {g.get("flow") for g in (spec.get("legend") or [])}
        checks.append({"name": "legend_consistency", "pass": used_flow <= legend_flow,
                       "detail": f"flows used {used_flow} vs legend {legend_flow}",
                       "missing": list(used_flow - legend_flow)[:10]})

    else:  # route
        steps = spec.get("steps") or []
        ids = {s.get("id") for s in steps}
        unsourced = [s.get("id") for s in steps if not s.get("source")]
        checks.append({"name": "step_sources", "pass": not unsourced,
                       "detail": f"{len(steps)} steps; {len(unsourced)} without source", "missing": unsourced[:20]})
        orders = [s.get("order") for s in steps]
        dup = len(orders) != len(set(orders))
        checks.append({"name": "step_order", "pass": (not dup) and all(isinstance(o, int) and o > 0 for o in orders),
                       "detail": f"{len(orders)} steps; duplicate/nonpositive order: {dup}"})
        bad_link = []
        for l in spec.get("step_links") or []:
            if l.get("from") not in ids or l.get("to") not in ids:
                bad_link.append(f"{l.get('from')}->{l.get('to')} unknown step")
            elif l.get("type") not in STEP_LINK_TYPES:
                bad_link.append(f"{l.get('from')}->{l.get('to')} bad type {l.get('type')}")
            elif not l.get("source"):
                bad_link.append(f"{l.get('from')}->{l.get('to')} no source")
        checks.append({"name": "step_link_validity", "pass": not bad_link,
                       "detail": f"{len(spec.get('step_links') or [])} links; {len(bad_link)} invalid", "missing": bad_link[:20]})
        bad_ms = [m.get("at") for m in (spec.get("milestones") or []) if m.get("at") not in ids]
        checks.append({"name": "milestones", "pass": not bad_ms,
                       "detail": f"{len(bad_ms)} milestones point to unknown step", "missing": bad_ms[:10]})
        used_type = {l.get("type") for l in (spec.get("step_links") or [])}
        legend_type = {g.get("type") for g in (spec.get("legend") or [])}
        checks.append({"name": "legend_consistency", "pass": used_type <= legend_type,
                       "detail": f"types used {used_type} vs legend {legend_type}",
                       "missing": list(used_type - legend_type)[:10]})

    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in checks), "checks": checks}


# --------------------------------------------------------------------------- #
# rendering
# --------------------------------------------------------------------------- #

def _render_apparatus(spec, out_prefix):
    comps = spec.get("components") or []
    links = spec.get("links") or []
    layout = spec.get("layout") or {}
    W = float(layout.get("width", 8)); H = float(layout.get("height", 5.5))
    dpi = int(layout.get("dpi", 300))
    # horizontal flow layout, left -> right
    pos = {}
    for i, c in enumerate(comps):
        x = 0.15 * W + 0.7 * W * (i + 1) / (len(comps) + 1) if comps else 0.5 * W
        pos[c["id"]] = (x, H / 2)
    fig, ax = plt.subplots(figsize=(W, H))
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.set_aspect("equal"); ax.axis("off")
    for c in comps:
        x, y = pos[c["id"]]
        ax.add_patch(FancyBboxPatch((x - 0.55, y - 0.30), 1.1, 0.6, boxstyle="round,pad=0.02",
                                    fc="#eceff1", ec="#37474f", lw=1.2, gid="layer-component"))
        ax.text(x, y, c.get("label", c["id"]), ha="center", va="center", fontsize=8.5, gid="layer-component-label")
        ports = c.get("ports") or []
        for pi, p in enumerate(ports):
            py = y - 0.30 - 0.22 * (pi + 1)
            ax.add_patch(Rectangle((x - 0.05, py), 0.1, 0.14, fc="#455a64", ec="#37474f", gid="layer-port"))
            ax.text(x + 0.12, py + 0.07, p, ha="left", va="center", fontsize=6.5, color="#546e7a", gid="layer-port")
    for l in links:
        if l.get("from") not in pos or l.get("to") not in pos:
            continue
        a, b = pos[l["from"]], pos[l["to"]]
        fs = FLOW_SPEC.get(l.get("flow"), FLOW_SPEC["material"])
        kw = dict(arrowstyle="<|-|>" if l.get("direction") == "bidirectional" else "-|>",
                  mutation_scale=14, lw=1.6, color=fs["color"], linestyle=fs["linestyle"],
                  shrinkA=26, shrinkB=26, gid="layer-link")
        ax.add_patch(FancyArrowPatch(a, b, **kw))
    # legend
    for i, (flow, fs) in enumerate(FLOW_SPEC.items()):
        yy = H - 0.25 - i * 0.3
        ax.annotate("", xy=(W - 0.6, yy), xytext=(W - 1.1, yy),
                    arrowprops=dict(arrowstyle="-|>", color=fs["color"], linestyle=fs["linestyle"], lw=1.5), gid="layer-legend")
        ax.text(W - 0.55, yy, flow, ha="left", va="center", fontsize=7.5, color="#37474f", gid="layer-legend")
    fig.savefig(out_prefix + ".svg", format="svg", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf", bbox_inches="tight")
    plt.close(fig)
    return {"schema_version": SCHEMA, "step": "render", "mode": "apparatus",
            "components": len(comps), "links": len(links),
            "files": {"svg": out_prefix + ".svg", "png": out_prefix + ".png", "pdf": out_prefix + ".pdf"}}


def _render_route(spec, out_prefix):
    steps = sorted(spec.get("steps") or [], key=lambda s: s.get("order", 0))
    links = spec.get("step_links") or []
    ms = spec.get("milestones") or []
    layout = spec.get("layout") or {}
    W = float(layout.get("width", 8)); H = float(layout.get("height", 5.5))
    dpi = int(layout.get("dpi", 300))
    pos = {}
    n = len(steps)
    for i, s in enumerate(steps):
        y = H - 0.8 - (H - 1.6) * (i / max(n - 1, 1)) if n > 1 else H / 2
        pos[s["id"]] = (W / 2, y)
    fig, ax = plt.subplots(figsize=(W, H))
    ax.set_xlim(0, W); ax.set_ylim(0, H); ax.set_aspect("equal"); ax.axis("off")
    for s in steps:
        x, y = pos[s["id"]]
        ax.add_patch(FancyBboxPatch((x - 1.0, y - 0.28), 2.0, 0.56, boxstyle="round,pad=0.02",
                                    fc="#e8eaf6", ec="#3949ab", lw=1.2, gid="layer-step"))
        ax.text(x - 0.75, y, f"{s.get('order')}", ha="center", va="center", fontsize=9,
                fontweight="bold", color="#3949ab", gid="layer-step")
        ax.text(x, y, s.get("label", s["id"]), ha="center", va="center", fontsize=8.5, gid="layer-step-label")
        if s.get("stage"):
            ax.text(x, y + 0.34, s["stage"], ha="center", va="bottom", fontsize=6.5, color="#7986cb", gid="layer-step")
    for l in links:
        if l.get("from") not in pos or l.get("to") not in pos:
            continue
        a, b = pos[l["from"]], pos[l["to"]]
        lt = l.get("type")
        if lt == "recycle":
            kw = dict(arrowstyle="-|>", mutation_scale=14, lw=1.5, color="#2e7d32",
                      connectionstyle="arc3,rad=0.4", shrinkA=24, shrinkB=24, gid="layer-link")
        elif lt == "waste":
            kw = dict(arrowstyle="-|>", mutation_scale=14, lw=1.5, color="#c62828",
                      linestyle="--", shrinkA=24, shrinkB=24, gid="layer-link")
        elif lt == "branch":
            kw = dict(arrowstyle="-|>", mutation_scale=14, lw=1.5, color="#e65100",
                      shrinkA=24, shrinkB=24, gid="layer-link")
        else:  # sequence / merge
            kw = dict(arrowstyle="-|>", mutation_scale=14, lw=1.5, color="#455a64",
                      shrinkA=24, shrinkB=24, gid="layer-link")
        ax.add_patch(FancyArrowPatch(a, b, **kw))
    for m in ms:
        if m.get("at") in pos:
            x, y = pos[m["at"]]
            ax.add_patch(Rectangle((x + 1.1, y - 0.1), 0.2, 0.2, fc="#fdd835", ec="#f9a825",
                                   angle=45, gid="layer-milestone"))
            ax.text(x + 1.45, y, m.get("label", ""), ha="left", va="center", fontsize=7,
                    color="#f9a825", gid="layer-milestone")
    fig.savefig(out_prefix + ".svg", format="svg", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".png", format="png", bbox_inches="tight", dpi=dpi)
    fig.savefig(out_prefix + ".pdf", format="pdf", bbox_inches="tight")
    plt.close(fig)
    return {"schema_version": SCHEMA, "step": "render", "mode": "route",
            "steps": len(steps), "links": len(links), "milestones": len(ms),
            "files": {"svg": out_prefix + ".svg", "png": out_prefix + ".png", "pdf": out_prefix + ".pdf"}}


def build_render(spec: Dict[str, Any], out_prefix: str) -> Dict[str, Any]:
    if spec.get("mode") == "apparatus":
        return _render_apparatus(spec, out_prefix)
    if spec.get("mode") == "route":
        return _render_route(spec, out_prefix)
    raise ValueError(f"unsupported mode {spec.get('mode')}")


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic setup/route-diagram workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("spec"); s.add_argument("--out-prefix", default="setup")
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