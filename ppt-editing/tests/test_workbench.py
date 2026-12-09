#!/usr/bin/env python3
"""Synthetic regression tests only: no organizer cases, answers, scores or binary fixtures."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import shutil
import struct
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

RENDER_TOOLS = bool(shutil.which("soffice") and shutil.which("pdftoppm") and shutil.which("pdfinfo"))


def png(path: Path, color=(30, 90, 160), width=640, height=360) -> None:
    def chunk(kind, data):
        return (struct.pack(">I", len(data)) + kind + data +
                struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))
    row = bytes(color) * width
    # A second band makes the test image non-trivial while remaining synthetic and non-scientific.
    pixels = b"".join(b"\x00" + (row if y % 80 < 60 else bytes((220, 170, 40)) * width)
                      for y in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" +
                     chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def source_statements():
    return [
        "Synthetic study overview: the research question is how a synthetic intervention affects a synthetic endpoint; the endpoint is 2.5 mg.",
        "Why the synthetic question matters: reviewers must verify the endpoint rather than infer scientific meaning; the endpoint is 2.5 mg.",
        "How the synthetic method works: apply the synthetic intervention and measure the endpoint; the contribution pairs this method with a traceable measurement of 2.5 mg.",
        "Synthetic result supports the claim: the measured synthetic endpoint is 2.5 mg.",
        "Synthetic takeaway: the synthetic result supports the stated claim within stated limits; the endpoint is 2.5 mg.",
        "Synthetic limitations: the synthetic scope does not support external scientific inference; the endpoint is 2.5 mg."]


def deck_spec(paper: Path, figure: Path, count=6):
    sections = ["title", "question", "method", "result", "conclusion", "limitation"]
    titles = ["Synthetic study overview", "Why the synthetic question matters",
              "How the synthetic method works", "Synthetic result supports the claim",
              "Synthetic takeaway", "Synthetic limitations"]
    durations = [30, 60, 90, 120, 60, 30]
    statements = source_statements()
    slides = []
    for index in range(count):
        section = sections[index] if index < len(sections) else "result"
        sid = f"s{index + 1}"
        title = titles[index] if index < len(titles) else f"Additional synthetic result {index + 1}"
        bullet = "Synthetic endpoint: 2.5 mg"
        quote = (statements[index] if index < len(statements) else
                 f"Additional synthetic result {index + 1}: the endpoint is 2.5 mg.")
        evidence = [{"id": f"{sid}e1", "type": "section", "ref": f"Synthetic section {index + 1}",
                     "source": str(paper), "locator": f"paragraph {index + 1}", "quote": quote,
                     "verification": "verified", "supports": "Synthetic title and measured endpoint"}]
        slide = {
            "id": sid, "section": section, "title": title, "bullets": [bullet],
            "duration_sec": durations[index] if index < len(durations) else 60,
            "claims": [
                {"text": title, "kind": "factual", "evidence_ids": [f"{sid}e1"], "derivation": None},
                {"text": bullet, "kind": "quantitative", "evidence_ids": [f"{sid}e1"], "derivation": None}],
            "evidence": evidence,
            "speaker_notes": (f"Connect this page to the next synthetic step; state the limitation and consult "
                              f"paragraph {index + 1} for the supporting context rather than reading the slide."),
            "uncertainty": []}
        if section == "result" and index == 3:
            slide["visuals"] = [{"kind": "schematic", "ref": "Synthetic Fig 1",
                                  "evidence_ids": ["s4e1"], "attribution": "author",
                                  "credit": "Author synthetic illustration",
                                  "source": str(paper), "locator": "paragraph 4", "image": str(figure),
                                  "caption": "Schematic — Author synthetic illustration; test image, not scientific data",
                                  "unit": None}]
        else:
            slide["visuals"] = []
        slides.append(slide)
    return {
        "schema_version": wb.SCHEMA, "title": "Synthetic regression deck", "version": "v1",
        "paper": {"title": "Synthetic input", "source": str(paper)},
        "narrative": {"research_question": "How does a synthetic intervention affect a synthetic endpoint?",
                       "contribution": "A synthetic method paired with a traceable synthetic measurement.",
                       "takeaway": "The synthetic result supports the stated claim within stated limits.",
                       "audience_need": "Verify the claim-to-source workflow without learning scientific content.",
                       "key_result_slides": ["s4"]},
        "constraints": {"audience": "synthetic software reviewers", "duration_min": 8, "reserve_min": 1,
                        "slide_count": count, "max_slides": count, "starting_deck": None, "language": "en"},
        "slides": slides, "uncertainty": [], "changes": []}


def check(report, name):
    return next(row for row in report["checks"] if row["name"] == name)


def complete_test_review(scaffold):
    """Exercise validator logic in memory; never write this as an inspection attestation."""
    review = copy.deepcopy(scaffold)
    review["narrative_review"].update({"inspected": True, "pass": True, "issues": []})
    for key in review["narrative_review"]["checks"]:
        review["narrative_review"]["checks"][key] = True
    for row in review["slides"]:
        row.update({"inspected": True, "pass": True, "issues": []})
        for key in row["checks"]:
            row["checks"][key] = True
    return review


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="paper-ppt-workbench-test-")
        self.root = Path(self.temp.name)
        self.paper = self.root / "paper.txt"
        self.paper.write_text("\n".join(source_statements()), encoding="utf-8")
        self.figure = self.root / "figure.png"
        png(self.figure)
        self.deck = deck_spec(self.paper, self.figure)
        self.spec = self.root / "spec.json"
        self.spec.write_text(json.dumps(self.deck), encoding="utf-8")
        self.task = self.root / "task.md"
        self.task.write_text("Synthetic regression only; create six editable slides for software reviewers.",
                             encoding="utf-8")
        self.case = self.root / "case.json"
        contract = {"case_id": "synthetic", "output_contract": {
            "editable_pptx": "path", "evidence_mapping": "path", "deck_spec": "path",
            "rendered_pdf": "path", "preview_pngs": "paths", "render_report": "path",
            "sources": "records", "uncertainty": "records", "changes": "records",
            "run_log": "path", "summary": "case-specific text"}}
        self.case.write_text(json.dumps(contract), encoding="utf-8")
        self.values = self.root / "values.json"
        self.values.write_text(json.dumps({"summary": "Synthetic interface regression; not a case answer."}),
                               encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def test_valid_spec_build_map_and_image_aspect_ratio(self):
        report = wb.build_validate(self.deck, json.loads(self.case.read_text()), strict=True,
                                   source_base=str(self.root))
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["planned_seconds"], 390)
        out = self.root / "direct.pptx"
        built = wb.write_pptx(self.deck, str(out))
        self.assertEqual(built["visuals_inserted"], 1)
        second_out = self.root / "direct-second.pptx"
        wb.write_pptx(self.deck, str(second_out))
        self.assertEqual(hashlib.sha256(out.read_bytes()).hexdigest(),
                         hashlib.sha256(second_out.read_bytes()).hexdigest())
        import zipfile
        with zipfile.ZipFile(out) as package:
            self.assertTrue(all(info.date_time == (1980, 1, 1, 0, 0, 0) for info in package.infolist()))
        manifest = wb.inspect_pptx(str(out))
        self.assertEqual(manifest["slide_count"], 6)
        picture = manifest["slides"][3]["pictures"][0]
        self.assertAlmostEqual(picture["geometry"]["width"] / picture["geometry"]["height"], 640 / 360, places=2)
        self.assertFalse(manifest["slides"][0]["shapes"][0]["autofit"])
        mapping = wb.build_map(self.deck, base_dir=str(self.root), pptx_path=str(out))
        self.assertEqual(mapping["pptx_sha256"], hashlib.sha256(out.read_bytes()).hexdigest())
        self.assertEqual(mapping["slides"][0]["evidence"][0]["source_sha256"],
                         hashlib.sha256(self.paper.read_bytes()).hexdigest())
        self.assertEqual(mapping["slides"][3]["visuals"][0]["image_pixels"], [640, 360])
        self.assertIn("speaker_notes", mapping["slides"][0])

    def test_narrative_order_audience_and_time_gates(self):
        broken = copy.deepcopy(self.deck)
        broken["narrative"]["contribution"] = ""
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "narrative_contract")["pass"])
        broken = copy.deepcopy(self.deck)
        broken["slides"][3]["duration_sec"] = 600
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "time_budget")["pass"])
        broken = copy.deepcopy(self.deck)
        broken["slides"][1]["section"], broken["slides"][2]["section"] = "method", "question"
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "narrative_order")["pass"])
        broken = copy.deepcopy(self.deck)
        broken["constraints"]["audience"] = ""
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "audience_constraints")["pass"])

    def test_numeric_quote_derivation_and_claim_coverage_gates(self):
        broken = copy.deepcopy(self.deck)
        broken["slides"][0]["bullets"][0] = "Measured synthetic endpoint is 5.0 mg"
        broken["slides"][0]["claims"][1]["text"] = "Measured synthetic endpoint is 5.0 mg"
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "quantitative_fidelity")["pass"])
        broken = copy.deepcopy(self.deck)
        del broken["slides"][0]["claims"][1]
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "claim_binding")["pass"])
        derived = copy.deepcopy(self.deck)
        derived["slides"][0]["bullets"][0] = "Derived synthetic endpoint is 5.0 mg"
        derived["slides"][0]["claims"][1].update(
            text="Derived synthetic endpoint is 5.0 mg", derivation="2 × the quoted 2.5 mg synthetic input")
        report = wb.build_validate(derived, strict=True, source_base=str(self.root))
        self.assertTrue(check(report, "quantitative_fidelity")["pass"], report)

    def test_visual_provenance_and_source_access_gates(self):
        broken = copy.deepcopy(self.deck)
        broken["slides"][3]["visuals"][0]["attribution"] = "external"
        broken["slides"][3]["visuals"][0]["credit"] = ""
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "visual_binding")["pass"])
        broken = copy.deepcopy(self.deck)
        broken["slides"][0]["evidence"][0]["source"] = str(self.root / "absent.pdf")
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "source_access")["pass"])
        broken = copy.deepcopy(self.deck)
        broken["slides"][3]["visuals"][0]["evidence_ids"] = ["wrong"]
        report = wb.build_validate(broken, strict=True, source_base=str(self.root))
        self.assertFalse(check(report, "visual_binding")["pass"])

    def test_template_structure_edit_multiline_and_optimistic_lock(self):
        base = self.root / "base.pptx"
        wb.write_pptx(self.deck, str(base))
        before = wb.inspect_pptx(str(base))
        edits = {"expected_sha256": before["sha256"], "expected_template_hashes": before["template_hashes"],
                 "expected_slide_count": 6, "operations": [
                     {"op": "duplicate_slide", "slide": 2, "position": 7},
                     {"op": "set_notes", "slide": 7,
                      "text": "New duplicate notes with a transition and source paragraph 2 for backup."},
                     {"op": "delete_slide", "slide": 6}, {"op": "move_slide", "slide": 1, "position": 2},
                     {"op": "set_text", "slide": 2, "shape": "Title", "text": "Edited synthetic title"},
                     {"op": "set_text", "slide": 2, "shape": "Claim bullets",
                      "text": "First synthetic point\nSecond synthetic point"}]}
        out = self.root / "edited.pptx"
        report = wb.edit_pptx(str(base), edits, str(out))
        self.assertTrue(report["template_preserved"])
        self.assertEqual(report["slide_count"], 6)
        after = wb.inspect_pptx(str(out))
        self.assertEqual(before["template_hashes"], after["template_hashes"])
        title = next(s for s in after["slides"][1]["shapes"] if s["name"] == "Title")
        body = next(s for s in after["slides"][1]["shapes"] if s["name"] == "Claim bullets")
        self.assertEqual(title["text"], "Edited synthetic title")
        self.assertEqual(body["paragraphs"], ["First synthetic point", "Second synthetic point"])
        self.assertTrue(wb.diff_decks(str(base), str(out))["changed_slides"])
        locked = self.root / "locked.pptx"
        with self.assertRaises(ValueError):
            wb.edit_pptx(str(base), {"expected_sha256": "0" * 64, "operations": []}, str(locked))
        self.assertFalse(locked.exists())

    def test_edit_image_uses_contain_box_by_default(self):
        base = self.root / "image-base.pptx"
        wb.write_pptx(self.deck, str(base))
        out = self.root / "image-edited.pptx"
        wb.edit_pptx(str(base), {"operations": [{"op": "insert_image", "slide": 2, "path": str(self.figure),
                      "source": "synthetic image", "left": 1, "top": 2, "width": 2, "height": 2}]}, str(out))
        picture = wb.inspect_pptx(str(out))["slides"][1]["pictures"][0]
        self.assertAlmostEqual(picture["geometry"]["width"] / picture["geometry"]["height"], 640 / 360, places=2)
        self.assertAlmostEqual(picture["geometry"]["width"], 2, places=2)
        self.assertAlmostEqual(picture["geometry"]["height"], 1.125, places=2)

    def test_unverified_source_remains_partial(self):
        self.deck["slides"][0]["evidence"][0]["verification"] = "unverified"
        self.spec.write_text(json.dumps(self.deck), encoding="utf-8")
        output = self.root / "partial"
        with mock.patch.object(wb, "build_render", side_effect=RuntimeError("synthetic render stop")):
            result = wb.run_case(str(self.case), str(self.task), str(self.spec), str(output),
                                 values_path=str(self.values))
        self.assertEqual(result["status"], "partial")
        self.assertTrue((output / "result.json").is_file())
        self.assertIn("source_verification", " ".join(result["errors"]))
        self.assertIn("synthetic render stop", " ".join(result["errors"]))

    def test_failure_writes_contract_and_clears_stale_outputs(self):
        output = self.root / "failed"
        output.mkdir()
        for name in ("deck.pptx", "deck.pdf", "deck-1.png", "mapping.json", "validation.json"):
            (output / name).write_bytes(b"stale synthetic sentinel")
        result = wb.run_case(str(self.case), str(self.task), str(self.root / "missing.json"), str(output))
        self.assertEqual(result["status"], "failed")
        for field in json.loads(self.case.read_text())["output_contract"]:
            self.assertIn(field, result)
        self.assertIn("summary", result["missing_output_fields"])
        for name in ("deck.pptx", "deck.pdf", "deck-1.png", "mapping.json", "validation.json"):
            self.assertFalse((output / name).exists())
        placeholder_values = self.root / "placeholder-values.json"
        placeholder_values.write_text(json.dumps({"summary": "<TBD>"}), encoding="utf-8")
        placeholder = wb.run_case(str(self.case), str(self.task), str(self.root / "missing.json"),
                                  str(self.root / "failed-placeholder"), values_path=str(placeholder_values))
        self.assertIn("summary", placeholder["missing_output_fields"])
        invalid_spec = self.root / "invalid-spec.json"
        invalid_spec.write_text(json.dumps({"slides": []}), encoding="utf-8")
        failed_build = wb.run_case(str(self.case), str(self.task), str(invalid_spec),
                                   str(self.root / "failed-build"), values_path=str(self.values))
        self.assertEqual(failed_build["status"], "failed")
        self.assertTrue(all(Path(path).exists() for path in failed_build["artifacts"].values()),
                        failed_build["artifacts"])

    def test_review_is_hash_bound_and_requires_narrative_checks(self):
        deck_path = self.root / "review.pptx"
        wb.write_pptx(self.deck, str(deck_path))
        mapping_path = self.root / "mapping.json"
        mapping_path.write_text(json.dumps(wb.build_map(self.deck, pptx_path=str(deck_path))), encoding="utf-8")
        render = {"pptx_sha256": hashlib.sha256(deck_path.read_bytes()).hexdigest(),
                  "pngs": [str(self.figure)]}
        scaffold = wb.build_review_scaffold(str(deck_path), str(mapping_path), render)
        self.assertFalse(wb.validate_review(scaffold, render, 1, str(mapping_path))["pass"])
        # This exercises the validator only; it is not a saved visual-inspection attestation.
        valid = complete_test_review(scaffold)
        self.assertTrue(wb.validate_review(valid, render, 1, str(mapping_path))["pass"])
        valid["pptx_sha256"] = "0" * 64
        self.assertFalse(wb.validate_review(valid, render, 1, str(mapping_path))["pass"])

    def test_missing_render_tools_cannot_leave_stale_previews(self):
        source = self.root / "source.pptx"
        wb.write_pptx(self.deck, str(source))
        stale_pdf = self.root / "stale.pdf"
        stale_png = self.root / "stale-1.png"
        stale_pdf.write_bytes(b"%PDF stale synthetic sentinel")
        stale_png.write_bytes(b"stale synthetic sentinel")
        with mock.patch.object(wb.shutil, "which", return_value=None):
            with self.assertRaises(RuntimeError):
                wb.build_render(str(source), str(self.root / "stale"))
        self.assertFalse(stale_pdf.exists())
        self.assertFalse(stale_png.exists())

    @unittest.skipUnless(RENDER_TOOLS, "real rendering tools unavailable")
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

    @unittest.skipUnless(RENDER_TOOLS, "real rendering tools unavailable")
    def test_real_case_pipeline_pdf_png_and_review_gate(self):
        output = self.root / "rendered"
        # A hand-written path must not replace the actual generated artifact in the contract.
        self.values.write_text(json.dumps({"summary": "Synthetic interface regression; not a case answer.",
                                           "editable_pptx": "/not/a/real/deck.pptx"}), encoding="utf-8")
        result = wb.run_case(str(self.case), str(self.task), str(self.spec), str(output),
                             values_path=str(self.values))
        self.assertEqual(result["status"], "partial")  # no source/narrative/visual review attestation
        self.assertEqual(result["missing_output_fields"], [])
        self.assertEqual(result["editable_pptx"], str((output / "deck.pptx").resolve()))
        self.assertTrue(Path(result["artifacts"]["deck"]).is_file())
        pdf = Path(result["artifacts"]["pdf"])
        self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
        render = json.loads((output / "render.json").read_text())
        self.assertEqual(render["page_count"], 6)
        self.assertEqual(len(render["pngs"]), 6)
        self.assertEqual(render["pptx_sha256"], hashlib.sha256(Path(result["artifacts"]["deck"]).read_bytes()).hexdigest())
        self.assertIn("libreoffice", render["software"])
        for image in render["pngs"]:
            self.assertGreater(wb._png_size(Path(image))[0], 1000)
        self.assertTrue(json.loads((output / "layout.json").read_text())["pass"])
        self.assertTrue(json.loads((output / "validation.json").read_text())["pass"])
        review_template = json.loads((output / "review.template.json").read_text())
        self.assertEqual(len(review_template["slides"]), 6)
        self.assertFalse(review_template["narrative_review"]["inspected"])
        review_path = self.root / "unreviewed.json"
        review_path.write_text(json.dumps(review_template), encoding="utf-8")
        second = wb.run_case(str(self.case), str(self.task), str(self.spec), str(output),
                             values_path=str(self.values), review_path=str(review_path))
        self.assertEqual(second["status"], "partial")
        review_output = json.loads((output / "review.json").read_text())
        self.assertFalse(review_output["pass"])
        self.assertEqual(len(review_output["slides"]), 6)
        self.assertIn("narrative_review", review_output)

    @unittest.skipUnless(RENDER_TOOLS, "real rendering tools unavailable")
    def test_real_template_edit_pipeline_pdf_png(self):
        base = self.root / "starting.pptx"
        wb.write_pptx(self.deck, str(base))
        before = wb.inspect_pptx(str(base))
        edited_deck = copy.deepcopy(self.deck)
        edited_deck["version"] = "v2"
        edited_deck["constraints"]["starting_deck"] = str(base)
        edited_deck["slides"][0]["title"] = "Synthetic study: adapted for reviewers"
        edited_deck["slides"][0]["claims"][0]["text"] = "Synthetic study: adapted for reviewers"
        edited_deck["slides"][0]["speaker_notes"] = (
            "Open with the audience verification goal, then move to the synthetic question; paragraph 1 is backup.")
        edited_deck["changes"] = [{"version": "v2", "slide": "s1", "reason": "synthetic audience adaptation",
                                   "before": "Synthetic study overview",
                                   "after": "Synthetic study: adapted for reviewers"}]
        spec = self.root / "edited-spec.json"
        spec.write_text(json.dumps(edited_deck), encoding="utf-8")
        edits = self.root / "edits.json"
        edits.write_text(json.dumps({"expected_sha256": before["sha256"],
            "expected_template_hashes": before["template_hashes"], "expected_slide_count": 6,
            "operations": [{"op": "set_text", "slide": 1, "shape": "Title",
                            "text": "Synthetic study: adapted for reviewers"},
                           {"op": "set_notes", "slide": 1, "text": edited_deck["slides"][0]["speaker_notes"]}]}),
            encoding="utf-8")
        output = self.root / "edited-render"
        result = wb.run_case(str(self.case), str(self.task), str(spec), str(output), base_path=str(base),
                             edits_path=str(edits), values_path=str(self.values))
        self.assertEqual(result["status"], "partial")  # deliberately no inspection attestation
        self.assertTrue(json.loads((output / "validation.json").read_text())["pass"])
        self.assertTrue(json.loads((output / "layout.json").read_text())["pass"])
        render = json.loads((output / "render.json").read_text())
        self.assertEqual(render["page_count"], 6)
        self.assertEqual(len(render["pngs"]), 6)
        after = wb.inspect_pptx(str(output / "deck.pptx"))
        self.assertEqual(before["template_hashes"], after["template_hashes"])
        self.assertIn(str(base.resolve()), {s["path"] for s in result["sources"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
