#!/usr/bin/env python3
"""Fresh synthetic regression suite for pathway-workbench 6.0.

No official cases, prepared scientific answers, network access, or raw logs are used.
"""
from __future__ import annotations

import builtins
import contextlib
import copy
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import xml.etree.ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import pathway_workbench as pw  # noqa: E402


class PathwayWorkbenchV6Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pathway-v6-synthetic-")
        self.root = Path(self.temp.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        self.source_text = (
            "Kinase A activates Target B. Target B inhibits Kinase A. "
            "Observed expression values are 1.0 fold and 2.0 fold. A second unit is 2.0 percent. Confidence is 0.8 probability.\n"
        )
        (self.inputs / "mechanism.txt").write_text(self.source_text, encoding="utf-8")
        self.spec = {
            "schema_version": "pathway-workbench/6.0",
            "mode": "generate",
            "title": "Synthetic kinase circuit",
            "source_policy": "advisory",
            "sources": [{"id": "S1", "file": "mechanism.txt", "quote": self.source_text.strip()}],
            "entities": [
                {"id": "a", "label": "Kinase A", "canonical": "KINA", "kind": "protein", "source": "S1"},
                {"id": "b", "label": "Target B", "canonical": "TGTB", "kind": "protein", "source": "S1"},
            ],
            "relations": [{"from": "a", "to": "b", "type": "activation", "direction": "forward", "source": "S1"}],
            "compartments": [], "data_encoding": [], "legend": [],
            "layout": {"width": 8.0, "height": 5.5, "dpi": 72, "rankdir": "LR", "splines": "curved"},
            "result_fields": {"custom_answer": "synthetic explicit value"},
        }
        self.case = {"case_id": "synthetic-v6", "output_contract": ["svg", "png", "pdf", "custom_answer"]}
        self.case_path = self.root / "case.json"
        self.case_path.write_text(json.dumps(self.case), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def binder(self, spec=None):
        return pw.SourceBinder(copy.deepcopy(spec or self.spec), self.inputs)

    def render(self, spec=None, name="pathway"):
        spec = copy.deepcopy(spec or self.spec)
        return pw.build_render(spec, str(self.root / name), str(self.inputs), self.binder(spec))

    def run_case(self, spec=None, case=None, name="output"):
        spec = copy.deepcopy(spec or self.spec)
        case_path = self.case_path
        if case is not None:
            case_path = self.root / (name + "-case.json")
            case_path.write_text(json.dumps(case), encoding="utf-8")
        return pw.run_pipeline(spec, str(case_path), str(self.root / name), str(self.inputs))

    def test_01_scaffolds_do_not_insert_failed_visual_review(self):
        generate = pw.build_scaffold("generate")
        edit = pw.build_scaffold("edit")
        self.assertEqual(generate["schema_version"], "pathway-workbench/6.0")
        self.assertNotIn("visual_review", generate)
        self.assertNotIn("visual_review", edit)
        self.assertTrue(edit["atomic"])

    def test_02_scaffold_to_run_without_visual_review(self):
        scaffold_path = self.root / "scaffold.json"
        code = pw.main(["scaffold", "--mode", "generate", "--out", str(scaffold_path)])
        self.assertEqual(code, 0)
        summary = self.run_case()
        self.assertEqual(summary["status"], "success")
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["visual_review"]["status"], "not_provided")
        self.assertFalse(result["visual_review"]["provided"])
        for name in ("pathway.svg", "pathway.png", "pathway.pdf", "pathway.dot", "pathway_spec.json",
                     "mapping.json", "validate.json", "render_report.json", "export_checks.json", "result.json"):
            self.assertTrue((self.root / "output" / name).is_file(), name)

    def test_03_failed_rerun_never_reuses_stale_artifacts(self):
        self.assertEqual(self.run_case()["status"], "success")
        old_svg = self.root / "output" / "pathway.svg"
        self.assertTrue(old_svg.exists())
        broken = copy.deepcopy(self.spec)
        broken["entities"].append(copy.deepcopy(broken["entities"][0]))
        summary = self.run_case(broken)
        self.assertEqual(summary["status"], "failed")
        self.assertFalse(old_svg.exists())
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        self.assertIsNone(result["svg"])
        self.assertIn("svg", result["output_contract_coverage"]["incomplete"])

    def test_04_malformed_json_cli_writes_complete_failed_contract(self):
        self.assertEqual(self.run_case()["status"], "success")
        bad = self.root / "malformed.json"
        bad.write_text("{not json", encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = pw.main(["run", str(bad), "--case", str(self.case_path), "--out-dir", str(self.root / "output"),
                            "--input-root", str(self.inputs)])
        self.assertEqual(code, 2)
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        self.assertEqual(set(self.case["output_contract"]).issubset(result), True)
        self.assertIsNone(result["svg"])
        self.assertFalse((self.root / "output" / "pathway.png").exists())

    def test_05_null_custom_contract_value_is_incomplete(self):
        spec = copy.deepcopy(self.spec)
        spec["result_fields"]["custom_answer"] = None
        summary = self.run_case(spec)
        self.assertEqual(summary["status"], "partial")
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        self.assertIn("custom_answer", result["output_contract_coverage"]["incomplete"])
        self.assertTrue(result["output_contract_coverage"]["all_fields_present"])
        self.assertFalse(result["output_contract_coverage"]["all_fields_meaningfully_populated"])

    def test_06_arbitrary_custom_key_requires_result_fields(self):
        case = {"case_id": "custom", "output_contract": {"my_svg_scientific_conclusion": "text", "svg": "file"}}
        spec = copy.deepcopy(self.spec)
        spec["result_fields"] = {}
        summary = self.run_case(spec, case)
        self.assertEqual(summary["status"], "partial")
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        self.assertIsNone(result["my_svg_scientific_conclusion"])
        self.assertIn("my_svg_scientific_conclusion", result["output_contract_coverage"]["unmapped"])

    def test_07_dynamic_legend_omission_is_not_a_failure(self):
        spec = copy.deepcopy(self.spec)
        spec["relations"].append({"from": "b", "to": "a", "type": "inhibition", "direction": "forward", "source": "S1"})
        spec["legend"] = []
        validation = pw.build_validate(spec, self.binder(spec))
        legend_check = next(c for c in validation["checks"] if c["name"] == "legend_consistency")
        self.assertTrue(validation["structural_pass"])
        self.assertEqual(legend_check["severity"], "info")
        report = self.render(spec)
        self.assertIn("legend", report["svg_layers"])
        texts = pw.inspect_svg(Path(report["files"]["svg"]))["text_inventory"]
        self.assertIn("activation", texts)
        self.assertIn("inhibition", texts)

    def test_08_mixed_units_without_primary_draw_no_shared_scale(self):
        spec = copy.deepcopy(self.spec)
        spec["data_encoding"] = [
            {"entity": "a", "metric": "expression", "value": 1.0, "unit": "fold", "source": "S1"},
            {"entity": "b", "metric": "expression", "value": 2.0, "unit": "percent", "source": "S1"},
        ]
        report = self.render(spec)
        self.assertTrue(report["partial"])
        self.assertIsNone(report["colorbar"])
        self.assertEqual(len(report["excluded_encodings"]), 2)
        self.assertTrue(any("no automatic first-group selection" in x for x in report["disclosures"]))
        self.assertEqual(self.run_case(spec)["status"], "partial")

    def test_09_mixed_groups_require_explicit_primary_for_partial_encoding(self):
        spec = copy.deepcopy(self.spec)
        spec["data_encoding"] = [
            {"entity": "a", "metric": "expression", "value": 1.0, "unit": "fold", "source": "S1"},
            {"entity": "b", "metric": "confidence", "value": 0.8, "unit": "probability", "source": "S1"},
        ]
        spec["primary_encoding"] = {"metric": "confidence", "unit": "probability"}
        report = self.render(spec)
        self.assertTrue(report["partial"])
        self.assertEqual(report["colorbar"]["metric"], "confidence")
        self.assertEqual(report["colorbar"]["unit"], "probability")
        self.assertEqual(report["colorbar"]["vmin"], 0.8)
        self.assertEqual(report["colorbar"]["vmax"], 0.8)
        self.assertEqual(len(report["excluded_encodings"]), 1)

    def test_10_single_value_colorbar_has_only_actual_tick(self):
        spec = copy.deepcopy(self.spec)
        spec["data_encoding"] = [{"entity": "a", "metric": "expression", "value": 1.0, "unit": "fold", "source": "S1"}]
        report = self.render(spec)
        self.assertEqual(report["colorbar"]["ticks"], [1.0])
        self.assertTrue(report["colorbar"]["single_value"])
        texts = pw.inspect_svg(Path(report["files"]["svg"]))["text_inventory"]
        self.assertTrue(any("single value" in text for text in texts))

    def test_11_inhibition_forward_backward_bidirectional_use_tees_only(self):
        spec = copy.deepcopy(self.spec)
        spec["entities"] = [dict(self.spec["entities"][0], id="a"), dict(self.spec["entities"][1], id="b"),
                            dict(self.spec["entities"][0], id="c"), dict(self.spec["entities"][1], id="d")]
        spec["relations"] = [
            {"from": "a", "to": "b", "type": "inhibition", "direction": "forward", "source": "S1"},
            {"from": "b", "to": "c", "type": "inhibition", "direction": "backward", "source": "S1"},
            {"from": "c", "to": "d", "type": "inhibition", "direction": "bidirectional", "source": "S1"},
        ]
        report = self.render(spec)
        self.assertEqual(len(report["relation_semantics"]), 3)
        self.assertTrue(all(x["terminal"] == "tee" and x["arrowheads"] == 0 for x in report["relation_semantics"]))
        svg = Path(report["files"]["svg"]).read_text(encoding="utf-8")
        self.assertIn("layer-relation-tee--1-b", svg)
        self.assertIn("layer-relation-tee--2-b", svg)
        self.assertIn("layer-relation-tee--3-a", svg)
        self.assertIn("layer-relation-tee--3-b", svg)

    def test_12_self_loop_label_is_offset_from_degenerate_midpoint(self):
        spec = copy.deepcopy(self.spec)
        spec["entities"] = spec["entities"][:1]
        spec["relations"] = [{"from": "a", "to": "a", "type": "phosphorylation", "direction": "forward", "source": "S1"}]
        report = self.render(spec)
        relation = report["relation_semantics"][0]
        self.assertTrue(relation["self_loop"])
        self.assertTrue(relation["self_loop_label_offset"])
        self.assertGreater(relation["label_position"][0], report["layout_positions"]["a"][0] + 1)

    def test_13_missing_and_duplicate_compartment_ids_fail(self):
        for compartments in ([{"id": None, "label": "bad", "order": 1, "source": "S1"}],
                             [{"id": "cyto", "label": "one", "order": 1, "source": "S1"},
                              {"id": "cyto", "label": "two", "order": 2, "source": "S1"}]):
            with self.subTest(compartments=compartments):
                spec = copy.deepcopy(self.spec)
                spec["compartments"] = compartments
                validation = pw.build_validate(spec, self.binder(spec))
                self.assertFalse(next(c for c in validation["checks"] if c["name"] == "compartment_ids")["pass"])
        spec = copy.deepcopy(self.spec)
        spec["entities"][0]["compartment"] = "missing"
        validation = pw.build_validate(spec, self.binder(spec))
        self.assertFalse(validation["structural_pass"])

    def test_14_invalid_canvas_dpi_rank_and_allocation_fail_before_files(self):
        mutations = ({"width": 0}, {"height": -1}, {"width": float("nan")}, {"dpi": 0},
                     {"dpi": 1201}, {"width": 100, "height": 100, "dpi": 1200})
        for layout in mutations:
            with self.subTest(layout=layout):
                spec = copy.deepcopy(self.spec)
                spec["layout"].update(layout)
                self.assertFalse(pw.build_validate(spec, self.binder(spec))["structural_pass"])
                with self.assertRaises(ValueError):
                    self.render(spec, "invalid")
                self.assertFalse((self.root / "invalid.svg").exists())
        spec = copy.deepcopy(self.spec)
        spec["entities"][0]["rank"] = -1
        self.assertFalse(pw.build_validate(spec, self.binder(spec))["structural_pass"])

    def test_15_invalid_source_policy_is_not_silently_advisory(self):
        spec = copy.deepcopy(self.spec)
        spec["source_policy"] = "typo"
        with self.assertRaisesRegex(ValueError, "source_policy"):
            pw.build_validate(spec, self.binder(spec))
        with self.assertRaises(ValueError):
            self.render(spec, "bad-policy")
        self.assertFalse((self.root / "bad-policy.svg").exists())

    def test_16_relation_direction_selector_and_ambiguity_rejection(self):
        spec = copy.deepcopy(self.spec)
        spec["relations"] = [
            {"from": "a", "to": "b", "type": "activation", "direction": "forward", "source": "S1"},
            {"from": "a", "to": "b", "type": "activation", "direction": "backward", "source": "S1"},
        ]
        ambiguous = {"operations": [{"op": "update_relation", "from": "a", "to": "b", "type": "activation",
                                     "fields": {"evidence_strength": "uncertain"}, "reason": "synthetic ambiguity"}]}
        with self.assertRaisesRegex(ValueError, "exactly one"):
            pw.edit_spec(spec, ambiguous, str(self.inputs))
        selected = {"operations": [{"op": "update_relation", "from": "a", "to": "b", "type": "activation",
                                    "direction": "backward", "fields": {"evidence_strength": "uncertain"},
                                    "reason": "synthetic selected edge"}]}
        edited, report = pw.edit_spec(spec, selected, str(self.inputs))
        self.assertIsNone(edited["relations"][0].get("evidence_strength"))
        self.assertEqual(edited["relations"][1]["evidence_strength"], "uncertain")
        self.assertEqual(report["changes"][0]["before"]["direction"], "backward")
        with self.assertRaisesRegex(ValueError, "exactly one"):
            pw.edit_spec(spec, {"operations": [{"op": "remove_relation", "from": "a", "to": "b",
                                                "type": "activation", "reason": "ambiguous remove"}]}, str(self.inputs))

    def test_17_json_edit_uses_explicit_input_root(self):
        old_cwd = Path.cwd()
        other = self.root / "other-cwd"
        other.mkdir()
        try:
            os.chdir(str(other))
            edited, report = pw.edit_spec(self.spec, {"operations": [
                {"op": "update_entity", "id": "a", "fields": {"label": "Kinase A2"}, "reason": "synthetic rename"}]},
                str(self.inputs))
        finally:
            os.chdir(str(old_cwd))
        self.assertEqual(edited["entities"][0]["label"], "Kinase A2")
        self.assertEqual(report["validation"]["source_states"]["verified"], ["S1"])

    def _svg_edit_spec(self, operations=None):
        svg = self.inputs / "supplied.svg"
        svg.write_text('<?xml version="1.0"?><svg xmlns="http://www.w3.org/2000/svg" width="200" height="80" '
                       'viewBox="0 0 200 80"><g id="keep"><text id="other" x="5" y="20">Untouched</text></g>'
                       '<text id="label" x="5" y="50" style="fill:#000000">Old</text></svg>', encoding="utf-8")
        return {"schema_version": "pathway-workbench/6.0", "mode": "edit", "source_policy": "advisory",
                "source_svg": "supplied.svg", "atomic": True, "sources": [],
                "operations": operations if operations is not None else [
                    {"id": "O1", "op": "set_text", "target": "label", "expected": "Old", "value": "New",
                     "reason": "synthetic SVG label edit"}]}

    def test_18_actual_svg_edit_preserves_non_targets_and_hash_lock(self):
        spec = self._svg_edit_spec()
        source = self.inputs / "supplied.svg"
        source_hash = pw.sha256_file(source)
        spec["source_svg_sha256"] = source_hash
        report = pw.edit_svg(spec, self.binder(spec), self.root / "edited.svg")
        self.assertTrue(report["success"], report)
        self.assertEqual(pw.sha256_file(source), source_hash)
        root = ET.parse(str(self.root / "edited.svg")).getroot()
        by_id = {x.attrib.get("id"): x for x in root.iter()}
        self.assertEqual(by_id["label"].text, "New")
        self.assertEqual(by_id["other"].text, "Untouched")
        self.assertTrue(report["preservation"]["ids_preserved"])
        spec["source_svg_sha256"] = "0" * 64
        locked = pw.edit_svg(spec, self.binder(spec), self.root / "locked.svg")
        self.assertFalse(locked["success"])
        self.assertFalse((self.root / "locked.svg").exists())

    def test_19_actual_svg_expected_old_failure_is_atomic(self):
        operations = [
            {"id": "O1", "op": "set_text", "target": "label", "expected": "Old", "value": "New", "reason": "first"},
            {"id": "O2", "op": "set_style", "target": "label", "name": "fill", "expected": "red", "value": "blue",
             "reason": "guarded failure"},
        ]
        spec = self._svg_edit_spec(operations)
        source_hash = pw.sha256_file(self.inputs / "supplied.svg")
        report = pw.edit_svg(spec, self.binder(spec), self.root / "atomic.svg")
        self.assertFalse(report["success"])
        self.assertTrue(report["atomic_rollback"])
        self.assertEqual(report["changes"], [])
        self.assertFalse((self.root / "atomic.svg").exists())
        self.assertEqual(pw.sha256_file(self.inputs / "supplied.svg"), source_hash)
        self.assertIsNone(report["files"]["svg"])

    def test_20_actual_svg_rejects_duplicate_operation_and_target_ids(self):
        duplicate_ops = [{"id": "O1", "op": "set_text", "target": "label", "expected": "Old", "value": "A", "reason": "one"},
                         {"id": "O1", "op": "set_text", "target": "label", "expected": "A", "value": "B", "reason": "two"}]
        report = pw.edit_svg(self._svg_edit_spec(duplicate_ops), self.binder(), self.root / "duplicate-op.svg")
        self.assertFalse(report["success"])
        spec = self._svg_edit_spec()
        path = self.inputs / "supplied.svg"
        path.write_text(path.read_text(encoding="utf-8").replace('<text id="other"', '<text id="label"'), encoding="utf-8")
        report = pw.edit_svg(spec, self.binder(spec), self.root / "duplicate-target.svg")
        self.assertFalse(report["success"])
        self.assertFalse((self.root / "duplicate-target.svg").exists())

    def test_21_missing_svg_converters_yield_partial_null_exports_and_nonzero_cli(self):
        spec_path = self.root / "edit.json"
        spec_path.write_text(json.dumps(self._svg_edit_spec()), encoding="utf-8")
        real_import = builtins.__import__
        def no_cairosvg(name, *args, **kwargs):
            if name == "cairosvg":
                raise ImportError("synthetic missing converter")
            return real_import(name, *args, **kwargs)
        with mock.patch.object(pw.shutil, "which", return_value=None), mock.patch("builtins.__import__", side_effect=no_cairosvg):
            with contextlib.redirect_stdout(io.StringIO()):
                code = pw.main(["edit-svg", str(spec_path), "--input-root", str(self.inputs),
                                "--out-prefix", str(self.root / "converted" / "pathway")])
        self.assertEqual(code, 3)
        # Read the report through a second explicit invocation artifact-free API call.
        spec = self._svg_edit_spec()
        report = pw.edit_svg(spec, self.binder(spec), self.root / "no-converter.svg")
        with mock.patch.object(pw.shutil, "which", return_value=None), mock.patch("builtins.__import__", side_effect=no_cairosvg):
            pw.export_edited_svg(self.root / "no-converter.svg", self.root / "no-converter", report)
        self.assertIsNone(report["files"]["png"])
        self.assertIsNone(report["files"]["pdf"])
        self.assertTrue(all(x["attempt_limit"] == 4 for x in report["exports"].values() if isinstance(x, dict) and "attempt_limit" in x))

    def test_22_run_missing_converters_has_current_svg_but_null_absent_exports(self):
        spec = self._svg_edit_spec()
        real_import = builtins.__import__
        def no_cairosvg(name, *args, **kwargs):
            if name == "cairosvg":
                raise ImportError("synthetic missing converter")
            return real_import(name, *args, **kwargs)
        with mock.patch.object(pw.shutil, "which", return_value=None), mock.patch("builtins.__import__", side_effect=no_cairosvg):
            summary = self.run_case(spec, self.case)
        self.assertEqual(summary["status"], "partial")
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["svg"], "pathway.svg")
        self.assertIsNone(result["png"])
        self.assertIsNone(result["pdf"])
        self.assertIn("png", result["output_contract_coverage"]["incomplete"])

    def test_23_generation_succeeds_without_optional_pillow_poppler_pypdf(self):
        real_import = builtins.__import__
        def no_optional(name, *args, **kwargs):
            if name == "PIL" or name.startswith("PIL.") or name == "pypdf":
                raise ImportError("synthetic optional dependency absence")
            return real_import(name, *args, **kwargs)
        with mock.patch.object(pw.shutil, "which", return_value=None), mock.patch("builtins.__import__", side_effect=no_optional):
            report = self.render()
            checks = pw.check_exports(self.root / "pathway", report, self.root / "inspection", True)
        self.assertTrue(checks["pass"], checks)
        self.assertFalse(checks["inspection_complete"])
        self.assertEqual(checks["pdf"]["inspection_level"], "signature_only")

    def test_24_deterministic_svg_png_pdf_and_dot(self):
        first = self.render(name="deterministic-a")
        second = self.render(name="deterministic-b")
        for fmt in ("svg", "png", "pdf", "dot"):
            self.assertEqual(first["sha256"][fmt], second["sha256"][fmt], fmt)

    def test_25_long_labels_wrap_and_missing_cjk_font_warns(self):
        spec = copy.deepcopy(self.spec)
        spec["entities"][0]["label"] = "A very long kinase receptor label that must wrap across lines"
        spec["entities"][1]["label"] = "核因子激酶复合体"
        with mock.patch.object(pw, "_cjk_font_name", return_value=None):
            report = self.render(spec)
        self.assertIn("\n", report["label_layout"]["a"]["wrapped"])
        self.assertGreater(report["label_layout"]["a"]["line_count"], 1)
        self.assertTrue(report["font_warnings"])
        self.assertIn("CJK", report["font_warnings"][0])

    def test_26_known_source_mismatch_is_excluded_not_verified(self):
        spec = copy.deepcopy(self.spec)
        spec["data_encoding"] = [{"entity": "a", "metric": "expression", "value": 99.0, "unit": "fold", "source": "S1"}]
        report = self.render(spec)
        self.assertTrue(report["partial"])
        self.assertIsNone(report["colorbar"])
        self.assertEqual(report["encoding_binding_audit"][0]["status"], "mismatch")
        self.assertIn("known source", report["excluded_encodings"][0]["reason"])

    def test_27_unverified_advisory_encoding_is_explicitly_unverified(self):
        spec = copy.deepcopy(self.spec)
        spec["sources"] = []
        spec["data_encoding"] = [{"entity": "a", "metric": "expression", "value": 1.0, "unit": "fold", "source": "S1"}]
        report = self.render(spec)
        self.assertFalse(report["partial"])
        self.assertEqual(report["colorbar"]["verification_by_entity"]["a"], "unverified")
        self.assertNotEqual(report["encoding_binding_audit"][0]["status"], "verified")

    def test_28_source_verification_is_cached_per_run(self):
        spec = copy.deepcopy(self.spec)
        spec["sources"] = [{"id": "PDF", "file": "paper.pdf", "quote": "Kinase A", "page": 1}]
        (self.inputs / "paper.pdf").write_bytes(b"%PDF-synthetic-placeholder")
        binder = self.binder(spec)
        with mock.patch.object(pw, "extract_pdf", return_value=(["Kinase A activates Target B"], "fake")) as extractor:
            binder.verify_all(); binder.verify_all()
            pw.build_mapping(spec, binder)
            pw.build_validate(spec, binder)
        self.assertEqual(extractor.call_count, 1)

    def test_29_import_data_preserves_units_rows_hashes_and_rejects_nonfinite(self):
        table = self.inputs / "values.csv"
        table.write_text("entity,value,unit\na,1.0,fold\nb,2.0,percent\n", encoding="utf-8")
        imported = pw.import_table(str(table), "entity", "value", "expression", None, "TABLE", None, "unit")
        self.assertEqual([x["unit"] for x in imported["data_encoding"]], ["fold", "percent"])
        self.assertEqual(imported["sources"][0]["locator"]["lines"], [2, 2])
        self.assertEqual(imported["sources"][0]["sha256"], pw.sha256_file(table))
        table.write_text("entity,value,unit\na,nan,fold\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not finite"):
            pw.import_table(str(table), "entity", "value", "expression", None, "TABLE", None, "unit")

    def test_30_source_svg_alone_does_not_switch_generation_to_edit(self):
        spec = copy.deepcopy(self.spec)
        self._svg_edit_spec()  # creates supplied.svg, but mode remains generate
        spec["source_svg"] = "supplied.svg"
        summary = self.run_case(spec)
        self.assertEqual(summary["status"], "success")
        result = json.loads((self.root / "output" / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["dot"], "pathway.dot")
        render = json.loads((self.root / "output" / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(render["mode"], "generate")

    def test_31_public_commands_and_json_edit_cli_remain_available(self):
        spec_path = self.root / "spec.json"
        edits_path = self.root / "edits.json"
        out_path = self.root / "edited.json"
        spec_path.write_text(json.dumps(self.spec), encoding="utf-8")
        edits_path.write_text(json.dumps({"operations": [{"op": "update_relation", "from": "a", "to": "b",
                                  "type": "activation", "direction": "forward", "fields": {"direction": "backward"},
                                  "reason": "synthetic direction edit"}]}), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            code = pw.main(["edit", str(spec_path), str(edits_path), "--input-root", str(self.inputs), "--out", str(out_path)])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out_path.read_text(encoding="utf-8"))["relations"][0]["direction"], "backward")
        help_result = subprocess.run([sys.executable, str(Path(pw.__file__)), "--help"], capture_output=True, text=True, timeout=30)
        self.assertEqual(help_result.returncode, 0)
        for command in ("scaffold", "render", "validate", "map", "import-data", "edit", "edit-svg", "run"):
            self.assertIn(command, help_result.stdout)

    def test_32_actual_svg_exports_come_from_edited_svg_when_converter_exists(self):
        spec = self._svg_edit_spec()
        report = pw.edit_svg(spec, self.binder(spec), self.root / "actual.svg")
        self.assertTrue(report["success"])
        pw.export_edited_svg(self.root / "actual.svg", self.root / "actual", report)
        attempts = [attempt for fmt in ("png", "pdf") for attempt in report["exports"][fmt]["attempts"]]
        available = any(attempt.get("success") is True or attempt.get("returncode") == 0 for attempt in attempts)
        if not available and not (report["files"]["png"] and report["files"]["pdf"]):
            self.skipTest("no optional SVG converter in this runtime")
        self.assertTrue(report["exports"]["png"]["success"], report["exports"])
        self.assertTrue(report["exports"]["pdf"]["success"], report["exports"])
        self.assertIn("New", Path(report["files"]["svg"]).read_text(encoding="utf-8"))
        self.assertNotIn(">Old<", Path(report["files"]["svg"]).read_text(encoding="utf-8"))
        self.assertTrue(Path(report["files"]["png"]).read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertTrue(Path(report["files"]["pdf"]).read_bytes().startswith(b"%PDF-"))
        self.assertTrue(all(attempt.get("converter") != "runtime-install" for attempt in attempts))


if __name__ == "__main__":
    unittest.main(verbosity=2)
