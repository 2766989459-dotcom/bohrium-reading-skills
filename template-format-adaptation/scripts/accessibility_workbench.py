#!/usr/bin/env python3
"""Deterministic OOXML accessibility and slide→layout→master→theme helpers.

The audit is structural, not a screen-reader or raster-color certification. It resolves
solid sRGB/scheme colors and explicit/inherited text properties where possible, and
leaves gradients, images, effects, and image-embedded text explicitly unverified.
"""
from __future__ import annotations

import argparse
import colorsys
import json
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ppt_workbench import (
    EMU_PER_INCH, NS_A, NS_P, NS_R, _file_sha256, _read_rels, _slide_parts,
    _write_json,
)

SCHEMA = "accessibility-workbench/1.0"
NS_DECORATIVE = "http://schemas.microsoft.com/office/drawing/2017/decorative"
CONTENT_TAGS = {"sp", "pic", "graphicFrame", "grpSp", "cxnSp"}


def _local(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def _box(element: Optional[ET.Element]) -> Optional[Dict[str, int]]:
    if element is None:
        return None
    xfrm = element.find(f"./{{{NS_P}}}spPr/{{{NS_A}}}xfrm")
    if xfrm is None:
        xfrm = element.find(f"./{{{NS_P}}}grpSpPr/{{{NS_A}}}xfrm")
    if xfrm is None:
        return None
    off, ext = xfrm.find(f"{{{NS_A}}}off"), xfrm.find(f"{{{NS_A}}}ext")
    if off is None or ext is None:
        return None
    try:
        box = {"x": int(off.get("x", 0)), "y": int(off.get("y", 0)),
               "cx": int(ext.get("cx", 0)), "cy": int(ext.get("cy", 0))}
    except ValueError:
        return None
    return box if box["cx"] > 0 and box["cy"] > 0 else None


def _placeholder_key(shape: ET.Element) -> Tuple[str, Optional[str]]:
    ph = shape.find(f".//{{{NS_P}}}ph")
    if ph is None:
        return "", None
    return ph.get("type", "body"), ph.get("idx")


def _matching_placeholder(root: Optional[ET.Element], key: Tuple[str, Optional[str]]) -> Optional[ET.Element]:
    if root is None or not key[0]:
        return None
    wanted_type, wanted_idx = key
    aliases = {wanted_type}
    if wanted_type in ("title", "ctrTitle"):
        aliases = {"title", "ctrTitle"}
    candidates = []
    for shape in root.findall(f".//{{{NS_P}}}sp"):
        ph = shape.find(f".//{{{NS_P}}}ph")
        if ph is None:
            continue
        kind, idx = ph.get("type", "body"), ph.get("idx")
        if kind not in aliases:
            continue
        if wanted_idx is not None and idx != wanted_idx:
            continue
        candidates.append(shape)
    exact = [s for s in candidates if _placeholder_key(s)[1] == wanted_idx]
    return (exact or candidates or [None])[0]


def layout_inheritance(data: Dict[str, bytes], layout_part: str) -> Dict[str, Any]:
    """Resolve actual layout→master→theme relationships without modifying parts."""
    layout_root = ET.fromstring(data[layout_part]) if layout_part in data else None
    layout_rels = _read_rels(data, layout_part) if layout_part in data else {}
    master_part = next((r["target"] for r in layout_rels.values()
                        if r["type"].endswith("/slideMaster")), None)
    master_root = ET.fromstring(data[master_part]) if master_part in data else None
    master_rels = _read_rels(data, master_part) if master_part in data else {}
    theme_part = next((r["target"] for r in master_rels.values()
                       if r["type"].endswith("/theme")), None)
    color_map: Dict[str, str] = {}
    if master_root is not None:
        node = master_root.find(f"{{{NS_P}}}clrMap")
        if node is not None:
            color_map = dict(node.attrib)
    return {"layout_part": layout_part, "layout_root": layout_root,
            "master_part": master_part, "master_root": master_root,
            "theme_part": theme_part, "color_map": color_map}


def slide_inheritance(data: Dict[str, bytes], slide_part: str) -> Dict[str, Any]:
    rels = _read_rels(data, slide_part)
    layout_part = next((r["target"] for r in rels.values()
                        if r["type"].endswith("/slideLayout")), "")
    return layout_inheritance(data, layout_part)


def effective_box(shape: ET.Element, chain: Dict[str, Any]) -> Tuple[Optional[Dict[str, int]], List[str]]:
    """Return slide, then layout, then master placeholder geometry and its trace."""
    box = _box(shape)
    if box is not None:
        return box, ["slide"]
    key = _placeholder_key(shape)
    layout_shape = _matching_placeholder(chain.get("layout_root"), key)
    box = _box(layout_shape)
    if box is not None:
        return box, ["slide", "layout"]
    master_shape = _matching_placeholder(chain.get("master_root"), key)
    box = _box(master_shape)
    if box is not None:
        return box, ["slide", "layout", "master"]
    return None, ["slide", "layout", "master"]


def effective_layout_placeholders(data: Dict[str, bytes], layout_part: str) -> List[Dict[str, Any]]:
    """Profile layout placeholders with master fallback and explicit provenance."""
    chain = layout_inheritance(data, layout_part)
    root = chain["layout_root"]
    if root is None:
        return []
    records = []
    for shape in root.findall(f".//{{{NS_P}}}sp"):
        ph = shape.find(f".//{{{NS_P}}}ph")
        if ph is None:
            continue
        key = _placeholder_key(shape)
        prop = shape.find(f".//{{{NS_P}}}cNvPr")
        own = _box(shape)
        master_shape = _matching_placeholder(chain["master_root"], key)
        inherited = _box(master_shape)
        records.append({
            "type": key[0], "index": key[1],
            "name": prop.get("name") if prop is not None else None,
            "box_emu": own or inherited,
            "geometry_source": "layout" if own else ("master" if inherited else "unresolved"),
            "master_placeholder": master_shape is not None,
            "inheritance_chain": [layout_part] + ([chain["master_part"]] if chain["master_part"] else []),
        })
    return records


def _theme_colors(data: Dict[str, bytes], theme_part: Optional[str]) -> Dict[str, str]:
    if not theme_part or theme_part not in data:
        return {}
    root = ET.fromstring(data[theme_part])
    scheme = root.find(f".//{{{NS_A}}}clrScheme")
    result = {}
    if scheme is not None:
        for entry in scheme:
            color = next(iter(entry), None)
            if color is None:
                continue
            value = color.get("val") if _local(color) == "srgbClr" else color.get("lastClr")
            if value and len(value) == 6:
                result[_local(entry)] = value.upper()
    return result


def _rgb(value: str) -> Tuple[int, int, int]:
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def _hex(rgb: Iterable[float]) -> str:
    values = [max(0, min(255, int(round(v)))) for v in rgb]
    return "".join(f"{v:02X}" for v in values)


def _color(fill: Optional[ET.Element], theme: Dict[str, str], color_map: Dict[str, str]) -> Tuple[Optional[str], Optional[str]]:
    """Resolve a solid fill to sRGB; return (hex, unresolved reason)."""
    if fill is None:
        return None, "no solid fill"
    color = next((x for x in fill if _local(x) in ("srgbClr", "sysClr", "schemeClr")), None)
    if color is None:
        return None, "only solid srgb/sys/scheme colors are resolved"
    kind = _local(color)
    if kind == "srgbClr":
        value = color.get("val", "")
    elif kind == "sysClr":
        value = color.get("lastClr", "")
    else:
        token = color.get("val", "")
        value = theme.get(color_map.get(token, token), "")
    if len(value) != 6 or any(c not in "0123456789abcdefABCDEF" for c in value):
        return None, f"unresolved {kind} color"
    rgb = list(_rgb(value))
    for transform in color:
        name, raw = _local(transform), transform.get("val")
        try:
            amount = int(raw) / 100000 if raw is not None else 0.0
        except ValueError:
            return None, f"invalid color transform {name}"
        if name in ("lumMod", "lumOff"):
            # DrawingML luminance transforms operate on HLS lightness, not independent RGB channels.
            hue, lightness, saturation = colorsys.rgb_to_hls(*(v / 255 for v in rgb))
            lightness = lightness * amount if name == "lumMod" else lightness + amount
            rgb = [v * 255 for v in colorsys.hls_to_rgb(hue, max(0, min(1, lightness)), saturation)]
        elif name == "tint":
            rgb = [v * amount + 255 * (1 - amount) for v in rgb]
        elif name == "shade":
            rgb = [v * amount for v in rgb]
        elif name in ("alpha", "alphaMod", "alphaOff"):
            return None, "transparent colors require compositing with the actual backdrop"
        else:
            return None, f"unsupported color transform {name}"
    return _hex(rgb), None


def _solid_fill(parent: Optional[ET.Element]) -> Tuple[Optional[ET.Element], Optional[str]]:
    if parent is None:
        return None, None
    for child in parent:
        name = _local(child)
        if name == "solidFill":
            return child, None
        if name in ("gradFill", "blipFill", "pattFill", "grpFill"):
            return None, f"{name} background is not resolved"
    return None, None


def _background(root: Optional[ET.Element], theme: Dict[str, str], color_map: Dict[str, str]) -> Tuple[Optional[str], Optional[str], str]:
    if root is not None:
        bg = root.find(f"./{{{NS_P}}}cSld/{{{NS_P}}}bg")
        if bg is not None:
            bgpr = bg.find(f"{{{NS_P}}}bgPr")
            fill, problem = _solid_fill(bgpr)
            if problem:
                return None, problem, "slide/layout/master background"
            value, color_problem = _color(fill, theme, color_map)
            return value, color_problem, "slide/layout/master background"
    fallback = theme.get(color_map.get("bg1", "bg1")) or theme.get("lt1")
    if fallback:
        return fallback, None, "theme bg1 fallback"
    return None, "no resolvable background", "unresolved"


def _slide_background(chain: Dict[str, Any], slide_root: ET.Element, theme: Dict[str, str]) -> Tuple[Optional[str], Optional[str], str]:
    for label, root in (("slide", slide_root), ("layout", chain.get("layout_root")),
                        ("master", chain.get("master_root"))):
        bg = root.find(f"./{{{NS_P}}}cSld/{{{NS_P}}}bg") if root is not None else None
        if bg is None:
            continue
        value, problem, source = _background(root, theme, chain["color_map"])
        return value, problem, f"{label} {source}"
    return _background(None, theme, chain["color_map"])


def _shape_background(shape: ET.Element, slide_bg: Tuple[Optional[str], Optional[str], str],
                      theme: Dict[str, str], color_map: Dict[str, str]) -> Tuple[Optional[str], Optional[str], str]:
    sppr = shape.find(f"{{{NS_P}}}spPr")
    fill, problem = _solid_fill(sppr)
    if problem:
        return None, problem, "shape fill"
    if fill is not None:
        value, color_problem = _color(fill, theme, color_map)
        return value, color_problem, "shape solid fill"
    return slide_bg


def _style_nodes(shape: Optional[ET.Element], level: int) -> Iterable[ET.Element]:
    if shape is None:
        return []
    nodes = []
    tx = shape.find(f"{{{NS_P}}}txBody")
    if tx is not None:
        style = tx.find(f"{{{NS_A}}}lstStyle")
        if style is not None:
            for tag in (f"lvl{level + 1}pPr", "defPPr"):
                ppr = style.find(f"{{{NS_A}}}{tag}")
                if ppr is not None:
                    default = ppr.find(f"{{{NS_A}}}defRPr")
                    if default is not None:
                        nodes.append(default)
    return nodes


def _master_style_nodes(chain: Dict[str, Any], key: Tuple[str, Optional[str]], level: int) -> Iterable[ET.Element]:
    root = chain.get("master_root")
    if root is None:
        return []
    style_name = "titleStyle" if key[0] in ("title", "ctrTitle") else ("bodyStyle" if key[0] else "otherStyle")
    styles = root.find(f"{{{NS_P}}}txStyles")
    if styles is None:
        return []
    style = styles.find(f"{{{NS_A}}}{style_name}")
    if style is None:
        return []
    nodes = []
    for tag in (f"lvl{level + 1}pPr", "defPPr"):
        ppr = style.find(f"{{{NS_A}}}{tag}")
        if ppr is not None:
            default = ppr.find(f"{{{NS_A}}}defRPr")
            if default is not None:
                nodes.append(default)
    return nodes


def _run_context(shape: ET.Element, para: ET.Element, run: ET.Element, chain: Dict[str, Any]) -> List[ET.Element]:
    ppr = para.find(f"{{{NS_A}}}pPr")
    level = int(ppr.get("lvl", 0)) if ppr is not None else 0
    key = _placeholder_key(shape)
    layout_shape = _matching_placeholder(chain.get("layout_root"), key)
    master_shape = _matching_placeholder(chain.get("master_root"), key)
    nodes: List[ET.Element] = []
    rpr = run.find(f"{{{NS_A}}}rPr")
    if rpr is not None:
        nodes.append(rpr)
    if ppr is not None:
        default = ppr.find(f"{{{NS_A}}}defRPr")
        if default is not None:
            nodes.append(default)
    nodes.extend(_style_nodes(shape, level))
    nodes.extend(_style_nodes(layout_shape, level))
    nodes.extend(_style_nodes(master_shape, level))
    nodes.extend(_master_style_nodes(chain, key, level))
    return nodes


def _property(nodes: List[ET.Element], name: str) -> Tuple[Optional[str], int]:
    for index, node in enumerate(nodes):
        if node.get(name) is not None:
            return node.get(name), index
    return None, -1


def _run_fill(nodes: List[ET.Element]) -> Tuple[Optional[ET.Element], Optional[str]]:
    for node in nodes:
        fill, problem = _solid_fill(node)
        if fill is not None:
            return fill, None
        if problem:
            return None, problem
        if node.find(f"{{{NS_A}}}noFill") is not None:
            return None, "text has noFill and is not audited as visible text"
    return None, None


def _luminance(value: str) -> float:
    channels = []
    for channel in _rgb(value):
        c = channel / 255
        channels.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast_ratio(foreground: str, background: str) -> float:
    a, b = _luminance(foreground), _luminance(background)
    lighter, darker = max(a, b), min(a, b)
    return (lighter + 0.05) / (darker + 0.05)


def _is_decorative(element: ET.Element) -> bool:
    for node in element.iter():
        if node.tag == f"{{{NS_DECORATIVE}}}decorative":
            return node.get("val", "1").lower() not in ("0", "false", "off")
    return False


def _object_record(element: ET.Element, z_index: int, chain: Dict[str, Any]) -> Dict[str, Any]:
    prop = element.find(f".//{{{NS_P}}}cNvPr")
    key = _placeholder_key(element) if _local(element) == "sp" else ("", None)
    text = "".join(t.text or "" for t in element.findall(f".//{{{NS_A}}}t")) if _local(element) == "sp" else ""
    decorative = _is_decorative(element)
    box, inheritance = effective_box(element, chain) if _local(element) in ("sp", "pic", "grpSp") else (None, [])
    empty_placeholder = bool(key[0] and not text.strip())
    alt = prop.get("descr", "").strip() if prop is not None else ""
    included = not decorative and not empty_placeholder
    return {
        "z_index": z_index, "id": prop.get("id") if prop is not None else None,
        "name": prop.get("name") if prop is not None else f"slide object {z_index}",
        "kind": _local(element), "placeholder": key[0] or None,
        "text_preview": text[:160], "alt_text": alt or None,
        "decorative": decorative, "included_in_reading_order": included,
        "alt_text_required": included and (not text.strip()),
        "box_emu": box, "geometry_inheritance": inheritance,
    }


def _spatial_key(row: Dict[str, Any]) -> Tuple[int, int, int, int, int]:
    if row.get("placeholder") in ("title", "ctrTitle"):
        return (0, 0, 0, 0, row["z_index"])
    box = row.get("box_emu")
    if not box:
        return (2, 0, 0, 0, row["z_index"])
    # Stable 0.25-inch bands avoid treating tiny alignment differences as new rows.
    band = int(box["y"] / (EMU_PER_INCH / 4))
    return (1, band, box["x"], box["y"], row["z_index"])


def _contrast_rows(shape: ET.Element, slide: int, chain: Dict[str, Any], theme: Dict[str, str],
                   slide_bg: Tuple[Optional[str], Optional[str], str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    prop = shape.find(f".//{{{NS_P}}}cNvPr")
    name = prop.get("name") if prop is not None else None
    background, bg_problem, bg_source = _shape_background(shape, slide_bg, theme, chain["color_map"])
    resolved, unresolved = [], []
    for para in shape.findall(f".//{{{NS_A}}}p"):
        for run in para.findall(f"{{{NS_A}}}r"):
            text = "".join(t.text or "" for t in run.findall(f"{{{NS_A}}}t")).strip()
            if not text:
                continue
            nodes = _run_context(shape, para, run, chain)
            raw_size, _ = _property(nodes, "sz")
            raw_bold, _ = _property(nodes, "b")
            base = {"slide": slide, "shape": name, "text_preview": text[:100],
                    "background": background, "background_source": bg_source}
            if background is None:
                unresolved.append({**base, "reason": bg_problem or "background unresolved"})
                continue
            if raw_size is None:
                unresolved.append({**base, "reason": "font size unresolved in slide/layout/master styles"})
                continue
            try:
                size = int(raw_size) / 100
            except ValueError:
                unresolved.append({**base, "reason": f"invalid font size {raw_size}"})
                continue
            bold = str(raw_bold).lower() in ("1", "true", "on")
            fill, fill_problem = _run_fill(nodes)
            foreground, color_problem = _color(fill, theme, chain["color_map"])
            if foreground is None and fill is None and fill_problem is None:
                # No explicit fill: DrawingML inherits the master's tx1. Keep this fallback explicit.
                foreground = theme.get(chain["color_map"].get("tx1", "tx1")) or theme.get("dk1")
                color_problem = None if foreground else "theme tx1 text color unresolved"
            if foreground is None:
                unresolved.append({**base, "font_size_pt": size,
                                   "reason": fill_problem or color_problem or "text color unresolved"})
                continue
            ratio = contrast_ratio(foreground, background)
            required = 3.0 if size >= 18 or (bold and size >= 14) else 4.5
            resolved.append({**base, "foreground": foreground, "font_size_pt": size,
                             "bold": bold, "contrast_ratio": round(ratio, 6),
                             "required_ratio": required, "pass": ratio >= required})
    return resolved, unresolved


def audit_accessibility(deck_path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(deck_path) as archive:
        if archive.testzip() is not None:
            raise ValueError("PPTX zip integrity check failed")
        data = {n: archive.read(n) for n in archive.namelist() if not n.endswith("/")}
    slides, contrast_failures = [], []
    alt_missing, reading_findings, contrast_unverified = [], [], []
    for number, part in enumerate(_slide_parts(data), start=1):
        root = ET.fromstring(data[part])
        chain = slide_inheritance(data, part)
        theme = _theme_colors(data, chain.get("theme_part"))
        tree = root.find(f".//{{{NS_P}}}spTree")
        objects = [] if tree is None else [_object_record(x, index, chain) for index, x in enumerate(list(tree), start=1)
                                           if _local(x) in CONTENT_TAGS]
        reading = [x for x in objects if x["included_in_reading_order"]]
        for index, row in enumerate(reading, start=1):
            row["reading_index"] = index
        suggested = sorted(reading, key=_spatial_key)
        actual_names = [x["name"] for x in reading]
        suggested_names = [x["name"] for x in suggested]
        title_rows = [x for x in reading if x.get("placeholder") in ("title", "ctrTitle")]
        if title_rows and reading and reading[0] is not title_rows[0]:
            reading_findings.append({"slide": number, "issue": "slide title is not first in document reading order"})
        if actual_names != suggested_names:
            reading_findings.append({"slide": number, "issue": "document order differs from deterministic title-first spatial suggestion",
                                     "actual": actual_names, "suggested": suggested_names})
        for row in objects:
            if row["alt_text_required"] and not row["alt_text"]:
                alt_missing.append({"slide": number, "object": row["name"], "kind": row["kind"]})
        slide_bg = _slide_background(chain, root, theme)
        resolved, unresolved = [], []
        for shape in root.findall(f".//{{{NS_P}}}sp"):
            rows, unknown = _contrast_rows(shape, number, chain, theme, slide_bg)
            resolved.extend(rows); unresolved.extend(unknown)
        contrast_failures.extend(row for row in resolved if not row["pass"])
        contrast_unverified.extend(unresolved)
        slides.append({"slide": number, "part": part, "layout": chain.get("layout_part"),
                       "master": chain.get("master_part"), "theme": chain.get("theme_part"),
                       "reading_order": reading, "decorative_or_empty_objects": [x for x in objects if not x["included_in_reading_order"]],
                       "spatial_suggestion": suggested_names, "contrast": resolved,
                       "contrast_unverified": unresolved})
    checks = [
        {"name": "reading_order", "severity": "review", "pass": not reading_findings,
         "order_rule": "spTree document order (object insertion order), excluding decorative and empty placeholders",
         "findings": reading_findings},
        {"name": "alt_text", "severity": "review", "pass": not alt_missing,
         "rule": "non-decorative objects without readable shape text require cNvPr/@descr", "missing": alt_missing},
        {"name": "contrast", "severity": "review", "pass": not contrast_failures,
         "rule": "WCAG 2.2 SC 1.4.3: 4.5:1; 3:1 for >=18 pt or >=14 pt bold; ratios are not rounded for pass/fail",
         "failures": contrast_failures, "unverified_count": len(contrast_unverified)},
    ]
    return {"schema_version": SCHEMA, "step": "accessibility-audit", "deck": deck_path,
            "deck_sha256": _file_sha256(deck_path), "slide_count": len(slides),
            "pass": all(c["pass"] for c in checks), "hard_checks_pass": None,
            "checks": checks, "slides": slides,
            "summary": {"reading_order_findings": len(reading_findings), "missing_alt_text": len(alt_missing),
                        "contrast_failures": len(contrast_failures), "contrast_unverified": len(contrast_unverified)},
            "limitations": [
                "Structural reading order is deterministic; only PowerPoint plus a screen reader can certify the actual Reading Order pane experience.",
                "Contrast covers resolvable solid text/background colors only; gradients, images, effects, transparency, and text inside images are unverified.",
                "This audit does not OCR images or judge whether supplied alt text is accurate or concise.",
            ]}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic PPTX reading-order, alt-text, and solid-color contrast audit.")
    parser.add_argument("deck")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        result = audit_accessibility(args.deck)
        _write_json(args.out, result)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2
    print(json.dumps({"ok": True, "out": args.out, "step": "accessibility-audit",
                      "summary": result["summary"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
