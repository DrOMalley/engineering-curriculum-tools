#!/usr/bin/env python3
"""Generate one Word-friendly Table 5-1 HTML file per program."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from curriculum_common import (
    add_common_arguments,
    document,
    esc,
    latest_offerings,
    load_curriculum,
    term_label,
)

TABLE_5_1_CREDIT_CATEGORIES = (
    "math_basic_sciences",
    "engineering_topics",
    "general_education",
)


def calculate_totals(
    placements: list[dict[str, Any]],
    courses: dict[str, Any],
) -> dict[str, int]:
    totals = {category: 0 for category in TABLE_5_1_CREDIT_CATEGORIES}
    for placement in placements:
        course = courses[placement["course_id"]]
        category = course.get("tbl5-1_credit_category")
        credits = course.get("credits")
        if category is None:
            if credits not in (None, 0):
                raise ValueError(
                    f"{placement['course_id']} has credits but no Table 5-1 category"
                )
            continue
        if credits is not None:
            totals[category] += credits
    totals["overall_credit_hours"] = sum(totals.values())
    return totals


def render_table_5_1(program: dict[str, Any], courses: dict[str, Any]) -> str:
    table = program["table_5_1"]
    headings = [
        "Semester",
        "Course (Department, Number, Title)",
        "Type",
        "Math &amp; Basic Sciences<br>(credits)",
        "Engineering Topics<br>(credits)",
        "Significant Design",
        "General Education<br>(credits)",
        "Last two terms offered",
        "Maximum section enrollment<br>in those terms",
    ]
    header_html = "".join(f"<th scope=\"col\">{heading}</th>" for heading in headings)
    rows = []
    previous_semester = None
    for placement in table.get("courses", []):
        course_id = placement["course_id"]
        course = courses[course_id]
        semester = placement.get("semester", "")
        row_class = (
            ' class="semester-start"'
            if semester is not None
            and previous_semester is not None
            and semester != previous_semester
            else ""
        )
        if semester is not None:
            previous_semester = semester
        course_code = "" if course_id.startswith("group:") else course_id
        course_parts = [course.get("department", ""), course_code, course.get("title", "")]
        course_label = ", ".join(part for part in course_parts if part)
        terms, max_enrollment = latest_offerings(course)
        term_display = ", ".join(term_label(term) for term in terms) or "-"
        max_display = str(max_enrollment) if max_enrollment is not None else "-"
        semester_display = str(semester) if semester is not None else "-"
        category = course.get("tbl5-1_credit_category")
        credits = course.get("credits")
        design = course.get("tbl5-1_significant_design")
        design_display = "?" if design is None and course.get(
            "tbl5-1_significant_design_conflicts"
        ) else ("x" if design else "")
        values = [
            semester_display,
            esc(course_label),
            esc(placement.get("type", "")),
            esc(credits if category == "math_basic_sciences" and credits is not None else ""),
            esc(credits if category == "engineering_topics" and credits is not None else ""),
            design_display,
            esc(credits if category == "general_education" and credits is not None else ""),
            esc(term_display),
            esc(max_display),
        ]
        cells = "".join(
            f'<td class="{"numeric" if index in (0, 2, 3, 4, 5, 6, 8) else ""}'
            f'{" design-conflict" if index == 5 and design_display == "?" else ""}">{value}</td>'
            for index, value in enumerate(values)
        )
        rows.append(f"<tr{row_class}>{cells}</tr>")

    totals = calculate_totals(table.get("courses", []), courses)
    total_cells = [
        '<td colspan="3">Totals</td>',
        f'<td class="numeric">{esc(totals.get("math_basic_sciences", ""))}</td>',
        f'<td class="numeric">{esc(totals.get("engineering_topics", ""))}</td>',
        '<td></td>',
        f'<td class="numeric">{esc(totals.get("general_education", ""))}</td>',
        '<td colspan="2"></td>',
    ]
    overall = esc(totals.get("overall_credit_hours", ""))
    footnotes = "".join(f"<li>{esc(note)}</li>" for note in table.get("footnotes", []))
    missing_count = sum(
        not courses[placement["course_id"]].get("section_enrollments")
        for placement in table.get("courses", [])
    )
    missing_semester_count = sum(
        placement.get("semester") is None for placement in table.get("courses", [])
    )
    design_conflict_ids = [
        placement["course_id"]
        for placement in table.get("courses", [])
        if courses[placement["course_id"]].get("tbl5-1_significant_design") is None
        and courses[placement["course_id"]].get("tbl5-1_significant_design_conflicts")
    ]
    missing_note = (
        f"<p class=\"source-note\">- means no matching course record was found in the "
        f"source enrollment data. This applies to {missing_count} course row(s).</p>"
        if missing_count
        else ""
    )
    semester_note = (
        f"<p class=\"source-note\">- in the Semester column means no semester number "
        f"was present in the source workbook ({missing_semester_count} course row(s)).</p>"
        if missing_semester_count
        else ""
    )
    design_note = (
        "<p class=\"source-note\">? means the source programs disagree about significant "
        f"design for: {', '.join(esc(course_id) for course_id in design_conflict_ids)}. "
        "Review the master course record before treating these flags as settled.</p>"
        if design_conflict_ids
        else ""
    )
    body = f"""<main>
  <h1>Table 5-1: {esc(program['name'])}</h1>
  <p class="subtitle">{esc(program.get('degree', ''))}</p>
  <table class="table-5-1">
    <thead><tr>{header_html}</tr></thead>
    <tbody>{''.join(rows)}</tbody>
    <tfoot>
      <tr>{''.join(total_cells)}</tr>
      <tr><td colspan="3">Overall total credit hours for completion of the program</td>
          <td colspan="6" class="numeric">{overall}</td></tr>
    </tfoot>
  </table>
  {missing_note}
  {semester_note}
  {design_note}
  {f'<h2>Notes</h2><ol class="footnotes">{footnotes}</ol>' if footnotes else ''}
  <p class="source-note">Open this HTML file in a browser, select the table, and copy it into Word to retain the table layout. Enrollment terms and maxima are derived from the shared course records.</p>
</main>"""
    return document(f"Table 5-1: {program['name']}", body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    args = parser.parse_args()
    data = load_curriculum(args.data)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    for program_id, program in data["programs"].items():
        output = args.output_dir / f"table_5_1_{program_id.lower()}.html"
        output.write_text(render_table_5_1(program, data["courses"]), encoding="utf-8")
        print(output)


if __name__ == "__main__":
    main()
