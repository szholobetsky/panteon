"""panteon install: puts in what this computer lacks, and nothing else.

A tool counts as present when its command runs (any copy on PATH, or in pipx's bin folder): a tool
installed on its own (`pipx install vyrii`, a venv on PATH, a developer's clone) is left alone.
Each lacking tool goes into the environment panteon itself runs in:

  pipx (`pipx install panteon` without --include-deps: the tools are in panteon's venv, their
        commands are not shown)
        in the venv, command hidden -> pipx inject --include-apps --force panteon <pkg...>
        not in the venv             -> pipx inject --include-apps panteon <pkg...>
        pipx keeps the record: `pipx uninstall panteon` takes the commands away again.
  venv / conda / own Python
        not installed               -> <python> -m pip install <pkg...>   (--user when panteon is)
        installed, command not found -> its scripts folder is not on PATH: said, not changed
  managed (PEP 668)                 -> nothing: pipx install panteon, then panteon install
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import sysconfig
from dataclasses import dataclass, field

from .envs import Env, classify, pipx_exe, pipx_venvs_dir, probe
from .tools import TOOLS, Tool, norm


def for_here(t: Tool, platform: str = sys.platform) -> bool:
    return not t.platforms or any(platform.startswith(p) for p in t.platforms)


def wanted(platform: str = sys.platform) -> list[Tool]:
    """Every tool this platform should have (syryn: Linux only), panteon itself left out."""
    return [t for t in TOOLS if t.package != "panteon" and for_here(t, platform)]


def pipx_bin_dir() -> str | None:
    exe = pipx_exe()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "environment", "--value", "PIPX_BIN_DIR"],
                             capture_output=True, text=True, timeout=30)
        return out.stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        return None


def command_finder(extra_dirs=()):
    """has(cmd): on PATH, or in one of extra_dirs (pipx's bin folder when it is not on PATH yet)."""
    dirs = [d for d in extra_dirs if d]

    def has(cmd: str) -> bool:
        if shutil.which(cmd):
            return True
        return any(shutil.which(cmd, path=d) for d in dirs)
    return has


def missing_commands(platform: str = sys.platform) -> list[str]:
    """The tools whose command is not on PATH (cheap: no environment is asked)."""
    return [t.commands[0] for t in wanted(platform) if not shutil.which(t.commands[0])]


def own_env() -> Env:
    """The environment panteon runs in, asked like every other one."""
    info = probe(sys.executable)
    kind, name = classify(info, pipx_venvs_dir())
    return Env(python=info.get("executable") or sys.executable, prefix=info.get("prefix", ""),
               kind=kind, pipx_name=name, version=info.get("version", ""),
               has_pip=info.get("has_pip", True), packages=info.get("packages", {}),
               found_by=["panteon"])


def scripts_dir(env: Env) -> str:
    """Where pip puts the commands of panteon's own environment (panteon runs in it)."""
    if env.packages.get("panteon", {}).get("user"):
        try:
            return sysconfig.get_path("scripts", f"{os.name}_user")
        except KeyError:
            pass
    return sysconfig.get_path("scripts")


@dataclass
class Plan:
    env: Env
    present: list = field(default_factory=list)    # packages whose command runs
    absent: list = field(default_factory=list)     # not in panteon's environment, no command
    hidden: list = field(default_factory=list)     # in panteon's environment, command not found
    commands: list = field(default_factory=list)   # argv lists to run
    notes: list = field(default_factory=list)      # what is said and not changed
    blocked: str = ""


def make_plan(env: Env, tools: list[Tool], has, pipx: str | None = None,
              scripts: str = "") -> Plan:
    pl = Plan(env)
    for t in tools:
        if has(t.commands[0]):
            pl.present.append(t.package)
        elif norm(t.package) in env.packages:
            pl.hidden.append(t.package)
        else:
            pl.absent.append(t.package)
    if not (pl.absent or pl.hidden):
        return pl
    if env.kind == "managed":
        pl.blocked = ("panteon runs in a system Python the OS manages (PEP 668): pip may not "
                      "install here. Install it with pipx:  pipx install panteon  then  panteon install")
    elif env.kind == "pipx":
        if not pipx:
            pl.blocked = "panteon runs in a pipx venv, but pipx is not on PATH"
        else:
            if pl.absent:
                pl.commands.append([pipx, "inject", "--include-apps", env.pipx_name, *pl.absent])
            if pl.hidden:
                pl.commands.append([pipx, "inject", "--include-apps", "--force", env.pipx_name,
                                    *pl.hidden])
    else:
        if pl.absent:
            if not env.has_pip:
                pl.blocked = "panteon's Python has no pip"
            else:
                argv = [env.python, "-m", "pip", "install", *pl.absent]
                if env.packages.get("panteon", {}).get("user"):
                    argv.append("--user")
                pl.commands.append(argv)
        if pl.hidden:
            pl.notes.append(f"{', '.join(pl.hidden)}: installed, but the folder of their commands "
                            f"is not on PATH - add it: {scripts or '(the scripts folder)'}")
    return pl
