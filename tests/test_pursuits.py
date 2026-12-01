"""Semantic checks of title references, readiness and completion evidence."""

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    "pursuits", Path(__file__).parents[1] / "tools" / "pursuits.py"
)
pursuits = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pursuits)


class PursuitsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.vault = Path(self.temp.name)
        self.directory = self.vault / "tickets"
        self.directory.mkdir(parents=True)

    def ticket(
        self, title="Example", status="open", extra="", body="## Description\nA result."
    ):
        path = self.directory / f"{title}.md"
        path.write_text(f"---\nstatus: {status}\nexecutor: host\n{extra}---\n{body}\n")
        return path

    def test_minimal_description_is_valid(self):
        self.ticket()
        self.assertEqual(len(pursuits.load(self.vault)), 1)

    def test_invalid_ticket_is_skipped_not_fatal(self):
        self.ticket("Good")
        (self.directory / "Bad.md").write_text("## Description\nNo frontmatter.\n")
        self.ticket("Orphan", extra="parent: '[[Bad]]'\n")
        tickets, problems = pursuits.collect(self.vault)
        self.assertEqual(list(tickets), ["Good"])
        self.assertEqual(len(problems), 2)
        self.assertTrue(any("missing frontmatter" in item for item in problems))

    def test_open_project_does_not_deadlock_child(self):
        self.ticket("Project")
        self.ticket("Task", extra="parent: '[[Project]]'\n")
        tree = pursuits.load(self.vault)
        self.assertTrue(pursuits.ready(tree["Task"], tree))

    def test_blocked_ancestor_holds_child(self):
        self.ticket("Project", status="blocked")
        self.ticket("Task", extra="parent: '[[Project]]'\n")
        tree = pursuits.load(self.vault)
        self.assertFalse(pursuits.ready(tree["Task"], tree))

    def test_dependency_requires_completion(self):
        self.ticket("Prerequisite")
        self.ticket("Task", extra="blocked_by: ['[[Prerequisite]]']\n")
        tree = pursuits.load(self.vault)
        self.assertFalse(pursuits.ready(tree["Task"], tree))
        self.ticket(
            "Prerequisite",
            status="done",
            body="## Change Log\nVerified fixture output.",
        )
        tree = pursuits.load(self.vault)
        self.assertTrue(pursuits.ready(tree["Task"], tree))

    def test_working_and_draft_are_not_ready(self):
        for status in ["working", "draft"]:
            self.ticket(status=status)
            tree = pursuits.load(self.vault)
            self.assertFalse(pursuits.ready(tree["Example"], tree))

    def test_planning_subtree_contains_descendants_only(self):
        self.ticket("Project")
        self.ticket("Task", status="draft", extra="parent: '[[Project]]'\n")
        self.ticket("Other", status="draft")
        tree = pursuits.load(self.vault)
        self.assertTrue(pursuits.under(tree["Project"], "Project", tree))
        self.assertTrue(pursuits.under(tree["Task"], "Project", tree))
        self.assertFalse(pursuits.under(tree["Other"], "Project", tree))

    def test_parent_title_must_resolve(self):
        self.ticket("Task", extra="parent: '[[Wrong]]'\n")
        with self.assertRaisesRegex(ValueError, "parent"):
            pursuits.load(self.vault)

    def test_duplicate_normalized_titles_rejected(self):
        self.assertEqual(pursuits.normalized("Straße"), pursuits.normalized("STRASSE"))
        path = self.ticket()
        with (
            patch.object(Path, "glob", return_value=[path, path]),
            self.assertRaisesRegex(ValueError, "duplicate"),
        ):
            pursuits.load(self.vault)

    def test_done_requires_evidence(self):
        self.ticket(status="done")
        with self.assertRaisesRegex(ValueError, "Change Log"):
            pursuits.load(self.vault)

    def test_unsafe_ticket_symlink_rejected(self):
        path = self.ticket()
        (self.directory / "Alias.md").symlink_to(path)
        with self.assertRaisesRegex(ValueError, "unsafe"):
            pursuits.load(self.vault)

    def test_invalid_frontmatter_values_fail_clearly(self):
        self.ticket(status="[open]")
        with self.assertRaisesRegex(ValueError, "status"):
            pursuits.load(self.vault)

    def test_old_id_field_is_rejected(self):
        self.ticket(extra="id: ABC\n")
        with self.assertRaisesRegex(ValueError, "obsolete"):
            pursuits.load(self.vault)

    def test_duplicate_status_is_not_silently_overridden(self):
        self.ticket(extra="status: done\n")
        with self.assertRaisesRegex(ValueError, "frontmatter"):
            pursuits.load(self.vault)

    def test_empty_mapping_is_not_treated_as_no_prerequisites(self):
        self.ticket(extra="blocked_by: {}\n")
        with self.assertRaisesRegex(ValueError, "prerequisites"):
            pursuits.load(self.vault)

    def test_missing_dependency_is_not_ready(self):
        self.ticket(extra="blocked_by: ['[[Missing]]']\n")
        with self.assertRaisesRegex(ValueError, "dependency"):
            pursuits.load(self.vault)

    def query(self, command="next"):
        stdout, stderr = io.StringIO(), io.StringIO()
        args = [
            "pursuits",
            command,
            "--vault",
            str(self.vault),
            "--json",
            "--today",
            "2026-11-25",
        ]
        with patch("sys.argv", args), redirect_stdout(stdout), redirect_stderr(stderr):
            pursuits.main()
        self.assertEqual(stderr.getvalue(), "")
        return json.loads(stdout.getvalue())

    def test_start_boundary_applies_even_when_the_deadline_is_earlier(self):
        self.ticket(extra="start: 2026-11-27\ndue: 2026-12-04\n")
        tree = pursuits.load(self.vault)
        task = tree["Example"]
        self.assertFalse(pursuits.ready(task, tree, date(2026, 11, 26)))
        self.assertTrue(pursuits.ready(task, tree, date(2026, 11, 27)))
        self.assertTrue(pursuits.ready(task, tree, date(2026, 12, 5)))
        self.ticket(extra="start: 2026-11-27\ndue: 2026-11-20\n")
        tree = pursuits.load(self.vault)
        self.assertFalse(pursuits.ready(tree["Example"], tree, date(2026, 11, 25)))

    def test_due_only_is_ready_before_and_after_its_deadline(self):
        self.ticket(extra="due: 2026-12-04\n")
        tree = pursuits.load(self.vault)
        for day, expected in [
            (date(2026, 11, 1), True),
            (date(2026, 12, 4), True),
            (date(2026, 12, 5), True),
        ]:
            with self.subTest(day=day):
                self.assertEqual(pursuits.ready(tree["Example"], tree, day), expected)

    def conditional_ticket(
        self, title="Campout", status="open", extra="", executor="human"
    ):
        path = self.ticket(
            title,
            status=status,
            extra="when: 'Forecast clear and a friend free'\n" + extra,
            body="## Change Log\nFixture evidence.",
        )
        path.write_text(
            path.read_text().replace("executor: host", f"executor: {executor}")
        )
        return path

    def test_conditional_plan_is_separate_from_next_and_preserves_condition(self):
        path = self.conditional_ticket()
        before = path.read_bytes()
        self.ticket("Ordinary")
        self.assertEqual([row["title"] for row in self.query()], ["Ordinary"])
        rows = self.query("triggers")
        self.assertEqual([row["title"] for row in rows], ["Campout"])
        self.assertEqual(rows[0]["when"], "Forecast clear and a friend free")
        self.assertEqual(path.read_bytes(), before)

    def test_trigger_window_includes_endpoints_and_expires(self):
        self.conditional_ticket(extra="start: 2026-11-25\ndue: 2026-11-27\n")
        tree = pursuits.load(self.vault)
        for day, expected in [(24, False), (25, True), (27, True), (28, False)]:
            with self.subTest(day=day):
                self.assertEqual(
                    pursuits.ready(
                        tree["Campout"], tree, date(2026, 11, day), for_trigger=True
                    ),
                    expected,
                )

    def test_trigger_due_only_has_no_opening_date_and_expires(self):
        self.conditional_ticket(extra="due: 2026-12-02\n")
        tree = pursuits.load(self.vault)
        for day, expected in [
            (date(2026, 11, 24), True),
            (date(2026, 11, 25), True),
            (date(2026, 12, 3), False),
        ]:
            with self.subTest(day=day):
                self.assertEqual(
                    pursuits.ready(tree["Campout"], tree, day, for_trigger=True),
                    expected,
                )

    def test_trigger_respects_prerequisites_and_blocked_ancestors(self):
        self.ticket("Project", status="blocked")
        self.conditional_ticket(extra="parent: '[[Project]]'\n")
        self.assertEqual(self.query("triggers"), [])
        self.ticket("Project")
        self.ticket("Prerequisite")
        self.conditional_ticket(extra="blocked_by: ['[[Prerequisite]]']\n")
        self.assertEqual(self.query("triggers"), [])
        self.ticket(
            "Prerequisite", status="done", body="## Change Log\nFixture verified."
        )
        self.assertEqual(len(self.query("triggers")), 1)

    def test_trigger_drafts_and_claimed_or_finished_plans_are_not_surfaced(self):
        for status in ["draft", "working", "blocked", "done"]:
            with self.subTest(status=status):
                self.conditional_ticket(status=status)
                self.assertEqual(self.query("triggers"), [])
        self.conditional_ticket(status="draft", extra="start: 2027-01-01\n")
        self.assertEqual(len(self.query("drafts")), 1)

    def test_when_rejects_nontext_blank_and_host_values_without_hiding_valid_work(self):
        self.ticket("Good")
        for scalar in ["null", "true", "123", "[]", "{}", "''", "'  '"]:
            with self.subTest(scalar=scalar):
                path = self.ticket("Bad", extra=f"when: {scalar}\n")
                path.write_text(
                    path.read_text().replace("executor: host", "executor: human")
                )
                tree, problems = pursuits.collect(self.vault)
                self.assertEqual(list(tree), ["Good"])
                self.assertIn("when must be a nonempty string", problems[0])
        self.ticket("Bad", extra="when: 'Clear forecast'\n")
        tree, problems = pursuits.collect(self.vault)
        self.assertEqual(list(tree), ["Good"])
        self.assertIn("not host work", problems[0])

    def test_triggers_plaintext_heading_and_chat_executor_filter(self):
        self.conditional_ticket(executor="chat")
        stdout, stderr = io.StringIO(), io.StringIO()
        args = [
            "pursuits",
            "triggers",
            "--vault",
            str(self.vault),
            "--executor",
            "chat",
            "--today",
            "2026-11-25",
        ]
        with patch("sys.argv", args), redirect_stdout(stdout), redirect_stderr(stderr):
            pursuits.main()
        self.assertEqual(stderr.getvalue(), "")
        self.assertTrue(
            stdout.getvalue().startswith(
                "Check triggers:\nCampout | Forecast clear and a friend free | "
            )
        )

    def test_quoted_and_unquoted_dates_have_identical_json_values(self):
        for scalar in ["2026-11-25", "'2026-11-25'", '"2026-11-25"']:
            with self.subTest(scalar=scalar):
                self.ticket(extra=f"start: {scalar}\ndue: {scalar}\n")
                row = self.query()[0]
                self.assertEqual(
                    (row["start"], row["due"]), ("2026-11-25", "2026-11-25")
                )

    def test_invalid_dates_are_skipped_consistently(self):
        invalid = [
            "2026-02-29",
            "2026-11-31",
            "2026-1-2",
            "'2026-1-2'",
            "null",
            "''",
            "20261125",
            "true",
            "[]",
            "2026-11-25T12:00:00Z",
        ]
        self.ticket("Good")
        for field in ["start", "due"]:
            for scalar in invalid:
                with self.subTest(field=field, scalar=scalar):
                    self.ticket("Bad", extra=f"{field}: {scalar}\n")
                    tickets, problems = pursuits.collect(self.vault)
                    self.assertEqual(list(tickets), ["Good"])
                    self.assertEqual(len(problems), 1)
                    self.assertIn(f"{field} must be a valid ISO date", problems[0])

    def test_invalid_date_keeps_valid_cli_results_and_exits_two(self):
        self.ticket("Good")
        self.ticket("Bad", extra="due: 2026-02-29\n")
        stdout, stderr = io.StringIO(), io.StringIO()
        args = ["pursuits", "next", "--vault", str(self.vault), "--json"]
        with (
            patch("sys.argv", args),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as result,
        ):
            pursuits.main()
        self.assertEqual(result.exception.code, 2)
        self.assertEqual(
            [row["title"] for row in json.loads(stdout.getvalue())], ["Good"]
        )
        self.assertIn("skipped Bad.md: due must be a valid ISO date", stderr.getvalue())

    def test_valid_leap_day_and_noninherited_start(self):
        self.ticket("Project", extra="start: 2028-02-29\n")
        self.ticket("Task", extra="parent: '[[Project]]'\n")
        self.assertEqual([row["title"] for row in self.query()], ["Task"])

    def test_due_urgency_and_ordinary_order(self):
        self.ticket("A Ordinary")
        self.ticket("B Far Due", extra="start: 2026-11-01\ndue: 2027-01-01\n")
        self.ticket("C Due Soon", extra="due: 2026-12-02\n")
        self.ticket("D Due Today", extra="due: 2026-11-25\n")
        self.ticket("E Overdue", extra="due: 2026-11-24\n")
        self.ticket("F Older", extra="due: 2026-11-01\n")
        self.ticket("G Later", extra="due: 2026-12-03\n")
        self.assertEqual(
            [row["title"] for row in self.query()],
            [
                "F Older",
                "E Overdue",
                "D Due Today",
                "C Due Soon",
                "G Later",
                "B Far Due",
                "A Ordinary",
            ],
        )

    def test_at_risk_surfaces_unfinished_host_deadlines_including_held_work(self):
        self.ticket("Past", status="blocked", extra="due: 2026-11-19\n")
        self.ticket("Claimed", status="working", extra="due: 2026-11-25\n")
        self.ticket("Held", extra="start: 2026-11-28\ndue: 2026-11-27\n")
        self.ticket("Far", extra="due: 2026-11-28\n")
        self.ticket("Undated")
        self.ticket(
            "Finished",
            status="done",
            extra="due: 2026-11-25\n",
            body="## Change Log\nFinished with evidence.",
        )
        human = self.ticket("Human", extra="due: 2026-11-25\n")
        human.write_text(human.read_text().replace("executor: host", "executor: human"))
        self.assertEqual(
            [(row["title"], row["status"]) for row in self.query("at-risk")],
            [("Past", "blocked"), ("Claimed", "working"), ("Held", "open")],
        )

    def test_drafts_remain_available_for_planning(self):
        self.ticket(status="draft", extra="start: 2027-01-01\ndue: 2027-02-01\n")
        self.assertEqual(self.query(), [])
        self.assertEqual([row["title"] for row in self.query("drafts")], ["Example"])

    def test_dates_do_not_bypass_prerequisites_or_claims(self):
        self.ticket("Prerequisite")
        self.ticket("Task", extra="blocked_by: ['[[Prerequisite]]']\ndue: 2026-11-01\n")
        self.ticket("Claimed", status="working", extra="due: 2026-11-01\n")
        self.assertEqual([row["title"] for row in self.query()], ["Prerequisite"])

    def test_undated_json_shape_is_preserved(self):
        self.ticket()
        self.assertEqual(
            set(self.query()[0]),
            {"title", "path", "status", "executor", "parent", "blocked_by"},
        )

    def birthday_source(self, body):
        path = self.vault / "birthdays.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"# Birthday Calendar\n\n## Birthdays\n\n{body}\n\n## Notes\n\n1. \n"
        )
        return path

    def test_birthday_window_includes_today_and_seventh_day_only(self):
        self.birthday_source(
            "- **Today** - 11-25\n- **Next Week** - 12-02\n"
            "- **Later** - 12-03\n- **Yesterday** - 11-24"
        )
        rows = self.query("birthdays")
        self.assertEqual(
            [(row["name"], row["due"]) for row in rows],
            [("Today", "2026-11-25"), ("Next Week", "2026-12-02")],
        )
        self.assertEqual(set(rows[0]), {"name", "due", "path"})

    def test_birthday_year_rollover_and_same_day_order(self):
        self.birthday_source("- **Zed** - 01-01\n- **Amy** - 01-01\n- **Last** - 12-31")
        rows, problems = pursuits.birthdays(
            self.vault, date(2026, 12, 29), Path("birthdays.md")
        )
        self.assertFalse(problems)
        self.assertEqual(
            [(row["name"], row["due"]) for row in rows],
            [("Last", "2026-12-31"), ("Amy", "2027-01-01"), ("Zed", "2027-01-01")],
        )

    def test_leap_birthday_uses_actual_leap_day(self):
        self.birthday_source("- **Leap** - 02-29")
        self.assertEqual(
            pursuits.birthdays(self.vault, date(2027, 2, 24), Path("birthdays.md")),
            ([], []),
        )
        rows, problems = pursuits.birthdays(
            self.vault, date(2028, 2, 22), Path("birthdays.md")
        )
        self.assertFalse(problems)
        self.assertEqual(rows[0]["due"], "2028-02-29")

    def test_birthday_validation_preserves_valid_results(self):
        self.birthday_source(
            "- **Good** - 11-25\n- **Bad** - 02-30\n"
            "- **Good** - 11-26\n- **Loose** - 1-01\nMalformed"
        )
        rows, problems = pursuits.birthdays(
            self.vault, date(2026, 11, 25), Path("birthdays.md")
        )
        self.assertEqual([row["name"] for row in rows], ["Good"])
        self.assertEqual(len(problems), 4)

    def test_missing_or_unsafe_birthday_source_fails(self):
        with self.assertRaisesRegex(ValueError, "unavailable"):
            pursuits.birthdays(self.vault, date(2026, 11, 25), Path("birthdays.md"))
        path = self.birthday_source("- **Example** - 11-25")
        external = self.vault / "elsewhere.md"
        path.rename(external)
        path.symlink_to(external)
        with self.assertRaisesRegex(ValueError, "unsafe"):
            pursuits.birthdays(self.vault, date(2026, 11, 25), Path("birthdays.md"))

    def test_birthdays_do_not_enter_next_work(self):
        self.ticket()
        self.birthday_source("- **Friend** - 11-25")
        self.assertEqual([row["title"] for row in self.query()], ["Example"])

    def test_birthday_cli_invalid_entry_exits_two_with_valid_rows(self):
        self.birthday_source("- **Good** - 11-25\n- **Bad** - 02-30")
        stdout, stderr = io.StringIO(), io.StringIO()
        args = [
            "pursuits",
            "birthdays",
            "--vault",
            str(self.vault),
            "--json",
            "--today",
            "2026-11-25",
        ]
        with (
            patch("sys.argv", args),
            redirect_stdout(stdout),
            redirect_stderr(stderr),
            self.assertRaises(SystemExit) as result,
        ):
            pursuits.main()
        self.assertEqual(result.exception.code, 2)
        self.assertEqual(
            [row["name"] for row in json.loads(stdout.getvalue())], ["Good"]
        )
        self.assertIn("skipped", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
