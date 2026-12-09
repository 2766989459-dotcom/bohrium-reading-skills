#!/usr/bin/env python3
"""Synthetic integration tests; creates runtime binaries only in a temporary directory."""
from __future__ import annotations

import json
import shutil
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from ppt_workbench import (  # noqa: E402
    NS_A, NS_P, _read_rels, _slide_parts, _template_hashes, build_render, build_validate,
    diff_decks, edit_pptx, finalize_delivery, inspect_pptx, write_pptx,
)
from accessibility_workbench import audit_accessibility, contrast_ratio  # noqa: E402
from template_workbench import audit_deck, fit_images, instantiate_template, profile_template  # noqa: E402


def make_png(path: Path, width: int = 800, height: int = 400) -> None:
    """Write a real RGB PNG with a simple deterministic border, stdlib only."""
    rows = []
    for y in range(height):
        row = bytearray([0])
        for x in range(width):
            border = x < 8 or y < 8 or x >= width - 8 or y >= height - 8
            row.extend((20, 60, 140) if border else (245, 247, 250))
        rows.append(bytes(row))
    def chunk(kind: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def make_template(path: Path) -> None:
    seed = path.with_name("seed.pptx")
    write_pptx({"slides": [{"title": "Template example must be removed", "bullets": ["example"],
                            "speaker_notes": "example"}]}, str(seed))
    layout = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="obj">
<p:cSld name="Title and Content"><p:spTree>
<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>
<p:sp><p:nvSpPr><p:cNvPr id="2" name="Title Placeholder"/><p:cNvSpPr/><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="838200" y="365125"/><a:ext cx="10515600" cy="900000"/></a:xfrm></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr sz="2800" b="1"/><a:t>Template title</a:t></a:r></a:p></p:txBody></p:sp>
<p:sp><p:nvSpPr><p:cNvPr id="3" name="Body Placeholder"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:pPr marL="342900" indent="-285750"/><a:r><a:rPr sz="2000"/><a:t>Template body</a:t></a:r></a:p></p:txBody></p:sp>
</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'''
    with zipfile.ZipFile(seed) as archive:
        data = {name: archive.read(name) for name in archive.namelist()}
    data["ppt/slideLayouts/slideLayout1.xml"] = layout.encode("utf-8")
    master_part = "ppt/slideMasters/slideMaster1.xml"
    master = data[master_part].decode("utf-8")
    master_body = '''<p:sp><p:nvSpPr><p:cNvPr id="8" name="Master Body"/><p:cNvSpPr/><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr><p:spPr><a:xfrm><a:off x="838200" y="1500000"/><a:ext cx="6000000" cy="4000000"/></a:xfrm></p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:rPr sz="2000"/><a:t>Master body</a:t></a:r></a:p></p:txBody></p:sp>'''
    master = master.replace("</p:spTree>", master_body + "</p:spTree>", 1)
    data[master_part] = master.encode("utf-8")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, blob in data.items():
            archive.writestr(name, blob)


class WorkbenchIntegrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory(prefix="template-skill-selftest-")
        cls.root = Path(cls.temporary.name)
        cls.template = cls.root / "template.pptx"
        cls.image = cls.root / "figure.png"
        make_template(cls.template)
        make_png(cls.image)
        slides = []
        for index, section in enumerate(("question", "method", "result", "conclusion"), start=1):
            slide = {"id": f"s{index}", "section": section, "layout": "Title and Content",
                     "title": f"{section.title()} claim", "bullets": ["Synthetic source-bound point"],
                     "evidence": [{"type": "section", "ref": section, "source": f"synthetic section {index}"}],
                     "speaker_notes": f"Transition to {section}.\nCite synthetic section {index}; do not extrapolate."}
            if section == "result":
                slide["visuals"] = [{"kind": "original", "ref": "Fig S1", "source": "synthetic figure",
                                     "caption": "Synthetic test figure; no scientific measurement",
                                     "image": str(cls.image), "left": 7.3, "top": 1.6,
                                     "width": 4.0, "height": 4.0}]
            slides.append(slide)
        cls.spec = {"version": "v1", "paper": {"source": "synthetic-material.txt"},
                    "constraints": {"max_slides": 4}, "slides": slides, "changes": []}
        cls.spec_path = cls.root / "spec.json"
        cls.spec_path.write_text(json.dumps(cls.spec), encoding="utf-8")
        cls.case_path = cls.root / "case.json"
        cls.case_path.write_text(json.dumps({"case_id": "SYNTHETIC-SELFTEST",
            "output_contract": ["case_id", "status", "editable_source", "export_artifact",
                                "content_map", "compliance_checks", "exceptions"]}), encoding="utf-8")
        cls.deck = cls.root / "deck.pptx"
        cls.instantiation = instantiate_template(str(cls.template), cls.spec, str(cls.deck))
        cls.instantiation_path = cls.root / "instantiation-input.json"
        cls.instantiation_path.write_text(json.dumps(cls.instantiation), encoding="utf-8")
        cls.manifest = inspect_pptx(str(cls.deck))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.temporary.cleanup()

    def test_template_native_placeholders_notes_and_example_removal(self) -> None:
        self.assertEqual(self.manifest["slide_count"], 4)
        self.assertEqual(self.instantiation["template_example_slides_removed"], 1)
        self.assertTrue(self.instantiation["placeholder_inheritance_complete"])
        self.assertEqual(self.manifest["template_hashes"], inspect_pptx(str(self.template))["template_hashes"])
        for slide in self.manifest["slides"]:
            self.assertEqual(slide["layout"], "ppt/slideLayouts/slideLayout1.xml")
            placeholders = {(s["placeholder"], s["placeholder_index"]) for s in slide["shapes"] if s["placeholder"]}
            self.assertIn(("title", None), placeholders)
            self.assertIn(("body", "1"), placeholders)
            self.assertIn("Transition to", slide["speaker_notes"])
            self.assertNotIn("Template example must be removed", "".join(s["text"] for s in slide["shapes"]))
        profile = profile_template(str(self.template))
        body = next(p for p in profile["layouts"][0]["placeholders"] if p["type"] == "body")
        self.assertEqual(body["geometry_source"], "master")
        self.assertEqual(body["box_emu"]["x"], 838200)
        inherited = self.instantiation["slides"][0]["placeholder_inheritance"]
        self.assertIn("ppt/slideMasters/slideMaster1.xml", inherited[1]["inheritance_chain"])
        notes_shape = next(s for s in self.manifest["slides"][0]["shapes"] if s["placeholder"] == "body")
        self.assertEqual(len(notes_shape["paragraphs"]), 1)  # slide body; notes paragraphs checked after edit below

    def test_repeat_instantiation_is_byte_reproducible(self) -> None:
        second = self.root / "second.pptx"
        report = instantiate_template(str(self.template), self.spec, str(second))
        self.assertEqual(report["output_sha256"], self.instantiation["output_sha256"])
        self.assertEqual(second.read_bytes(), self.deck.read_bytes())

    def test_default_image_contain_and_hard_audit(self) -> None:
        image = self.instantiation["images"][0]
        self.assertEqual(image["source_pixels"], [800, 400])
        box = image["actual_box_emu"]
        self.assertAlmostEqual(box["cx"] / box["cy"], 2.0, places=3)
        self.assertLess(box["cy"], image["requested_box_emu"]["cy"])
        audit = audit_deck(str(self.deck), str(self.template))
        self.assertTrue(audit["hard_checks_pass"])
        self.assertTrue(next(c for c in audit["checks"] if c["name"] == "speaker_notes")["pass"])
        self.assertTrue(build_validate(self.spec)["pass"])

    def test_edit_fit_diff_and_broken_image_detection(self) -> None:
        edits = {"expected_template_hashes": self.manifest["template_hashes"], "operations": [
            {"op": "replace_text", "slide": 1, "old": "Question claim", "new": "Question revised"},
            {"op": "set_notes", "slide": 1, "text": "First line\nSecond line"},
            {"op": "insert_image", "slide": 2, "path": str(self.image), "name": "stretch-test",
             "source": "synthetic figure", "left": 8, "top": 2, "width": 2, "height": 2, "fit": "stretch"}]}
        edited = self.root / "edited.pptx"
        report = edit_pptx(str(self.deck), edits, str(edited))
        self.assertTrue(report["template_preserved"])
        repeated = self.root / "edited-repeat.pptx"
        edit_pptx(str(self.deck), edits, str(repeated))
        self.assertEqual(repeated.read_bytes(), edited.read_bytes())
        stretched = audit_deck(str(edited), str(self.template))
        self.assertFalse(next(c for c in stretched["checks"] if c["name"] == "image_aspect_ratio")["pass"])
        fitted = self.root / "fitted.pptx"
        fit_images(str(edited), {"operations": [{"slide": 2, "picture": "stretch-test",
                   "left": 8, "top": 2, "width": 2, "height": 2}]}, str(fitted))
        self.assertTrue(audit_deck(str(fitted), str(self.template))["hard_checks_pass"])
        edited_manifest = inspect_pptx(str(fitted))
        self.assertIn("First line\nSecond line", edited_manifest["slides"][0]["speaker_notes"])
        self.assertTrue(diff_decks(str(self.deck), str(fitted))["changed_slides"])
        broken = self.root / "broken.pptx"
        with zipfile.ZipFile(self.deck) as archive:
            data = {n: archive.read(n) for n in archive.namelist() if not n.endswith("/")}
        data.pop("ppt/media/image1.png")
        with zipfile.ZipFile(broken, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, blob in data.items():
                archive.writestr(name, blob)
        broken_audit = audit_deck(str(broken), str(self.template))
        self.assertFalse(broken_audit["hard_checks_pass"])
        self.assertFalse(next(c for c in broken_audit["checks"] if c["name"] == "image_relationships")["pass"])

    def test_graceful_fallback_default_and_strict_native_opt_in(self) -> None:
        blank = self.root / "seed.pptx"
        blank_spec = {**self.spec, "slides": [{**slide, "layout": "Blank"} for slide in self.spec["slides"]]}
        fallback_path = self.root / "fallback.pptx"
        fallback = instantiate_template(str(blank), blank_spec, str(fallback_path))
        self.assertTrue(fallback_path.is_file())
        self.assertTrue(fallback["native_layout_inheritance_complete"])
        self.assertFalse(fallback["placeholder_inheritance_complete"])
        self.assertEqual(len(fallback["textbox_fallbacks"]), 8)
        self.assertEqual(fallback["fallback_policy"], "graceful-explicit-textbox-default")
        with self.assertRaisesRegex(ValueError, "no requested title placeholder"):
            instantiate_template(str(blank), {**blank_spec, "require_native_placeholders": True},
                                 str(self.root / "must-not-exist.pptx"))
        self.assertFalse((self.root / "must-not-exist.pptx").exists())

    def test_deterministic_accessibility_audits(self) -> None:
        baseline = audit_accessibility(str(self.deck))
        self.assertTrue(next(c for c in baseline["checks"] if c["name"] == "alt_text")["pass"])
        self.assertTrue(next(c for c in baseline["checks"] if c["name"] == "contrast")["pass"])
        self.assertAlmostEqual(contrast_ratio("000000", "FFFFFF"), 21.0)
        decorative_path = self.root / "decorative.pptx"
        edit_pptx(str(self.deck), {"operations": [{"op": "insert_image", "slide": 2,
                  "path": str(self.image), "source": "synthetic non-informative border", "decorative": True,
                  "left": 10.8, "top": 6.0, "width": 1.0, "height": 0.5}]}, str(decorative_path))
        decorated = audit_accessibility(str(decorative_path))
        objects = decorated["slides"][1]["decorative_or_empty_objects"]
        self.assertTrue(any(row["decorative"] for row in objects))
        self.assertTrue(next(c for c in decorated["checks"] if c["name"] == "alt_text")["pass"])
        with zipfile.ZipFile(self.deck) as archive:
            data = {n: archive.read(n) for n in archive.namelist() if not n.endswith("/")}
        # Resolve the actual first slide rather than relying on its numeric part name.
        title_part = _slide_parts(data)[0]
        import xml.etree.ElementTree as ET
        root = ET.fromstring(data[title_part])
        rpr = root.find(f".//{{{NS_P}}}sp//{{{NS_P}}}txBody/{{{NS_A}}}p/{{{NS_A}}}r/{{{NS_A}}}rPr")
        self.assertIsNotNone(rpr)
        ET.SubElement(rpr, "{http://schemas.openxmlformats.org/drawingml/2006/main}solidFill")
        rpr[-1].append(ET.Element("{http://schemas.openxmlformats.org/drawingml/2006/main}srgbClr", {"val": "BBBBBB"}))
        data[title_part] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        result_part = next(part for part in _slide_parts(data) if b"Fig S1" in data[part])
        root = ET.fromstring(data[result_part])
        pic_prop = root.find(f".//{{{NS_P}}}pic//{{{NS_P}}}cNvPr")
        pic_prop.attrib.pop("descr", None)
        data[result_part] = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        bad = self.root / "accessibility-bad.pptx"
        with zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, blob in data.items():
                archive.writestr(name, blob)
        audited = audit_accessibility(str(bad))
        self.assertFalse(next(c for c in audited["checks"] if c["name"] == "alt_text")["pass"])
        self.assertFalse(next(c for c in audited["checks"] if c["name"] == "contrast")["pass"])
        reordered = self.root / "reordered.pptx"
        edit_pptx(str(self.deck), {"operations": [{"op": "set_reading_order", "slide": 1,
                  "order": ["Body Placeholder", "Title Placeholder"]}]}, str(reordered))
        reading = audit_accessibility(str(reordered))
        self.assertFalse(next(c for c in reading["checks"] if c["name"] == "reading_order")["pass"])

    def test_finalize_contract_and_failure_result(self) -> None:
        out = self.root / "delivery"
        result = finalize_delivery(str(self.case_path), str(self.deck), str(self.spec_path), str(out),
                                   template_path=str(self.template), instantiation_path=str(self.instantiation_path))
        self.assertEqual(result["status"], "success")  # core artifacts are complete; review is advisory by default
        self.assertTrue(result["delivery_complete"])
        self.assertTrue((out / "accessibility_audit.json").is_file())
        self.assertTrue((out / "instantiation.json").is_file())
        strict = finalize_delivery(str(self.case_path), str(self.deck), str(self.spec_path),
                                   str(self.root / "strict-delivery"), template_path=str(self.template),
                                   require_review=True)
        self.assertEqual(strict["status"], "partial")
        self.assertTrue(strict["compliance_checks"]["visual_review_required"])
        for field in json.loads(self.case_path.read_text())["output_contract"]:
            self.assertIn(field, result)
        self.assertTrue(result["compliance_checks"]["render_pass"])
        self.assertFalse(result["compliance_checks"]["visual_review_pass"])
        self.assertEqual(len(result["previews"]), 4)
        self.assertTrue(Path(result["export_artifact"]).is_file())
        self.assertTrue((out / "diff.json").is_file())
        custom_case = self.root / "custom-case.json"
        custom_case.write_text(json.dumps({"case_id": "SYNTHETIC-CUSTOM-CONTRACT",
            "output_contract": ["case_id", "status", "delivery_summary"]}), encoding="utf-8")
        overrides = self.root / "overrides.json"
        overrides.write_text(json.dumps({"delivery_summary": "synthetic contract override"}), encoding="utf-8")
        custom = finalize_delivery(str(custom_case), str(self.deck), str(self.spec_path),
                                   str(self.root / "custom-delivery"), overrides_path=str(overrides), render=False)
        self.assertEqual(custom["delivery_summary"], "synthetic contract override")
        self.assertFalse(any("delivery_summary" in item and "no verified value" in item for item in custom["exceptions"]))
        stale_review = self.root / "stale-review.json"
        stale_review.write_text(json.dumps({"deck_sha256": "0" * 64, "slides": [
            {"slide": i, "png": str(self.root / "custom-delivery" / f"deck-{i}.png"), "pass": True}
            for i in range(1, 5)]}), encoding="utf-8")
        stale = finalize_delivery(str(custom_case), str(self.deck), str(self.spec_path),
                                  str(self.root / "custom-delivery"), overrides_path=str(overrides),
                                  review_path=str(stale_review), render=False)
        self.assertTrue(any("deck_sha256" in item for item in stale["exceptions"]))
        bad_spec = self.root / "bad-spec.json"
        bad_spec.write_text(json.dumps({**self.spec, "slides": [
            {**slide, "title": "Unapplied title"} if i == 0 else slide
            for i, slide in enumerate(self.spec["slides"])]}), encoding="utf-8")
        misaligned = finalize_delivery(str(custom_case), str(self.deck), str(bad_spec),
                                       str(self.root / "misaligned-delivery"), render=False)
        self.assertFalse(misaligned["compliance_checks"]["content_validation_pass"])
        bad = finalize_delivery(str(self.case_path), str(self.root / "absent.pptx"), str(self.spec_path),
                                str(self.root / "failed-delivery"), template_path=str(self.template))
        self.assertEqual(bad["status"], "failed")
        self.assertTrue((self.root / "failed-delivery" / "result.json").is_file())

    @unittest.skipUnless(shutil.which("soffice") and shutil.which("pdftoppm"), "real render tools unavailable")
    def test_real_render_and_stale_preview_removal(self) -> None:
        stale = self.root / "rendered-99.png"
        stale.write_bytes(self.image.read_bytes())
        report = build_render(str(self.deck), str(self.root / "rendered"))
        self.assertEqual(report["pdf_pages"], 4)
        self.assertEqual(len(report["pngs"]), 4)
        self.assertFalse(stale.exists())
        for png in report["pngs"]:
            self.assertTrue(Path(png).is_file())
        repeated = build_render(str(self.deck), str(self.root / "rendered-repeat"))
        self.assertEqual(repeated["pdf_pages"], report["pdf_pages"])
        self.assertEqual(len(repeated["pngs"]), len(report["pngs"]))
        import hashlib
        self.assertEqual([hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in repeated["pngs"]],
                         [hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in report["pngs"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
