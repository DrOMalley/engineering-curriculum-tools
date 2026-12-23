# Curriculum map tools

This project reads curriculum data from `curriculum-data/curriculum.json` and generates
HTML curriculum maps and program-specific Table 5-1 documents. The JSON uses
shared course records, so each course is defined once and referenced by
programs.

## Data model

The current schema version is 14. Its top-level collections are:

- `outcomes`: Student outcome number, short name, and full ABET description.
- `courses`: A catalog keyed by course code. A course record includes its
  department, title, outcome numbers, enrollment summaries, credits,
  program-specific assessment entries, and Table 5-1 attributes.
- `programs`: A catalog keyed by program code: `MENG`, `EEEG`, `CVEG`, and
  `CHEG`. Each program lists its curriculum-map courses and Table 5-1
  placements.

Each course's `outcomes` list contains all mapped outcomes, including outcomes
that are assessed. In the curriculum map, an assessed outcome displays its
program-specific S1/S2/S3 marker(s) instead of `x`; a mapped outcome without
an assessment displays `x`. Repeated entries for the same program, course,
outcome, and year are shown as a marker with a count, such as `S2 (2)`.

`section_enrollments` stores one maximum enrollment value per course and term.
The Table 5-1 generator displays the latest two terms available for a course
and the largest enrollment from those terms. Table 5-1 credits and totals use
the course's `credits` and `tbl5-1_credit_category`; totals are calculated
during generation. `tbl5-1_significant_design` records whether a course has
significant design.

### Runnable demo

`examples/demo-curriculum.json` is a self-contained synthetic dataset with
fictional courses in Mechanical and Civil Engineering. It uses the real seven
ABET student outcome descriptions but contains no program curriculum data.
The dataset follows the current schema and can be used without the private
curriculum-data checkout:

```powershell
python generate_curriculum_map.py --data examples/demo-curriculum.json --output-dir generated/demo
python generate_table5-1.py --data examples/demo-curriculum.json --output-dir generated/demo
```

The demo includes a shared engineering course, program-specific courses,
assessment entries, enrollments, and Table 5-1 placements. Generated demo
files are written to `generated/demo/`.

## Generate curriculum map and Table 5-1

The generators require Python 3 and use only the standard library:

```powershell
python generate_curriculum_map.py
python generate_table5-1.py
```

Both scripts accept `--data` to select a JSON file and `--output-dir` to select
an output directory. By default, they read `curriculum-data/curriculum.json` and write to
`generated/`.

- `curriculum_maps.html` shows all programs side by side with one row per
  course. The filter searches courses and outcomes; checked program controls
  show or hide program columns. The footer summarizes assessments by outcome
  and year, with an additional annual total for each program.
- `table_5_1_<program>.html` creates one semantic HTML table per program.
  Open a file in a browser, select and copy its table, and paste it into Word.
  Course credits, categories, and placements determine the calculated totals.

## Assessment project report

`asmt_proj_generate.py` compares the assessment-cycle entries in the curriculum
with the courses offered in a requested term, then writes an HTML report
containing the existing projects, missing projects, and SQL insert statements. It reads
the Access database without modifying it. The script requires `pyodbc` and a
Microsoft Access ODBC driver compatible with the installed Python version:

```powershell
python -m pip install pyodbc
python asmt_proj_generate.py 2608
```

The assessment cycle is inferred from the academic year: Fall 2026/Spring 2027
is S3, Fall 2027/Spring 2028 is S1, and Fall 2028/Spring 2029 is S2; the cycle
then repeats. Use `--assessment-year S1`, `S2`, or `S3` to override the inferred
cycle.

The term code must be four digits and end in `08` (fall) or `01` (spring). The
default database is `~/scratch/engineering student database LOCAL.accdb`;
`--database`, `--data`, and `--output` can override the database, curriculum
JSON, and report path. The default report is
`generated/asmt_proj_generate.html`. Only courses listed in `[Enrollments]` for
the requested term are considered. Separate outcomes in the selected
assessment cycle remain separate projects, including multiple outcomes in one
course and term. When the same course/outcome has two entries in that cycle,
one project is expected per term. Instructor
emails from `[Course Times_FA26]` are included for reference; the database
`Owner` field uses the email part before `@`. Review the generated SQL and
project IDs before running them. Each generated `INSERT` statement must be
entered and run separately in Access SQL View.

## Simple Syllabus outcome import

`simple_syllabus_abet_outcomes.py` creates an import workbook and HTML review
from a registration CSV. It uses `openpyxl`:

```powershell
python -m pip install openpyxl
python simple_syllabus_abet_outcomes.py
```

The script writes `Course Supplemental_2.xlsx` and an HTML review in the
output directory. The review includes outcome information and warnings for
registered courses that are missing from the catalog or do not have resolved
outcomes. It also groups prepared email drafts by instructor email address for
review.

The script accepts `--registrations`, `--data`, `--template`, and
`--output-dir` to choose the registration CSV, curriculum JSON, workbook
template, and output directory.
