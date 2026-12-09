#!/usr/bin/env python3
"""Synthetic-only subprocess regressions; no official case or expected answer."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "scripts" / "chart_workbench.py"


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(value, str):
        path.write_text(value, encoding="utf-8")
    else:
        path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class ChartWorkbenchRegression(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="chart-regression-"))
        self.input = self.tmp / "input"
        self.work = self.tmp / "work"
        self.output = self.tmp / "output"
        self.input.mkdir()
        self.case = {
            "case_id": "synthetic-chart-not-official",
            "output_contract": {
                "editable_source": "editable SVG path",
                "export_files": "real PNG and PDF paths",
                "evidence_sources": "verified source records and data versions",
                "data_mapping": "per-mark mapping and verification",
                "modification_record": "actual changes",
                "export_validation": "real export checks"
            }
        }
        write(self.input / "case.json", self.case)
        write(self.input / "task.md", "Synthetic regression only. Draw the declared source-bound chart at 200 dpi.")
        self.methods = ("Synthetic methods: Time is measured in h. Response is measured in a.u. "
                        "Error bars show SEM; n=3. Control and Treatment are the two series. "
                        "The 0 versus 2 comparison is *.")
        write(self.input / "methods.md", self.methods)
        write(self.input / "values.csv",
              "time,control_mean,control_sem,treatment_mean,treatment_sem\n"
              "0,1.0,0.1,2.0,0.2\n1,1.5,0.2,3.0,0.1\n2,2.5,0.1,4.0,0.3\n")

    def tearDown(self):
        if os.environ.get("CHART_WORKBENCH_KEEP"):
            print("KEPT", self.id(), self.tmp)
        else:
            shutil.rmtree(self.tmp)

    def source(self):
        return [{"id": "M", "file": "methods.md", "quote": self.methods}]

    def bar_spec(self):
        ref = lambda column: {"file": "values.csv", "column": column, "rows": [1, 2, 3]}
        return {
            "schema_version": "chart-workbench/2.0", "mode": "chart", "chart_type": "bar",
            "title": "Synthetic grouped response (not an official answer)", "sources": self.source(),
            "category_source": ref("time"), "categories": ["0", "1", "2"],
            "series": [
                {"id": "control", "name": "Control", "color": "#0072B2", "source": ref("control_mean"),
                 "values": [1.0, 1.5, 2.5], "error_source": ref("control_sem"), "errors": [0.1, 0.2, 0.1],
                 "error_type": "SEM", "evidence_source": "M"},
                {"id": "treatment", "name": "Treatment", "color": "#D55E00", "source": ref("treatment_mean"),
                 "values": [2.0, 3.0, 4.0], "error_source": ref("treatment_sem"), "errors": [0.2, 0.1, 0.3],
                 "error_type": "SEM", "evidence_source": "M"}
            ],
            "sample_size": {"n": 3, "evidence_source": "M"},
            "x_axis": {"label": "Time", "unit": "h", "scale": "linear", "evidence_source": "M"},
            "y_axis": {"label": "Response", "unit": "a.u.", "scale": "linear", "evidence_source": "M"},
            "legend": ["Control", "Treatment"],
            "significance": [{"categories": ["0", "2"], "level": "*", "evidence_source": "M"}],
            "style": {"width": 7, "height": 4.8, "dpi": 200, "font_size": 9, "png_color_mode": "RGB"}
        }

    def run_case(self, spec, expected=0):
        write(self.work / "chart_spec.json", spec)
        proc = subprocess.run([
            sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
            "--task", str(self.input / "task.md"), "--spec", str(self.work / "chart_spec.json"),
            "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)
        ], capture_output=True, text=True, timeout=120)
        if proc.returncode != expected:
            self.fail("exit %s expected %s\nSTDOUT %s\nSTDERR %s" % (proc.returncode, expected, proc.stdout, proc.stderr))
        result_path = self.output / "result.json"
        self.assertTrue(result_path.is_file(), proc.stdout + proc.stderr)
        return proc, json.loads(result_path.read_text(encoding="utf-8"))

    def assert_contract(self, result):
        self.assertEqual(result["case_id"], "synthetic-chart-not-official")
        for key in self.case["output_contract"]:
            self.assertIn(key, result)

    def test_csv_bar_pipeline_numeric_geometry_errorbars_exports_and_repeat(self):
        _, result = self.run_case(self.bar_spec(), 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        self.assert_contract(result)
        self.assertTrue(result["export_checks"]["pass"])
        self.assertTrue(result["export_checks"]["pdf"]["all_fonts_embedded"])
        self.assertTrue(result["export_checks"]["pdf"]["pdf_preview_nonblank"])
        self.assertTrue(result["export_checks"]["png"]["nonblank"])
        self.assertEqual(result["export_checks"]["png"]["expected_pixels"], [1400, 960])
        self.assertEqual(result["export_checks"]["png"]["mode"], "RGB")
        svg = (self.output / "chart.svg").read_text(encoding="utf-8")
        for token in ("layer-series", "layer-axis", "layer-legend", "layer-title", "data-source-file", "Control"):
            self.assertIn(token, svg)
        self.assertNotIn("<image", svg)
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(len(mapping["marks"]), 6)
        self.assertTrue(mapping["verification"]["all_marks_verified"])
        self.assertTrue(mapping["reverse_source_index"])
        first = mapping["marks"][0]
        self.assertEqual(first["value"], 1.0)
        self.assertEqual(first["value_binding"]["source"]["csv_line"], 2)
        channels = {x["channel"] for x in first["numeric_checks"]}
        self.assertTrue({"height", "bottom", "error_lower", "error_upper"} <= channels)
        self.assertTrue(all(x["pass"] for x in first["numeric_checks"]))
        # Same actual bytes and spec produce the same semantic ledger and geometry.
        first_hash = mapping["spec_sha256"]
        _, second = self.run_case(self.bar_spec(), 0)
        mapping2 = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping2["spec_sha256"], first_hash)
        self.assertEqual(mapping2["marks"], mapping["marks"])
        self.assertEqual(second["status"], "success")

    def test_copied_numeric_mismatch_is_partial_and_source_value_wins(self):
        spec = self.bar_spec(); spec["series"][0]["values"][0] = 999
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        fidelity = next(x for x in result["validation"]["checks"] if x["name"] == "provided_value_fidelity")
        self.assertFalse(fidelity["pass"])
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(mapping["marks"][0]["value"], 1.0)
        self.assertTrue(mapping["verification"]["all_marks_verified"])

    def test_json_scatter_log_scales_asymmetric_errors_and_numeric_color(self):
        write(self.input / "records.json", {"records": [
            {"x": 1, "y": 2, "lo": 0.2, "hi": 0.4, "dose": 1},
            {"x": 2, "y": 4, "lo": 0.3, "hi": 0.2, "dose": 10},
            {"x": 10, "y": 20, "lo": 1.0, "hi": 2.0, "dose": 100}
        ]})
        text = "Synthetic scatter: Dose and response use a.u.; errors are SD with n=4."
        write(self.input / "scatter.md", text)
        ref = lambda column: {"file": "records.json", "json_pointer": "/records", "column": column, "rows": "all"}
        spec = {
            "mode": "chart", "chart_type": "scatter", "title": "Synthetic log scatter",
            "sources": [{"id": "S", "file": "scatter.md", "quote": text}],
            "series": [{"id": "cohort", "name": "Cohort", "x_source": ref("x"), "y_source": ref("y"),
                         "lower_error_source": ref("lo"), "upper_error_source": ref("hi"),
                         "errors": [[0.2, 0.4], [0.3, 0.2], [1.0, 2.0]], "error_type": "SD",
                         "evidence_source": "S", "color_source": ref("dose"), "color_values": [1, 10, 100],
                         "color_scale": {"label": "Dose", "unit": "a.u.", "scale": "log", "cmap": "viridis",
                                         "evidence_source": "S"}}],
            "sample_size": {"n": 4, "evidence_source": "S"},
            "x_axis": {"label": "Dose", "unit": "a.u.", "scale": "log", "evidence_source": "S"},
            "y_axis": {"label": "Response", "unit": "a.u.", "scale": "log", "evidence_source": "S"},
            "legend": ["Cohort"], "style": {"width": 6.5, "height": 4.5, "dpi": 180, "png_color_mode": "RGB"}
        }
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["axis_scale_audit"]["x"]["actual"], "log")
        self.assertEqual(report["axis_scale_audit"]["y"]["actual"], "log")
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertTrue(mapping["verification"]["all_marks_verified"])
        self.assertEqual(mapping["marks"][0]["x_binding"]["source"]["json_pointer"], "/records/0/x")
        channels = {c["channel"] for c in mapping["marks"][0]["numeric_checks"]}
        self.assertTrue({"x", "y", "error_lower", "error_upper", "color_value", "color_rgba"} <= channels)

    def test_heatmap_every_cell_and_color_is_vector_and_verified(self):
        write(self.input / "matrix.csv", "sample,geneA,geneB\nS1,1,10\nS2,100,1000\n")
        text = "Synthetic heatmap: Expression is measured in a.u."
        write(self.input / "heatmap.md", text)
        spec = {
            "mode": "chart", "chart_type": "heatmap", "title": "Synthetic expression heatmap",
            "sources": [{"id": "H", "file": "heatmap.md", "quote": text}],
            "matrix_source": {"file": "matrix.csv", "columns": ["geneA", "geneB"], "rows": "all"},
            "row_label_source": {"file": "matrix.csv", "column": "sample", "rows": "all"},
            "x_axis": {"label": "Gene"}, "y_axis": {"label": "Sample"},
            "color_scale": {"label": "Expression", "unit": "a.u.", "scale": "log", "cmap": "viridis",
                            "vmin": 1, "vmax": 1000, "evidence_source": "H"},
            "style": {"width": 6, "height": 4, "dpi": 180, "png_color_mode": "RGB"}
        }
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        self.assertEqual(len(mapping["marks"]), 4)
        self.assertTrue(mapping["verification"]["all_marks_verified"])
        self.assertTrue(all(any(c["channel"] == "color_rgba" and c["pass"] for c in x["numeric_checks"]) for x in mapping["marks"]))
        self.assertEqual(result["export_checks"]["svg"]["raster_image_count"], 0)
        self.assertTrue(result["export_checks"]["svg"]["vector_only_pass"])

    def test_boxplot_json_raw_observations_quartiles_and_median(self):
        write(self.input / "distributions.json", {"control": [1, 2, 3, 4], "treated": [2, 4, 6, 8]})
        text = "Synthetic boxplot: Response is measured in a.u."
        write(self.input / "box.md", text)
        spec = {
            "mode": "chart", "chart_type": "boxplot", "title": "Synthetic distributions",
            "sources": [{"id": "B", "file": "box.md", "quote": text}],
            "distributions": [
                {"id": "control", "label": "Control", "source": {"file": "distributions.json", "json_pointer": "/control", "rows": "all"}},
                {"id": "treated", "label": "Treated", "source": {"file": "distributions.json", "json_pointer": "/treated", "rows": "all"}}
            ],
            "x_axis": {"label": "Group"}, "y_axis": {"label": "Response", "unit": "a.u.", "evidence_source": "B"},
            "style": {"width": 6, "height": 4, "dpi": 160, "png_color_mode": "RGB"}
        }
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        mapping = json.loads((self.output / "mapping.json").read_text(encoding="utf-8"))
        control = mapping["marks"][0]
        self.assertEqual(control["expected"]["q1"], 1.75)
        self.assertEqual(control["expected"]["median"], 2.5)
        self.assertEqual(control["expected"]["q3"], 3.25)
        self.assertEqual(len(control["observations"]), 4)
        self.assertTrue(mapping["verification"]["all_marks_verified"])

    def test_legend_mismatch_is_partial_and_actual_legend_stays_aligned(self):
        spec = self.bar_spec(); spec["chart_type"] = "line"; spec["legend"] = ["Treatment", "Control"]
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        self.assertFalse(next(x for x in result["validation"]["checks"] if x["name"] == "legend_color_style")["pass"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["legend_audit"]["actual"], ["Control", "Treatment"])
        self.assertTrue(report["legend_audit"]["pass"])

    def test_missing_csv_column_fails_honestly_with_complete_contract(self):
        # A previous successful SVG must not be reported as the current failed run's artifact.
        _, first = self.run_case(self.bar_spec(), 0)
        self.assertEqual(first["status"], "success")
        spec = self.bar_spec(); spec["series"][0]["source"]["column"] = "absent"
        _, result = self.run_case(spec, 2)
        self.assertEqual(result["status"], "failed")
        self.assert_contract(result)
        self.assertFalse((self.output / "chart.svg").exists())
        self.assertFalse((self.output / "chart.png").exists())
        self.assertIsNone(result["main_result"])
        self.assertIsNone(result["artifacts"]["chart.png"])
        self.assertIn("source_data_resolution", json.dumps(result["validation"]))

    def test_blank_numeric_cell_is_not_imputed(self):
        write(self.input / "values.csv", "time,control_mean,control_sem,treatment_mean,treatment_sem\n0,1.0,,2.0,0.2\n1,1.5,0.2,3.0,0.1\n2,2.5,0.1,4.0,0.3\n")
        _, result = self.run_case(self.bar_spec(), 2)
        self.assertEqual(result["status"], "failed")
        self.assertIn("empty numeric cell", json.dumps(result["validation"]))
        self.assertFalse((self.output / "chart.svg").exists())

    def test_nonpositive_log_scatter_is_rejected_before_render(self):
        write(self.input / "records.json", {"records": [{"x": 0, "y": 2}]})
        text = "Synthetic log axis uses a.u."
        write(self.input / "scatter.md", text)
        ref = lambda column: {"file": "records.json", "json_pointer": "/records", "column": column, "rows": "all"}
        spec = {"mode": "chart", "chart_type": "scatter", "sources": [{"id": "S", "file": "scatter.md", "quote": text}],
                "series": [{"id": "s", "name": "S", "x_source": ref("x"), "y_source": ref("y")}],
                "x_axis": {"label": "Dose", "unit": "a.u.", "scale": "log", "evidence_source": "S"},
                "y_axis": {"label": "Response", "unit": "a.u.", "scale": "linear", "evidence_source": "S"},
                "style": {"dpi": 120}}
        _, result = self.run_case(spec, 2)
        self.assertEqual(result["status"], "failed")
        self.assertFalse(next(x for x in result["validation"]["checks"] if x["name"] == "scale_domain")["pass"])

    def edit_fixture(self):
        svg = '''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="400" height="160" viewBox="0 0 400 160">
 <g id="layer-series"><rect id="barA" x="30" y="40" width="80" height="80" fill="#0072B2"/></g>
 <g id="labelA"><text x="30" y="30" font-family="DejaVu Sans" font-size="18">Old</text></g>
 <g id="untouched" data-note="keep"><text x="230" y="75">Control</text></g>
</svg>'''
        write(self.input / "old.svg", svg)
        instruction = "Rename Old to New and set barA fill to #D55E00."
        write(self.input / "edit.md", instruction)
        return {"mode": "edit", "source_svg": "old.svg", "atomic": True,
                "sources": [{"id": "T", "file": "edit.md", "quote": instruction}],
                "operations": [
                    {"id": "rename", "op": "set_text", "target": "labelA", "expected": "Old", "value": "New", "evidence_source": "T"},
                    {"id": "color", "op": "set_style", "target": "barA", "name": "fill", "value": "#D55E00", "evidence_source": "T"}
                ]}

    def test_source_preserving_edit_and_real_conversion_checks(self):
        write(self.work / "chart_spec.json", self.edit_fixture())
        proc = subprocess.run([sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
                               "--task", str(self.input / "task.md"), "--spec", str(self.work / "chart_spec.json"),
                               "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)],
                              capture_output=True, text=True, timeout=120)
        self.assertIn(proc.returncode, (0, 3), proc.stdout + proc.stderr)
        result = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertIn(result["status"], ("success", "partial"))
        edited = (self.output / "chart.svg").read_text(encoding="utf-8")
        self.assertIn("New", edited); self.assertNotIn(">Old<", edited)
        self.assertIn("fill:#D55E00", edited); self.assertIn('data-note="keep"', edited); self.assertIn("Control", edited)
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["preservation"]["pass"])
        self.assertEqual(len(report["applied_changes"]), 2)
        for fmt in ("png", "pdf"):
            self.assertIn(fmt, result["export_checks"])
            if not result["export_checks"][fmt]["pass"]:
                self.assertEqual(result["status"], "partial")

    def test_atomic_rollback_on_stale_expected_text(self):
        spec = self.edit_fixture(); spec["operations"][0]["expected"] = "Stale"; spec["operations"][0]["value"] = "Changed"
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertTrue(report["atomic_rollback"]); self.assertEqual(report["applied_changes"], [])
        edited = (self.output / "chart.svg").read_text(encoding="utf-8")
        self.assertIn("Old", edited); self.assertNotIn("Changed", edited); self.assertIn("#0072B2", edited)

    def test_custom_contract_unmapped_then_explicit_value(self):
        self.case["output_contract"]["scientific_summary"] = "case-specific scientific summary"
        write(self.input / "case.json", self.case)
        spec = self.bar_spec()
        _, result = self.run_case(spec, 3)
        self.assertIn("scientific_summary", result); self.assertIsNone(result["scientific_summary"])
        self.assertIn("scientific_summary", result["output_contract_coverage"]["unmapped"])
        spec["contract_values"] = {"scientific_summary": "Synthetic source-bound comparison; no external scientific claim."}
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["scientific_summary"], spec["contract_values"]["scientific_summary"])

    def test_missing_spec_and_unjudgeable_are_distinct(self):
        proc = subprocess.run([sys.executable, str(TOOL), "run", "--case", str(self.input / "case.json"),
                               "--task", str(self.input / "task.md"), "--spec", str(self.work / "absent.json"),
                               "--input-root", str(self.input), "--work-dir", str(self.work), "--out-dir", str(self.output)],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 2)
        failed = json.loads((self.output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(failed["status"], "failed"); self.assert_contract(failed)
        spec = self.bar_spec(); spec["unjudgeable"] = True; spec["unjudgeable_reason"] = "Synthetic conflicting source interpretation."
        _, result = self.run_case(spec, 4)
        self.assertEqual(result["status"], "unjudgeable")
        self.assertIn("Synthetic conflicting", " ".join(result["uncertainty"]))
        self.assertFalse((self.output / "chart.svg").exists())

    def test_corrupt_png_fails_real_export_recheck(self):
        _, result = self.run_case(self.bar_spec(), 0)
        self.assertTrue(result["export_checks"]["pass"])
        (self.output / "chart.png").write_bytes(b"not a png")
        report_path = self.work / "recheck.json"
        proc = subprocess.run([sys.executable, str(TOOL), "check-exports", "--prefix", str(self.output / "chart"),
                               "--report", str(self.output / "render_report.json"), "--work-dir", str(self.work),
                               "--generated", "--out", str(report_path)], capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
        payload = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertFalse(payload["pass"]); self.assertIn("error", payload["png"])

    def test_cjk_long_categories_font_coverage_and_rotation(self):
        write(self.input / "cjk.csv", "时间点,响应\n长时间点名称甲,1.25\n长时间点名称乙,2.5\n")
        text = "合成中文示例：时间单位为 h，响应单位为 a.u.，系列名称为处理组。"
        write(self.input / "cjk.md", text)
        spec = {"mode": "chart", "chart_type": "bar", "title": "合成中文图题（非正式案例）",
                "sources": [{"id": "C", "file": "cjk.md", "quote": text}],
                "category_source": {"file": "cjk.csv", "column": "时间点", "rows": "all"},
                "series": [{"id": "cjk", "name": "处理组", "source": {"file": "cjk.csv", "column": "响应", "rows": "all"}}],
                "x_axis": {"label": "时间", "unit": "h", "evidence_source": "C"},
                "y_axis": {"label": "响应", "unit": "a.u.", "evidence_source": "C"}, "legend": ["处理组"],
                "style": {"width": 7, "height": 4.8, "dpi": 160, "png_color_mode": "RGB", "x_tick_rotation": "auto"}}
        _, result = self.run_case(spec, 0)
        self.assertEqual(result["status"], "success", result["uncertainty"])
        self.assertEqual(result["export_checks"]["font_selected"]["missing_glyphs"], [])
        self.assertIn("长时间点名称甲", result["export_checks"]["svg"]["text_inventory"])
        report = json.loads((self.output / "render_report.json").read_text(encoding="utf-8"))
        self.assertFalse(any(report["tick_label_overlap"].values()))

    def test_untyped_error_bars_cannot_be_called_success(self):
        spec = self.bar_spec()
        for series in spec["series"]:
            series.pop("error_type"); series.pop("evidence_source")
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        check = next(x for x in result["validation"]["checks"] if x["name"] == "error_bars_and_sample_size")
        self.assertFalse(check["pass"])
        self.assertTrue((self.output / "chart.svg").is_file())
        self.assertTrue(any("meaning not provided" in x for x in result["export_checks"]["svg"]["text_inventory"]))

    def test_unverified_evidence_quote_is_partial(self):
        spec = self.bar_spec(); spec["sources"][0]["quote"] = "This quote is absent from the actual material."
        _, result = self.run_case(spec, 3)
        self.assertEqual(result["status"], "partial")
        self.assertFalse(result["sources"][0]["verified"])
        self.assertFalse(next(x for x in result["validation"]["checks"] if x["name"] == "evidence_registry")["pass"])
        self.assertTrue((self.output / "chart.svg").is_file())

    def test_missing_case_id_cannot_be_success(self):
        self.case.pop("case_id")
        write(self.input / "case.json", self.case)
        _, result = self.run_case(self.bar_spec(), 3)
        self.assertEqual(result["status"], "partial")
        self.assertEqual(result["case_id"], "unknown")
        self.assertIn("case_id missing", " ".join(result["uncertainty"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
