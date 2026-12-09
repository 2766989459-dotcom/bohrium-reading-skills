#!/usr/bin/env python3
"""Synthetic planner/integration regressions; no organizer cases or scientific claims."""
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

ROOT = Path(__file__).resolve().parents[1]

def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

planner = load("presentation_planner_under_test", ROOT / "scripts" / "presentation_planner.py")
wb = load("ppt_workbench_for_planner_tests", ROOT / "scripts" / "ppt_workbench.py")


def png(path: Path, width=640, height=360) -> None:
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    row = bytes((30, 90, 160)) * width
    pixels = b"".join(b"\x00" + row for _ in range(height))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) +
                     chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def make_plan(paper: Path, figure: Path) -> dict:
    sections = ["title", "outline", "question", "method", "result", "conclusion", "limitation", "result"]
    priorities = ["required", "optional", "required", "required", "required", "required", "high", "high"]
    relevance = [1, 1, 3, 3, 3, 3, 2, 3]
    slides = []
    for index, section in enumerate(sections, 1):
        sid = f"s{index}"
        slide = {
            "id": sid, "section": section, "priority": priorities[index - 1],
            "audience_relevance": relevance[index - 1],
            "claim": f"Synthetic claim {index}",
            "claims": [{"text": f"Synthetic claim {index}", "kind": "factual", "evidence_ids": [f"{sid}e1"]}],
            "key_points": [f"Synthetic support {index} with 2.5 mg"],
            "minutes": 0.3 if section == "title" else 1.0 + index * 0.05,
            "audience_reason": f"Synthetic audience rationale {index}",
            "claim_strength": "preliminary", "evidence_strength": "direct",
            "evidence": [{"id": f"{sid}e1", "type": "section", "ref": f"Synthetic section {index}",
                           "source": str(paper), "locator": f"paragraph {index}",
                           "quote": f"Synthetic statement {index}.", "verification": "verified",
                           "supports": f"Synthetic claim {index}"}],
            "visuals": [], "speaker_notes": (f"Transition to the next synthetic topic; explain the boundary and "
                                                f"consult paragraph {index} for backup."),
            "transition": f"Move from synthetic topic {index} to the next claim.",
            "verbatim_notes": False, "uncertainty": [], "qa": []
        }
        if index == 5:
            slide["visuals"] = [{"kind": "original", "ref": "Synthetic Fig 1", "source": str(paper),
                                  "locator": "paragraph 5", "image": str(figure),
                                  "caption": "Synthetic test image, not scientific data", "unit": None}]
            slide["qa"] = [{"question": "What supports the synthetic claim?", "concern": "replication",
                             "answer_points": ["Use only the synthetic paragraph 5 statement."],
                             "source": str(paper), "locator": "paragraph 5", "backup_slide": "s5"}]
        if index == 7:
            slide["qa"] = [{"question": "Which synthetic scope boundary remains?", "concern": "scope",
                             "answer_points": ["The reserve page identifies the unshown scope boundary."],
                             "source": str(paper), "locator": "paragraph 7", "backup_slide": "s7"}]
        if index == 8:
            slide["uncertainty"] = [{"statement": "Synthetic boundary condition was not tested", "status": "known_limitation"}]
        slides.append(slide)
    return {"schema_version": planner.SCHEMA, "title": "Synthetic audience/time plan", "version": "v1",
            "goal": "Exercise an observable synthetic review decision", "source_material": str(paper),
            "paper": {"title": "Synthetic input", "source": str(paper)},
            "audience": {"type": "defense", "prior_knowledge": "Synthetic field-level knowledge",
                          "concerns": ["replication", "scope"], "language": "en"},
            "duration_min": 12, "qa_min": 2, "buffer_min": 1,
            "min_slides": 4, "slide_count": 6, "max_slides": 6, "starting_deck": None,
            "slides": slides, "uncertainty": [], "edit_operations": [], "changes": [],
            "output_values": {"summary": "Synthetic interface regression only."}}


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="audience-planner-test-")
        self.root = Path(self.temp.name)
        self.paper = self.root / "paper.txt"
        self.paper.write_text("\n".join(f"Synthetic statement {i}." for i in range(1, 9)), encoding="utf-8")
        self.figure = self.root / "figure.png"
        png(self.figure)
        self.plan = make_plan(self.paper, self.figure)

    def tearDown(self):
        self.temp.cleanup()

    def test_exact_selection_reserve_and_contiguous_time(self):
        timed = planner.allocate(self.plan)
        self.assertEqual([s["id"] for s in timed["slides"]], ["s1", "s3", "s4", "s5", "s6", "s8"])
        self.assertEqual([s["id"] for s in timed["reserve_slides"]], ["s2", "s7"])
        self.assertEqual(timed["talk_minutes"], 9.0)
        self.assertEqual(timed["total_planned_minutes"], 9.0)
        cursor = 0.0
        for slide in timed["slides"]:
            self.assertGreater(slide["planned_minutes"], 0)
            self.assertEqual(slide["start_min"], cursor)
            self.assertAlmostEqual(slide["end_min"] - slide["start_min"], slide["planned_minutes"])
            cursor = slide["end_min"]
            self.assertIn("units", slide["note_load"])
        self.assertEqual(cursor, 9.0)
        self.assertIn("slide capacity=6", timed["reserve_slides"][0]["reserve_reason"])
        qa = planner.build_qa(timed)
        reserve_qa = next(q for q in qa["entries"] if q["slide"] == "s7")
        self.assertEqual(reserve_qa["backup_availability"], "reserve_only_not_in_fixed_deck")
        self.assertFalse(qa["reserve_slides"][1]["included_in_deck"])

    def test_validation_and_deck_adapter_preserve_evidence_uncertainty_and_timing(self):
        report = planner.build_validate(self.plan)
        self.assertTrue(report["pass"], report)
        self.assertEqual(report["recommended_status"], "ready")
        deck = planner.to_deck(planner.allocate(self.plan))
        self.assertEqual(deck["constraints"]["slide_count"], 6)
        self.assertEqual(deck["constraints"]["talk_minutes"], 9.0)
        self.assertEqual(len(deck["slides"]), 6)
        final = deck["slides"][-1]
        self.assertEqual(final["uncertainty"][0]["status"], "known_limitation")
        self.assertEqual(final["claims"][0]["evidence_ids"], ["s8e1"])
        self.assertIn("Evidence backup:", final["speaker_notes"])
        self.assertIn("Timing:", final["speaker_notes"])
        self.assertIn("planned_minutes", planner.build_map(planner.allocate(self.plan))["slides"][0])
        strategy = planner.audience_strategy(self.plan)
        self.assertEqual(sum(x["planned_minutes"] for x in strategy["section_allocation"]), 9.0)

    def test_constraint_and_numeric_edge_cases_fail_explicitly(self):
        cases = []
        conflict = copy.deepcopy(self.plan); conflict["slide_count"] = 7; cases.append(conflict)
        bounds = copy.deepcopy(self.plan); bounds["min_slides"] = 7; cases.append(bounds)
        no_time = copy.deepcopy(self.plan); no_time["duration_min"] = 3; cases.append(no_time)
        duplicate = copy.deepcopy(self.plan); duplicate["slides"][1]["id"] = "s1"; cases.append(duplicate)
        nan_minutes = copy.deepcopy(self.plan); nan_minutes["slides"][0]["minutes"] = float("nan"); cases.append(nan_minutes)
        required = copy.deepcopy(self.plan)
        for slide in required["slides"][:7]:
            slide["priority"] = "required"
        cases.append(required)
        aliases = copy.deepcopy(self.plan); aliases["constraints"] = {"slide_count": 5}; cases.append(aliases)
        malformed = copy.deepcopy(self.plan); malformed["slides"][0] = "not-an-object"; cases.append(malformed)
        for case_number, candidate in enumerate(cases, 1):
            with self.subTest(case=case_number):
                with self.assertRaises(ValueError):
                    planner.allocate(candidate)

    def test_rounded_tiny_budget_never_produces_negative_last_slide(self):
        tiny = copy.deepcopy(self.plan)
        tiny.update({"duration_min": 0.08, "qa_min": 0, "buffer_min": 0})
        timed = planner.allocate(tiny)
        self.assertEqual(timed["total_planned_minutes"], 0.08)
        self.assertTrue(all(s["planned_minutes"] >= 0.01 for s in timed["slides"]))
        self.assertEqual(len(timed["timing_warnings"]), 6)
        impossible = copy.deepcopy(tiny); impossible["duration_min"] = 0.05
        with self.assertRaisesRegex(ValueError, "at least 0.01"):
            planner.allocate(impossible)

    def test_validation_rejects_unbound_or_unverified_content(self):
        def check(name, mutate):
            candidate = copy.deepcopy(self.plan)
            mutate(candidate)
            report = planner.build_validate(candidate)
            self.assertFalse(report["pass"], (name, report))
            failed = {c["name"] for c in report["checks"] if c["hard"] and not c["pass"]}
            self.assertIn(name, failed, report)
        check("source_verification", lambda p: p["slides"][0]["evidence"][0].update(verification="unverified"))
        check("claim_evidence", lambda p: p["slides"][0]["evidence"][0].update(locator=""))
        check("claim_binding", lambda p: p["slides"][0]["claims"][0].update(evidence_ids=["wrong"]))
        check("uncertainty_disclosure", lambda p: p["slides"][0].pop("uncertainty"))
        check("notes_not_duplicate", lambda p: p["slides"][0].update(
            speaker_notes=p["slides"][0]["claim"] + " " + p["slides"][0]["key_points"][0] + " repeated verbatim"))
        check("qa_preparation", lambda p: p["slides"][4]["qa"][0].update(backup_slide="unknown"))

        redraw = copy.deepcopy(self.plan)
        redraw["slides"][4]["visuals"][0].update(kind="redraw", data_source=str(self.paper), data_mapping="")
        self.assertIn("visual_binding", {c["name"] for c in planner.build_validate(redraw)["checks"] if not c["pass"]})

    def test_evidence_gate_preserves_editable_partial_deck(self):
        case = self.root / "case.json"
        fields = ["case_id", "status", "editable_pptx", "timed_plan", "plan_validation", "sources", "uncertainty", "summary"]
        case.write_text(json.dumps({"case_id": "synthetic-evidence-gate",
                                     "output_contract": {"properties": {f: {} for f in fields}}}), encoding="utf-8")
        task = self.root / "task.md"; task.write_text("Synthetic partial-preservation test.", encoding="utf-8")
        bad = copy.deepcopy(self.plan)
        bad["slides"][0]["evidence"][0]["verification"] = "unverified"
        plan_path = self.root / "unverified-plan.json"; plan_path.write_text(json.dumps(bad), encoding="utf-8")
        output = self.root / "partial-evidence"
        result = planner.run_presentation_case(str(case), str(task), str(plan_path), str(output))
        self.assertEqual(result["status"], "partial")
        self.assertTrue((output / "deck.pptx").is_file())
        self.assertEqual(result["missing_output_fields"], [])
        self.assertIn("source_verification", " ".join(result["errors"]))
        run_report = json.loads((output / "run_report.json").read_text())
        if "planning_gate_pass" in run_report:
            self.assertFalse(run_report["planning_gate_pass"])

    def test_unjudgeable_planning_failure_still_writes_every_contract_field(self):
        case = self.root / "case.json"
        case.write_text(json.dumps({"case_id": "synthetic-unjudgeable", "output_contract": {
            "properties": {"case_id": {}, "status": {}, "editable_pptx": {}, "timed_plan": {},
                            "sources": {}, "uncertainty": {}, "summary": {}}}}), encoding="utf-8")
        task = self.root / "task.md"; task.write_text("Synthetic invalid-brief test.", encoding="utf-8")
        bad = copy.deepcopy(self.plan)
        bad["goal"] = ""; bad["audience"]["prior_knowledge"] = ""; bad["audience"]["concerns"] = []
        plan_path = self.root / "bad-plan.json"; plan_path.write_text(json.dumps(bad), encoding="utf-8")
        result = planner.run_presentation_case(str(case), str(task), str(plan_path), str(self.root / "out"))
        self.assertEqual(result["status"], "unjudgeable")
        for field in case.read_text(encoding="utf-8") and json.loads(case.read_text())["output_contract"]["properties"]:
            self.assertIn(field, result)
        self.assertFalse((self.root / "out" / "deck.pptx").exists())
        self.assertTrue((self.root / "out" / "timed_plan.json").is_file())

    @unittest.skipUnless(shutil.which("soffice") and shutil.which("pdftoppm") and shutil.which("pdfinfo"),
                         "real rendering tools unavailable")
    def test_full_planner_case_real_render_contract_and_review_gate(self):
        case = self.root / "case.json"
        fields = ["case_id", "status", "editable_pptx", "evidence_mapping", "rendered_pdf", "preview_pngs",
                  "timed_plan", "qa", "audience_strategy", "deck_spec", "sources", "uncertainty", "changes",
                  "run_log", "summary"]
        case.write_text(json.dumps({"case_id": "synthetic-real-render", "slide_count": 6,
                                     "output_contract": {"type": "object", "properties": {f: {} for f in fields}}}),
                        encoding="utf-8")
        task = self.root / "task.md"; task.write_text("Synthetic real-render integration only.", encoding="utf-8")
        plan_path = self.root / "plan.json"; plan_path.write_text(json.dumps(self.plan), encoding="utf-8")
        output = self.root / "rendered"
        result = planner.run_presentation_case(str(case), str(task), str(plan_path), str(output))
        self.assertEqual(result["status"], "partial", result["errors"])
        self.assertEqual(result["missing_output_fields"], [], result)
        self.assertTrue(Path(result["editable_pptx"]).is_file())
        self.assertTrue(Path(result["rendered_pdf"]).read_bytes().startswith(b"%PDF"))
        self.assertEqual(len(result["preview_pngs"]), 6)
        render = json.loads((output / "render.json").read_text())
        self.assertTrue(render["pass"])
        self.assertEqual(render["page_count"], 6)
        self.assertEqual(len(render["pngs"]), 6)
        self.assertTrue(all(Path(p).read_bytes().startswith(b"\x89PNG") for p in render["pngs"]))
        manifest = json.loads((output / "manifest.json").read_text())
        self.assertEqual(manifest["slide_count"], 6)
        self.assertEqual(len(manifest["slides"][3]["pictures"]), 1)
        self.assertIn("Timing:", manifest["slides"][0]["speaker_notes"])
        mapping = json.loads((output / "mapping.json").read_text())
        self.assertEqual(mapping["slides"][0]["planned_minutes"], json.loads((output / "timed_plan.json").read_text())["slides"][0]["planned_minutes"])
        scaffold = json.loads((output / "review_scaffold.json").read_text())
        self.assertFalse(wb.validate_review(scaffold, render, 6)["pass"])
        self.assertEqual(scaffold["pptx_sha256"], hashlib.sha256(Path(result["editable_pptx"]).read_bytes()).hexdigest())
        wrong_version = copy.deepcopy(scaffold)
        wrong_version["pptx_sha256"] = "0" * 64
        for row in wrong_version["slides"]:
            row.update({"inspected": True, "pass": True, "observations": "Synthetic validator fixture", "issues": []})
            row["checks"] = {key: True for key in row["checks"]}
        review_report = wb.validate_review(wrong_version, render, 6)
        self.assertFalse(review_report["pass"])
        self.assertIn("pptx_sha256", " ".join(review_report["errors"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
