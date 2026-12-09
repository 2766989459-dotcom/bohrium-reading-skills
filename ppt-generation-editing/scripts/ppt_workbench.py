#!/usr/bin/env python3
"""
ppt_workbench.py — deterministic helpers for academic presentation generation AND editing.

  scaffold -> deck.schema.json       (deck outline + visual binding schema)
  build    deck.json -> deck.pptx    (new editable PPTX; real text + speaker notes)
  inspect  deck.pptx -> manifest.json (slide order, shapes, notes, master/layout hashes)
  edit     base.pptx edits.json --out deck.pptx
                                     (preserve master/layout; replace text, set notes,
                                      insert actual PNG/JPEG figures)
  diff     before after --out diff.json  (spec-vs-spec or pptx-vs-pptx per-slide diff)
  render   deck.pptx -> deck.{pdf,png} (LibreOffice headless + pdftoppm previews)
  validate deck.json -> validate.json (assertions, evidence, titles, notes, limits)
  map      deck.json -> mapping.json  (slide -> source evidence mapping)
  audit    deck.pptx -> accessibility.json (titles, alt text, order proxy, contrast)
  case     inputs -> output directory   (build/edit + audits + real render + result.json)

No third-party Python dependency: PPTX is read/patched/written with zipfile + ElementTree.
For an organizer-provided template or starting deck, `inspect` then `edit` the supplied deck;
master, layouts and theme are hashed before/after and must remain byte-identical. `build` is
only for cases without a supplied deck. The model supplies the paper main line, slide claims,
visual bindings, evidence and notes; these helpers enforce structure, preservation and export.

  scaffold/inspect/edit/diff/validate/map work without office tools; build needs only stdlib;
  render needs `soffice` (LibreOffice), `pdfinfo` and `pdftoppm` for genuine previews.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from xml.sax.saxutils import escape

SCHEMA = "ppt-workbench/2.1"
SECTIONS = ("title", "question", "method", "result", "conclusion", "limitation", "outline")
EVIDENCE_TYPES = ("figure", "table", "section", "page", "equation", "data")
VISUAL_KINDS = ("original", "redraw", "schematic", "table")
IMAGE_EXTS = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}
EMU_PER_INCH = 914400
PRESENTATION_PART = "ppt/presentation.xml"
PRESENTATION_RELS = "ppt/_rels/presentation.xml.rels"

EMU_W, EMU_H = 12192000, 6858000  # 16:9

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"

ET.register_namespace("a", NS_A)
ET.register_namespace("r", NS_R)
ET.register_namespace("p", NS_P)
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"


# --------------------------------------------------------------------------- #
# minimal OOXML (stdlib only)
# --------------------------------------------------------------------------- #

_CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>
<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>
<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>
<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>
<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>
{slides}
{notes}
</Types>"""

_RELS_ROOT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>
</Relationships>"""

_PRESENTATION = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:presentation xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}">
<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>
<p:notesMasterIdLst><p:notesMasterId r:id="rId2"/></p:notesMasterIdLst>
<p:sldIdLst>{sldids}</p:sldIdLst>
<p:sldSz cx="{w}" cy="{h}" type="screen16x9"/>
<p:notesSz cx="6858000" cy="9144000"/>
</p:presentation>"""

_PRESENTATION_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="notesMasters/notesMaster1.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>
{sliderels}
</Relationships>"""

_SLIDE_MASTER = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldMaster xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}">
<p:cSld><p:bg><p:bgPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
</p:spTree></p:cSld>
<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>
</p:sldMaster>"""

_SLIDE_MASTER_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>"""

_SLIDE_LAYOUT = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}" type="blank">
<p:cSld name="Blank"><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
</p:spTree></p:cSld>
<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sldLayout>"""

_SLIDE_LAYOUT_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>
</Relationships>"""

_NOTES_MASTER = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notesMaster xmlns:a="{a}" xmlns:r="{r}" xmlns:p="{p}">
<p:cSld><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
</p:spTree></p:cSld>
<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>
</p:notesMaster>"""

_NOTES_MASTER_RELS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>
</Relationships>"""

_THEME = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<a:theme xmlns:a="{a}" name="Office">
<a:themeElements>
<a:clrScheme name="Office">
<a:dk1><a:sysClr val="windowText" lastClr="000000"/></a:dk1><a:lt1><a:sysClr val="window" lastClr="FFFFFF"/></a:lt1>
<a:dk2><a:srgbClr val="1F497D"/></a:dk2><a:lt2><a:srgbClr val="EEECE1"/></a:lt2>
<a:accent1><a:srgbClr val="4F81BD"/></a:accent1><a:accent2><a:srgbClr val="C0504D"/></a:accent2>
<a:accent3><a:srgbClr val="9BBB59"/></a:accent3><a:accent4><a:srgbClr val="8064A2"/></a:accent4>
<a:accent5><a:srgbClr val="4BACC6"/></a:accent5><a:accent6><a:srgbClr val="F79646"/></a:accent6>
<a:hlink><a:srgbClr val="0000FF"/></a:hlink><a:folHlink><a:srgbClr val="800080"/></a:folHlink>
</a:clrScheme>
<a:fontScheme name="Office">
<a:majorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>
<a:minorFont><a:latin typeface="Calibri"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>
</a:fontScheme>
<a:fmtScheme name="Office">
<a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>
<a:lnStyleLst><a:ln w="9525" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="25400" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="38100" cap="flat" cmpd="sng" algn="ctr"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>
<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>
<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>
</a:fmtScheme>
</a:themeElements>
</a:theme>"""


def _sp(shape_id, name, x, y, cx, cy, paras, sz=1800, bold=False, ph=None):
    ph_xml = f"<p:nvPr><p:ph type=\"{ph}\"/></p:nvPr>" if ph else "<p:nvPr/>"
    runs = "".join(
        f"<a:p><a:r><a:rPr lang=\"en-US\" sz=\"{p.get('sz', sz)}\" b=\"{(p.get('bold', bold) and 1) or 0}\"/><a:t>{escape(p['t'])}</a:t></a:r></a:p>"
        for p in paras
    )
    return f"""<p:sp>
<p:nvSpPr><p:cNvPr id="{shape_id}" name="{name}"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr>{ph_xml}</p:nvSpPr>
<p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr>
<p:txBody><a:bodyPr wrap="square"><a:normAutofit/></a:bodyPr><a:lstStyle/>{runs}</p:txBody>
</p:sp>"""


def _slide_xml(title, bullets, evidence):
    # Title is a distinct title placeholder: it is navigable and is not mixed
    # with the supporting bullets. Shape-tree order is title, body, evidence.
    shapes = _sp(2, "Title", 838200, 365125, 10515600, 1000000,
                 [{"t": title, "sz": 2800, "bold": True}], ph="title")
    if bullets:
        shapes += _sp(3, "Body", 838200, 1550000, 10515600, 3900000,
                      [{"t": b, "sz": 1800} for b in bullets])
    if evidence:
        ev = "Evidence: " + "; ".join(evidence)
        shapes += _sp(4, "Evidence", 838200, 6000000, 10515600, 600000,
                      [{"t": ev, "sz": 1100}], sz=1100)
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sld xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">
<p:cSld><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
{shapes}
</p:spTree></p:cSld>
<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:sld>"""


def _slide_rels(idx):
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/>
</Relationships>"""


def _notes_slide_xml(notes):
    body = _sp(2, "Notes", 838200, 838200, 10515600, 7200000, [{"t": notes, "sz": 1600}], sz=1600)
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notes xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}">
<p:cSld><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
{body}
</p:spTree></p:cSld>
<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>
</p:notes>"""


def _notes_slide_rels(idx):
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{idx}.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>
</Relationships>"""


def write_pptx(deck: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    deck = _deck_root(deck)
    starting = (deck.get("constraints") or {}).get("starting_deck")
    if starting and str(starting).lower() not in ("null", "none", ""):
        raise ValueError("a starting deck/template is supplied: use `inspect` then `edit` to preserve its master")
    slides = deck.get("slides") or []
    n = len(slides)
    if not slides:
        raise ValueError("build requires at least one slide")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        slide_override = "".join(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>\n'
            for i in range(1, n + 1))
        notes_override = "".join(
            f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>\n'
            for i in range(1, n + 1))
        z.writestr("[Content_Types].xml", _CONTENT_TYPES.format(slides=slide_override, notes=notes_override))
        z.writestr("_rels/.rels", _RELS_ROOT)

        sldids = "".join(f'<p:sldId id="{255 + i}" r:id="rId{10 + i}"/>' for i in range(1, n + 1))
        z.writestr("ppt/presentation.xml", _PRESENTATION.format(a=NS_A, r=NS_R, p=NS_P, sldids=sldids, w=EMU_W, h=EMU_H))
        sliderels = "".join(f'<Relationship Id="rId{10 + i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
                            for i in range(1, n + 1))
        z.writestr("ppt/_rels/presentation.xml.rels", _PRESENTATION_RELS.format(sliderels=sliderels))

        z.writestr("ppt/slideMasters/slideMaster1.xml", _SLIDE_MASTER.format(a=NS_A, r=NS_R, p=NS_P))
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", _SLIDE_MASTER_RELS)
        z.writestr("ppt/slideLayouts/slideLayout1.xml", _SLIDE_LAYOUT.format(a=NS_A, r=NS_R, p=NS_P))
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", _SLIDE_LAYOUT_RELS)
        z.writestr("ppt/notesMasters/notesMaster1.xml", _NOTES_MASTER.format(a=NS_A, r=NS_R, p=NS_P))
        z.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels", _NOTES_MASTER_RELS)
        z.writestr("ppt/theme/theme1.xml", _THEME.format(a=NS_A))

        for i, s in enumerate(slides, start=1):
            ev = [f"{e.get('ref')} ({e.get('source')})" for e in s.get("evidence") or []]
            z.writestr(f"ppt/slides/slide{i}.xml", _slide_xml(s.get("title", ""), s.get("bullets") or [], ev))
            z.writestr(f"ppt/slides/_rels/slide{i}.xml.rels", _slide_rels(i))
            z.writestr(f"ppt/notesSlides/notesSlide{i}.xml", _notes_slide_xml(s.get("speaker_notes") or ""))
            z.writestr(f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels", _notes_slide_rels(i))
    return {"schema_version": SCHEMA, "step": "build", "slides": n, "out": out_path}


# --------------------------------------------------------------------------- #
# existing-deck inspection, source-preserving editing and version diff
# --------------------------------------------------------------------------- #

def _xml_bytes(root: ET.Element) -> bytes:
    raw = ET.tostring(root, encoding="UTF-8", xml_declaration=True)
    # OPC consumers (including some LibreOffice builds) expect the package
    # Relationships and Content_Types roots to use their default namespace.
    if root.tag in (f"{{{NS_REL}}}Relationships", f"{{{NS_CT}}}Types"):
        text = raw.decode("utf-8")
        text = re.sub(r"(</?)ns\d+:", r"\1", text)
        text = re.sub(r"xmlns:ns\d+=", "xmlns=", text)
        return text.encode("utf-8")
    return raw


def _rels_name(part: str) -> str:
    folder, name = posixpath.split(part)
    return posixpath.join(folder, "_rels", name + ".rels")


def _read_rels(data: Dict[str, bytes], part: str) -> Dict[str, Dict[str, str]]:
    name = _rels_name(part)
    if name not in data:
        return {}
    root = ET.fromstring(data[name])
    out = {}
    for rel in root:
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            resolved = target
        else:
            resolved = posixpath.normpath(posixpath.join(posixpath.dirname(part), target))
        out[rel.get("Id", "")] = {"type": rel.get("Type", ""), "target": resolved,
                                  "raw_target": target, "mode": rel.get("TargetMode", "")}
    return out


def _slide_parts(data: Dict[str, bytes]) -> List[str]:
    if PRESENTATION_PART not in data or PRESENTATION_RELS not in data:
        raise ValueError("not a presentation package: missing presentation parts")
    pres = ET.fromstring(data[PRESENTATION_PART])
    rels = _read_rels(data, PRESENTATION_PART)
    parts = []
    for node in pres.findall(f".//{{{NS_P}}}sldId"):
        rid = node.get(f"{{{NS_R}}}id", "")
        if rid not in rels:
            raise ValueError(f"slide relationship {rid} missing")
        parts.append(rels[rid]["target"])
    if not parts:
        raise ValueError("presentation contains no slides")
    return parts


def _geometry(node: ET.Element) -> Optional[Dict[str, float]]:
    xfrm = node.find(f".//{{{NS_A}}}xfrm")
    if xfrm is None:
        return None
    off, ext = xfrm.find(f"{{{NS_A}}}off"), xfrm.find(f"{{{NS_A}}}ext")
    if off is None or ext is None:
        return None
    try:
        return {"left": int(off.get("x", "0")) / EMU_PER_INCH,
                "top": int(off.get("y", "0")) / EMU_PER_INCH,
                "width": int(ext.get("cx", "0")) / EMU_PER_INCH,
                "height": int(ext.get("cy", "0")) / EMU_PER_INCH}
    except ValueError:
        return None


def _shape_records(root: ET.Element) -> List[Dict[str, Any]]:
    records = []
    for order, shape in enumerate(root.findall(f".//{{{NS_P}}}sp"), start=1):
        prop = shape.find(f".//{{{NS_P}}}cNvPr")
        ph = shape.find(f".//{{{NS_P}}}ph")
        texts = shape.findall(f".//{{{NS_A}}}t")
        records.append({"id": prop.get("id") if prop is not None else None,
                        "name": prop.get("name") if prop is not None else None,
                        "placeholder": ph.get("type", "body") if ph is not None else None,
                        "text": "".join(t.text or "" for t in texts),
                        "order": order, "geometry": _geometry(shape)})
    return records


def _reading_records(root: ET.Element) -> List[Dict[str, Any]]:
    """Direct shape-tree order, an OOXML proxy—not a PowerPoint UI certification."""
    tree = root.find(f".//{{{NS_P}}}spTree")
    rows = []
    if tree is None:
        return rows
    kinds = {"sp": "text", "pic": "picture", "graphicFrame": "graphic_frame", "grpSp": "group"}
    for child in list(tree):
        kind = kinds.get(child.tag.rsplit("}", 1)[-1])
        if not kind:
            continue
        prop = child.find(f".//{{{NS_P}}}cNvPr")
        text = "".join(t.text or "" for t in child.findall(f".//{{{NS_A}}}t"))
        rows.append({"order": len(rows) + 1, "kind": kind,
                     "id": prop.get("id") if prop is not None else None,
                     "name": prop.get("name") if prop is not None else None,
                     "text": text[:300],
                     "alt": prop.get("descr") if prop is not None and kind != "text" else None})
    return rows


def _template_hashes(data: Dict[str, bytes]) -> Dict[str, str]:
    prefixes = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
    return {name: hashlib.sha256(blob).hexdigest() for name, blob in data.items()
            if name.startswith(prefixes) and not name.endswith("/")}


def _notes_part(data: Dict[str, bytes], slide_part: str) -> Optional[str]:
    for rel in _read_rels(data, slide_part).values():
        if rel["type"].endswith("/notesSlide"):
            return rel["target"]
    return None


def _notes_text(data: Dict[str, bytes], notes_part: Optional[str]) -> str:
    if not notes_part or notes_part not in data:
        return ""
    root = ET.fromstring(data[notes_part])
    chunks = []
    for rec in _shape_records(root):
        if rec["placeholder"] not in ("sldImg", "sldNum", "hdr", "ftr", "dt") and rec["text"]:
            chunks.append(rec["text"])
    return "\n".join(chunks)


def _picture_records(data: Dict[str, bytes], slide_part: str, root: ET.Element) -> List[Dict[str, Any]]:
    rels = _read_rels(data, slide_part)
    records = []
    for pic in root.findall(f".//{{{NS_P}}}pic"):
        prop = pic.find(f".//{{{NS_P}}}cNvPr")
        blip = pic.find(f".//{{{NS_A}}}blip")
        rid = blip.get(f"{{{NS_R}}}embed", "") if blip is not None else ""
        alt = prop.get("descr") if prop is not None else None
        records.append({"id": prop.get("id") if prop is not None else None,
                        "name": prop.get("name") if prop is not None else None,
                        "alt": alt, "source": alt,  # `source` retains the v2 manifest alias.
                        "title": prop.get("title") if prop is not None else None,
                        "relationship": rid, "target": rels.get(rid, {}).get("target"),
                        "geometry": _geometry(pic)})
    return records


def _slide_layout(data: Dict[str, bytes], slide_part: str) -> Dict[str, Optional[str]]:
    layout = next((r["target"] for r in _read_rels(data, slide_part).values()
                   if r["type"].endswith("/slideLayout")), None)
    master = None
    if layout and layout in data:
        master = next((r["target"] for r in _read_rels(data, layout).values()
                       if r["type"].endswith("/slideMaster")), None)
    return {"layout_part": layout, "master_part": master}


def _slide_title(root: ET.Element) -> Optional[str]:
    shapes = root.findall(f".//{{{NS_P}}}sp")
    titled = [s for s in shapes if (s.find(f".//{{{NS_P}}}ph") is not None and
              s.find(f".//{{{NS_P}}}ph").get("type") in ("title", "ctrTitle"))]
    candidates = titled or [s for s in shapes if any(
        (p.get("name") or "").lower().startswith("title") for p in s.findall(f".//{{{NS_P}}}cNvPr"))]
    if not candidates:
        candidates = [s for s in shapes if "".join(t.text or "" for t in s.findall(f".//{{{NS_A}}}t")).strip()]
    if not candidates:
        return None
    return "".join(t.text or "" for t in candidates[0].findall(f".//{{{NS_A}}}t")).strip() or None


def _inspect_bytes(data: Dict[str, bytes]) -> Dict[str, Any]:
    slides = []
    for i, part in enumerate(_slide_parts(data), start=1):
        root = ET.fromstring(data[part])
        np = _notes_part(data, part)
        slide = {"number": i, "part": part, "title": _slide_title(root),
                 "shapes": _shape_records(root), "reading_order": _reading_records(root),
                 "pictures": _picture_records(data, part, root),
                 "notes_part": np, "speaker_notes": _notes_text(data, np)}
        slide.update(_slide_layout(data, part))
        slides.append(slide)
    pres = ET.fromstring(data[PRESENTATION_PART])
    size = pres.find(f"{{{NS_P}}}sldSz")
    width = int(size.get("cx", EMU_W)) / EMU_PER_INCH if size is not None else EMU_W / EMU_PER_INCH
    height = int(size.get("cy", EMU_H)) / EMU_PER_INCH if size is not None else EMU_H / EMU_PER_INCH
    return {"schema_version": SCHEMA, "step": "inspect", "slide_count": len(slides),
            "slides": slides, "slide_size_inches": {"width": width, "height": height},
            "template_hashes": _template_hashes(data), "package_part_count": len(data)}


def inspect_pptx(path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(path) as z:
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    result = _inspect_bytes(data)
    result["sha256"] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return result


def _add_rel(data: Dict[str, bytes], part: str, rel_type: str, target: str) -> str:
    name = _rels_name(part)
    if name in data:
        root = ET.fromstring(data[name])
    else:
        root = ET.Element(f"{{{NS_REL}}}Relationships")
        data[name] = _xml_bytes(root)
        root = ET.fromstring(data[name])
    used = []
    for rel in root:
        rid = rel.get("Id", "")
        if rid.startswith("rId") and rid[3:].isdigit():
            used.append(int(rid[3:]))
    rid = f"rId{max(used or [0]) + 1}"
    raw_target = posixpath.relpath(target, posixpath.dirname(part))
    ET.SubElement(root, f"{{{NS_REL}}}Relationship", {"Id": rid, "Type": rel_type, "Target": raw_target})
    data[name] = _xml_bytes(root)
    return rid


def _next_part_number(names: List[str], prefix: str, suffix: str) -> int:
    nums = []
    for name in names:
        base = posixpath.basename(name)
        if base.startswith(prefix) and base.endswith(suffix):
            middle = base[len(prefix):-len(suffix)]
            if middle.isdigit():
                nums.append(int(middle))
    return max(nums or [0]) + 1


def _ensure_content_override(data: Dict[str, bytes], part: str, content_type: str) -> None:
    name = "[Content_Types].xml"
    root = ET.fromstring(data[name])
    wanted = "/" + part
    if not any(x.get("PartName") == wanted for x in root.findall(f"{{{NS_CT}}}Override")):
        ET.SubElement(root, f"{{{NS_CT}}}Override", {"PartName": wanted, "ContentType": content_type})
    data[name] = _xml_bytes(root)


def _ensure_content_default(data: Dict[str, bytes], ext: str, content_type: str) -> None:
    name = "[Content_Types].xml"
    root = ET.fromstring(data[name])
    if not any(x.get("Extension", "").lower() == ext for x in root.findall(f"{{{NS_CT}}}Default")):
        ET.SubElement(root, f"{{{NS_CT}}}Default", {"Extension": ext, "ContentType": content_type})
    data[name] = _xml_bytes(root)


def _replace_in_shape(shape: ET.Element, old: str, new: str) -> bool:
    nodes = shape.findall(f".//{{{NS_A}}}t")
    text = "".join(n.text or "" for n in nodes)
    start = text.find(old)
    if start < 0:
        return False
    end = start + len(old)
    spans = []
    cursor = 0
    for node in nodes:
        value = node.text or ""
        spans.append((cursor, cursor + len(value)))
        cursor += len(value)
    affected = [i for i, (a, b) in enumerate(spans) if a < end and b > start]
    if not affected:
        return False
    first, last = affected[0], affected[-1]
    for i in affected:
        a, b = spans[i]
        value = nodes[i].text or ""
        left = max(0, start - a)
        right = min(len(value), end - a)
        if i == first and i == last:
            nodes[i].text = value[:left] + new + value[right:]
        elif i == first:
            nodes[i].text = value[:left] + new
        elif i == last:
            nodes[i].text = value[right:]
        else:
            nodes[i].text = ""
    return True


def _set_all_text(shape: ET.Element, text: str) -> None:
    nodes = shape.findall(f".//{{{NS_A}}}t")
    if nodes:
        nodes[0].text = text
        for node in nodes[1:]:
            node.text = ""


def _new_notes_xml(text: str) -> bytes:
    paras = [{"t": text, "sz": 1600}]
    shape = _sp(2, "Notes Placeholder", 838200, 838200, 5486400, 7200000, paras, ph="body")
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:notes xmlns:a="{NS_A}" xmlns:r="{NS_R}" xmlns:p="{NS_P}"><p:cSld><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>{shape}
</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:notes>""".encode("utf-8")


def _ensure_notes_master(data: Dict[str, bytes]) -> str:
    existing = sorted(n for n in data if n.startswith("ppt/notesMasters/notesMaster") and n.endswith(".xml"))
    if existing:
        master = existing[0]
    else:
        master = "ppt/notesMasters/notesMaster1.xml"
        data[master] = _NOTES_MASTER.format(a=NS_A, r=NS_R, p=NS_P).encode("utf-8")
        data[_rels_name(master)] = _NOTES_MASTER_RELS.encode("utf-8")
        _ensure_content_override(data, master, "application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml")
    pres = ET.fromstring(data[PRESENTATION_PART])
    if pres.find(f"{{{NS_P}}}notesMasterIdLst") is None:
        rid = _add_rel(data, PRESENTATION_PART,
                       "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster", master)
        lst = ET.Element(f"{{{NS_P}}}notesMasterIdLst")
        ET.SubElement(lst, f"{{{NS_P}}}notesMasterId", {f"{{{NS_R}}}id": rid})
        sld_master = pres.find(f"{{{NS_P}}}sldMasterIdLst")
        pres.insert(list(pres).index(sld_master) + 1 if sld_master is not None else 0, lst)
        data[PRESENTATION_PART] = _xml_bytes(pres)
    return master


def _ensure_notes_part(data: Dict[str, bytes], slide_part: str) -> str:
    existing = _notes_part(data, slide_part)
    if existing:
        return existing
    master = _ensure_notes_master(data)
    number = _next_part_number(list(data), "notesSlide", ".xml")
    part = f"ppt/notesSlides/notesSlide{number}.xml"
    data[part] = _new_notes_xml("")
    _add_rel(data, slide_part,
             "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide", part)
    rels = ET.Element(f"{{{NS_REL}}}Relationships")
    ET.SubElement(rels, f"{{{NS_REL}}}Relationship", {
        "Id": "rId1", "Type": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide",
        "Target": posixpath.relpath(slide_part, posixpath.dirname(part))})
    ET.SubElement(rels, f"{{{NS_REL}}}Relationship", {
        "Id": "rId2", "Type": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster",
        "Target": posixpath.relpath(master, posixpath.dirname(part))})
    data[_rels_name(part)] = _xml_bytes(rels)
    _ensure_content_override(data, part, "application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml")
    return part


def _set_notes(data: Dict[str, bytes], slide_part: str, text: str) -> str:
    part = _ensure_notes_part(data, slide_part)
    root = ET.fromstring(data[part])
    shapes = root.findall(f".//{{{NS_P}}}sp")
    target = None
    for shape in shapes:
        ph = shape.find(f".//{{{NS_P}}}ph")
        if ph is not None and ph.get("type", "body") == "body":
            target = shape
            break
    if target is None and shapes:
        target = shapes[-1]
    if target is None:
        raise ValueError(f"notes part {part} has no editable text shape")
    _set_all_text(target, text)
    data[part] = _xml_bytes(root)
    return part


def _insert_image(data: Dict[str, bytes], slide_part: str, op: Dict[str, Any]) -> str:
    path = Path(op.get("path", ""))
    ext = path.suffix.lower().lstrip(".")
    if ext not in IMAGE_EXTS:
        raise ValueError("insert_image requires an actual PNG/JPEG file; render PDF/SVG first")
    if not path.is_file():
        raise FileNotFoundError(str(path))
    image = path.read_bytes()
    number = _next_part_number(list(data), "image", "." + ext)
    media = f"ppt/media/image{number}.{ext}"
    data[media] = image
    rid = _add_rel(data, slide_part,
                   "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image", media)
    root = ET.fromstring(data[slide_part])
    tree = root.find(f".//{{{NS_P}}}spTree")
    if tree is None:
        raise ValueError("slide has no shape tree")
    ids = [int(x.get("id")) for x in root.findall(f".//{{{NS_P}}}cNvPr") if (x.get("id") or "").isdigit()]
    pic_id = max(ids or [1]) + 1
    left = int(float(op.get("left", 1.0)) * EMU_PER_INCH)
    top = int(float(op.get("top", 1.5)) * EMU_PER_INCH)
    width = int(float(op.get("width", 5.0)) * EMU_PER_INCH)
    height = int(float(op.get("height", 3.0)) * EMU_PER_INCH)
    if min(left, top, width, height) < 0 or width == 0 or height == 0:
        raise ValueError("image geometry must be positive inches")
    pres = ET.fromstring(data[PRESENTATION_PART])
    size = pres.find(f"{{{NS_P}}}sldSz")
    if size is not None:
        cx, cy = int(size.get("cx", EMU_W)), int(size.get("cy", EMU_H))
        if left + width > cx or top + height > cy:
            raise ValueError("image geometry exceeds slide bounds; resize or reposition before export")
    safe_name = escape(op.get("name", path.name), {'"': "&quot;"})
    # v2 used descr for source. Prefer a real visual description, while keeping
    # old edits functional by falling back to their source label.
    alt = str(op.get("alt") or op.get("alt_text") or op.get("source") or "").strip()
    safe_alt = escape(alt, {'"': "&quot;"})
    safe_title = escape(str(op.get("source") or ""), {'"': "&quot;"})
    pic = ET.fromstring(f"""<p:pic xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">
<p:nvPicPr><p:cNvPr id="{pic_id}" name="{safe_name}" descr="{safe_alt}" title="{safe_title}"/>
<p:cNvPicPr/><p:nvPr/></p:nvPicPr>
<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>
<p:spPr><a:xfrm><a:off x="{left}" y="{top}"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>""")
    tree.append(pic)
    data[slide_part] = _xml_bytes(root)
    _ensure_content_default(data, ext, IMAGE_EXTS[ext])
    return media


def _set_alt_text(data: Dict[str, bytes], slide_part: str, op: Dict[str, Any]) -> str:
    root = ET.fromstring(data[slide_part])
    wanted = str(op.get("shape") or op.get("name") or op.get("id") or "")
    if not wanted:
        raise ValueError("set_alt_text requires a picture shape name or id")
    hits = []
    for pic in root.findall(f".//{{{NS_P}}}pic"):
        prop = pic.find(f".//{{{NS_P}}}cNvPr")
        if prop is not None and wanted in (prop.get("name"), prop.get("id")):
            hits.append(prop)
    if len(hits) != 1:
        raise ValueError(f"expected one picture named/id {wanted!r}, found {len(hits)}")
    alt = str(op.get("alt") or op.get("alt_text") or "").strip()
    if not alt:
        raise ValueError("set_alt_text requires non-empty alt/alt_text for an informative image")
    hits[0].set("descr", alt)
    if op.get("source"):
        hits[0].set("title", str(op["source"]))
    data[slide_part] = _xml_bytes(root)
    return alt


def _set_reading_order(data: Dict[str, bytes], slide_part: str, op: Dict[str, Any]) -> List[str]:
    """Reorder direct content nodes by unique shape name/id; preserve group properties."""
    root = ET.fromstring(data[slide_part])
    tree = root.find(f".//{{{NS_P}}}spTree")
    if tree is None:
        raise ValueError("slide has no shape tree")
    content = [x for x in list(tree) if x.tag.rsplit("}", 1)[-1] in
               ("sp", "pic", "graphicFrame", "grpSp", "cxnSp")]
    requested = [str(x) for x in (op.get("order") or [])]
    if len(requested) != len(set(requested)):
        raise ValueError("reading order entries must be unique")
    selected = []
    for key in requested:
        hits = []
        for node in content:
            prop = node.find(f".//{{{NS_P}}}cNvPr")
            if prop is not None and key in (prop.get("name"), prop.get("id")):
                hits.append(node)
        if len(hits) != 1:
            raise ValueError(f"reading-order key {key!r} matched {len(hits)} shapes")
        if any(hits[0] is old for old in selected):
            raise ValueError(f"reading-order key {key!r} selects the same shape twice")
        selected.append(hits[0])
    if len(selected) != len(content):
        names = [(n.find(f".//{{{NS_P}}}cNvPr")).get("name") for n in content
                 if n.find(f".//{{{NS_P}}}cNvPr") is not None]
        raise ValueError(f"reading order must select every content shape exactly once; shape names {names}")
    for node in content:
        tree.remove(node)
    for node in selected:
        tree.append(node)
    data[slide_part] = _xml_bytes(root)
    return requested


def edit_pptx(base_path: str, edits: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(base_path) as z:
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    before_hashes = _template_hashes(data)
    expected_sha = edits.get("expected_sha256")
    actual_sha = hashlib.sha256(Path(base_path).read_bytes()).hexdigest()
    if expected_sha and expected_sha != actual_sha:
        raise ValueError("starting deck sha256 mismatch; inspect the current file before editing")
    expected = edits.get("expected_template_hashes") or {}
    mismatch = [k for k, v in expected.items() if before_hashes.get(k) != v]
    if mismatch:
        raise ValueError(f"template version mismatch: {mismatch[:5]}")
    slide_parts = _slide_parts(data)
    changes = []
    for op in edits.get("operations") or []:
        number = int(op.get("slide", 0))
        if number < 1 or number > len(slide_parts):
            raise IndexError(f"slide {number} outside 1..{len(slide_parts)}")
        part = slide_parts[number - 1]
        kind = op.get("op")
        if kind == "set_text":
            wanted = op.get("shape")
            if wanted is None:
                raise ValueError("set_text requires a shape name or id")
            root = ET.fromstring(data[part])
            hits = [s for s in root.findall(f".//{{{NS_P}}}sp") if any(
                p.get("id") == str(wanted) or p.get("name") == wanted
                for p in s.findall(f".//{{{NS_P}}}cNvPr"))]
            if len(hits) != 1:
                raise ValueError(f"slide {number}: expected one shape {wanted!r}, found {len(hits)}")
            _set_all_text(hits[0], str(op.get("text", "")))
            data[part] = _xml_bytes(root)
            changes.append({"op": kind, "slide": number, "shape": wanted, "new": op.get("text")})
        elif kind == "replace_text":
            if not op.get("old"):
                raise ValueError("replace_text requires a non-empty verbatim `old` string")
            root = ET.fromstring(data[part])
            shapes = root.findall(f".//{{{NS_P}}}sp")
            wanted = op.get("shape")
            if wanted is not None:
                shapes = [s for s in shapes if any(
                    (p.get("id") == str(wanted) or p.get("name") == wanted)
                    for p in s.findall(f".//{{{NS_P}}}cNvPr"))]
            hits = [s for s in shapes if _replace_in_shape(s, op.get("old", ""), op.get("new", ""))]
            if len(hits) != 1:
                raise ValueError(f"slide {number}: expected one text match, found {len(hits)}")
            data[part] = _xml_bytes(root)
            changes.append({"op": kind, "slide": number, "old": op.get("old"), "new": op.get("new")})
        elif kind == "set_notes":
            notes = _set_notes(data, part, op.get("text", ""))
            changes.append({"op": kind, "slide": number, "part": notes})
        elif kind == "insert_image":
            media = _insert_image(data, part, op)
            changes.append({"op": kind, "slide": number, "media": media, "source": op.get("source"),
                            "alt": op.get("alt") or op.get("alt_text") or op.get("source")})
        elif kind == "set_alt_text":
            alt = _set_alt_text(data, part, op)
            changes.append({"op": kind, "slide": number, "shape": op.get("shape") or op.get("name") or op.get("id"),
                            "alt": alt})
        elif kind == "set_reading_order":
            order = _set_reading_order(data, part, op)
            changes.append({"op": kind, "slide": number, "order": order})
        else:
            raise ValueError(f"unsupported edit operation {kind}")
    after_hashes = _template_hashes(data)
    if before_hashes != after_hashes:
        raise AssertionError("master/layout/theme changed during local edit")
    if len(_slide_parts(data)) != len(slide_parts):
        raise AssertionError("local edit changed slide count")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in data.items():
            z.writestr(name, blob)
    with zipfile.ZipFile(out_path) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(f"corrupt output part {bad}")
    return {"schema_version": SCHEMA, "step": "edit", "out": out_path,
            "slide_count": len(slide_parts), "template_preserved": True,
            "template_hashes": after_hashes, "changes": changes}


def diff_decks(before_path: str, after_path: str) -> Dict[str, Any]:
    pptx_mode = before_path.lower().endswith(".pptx") and after_path.lower().endswith(".pptx")
    if pptx_mode:
        before, after = inspect_pptx(before_path), inspect_pptx(after_path)
        bslides, aslides = before["slides"], after["slides"]
        rows = []
        for i in range(max(len(bslides), len(aslides))):
            b = bslides[i] if i < len(bslides) else {"shapes": [], "pictures": [], "speaker_notes": ""}
            a = aslides[i] if i < len(aslides) else {"shapes": [], "pictures": [], "speaker_notes": ""}
            bt = [s["text"] for s in b["shapes"] if s["text"]]
            at = [s["text"] for s in a["shapes"] if s["text"]]
            bi = [(p.get("name"), p.get("source"), p.get("target")) for p in b.get("pictures", [])]
            ai = [(p.get("name"), p.get("source"), p.get("target")) for p in a.get("pictures", [])]
            bn, an = b.get("speaker_notes", ""), a.get("speaker_notes", "")
            if bt != at or bn != an or bi != ai:
                rows.append({"slide": i + 1, "text_before": bt, "text_after": at,
                             "images_before": bi, "images_after": ai,
                             "notes_before": bn, "notes_after": an})
        return {"schema_version": SCHEMA, "step": "diff", "mode": "pptx",
                "slides_before": len(bslides), "slides_after": len(aslides),
                "template_preserved": before["template_hashes"] == after["template_hashes"],
                "changed_slides": rows}
    before = json.loads(Path(before_path).read_text(encoding="utf-8"))
    after = json.loads(Path(after_path).read_text(encoding="utf-8"))
    bslides, aslides = before.get("slides") or [], after.get("slides") or []
    rows = []
    for i in range(max(len(bslides), len(aslides))):
        b = bslides[i] if i < len(bslides) else {}
        a = aslides[i] if i < len(aslides) else {}
        changed = {k: {"before": b.get(k), "after": a.get(k)}
                   for k in ("title", "bullets", "evidence", "visuals", "speaker_notes")
                   if b.get(k) != a.get(k)}
        if changed:
            rows.append({"slide": i + 1, "id_before": b.get("id"), "id_after": a.get("id"), "changes": changed})
    return {"schema_version": SCHEMA, "step": "diff", "mode": "spec",
            "slides_before": len(bslides), "slides_after": len(aslides), "changed_slides": rows}


# --------------------------------------------------------------------------- #
# scaffold / validate / map
# --------------------------------------------------------------------------- #

def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "deck": {
            "title": "<presentation title>",
            "version": "v1",
            "paper": {"title": "<paper title>", "source": "<file>"},
            "constraints": {"audience": "<audience>", "duration_min": "<int>", "max_slides": "<int>",
                            "starting_deck": "<provided pptx or null>", "language": "<zh|en>"},
            "slides": [{
                "id": "<unique>", "section": "title|outline|question|method|result|conclusion|limitation",
                "title": "<unique sentence-style assertion supported by this slide's evidence>",
                "bullets": ["<short supporting point>"],
                "claims": [{"text": "<title or quantitative bullet>", "evidence_ids": ["s1e1"]}],
                "evidence": [{"id": "s1e1", "type": "figure|table|section|page|equation|data",
                              "ref": "<Fig 3A>", "source": "<actual source file>",
                              "locator": "<page/panel/section>", "quote": "<short verbatim support when available>"}],
                "visuals": [{"kind": "original|redraw|schematic|table", "ref": "<Fig 3A>",
                             "source": "<paper page/figure>", "data_source": "<required for redraw>",
                             "image": "<actual rendered PNG/JPEG at runtime>", "caption": "<verbatim caption>",
                             "alt_text": "<what the visual shows, including its relevant trend/comparison>",
                             "unit": "<verbatim unit or null>"}],
                "speaker_notes": "<transition + emphasis + backup evidence, not a repeat of bullets>",
            }],
            "changes": [{"version": "v2", "slide": "<id>", "reason": "<instruction/source>",
                         "before": "<old>", "after": "<new>"}],
        },
        "edit_operations": [
            {"op": "set_text", "slide": 1, "shape": "Title", "text": "<new unique sentence assertion>"},
            {"op": "replace_text", "slide": 1, "shape": "<optional shape name/id>", "old": "<verbatim>", "new": "<new>"},
            {"op": "set_notes", "slide": 1, "text": "<new speaker notes>"},
            {"op": "insert_image", "slide": 2, "path": "/app/work/fig3.png", "source": "paper Fig 3A p8",
             "alt": "<meaningful description of the actual figure>", "left": 1.0, "top": 1.5, "width": 5.0, "height": 3.0},
            {"op": "set_alt_text", "slide": 2, "shape": "<picture name/id>", "alt": "<actual visual description>"},
            {"op": "set_reading_order", "slide": 2, "order": ["Title", "Body", "fig3.png", "Evidence"]}
        ],
        "rules": [
            "main line matches the paper's contribution (not paragraph-by-paragraph copying)",
            "content-slide titles are unique sentence-style assertions; evidence supports the title and bullets",
            "every slide carries figure/table/section/data evidence; numbers and units copied verbatim",
            "original figures are cited, redraws bind to data, schematics are never presented as measured data",
            "informative images have visual alt descriptions, not merely filenames or source citations",
            "speaker notes add transition/emphasis/backup, never just repeat the slide text",
            "when a starting deck/template exists, inspect then locally edit it; never rebuild or alter its master/layout/theme",
            "audit OOXML reading-order proxy and explicit solid-color contrast; verify the PowerPoint Reading Order pane and PNGs",
            "record per-slide diffs and keep genuine rendered PDF/PNG previews for each delivered version",
        ],
    }


def _deck_root(deck: Dict[str, Any]) -> Dict[str, Any]:
    return deck.get("deck") if isinstance(deck.get("deck"), dict) else deck


def build_map(deck: Dict[str, Any]) -> Dict[str, Any]:
    deck = _deck_root(deck)
    rows = []
    for index, slide in enumerate(deck.get("slides") or [], 1):
        evidence = slide.get("evidence") or []
        evidence_ids = [e.get("id") or f"s{index}e{j}" for j, e in enumerate(evidence, 1)]
        claims = slide.get("claims") or [
            {"text": slide.get("title", ""), "evidence_ids": evidence_ids, "inferred": True}]
        rows.append({"slide": index, "id": slide.get("id"), "title": slide.get("title"),
                     "section": slide.get("section"), "claims": claims,
                     "evidence": evidence, "visuals": slide.get("visuals") or [],
                     "speaker_notes": slide.get("speaker_notes", ""),
                     "uncertainty": slide.get("uncertainty") or []})
    return {"schema_version": SCHEMA, "step": "map", "version": deck.get("version"),
            "paper": deck.get("paper") or {}, "slides": rows,
            "uncertainty": deck.get("uncertainty") or []}


def _looks_like_assertion(title: str) -> bool:
    """Conservative style heuristic; it is a warning, never scientific validation."""
    text = title.strip()
    if not text or len(text) > 180:
        return False
    if re.search(r"[.!?。！？]$", text):
        return True
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", text)
    if len(words) >= 4:
        # Covers common assertion verbs and -s/-ed forms without requiring a language model.
        verbs = {"is", "are", "was", "were", "has", "have", "had", "shows", "show", "showed",
                 "demonstrates", "demonstrate", "indicates", "indicate", "supports", "support",
                 "increases", "increase", "increased", "decreases", "decrease", "decreased",
                 "reduces", "reduce", "reduced", "improves", "improve", "improved", "causes",
                 "cause", "predicts", "predict", "outperforms", "outperform", "fails", "fail",
                 "remains", "remain", "differs", "differ", "enables", "enable", "limits", "limit"}
        return any(w.lower() in verbs or w.lower().endswith(("ed", "es")) for w in words)
    # Chinese assertions normally contain an explicit predicate/comparison.
    return len(text) >= 8 and bool(re.search(r"表明|显示|说明|提高|降低|减少|增加|优于|导致|支持|验证|具有|存在|显著", text))


def build_validate(deck: Dict[str, Any]) -> Dict[str, Any]:
    deck = _deck_root(deck)
    checks: List[Dict[str, Any]] = []
    slides = deck.get("slides") or []
    sections = [s.get("section") for s in slides]
    core = [x for x in ("question", "method", "result", "conclusion") if x not in sections]
    checks.append({"name": "narrative_coverage", "pass": not core, "severity": "error",
                   "detail": f"{len(slides)} slides; sections {sorted({str(x) for x in sections})}", "missing": core})
    max_slides = (deck.get("constraints") or {}).get("max_slides")
    over = len(slides) > max_slides if isinstance(max_slides, int) and max_slides > 0 else False
    checks.append({"name": "slide_count", "pass": not over, "severity": "error",
                   "detail": f"{len(slides)} slides vs max {max_slides}"})
    normalized_titles = [re.sub(r"\s+", " ", str(s.get("title") or "").strip()).casefold() for s in slides]
    bad_titles = [s.get("id") for i, s in enumerate(slides)
                  if not normalized_titles[i] or normalized_titles.count(normalized_titles[i]) > 1]
    checks.append({"name": "unique_slide_titles", "pass": not bad_titles, "severity": "error",
                   "detail": "every slide needs a non-empty, case-insensitively unique title", "missing": bad_titles[:20]})
    bad_assertions = [s.get("id") for s in slides if s.get("section") not in ("title", "outline") and
                      not _looks_like_assertion(str(s.get("title") or ""))]
    checks.append({"name": "sentence_assertions", "pass": not bad_assertions, "severity": "warning",
                   "detail": "content titles should state a sentence-style claim; heuristic only", "missing": bad_assertions[:20]})
    bad_ev, bad_claims = [], []
    for index, s in enumerate(slides, 1):
        evidence = s.get("evidence") or []
        if not evidence:
            bad_ev.append(f"{s.get('id')}: none")
        elif any(e.get("type") not in EVIDENCE_TYPES or not e.get("ref") or not e.get("source") for e in evidence):
            bad_ev.append(f"{s.get('id')}: incomplete type/ref/source")
        ids = [e.get("id") or f"s{index}e{j}" for j, e in enumerate(evidence, 1)]
        for claim in s.get("claims") or []:
            refs = claim.get("evidence_ids") or []
            if not claim.get("text") or not refs or any(ref not in ids for ref in refs):
                bad_claims.append(f"{s.get('id')}:{str(claim.get('text', ''))[:50]}")
    checks.append({"name": "evidence_mapping", "pass": not bad_ev, "severity": "error",
                   "detail": f"{len(bad_ev)} slides with absent/incomplete evidence", "missing": bad_ev[:20]})
    checks.append({"name": "claim_binding", "pass": not bad_claims, "severity": "error",
                   "detail": "explicit claims need evidence_ids from the same slide; omitted claims inherit all slide evidence",
                   "missing": bad_claims[:20]})
    bad_notes = [s.get("id") for s in slides if not (s.get("speaker_notes") or "").strip()]
    checks.append({"name": "speaker_notes", "pass": not bad_notes, "severity": "error",
                   "detail": f"{len(bad_notes)} slides without speaker notes", "missing": bad_notes[:20]})
    duplicate_notes = []
    for s in slides:
        page = " ".join([s.get("title", "")] + (s.get("bullets") or []))
        notes = (s.get("speaker_notes") or "").strip()
        if notes and notes == page.strip():
            duplicate_notes.append(s.get("id"))
    checks.append({"name": "notes_not_duplicate", "pass": not duplicate_notes, "severity": "error",
                   "detail": f"{len(duplicate_notes)} notes exactly repeat page text", "missing": duplicate_notes[:20]})
    bad_visuals, missing_alt = [], []
    for s in slides:
        for v in s.get("visuals") or []:
            label = f"{s.get('id')}:{v.get('ref')}"
            if v.get("kind") not in VISUAL_KINDS or not v.get("ref") or not v.get("source") or not v.get("image"):
                bad_visuals.append(label + " incomplete kind/ref/source/image")
            elif v.get("kind") == "redraw" and not v.get("data_source"):
                bad_visuals.append(label + " redraw without data_source")
            if not (v.get("alt_text") or v.get("alt")):
                missing_alt.append(label)
    checks.append({"name": "visual_binding", "pass": not bad_visuals, "severity": "error",
                   "detail": f"{sum(len(s.get('visuals') or []) for s in slides)} visuals; {len(bad_visuals)} invalid",
                   "missing": bad_visuals[:20]})
    checks.append({"name": "image_alt_descriptions", "pass": not missing_alt, "severity": "warning",
                   "detail": "spec visuals should describe what the image shows; PPTX audit checks actual descr attributes",
                   "missing": missing_alt[:20]})
    crowded = [s.get("id") for s in slides
               if len(s.get("bullets") or []) > 6 or any(len(str(b)) > 120 for b in s.get("bullets") or [])]
    checks.append({"name": "readability", "pass": not crowded, "severity": "warning",
                   "detail": f"{len(crowded)} slides exceed 6 bullets or 120 chars/bullet", "missing": crowded[:20]})
    changes = deck.get("changes") or []
    bad_changes = [str(c.get("version")) for c in changes if not c.get("slide") or not c.get("reason")]
    checks.append({"name": "change_log", "pass": not bad_changes, "severity": "warning",
                   "detail": f"{len(changes)} changes; {len(bad_changes)} missing slide/reason", "missing": bad_changes[:20]})
    errors = [c["name"] for c in checks if not c["pass"] and c["severity"] == "error"]
    warnings = [c["name"] for c in checks if not c["pass"] and c["severity"] == "warning"]
    return {"schema_version": SCHEMA, "step": "validate", "pass": not errors,
            "errors": errors, "warnings": warnings, "checks": checks,
            "note": "Assertion and density checks are advisory; evidence, titles, notes and visual bindings are structural checks."}


# --------------------------------------------------------------------------- #
# deterministic accessibility proxy audits (not a compliance certification)
# --------------------------------------------------------------------------- #

def _theme_colors(data: Dict[str, bytes]) -> Dict[str, Tuple[int, int, int]]:
    colors: Dict[str, Tuple[int, int, int]] = {}
    themes = sorted(n for n in data if n.startswith("ppt/theme/") and n.endswith(".xml"))
    if not themes:
        return {"bg1": (255, 255, 255), "tx1": (0, 0, 0)}
    root = ET.fromstring(data[themes[0]])
    scheme = root.find(f".//{{{NS_A}}}clrScheme")
    if scheme is not None:
        for item in list(scheme):
            value = item.find(f"{{{NS_A}}}srgbClr")
            if value is None:
                value = item.find(f"{{{NS_A}}}sysClr")
            raw = value.get("val") if value is not None and value.tag.endswith("srgbClr") else (
                value.get("lastClr") if value is not None else None)
            if raw and re.fullmatch(r"[0-9A-Fa-f]{6}", raw):
                colors[item.tag.rsplit("}", 1)[-1]] = tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    for alias, key in (("bg1", "lt1"), ("tx1", "dk1"), ("bg2", "lt2"), ("tx2", "dk2")):
        if key in colors:
            colors[alias] = colors[key]
    return colors


def _rgb(color_parent: Optional[ET.Element], colors: Dict[str, Tuple[int, int, int]]) -> Optional[Tuple[int, int, int]]:
    if color_parent is None:
        return None
    node = color_parent
    if color_parent.tag.endswith("solidFill"):
        children = [x for x in list(color_parent) if x.tag.rsplit("}", 1)[-1] in ("srgbClr", "schemeClr", "sysClr")]
        if not children:
            return None
        node = children[0]
    kind = node.tag.rsplit("}", 1)[-1]
    raw = node.get("val", "")
    if kind == "srgbClr" and re.fullmatch(r"[0-9A-Fa-f]{6}", raw):
        return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    if kind == "sysClr":
        raw = node.get("lastClr", "")
        return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4)) if re.fullmatch(r"[0-9A-Fa-f]{6}", raw) else None
    if kind == "schemeClr":
        aliases = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
        return colors.get(raw) or colors.get(aliases.get(raw, ""))
    return None


def _luminance(rgb: Tuple[int, int, int]) -> float:
    values = []
    for channel in rgb:
        c = channel / 255.0
        values.append(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * values[0] + 0.7152 * values[1] + 0.0722 * values[2]


def contrast_ratio(foreground: Tuple[int, int, int], background: Tuple[int, int, int]) -> float:
    a, b = _luminance(foreground), _luminance(background)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def _contrast_rows(data: Dict[str, bytes], slide_part: str, root: ET.Element,
                   colors: Dict[str, Tuple[int, int, int]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    bg_container = root.find(f".//{{{NS_P}}}bg")
    bg_node = root.find(f".//{{{NS_P}}}bg//{{{NS_A}}}solidFill")
    if bg_container is not None and bg_node is None:
        return [], ["slide background is not an explicit solid color; contrast not evaluated"]
    background = _rgb(bg_node, colors) or colors.get("lt1", (255, 255, 255))
    default_fg = colors.get("dk1", (0, 0, 0))
    rows, limitations = [], []
    for shape in root.findall(f".//{{{NS_P}}}sp"):
        prop = shape.find(f".//{{{NS_P}}}cNvPr")
        name = prop.get("name") if prop is not None else None
        shape_fill = shape.find(f"{{{NS_P}}}spPr/{{{NS_A}}}solidFill")
        local_bg = _rgb(shape_fill, colors) or background
        if shape.find(f"{{{NS_P}}}spPr/{{{NS_A}}}gradFill") is not None or \
           shape.find(f"{{{NS_P}}}spPr/{{{NS_A}}}blipFill") is not None:
            limitations.append(f"{name}: gradient/image shape fill not evaluated")
        for run in shape.findall(f".//{{{NS_A}}}r"):
            text = "".join(t.text or "" for t in run.findall(f"{{{NS_A}}}t")).strip()
            if not text:
                continue
            rpr = run.find(f"{{{NS_A}}}rPr")
            size = int(rpr.get("sz", "1800")) / 100 if rpr is not None else 18.0
            bold = rpr is not None and rpr.get("b") in ("1", "true")
            foreground = _rgb(rpr.find(f"{{{NS_A}}}solidFill") if rpr is not None else None, colors) or default_fg
            ratio = contrast_ratio(foreground, local_bg)
            large = size >= 24 or (bold and size >= 18.66)
            threshold = 3.0 if large else 4.5
            rows.append({"shape": name, "text": text[:100], "foreground": foreground,
                         "background": local_bg, "font_size_pt": size, "bold": bold,
                         "ratio": round(ratio, 3), "threshold": threshold, "pass": ratio + 1e-9 >= threshold})
    return rows, limitations


def audit_accessibility(pptx_path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(pptx_path) as z:
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    manifest = _inspect_bytes(data)
    colors = _theme_colors(data)
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    slides = []
    seen: Dict[str, int] = {}
    for slide in manifest["slides"]:
        number = slide["number"]
        title = (slide.get("title") or "").strip()
        normalized = re.sub(r"\s+", " ", title).casefold()
        if not normalized:
            errors.append({"code": "missing_slide_title", "slide": number})
        elif normalized in seen:
            errors.append({"code": "duplicate_slide_title", "slide": number,
                           "first_slide": seen[normalized], "title": title})
        else:
            seen[normalized] = number
        for picture in slide["pictures"]:
            if not (picture.get("alt") or "").strip():
                errors.append({"code": "missing_alt_text", "slide": number,
                               "shape": picture.get("name"), "target": picture.get("target")})
        order = slide.get("reading_order") or []
        title_positions = [r["order"] for r in order if r.get("kind") == "text" and
                           ((r.get("name") or "").lower().startswith("title") or r.get("text") == title)]
        if title and title_positions and title_positions[0] != 1:
            warnings.append({"code": "title_not_first_in_xml_order", "slide": number,
                             "position": title_positions[0],
                             "detail": "Check the actual PowerPoint Reading Order pane; XML order is only a proxy."})
        root = ET.fromstring(data[slide["part"]])
        contrast, limitations = _contrast_rows(data, slide["part"], root, colors)
        for row in contrast:
            if not row["pass"]:
                errors.append({"code": "contrast_below_minimum", "slide": number, **row})
        for detail in limitations:
            warnings.append({"code": "contrast_not_evaluated", "slide": number, "detail": detail})
        slides.append({"slide": number, "title": title, "reading_order": order,
                       "pictures": [{"name": p.get("name"), "alt": p.get("alt")} for p in slide["pictures"]],
                       "contrast": contrast})
    return {"schema_version": SCHEMA, "step": "accessibility", "pass": not errors,
            "slide_count": manifest["slide_count"], "errors": errors, "warnings": warnings, "slides": slides,
            "reading_order_basis": "direct p:spTree content order (deterministic OOXML proxy)",
            "contrast_basis": "WCAG 2.2 SC 1.4.3; explicit solid sRGB/theme colors; 4.5:1 normal, 3:1 large text",
            "limitations": ["Not a PowerPoint Accessibility Checker or full WCAG conformance result.",
                            "Reading order must be confirmed in PowerPoint's Reading Order pane; UI order may differ from this proxy.",
                            "Contrast over images, gradients, transparency, inherited theme effects and text inside images is not fully evaluated.",
                            "Source consultation and implementation notes are in REFERENCES.md."]}


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #

def _command_log(argv: List[str], timeout: int = 180, capture_limit: int = 2000) -> Dict[str, Any]:
    proc = subprocess.run(argv, capture_output=True, timeout=timeout)
    stdout = proc.stdout.decode("utf-8", errors="replace")
    stderr = proc.stderr.decode("utf-8", errors="replace")
    return {"command": argv, "returncode": proc.returncode,
            "stdout": stdout[-capture_limit:] if capture_limit else stdout,
            "stderr": stderr[-capture_limit:] if capture_limit else stderr}


def _png_size(path: Path) -> Tuple[int, int]:
    blob = path.read_bytes()
    if len(blob) < 24 or not blob.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError(f"not a genuine rendered PNG: {path}")
    return struct.unpack(">II", blob[16:24])


def build_render(pptx_path: str, out_prefix: str) -> Dict[str, Any]:
    source = Path(pptx_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(str(source))
    try:
        manifest = inspect_pptx(str(source))
        with zipfile.ZipFile(source) as z:
            if z.testzip() is not None:
                raise ValueError("PPTX zip integrity check failed")
    except zipfile.BadZipFile as exc:
        raise ValueError("input is not a valid PPTX zip package") from exc
    tools = {name: shutil.which(name) for name in ("pdftoppm", "pdfinfo")}
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice or not all(tools.values()):
        raise RuntimeError(f"real rendering requires soffice, pdftoppm and pdfinfo; found {tools}, soffice={soffice}")
    prefix = Path(out_prefix).resolve()
    prefix.parent.mkdir(parents=True, exist_ok=True)
    pdf_path = prefix.with_suffix(".pdf")
    # A failed new render must never inherit stale previews with the same prefix.
    if pdf_path.is_file():
        pdf_path.unlink()
    for old in prefix.parent.glob(prefix.name + "-*.png"):
        if old.is_file() and re.fullmatch(re.escape(prefix.name) + r"-\d+\.png", old.name):
            old.unlink()
    logs = []
    with tempfile.TemporaryDirectory(prefix="ppt-render-", dir=str(prefix.parent)) as temp_name:
        temp = Path(temp_name)
        profile = temp / "lo-profile"
        command = [soffice, "--headless", f"-env:UserInstallation={profile.resolve().as_uri()}",
                   "--convert-to", "pdf", "--outdir", str(temp), str(source)]
        log = _command_log(command)
        logs.append(log)
        produced = temp / (source.stem + ".pdf")
        if log["returncode"] != 0 or not produced.is_file() or produced.stat().st_size < 100 or \
           not produced.read_bytes().startswith(b"%PDF"):
            raise RuntimeError(f"LibreOffice did not produce a valid PDF: {log['stdout']} {log['stderr']}")
        info_log = _command_log([tools["pdfinfo"], str(produced)])
        logs.append(info_log)
        match = re.search(r"^Pages:\s+(\d+)", info_log["stdout"], re.M)
        if info_log["returncode"] != 0 or not match:
            raise RuntimeError("pdfinfo could not read rendered PDF")
        page_count = int(match.group(1))
        if page_count != manifest["slide_count"]:
            raise RuntimeError(f"rendered PDF has {page_count} pages but PPTX has {manifest['slide_count']} slides")
        ppm_log = _command_log([tools["pdftoppm"], "-png", "-r", "144", str(produced), str(temp / "page")])
        logs.append(ppm_log)
        generated = sorted(temp.glob("page-*.png"), key=lambda p: int(re.search(r"(\d+)$", p.stem).group(1)))
        if ppm_log["returncode"] != 0 or len(generated) != page_count:
            raise RuntimeError(f"pdftoppm produced {len(generated)} PNGs for {page_count} PDF pages")
        # Publish only after conversion and page-count verification.
        shutil.copyfile(produced, pdf_path)
        pngs = []
        for index, image in enumerate(generated, 1):
            target = prefix.parent / f"{prefix.name}-{index}.png"
            shutil.copyfile(image, target)
            width, height = _png_size(target)
            if width < 100 or height < 100 or target.stat().st_size < 1000:
                raise RuntimeError(f"implausibly small render artifact: {target}")
            pngs.append(str(target))
        text_pages = []
        pdftotext = shutil.which("pdftotext")
        if pdftotext:
            text_log = _command_log([pdftotext, "-layout", str(produced), "-"], capture_limit=0)
            logs.append(text_log)
            if text_log["returncode"] == 0:
                text_pages = text_log["stdout"].split("\f")
                while text_pages and not text_pages[-1].strip():
                    text_pages.pop()
    return {"schema_version": SCHEMA, "step": "render", "pass": True,
            "pptx_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "pdf": str(pdf_path), "pdf_bytes": pdf_path.stat().st_size,
            "pdf_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
            "pngs": pngs, "page_count": len(pngs), "slide_count": manifest["slide_count"],
            "png_dimensions": [_png_size(Path(p)) for p in pngs], "soffice": soffice,
            "text_pages": text_pages, "commands": logs,
            "note": "Genuine conversion outputs; agents should still inspect each PNG for visual defects."}


# --------------------------------------------------------------------------- #
# complete output contract and one-command case pipeline
# --------------------------------------------------------------------------- #

def _read_json(path: str) -> Dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return value


def _atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)


def _file_record(path: Path) -> Dict[str, Any]:
    return {"path": str(path.resolve()), "bytes": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def _contract_fields(contract: Any) -> List[str]:
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"])
        return [str(k) for k in contract]
    if isinstance(contract, list):
        return [str(x.get("name") or x.get("key")) if isinstance(x, dict) else str(x)
                for x in contract if (isinstance(x, dict) and (x.get("name") or x.get("key"))) or isinstance(x, str)]
    if isinstance(contract, str) and contract.strip():
        return [contract.strip()]
    return []


def _default_output_value(field: str, artifacts: Dict[str, Any], result: Dict[str, Any]) -> Any:
    key = field.lower()
    if key == "case_id":
        return result["case_id"]
    if key == "status":
        return result["status"]
    if key in ("sources", "source_records"):
        return result["sources"]
    if key in ("uncertainty", "uncertainties", "limitations"):
        return result["uncertainty"]
    if key in ("changes", "change_records", "version_history"):
        return result["changes"]
    if "mapping" in key or key in ("evidence", "evidence_map", "slide_evidence", "speaker_notes", "notes"):
        return artifacts.get("mapping")
    if "manifest" in key:
        return artifacts.get("manifest")
    if "diff" in key:
        return artifacts.get("diff")
    if "accessibility" in key:
        return artifacts.get("accessibility")
    if "layout" in key or "validation" in key or key == "checks":
        return artifacts.get("validation")
    if "png" in key or "previews" in key or "preview_images" in key:
        return result.get("previews") or []
    if "pdf" in key or key in ("render", "rendered_deck"):
        return artifacts.get("pdf")
    if "pptx" in key or "presentation" in key or key in ("deck", "editable_deck", "slides"):
        return artifacts.get("deck")
    if key in ("run_log", "logs", "run_record"):
        return artifacts.get("run_report")
    return None


def _make_result(case: Dict[str, Any], contract: Any, deck: Dict[str, Any], status: str,
                 errors: List[str], warnings: List[str], artifacts: Dict[str, Any], changes: List[Any],
                 output_values: Dict[str, Any], sources: List[Dict[str, Any]]) -> Dict[str, Any]:
    root = _deck_root(deck)
    uncertainty = []
    for item in (root.get("uncertainty") or []):
        if item not in uncertainty:
            uncertainty.append(item)
    for slide in root.get("slides") or []:
        for item in slide.get("uncertainty") or []:
            if item not in uncertainty:
                uncertainty.append(item)
    uncertainty.extend(x for x in errors + warnings if x not in uncertainty)
    previews = [p for key, p in sorted(artifacts.items()) if key.startswith("preview_")]
    result = {"schema_version": SCHEMA, "case_id": case.get("case_id", "unknown"), "status": status,
              "output_contract": contract, "sources": sources, "uncertainty": uncertainty,
              "changes": changes, "errors": errors, "warnings": warnings,
              "previews": previews, "artifacts": artifacts, "missing_output_fields": []}
    for field in _contract_fields(contract):
        result[field] = status if field.lower() == "status" else output_values.get(
            field, _default_output_value(field, artifacts, result))
    result["missing_output_fields"] = [f for f in _contract_fields(contract)
        if f not in ("status", "uncertainty", "uncertainties") and
        (f not in result or result[f] is None or result[f] == "" or
         (result[f] == [] and f not in ("changes", "change_records", "version_history")))]
    return result


def _starting_deck(case: Dict[str, Any], deck: Dict[str, Any], case_path: Path,
                   explicit: Optional[str]) -> Optional[Path]:
    candidates = [explicit, (_deck_root(deck).get("constraints") or {}).get("starting_deck"),
                  case.get("starting_deck"), case.get("starting_pptx"), case.get("template_pptx")]
    for candidate in candidates:
        if not candidate or str(candidate).lower() in ("none", "null"):
            continue
        path = Path(str(candidate))
        if not path.is_absolute():
            path = case_path.parent / path
        if path.suffix.lower() != ".pptx":
            raise ValueError(f"starting deck is not PPTX: {path}")
        if not path.is_file():
            raise FileNotFoundError(str(path))
        return path.resolve()
    return None


def run_case(case_path: str, task_path: str, spec_path: str, output_dir: str,
             work_dir: Optional[str] = None, base_path: Optional[str] = None,
             edits_path: Optional[str] = None, values_path: Optional[str] = None,
             strict_accessibility: bool = False) -> Dict[str, Any]:
    """Build/edit and genuinely render; warnings do not force every normal run to partial."""
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir).resolve() if work_dir else output.parent / "work"
    work.mkdir(parents=True, exist_ok=True)
    case_file, task_file = Path(case_path).resolve(), Path(task_path).resolve()
    case: Dict[str, Any] = {}
    deck: Dict[str, Any] = {}
    contract: Any = {}
    errors: List[str] = []
    warnings: List[str] = []
    artifacts: Dict[str, Any] = {}
    changes: List[Any] = []
    output_values: Dict[str, Any] = {}
    sources: List[Dict[str, Any]] = []

    def publish(status: str) -> Dict[str, Any]:
        result = _make_result(case, contract, deck, status, errors, warnings,
                              artifacts, changes, output_values, sources)
        _atomic_json(output / "result.json", result)
        return result

    try:
        case = _read_json(str(case_file))
        contract = case.get("output_contract", {})
        if values_path:
            raw_values = _read_json(values_path)
            output_values = raw_values.get("output_values", raw_values)
        publish("partial")
        if not task_file.is_file():
            raise FileNotFoundError(str(task_file))
        task_text = task_file.read_text(encoding="utf-8")
        deck = _deck_root(_read_json(spec_path))
        changes.extend(deck.get("changes") or [])
        for path in (case_file, task_file, Path(spec_path).resolve()):
            sources.append(_file_record(path))
        known = {r["path"] for r in sources}
        candidates = [(deck.get("paper") or {}).get("source")]
        for slide in deck.get("slides") or []:
            candidates.extend(e.get("source") for e in slide.get("evidence") or [])
            candidates.extend(v.get("image") for v in slide.get("visuals") or [])
        for candidate in candidates:
            if not candidate:
                continue
            path = Path(str(candidate))
            if not path.is_absolute():
                path = case_file.parent / path
            if path.is_file() and str(path.resolve()) not in known:
                sources.append(_file_record(path))
                known.add(str(path.resolve()))
        validation = build_validate(deck)
        _atomic_json(output / "validation.json", validation)
        artifacts["validation"] = str((output / "validation.json").resolve())
        errors.extend(f"validation {c['name']}: {c['detail']}" for c in validation["checks"]
                      if not c["pass"] and c.get("severity") == "error")
        warnings.extend(f"validation {c['name']}: {c['detail']}" for c in validation["checks"]
                        if not c["pass"] and c.get("severity") == "warning")
        base = _starting_deck(case, deck, case_file, base_path)
        deck_path = output / "deck.pptx"
        if base:
            base_manifest = inspect_pptx(str(base))
            _atomic_json(output / "base_manifest.json", base_manifest)
            artifacts["base_manifest"] = str((output / "base_manifest.json").resolve())
            if edits_path:
                edits = _read_json(edits_path)
            else:
                raw_spec = _read_json(spec_path)
                edits = {"operations": raw_spec.get("edit_operations") or deck.get("edit_operations") or []}
            edits.setdefault("expected_sha256", base_manifest["sha256"])
            edits.setdefault("expected_template_hashes", base_manifest["template_hashes"])
            edit_report = edit_pptx(str(base), edits, str(deck_path))
            changes.extend(edit_report["changes"])
            diff = diff_decks(str(base), str(deck_path))
        else:
            if any(s.get("visuals") for s in deck.get("slides") or []) and not edits_path:
                raise ValueError("new deck with visuals requires --edits to insert the actual PNG/JPEG files")
            build_target = work / "deck_base.pptx" if edits_path else deck_path
            build_report = write_pptx(deck, str(build_target))
            changes.extend({"op": "create_slide", "slide": i, "reason": "new deck from supplied spec"}
                           for i in range(1, build_report["slides"] + 1))
            if edits_path:
                edit_report = edit_pptx(str(build_target), _read_json(edits_path), str(deck_path))
                changes.extend(edit_report["changes"])
                diff = diff_decks(str(build_target), str(deck_path))
                diff["mode"] = "build+edit"
            else:
                diff = {"schema_version": SCHEMA, "step": "diff", "mode": "new",
                        "slides_before": 0, "slides_after": build_report["slides"],
                        "changed_slides": [{"slide": i, "change": "created from spec"}
                                           for i in range(1, build_report["slides"] + 1)]}
        artifacts["deck"] = str(deck_path.resolve())
        manifest = inspect_pptx(str(deck_path))
        _atomic_json(output / "manifest.json", manifest)
        artifacts["manifest"] = str((output / "manifest.json").resolve())
        for index, slide in enumerate(deck.get("slides") or []):
            if index >= len(manifest["slides"]):
                errors.append(f"slide {index + 1}: spec has no corresponding PPTX slide")
                continue
            actual = manifest["slides"][index]
            expected_visuals = len(slide.get("visuals") or [])
            if len(actual["pictures"]) < expected_visuals:
                errors.append(f"slide {index + 1}: spec has {expected_visuals} visuals but PPTX has only {len(actual['pictures'])} pictures")
            if slide.get("title") and actual.get("title") != slide.get("title"):
                warnings.append(f"slide {index + 1}: PPTX title differs from deck_spec; update the final spec or explicit edits")
        _atomic_json(output / "diff.json", diff)
        artifacts["diff"] = str((output / "diff.json").resolve())
        _atomic_json(output / "mapping.json", build_map(deck))
        artifacts["mapping"] = str((output / "mapping.json").resolve())
        accessibility = audit_accessibility(str(deck_path))
        _atomic_json(output / "accessibility.json", accessibility)
        artifacts["accessibility"] = str((output / "accessibility.json").resolve())
        messages = [f"accessibility {e.get('code')}: slide {e.get('slide')}" for e in accessibility["errors"]]
        if strict_accessibility:
            errors.extend(messages)
        else:
            warnings.extend(messages + ["accessibility findings are advisory unless --strict-accessibility is set"])
        publish("partial")
        render = build_render(str(deck_path), str(output / "deck"))
        _atomic_json(output / "render.json", render)
        artifacts["render_report"] = str((output / "render.json").resolve())
        artifacts["pdf"] = str(Path(render["pdf"]).resolve())
        for index, png in enumerate(render["pngs"], 1):
            artifacts[f"preview_{index}"] = str(Path(png).resolve())
        warnings.append("PNG files are genuine renders; per-page human/agent visual review is still required for visual certification")
        run_report = {"schema_version": SCHEMA, "step": "case", "case_id": case.get("case_id"),
                      "mode": "edit" if base else "build", "task_sha256": hashlib.sha256(task_text.encode()).hexdigest(),
                      "validation_pass": validation["pass"], "accessibility_pass": accessibility["pass"],
                      "render_pass": render["pass"], "status": "partial", "errors": errors, "warnings": warnings}
        _atomic_json(output / "run_report.json", run_report)
        artifacts["run_report"] = str((output / "run_report.json").resolve())
        provisional = publish("partial")
        status = "success" if not errors and not provisional["missing_output_fields"] else "partial"
        run_report["status"] = status
        run_report["missing_output_fields"] = provisional["missing_output_fields"]
        _atomic_json(output / "run_report.json", run_report)
        return publish(status)
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        status = "partial" if artifacts.get("deck") else "failed"
        failure = {"schema_version": SCHEMA, "step": "case", "status": status,
                   "errors": errors, "completed_artifacts": artifacts}
        _atomic_json(output / "run_report.json", failure)
        artifacts["run_report"] = str((output / "run_report.json").resolve())
        return publish(status)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic academic-PPT generation/editing workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("build"); s.add_argument("deck"); s.add_argument("--out", default="deck.pptx")
    s = sub.add_parser("inspect"); s.add_argument("pptx"); s.add_argument("--out", default=None)
    s = sub.add_parser("edit"); s.add_argument("base"); s.add_argument("edits"); s.add_argument("--out", required=True)
    s = sub.add_parser("diff"); s.add_argument("before"); s.add_argument("after"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("pptx"); s.add_argument("--out-prefix", default="deck"); s.add_argument("--out", default=None)
    s = sub.add_parser("validate"); s.add_argument("deck"); s.add_argument("--out", default=None)
    s = sub.add_parser("map"); s.add_argument("deck"); s.add_argument("--out", default=None)
    s = sub.add_parser("audit"); s.add_argument("pptx"); s.add_argument("--out", default=None)
    s = sub.add_parser("case"); s.add_argument("--case", required=True); s.add_argument("--task", required=True)
    s.add_argument("--spec", required=True); s.add_argument("--out", required=True); s.add_argument("--work", default=None)
    s.add_argument("--base", default=None); s.add_argument("--edits", default=None); s.add_argument("--values", default=None)
    s.add_argument("--strict-accessibility", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "scaffold":
            result = build_scaffold(); payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "build":
            result = write_pptx(json.loads(Path(args.deck).read_text(encoding="utf-8")), args.out)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "inspect":
            result = inspect_pptx(args.pptx); payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "edit":
            result = edit_pptx(args.base, json.loads(Path(args.edits).read_text(encoding="utf-8")), args.out)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "diff":
            result = diff_decks(args.before, args.after); payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "render":
            result = build_render(args.pptx, args.out_prefix); payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "audit":
            result = audit_accessibility(args.pptx); payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "case":
            result = run_case(args.case, args.task, args.spec, args.out, work_dir=args.work,
                              base_path=args.base, edits_path=args.edits, values_path=args.values,
                              strict_accessibility=args.strict_accessibility)
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        elif args.cmd == "map":
            result = build_map(json.loads(Path(args.deck).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            result = build_validate(json.loads(Path(args.deck).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)); return 2
    out_path = getattr(args, "out", None)
    if out_path and args.cmd in ("scaffold", "inspect", "diff", "validate", "map", "audit", "render"):
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": out_path, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())