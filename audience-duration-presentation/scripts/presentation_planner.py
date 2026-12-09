#!/usr/bin/env python3
"""
presentation_planner.py — evidence-bound, audience/time/page-aware slide planning.

  scaffold  -> planner.schema.json
  allocate  plan.json -> timed_plan.json
  validate  plan.json -> plan_validation.json
  to-deck   timed_plan.json -> deck_spec.json
  map       timed_plan.json -> plan_mapping.json
  qa        timed_plan.json -> qa.json
  case      --case case.json --task task.md --plan plan.json --out /app/output
            [--base starting.pptx] [--edits edits.json] [--values values.json]
            [--review reviewed.json]

The model reads the real sources and supplies the scientific claims, evidence locations,
verification decisions, uncertainty, notes and Q&A. This module performs deterministic
selection, timing, structural checks and adaptation to ppt_workbench.py. It never invents
scientific content and never treats a filename or a model assertion as source verification.
"""
from __future__ import annotations

import argparse
import copy
import decimal
import difflib
import importlib.util
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCHEMA = "presentation-planner/2.0"
CORE = ("question", "method", "result", "conclusion")
SECTIONS = ("title", "outline", "question", "method", "result", "conclusion", "limitation")
PRIORITIES = ("required", "high", "optional")
STRENGTHS = ("established", "supported", "preliminary", "speculative")
EVIDENCE_STRENGTHS = ("direct", "inferential", "background")
EVIDENCE_TYPES = ("figure", "table", "section", "page", "equation", "data", "supplement")
VERIFICATION_STATES = ("verified", "unverified", "missing")
VISUAL_KINDS = ("original", "redraw", "schematic", "table")
IMAGE_EXTS = {".png", ".jpg", ".jpeg"}
DEFAULT_MINUTES = {"title": 0.3, "outline": 0.4, "question": 1.0, "method": 1.4,
                   "result": 1.4, "conclusion": 0.7, "limitation": 0.5}
AUDIENCE_EMPHASIS = {
    "lab_meeting": ("method", "result", "limitation"),
    "defense": ("question", "method", "result", "conclusion", "limitation"),
    "review": ("question", "result", "conclusion", "limitation"),
    "collaborator": ("question", "method", "result", "limitation"),
    "general": ("question", "result", "conclusion"),
}
ALIASES = {
    "duration_min": ("duration_min", "total_duration_min", "total_minutes"),
    "qa_min": ("qa_min", "qna_min", "reserved_qa_min"),
    "buffer_min": ("buffer_min", "transition_buffer_min"),
    "max_slides": ("max_slides", "slide_limit"),
    "exact_slides": ("slide_count", "exact_slides", "required_slides"),
    "min_slides": ("min_slides", "minimum_slides"),
}


def _read_json(path: str) -> Dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def _plan_root(value: Dict[str, Any]) -> Dict[str, Any]:
    return value.get("plan") if isinstance(value.get("plan"), dict) else value


def build_scaffold() -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA, "step": "scaffold",
        "plan": {
            "title": "<presentation title>", "version": "v1",
            "goal": "<observable outcome for this audience>",
            "source_material": "<actual paper/material path>",
            "paper": {"title": "<paper title>", "source": "<actual file>"},
            "audience": {
                "type": "lab_meeting|defense|review|collaborator|general",
                "prior_knowledge": "<what this audience already knows; unknown if not supplied>",
                "concerns": ["<likely concern or explicit organizer-stated concern>"],
                "language": "zh|en"
            },
            "duration_min": 12, "qa_min": 3, "buffer_min": 0,
            "min_slides": 4, "slide_count": 8, "max_slides": 8,
            "starting_deck": None,
            "slides": [{
                "id": "s1", "section": "question", "priority": "required",
                "audience_relevance": 3,
                "claim": "<one source-grounded claim>",
                "claims": [{"text": "<repeat the main claim>", "kind": "factual",
                            "evidence_ids": ["s1e1"]}],
                "key_points": ["<short supporting point; exact numbers and units>"],
                "minutes": 1.0,
                "audience_reason": "<why this page serves the goal and audience>",
                "claim_strength": "preliminary", "evidence_strength": "direct",
                "evidence": [{
                    "id": "s1e1", "type": "figure", "ref": "Fig 3A",
                    "source": "<actual file>", "locator": "PDF page 8, panel A",
                    "quote": "<short verbatim supporting text/caption when available>",
                    "verification": "verified|unverified|missing",
                    "supports": "<claim supported>"
                }],
                "visuals": [{
                    "kind": "original|redraw|schematic|table", "ref": "Fig 3A",
                    "source": "<actual file>", "locator": "PDF page 8, panel A",
                    "image": "<actual runtime PNG/JPEG>",
                    "caption": "<verbatim or explicitly adapted caption>", "unit": None,
                    "data_source": "<required for redraw>", "data_mapping": "<required for redraw>"
                }],
                "speaker_notes": "<transition + emphasis + caveat + backup locator; not page repetition>",
                "transition": "<optional sentence leading to the next page>",
                "verbatim_notes": False,
                "uncertainty": [],
                "qa": [{"question": "<likely question>", "concern": "<audience concern>",
                         "answer_points": ["<source-grounded answer point>"],
                         "source": "<actual file>", "locator": "PDF page 10",
                         "backup_slide": "<optional included or reserve slide id>"}]
            }],
            "uncertainty": [],
            "edit_operations": [],
            "output_values": {},
            "changes": [{"version": "v2", "slide": "s1", "reason": "<instruction/source>",
                          "before": "<old>", "after": "<new>"}]
        },
        "rules": [
            "talk time = duration_min - qa_min - buffer_min; backup/reserve pages receive no talk time",
            "slide_count is exact; min_slides/max_slides are bounds; conflicting aliases fail explicitly",
            "required pages are selected before high/optional; audience_relevance breaks within-priority overflow without reordering the narrative",
            "every page has an explicit uncertainty list, source+locator evidence, verification, claim bindings and independent notes",
            "only evidence checked against the actual source may be marked verified; unverified/missing evidence blocks success",
            "redraws bind data_source and data_mapping; schematics are labelled and never presented as measured results",
            "reserve_slides remain auditable in QA but are not silently added to a fixed-count deck",
            "case writes result.json early and permits success only after plan/deck checks, real rendering and per-page review"
        ]
    }


def _number(value: Any, label: str, *, positive: bool = False, nonnegative: bool = False) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be numeric, not boolean")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} must be numeric: {value!r}") from exc
    if not math.isfinite(result):
        raise ValueError(f"{label} must be finite")
    if positive and result <= 0:
        raise ValueError(f"{label} must be > 0")
    if nonnegative and result < 0:
        raise ValueError(f"{label} must be >= 0")
    return result


def _integer(value: Any, label: str) -> int:
    result = _number(value, label, positive=True)
    if not result.is_integer():
        raise ValueError(f"{label} must be an integer")
    return int(result)


def _constraint_value(plan: Dict[str, Any], canonical: str) -> Any:
    nested = plan.get("constraints") or {}
    if not isinstance(nested, dict):
        raise ValueError("constraints must be an object")
    found: List[Tuple[str, Any]] = []
    for label, container in (("constraints", nested), ("plan", plan)):
        for alias in ALIASES[canonical]:
            if alias in container and container[alias] not in (None, ""):
                found.append((f"{label}.{alias}", container[alias]))
    if not found:
        return None
    if canonical in ("duration_min", "qa_min", "buffer_min"):
        values = [_number(v, name) for name, v in found]
    else:
        values = [_integer(v, name) for name, v in found]
    if any(abs(v - values[0]) > 1e-9 for v in values[1:]):
        raise ValueError(f"conflicting {canonical} constraints: {found}")
    return values[0]


def normalized_constraints(plan: Dict[str, Any], slide_total: int) -> Dict[str, Any]:
    duration = _constraint_value(plan, "duration_min")
    if duration is None:
        raise ValueError("duration_min is required")
    duration = _number(duration, "duration_min", positive=True)
    qa = _constraint_value(plan, "qa_min")
    qa = _number(0 if qa is None else qa, "qa_min", nonnegative=True)
    buffer = _constraint_value(plan, "buffer_min")
    buffer = _number(0 if buffer is None else buffer, "buffer_min", nonnegative=True)
    maximum = _constraint_value(plan, "max_slides")
    exact = _constraint_value(plan, "exact_slides")
    minimum = _constraint_value(plan, "min_slides")
    maximum = slide_total if maximum is None else int(maximum)
    minimum = 1 if minimum is None else int(minimum)
    capacity = int(exact) if exact is not None else maximum
    if minimum > maximum:
        raise ValueError(f"min_slides ({minimum}) exceeds max_slides ({maximum})")
    if exact is not None and (exact > maximum or exact < minimum):
        raise ValueError(f"exact slide_count {exact} conflicts with min={minimum}, max={maximum}")
    if slide_total < minimum:
        raise ValueError(f"only {slide_total} candidate slides for min_slides={minimum}")
    if exact is not None and slide_total < exact:
        raise ValueError(f"only {slide_total} candidate slides for exact slide_count={exact}")
    if capacity < 1:
        raise ValueError("slide capacity must be positive")
    return {"duration_min": duration, "qa_min": qa, "buffer_min": buffer,
            "max_slides": maximum, "exact_slides": exact, "min_slides": minimum,
            "capacity": capacity}


def _relevance(slide: Dict[str, Any]) -> float:
    value = slide.get("audience_relevance", 1)
    result = _number(value, f"{slide.get('id')}.audience_relevance", nonnegative=True)
    if result > 3:
        raise ValueError(f"{slide.get('id')}.audience_relevance must be in 0..3")
    return result


def _requested_minutes(slide: Dict[str, Any]) -> float:
    if "minutes" not in slide or slide.get("minutes") in (None, ""):
        return DEFAULT_MINUTES.get(slide.get("section"), 1.0)
    return _number(slide.get("minutes"), f"{slide.get('id')}.minutes", positive=True)


def _centiminutes(value: float) -> int:
    return int((decimal.Decimal(str(value)) * 100).quantize(decimal.Decimal("1"), rounding=decimal.ROUND_HALF_UP))


def _largest_remainder(weights: List[float], total_units: int) -> List[int]:
    """Positive, deterministic 0.01-minute allocation with an exact rounded sum."""
    count = len(weights)
    if total_units < count:
        raise ValueError(f"talk budget {total_units / 100:.2f} min cannot give {count} slides at least 0.01 min each")
    remaining = total_units - count
    weight_sum = sum(weights)
    raw = [remaining * w / weight_sum for w in weights]
    units = [1 + int(math.floor(x)) for x in raw]
    left = total_units - sum(units)
    order = sorted(range(count), key=lambda i: (-(raw[i] - math.floor(raw[i])), i))
    for index in order[:left]:
        units[index] += 1
    assert sum(units) == total_units and min(units) >= 1
    return units


def _note_load(text: str, language: str) -> Dict[str, Any]:
    chinese = len(re.findall(r"[\u4e00-\u9fff]", text))
    words = len(re.findall(r"\b[\w'-]+\b", re.sub(r"[\u4e00-\u9fff]", " ", text)))
    if language.lower().startswith("zh"):
        return {"units": chinese + words, "unit": "Chinese characters plus Latin tokens", "rate_per_min": 240}
    return {"units": words + chinese, "unit": "word-like tokens", "rate_per_min": 130}


def allocate(input_plan: Dict[str, Any]) -> Dict[str, Any]:
    plan = _plan_root(input_plan)
    if plan.get("allocated"):
        return copy.deepcopy(plan)
    slides = plan.get("slides") or []
    if not isinstance(slides, list) or not slides:
        raise ValueError("plan has no candidate slides")
    c = normalized_constraints(plan, len(slides))
    if any(not isinstance(s, dict) for s in slides):
        raise ValueError("every slide must be an object")
    ids = [s.get("id") for s in slides]
    if any(not isinstance(sid, str) or not sid.strip() for sid in ids) or len(set(ids)) != len(ids):
        raise ValueError("slide ids must be present, unique non-empty strings")
    unknown = [s.get("id") for s in slides if s.get("priority", "high") not in PRIORITIES]
    if unknown:
        raise ValueError(f"unknown slide priority: {unknown[:10]}")
    bad_sections = [s.get("id") for s in slides if s.get("section") not in SECTIONS]
    if bad_sections:
        raise ValueError(f"unknown slide section: {bad_sections[:10]}")
    required = [s for s in slides if s.get("priority", "high") == "required"]
    if len(required) > c["capacity"]:
        raise ValueError(f"required slides ({len(required)}) exceed slide capacity ({c['capacity']}); revise the brief explicitly")

    indexed = list(enumerate(slides))
    for _, slide in indexed:
        _relevance(slide)
    candidates = sorted(indexed, key=lambda row: (
        PRIORITIES.index(row[1].get("priority", "high")), -_relevance(row[1]), row[0]))
    selected_indices = sorted(index for index, _ in candidates[:c["capacity"]])
    selected_set = set(selected_indices)
    selected = [copy.deepcopy(slides[i]) for i in selected_indices]
    reserve = []
    for index, slide in indexed:
        if index in selected_set:
            continue
        item = copy.deepcopy(slide)
        item["selection"] = "reserve"
        item["reserve_reason"] = (f"slide capacity={c['capacity']}; priority={item.get('priority', 'high')}; "
                                  f"audience_relevance={_relevance(item)}; retained for Q&A, not silently discarded")
        reserve.append(item)
    if len(selected) < c["min_slides"] or (c["exact_slides"] is not None and len(selected) != c["exact_slides"]):
        raise ValueError("selection cannot satisfy the exact/minimum slide constraints")

    talk_raw = c["duration_min"] - c["qa_min"] - c["buffer_min"]
    if talk_raw <= 0:
        raise ValueError("duration_min must exceed qa_min + buffer_min; no talk time remains")
    talk_units = _centiminutes(talk_raw)
    talk = talk_units / 100
    requested = [_requested_minutes(s) for s in selected]
    units = _largest_remainder(requested, talk_units)
    cursor = 0
    language = str((plan.get("audience") or {}).get("language", "en"))
    for slide, requested_min, unit in zip(selected, requested, units):
        start = cursor
        cursor += unit
        slide["requested_minutes"] = round(requested_min, 3)
        slide["planned_minutes"] = unit / 100
        slide["planned_seconds"] = round(unit * 0.6, 1)
        slide["start_min"] = start / 100
        slide["end_min"] = cursor / 100
        slide["selection"] = "included"
        load = _note_load(str(slide.get("speaker_notes") or ""), language)
        load["capacity"] = round((unit / 100) * load["rate_per_min"], 2)
        slide["note_load"] = load

    warnings = [f"{s.get('id')}: only {s.get('planned_minutes'):.2f} min" for s in selected
                if s["planned_minutes"] < 0.25]
    warnings += [f"{s.get('id')}: {s.get('planned_minutes'):.2f} min on one page; consider splitting or simplifying"
                 for s in selected if s["planned_minutes"] > 5]
    for slide in selected:
        load = slide["note_load"]
        if slide.get("verbatim_notes") and load["units"] > load["capacity"] * 1.1:
            warnings.append(f"{slide.get('id')}: verbatim notes exceed the configured pacing capacity")
    if abs(talk_raw - talk) > 1e-9:
        warnings.append(f"talk time rounded from {talk_raw:.5f} to {talk:.2f} min for exact page allocations")

    out = copy.deepcopy(plan)
    out["schema_version"] = SCHEMA
    out["slides"] = selected
    out["reserve_slides"] = reserve
    out["allocated"] = True
    out["duration_min"] = c["duration_min"]
    out["qa_min"] = c["qa_min"]
    out["buffer_min"] = c["buffer_min"]
    out["min_slides"] = c["min_slides"]
    out["max_slides"] = c["max_slides"]
    if c["exact_slides"] is not None:
        out["slide_count"] = c["exact_slides"]
    out["talk_minutes"] = talk
    out["total_planned_minutes"] = round(sum(s["planned_minutes"] for s in selected), 2)
    out["time_scale"] = round(talk / sum(requested), 4)
    out["timing_warnings"] = warnings
    return out


def _all_qa(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    for slide in (plan.get("slides") or []) + (plan.get("reserve_slides") or []):
        for item in slide.get("qa") or []:
            row = copy.deepcopy(item)
            row["slide"] = slide.get("id")
            row["slide_status"] = slide.get("selection", "reserve")
            rows.append(row)
    return rows


def _normal_text(value: Any) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "", str(value or "")).lower()


def _default_claims(slide: Dict[str, Any], evidence_ids: List[str]) -> List[Dict[str, Any]]:
    if slide.get("claims"):
        return copy.deepcopy(slide["claims"])
    return ([{"text": slide.get("claim", ""), "kind": "factual", "evidence_ids": evidence_ids}] +
            [{"text": point, "kind": "factual", "evidence_ids": evidence_ids}
             for point in slide.get("key_points") or slide.get("bullets") or []])


def build_validate(input_plan: Dict[str, Any]) -> Dict[str, Any]:
    original = _plan_root(input_plan)
    checks: List[Dict[str, Any]] = []

    def add(name: str, ok: bool, detail: str, missing: Optional[List[Any]] = None, hard: bool = True) -> None:
        checks.append({"name": name, "pass": bool(ok), "hard": hard,
                       "detail": detail, "missing": (missing or [])[:30]})

    try:
        plan = allocate(original)
        allocation_error = None
    except Exception as exc:
        plan = copy.deepcopy(original)
        allocation_error = str(exc)
    add("allocation", allocation_error is None, allocation_error or "slide selection and exact time allocation completed")
    audience = plan.get("audience") or {}
    missing_audience = []
    if not str(plan.get("goal") or "").strip():
        missing_audience.append("goal")
    if not str(audience.get("type") or "").strip():
        missing_audience.append("audience.type")
    if not str(audience.get("prior_knowledge") or "").strip():
        missing_audience.append("audience.prior_knowledge")
    if not isinstance(audience.get("concerns"), list) or not audience.get("concerns"):
        missing_audience.append("audience.concerns")
    add("goal_and_audience", not missing_audience,
        "goal, audience.type, prior_knowledge and at least one concern are required", missing_audience)
    slides = plan.get("slides") or []
    ids = [s.get("id") for s in slides]
    duplicate_ids = sorted({str(x) for x in ids if not x or ids.count(x) > 1})
    add("slide_ids", not duplicate_ids, "included slide ids must be present and unique", duplicate_ids)
    sections = [s.get("section") for s in slides]
    missing_core = [x for x in CORE if x not in sections]
    add("narrative_coverage", not missing_core,
        f"included sections {sorted({str(x) for x in sections})}", missing_core)

    if allocation_error is None:
        c = normalized_constraints(original, len(original.get("slides") or []))
        count_ok = len(slides) <= c["max_slides"] and len(slides) >= c["min_slides"] and (
            c["exact_slides"] is None or len(slides) == c["exact_slides"])
        count_detail = (f"included={len(slides)}, reserve={len(plan.get('reserve_slides') or [])}, "
                        f"exact={c['exact_slides']}, min={c['min_slides']}, max={c['max_slides']}")
        total = sum(float(s.get("planned_minutes", 0)) for s in slides)
        contiguous = True
        cursor = 0.0
        for slide in slides:
            contiguous = contiguous and abs(float(slide.get("start_min", -1)) - cursor) < 0.005
            cursor = float(slide.get("end_min", -1))
            contiguous = contiguous and abs(cursor - (float(slide.get("start_min", 0)) + float(slide.get("planned_minutes", 0)))) < 0.005
        time_ok = (abs(total - float(plan.get("talk_minutes", -1))) <= 0.005 and
                   abs(cursor - float(plan.get("talk_minutes", -1))) <= 0.005 and contiguous and
                   all(float(s.get("planned_minutes", 0)) > 0 for s in slides))
    else:
        count_ok, count_detail, time_ok = False, "allocation failed", False
        total = 0.0
    add("slide_count", count_ok, count_detail)
    add("time_budget", time_ok,
        f"planned={total:.2f} min; talk={plan.get('talk_minutes')}; Q&A={plan.get('qa_min')}; buffer={plan.get('buffer_min')}; contiguous timeline required")

    bad_evidence, unverified, bad_claims = [], [], []
    bad_reason, bad_notes, duplicate_notes, bad_strength = [], [], [], []
    bad_visual, bad_uncertainty, strength_mismatch = [], [], []
    for index, slide in enumerate(slides, 1):
        sid = slide.get("id")
        evidence = slide.get("evidence") or []
        eids = [e.get("id") or f"s{index}e{j}" for j, e in enumerate(evidence, 1)]
        if not str(slide.get("claim") or "").strip() or not evidence or len(set(eids)) != len(eids):
            bad_evidence.append(f"{sid}: claim/evidence absent or evidence ids duplicated")
        for j, item in enumerate(evidence, 1):
            eid = item.get("id") or f"s{index}e{j}"
            if (item.get("type") not in EVIDENCE_TYPES or not item.get("ref") or
                    not item.get("source") or not item.get("locator")):
                bad_evidence.append(f"{sid}:{eid} requires type/ref/source/locator")
            verification = item.get("verification", "unverified")
            if verification not in VERIFICATION_STATES:
                bad_evidence.append(f"{sid}:{eid} invalid verification")
            if verification != "verified":
                unverified.append(f"{sid}:{eid}:{verification}")
        claims = _default_claims(slide, eids)
        for claim in claims:
            refs = claim.get("evidence_ids") or []
            if not claim.get("text") or not refs or any(ref not in eids for ref in refs):
                bad_claims.append(f"{sid}:{str(claim.get('text', ''))[:40]}")
        if slide.get("claims") and not any(_normal_text(c.get("text")) == _normal_text(slide.get("claim")) for c in claims):
            bad_claims.append(f"{sid}: explicit claims do not include the main slide claim")
        if not str(slide.get("audience_reason") or "").strip():
            bad_reason.append(sid)
        try:
            _relevance(slide)
        except ValueError:
            bad_reason.append(f"{sid}: invalid audience_relevance")
        notes = str(slide.get("speaker_notes") or "").strip()
        page = " ".join([str(slide.get("claim") or "")] + list(slide.get("key_points") or slide.get("bullets") or []))
        if len(notes) < 20:
            bad_notes.append(sid)
        if notes and difflib.SequenceMatcher(None, _normal_text(notes), _normal_text(page)).ratio() > 0.82:
            duplicate_notes.append(sid)
        if slide.get("claim_strength") not in STRENGTHS or slide.get("evidence_strength") not in EVIDENCE_STRENGTHS:
            bad_strength.append(sid)
        if slide.get("section") not in ("title", "outline"):
            if ((slide.get("claim_strength") == "established" and slide.get("evidence_strength") != "direct") or
                    (slide.get("claim_strength") == "supported" and slide.get("evidence_strength") == "background")):
                strength_mismatch.append(sid)
        if "uncertainty" not in slide or not isinstance(slide.get("uncertainty"), list):
            bad_uncertainty.append(sid)
        for visual in slide.get("visuals") or []:
            label = f"{sid}:{visual.get('ref')}"
            path = Path(str(visual.get("image") or ""))
            if (visual.get("kind") not in VISUAL_KINDS or not visual.get("ref") or not visual.get("source") or
                    not visual.get("locator") or not visual.get("image")):
                bad_visual.append(label + " incomplete kind/ref/source/locator/image")
            elif not path.is_file() or path.suffix.lower() not in IMAGE_EXTS:
                bad_visual.append(label + " image missing or not PNG/JPEG")
            if visual.get("kind") == "redraw" and (not visual.get("data_source") or not visual.get("data_mapping")):
                bad_visual.append(label + " redraw lacks data_source/data_mapping")
            if visual.get("kind") == "schematic" and not visual.get("caption"):
                bad_visual.append(label + " schematic needs an explicit caption")
    add("claim_evidence", not bad_evidence, f"{len(bad_evidence)} evidence problems", bad_evidence)
    add("source_verification", not unverified,
        f"{len(unverified)} evidence records are not verified against actual material", unverified)
    add("claim_binding", not bad_claims, f"{len(bad_claims)} claims lack valid evidence_ids", bad_claims)
    add("audience_fit", not bad_reason, f"{len(bad_reason)} audience-fit problems", bad_reason)
    add("speaker_notes", not bad_notes, f"{len(bad_notes)} notes absent or too short", bad_notes)
    add("notes_not_duplicate", not duplicate_notes, f"{len(duplicate_notes)} notes repeat page text", duplicate_notes)
    add("strength_labels", not bad_strength, f"{len(bad_strength)} invalid strength labels", bad_strength)
    add("strength_alignment", not strength_mismatch,
        "established claims require direct evidence; supported claims cannot rest on background alone", strength_mismatch)
    add("uncertainty_disclosure", not bad_uncertainty,
        "every included slide must contain an explicit uncertainty list (empty is allowed)", bad_uncertainty)
    add("visual_binding", not bad_visual, f"{len(bad_visual)} invalid visual bindings", bad_visual)

    qa = _all_qa(plan)
    bad_qa = [q.get("question") for q in qa
              if not q.get("question") or not q.get("answer_points") or not q.get("source")]
    slide_ids = {s.get("id") for s in slides + (plan.get("reserve_slides") or [])}
    bad_backup = [q.get("backup_slide") for q in qa
                  if q.get("backup_slide") and q.get("backup_slide") not in slide_ids]
    add("qa_preparation", len(qa) >= 2 and not bad_qa and not bad_backup,
        f"{len(qa)} Q&A entries; at least two sourced entries and valid included/reserve backup ids required",
        list(bad_qa) + list(bad_backup))
    reserve_missing = [s.get("id") for s in plan.get("reserve_slides") or [] if not s.get("reserve_reason")]
    add("selection_trace", not reserve_missing,
        f"{len(plan.get('reserve_slides') or [])} reserve slides retain selection reasons", reserve_missing)
    concerns = {str(x) for x in audience.get("concerns") or []}
    tagged = {str(q.get("concern")) for q in qa if q.get("concern")}
    uncovered = sorted(concerns - tagged)
    add("audience_concern_coverage", not uncovered,
        "recommended: tag Q&A entries with each stated audience concern", uncovered, hard=False)
    passed = all(c["pass"] for c in checks if c["hard"])
    recommended = "unjudgeable" if not next(c for c in checks if c["name"] == "goal_and_audience")["pass"] else ("ready" if passed else "invalid")
    return {"schema_version": SCHEMA, "step": "validate", "pass": passed,
            "recommended_status": recommended, "checks": checks,
            "timing_warnings": plan.get("timing_warnings", []),
            "warnings": [c["detail"] + ": " + ", ".join(map(str, c["missing"]))
                         for c in checks if not c["hard"] and not c["pass"]]}


def audience_strategy(plan: Dict[str, Any]) -> Dict[str, Any]:
    plan = allocate(plan)
    audience = plan.get("audience") or {}
    section_rows = []
    for section in SECTIONS:
        selected = [s for s in plan.get("slides") or [] if s.get("section") == section]
        if selected:
            section_rows.append({"section": section, "slides": [s.get("id") for s in selected],
                                 "planned_minutes": round(sum(s["planned_minutes"] for s in selected), 2)})
    return {"schema_version": SCHEMA, "step": "audience_strategy", "goal": plan.get("goal"),
            "audience": audience, "emphasis_sections": list(AUDIENCE_EMPHASIS.get(audience.get("type"), CORE)),
            "section_allocation": section_rows, "reserve_slide_ids": [s.get("id") for s in plan.get("reserve_slides") or []],
            "note": "Emphasis is a planning prompt, not evidence of scientific validity."}


def build_map(input_plan: Dict[str, Any]) -> Dict[str, Any]:
    plan = allocate(input_plan)

    def row(slide: Dict[str, Any], number: Optional[int]) -> Dict[str, Any]:
        return {"slide": number, "id": slide.get("id"), "section": slide.get("section"),
                "selection": slide.get("selection"), "reserve_reason": slide.get("reserve_reason"),
                "claim": slide.get("claim"), "claims": slide.get("claims") or [],
                "key_points": slide.get("key_points") or slide.get("bullets") or [],
                "planned_minutes": slide.get("planned_minutes"), "planned_seconds": slide.get("planned_seconds"),
                "start_min": slide.get("start_min"), "end_min": slide.get("end_min"),
                "audience_reason": slide.get("audience_reason"),
                "audience_relevance": slide.get("audience_relevance", 1),
                "claim_strength": slide.get("claim_strength"), "evidence_strength": slide.get("evidence_strength"),
                "evidence": slide.get("evidence") or [], "visuals": slide.get("visuals") or [],
                "speaker_notes": slide.get("speaker_notes") or "", "uncertainty": slide.get("uncertainty") or []}
    return {"schema_version": SCHEMA, "step": "map", "goal": plan.get("goal"), "audience": plan.get("audience"),
            "talk_minutes": plan.get("talk_minutes"),
            "slides": [row(s, i) for i, s in enumerate(plan.get("slides") or [], 1)],
            "reserve_slides": [row(s, None) for s in plan.get("reserve_slides") or []],
            "uncertainty": plan.get("uncertainty") or []}


def build_qa(input_plan: Dict[str, Any]) -> Dict[str, Any]:
    plan = allocate(input_plan)
    included = {s.get("id"): i for i, s in enumerate(plan.get("slides") or [], 1)}
    reserve = {s.get("id") for s in plan.get("reserve_slides") or []}
    entries = []
    for item in _all_qa(plan):
        backup = item.get("backup_slide")
        item["backup_availability"] = ("included_slide_" + str(included[backup]) if backup in included else
                                       "reserve_only_not_in_fixed_deck" if backup in reserve else "none")
        entries.append(item)
    return {"schema_version": SCHEMA, "step": "qa", "qa_min": plan.get("qa_min"), "entries": entries,
            "reserve_slides": [{"id": s.get("id"), "section": s.get("section"), "claim": s.get("claim"),
                                 "key_points": s.get("key_points") or s.get("bullets") or [],
                                 "reason": s.get("reserve_reason"), "evidence": s.get("evidence") or [],
                                 "visuals": s.get("visuals") or [], "speaker_notes": s.get("speaker_notes") or "",
                                 "uncertainty": s.get("uncertainty") or [], "included_in_deck": False}
                                for s in plan.get("reserve_slides") or []]}


def _uncertainty_text(item: Any) -> str:
    if isinstance(item, dict):
        return str(item.get("statement") or item.get("description") or json.dumps(item, ensure_ascii=False))
    return str(item)


def to_deck(input_plan: Dict[str, Any]) -> Dict[str, Any]:
    plan = allocate(input_plan)
    slides = []
    for index, source_slide in enumerate(plan.get("slides") or [], 1):
        s = copy.deepcopy(source_slide)
        evidence = s.get("evidence") or []
        for j, item in enumerate(evidence, 1):
            item.setdefault("id", f"s{index}e{j}")
            item.setdefault("verification", "unverified")
        eids = [e["id"] for e in evidence]
        claims = _default_claims(s, eids)
        notes = str(s.get("speaker_notes") or "").strip()
        notes += (f"\n\nTiming: {s['planned_minutes']:.2f} min ({s['planned_seconds']:.1f} s), "
                  f"timeline {s['start_min']:.2f}–{s['end_min']:.2f} min. "
                  f"Audience fit: {s.get('audience_reason', '')}")
        if evidence:
            notes += "\nEvidence backup: " + "; ".join(
                f"{e.get('ref')} — {e.get('source')} — {e.get('locator')}" for e in evidence)
        if s.get("uncertainty"):
            notes += "\nUncertainty: " + "; ".join(_uncertainty_text(x) for x in s["uncertainty"])
        if s.get("transition"):
            notes += "\nTransition: " + str(s["transition"])
        if s.get("qa"):
            notes += "\nQ&A preparation: " + "; ".join(str(q.get("question", "")) for q in s["qa"])
        slides.append({"id": s.get("id"), "section": s.get("section"), "title": s.get("claim", ""),
                       "bullets": s.get("key_points") or s.get("bullets") or [], "claims": claims,
                       "evidence": evidence, "visuals": s.get("visuals") or [], "speaker_notes": notes,
                       "uncertainty": s.get("uncertainty") or [], "claim_strength": s.get("claim_strength"),
                       "evidence_strength": s.get("evidence_strength"), "audience_reason": s.get("audience_reason"),
                       "audience_relevance": s.get("audience_relevance", 1),
                       "planned_minutes": s.get("planned_minutes"), "planned_seconds": s.get("planned_seconds"),
                       "start_min": s.get("start_min"), "end_min": s.get("end_min")})
    exact = plan.get("slide_count", len(slides))
    return {"schema_version": "ppt-workbench/3.0", "title": plan.get("title") or plan.get("goal", "Academic presentation"),
            "version": plan.get("version", "v1"),
            "paper": plan.get("paper") or {"title": plan.get("title", ""), "source": plan.get("source_material", "")},
            "constraints": {"audience": (plan.get("audience") or {}).get("type"),
                             "goal": plan.get("goal"), "duration_min": plan.get("duration_min"),
                             "qa_min": plan.get("qa_min"), "buffer_min": plan.get("buffer_min"),
                             "talk_minutes": plan.get("talk_minutes"), "slide_count": exact,
                             "min_slides": plan.get("min_slides"), "max_slides": plan.get("max_slides"),
                             "starting_deck": plan.get("starting_deck"),
                             "language": (plan.get("audience") or {}).get("language", "en")},
            "slides": slides, "uncertainty": plan.get("uncertainty") or [],
            "changes": plan.get("changes") or [], "edit_operations": plan.get("edit_operations") or [],
            "planner": {"schema_version": SCHEMA, "total_planned_minutes": plan.get("total_planned_minutes"),
                         "reserve_slide_ids": [s.get("id") for s in plan.get("reserve_slides") or []],
                         "timing_warnings": plan.get("timing_warnings") or []}}


def _load_workbench():
    path = Path(__file__).with_name("ppt_workbench.py")
    spec = importlib.util.spec_from_file_location("audience_ppt_workbench", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def run_presentation_case(case_path: str, task_path: str, plan_path: str, output_dir: str,
                          work_dir: Optional[str] = None, base_path: Optional[str] = None,
                          edits_path: Optional[str] = None, values_path: Optional[str] = None,
                          review_path: Optional[str] = None) -> Dict[str, Any]:
    """Plan -> validate -> deck spec -> real PPTX/PDF/PNG -> complete gated result.json."""
    wb = _load_workbench()
    output = Path(output_dir).resolve()
    work = Path(work_dir).resolve() if work_dir else output.parent / "work"
    output.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    spec_path = work / "deck_spec.json"
    extra: Dict[str, str] = {}
    prerequisites: List[str] = []
    gate_reports: List[str] = []
    failure_status = "failed"
    merged_values_path = values_path
    try:
        raw_plan = _read_json(plan_path)
        plan = _plan_root(raw_plan)
        supplied_values = plan.get("output_values") or {}
        if supplied_values or values_path:
            values = copy.deepcopy(supplied_values)
            if values_path:
                external = _read_json(values_path)
                values.update(external.get("output_values", external))
            merged_values_path = str(work / "output_values.json")
            _write_json(Path(merged_values_path), values)
        timed = allocate(plan)
        timed_path = output / "timed_plan.json"
        _write_json(timed_path, timed)
        extra["timed_plan"] = str(timed_path)
        validation = build_validate(timed)
        validation_path = output / "plan_validation.json"
        _write_json(validation_path, validation)
        extra["plan_validation"] = str(validation_path)
        strategy_path = output / "audience_strategy.json"
        _write_json(strategy_path, audience_strategy(timed))
        extra["audience_strategy"] = str(strategy_path)
        mapping_path = output / "plan_mapping.json"
        _write_json(mapping_path, build_map(timed))
        extra["plan_mapping"] = str(mapping_path)
        qa_path = output / "qa.json"
        _write_json(qa_path, build_qa(timed))
        extra["qa"] = str(qa_path)
        deck = to_deck(timed)
        _write_json(spec_path, deck)
        extra["deck_spec"] = str((output / "deck_spec.json").resolve())
        _write_json(output / "deck_spec.json", deck)
        if not validation["pass"]:
            failed = [f"{c['name']}: {c['detail']}" for c in validation["checks"] if c["hard"] and not c["pass"]]
            if validation.get("recommended_status") == "unjudgeable":
                prerequisites.extend(failed)
                failure_status = "unjudgeable"
            else:
                # Preserve an editable partial deck for content/evidence problems; the report gate blocks success.
                gate_reports.append(str(validation_path))
    except Exception as exc:
        prerequisites.append(f"planning {type(exc).__name__}: {exc}")
        if not spec_path.exists():
            _write_json(spec_path, {"schema_version": "ppt-workbench/3.0", "slides": [],
                                     "constraints": {}, "uncertainty": [], "changes": []})
    return wb.run_case(case_path, task_path, str(spec_path), str(output), str(work), base_path,
                       edits_path, merged_values_path, review_path, extra_artifacts=extra,
                       prerequisite_errors=prerequisites, failure_status=failure_status,
                       gate_reports=gate_reports)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Audience/time/page-aware, evidence-bound presentation planner.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scaffold"); s.add_argument("--out")
    for command in ("allocate", "validate", "to-deck", "map", "qa"):
        s = sub.add_parser(command); s.add_argument("plan"); s.add_argument("--out")
    s = sub.add_parser("case", help="run planning plus editable PPTX generation/editing and gated real rendering")
    s.add_argument("--case", required=True); s.add_argument("--task", required=True); s.add_argument("--plan", required=True)
    s.add_argument("--out", required=True); s.add_argument("--work"); s.add_argument("--base"); s.add_argument("--edits")
    s.add_argument("--values"); s.add_argument("--review")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "case":
            result = run_presentation_case(args.case, args.task, args.plan, args.out, args.work,
                                           args.base, args.edits, args.values, args.review)
            print(json.dumps({"ok": True, "status": result["status"],
                              "out": str(Path(args.out).resolve() / "result.json"),
                              "missing_output_fields": result.get("missing_output_fields", []),
                              "errors": result.get("errors", [])}, ensure_ascii=False))
            return 0
        if args.cmd == "scaffold":
            result = build_scaffold()
        else:
            plan = _read_json(args.plan)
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
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2
    if args.out:
        _write_json(Path(args.out), result)
        print(json.dumps({"ok": True, "out": args.out, "step": args.cmd, "pass": result.get("pass")}, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("pass", True) else 3


if __name__ == "__main__":
    sys.exit(main())
