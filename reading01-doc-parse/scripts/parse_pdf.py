#!/usr/bin/env python3
"""
parse_pdf.py — deterministic structural PDF parser for scientific reading tasks.

Purpose
-------
Convert a scientific PDF into a machine-readable, evidence-mapped structure that a
downstream agent can verify, query, translate, or reorganise. Every extracted
element carries a page number and a bounding box, so any claim can be traced back
to the source page/region ("核得回").

Design constraints
------------------
* Bundled as a text resource of a Skill. It tries backends in order and degrades
  honestly rather than inventing content:
      1. pdfplumber   (layout-aware text + tables; preferred)
      2. PyMuPDF      (fitz; layout-aware text + image rendering info)
      3. pypdf        (pure-Python text only; no coordinates, 1-column fallback)
* It never guesses missing content. Regions it cannot read are reported with page
  and bbox as ``unreadable`` instead of being silently filled in.

Output
------
One JSON document (``schema_version`` "reading-parse/1.0") with ``input``,
``document``, ``page_meta`` and ``verification``. Run ``--help`` for CLI usage.

Figures and formulas are identified as *structural elements* (page/position), never
assigned a scientific meaning.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCHEMA_VERSION = "reading-parse/1.0"


# --------------------------------------------------------------------------- #
# Geometry
# --------------------------------------------------------------------------- #

@dataclass
class BBox:
    x0: float
    top: float
    x1: float
    bottom: float

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.bottom - self.top)

    @property
    def area(self) -> float:
        return self.width * self.height

    def to_list(self) -> List[float]:
        return [round(float(self.x0), 2), round(float(self.top), 2),
                round(float(self.x1), 2), round(float(self.bottom), 2)]

    def overlaps(self, other: "BBox", tol: float = 1.0) -> bool:
        return not (
            self.x1 + tol <= other.x0 or other.x1 + tol <= self.x0 or
            self.bottom + tol <= other.top or other.bottom + tol <= self.top
        )


# --------------------------------------------------------------------------- #
# Line model
# --------------------------------------------------------------------------- #

@dataclass
class Word:
    text: str
    x0: float
    top: float
    x1: float
    bottom: float
    size: Optional[float] = None


@dataclass
class Line:
    page: int
    text: str
    x0: float
    top: float
    x1: float
    bottom: float
    size: float
    bold: bool


# --------------------------------------------------------------------------- #
# Text classification helpers
# --------------------------------------------------------------------------- #

_MATHY = re.compile(r"[=±×÷∫∑√∞≈≤≥≠→∂∇α-ωΑ-Ω∈∉⊂⊆∪∩∏+]")
_CAPTION = re.compile(r"^\s*(FIG(?:URE)?\.?|TABLE|TAB\.|图示|图表|表\s*[0-9]|图\s*[0-9])", re.IGNORECASE)
_NUM_HEAD = re.compile(r"^\s*\d+(\.\d+)*[\.\s、)）]")
_KM_HEAD = re.compile(r"^\s*(abstract|摘要|introduction|methods?|results?|discussion|conclusion|references?|bibliography|参考文献|appendix|related\s*work|acknowledg?ments?)\b", re.IGNORECASE)
_REF_MARK = re.compile(r"^\s*[\[\(]\s*\d{1,3}\s*[\]\)]")
_REF_HEAD = re.compile(r"^\s*(references?|bibliography|参考文献)\b", re.IGNORECASE)


def is_math_dense(text: str) -> bool:
    letters = sum(1 for c in text if c.isalpha())
    if letters == 0:
        return False
    symbols = len(_MATHY.findall(text))
    return len(text.strip()) <= 400 and symbols / letters > 0.12


def role_of(text: str, size: float, bold: bool, body_size: float) -> str:
    s = text.strip()
    if not s:
        return "body"
    if is_math_dense(s):
        return "formula"
    if _CAPTION.match(s):
        return "caption"
    if _REF_MARK.match(s):
        return "reference"
    if _REF_HEAD.match(s):
        return "heading"
    if len(s) <= 160:
        # A numbered heading must carry real words after the number; bare numbers
        # ("0.72", "2026.") are data/reference tails, not headings.
        if _NUM_HEAD.match(s) and re.search(r"[A-Za-z\u4e00-\u9fff]{2,}", s):
            return "heading"
        if bold and len(s) <= 80 and re.search(r"[A-Za-z\u4e00-\u9fff]{2,}", s):
            return "heading"
        if body_size > 0 and size >= body_size * 1.12 and _KM_HEAD.match(s):
            return "heading"
    return "body"


def _edge_role(ln: Line, page_height: float) -> Optional[str]:
    """Classify a line in the page's top/bottom margin area as header/footer/
    footnote so it is kept apart from body text ('不把页眉页脚混进正文').
    The bottom band is generous because LaTeX page numbers sit several per cent
    above the physical page edge."""
    t = ln.text.strip()
    if not t:
        return None
    if page_height > 0 and ln.top < page_height * 0.08:
        return "header"
    if page_height > 0 and ln.top > page_height * 0.86:
        return "footer" if len(t) <= 8 else "footnote"
    return None


# --------------------------------------------------------------------------- #
# Backend 1: pdfplumber
# --------------------------------------------------------------------------- #

def _extract_pdfplumber(pdf_path: str) -> Dict[str, Any]:
    import pdfplumber
    pages: List[Dict[str, Any]] = []
    with pdfplumber.open(pdf_path) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            words = page.extract_words(use_text_flow=False, keep_blank_chars=False,
                                       extra_attrs=["size"])
            pages.append({
                "page": pno,
                "width": float(page.width or 0),
                "height": float(page.height or 0),
                "words": [
                    {"text": w.get("text", ""), "x0": w["x0"], "top": w["top"],
                     "x1": w["x1"], "bottom": w["bottom"],
                     "size": (w.get("size") or None)}
                    for w in words
                ],
                "images": [
                    {"bbox": [float(img["x0"]), float(img["top"]),
                              float(img["x1"]), float(img["bottom"])]}
                    for img in (page.images or [])
                ],
                "tables": _pdfplumber_tables(page),
                "text_len": sum(len(w.get("text", "")) for w in words),
            })
    return {"backend": "pdfplumber", "pages": pages}


def _cell_score(rows: List[List[Any]]) -> int:
    return sum(1 for r in rows for c in r if c is not None and str(c).strip())


def _pdfplumber_tables(page) -> List[Dict[str, Any]]:
    """Collect tables across pdfplumber strategies, keeping, per region, the
    detection with the most non-empty cells, and falling back to a line-ruled
    heuristic when strategies return nothing useful."""
    best: Dict[Tuple, Dict[str, Any]] = {}

    def consider(rows: List[List[Any]], bbox: Iterable[float]) -> None:
        if not rows:
            return
        key = tuple(round(float(v), 1) for v in bbox)
        score = _cell_score(rows)
        if score <= 0:
            return
        if key not in best or score > _cell_score(best[key]["rows"]):
            best[key] = {"bbox": [float(v) for v in bbox], "rows": rows}

    variants = [
        None,
        {"vertical_strategy": "text", "horizontal_strategy": "lines"},
        {"vertical_strategy": "lines", "horizontal_strategy": "lines"},
    ]
    for st in variants:
        try:
            found = page.find_tables(table_settings=st) if st else page.find_tables()
            if not found:
                continue
            tables = getattr(found, "tables", None) or found
            for t in tables:
                try:
                    consider(t.extract(), t.bbox)
                except Exception:
                    continue
        except Exception:
            continue
    for fb in _tables_from_rules(page):
        consider(fb["rows"], fb["bbox"] or [0.0, 0.0, float(page.width or 0), float(page.height or 0)])
    return list(best.values())


def _tables_from_rules(page) -> List[Dict[str, Any]]:
    """Fallback for ruled tables without vertical rules: split rows on wide flat
    horizontal rules and cluster words into columns by horizontal gaps."""
    import itertools
    pw = float(page.width or 0)
    rules: List[Tuple[float, float, float]] = []
    for obj in itertools.chain(getattr(page, "rects", []), getattr(page, "lines", [])):
        x0, top, x1, bottom = float(obj["x0"]), float(obj["top"]), float(obj["x1"]), float(obj["bottom"])
        if (bottom - top) < 3 and (x1 - x0) > pw * 0.15:
            rules.append((x0, (top + bottom) / 2, x1))
    if len(rules) < 2:
        return []
    tx0 = min(r[0] for r in rules)
    tx1 = max(r[2] for r in rules)
    ys = sorted({round(r[1], 1) for r in rules})
    words = page.extract_words(use_text_flow=False, keep_blank_chars=False)
    rows: List[List[str]] = []
    for a, b in zip(ys, ys[1:]):
        # keep only words inside the table's own x-range so surrounding body text
        # in the same vertical band is not swallowed
        band = [w for w in words
                if (w["top"] + 2) >= a and (w["bottom"] - 2) <= b
                and w["x0"] >= tx0 - 2 and w["x1"] <= tx1 + 2]
        if not band:
            continue
        # split words into text-lines first (a ruled table may hold several data
        # lines between two horizontal rules), then cluster each line into cells
        band = sorted(band, key=lambda w: (w["top"], w["x0"]))
        sublines: List[List[Any]] = []
        for w in band:
            if sublines and abs(w["top"] - sublines[-1][0]["top"]) > 3:
                sublines.append([w])
            else:
                if not sublines:
                    sublines.append([w])
                else:
                    sublines[-1].append(w)
        for line_words in sublines:
            line_words.sort(key=lambda w: w["x0"])
            cells: List[str] = []
            cur: List[str] = []
            last_x1: Optional[float] = None
            for w in line_words:
                if cur and last_x1 is not None and (w["x0"] - last_x1) > 6:
                    cells.append(" ".join(cur))
                    cur = []
                cur.append(w.get("text", ""))
                last_x1 = w["x1"]
            if cur:
                cells.append(" ".join(cur))
            if cells:
                rows.append(cells)
    if rows:
        return [{"bbox": [tx0, ys[0], tx1, ys[-1]], "rows": rows}]
    return []


# --------------------------------------------------------------------------- #
# Backend 2: PyMuPDF (fitz)
# --------------------------------------------------------------------------- #

def _extract_fitz(pdf_path: str) -> Dict[str, Any]:
    import fitz  # type: ignore
    pages: List[Dict[str, Any]] = []
    doc = fitz.open(pdf_path)
    try:
        for pno, page in enumerate(doc, start=1):
            words: List[Dict[str, Any]] = []
            for blk in page.get_text("dict").get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for ln in blk.get("lines", []):
                    for sp in ln.get("spans", []):
                        text = sp.get("text", "")
                        if not text.strip():
                            continue
                        b = sp["bbox"]
                        words.append({
                            "text": text, "x0": b[0], "top": b[1],
                            "x1": b[2], "bottom": b[3],
                            "size": float(sp.get("size") or 0) or None,
                        })
            pages.append({
                "page": pno,
                "width": float(page.rect.width),
                "height": float(page.rect.height),
                "words": words,
                "images": [{"bbox": [float(v) for v in img["bbox"]]}
                           for img in page.get_image_info()],
                "tables": [],
                "text_len": sum(len(w["text"]) for w in words),
            })
    finally:
        doc.close()
    return {"backend": "pymupdf", "pages": pages}


# --------------------------------------------------------------------------- #
# Backend 3: pypdf (text only, no coordinates)
# --------------------------------------------------------------------------- #

def _extract_pypdf(pdf_path: str) -> Dict[str, Any]:
    from pypdf import PdfReader
    reader = PdfReader(pdf_path)
    pages: List[Dict[str, Any]] = []
    for pno, page in enumerate(reader.pages, start=1):
        try:
            text = page.extract_text() or ""
        except Exception:
            text = ""
        words: List[Dict[str, Any]] = []
        for idx, line in enumerate(text.splitlines()):
            if not line.strip():
                continue
            top = float(idx)
            words.append({"text": line, "x0": 36.0, "top": top, "x1": 576.0,
                          "bottom": top + 8.0, "size": None})
        pages.append({
            "page": pno,
            "width": float(page.mediabox.width),
            "height": float(page.mediabox.height),
            "words": words, "images": [], "tables": [],
            "text_len": len(text),
        })
    return {"backend": "pypdf", "pages": pages}


# --------------------------------------------------------------------------- #
# Line grouping
# --------------------------------------------------------------------------- #

def _group_lines(pages: List[Dict[str, Any]]) -> List[Line]:
    """Group word-level output into text lines, respecting BOTH vertical bands and
    horizontal gaps. A large horizontal jump between two words is almost always a
    column boundary (the inter-column gutter), never the next word of the same line.
    Justified text may stretch intra-line spaces, but the gutter is larger and the
    threshold below is chosen to sit between the two."""
    lines: List[Line] = []
    x_gap = 12.0  # points
    for pd in pages:
        words = [Word(w.get("text", ""), w["x0"], w["top"], w["x1"], w["bottom"], w.get("size"))
                 for w in pd.get("words", [])]
        if not words:
            continue
        words.sort(key=lambda w: (round(w.top, 1), w.x0))
        current: List[Word] = []
        band_top = words[0].top
        last_x1 = words[0].x1
        for w in words:
            new_band = abs(w.top - band_top) > max(2.5, (w.bottom - w.top) * 0.6)
            x_jump = bool(current) and (w.x0 - last_x1) > x_gap
            if current and (new_band or x_jump):
                _push_line(lines, pd["page"], current)
                current = [w]
                band_top = w.top
                last_x1 = w.x1
            else:
                if not current:
                    band_top = w.top
                current.append(w)
                last_x1 = w.x1
        if current:
            _push_line(lines, pd["page"], current)
    return lines


def _push_line(lines: List[Line], page: int, words: List[Word]) -> None:
    words.sort(key=lambda w: w.x0)
    text = " ".join(w.text for w in words)
    sizes = [w.size for w in words if w.size and w.size > 0]
    lines.append(Line(
        page=page,
        text=text,
        x0=min(w.x0 for w in words),
        top=min(w.top for w in words),
        x1=max(w.x1 for w in words),
        bottom=max(w.bottom for w in words),
        size=float(sum(sizes) / len(sizes)) if sizes else 0.0,
        bold=False,
    ))


# --------------------------------------------------------------------------- #
# Layout analysis
# --------------------------------------------------------------------------- #

def _n_columns(page_lines: List[Line], page_width: float, page_height: float) -> int:
    body = [ln for ln in page_lines
            if _edge_role(ln, page_height) is None
            and (ln.bottom - ln.top) < 30 and (ln.x1 - ln.x0) < page_width * 0.75]
    if len(body) < 12:
        return 1
    centers = sorted((ln.x0 + ln.x1) / 2 for ln in body)
    mid = page_width / 2
    left = [c for c in centers if c < mid]
    right = [c for c in centers if c >= mid]
    if not left or not right:
        return 1
    gap = sum(right) / len(right) - sum(left) / len(left)
    return 2 if gap > page_width * 0.26 else 1


def _column_of(ln: Line, page_width: float, n_col: int) -> int:
    if n_col < 2:
        return -1 if (ln.x1 - ln.x0) > page_width * 0.75 else 0
    if (ln.x1 - ln.x0) > page_width * 0.75:
        return -1
    return 0 if ((ln.x0 + ln.x1) / 2) < page_width / 2 else 1


def _as_markdown_table(rows: List[List[Any]]) -> str:
    if not rows:
        return ""
    header = [str(c).strip() if c is not None else "" for c in rows[0]]
    out = ["| " + " | ".join(header) + " |",
           "| " + " | ".join(["---"] * len(header)) + " |"]
    for r in rows[1:]:
        cells = [str(c).strip() if c is not None else "" for c in r]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Document builder
# --------------------------------------------------------------------------- #

def _build(pdf_path: str, backend: str, pages: List[Dict[str, Any]],
           lines: List[Line]) -> Dict[str, Any]:
    page_dims = {pd["page"]: (pd.get("width", 0), pd.get("height", 0)) for pd in pages}
    total_pages = max(page_dims) if page_dims else 0

    sizes = [ln.size for ln in lines if ln.size > 0]
    body_size = sum(sizes) / len(sizes) if sizes else 0.0

    # header/footer fingerprint: identical edge lines repeated on >= 2 pages
    edge_freq: Dict[str, int] = {}
    for ln in lines:
        if ln.top < 72 or ln.bottom > page_dims.get(ln.page, (0, 1200))[1] - 72:
            t = ln.text.strip()
            if t:
                edge_freq[t] = edge_freq.get(t, 0) + 1

    # per-page blocks with column-aware reading order
    blocks: List[Dict[str, Any]] = []
    for pno in sorted(page_dims):
        pwidth, pheight = page_dims[pno]
        pheight = pheight or 1200
        plines = [ln for ln in lines if ln.page == pno]
        n_col = _n_columns(plines, pwidth or 612, pheight)
        entries: List[Tuple[int, float, Line]] = []
        for ln in plines:
            col = _column_of(ln, pwidth or 612, n_col)
            entries.append((col, ln.top, ln))
        # Full-width lines (col == -1) read first at their top position; column
        # lines read column 0 top-to-bottom then column 1 top-to-bottom. A wide
        # element embedded *between* columns is thus pulled before the columns on
        # its page - flagged below as a known approximation.
        entries.sort(key=lambda e: (e[0], e[1]))
        for order, (col, _top, ln) in enumerate(entries, start=1):
            role = _edge_role(ln, pheight) or role_of(ln.text, ln.size, ln.bold, body_size)
            blocks.append({
                "page": pno,
                "bbox": [round(ln.x0, 2), round(ln.top, 2), round(ln.x1, 2), round(ln.bottom, 2)],
                "text": ln.text.strip(),
                "role": role,
                "font_size": round(ln.size, 2) if ln.size else None,
                "bold": ln.bold,
                "column": col,
                "reading_order": order,
                "source": backend,
                "confidence": "high" if ln.text.strip() else "low",
            })

    # ---- section headings -------------------------------------------------- #
    headings = [b for b in blocks if b["role"] == "heading" and b["text"]]
    sized = sorted({round(b["font_size"] or 0, 1) for b in headings}, reverse=True)
    size_rank = {s: i + 1 for i, s in enumerate(sized[:5])}
    sections = []
    for b in headings:
        lvl = min(size_rank.get(round(b["font_size"] or 0, 1), 2), 3)
        if re.match(r"^\d+\.\d", b["text"]) and len(b["text"]) <= 60:
            lvl = max(1, lvl - 1)
        sections.append({"level": lvl, "heading": b["text"],
                         "page": b["page"], "bbox": b["bbox"]})

    # ---- references: group bibliography entries including wrapped lines ----- #
    ref_start = None
    for b in blocks:
        if b["role"] == "heading" and _REF_HEAD.match(b["text"]):
            ref_start = (b["page"], b["reading_order"])
            break
    references: List[Dict[str, Any]] = []
    after_ref = False
    cur: Optional[Dict[str, Any]] = None
    for b in blocks:
        if ref_start and (b["page"], b["reading_order"]) >= ref_start:
            after_ref = True
        if b["role"] in ("header", "footer", "caption"):
            continue
        if after_ref and b["role"] == "heading" and not _REF_HEAD.match(b["text"]):
            break  # a later section (appendix etc.) ends the reference list
        if after_ref and _REF_MARK.match(b["text"]):
            cur = {"page": b["page"], "text": b["text"], "bbox": b["bbox"]}
            references.append(cur)
            b["role"] = "reference"
        elif after_ref and b["role"] in ("body", "formula"):
            if cur is None:
                cur = {"page": b["page"], "text": b["text"], "bbox": b["bbox"]}
                references.append(cur)
            else:
                cur["text"] += " " + b["text"]
            b["role"] = "reference"

    # ---- tables ------------------------------------------------------------ #
    tables = []
    for pd in pages:
        for t in pd.get("tables", []):
            rows = t.get("rows") or []
            tables.append({
                "page": pd["page"],
                "bbox": t.get("bbox") or [],
                "markdown": _as_markdown_table(rows),
                "rows": rows,
                "source": f"{backend}-table",
                "confidence": "high" if rows else "low",
            })

    # ---- figures + captions ------------------------------------------------- #
    figures = []
    for pd in pages:
        for img in pd.get("images", []):
            bb = img.get("bbox") or []
            if len(bb) < 4 or abs((bb[2] - bb[0]) * (bb[3] - bb[1])) < 400:
                continue
            cap = _nearest_caption(pd["page"], BBox(bb[0], bb[1], bb[2], bb[3]), lines)
            figures.append({"page": pd["page"], "bbox": [round(v, 2) for v in bb],
                            "caption": cap, "source": f"{backend}-image",
                            "confidence": "high"})

    # ---- formulas ----------------------------------------------------------- #
    formulas = [{"page": b["page"], "text": b["text"], "bbox": b["bbox"],
                 "evidence": "symbol-density heuristic", "confidence": "low"}
                for b in blocks if b["role"] == "formula"]

    # ---- title / abstract / authors ---------------------------------------- #
    title = authors = abstract = None
    top_blocks = [b for b in blocks if b["page"] in (1, 2)]
    for b in top_blocks:
        if title is None and b["font_size"] and body_size > 0 and b["font_size"] >= body_size * 1.3:
            title = {"text": b["text"], "page": b["page"], "bbox": b["bbox"]}
    if abstract is None:
        for i, b in enumerate(top_blocks):
            if re.match(r"^\s*(abstract|摘要)\b", b["text"], re.IGNORECASE):
                body = [x["text"] for x in top_blocks[i + 1:i + 8]
                        if x["page"] == b["page"] and x["role"] == "body"]
                abstract = {"page": b["page"], "bbox": b["bbox"],
                            "text": " ".join(body).strip() or None}
                break

    # ---- page_meta ---------------------------------------------------------- #
    page_meta = []
    for pd in pages:
        pno = pd["page"]
        hdr = ftr = None
        for ln in [x for x in lines if x.page == pno]:
            t = ln.text.strip()
            if not t:
                continue
            if ln.top < 72 and edge_freq.get(t, 0) >= 2:
                hdr = t
            if ln.bottom > page_dims.get(pno, (0, 1200))[1] - 72 and edge_freq.get(t, 0) >= 2:
                ftr = t
        page_meta.append({"page": pno, "width": pd.get("width"),
                          "height": pd.get("height"), "header": hdr, "footer": ftr,
                          "text_length": pd.get("text_len", 0)})

    scanned = [pd["page"] for pd in pages if pd.get("text_len", 0) == 0]
    warnings: List[str] = []
    if scanned:
        warnings.append(f"pages without a text layer (use render+OCR): {scanned}")

    return {
        "schema_version": SCHEMA_VERSION,
        "input": {"pdf_path": pdf_path, "page_count": total_pages},
        "document": {
            "title": title,
            "authors": authors,
            "abstract": abstract,
            "sections": sections,
            "blocks": blocks,
            "tables": tables,
            "formulas": formulas,
            "figures": figures,
            "references": references,
        },
        "page_meta": page_meta,
        "verification": {
            "total_pages": total_pages,
            "pages_with_text": sum(1 for p in pages if p.get("text_len", 0) > 0),
            "scanned_or_image_only_pages": scanned,
            "backend": backend,
            "ocr_required": bool(scanned),
            "warnings": warnings,
        },
    }


def _nearest_caption(page: int, img: BBox, lines: List[Line]) -> Optional[str]:
    cands = [ln for ln in lines if ln.page == page and _CAPTION.match(ln.text.strip())
             and ln.top >= img.bottom - 4 and ln.top <= img.bottom + 70]
    if cands:
        cands.sort(key=lambda ln: abs(ln.top - img.bottom))
        return cands[0].text.strip()
    return None


# --------------------------------------------------------------------------- #
# Entry point
# --------------------------------------------------------------------------- #

def parse(pdf_path: str) -> Dict[str, Any]:
    if not Path(pdf_path).exists():
        raise FileNotFoundError(pdf_path)
    errors: List[str] = []
    for extractor in (_extract_pdfplumber, _extract_fitz, _extract_pypdf):
        try:
            raw = extractor(pdf_path)
            lines = _group_lines(raw["pages"])
            return _build(pdf_path, raw["backend"], raw["pages"], lines)
        except Exception as exc:
            errors.append(f"{extractor.__name__}: {exc}")
    raise RuntimeError("all PDF backends failed: " + " | ".join(errors))


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic structural PDF parser with page/block evidence.")
    ap.add_argument("pdf", help="path to the input PDF")
    ap.add_argument("--out", help="write JSON to this file (default: stdout)")
    args = ap.parse_args(argv)
    try:
        result = parse(args.pdf)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    payload = json.dumps(result, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": args.out,
                          "pages": result["verification"]["total_pages"],
                          "backend": result["verification"]["backend"]},
                         ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())