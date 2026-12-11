"""panteon - the SIMARGL pantheon in one install.

  panteon status [--offline] [--json]      every copy of every tool on this computer, against PyPI
  panteon update [-y] [--dry-run] [--only a,b]   bring each copy up to PyPI's latest, the way it
                                                 was installed (pip, venv, conda, pipx)
  panteon doctor [--json]                  what this computer has and lacks: environments, PATH, git,
                                           Ollama's models by class, autostart of vyrii / syryn, ports
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys

from . import __version__
from .envs import discover
from .pypi import latest as pypi_latest
from .pypi import newer
from .tools import BY_PACKAGE, PACKAGES, TOOLS, norm
from .update import plan, running_pages

HOW = {
    "pipx": "pipx",
    "venv": "venv (pip)",
    "conda": "conda env (pip)",
    "system": "Python (pip)",
    "managed": "system Python managed by the OS (PEP 668)",
    "?": "unreadable",
}


def _out(text: str = "") -> None:
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    sys.stdout.write(text.encode(enc, "replace").decode(enc, "replace") + "\n")
    sys.stdout.flush()          # before pip's own output, which a child writes straight to the console


def _shell(argv: list) -> str:
    return " ".join(f'"{a}"' if " " in str(a) else str(a) for a in argv)


def _gather(offline: bool):
    envs = discover()
    latest = {} if offline else pypi_latest(PACKAGES)
    return envs, latest


def cmd_status(args) -> int:
    envs, latest = _gather(args.offline)
    if args.json:
        _out(json.dumps({
            "latest": latest,
            "environments": [{"label": e.label, "kind": e.kind, "python": e.python, "prefix": e.prefix,
                              "pipx": e.pipx_name, "found_by": e.found_by, "error": e.error,
                              "packages": e.packages} for e in envs]}, indent=1))
        return 0
    seen = set()
    for e in envs:
        _out(f"{e.label}   [{HOW.get(e.kind, e.kind)}; Python {e.version or '?'}]")
        _out(f"  python: {e.python}")
        if e.error:
            _out(f"  could not be read: {e.error}")
        for t in TOOLS:
            info = e.packages.get(norm(t.package))
            if not info:
                continue
            seen.add(t.package)
            lv = latest.get(t.package)
            mark = ""
            if info.get("editable"):
                mark = "editable: " + (info.get("source") or "")
            elif newer(lv, info["version"]):
                mark = f"-> {lv} on PyPI"
            elif lv:
                mark = "latest"
            _out(f"  {t.package:<18} {info['version']:<10} {mark}")
        _out()
    missing = [p for p in PACKAGES if p not in seen and _for_here(p)]
    if missing:
        _out("not installed: " + ", ".join(missing))
    pages = running_pages()
    if pages:
        _out("pages answering now: " + ", ".join(f"{p} :{port}" for p, port in pages))
    if not args.offline and not any(latest.values()):
        _out("PyPI did not answer: versions not compared (no network?)")
    return 0


def _for_here(package: str) -> bool:
    t = BY_PACKAGE[package]
    return not t.platforms or any(sys.platform.startswith(p) for p in t.platforms)


def cmd_update(args) -> int:
    only = {norm(x) for x in args.only.split(",") if x.strip()} if args.only else None
    envs, latest = _gather(False)
    if not any(latest.values()):
        _out("PyPI did not answer (no network?): nothing to compare, nothing updated.")
        return 1
    steps = plan(envs, latest, only)
    todo = [s for s in steps if s.command]
    for s in steps:
        if not (s.upgrades or s.skipped or s.blocked):
            continue
        _out(f"{s.env.label}   [{HOW.get(s.env.kind, s.env.kind)}]")
        for p, old, new in s.upgrades:
            _out(f"  {p:<18} {old} -> {new}")
        for p, why in s.skipped:
            _out(f"  {p:<18} skipped: {why}")
        if s.blocked:
            _out(f"  NOT UPDATED: {s.blocked}")
        if s.command:
            _out(f"  run: {_shell(s.command)}")
        _out()
    if not todo:
        _out("Everything that can be updated is up to date.")
        return 0
    pages = running_pages()
    if pages:
        _out("Running now (restart them after the update; on Windows stop them first, a running "
             "program cannot be replaced): " + ", ".join(f"{p} :{port}" for p, port in pages))
    if args.dry_run:
        return 0
    if not args.yes:
        try:
            ans = input(f"Update {sum(len(s.upgrades) for s in todo)} package(s) in "
                        f"{len(todo)} environment(s)? [y/N] ")
        except EOFError:
            ans = ""
        if ans.strip().lower() not in ("y", "yes", "т", "так"):
            _out("Nothing changed.")
            return 0
    failed = 0
    for s in todo:
        _out(f"== {s.env.label}")
        r = subprocess.run(s.command)
        if r.returncode != 0:
            failed += 1
            _out(f"!!! {s.env.label}: the update FAILED (exit {r.returncode})")
    _out("Done." if not failed else f"{failed} environment(s) failed - see above.")
    return 1 if failed else 0


MARK = {"ok": "ok  ", "note": "note", "warn": "WARN"}


def cmd_doctor(args) -> int:
    from . import doctor
    found = doctor.run()
    if args.json:
        _out(json.dumps([f.__dict__ for f in found], indent=1))
    else:
        section = None
        for f in found:
            if f.section != section:
                section = f.section
                _out(f"\n[{section}]")
            _out(f"  {MARK.get(f.level, f.level)}  {f.text}")
            if f.fix:
                _out(f"        -> {f.fix}")
        warns = sum(f.level == "warn" for f in found)
        notes = sum(f.level == "note" for f in found)
        _out(f"\n{warns} warning(s), {notes} note(s). Nothing was changed.")
    return 1 if any(f.level == "warn" for f in found) else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="panteon", description="The SIMARGL pantheon: status and update "
                                 "of every tool, however it was installed (pip, venv, conda, pipx).")
    ap.add_argument("--version", action="version", version=f"panteon {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status", help="every copy of every tool on this computer, against PyPI")
    s.add_argument("--offline", action="store_true", help="do not ask PyPI")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)
    u = sub.add_parser("update", help="bring each copy up to PyPI's latest, the way it was installed")
    u.add_argument("-y", "--yes", action="store_true", help="do not ask")
    u.add_argument("--dry-run", action="store_true", help="show the plan, run nothing")
    u.add_argument("--only", default="", metavar="A,B", help="only these packages")
    u.set_defaults(func=cmd_update)
    d = sub.add_parser("doctor", help="what this computer has and lacks for the pantheon (changes nothing)")
    d.add_argument("--json", action="store_true")
    d.set_defaults(func=cmd_doctor)
    args = ap.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
