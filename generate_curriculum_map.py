#!/usr/bin/env python3
"""Generate the combined searchable ABET curriculum map."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from curriculum_common import (
    DEFAULT_OUTPUT,
    add_common_arguments,
    document,
    esc,
    load_curriculum,
)


def assessment_counts(
    program_id: str,
    courses: dict[str, Any],
    outcomes: list[dict[str, Any]],
) -> dict[str, dict[str, int]]:
    counts = {
        year: {str(outcome["number"]): 0 for outcome in outcomes}
        for year in ("S1", "S2", "S3")
    }
    for course in courses.values():
        for entry in course.get("assessment_entries", []):
            if entry["program_id"] != program_id:
                continue
            for year, assessed_outcomes in entry.get("assessments", {}).items():
                for number in assessed_outcomes:
                    counts[year][str(number)] += 1
    return counts


def render_curriculum_maps(data: dict[str, Any]) -> str:
    outcomes = data["outcomes"]
    courses = data["courses"]
    programs = data["programs"]
    program_ids = list(programs)
    course_programs = {
        course_id: {
            program_id
            for program_id, program in programs.items()
            if course_id in program.get("map_courses", [])
        }
        for course_id in courses
    }
    required_courses_by_program = {
        program_id: {
            placement["course_id"]
            for placement in program["table_5_1"].get("courses", [])
            if placement.get("type") == "R"
        }
        for program_id, program in programs.items()
    }
    required_programs_by_course = {
        course_id: {
            program_id
            for program_id, required_courses in required_courses_by_program.items()
            if course_id in required_courses
        }
        for course_id in courses
    }
    course_order = sorted(
        {
            course_id
            for program in programs.values()
            for course_id in program.get("map_courses", [])
        },
        key=lambda course_id: (
            ("ENGR", "MENG", "CENG", "CIVL", "EENG").index(
                course_id.split("-", 1)[0]
            ),
            course_id,
        ),
    )
    assessment_counts_by_program = {
        program_id: assessment_counts(program_id, courses, outcomes)
        for program_id in program_ids
    }
    program_headers = "".join(
        f'<th scope="colgroup" colspan="{len(outcomes) + 1}" '
        f'class="{"program-start" if index else ""}" '
        f'data-program-header="{esc(program_id)}" '
        f'data-program-column="{esc(program_id)}">{esc(program["name"])}</th>'
        for index, (program_id, program) in enumerate(programs.items())
    )
    program_filters = "".join(
        f'<label title="{esc(program["name"])}">'
        f'<input class="program-filter" type="checkbox" '
        f'value="{esc(program_id)}" checked> {esc(program_id)}</label>'
        for program_id, program in programs.items()
    )
    outcome_headers = "".join(
        "".join(
            f'<th scope="col" class="{"program-start" if program_index > 0 and outcome_index == 0 else ""}" '
            f'data-program-column="{esc(program_id)}" '
            f'title="SO {esc(outcome["number"])}: '
            f'{esc(outcome["full_description"])}">SO {esc(outcome["number"])}<br>'
            f'<small>{esc(outcome["name"])}</small></th>'
            for outcome_index, outcome in enumerate(outcomes)
        )
        + f'<th scope="col" class="program-total-column" '
        f'data-program-column="{esc(program_id)}" title="Total assessments for this year">'
        "</th>"
        for program_index, program_id in enumerate(programs)
    )
    repeated_outcome_headers = "".join(
        "".join(
            f'<th scope="col" class="{"program-start" if program_index > 0 and outcome_index == 0 else ""}" '
            f'data-program-column="{esc(program_id)}" '
            f'title="SO {esc(outcome["number"])}: '
            f'{esc(outcome["full_description"])}">SO {esc(outcome["number"])}<br>'
            f'<small>{esc(outcome["name"])}</small></th>'
            for outcome_index, outcome in enumerate(outcomes)
        )
        + f'<th scope="col" class="program-total-column" '
        f'data-program-column="{esc(program_id)}">Year total</th>'
        for program_index, program_id in enumerate(programs)
    )
    outcome_descriptions = "".join(
        f'<li><strong>SO {esc(outcome["number"])}:</strong> '
        f'{esc(outcome["full_description"])}</li>'
        for outcome in outcomes
    )
    rows = []
    for course_id in course_order:
        course = courses[course_id]
        active_programs = course_programs[course_id]
        unresolved = course.get("outcomes") is None
        mapped = {str(number) for number in (course.get("outcomes") or [])}
        assessed_outcomes = {
            str(number)
            for entry in course.get("assessment_entries", [])
            for numbers in entry.get("assessments", {}).values()
            for number in numbers
        }
        searchable_outcomes = mapped | assessed_outcomes
        required_programs = required_programs_by_course[course_id]
        cells = []
        for program_index, (program_id, program) in enumerate(programs.items()):
            if program_id not in active_programs:
                cells.extend(
                    f'<td class="not-in-program{" program-start" if program_index > 0 and outcome_index == 0 else ""}" '
                    f'data-program-column="{esc(program_id)}"></td>'
                    for outcome_index, _ in enumerate(outcomes)
                )
                cells.append(
                    f'<td class="program-total-column" '
                    f'data-program-column="{esc(program_id)}"></td>'
                )
                continue
            if course_id in required_courses_by_program[program_id]:
                requirement_class = (
                    "required-multiple" if len(required_programs) > 1 else "required-only"
                )
            else:
                requirement_class = "not-required"
            assessments = {year: {} for year in ("S1", "S2", "S3")}
            for entry in course.get("assessment_entries", []):
                if entry["program_id"] != program_id:
                    continue
                for year, assessed_outcomes in entry.get("assessments", {}).items():
                    for number in assessed_outcomes:
                        key = str(number)
                        assessments[year][key] = assessments[year].get(key, 0) + 1
            for outcome in outcomes:
                outcome_key = str(outcome["number"])
                program_start_class = (
                    " program-start"
                    if program_index > 0 and outcome["number"] == outcomes[0]["number"]
                    else ""
                )
                markers = []
                for year in ("S1", "S2", "S3"):
                    count = assessments[year].get(outcome_key, 0)
                    if count:
                        markers.append(
                            f'<small class="assessment-marker">{year}'
                            f'{f" ({count})" if count > 1 else ""}</small>'
                        )
                marker_html = "".join(markers)
                if unresolved:
                    cells.append(
                        f'<td class="conflict {requirement_class}{program_start_class}" '
                        f'data-program-column="{esc(program_id)}" '
                        'aria-label="Mapping conflict; review needed">'
                        f'?{marker_html}</td>'
                    )
                elif marker_html:
                    cells.append(
                        f'<td class="{requirement_class}{program_start_class}" '
                        f'data-program-column="{esc(program_id)}" '
                        f'aria-label="Summative assessment">{marker_html}</td>'
                    )
                elif outcome_key in mapped:
                    cells.append(
                        f'<td class="mark {requirement_class}{program_start_class}" '
                        f'data-program-column="{esc(program_id)}" '
                        f'aria-label="Mapped">x{marker_html}</td>'
                    )
                else:
                    cells.append(
                        f'<td class="empty {requirement_class}{program_start_class}" '
                        f'data-program-column="{esc(program_id)}" '
                        'aria-label="Not mapped"></td>'
                    )
            cells.append(
                f'<td class="program-total-column" '
                f'data-program-column="{esc(program_id)}"></td>'
            )
        row_class = ' class="needs-review"' if unresolved else ""
        search_terms = [
            course_id,
            course.get("title", ""),
            " ".join(
                f"SO {outcome['number']} {outcome['name']}"
                for outcome in outcomes
                if str(outcome["number"]) in searchable_outcomes
            ),
            " ".join(
                year
                for entry in course.get("assessment_entries", [])
                for year in entry.get("assessments", {})
            ),
            "needs review" if unresolved else "",
        ]
        rows.append(
            f"<tr{row_class} data-programs=\"{esc(' '.join(sorted(active_programs)))}\" "
            f'data-search="{esc(" ".join(search_terms)).lower()}">'
            f'<th scope="row" class="course-column">'
            f'{esc("" if course_id.startswith("group:") else course_id)} '
            f'{esc(course.get("title", ""))}</th>'
            f'{"".join(cells)}</tr>'
        )
    rows.append(
        '<tr class="repeat-header-row">'
        '<th scope="row" class="course-column"></th>'
        f'{repeated_outcome_headers}</tr>'
    )
    summary_rows = []
    summary_labels = {
        "S1": "Total Assessments in Year 1 (S1)",
        "S2": "Total Assessments in Year 2 (S2)",
        "S3": "Total Assessments in Year 3 (S3)",
    }
    for year in ("S1", "S2", "S3", "Total Summative"):
        cells = []
        for program_index, (program_id, program) in enumerate(programs.items()):
            counts = assessment_counts_by_program[program_id]
            year_total = 0
            for outcome in outcomes:
                outcome_key = str(outcome["number"])
                if year == "Total Summative":
                    value = sum(
                        counts[stage][outcome_key] for stage in ("S1", "S2", "S3")
                    )
                else:
                    value = counts[year][outcome_key]
                year_total += value
                cells.append(
                    f'<td class="{"program-start" if program_index > 0 and outcome["number"] == outcomes[0]["number"] else ""}" '
                    f'data-program-column="{esc(program_id)}">{value}</td>'
                )
            if year == "Total Summative":
                year_total = sum(
                    sum(counts[stage].values()) for stage in ("S1", "S2", "S3")
                )
            cells.append(
                f'<td class="program-total-column" '
                f'data-program-column="{esc(program_id)}">{year_total}</td>'
            )
        summary_rows.append(
            f'<tr class="assessment-summary-row"><th scope="row" '
            f'class="course-column">{esc(summary_labels.get(year, year))}</th>'
            f'{"".join(cells)}</tr>'
        )
    body = f"""<main>
  <h1>ABET Student Outcome Curriculum Maps</h1>
  <p class="subtitle">Programs are shown side by side; each course appears once. Search by course or outcome name, and choose which programs to display.</p>
  <div class="search-controls">
    <div class="search">
      <label for="course-filter">Filter Curriculum Maps</label><br>
      <input id="course-filter" type="search" placeholder="Course code, course name, or outcome">
    </div>
    <fieldset class="program-filters">
      <legend>Programs shown</legend>
      {program_filters}
    </fieldset>
  </div>
  <h2>ABET Student Outcomes</h2>
  <ul class="outcome-descriptions">{outcome_descriptions}</ul>
  <p class="year-cycle"><strong>Year:</strong> 1 (2021-2022) (2024-2025), 2 (2022-2023) (2025-2026), 3 (2023-2024) (2026-2027)</p>
  <p id="empty-state" hidden>No matching courses.</p>
  <div class="table-scroll"><table class="matrix">
    <thead>
      <tr><th class="course-column" scope="col" rowspan="2">Course</th>{program_headers}</tr>
      <tr>{outcome_headers}</tr>
    </thead>
    <tbody>{''.join(rows)}</tbody>
    <tfoot>{''.join(summary_rows)}</tfoot>
  </table></div>
  <p class="source-note">An x indicates the course is mapped to that student outcome. S1, S2, and S3 mark program-specific summative assessment years. Assessment summary rows are calculated from the course entries below each program's outcome columns.</p>
</main>
<script>
  const filter = document.getElementById("course-filter");
  const rows = [...document.querySelectorAll(".matrix tbody tr[data-search]")];
  const programColumns = [...document.querySelectorAll("[data-program-column]")];
  const programFilters = [...document.querySelectorAll(".program-filter")];
  const emptyState = document.getElementById("empty-state");
  const applyFilters = () => {{
    const query = filter.value.trim().toLocaleLowerCase();
    const selectedPrograms = programFilters
      .filter(programFilter => programFilter.checked)
      .map(programFilter => programFilter.value);
    for (const column of programColumns) {{
      column.hidden = !selectedPrograms.includes(column.dataset.programColumn);
    }}
    let visible = 0;
    for (const row of rows) {{
      const belongsToProgram = selectedPrograms.some(
        program => row.dataset.programs.split(" ").includes(program)
      );
      row.hidden = !belongsToProgram || !row.dataset.search.includes(query);
      if (!row.hidden) visible += 1;
    }}
    emptyState.hidden = visible !== 0;
  }};
  filter.addEventListener("input", applyFilters);
  for (const programFilter of programFilters) {{
    programFilter.addEventListener("change", applyFilters);
  }}
  applyFilters();
</script>"""
    return document("ABET Student Outcome Curriculum Maps", body)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_common_arguments(parser)
    args = parser.parse_args()
    data = load_curriculum(args.data)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    output = args.output_dir / "curriculum_maps.html"
    output.write_text(render_curriculum_maps(data), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
