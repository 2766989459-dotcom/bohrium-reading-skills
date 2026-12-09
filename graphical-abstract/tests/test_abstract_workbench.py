#!/usr/bin/env python3
"""Real synthetic regressions; no official cases, answers, scores or whiteboards."""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "scripts" / "abstract_workbench.py"
SPEC = importlib.util.spec_from_file_location("abstract_workbench", str(TOOL))
WB = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WB)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        path.write_text(value, encoding="utf-8")
    else:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class AbstractWorkbenchRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="abstract-synthetic-"))
        self.input = self.tmp / "input"
        self.work = self.tmp / "work"
        self.output = self.tmp / "output"
        self.input.mkdir()
        self.case = {
            "case_id": "synthetic-abstract-not-official",
            "output_contract": {
                "case_id": "input identifier",
                "status": "honest run state",
                "editable_source": "editable SVG path",
                "export_files": "PNG and PDF deliverables",
                "evidence_sources": "verified source records",
                "data_mapping": "mapping JSON",
                "modification_record": "actual changes",
                "export_validation": "real export checks",
                "uncertainties": "limitations and uncertainty",
                "central_message": "source-bound take-home message",
                "custom_note": "explicit synthetic case-specific value",
            },
        }
        write(self.input / "case.json", self.case)
        write(self.input / "task.md", "Synthetic regression only: create an editable graphical abstract at 120 dpi.")
        write(self.input / "study.txt",
              "Study question: Does Kinase K affect Cell C?\n"
              "Cells were treated with Kinase inhibitor and viability was measured by Assay A.\n")
        write(self.input / "results.csv",
              "entity,metric,value,unit\nKinase K,abundance,2.5,fold\nViability,remaining viability,40,%\n")
        write(self.input / "conclusion.md",
              "These synthetic data support Kinase K as a candidate target in Cell C.")

    def tearDown(self):
        if os.environ.get("ABSTRACT_WORKBENCH_KEEP"):
            print("KEPT", self.tmp)
        else:
            shutil.rmtree(self.tmp)

    def generated_spec(self):
        return {
            "schema_version": WB.SCHEMA,
            "mode": "generate",
            "title": "Synthetic kinase study (interface regression only)",
            "sources": [
                {"id": "Q", "file": "study.txt",
                 "quote": "Study question: Does Kinase K affect Cell C?", "locator": {"lines": [1, 1]}},
                {"id": "M", "file": "study.txt",
                 "quote": "Cells were treated with Kinase inhibitor and viability was measured by Assay A.",
                 "locator": {"lines": [2, 2]}},
                {"id": "D1", "file": "results.csv", "quote": "Kinase K,abundance,2.5,fold",
                 "locator": {"lines": [2, 2]}},
                {"id": "D2", "file": "results.csv", "quote": "Viability,remaining viability,40,%",
                 "locator": {"lines": [3, 3]}},
                {"id": "C", "file": "conclusion.md",
                 "quote": "These synthetic data support Kinase K as a candidate target in Cell C."},
            ],
            "research_question": {"text": "Does Kinase K affect Cell C?", "source": "Q"},
            "central_message": {"text": "Kinase K is a candidate target in Cell C", "source": "C",
                                "supported_by": ["finding_kinase", "finding_viability"]},
            "panels": [
                {"id": "inputs", "role": "inputs", "order": 1, "title": "Inputs & question",
                 "text": "Cell C study system", "source": "Q", "entities": [
                     {"id": "cell", "label": "Cell C", "kind": "cell", "source": "Q"}]},
                {"id": "methods", "role": "methods", "order": 2, "title": "Methods",
                 "text": "Kinase inhibitor treatment and viability assay", "source": "M", "entities": [
                     {"id": "treatment", "label": "Kinase inhibitor", "kind": "method", "source": "M"},
                     {"id": "assay", "label": "Assay A", "kind": "method", "source": "M"}],
                 "relations": [{"id": "method_sequence", "from": "treatment", "to": "assay",
                                "type": "sequence", "direction": "forward", "source": "M"}]},
                {"id": "results", "role": "results", "order": 3, "title": "Core results",
                 "text": "Observed abundance and viability", "source": "D1", "entities": [
                     {"id": "kinase", "label": "Kinase K", "kind": "protein", "source": "D1"},
                     {"id": "viability", "label": "Viability", "kind": "other", "source": "D2"}],
                 "findings": [
                     {"id": "finding_kinase", "text": "Kinase K abundance: 2.5 fold", "data_ids": ["d_kinase"], "source": "D1"},
                     {"id": "finding_viability", "text": "Remaining viability: 40 %", "data_ids": ["d_viability"], "source": "D2"}]},
                {"id": "conclusion", "role": "conclusion", "order": 4, "title": "Bounded conclusion",
                 "text": "Candidate target in Cell C; not a general clinical claim", "source": "C",
                 "supported_by": ["finding_kinase", "finding_viability"], "entities": []},
            ],
            "relations": [
                {"id": "r_input_method", "from": "cell", "to": "treatment", "type": "sequence",
                 "direction": "forward", "source": "M"},
                {"id": "r_assay_kinase", "from": "assay", "to": "kinase", "type": "measurement",
                 "direction": "forward", "source": "D1"},
                {"id": "r_assay_viability", "from": "assay", "to": "viability", "type": "measurement",
                 "direction": "forward", "source": "D2"},
            ],
            "data_encoding": [
                {"id": "d_kinase", "entity": "kinase", "group": "abundance", "channel": "color",
                 "metric": "abundance", "value": 2.5, "unit": "fold", "source": "D1", "palette": "viridis"},
                {"id": "d_viability", "entity": "viability", "group": "viability", "channel": "length",
                 "metric": "remaining viability", "value": 40, "unit": "%", "source": "D2", "palette": "cividis",
                 "scale": {"domain_min": 0, "domain_max": 100}},
            ],
            "legend": [{"type": "sequence", "label": "sequence", "source": "M"},
                       {"type": "measurement", "label": "measurement", "source": "D1"}],
            "layout": {"width": 16, "height": 9, "dpi": 120, "auto_expand": True},
            "contract_values": {"custom_note": "Synthetic interface value; no biological claim beyond the fixture."},
        }

    def run_case(self, spec, expected=None, review=None, out=None):
        out = out or self.output
        write(self.work / "abstract_spec.json", spec)
        command = [sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
                   "--task", str(self.input / "task.md"), "--spec", str(self.work / "abstract_spec.json"),
                   "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(out)]
        if review:
            command += ["--visual-review", str(review)]
        proc = subprocess.run(command, capture_output=True, text=True, timeout=150)
        if expected is not None and proc.returncode != expected:
            self.fail("exit %s expected %s\nSTDOUT %s\nSTDERR %s" % (proc.returncode, expected, proc.stdout, proc.stderr))
        result = json.loads((out / "result.json").read_text(encoding="utf-8"))
        return proc, result

    def review_payload(self, result, passed=True):
        return {"passed": passed, "reviewer": "synthetic test reviewer after actual PNG inspection",
                "reviewed_png_sha256": result["export_checks"]["png"]["sha256"],
                "reviewed_svg_sha256": result["export_checks"]["svg"]["sha256"],
                "reviewed_pdf_sha256": result["export_checks"]["pdf"]["sha256"],
                "checks": {name: True for name in WB.REVIEW_ITEMS},
                "notes": "Synthetic software regression; not a scientific certification."}

    def test_complete_pipeline_real_exports_review_and_repeatability(self):
        _, first = self.run_case(self.generated_spec(), 3)
        self.assertEqual(first["status"], "partial")  # no visual review yet
        self.assertTrue(first["validation_pass"], first["validation"])
        self.assertTrue(first["export_checks"]["pass"], first["export_checks"])
        self.assertTrue(first["export_checks"]["pdf"]["all_fonts_embedded"])
        self.assertTrue(first["export_checks"]["pdf"]["pdf_preview_nonblank"])
        self.assertTrue(first["export_checks"]["png"]["nonblank"])
        self.assertTrue(first["export_checks"]["png"]["dpi_as_declared"])
        self.assertTrue(first["export_checks"]["pdf"]["dimensions_as_declared"])
        self.assertEqual(first["export_checks"]["png"]["expected_pixels"], [1920, 1080])
        for key in self.case["output_contract"]:
            self.assertIn(key, first)
            self.assertIsNotNone(first[key], key)
        svg = (self.output / "abstract.svg").read_text(encoding="utf-8")
        for token in ("layer-panel", "layer-entity", "layer-relation", "layer-central",
                      "layer-legend", "CENTRAL", "Kinase K", "2.5 fold"):
            self.assertIn(token, svg)
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping["central_message"]["supported_by"], ["finding_kinase", "finding_viability"])
        self.assertTrue(all(x["verified"] for x in mapping["central_message"]["source_bindings"]))
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["text_overlap"], [])
        self.assertEqual(report["text_overflow"], [])
        self.assertEqual(report["entity_label_overflow"], [])
        first_positions = copy.deepcopy(report["canvas"]["positions"])

        review = self.work / "visual_review.json"
        write(review, self.review_payload(first))
        _, second = self.run_case(self.generated_spec(), 0, review)
        self.assertEqual(second["status"], "success", second["uncertainty"])
        self.assertTrue(second["visual_review"]["pass"])
        self.assertFalse(second["scientific_judgement"]["scientific_correctness_claimed_by_validation_or_export_pass"])
        report2 = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report2["canvas"]["positions"], first_positions)
        self.assertTrue(second["output_contract_coverage"]["all_fields_meaningfully_populated"])

        stale = self.review_payload(second)
        stale["reviewed_png_sha256"] = "0" * 64
        write(review, stale)
        _, third = self.run_case(self.generated_spec(), 3, review)
        self.assertEqual(third["status"], "partial")
        self.assertFalse(third["visual_review"]["pass"])

    def test_narrative_requires_source_bound_central_message_and_result_support(self):
        spec = self.generated_spec()
        spec["central_message"]["supported_by"] = ["not_a_result"]
        _, result = self.run_case(spec, 3)
        check = next(c for c in result["validation"]["checks"] if c["name"] == "central_message_evidence_chain")
        self.assertFalse(check["pass"])
        self.assertIn("not_a_result", " ".join(check["items"]))
        self.assertTrue((self.output / "abstract.svg").is_file())

        no_question = self.generated_spec()
        no_question["research_question"] = {"text": "", "source": "Q"}
        _, result2 = self.run_case(no_question, 3, out=self.tmp / "no-question")
        self.assertFalse(next(c for c in result2["validation"]["checks"]
                              if c["name"] == "central_message_evidence_chain")["pass"])

    def test_numeric_value_unit_and_group_coherence_are_enforced(self):
        bad = self.generated_spec()
        bad["data_encoding"][0]["value"] = 99
        _, result = self.run_case(bad, 3)
        check = next(c for c in result["validation"]["checks"] if c["name"] == "data_value_binding")
        self.assertFalse(check["pass"])
        self.assertIn("99", " ".join(check["items"]))

        mixed = self.generated_spec()
        mixed["data_encoding"][1]["group"] = "abundance"
        _, result2 = self.run_case(mixed, 3, out=self.tmp / "mixed-group")
        check2 = next(c for c in result2["validation"]["checks"] if c["name"] == "data_encoding")
        self.assertFalse(check2["pass"])
        self.assertTrue(any("mix channels" in x for x in check2["items"]))

    def test_area_brightness_and_label_channels_have_real_editable_marks(self):
        spec = self.generated_spec()
        spec["data_encoding"] = [
            {"id": "d_area", "entity": "kinase", "group": "area_group", "channel": "area",
             "metric": "abundance", "value": 2.5, "unit": "fold", "source": "D1", "palette": "viridis"},
            {"id": "d_label", "entity": "kinase", "group": "label_group", "channel": "label",
             "metric": "abundance", "value": 2.5, "unit": "fold", "source": "D1", "palette": "viridis"},
            {"id": "d_brightness", "entity": "viability", "group": "bright_group", "channel": "brightness",
             "metric": "remaining viability", "value": 40, "unit": "%", "source": "D2", "palette": "cividis"},
        ]
        spec["panels"][2]["findings"][0]["data_ids"] = ["d_area", "d_label"]
        spec["panels"][2]["findings"][1]["data_ids"] = ["d_brightness"]
        prefix = self.tmp / "channels" / "abstract"
        report = WB.render_generated(spec, prefix)
        svg = Path(str(prefix) + ".svg").read_text(encoding="utf-8")
        self.assertIn("data--d_area-area", svg)
        self.assertIn("abundance: 2.5 fold", svg)
        self.assertIn("bright_group", svg)
        self.assertIn("area_group", svg)
        self.assertIn("layer-data", svg)
        self.assertEqual(report["content_overflow"], [])
        checks = WB.check_exports(prefix, report, self.tmp / "channels-work", True)
        self.assertTrue(checks["pass"], checks)

    def test_missing_unverified_sources_and_unmapped_contract_are_honest(self):
        bad = self.generated_spec()
        bad["sources"][0]["quote"] = "This quote is absent from the fixture."
        _, result = self.run_case(bad, 3)
        self.assertEqual(result["source_summary"]["unverified"], 1)
        self.assertFalse(next(c for c in result["validation"]["checks"] if c["name"] == "source_binding")["pass"])

        missing = self.generated_spec()
        missing["panels"][0]["entities"][0]["source"] = "unregistered"
        _, result2 = self.run_case(missing, 3, out=self.tmp / "missing-source")
        self.assertGreaterEqual(result2["source_summary"]["missing"], 1)

        unmapped = self.generated_spec()
        del unmapped["contract_values"]["custom_note"]
        _, result3 = self.run_case(unmapped, 3, out=self.tmp / "unmapped-contract")
        self.assertIn("custom_note", result3)
        self.assertIsNone(result3["custom_note"])
        self.assertIn("custom_note", result3["output_contract_coverage"]["unmapped"])

    def test_explicit_overlapping_positions_are_detected_not_hidden(self):
        spec = self.generated_spec()
        spec["layout"]["positions"] = {"treatment": {"x": 0.5, "y": 0.5}, "assay": {"x": 0.5, "y": 0.5}}
        _, result = self.run_case(spec, 3)
        overlap = next(c for c in result["validation"]["checks"] if c["name"] == "entity_overlap")
        self.assertFalse(overlap["pass"])
        self.assertTrue(overlap["items"])
        self.assertEqual(result["status"], "partial")

    def test_actual_pdf_source_without_preextracted_answer_layer(self):
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig = plt.figure(figsize=(6, 2))
        fig.text(0.05, 0.5, "Study question: Does Kinase K affect Cell C?", fontsize=11)
        fig.savefig(str(self.input / "paper.pdf"), format="pdf", metadata={"CreationDate": None})
        plt.close(fig)
        spec = self.generated_spec()
        spec["sources"].append({"id": "PDF", "file": "paper.pdf", "page": 1,
                                "quote": "Study question: Does Kinase K affect Cell C?"})
        spec["research_question"]["source"] = "PDF"
        _, result = self.run_case(spec, 3)
        pdf_source = next(s for s in result["sources"] if s["id"] == "PDF")
        self.assertTrue(pdf_source["verified"], pdf_source)
        self.assertIn(pdf_source["extractor"], ("pypdf", "pdftotext"))

    def test_real_image_observation_binds_bytes_and_region_not_numeric_data(self):
        from PIL import Image
        Image.new("RGB", (80, 40), (20, 120, 200)).save(str(self.input / "figure03.png"))
        record = {"id": "F3", "file": "figure03.png",
                  "observation": "Synthetic blue rectangle used only to test visual source binding.",
                  "locator": {"region": [0, 0, 0.5, 1], "normalized": True}}
        binder = WB.SourceBinder({"sources": [record]}, self.input)
        source = binder.verify_all()["sources"][0]
        self.assertTrue(source["verified"], source)
        self.assertEqual(source["resolved_region_pixels"], [0.0, 0.0, 40.0, 40.0])
        self.assertIn("scientific interpretation", source["verified_scope"])
        bad = copy.deepcopy(record)
        bad["locator"]["region"] = [0, 0, 2, 1]
        bad_source = WB.SourceBinder({"sources": [bad]}, self.input).verify_all()["sources"][0]
        self.assertFalse(bad_source["verified"])

    def edit_spec(self):
        # A pure supplied-SVG edit does not invent a new scientific central message.
        self.case["output_contract"].pop("central_message", None)
        write(self.input / "case.json", self.case)
        svg = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="420" height="160" viewBox="0 0 420 160">
  <!-- retained comment -->
  <g id="layer-panel"><rect id="panel_box" x="20" y="25" width="230" height="95" style="fill:#eeeeee;stroke:#222222"/>
  <text id="old_label" x="40" y="70" font-family="DejaVu Sans" font-size="18">OldName</text></g>
  <g id="layer-legend"><text id="untouched" x="280" y="70">Keep me</text></g>
</svg>"""
        write(self.input / "supplied.svg", svg)
        write(self.input / "revision.txt",
              "The curated synthetic label is NewName.\nThe requested panel color is #ddeeff.\nMove old_label by 5 -2 for spacing.\n")
        return {
            "schema_version": WB.SCHEMA, "mode": "edit", "source_svg": "supplied.svg",
            "source_svg_sha256": WB.sha256_file(self.input / "supplied.svg"), "atomic": True,
            "sources": [
                {"id": "LABEL", "file": "revision.txt", "quote": "The curated synthetic label is NewName.", "locator": {"lines": [1, 1]}},
                {"id": "COLOR", "file": "revision.txt", "quote": "The requested panel color is #ddeeff.", "locator": {"lines": [2, 2]}},
                {"id": "MOVE", "file": "revision.txt", "quote": "Move old_label by 5 -2 for spacing.", "locator": {"lines": [3, 3]}},
            ],
            "operations": [
                {"id": "rename", "op": "set_text", "target": "old_label", "expected": "OldName", "value": "NewName",
                 "reason": "Apply curated label", "source": "LABEL"},
                {"id": "fill", "op": "set_style", "target": "panel_box", "name": "fill", "expected": "#eeeeee",
                 "value": "#ddeeff", "reason": "Apply requested panel color", "source": "COLOR"},
                {"id": "move", "op": "move", "target": "old_label", "dx": 5, "dy": -2, "expected_transform": "",
                 "reason": "Requested spacing adjustment", "source": "MOVE"},
            ],
            "contract_values": {"custom_note": "Synthetic source-preserving edit."},
        }

    def test_actual_svg_edit_preserves_non_targets_and_reexports(self):
        spec = self.edit_spec()
        original_hash = WB.sha256_file(self.input / "supplied.svg")
        _, first = self.run_case(spec, 3)
        self.assertEqual(WB.sha256_file(self.input / "supplied.svg"), original_hash)
        self.assertTrue(first["export_checks"]["pass"], first["export_checks"])
        edited = (self.output / "abstract.svg").read_text(encoding="utf-8")
        self.assertIn("NewName", edited)
        self.assertNotIn(">OldName<", edited)
        self.assertIn("#ddeeff", edited)
        self.assertIn("Keep me", edited)
        self.assertIn("retained comment", edited)
        self.assertIn("translate(5 -2)", edited)
        history = json.loads((self.output / "changes.json").read_text(encoding="utf-8"))
        self.assertEqual(len(history["edit_operations"]), 3)
        self.assertTrue(history["source_preservation"]["pass"])
        self.assertEqual(history["source_preservation"]["unexpected_direct_node_changes"], [])
        root = ET.parse(str(self.output / "abstract.svg")).getroot()
        texts = {e.attrib.get("id"): e.text for e in root.iter() if e.tag.endswith("text")}
        self.assertEqual(texts["untouched"], "Keep me")
        review = self.work / "edit_review.json"
        review_data = self.review_payload(first)
        # ImageMagick PDF bytes can contain a fresh timestamp on each conversion;
        # PNG+SVG bind the reviewed source/preview, while PDF is still inspected.
        review_data.pop("reviewed_pdf_sha256")
        write(review, review_data)
        _, second = self.run_case(spec, 0, review)
        self.assertEqual(second["status"], "success", second["uncertainty"])

    def test_atomic_rollback_and_failed_contract_result(self):
        spec = self.edit_spec()
        spec["operations"][1]["expected"] = "#000000"
        original_hash = WB.sha256_file(self.input / "supplied.svg")
        _, result = self.run_case(spec, 2)
        self.assertEqual(result["status"], "failed")
        self.assertFalse((self.output / "abstract.svg").exists())
        self.assertEqual(WB.sha256_file(self.input / "supplied.svg"), original_hash)
        history = json.loads((self.output / "changes.json").read_text(encoding="utf-8"))
        self.assertEqual(history["edit_operations"], [])
        self.assertTrue(result["output_contract_coverage"]["all_fields_present"])

    def test_missing_spec_and_unjudgeable_are_distinct(self):
        proc = subprocess.run([sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
                               "--task", str(self.input / "task.md"), "--spec", str(self.work / "absent.json"),
                               "--input-root", str(self.input), "--work-dir", str(self.work),
                               "--out-dir", str(self.output)], capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["output_contract_coverage"]["all_fields_present"])

        spec = self.generated_spec()
        spec["unjudgeable"] = True
        spec["unjudgeable_reason"] = "Synthetic conflict: sources support incompatible central messages."
        _, unjudgeable = self.run_case(spec, 4, out=self.tmp / "unjudgeable")
        self.assertEqual(unjudgeable["status"], "unjudgeable")
        self.assertIn("incompatible", " ".join(unjudgeable["uncertainty"]))
        self.assertFalse((self.tmp / "unjudgeable" / "abstract.svg").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
