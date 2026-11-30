#!/usr/bin/env python3
"""PreToolUse hook for headless runs: block the owner's hard stops at the tool call.

launch.py attaches this hook to every run with --settings. It reads the hook payload on stdin and
exits 2 (block, reason on stderr) when a Bash command would:
  - merge:            git merge, gh pr merge
  - push to a protected branch (the base branch, main, master), or force-push, delete a remote branch,
                      push tags or mirror
  - release or change a version: git tag <name>, gh release create/edit/upload/delete, npm|pnpm|yarn publish,
                      npm|pnpm|yarn version <bump>

The --allowedTools list is the first wall; this hook is the second, so a broad allow rule such as
Bash(git push:*) cannot reach main. Standard library only: it must run under any python3.

  guard_bash.py [--protect <branch>]...
"""
import json
import os
import re
import shlex
import subprocess
import sys

DEFAULT_PROTECTED = {"main", "master"}
SEPARATORS = re.compile(r"\|\||&&|;|\||\n|&")
GIT_OPTS_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
PUSH_BLOCKED_FLAGS = {"--force", "-f", "--mirror", "--tags", "--delete", "-d", "--prune", "--all"}


def tokens_of(segment):
    try:
        toks = shlex.split(segment, posix=True)
    except ValueError:
        toks = segment.split()
    while toks and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]):   # FOO=bar cmd
        toks = toks[1:]
    while toks and toks[0] in ("sudo", "command", "exec", "nohup", "time", "env"):
        toks = toks[1:]
        while toks and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]):
            toks = toks[1:]
    return toks


def current_branch(cwd):
    try:
        r = subprocess.run(["git", "-C", cwd, "rev-parse", "--abbrev-ref", "HEAD"],
                           capture_output=True, text=True, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def branch_name(ref, cwd):
    ref = ref.lstrip("+")
    for prefix in ("refs/heads/",):
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
    if ref in ("HEAD", "@"):
        return current_branch(cwd)
    return ref


def check_git(toks, cwd, protected):
    i = 1
    while i < len(toks) and toks[i].startswith("-"):
        opt = toks[i].split("=", 1)[0]
        if opt == "-C" and "=" not in toks[i] and i + 1 < len(toks):
            cwd = os.path.join(cwd, toks[i + 1])
        if opt in GIT_OPTS_WITH_VALUE and "=" not in toks[i]:
            i += 1
        i += 1
    if i >= len(toks):
        return None
    sub, args = toks[i], toks[i + 1:]
    if sub == "merge":
        return "merging is a hard stop for the owner (git merge)"
    if sub == "tag":
        listing = {"-l", "--list", "-n", "--contains", "--no-contains", "--points-at", "--merged", "--no-merged", "-v", "--verify"}
        if any(a in listing or a.startswith("-n") for a in args):
            return None
        if any(not a.startswith("-") for a in args) or {"-a", "-s", "-d", "--delete", "-f"} & set(args):
            return "tags mark releases and versions, which are hard stops for the owner (git tag)"
        return None
    if sub != "push":
        return None
    positional = []
    skip = False
    for a in args:
        if skip:
            skip = False
            continue
        flag = a.split("=", 1)[0]
        if flag in PUSH_BLOCKED_FLAGS or flag.startswith("--force") or (re.match(r"^-[a-zA-Z]+$", a) and ("f" in a[1:] or "d" in a[1:])):
            return f"'{a}' is not allowed in agent runs (force, delete, tags, mirror or prune push)"
        if flag in ("--repo", "--push-option", "-o", "--receive-pack", "--exec"):
            skip = "=" not in a
            continue
        if not a.startswith("-"):
            positional.append(a)
    refspecs = positional[1:]                      # the first positional is the remote
    if not refspecs:
        branch = current_branch(cwd)
        if branch in protected:
            return f"pushing the current branch '{branch}' is a hard stop for the owner"
        return None
    for spec in refspecs:
        if spec.startswith("+"):
            return f"'{spec}' is a force push"
        if spec.startswith(":"):
            return f"'{spec}' deletes a remote branch"
        dest = spec.split(":", 1)[1] if ":" in spec else spec
        name = branch_name(dest, cwd)
        if name in protected or dest.startswith("refs/tags/"):
            return f"pushing to '{name or dest}' is a hard stop for the owner; push the agent/<slug> branch instead"
    return None


def check_segment(segment, cwd, protected, depth=0):
    toks = tokens_of(segment)
    if not toks:
        return None
    prog = os.path.basename(toks[0])
    if prog in ("bash", "sh", "zsh") and "-c" in toks and depth < 3:
        k = toks.index("-c")
        if k + 1 < len(toks):
            return check_command(toks[k + 1], cwd, protected, depth + 1)
    if prog == "eval" and depth < 3:
        return check_command(" ".join(toks[1:]), cwd, protected, depth + 1)
    if prog == "git":
        return check_git(toks, cwd, protected)
    if prog == "gh" and len(toks) >= 3:
        if toks[1] == "pr" and toks[2] == "merge":
            return "merging is a hard stop for the owner (gh pr merge)"
        if toks[1] == "release" and toks[2] in ("create", "edit", "upload", "delete", "delete-asset"):
            return "releases are a hard stop for the owner (gh release)"
        if toks[1] == "api" and re.search(r"/merges?\b|/pulls/\d+/merge|/releases", " ".join(toks[2:])):
            return "merging or releasing through gh api is a hard stop for the owner"
    if prog in ("npm", "pnpm", "yarn") and len(toks) >= 2:
        if toks[1] == "publish":
            return f"publishing is a hard stop for the owner ({prog} publish)"
        if toks[1] == "version" and any(not t.startswith("-") for t in toks[2:]):
            return f"changing the version is a hard stop for the owner ({prog} version)"
    return None


def check_command(command, cwd, protected, depth=0):
    for seg in SEPARATORS.split(command or ""):
        reason = check_segment(seg.strip(), cwd, protected, depth)
        if reason:
            return reason
    return None


def main(argv):
    protected = set(DEFAULT_PROTECTED)
    for i, a in enumerate(argv):
        if a == "--protect" and i + 1 < len(argv):
            protected.add(argv[i + 1])
    try:
        payload = json.load(sys.stdin)
    except (ValueError, OSError):
        print("guard_bash: unreadable hook input; blocking to be safe", file=sys.stderr)
        return 2
    if payload.get("tool_name") not in (None, "Bash"):
        return 0
    command = (payload.get("tool_input") or {}).get("command", "")
    cwd = payload.get("cwd") or os.getcwd()
    try:
        reason = check_command(command, cwd, protected)
    except Exception as e:   # fail closed: a guard that crashes must not let the command through
        reason = f"guard error ({e.__class__.__name__}); blocked to be safe"
    if reason:
        print(f"Blocked by the orchestrator's hard-stop guard: {reason}. Do not retry or work around it: "
              "if the task needs this, stop with a decision card for the owner.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
