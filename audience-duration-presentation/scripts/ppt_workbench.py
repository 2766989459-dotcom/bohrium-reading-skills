#!/usr/bin/env python3
"""
ppt_workbench.py — deterministic helpers for academic presentation generation AND editing.

  case     --case case.json --task task.md --spec deck.json --out /app/output
           [--edits edits.json] [--values values.json] [--review review.json]
                                     (one-command build/edit -> map/diff -> PDF/PNG -> result)
  scaffold -> deck.schema.json       (claim/evidence/visual/notes schema)
  build    deck.json -> deck.pptx    (editable grid, real figures and speaker notes)
  inspect  deck.pptx -> manifest.json (geometry, notes, images, source/template hashes)
  edit     base.pptx edits.json --out deck.pptx
                                     (text/notes/images + duplicate/delete/reorder;
                                      existing master/layout/theme parts stay byte-identical)
  diff     before after --out diff.json  (spec-vs-spec or pptx-vs-pptx per-slide diff)
  render   deck.pptx -> deck.pdf + deck-N.png (LibreOffice + pdfinfo + pdftoppm)
  layout   deck.pptx --render render.json --deck deck.json
  review-scaffold --render render.json -> false-by-default per-page review records
  validate deck.json --case case.json --strict
  map      deck.json -> mapping.json  (slide claims -> sources, uncertainty and notes)

No third-party Python dependency. The model supplies scientific judgment from actual inputs;
these helpers enforce traceability, source/template preservation, real export and honest status.
A case without per-page PNG review or with unfilled output_contract fields remains partial.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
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

SCHEMA = "ppt-workbench/3.0"
SECTIONS = ("title", "question", "method", "result", "conclusion", "limitation", "outline")
EVIDENCE_TYPES = ("figure", "table", "section", "page", "equation", "data", "supplement")
VISUAL_KINDS = ("original", "redraw", "schematic", "table")
VERIFICATION_STATES = ("verified", "unverified", "missing")
IMAGE_EXTS = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg"}
EMU_PER_INCH = 914400
PRESENTATION_PART = "ppt/presentation.xml"
PRESENTATION_RELS = "ppt/_rels/presentation.xml.rels"
PLACEHOLDER_RE = re.compile(r"<[^>]+>|\b(?:TBD|TODO|PLACEHOLDER)\b|待补|待定", re.I)
NUMBER_RE = re.compile(r"(?<![\w])[-+]?\d+(?:\.\d+)?(?:\s?(?:%|±|×|x|p|P|n|N|CI|h|min|s|ms|mg|g|kg|mM|µM|μM))?", re.I)

EMU_W, EMU_H = 12192000, 6858000  # 16:9

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"

ET.register_namespace("a", NS_A)
ET.register_namespace("r", NS_R)
ET.register_namespace("p", NS_P)
NS_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"


def _write_zip_part(archive: zipfile.ZipFile, name: str, blob: Any) -> None:
    """Fixed metadata makes identical specs/edits produce identical PPTX hashes."""
    info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o600 << 16
    archive.writestr(info, blob)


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


def _slide_xml(title, bullets, evidence, section="", caption=""):
    """A readable, editable grid: title, body, visual lane, caption, source footer."""
    title_shape = _sp(2, "Title", 548640, 274320, 11099800, 822960,
                      [{"t": title, "sz": 2800, "bold": True}], sz=2800, bold=True, ph="title")
    has_visual = bool(caption)
    body_w = 4389120 if has_visual else 11099800
    body_paras = [{"t": "• " + str(b), "sz": 2000} for b in bullets]
    if not body_paras:
        body_paras = [{"t": "", "sz": 2000}]
    shapes = title_shape + _sp(3, "Claim bullets", 640080, 1371600, body_w, 4480560,
                               body_paras, sz=2000, ph="body")
    if caption:
        shapes += _sp(4, "Figure caption", 5486400, 5669280, 6217920, 731520,
                      [{"t": caption, "sz": 1050}], sz=1050)
    if evidence:
        ev = "Source: " + "; ".join(evidence)
        shapes += _sp(5, "Source footer", 548640, 6441440, 11099800, 320040,
                      [{"t": ev, "sz": 900}], sz=900)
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


def _image_pixels(path: Path) -> Tuple[int, int]:
    """Read PNG/JPEG dimensions without Pillow; never guesses an aspect ratio."""
    blob = path.read_bytes()
    if blob.startswith(b"\x89PNG\r\n\x1a\n") and len(blob) >= 24:
        return struct.unpack(">II", blob[16:24])
    if blob.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 9 < len(blob):
            if blob[pos] != 0xFF:
                pos += 1
                continue
            marker = blob[pos + 1]
            pos += 2
            if marker in (0xD8, 0xD9):
                continue
            if pos + 2 > len(blob):
                break
            length = int.from_bytes(blob[pos:pos + 2], "big")
            if marker in set(range(0xC0, 0xC4)) | set(range(0xC5, 0xC8)) | set(range(0xC9, 0xCC)) | set(range(0xCD, 0xD0)):
                if pos + 7 <= len(blob):
                    return int.from_bytes(blob[pos + 5:pos + 7], "big"), int.from_bytes(blob[pos + 3:pos + 5], "big")
            pos += length
    raise ValueError(f"cannot read genuine PNG/JPEG dimensions: {path}")


def _fit_box(pixels: Tuple[int, int], box: Tuple[float, float, float, float]) -> Dict[str, float]:
    pw, ph = pixels
    if pw <= 0 or ph <= 0:
        raise ValueError("image has invalid pixel dimensions")
    x, y, w, h = box
    scale = min(w / pw, h / ph)
    iw, ih = pw * scale, ph * scale
    return {"left": round(x + (w - iw) / 2, 4), "top": round(y + (h - ih) / 2, 4),
            "width": round(iw, 4), "height": round(ih, 4)}


def _visual_operations(slides: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    operations = []
    for number, slide in enumerate(slides, 1):
        visuals = slide.get("visuals") or []
        if len(visuals) > 2:
            raise ValueError(f"slide {number}: new-deck grid supports at most two visuals; split the slide")
        boxes = [(6.0, 1.45, 6.55, 4.55)] if len(visuals) == 1 else [
            (6.0, 1.35, 6.55, 2.15), (6.0, 3.75, 6.55, 2.15)]
        for visual, box in zip(visuals, boxes):
            path = Path(str(visual.get("image", "")))
            if not path.is_file() or path.suffix.lower().lstrip(".") not in IMAGE_EXTS:
                raise ValueError(f"slide {number}: visual requires an existing PNG/JPEG: {path}")
            geometry = visual.get("geometry") or _fit_box(_image_pixels(path), box)
            operations.append({"op": "insert_image", "slide": number, "path": str(path),
                               "source": visual.get("source", ""), "name": visual.get("ref") or path.name,
                               **geometry})
    return operations


def write_pptx(deck: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    starting = (deck.get("constraints") or {}).get("starting_deck") or deck.get("starting_deck")
    if starting and str(starting).lower() not in ("null", "none", ""):
        raise ValueError("a starting deck/template is supplied: use `case`/`inspect` then `edit`; never rebuild its theme")
    slides = deck.get("slides") or []
    if not slides:
        raise ValueError("deck has no slides")
    n = len(slides)
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        slide_override = "".join(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>\n'
            for i in range(1, n + 1))
        notes_override = "".join(
            f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>\n'
            for i in range(1, n + 1))
        _write_zip_part(z, "[Content_Types].xml", _CONTENT_TYPES.format(slides=slide_override, notes=notes_override))
        _write_zip_part(z, "_rels/.rels", _RELS_ROOT)
        sldids = "".join(f'<p:sldId id="{255 + i}" r:id="rId{10 + i}"/>' for i in range(1, n + 1))
        _write_zip_part(z, "ppt/presentation.xml", _PRESENTATION.format(a=NS_A, r=NS_R, p=NS_P, sldids=sldids, w=EMU_W, h=EMU_H))
        sliderels = "".join(f'<Relationship Id="rId{10 + i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
                            for i in range(1, n + 1))
        _write_zip_part(z, "ppt/_rels/presentation.xml.rels", _PRESENTATION_RELS.format(sliderels=sliderels))
        _write_zip_part(z, "ppt/slideMasters/slideMaster1.xml", _SLIDE_MASTER.format(a=NS_A, r=NS_R, p=NS_P))
        _write_zip_part(z, "ppt/slideMasters/_rels/slideMaster1.xml.rels", _SLIDE_MASTER_RELS)
        _write_zip_part(z, "ppt/slideLayouts/slideLayout1.xml", _SLIDE_LAYOUT.format(a=NS_A, r=NS_R, p=NS_P))
        _write_zip_part(z, "ppt/slideLayouts/_rels/slideLayout1.xml.rels", _SLIDE_LAYOUT_RELS)
        _write_zip_part(z, "ppt/notesMasters/notesMaster1.xml", _NOTES_MASTER.format(a=NS_A, r=NS_R, p=NS_P))
        _write_zip_part(z, "ppt/notesMasters/_rels/notesMaster1.xml.rels", _NOTES_MASTER_RELS)
        _write_zip_part(z, "ppt/theme/theme1.xml", _THEME.format(a=NS_A))
        for i, s in enumerate(slides, start=1):
            ev = [f"{e.get('ref')} {e.get('locator') or e.get('source')}" for e in s.get("evidence") or []]
            caption = " | ".join(str(v.get("caption") or v.get("ref") or "") for v in s.get("visuals") or [])
            _write_zip_part(z, f"ppt/slides/slide{i}.xml", _slide_xml(
                s.get("title", ""), s.get("bullets") or [], ev, s.get("section", ""), caption))
            _write_zip_part(z, f"ppt/slides/_rels/slide{i}.xml.rels", _slide_rels(i))
            _write_zip_part(z, f"ppt/notesSlides/notesSlide{i}.xml", _notes_slide_xml(s.get("speaker_notes") or ""))
            _write_zip_part(z, f"ppt/notesSlides/_rels/notesSlide{i}.xml.rels", _notes_slide_rels(i))
    operations = _visual_operations(slides)
    if operations:
        edit_pptx(out_path, {"operations": operations}, out_path)
    return {"schema_version": SCHEMA, "step": "build", "slides": n,
            "visuals_inserted": len(operations), "out": out_path}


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
        return {k: round(int(v) / EMU_PER_INCH, 4) for k, v in {
            "left": off.get("x"), "top": off.get("y"),
            "width": ext.get("cx"), "height": ext.get("cy")}.items()}
    except (TypeError, ValueError):
        return None


def _shape_records(root: ET.Element) -> List[Dict[str, Any]]:
    records = []
    for shape in root.findall(f".//{{{NS_P}}}sp"):
        prop = shape.find(f".//{{{NS_P}}}cNvPr")
        ph = shape.find(f".//{{{NS_P}}}ph")
        texts = shape.findall(f".//{{{NS_A}}}t")
        sizes = [int(r.get("sz")) / 100 for r in shape.findall(f".//{{{NS_A}}}rPr")
                 if (r.get("sz") or "").isdigit()]
        paragraphs = ["".join(t.text or "" for t in p.findall(f".//{{{NS_A}}}t"))
                      for p in shape.findall(f".//{{{NS_A}}}p")]
        body = shape.find(f".//{{{NS_A}}}bodyPr")
        records.append({"id": prop.get("id") if prop is not None else None,
                        "name": prop.get("name") if prop is not None else None,
                        "placeholder": ph.get("type", "body") if ph is not None else None,
                        "text": "".join(t.text or "" for t in texts),
                        "paragraphs": paragraphs, "geometry": _geometry(shape),
                        "font_sizes_pt": sorted(set(sizes)),
                        "autofit": bool(body is not None and (
                            body.find(f"{{{NS_A}}}normAutofit") is not None or
                            body.find(f"{{{NS_A}}}spAutoFit") is not None))})
    return records


def _template_hashes(data: Dict[str, bytes]) -> Dict[str, str]:
    prefixes = ("ppt/slideMasters/", "ppt/slideLayouts/", "ppt/theme/")
    return {name: hashlib.sha256(blob).hexdigest() for name, blob in data.items()
            if name.startswith(prefixes) and not name.endswith("/")}


def _template_integrity(before: Dict[str, str], after: Dict[str, str]) -> Dict[str, Any]:
    removed = sorted(set(before) - set(after))
    changed = sorted(k for k in set(before) & set(after) if before[k] != after[k])
    added = sorted(set(after) - set(before))
    # Adding a notes master is necessary for decks that have no notes infrastructure.
    # Every pre-existing master/layout/theme part must remain byte-identical.
    disallowed_added = [k for k in added if not k.startswith("ppt/notesMasters/")]
    return {"pass": not removed and not changed and not disallowed_added,
            "removed": removed, "changed": changed, "added": added,
            "disallowed_added": disallowed_added}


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
        target = rels.get(rid, {}).get("target")
        records.append({"name": prop.get("name") if prop is not None else None,
                        "source": prop.get("descr") if prop is not None else None,
                        "relationship": rid, "target": target,
                        "geometry": _geometry(pic),
                        "sha256": hashlib.sha256(data[target]).hexdigest() if target in data else None})
    return records


def _inspect_bytes(data: Dict[str, bytes]) -> Dict[str, Any]:
    slides = []
    for i, part in enumerate(_slide_parts(data), start=1):
        root = ET.fromstring(data[part])
        np = _notes_part(data, part)
        slides.append({"number": i, "part": part, "shapes": _shape_records(root),
                       "pictures": _picture_records(data, part, root),
                       "notes_part": np, "speaker_notes": _notes_text(data, np)})
    pres = ET.fromstring(data[PRESENTATION_PART])
    size = pres.find(f"{{{NS_P}}}sldSz")
    width = int(size.get("cx", EMU_W)) / EMU_PER_INCH if size is not None else EMU_W / EMU_PER_INCH
    height = int(size.get("cy", EMU_H)) / EMU_PER_INCH if size is not None else EMU_H / EMU_PER_INCH
    return {"schema_version": SCHEMA, "step": "inspect", "slide_count": len(slides),
            "slide_size_inches": {"width": round(width, 4), "height": round(height, 4)},
            "slides": slides, "template_hashes": _template_hashes(data),
            "package_part_count": len(data)}


def inspect_pptx(path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(path) as z:
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    result = _inspect_bytes(data)
    result["file"] = str(Path(path).resolve())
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


def _duplicate_slide(data: Dict[str, bytes], number: int, position: Optional[int]) -> str:
    parts = _slide_parts(data)
    source = parts[number - 1]
    new_number = _next_part_number(list(data), "slide", ".xml")
    new_part = f"ppt/slides/slide{new_number}.xml"
    data[new_part] = data[source]
    source_rels = _rels_name(source)
    if source_rels in data:
        rels = ET.fromstring(data[source_rels])
        # A notes part points back to exactly one slide; create fresh notes via set_notes instead.
        for rel in list(rels):
            if rel.get("Type", "").endswith("/notesSlide"):
                rels.remove(rel)
        data[_rels_name(new_part)] = _xml_bytes(rels)
    _ensure_content_override(data, new_part,
        "application/vnd.openxmlformats-officedocument.presentationml.slide+xml")
    rid = _add_rel(data, PRESENTATION_PART,
                   "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide", new_part)
    pres = ET.fromstring(data[PRESENTATION_PART])
    lst = pres.find(f"{{{NS_P}}}sldIdLst")
    if lst is None:
        raise ValueError("presentation has no slide id list")
    ids = [int(x.get("id")) for x in lst if (x.get("id") or "").isdigit()]
    node = ET.Element(f"{{{NS_P}}}sldId", {"id": str(max(ids or [255]) + 1), f"{{{NS_R}}}id": rid})
    insert_at = (position - 1) if position is not None else number
    if insert_at < 0 or insert_at > len(lst):
        raise IndexError("duplicate position outside slide list")
    lst.insert(insert_at, node)
    data[PRESENTATION_PART] = _xml_bytes(pres)
    return new_part


def _delete_slide(data: Dict[str, bytes], number: int) -> str:
    parts = _slide_parts(data)
    if len(parts) == 1:
        raise ValueError("cannot delete the only slide")
    part = parts[number - 1]
    pres = ET.fromstring(data[PRESENTATION_PART])
    lst = pres.find(f"{{{NS_P}}}sldIdLst")
    node = list(lst)[number - 1] if lst is not None else None
    if node is None:
        raise ValueError("slide id not found")
    rid = node.get(f"{{{NS_R}}}id")
    lst.remove(node)
    data[PRESENTATION_PART] = _xml_bytes(pres)
    rels = ET.fromstring(data[PRESENTATION_RELS])
    for rel in list(rels):
        if rel.get("Id") == rid:
            rels.remove(rel)
    data[PRESENTATION_RELS] = _xml_bytes(rels)
    # Keep the now-unreferenced part: removing transitive media could damage other slides.
    return part


def _move_slide(data: Dict[str, bytes], number: int, position: int) -> None:
    pres = ET.fromstring(data[PRESENTATION_PART])
    lst = pres.find(f"{{{NS_P}}}sldIdLst")
    if lst is None or not 1 <= position <= len(lst):
        raise IndexError("move position outside slide list")
    nodes = list(lst)
    node = nodes[number - 1]
    lst.remove(node)
    lst.insert(position - 1, node)
    data[PRESENTATION_PART] = _xml_bytes(pres)


def edit_pptx(base_path: str, edits: Dict[str, Any], out_path: str) -> Dict[str, Any]:
    with zipfile.ZipFile(base_path) as z:
        data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
    before_hashes = _template_hashes(data)
    expected = edits.get("expected_template_hashes") or {}
    mismatch = [k for k, v in expected.items() if before_hashes.get(k) != v]
    if mismatch:
        raise ValueError(f"template version mismatch: {mismatch[:5]}")
    expected_sha = edits.get("expected_sha256")
    actual_sha = hashlib.sha256(Path(base_path).read_bytes()).hexdigest()
    if expected_sha and expected_sha != actual_sha:
        raise ValueError(f"starting deck version mismatch: expected {expected_sha}, actual {actual_sha}")
    original_slide_count = len(_slide_parts(data))
    changes = []
    for op in edits.get("operations") or []:
        slide_parts = _slide_parts(data)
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
        elif kind == "set_text":
            wanted = op.get("shape")
            if wanted is None:
                raise ValueError("set_text requires a shape name or id; use replace_text for ambiguous slots")
            root = ET.fromstring(data[part])
            shapes = [s for s in root.findall(f".//{{{NS_P}}}sp") if any(
                p.get("id") == str(wanted) or p.get("name") == wanted
                for p in s.findall(f".//{{{NS_P}}}cNvPr"))]
            if len(shapes) != 1:
                raise ValueError(f"slide {number}: set_text expected one shape, found {len(shapes)}")
            _set_all_text(shapes[0], str(op.get("text", "")))
            data[part] = _xml_bytes(root)
            changes.append({"op": kind, "slide": number, "shape": wanted, "text": op.get("text", "")})
        elif kind == "set_notes":
            notes = _set_notes(data, part, op.get("text", ""))
            changes.append({"op": kind, "slide": number, "part": notes})
        elif kind == "insert_image":
            media = _insert_image(data, part, op)
            changes.append({"op": kind, "slide": number, "media": media, "source": op.get("source")})
        elif kind == "duplicate_slide":
            new_part = _duplicate_slide(data, number, op.get("position"))
            changes.append({"op": kind, "slide": number, "position": op.get("position"), "part": new_part})
        elif kind == "delete_slide":
            removed = _delete_slide(data, number)
            changes.append({"op": kind, "slide": number, "part": removed})
        elif kind == "move_slide":
            position = int(op.get("position", 0))
            _move_slide(data, number, position)
            changes.append({"op": kind, "slide": number, "position": position})
        else:
            raise ValueError(f"unsupported edit operation {kind}")
    after_hashes = _template_hashes(data)
    integrity = _template_integrity(before_hashes, after_hashes)
    if not integrity["pass"]:
        raise AssertionError(f"master/layout/theme changed during local edit: {integrity}")
    final_slide_count = len(_slide_parts(data))
    expected_count = edits.get("expected_slide_count")
    if expected_count is not None and final_slide_count != int(expected_count):
        raise AssertionError(f"slide count {final_slide_count} does not match expected {expected_count}")
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, blob in data.items():
            _write_zip_part(z, name, blob)
    with zipfile.ZipFile(out_path) as z:
        bad = z.testzip()
        if bad:
            raise ValueError(f"corrupt output part {bad}")
    return {"schema_version": SCHEMA, "step": "edit", "out": out_path,
            "base_sha256": actual_sha, "slides_before": original_slide_count,
            "slide_count": final_slide_count, "template_preserved": True,
            "template_parts_added": integrity["added"],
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
        integrity = _template_integrity(before["template_hashes"], after["template_hashes"])
        return {"schema_version": SCHEMA, "step": "diff", "mode": "pptx",
                "slides_before": len(bslides), "slides_after": len(aslides),
                "template_preserved": integrity["pass"],
                "template_parts_added": integrity["added"],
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

def _deck_root(deck: Dict[str, Any]) -> Dict[str, Any]:
    return deck.get("deck") if isinstance(deck.get("deck"), dict) else deck


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "deck": {
            "title": "<presentation title>", "version": "v1",
            "paper": {"title": "<paper title>", "source": "<actual input file>"},
            "constraints": {"audience": "<audience>", "duration_min": 10, "slide_count": 6,
                            "max_slides": 6, "starting_deck": None, "language": "zh|en"},
            "slides": [{
                "id": "s1", "section": "title|outline|question|method|result|conclusion|limitation",
                "title": "<one source-grounded claim>",
                "bullets": ["<short supporting point; retain exact numbers and units>"],
                "claims": [{"text": "<title/bullet requiring support>", "kind": "quantitative|factual|method|interpretation",
                            "evidence_ids": ["s1e1"]}],
                "evidence": [{"id": "s1e1", "type": "figure|table|section|page|equation|data|supplement",
                              "ref": "Fig 3A", "source": "<actual file>", "locator": "PDF page 8, panel A",
                              "quote": "<short verbatim supporting text/caption when available>",
                              "verification": "verified|unverified|missing", "supports": "claim supported"}],
                "visuals": [{"kind": "original|redraw|schematic|table", "ref": "Fig 3A",
                             "source": "<actual file>", "locator": "PDF page 8, panel A",
                             "data_source": "<required for redraw>", "data_mapping": "<columns/rows used for redraw>",
                             "image": "/app/work/fig3a.png", "caption": "<verbatim or clearly labelled adapted caption>",
                             "unit": "<verbatim unit or null>", "geometry": None}],
                "speaker_notes": "<transition + emphasis + caveats + backup locator; not page repetition>",
                "uncertainty": ["<specific unresolved item or empty list>"],
            }],
            "uncertainty": ["<deck-level limitation or empty list>"],
            "changes": [{"version": "v2", "slide": "s1", "reason": "<instruction/source>",
                         "before": "<old>", "after": "<new>"}],
        },
        "edit_operations": [
            {"op": "set_text", "slide": 1, "shape": "Title 1", "text": "<new title>"},
            {"op": "replace_text", "slide": 1, "shape": "<optional>", "old": "<verbatim>", "new": "<new>"},
            {"op": "set_notes", "slide": 1, "text": "<independent notes with evidence locator>"},
            {"op": "duplicate_slide", "slide": 2, "position": 3},
            {"op": "move_slide", "slide": 3, "position": 2},
            {"op": "delete_slide", "slide": 6},
            {"op": "insert_image", "slide": 2, "path": "/app/work/fig3.png", "source": "paper.pdf p8 Fig 3A",
             "left": 6.0, "top": 1.5, "width": 6.0, "height": 3.5}
        ],
        "rules": [
            "read the actual PDF/materials; labels and filenames are not evidence",
            "one claim per slide; explicit claims link to evidence_ids; exact numbers/units/caption numbering",
            "every evidence record has source + locator + verification; missing/unverified means partial",
            "original figures use real rendered crops; redraws bind data_source and data_mapping; schematics are labelled",
            "speaker notes add transitions, caveats and backup evidence instead of repeating visible text",
            "with a supplied deck/template, edit that package; structural operations must be explicit",
            "case writes partial result.json early; only real PDF/PNG plus per-page visual review permits success",
        ],
    }


def build_map(deck: Dict[str, Any]) -> Dict[str, Any]:
    deck = _deck_root(deck)
    rows = []
    for index, slide in enumerate(deck.get("slides") or [], 1):
        evidence = slide.get("evidence") or []
        ids = [e.get("id") or f"s{index}e{j}" for j, e in enumerate(evidence, 1)]
        claims = slide.get("claims") or ([{"text": slide.get("title", ""), "kind": "factual", "evidence_ids": ids}] +
               [{"text": b, "kind": "factual", "evidence_ids": ids} for b in slide.get("bullets") or []])
        visuals = []
        for visual in slide.get("visuals") or []:
            item = dict(visual)
            path = Path(str(item.get("image", "")))
            item["image_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            visuals.append(item)
        rows.append({"slide": index, "id": slide.get("id"), "title": slide.get("title"),
                     "section": slide.get("section"), "claims": claims, "evidence": evidence,
                     "visuals": visuals, "speaker_notes": slide.get("speaker_notes", ""),
                     "planned_minutes": slide.get("planned_minutes"),
                     "planned_seconds": slide.get("planned_seconds"),
                     "start_min": slide.get("start_min"), "end_min": slide.get("end_min"),
                     "audience_reason": slide.get("audience_reason"),
                     "audience_relevance": slide.get("audience_relevance"),
                     "claim_strength": slide.get("claim_strength"),
                     "evidence_strength": slide.get("evidence_strength"),
                     "uncertainty": slide.get("uncertainty") or []})
    return {"schema_version": SCHEMA, "step": "map", "version": deck.get("version"),
            "paper": deck.get("paper") or {}, "slides": rows,
            "uncertainty": deck.get("uncertainty") or []}


def _deep_key_values(obj: Any, keys: Iterable[str]) -> List[Any]:
    wanted = set(keys)
    found = []
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key in wanted:
                found.append(value)
            found.extend(_deep_key_values(value, wanted))
    elif isinstance(obj, list):
        for value in obj:
            found.extend(_deep_key_values(value, wanted))
    return found


def _normal_text(text: Any) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", str(text or "")).lower()


def build_validate(deck: Dict[str, Any], case: Optional[Dict[str, Any]] = None,
                   strict: bool = False) -> Dict[str, Any]:
    deck = _deck_root(deck)
    checks: List[Dict[str, Any]] = []
    slides = deck.get("slides") or []
    add = lambda name, ok, detail, missing=None: checks.append(
        {"name": name, "pass": bool(ok), "detail": detail, "missing": (missing or [])[:30]})
    sections = [s.get("section") for s in slides]
    core = [x for x in ("question", "method", "result", "conclusion") if x not in sections]
    add("narrative_coverage", not core, f"{len(slides)} slides; sections {sorted({str(x) for x in sections})}", core)
    ids = [s.get("id") for s in slides]
    duplicate_ids = sorted({str(x) for x in ids if not x or ids.count(x) > 1})
    add("slide_ids", not duplicate_ids, "slide ids must be present and unique", duplicate_ids)
    constraints = deck.get("constraints") or {}
    exact = constraints.get("slide_count", constraints.get("exact_slides"))
    if exact is None and case:
        values = _deep_key_values(case, ("slide_count", "exact_slides", "required_slides"))
        exact = next((v for v in values if isinstance(v, int) and v > 0), None)
    maximum = constraints.get("max_slides")
    if maximum is None and case:
        values = _deep_key_values(case, ("max_slides", "slide_limit"))
        maximum = next((v for v in values if isinstance(v, int) and v > 0), None)
    minimum = constraints.get("min_slides")
    if minimum is None and case:
        values = _deep_key_values(case, ("min_slides", "minimum_slides"))
        minimum = next((v for v in values if isinstance(v, int) and v > 0), None)
    count_ok = bool(slides) and (exact is None or len(slides) == int(exact)) and (
        maximum is None or len(slides) <= int(maximum)) and (minimum is None or len(slides) >= int(minimum))
    add("slide_count", count_ok, f"actual {len(slides)}; exact {exact}; min {minimum}; max {maximum}")
    bad_ev, unverified, bad_claims, bad_uncertainty = [], [], [], []
    for index, slide in enumerate(slides, 1):
        evidence = slide.get("evidence") or []
        eids = []
        if not evidence:
            bad_ev.append(f"{slide.get('id')}: none")
        for j, evidence_item in enumerate(evidence, 1):
            eid = evidence_item.get("id") or f"s{index}e{j}"
            eids.append(eid)
            required = ("type", "ref", "source")
            if evidence_item.get("type") not in EVIDENCE_TYPES or any(not evidence_item.get(k) for k in required):
                bad_ev.append(f"{slide.get('id')}:{eid} incomplete type/ref/source")
            if strict and not evidence_item.get("locator"):
                bad_ev.append(f"{slide.get('id')}:{eid} missing locator")
            verification = evidence_item.get("verification", "unverified")
            if verification not in VERIFICATION_STATES:
                bad_ev.append(f"{slide.get('id')}:{eid} invalid verification")
            if verification != "verified":
                unverified.append(f"{slide.get('id')}:{eid}:{verification}")
        claims = slide.get("claims") or []
        for claim in claims:
            refs = claim.get("evidence_ids") or []
            if not claim.get("text") or not refs or any(ref not in eids for ref in refs):
                bad_claims.append(f"{slide.get('id')}:{claim.get('text', '')[:40]}")
        # Auto-mapped title/bullets are backed by all page evidence; explicit claims must be precise.
        if not claims and NUMBER_RE.search(" ".join([slide.get("title", "")] + (slide.get("bullets") or []))) and not evidence:
            bad_claims.append(f"{slide.get('id')}: quantitative text without evidence")
        if "uncertainty" not in slide or not isinstance(slide.get("uncertainty"), list):
            bad_uncertainty.append(slide.get("id"))
    add("evidence_mapping", not bad_ev, f"{len(bad_ev)} absent/incomplete evidence records", bad_ev)
    add("source_verification", not unverified, f"{len(unverified)} evidence records not verified", unverified)
    add("claim_binding", not bad_claims, f"{len(bad_claims)} claims without valid evidence_ids", bad_claims)
    add("uncertainty_disclosure", not bad_uncertainty,
        "every slide requires an explicit uncertainty list; an empty list is allowed", bad_uncertainty)
    bad_notes, duplicate_notes = [], []
    import difflib
    for slide in slides:
        page = " ".join([slide.get("title", "")] + (slide.get("bullets") or []))
        notes = (slide.get("speaker_notes") or "").strip()
        if len(notes) < 20:
            bad_notes.append(slide.get("id"))
        if notes and difflib.SequenceMatcher(None, _normal_text(notes), _normal_text(page)).ratio() > 0.82:
            duplicate_notes.append(slide.get("id"))
    add("speaker_notes", not bad_notes, f"{len(bad_notes)} notes absent or shorter than 20 characters", bad_notes)
    add("notes_not_duplicate", not duplicate_notes, f"{len(duplicate_notes)} notes too similar to page", duplicate_notes)
    timing_errors = []
    if any("planned_minutes" in s for s in slides):
        cursor = 0.0
        for slide in slides:
            try:
                minutes = float(slide["planned_minutes"])
                start, end = float(slide["start_min"]), float(slide["end_min"])
                if minutes <= 0 or abs(start - cursor) > 0.005 or abs(end - start - minutes) > 0.005:
                    timing_errors.append(slide.get("id"))
                cursor = end
            except (KeyError, TypeError, ValueError):
                timing_errors.append(slide.get("id"))
        talk = constraints.get("talk_minutes")
        if talk is not None and abs(cursor - float(talk)) > 0.005:
            timing_errors.append(f"total {cursor:.2f} != talk_minutes {talk}")
    add("timing_allocation", not timing_errors,
        "when present, every slide needs positive planned minutes and a contiguous start/end timeline", timing_errors)
    bad_visuals = []
    visual_count = 0
    for slide in slides:
        for visual in slide.get("visuals") or []:
            visual_count += 1
            label = f"{slide.get('id')}:{visual.get('ref')}"
            path = Path(str(visual.get("image", "")))
            if visual.get("kind") not in VISUAL_KINDS or not visual.get("ref") or not visual.get("source") or not visual.get("image"):
                bad_visuals.append(label + " incomplete kind/ref/source/image")
            elif not path.is_file() or path.suffix.lower().lstrip(".") not in IMAGE_EXTS:
                bad_visuals.append(label + " image missing or not PNG/JPEG")
            else:
                try:
                    _image_pixels(path)
                except Exception as exc:
                    bad_visuals.append(label + " " + str(exc))
            if visual.get("kind") == "redraw" and (not visual.get("data_source") or not visual.get("data_mapping")):
                bad_visuals.append(label + " redraw lacks data_source/data_mapping")
            if visual.get("kind") == "schematic" and not visual.get("caption"):
                bad_visuals.append(label + " schematic needs an explicit schematic caption")
    add("visual_binding", not bad_visuals, f"{visual_count} visuals; {len(bad_visuals)} invalid", bad_visuals)
    crowded = [s.get("id") for s in slides if len(s.get("bullets") or []) > 5 or
               any(len(str(b)) > 100 for b in s.get("bullets") or []) or
               len(str(s.get("title", ""))) > 100 or
               sum(len(str(b)) for b in s.get("bullets") or []) > 450]
    add("readability", not crowded, f"{len(crowded)} slides exceed 5 bullets/100 chars/450 total chars", crowded)
    placeholders = []
    for slide in slides:
        fields = [slide.get("title", ""), slide.get("speaker_notes", "")] + (slide.get("bullets") or [])
        if any(PLACEHOLDER_RE.search(str(value)) for value in fields):
            placeholders.append(slide.get("id"))
    add("no_placeholders", not placeholders, f"{len(placeholders)} slides contain placeholder text", placeholders)
    changes = deck.get("changes") or []
    bad_changes = [str(c.get("version")) for c in changes if not c.get("slide") or not c.get("reason")]
    version = str(deck.get("version", "v1"))
    if version not in ("v1", "1", "") and not changes:
        bad_changes.append(version + ": no changes")
    add("change_log", not bad_changes, f"{len(changes)} changes; {len(bad_changes)} invalid/missing", bad_changes)
    hard_names = {"narrative_coverage", "slide_ids", "slide_count", "evidence_mapping", "source_verification",
                  "claim_binding", "uncertainty_disclosure", "speaker_notes", "notes_not_duplicate",
                  "timing_allocation", "visual_binding", "readability", "no_placeholders", "change_log"}
    return {"schema_version": SCHEMA, "step": "validate", "strict": strict,
            "pass": all(c["pass"] for c in checks if c["name"] in hard_names), "checks": checks,
            "unverified_evidence": unverified}



# --------------------------------------------------------------------------- #
# deterministic geometry checks and actual rendered-output review records
# --------------------------------------------------------------------------- #

def _intersection(a: Dict[str, float], b: Dict[str, float]) -> float:
    w = max(0.0, min(a["left"] + a["width"], b["left"] + b["width"]) - max(a["left"], b["left"]))
    h = max(0.0, min(a["top"] + a["height"], b["top"] + b["height"]) - max(a["top"], b["top"]))
    return w * h


def audit_layout(pptx_path: str, render: Optional[Dict[str, Any]] = None,
                 deck: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    manifest = inspect_pptx(pptx_path)
    size = manifest["slide_size_inches"]
    errors, warnings, rows = [], [], []
    for slide in manifest["slides"]:
        number = slide["number"]
        records = [("text", s) for s in slide["shapes"] if s.get("text")] + [
            ("picture", p) for p in slide.get("pictures") or []]
        for kind, record in records:
            geo = record.get("geometry")
            if not geo:
                continue
            if geo["left"] < -0.01 or geo["top"] < -0.01 or geo["width"] <= 0 or geo["height"] <= 0 or \
               geo["left"] + geo["width"] > size["width"] + 0.01 or geo["top"] + geo["height"] > size["height"] + 0.01:
                errors.append(f"slide {number} {record.get('name')}: outside slide bounds")
            if kind == "text" and record.get("font_sizes_pt"):
                font = max(record["font_sizes_pt"])
                capacity = max(1.0, (geo["width"] * 72 - 12) / font)
                lines = 0
                for para in record.get("paragraphs") or [record.get("text", "")]:
                    units = sum(1.0 if ord(ch) > 255 else 0.55 for ch in para)
                    lines += max(1, math.ceil(units / capacity))
                needed = lines * font * 1.2 / 72
                if needed > geo["height"] * 1.12:
                    message = f"slide {number} {record.get('name')}: estimated {needed:.2f}in text in {geo['height']:.2f}in box"
                    (warnings if record.get("autofit") else errors).append(message + (" (autofit; inspect PNG)" if record.get("autofit") else ""))
        texts = [r for k, r in records if k == "text" and r.get("geometry")]
        pictures = [r for k, r in records if k == "picture" and r.get("geometry")]
        for text in texts:
            for picture in pictures:
                overlap = _intersection(text["geometry"], picture["geometry"])
                smaller = min(text["geometry"]["width"] * text["geometry"]["height"],
                              picture["geometry"]["width"] * picture["geometry"]["height"])
                if smaller and overlap / smaller > 0.15:
                    warnings.append(f"slide {number}: text/picture overlap {text.get('name')} / {picture.get('name')}; inspect PNG")
        rows.append({"slide": number, "text_shapes": len(texts), "pictures": len(pictures)})
    if deck:
        spec_slides = _deck_root(deck).get("slides") or []
        if len(spec_slides) != manifest["slide_count"]:
            errors.append("spec slide count differs from final PPTX")
        for index, spec_slide in enumerate(spec_slides):
            if index >= len(manifest["slides"]):
                break
            actual = manifest["slides"][index]
            visible = _normal_text(" ".join(s.get("text", "") for s in actual["shapes"]))
            if _normal_text(spec_slide.get("title")) not in visible:
                errors.append(f"slide {index + 1}: spec title differs from final PPTX text")
            expected_notes = _normal_text(spec_slide.get("speaker_notes"))
            if expected_notes and expected_notes != _normal_text(actual.get("speaker_notes")):
                errors.append(f"slide {index + 1}: speaker notes differ between spec and final PPTX")
            expected_visuals = len(spec_slide.get("visuals") or [])
            if len(actual.get("pictures") or []) < expected_visuals:
                errors.append(f"slide {index + 1}: final PPTX has fewer pictures than spec visuals")
    if render:
        if not render.get("pass"):
            errors.append("render report is not passing")
        if render.get("page_count") != manifest["slide_count"]:
            errors.append("PDF page count differs from PPTX slide count")
        if deck and render.get("text_pages"):
            slides = _deck_root(deck).get("slides") or []
            for index, slide in enumerate(slides):
                if index >= len(render["text_pages"]):
                    errors.append(f"slide {index + 1}: no extracted rendered text")
                    continue
                title = _normal_text(slide.get("title"))
                page = _normal_text(render["text_pages"][index])
                if title and title not in page:
                    errors.append(f"slide {index + 1}: title absent from rendered PDF text; possible clipping/font failure")
    return {"schema_version": SCHEMA, "step": "layout", "pass": not errors,
            "slide_count": manifest["slide_count"], "errors": errors, "warnings": warnings, "slides": rows,
            "note": "Geometry heuristics do not replace per-page PNG inspection."}


def build_review_scaffold(render: Dict[str, Any]) -> Dict[str, Any]:
    """Create false-by-default, version-bound records; the reviewer must inspect every PNG."""
    if not render.get("pass"):
        raise ValueError("cannot scaffold review for a failed render")
    rows = []
    for number, png in enumerate(render.get("pngs") or [], 1):
        path = Path(png)
        rows.append({"slide": number, "png": str(path.resolve()),
                     "png_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                     "inspected": False,
                     "checks": {"text_overflow": False, "figure_cropping": False,
                                "font_glyphs": False, "legibility": False, "source_labels": False},
                     "pass": False, "issues": ["Not yet inspected"], "observations": ""})
    return {"schema_version": SCHEMA, "step": "review_input",
            "pptx_sha256": render.get("pptx_sha256"), "slides": rows,
            "instructions": "Open each listed PNG. After actual inspection, record observations, set each check and inspected/pass honestly; preserve hashes."}


def validate_review(review: Dict[str, Any], render: Dict[str, Any], slide_count: int) -> Dict[str, Any]:
    errors = []
    if review.get("pptx_sha256") != render.get("pptx_sha256"):
        errors.append("review pptx_sha256 does not match the rendered PPTX")
    rows = review.get("slides") or []
    numbers = [row.get("slide") for row in rows]
    if len(numbers) != len(set(numbers)):
        errors.append("review contains duplicate slide numbers")
    by_number = {int(row.get("slide", 0)): row for row in rows}
    unexpected = sorted(set(by_number) - set(range(1, slide_count + 1)))
    if unexpected:
        errors.append(f"review contains unexpected slide numbers: {unexpected}")
    required = {"text_overflow", "figure_cropping", "font_glyphs", "legibility", "source_labels"}
    expected_pngs = {str(Path(p).resolve()): p for p in render.get("pngs") or []}
    for number in range(1, slide_count + 1):
        row = by_number.get(number)
        if not row:
            errors.append(f"slide {number}: missing visual review")
            continue
        if not row.get("inspected"):
            errors.append(f"slide {number}: inspected is not true")
        png = str(Path(str(row.get("png", ""))).resolve())
        if png not in expected_pngs:
            errors.append(f"slide {number}: review PNG is not a rendered output")
        elif row.get("png_sha256") != hashlib.sha256(Path(png).read_bytes()).hexdigest():
            errors.append(f"slide {number}: png_sha256 does not match rendered file")
        checks = row.get("checks") or {}
        if set(checks) != required or not all(checks.get(k) is True for k in required):
            errors.append(f"slide {number}: checks must pass exactly {sorted(required)}")
        if not str(row.get("observations") or "").strip():
            errors.append(f"slide {number}: observations must describe what was actually inspected")
        if not row.get("pass"): 
            errors.append(f"slide {number}: reviewer reported failure: {row.get('issues') or 'no issue detail'}")
    return {"schema_version": SCHEMA, "step": "review", "pass": not errors,
            "reviewed_slides": len(by_number), "errors": errors,
            "note": "The record attests to agent inspection; the tool does not claim autonomous visual understanding."}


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
    # Remove only this prefix's stale deliverables, so a failed conversion cannot look successful.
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
        # Publish only a complete set.
        shutil.copyfile(produced, pdf_path)
        pngs = []
        for index, image in enumerate(generated, 1):
            target = prefix.parent / f"{prefix.name}-{index}.png"
            shutil.copyfile(image, target)
            width, height = _png_size(target)
            if width < 100 or height < 100 or target.stat().st_size < 1000:
                raise RuntimeError(f"implausibly small/blank render artifact: {target}")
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
        pdffonts = shutil.which("pdffonts")
        fonts = None
        if pdffonts:
            font_log = _command_log([pdffonts, str(produced)])
            logs.append(font_log)
            fonts = font_log["stdout"] if font_log["returncode"] == 0 else None
    return {"schema_version": SCHEMA, "step": "render", "pass": True,
            "pptx_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "pdf": str(pdf_path), "pdf_bytes": pdf_path.stat().st_size,
            "pdf_sha256": hashlib.sha256(pdf_path.read_bytes()).hexdigest(),
            "pngs": pngs, "page_count": len(pngs), "slide_count": manifest["slide_count"],
            "png_dimensions": [_png_size(Path(p)) for p in pngs], "soffice": soffice,
            "text_pages": text_pages, "fonts": fonts, "commands": logs}



# --------------------------------------------------------------------------- #
# one-command Harbor case pipeline and complete result.json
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


def _default_output_value(field: str, artifacts: Dict[str, str], result: Dict[str, Any]) -> Any:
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
    if key in ("plan_validation", "planning_validation", "planner_validation"):
        return artifacts.get("plan_validation")
    if "timed_plan" in key or key in ("slide_plan", "presentation_plan", "plan", "planning"):
        return artifacts.get("timed_plan")
    if key in ("qa", "q_and_a", "qa_preparation", "questions", "question_preparation"):
        return artifacts.get("qa")
    if "audience" in key and any(token in key for token in ("strategy", "adaptation", "allocation")):
        return artifacts.get("audience_strategy")
    if key in ("deck_spec", "slide_spec", "presentation_spec"):
        return artifacts.get("deck_spec")
    if key == "plan_mapping" or key == "planner_mapping":
        return artifacts.get("plan_mapping")
    if "mapping" in key or key in ("evidence", "evidence_map", "slide_evidence", "speaker_notes", "notes"):
        return artifacts.get("mapping")
    if "manifest" in key:
        return artifacts.get("manifest")
    if "diff" in key:
        return artifacts.get("diff")
    if key in ("review", "visual_review", "review_report", "render_review", "review_record") or key.endswith("_review"):
        return artifacts.get("review") or artifacts.get("review_scaffold")
    if "render" in key and "pdf" not in key and "deck" not in key:
        return artifacts.get("render_report")
    if "layout" in key or "validation" in key or key == "checks":
        return artifacts.get("layout" if "layout" in key else "validation")
    if "png" in key or "previews" in key or "preview_images" in key:
        return result.get("previews") or []
    if "pdf" in key or key in ("render", "rendered_deck"):
        return artifacts.get("pdf")
    if "pptx" in key or "presentation" in key or key in ("deck", "editable_deck", "slides"):
        return artifacts.get("deck")
    if key in ("run_log", "logs", "run_record"):
        return artifacts.get("run_report")
    return None


def _make_result(case: Dict[str, Any], contract: Any, deck: Dict[str, Any],
                 status: str, errors: List[str], warnings: List[str], artifacts: Dict[str, str],
                 changes: List[Any], output_values: Dict[str, Any], previews: Optional[List[str]] = None) -> Dict[str, Any]:
    deck_root = _deck_root(deck)
    uncertainty = []
    for item in (deck_root.get("uncertainty") or []):
        if item not in uncertainty:
            uncertainty.append(item)
    for slide in deck_root.get("slides") or []:
        for item in slide.get("uncertainty") or []:
            if item not in uncertainty:
                uncertainty.append(item)
    uncertainty.extend(x for x in errors + warnings if x not in uncertainty)
    result = {"schema_version": SCHEMA, "case_id": case.get("case_id", "unknown"),
              "status": status, "output_contract": contract, "sources": [],
              "uncertainty": uncertainty, "changes": changes, "errors": errors, "warnings": warnings,
              "previews": previews or [], "artifacts": artifacts, "missing_output_fields": []}
    # The caller replaces sources with actual hashed inputs; keeping construction pure avoids fake paths.
    result["sources"] = output_values.pop("_sources", [])
    for field in _contract_fields(contract):
        if field == "case_id":
            value = result["case_id"]
        elif field.lower() == "status":
            value = status
        else:
            value = output_values.get(field, _default_output_value(field, artifacts, result))
        result[field] = value
    result["missing_output_fields"] = [f for f in _contract_fields(contract)
                                      if f not in ("status", "uncertainty", "uncertainties") and
                                      (f not in result or result[f] is None or result[f] == "" or
                                       (result[f] == [] and f not in ("changes", "change_records", "version_history")))]
    return result


def _find_starting_deck(case: Dict[str, Any], deck: Dict[str, Any], case_path: Path,
                        explicit: Optional[str]) -> Optional[Path]:
    candidates = [explicit, (_deck_root(deck).get("constraints") or {}).get("starting_deck")]
    candidates += _deep_key_values(case, ("starting_deck", "starting_pptx", "template_pptx"))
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
    pptx_files = sorted(case_path.parent.glob("*.pptx"))
    return pptx_files[0].resolve() if len(pptx_files) == 1 else None


def run_case(case_path: str, task_path: str, spec_path: str, output_dir: str,
             work_dir: Optional[str] = None, base_path: Optional[str] = None,
             edits_path: Optional[str] = None, values_path: Optional[str] = None,
             review_path: Optional[str] = None, extra_artifacts: Optional[Dict[str, str]] = None,
             prerequisite_errors: Optional[List[str]] = None, failure_status: str = "failed",
             gate_reports: Optional[List[str]] = None) -> Dict[str, Any]:
    """Always leave result.json; publish success only after evidence/layout/render/review checks."""
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir).resolve() if work_dir else output.parent / "work"
    work.mkdir(parents=True, exist_ok=True)
    case_file = Path(case_path).resolve()
    task_file = Path(task_path).resolve()
    case: Dict[str, Any] = {}
    deck: Dict[str, Any] = {}
    errors: List[str] = []
    warnings: List[str] = []
    artifacts: Dict[str, str] = {}
    changes: List[Any] = []
    output_values: Dict[str, Any] = {}
    contract: Any = {}
    sources: List[Dict[str, Any]] = []

    def publish(status: str) -> Dict[str, Any]:
        values = dict(output_values)
        values["_sources"] = sources
        result = _make_result(case, contract, deck, status, errors, warnings,
                              artifacts, changes, values, [p for p in artifacts.values() if p.endswith(".png")])
        _atomic_json(output / "result.json", result)
        return result

    try:
        if failure_status not in ("failed", "unjudgeable"):
            raise ValueError("failure_status must be failed or unjudgeable")
        case = _read_json(str(case_file))
        contract = case.get("output_contract", {})
        for key, value in (extra_artifacts or {}).items():
            path = Path(str(value)).resolve()
            if not path.is_file():
                raise FileNotFoundError(f"extra artifact {key}: {path}")
            artifacts[str(key)] = str(path)
        if values_path:
            raw_values = _read_json(values_path)
            output_values = raw_values.get("output_values", raw_values)
        publish("partial")  # honest early deliverable before expensive operations
        if not task_file.is_file():
            raise FileNotFoundError(str(task_file))
        task_text = task_file.read_text(encoding="utf-8")
        deck = _deck_root(_read_json(spec_path))
        changes.extend(deck.get("changes") or [])
        sources = []
        for path in [case_file, task_file, Path(spec_path).resolve()]:
            sources.append(_file_record(path))
        paper = (deck.get("paper") or {}).get("source")
        if paper:
            paper_path = Path(str(paper))
            if not paper_path.is_absolute():
                paper_path = case_file.parent / paper_path
            if paper_path.is_file():
                sources.append(_file_record(paper_path))
            else:
                errors.append(f"paper source not found: {paper_path}")
        known_sources = {record["path"] for record in sources}
        for slide in deck.get("slides") or []:
            candidates = [e.get("source") for e in slide.get("evidence") or []] + [
                v.get("image") for v in slide.get("visuals") or []]
            for candidate in candidates:
                if not candidate:
                    continue
                path = Path(str(candidate))
                if not path.is_absolute():
                    path = case_file.parent / path
                if path.is_file() and str(path.resolve()) not in known_sources:
                    sources.append(_file_record(path))
                    known_sources.add(str(path.resolve()))
        if prerequisite_errors:
            errors.extend(prerequisite_errors)
            raise ValueError("planning prerequisites failed; no presentation was built")
        gate_pass = True
        for report_path in gate_reports or []:
            report = _read_json(report_path)
            if not report.get("pass"):
                gate_pass = False
                for check in report.get("checks") or []:
                    if check.get("hard", True) and not check.get("pass"):
                        errors.append(f"planning gate {check.get('name')}: {check.get('detail')}")
        validation = build_validate(deck, case, strict=True)
        _atomic_json(output / "validation.json", validation)
        artifacts["validation"] = str((output / "validation.json").resolve())
        if not validation["pass"]:
            errors.extend(f"validation {c['name']}: {c['detail']}" for c in validation["checks"] if not c["pass"])
        base = _find_starting_deck(case, deck, case_file, base_path)
        deck_path = output / "deck.pptx"
        if base:
            base_manifest = inspect_pptx(str(base))
            _atomic_json(output / "base_manifest.json", base_manifest)
            artifacts["base_manifest"] = str((output / "base_manifest.json").resolve())
            if edits_path:
                edits = _read_json(edits_path)
            else:
                raw_spec = _read_json(spec_path)
                operations = raw_spec.get("edit_operations") or deck.get("edit_operations")
                edits = {"operations": operations or []}
            if not edits.get("operations"):
                raise ValueError("editing mode requires explicit edits.json/edit_operations on the supplied deck")
            edits.setdefault("expected_sha256", base_manifest["sha256"])
            edits.setdefault("expected_template_hashes", base_manifest["template_hashes"])
            edits["expected_slide_count"] = len(deck.get("slides") or [])
            edit_report = edit_pptx(str(base), edits, str(deck_path))
            changes.extend(edit_report["changes"])
            diff = diff_decks(str(base), str(deck_path))
        else:
            build_report = write_pptx(deck, str(deck_path))
            changes.extend({"op": "create_slide", "slide": i, "reason": "new deck from supplied spec"}
                           for i in range(1, build_report["slides"] + 1))
            diff = {"schema_version": SCHEMA, "step": "diff", "mode": "new",
                    "slides_before": 0, "slides_after": build_report["slides"],
                    "changed_slides": [{"slide": i, "change": "created from validated spec"}
                                       for i in range(1, build_report["slides"] + 1)]}
        artifacts["deck"] = str(deck_path.resolve())
        manifest = inspect_pptx(str(deck_path))
        _atomic_json(output / "manifest.json", manifest)
        artifacts["manifest"] = str((output / "manifest.json").resolve())
        _atomic_json(output / "diff.json", diff)
        artifacts["diff"] = str((output / "diff.json").resolve())
        mapping = build_map(deck)
        _atomic_json(output / "mapping.json", mapping)
        artifacts["mapping"] = str((output / "mapping.json").resolve())
        publish("partial")
        render = build_render(str(deck_path), str(output / "deck"))
        _atomic_json(output / "render.json", render)
        artifacts["render_report"] = str((output / "render.json").resolve())
        artifacts["pdf"] = str(Path(render["pdf"]).resolve())
        for index, png in enumerate(render["pngs"], 1):
            artifacts[f"preview_{index}"] = str(Path(png).resolve())
        layout = audit_layout(str(deck_path), render, deck)
        _atomic_json(output / "layout.json", layout)
        artifacts["layout"] = str((output / "layout.json").resolve())
        errors.extend(layout["errors"])
        warnings.extend(layout["warnings"])
        review_report = None
        if review_path:
            review_report = validate_review(_read_json(review_path), render, manifest["slide_count"])
            _atomic_json(output / "review.json", review_report)
            artifacts["review"] = str((output / "review.json").resolve())
            errors.extend(review_report["errors"])
        else:
            review_scaffold = build_review_scaffold(render)
            _atomic_json(output / "review_scaffold.json", review_scaffold)
            artifacts["review_scaffold"] = str((output / "review_scaffold.json").resolve())
            errors.append("visual review missing: inspect every deck-N.png and supply --review before success")
        run_report = {"schema_version": SCHEMA, "step": "case", "case_id": case.get("case_id"),
                      "mode": "edit" if base else "build", "task_sha256": hashlib.sha256(task_text.encode()).hexdigest(),
                      "validation_pass": validation["pass"], "planning_gate_pass": gate_pass,
                      "render_pass": render.get("pass"), "layout_pass": layout["pass"],
                      "review_pass": bool(review_report and review_report["pass"]),
                      "errors": errors, "warnings": warnings}
        _atomic_json(output / "run_report.json", run_report)
        artifacts["run_report"] = str((output / "run_report.json").resolve())
        provisional = publish("partial")
        missing = provisional["missing_output_fields"]
        status = "success" if gate_pass and validation["pass"] and layout["pass"] and render["pass"] and \
                 review_report and review_report["pass"] and not missing and not errors else "partial"
        result = publish(status)
        run_report["status"] = status
        run_report["missing_output_fields"] = result["missing_output_fields"]
        _atomic_json(output / "run_report.json", run_report)
        return result
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        failure = {"schema_version": SCHEMA, "step": "case", "errors": errors,
                   "completed_artifacts": artifacts,
                   "status": "partial" if artifacts.get("deck") else failure_status}
        _atomic_json(output / "run_report.json", failure)
        artifacts["run_report"] = str((output / "run_report.json").resolve())
        return publish(failure["status"])


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Evidence-bound academic PPT generation/editing with real export checks.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("build"); s.add_argument("deck"); s.add_argument("--out", default="deck.pptx")
    s = sub.add_parser("inspect"); s.add_argument("pptx"); s.add_argument("--out", default=None)
    s = sub.add_parser("edit"); s.add_argument("base"); s.add_argument("edits"); s.add_argument("--out", required=True)
    s = sub.add_parser("diff"); s.add_argument("before"); s.add_argument("after"); s.add_argument("--out", default=None)
    s = sub.add_parser("render"); s.add_argument("pptx"); s.add_argument("--out-prefix", default="deck"); s.add_argument("--out", default=None)
    s = sub.add_parser("layout"); s.add_argument("pptx"); s.add_argument("--render"); s.add_argument("--deck"); s.add_argument("--out", default=None)
    s = sub.add_parser("review-scaffold"); s.add_argument("--render", required=True); s.add_argument("--out", default=None)
    s = sub.add_parser("validate"); s.add_argument("deck"); s.add_argument("--case"); s.add_argument("--strict", action="store_true"); s.add_argument("--out", default=None)
    s = sub.add_parser("map"); s.add_argument("deck"); s.add_argument("--out", default=None)
    s = sub.add_parser("case", help="run the complete Harbor case and always write result.json")
    s.add_argument("--case", required=True); s.add_argument("--task", required=True); s.add_argument("--spec", required=True)
    s.add_argument("--out", required=True); s.add_argument("--work"); s.add_argument("--base"); s.add_argument("--edits")
    s.add_argument("--values", help="JSON values for case-specific output_contract fields")
    s.add_argument("--review", help="per-page visual review JSON, required for success")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "case":
            result = run_case(args.case, args.task, args.spec, args.out, args.work,
                              args.base, args.edits, args.values, args.review)
            print(json.dumps({"ok": True, "status": result["status"], "out": str(Path(args.out) / "result.json"),
                              "missing_output_fields": result.get("missing_output_fields", []),
                              "errors": result.get("errors", [])}, ensure_ascii=False))
            return 0
        if args.cmd == "scaffold":
            result = build_scaffold()
        elif args.cmd == "build":
            result = write_pptx(_read_json(args.deck), args.out)
        elif args.cmd == "inspect":
            result = inspect_pptx(args.pptx)
        elif args.cmd == "edit":
            result = edit_pptx(args.base, _read_json(args.edits), args.out)
        elif args.cmd == "diff":
            result = diff_decks(args.before, args.after)
        elif args.cmd == "render":
            result = build_render(args.pptx, args.out_prefix)
        elif args.cmd == "layout":
            render = _read_json(args.render) if args.render else None
            deck = _read_json(args.deck) if args.deck else None
            result = audit_layout(args.pptx, render, deck)
        elif args.cmd == "review-scaffold":
            result = build_review_scaffold(_read_json(args.render))
        elif args.cmd == "map":
            result = build_map(_read_json(args.deck))
        else:
            result = build_validate(_read_json(args.deck), _read_json(args.case) if args.case else None, args.strict)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2
    out_path = getattr(args, "out", None)
    if out_path:
        _atomic_json(Path(out_path), result)
        print(json.dumps({"ok": True, "out": out_path, "step": args.cmd, "pass": result.get("pass")}, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("pass", True) else 3


if __name__ == "__main__":
    sys.exit(main())