#!/usr/bin/env python3
"""
presentation_planner.py — audience- and duration-aware academic presentation planning.

  scaffold  -> planner.schema.json
  allocate  plan.json -> timed_plan.json  (select slides, reserve overflow, normalize time)
  validate  plan.json -> validate.json    (goal/audience/time/evidence/strength/Q&A checks)
  to-deck   timed_plan.json -> deck_spec.json (adapter for ppt_workbench.py)
  map       timed_plan.json -> mapping.json
  qa        timed_plan.json -> qa.json

The model reads the actual source material and supplies claims, evidence, audience reasons,
strength labels, notes and Q&A. This script only performs deterministic selection, timing,
structural validation and format adaptation; it never invents scientific content.
"""

from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

SCHEMA = "presentation-planner/1.0"
CORE = ("question", "method", "result", "conclusion")
PRIORITIES = ("required", "high", "optional")
STRENGTHS = ("established", "supported", "preliminary", "speculative")
EVIDENCE_STRENGTHS = ("direct", "inferential", "background")
VISUAL_KINDS = ("original", "redraw", "schematic", "table")
DEFAULT_MINUTES = {"title": 0.3, "outline": 0.4, "question": 1.0, "method": 1.4,
                   "result": 1.4, "conclusion": 0.7, "limitation": 0.5}


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA,
        "step": "scaffold",
        "plan": {
            "title": "<presentation title>",
            "version": "v1",
            "goal": "<observable outcome for this audience>",
            "source_material": "<paper/material path>",
            "paper": {"title": "<paper title>", "source": "<file>"},
            "audience": {"type": "lab_meeting|defense|review|collaborator|general",
                         "prior_knowledge": "<what they already know>",
                         "concerns": ["<likely concern>"],
                         "language": "zh|en"},
            "duration_min": 12,
            "qa_min": 3,
            "max_slides": 8,
            "starting_deck": None,
            "slides": [{
                "id": "s1",
                "section": "title|outline|question|method|result|conclusion|limitation",
                "claim": "<one claim, not a paragraph>",
                "key_points": ["<short supporting point>"],
                "priority": "required|high|optional",
                "minutes": 1.0,
                "audience_reason": "<why this slide is needed for this audience>",
                "claim_strength": "established|supported|preliminary|speculative",
                "evidence_strength": "direct|inferential|background",
                "evidence": [{"type": "figure|table|section|page|equation|data",
                               "ref": "<Fig 3A>", "source": "<paper page/paragraph>"}],
                "visuals": [{"kind": "original|redraw|schematic|table", "ref": "<Fig 3A>",
                              "source": "<paper page>", "data_source": "<required for redraw>",
                              "image": "<actual runtime PNG/JPEG>", "caption": "<verbatim caption>",
                              "unit": "<verbatim unit or null>"}],
                "speaker_notes": "<transition/emphasis/backup; not a page-text repeat>",
                "qa": [{"question": "<likely question>", "answer_points": ["<answer point>"],
                         "source": "<paper page/figure>", "backup_slide": "<optional slide id>"}]
            }],
            "changes": [{"version": "v2", "slide": "s1", "reason": "<instruction/source>",
                          "before": "<old>", "after": "<new>"}]
        },
        "rules": [
            "duration_min includes the reserved Q&A time: talk time = duration_min - qa_min",
            "select required slides first, then high and optional; overflow becomes an explicit reserve",
            "each included slide has one claim, source evidence, audience reason, strength labels and notes",
            "conclusion strength must not exceed the cited evidence; preliminary/speculative claims are labeled",
            "prepare sourced Q&A and backup-slide references; no placeholder figures or invented numbers",
            "to-deck only adapts the plan; ppt_workbench.py performs editable PPTX operations and rendering"
        ]
    }


def _positive_number(value: Any, default: float = 0.0) -> float:
    try:
        x = float(value)
        return x if x > 0 else default
    except (TypeError, ValueError):
        return default


def allocate(plan: Dict[str, Any]) -> Dict[str, Any]:
    if plan.get("allocated"):
        return copy.deepcopy(plan)
    duration = _positive_number(plan.get("duration_min"))
    qa = max(0.0, float(plan.get("qa_min", 0) or 0))
    talk = duration - qa
    if talk <= 0:
        raise ValueError("duration_min must exceed qa_min; no talk time remains")
    slides = plan.get("slides") or []
    if not slides:
        raise ValueError("plan has no slides")
    max_slides = int(plan.get("max_slides", len(slides)))
    if max_slides < 1:
        raise ValueError("max_slides must be positive")
    unknown_priority = [s.get("id") for s in slides if s.get("priority", "high") not in PRIORITIES]
    if unknown_priority:
        raise ValueError(f"unknown slide priority: {unknown_priority[:10]}")
    required_count = sum(1 for s in slides if s.get("priority", "high") == "required")
    if required_count > max_slides:
        raise ValueError(f"required slides ({required_count}) exceed max_slides ({max_slides}); revise the brief explicitly")

    indexed = list(enumerate(slides))
    selected_indices: List[int] = []
    reserve: List[Dict[str, Any]] = []
    for priority in PRIORITIES:
        for index, slide in indexed:
            if slide.get("priority", "high") != priority:
                continue
            if len(selected_indices) < max_slides:
                selected_indices.append(index)
            else:
                item = copy.deepcopy(slide)
                item["selection"] = "reserve"
                item["reserve_reason"] = f"max_slides={max_slides}; lower priority than included slides"
                reserve.append(item)
    selected_indices.sort()
    selected = [copy.deepcopy(slides[i]) for i in selected_indices]
    if not selected:
        raise ValueError("no slides selected")
    if len([s for s in selected if s.get("priority", "high") == "required"]) > max_slides:
        raise ValueError("required slides exceed max_slides")

    requested = []
    for slide in selected:
        requested.append(_positive_number(slide.get("minutes"),
                                          DEFAULT_MINUTES.get(slide.get("section"), 1.0)))
    total_requested = sum(requested)
    scale = talk / total_requested
    planned = [round(x * scale, 2) for x in requested]
    # Make the rounded allocation sum exactly to the available talk time.
    if planned:
        planned[-1] = round(planned[-1] + talk - sum(planned), 2)
    for slide, req, mins in zip(selected, requested, planned):
        slide["requested_minutes"] = round(req, 2)
        slide["planned_minutes"] = mins
        slide["selection"] = "included"
    warnings = [f"{s.get('id')}: only {s.get('planned_minutes')} min" for s in selected
                if s.get("planned_minutes", 0) < 0.25]
    out = copy.deepcopy(plan)
    out["slides"] = selected
    out["reserve_slides"] = reserve
    out["allocated"] = True
    out["talk_minutes"] = round(talk, 2)
    out["total_planned_minutes"] = round(sum(planned), 2)
    out["time_scale"] = round(scale, 4)
    out["timing_warnings"] = warnings
    return out


def _all_qa(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    for slide in plan.get("slides") or []:
        for item in slide.get("qa") or []:
            row = copy.deepcopy(item)
            row["slide"] = slide.get("id")
            rows.append(row)
    return rows


def build_validate(input_plan: Dict[str, Any]) -> Dict[str, Any]:
    checks: List[Dict[str, Any]] = []
    try:
        plan = allocate(input_plan)
        allocation_error = None
    except Exception as exc:
        plan = input_plan
        allocation_error = str(exc)
    checks.append({"name": "allocation", "pass": allocation_error is None,
                   "detail": allocation_error or "slide selection and time normalization completed"})
    audience = plan.get("audience") or {}
    goal_ok = bool((plan.get("goal") or "").strip()) and bool((audience.get("type") or "").strip())
    checks.append({"name": "goal_and_audience", "pass": goal_ok,
                   "detail": "goal and audience.type are required"})
    slides = plan.get("slides") or []
    sections = [s.get("section") for s in slides]
    missing_core = [x for x in CORE if x not in sections]
    checks.append({"name": "narrative_coverage", "pass": not missing_core,
                   "detail": f"included sections {sorted({str(x) for x in sections})}", "missing": missing_core})
    max_slides = plan.get("max_slides", len(slides))
    checks.append({"name": "slide_count", "pass": len(slides) <= max_slides,
                   "detail": f"{len(slides)} included slides vs max {max_slides}; reserve {len(plan.get('reserve_slides') or [])}"})
    if allocation_error is None:
        talk = float(plan.get("duration_min", 0)) - float(plan.get("qa_min", 0) or 0)
        total = sum(float(s.get("planned_minutes", 0)) for s in slides)
        time_ok = abs(total - talk) <= 0.06 and all(float(s.get("planned_minutes", 0)) > 0 for s in slides)
        checks.append({"name": "time_budget", "pass": time_ok,
                       "detail": f"planned {total:.2f} min + Q&A {plan.get('qa_min', 0)} min; talk budget {talk:.2f} min"})
    else:
        checks.append({"name": "time_budget", "pass": False, "detail": "allocation failed"})

    bad_evidence, bad_reason, bad_notes, bad_strength, bad_visual = [], [], [], [], []
    for s in slides:
        sid = s.get("id")
        ev = s.get("evidence") or []
        if not (s.get("claim") or "").strip() or not ev or any(
                not e.get("ref") or not e.get("source") for e in ev):
            bad_evidence.append(sid)
        if not (s.get("audience_reason") or "").strip():
            bad_reason.append(sid)
        if not (s.get("speaker_notes") or "").strip() or (s.get("speaker_notes") or "").strip() == (s.get("claim") or "").strip():
            bad_notes.append(sid)
        if s.get("claim_strength") not in STRENGTHS or s.get("evidence_strength") not in EVIDENCE_STRENGTHS:
            bad_strength.append(sid)
        for v in s.get("visuals") or []:
            if v.get("kind") not in VISUAL_KINDS or not v.get("ref") or not v.get("source") or not v.get("image"):
                bad_visual.append(f"{sid}:{v.get('ref')}")
            elif v.get("kind") == "redraw" and not v.get("data_source"):
                bad_visual.append(f"{sid}:{v.get('ref')} (no data_source)")
    checks.append({"name": "claim_evidence", "pass": not bad_evidence,
                   "detail": f"{len(bad_evidence)} slides lack claim/evidence", "missing": bad_evidence[:20]})
    checks.append({"name": "audience_fit", "pass": not bad_reason,
                   "detail": f"{len(bad_reason)} slides lack audience_reason", "missing": bad_reason[:20]})
    checks.append({"name": "speaker_notes", "pass": not bad_notes,
                   "detail": f"{len(bad_notes)} slides have missing/repeated notes", "missing": bad_notes[:20]})
    checks.append({"name": "strength_labels", "pass": not bad_strength,
                   "detail": f"{len(bad_strength)} slides lack valid claim/evidence strength", "missing": bad_strength[:20]})
    strength_mismatch = []
    for s in slides:
        if s.get("section") in ("title", "outline"):
            continue
        claim_level = s.get("claim_strength")
        evidence_level = s.get("evidence_strength")
        if (claim_level == "established" and evidence_level != "direct") or (claim_level == "supported" and evidence_level == "background"):
            strength_mismatch.append(s.get("id"))
    checks.append({"name": "strength_alignment", "pass": not strength_mismatch,
                   "detail": "established claims need direct evidence; supported claims cannot rest on background alone",
                   "missing": strength_mismatch[:20]})
    checks.append({"name": "visual_binding", "pass": not bad_visual,
                   "detail": f"{len(bad_visual)} invalid visual bindings", "missing": bad_visual[:20]})

    qa = _all_qa(plan)
    bad_qa = [q.get("question") for q in qa
              if not q.get("question") or not q.get("answer_points") or not q.get("source")]
    slide_ids = {s.get("id") for s in slides}
    bad_backup = [q.get("backup_slide") for q in qa if q.get("backup_slide") and q.get("backup_slide") not in slide_ids]
    checks.append({"name": "qa_preparation", "pass": len(qa) >= 2 and not bad_qa and not bad_backup,
                   "detail": f"{len(qa)} Q&A entries; at least 2 sourced entries required",
                   "missing": (bad_qa + bad_backup)[:20]})
    hard_names = {"allocation", "goal_and_audience", "narrative_coverage", "slide_count", "time_budget",
                  "claim_evidence", "audience_fit", "speaker_notes", "strength_labels", "strength_alignment", "visual_binding", "qa_preparation"}
    return {"schema_version": SCHEMA, "step": "validate", "pass": all(c["pass"] for c in checks if c["name"] in hard_names),
            "checks": checks, "timing_warnings": plan.get("timing_warnings", [])}


def build_map(plan: Dict[str, Any]) -> Dict[str, Any]:
    return {"schema_version": SCHEMA, "step": "map", "goal": plan.get("goal"),
            "audience": plan.get("audience"), "talk_minutes": plan.get("talk_minutes"),
            "slides": [{"id": s.get("id"), "claim": s.get("claim"),
                        "planned_minutes": s.get("planned_minutes"),
                        "audience_reason": s.get("audience_reason"),
                        "claim_strength": s.get("claim_strength"),
                        "evidence_strength": s.get("evidence_strength"),
                        "evidence": s.get("evidence") or []}
                       for s in plan.get("slides") or []]}


def build_qa(plan: Dict[str, Any]) -> Dict[str, Any]:
    return {"schema_version": SCHEMA, "step": "qa", "qa_min": plan.get("qa_min"),
            "entries": _all_qa(plan), "reserve_slides": [
                {"id": s.get("id"), "claim": s.get("claim"), "reason": s.get("reserve_reason"),
                 "evidence": s.get("evidence") or []} for s in plan.get("reserve_slides") or []]}


def to_deck(plan: Dict[str, Any]) -> Dict[str, Any]:
    if not plan.get("allocated"):
        plan = allocate(plan)
    slides = []
    for s in plan.get("slides") or []:
        notes = s.get("speaker_notes", "")
        notes += f"\n\nPlanned time: {s.get('planned_minutes')} min. Audience fit: {s.get('audience_reason', '')}."
        if s.get("qa"):
            notes += "\nQ&A preparation: " + "; ".join(q.get("question", "") for q in s["qa"])
        slides.append({"id": s.get("id"), "section": s.get("section"), "title": s.get("claim", ""),
                       "bullets": s.get("key_points") or s.get("bullets") or [],
                       "evidence": s.get("evidence") or [], "visuals": s.get("visuals") or [],
                       "speaker_notes": notes})
    return {"title": plan.get("title") or plan.get("goal", "Academic presentation"),
            "version": plan.get("version", "v1"),
            "paper": plan.get("paper") or {"title": plan.get("title", ""), "source": plan.get("source_material", "")},
            "constraints": {"audience": (plan.get("audience") or {}).get("type"),
                            "duration_min": plan.get("duration_min"), "qa_min": plan.get("qa_min"),
                            "max_slides": plan.get("max_slides"), "starting_deck": plan.get("starting_deck")},
            "slides": slides, "changes": plan.get("changes") or []}


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Audience/duration-aware presentation planner.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out", default=None)
    for command in ("allocate", "validate", "to-deck", "map", "qa"):
        s = sub.add_parser(command); s.add_argument("plan"); s.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "scaffold":
            result = build_scaffold()
        else:
            plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
            if args.cmd == "allocate":
                result = allocate(plan)
            elif args.cmd == "validate":
                result = build_validate(plan)
            elif args.cmd == "to-deck":
                result = to_deck(plan)
            elif args.cmd == "map":
                result = build_map(plan)
            else:
                result = build_qa(plan)
        payload = json.dumps(result, ensure_ascii=False, indent=2)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    if args.out:
        Path(args.out).write_text(payload, encoding="utf-8")
        print(json.dumps({"ok": True, "out": args.out, "step": args.cmd}, ensure_ascii=False))
    else:
        print(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())