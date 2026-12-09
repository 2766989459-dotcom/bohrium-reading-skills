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
  finalize --case case.json --deck deck.pptx --spec deck.json --out-dir /app/output
           [--template template.pptx] [--base starting.pptx] [--review visual_review.json]
           [--instantiation instantiation.json] [--require-review]
                                      (complete records + fresh PDF/PNG + result.json)

No third-party Python dependency: PPTX is read/patched/written with zipfile + ElementTree.
For an organizer-provided starting deck, `inspect` then `edit` the supplied deck. For template-only
input, use sibling `template_workbench.py instantiate`; it clones real layout placeholders and links
new slides to those layouts. Master, layouts and theme must remain byte-identical. `build` is only
for cases without a supplied deck/template. The model supplies the paper main line, slide claims,
visual bindings, evidence, notes and alt text; helpers enforce structure and export. Optional
visual review is recorded explicitly and only gates success when `--require-review` is requested.

  scaffold/inspect/edit/diff/validate/map work without office tools; build needs only stdlib;
  render needs `soffice` (LibreOffice) and `pdftoppm` for the preview.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from xml.sax.saxutils import escape

SCHEMA = "ppt-workbench/3.0"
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
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def _file_sha256(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_json(path: str, value: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)


def _write_package(data: Dict[str, bytes], out_path: str) -> None:
    """Write and verify a complete package before replacing any prior output."""
    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(prefix=target.name + ".", suffix=".tmp", dir=target.parent, delete=False)
    temporary = Path(handle.name)
    handle.close()
    try:
        with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, blob in sorted(data.items()):
                info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o600 << 16
                archive.writestr(info, blob)
        with zipfile.ZipFile(temporary) as archive:
            bad = archive.testzip()
            if bad:
                raise ValueError(f"corrupt output part {bad}")
            check = {name: archive.read(name) for name in archive.namelist() if not name.endswith("/")}
        _slide_parts(check)  # also validates presentation relationships and non-empty slide list
        temporary.replace(target)
    finally:
        if temporary.exists():
            temporary.unlink()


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


def _slide_parts(data: Dict[str, bytes], allow_empty: bool = False) -> List[str]:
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
    if not parts and not allow_empty:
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
                        "placeholder_index": ph.get("idx") if ph is not None else None,
                        "text": "".join(t.text or "" for t in texts),
                        "paragraphs": ["".join(t.text or "" for t in p.findall(f".//{{{NS_A}}}t"))
                                       for p in shape.findall(f".//{{{NS_A}}}p")]})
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
            chunks.append("\n".join(rec.get("paragraphs") or [rec["text"]]))
    return "\n".join(chunks)


def _picture_records(data: Dict[str, bytes], slide_part: str, root: ET.Element) -> List[Dict[str, Any]]:
    rels = _read_rels(data, slide_part)
    records = []
    for pic in root.findall(f".//{{{NS_P}}}pic"):
        prop = pic.find(f".//{{{NS_P}}}cNvPr")
        blip = pic.find(f".//{{{NS_A}}}blip")
        rid = blip.get(f"{{{NS_R}}}embed", "") if blip is not None else ""
        target = rels.get(rid, {}).get("target")
        blob = data.get(target) if target else None
        records.append({"name": prop.get("name") if prop is not None else None,
                        "source": (prop.get("title") or prop.get("descr")) if prop is not None else None,
                        "alt_text": prop.get("descr") if prop is not None else None,
                        "relationship": rid, "target": target,
                        "source_present": blob is not None,
                        "source_bytes": len(blob) if blob is not None else None,
                        "source_sha256": hashlib.sha256(blob).hexdigest() if blob is not None else None})
    return records


def _inspect_bytes(data: Dict[str, bytes]) -> Dict[str, Any]:
    slides = []
    pres = ET.fromstring(data[PRESENTATION_PART])
    size = pres.find(f"{{{NS_P}}}sldSz")
    slide_size = [int(size.get("cx", EMU_W)), int(size.get("cy", EMU_H))] if size is not None else [EMU_W, EMU_H]
    for i, part in enumerate(_slide_parts(data, allow_empty=True), start=1):
        root = ET.fromstring(data[part])
        np = _notes_part(data, part)
        rels = _read_rels(data, part)
        layout = next((r["target"] for r in rels.values() if r["type"].endswith("/slideLayout")), None)
        slides.append({"number": i, "part": part, "layout": layout, "shapes": _shape_records(root),
                       "pictures": _picture_records(data, part, root),
                       "notes_part": np, "speaker_notes": _notes_text(data, np)})
    return {"schema_version": SCHEMA, "step": "inspect", "slide_count": len(slides),
            "slide_size_emu": slide_size, "slides": slides, "template_hashes": _template_hashes(data),
            "package_part_count": len(data)}


def inspect_pptx(path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("PPTX zip integrity check failed")
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    result = _inspect_bytes(data)
    result["deck_sha256"] = _file_sha256(path)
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
    """Replace text as real paragraphs while retaining the first paragraph's style."""
    tx_body = shape.find(f"{{{NS_P}}}txBody")
    if tx_body is None:
        raise ValueError("shape has no text body")
    old_paras = tx_body.findall(f"{{{NS_A}}}p")
    prototype = old_paras[0] if old_paras else None
    ppr = copy.deepcopy(prototype.find(f"{{{NS_A}}}pPr")) if prototype is not None else None
    rpr = copy.deepcopy(prototype.find(f"./{{{NS_A}}}r/{{{NS_A}}}rPr")) if prototype is not None else None
    endpr = copy.deepcopy(prototype.find(f"{{{NS_A}}}endParaRPr")) if prototype is not None else None
    for para in old_paras:
        tx_body.remove(para)
    lines = str(text).split("\n")
    for line in lines:
        para = ET.Element(f"{{{NS_A}}}p")
        if ppr is not None:
            para.append(copy.deepcopy(ppr))
        run = ET.SubElement(para, f"{{{NS_A}}}r")
        if rpr is not None:
            run.append(copy.deepcopy(rpr))
        node = ET.SubElement(run, f"{{{NS_A}}}t")
        if line[:1].isspace() or line[-1:].isspace():
            node.set(XML_SPACE, "preserve")
        node.text = line
        if endpr is not None:
            para.append(copy.deepcopy(endpr))
        tx_body.append(para)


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


def _source_image_size(blob: bytes, ext: str) -> Tuple[int, int]:
    if ext == "png" and blob[:8] == b"\x89PNG\r\n\x1a\n" and len(blob) >= 24:
        width, height = int.from_bytes(blob[16:20], "big"), int.from_bytes(blob[20:24], "big")
        if width > 0 and height > 0:
            return width, height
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


def _insert_image(data: Dict[str, bytes], slide_part: str, op: Dict[str, Any]) -> Dict[str, Any]:
    path = Path(op.get("path", ""))
    ext = path.suffix.lower().lstrip(".")
    if ext not in IMAGE_EXTS:
        raise ValueError("insert_image requires an actual PNG/JPEG file; render PDF/SVG first")
    if not path.is_file():
        raise FileNotFoundError(str(path))
    if not str(op.get("source", "")).strip():
        raise ValueError("insert_image requires non-empty provenance `source`")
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
    if left < 0 or top < 0 or width <= 0 or height <= 0:
        raise ValueError("image geometry must have non-negative position and positive inches")
    pres = ET.fromstring(data[PRESENTATION_PART])
    size = pres.find(f"{{{NS_P}}}sldSz")
    if size is not None:
        cx, cy = int(size.get("cx", EMU_W)), int(size.get("cy", EMU_H))
        if left + width > cx or top + height > cy:
            raise ValueError("image geometry exceeds slide bounds; resize or reposition before export")
    iw, ih = _source_image_size(image, ext)
    fit = op.get("fit", "contain")
    if fit not in ("contain", "stretch"):
        raise ValueError("image fit must be `contain` (default) or explicit `stretch`")
    requested_box = {"x": left, "y": top, "cx": width, "cy": height}
    actual_box = dict(requested_box)
    if fit == "contain":
        scale = min(width / iw, height / ih)
        actual_width, actual_height = max(1, int(iw * scale)), max(1, int(ih * scale))
        actual_box = {"x": left + (width - actual_width) // 2,
                      "y": top + (height - actual_height) // 2,
                      "cx": actual_width, "cy": actual_height}
    safe_name = escape(op.get("name", path.name), {'"': "&quot;"})
    safe_source = escape(op.get("source", ""), {'"': "&quot;"})
    decorative = bool(op.get("decorative", False))
    alt_text = "" if decorative else str(op.get("alt_text") or op.get("caption") or op.get("ref") or op.get("source") or path.stem).strip()
    safe_alt = escape(alt_text, {'"': "&quot;"})
    decorative_xml = ('<a:extLst><a:ext uri="{C183D7F6-B498-43B3-948B-1728B52AA6E4}">'
                      '<adec:decorative xmlns:adec="http://schemas.microsoft.com/office/drawing/2017/decorative" val="1"/>'
                      '</a:ext></a:extLst>') if decorative else ""
    pic = ET.fromstring(f"""<p:pic xmlns:p="{NS_P}" xmlns:a="{NS_A}" xmlns:r="{NS_R}">
<p:nvPicPr><p:cNvPr id="{pic_id}" name="{safe_name}" descr="{safe_alt}" title="{safe_source}">{decorative_xml}</p:cNvPr>
<p:cNvPicPr/><p:nvPr/></p:nvPicPr>
<p:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></p:blipFill>
<p:spPr><a:xfrm><a:off x="{actual_box['x']}" y="{actual_box['y']}"/><a:ext cx="{actual_box['cx']}" cy="{actual_box['cy']}"/></a:xfrm>
<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>""")
    tree.append(pic)
    data[slide_part] = _xml_bytes(root)
    _ensure_content_default(data, ext, IMAGE_EXTS[ext])
    return {"media": media, "source_pixels": [iw, ih], "fit": fit,
            "requested_box_emu": requested_box, "actual_box_emu": actual_box,
            "source_sha256": hashlib.sha256(image).hexdigest(),
            "alt_text": alt_text or None, "decorative": decorative}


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
            inserted = _insert_image(data, part, op)
            changes.append({"op": kind, "slide": number, "source": op.get("source"), **inserted})
        elif kind == "set_alt_text":
            root = ET.fromstring(data[part])
            wanted = op.get("target") or op.get("picture") or op.get("shape")
            matches = []
            for element in root.findall(f".//{{{NS_P}}}spTree/*"):
                prop = element.find(f".//{{{NS_P}}}cNvPr")
                if prop is not None and wanted in (prop.get("name"), prop.get("id")):
                    matches.append((element, prop))
            if len(matches) != 1:
                raise ValueError(f"slide {number}: expected one object for set_alt_text, found {len(matches)}")
            element, prop = matches[0]
            text = str(op.get("alt_text") or op.get("text") or "").strip()
            if not text:
                raise ValueError("set_alt_text requires non-empty alt_text; decorative objects must be marked in OOXML instead")
            prop.set("descr", text)
            data[part] = _xml_bytes(root)
            changes.append({"op": kind, "slide": number, "target": wanted, "alt_text": text})
        elif kind == "set_reading_order":
            root = ET.fromstring(data[part])
            tree = root.find(f".//{{{NS_P}}}spTree")
            if tree is None:
                raise ValueError("slide has no shape tree")
            content_tags = {"sp", "pic", "graphicFrame", "grpSp", "cxnSp"}
            content = [x for x in list(tree) if x.tag.rsplit("}", 1)[-1] in content_tags]
            by_key = {}
            for element in content:
                prop = element.find(f".//{{{NS_P}}}cNvPr")
                if prop is not None:
                    by_key[prop.get("name")] = element
                    by_key[prop.get("id")] = element
            order = op.get("order") or []
            if len(order) != len(content) or any(key not in by_key for key in order) or len({id(by_key[key]) for key in order if key in by_key}) != len(content):
                raise ValueError(f"slide {number}: reading order must name every slide object exactly once by name/id")
            for element in content:
                tree.remove(element)
            for key in order:
                tree.append(by_key[key])
            data[part] = _xml_bytes(root)
            changes.append({"op": kind, "slide": number, "order": order,
                            "rule": "spTree document order; visual z-order may also change"})
        else:
            raise ValueError(f"unsupported edit operation {kind}")
    after_hashes = _template_hashes(data)
    if before_hashes != after_hashes:
        raise AssertionError("master/layout/theme changed during local edit")
    if len(_slide_parts(data)) != len(slide_parts):
        raise AssertionError("local edit changed slide count")
    _write_package(data, out_path)
    return {"schema_version": SCHEMA, "step": "edit", "out": out_path,
            "slide_count": len(slide_parts), "template_preserved": True,
            "output_sha256": _file_sha256(out_path), "template_hashes": after_hashes, "changes": changes}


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
                            "template": "<provided template pptx or null>",
                            "starting_deck": "<provided starting pptx or null>", "language": "<zh|en>"},
            "slides": [{
                "id": "<unique>", "section": "title|outline|question|method|result|conclusion|limitation",
                "layout": "<exact template layout name or part; layout_index is 1-based alternative>",
                "title": "<one claim per slide>",
                "bullets": ["<supporting point>"],
                "evidence": [{"type": "figure|table|section|page|equation|data", "ref": "<Fig 3A>", "source": "<paper page/para>"}],
                "visuals": [{"kind": "original|redraw|schematic|table", "ref": "<Fig 3A>",
                             "source": "<paper page/figure>", "data_source": "<required for redraw>",
                             "image": "<actual rendered PNG/JPEG at runtime>", "caption": "<verbatim caption>",
                             "alt_text": "<concise purpose/meaning; defaults to caption/ref/source>",
                             "decorative": False, "unit": "<verbatim unit or null>"}],
                "speaker_notes": "<transition + emphasis + backup evidence, not a repeat of bullets>",
            }],
            "changes": [{"version": "v2", "slide": "<id>", "reason": "<instruction/source>",
                         "before": "<old>", "after": "<new>"}],
        },
        "edit_operations": [
            {"op": "replace_text", "slide": 1, "shape": "<optional shape name/id>", "old": "<verbatim>", "new": "<new>"},
            {"op": "set_notes", "slide": 1, "text": "<new speaker notes>"},
            {"op": "insert_image", "slide": 2, "path": "/app/work/fig3.png", "source": "paper Fig 3A p8",
             "left": 1.0, "top": 1.5, "width": 5.0, "height": 3.0, "fit": "contain"}
        ],
        "rules": [
            "main line matches the paper's contribution (not paragraph-by-paragraph copying)",
            "one claim per slide; bullets are short supporting phrases",
            "every slide carries figure/table/section/data evidence; numbers and units copied verbatim",
            "original figures are cited, redraws bind to data, schematics are never presented as measured data",
            "speaker notes add transition/emphasis/backup, never just repeat the slide text",
            "with a starting deck, inspect then locally edit it; with template only, instantiate its actual layouts; never rebuild or alter its master",
            "images use proportional contain fitting by default; stretching requires an explicit operation and remains auditable",
            "informative visuals get concise alt_text; only genuinely non-informative visuals are decorative",
            "finalize emits every output_contract field; fresh PDF/PNG and core checks gate success, while optional visual review and accessibility findings remain explicit warnings by default",
            "record per-slide diffs and keep rendered PDF/PNG previews for each delivered version",
        ],
    }


def build_map(deck: Dict[str, Any]) -> Dict[str, Any]:
    return {"schema_version": SCHEMA, "step": "map", "version": deck.get("version"), "slides": [
        {"id": s.get("id"), "title": s.get("title"), "section": s.get("section"),
         "layout": s.get("layout") or s.get("layout_index"), "speaker_notes": s.get("speaker_notes") or "",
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
    exact_slides = next(((deck.get("constraints") or {}).get(key) for key in ("slide_count", "exact_slides", "target_slides")
                         if isinstance((deck.get("constraints") or {}).get(key), int)), None)
    over = len(slides) > max_slides if isinstance(max_slides, int) and max_slides > 0 else False
    wrong_exact = exact_slides is not None and len(slides) != exact_slides
    checks.append({"name": "slide_count", "pass": not (over or wrong_exact),
                   "detail": f"{len(slides)} slides; max {max_slides}; exact {exact_slides}"})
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
        normalize = lambda value: re.sub(r"\W+", "", value).lower()
        if notes and (normalize(notes) == normalize(page) or len(notes) < 20):
            duplicate_notes.append(s.get("id"))
    checks.append({"name": "notes_not_duplicate", "pass": not duplicate_notes,
                   "detail": f"{len(duplicate_notes)} notes repeat page text or contain <20 characters", "missing": duplicate_notes[:20]})
    bad_visuals = []
    for s in slides:
        for v in s.get("visuals") or []:
            label = f"{s.get('id')}:{v.get('ref')}"
            if v.get("kind") not in VISUAL_KINDS or not v.get("ref") or not v.get("source") or not v.get("image"):
                bad_visuals.append(label + " incomplete kind/ref/source/image")
            elif not Path(str(v.get("image"))).is_file():
                bad_visuals.append(label + " image file does not exist")
            elif v.get("kind") in ("original", "redraw") and not v.get("caption"):
                bad_visuals.append(label + " original/redraw without verbatim caption")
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
    hard_names = {"narrative_coverage", "slide_count", "evidence_mapping", "speaker_notes", "notes_not_duplicate", "visual_binding"}
    hard = [c for c in checks if c["name"] in hard_names]
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in hard), "checks": checks}


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #

class RenderFailure(RuntimeError):
    def __init__(self, message: str, stage: str, commands: Dict[str, Any]):
        super().__init__(message)
        self.report = {"ok": False, "stage": stage, "error": message, "commands": commands}


def _command_text(proc: subprocess.CompletedProcess) -> Dict[str, Any]:
    return {"returncode": proc.returncode,
            "stdout": proc.stdout.decode("utf-8", errors="replace")[-2000:],
            "stderr": proc.stderr.decode("utf-8", errors="replace")[-2000:]}


def _pdf_page_count(pdf_path: Path) -> int:
    pdfinfo = shutil.which("pdfinfo")
    if pdfinfo:
        proc = subprocess.run([pdfinfo, str(pdf_path)], capture_output=True, timeout=30)
        match = re.search(rb"^Pages:\s+(\d+)", proc.stdout, re.MULTILINE)
        if proc.returncode == 0 and match:
            return int(match.group(1))
    blob = pdf_path.read_bytes()
    count = len(re.findall(rb"/Type\s*/Page(?!s)\b", blob))
    if count < 1:
        raise RuntimeError("cannot verify PDF page count")
    return count


def build_render(pptx_path: str, out_prefix: str) -> Dict[str, Any]:
    """Export to fresh paths; stale output can never satisfy the preview contract."""
    source = Path(pptx_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(str(source))
    try:
        with zipfile.ZipFile(source) as archive:
            if archive.testzip() is not None:
                raise ValueError("PPTX zip integrity check failed")
            data = {n: archive.read(n) for n in archive.namelist() if not n.endswith("/")}
        slide_count = len(_slide_parts(data))
    except zipfile.BadZipFile as exc:
        raise ValueError("input is not a valid PPTX zip package") from exc
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    pdftoppm = shutil.which("pdftoppm")
    if not soffice:
        raise RuntimeError("LibreOffice (soffice/libreoffice) not found; PDF/PNG preview was not generated")
    if not pdftoppm:
        raise RuntimeError("pdftoppm not found; PNG preview was not generated")
    prefix = Path(out_prefix).resolve()
    prefix.parent.mkdir(parents=True, exist_ok=True)
    pdf_path = prefix.with_suffix(".pdf")
    commands: Dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="ppt-render-") as temporary:
        temp = Path(temporary)
        export_dir, profile_dir, png_dir = temp / "export", temp / "profile", temp / "png"
        export_dir.mkdir(); png_dir.mkdir()
        command = [soffice, "--headless", f"-env:UserInstallation={profile_dir.as_uri()}",
                   "--convert-to", "pdf", "--outdir", str(export_dir), str(source)]
        try:
            proc = subprocess.run(command, capture_output=True, timeout=180)
        except subprocess.TimeoutExpired as exc:
            commands["libreoffice"] = {"argv": command, "timeout_seconds": 180}
            raise RenderFailure("LibreOffice PDF export timed out after 180 seconds", "libreoffice", commands) from exc
        commands["libreoffice"] = {"argv": command, **_command_text(proc)}
        produced = export_dir / (source.stem + ".pdf")
        if proc.returncode != 0 or not produced.is_file() or produced.stat().st_size < 5:
            raise RenderFailure("LibreOffice did not produce a fresh PDF", "libreoffice", commands)
        if produced.read_bytes()[:5] != b"%PDF-":
            raise RenderFailure("LibreOffice output is not a PDF file", "pdf_validation", commands)
        try:
            page_count = _pdf_page_count(produced)
        except Exception as exc:
            raise RenderFailure(f"PDF page validation failed: {exc}", "pdf_validation", commands) from exc
        if page_count != slide_count:
            raise RenderFailure(f"PDF page count {page_count} differs from PPTX slide count {slide_count}", "pdf_validation", commands)
        command = [pdftoppm, "-png", "-r", "150", str(produced), str(png_dir / "slide")]
        try:
            proc = subprocess.run(command, capture_output=True, timeout=180)
        except subprocess.TimeoutExpired as exc:
            commands["pdftoppm"] = {"argv": command, "timeout_seconds": 180}
            raise RenderFailure("pdftoppm PNG rendering timed out after 180 seconds", "pdftoppm", commands) from exc
        commands["pdftoppm"] = {"argv": command, **_command_text(proc)}
        rendered = sorted(png_dir.glob("slide-*.png"), key=lambda p: int(re.search(r"(\d+)$", p.stem).group(1)))
        if proc.returncode != 0 or len(rendered) != slide_count:
            raise RenderFailure(f"expected {slide_count} fresh PNG previews, found {len(rendered)}", "pdftoppm", commands)
        for image in rendered:
            blob = image.read_bytes()
            if blob[:8] != b"\x89PNG\r\n\x1a\n" or len(blob) < 24:
                raise RenderFailure(f"invalid PNG preview {image.name}", "png_validation", commands)
            if int.from_bytes(blob[16:20], "big") < 1 or int.from_bytes(blob[20:24], "big") < 1:
                raise RenderFailure(f"empty PNG dimensions in {image.name}", "png_validation", commands)
        # Replace only this command's own versioned preview family.
        for old in prefix.parent.glob(prefix.name + "-*.png"):
            if re.fullmatch(re.escape(prefix.name) + r"-\d+\.png", old.name):
                old.unlink()
        temporary_pdf = pdf_path.with_name(pdf_path.name + ".tmp")
        shutil.copyfile(produced, temporary_pdf)
        temporary_pdf.replace(pdf_path)
        png_paths = []
        for index, image in enumerate(rendered, start=1):
            target = prefix.parent / f"{prefix.name}-{index}.png"
            temporary_png = target.with_name(target.name + ".tmp")
            shutil.copyfile(image, temporary_png)
            temporary_png.replace(target)
            png_paths.append(str(target))
    fonts = None
    pdffonts = shutil.which("pdffonts")
    if pdffonts:
        proc = subprocess.run([pdffonts, str(pdf_path)], capture_output=True, timeout=30)
        fonts = _command_text(proc)
    return {"schema_version": SCHEMA, "step": "render", "ok": True,
            "pptx": str(source), "pptx_sha256": _file_sha256(str(source)),
            "pdf": str(pdf_path), "pdf_bytes": pdf_path.stat().st_size,
            "pdf_sha256": _file_sha256(str(pdf_path)), "pdf_pages": page_count,
            "slide_count": slide_count, "pngs": png_paths, "soffice": soffice,
            "pdftoppm": pdftoppm, "commands": commands, "pdf_fonts": fonts,
            "note": "fresh PDF/PNG generation is verified; visual and scientific review remain separate"}


# --------------------------------------------------------------------------- #
# one-command delivery / output_contract
# --------------------------------------------------------------------------- #

def _contract_fields(case: Dict[str, Any]) -> List[str]:
    contract = case.get("output_contract") or []
    if isinstance(contract, list):
        return [str(x) for x in contract]
    if isinstance(contract, dict):
        fields = contract.get("fields")
        return [str(x) for x in fields] if isinstance(fields, list) else [str(x) for x in contract]
    raise ValueError("case.output_contract must be a list or object")


def _review_previews(review: Optional[Dict[str, Any]], pngs: List[str], slide_count: int,
                     deck_sha256: str) -> Tuple[bool, List[str]]:
    if review is None:
        return False, ["visual review not provided; human visual certification is not claimed (use --require-review to gate on it)"]
    rows = review.get("slides")
    problems = []
    if review.get("deck_sha256") != deck_sha256:
        problems.append("visual review deck_sha256 is missing or does not match the current PPTX")
    if not isinstance(rows, list) or len(rows) != slide_count:
        return False, [f"visual review must contain exactly {slide_count} slide records"]
    by_number = {row.get("slide"): row for row in rows if isinstance(row, dict)}
    for index, png in enumerate(pngs, start=1):
        row = by_number.get(index)
        if row is None:
            problems.append(f"slide {index}: visual review record missing")
            continue
        reviewed_path = row.get("png")
        if not reviewed_path or Path(str(reviewed_path)).resolve() != Path(png).resolve():
            problems.append(f"slide {index}: review PNG is missing or does not match current render")
        if row.get("pass") is not True:
            problems.append(f"slide {index}: visual review not passed: {row.get('issues') or 'no issue detail'}")
    return not problems, problems


def _spec_alignment(spec: Dict[str, Any], manifest: Dict[str, Any]) -> List[str]:
    problems = []
    specs = spec.get("slides") or []
    actual = manifest.get("slides") or []
    if len(specs) != len(actual):
        return [f"spec/PPTX slide count differs: {len(specs)} vs {len(actual)}"]
    compact = lambda value: re.sub(r"\s+", "", str(value))
    for index, (wanted, slide) in enumerate(zip(specs, actual), start=1):
        texts = [shape.get("text", "") for shape in slide.get("shapes", [])]
        for role, values in (("title", [wanted.get("title")] if wanted.get("title") else []),
                             ("bullet", wanted.get("bullets") or [])):
            for value in values:
                if not any(compact(value) in compact(text) for text in texts):
                    problems.append(f"slide {index}: {role} not found in PPTX: {str(value)[:80]}")
        wanted_notes = re.sub(r"\s+", " ", wanted.get("speaker_notes") or "").strip()
        actual_notes = re.sub(r"\s+", " ", slide.get("speaker_notes") or "").strip()
        if wanted_notes != actual_notes:
            problems.append(f"slide {index}: speaker notes differ between spec and PPTX")
        pictures = slide.get("pictures") or []
        for visual in wanted.get("visuals") or []:
            if not any(p.get("source") == visual.get("source") for p in pictures):
                problems.append(f"slide {index}: visual provenance not found in PPTX: {visual.get('source')}")
    return problems


def finalize_delivery(case_path: str, deck_path: str, spec_path: str, out_dir: str,
                      template_path: Optional[str] = None, base_path: Optional[str] = None,
                      overrides_path: Optional[str] = None, review_path: Optional[str] = None,
                      render: bool = True, instantiation_path: Optional[str] = None,
                      require_review: bool = False) -> Dict[str, Any]:
    """Create all delivery records and always leave an honest result.json."""
    output = Path(out_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    result_path = output / "result.json"
    errors: List[str] = []
    warnings: List[str] = []
    try:
        case = json.loads(Path(case_path).read_text(encoding="utf-8"))
        fields = _contract_fields(case)
    except Exception as exc:
        case, fields = {}, []
        errors.append(f"case input failed: {type(exc).__name__}: {exc}")
    case_id = case.get("case_id")
    if case_id is None:
        errors.append("case_id is missing from case.json")
    result: Dict[str, Any] = {field: None for field in fields}
    result.update({"case_id": case_id, "status": "failed", "editable_source": None,
                   "export_artifact": None, "content_map": None,
                   "compliance_checks": {}, "exceptions": [], "warnings": [], "blocking_errors": [],
                   "delivery_complete": False, "sources": [], "uncertainty": [],
                   "changes": [], "previews": [], "artifacts": {}})

    def finish(status: str) -> Dict[str, Any]:
        if overrides_path:
            try:
                overrides = json.loads(Path(overrides_path).read_text(encoding="utf-8"))
                if not isinstance(overrides, dict):
                    raise ValueError("overrides must be a JSON object")
                protected = {"case_id", "status", "editable_source", "export_artifact",
                             "content_map", "compliance_checks", "exceptions"}
                for key, value in overrides.items():
                    if key not in protected:
                        result[key] = value
            except Exception as exc:
                errors.append(f"result overrides failed: {type(exc).__name__}: {exc}")
                status = "partial" if status == "success" else status
        for field in fields:
            if field not in result or result[field] is None:
                warnings.append(f"output_contract field `{field}` has no verified value")
                if field not in result:
                    result[field] = None
                status = "partial" if status == "success" else status
        result["case_id"] = case_id
        result["status"] = "failed" if errors and result.get("editable_source") is None else status
        result["exceptions"] = errors + warnings
        result["warnings"] = list(dict.fromkeys(warnings))
        result["blocking_errors"] = list(dict.fromkeys(errors))
        result["delivery_complete"] = result["status"] == "success"
        result["uncertainty"] = list(dict.fromkeys((result.get("uncertainty") or []) + warnings))
        result["artifacts"] = {**(result.get("artifacts") or {}), "result_json": str(result_path)}
        _write_json(str(result_path), result)
        return result

    # A readable editable deck is the minimum partial artifact.
    final_deck = output / "deck.pptx"
    try:
        source_deck = Path(deck_path).resolve()
        if not source_deck.is_file():
            raise FileNotFoundError(str(source_deck))
        if source_deck != final_deck:
            temporary = final_deck.with_name("deck.pptx.tmp")
            shutil.copyfile(source_deck, temporary)
            temporary.replace(final_deck)
        manifest = inspect_pptx(str(final_deck))
        _write_json(str(output / "manifest.json"), manifest)
        result["editable_source"] = str(final_deck)
        result["artifacts"]["manifest"] = str(output / "manifest.json")
        slide_count = manifest["slide_count"]
    except Exception as exc:
        errors.append(f"editable deck failed: {type(exc).__name__}: {exc}")
        return finish("failed")

    try:
        spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
        mapping = build_map(spec)
        validation = build_validate(spec)
        alignment = _spec_alignment(spec, manifest)
        validation["checks"].append({"name": "deck_spec_alignment", "pass": not alignment,
                                     "severity": "hard", "missing": alignment[:30]})
        validation["pass"] = validation["pass"] and not alignment
        _write_json(str(output / "mapping.json"), mapping)
        _write_json(str(output / "validation.json"), validation)
        result["content_map"] = mapping
        result["artifacts"].update({"content_map": str(output / "mapping.json"),
                                    "validation": str(output / "validation.json")})
        result["compliance_checks"]["content_validation_pass"] = validation["pass"]
        if not validation["pass"]:
            warnings.append("content/evidence/notes validation failed; see validation.json")
        sources = []
        paper = spec.get("paper") or {}
        if paper.get("source"):
            sources.append(f"paper: {paper['source']}")
        for index, slide in enumerate(spec.get("slides") or [], start=1):
            for evidence in slide.get("evidence") or []:
                sources.append(f"slide {index} ({slide.get('id')}): {evidence.get('type')} {evidence.get('ref')} — {evidence.get('source')}")
        result["sources"] = list(dict.fromkeys(sources))
        source_files = []
        candidates = [("paper", str(paper.get("source")))] if paper.get("source") else []
        candidates += [(f"slide {index} visual {visual.get('ref')}", str(visual.get("image")))
                       for index, slide in enumerate(spec.get("slides") or [], start=1)
                       for visual in slide.get("visuals") or [] if visual.get("image")]
        for role, candidate in candidates:
            path = Path(candidate)
            if path.is_file():
                source_files.append({"role": role, "path": str(path.resolve()),
                                     "bytes": path.stat().st_size, "sha256": _file_sha256(str(path))})
        result["source_files"] = source_files
        result["uncertainty"] = list(spec.get("uncertainty") or spec.get("uncertainties") or [])
        result["changes"] = list(spec.get("changes") or [])
        if spec.get("allow_textbox_fallback") or any(s.get("allow_textbox_fallback") for s in spec.get("slides") or []):
            warnings.append("text-box fallback was enabled; affected slots are not template placeholder inheritance")
        if len(spec.get("slides") or []) != slide_count:
            warnings.append(f"spec has {len(spec.get('slides') or [])} slides but PPTX has {slide_count}")
    except Exception as exc:
        errors.append(f"deck spec/mapping failed: {type(exc).__name__}: {exc}")
        return finish("partial")

    if instantiation_path:
        try:
            instantiation = json.loads(Path(instantiation_path).read_text(encoding="utf-8"))
            if instantiation.get("deck_sha256") not in (None, manifest["deck_sha256"]):
                raise ValueError("instantiation report does not match current deck")
            if instantiation.get("output_sha256") not in (None, manifest["deck_sha256"]):
                raise ValueError("instantiation output_sha256 does not match current deck; rerun instantiate or finalize the instantiated deck")
            _write_json(str(output / "instantiation.json"), instantiation)
            result["artifacts"]["instantiation"] = str(output / "instantiation.json")
            fallbacks = instantiation.get("textbox_fallbacks") or []
            result["compliance_checks"]["native_layout_inheritance_complete"] = instantiation.get("native_layout_inheritance_complete")
            result["compliance_checks"]["placeholder_inheritance_complete"] = instantiation.get("placeholder_inheritance_complete")
            if fallbacks:
                warnings.append(f"{len(fallbacks)} text-box fallbacks were used; native layout links remain, but those slots are not placeholder inheritance")
        except Exception as exc:
            warnings.append(f"instantiation report could not be verified: {type(exc).__name__}: {exc}")

    if template_path:
        try:
            from template_workbench import profile_template, audit_deck
            profile = profile_template(template_path)
            audit = audit_deck(str(final_deck), template_path)
            _write_json(str(output / "template_profile.json"), profile)
            _write_json(str(output / "template_audit.json"), audit)
            if audit.get("accessibility"):
                _write_json(str(output / "accessibility_audit.json"), audit["accessibility"])
                result["artifacts"]["accessibility_audit"] = str(output / "accessibility_audit.json")
                summary = audit.get("accessibility_summary") or {}
                if any(summary.values()):
                    warnings.append(f"accessibility review findings: {summary}; see accessibility_audit.json")
            result["artifacts"].update({"template_profile": str(output / "template_profile.json"),
                                        "template_audit": str(output / "template_audit.json")})
            result["compliance_checks"]["template_hard_checks_pass"] = audit["hard_checks_pass"]
            result["compliance_checks"]["accessibility_structural_pass"] = audit["accessibility"]["pass"] if audit.get("accessibility") else None
            if not audit["hard_checks_pass"]:
                warnings.append("one or more template/layout/geometry/image hard checks failed; see template_audit.json")
        except Exception as exc:
            result["compliance_checks"]["template_hard_checks_pass"] = False
            warnings.append(f"template audit failed: {type(exc).__name__}: {exc}")
    else:
        result["compliance_checks"]["template_hard_checks_pass"] = None
        result["uncertainty"].append("no template audit was requested; template inheritance is not certified")

    diff_source = base_path or template_path
    if diff_source:
        try:
            difference = diff_decks(diff_source, str(final_deck))
            _write_json(str(output / "diff.json"), difference)
            result["artifacts"]["diff"] = str(output / "diff.json")
            result["compliance_checks"]["template_preserved_from_input"] = difference.get("template_preserved")
            result["compliance_checks"]["diff_source"] = "starting_deck" if base_path else "template"
        except Exception as exc:
            warnings.append(f"version diff failed: {type(exc).__name__}: {exc}")

    pngs: List[str] = []
    if render:
        try:
            report = build_render(str(final_deck), str(output / "deck"))
            pngs = report["pngs"]
            _write_json(str(output / "render.json"), report)
            result["export_artifact"] = report["pdf"]
            result["previews"] = pngs
            result["artifacts"].update({"pdf": report["pdf"], "render_report": str(output / "render.json")})
            result["compliance_checks"].update({"render_pass": True, "rendered_slide_count": len(pngs)})
        except Exception as exc:
            report = {"schema_version": SCHEMA, "step": "render", **getattr(exc, "report", {}),
                      "ok": False, "error": f"{type(exc).__name__}: {exc}", "pptx": str(final_deck)}
            _write_json(str(output / "render.json"), report)
            result["artifacts"]["render_report"] = str(output / "render.json")
            result["compliance_checks"]["render_pass"] = False
            warnings.append(f"render failed: {type(exc).__name__}: {exc}")
    else:
        report = {"schema_version": SCHEMA, "step": "render", "ok": False,
                  "skipped": True, "reason": "--no-render was explicitly requested",
                  "pptx": str(final_deck), "pptx_sha256": manifest["deck_sha256"]}
        _write_json(str(output / "render.json"), report)
        result["artifacts"]["render_report"] = str(output / "render.json")
        result["compliance_checks"]["render_pass"] = False
        warnings.append("render was explicitly disabled; no PDF/PNG success is claimed")

    review = None
    if review_path:
        try:
            review = json.loads(Path(review_path).read_text(encoding="utf-8"))
            _write_json(str(output / "visual_review.json"), review)
            result["artifacts"]["visual_review"] = str(output / "visual_review.json")
        except Exception as exc:
            warnings.append(f"visual review could not be read: {type(exc).__name__}: {exc}")
    visual_pass, review_problems = _review_previews(review, pngs, slide_count, manifest["deck_sha256"])
    result["compliance_checks"]["visual_review_pass"] = visual_pass
    result["compliance_checks"]["visual_review_status"] = ("passed" if visual_pass else
        ("issues_found" if review is not None else "not_provided"))
    result["compliance_checks"]["visual_review_required"] = require_review
    warnings.extend(review_problems)
    core_names = ("content_validation_pass", "template_hard_checks_pass", "render_pass")
    core_failures = [name for name in core_names if result["compliance_checks"].get(name) is False]
    if require_review and not visual_pass:
        core_failures.append("visual_review_pass")
    status = "partial" if errors or core_failures else "success"
    result["changes"] = (result.get("changes") or []) + [
        {"operation": "finalize", "manifest": "manifest.json", "mapping": "mapping.json",
         "rendered": bool(pngs), "template_audited": bool(template_path),
         "status_policy": "core artifacts/checks gate success; warnings and optional review do not force partial"}]
    return finish(status)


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
    s = sub.add_parser("finalize")
    s.add_argument("--case", required=True); s.add_argument("--deck", required=True); s.add_argument("--spec", required=True)
    s.add_argument("--out-dir", required=True); s.add_argument("--template", default=None); s.add_argument("--base", default=None)
    s.add_argument("--overrides", default=None); s.add_argument("--review", default=None)
    s.add_argument("--instantiation", default=None)
    s.add_argument("--require-review", action="store_true", help="Opt in to strict visual-review gating; default is advisory")
    s.add_argument("--no-render", action="store_true")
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
        elif args.cmd == "finalize":
            result = finalize_delivery(args.case, args.deck, args.spec, args.out_dir,
                                       template_path=args.template, base_path=args.base,
                                       overrides_path=args.overrides, review_path=args.review,
                                       render=not args.no_render, instantiation_path=args.instantiation,
                                       require_review=args.require_review)
            payload = json.dumps({"ok": result["status"] != "failed", "status": result["status"],
                                  "out": str(Path(args.out_dir).resolve() / "result.json"),
                                  "exceptions": result.get("exceptions") or []}, ensure_ascii=False, indent=2)
        else:
            result = build_validate(json.loads(Path(args.deck).read_text(encoding="utf-8")))
            payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        error = {"ok": False, "error": f"{type(exc).__name__}: {exc}", **getattr(exc, "report", {})}
        print(json.dumps(error, ensure_ascii=False)); return 2
    out_path = getattr(args, "out", None)
    if out_path and args.cmd in ("scaffold", "inspect", "diff", "validate", "map"):
        _write_json(out_path, result)
        print(json.dumps({"ok": True, "out": out_path, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 2 if args.cmd == "finalize" and result.get("status") == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())