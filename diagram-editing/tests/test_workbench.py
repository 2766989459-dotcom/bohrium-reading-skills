#!/usr/bin/env python3
"""Subprocess regressions with synthetic, explicitly non-official materials."""
import copy
import hashlib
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
TOOL = ROOT / "scripts" / "diagram_workbench.py"
SVG = "{http://www.w3.org/2000/svg}"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        path.write_text(value, encoding="utf-8")
    else:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class DiagramWorkbenchRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="diagram-regression-"))
        self.input = self.tmp / "input"
        self.work = self.tmp / "work"
        self.output = self.tmp / "output"
        self.input.mkdir()
        self.case = {
            "case_id": "synthetic-not-official",
            "output_contract": {
                "editable_source": "layered editable SVG",
                "export_files": "PNG and PDF",
                "evidence_sources": "verified source records",
                "data_mapping": "data mapping JSON",
                "modification_record": "actual changes",
                "export_validation": "real export checks"
            }
        }
        write(self.input / "case.json", self.case)
        write(self.input / "task.md", "Synthetic regression only; not an official case or answer.")
        self.quote = ("Synthetic signaling. Kinase A activates Protein B. Protein B inhibits Process C. "
                      "Level: 5 nM. Treated.")
        write(self.input / "source.md", self.quote)

    def tearDown(self):
        if os.environ.get("DIAGRAM_WORKBENCH_KEEP"):
            print("KEPT", self.tmp)
        else:
            shutil.rmtree(self.tmp)

    def base_spec(self):
        return {
            "schema_version": "diagram-workbench/2.0", "mode": "generate",
            "title": "Synthetic signaling", "title_source": "S",
            "sources": [{"id": "S", "file": "source.md", "quote": self.quote}],
            "entities": [
                {"id": "a", "label": "Kinase A", "kind": "protein", "source": "S"},
                {"id": "b", "label": "Protein B", "kind": "protein", "source": "S"},
                {"id": "c", "label": "Process C", "kind": "process", "source": "S"}
            ],
            "relations": [
                {"id": "r1", "from": "a", "to": "b", "type": "activation", "direction": "forward", "source": "S"},
                {"id": "r2", "from": "b", "to": "c", "type": "inhibition", "direction": "forward", "source": "S"}
            ],
            "data_mappings": [
                {"id": "d1", "target": "a", "channel": "label", "name": "Level", "value": 5, "unit": "nM", "source": "S"},
                {"id": "d2", "target": "a", "channel": "node_color", "category": "Treated", "color": "#ffcc80", "source": "S"}
            ],
            "layout": {"width": 10, "height": 5.5, "dpi": 160, "auto_expand": False},
            "style": {"show_source_tags": False},
            "scientific_review": {"performed_by": "synthetic test fixture", "checked": ["declared test semantics"]}
        }

    def run_case(self, spec, expected=0):
        write(self.work / "diagram_spec.json", spec)
        proc = subprocess.run([
            sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
            "--task", str(self.input / "task.md"), "--spec", str(self.work / "diagram_spec.json"),
            "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)
        ], capture_output=True, text=True, timeout=120)
        if isinstance(expected, tuple):
            matches = proc.returncode in expected
        else:
            matches = proc.returncode == expected
        if not matches:
            self.fail("exit %s expected %s\nSTDOUT %s\nSTDERR %s" % (proc.returncode, expected, proc.stdout, proc.stderr))
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        return proc, result

    def failed_check(self, result, name):
        check = next(c for c in result["validation"]["checks"] if c["name"] == name)
        self.assertFalse(check["pass"], check)
        return check

    def test_generate_pipeline_real_exports_contract_and_repeatability(self):
        _, result = self.run_case(self.base_spec(), 0)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["case_id"], "synthetic-not-official")
        for field in self.case["output_contract"]:
            self.assertIn(field, result)
            self.assertIsNotNone(result[field])
        self.assertTrue(result["output_contract_coverage"]["all_fields_meaningfully_populated"])
        self.assertTrue(result["sources"][0]["verified"])
        self.assertTrue(result["export_checks"]["pass"])
        self.assertTrue(result["export_checks"]["pdf"]["all_fonts_embedded"])
        self.assertTrue(result["export_checks"]["pdf"]["pdf_preview_nonblank"])
        self.assertTrue(result["export_checks"]["pdf"]["page_size_as_declared"])
        self.assertTrue(result["export_checks"]["png"]["nonblank"])
        self.assertTrue(result["export_checks"]["png"]["dpi_as_declared"])
        self.assertFalse(result["export_checks"]["png"]["content_touches_edge"])
        self.assertEqual(result["export_checks"]["png"]["expected_pixels"], [1600, 880])
        svg_path = self.output / "figure.svg"
        svg = svg_path.read_text(encoding="utf-8")
        for layer in ("layer-entity", "layer-entity-label", "layer-relation", "layer-legend"):
            self.assertIn('id="%s"' % layer, svg)
        self.assertIn("Kinase A", svg)
        self.assertIn("Level: 5 nM", svg)
        self.assertIn("data-relation-type=\"activation\"", svg)
        self.assertIn("data-relation-type=\"inhibition\"", svg)
        tree = ET.parse(str(svg_path))
        by_id = {e.attrib.get("id"): e for e in tree.getroot().iter()}
        self.assertNotIn("display:none", by_id["relation-arrow-end--r1"].attrib.get("style", ""))
        self.assertIn("display:none", by_id["relation-bar-end--r1"].attrib.get("style", ""))
        self.assertNotIn("display:none", by_id["relation-bar-end--r2"].attrib.get("style", ""))
        self.assertIn("display:none", by_id["relation-arrow-end--r2"].attrib.get("style", ""))
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertLess(report["canvas"]["positions"]["a"][0], report["canvas"]["positions"]["b"][0])
        self.assertLess(report["canvas"]["positions"]["b"][0], report["canvas"]["positions"]["c"][0])
        self.assertEqual(report["text_overlaps"], [])
        self.assertEqual(report["skipped_edges"], [])
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertTrue(mapping["relations"][0]["source_bindings"][0]["verified"])
        first_hash = mapping["spec_sha256"]
        first_positions = report["canvas"]["positions"]
        _, second = self.run_case(self.base_spec(), 0)
        self.assertEqual(second["status"], "success")
        mapping2 = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        report2 = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping2["spec_sha256"], first_hash)
        self.assertEqual(report2["canvas"]["positions"], first_positions)

    def test_complex_group_binding_feedback_panel_and_legend(self):
        quote = ("Synthetic mechanisms. Kinase A activates Protein B. Protein B inhibits Process C. "
                 "Kinase A binds Complex D. Process C feedback activates Kinase A. "
                 "Cytosol contains Kinase A, Protein B, and Complex D. a. Level: 5 nM. Treated.")
        write(self.input / "complex.md", quote)
        spec = self.base_spec()
        spec.update({"title": "Synthetic mechanisms", "sources": [{"id": "S", "file": "complex.md", "quote": quote}]})
        spec["entities"].append({"id": "d", "label": "Complex D", "kind": "complex", "source": "S"})
        spec["relations"] = [
            {"id": "r1", "from": "a", "to": "b", "type": "activation", "direction": "forward", "source": "S"},
            {"id": "r2", "from": "b", "to": "c", "type": "inhibition", "direction": "forward", "source": "S"},
            {"id": "r3", "from": "a", "to": "d", "type": "binding", "direction": "none", "source": "S"},
            {"id": "r4", "from": "c", "to": "a", "type": "activation", "direction": "forward", "role": "feedback", "source": "S"}
        ]
        spec["groups"] = [{"id": "cyto", "label": "Cytosol", "kind": "compartment", "contains": ["a", "b", "d"], "source": "S"}]
        spec["annotations"] = [{"id": "panel", "text": "a", "role": "panel_label", "x": 0.25, "y": 7.1, "source": "S"}]
        spec["layout"] = {"width": 12, "height": 7.5, "dpi": 160, "auto_expand": False,
                          "positions": {"a": {"x": 2, "y": 5}, "b": {"x": 6, "y": 5},
                                        "c": {"x": 10, "y": 5}, "d": {"x": 2, "y": 2.5}}}
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertIn("cyto", report["group_boxes"])
        self.assertEqual(report["text_overlaps"], [])
        svg = (self.output / "figure.svg").read_text(encoding="utf-8")
        self.assertIn('id="layer-group"', svg)
        self.assertIn('id="layer-annotation"', svg)
        self.assertIn("Binding / association", svg)
        self.assertIn("data-direction=\"none\"", svg)
        checks = {c["name"]: c for c in result["validation"]["checks"]}
        self.assertTrue(checks["group_containment"]["pass"], checks["group_containment"])
        self.assertTrue(checks["edge_crossing"]["pass"], checks["edge_crossing"])
        self.assertTrue(checks["edge_node_collision"]["pass"], checks["edge_node_collision"])

    def test_unverified_quote_is_partial_but_svg_is_retained(self):
        spec = self.base_spec()
        spec["sources"][0]["quote"] = "This sentence is absent from the actual material."
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        self.failed_check(result, "source_binding")
        self.assertFalse(result["sources"][0]["verified"])
        self.assertTrue((self.output / "figure.svg").is_file())

    def test_display_label_must_be_in_its_own_quote(self):
        spec = self.base_spec()
        spec["entities"][0]["label"] = "Unsourced Kinase Z"
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "display_text_binding")
        self.assertIn("Unsourced Kinase Z", (self.output / "figure.svg").read_text(encoding="utf-8"))

    def test_wrong_direction_binding_and_contains_semantics_are_rejected(self):
        spec = self.base_spec()
        spec["relations"][0]["direction"] = "backward"
        spec["relations"].append({"id": "bad", "from": "a", "to": "c", "type": "contains", "direction": "forward", "source": "S"})
        _, result = self.run_case(spec, 3)
        check = self.failed_check(result, "relation_semantics")
        self.assertTrue(any("backward" in x or "directed relation" in x for x in check["items"]))
        self.assertTrue(any("containment" in x for x in check["items"]))
        spec = self.base_spec()
        spec["relations"][0]["type"] = "binding"
        spec["relations"][0]["direction"] = "forward"
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "relation_semantics")

    def test_data_value_unit_and_legend_mismatch_are_hard_failures(self):
        spec = self.base_spec()
        spec["data_mappings"][0]["value"] = 30
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "data_value_binding")
        spec = self.base_spec()
        spec["data_mappings"][0]["unit"] = "uM"
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "data_value_binding")
        spec = self.base_spec()
        spec["legend"] = [{"relation_type": "activation"}]
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "legend_consistency")

    def test_overlap_and_unrelated_edge_node_collision_are_detected(self):
        spec = self.base_spec()
        spec["layout"]["positions"] = {"a": {"x": 4, "y": 3}, "b": {"x": 4, "y": 3}}
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "node_overlap")
        self.failed_check(result, "rendered_relation_completeness")

    def test_nonincident_edge_crossing_is_detected(self):
        quote = "Node A activates Node C. Node B activates Node D."
        write(self.input / "cross.md", quote)
        spec = {
            "mode": "generate", "sources": [{"id": "X", "file": "cross.md", "quote": quote}],
            "entities": [{"id": x, "label": "Node " + x.upper(), "kind": "other", "source": "X"} for x in ("a", "b", "c", "d")],
            "relations": [
                {"id": "ac", "from": "a", "to": "c", "type": "activation", "direction": "forward", "source": "X"},
                {"id": "bd", "from": "b", "to": "d", "type": "activation", "direction": "forward", "source": "X"}
            ],
            "layout": {"width": 9, "height": 6, "dpi": 120, "auto_expand": False,
                       "positions": {"a": {"x": 2, "y": 4.5}, "b": {"x": 2, "y": 2},
                                     "c": {"x": 7, "y": 2}, "d": {"x": 7, "y": 4.5}}}
        }
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "edge_crossing")

    def test_invalid_annotation_geometry_is_not_silently_dropped(self):
        spec = self.base_spec()
        spec["annotations"] = [{"id": "bad_panel", "text": "Treated", "role": "panel_label", "x": "unknown", "y": 4, "source": "S"}]
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "annotation_geometry")

    def test_actual_csv_row_binds_numeric_value_and_unit(self):
        write(self.input / "values.csv", "object,name,value,unit\nKinase A,Level,5,nM\n")
        spec = self.base_spec()
        spec["sources"].append({"id": "CSV", "file": "values.csv", "quote": "Kinase A,Level,5,nM", "locator": {"lines": [2, 2]}})
        spec["data_mappings"][0]["source"] = "CSV"
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        source = next(x for x in result["sources"] if x["id"] == "CSV")
        self.assertTrue(source["verified"])
        self.assertEqual(source["locator"]["lines"], [2, 2])

    def test_actual_pdf_quote_without_preextracted_answer_layer(self):
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            fig = plt.figure(figsize=(14, 2))
            fig.text(0.02, 0.5, self.quote, fontsize=9)
            fig.savefig(str(self.input / "source.pdf"), format="pdf")
            plt.close(fig)
        except Exception as exc:
            self.skipTest("Matplotlib PDF fixture unavailable: %s" % exc)
        spec = self.base_spec()
        spec["title_source"] = "PDF"
        spec["sources"] = [{"id": "PDF", "file": "source.pdf", "page": 1, "quote": self.quote}]
        for collection in ("entities", "relations", "data_mappings"):
            for item in spec[collection]:
                item["source"] = "PDF"
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        self.assertTrue(result["sources"][0]["verified"])
        self.assertIn(result["sources"][0]["extractor"], ("pypdf", "pdftotext"))

    def test_source_version_hash_is_checked(self):
        spec = self.base_spec()
        spec["sources"][0]["version"] = hashlib.sha256((self.input / "source.md").read_bytes()).hexdigest()
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success")
        spec["sources"][0]["version"] = "0" * 64
        _, result = self.run_case(spec, 3)
        self.failed_check(result, "source_binding")

    def test_source_preserving_edit_including_arrow_semantics(self):
        svg = '''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="500" height="180" viewBox="0 0 500 180">
 <g id="layer-entity"><rect id="box" x="30" y="40" width="160" height="60" fill="#eeeeee"/></g>
 <g id="entity-label--a"><text x="45" y="75" font-family="DejaVu Sans" font-size="18">Kinase A</text></g>
 <g id="layer-relation"><g id="relation--r1" data-relation-type="activation" data-direction="forward" data-from="a" data-to="b">
  <g id="relation-line--r1"><path d="M 200 70 L 400 70" stroke="#2e7d32" fill="none"/></g>
  <g id="relation-arrow-end--r1"><path d="M 400 70 L 385 62 L 385 78 Z" fill="#2e7d32" stroke="#2e7d32"/></g>
  <g id="relation-arrow-start--r1" style="display:none"><path d="M 200 70 L 215 62 L 215 78 Z" fill="#2e7d32" stroke="#2e7d32"/></g>
  <g id="relation-bar-end--r1" style="display:none"><path d="M 400 60 L 400 80" stroke="#2e7d32" fill="none"/></g>
  <g id="relation-bar-start--r1" style="display:none"><path d="M 200 60 L 200 80" stroke="#2e7d32" fill="none"/></g>
 </g></g>
 <g id="untouched" data-note="keep"><text x="410" y="120">Control</text></g>
</svg>'''
        write(self.input / "old.svg", svg)
        instruction = "Rename Kinase A to Protein A; change fill #eeeeee to #ddeeff and stroke to #112233; move by 5 -2; replace activation with inhibition."
        write(self.input / "edit.md", instruction)
        spec = {
            "mode": "edit", "source_svg": "old.svg", "atomic": True,
            "sources": [{"id": "E", "file": "edit.md", "quote": instruction}],
            "operations": [
                {"id": "rename", "op": "set_text", "target": "entity-label--a", "expected": "Kinase A", "value": "Protein A", "source": "E"},
                {"id": "fill", "op": "set_attribute", "target": "box", "name": "fill", "expected": "#eeeeee", "value": "#ddeeff", "source": "E"},
                {"id": "stroke", "op": "set_style", "target": "box", "name": "stroke", "value": "#112233", "source": "E"},
                {"id": "move", "op": "move", "target": "entity-label--a", "dx": 5, "dy": -2, "source": "E"},
                {"id": "sign", "op": "set_relation_type", "target": "relation--r1", "expected": "activation", "value": "inhibition", "direction": "forward", "source": "E"}
            ]
        }
        _, result = self.run_case(spec, (0, 3))  # Some runtimes only offer a raster PDF converter.
        self.assertIn(result["status"], ("partial", "success"))
        edited = (self.output / "figure.svg").read_text(encoding="utf-8")
        self.assertIn("Protein A", edited)
        self.assertNotIn(">Kinase A<", edited)
        self.assertIn("#ddeeff", edited)
        self.assertIn('data-note="keep"', edited)
        self.assertIn("Control", edited)
        self.assertIn("translate(5 -2)", edited)
        self.assertIn("stroke:#112233", edited)
        tree = ET.parse(str(self.output / "figure.svg"))
        by_id = {e.attrib.get("id"): e for e in tree.getroot().iter()}
        self.assertEqual(by_id["relation--r1"].attrib["data-relation-type"], "inhibition")
        self.assertIn("display:none", by_id["relation-arrow-end--r1"].attrib.get("style", ""))
        self.assertNotIn("display:none", by_id["relation-bar-end--r1"].attrib.get("style", ""))
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["preservation"]["pass"], report["preservation"])
        self.assertEqual(len(report["applied_changes"]), 5)
        self.assertEqual(report["preservation"]["source_element_count"], report["preservation"]["output_element_count"])
        self.assertTrue(result["export_checks"]["png"]["pass"])
        # Inspect actual pixels, not only XML display flags: converters that ignore
        # display:none must still not resurrect hidden start/end arrowheads.
        try:
            from PIL import Image
            with Image.open(str(self.output / "figure.png")) as image:
                rgb = image.convert("RGB")
                def red_pixels(box):
                    raw = rgb.crop(box).tobytes()
                    return sum(1 for i in range(0, len(raw), 3)
                               if raw[i] > 140 and raw[i + 1] < 120 and raw[i + 2] < 120 and raw[i] > raw[i + 1] * 1.4)
                self.assertEqual(red_pixels((202, 57, 220, 67)), 0)  # hidden start arrow upper wing
                self.assertEqual(red_pixels((382, 57, 399, 67)), 0)  # hidden end arrow upper wing
                self.assertGreater(red_pixels((397, 58, 403, 66)), 0)  # visible target T-bar
        except ImportError:
            self.skipTest("Pillow needed for actual edited-pixel semantics")
        if not result["export_checks"]["pdf"]["pass"]:
            self.assertEqual(result["status"], "partial")

    def test_atomic_rollback_on_stale_expected_text(self):
        write(self.input / "old.svg", '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100"><g id="x"><text x="5" y="20">Actual</text></g><g id="keep"><text x="5" y="50">Keep</text></g></svg>')
        write(self.input / "edit.md", "Change Expected to Changed.")
        spec = {"mode": "edit", "source_svg": "old.svg", "atomic": True,
                "sources": [{"id": "E", "file": "edit.md", "quote": "Change Expected to Changed."}],
                "operations": [{"op": "set_text", "target": "x", "expected": "Expected", "value": "Changed", "source": "E"}]}
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["atomic_rollback"])
        self.assertEqual(report["applied_changes"], [])
        self.assertIn("Actual", (self.output / "figure.svg").read_text(encoding="utf-8"))
        self.assertNotIn("Changed", (self.output / "figure.svg").read_text(encoding="utf-8"))

    def test_custom_contract_requires_explicit_model_value(self):
        self.case["output_contract"]["scientific_summary"] = "case-specific concise summary"
        write(self.input / "case.json", self.case)
        spec = self.base_spec()
        _, result = self.run_case(spec, 3)
        self.assertIn("scientific_summary", result)
        self.assertIsNone(result["scientific_summary"])
        self.assertIn("scientific_summary", result["output_contract_coverage"]["unmapped"])
        spec["contract_values"] = {"scientific_summary": "Synthetic Kinase A to Protein B activation and Protein B to Process C inhibition."}
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["scientific_summary"], spec["contract_values"]["scientific_summary"])

    def test_missing_spec_still_writes_failed_contract_result(self):
        proc = subprocess.run([sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
                               "--task", str(self.input / "task.md"), "--spec", str(self.work / "absent.json"),
                               "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        for key in self.case["output_contract"]:
            self.assertIn(key, result)

    def test_unjudgeable_is_distinct_from_software_failure(self):
        spec = self.base_spec()
        spec["unjudgeable"] = True
        spec["unjudgeable_reason"] = "Synthetic conflict: source statements are incompatible."
        _, result = self.run_case(spec, 4)
        self.assertEqual(result["status"], "unjudgeable")
        self.assertIn("Synthetic conflict", " ".join(result["uncertainty"]))
        self.assertFalse((self.output / "figure.svg").exists())

    def test_corrupt_png_fails_real_inspection(self):
        _, result = self.run_case(self.base_spec(), 0)
        self.assertTrue(result["export_checks"]["pass"])
        (self.output / "figure.png").write_bytes(b"not a png")
        proc = subprocess.run([sys.executable, str(TOOL), "check-exports", "--prefix", str(self.output / "figure"),
                               "--report", str(self.output / "render_report.json"), "--work-dir", str(self.work)],
                              capture_output=True, text=True, timeout=90)
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        # check-exports prints to stdout when no --out is supplied.
        self.assertIn('"pass": false', proc.stdout)
        self.assertIn("invalid PNG signature", proc.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
