#!/usr/bin/env python3
"""
template_workbench.py — template and format adaptation for academic PPTX.

  profile     template.pptx --out template_profile.json
  instantiate template.pptx deck.json --out deck.pptx [--report instantiate.json]
  audit       deck.pptx --template template.pptx --out audit.json
  fit-images  base.pptx rules.json --out deck.pptx

The tool uses only the Python standard library and the sibling ppt_workbench.py helpers.
`instantiate` removes template example slides, creates slides linked to actual layouts, clones
editable placeholders/styles/geometry, writes notes and inserts proportional images. It never
rewrites slide masters/layouts/theme. Missing slots use a disclosed text-box fallback by default;
`require_native_placeholders` restores strict failure behavior. `audit` separates hard integrity
checks from reading-order, alt-text, contrast, and other visual-review findings.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ppt_workbench import (
    EMU_PER_INCH, NS_A, NS_P, NS_R, NS_REL, NS_CT,
    PRESENTATION_PART, PRESENTATION_RELS,
    _add_rel, _ensure_content_override, _file_sha256, _insert_image,
    _next_part_number, _notes_part, _picture_records, _read_rels,
    _set_all_text, _set_notes, _shape_records, _slide_parts, _sp,
    _template_hashes, _write_json, _write_package, _xml_bytes,
)

from accessibility_workbench import audit_accessibility, effective_layout_placeholders

SCHEMA = "template-workbench/3.0"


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


def _theme_info(data: Dict[str, bytes], part: Optional[str] = None) -> Dict[str, Any]:
    themes = sorted(n for n in data if n.startswith("ppt/theme/theme") and n.endswith(".xml"))
    if part is not None:
        themes = [part] if part in data else []
    if not themes:
        return {"part": None, "fonts": {}, "script_fonts": {}, "colors": {}}
    root = ET.fromstring(data[themes[0]])
    fonts = {}
    script_fonts = {}
    for group in ("majorFont", "minorFont"):
        node = root.find(f".//{{{NS_A}}}{group}")
        if node is not None:
            for child in list(node):
                kind = child.tag.rsplit("}", 1)[-1]
                if kind == "latin":
                    fonts[group] = child.get("typeface")
                elif kind in ("ea", "cs"):
                    fonts[f"{group}_{kind}"] = child.get("typeface")
                elif kind == "font" and child.get("script"):
                    script_fonts[f"{group}:{child.get('script')}"] = child.get("typeface")
    colors = {}
    scheme = root.find(f".//{{{NS_A}}}clrScheme")
    if scheme is not None:
        for child in list(scheme):
            name = child.tag.rsplit("}", 1)[-1]
            color = next(iter(list(child)), None)
            if color is not None:
                colors[name] = color.get("lastClr") or color.get("val")
    return {"part": themes[0], "fonts": fonts, "script_fonts": script_fonts, "colors": colors}


def _profile_data(data: Dict[str, bytes]) -> Dict[str, Any]:
    layouts = []
    for part in sorted(n for n in data if n.startswith("ppt/slideLayouts/slideLayout") and n.endswith(".xml")):
        root = ET.fromstring(data[part])
        csld = root.find(f"{{{NS_P}}}cSld")
        rels = _read_rels(data, part)
        master = next((r["target"] for r in rels.values() if r["type"].endswith("/slideMaster")), None)
        placeholders = effective_layout_placeholders(data, part)
        for placeholder in placeholders:
            shape = next((sp for sp in root.findall(f".//{{{NS_P}}}sp")
                          if _placeholder_key(sp) == (placeholder["type"], placeholder["index"])), None)
            placeholder["font_sizes_pt"] = _font_sizes(shape) if shape is not None else []
        layouts.append({"part": part, "name": csld.get("name") if csld is not None else None,
                        "type": root.get("type"), "master": master, "placeholders": placeholders})
    masters = sorted(n for n in data if n.startswith("ppt/slideMasters/slideMaster") and n.endswith(".xml"))
    master_details = []
    for master in masters:
        rels = _read_rels(data, master)
        master_details.append({"part": master,
                               "theme": next((r["target"] for r in rels.values() if r["type"].endswith("/theme")), None),
                               "layouts": sorted(r["target"] for r in rels.values() if r["type"].endswith("/slideLayout"))})
    theme_parts = sorted(n for n in data if n.startswith("ppt/theme/theme") and n.endswith(".xml"))
    return {"slide_size_emu": list(_slide_size(data)), "slide_size_inches": [round(x / EMU_PER_INCH, 3) for x in _slide_size(data)],
            "layouts": layouts, "masters": masters, "master_details": master_details,
            "theme": _theme_info(data), "themes": [_theme_info(data, part) for part in theme_parts],
            "template_hashes": _template_hashes(data)}


def profile_template(path: str) -> Dict[str, Any]:
    result = _profile_data(_load(path))
    result.update({"schema_version": SCHEMA, "step": "profile", "template": path,
                   "template_sha256": _file_sha256(path),
                   "layout_count": len(result["layouts"]), "master_count": len(result["masters"])})
    return result


def _remove_content_overrides(data: Dict[str, bytes], parts: List[str]) -> None:
    root = ET.fromstring(data["[Content_Types].xml"])
    wanted = {"/" + part for part in parts}
    for node in list(root.findall(f"{{{NS_CT}}}Override")):
        if node.get("PartName") in wanted:
            root.remove(node)
        elif node.get("PartName") == "/ppt/presentation.xml":
            node.set("ContentType", "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml")
    data["[Content_Types].xml"] = _xml_bytes(root)


def _clear_template_slides(data: Dict[str, bytes]) -> int:
    """Detach template example slides while retaining masters/layouts/themes verbatim."""
    pres = ET.fromstring(data[PRESENTATION_PART])
    rels = _read_rels(data, PRESENTATION_PART)
    slide_ids = pres.findall(f".//{{{NS_P}}}sldId")
    old_parts = []
    for node in slide_ids:
        rid = node.get(f"{{{NS_R}}}id", "")
        if rid in rels:
            old_parts.append(rels[rid]["target"])
    removed = list(old_parts)
    for part in old_parts:
        notes = _notes_part(data, part)
        if notes:
            removed.append(notes)
    for part in removed:
        data.pop(part, None)
        folder, name = posixpath.split(part)
        data.pop(posixpath.join(folder, "_rels", name + ".rels"), None)
    relroot = ET.fromstring(data[PRESENTATION_RELS])
    for rel in list(relroot):
        if rel.get("Type", "").endswith("/slide"):
            relroot.remove(rel)
    id_list = pres.find(f"{{{NS_P}}}sldIdLst")
    if id_list is not None:
        for node in list(id_list):
            pres_node = node
            id_list.remove(pres_node)
    data[PRESENTATION_PART] = _xml_bytes(pres)
    data[PRESENTATION_RELS] = _xml_bytes(relroot)
    _remove_content_overrides(data, removed)
    return len(old_parts)


def _select_layout(layouts: List[Dict[str, Any]], slide: Dict[str, Any]) -> Dict[str, Any]:
    wanted = slide.get("layout")
    if wanted:
        matches = [x for x in layouts if wanted in (x["part"], x["name"])]
        if len(matches) != 1:
            raise ValueError(f"layout {wanted!r} must match exactly one template name/part; found {len(matches)}")
        return matches[0]
    if slide.get("layout_index") is not None:
        index = int(slide["layout_index"])
        if index < 1 or index > len(layouts):
            raise ValueError(f"layout_index {index} outside 1..{len(layouts)}")
        return layouts[index - 1]
    title = {"title", "ctrTitle"}
    body = {"body", "object", "content"}
    def score(layout: Dict[str, Any]) -> Tuple[int, int]:
        types = {p["type"] for p in layout["placeholders"]}
        if slide.get("section") == "title":
            value = (4 if "ctrTitle" in types else 0) + (2 if "subTitle" in types else 0) + (1 if types & title else 0)
        else:
            value = (3 if types & body else 0) + (2 if types & title else 0)
        return value, -layouts.index(layout)
    ranked = sorted(layouts, key=score, reverse=True)
    if not ranked or score(ranked[0])[0] <= 0:
        raise ValueError("no suitable template layout; specify `layout` or explicit text-box fallback")
    return ranked[0]


def _placeholder_key(shape: ET.Element) -> Tuple[str, Optional[str]]:
    ph = shape.find(f".//{{{NS_P}}}ph")
    return (ph.get("type", "body"), ph.get("idx")) if ph is not None else ("", None)


def _new_textbox(slide: Dict[str, Any], shape_id: int, title: bool, slide_w: int, slide_h: int) -> ET.Element:
    if title:
        x, y, cx, cy = int(.6 * EMU_PER_INCH), int(.35 * EMU_PER_INCH), slide_w - int(1.2 * EMU_PER_INCH), int(.75 * EMU_PER_INCH)
        paras, size = [{"t": slide.get("title", ""), "sz": 2800, "bold": True}], 2800
    else:
        x, y, cx, cy = int(.7 * EMU_PER_INCH), int(1.3 * EMU_PER_INCH), slide_w - int(1.4 * EMU_PER_INCH), max(EMU_PER_INCH, slide_h - int(1.8 * EMU_PER_INCH))
        paras, size = [{"t": str(x), "sz": 1800} for x in slide.get("bullets") or []], 1800
    fragment = _sp(shape_id, "Fallback Title" if title else "Fallback Body", x, y, cx, cy, paras, sz=size)
    wrapper = ET.fromstring(f'<root xmlns:p="{NS_P}" xmlns:a="{NS_A}">{fragment}</root>')
    return wrapper[0]


def instantiate_template(template_path: str, deck: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    """Create slides from real template layouts; never substitute the generic builder."""
    data = _load(template_path)
    expected = deck.get("expected_template_hashes") or {}
    before_hashes = _template_hashes(data)
    mismatch = [key for key, value in expected.items() if before_hashes.get(key) != value]
    if mismatch:
        raise ValueError(f"template version mismatch: {mismatch[:5]}")
    profile = _profile_data(data)
    if not profile["layouts"]:
        raise ValueError("template contains no slide layouts; cannot instantiate a template-native deck")
    specs = deck.get("slides") or []
    if not specs:
        raise ValueError("deck.slides must contain at least one source-grounded slide specification")
    removed = _clear_template_slides(data)
    pres = ET.fromstring(data[PRESENTATION_PART])
    id_list = pres.find(f"{{{NS_P}}}sldIdLst")
    if id_list is None:
        id_list = ET.Element(f"{{{NS_P}}}sldIdLst")
        size_node = pres.find(f"{{{NS_P}}}sldSz")
        pres.insert(list(pres).index(size_node) if size_node is not None else len(list(pres)), id_list)
    data[PRESENTATION_PART] = _xml_bytes(pres)
    slide_w, slide_h = _slide_size(data)
    slide_records, fallbacks, image_changes = [], [], []
    # Completion-first default: keep the real layout relationship and explicitly report
    # any ordinary text-box fallback. Strict native-slot behavior remains opt-in.
    allow_fallback = bool(deck.get("allow_textbox_fallback", not deck.get("require_native_placeholders", False)))
    for number, spec in enumerate(specs, start=1):
        layout = _select_layout(profile["layouts"], spec)
        part_number = _next_part_number(list(data), "slide", ".xml")
        part = f"ppt/slides/slide{part_number}.xml"
        root = ET.Element(f"{{{NS_P}}}sld")
        csld = ET.SubElement(root, f"{{{NS_P}}}cSld")
        tree = ET.SubElement(csld, f"{{{NS_P}}}spTree")
        nv = ET.SubElement(tree, f"{{{NS_P}}}nvGrpSpPr")
        ET.SubElement(nv, f"{{{NS_P}}}cNvPr", {"id": "1", "name": ""})
        ET.SubElement(nv, f"{{{NS_P}}}cNvGrpSpPr"); ET.SubElement(nv, f"{{{NS_P}}}nvPr")
        ET.SubElement(tree, f"{{{NS_P}}}grpSpPr")
        override = ET.SubElement(ET.SubElement(root, f"{{{NS_P}}}clrMapOvr"), f"{{{NS_A}}}masterClrMapping")
        shape_id = 2
        cloned = []
        layout_root = ET.fromstring(data[layout["part"]])
        for shape in layout_root.findall(f".//{{{NS_P}}}sp"):
            ph = shape.find(f".//{{{NS_P}}}ph")
            if ph is None or ph.get("type", "body") in ("ftr", "dt", "sldNum", "hdr"):
                continue
            clone = copy.deepcopy(shape)
            prop = clone.find(f".//{{{NS_P}}}cNvPr")
            if prop is not None:
                prop.set("id", str(shape_id))
            shape_id += 1
            _set_all_text(clone, "")
            tree.append(clone); cloned.append(clone)
        # Preserve each layout's relative order within semantic roles while making the
        # document/screen-reader sequence deterministic: title → subtitle → body → others.
        role_order = {"title": 0, "ctrTitle": 0, "subTitle": 1, "body": 2, "object": 2, "content": 2}
        original_order = {id(shape): index for index, shape in enumerate(cloned)}
        for shape in cloned:
            tree.remove(shape)
        for shape in sorted(cloned, key=lambda s: (role_order.get(_placeholder_key(s)[0], 3), original_order[id(s)])):
            tree.append(shape)
        # Insert the slide relationship before notes/images are attached.
        data[part] = _xml_bytes(root)
        _add_rel(data, part, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout", layout["part"])
        _ensure_content_override(data, part, "application/vnd.openxmlformats-officedocument.presentationml.slide+xml")
        pres = ET.fromstring(data[PRESENTATION_PART])
        id_list = pres.find(f"{{{NS_P}}}sldIdLst")
        rid = _add_rel(data, PRESENTATION_PART, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide", part)
        ET.SubElement(id_list, f"{{{NS_P}}}sldId", {"id": str(255 + number), f"{{{NS_R}}}id": rid})
        data[PRESENTATION_PART] = _xml_bytes(pres)

        def find_placeholder(target: Dict[str, Any]) -> Optional[ET.Element]:
            matches = cloned
            if target.get("name") is not None:
                matches = [s for s in matches if _shape_name(s) == target["name"]]
            if target.get("type") is not None:
                matches = [s for s in matches if _placeholder_key(s)[0] == target["type"]]
            if target.get("index") is not None or target.get("idx") is not None:
                wanted_idx = str(target.get("index", target.get("idx")))
                matches = [s for s in matches if _placeholder_key(s)[1] == wanted_idx]
            if len(matches) > 1:
                raise ValueError(f"slide {number}: placeholder selector is ambiguous")
            return matches[0] if matches else None

        def fill(target: Dict[str, Any], text: str, label: str) -> None:
            nonlocal shape_id
            shape = find_placeholder(target)
            if shape is None:
                fallback_allowed = bool(spec.get("allow_textbox_fallback", allow_fallback)) and not spec.get("require_native_placeholders", False)
                if not fallback_allowed:
                    raise ValueError(f"slide {number}: layout {layout['part']} has no requested {label} placeholder")
                fallback = _new_textbox(spec if label == "title" else {**spec, "bullets": str(text).split("\n")},
                                        shape_id, label == "title", slide_w, slide_h)
                shape_id += 1
                tree.append(fallback)
                fallbacks.append({"slide": number, "role": label, "layout": layout["part"]})
            else:
                _set_all_text(shape, text)

        if spec.get("title"):
            fill({"type": "title"}, spec["title"], "title") if find_placeholder({"type": "title"}) is not None else fill({"type": "ctrTitle"}, spec["title"], "title")
        if spec.get("subtitle"):
            fill({"type": "subTitle"}, spec["subtitle"], "subtitle")
        if spec.get("bullets"):
            body = next((kind for kind in ("body", "content", "object") if find_placeholder({"type": kind}) is not None), "body")
            fill({"type": body}, "\n".join(str(x) for x in spec["bullets"]), "body")
        extras = spec.get("placeholder_text") or []
        if isinstance(extras, dict):
            extras = [{"name": key, "text": value} for key, value in extras.items()]
        for extra in extras:
            text = extra.get("text") if extra.get("text") is not None else "\n".join(extra.get("paragraphs") or [])
            fill(extra, str(text), str(extra.get("name") or extra.get("type") or "extra"))
        data[part] = _xml_bytes(root)
        notes = spec.get("speaker_notes") or ""
        if notes.strip():
            _set_notes(data, part, notes)
        for visual in spec.get("visuals") or []:
            image = visual.get("image") or visual.get("path")
            if not image or not visual.get("source"):
                raise ValueError(f"slide {number}: every visual requires actual image/path and provenance source")
            if visual.get("kind") in ("original", "redraw") and not visual.get("caption"):
                raise ValueError(f"slide {number}: original/redraw visual requires verbatim caption")
            if visual.get("kind") == "redraw" and not visual.get("data_source"):
                raise ValueError(f"slide {number}: redraw visual requires data_source")
            operation = {**visual, "path": image, "name": visual.get("name") or visual.get("ref") or Path(image).name,
                         "fit": visual.get("fit", "contain")}
            inserted = _insert_image(data, part, operation)
            image_changes.append({"slide": number, "ref": visual.get("ref"), "source": visual.get("source"), **inserted})
        placeholder_records = []
        for shape in cloned:
            key = _placeholder_key(shape)
            layout_placeholder = next((p for p in layout["placeholders"]
                                       if (p["type"], p["index"]) == key), {})
            placeholder_records.append({"name": _shape_name(shape), "type": key[0], "index": key[1],
                                        "geometry_source": layout_placeholder.get("geometry_source", "layout"),
                                        "effective_box_emu": layout_placeholder.get("box_emu"),
                                        "inheritance_chain": [part, layout["part"]] +
                                            ([layout["master"]] if layout.get("master") else [])})
        slide_records.append({"slide": number, "id": spec.get("id"), "part": part, "layout": layout["part"],
                              "layout_name": layout["name"], "master": layout.get("master"),
                              "native_layout_relationship": True, "placeholder_count": len(cloned),
                              "placeholder_inheritance": placeholder_records,
                              "reading_order_rule": "title/subtitle/body/other placeholders, then inserted visuals; stable within role",
                              "notes_written": bool(notes.strip())})
    if _template_hashes(data) != before_hashes:
        raise AssertionError("instantiate changed master/layout/theme bytes")
    _write_package(data, out_path)
    return {"schema_version": SCHEMA, "step": "instantiate", "template": template_path,
            "template_sha256": _file_sha256(template_path), "out": out_path,
            "output_sha256": _file_sha256(out_path), "template_preserved": True,
            "template_example_slides_removed": removed, "slide_count": len(slide_records),
            "slides": slide_records, "textbox_fallbacks": fallbacks, "images": image_changes,
            "placeholder_inheritance_complete": not fallbacks,
            "native_layout_inheritance_complete": True,
            "master_layout_theme_preserved": True,
            "fallback_policy": "strict-native-placeholders" if deck.get("require_native_placeholders") else
                               ("explicit-textbox" if deck.get("allow_textbox_fallback") is True else "graceful-explicit-textbox-default"),
            "note": "new slides reference actual template layouts and retain editable placeholders; slide→layout→master→theme fallbacks are traced; fallback text boxes are disclosed and do not block delivery solely by themselves"}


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
    body = shape.find(f".//{{{NS_A}}}bodyPr")
    def inset(name: str, default: int) -> int:
        return int(body.get(name, default)) if body is not None else default
    width_in = max(.01, (box["cx"] - inset("lIns", 91440) - inset("rIns", 91440)) / EMU_PER_INCH)
    height_in = max(.01, (box["cy"] - inset("tIns", 45720) - inset("bIns", 45720)) / EMU_PER_INCH)
    total_in = 0.0
    for para in paragraphs:
        text = "".join(t.text or "" for t in para.findall(f".//{{{NS_A}}}t"))
        if not text:
            continue
        sizes = _font_sizes(para)
        size = max(sizes or [18.0])
        # CJK glyphs are approximately full-width; Latin averages roughly half-width.
        units = sum(1.0 if ord(char) >= 0x2E80 else .55 for char in text)
        chars_per_line = max(.5, width_in * 72 / size)
        lines = max(1, math.ceil(units / chars_per_line))
        total_in += lines * size * 1.15 / 72
    if total_in <= height_in * 1.15:
        return None
    return {"estimated_text_height_in": round(total_in, 2), "box_height_in": round(height_in, 2),
            "autofit": shape.find(f".//{{{NS_A}}}normAutofit") is not None}


def _font_resolution(typefaces: List[str]) -> Dict[str, Any]:
    matcher = shutil.which("fc-match")
    rows = []
    for face in sorted(set(x for x in typefaces if x and not x.startswith("+"))):
        row: Dict[str, Any] = {"requested": face, "resolver": "fc-match" if matcher else "unavailable"}
        if matcher:
            try:
                proc = subprocess.run([matcher, "-f", "%{family}|%{file}", face], capture_output=True, timeout=10)
                resolved = proc.stdout.decode("utf-8", errors="replace").strip()
                family, _, file_name = resolved.partition("|")
                requested = re.sub(r"[\s-]", "", face).lower()
                families = [re.sub(r"[\s-]", "", x).lower() for x in family.split(",")]
                row.update({"returncode": proc.returncode, "resolved_family": family,
                            "resolved_file": file_name, "fallback_suspected": requested not in families})
            except (OSError, subprocess.TimeoutExpired) as exc:
                row["error"] = str(exc)
        rows.append(row)
    return {"rows": rows, "note": "fontconfig resolution is environment evidence, not proof of PowerPoint rendering"}


def audit_deck(deck_path: str, template_path: str, min_font_pt: float = 10.0) -> Dict[str, Any]:
    deck, template = _load(deck_path), _load(template_path)
    deck_profile, template_profile = _profile_data(deck), _profile_data(template)
    deck_hashes, template_hashes = _template_hashes(deck), _template_hashes(template)
    changed = sorted(key for key in deck_hashes.keys() & template_hashes.keys() if deck_hashes[key] != template_hashes[key])
    missing = sorted(template_hashes.keys() - deck_hashes.keys())
    added = sorted(deck_hashes.keys() - template_hashes.keys())
    same_template = not (changed or missing or added)
    checks = [{"name": "template_inheritance", "pass": same_template, "severity": "hard",
               "detail": "master/layout/theme bytes are identical" if same_template else "template parts differ",
               "changed": changed, "missing": missing, "added": added}]
    template_layouts = {x["part"]: x for x in template_profile["layouts"]}
    slide_w, slide_h = _slide_size(deck)
    same_size = [slide_w, slide_h] == template_profile["slide_size_emu"]
    checks.append({"name": "slide_size", "pass": same_size, "severity": "hard",
                   "deck": [slide_w, slide_h], "template": template_profile["slide_size_emu"]})
    layout_links, geometry, aspect, broken_images = [], [], [], []
    unverified_images = []
    small_fonts, overflow, missing_placeholders, orphan_placeholders, autofit = [], [], [], [], []
    notes_missing, notes_empty, notes_broken = [], [], []
    layout_usage: Dict[str, int] = {}
    title_boxes: Dict[str, Dict[str, List[int]]] = {}
    footer_rows = []
    typefaces = list(deck_profile["theme"]["fonts"].values()) + list(deck_profile["theme"].get("script_fonts", {}).values())
    for theme in deck_profile.get("themes", []):
        typefaces.extend(theme.get("fonts", {}).values())
        typefaces.extend(theme.get("script_fonts", {}).values())
    for index, part in enumerate(_slide_parts(deck), start=1):
        root = ET.fromstring(deck[part])
        rels = _read_rels(deck, part)
        layout = next((r["target"] for r in rels.values() if r["type"].endswith("/slideLayout")), None)
        layout_usage[layout] = layout_usage.get(layout, 0) + 1
        layout_info = template_layouts.get(layout)
        if layout_info is None:
            layout_links.append({"slide": index, "layout": layout})
        layout_ph = {(p["type"], p["index"]): p for p in layout_info["placeholders"]} if layout_info else {}
        slide_ph = set()
        footer_types = []
        for shape in root.findall(f".//{{{NS_P}}}sp"):
            ph = shape.find(f".//{{{NS_P}}}ph")
            key = _placeholder_key(shape) if ph is not None else None
            if key:
                slide_ph.add(key)
                if key[0] in ("ftr", "dt", "sldNum"):
                    footer_types.append(key[0])
                if layout_ph and key not in layout_ph:
                    orphan_placeholders.append({"slide": index, "placeholder": key})
            box = _box(_xfrm(shape))
            if box is None:
                # The profile's effective box already resolves layout→master fallback.
                box = layout_ph.get(key, {}).get("box_emu") if key else None
            if box and (box["x"] < 0 or box["y"] < 0 or box["cx"] <= 0 or box["cy"] <= 0 or
                        box["x"] + box["cx"] > slide_w or box["y"] + box["cy"] > slide_h):
                geometry.append({"slide": index, "shape": _shape_name(shape), "box_emu": box})
            if box:
                risk = _overflow_risk(shape, box)
                if risk:
                    risk.update({"slide": index, "shape": _shape_name(shape)})
                    overflow.append(risk)
                if key and key[0] in ("title", "ctrTitle"):
                    title_boxes.setdefault(layout or "", {}).setdefault(str((box["x"], box["y"], box["cx"], box["cy"])), []).append(index)
            for size in _font_sizes(shape):
                if size < min_font_pt:
                    small_fonts.append({"slide": index, "shape": _shape_name(shape), "size_pt": size})
            for node in (shape.findall(f".//{{{NS_A}}}rPr") + shape.findall(f".//{{{NS_A}}}defRPr") +
                         shape.findall(f".//{{{NS_A}}}latin") + shape.findall(f".//{{{NS_A}}}ea") +
                         shape.findall(f".//{{{NS_A}}}cs")):
                if node.get("typeface"):
                    typefaces.append(node.get("typeface"))
            normal = shape.find(f".//{{{NS_A}}}normAutofit")
            if normal is not None and normal.get("fontScale") and int(normal.get("fontScale")) < 90000:
                autofit.append({"slide": index, "shape": _shape_name(shape), "fontScale": normal.get("fontScale")})
        if layout_ph:
            required = {key for key in layout_ph if key[0] not in ("ftr", "dt", "sldNum", "hdr")}
            absent = required - slide_ph
            if absent:
                missing_placeholders.append({"slide": index, "layout": layout,
                                             "missing": sorted(absent, key=str)})
        footer_rows.append({"slide": index, "types": sorted(footer_types),
                            "layout_types": sorted(p["type"] for p in layout_info["placeholders"] if p["type"] in ("ftr", "dt", "sldNum")) if layout_info else []})
        notes = _notes_part(deck, part)
        if not notes:
            notes_missing.append(index)
        elif notes not in deck:
            notes_broken.append({"slide": index, "part": notes})
        else:
            note_shapes = _shape_records(ET.fromstring(deck[notes]))
            if not any(s["text"].strip() for s in note_shapes if s["placeholder"] in (None, "body")):
                notes_empty.append(index)
        for pic in root.findall(f".//{{{NS_P}}}pic"):
            box = _box(_xfrm(pic))
            prop = pic.find(f".//{{{NS_P}}}cNvPr")
            name = prop.get("name") if prop is not None else None
            if box and (box["x"] < 0 or box["y"] < 0 or box["cx"] <= 0 or box["cy"] <= 0 or
                        box["x"] + box["cx"] > slide_w or box["y"] + box["cy"] > slide_h):
                geometry.append({"slide": index, "picture": name, "box_emu": box})
            blip = pic.find(f".//{{{NS_A}}}blip")
            rid = blip.get(f"{{{NS_R}}}embed") if blip is not None else None
            target = rels.get(rid, {}).get("target") if rid else None
            if target not in deck:
                broken_images.append({"slide": index, "picture": name, "relationship": rid, "target": target})
                continue
            if box:
                try:
                    iw, ih = _image_size(deck[target], target.rsplit(".", 1)[-1].lower())
                    crop = pic.find(f".//{{{NS_A}}}srcRect")
                    def crop_value(side: str) -> int:
                        return int(crop.get(side, 0)) if crop is not None else 0
                    effective_w = iw * max(1, 100000 - crop_value("l") - crop_value("r")) / 100000
                    effective_h = ih * max(1, 100000 - crop_value("t") - crop_value("b")) / 100000
                    actual = box["cx"] / box["cy"]
                    source = effective_w / effective_h
                    if abs(actual - source) / source > 0.02:
                        aspect.append({"slide": index, "picture": name, "target": target,
                                       "source_ratio": round(source, 4), "deck_ratio": round(actual, 4),
                                       "crop_applied": crop is not None})
                except (ValueError, ZeroDivisionError) as exc:
                    row = {"slide": index, "picture": name, "target": target, "error": str(exc)}
                    if target.rsplit(".", 1)[-1].lower() in ("png", "jpg", "jpeg"):
                        aspect.append(row)
                    else:
                        unverified_images.append(row)
    checks.extend([
        {"name": "layout_links", "pass": not layout_links, "severity": "hard", "detail": f"{len(layout_links)} slides lack a supplied-template layout", "missing": layout_links[:20]},
        {"name": "geometry_bounds", "pass": not geometry, "severity": "hard", "detail": f"{len(geometry)} invalid/out-of-bounds objects", "missing": geometry[:20]},
        {"name": "image_relationships", "pass": not broken_images, "severity": "hard", "detail": f"{len(broken_images)} missing image sources", "missing": broken_images[:20]},
        {"name": "image_aspect_ratio", "pass": not aspect, "severity": "hard", "detail": f"{len(aspect)} pictures differ from crop-adjusted source ratio by >2%", "missing": aspect[:20]},
        {"name": "image_ratio_unverified", "pass": not unverified_images, "severity": "review", "detail": "non-PNG/JPEG or unreadable vector sources need visual ratio review", "missing": unverified_images[:20]},
        {"name": "notes_relationships", "pass": not notes_broken, "severity": "hard", "detail": f"{len(notes_broken)} broken notes links", "missing": notes_broken[:20]},
        {"name": "speaker_notes", "pass": not (notes_missing or notes_empty), "severity": "hard", "missing_slides": notes_missing, "empty_slides": notes_empty},
        {"name": "font_size_floor", "pass": not small_fonts, "severity": "review", "detail": f"{len(small_fonts)} explicit runs below {min_font_pt} pt", "missing": small_fonts[:20]},
        {"name": "text_overflow", "pass": not overflow, "severity": "review", "detail": f"{len(overflow)} heuristic overflow risks; rendered PNG is authoritative", "missing": overflow[:20]},
        {"name": "autofit_shrinkage", "pass": not autofit, "severity": "review", "missing": autofit[:20]},
        {"name": "placeholder_coverage", "pass": not (missing_placeholders or orphan_placeholders), "severity": "review", "missing": missing_placeholders[:20], "orphaned": orphan_placeholders[:20]},
    ])
    title_variants = [{"layout": layout, "boxes": boxes} for layout, boxes in title_boxes.items() if len(boxes) > 1]
    checks.append({"name": "title_geometry_consistency", "pass": not title_variants, "severity": "review", "variants": title_variants})
    checks.append({"name": "footer_and_numbering", "pass": True, "severity": "info", "slides": footer_rows,
                   "note": "empty slide footer placeholders may be inherited from layout/master; verify PNGs"})
    accessibility = audit_accessibility(deck_path)
    checks.extend(copy.deepcopy(accessibility["checks"]))
    hard_pass = all(c["pass"] for c in checks if c.get("severity") == "hard")
    return {"schema_version": SCHEMA, "step": "audit", "deck": deck_path, "template": template_path,
            "deck_sha256": _file_sha256(deck_path), "template_sha256": _file_sha256(template_path),
            "slide_count": len(_slide_parts(deck)), "layout_usage": layout_usage,
            "theme": deck_profile["theme"], "font_resolution": _font_resolution(typefaces),
            "accessibility": accessibility, "accessibility_summary": accessibility["summary"],
            "pass": hard_pass, "hard_checks_pass": hard_pass, "checks": checks,
            "note": "hard checks cover package/layout/geometry/media integrity; accessibility, heuristic, visual and scientific checks remain separate and do not silently force partial delivery"}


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
    _write_package(data, out_path)
    return {"schema_version": SCHEMA, "step": "fit-images", "out": out_path,
            "template_preserved": True, "output_sha256": _file_sha256(out_path), "changes": changes}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Academic PPT template/layout adaptation workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("profile"); s.add_argument("template"); s.add_argument("--out", required=True)
    s = sub.add_parser("instantiate"); s.add_argument("template"); s.add_argument("deck"); s.add_argument("--out", required=True); s.add_argument("--report", default=None)
    s = sub.add_parser("audit"); s.add_argument("deck"); s.add_argument("--template", required=True); s.add_argument("--out", required=True); s.add_argument("--min-font-pt", type=float, default=10.0)
    s = sub.add_parser("fit-images"); s.add_argument("base"); s.add_argument("rules"); s.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "profile":
            result = profile_template(args.template)
        elif args.cmd == "instantiate":
            result = instantiate_template(args.template, json.loads(Path(args.deck).read_text(encoding="utf-8")), args.out)
            if args.report:
                _write_json(args.report, result)
        elif args.cmd == "audit":
            result = audit_deck(args.deck, args.template, args.min_font_pt)
        else:
            result = fit_images(args.base, json.loads(Path(args.rules).read_text(encoding="utf-8")), args.out)
        payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    if args.cmd in ("profile", "audit"):
        _write_json(args.out, result)
        print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())