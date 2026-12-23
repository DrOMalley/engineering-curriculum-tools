import argparse
import unittest

from asmt_proj_generate import (
    AssessmentProject,
    assign_project_ids,
    assessment_year_for_term,
    build_assessment_projects,
    html_table,
    insert_commands,
    insert_statement,
    missing_projects,
    parse_term_code,
    render_report,
)


def course(*assessment_entries):
    return {"assessment_entries": list(assessment_entries)}


def entry(program_id, outcomes, year="S3"):
    return {"program_id": program_id, "assessments": {year: outcomes}}


class AssessmentProjectGeneratorTests(unittest.TestCase):
    def test_term_code_must_end_in_fall_or_spring(self):
        self.assertEqual(parse_term_code("2608"), "2608")
        self.assertEqual(parse_term_code("2701"), "2701")
        for invalid in ("2600", "2702", "108", "0008", " 2608", "２６０８"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(argparse.ArgumentTypeError):
                    parse_term_code(invalid)

    def test_assessment_cycle_rotates_by_fall_academic_year(self):
        self.assertEqual(assessment_year_for_term("2608"), "S3")
        self.assertEqual(assessment_year_for_term("2701"), "S3")
        self.assertEqual(assessment_year_for_term("2708"), "S1")
        self.assertEqual(assessment_year_for_term("2801"), "S1")
        self.assertEqual(assessment_year_for_term("2808"), "S2")

    def test_selected_assessment_year_is_used(self):
        data = {
            "courses": {
                "MENG-4600": {
                    "assessment_entries": [
                        entry("MENG", [2], "S1"),
                        entry("MENG", [5], "S3"),
                    ]
                }
            }
        }

        projects = build_assessment_projects(data, {"MENG-4600"}, "S1")

        self.assertEqual([project.outcome for project in projects], [2])

    def test_distinct_outcomes_can_be_created_together(self):
        data = {
            "courses": {
                "MENG-4600": course(entry("MENG", [2, 5, 7])),
            }
        }

        projects = build_assessment_projects(data, {"MENG-4600"}, "S3")

        self.assertEqual(
            [(project.class_code, project.outcome) for project in projects],
            [("MENG4600", 2), ("MENG4600", 5), ("MENG4600", 7)],
        )

    def test_duplicate_shared_s3_entries_require_one_project_per_term(self):
        data = {
            "courses": {
                "ENGR-3150": course(
                    entry("MENG", [6, 6]),
                    entry("EEEG", [6, 6]),
                )
            }
        }

        projects = build_assessment_projects(data, {"ENGR-3150"}, "S3")

        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0].outcome, 6)

    def test_only_offered_courses_are_selected_and_purge_flags_follow_programs(self):
        data = {
            "courses": {
                "CIVL-3020": course(entry("CVEG", [3, 5])),
                "MENG-4600": course(entry("MENG", [2])),
                "EENG-3140": course(entry("EEEG", [6])),
                "CENG-4810": course(entry("CHEG", [1])),
            }
        }

        projects = build_assessment_projects(
            data,
            {"CIVL-3020", "MENG-4600", "EENG-3140"},
            "S3",
            {
                "CIVL-3020": {"snewbolds@benedictine.edu"},
                "MENG-4600": {"eledoux@benedictine.edu"},
            },
        )
        by_course = {}
        for project in projects:
            by_course.setdefault(project.course_id, []).append(project)

        self.assertNotIn("CENG-4810", by_course)
        self.assertEqual([p.outcome for p in by_course["CIVL-3020"]], [3, 5])
        self.assertTrue(by_course["CIVL-3020"][0].me_purge)
        self.assertTrue(by_course["CIVL-3020"][0].ee_purge)
        self.assertFalse(by_course["MENG-4600"][0].me_purge)
        self.assertTrue(by_course["MENG-4600"][0].ee_purge)
        self.assertEqual(by_course["MENG-4600"][0].owner, "eledoux")
        self.assertFalse(by_course["EENG-3140"][0].ee_purge)

    def test_existing_project_satisfies_one_matching_required_project(self):
        target = AssessmentProject(
            course_id="MENG-4600",
            class_code="MENG4600",
            outcome=2,
            owner="eledoux",
            instructor_emails="eledoux@benedictine.edu",
            me_purge=False,
            ee_purge=True,
        )

        missing = missing_projects(
            [target, target],
            [{"Class": "MENG-4600", "SO": "2"}],
        )

        self.assertEqual(len(missing), 1)

    def test_project_ids_follow_the_calendar_year_prefix(self):
        projects = [
            AssessmentProject("MENG-4600", "MENG4600", 2, "", "", False, True)
        ]

        fall_ids = assign_project_ids(projects, "2608", ["202622"])
        spring_ids = assign_project_ids(projects, "2701", ["202622"])

        self.assertEqual(fall_ids[0].project_id, "202623")
        self.assertEqual(spring_ids[0].project_id, "202701")

    def test_insert_statement_includes_owner_status_and_purge_flags(self):
        project = AssessmentProject(
            "MENG-4600",
            "MENG4600",
            2,
            "o'neil",
            "o'neil@benedictine.edu",
            False,
            True,
            "202623",
        )

        statement = insert_statement(project, "2608")

        self.assertEqual(statement.count("INSERT INTO"), 1)
        self.assertIn("'o''neil'", statement)
        self.assertIn("'Auto-created'", statement)
        self.assertIn("'202623'", statement)
        self.assertIn(", False, True);", statement)

    def test_statements_are_separate_and_report_says_run_one_at_a_time(self):
        project = AssessmentProject("MENG-4600", "MENG4600", 2, "", "", False, True)
        commands = insert_commands([project, project], "2608")

        self.assertEqual(commands.count("INSERT INTO"), 2)
        self.assertNotIn("UNION ALL", commands)
        report = render_report("2608", "S3", {"MENG-4600"}, [], [project])
        self.assertIn("run each INSERT statement separately", report)

    def test_report_tables_render_database_nulls_as_blank(self):
        table = html_table(("Owner",), [(None,)])

        self.assertIn("<td></td>", table)
        self.assertNotIn("<td>None</td>", table)


if __name__ == "__main__":
    unittest.main()
