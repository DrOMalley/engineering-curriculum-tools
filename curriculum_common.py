"""Shared data loading and HTML helpers for curriculum output scripts."""

from __future__ import annotations

import argparse
import html
import json
import re
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
DEFAULT_DATA = ROOT / "curriculum-data" / "curriculum.json"
DEFAULT_OUTPUT = ROOT / "generated"
CREDIT_CATEGORIES = {
    None,
    "math_basic_sciences",
    "engineering_topics",
    "general_education",
}


def esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="Path to curriculum JSON")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT, help="Directory for generated HTML")


def load_curriculum(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        data = json.load(source)
    courses = data.get("courses")
    programs = data.get("programs")
    outcomes = data.get("outcomes")
    if data.get("schema_version") != 14:
        raise ValueError("Curriculum JSON must use schema version 14")
    if not isinstance(courses, dict) or not courses:
        raise ValueError("Curriculum JSON must contain a non-empty 'courses' catalog")
    if not isinstance(programs, dict) or not programs:
        raise ValueError("Curriculum JSON must contain a non-empty 'programs' catalog")
    if not outcomes:
        raise ValueError("Curriculum JSON must contain student outcomes")
    if any(
        not isinstance(outcome.get("full_description"), str)
        or not outcome["full_description"].strip()
        for outcome in outcomes
    ):
        raise ValueError("Every student outcome must have a full description")

    outcome_numbers = {outcome["number"] for outcome in outcomes}
    program_ids = set(programs)
    table_course_ids = {
        placement["course_id"]
        for program in programs.values()
        for placement in program["table_5_1"]["courses"]
    }
    for program_id, program in programs.items():
        if "id" in program:
            raise ValueError(
                f"{program_id} duplicates its catalog key in a program id field"
            )
    for course_id, course in courses.items():
        if "id" in course:
            raise ValueError(
                f"{course_id} duplicates its catalog key in a course id field"
            )
        mapped = course.get("outcomes")
        if mapped is None:
            if not course.get("outcome_conflicts"):
                raise ValueError(f"{course_id} has unknown outcomes without conflict evidence")
            for assignment in course["outcome_conflicts"]:
                if not set(assignment.get("outcomes", [])).issubset(outcome_numbers):
                    raise ValueError(f"{course_id} has invalid source conflict evidence")
        elif not isinstance(mapped, list) or not set(mapped).issubset(outcome_numbers):
            raise ValueError(f"{course_id} has invalid outcome numbers")
        if course.get("outcome_conflicts") and mapped is not None:
            raise ValueError(f"{course_id} must resolve or retain unknown outcomes, not both")

        credits = course.get("credits")
        if credits is not None and (not isinstance(credits, (int, float)) or credits < 0):
            raise ValueError(f"{course_id} has invalid credits")

        category = course.get("tbl5-1_credit_category")
        if category not in CREDIT_CATEGORIES:
            raise ValueError(f"{course_id} has invalid Table 5-1 credit category")
        design = course.get("tbl5-1_significant_design")
        if design is not None and type(design) is not bool:
            raise ValueError(f"{course_id} has invalid significant-design value")
        design_conflicts = course.get("tbl5-1_significant_design_conflicts", [])
        if design is None and not design_conflicts and course_id in table_course_ids:
            raise ValueError(f"{course_id} has unknown design value without conflict evidence")
        if design_conflicts and design is not None:
            raise ValueError(f"{course_id} must resolve or retain unknown design, not both")
        for conflict in design_conflicts:
            if conflict.get("program_id") not in program_ids or not isinstance(conflict.get("value"), bool):
                raise ValueError(f"{course_id} has invalid significant-design conflict evidence")

        for entry in course.get("assessment_entries", []):
            if entry.get("program_id") not in program_ids:
                raise ValueError(f"{course_id} has assessment data for an unknown program")
            for year, assessed_outcomes in entry.get("assessments", {}).items():
                if year not in ("S1", "S2", "S3"):
                    raise ValueError(f"{course_id} has invalid assessment year: {year}")
                if not set(assessed_outcomes).issubset(outcome_numbers):
                    raise ValueError(f"{course_id} has invalid assessed outcome numbers")
                if mapped is not None and not set(assessed_outcomes).issubset(mapped):
                    raise ValueError(
                        f"{course_id} has assessed outcomes missing from its outcome list"
                    )

    program_map_courses = {
        program_id: set(program.get("map_courses", []))
        for program_id, program in programs.items()
    }
    for program_id, program in programs.items():
        map_courses = program.get("map_courses", [])
        if len(map_courses) != len(set(map_courses)):
            raise ValueError(f"{program_id} repeats a course in its curriculum map")
        placements = program["table_5_1"]["courses"]
        for placement in placements:
            if "credit_category" in placement or "significant_design" in placement:
                raise ValueError(
                    f"{program_id} has course-level Table 5-1 fields on a placement"
                )
        references = map_courses + [placement["course_id"] for placement in placements]
        missing = [course_id for course_id in references if course_id not in courses]
        if missing:
            raise ValueError(f"{program_id} references unknown courses: {', '.join(missing)}")
    for course_id, course in courses.items():
        for entry in course.get("assessment_entries", []):
            if course_id not in program_map_courses[entry["program_id"]]:
                raise ValueError(
                    f"{course_id} has assessment data but is not mapped in {entry['program_id']}"
                )
    return data


def term_sort_key(term: str) -> tuple[int, int, str]:
    match = re.fullmatch(r"(\d{4})([A-Z]+)", term)
    if not match:
        return (0, 0, term)
    year, season = match.groups()
    season_order = {"WI": 0, "SP": 1, "SU": 2, "FA": 3}
    return (int(year), season_order.get(season, 4), term)


def term_label(term: str) -> str:
    match = re.fullmatch(r"(\d{4})([A-Z]+)", term)
    if not match:
        return term
    year, season = match.groups()
    season_name = {
        "WI": "Winter",
        "SP": "Spring",
        "SU": "Summer",
        "FA": "Fall",
    }.get(season, season)
    return f"{season_name} {year}"


def latest_offerings(course: dict[str, Any]) -> tuple[list[str], int | None]:
    offerings = course.get("section_enrollments", [])
    terms = sorted({item["term"] for item in offerings}, key=term_sort_key)
    selected = set(terms[-2:])
    latest = terms[-2:]
    enrollments = [
        item["section_active_students"]
        for item in offerings
        if item["term"] in selected
        and isinstance(item.get("section_active_students"), int)
    ]
    return latest, max(enrollments) if enrollments else None


def stylesheet() -> str:
    return """
    :root { color-scheme: light; font-family: Arial, Helvetica, sans-serif; }
    body { color: #24292f; margin: 2rem auto; max-width: 1200px; padding: 0 1.25rem; }
    h1, h2 { color: #1f2328; }
    h1 { margin-bottom: .35rem; }
    .subtitle, .source-note { color: #57606a; }
    .search-controls { align-items: flex-end; display: flex; flex-wrap: wrap; gap: 1.25rem; }
    .search { flex: 1 1 22rem; margin: 1.25rem 0; }
    .search input { box-sizing: border-box; font: inherit; max-width: 34rem; padding: .55rem .7rem; width: 100%; }
    .program-filters { border: 0; display: flex; flex: 1 1 25rem; flex-wrap: wrap; gap: .5rem 1rem; margin: 1.25rem 0; padding: 0; }
    .program-filters legend { margin-bottom: .35rem; padding: 0; width: 100%; }
    .program-filters label { white-space: nowrap; }
    .outcome-descriptions { list-style: none; margin: .5rem 0 1rem; padding-left: 0; }
    .outcome-descriptions li { margin: .35rem 0; }
    .year-cycle { margin: .75rem 0 1rem; }
    table { border-collapse: collapse; margin: .75rem 0 1.5rem; width: 100%; }
    th, td { border: 1px solid #8c959f; padding: .38rem .5rem; text-align: left; vertical-align: top; }
    th { background: #f6f8fa; }
    .matrix th:not(:first-child), .matrix td:not(:first-child),
    .table-5-1 td.numeric { text-align: center; }
    .matrix td.mark { font-weight: bold; }
    .matrix td.empty { color: #afb8c1; }
    .matrix td.conflict, .design-conflict { background: #fff8c5; color: #7d4e00; font-weight: bold; }
    .matrix td.required-multiple { background: #FCD5B4; }
    .matrix td.required-only { background: #D8E4BC; }
    .matrix td.not-required { background: #C5D9F1; }
    .matrix .program-start { border-left: 3px solid #57606a; }
    .matrix td.program-total-column,
    .matrix tfoot td.program-total-column { background: #fff; }
    .needs-review th { background: #fff8c5; }
    .matrix th small { display: block; font-size: .8em; font-weight: normal; }
    .assessment-marker { color: #000; display: block; font-size: .8em; font-weight: normal; white-space: nowrap; }
    .table-scroll { max-height: 75vh; overflow: auto; }
    .matrix { font-size: .82rem; min-width: max-content; }
    .matrix thead tr:first-child th { position: sticky; text-align: center; top: 0; z-index: 3; }
    .matrix thead tr:nth-child(2) th { position: sticky; top: 1.75rem; z-index: 2; }
    .matrix thead tr:first-child th.course-column { z-index: 5; }
    .matrix .course-column { background: #f6f8fa; left: 0; min-width: 15rem; position: sticky; z-index: 1; }
    .matrix tbody .course-column { background: white; }
    .matrix tbody .repeat-header-row th { background: #f6f8fa; border-bottom-width: 2px; }
    .matrix td.not-in-program { background: #f6f8fa; }
    .matrix tfoot th, .matrix tfoot td { background: #f6f8fa; font-weight: bold; }
    .matrix tfoot tr:first-child th, .matrix tfoot tr:first-child td { border-top-width: 2px; }
    .table-5-1 { font-size: .9rem; }
    .table-5-1 th { vertical-align: bottom; }
    .semester-start td { border-top-width: 2px; }
    tfoot { font-weight: bold; }
    .footnotes { padding-left: 1.5rem; }
    .footnotes li { margin: .35rem 0; }
    @media print {
      body { margin: 0; max-width: none; padding: 0; }
      .search { display: none; }
      table { page-break-inside: auto; }
      tr { page-break-inside: avoid; page-break-after: auto; }
    }
    """


def document(title: str, body: str) -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(title)}</title>
  <style>{stylesheet()}</style>
</head>
<body>
{body}
</body>
</html>
"""
