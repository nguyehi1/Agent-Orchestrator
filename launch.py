#!/usr/bin/env python3
"""Workspace orchestrator: start, track, resume and summarize headless project runs.

  launch.py new <project> <lane> "<goal>" [--done-when "..."]... [--out-of-scope "..."]... [--pre-approve a,b]
                                          [--decision "..."]... [--git none|branch-and-draft-pr] [--budget N] [--about <project>]
  launch.py dispatch [--wait] [--dry-run] [--only <id>]   start queued tasks, one active run per project
  launch.py collect [--no-verify]                          read finished runs, stop runs past their time limit,
                                                           re-run the project's checks, update the board
  launch.py verify <id>                                    re-run the project's checks for a task now
  launch.py resume <id> "<owner's answers>" [--wait]      continue a stopped run in the same session
  launch.py digest [--date YYYY-MM-DD] [--no-verify]       write digest/<date>.md from the board, with metrics
  launch.py status                                         print the board
  launch.py overview [--quiet]                             every project's status and pending work -> digest/overview.md
  launch.py close <id> [--remove-worktree]                 mark a task closed after review or merge
  launch.py cancel <id>                                    stop a running or queued task
  launch.py stamp <project>                                copy the kit's squad and /lead skill into a project

Global options: --home <dir> (board, briefs, runs, digest; default: this folder), --config <projects.yaml>.
Contracts (brief, run report, decision card) are described in the workspace PLAN.md, section 5.
"""
import argparse
import datetime as dt
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit(f"launch.py needs PyYAML, which {sys.executable} does not have: {sys.executable} -m pip install --user pyyaml")

HERE = Path(__file__).resolve().parent
HOOKS = HERE / "hooks"
STATUSES_ACTIVE = {"running"}
STATUSES_OPEN = {"queued", "running", "needs_decision"}
REPORT_STATUSES = {"done", "needs_decision", "failed"}

HEADLESS_NOTE = (
    "This session runs headless, started by the workspace orchestrator. Nobody can answer questions "
    "mid-run, so never wait for input. When a decision belongs to the owner, or a hard stop is reached, "
    "stop the work and put the question in a decision card instead of asking. Honor the task brief: its "
    "done_when (the finish line), out_of_scope (never touch it; a needed change there is a decision card), "
    "pre_approved stops, decisions, git permission and budget. Never merge, release or change a version; a "
    "guard hook blocks those commands, so do not retry or work around a blocked command. "
    "The orchestrator re-runs the project's checks itself after the run and compares them with your report. "
    "End your final message with the run report as a ```yaml fenced block (status, project, lane, slug, "
    "stage_reached, branch, pr, output, checks, qa_rounds, decision_cards; each card has question, options, "
    "recommendation, default_if_no_answer) and write nothing after it."
)


# ---------------------------------------------------------------- state

class Ctx:
    def __init__(self, home, config):
        self.home = Path(home).resolve()
        self.config_path = Path(config).resolve()
        self.cfg = yaml.safe_load(self.config_path.read_text())
        self.base = self.config_path.parent
        self.board_path = self.home / "board.yaml"
        for d in ("briefs", "runs", "digest", "inbox"):
            (self.home / d).mkdir(parents=True, exist_ok=True)

    def project(self, name):
        p = self.cfg["projects"].get(name)
        if p is None:
            sys.exit(f"unknown project {name!r}; known: {', '.join(self.cfg['projects'])}")
        return p

    def project_path(self, name):
        return (self.base / self.project(name)["path"]).resolve()

    def setting(self, name, key, default=None):
        return self.project(name).get(key, self.cfg.get("defaults", {}).get(key, default))

    def load_board(self):
        if self.board_path.exists():
            return yaml.safe_load(self.board_path.read_text()) or {"tasks": []}
        return {"tasks": []}

    def save_board(self, board):
        tmp = self.board_path.with_suffix(".tmp")
        tmp.write_text(yaml.safe_dump(board, sort_keys=False, allow_unicode=True, width=110))
        tmp.replace(self.board_path)


def now():
    return dt.datetime.now().replace(microsecond=0).isoformat()


def today():
    return dt.date.today().isoformat()


def find(board, task_id):
    for t in board["tasks"]:
        if t["id"] == task_id:
            return t
    sys.exit(f"no task {task_id!r} on the board")


def slugify(text, n=5):
    stop = {"a", "an", "the", "to", "for", "of", "and", "on", "in", "with", "add", "fix", "what", "how", "is", "do"}
    words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in stop]
    return "-".join(words[:n])[:40].strip("-") or "task"


def claude_bin():
    return shutil.which("claude") or str(Path.home() / ".local" / "bin" / "claude")


def git(repo, *args, check=True):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=check)


def has_commits(repo):
    return (repo / ".git").exists() and git(repo, "rev-parse", "--verify", "HEAD", check=False).returncode == 0


# ---------------------------------------------------------------- new

def cmd_new(ctx, a):
    project, lane = a.project, a.lane
    about = a.about
    # Routing rule: research always runs in Assessment, tagged with the project it is about.
    if lane == "research" and project != "assessment":
        about, project = project, "assessment"
        print(f"routed: research questions run in Assessment, tagged '{about}'")
    lanes = ctx.project(project)["lanes"]
    if lane not in lanes:
        sys.exit(f"project {project} has no lane {lane!r}; lanes: {', '.join(lanes)}")
    board = ctx.load_board()
    slug = slugify(a.goal)
    base_id = f"{today()}-{about or project}-{slug}"
    tid, n = base_id, 2
    existing = {t["id"] for t in board["tasks"]}
    while tid in existing:
        tid, n = f"{base_id}-{n}", n + 1
    brief = {
        "id": tid,
        "project": project,
        "lane": lane,
        "goal": a.goal,
        "done_when": a.done_when or [],
        "out_of_scope": a.out_of_scope or [],
        "pre_approved": [s for s in (a.pre_approve or "").split(",") if s],
        "decisions": a.decision or [],
        "git": a.git or ctx.setting(project, "git", "none"),
        "budget_usd": a.budget or ctx.setting(project, "budget_usd", 5),
    }
    if about:
        brief["about"] = about
    bad = set(brief["pre_approved"]) - set(ctx.project(project).get("pre_approvable", []))
    if bad:
        sys.exit(f"{project} cannot pre-approve {sorted(bad)}; allowed: {ctx.project(project).get('pre_approvable', [])}")
    brief_path = ctx.home / "briefs" / f"{tid}.yaml"
    brief_path.write_text(yaml.safe_dump(brief, sort_keys=False, allow_unicode=True, width=110))
    board["tasks"].append({
        "id": tid, "project": project, "about": about, "lane": lane, "slug": slug, "goal": a.goal,
        "status": "queued", "brief": str(brief_path.relative_to(ctx.home)), "created": now(),
        "runs": [], "session_id": None, "cwd": None, "branch": None, "cost_usd": 0.0, "report": None,
    })
    ctx.save_board(board)
    print(f"queued {tid} -> {project}/{lane}")
    if not brief["done_when"]:
        print("note: no --done-when given; the lead will have to guess the finish line")


# ---------------------------------------------------------------- workspace for a run

def prepare_cwd(ctx, task, log):
    """Return the folder the run works in: a git worktree per task, or the project folder itself."""
    name = task["project"]
    repo = ctx.project_path(name)
    if not repo.exists():
        raise RuntimeError(f"project folder missing: {repo}")
    if ctx.setting(name, "isolation", "worktree") != "worktree":
        return repo, None
    if not has_commits(repo):
        log.write(f"{repo.name} has no commits yet; running in place\n")
        return repo, None
    root = (ctx.base / ctx.cfg.get("worktree_root", "../.worktrees")).resolve()
    path = root / name / task["slug"]
    branch = f"agent/{task['slug']}"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        base = ctx.setting(name, "base_branch", "main")
        exists = git(repo, "rev-parse", "--verify", f"refs/heads/{branch}", check=False).returncode == 0
        args = ["worktree", "add", str(path), branch] if exists else ["worktree", "add", "-b", branch, str(path), base]
        r = git(repo, *args, check=False)
        log.write(r.stdout + r.stderr)
        if r.returncode:
            raise RuntimeError(f"git worktree add failed: {r.stderr.strip()}")
        for rel in ctx.setting(name, "copy_untracked", []) or []:
            if (repo / rel).exists():
                shutil.copy2(repo / rel, path / rel)
        for c in ctx.setting(name, "setup", []) or []:
            log.write(f"$ {c}\n")
            log.flush()
            r = subprocess.run(c, shell=True, cwd=path, stdout=log, stderr=subprocess.STDOUT)
            if r.returncode:
                raise RuntimeError(f"setup failed: {c}")
    return path, branch


def build_tools(ctx, name, brief):
    d = ctx.cfg.get("defaults", {})
    tools = list(d.get("base_tools", [])) + list(d.get("git_read_tools", [])) + list(ctx.project(name).get("tools", []))
    if brief.get("git") == "branch-and-draft-pr":
        tools += d.get("git_write_tools", [])
    return list(dict.fromkeys(tools))


def build_prompt(ctx, task, brief):
    command = ctx.project(task["project"])["lanes"][task["lane"]]
    head = f"{command} {task['about']} {task['goal']}" if task.get("about") else f"{command} {task['goal']}"
    return (f"{head}\n\nTask brief from the workspace orchestrator:\n```yaml\n"
            f"{yaml.safe_dump(brief, sort_keys=False, allow_unicode=True).strip()}\n```")


def protected_branches(ctx, name):
    return sorted({"main", "master", ctx.setting(name, "base_branch", "main")})


def hook_settings(ctx, name):
    """Settings JSON for --settings: the hard-stop guard and the run-report check.

    Passed on the command line because a new worktree is an untrusted folder, and Claude Code ignores
    a project's own .claude/settings.json there. Hooks given with --settings still run (tested).
    """
    py = shlex.quote(sys.executable or "python3")
    guard = f"{py} {shlex.quote(str(HOOKS / 'guard_bash.py'))}" + "".join(
        f" --protect {shlex.quote(b)}" for b in protected_branches(ctx, name))
    report = f"{py} {shlex.quote(str(HOOKS / 'require_report.py'))}"
    return json.dumps({"hooks": {
        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": guard}]}],
        "Stop": [{"hooks": [{"type": "command", "command": report}]}],
    }})


def base_cmd(ctx, task, brief, extra_dirs=(), extra_args=()):
    name = task["project"]
    cmd = [claude_bin(), "-p", None, "--output-format", "json",
           "--max-budget-usd", str(brief.get("budget_usd", 5)),
           "--max-turns", str(ctx.setting(name, "max_turns", 250)),
           "--permission-mode", ctx.setting(name, "permission_mode", "acceptEdits"),
           "--settings", hook_settings(ctx, name),
           "--append-system-prompt", HEADLESS_NOTE]
    model = ctx.setting(name, "model")
    if model:
        cmd += ["--model", model]
    for d in extra_dirs:
        cmd += ["--add-dir", str(d)]
    cmd += list(extra_args)
    cmd += ["--allowedTools", *build_tools(ctx, name, brief)]   # variadic: keep it last
    return cmd


def start(ctx, task, prompt, cmd, cwd, dry_run=False):
    cmd = [prompt if c is None else c for c in cmd]
    rundir = ctx.home / "runs" / today()
    rundir.mkdir(parents=True, exist_ok=True)
    n = len(task["runs"]) + 1
    out, err = rundir / f"{task['id']}.{n}.json", rundir / f"{task['id']}.{n}.err"
    if dry_run:
        shown = [c if len(c) < 160 else c[:157] + "..." for c in cmd]
        print(f"[dry-run] cd {cwd}\n  " + " ".join(json.dumps(c) if " " in c else c for c in shown))
        return None
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=open(out, "w"), stderr=open(err, "w"),
                            stdin=subprocess.DEVNULL, start_new_session=True)
    task["runs"].append({"n": n, "pid": proc.pid, "started": now(), "out": str(out.relative_to(ctx.home)),
                         "err": str(err.relative_to(ctx.home)), "finished": None})
    task["status"], task["cwd"] = "running", str(cwd)
    return proc


# ---------------------------------------------------------------- dispatch / resume

def cmd_dispatch(ctx, a):
    board = ctx.load_board()
    busy = {t["project"] for t in board["tasks"] if t["status"] in STATUSES_ACTIVE}
    procs = []
    for task in board["tasks"]:
        if task["status"] != "queued" or (a.only and task["id"] != a.only):
            continue
        if task["project"] in busy:
            print(f"wait    {task['id']}: {task['project']} already has an active run")
            continue
        brief = yaml.safe_load((ctx.home / task["brief"]).read_text())
        log_path = ctx.home / "runs" / today() / f"{task['id']}.setup.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            if a.dry_run:
                cwd, branch = ctx.project_path(task["project"]), f"agent/{task['slug']}"
            else:
                with open(log_path, "a") as log:
                    cwd, branch = prepare_cwd(ctx, task, log)
        except RuntimeError as e:
            task["status"], task["report"] = "failed", {"status": "failed", "reason": str(e)}
            print(f"failed  {task['id']}: {e}")
            continue
        extra = [ctx.project_path(task["about"])] if task.get("about") in ctx.cfg["projects"] else []
        proc = start(ctx, task, build_prompt(ctx, task, brief), base_cmd(ctx, task, brief, extra), cwd, a.dry_run)
        if a.dry_run:
            busy.add(task["project"])
        if proc:
            task["branch"] = branch
            busy.add(task["project"])
            procs.append(proc)
            print(f"started {task['id']} (pid {proc.pid}) in {cwd}")
    ctx.save_board(board)
    if a.wait and procs:
        wait_all(procs)
        cmd_collect(ctx, a)


def cmd_resume(ctx, a):
    board = ctx.load_board()
    task = find(board, a.id)
    if task["status"] == "running":
        sys.exit(f"{a.id} is still running")
    if not task.get("session_id") or not task.get("cwd"):
        sys.exit(f"{a.id} has no session to resume; dispatch it instead")
    brief = yaml.safe_load((ctx.home / task["brief"]).read_text())
    prompt = ("The owner answered the decision cards from the last run:\n\n" + a.answers +
              "\n\nRecord the answers where the project keeps decisions, then continue from the stage reached. "
              "End with a new run report.")
    extra = [ctx.project_path(task["about"])] if task.get("about") in ctx.cfg["projects"] else []
    cmd = base_cmd(ctx, task, brief, extra, ["--resume", task["session_id"]])
    task.setdefault("answers", []).append({"at": now(), "text": a.answers})
    proc = start(ctx, task, prompt, cmd, Path(task["cwd"]))
    ctx.save_board(board)
    print(f"resumed {a.id} (pid {proc.pid})")
    if a.wait:
        wait_all([proc])
        cmd_collect(ctx, a)


def wait_all(procs):
    for p in procs:
        p.wait()


# ---------------------------------------------------------------- collect

def pid_alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:  # a finished child of this process is a zombie until reaped
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == 0
    except ChildProcessError:
        return True


def parse_report(text):
    """Pull the run report out of the lead's final message."""
    if not text:
        return None
    blocks = re.findall(r"```(?:ya?ml|text)?\s*\n(.*?)```", text, re.S)
    candidates = [b for b in blocks if re.search(r"^status:", b, re.M)]
    if not candidates:
        m = list(re.finditer(r"^status:", text, re.M))
        candidates = [text[m[-1].start():]] if m else []
    for c in reversed(candidates):
        try:
            data = yaml.safe_load(c)
        except yaml.YAMLError:
            continue
        if isinstance(data, dict) and str(data.get("status")).split()[0] in REPORT_STATUSES:
            data["status"] = str(data["status"]).split()[0]
            return data
    return None


def run_minutes(run):
    try:
        return (dt.datetime.now() - dt.datetime.fromisoformat(run["started"])).total_seconds() / 60
    except (KeyError, TypeError, ValueError):
        return 0.0


def card(question, options, recommendation, default="Stays stopped."):
    return {"question": question, "options": options, "recommendation": recommendation, "default_if_no_answer": default}


def verify_checks(ctx, task):
    """Run the project's checks from projects.yaml in the run's folder, independently of the lead.

    Only projects.yaml is used, never a list from the project's own files: an agent can edit those, and
    the harness runs its checks without the run's tool limits.
    """
    name = task["project"]
    cmds = list(ctx.setting(name, "checks", []) or [])
    if not cmds:
        return {"status": "not_configured", "at": now()}
    cwd = Path(task.get("cwd") or "")
    if not task.get("cwd") or not cwd.is_dir():
        return {"status": "skipped", "reason": f"run folder missing: {cwd}", "at": now()}
    n = len(task.get("runs") or []) or 1
    log_path = ctx.home / "runs" / today() / f"{task['id']}.{n}.checks.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    limit = float(ctx.setting(name, "check_timeout_minutes", 20)) * 60
    results = {}
    with open(log_path, "a") as log:
        for c in cmds:
            log.write(f"\n$ {c}\n")
            log.flush()
            try:
                r = subprocess.run(c, shell=True, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, timeout=limit)
                results[c] = "pass" if r.returncode == 0 else f"fail (exit {r.returncode})"
            except subprocess.TimeoutExpired:
                results[c] = f"fail (over {limit / 60:.0f} min)"
    ok = all(v == "pass" for v in results.values())
    return {"status": "pass" if ok else "fail", "results": results, "log": str(log_path.relative_to(ctx.home)), "at": now()}


def should_verify(report):
    """Verify when the run claims to be done or reports check results (a build or fix reached completion)."""
    if not isinstance(report, dict):
        return False
    return report.get("status") == "done" or bool(report.get("checks"))


def apply_verification(task, result):
    task["harness_checks"] = result
    report = task.get("report") or {}
    if result.get("status") != "fail":
        return
    failed = [c for c, v in result["results"].items() if v != "pass"]
    claimed = report.get("checks")
    c = card(f"The orchestrator re-ran the checks and these failed: {', '.join(failed)}. The run reported "
             f"{claimed if claimed else 'no check results'}. The cause may be the code or the environment "
             f"(for example a database that is not running); the log is {result['log']}. Resume the run to fix it?",
             ["resume: make the failing checks pass", "I will look at the log first"],
             "resume: make the failing checks pass")
    report["status"] = "needs_decision"
    report["decision_cards"] = [c] + list(report.get("decision_cards") or [])
    task["status"], task["report"] = "needs_decision", report


def cmd_collect(ctx, a=None):
    board = ctx.load_board()
    changed = 0
    for task in board["tasks"]:
        if task["status"] != "running" or not task["runs"]:
            continue
        run = task["runs"][-1]
        if pid_alive(run["pid"]):
            limit = float(ctx.setting(task["project"], "timeout_minutes", 180))
            if run_minutes(run) <= limit:
                continue
            try:
                os.killpg(run["pid"], signal.SIGTERM)
            except (ProcessLookupError, PermissionError):
                pass
            run["finished"], run["timed_out"] = now(), True
            task["status"], task["report"] = "failed", {
                "status": "failed",
                "reason": f"the run passed its {limit:.0f}-minute limit and was stopped; its work so far is in {task.get('cwd')}"}
            changed += 1
            print(f"{'failed':<15} {task['id']}  (timed out)")
            continue
        run["finished"] = now()
        out = ctx.home / run["out"]
        try:
            res = json.loads(out.read_text())
        except (OSError, json.JSONDecodeError):
            err = (ctx.home / run["err"]).read_text()[-400:] if (ctx.home / run["err"]).exists() else ""
            task["status"], task["report"] = "failed", {"status": "failed", "reason": f"no JSON output. {err.strip()}"}
            changed += 1
            continue
        task["session_id"] = res.get("session_id") or task.get("session_id")
        task["cost_usd"] = round(task.get("cost_usd", 0) + (res.get("total_cost_usd") or 0), 4)
        run["subtype"] = res.get("subtype")
        report = parse_report(res.get("result", ""))
        run["report_found"] = bool(report)
        sub = str(res.get("subtype") or "")
        if report:
            task["status"], task["report"] = report["status"], report
            if should_verify(report) and not getattr(a, "no_verify", False):
                print(f"verifying      {task['id']}: running the project's checks")
                apply_verification(task, verify_checks(ctx, task))
        elif "max_turns" in sub:
            task["status"], task["report"] = "needs_decision", {"status": "needs_decision", "decision_cards": [card(
                "The run used all of its turns before finishing. Resume it, or stop?",
                ["resume", "stop"], "resume")]}
        elif "budget" in sub:
            task["status"], task["report"] = "needs_decision", {"status": "needs_decision", "decision_cards": [{
                "question": "The run hit its budget before finishing. Raise the budget and resume, or stop?",
                "options": ["resume with a higher budget", "stop"], "recommendation": "resume with a higher budget",
                "default_if_no_answer": "Stays stopped."}]}
        elif res.get("is_error") or sub.startswith("error"):
            task["status"], task["report"] = "failed", {"status": "failed", "reason": sub or "error"}
        else:
            task["status"], task["report"] = "needs_decision", {
                "status": "needs_decision", "reason": "the run ended without a run report; read its last message",
                "last_message": (res.get("result") or "")[-1500:]}
        changed += 1
        print(f"{task['status']:<15} {task['id']}  (${task['cost_usd']:.2f})")
    ctx.save_board(board)
    if not changed:
        print("nothing new")


# ---------------------------------------------------------------- digest / status / close

def rel(ctx, p):
    if not p:
        return None
    try:
        return os.path.relpath(Path(p), ctx.home / "digest")
    except ValueError:
        return str(p)


def harness_line(t):
    h = t.get("harness_checks") or {}
    if not h:
        return None
    if h.get("status") == "not_configured":
        return "orchestrator checks: none configured in projects.yaml"
    if h.get("status") == "skipped":
        return f"orchestrator checks: skipped ({h.get('reason')})"
    return f"orchestrator checks: {h['status']}"


def qa_count(value):
    m = re.match(r"\s*(\d+)", str(value)) if value is not None else None
    return int(m.group(1)) if m else None


def metrics(tasks, since=None):
    rows = [t for t in tasks if t.get("runs") and (since is None or str(t["runs"][0].get("started", "")) >= since)]
    runs = [r for t in rows for r in t["runs"] if r.get("finished")]
    finished = [t for t in rows if t["status"] in ("done", "closed")]
    qa = [q for q in (qa_count((t.get("report") or {}).get("qa_rounds")) for t in rows) if q is not None]
    cards = sum(len((t.get("report") or {}).get("decision_cards") or []) for t in rows)
    harness = [((t.get("harness_checks") or {}).get("status")) for t in rows]
    cost = sum(t.get("cost_usd", 0) or 0 for t in rows)
    return {
        "Tasks run": len(rows),
        "Done or closed": len(finished),
        "Waiting on you / failed": f"{sum(t['status'] == 'needs_decision' for t in rows)} / {sum(t['status'] == 'failed' for t in rows)}",
        "Spent": f"${cost:.2f}",
        "Cost per done or closed task": f"${cost / len(finished):.2f}" if finished else "n/a",
        "QA rounds per task (avg)": f"{sum(qa) / len(qa):.1f}" if qa else "n/a",
        "Decision cards per task": f"{cards / len(rows):.1f}" if rows else "n/a",
        "Runs that ended without a run report": f"{sum(r.get('report_found') is False for r in runs)} of {len(runs)}",
        "Runs stopped at the time limit": sum(bool(r.get("timed_out")) for r in runs),
        "Orchestrator checks: pass / fail / not configured": (
            f"{harness.count('pass')} / {harness.count('fail')} / {harness.count('not_configured')}"),
    }


def metrics_table(board):
    week = (dt.date.today() - dt.timedelta(days=7)).isoformat()
    recent, total = metrics(board["tasks"], week), metrics(board["tasks"])
    L = ["## Metrics", "", "| | Last 7 days | All time |", "|---|---|---|"]
    L += [f"| {k} | {recent[k]} | {total[k]} |" for k in total]
    return L + [""]


def cmd_verify(ctx, a):
    board = ctx.load_board()
    t = find(board, a.id)
    if t["status"] == "running":
        sys.exit(f"{a.id} is still running")
    result = verify_checks(ctx, t)
    if t.get("report"):
        apply_verification(t, result)
    else:
        t["harness_checks"] = result
    ctx.save_board(board)
    print(f"{result['status']:<15} {a.id}" + (f"  log: {result['log']}" if result.get("log") else ""))
    for c, v in (result.get("results") or {}).items():
        print(f"  {v:<16} {c}")


def cmd_digest(ctx, a):
    cmd_collect(ctx, a)
    board = ctx.load_board()
    day = a.date or today()
    groups = {k: [] for k in ("needs_decision", "done", "failed", "running", "queued")}
    for t in board["tasks"]:
        if t["status"] in groups:
            groups[t["status"]].append(t)
    spent = sum(t.get("cost_usd", 0) for t in board["tasks"] if (t.get("runs") or [{}])[-1].get("started", "").startswith(day))
    L = [f"# Review window: {day}", "",
         f"Needs you: {len(groups['needs_decision'])} · Done: {len(groups['done'])} · Failed: {len(groups['failed'])} · "
         f"Running: {len(groups['running'])} · Queued: {len(groups['queued'])} · Spent today: ${spent:.2f}", ""]
    if groups["needs_decision"]:
        L += ["## Needs you", "",
              "Answer with `python3 launch.py resume <id> \"<answers>\"`, or tell the orchestrator session.", ""]
        for t in groups["needs_decision"]:
            r = t.get("report") or {}
            L.append(f"### {t['id']}")
            L.append(f"{t['project']}/{t['lane']}: {t['goal']}  ")
            if r.get("stage_reached"):
                L.append(f"Stopped at: {r['stage_reached']}  ")
            if r.get("reason"):
                L.append(f"Why: {r['reason']}  ")
            if harness_line(t):
                L.append(harness_line(t) + "  ")
            for i, c in enumerate(r.get("decision_cards") or [], 1):
                if not isinstance(c, dict):
                    L.append(f"{i}. {c}")
                    continue
                opts = " / ".join(str(o) for o in c.get("options") or [])
                L.append(f"{i}. **{c.get('question')}** Options: {opts}. Recommended: {c.get('recommendation')}. "
                         f"If no answer: {c.get('default_if_no_answer')}")
            if r.get("last_message"):
                L += ["", "> " + r["last_message"].strip().replace("\n", "\n> ")]
            L.append("")
    if groups["done"]:
        L += ["## Done", ""]
        for t in groups["done"]:
            r = t.get("report") or {}
            bits = [f"**{t['id']}**: {t['goal']}"]
            for key in ("output", "pr", "branch"):
                if r.get(key) and r[key] != "none":
                    bits.append(f"{key}: {r[key]}")
            if t.get("cwd") and t.get("branch"):
                bits.append(f"worktree: [{Path(t['cwd']).name}]({rel(ctx, t['cwd'])})")
            checks = r.get("checks")
            if isinstance(checks, dict) and checks:
                bits.append("checks: " + ", ".join(f"{k}={v}" for k, v in checks.items()))
            elif checks:
                bits.append(f"checks: {checks}")
            if harness_line(t):
                bits.append(harness_line(t))
            bits.append(f"${t.get('cost_usd', 0):.2f}")
            L.append("- " + " · ".join(bits))
        L.append("")
    if groups["failed"]:
        L += ["## Failed", ""]
        for t in groups["failed"]:
            r = t.get("report") or {}
            err = t["runs"][-1]["err"] if t.get("runs") else None
            L.append(f"- **{t['id']}**: {r.get('reason', 'see the run output')}" + (f" · [stderr]({rel(ctx, ctx.home / err)})" if err else ""))
        L.append("")
    for key, title in (("running", "Running"), ("queued", "Queued")):
        if groups[key]:
            L += [f"## {title}", ""] + [f"- {t['id']}: {t['goal']}" for t in groups[key]] + [""]
    L += metrics_table(board)
    path = ctx.home / "digest" / f"{day}.md"
    path.write_text("\n".join(L).rstrip() + "\n")
    print(f"wrote {path.relative_to(ctx.home)}")


def cmd_status(ctx, a):
    board = ctx.load_board()
    if not board["tasks"]:
        print("board is empty")
    for t in board["tasks"]:
        print(f"{t['status']:<15} {t['id']:<60} {t['project']}/{t['lane']}  ${t.get('cost_usd', 0):.2f}")


def cmd_close(ctx, a):
    board = ctx.load_board()
    t = find(board, a.id)
    if t["status"] == "running":
        sys.exit("still running; cancel it first")
    if a.remove_worktree and t.get("cwd") and t.get("branch"):
        r = git(ctx.project_path(t["project"]), "worktree", "remove", t["cwd"], check=False)
        if r.returncode:
            print(f"kept worktree {t['cwd']}: it has uncommitted changes (commit, copy or discard them first)")
        else:
            print(f"removed worktree {t['cwd']}")
    t["status"], t["closed"] = "closed", now()
    ctx.save_board(board)
    print(f"closed {a.id}")


def cmd_cancel(ctx, a):
    board = ctx.load_board()
    t = find(board, a.id)
    if t["status"] == "running" and t["runs"]:
        try:
            os.killpg(t["runs"][-1]["pid"], signal.SIGTERM)
        except ProcessLookupError:
            pass
    t["status"] = "cancelled"
    ctx.save_board(board)
    print(f"cancelled {a.id}")


# ---------------------------------------------------------------- overview

ASSESS_STAGES = {
    "checkpoint-1-solution-selection": ("needs_you", "choose a solution (Checkpoint 1)"),
    "gate-a": ("needs_you", "approve the benefits and success metrics (Gate A)"),
}
ROADMAP_BUCKETS = [
    ("needs_you", "Waiting on you"),
    ("next", "Next up"),
    ("follow_up", "Follow-ups on shipped work"),
    ("backlog", "Backlog"),
    ("other", "Other open items"),
    ("parked", "Parked"),
    ("closed", "Closed"),
]


def plain(text):
    return re.sub(r"\s+", " ", re.sub(r"[*`]", "", text or "")).strip()


def clauses(text):
    """Split on '. ' and '; ' outside parentheses."""
    t, out, depth, start = plain(text), [], 0, 0
    for i, ch in enumerate(t):
        depth += (ch == "(") - (ch == ")")
        if depth <= 0 and ch in ".;" and t[i + 1:i + 2] == " " and i and t[i - 1].isalnum() | (t[i - 1] == ")"):
            out.append(t[start:i].strip())
            start = i + 2
    out.append(t[start:].strip().rstrip("."))
    return [c for c in out if c]


def shorten(t, n):
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def first_clause(text, n, containing=None):
    parts = clauses(text) or [""]
    pick = next((c for c in parts if containing and containing in c.lower()), parts[0])
    return shorten(pick, n)


def item_name(text, n=70):
    return shorten(re.sub(r"\s*\([^()]*\)\s*$", "", plain(text)), n)


def link(ctx, path, label=None):
    return f"[{label or Path(path).name}](<{rel(ctx, path)}>)"


def md_table(lines):
    rows = [[c.strip() for c in l.strip().strip("|").split("|")] for l in lines if l.strip().startswith("|")]
    rows = [r for r in rows if not all(set(c) <= set("-: ") for c in r)]
    return rows[1:] if rows else []


def md_section(text, heading):
    m = re.search(rf"^#+\s*{re.escape(heading)}\s*$", text, re.M)
    if not m:
        return ""
    rest = text[m.end():]
    nxt = re.search(r"^#{1,%d}\s" % len(re.match(r"#+", text[m.start():]).group()), rest, re.M)
    return rest[:nxt.start()] if nxt else rest


def classify_roadmap(state, action):
    s, a = plain(state).lower(), plain(action).lower()
    if "parked" in s or "on hold" in s:
        return "parked"
    if "awaiting" in s or "pending approval" in s:
        return "needs_you"
    if "build next" in a or "build next" in s:
        return "next"
    if s.startswith("closed"):
        return "closed"
    if any(k in s for k in ("released", "shipped", "implemented", "complete")):
        return "follow_up"
    if any(k in s for k in ("backlog", "proposed", "not scoped", "requirements scoped", "not part of")):
        return "backlog"
    return "other"


def git_line(repo):
    if not (repo / ".git").exists():
        return "Git: not a git repository"
    if not has_commits(repo):
        return "Git: no commits yet"
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False).stdout.strip()
    last = git(repo, "log", "-1", "--format=%cs %s", check=False).stdout.strip()
    dirty = [l for l in git(repo, "status", "--porcelain", check=False).stdout.splitlines() if l.strip()]
    agents = [b.strip(" *+") for b in git(repo, "branch", "--list", "agent/*", check=False).stdout.splitlines()]
    bits = [f"on `{branch}`", f"last commit {last[:10]}: {first_clause(last[11:], 70)}"]
    bits.append(f"{len(dirty)} uncommitted change{'s' * (len(dirty) != 1)}" if dirty else "clean")
    if agents:
        bits.append(f"{len(agents)} agent branch{'es' * (len(agents) != 1)}")
    return "Git: " + " · ".join(bits)


def overview_roadmap(ctx, root, src, waiting):
    path = root / src["path"]
    if not path.exists():
        return [f"No status file yet: `{src['path']}`."]
    text = path.read_text()
    m = re.search(r"Last reviewed:\s*\**\s*(\d{4}-\d{2}-\d{2})", text)
    L = [f"Source: {link(ctx, path)}" + (f", last reviewed {m.group(1)}" if m else "")]
    buckets = {k: [] for k, _ in ROADMAP_BUCKETS}
    for row in md_table(md_section(text, src.get("section", "Roadmap")).splitlines()):
        row += [""] * (3 - len(row))
        buckets[classify_roadmap(row[1], row[2])].append(row)
    for key, title in ROADMAP_BUCKETS:
        rows = buckets[key]
        if not rows:
            continue
        if key == "closed":
            L.append(f"- **{title}:** " + "; ".join(item_name(r[0], 60) for r in rows))
            continue
        L += ["", f"**{title}**"]
        for name, state, action in (r[:3] for r in rows):
            what = first_clause(state, 90, containing="awaiting" if key == "needs_you" else "parked" if key == "parked" else None)
            line = f"- {item_name(name)}: {what}"
            if action and key != "parked":
                line += f". Next: {first_clause(action, 110)}"
            L.append(line)
            if key == "needs_you":
                waiting.append(f"{item_name(name)}: {what}")
    return L


def overview_lead(ctx, root, src, waiting):
    path = root / src["path"]
    design = [p for p in (root / "design").glob("*") if p.is_file() and p.name not in ("README.md", ".DS_Store", ".gitkeep")]
    L = [f"Wireframes in `design/`: {len(design) or 'none yet'}"]
    if not path.exists():
        return L + [f"No status file yet: the first `/lead` run creates `{src['path']}`."]
    text = path.read_text()
    L.insert(0, f"Source: {link(ctx, path)}")
    pending, approved = [], []
    for row in md_table(text.split("\n## ")[0].splitlines()):
        if len(row) >= 3:
            (approved if re.match(r"\d{4}-\d{2}-\d{2}", row[2]) else pending).append(f"{row[0]} v{row[1]}")
    if approved:
        L.append("Approved: " + ", ".join(approved))
    if pending:
        L += ["", "**Waiting on you**"] + [f"- approve {p}" for p in pending]
        waiting += [f"approve {p}" for p in pending]
    built = md_table(md_section(text, "Built").splitlines())
    if built:
        L += ["", "**Recently built**"] + [f"- {r[0]}: {first_clause(r[1], 80)}" for r in built[-3:]]
    opened = [l[2:].strip() for l in md_section(text, "Open").splitlines() if l.startswith("- ")]
    if opened:
        L += ["", "**Open**"] + [f"- {first_clause(o, 120)}" for o in opened]
    return L


def overview_assessment(ctx, root, src, waiting):
    base = root / src.get("path", "projects")
    L = [f"Source: {link(ctx, base, 'projects/')}"]
    for d in sorted(p for p in base.iterdir() if p.is_dir()) if base.exists() else []:
        state_p = d / "state.yaml"
        if state_p.exists():
            st = yaml.safe_load(state_p.read_text()) or {}
            stage = str(st.get("stage", "unknown"))
            kind, what = ASSESS_STAGES.get(stage, ("running", f"in progress at `{stage}`"))
            line = f"- {d.name}: " + (f"**waiting on you**: {what}" if kind == "needs_you" else what)
            if st.get("selected_solution"):
                line += f". Selected: {first_clause(str(st['selected_solution']), 80)}"
            L.append(line)
            if kind == "needs_you":
                waiting.append(f"{d.name}: {what}")
        elif (d / "assessment.md").exists():
            L.append(f"- {d.name}: approved at Gate A, package ready ({link(ctx, d / 'assessment.md')})")
    return L


OVERVIEW_KINDS = {"roadmap-table": overview_roadmap, "lead-status": overview_lead,
                  "assessment-ideas": overview_assessment}


def cmd_overview(ctx, a):
    board = ctx.load_board()
    assess_root = ctx.project_path("assessment") if "assessment" in ctx.cfg["projects"] else None
    sections, all_waiting = [], []
    for name, p in ctx.cfg["projects"].items():
        root = ctx.project_path(name)
        waiting = []
        L = [f"## {name}", "", git_line(root)]
        src = p.get("status")
        if src and src.get("kind") in OVERVIEW_KINDS:
            L += [""] + OVERVIEW_KINDS[src["kind"]](ctx, root, src, waiting)
        tasks = [t for t in board["tasks"] if t["status"] in STATUSES_OPEN
                 and (t["project"] == name and not t.get("about") or t.get("about") == name)]
        if tasks:
            L += ["", "**On the board**"] + [f"- {t['status']}: {t['id']}" for t in tasks]
            waiting += [f"decision card on {t['id']}" for t in tasks if t["status"] == "needs_decision"]
        if assess_root and name != "assessment":
            answers = sorted((assess_root / "projects" / name / "research").glob("*.md"), reverse=True)
            if answers:
                L += ["", "**Research answers**"] + [f"- {link(ctx, f)}" for f in answers[:3]]
        all_waiting += [f"{name}: {w}" for w in waiting]
        sections.append(L)
    L = [f"# Overview: {now().replace('T', ' ')[:16]}", "",
         "Built by `launch.py overview` from each project's own status file. Read only; no agent was run.", ""]
    L += ["## Waiting on you", ""] + ([f"- {w}" for w in all_waiting] or ["- Nothing."]) + [""]
    for s in sections:
        L += s + [""]
    out = "\n".join(L).rstrip() + "\n"
    path = ctx.home / "digest" / "overview.md"
    path.write_text(out)
    if not a.quiet:
        print(out)
    print(f"wrote {path.relative_to(ctx.home)}")


# ---------------------------------------------------------------- stamp

CORE_AGENTS = ["product-manager", "architect", "engineer", "qa-engineer"]


def cmd_stamp(ctx, a):
    kit = HERE / "kit"
    dest = ctx.project_path(a.project)
    title = a.title or a.project.capitalize()
    agents = CORE_AGENTS + [x for x in (a.add or "").split(",") if x]
    dest.mkdir(parents=True, exist_ok=True)
    if not (dest / ".git").exists():
        git(dest.parent, "init", "-q", str(dest))
        git(dest, "symbolic-ref", "HEAD", "refs/heads/main")
    created = []

    def put(src, rel_dst, text=None):
        p = dest / rel_dst
        if p.exists() and not a.force:
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        if text is None:
            shutil.copy2(src, p)
        else:
            p.write_text(text)
        created.append(rel_dst)

    refs_skills, refs_templates = {"claim-tagging"}, set()
    for name in agents:
        src = kit / "agents" / f"{name}.md"
        if not src.exists():
            sys.exit(f"kit has no agent {name}")
        body = src.read_text()
        refs_skills |= set(re.findall(r"skills/([a-z-]+)/SKILL\.md", body))
        refs_templates |= set(re.findall(r"templates/([a-z-]+\.(?:md|json))", body))
        put(src, f".claude/agents/{name}.md")
    for src in (kit / "project").rglob("*.md"):            # templates the /lead skeleton names (plan.md, slices.json)
        refs_templates |= set(re.findall(r"templates/([a-z-]+\.(?:md|json))", src.read_text()))
    refs_templates = {t for t in refs_templates if (kit / "templates" / t).exists()}
    for s in sorted(refs_skills):
        put(kit / "skills" / s / "SKILL.md", f"skills/{s}/SKILL.md")
    for t in sorted(refs_templates):
        put(kit / "templates" / t, f"templates/{t}")
    for c in ("principles.md", "glossary.md"):
        put(kit / "constitution" / c, f"constitution/{c}")
    skel = kit / "project"
    for src in sorted(skel.rglob("*")):
        if src.is_file() and src.name != ".DS_Store":
            relp = src.relative_to(skel).as_posix()
            if relp.endswith(".tmpl"):
                put(src, relp[:-5], src.read_text().replace("{{PROJECT}}", title).replace("{{SLUG}}", a.project))
            else:
                put(src, relp)
    print(f"stamped {dest.name}: {len(created)} files" + ("" if created else " (all present; use --force to overwrite)"))
    for c in created:
        print("  +", c)


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--home", default=str(HERE))
    ap.add_argument("--config", default=str(HERE / "projects.yaml"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new")
    p.add_argument("project"); p.add_argument("lane"); p.add_argument("goal")
    p.add_argument("--pre-approve"); p.add_argument("--decision", action="append")
    p.add_argument("--git", choices=["none", "branch-and-draft-pr"]); p.add_argument("--budget", type=float)
    p.add_argument("--about")
    p.add_argument("--done-when", action="append", help="the finish line, one checkable condition per flag")
    p.add_argument("--out-of-scope", action="append", help="what the run must not touch, one per flag")
    p = sub.add_parser("dispatch")
    p.add_argument("--wait", action="store_true"); p.add_argument("--dry-run", action="store_true"); p.add_argument("--only")
    p.add_argument("--no-verify", action="store_true", help="with --wait: skip the orchestrator's own checks")
    p = sub.add_parser("collect"); p.add_argument("--no-verify", action="store_true")
    p = sub.add_parser("resume")
    p.add_argument("id"); p.add_argument("answers"); p.add_argument("--wait", action="store_true")
    p.add_argument("--no-verify", action="store_true")
    p = sub.add_parser("digest"); p.add_argument("--date"); p.add_argument("--no-verify", action="store_true")
    p = sub.add_parser("verify"); p.add_argument("id")
    sub.add_parser("status")
    p = sub.add_parser("overview"); p.add_argument("--quiet", action="store_true", help="only write the file")
    p = sub.add_parser("close"); p.add_argument("id"); p.add_argument("--remove-worktree", action="store_true")
    p = sub.add_parser("cancel"); p.add_argument("id")
    p = sub.add_parser("stamp")
    p.add_argument("project"); p.add_argument("--title"); p.add_argument("--add", help="extra kit agents, comma-separated")
    p.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    ctx = Ctx(a.home, a.config)
    {"new": cmd_new, "dispatch": cmd_dispatch, "collect": cmd_collect, "resume": cmd_resume, "digest": cmd_digest,
     "status": cmd_status, "overview": cmd_overview, "close": cmd_close, "cancel": cmd_cancel, "stamp": cmd_stamp,
     "verify": cmd_verify}[a.cmd](ctx, a)


if __name__ == "__main__":
    main()
