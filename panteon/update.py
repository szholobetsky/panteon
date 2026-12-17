"""The update plan: per environment, which packages are behind PyPI and the one command that brings
them up. Only the pantheon's own packages are named; anything else moves only when a new release
requires it (pip's default "only-if-needed")."""
from __future__ import annotations

import socket
from dataclasses import dataclass, field

from .envs import Env, pipx_exe
from .pypi import newer
from .tools import TOOLS, norm


@dataclass
class Step:
    env: Env
    upgrades: list = field(default_factory=list)   # (package, installed, latest)
    skipped: list = field(default_factory=list)    # (package, why)
    current: list = field(default_factory=list)    # (package, installed, latest): nothing newer on PyPI
    command: list | None = None
    blocked: str = ""                              # why nothing can be run here


def plan(envs: list[Env], latest: dict, only: set | None = None) -> list[Step]:
    steps = []
    names = {norm(t.package): t.package for t in TOOLS}
    for env in envs:
        st = Step(env)
        for key, info in sorted(env.packages.items()):
            pkg = names.get(key, key)
            if only and key not in only:
                continue
            lv = latest.get(pkg)
            if info.get("editable"):
                st.skipped.append((pkg, f"editable ({info.get('source') or 'local clone'})"))
            elif lv is None:
                st.skipped.append((pkg, "not found on PyPI (or no network)"))
            elif newer(lv, info.get("version")):
                st.upgrades.append((pkg, info.get("version"), lv))
            else:
                st.current.append((pkg, info.get("version"), lv))
        if st.upgrades:
            st.command, st.blocked = command(env, [p for p, _, _ in st.upgrades])
        if env.error:
            st.blocked = f"could not be read: {env.error}"
        steps.append(st)
    return steps


def command(env: Env, packages: list) -> tuple[list | None, str]:
    """(argv, '') or (None, why not)."""
    if env.kind == "managed":
        return None, ("a system Python the OS manages (PEP 668): pip may not install here. "
                      "Install the pantheon with pipx:  pipx install panteon  then  panteon install")
    if env.kind == "pipx":
        exe = pipx_exe()
        if exe:
            return [exe, "runpip", env.pipx_name, "install", "-U", *packages], ""
        if not env.has_pip:
            return None, "a pipx venv, but pipx is not on PATH and the venv has no pip of its own"
    elif not env.has_pip:
        return None, "this Python has no pip"
    argv = [env.python, "-m", "pip", "install", "-U", *packages]
    if env.kind == "system" and all(env.packages.get(norm(p), {}).get("user") for p in packages):
        argv.append("--user")
    return argv, ""


def running_pages(host: str = "127.0.0.1", timeout: float = 0.3) -> list[tuple[str, int]]:
    """Pantheon web pages that answer on their default port now (they keep the old code until
    restarted; on Windows a running .exe can also stop pip from replacing it)."""
    found = []
    for t in TOOLS:
        if not t.port:
            continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(timeout)
            if s.connect_ex((host, t.port)) == 0:
                found.append((t.package, t.port))
    return found
