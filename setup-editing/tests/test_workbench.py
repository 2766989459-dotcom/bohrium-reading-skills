#!/usr/bin/env python3
"""Real subprocess regressions using synthetic, explicitly non-official cases."""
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
TOOL = ROOT / "scripts" / "setup_workbench.py"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        path.write_text(value, encoding="utf-8")
    else:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class WorkbenchRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="wb-regression-"))
        self.input = self.tmp / "input"
        self.work = self.tmp / "work"
        self.output = self.tmp / "output"
        self.input.mkdir()
        self.case = {
            "case_id": "synthetic-not-official",
            "output_contract": {
                "editable_source": "SVG source",
                "export_files": "PNG and PDF",
                "evidence_sources": "verified source records",
                "data_mapping": "mapping JSON",
                "modification_record": "actual changes",
                "export_validation": "real export checks"
            }
        }
        write(self.input / "case.json", self.case)
        write(self.input / "task.md", "Synthetic regression only. Draw the declared apparatus.")
        write(self.input / "methods.md", "Pump P1 outlet feeds Reactor R1 inlet at 25 mL/min.")

    def tearDown(self):
        if os.environ.get("SETUP_WORKBENCH_KEEP"):
            print("KEPT", self.tmp)
        else:
            shutil.rmtree(self.tmp)

    def run_case(self, spec, expected=0):
        write(self.work / "setup_spec.json", spec)
        proc = subprocess.run([
            sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
            "--task", str(self.input / "task.md"), "--spec", str(self.work / "setup_spec.json"),
            "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)
        ], capture_output=True, text=True, timeout=120)
        if proc.returncode != expected:
            self.fail("exit %s expected %s\nSTDOUT %s\nSTDERR %s" % (proc.returncode, expected, proc.stdout, proc.stderr))
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        return proc, result

    def apparatus_spec(self):
        return {
            "schema_version": "setup-workbench/2.0", "mode": "apparatus",
            "title": "Synthetic pump–reactor regression (not an official answer)",
            "sources": [{"id": "M1", "file": "methods.md",
                         "quote": "Pump P1 outlet feeds Reactor R1 inlet at 25 mL/min."}],
            "components": [
                {"id": "pump1", "label": "Pump P1", "kind": "pump",
                 "ports": [{"id": "in", "side": "left"}, {"id": "out", "side": "right"}], "source": "M1"},
                {"id": "reactor1", "label": "Reactor R1", "kind": "reactor",
                 "ports": [{"id": "in", "side": "left"}, {"id": "out", "side": "right"}], "source": "M1"}
            ],
            "links": [{"id": "feed", "from": "pump1", "to": "reactor1", "from_port": "out",
                       "to_port": "in", "flow": "material", "direction": "forward", "source": "M1"}],
            "data_mappings": [{"id": "flowrate", "target": "feed", "channel": "edge_label",
                               "name": "Flow", "value": 25, "unit": "mL/min", "source": "M1"}],
            "layout": {"width": 9, "height": 5.5, "dpi": 300, "auto_expand": False}
        }

    def test_apparatus_pipeline_real_exports_and_contract(self):
        _, result = self.run_case(self.apparatus_spec(), 0)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["case_id"], "synthetic-not-official")
        for field in self.case["output_contract"]:
            self.assertIn(field, result)
            self.assertIsNotNone(result[field])
        self.assertTrue(result["sources"][0]["verified"])
        self.assertTrue(result["export_checks"]["pass"])
        self.assertTrue(result["export_checks"]["pdf"]["all_fonts_embedded"])
        self.assertTrue(result["export_checks"]["png"]["nonblank"])
        self.assertEqual(result["export_checks"]["png"]["expected_pixels"], [2700, 1650])
        svg = (self.output / "setup.svg").read_text(encoding="utf-8")
        self.assertIn("layer-component", svg)
        self.assertIn("layer-port", svg)
        self.assertIn("layer-link", svg)
        self.assertIn("Pump P1", svg)
        self.assertIn("25 mL/min", svg)
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertLess(report["canvas"]["positions"]["pump1"][0], report["canvas"]["positions"]["reactor1"][0])
        start = report["port_positions"]["pump1.out"]
        end = report["port_positions"]["reactor1.in"]
        self.assertNotEqual([start["x"], start["y"]], report["canvas"]["positions"]["pump1"])
        self.assertNotEqual([end["x"], end["y"]], report["canvas"]["positions"]["reactor1"])
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping["data_mappings"][0]["value"], 25)
        self.assertTrue(mapping["data_mappings"][0]["source_bindings"][0]["verified"])
        # Re-running the same source/spec must preserve the semantic spec hash and canvas.
        first_hash = mapping["spec_sha256"]
        first_positions = report["canvas"]["positions"]
        first_export_hashes = {fmt: rec["sha256"] for fmt, rec in report["exports"].items()}
        _, second = self.run_case(self.apparatus_spec(), 0)
        mapping2 = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        report2 = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping2["spec_sha256"], first_hash)
        self.assertEqual(report2["canvas"]["positions"], first_positions)
        self.assertEqual({fmt: rec["sha256"] for fmt, rec in report2["exports"].items()}, first_export_hashes)
        self.assertTrue(all(rec["pass"] for rec in report2["contrast"]["records"]))

    def test_route_branch_merge_recycle_waste_milestone_and_legend(self):
        text = ("1 Prepare sample. 2 Split into assay A and assay B. 3 Merge findings. "
                "Assay A returns to Prepare sample when invalid. Discard invalid material. Milestone after Merge findings.")
        write(self.input / "route.txt", text)
        spec = {
            "mode": "route", "title": "Synthetic route regression",
            "sources": [{"id": "R", "file": "route.txt", "quote": text}],
            "steps": [
                {"id": "prepare", "label": "Prepare sample", "order": 1, "stage": "Preparation", "source": "R"},
                {"id": "a", "label": "Assay A", "order": 2, "stage": "Assay", "source": "R"},
                {"id": "b", "label": "Assay B", "order": 3, "stage": "Assay", "source": "R"},
                {"id": "merge", "label": "Merge findings", "order": 4, "stage": "Integration", "source": "R"},
                {"id": "discard", "label": "Discard invalid material", "order": 5, "stage": "Waste", "source": "R"}
            ],
            "step_links": [
                {"id": "seq1", "from": "prepare", "to": "a", "type": "sequence", "source": "R"},
                {"id": "br", "from": "prepare", "to": "b", "type": "branch", "source": "R"},
                {"id": "m1", "from": "a", "to": "merge", "type": "merge", "source": "R"},
                {"id": "m2", "from": "b", "to": "merge", "type": "merge", "source": "R"},
                {"id": "rec", "from": "a", "to": "prepare", "type": "recycle", "source": "R"},
                {"id": "w", "from": "a", "to": "discard", "type": "waste", "source": "R"}
            ],
            "milestones": [{"id": "ms", "at": "merge", "label": "Milestone", "source": "R"}],
            "layout": {"width": 13, "height": 7, "dpi": 160, "auto_expand": True}
        }
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertLess(report["canvas"]["positions"]["prepare"][0], report["canvas"]["positions"]["merge"][0])
        svg = (self.output / "setup.svg").read_text(encoding="utf-8")
        self.assertIn("layer-milestone", svg)
        self.assertIn("Recycle / 回流", svg)
        self.assertIn("Waste / 废弃", svg)
        self.assertIn("Branch / 分支", svg)
        self.assertEqual(report["geometry"]["edge_crossings"], [])
        self.assertEqual(report["geometry"]["edge_node_intersections"], [])
        self.assertEqual(report["canvas"]["splines"], "ortho")
        for route in report["edge_routes"]:
            self.assertGreaterEqual(len(route["waypoints"]), 2)
            for p, q in zip(route["waypoints"], route["waypoints"][1:]):
                self.assertTrue(abs(p[0] - q[0]) < 1e-6 or abs(p[1] - q[1]) < 1e-6, route["id"])

    def test_unverified_quote_is_partial_not_success(self):
        spec = self.apparatus_spec()
        spec["sources"][0]["quote"] = "This sentence is not in the material."
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        source_check = next(c for c in result["validation"]["checks"] if c["name"] == "source_binding")
        self.assertFalse(source_check["pass"])
        self.assertFalse(result["sources"][0]["verified"])
        self.assertTrue((self.output / "setup.svg").is_file())

    def test_data_value_must_occur_in_its_own_source_quote(self):
        spec = self.apparatus_spec()
        spec["data_mappings"][0]["value"] = 30
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        value_check = next(c for c in result["validation"]["checks"] if c["name"] == "data_value_binding")
        self.assertFalse(value_check["pass"])
        self.assertIn("30", " ".join(value_check["items"]))

    def test_bad_port_is_reported_and_edge_not_silently_dropped(self):
        spec = self.apparatus_spec()
        spec["links"][0]["to_port"] = "missing"
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        self.assertFalse(next(c for c in result["validation"]["checks"] if c["name"] == "port_to_port_links")["pass"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["skipped_edges"][0]["reason"], "unknown named port")
        self.assertFalse(next(c for c in result["validation"]["checks"] if c["name"] == "rendered_edge_completeness")["pass"])

    def test_source_preserving_edit_and_expected_old_guard(self):
        svg = '''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="400" height="160" viewBox="0 0 400 160">
 <g id="layer-component"><rect id="box" x="30" y="40" width="160" height="60" fill="#eeeeee"/>
 <g id="labelA"><text x="45" y="75" font-family="DejaVu Sans" font-size="18">Old</text></g></g>
 <g id="untouched" data-note="keep"><text x="230" y="75">Control</text></g>
</svg>'''
        write(self.input / "old.svg", svg)
        write(self.input / "instructions.md", "Rename Old to New, make the box fill #ddeeff, set stroke #112233, and move labelA by 5 -2.")
        spec = {
            "mode": "edit", "source_svg": "old.svg", "atomic": True,
            "sources": [{"id": "T", "file": "instructions.md", "quote": "Rename Old to New, make the box fill #ddeeff, set stroke #112233, and move labelA by 5 -2."}],
            "operations": [
                {"id": "rename", "op": "set_text", "target": "labelA", "expected": "Old", "value": "New", "source": "T"},
                {"id": "fill", "op": "set_attribute", "target": "box", "name": "fill", "expected": "#eeeeee", "value": "#ddeeff", "source": "T"},
                {"id": "stroke", "op": "set_style", "target": "box", "name": "stroke", "value": "#112233", "source": "T"},
                {"id": "move", "op": "move", "target": "labelA", "dx": 5, "dy": -2, "source": "T"}
            ]
        }
        # Conversion support differs by runtime. Accept only an honest success/partial.
        write(self.work / "setup_spec.json", spec)
        proc = subprocess.run([sys.executable, str(TOOL), "run", "--case", str(self.input/"case.json"),
                               "--task", str(self.input/"task.md"), "--spec", str(self.work/"setup_spec.json"),
                               "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)],
                              capture_output=True, text=True, timeout=120)
        self.assertIn(proc.returncode, (0, 3), proc.stdout + proc.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertIn(result["status"], ("success", "partial"))
        edited = (self.output / "setup.svg").read_text(encoding="utf-8")
        self.assertIn("New", edited); self.assertNotIn(">Old<", edited)
        self.assertIn("#ddeeff", edited); self.assertIn('data-note="keep"', edited); self.assertIn("Control", edited)
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["preservation"]["pass"])
        self.assertEqual(len(report["applied_changes"]), 4)
        self.assertEqual(report["preservation"]["source_element_count"], report["preservation"]["output_element_count"])
        self.assertIn("translate(5 -2)", edited)
        self.assertIn("stroke:#112233", edited)
        for fmt in ("png", "pdf"):
            rec = result["export_checks"][fmt]
            if rec["pass"]:
                self.assertGreater((self.output / ("setup." + fmt)).stat().st_size, 100)
            else:
                self.assertEqual(result["status"], "partial")
        pdf = result["export_checks"]["pdf"]
        if pdf.get("pass") and pdf.get("fonts") == []:
            self.assertTrue(pdf["raster_pdf_accepted"])
            self.assertIsNone(pdf["all_fonts_embedded"])
            self.assertIn("editable SVG", pdf["warning"])

    def test_atomic_rollback_on_stale_expected_text(self):
        write(self.input / "old.svg", '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100"><g id="x"><text x="5" y="20">Actual</text></g><g id="keep"><text x="5" y="50">Keep</text></g></svg>')
        write(self.input / "edit.txt", "Change Expected to Changed.")
        spec = {"mode": "edit", "source_svg": "old.svg", "atomic": True,
                "sources": [{"id": "E", "file": "edit.txt", "quote": "Change Expected to Changed."}],
                "operations": [{"op": "set_text", "target": "x", "expected": "Expected", "value": "Changed", "source": "E"}]}
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["atomic_rollback"])
        self.assertEqual(report["applied_changes"], [])
        self.assertIn("Actual", (self.output / "setup.svg").read_text(encoding="utf-8"))
        self.assertNotIn("Changed", (self.output / "setup.svg").read_text(encoding="utf-8"))

    def test_actual_csv_binds_numeric_data_mapping(self):
        write(self.input / "values.csv", "connection,value,unit\nP1-R1,25,mL/min\n")
        spec = self.apparatus_spec()
        spec["sources"].append({"id": "CSV", "file": "values.csv", "quote": "P1-R1,25,mL/min",
                                "locator": {"lines": [2, 2]}})
        spec["data_mappings"][0]["source"] = "CSV"
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success")
        csv_source = next(s for s in result["sources"] if s["id"] == "CSV")
        self.assertTrue(csv_source["verified"])
        self.assertEqual(csv_source["locator"]["lines"], [2, 2])

    def test_actual_pdf_quote_without_preextracted_answer_layer(self):
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            fig = plt.figure(figsize=(5, 2))
            fig.text(0.1, 0.5, "Pump P1 outlet feeds Reactor R1 inlet at 25 mL/min.", fontsize=10)
            fig.savefig(str(self.input / "source.pdf"), format="pdf")
            plt.close(fig)
        except Exception as exc:
            self.skipTest("Matplotlib PDF fixture unavailable: %s" % exc)
        spec = self.apparatus_spec()
        spec["sources"] = [{"id": "PDF", "file": "source.pdf", "page": 1,
                            "quote": "Pump P1 outlet feeds Reactor R1 inlet at 25 mL/min."}]
        for collection in ("components", "links", "data_mappings"):
            for item in spec[collection]:
                item["source"] = "PDF"
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        self.assertTrue(result["sources"][0]["verified"])
        self.assertIn(result["sources"][0]["extractor"], ("pypdf", "pdftotext"))

    def test_custom_contract_field_requires_explicit_model_value(self):
        self.case["output_contract"]["scientific_summary"] = "case-specific concise summary"
        write(self.input / "case.json", self.case)
        spec = self.apparatus_spec()
        _, result = self.run_case(spec, 3)
        self.assertIn("scientific_summary", result)
        self.assertIsNone(result["scientific_summary"])
        self.assertIn("scientific_summary", result["output_contract_coverage"]["unmapped"])
        spec["contract_values"] = {"scientific_summary": "Synthetic P1 to R1 material-flow diagram; no scientific performance claim."}
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["scientific_summary"], spec["contract_values"]["scientific_summary"])

    def test_missing_spec_still_writes_failed_contract_result(self):
        proc = subprocess.run([sys.executable, str(TOOL), "run", "--case", str(self.input/"case.json"),
                               "--task", str(self.input/"task.md"), "--spec", str(self.work/"absent.json"),
                               "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        for key in self.case["output_contract"]:
            self.assertIn(key, result)

    def test_unjudgeable_is_distinct_from_failure(self):
        spec = self.apparatus_spec()
        spec["unjudgeable"] = True
        spec["unjudgeable_reason"] = "Synthetic conflict: two incompatible connections are declared."
        _, result = self.run_case(spec, 4)
        self.assertEqual(result["status"], "unjudgeable")
        self.assertIn("Synthetic conflict", " ".join(result["uncertainty"]))
        self.assertFalse((self.output / "setup.svg").exists())

    def test_named_port_obstacle_detour_and_external_recycle(self):
        text = "Pump outlet feeds reactor inlet. Reactor bottom recycle returns to pump bottom. Sensor is beside the line."
        write(self.input / "methods.md", text)
        ports = lambda values: [{"id": name, "side": side} for name, side in values]
        spec = {
            "mode": "apparatus", "title": "Synthetic named-port obstacle routing",
            "sources": [{"id": "M", "file": "methods.md", "quote": text}],
            "components": [
                {"id": "pump", "label": "Pump", "kind": "pump", "source": "M",
                 "ports": ports([("out", "right"), ("return", "bottom")])},
                {"id": "reactor", "label": "Reactor", "kind": "reactor", "source": "M",
                 "ports": ports([("in", "left"), ("recycle", "bottom")])},
                {"id": "sensor", "label": "Sensor", "kind": "sensor", "source": "M", "ports": []}
            ],
            "links": [
                {"id": "feed", "from": "pump", "from_port": "out", "to": "reactor", "to_port": "in",
                 "flow": "material", "direction": "forward", "source": "M"},
                {"id": "back", "from": "reactor", "from_port": "recycle", "to": "pump", "to_port": "return",
                 "flow": "material", "direction": "forward", "role": "recycle", "source": "M"}
            ],
            "layout": {"width": 10, "height": 6, "dpi": 150, "auto_expand": False, "splines": "ortho",
                       "positions": {"pump": {"x": 1.4, "y": 3.4}, "reactor": {"x": 8.6, "y": 3.4},
                                     "sensor": {"x": 5.0, "y": 3.4}}}
        }
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["geometry"]["edge_node_intersections"], [])
        feed = next(r for r in report["edge_routes"] if r["id"] == "feed")
        self.assertGreater(len(feed["waypoints"]), 2)
        self.assertEqual(feed["start"], [report["port_positions"]["pump.out"]["x"], report["port_positions"]["pump.out"]["y"]])
        self.assertEqual(feed["end"], [report["port_positions"]["reactor.in"]["x"], report["port_positions"]["reactor.in"]["y"]])
        back = next(r for r in report["edge_routes"] if r["id"] == "back")
        self.assertEqual(len({tuple(p) for p in back["waypoints"]}), len(back["waypoints"]))

    def test_vertical_rankdir_and_curved_splines_real_exports(self):
        text = "1 Prepare. 2 Incubate. 3 Read result."
        write(self.input / "route.txt", text)
        spec = {
            "mode": "route", "title": "Synthetic vertical curved route",
            "sources": [{"id": "R", "file": "route.txt", "quote": text}],
            "steps": [{"id": x, "label": label, "order": i, "stage": "Assay", "source": "R"}
                      for i, (x, label) in enumerate((("prepare", "Prepare"), ("incubate", "Incubate"), ("read", "Read result")), 1)],
            "step_links": [
                {"id": "e1", "from": "prepare", "to": "incubate", "type": "sequence", "source": "R"},
                {"id": "e2", "from": "incubate", "to": "read", "type": "sequence", "source": "R"}
            ],
            "layout": {"width": 7, "height": 8, "dpi": 150, "auto_expand": True,
                       "rankdir": "TB", "splines": "curved"}
        }
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        positions = report["canvas"]["positions"]
        self.assertGreater(positions["prepare"][1], positions["incubate"][1])
        self.assertGreater(positions["incubate"][1], positions["read"][1])
        self.assertTrue(all(r["spline"] == "curved" for r in report["edge_routes"]))
        self.assertTrue(result["export_checks"]["pass"])

    def test_dark_source_mapped_node_gets_high_contrast_text(self):
        text = "Pump P1 outlet feeds Reactor R1 inlet at 25 mL/min. Pump category is dark."
        write(self.input / "methods.md", text)
        spec = self.apparatus_spec()
        spec["sources"][0]["quote"] = text
        spec["data_mappings"].append({"id": "category", "target": "pump1", "channel": "node_color",
                                      "value": "dark", "color": "#111111", "source": "M1"})
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        record = next(r for r in report["contrast"]["records"] if r["id"] == "component-label--pump1")
        self.assertEqual(record["foreground"], "#ffffff")
        self.assertGreaterEqual(record["ratio"], 4.5)
        self.assertTrue(all(r["ratio"] >= 4.5 for r in report["contrast"]["records"]))

    def test_long_labels_are_not_truncated_and_auto_expand_remains_readable(self):
        spec = self.apparatus_spec()
        long_label = "Pump with a deliberately long synthetic label whose final words must remain visible"
        spec["components"][0]["label"] = long_label
        spec["layout"]["auto_expand"] = True
        spec["layout"]["dpi"] = 150
        spec["style"] = {"wrap_characters": 18}
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["node_label_overflow"], [])
        self.assertGreater(report["canvas"]["node_height"], 0.88)
        svg = (self.output / "setup.svg").read_text(encoding="utf-8")
        self.assertIn("deliberately long", svg)
        self.assertIn(">visible</text>", svg)
        self.assertTrue(result["export_checks"]["pass"])

    def test_unavoidable_polyline_crossing_is_warning_not_partial(self):
        text = "A feeds D and B feeds C in a synthetic crossing-only geometry regression."
        write(self.input / "methods.md", text)
        def node(nid):
            return {"id": nid, "label": nid, "kind": "generic", "source": "M",
                    "ports": [{"id": "in", "side": "left"}, {"id": "out", "side": "right"}]}
        spec = {
            "mode": "apparatus", "title": "Synthetic crossing warning regression",
            "sources": [{"id": "M", "file": "methods.md", "quote": text}],
            "components": [node(x) for x in ("A", "B", "C", "D")],
            "links": [
                {"id": "ad", "from": "A", "from_port": "out", "to": "D", "to_port": "in",
                 "flow": "material", "direction": "forward", "source": "M"},
                {"id": "bc", "from": "B", "from_port": "out", "to": "C", "to_port": "in",
                 "flow": "info", "direction": "forward", "source": "M"}
            ],
            "layout": {"width": 10, "height": 7, "dpi": 120, "auto_expand": False, "splines": "polyline",
                       "positions": {"A": {"x": 2, "y": 5}, "B": {"x": 2, "y": 2},
                                     "C": {"x": 8, "y": 5}, "D": {"x": 8, "y": 2}}}
        }
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        crossing = next(c for c in result["validation"]["checks"] if c["name"] == "edge_crossing_review")
        self.assertFalse(crossing["pass"])
        self.assertEqual(crossing["severity"], "warning")
        self.assertTrue(crossing["items"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
