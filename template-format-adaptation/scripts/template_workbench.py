#!/usr/bin/env python3
"""
template_workbench.py — template and format adaptation for academic PPTX.

  profile     template.pptx --out template_profile.json
  audit       deck.pptx --template template.pptx --out audit.json
  fit-images  base.pptx rules.json --out deck.pptx

The tool uses only the Python standard library and the sibling ppt_workbench.py helpers.
It never rewrites slide masters/layouts/theme. `audit` checks actual layout relationships,
shape bounds, font-size levels and image aspect ratios; `fit-images` changes only picture
geometry and preserves the source image's aspect ratio.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import struct
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ppt_workbench import (
    EMU_PER_INCH, NS_A, NS_P, NS_R, NS_REL,
    _picture_records, _read_rels, _shape_records, _slide_parts,
    _template_hashes, _xml_bytes,
)

SCHEMA = "template-workbench/1.0"


def _xfrm(element: ET.Element) -> Optional[ET.Element]:
    for path in (f"./{{{NS_P}}}spPr/{{{NS_A}}}xfrm", f"./{{{NS_P}}}grpSpPr/{{{NS_A}}}xfrm"):
        node = element.find(path)
        if node is not None:
            return node
    return None


def _shape_name(element: ET.Element) -> Optional[str]:
    prop = element.find(f".//{{{NS_P}}}cNvPr")
    return prop.get("name") if prop is not None else None


def _box(xfrm: Optional[ET.Element]) -> Optional[Dict[str, int]]:
    if xfrm is None:
        return None
    off = xfrm.find(f"{{{NS_A}}}off")
    ext = xfrm.find(f"{{{NS_A}}}ext")
    if off is None or ext is None:
        return None
    try:
        return {"x": int(off.get("x", 0)), "y": int(off.get("y", 0)),
                "cx": int(ext.get("cx", 0)), "cy": int(ext.get("cy", 0))}
    except ValueError:
        return None


def _set_box(xfrm: ET.Element, box: Dict[str, int]) -> None:
    off = xfrm.find(f"{{{NS_A}}}off")
    ext = xfrm.find(f"{{{NS_A}}}ext")
    if off is None or ext is None:
        raise ValueError("picture has no editable offset/extent")
    off.set("x", str(box["x"])); off.set("y", str(box["y"]))
    ext.set("cx", str(box["cx"])); ext.set("cy", str(box["cy"]))


def _load(path: str) -> Dict[str, bytes]:
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("PPTX zip integrity check failed")
        return {n: z.read(n) for n in z.namelist() if not n.endswith("/")}


def _slide_size(data: Dict[str, bytes]) -> Tuple[int, int]:
    root = ET.fromstring(data["ppt/presentation.xml"])
    size = root.find(f"{{{NS_P}}}sldSz")
    if size is None:
        return 12192000, 6858000
    return int(size.get("cx", 12192000)), int(size.get("cy", 6858000))


def _theme_info(data: Dict[str, bytes]) -> Dict[str, Any]:
    themes = sorted(n for n in data if n.startswith("ppt/theme/theme") and n.endswith(".xml"))
    if not themes:
        return {"part": None, "fonts": {}, "colors": {}}
    root = ET.fromstring(data[themes[0]])
    fonts = {}
    for group in ("majorFont", "minorFont"):
        node = root.find(f".//{{{NS_A}}}{group}")
        if node is not None:
            for child in list(node):
                if child.tag.endswith("}latin"):
                    fonts[group] = child.get("typeface")
    colors = {}
    scheme = root.find(f".//{{{NS_A}}}clrScheme")
    if scheme is not None:
        for child in list(scheme):
            name = child.tag.rsplit("}", 1)[-1]
            color = next(iter(list(child)), None)
            if color is not None:
                colors[name] = color.get("val") or color.get("lastClr")
    return {"part": themes[0], "fonts": fonts, "colors": colors}


def _profile_data(data: Dict[str, bytes]) -> Dict[str, Any]:
    layouts = []
    for part in sorted(n for n in data if n.startswith("ppt/slideLayouts/slideLayout") and n.endswith(".xml")):
        root = ET.fromstring(data[part])
        csld = root.find(f"{{{NS_P}}}cSld")
        rels = _read_rels(data, part)
        master = next((r["target"] for r in rels.values() if r["type"].endswith("/slideMaster")), None)
        placeholders = []
        for sp in root.findall(f".//{{{NS_P}}}sp"):
            ph = sp.find(f".//{{{NS_P}}}ph")
            if ph is None:
                continue
            prop = sp.find(f".//{{{NS_P}}}cNvPr")
            placeholders.append({"type": ph.get("type", "body"), "index": ph.get("idx"),
                                 "name": prop.get("name") if prop is not None else None,
                                 "box_emu": _box(_xfrm(sp))})
        layouts.append({"part": part, "name": csld.get("name") if csld is not None else None,
                        "master": master, "placeholders": placeholders})
    masters = sorted(n for n in data if n.startswith("ppt/slideMasters/slideMaster") and n.endswith(".xml"))
    return {"slide_size_emu": list(_slide_size(data)), "slide_size_inches": [round(x / EMU_PER_INCH, 3) for x in _slide_size(data)],
            "layouts": layouts, "masters": masters, "theme": _theme_info(data),
            "template_hashes": _template_hashes(data)}


def profile_template(path: str) -> Dict[str, Any]:
    result = _profile_data(_load(path))
    result.update({"schema_version": SCHEMA, "step": "profile", "template": path})
    return result


def _image_size(blob: bytes, ext: str) -> Tuple[int, int]:
    if ext == "png" and blob[:8] == b"\x89PNG\r\n\x1a\n" and len(blob) >= 24:
        return struct.unpack(">II", blob[16:24])
    if ext in ("jpg", "jpeg") and blob[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(blob):
            if blob[i] != 0xFF:
                i += 1
                continue
            marker = blob[i + 1]
            i += 2
            if marker in (0xD8, 0xD9):
                continue
            if i + 2 > len(blob):
                break
            length = int.from_bytes(blob[i:i + 2], "big")
            if marker in list(range(0xC0, 0xC4)) + list(range(0xC5, 0xC8)) + list(range(0xC9, 0xCC)) + list(range(0xCD, 0xD0)):
                if i + 7 <= len(blob):
                    return int.from_bytes(blob[i + 5:i + 7], "big"), int.from_bytes(blob[i + 3:i + 5], "big")
            i += max(length, 2)
    raise ValueError("cannot read source PNG/JPEG dimensions")


def _font_sizes(shape: ET.Element) -> List[float]:
    values = []
    for node in shape.findall(f".//{{{NS_A}}}rPr") + shape.findall(f".//{{{NS_A}}}defRPr"):
        if node.get("sz"):
            try:
                values.append(int(node.get("sz")) / 100.0)
            except ValueError:
                pass
    return values


def _overflow_risk(shape: ET.Element, box: Dict[str, int]) -> Optional[Dict[str, Any]]:
    paragraphs = shape.findall(f".//{{{NS_A}}}p")
    if not paragraphs:
        return None
    width_in = box["cx"] / EMU_PER_INCH
    height_in = box["cy"] / EMU_PER_INCH
    total_in = 0.0
    for para in paragraphs:
        text = "".join(t.text or "" for t in para.findall(f".//{{{NS_A}}}t"))
        if not text:
            continue
        sizes = _font_sizes(para)
        size = max(sizes or [18.0])
        chars_per_line = max(1, int(width_in * 72 / (size * 0.52)))
        lines = max(1, math.ceil(len(text) / chars_per_line))
        total_in += lines * size * 1.15 / 72
    if total_in <= height_in * 1.15:
        return None
    return {"estimated_text_height_in": round(total_in, 2), "box_height_in": round(height_in, 2),
            "autofit": shape.find(f".//{{{NS_A}}}normAutofit") is not None}


def audit_deck(deck_path: str, template_path: str, min_font_pt: float = 10.0) -> Dict[str, Any]:
    deck, template = _load(deck_path), _load(template_path)
    deck_profile, template_profile = _profile_data(deck), _profile_data(template)
    deck_hashes, template_hashes = _template_hashes(deck), _template_hashes(template)
    checks = []
    same_template = deck_hashes == template_hashes
    checks.append({"name": "template_inheritance", "pass": same_template,
                   "detail": "master/layout/theme hashes are identical" if same_template else "template parts differ; inspect intentional version changes"})
    template_layouts = {x["part"] for x in template_profile["layouts"]}
    slide_w, slide_h = _slide_size(deck)
    layout_links, geometry, aspect, small_fonts, overflow, missing_placeholders = [], [], [], [], [], []
    layout_usage = {}
    for index, part in enumerate(_slide_parts(deck), start=1):
        root = ET.fromstring(deck[part])
        rels = _read_rels(deck, part)
        layout = next((r["target"] for r in rels.values() if r["type"].endswith("/slideLayout")), None)
        layout_usage[layout] = layout_usage.get(layout, 0) + 1
        if layout not in template_layouts:
            layout_links.append({"slide": index, "layout": layout})
        layout_placeholders = set()
        if layout in template_layouts:
            layout_placeholders = {p["type"] for p in next(x for x in template_profile["layouts"] if x["part"] == layout)["placeholders"]}
        slide_placeholders = set()
        for shape in root.findall(f".//{{{NS_P}}}sp"):
            ph = shape.find(f".//{{{NS_P}}}ph")
            if ph is not None:
                slide_placeholders.add(ph.get("type", "body"))
            box = _box(_xfrm(shape))
            if box and (box["x"] < 0 or box["y"] < 0 or box["x"] + box["cx"] > slide_w or box["y"] + box["cy"] > slide_h):
                geometry.append({"slide": index, "shape": _shape_name(shape)})
            if box:
                risk = _overflow_risk(shape, box)
                if risk:
                    risk["slide"] = index
                    risk["shape"] = _shape_name(shape)
                    overflow.append(risk)
            for size in _font_sizes(shape):
                if size < min_font_pt:
                    small_fonts.append({"slide": index, "size_pt": size})
        if layout_placeholders and not layout_placeholders.issubset(slide_placeholders):
            missing_placeholders.append({"slide": index, "layout": layout,
                                         "missing": sorted(layout_placeholders - slide_placeholders)})
        for pic in root.findall(f".//{{{NS_P}}}pic"):
            box = _box(_xfrm(pic))
            prop = pic.find(f".//{{{NS_P}}}cNvPr")
            name = prop.get("name") if prop is not None else None
            if box and (box["x"] < 0 or box["y"] < 0 or box["x"] + box["cx"] > slide_w or box["y"] + box["cy"] > slide_h):
                geometry.append({"slide": index, "picture": name})
            blip = pic.find(f".//{{{NS_A}}}blip")
            rid = blip.get(f"{{{NS_R}}}embed") if blip is not None else None
            target = rels.get(rid, {}).get("target") if rid else None
            if box and target in deck:
                try:
                    iw, ih = _image_size(deck[target], target.rsplit(".", 1)[-1].lower())
                    actual = box["cx"] / box["cy"]
                    source = iw / ih
                    if abs(actual - source) / source > 0.02:
                        aspect.append({"slide": index, "picture": name,
                                       "source_ratio": round(source, 4), "deck_ratio": round(actual, 4)})
                except ValueError as exc:
                    aspect.append({"slide": index, "picture": name, "error": str(exc)})
    checks.append({"name": "layout_links", "pass": not layout_links,
                   "detail": f"{len(layout_links)} slides do not reference a template layout", "missing": layout_links[:20]})
    checks.append({"name": "geometry_bounds", "pass": not geometry,
                   "detail": f"{len(geometry)} shapes/pictures exceed slide bounds", "missing": geometry[:20]})
    checks.append({"name": "image_aspect_ratio", "pass": not aspect,
                   "detail": f"{len(aspect)} pictures differ from source aspect ratio by >2%", "missing": aspect[:20]})
    checks.append({"name": "font_size_floor", "pass": not small_fonts,
                   "detail": f"{len(small_fonts)} text runs below {min_font_pt} pt", "missing": small_fonts[:20]})
    checks.append({"name": "text_overflow", "pass": not overflow,
                   "detail": f"{len(overflow)} estimated overflow risks; inspect rendered previews", "missing": overflow[:20]})
    checks.append({"name": "placeholder_coverage", "pass": not missing_placeholders,
                   "detail": f"{len(missing_placeholders)} slides miss layout placeholders", "missing": missing_placeholders[:20]})
    return {"schema_version": SCHEMA, "step": "audit", "deck": deck_path, "template": template_path,
            "slide_count": len(_slide_parts(deck)), "layout_usage": layout_usage,
            "theme": deck_profile["theme"], "pass": all(c["pass"] for c in checks[:4]),
            "hard_checks_pass": all(c["pass"] for c in checks[:4]), "checks": checks,
            "note": "font/overflow/placeholder findings require rendered preview review; template inheritance alone does not certify scientific quality"}


def fit_images(base_path: str, rules: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    data = _load(base_path)
    before_hashes = _template_hashes(data)
    slide_w, slide_h = _slide_size(data)
    changes = []
    for op in rules.get("operations") or []:
        number = int(op.get("slide", 0))
        parts = _slide_parts(data)
        if number < 1 or number > len(parts):
            raise IndexError(f"slide {number} outside 1..{len(parts)}")
        part = parts[number - 1]
        root = ET.fromstring(data[part])
        pics = root.findall(f".//{{{NS_P}}}pic")
        wanted = op.get("picture") or op.get("name") or op.get("source")
        if wanted:
            pics = [p for p in pics if any(
                wanted in (p.find(f".//{{{NS_P}}}cNvPr").get(attr, "") if p.find(f".//{{{NS_P}}}cNvPr") is not None else "")
                for attr in ("name", "descr"))]
        if len(pics) != 1:
            raise ValueError(f"slide {number}: expected one matching picture, found {len(pics)}")
        pic = pics[0]
        prop = pic.find(f".//{{{NS_P}}}cNvPr")
        rels = _read_rels(data, part)
        blip = pic.find(f".//{{{NS_A}}}blip")
        rid = blip.get(f"{{{NS_R}}}embed") if blip is not None else None
        target = rels.get(rid, {}).get("target") if rid else None
        if target not in data:
            raise ValueError(f"slide {number}: picture source relationship missing")
        iw, ih = _image_size(data[target], target.rsplit(".", 1)[-1].lower())
        old = _box(_xfrm(pic))
        if old is None:
            raise ValueError("picture has no geometry")
        box = {"x": int(float(op.get("left", old["x"] / EMU_PER_INCH)) * EMU_PER_INCH),
               "y": int(float(op.get("top", old["y"] / EMU_PER_INCH)) * EMU_PER_INCH),
               "cx": int(float(op.get("width", old["cx"] / EMU_PER_INCH)) * EMU_PER_INCH),
               "cy": int(float(op.get("height", old["cy"] / EMU_PER_INCH)) * EMU_PER_INCH)}
        if min(box["x"], box["y"], box["cx"], box["cy"]) < 0 or box["cx"] == 0 or box["cy"] == 0:
            raise ValueError("fit box must be positive and in bounds")
        if box["x"] + box["cx"] > slide_w or box["y"] + box["cy"] > slide_h:
            raise ValueError("fit box exceeds slide bounds")
        scale = min(box["cx"] / iw, box["cy"] / ih)
        new_cx, new_cy = max(1, int(iw * scale)), max(1, int(ih * scale))
        new_box = {"x": box["x"] + (box["cx"] - new_cx) // 2,
                   "y": box["y"] + (box["cy"] - new_cy) // 2,
                   "cx": new_cx, "cy": new_cy}
        _set_box(_xfrm(pic), new_box)
        data[part] = _xml_bytes(root)
        changes.append({"slide": number, "picture": prop.get("name") if prop is not None else None,
                        "source": target, "old_box_emu": old, "fit_box_emu": box,
                        "new_box_emu": new_box, "source_pixels": [iw, ih]})
    if _template_hashes(data) != before_hashes:
        raise AssertionError("fit-images changed template parts")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in data.items():
            z.writestr(name, blob)
    with zipfile.ZipFile(out_path) as z:
        if z.testzip() is not None:
            raise ValueError("fit-images output zip integrity check failed")
    return {"schema_version": SCHEMA, "step": "fit-images", "out": out_path,
            "template_preserved": True, "changes": changes}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Academic PPT template/layout adaptation workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("profile"); s.add_argument("template"); s.add_argument("--out", required=True)
    s = sub.add_parser("audit"); s.add_argument("deck"); s.add_argument("--template", required=True); s.add_argument("--out", required=True); s.add_argument("--min-font-pt", type=float, default=10.0)
    s = sub.add_parser("fit-images"); s.add_argument("base"); s.add_argument("rules"); s.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "profile":
            result = profile_template(args.template)
        elif args.cmd == "audit":
            result = audit_deck(args.deck, args.template, args.min_font_pt)
        else:
            result = fit_images(args.base, json.loads(Path(args.rules).read_text(encoding="utf-8")), args.out)
        payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    if args.cmd in ("profile", "audit"):
        Path(args.out).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())