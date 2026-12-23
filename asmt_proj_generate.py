#!/usr/bin/env python3
"""Generate an HTML report and SQL inserts for missing assessment projects."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import re
import sys
from pathlib import Path
from typing import Any

from curriculum_common import DEFAULT_DATA, DEFAULT_OUTPUT, document, esc, load_curriculum


DEFAULT_DATABASE = Path.home() / "scratch" / "engineering student database LOCAL.accdb"
ASSESSMENT_CYCLE = ("S3", "S1", "S2")
ASSESSMENT_CYCLE_START_YEAR = 2026
PROJECT_COLUMNS = (
    "[Asmt Project], [Class], [Term], [SO], [PI], [Artifact Type], "
    "[Description], [Owner], [Finding], [Status], [Asmt Type], "
    "[ME_Purge], [EE_Purge]"
)


@dataclass(frozen=True)
class AssessmentProject:
    course_id: str
    class_code: str
    outcome: int
    owner: str
    instructor_emails: str
    me_purge: bool
    ee_purge: bool
    project_id: str = ""


def parse_term_code(value: str) -> str:
    if not re.fullmatch(r"[1-9][0-9](?:08|01)", value):
        raise argparse.ArgumentTypeError(
            "term code must be four digits ending in 08 or 01 (for example, 2608)"
        )
    return value


def assessment_year_for_term(term_code: str) -> str:
    term_year = 2000 + int(term_code[:2])
    fall_start_year = term_year - int(term_code.endswith("01"))
    cycle_index = (fall_start_year - ASSESSMENT_CYCLE_START_YEAR) % len(
        ASSESSMENT_CYCLE
    )
    return ASSESSMENT_CYCLE[cycle_index]


def course_class_code(course_id: str) -> str:
    return course_id.replace("-", "")


def class_key(value: Any) -> str:
    return re.sub(r"[\s-]", "", str(value or "")).upper()


def course_for_section(section: str, course_ids: list[str]) -> str | None:
    normalized = section.strip().upper()
    for course_id in sorted(course_ids, key=len, reverse=True):
        candidate = course_id.upper()
        if normalized == candidate or normalized.startswith(candidate + "-"):
            return course_id
    return None


def program_has_assessment(course: dict[str, Any], program_id: str) -> bool:
    return any(
        entry.get("program_id") == program_id
        and any(entry.get("assessments", {}).get(year, []) for year in ("S1", "S2", "S3"))
        for entry in course.get("assessment_entries", [])
    )


def build_assessment_projects(
    data: dict[str, Any],
    offered_courses: set[str],
    assessment_year: str,
    instructor_emails_by_course: dict[str, set[str]] | None = None,
) -> list[AssessmentProject]:
    if assessment_year not in ("S1", "S2", "S3"):
        raise ValueError(f"invalid assessment year: {assessment_year}")
    instructor_emails_by_course = instructor_emails_by_course or {}
    projects: list[AssessmentProject] = []

    for course_id, course in data["courses"].items():
        if course_id not in offered_courses:
            continue

        counts_by_program_outcome: Counter[tuple[str, int]] = Counter()
        for entry in course.get("assessment_entries", []):
            for outcome in entry.get("assessments", {}).get(assessment_year, []):
                counts_by_program_outcome[(entry["program_id"], int(outcome))] += 1

        outcome_counts: Counter[int] = Counter()
        program_counts: dict[int, Counter[str]] = defaultdict(Counter)
        for (program_id, outcome), count in counts_by_program_outcome.items():
            program_counts[outcome][program_id] = count
        for outcome, counts in program_counts.items():
            outcome_counts[outcome] = max(counts.values(), default=0)
        if not outcome_counts:
            continue

        selected_outcomes = [
            outcome
            for outcome, count in sorted(outcome_counts.items())
            for _ in range(1 if count == 2 else count)
        ]

        emails = sorted(instructor_emails_by_course.get(course_id, set()))
        owner = ", ".join(sorted({email.partition("@")[0] for email in emails if email}))
        for outcome in selected_outcomes:
            projects.append(
                AssessmentProject(
                    course_id=course_id,
                    class_code=course_class_code(course_id),
                    outcome=outcome,
                    owner=owner,
                    instructor_emails=", ".join(emails),
                    me_purge=not program_has_assessment(course, "MENG"),
                    ee_purge=not program_has_assessment(course, "EEEG"),
                )
            )

    return sorted(projects, key=lambda project: (project.course_id, project.outcome))


def missing_projects(
    expected: list[AssessmentProject], existing: list[dict[str, Any]]
) -> list[AssessmentProject]:
    existing_counts: Counter[tuple[str, int]] = Counter()
    for row in existing:
        class_value = class_key(row.get("Class"))
        try:
            outcome = int(row.get("SO"))
        except (TypeError, ValueError):
            continue
        if class_value:
            existing_counts[(class_value, outcome)] += 1

    missing: list[AssessmentProject] = []
    for project in expected:
        key = (class_key(project.class_code), project.outcome)
        if existing_counts[key]:
            existing_counts[key] -= 1
        else:
            missing.append(project)
    return missing


def assign_project_ids(
    projects: list[AssessmentProject], term_code: str, existing_ids: list[Any]
) -> list[AssessmentProject]:
    year_prefix = f"20{term_code[:2]}"
    sequence_numbers = [
        int(match.group(1))
        for project_id in existing_ids
        if (match := re.fullmatch(rf"{year_prefix}([0-9]+)", str(project_id or "").strip()))
    ]
    next_sequence = max(sequence_numbers, default=0) + 1
    assigned = []
    for project in projects:
        project_id = f"{year_prefix}{next_sequence:02d}"
        if len(project_id) > 7:
            raise ValueError(f"too many assessment projects for ID prefix {year_prefix}")
        assigned.append(AssessmentProject(**{**project.__dict__, "project_id": project_id}))
        next_sequence += 1
    return assigned


def sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def insert_statement(project: AssessmentProject, term_code: str) -> str:
    values = (
        sql_literal(project.project_id),
        sql_literal(project.class_code),
        sql_literal(term_code),
        sql_literal(str(project.outcome)),
        "''",
        "''",
        "''",
        sql_literal(project.owner),
        "''",
        sql_literal("Auto-created"),
        "''",
        "True" if project.me_purge else "False",
        "True" if project.ee_purge else "False",
    )
    return (
        f"INSERT INTO [Asmt Projects] ({PROJECT_COLUMNS}) "
        f"VALUES ({', '.join(values)});"
    )


def insert_commands(projects: list[AssessmentProject], term_code: str) -> str:
    if not projects:
        return "-- No projects need to be created for this term."

    return "\n".join(insert_statement(project, term_code) for project in projects)


def read_access_database(
    database_path: Path, term_code: str, course_ids: list[str]
) -> tuple[set[str], list[dict[str, Any]], dict[str, set[str]], list[Any]]:
    if not database_path.is_file():
        raise FileNotFoundError(f"Access database not found: {database_path}")
    try:
        import pyodbc
    except ImportError as error:
        raise RuntimeError(
            "pyodbc is required; install it with 'python -m pip install pyodbc'"
        ) from error

    drivers = pyodbc.drivers()
    access_driver = next(
        (
            driver
            for driver in drivers
            if "access driver" in driver.lower() and "accdb" in driver.lower()
        ),
        None,
    )
    if not access_driver:
        raise RuntimeError(
            "Microsoft Access ODBC driver for .accdb files was not found. "
            "Install the Microsoft Access Database Engine matching Python's bitness."
        )

    resolved_path = database_path.resolve()
    connection_string = f"DRIVER={{{access_driver}}};DBQ={resolved_path};ReadOnly=1;"
    try:
        connection = pyodbc.connect(connection_string, autocommit=True)
    except pyodbc.Error as error:
        raise RuntimeError(f"Could not open Access database: {error}") from error

    def fetch_dicts(cursor: Any, query: str, parameters: tuple[Any, ...]) -> list[dict[str, Any]]:
        cursor.execute(query, parameters)
        names = [column[0] for column in cursor.description]
        return [dict(zip(names, row)) for row in cursor.fetchall()]

    try:
        cursor = connection.cursor()
        enrollment_rows = fetch_dicts(
            cursor,
            "SELECT [Course and Section] FROM [Enrollments] WHERE [Enrollment Term] = ?",
            (int(term_code),),
        )
        offered_courses = {
            course_id
            for row in enrollment_rows
            if row.get("Course and Section")
            and (
                course_id := course_for_section(str(row["Course and Section"]), course_ids)
            )
        }
        existing_projects = fetch_dicts(
            cursor,
            "SELECT [Asmt Project], [Class], [Term], [SO], [Owner], "
            "[Artifact Type], [Status] FROM [Asmt Projects] WHERE [Term] = ? "
            "ORDER BY [Class], [SO], [Asmt Project]",
            (term_code,),
        )
        instructor_rows = fetch_dicts(
            cursor,
            "SELECT [Person Preferred Email Address], "
            "[Enrolled Course Section Name - B14] FROM [Course Times_FA26] "
            "WHERE [Section Term] = ?",
            (int(term_code),),
        )
        instructor_emails: dict[str, set[str]] = defaultdict(set)
        for row in instructor_rows:
            email = str(row.get("Person Preferred Email Address") or "").strip()
            section = str(row.get("Enrolled Course Section Name - B14") or "").strip()
            course_id = course_for_section(section, course_ids)
            if email and course_id:
                instructor_emails[course_id].add(email)
        id_rows = fetch_dicts(
            cursor,
            "SELECT [Asmt Project] FROM [Asmt Projects] WHERE [Asmt Project] IS NOT NULL",
            (),
        )
        project_ids = [row.get("Asmt Project") for row in id_rows]
        cursor.close()
    except pyodbc.Error as error:
        raise RuntimeError(f"Could not read required Access database tables: {error}") from error
    finally:
        connection.close()

    return offered_courses, existing_projects, instructor_emails, project_ids


def html_table(headers: tuple[str, ...], rows: list[tuple[Any, ...]]) -> str:
    head = "".join(f"<th>{esc(header)}</th>" for header in headers)
    body = (
        "".join(f"<td>{esc('' if value is None else value)}</td>" for value in row)
        for row in rows
    )
    rendered_rows = "".join(f"<tr>{cells}</tr>" for cells in body)
    if not rendered_rows:
        rendered_rows = f'<tr><td colspan="{len(headers)}">None</td></tr>'
    return (
        '<div class="table-scroll"><table><thead><tr>'
        f"{head}</tr></thead><tbody>{rendered_rows}</tbody></table></div>"
    )


def render_report(
    term_code: str,
    assessment_year: str,
    offered_courses: set[str],
    existing_projects: list[dict[str, Any]],
    missing: list[AssessmentProject],
) -> str:
    season = "Fall" if term_code.endswith("08") else "Spring"
    existing_rows = [
        (
            row.get("Asmt Project", ""),
            row.get("Class", ""),
            row.get("SO", ""),
            row.get("Owner", ""),
            row.get("Artifact Type", ""),
            row.get("Status", ""),
        )
        for row in existing_projects
    ]
    missing_rows = [
        (
            project.project_id,
            project.class_code,
            f"SO{project.outcome}",
            project.owner,
            project.instructor_emails,
            project.me_purge,
            project.ee_purge,
        )
        for project in missing
    ]
    sql_commands = insert_commands(missing, term_code)

    body = f"""<main>
  <h1>Assessment project report: {esc(term_code)} ({esc(assessment_year)})</h1>
  <p class="subtitle">{season} term · {len(offered_courses)} curriculum course(s) offered ·
    {len(existing_projects)} existing project(s) · {len(missing)} project(s) to create</p>
  <p class="source-note">Only courses listed in Enrollments for term {esc(term_code)} are considered.
    Distinct {esc(assessment_year)} outcomes are separate projects and may all be created in one term. If the same
    course/outcome has two {esc(assessment_year)} entries, one project is expected in each term, so one is listed here.
    The instructor email is shown for reference; Owner uses the part before @.</p>
  <h2>Existing projects in the database</h2>
  {html_table(("Project ID", "Class", "SO", "Owner", "Artifact type", "Status"), existing_rows)}
  <h2>Projects to create</h2>
  {html_table(("Project ID", "Class", "SO", "Owner", "Instructor email", "ME_Purge", "EE_Purge"), missing_rows)}
  <h2>SQL insert statements</h2>
  <pre><code>{esc(sql_commands)}</code></pre>
  <p class="source-note">Enter and run each INSERT statement separately in Access SQL View.</p>
</main>"""
    return document(f"Assessment project report {term_code}", body)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("term_code", type=parse_term_code, help="four-digit term ending in 08 or 01")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA, help="Path to curriculum JSON")
    parser.add_argument("--database", type=Path, default=DEFAULT_DATABASE, help="Path to local .accdb database")
    parser.add_argument(
        "--assessment-year",
        choices=("S1", "S2", "S3"),
        help="Override the assessment cycle inferred from the term code",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT / "asmt_proj_generate.html",
        help="Path for the HTML report",
    )
    args = parser.parse_args(argv)

    try:
        data = load_curriculum(args.data)
        assessment_year = args.assessment_year or assessment_year_for_term(args.term_code)
        course_ids = list(data["courses"])
        (
            offered_courses,
            existing_projects,
            instructor_emails,
            existing_ids,
        ) = read_access_database(args.database, args.term_code, course_ids)
        expected = build_assessment_projects(
            data, offered_courses, assessment_year, instructor_emails
        )
        missing = assign_project_ids(
            missing_projects(expected, existing_projects), args.term_code, existing_ids
        )
        report = render_report(
            args.term_code,
            assessment_year,
            offered_courses,
            existing_projects,
            missing,
        )
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
    except (OSError, RuntimeError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"Generated {args.output} ({len(missing)} project(s) to create).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
