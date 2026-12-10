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
  validate deck.json -> validate.json (main line, evidence, visual binding, notes, limits)
  map      deck.json -> mapping.json  (slide -> source evidence mapping)

No third-party Python dependency: PPTX is read/patched/written with zipfile + ElementTree.
For an organizer-provided template or starting deck, `inspect` then `edit` the supplied deck;
master, layouts and theme are hashed before/after and must remain byte-identical. `build` is
only for cases without a supplied deck. The model supplies the paper main line, slide claims,
visual bindings, evidence and notes; these helpers enforce structure, preservation and export.

  scaffold/inspect/edit/diff/validate/map work without office tools; build needs only stdlib;
  render needs `soffice` (LibreOffice) and `pdftoppm` for the preview.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import posixpath
import re
import shutil
import subprocess
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

SCHEMA = "ppt-workbench/2.0"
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
    paras = [{"t": title, "sz": 2800, "bold": True}] + [{"t": b, "sz": 1800} for b in bullets]
    shapes = _sp(2, "Title", 838200, 365125, 10515600, 1325563, paras)
    if evidence:
        ev = "Evidence: " + "; ".join(evidence)
        shapes += _sp(3, "Evidence", 838200, 6000000, 10515600, 600000, [{"t": ev, "sz": 1100}], sz=1100)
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
    starting = (deck.get("constraints") or {}).get("starting_deck")
    if starting and str(starting).lower() not in ("null", "none", ""):
        raise ValueError("a starting deck/template is supplied: use `inspect` then `edit` to preserve its master")
    slides = deck.get("slides") or []
    n = len(slides)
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


def _shape_records(root: ET.Element) -> List[Dict[str, Any]]:
    records = []
    for shape in root.findall(f".//{{{NS_P}}}sp"):
        prop = shape.find(f".//{{{NS_P}}}cNvPr")
        ph = shape.find(f".//{{{NS_P}}}ph")
        texts = shape.findall(f".//{{{NS_A}}}t")
        records.append({"id": prop.get("id") if prop is not None else None,
                        "name": prop.get("name") if prop is not None else None,
                        "placeholder": ph.get("type", "body") if ph is not None else None,
                        "text": "".join(t.text or "" for t in texts)})
    return records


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
        records.append({"name": prop.get("name") if prop is not None else None,
                        "source": prop.get("descr") if prop is not None else None,
                        "relationship": rid, "target": rels.get(rid, {}).get("target")})
    return records


def _inspect_bytes(data: Dict[str, bytes]) -> Dict[str, Any]:
    slides = []
    for i, part in enumerate(_slide_parts(data), start=1):
        root = ET.fromstring(data[part])
        np = _notes_part(data, part)
        slides.append({"number": i, "part": part, "shapes": _shape_records(root),
                       "pictures": _picture_records(data, part, root),
                       "notes_part": np, "speaker_notes": _notes_text(data, np)})
    return {"schema_version": SCHEMA, "step": "inspect", "slide_count": len(slides),
            "slides": slides, "template_hashes": _template_hashes(data),
            "package_part_count": len(data)}


def inspect_pptx(path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(path) as z:
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    return _inspect_bytes(data)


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
    safe_source = escape(op.get("source", ""), {'"': "&quot;"})
    pic = ET.fromstring(f"""<p:pic xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">
<p:nvPicPr><p:cNvPr id="{pic_id}" name="{safe_name}" descr="{safe_source}"/>
<p:cNvPicPr/><p:nvPr/></p:nvPicPr>
<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>
<p:spPr><a:xfrm><a:off x="{left}" y="{top}"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>""")
    tree.append(pic)
    data[slide_part] = _xml_bytes(root)
    _ensure_content_default(data, ext, IMAGE_EXTS[ext])
    return media


def edit_pptx(base_path: str, edits: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(base_path) as z:
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    before_hashes = _template_hashes(data)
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
        if kind == "replace_text":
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
            changes.append({"op": kind, "slide": number, "media": media, "source": op.get("source")})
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
                "title": "<one claim per slide>",
                "bullets": ["<supporting point>"],
                "evidence": [{"type": "figure|table|section|page|equation|data", "ref": "<Fig 3A>", "source": "<paper page/para>"}],
                "visuals": [{"kind": "original|redraw|schematic|table", "ref": "<Fig 3A>",
                             "source": "<paper page/figure>", "data_source": "<required for redraw>",
                             "image": "<actual rendered PNG/JPEG at runtime>", "caption": "<verbatim caption>",
                             "unit": "<verbatim unit or null>"}],
                "speaker_notes": "<transition + emphasis + backup evidence, not a repeat of bullets>",
            }],
            "changes": [{"version": "v2", "slide": "<id>", "reason": "<instruction/source>",
                         "before": "<old>", "after": "<new>"}],
        },
        "edit_operations": [
            {"op": "replace_text", "slide": 1, "shape": "<optional shape name/id>", "old": "<verbatim>", "new": "<new>"},
            {"op": "set_notes", "slide": 1, "text": "<new speaker notes>"},
            {"op": "insert_image", "slide": 2, "path": "/app/work/fig3.png", "source": "paper Fig 3A p8",
             "left": 1.0, "top": 1.5, "width": 5.0, "height": 3.0}
        ],
        "rules": [
            "main line matches the paper's contribution (not paragraph-by-paragraph copying)",
            "one claim per slide; bullets are short supporting phrases",
            "every slide carries figure/table/section/data evidence; numbers and units copied verbatim",
            "original figures are cited, redraws bind to data, schematics are never presented as measured data",
            "speaker notes add transition/emphasis/backup, never just repeat the slide text",
            "when a starting deck/template exists, inspect then locally edit it; never rebuild or alter its master",
            "record per-slide diffs and keep rendered PDF/PNG previews for each delivered version",
        ],
    }


def build_map(deck: Dict[str, Any]) -> Dict[str, Any]:
    return {"schema_version": SCHEMA, "step": "map", "version": deck.get("version"), "slides": [
        {"id": s.get("id"), "title": s.get("title"), "section": s.get("section"),
         "evidence": s.get("evidence") or [], "visuals": s.get("visuals") or []}
        for s in deck.get("slides") or []]}


def build_validate(deck: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    slides = deck.get("slides") or []
    sections = [s.get("section") for s in slides]
    core = [x for x in ("question", "method", "result", "conclusion") if x not in sections]
    checks.append({"name": "narrative_coverage", "pass": not core,
                   "detail": f"{len(slides)} slides; sections {sorted({str(x) for x in sections})}", "missing": core})
    max_slides = (deck.get("constraints") or {}).get("max_slides")
    over = len(slides) > max_slides if isinstance(max_slides, int) and max_slides > 0 else False
    checks.append({"name": "slide_count", "pass": not over,
                   "detail": f"{len(slides)} slides vs max {max_slides}"})
    bad_ev = []
    for s in slides:
        evidence = s.get("evidence") or []
        if not evidence:
            bad_ev.append(f"{s.get('id')}: none")
        elif any(e.get("type") not in EVIDENCE_TYPES or not e.get("ref") or not e.get("source") for e in evidence):
            bad_ev.append(f"{s.get('id')}: incomplete type/ref/source")
    checks.append({"name": "evidence_mapping", "pass": not bad_ev,
                   "detail": f"{len(bad_ev)} slides with absent/incomplete evidence", "missing": bad_ev[:20]})
    bad_notes = [s.get("id") for s in slides if not (s.get("speaker_notes") or "").strip()]
    checks.append({"name": "speaker_notes", "pass": not bad_notes,
                   "detail": f"{len(bad_notes)} slides without speaker notes", "missing": bad_notes[:20]})
    duplicate_notes = []
    for s in slides:
        page = " ".join([s.get("title", "")] + (s.get("bullets") or []))
        notes = (s.get("speaker_notes") or "").strip()
        if notes and notes == page.strip():
            duplicate_notes.append(s.get("id"))
    checks.append({"name": "notes_not_duplicate", "pass": not duplicate_notes,
                   "detail": f"{len(duplicate_notes)} notes exactly repeat page text", "missing": duplicate_notes[:20]})
    bad_visuals = []
    for s in slides:
        for v in s.get("visuals") or []:
            label = f"{s.get('id')}:{v.get('ref')}"
            if v.get("kind") not in VISUAL_KINDS or not v.get("ref") or not v.get("source") or not v.get("image"):
                bad_visuals.append(label + " incomplete kind/ref/source/image")
            elif v.get("kind") == "redraw" and not v.get("data_source"):
                bad_visuals.append(label + " redraw without data_source")
    checks.append({"name": "visual_binding", "pass": not bad_visuals,
                   "detail": f"{sum(len(s.get('visuals') or []) for s in slides)} visuals; {len(bad_visuals)} invalid",
                   "missing": bad_visuals[:20]})
    crowded = [s.get("id") for s in slides
               if len(s.get("bullets") or []) > 6 or any(len(str(b)) > 120 for b in s.get("bullets") or [])]
    checks.append({"name": "readability", "pass": not crowded,
                   "detail": f"{len(crowded)} slides exceed 6 bullets or 120 chars/bullet", "missing": crowded[:20]})
    changes = deck.get("changes") or []
    bad_changes = [str(c.get("version")) for c in changes if not c.get("slide") or not c.get("reason")]
    checks.append({"name": "change_log", "pass": not bad_changes,
                   "detail": f"{len(changes)} changes; {len(bad_changes)} missing slide/reason", "missing": bad_changes[:20]})
    hard_names = {"narrative_coverage", "evidence_mapping", "speaker_notes", "notes_not_duplicate", "visual_binding"}
    hard = [c for c in checks if c["name"] in hard_names]
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in hard), "checks": checks}


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #

def build_render(pptx_path: str, out_prefix: str) -> Dict[str, Any]:
    if not Path(pptx_path).is_file():
        raise FileNotFoundError(pptx_path)
    try:
        with zipfile.ZipFile(pptx_path) as z:
            names = set(z.namelist())
            if PRESENTATION_PART not in names or not any(n.startswith("ppt/slides/slide") and n.endswith(".xml") for n in names):
                raise ValueError("input is not a PPTX presentation package")
            if z.testzip() is not None:
                raise ValueError("PPTX zip integrity check failed")
    except zipfile.BadZipFile as exc:
        raise ValueError("input is not a valid PPTX zip package") from exc
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice (soffice) not found; cannot render preview")
    out_dir = str(Path(out_prefix).parent) or "."
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    pdf_path = Path(out_prefix).with_suffix(".pdf")
    proc = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", out_dir, str(pptx_path)],
                          capture_output=True, timeout=180)
    # LibreOffice names output after the source basename; move to the requested prefix if needed
    default_pdf = Path(out_dir) / (Path(pptx_path).stem + ".pdf")
    if default_pdf.exists() and default_pdf != pdf_path:
        default_pdf.replace(pdf_path)
    if proc.returncode != 0 or not pdf_path.is_file() or pdf_path.stat().st_size == 0:
        detail = (proc.stdout + proc.stderr).decode("utf-8", errors="replace")[-500:]
        raise RuntimeError(f"LibreOffice did not produce a readable PDF preview; {detail}")
    pdftoppm = shutil.which("pdftoppm")
    png_prefix = out_prefix
    if pdftoppm:
        subprocess.run([pdftoppm, "-png", "-r", "150", str(pdf_path), png_prefix], check=True, capture_output=True, timeout=180)
    return {"schema_version": SCHEMA, "step": "render", "pdf": str(pdf_path),
            "pdf_bytes": pdf_path.stat().st_size, "png_prefix": png_prefix, "soffice": soffice}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic academic-PPT generation/editing workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("build"); s.add_argument("deck"); s.add_argument("--out", default="deck.pptx")
    s = sub.add_parser("inspect"); s.add_argument("pptx"); s.add_argument("--out", default=None)
    s = sub.add_parser("edit"); s.add_argument("base"); s.add_argument("edits"); s.add_argument("--out", required=True)
    s = sub.add_parser("diff"); s.add_argument("before"); s.add_argument("after"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("pptx"); s.add_argument("--out-prefix", default="deck")
    s = sub.add_parser("validate"); s.add_argument("deck"); s.add_argument("--out", default=None)
    s = sub.add_parser("map"); s.add_argument("deck"); s.add_argument("--out", default=None)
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
        elif args.cmd == "map":
            result = build_map(json.loads(Path(args.deck).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
        else:
            result = build_validate(json.loads(Path(args.deck).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)); return 2
    out_path = getattr(args, "out", None)
    if out_path and args.cmd in ("scaffold", "inspect", "diff", "validate", "map"):
        Path(out_path).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": out_path, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())