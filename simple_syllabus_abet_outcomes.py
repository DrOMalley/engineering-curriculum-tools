#!/usr/bin/env python3
"""Generate Simple Syllabus ABET outcome imports for current registrations."""

from __future__ import annotations

import argparse
import csv
import html
import re
from collections import defaultdict
from copy import copy
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from curriculum_common import DEFAULT_DATA, DEFAULT_OUTPUT, ROOT, load_curriculum


DEFAULT_REGISTRATIONS = (
    ROOT
    / "resources"
    / "Engineering Dept - Students Registered for ENGR_EENG_CENG_MENG_CIVL.csv"
)
DEFAULT_TEMPLATE = ROOT / "resources" / "Course Supplemental_2.xlsx"
DEPARTMENTS = {"ENGR", "MENG", "CIVL", "CENG", "EENG"}
COURSE_PATTERN = re.compile(r"^([A-Z]{4})-(\d{4})(?:-|$)", re.IGNORECASE)
PILOT_SECTION_PATTERN = re.compile(
    r"^([A-Z]{4}-\d770-.+)$", re.IGNORECASE
)
EXPECTED_HEADERS = ["Status", "Term", "Subject", "Course Number", "Outcome"]


def read_registrations(
    path: Path,
) -> tuple[list[tuple[str, str, str]], list[str], dict[str, set[str]]]:
    """Return unique offerings, pilot sections, and faculty by course."""
    offerings: set[tuple[str, str, str]] = set()
    pilot_sections: set[str] = set()
    faculty_by_course: dict[str, set[str]] = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        required = {"Section Term", "Section Name"}
        missing = required.difference(reader.fieldnames or [])
        if missing:
            raise ValueError(
                f"Registration CSV is missing required columns: {', '.join(sorted(missing))}"
            )
        for row in reader:
            section = (row.get("Section Name") or "").strip().upper()
            match = COURSE_PATTERN.match(section)
            if not match:
                continue
            subject, course_number = match.groups()
            if subject not in DEPARTMENTS:
                continue
            pilot_match = PILOT_SECTION_PATTERN.fullmatch(section)
            if pilot_match:
                pilot_sections.add(pilot_match.group(1))
            course_reference = (
                pilot_match.group(1) if pilot_match else f"{subject}-{course_number}"
            )
            faculty_email = (
                row.get("Person Preferred Email Address") or ""
            ).strip()
            if faculty_email:
                faculty_by_course[course_reference].add(faculty_email)
            else:
                faculty_by_course.setdefault(course_reference, set())
            term = (row.get("Section Term") or "").strip()
            if not term:
                raise ValueError(f"Missing term for registered course section {section}")
            offerings.add((term, subject, course_number))
    if not offerings:
        raise ValueError(f"No ENGR, MENG, CIVL, CENG, or EENG offerings found in {path}")
    return sorted(offerings), sorted(pilot_sections), faculty_by_course


def outcome_text(
    course_id: str,
    courses: dict[str, Any],
    outcome_descriptions: dict[int, str],
) -> tuple[list[str], str | None]:
    course = courses.get(course_id)
    if course is None:
        return [], "course is missing from curriculum.json"
    if "outcomes" not in course:
        return [], "outcome mapping is missing from curriculum.json"
    mapped = course["outcomes"]
    if mapped is None:
        return [], "outcome mapping is unresolved in curriculum.json"
    if not isinstance(mapped, list):
        raise ValueError(f"{course_id} has an invalid outcomes mapping")
    if not mapped:
        return [], "no outcomes are assigned in curriculum.json"

    descriptions = []
    for number in mapped:
        if number not in outcome_descriptions:
            raise ValueError(f"{course_id} references unknown student outcome {number}")
        description = outcome_descriptions[number].strip()
        description = description[:1].upper() + description[1:]
        if description[-1] not in ".!?":
            description += "."
        descriptions.append(f"SO{number} - {description}")
    return descriptions, None


def render_outcome_html(
    rows: list[tuple[str, str, str, list[str]]],
    warnings: list[tuple[str, str]],
    email_section: str,
) -> str:
    outcome_lists = "\n".join(
        "<ul>"
        + "".join(f"<li>{html.escape(text)}</li>" for text in outcomes)
        + "</ul>"
        for _, _, _, outcomes in rows
    )
    warning_section = ""
    if warnings:
        warning_items = "".join(
            f"<li><strong>{html.escape(course_id)}</strong>: "
            f"{html.escape(reason)}.</li>"
            for course_id, reason in warnings
        )
        warning_section = (
            "\n<section class=\"warnings\" role=\"alert\">\n"
            "<h2>Warnings and review notes</h2>\n"
            f"<ul>{warning_items}</ul>\n"
            f"{email_section}\n"
            "</section>"
        )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Simple Syllabus ABET Outcomes</title>
  <style>
    .warnings {{
      background: #fff3cd;
      border: 1px solid #d6a800;
      border-left: 6px solid #d6a800;
      margin: 1rem 0;
      padding: 0.75rem 1rem;
    }}
    .warnings h2 {{ margin-top: 0; }}
    .warnings ul {{ margin-bottom: 0; }}
    .email-drafts {{ margin-top: 1rem; }}
    .email-draft {{ border-top: 1px solid #d6a800; margin-top: 1rem; padding-top: .5rem; }}
    .email-draft h3 {{ margin-bottom: .35rem; }}
  </style>
</head>
<body>
{warning_section}
{outcome_lists}
</body>
</html>
"""


def render_missing_emails_html(
    email_courses: dict[str, list[tuple[str, str]]],
    no_email_courses: list[tuple[str, str]],
    outcomes: list[dict[str, Any]],
    terms: list[str],
) -> str:
    """Render collapsed, ready-to-send email drafts grouped by instructor."""
    term_text = ", ".join(terms)
    outcome_items = []
    for outcome in outcomes:
        description = outcome["full_description"].strip()
        description = description[:1].upper() + description[1:]
        if description[-1] not in ".!?":
            description += "."
        outcome_items.append(
            f"<li>SO{html.escape(str(outcome['number']))} - "
            f"{html.escape(description)}</li>"
        )
    sections = ['<details class="email-drafts">', "<summary>Emails to send</summary>"]
    for email_address, courses in sorted(email_courses.items()):
        course_items = "".join(
            f"<li><strong>{html.escape(course_id)}</strong>: "
            f"{html.escape(reason)}</li>"
            for course_id, reason in sorted(courses)
        )
        subject = f"ABET student outcomes needed for {term_text} courses"
        sections.append(
            '<article class="email-draft">'
            f"<h3>To: {html.escape(email_address)}</h3>"
            f"<p><strong>Subject:</strong> {html.escape(subject)}</p>"
            "<p>Hello,</p>"
            f"<p>I am updating the ABET curriculum records for "
            f"{html.escape(term_text)} course offerings. Could you reply with "
            "the applicable student outcomes (SO1-SO7) for each course? If "
            "none apply, please confirm that as well.</p>"
            f"<p>Courses needing outcome information:</p><ul>{course_items}</ul>"
            f"<p>ABET student outcomes:</p><ul>{''.join(outcome_items)}</ul>"
            "<p>Thank you,</p>"
            "</article>"
        )
    if no_email_courses:
        missing_email_items = "".join(
            f"<li><strong>{html.escape(course_id)}</strong>: "
            f"{html.escape(reason)}</li>"
            for course_id, reason in sorted(no_email_courses)
        )
        sections.append(
            "<p>No instructor email was found for these courses:</p>"
            f"<ul>{missing_email_items}</ul>"
        )
    sections.append("</details>")
    return "\n".join(sections)


def write_workbook(
    template_path: Path,
    output_path: Path,
    rows: list[tuple[str, str, str, list[str]]],
) -> None:
    workbook = load_workbook(template_path)
    worksheet = workbook.active
    headers = [worksheet.cell(1, column).value for column in range(1, 6)]
    if headers != EXPECTED_HEADERS:
        raise ValueError(
            f"Unexpected workbook headers in {template_path}: {headers!r}"
        )

    template_styles = [
        copy(worksheet.cell(2, column)._style) for column in range(1, 6)
    ]
    template_height = worksheet.row_dimensions[2].height
    if worksheet.max_row > 1:
        worksheet.delete_rows(2, worksheet.max_row - 1)

    for row_number, (term, subject, course_number, outcomes) in enumerate(rows, start=2):
        outcome_html = (
            "<ul>"
            + "".join(f"<li>{html.escape(text)}</li>" for text in outcomes)
            + "</ul>"
            if outcomes
            else ""
        )
        values = ["active", term, subject, course_number, outcome_html]
        for column, value in enumerate(values, start=1):
            cell = worksheet.cell(row_number, column, value)
            cell._style = copy(template_styles[column - 1])
        if template_height is not None:
            worksheet.row_dimensions[row_number].height = template_height

    output_path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(output_path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument(
        "--registrations", type=Path, default=DEFAULT_REGISTRATIONS,
        help="CSV file containing this term's registered course sections",
    )
    parser.add_argument(
        "--template", type=Path, default=DEFAULT_TEMPLATE,
        help="Simple Syllabus supplemental workbook to use as the format template",
    )
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    data = load_curriculum(args.data)
    outcome_descriptions = {
        outcome["number"]: outcome["full_description"] for outcome in data["outcomes"]
    }
    offerings, pilot_sections, faculty_by_course = read_registrations(
        args.registrations
    )
    rows = []
    warnings = []
    email_courses: dict[str, list[tuple[str, str]]] = defaultdict(list)
    no_email_courses = []
    if pilot_sections:
        warnings.append(
            (
                "Pilot class sections detected",
                f"{', '.join(pilot_sections)}. These are currently grouped by "
                "subject and course number; separate pilot outcome mappings are "
                "not represented yet.",
            )
        )
    for term, subject, course_number in offerings:
        course_id = f"{subject}-{course_number}"
        descriptions, warning = outcome_text(
            course_id, data["courses"], outcome_descriptions
        )
        rows.append((term, subject, course_number, descriptions))
        if warning:
            warnings.append((course_id, warning))
    for course_reference, faculty_emails in sorted(faculty_by_course.items()):
        match = COURSE_PATTERN.match(course_reference)
        if match is None:
            raise ValueError(f"Invalid course reference from registration CSV: {course_reference}")
        subject, course_number = match.groups()
        course_id = f"{subject}-{course_number}"
        _, warning = outcome_text(course_id, data["courses"], outcome_descriptions)
        if warning is None:
            continue
        if faculty_emails:
            for email_address in sorted(faculty_emails):
                email_courses[email_address].append((course_reference, warning))
        else:
            no_email_courses.append((course_reference, warning))

    workbook_path = args.output_dir / "Course Supplemental_2.xlsx"
    html_path = args.output_dir / "Course Supplemental_2 - check.html"
    html_path.parent.mkdir(parents=True, exist_ok=True)
    email_section = render_missing_emails_html(
        email_courses,
        no_email_courses,
        data["outcomes"],
        sorted({term for term, _, _ in offerings}),
    )
    html_path.write_text(
        render_outcome_html(rows, warnings, email_section), encoding="utf-8"
    )
    write_workbook(args.template, workbook_path, rows)

    print(f"Wrote {html_path}")
    print(f"Wrote {workbook_path} ({len(rows)} course/term rows)")
    for course_id, reason in warnings:
        print(f"WARNING: {course_id}: {reason}")


if __name__ == "__main__":
    main()
