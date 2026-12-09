#!/usr/bin/env python3
"""
ppt_workbench.py — deterministic helpers for paper -> academic presentation (PPTX).

  scaffold -> deck.schema.json       (deck outline schema)
  build    deck.json -> deck.pptx    (editable PPTX via stdlib OOXML; real text + speaker notes)
  render   deck.pptx -> deck.{pdf,png} (LibreOffice headless + pdftoppm previews)
  validate deck.json -> validate.json (narrative coverage, one-claim-per-slide, evidence, notes)
  map      deck.json -> mapping.json  (slide -> source evidence mapping)

No third-party Python dependency for building the deck: the .pptx is written with zipfile +
minimal PresentationML so it opens and edits in PowerPoint/LibreOffice. The model supplies
the paper's main line, slide claims, evidence references and speaker notes; these helpers
enforce structure, evidence traceability and rendering.

  scaffold/validate/map work without office tools; build/render additionally need
  `soffice` (LibreOffice) and `pdftoppm` for the rendered preview.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from xml.sax.saxutils import escape

SCHEMA = "ppt-workbench/1.0"
SECTIONS = ("title", "question", "method", "result", "conclusion", "limitation", "outline")
EVIDENCE_TYPES = ("figure", "table", "section", "page", "equation", "data")

EMU_W, EMU_H = 12192000, 6858000  # 16:9

NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_P = "http://schemas.openxmlformats.org/presentationml/2006/main"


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
# scaffold / validate / map
# --------------------------------------------------------------------------- #

def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "deck": {
            "title": "<presentation title>",
            "paper": {"title": "<paper title>", "source": "<file>"},
            "constraints": {"audience": "<audience>", "duration_min": "<int>", "max_slides": "<int>"},
            "slides": [{
                "id": "<unique>", "section": "title|outline|question|method|result|conclusion|limitation",
                "title": "<one claim per slide>",
                "bullets": ["<supporting point>"],
                "evidence": [{"type": "figure|table|section|page|equation|data", "ref": "<Fig 3A>", "source": "<paper page/para>"}],
                "speaker_notes": "<transition + emphasis + backup evidence, not a repeat of bullets>",
            }],
        },
        "rules": [
            "main line matches the paper's contribution (not paragraph-by-paragraph copying)",
            "one claim per slide; bullets are short supporting phrases",
            "every slide carries figure/table/section/data evidence; numbers and units copied verbatim",
            "speaker notes add transition/emphasis/backup, never just repeat the slide text",
            "editable PPTX with real text boxes + speaker notes; PDF/PNG rendered previews",
        ],
    }


def build_map(deck: Dict[str, Any]) -> Dict[str, Any]:
    return {"schema_version": SCHEMA, "step": "map", "slides": [
        {"id": s.get("id"), "title": s.get("title"), "section": s.get("section"),
         "evidence": s.get("evidence") or []} for s in deck.get("slides") or []]}


def build_validate(deck: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    slides = deck.get("slides") or []
    sections = [s.get("section") for s in slides]
    core = [x for x in ("question", "method", "result", "conclusion") if x not in sections]
    checks.append({"name": "narrative_coverage", "pass": not core,
                   "detail": f"{len(slides)} slides; sections {sorted(set(sections))}", "missing": core})
    max_slides = (deck.get("constraints") or {}).get("max_slides")
    over = len(slides) > max_slides if isinstance(max_slides, int) and max_slides > 0 else False
    checks.append({"name": "slide_count", "pass": not over,
                   "detail": f"{len(slides)} slides vs max {max_slides}"})
    bad_ev = [s.get("id") for s in slides if not (s.get("evidence") or [])]
    checks.append({"name": "evidence_mapping", "pass": not bad_ev,
                   "detail": f"{len(bad_ev)} slides without evidence", "missing": bad_ev[:20]})
    bad_notes = [s.get("id") for s in slides if not (s.get("speaker_notes") or "").strip()]
    checks.append({"name": "speaker_notes", "pass": not bad_notes,
                   "detail": f"{len(bad_notes)} slides without speaker notes", "missing": bad_notes[:20]})
    hard = [c for c in checks if c["name"] in ("narrative_coverage", "evidence_mapping", "speaker_notes")]
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in hard), "checks": checks}


# --------------------------------------------------------------------------- #
# render
# --------------------------------------------------------------------------- #

def build_render(pptx_path: str, out_prefix: str) -> Dict[str, Any]:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        raise RuntimeError("LibreOffice (soffice) not found; cannot render preview")
    out_dir = str(Path(out_prefix).parent) or "."
    pdf_path = Path(out_prefix).with_suffix(".pdf")
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", out_dir, str(pptx_path)],
                   check=True, capture_output=True, timeout=180)
    # LibreOffice names output after the source basename; move to the requested prefix if needed
    default_pdf = Path(out_dir) / (Path(pptx_path).stem + ".pdf")
    if default_pdf.exists() and default_pdf != pdf_path:
        default_pdf.replace(pdf_path)
    pdftoppm = shutil.which("pdftoppm")
    png_prefix = out_prefix
    if pdftoppm and pdf_path.exists():
        subprocess.run([pdftoppm, "-png", "-r", "150", str(pdf_path), png_prefix], check=True, capture_output=True, timeout=180)
    return {"schema_version": SCHEMA, "step": "render", "pdf": str(pdf_path),
            "png_prefix": png_prefix, "soffice": soffice}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic paper-to-PPT workbench.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    s = sub.add_parser("build"); s.add_argument("deck"); s.add_argument("--out", default="deck.pptx")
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
    if out_path and args.cmd in ("scaffold", "validate", "map"):
        Path(out_path).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": out_path, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())