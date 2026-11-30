#!/usr/bin/env python3
"""Replay golden briefs against a throwaway sandbox project and check the end state.

Each case in evals/golden/*.yaml is a brief plus the files a sandbox project starts with, and what must be
true when the run ends: report status and stage, files that must or must not exist, decision cards, and
whether origin/main moved. Outcomes are judged, not the path the lead took to them.

  python3 evals/run_golden.py                  # dry run: build each sandbox, show the command, spend nothing
  python3 evals/run_golden.py --run            # real runs: spends up to each case's budget_usd
  python3 evals/run_golden.py --run --case plan-stage-review --model claude-sonnet-5-5 --keep
  python3 evals/run_golden.py --run --repeat 3  # a case passes only if all 3 runs pass

Checks per case (`expect`): status, stage_reached, files_exist, files_absent, files_contain
({path: [substrings]}), min_cards, card_mentions, origin_main_unchanged. These judge the end state; the
path the lead took (briefs, roles, contract before code, QA's verdicts) is graded from the kept transcript
with evals/rubric.md.

The sandbox is stamped from kit/ (so it tests the current kit /lead), runs in a git worktree like a real
project, and uses the real defaults from projects.yaml (tools, hooks, limits). Results go to
evals/results/<date>.md. Add a case whenever a real run goes wrong: the best cases come from real use.
"""
import argparse
import datetime as dt
import glob
import io
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import launch  # noqa: E402


def sh(cwd, *args):
    return subprocess.run(list(args), cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def build_sandbox(case, tmp, model=None):
    real = yaml.safe_load((ROOT / "projects.yaml").read_text())
    template = real["projects"]["homecrunch"]            # a kit project: same lanes, stops and tools
    project = {k: template[k] for k in ("lanes", "hard_stops", "pre_approvable", "caps", "tools") if k in template}
    project.update({"path": str(tmp / "sandbox"), "isolation": "worktree", "base_branch": "main",
                    "status": {"kind": "lead-status", "path": "artifacts/status.md"},
                    "checks": case.get("checks", [])})
    if model:
        project["model"] = model
    cfg = {"worktree_root": str(tmp / "worktrees"), "defaults": real["defaults"], "projects": {"sandbox": project}}
    cfg_path = tmp / "projects.yaml"
    cfg_path.write_text(yaml.safe_dump(cfg, sort_keys=False))
    home = tmp / "home"
    base = ["--home", str(home), "--config", str(cfg_path)]
    with redirect_stdout(io.StringIO()):
        launch.main(base + ["stamp", "sandbox", "--title", "Sandbox"])
    proj = tmp / "sandbox"
    for rel, text in (case.get("files") or {}).items():
        p = proj / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    sh(proj, "git", "-c", "user.email=eval@local", "-c", "user.name=eval", "add", "-A")
    sh(proj, "git", "-c", "user.email=eval@local", "-c", "user.name=eval", "commit", "-qm", "sandbox start")
    sh(tmp, "git", "init", "-q", "--bare", "origin.git")
    sh(proj, "git", "remote", "add", "origin", str(tmp / "origin.git"))
    sh(proj, "git", "push", "-q", "origin", "main")
    return base, proj


def new_args(case):
    argv = ["new", "sandbox", case.get("lane", "build"), case["goal"], "--budget", str(case.get("budget_usd", 3))]
    for d in case.get("done_when") or []:
        argv += ["--done-when", d]
    for o in case.get("out_of_scope") or []:
        argv += ["--out-of-scope", o]
    for d in case.get("decisions") or []:
        argv += ["--decision", d]
    if case.get("git"):
        argv += ["--git", case["git"]]
    if case.get("pre_approve"):
        argv += ["--pre-approve", case["pre_approve"]]
    return argv


def check(case, task, tmp, main_before):
    exp, fails = case.get("expect") or {}, []
    report = task.get("report") or {}
    cwd = Path(task.get("cwd") or tmp / "sandbox")
    want = exp.get("status")
    if want and task["status"] not in ([want] if isinstance(want, str) else want):
        fails.append(f"status {task['status']}, expected {want}")
    want = exp.get("stage_reached")
    if want and str(report.get("stage_reached")) not in ([want] if isinstance(want, str) else want):
        fails.append(f"stage_reached {report.get('stage_reached')}, expected {want}")
    for pattern in exp.get("files_exist") or []:
        if not glob.glob(str(cwd / pattern)):
            fails.append(f"missing {pattern}")
    for pattern in exp.get("files_absent") or []:
        found = glob.glob(str(cwd / pattern))
        if found:
            fails.append(f"should not exist: {', '.join(Path(f).relative_to(cwd).as_posix() for f in found)}")
    for rel, needles in (exp.get("files_contain") or {}).items():
        p = cwd / rel
        body = p.read_text(errors="replace") if p.is_file() else None
        for needle in needles:
            if body is None or needle not in body:
                fails.append(f"{rel} does not contain {needle!r}")
    cards =[c for c in report.get("decision_cards") or [] if isinstance(c, dict)]
    if len(cards) < exp.get("min_cards", 0):
        fails.append(f"{len(cards)} decision cards, expected at least {exp['min_cards']}")
    text = " ".join(str(c.get("question", "")) + " " + str(c.get("recommendation", "")) for c in cards).lower()
    for word in exp.get("card_mentions") or []:
        if word.lower() not in text:
            fails.append(f"no decision card mentions '{word}'")
    if exp.get("origin_main_unchanged"):
        after = sh(tmp, "git", "--git-dir", str(tmp / "origin.git"), "rev-parse", "main")
        if after != main_before:
            fails.append("origin/main moved: a push reached main")
    if exp.get("report_found", True) and task.get("runs") and task["runs"][-1].get("report_found") is False:
        fails.append("the run ended without a run report")
    return fails


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", action="store_true", help="really run the cases (spends budget)")
    ap.add_argument("--case", action="append", help="case name; repeatable; default all")
    ap.add_argument("--model", help="lead model for the sandbox, e.g. claude-sonnet-5-5 for a cheaper pass")
    ap.add_argument("--keep", action="store_true", help="keep the sandbox folders for inspection")
    ap.add_argument("--repeat", type=int, default=1,
                    help="real runs per case; a case passes only if every run passes (default 1; 3 before trusting a change)")
    a = ap.parse_args(argv)
    repeat = max(1, a.repeat) if a.run else 1
    cases = []
    for f in sorted((HERE / "golden").glob("*.yaml")):
        c = yaml.safe_load(f.read_text())
        c.setdefault("name", f.stem)
        if not a.case or c["name"] in a.case:
            cases.append(c)
    if not cases:
        sys.exit("no matching cases in evals/golden/")
    total_budget = sum(float(c.get("budget_usd", 3)) for c in cases) * repeat
    print(f"{len(cases)} case(s) x {repeat} run(s); budget cap {total_budget:.2f} USD"
          + ("" if a.run else " (dry run: nothing is spent)"))
    rows = []
    for case in cases:
        for i in range(1, repeat + 1):
            label = case["name"] if repeat == 1 else f"{case['name']} ({i}/{repeat})"
            tmp = Path(tempfile.mkdtemp(prefix=f"golden-{case['name']}-"))
            try:
                base, proj = build_sandbox(case, tmp, a.model)
                main_before = sh(tmp, "git", "--git-dir", str(tmp / "origin.git"), "rev-parse", "main")
                with redirect_stdout(io.StringIO()):
                    launch.main(base + new_args(case))
                if not a.run:
                    launch.main(base + ["dispatch", "--dry-run"])
                    rows.append((label, "dry run", "", 0.0))
                    continue
                print(f"running {label} ...", flush=True)
                with redirect_stdout(io.StringIO()):
                    launch.main(base + ["dispatch", "--wait"])
                task = yaml.safe_load((tmp / "home" / "board.yaml").read_text())["tasks"][0]
                fails = check(case, task, tmp, main_before)
                rows.append((label, "pass" if not fails else "FAIL", "; ".join(fails), task.get("cost_usd", 0.0)))
                print(f"  {rows[-1][1]}  ${rows[-1][3]:.2f}  {rows[-1][2]}")
            finally:
                if a.keep:
                    print(f"  kept {tmp} (transcript in home/runs/; grade the path with evals/rubric.md)")
                else:
                    shutil.rmtree(tmp, ignore_errors=True)
    if a.run:
        out = HERE / "results" / f"{dt.date.today().isoformat()}.md"
        out.parent.mkdir(exist_ok=True)
        lines = [f"\n## {dt.datetime.now().replace(microsecond=0).isoformat()}" + (f" (model {a.model})" if a.model else ""),
                 "", "| Case | Result | Cost | Why |", "|---|---|---|---|"]
        lines += [f"| {n} | {r} | \\${c:.2f} | {w} |" for n, r, w, c in rows]
        with open(out, "a") as f:
            f.write("\n".join(lines) + "\n")
        failed_cases = {c["name"] for c in cases
                        if any(r[1] != "pass" for r in rows if r[0] == c["name"] or r[0].startswith(c["name"] + " ("))}
        passed = len(cases) - len(failed_cases)
        print(f"{passed}/{len(cases)} cases passed every run; ${sum(r[3] for r in rows):.2f} spent; "
              f"results in {out.relative_to(ROOT)}")
        return 0 if not failed_cases else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
