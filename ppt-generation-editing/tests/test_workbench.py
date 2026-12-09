#!/usr/bin/env python3
"""Synthetic regression tests; no organizer cases, answers, scores, or binary fixtures."""
from __future__ import annotations

import importlib.util
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "ppt_workbench.py"
SPEC = importlib.util.spec_from_file_location("ppt_workbench", MODULE_PATH)
wb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wb)


def png(path: Path, color=(30, 90, 160), width=320, height=180) -> None:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    row = bytes(color) * width
    pixels = b"".join(b"\x00" + row for _ in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def deck_spec(paper: Path, figure: Path):
    sections = ["title", "question", "method", "result", "conclusion", "limitation"]
    assertions = [
        "Synthetic overview shows the study scope",
        "Synthetic question guides the study design",
        "Synthetic method supports the planned comparison",
        "Synthetic treatment reduces the measured readout",
        "Synthetic evidence supports the stated conclusion",
        "Synthetic limitation limits the interpretation",
    ]
    slides = []
    for index, section in enumerate(sections):
        sid = f"s{index + 1}"
        evidence = [{"id": f"{sid}e1", "type": "section", "ref": f"Synthetic section {index + 1}",
                     "source": str(paper), "locator": f"paragraph {index + 1}",
                     "quote": f"Synthetic statement {index + 1}."}]
        slide = {"id": sid, "section": section, "title": assertions[index],
                 "bullets": [f"Short supporting statement {index + 1} retains 2.5 mg"],
                 "claims": [{"text": assertions[index], "evidence_ids": [f"{sid}e1"]}],
                 "evidence": evidence,
                 "speaker_notes": f"Transition to topic {index + 2}; explain the caveat and consult paragraph {index + 1} for backup.",
                 "visuals": [], "uncertainty": []}
        if section == "result":
            slide["visuals"] = [{"kind": "original", "ref": "Synthetic Fig 1", "source": str(paper),
                                  "locator": "paragraph 4", "image": str(figure),
                                  "caption": "Synthetic test image; not scientific data",
                                  "alt_text": "A solid blue synthetic test rectangle used only to verify image embedding."}]
        slides.append(slide)
    return {"schema_version": wb.SCHEMA, "title": "Synthetic regression deck", "version": "v1",
            "paper": {"title": "Synthetic input", "source": str(paper)},
            "constraints": {"audience": "test", "duration_min": 10, "max_slides": 6,
                            "starting_deck": None, "language": "en"},
            "slides": slides, "uncertainty": [], "changes": []}


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ppt-workbench-test-")
        self.root = Path(self.temp.name)
        self.paper = self.root / "paper.txt"
        self.paper.write_text("\n".join(f"Synthetic statement {i}." for i in range(1, 7)), encoding="utf-8")
        self.figure = self.root / "figure.png"
        png(self.figure)
        self.deck = deck_spec(self.paper, self.figure)
        self.spec = self.root / "spec.json"
        self.spec.write_text(json.dumps(self.deck), encoding="utf-8")
        self.task = self.root / "task.md"
        self.task.write_text("Synthetic regression only; preserve the supplied six-slide template.", encoding="utf-8")
        self.case = self.root / "case.json"
        self.contract = {"editable_pptx": "path", "evidence_mapping": "path", "rendered_pdf": "path",
                         "preview_pngs": "paths", "accessibility_report": "path", "sources": "records",
                         "uncertainty": "records", "changes": "records", "run_log": "path", "summary": "text"}
        self.case.write_text(json.dumps({"case_id": "synthetic", "output_contract": self.contract}), encoding="utf-8")
        self.values = self.root / "values.json"
        self.values.write_text(json.dumps({"summary": "Synthetic interface regression; not a case answer."}), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def build_base(self):
        base = self.root / "base.pptx"
        wb.write_pptx(self.deck, str(base))
        return base

    def edit_operations(self):
        return [
            {"op": "set_text", "slide": 1, "shape": "Title", "text": "Edited overview shows the actual scope"},
            {"op": "set_notes", "slide": 1, "text": "Open with the scope, then transition to the question; paragraph 1 is the backup source."},
            {"op": "insert_image", "slide": 4, "path": str(self.figure), "source": "paper.txt paragraph 4 Synthetic Fig 1",
             "alt": "A solid blue synthetic rectangle; this fixture verifies embedding and is not experimental evidence.",
             "left": 6.5, "top": 1.6, "width": 5.0, "height": 2.8125},
            {"op": "set_reading_order", "slide": 4, "order": ["Title", "Body", "figure.png", "Evidence"]},
        ]

    def test_validation_titles_assertions_and_claim_binding(self):
        report = wb.build_validate(self.deck)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["errors"], [])
        mapped = wb.build_map(self.deck)
        self.assertIn("speaker_notes", mapped["slides"][0])
        self.assertEqual(mapped["slides"][0]["claims"][0]["evidence_ids"], ["s1e1"])
        self.deck["slides"][1]["title"] = self.deck["slides"][0]["title"]
        self.deck["slides"][2]["title"] = "Methods"
        self.deck["slides"][3]["claims"][0]["evidence_ids"] = ["not-on-this-slide"]
        report = wb.build_validate(self.deck)
        self.assertIn("unique_slide_titles", report["errors"])
        self.assertIn("claim_binding", report["errors"])
        self.assertIn("sentence_assertions", report["warnings"])

    def test_template_edit_notes_alt_reading_order_and_optimistic_lock(self):
        base = self.build_base()
        before = wb.inspect_pptx(str(base))
        self.assertEqual(before["slides"][0]["layout_part"], "ppt/slideLayouts/slideLayout1.xml")
        self.assertEqual(before["slides"][0]["master_part"], "ppt/slideMasters/slideMaster1.xml")
        edits = {"expected_sha256": before["sha256"], "expected_template_hashes": before["template_hashes"],
                 "operations": self.edit_operations()}
        out = self.root / "edited.pptx"
        report = wb.edit_pptx(str(base), edits, str(out))
        self.assertTrue(report["template_preserved"])
        self.assertEqual(report["slide_count"], 6)
        after = wb.inspect_pptx(str(out))
        self.assertEqual(before["template_hashes"], after["template_hashes"])
        self.assertEqual(after["slides"][0]["title"], "Edited overview shows the actual scope")
        self.assertIn("paragraph 1", after["slides"][0]["speaker_notes"])
        picture = after["slides"][3]["pictures"][0]
        self.assertIn("solid blue synthetic rectangle", picture["alt"])
        self.assertEqual(picture["geometry"]["width"], 5.0)
        self.assertEqual([r["name"] for r in after["slides"][3]["reading_order"]],
                         ["Title", "Body", "figure.png", "Evidence"])
        self.assertTrue(wb.diff_decks(str(base), str(out))["changed_slides"])
        audit = wb.audit_accessibility(str(out))
        self.assertTrue(audit["pass"], audit["errors"])
        self.assertEqual(audit, wb.audit_accessibility(str(out)))  # deterministic report
        with self.assertRaises(ValueError):
            wb.edit_pptx(str(base), {"expected_sha256": "0" * 64, "operations": []}, str(self.root / "locked.pptx"))
        self.assertFalse((self.root / "locked.pptx").exists())

    def test_accessibility_detects_duplicate_missing_alt_and_low_contrast(self):
        base = self.build_base()
        out = self.root / "bad-accessibility.pptx"
        wb.edit_pptx(str(base), {"operations": [
            {"op": "set_text", "slide": 2, "shape": "Title", "text": self.deck["slides"][0]["title"]},
            {"op": "insert_image", "slide": 2, "path": str(self.figure), "left": 7, "top": 2, "width": 3, "height": 2},
        ]}, str(out))
        # Make the title explicitly white on the default white background.
        with zipfile.ZipFile(out) as z:
            data = {name: z.read(name) for name in z.namelist() if not name.endswith("/")}
        part = "ppt/slides/slide1.xml"
        root = ET.fromstring(data[part])
        title = next(s for s in root.findall(f".//{{{wb.NS_P}}}sp")
                     if any(p.get("name") == "Title" for p in s.findall(f".//{{{wb.NS_P}}}cNvPr")))
        rpr = title.find(f".//{{{wb.NS_A}}}rPr")
        fill = ET.SubElement(rpr, f"{{{wb.NS_A}}}solidFill")
        ET.SubElement(fill, f"{{{wb.NS_A}}}srgbClr", {"val": "FFFFFF"})
        data[part] = wb._xml_bytes(root)
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, blob in data.items():
                z.writestr(name, blob)
        audit = wb.audit_accessibility(str(out))
        codes = {row["code"] for row in audit["errors"]}
        self.assertEqual(codes, {"duplicate_slide_title", "missing_alt_text", "contrast_below_minimum"})
        self.assertEqual(wb.contrast_ratio((0, 0, 0), (255, 255, 255)), 21.0)

    def test_failed_case_still_writes_complete_contract_shell(self):
        output = self.root / "failed"
        result = wb.run_case(str(self.case), str(self.task), str(self.root / "missing.json"), str(output))
        self.assertEqual(result["status"], "failed")
        for field in self.contract:
            self.assertIn(field, result)
        self.assertIn("summary", result["missing_output_fields"])
        self.assertTrue((output / "result.json").is_file())
        self.assertTrue((output / "run_report.json").is_file())

    def test_new_case_cannot_silently_drop_spec_visuals(self):
        result = wb.run_case(str(self.case), str(self.task), str(self.spec), str(self.root / "missing-visuals"),
                             values_path=str(self.values))
        self.assertEqual(result["status"], "failed")
        self.assertIn("requires --edits", " ".join(result["errors"]))
        self.assertFalse((self.root / "missing-visuals" / "deck.pptx").exists())

    @unittest.skipUnless(shutil.which("soffice") and shutil.which("pdftoppm") and shutil.which("pdfinfo"),
                         "real rendering tools unavailable")
    def test_failed_conversion_cannot_reuse_stale_previews(self):
        source = self.build_base()
        stale_pdf = self.root / "stale.pdf"
        stale_png = self.root / "stale-1.png"
        stale_pdf.write_bytes(b"%PDF stale synthetic sentinel")
        stale_png.write_bytes(b"stale synthetic sentinel")
        failed_log = {"command": ["synthetic"], "returncode": 1, "stdout": "", "stderr": "synthetic failure"}
        with mock.patch.object(wb, "_command_log", return_value=failed_log):
            with self.assertRaises(RuntimeError):
                wb.build_render(str(source), str(self.root / "stale"))
        self.assertFalse(stale_pdf.exists())
        self.assertFalse(stale_png.exists())

    @unittest.skipUnless(shutil.which("soffice") and shutil.which("pdftoppm") and shutil.which("pdfinfo"),
                         "real rendering tools unavailable")
    def test_edit_case_real_render_and_success_without_mandatory_review_gate(self):
        base = self.build_base()
        before = wb.inspect_pptx(str(base))
        self.deck["constraints"]["starting_deck"] = str(base)
        self.deck["slides"][0]["title"] = "Edited overview shows the actual scope"
        self.deck["slides"][0]["speaker_notes"] = "Open with the scope, then transition to the question; paragraph 1 is the backup source."
        self.spec.write_text(json.dumps(self.deck), encoding="utf-8")
        edits_path = self.root / "edits.json"
        edits_path.write_text(json.dumps({"expected_sha256": before["sha256"],
                                          "expected_template_hashes": before["template_hashes"],
                                          "operations": self.edit_operations()}), encoding="utf-8")
        output = self.root / "rendered"
        result = wb.run_case(str(self.case), str(self.task), str(self.spec), str(output),
                             edits_path=str(edits_path), values_path=str(self.values), strict_accessibility=True)
        self.assertEqual(result["status"], "success", result)
        self.assertEqual(result["missing_output_fields"], [])
        self.assertTrue(Path(result["editable_pptx"]).is_file())
        self.assertTrue(Path(result["rendered_pdf"]).read_bytes().startswith(b"%PDF"))
        self.assertEqual(len(result["preview_pngs"]), 6)
        render = json.loads((output / "render.json").read_text())
        self.assertEqual(render["page_count"], 6)
        self.assertEqual(render["pptx_sha256"], wb.hashlib.sha256((output / "deck.pptx").read_bytes()).hexdigest())
        for image in render["pngs"]:
            self.assertGreater(wb._png_size(Path(image))[0], 1000)
        self.assertTrue(json.loads((output / "accessibility.json").read_text())["pass"])
        self.assertTrue(json.loads((output / "diff.json").read_text())["template_preserved"])
        # CLI smoke: audit writes deterministic JSON and render has a real PDF/PNG contract.
        audit_cli = self.root / "audit-cli.json"
        subprocess.run([sys.executable, str(Path(__file__).resolve().parent.parent / "scripts" / "ppt_workbench.py"),
                        "audit", str(output / "deck.pptx"), "--out", str(audit_cli)], check=True, capture_output=True)
        self.assertTrue(json.loads(audit_cli.read_text())["pass"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
