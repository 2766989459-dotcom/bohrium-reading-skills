#!/usr/bin/env python3
"""Synthetic regression tests for pathway_workbench; no platform cases or answers."""
import copy
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "pathway_workbench.py"
SPEC = importlib.util.spec_from_file_location("pathway_workbench", str(MODULE_PATH))
WORKBENCH = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(WORKBENCH)


class PathwayWorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pathway-v5-test-")
        self.root = Path(self.temp.name)
        self.input = self.root / "input"
        self.input.mkdir()
        (self.input / "mechanism.txt").write_text(
            "Receptor activates Kinase.\nKinase abundance is 2.5 fold.\n", encoding="utf-8")
        self.source = {
            "id": "S1", "file": "mechanism.txt", "quote": "Receptor activates Kinase.\nKinase abundance is 2.5 fold.",
            "locator": {"lines": [1, 2]},
        }

    def tearDown(self):
        self.temp.cleanup()

    def generated_spec(self):
        return {
            "schema_version": WORKBENCH.SCHEMA, "mode": "generate", "title": "Synthetic pathway",
            "sources": [copy.deepcopy(self.source)],
            "entities": [
                {"id": "receptor", "label": "Receptor", "canonical": "Receptor", "kind": "protein",
                 "role": "receptor", "compartment": "membrane", "source": "S1"},
                {"id": "kinase", "label": "Kinase", "canonical": "Kinase", "kind": "protein",
                 "compartment": "cytoplasm", "source": "S1"},
            ],
            "relations": [{"from": "receptor", "to": "kinase", "type": "activation",
                            "direction": "forward", "evidence_strength": "direct", "source": "S1"}],
            "compartments": [
                {"id": "membrane", "label": "Membrane", "order": 1, "source": "S1"},
                {"id": "cytoplasm", "label": "Cytoplasm", "order": 2, "source": "S1"},
            ],
            "data_encoding": [{"entity": "kinase", "metric": "abundance", "value": 2.5,
                                "unit": "fold", "source": "S1"}],
            "legend": [{"type": "activation", "label": "activation", "source": "S1"}],
            "layout": {"width": 8, "height": 5.5, "dpi": 120},
            "result_fields": {"custom_note": "synthetic interface value"},
        }

    def case(self):
        return {
            "case_id": "synthetic-regression",
            "output_contract": {
                "case_id": "input identifier", "status": "run state", "editable_source": "SVG",
                "png": "preview", "pdf": "vector export", "mapping": "evidence map",
                "validation": "checks", "sources": "source bindings", "changes": "history",
                "custom_note": "explicit case-specific value",
            },
        }

    def review_payload(self, result, passed=True):
        return {
            "passed": passed, "reviewer": "synthetic test reviewer",
            "reviewed_png_sha256": result["export_checks"]["png"]["sha256"],
            "reviewed_svg_sha256": result["export_checks"]["svg"]["sha256"],
            "checks": {name: True for name in WORKBENCH.REVIEW_ITEMS},
        }

    def test_csv_json_pdf_sources_and_values(self):
        csv_path = self.input / "values.csv"
        csv_path.write_text("entity,value,unit\nkinase,2.5,fold\n", encoding="utf-8")
        imported = WORKBENCH.import_table(str(csv_path), "entity", "value", "abundance", None,
                                           "CSV", unit_column="unit")
        self.assertEqual(imported["data_encoding"][0]["value"], 2.5)
        self.assertEqual(imported["data_encoding"][0]["source"], "CSV_row2")
        binder = WORKBENCH.SourceBinder({"sources": imported["sources"]}, self.input)
        report = binder.verify_all()
        self.assertTrue(report["all_verified"])
        self.assertEqual(report["sources"][0]["locator"], {"lines": [2, 2]})
        self.assertEqual(report["sources"][0]["sha256"], WORKBENCH.sha256_file(csv_path))

        json_path = self.input / "values.json"
        json_path.write_text(json.dumps({"rows": [{"entity": "kinase", "value": 2.5, "unit": "fold"}]}),
                             encoding="utf-8")
        imported_json = WORKBENCH.import_table(str(json_path), "entity", "value", "abundance", None,
                                                "JSON", unit_column="unit")
        json_binder = WORKBENCH.SourceBinder({"sources": imported_json["sources"]}, self.input)
        self.assertTrue(json_binder.verify_all()["all_verified"])

        if not (shutil.which("pdftotext") or importlib.util.find_spec("pypdf")):
            self.skipTest("No PDF text extractor available")
        import matplotlib.pyplot as plt
        fig = plt.figure(figsize=(4, 2))
        fig.text(0.1, 0.5, "Receptor activates Kinase.", fontsize=12)
        fig.savefig(str(self.input / "paper.pdf"), format="pdf", metadata={"CreationDate": None})
        plt.close(fig)
        pdf_binder = WORKBENCH.SourceBinder({"sources": [{
            "id": "PDF", "file": "paper.pdf", "quote": "Receptor activates Kinase.", "page": 1,
        }]}, self.input)
        pdf_result = pdf_binder.verify_all()["sources"][0]
        self.assertEqual(pdf_result["status"], "verified", pdf_result.get("error"))
        self.assertEqual(pdf_result["page_count"], 1)
        self.assertTrue(pdf_result["sha256"])

    def test_generation_contract_exports_and_hash_review(self):
        case_path = self.root / "case.json"
        case_path.write_text(json.dumps(self.case()), encoding="utf-8")
        spec_path = self.root / "spec.json"
        spec_path.write_text(json.dumps(self.generated_spec()), encoding="utf-8")
        output = self.root / "generated"
        first = WORKBENCH.run_pipeline(self.generated_spec(), str(case_path), str(output), str(self.input),
                                       str(self.root / "work"), task_path=None)
        self.assertEqual(first["status"], "success")
        self.assertFalse(first["visual_review_pass"])
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["visual_review"]["status"], "not_provided")
        self.assertIn("technical", result["status_scope"])
        self.assertTrue(result["export_checks"]["pass"], result["export_checks"])
        self.assertTrue(result["validation_pass"])
        self.assertEqual(result["source_summary"]["verified"], 1)
        for key in self.case()["output_contract"]:
            self.assertIn(key, result)
        for extension in ("svg", "png", "pdf"):
            self.assertGreater((output / ("pathway." + extension)).stat().st_size, 100)

        review_path = self.root / "visual_review.json"
        review_path.write_text(json.dumps(self.review_payload(result)), encoding="utf-8")
        second = WORKBENCH.run_pipeline(self.generated_spec(), str(case_path), str(output), str(self.input),
                                        str(self.root / "work"), str(review_path))
        self.assertEqual(second["status"], "success", second)
        final = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertTrue(final["visual_review"]["pass"])
        self.assertFalse(final["scientific_judgement"]["scientific_correctness_claimed_by_validation_or_export_pass"])
        self.assertTrue(final["output_contract_coverage"]["all_fields_present"])

        stale = self.review_payload(final)
        stale["reviewed_png_sha256"] = "0" * 64
        review_path.write_text(json.dumps(stale), encoding="utf-8")
        third = WORKBENCH.run_pipeline(self.generated_spec(), str(case_path), str(output), str(self.input),
                                       str(self.root / "work"), str(review_path))
        self.assertEqual(third["status"], "partial")
        self.assertFalse(third["visual_review_pass"])

    def test_advisory_sources_complete_and_strict_sources_fail(self):
        spec = self.generated_spec()
        spec["entities"][0]["source"] = "unregistered-label"
        binder = WORKBENCH.SourceBinder(spec, self.input)
        validation = WORKBENCH.build_validate(spec, binder)
        self.assertTrue(validation["pass"])
        self.assertFalse(validation["all_used_sources_verified"])
        source_check = next(x for x in validation["checks"] if x["name"] == "source_binding")
        self.assertEqual(source_check["severity"], "warning")
        self.assertIn("unregistered-label", source_check["items"])
        strict = copy.deepcopy(spec)
        strict["source_policy"] = "strict"
        self.assertFalse(WORKBENCH.build_validate(strict, WORKBENCH.SourceBinder(strict, self.input))["pass"])
        mapping = WORKBENCH.build_mapping(spec, binder)
        self.assertEqual(mapping["entities"][0]["source_bindings"][0]["status"], "missing")
        case_path = self.root / "missing-source-case.json"
        case_path.write_text(json.dumps(self.case()), encoding="utf-8")
        missing_output = self.root / "missing-source-run"
        missing_run = WORKBENCH.run_pipeline(spec, str(case_path), str(missing_output), str(self.input),
                                              str(self.root / "missing-source-work"))
        self.assertEqual(missing_run["status"], "success")
        missing_result = json.loads((missing_output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(missing_result["source_summary"]["missing"], 1)
        self.assertTrue(missing_result["validation_pass"])
        self.assertTrue(any("missing source" in x.lower() for x in missing_result["uncertainty"]))

        wrong = self.generated_spec()
        wrong["sources"][0]["quote"] = "This sentence is absent."
        wrong_validation = WORKBENCH.build_validate(wrong, WORKBENCH.SourceBinder(wrong, self.input))
        self.assertTrue(wrong_validation["pass"])
        self.assertEqual(wrong_validation["source_states"]["unverified"], ["S1"])
        wrong["source_policy"] = "strict"
        self.assertFalse(WORKBENCH.build_validate(wrong, WORKBENCH.SourceBinder(wrong, self.input))["pass"])

        absent = self.generated_spec()
        absent["sources"][0]["file"] = "absent.txt"
        absent_validation = WORKBENCH.build_validate(absent, WORKBENCH.SourceBinder(absent, self.input))
        self.assertEqual(absent_validation["source_states"]["missing"], ["S1"])

        bad_value = self.generated_spec()
        bad_value["data_encoding"][0]["value"] = 99.0
        value_validation = WORKBENCH.build_validate(bad_value, WORKBENCH.SourceBinder(bad_value, self.input))
        self.assertTrue(value_validation["pass"])
        value_check = next(x for x in value_validation["checks"] if x["name"] == "data_value_binding")
        self.assertEqual(value_check["severity"], "warning")
        self.assertIn("99.0", value_check["items"][0])
        bad_value["source_policy"] = "strict"
        self.assertFalse(WORKBENCH.build_validate(bad_value, WORKBENCH.SourceBinder(bad_value, self.input))["pass"])

    def edit_spec(self):
        svg = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="320" height="120" viewBox="0 0 320 120">
  <!-- retained comment -->
  <g id="layer-entity">
    <rect id="node_a" x="20" y="30" width="130" height="50" style="fill:#dddddd;stroke:#222222"/>
    <text id="label_a" x="85" y="60" text-anchor="middle">OldName</text>
  </g>
  <g id="layer-legend"><text id="legend_note" x="180" y="60">Keep me</text></g>
</svg>
"""
        (self.input / "supplied.svg").write_text(svg, encoding="utf-8")
        (self.input / "revision.txt").write_text(
            "The curated label is NewName.\nThe requested node color is #ff0000.\n", encoding="utf-8")
        return {
            "schema_version": WORKBENCH.SCHEMA, "mode": "edit", "source_svg": "supplied.svg",
            "source_svg_sha256": WORKBENCH.sha256_file(self.input / "supplied.svg"), "atomic": True,
            "sources": [
                {"id": "LABEL", "file": "revision.txt", "quote": "The curated label is NewName.", "locator": {"lines": [1, 1]}},
                {"id": "COLOR", "file": "revision.txt", "quote": "The requested node color is #ff0000.", "locator": {"lines": [2, 2]}},
            ],
            "operations": [
                {"id": "O1", "op": "set_text", "target": "label_a", "expected": "OldName", "value": "NewName",
                 "reason": "Apply the curated label", "source": "LABEL"},
                {"id": "O2", "op": "set_style", "target": "node_a", "name": "fill", "expected": "#dddddd",
                 "value": "#ff0000", "reason": "Apply the requested color", "source": "COLOR"},
            ],
        }

    def test_actual_svg_edit_preserves_non_targets_and_exports(self):
        spec = self.edit_spec()
        original_bytes = (self.input / "supplied.svg").read_bytes()
        output = self.root / "edited"
        binder = WORKBENCH.SourceBinder(spec, self.input)
        binder.verify_all()
        report = WORKBENCH.edit_svg(spec, binder, output / "pathway.svg")
        self.assertTrue(report["success"], report)
        WORKBENCH.export_edited_svg(output / "pathway.svg", output / "pathway", report)
        self.assertEqual(WORKBENCH.sha256_bytes(original_bytes), WORKBENCH.sha256_file(self.input / "supplied.svg"))
        self.assertTrue(report["preservation"]["ids_preserved"])
        self.assertEqual(report["preservation"]["unexpected_direct_node_changes"], [])
        root = ET.parse(str(output / "pathway.svg")).getroot()
        texts = {e.attrib.get("id"): e.text for e in root.iter() if e.tag.endswith("text")}
        self.assertEqual(texts["label_a"], "NewName")
        self.assertEqual(texts["legend_note"], "Keep me")
        self.assertEqual(len(report["applied_changes"]), 2)
        for change in report["applied_changes"]:
            self.assertTrue(all(x["verified"] for x in change["source_bindings"]))
            self.assertIn("old", change)
            self.assertIn("new", change)

        converters = importlib.util.find_spec("cairosvg") or shutil.which("inkscape") or shutil.which("rsvg-convert") or shutil.which("convert")
        if converters:
            self.assertTrue(report["exports"]["png"]["success"], report["exports"])
            self.assertTrue(report["exports"]["pdf"]["success"], report["exports"])
            checks = WORKBENCH.check_exports(output / "pathway", report, self.root / "edit-work", False)
            self.assertTrue((output / "pathway.png").read_bytes().startswith(b"\x89PNG"))
            self.assertTrue((output / "pathway.pdf").read_bytes().startswith(b"%PDF-"))
            self.assertTrue(checks["png"]["pass"], checks["png"])
            self.assertTrue(checks["pdf"]["pass"], checks["pdf"])

    def test_expected_old_failure_rolls_back_atomically(self):
        spec = self.edit_spec()
        spec["operations"][1]["expected"] = "#000000"
        original_bytes = (self.input / "supplied.svg").read_bytes()
        output = self.root / "rolled-back" / "pathway.svg"
        binder = WORKBENCH.SourceBinder(spec, self.input)
        binder.verify_all()
        report = WORKBENCH.edit_svg(spec, binder, output)
        self.assertFalse(report["success"])
        self.assertTrue(report["atomic_rollback"])
        self.assertEqual(report["applied_changes"], [])
        self.assertEqual(report["changes"], [])
        self.assertFalse(output.exists())
        self.assertEqual(WORKBENCH.sha256_bytes(original_bytes), WORKBENCH.sha256_file(self.input / "supplied.svg"))

        unsupported = self.edit_spec()
        unsupported["source_policy"] = "strict"
        unsupported["operations"][0]["value"] = "UnsourcedName"
        unsupported_output = self.root / "unsupported-edit" / "pathway.svg"
        unsupported_binder = WORKBENCH.SourceBinder(unsupported, self.input)
        unsupported_binder.verify_all()
        unsupported_report = WORKBENCH.edit_svg(unsupported, unsupported_binder, unsupported_output)
        self.assertFalse(unsupported_report["success"])
        self.assertTrue(unsupported_report["atomic_rollback"])
        self.assertFalse(unsupported_output.exists())

    def test_edit_run_writes_history_and_honest_failure_result(self):
        spec = self.edit_spec()
        spec["result_fields"] = {"custom_note": "synthetic edit"}
        case_path = self.root / "edit-case.json"
        case = self.case()
        case["case_id"] = "synthetic-edit"
        case_path.write_text(json.dumps(case), encoding="utf-8")
        output = self.root / "edit-run"
        summary = WORKBENCH.run_pipeline(spec, str(case_path), str(output), str(self.input), str(self.root / "edit-run-work"))
        self.assertEqual(summary["status"], "success")  # absent optional visual review does not block completion
        history = json.loads((output / "changes.json").read_text(encoding="utf-8"))
        self.assertEqual(len(history["edit_operations"]), 2)
        self.assertTrue(history["source_preservation"]["pass"])
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertIn("visual review", " ".join(result["uncertainty"]).lower())
        self.assertTrue(result["export_checks"]["pass"], result["export_checks"])
        review_path = self.root / "edit_visual_review.json"
        review_path.write_text(json.dumps(self.review_payload(result)), encoding="utf-8")
        reviewed = WORKBENCH.run_pipeline(spec, str(case_path), str(output), str(self.input),
                                          str(self.root / "edit-run-work"), str(review_path))
        self.assertEqual(reviewed["status"], "success", reviewed)

        bad = copy.deepcopy(spec)
        bad["operations"][0]["expected"] = "NotTheOldLabel"
        failed_output = self.root / "failed-edit-run"
        failed = WORKBENCH.run_pipeline(bad, str(case_path), str(failed_output), str(self.input),
                                        str(self.root / "failed-edit-work"))
        self.assertEqual(failed["status"], "failed")
        self.assertFalse((failed_output / "pathway.svg").exists())
        failed_result = json.loads((failed_output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(failed_result["case_id"], "synthetic-edit")
        self.assertTrue(failed_result["output_contract_coverage"]["all_fields_present"])

    def test_semantic_types_rankdir_accessibility_and_editable_dot(self):
        spec = self.generated_spec()
        spec["map_language"] = "af"
        spec["legend"] = []  # renderer must generate it from actual relations
        spec["entities"][1]["kind"] = "activity"
        spec["relations"].append({"from": "receptor", "to": "kinase", "type": "necessary_stimulation",
                                   "direction": "forward", "evidence_strength": "uncertain", "source": "S1"})
        spec["layout"].update({"width": 6, "height": 5, "dpi": 90, "splines": "polyline"})
        for rankdir in WORKBENCH.RANKDIRECTIONS:
            spec["layout"]["rankdir"] = rankdir
            prefix = self.root / ("semantic-" + rankdir) / "pathway"
            report = WORKBENCH.build_render(spec, str(prefix))
            self.assertEqual(report["semantic_profile"]["language"], "activity_flow")
            self.assertFalse(report["semantic_profile"]["sbgn_compliance_claimed"])
            self.assertTrue(report["export_checks"]["svg_accessible_name"])
            positions = report["layout_positions"]
            if rankdir == "LR":
                self.assertLess(positions["receptor"][0], positions["kinase"][0])
            elif rankdir == "RL":
                self.assertGreater(positions["receptor"][0], positions["kinase"][0])
            elif rankdir == "TB":
                self.assertGreater(positions["receptor"][1], positions["kinase"][1])
            else:
                self.assertLess(positions["receptor"][1], positions["kinase"][1])
            root = ET.parse(str(prefix) + ".svg").getroot()
            self.assertEqual(root.attrib["role"], "img")
            self.assertEqual(root.attrib["data-map-language"], "activity_flow")
            self.assertEqual(root.attrib["data-sbgn-compliance"], "not-claimed")
            titles = [e for e in root.iter() if e.tag.endswith("title")]
            descriptions = [e for e in root.iter() if e.tag.endswith("desc")]
            self.assertTrue(any(e.text == "Synthetic pathway" for e in titles))
            self.assertTrue(any("2 entities and 2 relations" in (e.text or "") for e in descriptions))
            kinds = {e.attrib.get("data-entity-id"): e.attrib.get("data-kind") for e in root.iter()
                     if e.attrib.get("data-entity-id")}
            self.assertEqual(kinds["kinase"], "activity")
            dot = (Path(str(prefix) + ".dot")).read_text(encoding="utf-8")
            self.assertIn("rankdir=" + rankdir, dot)
            self.assertIn('splines="polyline"', dot)
            self.assertIn("not validated SBGN", dot)
        for value in (0.0, 0.25, 0.5, 0.75, 1.0):
            face = WORKBENCH.plt.cm.viridis(value)
            label = WORKBENCH._label_color(face)
            rgb = (0, 0, 0) if label == "#000000" else (1, 1, 1)
            self.assertGreaterEqual(WORKBENCH.contrast_ratio(rgb, face), 4.5)
        if shutil.which("dot"):
            proc = subprocess.run([shutil.which("dot"), "-Tsvg", str(prefix) + ".dot", "-o", str(self.root / "dot-check.svg")],
                                  capture_output=True, timeout=30)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))

    def test_v3_json_spec_edit_and_cli_compatibility(self):
        spec = self.generated_spec()
        edits = {"operations": [
            {"op": "update_entity", "id": "kinase", "fields": {"kind": "protein", "label": "KinaseEdited"},
             "reason": "synthetic label edit"},
            {"op": "update_relation", "from": "receptor", "to": "kinase", "type": "activation",
             "fields": {"evidence_strength": "uncertain"}, "reason": "synthetic evidence edit"},
            {"op": "update_layout", "fields": {"rankdir": "TB", "splines": "ortho"}, "reason": "synthetic layout edit"},
        ]}
        edited, report = WORKBENCH.edit_spec(spec, edits)
        self.assertIsNot(edited, spec)
        self.assertEqual(spec["entities"][1]["label"], "Kinase")
        self.assertEqual(edited["entities"][1]["label"], "KinaseEdited")
        self.assertEqual(len(edited["edit_history"]), 3)
        self.assertTrue(report["validation"]["pass"])
        self.assertEqual(edited["layout"]["rankdir"], "TB")
        base_path = self.root / "v3-base.json"
        edits_path = self.root / "v3-edits.json"
        out_path = self.root / "v3-edited.json"
        base_path.write_text(json.dumps(spec), encoding="utf-8")
        edits_path.write_text(json.dumps(edits), encoding="utf-8")
        proc = subprocess.run([sys.executable, str(MODULE_PATH), "edit", str(base_path), str(edits_path),
                               "--out", str(out_path)], capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stdout.decode() + proc.stderr.decode())
        cli_edited = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertIn("entities", cli_edited)
        self.assertEqual(len(cli_edited["edit_history"]), 3)
        rendered = WORKBENCH.build_render(cli_edited, str(self.root / "v3-edited-render" / "pathway"))
        inspection = WORKBENCH.inspect_svg(self.root / "v3-edited-render" / "pathway.svg")
        self.assertIn("KinaseEdited", inspection["text_inventory"])
        self.assertEqual(rendered["canvas"]["rankdir"], "TB")
        self.assertEqual(rendered["canvas"]["splines"], "ortho")

    def test_advisory_svg_edit_applies_with_visible_evidence_warnings(self):
        spec = self.edit_spec()
        spec["sources"] = []
        for operation in spec["operations"]:
            operation.pop("source", None)
        original_hash = WORKBENCH.sha256_file(self.input / "supplied.svg")
        output = self.root / "advisory-edit" / "pathway.svg"
        binder = WORKBENCH.SourceBinder(spec, self.input)
        binder.verify_all()
        report = WORKBENCH.edit_svg(spec, binder, output)
        self.assertTrue(report["success"], report)
        self.assertTrue(report["source_warnings"])
        self.assertEqual(WORKBENCH.sha256_file(self.input / "supplied.svg"), original_hash)
        root = ET.parse(str(output)).getroot()
        labels = {e.attrib.get("id"): e.text for e in root.iter() if e.tag.endswith("text")}
        self.assertEqual(labels["label_a"], "NewName")
        strict = copy.deepcopy(spec)
        strict["source_policy"] = "strict"
        strict_output = self.root / "advisory-strict" / "pathway.svg"
        strict_report = WORKBENCH.edit_svg(strict, WORKBENCH.SourceBinder(strict, self.input), strict_output)
        self.assertFalse(strict_report["success"])
        self.assertTrue(strict_report["atomic_rollback"])
        self.assertFalse(strict_output.exists())

    def test_dynamic_legend_and_mixed_units_are_not_misrepresented(self):
        spec = self.generated_spec()
        spec["legend"] = []
        spec["data_encoding"].append({"entity": "receptor", "metric": "confidence", "value": 0.9,
                                       "unit": "probability", "source": "S1"})
        validation = WORKBENCH.build_validate(spec, WORKBENCH.SourceBinder(spec, self.input))
        self.assertTrue(validation["pass"])
        legend_check = next(x for x in validation["checks"] if x["name"] == "legend_consistency")
        self.assertEqual(legend_check["severity"], "info")
        report = WORKBENCH.build_render(spec, str(self.root / "mixed" / "pathway"))
        self.assertEqual(len(report["excluded_encodings"]), 1)
        self.assertEqual(report["excluded_encodings"][0]["metric"], "confidence")
        self.assertTrue(report["colorbar"]["single_value"])
        self.assertEqual(report["colorbar"]["vmin"], 2.5)
        self.assertIn("legend", report["svg_layers"])

    def test_cli_failure_still_writes_contract_result(self):
        bad_spec = self.root / "bad.json"
        bad_spec.write_text("{not json", encoding="utf-8")
        case_path = self.root / "case.json"
        case_path.write_text(json.dumps(self.case()), encoding="utf-8")
        output = self.root / "cli-failure"
        proc = subprocess.run([sys.executable, str(MODULE_PATH), "run", str(bad_spec), "--case", str(case_path),
                               "--out-dir", str(output), "--input-root", str(self.input)], capture_output=True, timeout=30)
        self.assertNotEqual(proc.returncode, 0)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        self.assertTrue(result["output_contract_coverage"]["all_fields_present"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
