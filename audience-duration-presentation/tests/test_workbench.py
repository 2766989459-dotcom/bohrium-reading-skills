#!/usr/bin/env python3
"""Synthetic regression tests; no organizer cases, answers, scores, or binary fixtures."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "ppt_workbench.py"
SPEC = importlib.util.spec_from_file_location("ppt_workbench", MODULE_PATH)
wb = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(wb)


def png(path: Path, color=(30, 90, 160), width=640, height=360) -> None:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    row = bytes(color) * width
    pixels = b"".join(b"\x00" + row for _ in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def deck_spec(paper: Path, figure: Path, count=6):
    sections = ["title", "question", "method", "result", "conclusion", "limitation"]
    slides = []
    for index in range(count):
        section = sections[index] if index < len(sections) else "result"
        sid = f"s{index + 1}"
        evidence = [{"id": f"{sid}e1", "type": "section", "ref": f"Synthetic section {index + 1}",
                     "source": str(paper), "locator": f"paragraph {index + 1}",
                     "quote": f"Synthetic statement {index + 1}.", "verification": "verified",
                     "supports": "Synthetic slide claim"}]
        slide = {"id": sid, "section": section, "title": f"Synthetic claim {index + 1}",
                 "bullets": [f"Short supporting statement {index + 1} with unit 2.5 mg"],
                 "claims": [{"text": f"Synthetic claim {index + 1}", "kind": "quantitative",
                             "evidence_ids": [f"{sid}e1"]}],
                 "evidence": evidence,
                 "speaker_notes": f"Transition to topic {index + 2}; explain the caveat and consult paragraph {index + 1} for backup.",
                 "uncertainty": []}
        if section == "result":
            slide["visuals"] = [{"kind": "original", "ref": "Synthetic Fig 1", "source": str(paper),
                                  "locator": "paragraph 4", "image": str(figure),
                                  "caption": "Synthetic Fig 1 (test image; not scientific data)", "unit": None}]
        else:
            slide["visuals"] = []
        slides.append(slide)
    return {"schema_version": wb.SCHEMA, "title": "Synthetic regression deck", "version": "v1",
            "paper": {"title": "Synthetic input", "source": str(paper)},
            "constraints": {"audience": "test", "duration_min": 10, "slide_count": count,
                            "max_slides": count, "starting_deck": None, "language": "en"},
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
        self.task.write_text("Synthetic regression only; create six editable slides.", encoding="utf-8")
        self.case = self.root / "case.json"
        contract = {"case_id": "synthetic", "output_contract": {
            "editable_pptx": "path", "evidence_mapping": "path", "rendered_pdf": "path",
            "preview_pngs": "paths", "sources": "records", "uncertainty": "records",
            "changes": "records", "run_log": "path", "summary": "case-specific text"}}
        self.case.write_text(json.dumps(contract), encoding="utf-8")
        self.values = self.root / "values.json"
        self.values.write_text(json.dumps({"summary": "Synthetic interface regression; not a case answer."}), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_validation_and_image_aspect_ratio(self):
        report = wb.build_validate(self.deck, json.loads(self.case.read_text()), strict=True)
        self.assertTrue(report["pass"], report)
        out = self.root / "direct.pptx"
        built = wb.write_pptx(self.deck, str(out))
        self.assertEqual(built["visuals_inserted"], 1)
        repeat = self.root / "repeat.pptx"
        wb.write_pptx(self.deck, str(repeat))
        self.assertEqual(hashlib.sha256(out.read_bytes()).hexdigest(), hashlib.sha256(repeat.read_bytes()).hexdigest())
        manifest = wb.inspect_pptx(str(out))
        self.assertEqual(manifest["slide_count"], 6)
        picture = manifest["slides"][3]["pictures"][0]
        self.assertAlmostEqual(picture["geometry"]["width"] / picture["geometry"]["height"], 640 / 360, places=2)
        self.assertIn("speaker_notes", wb.build_map(self.deck)["slides"][0])

    def test_template_structure_edit_and_optimistic_lock(self):
        base = self.root / "base.pptx"
        wb.write_pptx(self.deck, str(base))
        before = wb.inspect_pptx(str(base))
        edits = {"expected_sha256": before["sha256"], "expected_template_hashes": before["template_hashes"],
                 "expected_slide_count": 6, "operations": [
                     {"op": "duplicate_slide", "slide": 2, "position": 7},
                     {"op": "set_notes", "slide": 7, "text": "New duplicate notes with a transition and source paragraph 2 for backup."},
                     {"op": "delete_slide", "slide": 6},
                     {"op": "move_slide", "slide": 1, "position": 2},
                     {"op": "set_text", "slide": 2, "shape": "Title", "text": "Edited synthetic title"}]}
        out = self.root / "edited.pptx"
        report = wb.edit_pptx(str(base), edits, str(out))
        self.assertTrue(report["template_preserved"])
        self.assertEqual(report["slide_count"], 6)
        after = wb.inspect_pptx(str(out))
        self.assertEqual(before["template_hashes"], after["template_hashes"])
        self.assertEqual(after["slides"][1]["shapes"][0]["text"], "Edited synthetic title")
        self.assertTrue(wb.diff_decks(str(base), str(out))["changed_slides"])
        locked = self.root / "locked.pptx"
        with self.assertRaises(ValueError):
            wb.edit_pptx(str(base), {"expected_sha256": "0" * 64, "operations": []}, str(locked))
        self.assertFalse(locked.exists())

    def test_unverified_source_and_missing_contract_are_partial(self):
        self.deck["slides"][0]["evidence"][0]["verification"] = "unverified"
        self.spec.write_text(json.dumps(self.deck), encoding="utf-8")
        output = self.root / "partial"
        result = wb.run_case(str(self.case), str(self.task), str(self.spec), str(output), values_path=str(self.values))
        self.assertEqual(result["status"], "partial")
        self.assertTrue((output / "result.json").is_file())
        self.assertIn("source_verification", " ".join(result["errors"]))

    def test_failure_still_writes_complete_contract_shell(self):
        output = self.root / "failed"
        result = wb.run_case(str(self.case), str(self.task), str(self.root / "missing.json"), str(output))
        self.assertEqual(result["status"], "failed")
        for field in json.loads(self.case.read_text())["output_contract"]:
            self.assertIn(field, result)
        self.assertIn("summary", result["missing_output_fields"])

    @unittest.skipUnless(shutil.which("soffice") and shutil.which("pdftoppm") and shutil.which("pdfinfo"),
                         "real rendering tools unavailable")
    def test_failed_conversion_cannot_reuse_stale_previews(self):
        source = self.root / "source.pptx"
        wb.write_pptx(self.deck, str(source))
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
    def test_starting_deck_edit_real_render_and_template_preservation(self):
        base = self.root / "supplied.pptx"
        wb.write_pptx(self.deck, str(base))
        after_spec = copy.deepcopy(self.deck)
        after_spec["constraints"]["starting_deck"] = str(base)
        after_spec["slides"][0]["title"] = "Edited synthetic claim 1"
        new_notes = "Open with the revised synthetic framing, then consult paragraph 1 for the source boundary."
        after_spec["slides"][0]["speaker_notes"] = new_notes
        spec = self.root / "edited-spec.json"
        spec.write_text(json.dumps(after_spec), encoding="utf-8")
        edits = self.root / "case-edits.json"
        edits.write_text(json.dumps({"operations": [
            {"op": "set_text", "slide": 1, "shape": "Title", "text": "Edited synthetic claim 1"},
            {"op": "set_notes", "slide": 1, "text": new_notes}
        ]}), encoding="utf-8")
        output = self.root / "edited-render"
        result = wb.run_case(str(self.case), str(self.task), str(spec), str(output),
                             base_path=str(base), edits_path=str(edits), values_path=str(self.values))
        self.assertEqual(result["status"], "partial")  # real render exists, visual review intentionally absent
        self.assertEqual(result["errors"], ["visual review missing: inspect every deck-N.png and supply --review before success"])
        run_report = json.loads((output / "run_report.json").read_text())
        self.assertEqual(run_report["mode"], "edit")
        base_manifest = json.loads((output / "base_manifest.json").read_text())
        manifest = json.loads((output / "manifest.json").read_text())
        self.assertEqual(base_manifest["template_hashes"], manifest["template_hashes"])
        self.assertEqual(manifest["slides"][0]["shapes"][0]["text"], "Edited synthetic claim 1")
        self.assertEqual(manifest["slides"][0]["speaker_notes"], new_notes)
        self.assertTrue(json.loads((output / "diff.json").read_text())["changed_slides"])
        render = json.loads((output / "render.json").read_text())
        self.assertEqual(render["page_count"], 6)
        self.assertTrue(Path(render["pdf"]).read_bytes().startswith(b"%PDF"))
        self.assertEqual(len(render["pngs"]), 6)

    @unittest.skipUnless(shutil.which("soffice") and shutil.which("pdftoppm") and shutil.which("pdfinfo"),
                         "real rendering tools unavailable")
    def test_case_pipeline_real_pdf_png_and_review_gate(self):
        output = self.root / "rendered"
        result = wb.run_case(str(self.case), str(self.task), str(self.spec), str(output), values_path=str(self.values))
        self.assertEqual(result["status"], "partial")  # no visual review attestation
        self.assertTrue(result["artifacts"]["deck"].endswith("deck.pptx"))
        pdf = Path(result["artifacts"]["pdf"])
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        render = json.loads((output / "render.json").read_text())
        self.assertEqual(render["page_count"], 6)
        self.assertEqual(len(render["pngs"]), 6)
        for image in render["pngs"]:
            self.assertGreater(wb._png_size(Path(image))[0], 1000)
        self.assertTrue(json.loads((output / "layout.json").read_text())["pass"])
        review = wb.validate_review({"slides": []}, render, 6)
        self.assertFalse(review["pass"])
        # Missing case-specific values are explicit even after a technically valid render.
        no_values = wb.run_case(str(self.case), str(self.task), str(self.spec), str(self.root / "missing-values"))
        self.assertIn("summary", no_values["missing_output_fields"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
