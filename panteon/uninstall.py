"""panteon uninstall: takes every pantheon tool off this computer, in every environment that holds one,
the way each was installed - the reverse of install / update.

  pipx venv named after a pantheon package (`pipx install vyrii`, `pipx install panteon`)
                                    -> pipx uninstall <venv>      (the venv, its commands, all injected)
  another pipx venv holding some    -> pipx uninject <venv> <pkg...>
  venv / conda / own Python         -> <python> -m pip uninstall -y <pkg...>
  managed (PEP 668)                 -> nothing: pip refuses it; the OS's package manager put it there

Left alone, always: what the tools wrote (~/.vyrii, ~/.chur, <project>/.simargl ...), the libraries they
pulled in (flask, numpy ...), anything not of the pantheon. Left alone unless --editable: an editable
install (a developer's git clone; even then only pip's link goes, the clone stays on disk).

The environment panteon itself runs in comes last. On Windows a running program cannot delete its own
.exe or venv, so there its last step (panteon's own package, or `pipx uninstall panteon`) is printed for
the person to run, not run.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field

from .envs import Env
from .tools import PACKAGES, TOOLS, norm

_NAMES = {norm(t.package): t.package for t in TOOLS}


@dataclass
class Step:
    env: Env
    remove: list = field(default_factory=list)     # packages taken away
    kept: list = field(default_factory=list)       # (package, why)
    commands: list = field(default_factory=list)   # argv lists run here
    by_hand: list = field(default_factory=list)    # argv lists printed for the person (own env, Windows)
    blocked: str = ""
    own: bool = False                              # panteon runs in this environment


def is_own(env: Env, prefix: str = sys.prefix) -> bool:
    return bool(env.prefix) and os.path.normcase(os.path.abspath(env.prefix)) == \
        os.path.normcase(os.path.abspath(prefix))


def plan(envs: list[Env], pipx: str | None, editable: bool = False, only: set | None = None,
         platform: str = sys.platform, prefix: str = sys.prefix) -> list[Step]:
    """One step per environment holding a pantheon package; panteon's own environment last."""
    steps = []
    for env in envs:
        st = Step(env, own=is_own(env, prefix))
        for key, info in sorted(env.packages.items()):
            pkg = _NAMES.get(key, key)
            if only and key not in only:
                continue
            if info.get("editable") and not editable:
                st.kept.append((pkg, f"editable ({info.get('source') or 'local clone'}); --editable "
                                     f"takes the link away, the clone stays"))
                continue
            st.remove.append(pkg)
        if env.error:
            st.blocked = f"could not be read: {env.error}"
        elif st.remove:
            _commands(st, pipx, platform, whole_venv=only is None)
        if st.remove or st.kept or st.blocked:
            steps.append(st)
    steps.sort(key=lambda s: s.own)                 # stable: the others in their order, own last
    return steps


def _commands(st: Step, pipx: str | None, platform: str, whole_venv: bool) -> None:
    env, pkgs = st.env, st.remove
    win = platform.startswith("win")
    if env.kind == "managed":
        st.blocked = ("a system Python the OS manages (PEP 668): pip may not remove anything here - "
                      "the OS's package manager put it there")
        return
    if env.kind == "pipx":
        if not pipx:
            st.blocked = "a pipx venv, but pipx is not on PATH"
            return
        # the whole venv goes when it is a pantheon package's own and nothing of it is kept
        if whole_venv and norm(env.pipx_name) in _NAMES and not st.kept:
            cmd = [pipx, "uninstall", env.pipx_name]
            (st.by_hand if (st.own and win) else st.commands).append(cmd)
            return
        rest = [p for p in pkgs if norm(p) != norm(env.pipx_name)]
        if rest:
            st.commands.append([pipx, "uninject", env.pipx_name, *rest])
        if len(rest) < len(pkgs):                   # the venv's own package: the venv itself
            cmd = [pipx, "uninstall", env.pipx_name]
            (st.by_hand if (st.own and win) else st.commands).append(cmd)
        return
    if not env.has_pip:
        st.blocked = "this Python has no pip"
        return
    last = [p for p in pkgs if st.own and win and norm(p) == "panteon"]
    rest = [p for p in pkgs if p not in last]
    if rest:
        st.commands.append([env.python, "-m", "pip", "uninstall", "-y", *rest])
    if last:
        st.by_hand.append([env.python, "-m", "pip", "uninstall", "-y", *last])


def unknown(only: set | None) -> list:
    known = {norm(p) for p in PACKAGES} | {norm(c) for t in TOOLS for c in t.commands}
    return sorted(x for x in (only or ()) if x not in known)


def by_command(only: set | None) -> set | None:
    """`--only gamayun` means the package gamayun-ontology: a command names its package."""
    if not only:
        return None
    out = set()
    for x in only:
        t = next((t for t in TOOLS if x == norm(t.package) or x in {norm(c) for c in t.commands}), None)
        out.add(norm(t.package) if t else x)
    return out
