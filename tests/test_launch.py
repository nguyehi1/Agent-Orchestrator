"""Unit tests for the orchestrator: routing, hooks, report parsing, checks, limits and metrics.

Run from the orchestrator folder:  python3 -m unittest discover -s tests
No model calls and no cost. Needs PyYAML (as launch.py does).
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "hooks"))

import yaml  # noqa: E402

import launch  # noqa: E402
import guard_bash  # noqa: E402
import require_report  # noqa: E402

REAL_CONFIG = HERE / "projects.yaml"


def git(cwd, *args):
    subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True)


def make_repo(path, branch="main"):
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", branch)
    git(path, "config", "user.email", "t@t")
    git(path, "config", "user.name", "t")
    (path / "a.txt").write_text("a\n")
    git(path, "add", "a.txt")
    git(path, "commit", "-qm", "init")
    return path


class TmpCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def ctx(self, project_extra=None, defaults_extra=None):
        """A Ctx with one in-place project 'demo' in a temp folder."""
        proj = self.tmp / "demo"
        proj.mkdir(exist_ok=True)
        cfg = {
            "worktree_root": str(self.tmp / "wt"),
            "defaults": dict({"budget_usd": 1, "permission_mode": "acceptEdits", "git": "none",
                              "base_tools": ["Read"], "git_read_tools": ["Bash(git status:*)"],
                              "git_write_tools": ["Bash(git push:*)"]}, **(defaults_extra or {})),
            "projects": {"demo": dict({"path": str(proj), "isolation": "in-place", "lanes": {"build": "/lead"},
                                       "pre_approvable": ["spec"], "tools": ["Bash(npm run:*)"]},
                                      **(project_extra or {}))},
        }
        cfg_path = self.tmp / "projects.yaml"
        cfg_path.write_text(yaml.safe_dump(cfg))
        return launch.Ctx(self.tmp / "home", cfg_path)


# ---------------------------------------------------------------- guard hook

class GuardTest(TmpCase):
    BLOCKED = [
        "git push origin main",
        "git push origin HEAD:main",
        "git push origin refs/heads/master",
        "git push -f origin agent/x",
        "git push --force-with-lease origin agent/x",
        "git push origin +agent/x",
        "git push origin :agent/x",
        "git push --delete origin agent/x",
        "git push --tags",
        "git push origin --mirror",
        "git merge agent/x",
        "git -C ../repo push origin master",
        "gh pr merge 12 --squash",
        "gh release create v1.0",
        "npm publish",
        "pnpm publish --access public",
        "npm version patch",
        "git tag v1.0",
        "git tag -a v1.0 -m release",
        "cd sub && git push origin main",
        "npm test; git push origin main",
        "bash -c 'git push origin main'",
        "FOO=1 git push origin main",
        "git push origin develop",          # protected via --protect develop below
    ]
    ALLOWED = [
        "git push -u origin agent/x",
        "git push origin agent/x",
        "git push origin HEAD:agent/x",
        "git status",
        "git commit -m 'merge notes'",
        "git merge-base main agent/x",
        "git tag",
        "git tag -l",
        "git log --oneline main",
        "gh pr create --draft --title t --body b",
        "gh pr view 12",
        "npm run build",
        "npm version",
        "echo 'git push origin main'",
        "npm test 2>&1 | tail -5",
    ]

    def test_blocks_hard_stops(self):
        for cmd in self.BLOCKED:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(guard_bash.check_command(cmd, str(self.tmp), {"main", "master", "develop"}))

    def test_allows_normal_work(self):
        repo = make_repo(self.tmp / "r")
        git(repo, "switch", "-qc", "agent/x")
        for cmd in self.ALLOWED:
            with self.subTest(cmd=cmd):
                self.assertIsNone(guard_bash.check_command(cmd, str(repo), {"main", "master"}))

    def test_bare_push_depends_on_current_branch(self):
        repo = make_repo(self.tmp / "r")
        self.assertIsNotNone(guard_bash.check_command("git push", str(repo), {"main"}))
        self.assertIsNotNone(guard_bash.check_command("git push origin HEAD", str(repo), {"main"}))
        git(repo, "switch", "-qc", "agent/x")
        self.assertIsNone(guard_bash.check_command("git push", str(repo), {"main"}))
        self.assertIsNone(guard_bash.check_command("git push origin HEAD", str(repo), {"main"}))

    def run_hook(self, payload, *args):
        return subprocess.run([sys.executable, str(HERE / "hooks" / "guard_bash.py"), *args],
                              input=payload, capture_output=True, text=True)

    def test_hook_protocol(self):
        blocked = self.run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr merge 1"},
                                            "cwd": str(self.tmp)}))
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("hard-stop guard", blocked.stderr)
        ok = self.run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": str(self.tmp)}))
        self.assertEqual(ok.returncode, 0)
        other_tool = self.run_hook(json.dumps({"tool_name": "Read", "tool_input": {"file_path": "x"}}))
        self.assertEqual(other_tool.returncode, 0)
        garbage = self.run_hook("not json")
        self.assertEqual(garbage.returncode, 2, "unreadable input must fail closed")
        base = self.run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push origin trunk"},
                                         "cwd": str(self.tmp)}), "--protect", "trunk")
        self.assertEqual(base.returncode, 2)


# ---------------------------------------------------------------- stop hook

REPORT_TEXT = "Done.\n\n```yaml\nstatus: done\nproject: demo\nchecks: {test: pass}\n```"


class StopHookTest(TmpCase):
    def run_hook(self, payload):
        r = subprocess.run([sys.executable, str(HERE / "hooks" / "require_report.py")],
                           input=json.dumps(payload), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        return json.loads(r.stdout) if r.stdout.strip() else None

    def transcript(self, *entries):
        p = self.tmp / "t.jsonl"
        p.write_text("\n".join(json.dumps(e) for e in entries) + "\n")
        return str(p)

    def test_has_report(self):
        self.assertTrue(require_report.has_report(REPORT_TEXT))
        self.assertTrue(require_report.has_report("```yml\nstatus: needs_decision\n```"))
        self.assertFalse(require_report.has_report("All finished, status: done"))
        self.assertFalse(require_report.has_report("```yaml\nstatus: maybe\n```"))

    def test_blocks_without_report_once(self):
        out = self.run_hook({"last_assistant_message": "I built it."})
        self.assertEqual(out["decision"], "block")
        self.assertIsNone(self.run_hook({"last_assistant_message": "I built it.", "stop_hook_active": True}))
        self.assertIsNone(self.run_hook({"last_assistant_message": REPORT_TEXT}))

    def test_reads_final_turn_from_transcript(self):
        a = lambda text: {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}}
        user = {"type": "user", "message": {"content": "go"}}
        tool_result = {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}
        with_report = self.transcript(user, a("working"), tool_result, a(REPORT_TEXT))
        self.assertIsNone(self.run_hook({"transcript_path": with_report}))
        old_report_only = self.transcript(a(REPORT_TEXT), user, a("answered, no report"))
        self.assertEqual(self.run_hook({"transcript_path": old_report_only})["decision"], "block")


# ---------------------------------------------------------------- launch: routing and command line

class RoutingTest(TmpCase):
    def real_ctx(self):
        return launch.Ctx(self.tmp / "home", REAL_CONFIG)

    def new(self, ctx, *argv):
        a = launch.main.__globals__["argparse"].Namespace(
            project=argv[0], lane=argv[1], goal=argv[2], about=None, pre_approve=None, decision=None, git=None,
            budget=None, done_when=None, out_of_scope=None)
        for k, v in zip(argv[3::2], argv[4::2]):
            setattr(a, k, v)
        with redirect_stdout(io.StringIO()):
            launch.cmd_new(ctx, a)
        board = ctx.load_board()
        task = board["tasks"][-1]
        return task, yaml.safe_load((ctx.home / task["brief"]).read_text())

    def test_research_routes_to_assessment(self):
        task, brief = self.new(self.real_ctx(), "homecrunch", "research", "What do competitors charge?")
        self.assertEqual((task["project"], task["about"], brief["about"]), ("assessment", "homecrunch", "homecrunch"))

    def test_brief_carries_finish_line(self):
        task, brief = self.new(self.real_ctx(), "homecrunch", "build", "Review the design",
                               "done_when", ["plan file exists"], "out_of_scope", ["code"])
        self.assertEqual(brief["done_when"], ["plan file exists"])
        self.assertEqual(brief["out_of_scope"], ["code"])

    def test_pre_approve_is_validated(self):
        with self.assertRaises(SystemExit):
            self.new(self.real_ctx(), "homecrunch", "build", "x", "pre_approve", "completion")

    def test_unknown_lane(self):
        with self.assertRaises(SystemExit):
            self.new(self.real_ctx(), "tripsplit", "build", "x")

    def test_command_line_has_walls(self):
        ctx = self.ctx(defaults_extra={"model": "m-1", "max_turns": 7})
        task = {"project": "demo"}
        cmd = launch.base_cmd(ctx, task, {"budget_usd": 2, "git": "none"})
        self.assertEqual(cmd[cmd.index("--max-turns") + 1], "7")
        self.assertEqual(cmd[cmd.index("--model") + 1], "m-1")
        settings = json.loads(cmd[cmd.index("--settings") + 1])
        self.assertIn("guard_bash.py", settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertIn("--protect main", settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        self.assertIn("require_report.py", settings["hooks"]["Stop"][0]["hooks"][0]["command"])
        tools = cmd[cmd.index("--allowedTools") + 1:]
        self.assertNotIn("Bash(git push:*)", tools)
        with_pr = launch.base_cmd(ctx, task, {"git": "branch-and-draft-pr"})
        self.assertIn("Bash(git push:*)", with_pr[with_pr.index("--allowedTools") + 1:])

    def test_hook_commands_run_from_a_path_with_spaces(self):
        """The real install path has spaces and '!': the hook command must still run through a shell."""
        settings = json.loads(launch.hook_settings(self.ctx(), "demo"))
        cmd = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        r = subprocess.run(cmd, shell=True, input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "npm publish"}}),
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2, r.stderr)

    def test_real_config_has_no_open_ended_tools(self):
        cfg = yaml.safe_load(REAL_CONFIG.read_text())
        for name, p in cfg["projects"].items():
            for t in p.get("tools", []):
                with self.subTest(project=name, tool=t):
                    self.assertNotIn(t, ("Bash(node:*)", "Bash(npx:*)", "Bash(npm:*)", "Bash", "Bash(*)"))
        self.assertNotEqual(cfg["defaults"].get("permission_mode"), "bypassPermissions")


# ---------------------------------------------------------------- reports, checks, limits, metrics

class ReportTest(unittest.TestCase):
    def test_parse_report(self):
        self.assertEqual(launch.parse_report(REPORT_TEXT)["status"], "done")
        self.assertEqual(launch.parse_report("text\n```yaml\nstatus: needs_decision (spec)\n```")["status"], "needs_decision")
        self.assertIsNone(launch.parse_report("no report here"))
        self.assertIsNone(launch.parse_report("```yaml\nstatus: finished\n```"))
        two = "```yaml\nstatus: failed\n```\nlater\n```yaml\nstatus: done\n```"
        self.assertEqual(launch.parse_report(two)["status"], "done", "the last report wins")


class ChecksTest(TmpCase):
    def task(self, ctx, report):
        return {"id": "t1", "project": "demo", "cwd": str(ctx.project_path("demo")), "runs": [{"n": 1}],
                "status": report["status"], "report": report}

    def test_failed_check_overrides_a_done_claim(self):
        ctx = self.ctx({"checks": ["true", "false"]})
        t = self.task(ctx, {"status": "done", "checks": {"test": "pass"}})
        result = launch.verify_checks(ctx, t)
        self.assertEqual(result["status"], "fail")
        self.assertEqual(result["results"], {"true": "pass", "false": "fail (exit 1)"})
        launch.apply_verification(t, result)
        self.assertEqual(t["status"], "needs_decision")
        self.assertIn("re-ran the checks", t["report"]["decision_cards"][0]["question"])
        self.assertTrue((ctx.home / result["log"]).exists())

    def test_passing_checks_keep_status(self):
        ctx = self.ctx({"checks": ["true"]})
        t = self.task(ctx, {"status": "done"})
        launch.apply_verification(t, launch.verify_checks(ctx, t))
        self.assertEqual((t["status"], t["harness_checks"]["status"]), ("done", "pass"))

    def test_not_configured_and_missing_folder(self):
        ctx = self.ctx()
        t = self.task(ctx, {"status": "done"})
        self.assertEqual(launch.verify_checks(ctx, t)["status"], "not_configured")
        ctx2 = self.ctx({"checks": ["true"]})
        t2 = dict(self.task(ctx2, {"status": "done"}), cwd=str(self.tmp / "gone"))
        self.assertEqual(launch.verify_checks(ctx2, t2)["status"], "skipped")

    def test_should_verify(self):
        self.assertTrue(launch.should_verify({"status": "done"}))
        self.assertTrue(launch.should_verify({"status": "needs_decision", "checks": {"test": "pass"}}))
        self.assertFalse(launch.should_verify({"status": "needs_decision", "checks": {}}))


class CollectTest(TmpCase):
    def board_with(self, ctx, task):
        ctx.save_board({"tasks": [task]})

    def base_task(self, ctx, run):
        return {"id": "t1", "project": "demo", "lane": "build", "goal": "g", "status": "running",
                "cwd": str(ctx.project_path("demo")), "runs": [run], "cost_usd": 0, "report": None}

    def test_collect_verifies_a_finished_run(self):
        ctx = self.ctx({"checks": ["false"]})
        out = ctx.home / "runs" / "out.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"session_id": "s", "total_cost_usd": 0.5, "subtype": "success", "result": REPORT_TEXT}))
        p = subprocess.Popen(["true"]); p.wait()
        self.board_with(ctx, self.base_task(ctx, {"n": 1, "pid": p.pid, "started": launch.now(),
                                                   "out": "runs/out.json", "err": "runs/err.txt"}))
        with redirect_stdout(io.StringIO()):
            launch.cmd_collect(ctx)
        t = ctx.load_board()["tasks"][0]
        self.assertEqual(t["status"], "needs_decision")
        self.assertEqual(t["harness_checks"]["status"], "fail")
        self.assertTrue(t["runs"][0]["report_found"])
        self.assertEqual(t["cost_usd"], 0.5)

    def test_collect_stops_a_run_past_its_time_limit(self):
        ctx = self.ctx({"timeout_minutes": 1})
        p = subprocess.Popen(["sleep", "60"], start_new_session=True)
        try:
            self.board_with(ctx, self.base_task(ctx, {"n": 1, "pid": p.pid, "started": "2000-01-01T00:00:00",
                                                       "out": "runs/out.json", "err": "runs/err.txt"}))
            with redirect_stdout(io.StringIO()):
                launch.cmd_collect(ctx)
            p.wait(timeout=10)
            t = ctx.load_board()["tasks"][0]
            self.assertEqual(t["status"], "failed")
            self.assertTrue(t["runs"][0]["timed_out"])
        finally:
            if p.poll() is None:
                p.kill()

    def test_collect_max_turns_becomes_a_card(self):
        ctx = self.ctx()
        out = ctx.home / "runs" / "out.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"session_id": "s", "subtype": "error_max_turns", "is_error": True, "result": ""}))
        p = subprocess.Popen(["true"]); p.wait()
        self.board_with(ctx, self.base_task(ctx, {"n": 1, "pid": p.pid, "started": launch.now(),
                                                   "out": "runs/out.json", "err": "runs/err.txt"}))
        with redirect_stdout(io.StringIO()):
            launch.cmd_collect(ctx)
        self.assertEqual(ctx.load_board()["tasks"][0]["status"], "needs_decision")


class MetricsTest(unittest.TestCase):
    def test_metrics(self):
        tasks = [
            {"status": "done", "cost_usd": 2.0, "runs": [{"started": "2026-11-29T10:00:00", "finished": "x", "report_found": True}],
             "report": {"qa_rounds": "1 of 2", "decision_cards": []}, "harness_checks": {"status": "pass"}},
            {"status": "needs_decision", "cost_usd": 1.0, "runs": [{"started": "2026-11-29T11:00:00", "finished": "x", "report_found": False}],
             "report": {"decision_cards": [{"question": "q"}, {"question": "r"}]}, "harness_checks": {"status": "fail"}},
            {"status": "queued", "runs": []},
        ]
        m = launch.metrics(tasks)
        self.assertEqual(m["Tasks run"], 2)
        self.assertEqual(m["Spent"], "$3.00")
        self.assertEqual(m["Cost per done or closed task"], "$3.00")
        self.assertEqual(m["Decision cards per task"], "1.0")
        self.assertEqual(m["Runs that ended without a run report"], "1 of 2")
        self.assertEqual(m["Orchestrator checks: pass / fail / not configured"], "1 / 1 / 0")
        self.assertEqual(launch.metrics(tasks, since="2026-11-30")["Tasks run"], 0)


class StampTest(TmpCase):
    def test_stamp_copies_the_plan_template(self):
        ctx = self.ctx()
        a = launch.main.__globals__["argparse"].Namespace(project="demo", title="Demo", add=None, force=False)
        with redirect_stdout(io.StringIO()):
            launch.cmd_stamp(ctx, a)
        proj = ctx.project_path("demo")
        self.assertTrue((proj / "templates" / "plan.md").exists())
        self.assertTrue((proj / ".claude" / "skills" / "lead" / "SKILL.md").exists())
        self.assertIn("Demo", (proj / "CLAUDE.md").read_text())


if __name__ == "__main__":
    unittest.main()
