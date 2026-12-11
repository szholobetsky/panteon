"""Where the pantheon is installed on this computer, and how each copy is to be updated.

Not how panteon itself was installed, but every Python environment that holds a tool:
  1. each tool's command on PATH -> its launcher -> the Python it runs (the shebang; on
     Windows the line pip writes inside the .exe launcher);
  2. pipx's own venvs (`pipx environment`), also those whose commands are not exposed;
  3. the Python panteon runs in.
Each environment is asked once (a short script run by that Python, isolated: -I) what it holds,
and is classified:
  pipx     a venv under pipx's venvs folder     -> pipx runpip <venv> install -U ...
  venv     any other virtual environment        -> <python> -m pip install -U ...
  conda    a conda environment                  -> <python> -m pip install -U ...
  system   a Python of its own (Windows, a self-built one) -> <python> -m pip install -U [--user]
  managed  a system Python the OS manages (PEP 668: Debian, Ubuntu, Xubuntu...) -> nothing:
           pip refuses it, and panteon never adds --break-system-packages
An editable install (`pip install -e`, a developer's git clone) is never updated: pip would put
the PyPI copy in place of the clone.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from .tools import PACKAGES, TOOLS, norm

_PY_EXE = re.compile(rb'#!\s*"?([^"\r\n]*?pythonw?(?:\d+(?:\.\d+)*)?(?:\.exe)?)"?\s*[\r\n]', re.I)
_SH_EXEC = re.compile(r"""^'''exec'\s+("[^"]+"|\S+)""", re.M)

# what each environment is asked; it prints one JSON line
_PROBE = r"""
import json, os, sys, sysconfig, site
import importlib.metadata as m
want = set(json.loads(sys.argv[1]))
def norm(n):
    import re
    return re.sub(r"[-_.]+", "-", n).lower()
user = ""
try:
    user = site.getusersitepackages()
except Exception:
    pass
pk = {}
# one lookup per wanted name: reading every installed distribution's metadata takes seconds
for want_name in want:
    try:
        d = m.distribution(want_name)
    except m.PackageNotFoundError:
        continue
    du = {}
    try:
        du = json.loads(d.read_text("direct_url.json") or "{}")
    except Exception:
        pass
    loc = str(d.locate_file(""))
    pk[norm(d.metadata["Name"] or want_name)] = {
        "version": d.version,
        "editable": bool((du.get("dir_info") or {}).get("editable")),
        "source": du.get("url", ""),
        "user": bool(user) and os.path.normcase(loc).startswith(os.path.normcase(user))}
# "~yrii-0.1.24.dist-info": what pip leaves when an uninstall half fails; pip itself ignores it
leftovers = []
for d in sys.path:
    try:
        names = os.listdir(d) if os.path.isdir(d) else []
    except OSError:
        names = []
    for n in names:
        if n.startswith("~") and n.endswith(".dist-info"):
            stem = n[1:-len(".dist-info")].rsplit("-", 1)[0]
            if any(norm(w)[1:] == norm(stem) for w in want):
                leftovers.append(os.path.join(d, n))
try:
    import pip
    has_pip = True
except Exception:
    has_pip = False
stdlib = sysconfig.get_path("stdlib") or ""
print(json.dumps({
    "executable": sys.executable, "prefix": sys.prefix, "base_prefix": sys.base_prefix,
    "version": "%d.%d.%d" % sys.version_info[:3],
    "managed": os.path.exists(os.path.join(stdlib, "EXTERNALLY-MANAGED")),
    "conda": os.path.isdir(os.path.join(sys.prefix, "conda-meta")),
    "has_pip": has_pip, "packages": pk, "leftovers": leftovers}))
"""


@dataclass
class Env:
    python: str                     # the interpreter to run
    prefix: str = ""
    kind: str = ""                  # pipx / venv / conda / system / managed
    pipx_name: str = ""             # the venv's name for `pipx runpip`
    version: str = ""
    has_pip: bool = True
    packages: dict = field(default_factory=dict)   # norm name -> {version, editable, source, user}
    found_by: list = field(default_factory=list)   # commands / "pipx" / "panteon"
    error: str = ""
    leftovers: list = field(default_factory=list)  # "~name-x.y.dist-info" folders pip left behind

    @property
    def label(self) -> str:
        if self.kind == "pipx":
            return f"pipx:{self.pipx_name}"
        return f"{self.kind}:{self.prefix}"


# ── the launcher -> its Python ────────────────────────────────────────────────

def python_of_launcher(path: str) -> str | None:
    """The Python a console command runs: the shebang of a script, or the one pip's
    Windows launcher (.exe) carries before its zip. None when it is not a Python launcher."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    if data[:2] == b"#!":                       # a script (Linux, macOS, a .py on Windows)
        first = data.split(b"\n", 1)[0].decode("utf-8", "replace").strip()[2:].strip()
        if first.startswith('"'):
            first = first[1:].split('"', 1)[0]
        else:
            first = first.split()[0] if first.split() else ""
        if os.path.basename(first) in ("sh", "bash", "dash"):     # pip's long-path form
            m = _SH_EXEC.search(data[:4096].decode("utf-8", "replace"))
            return m.group(1).strip('"') if m else None
        if "env" == os.path.basename(first):                      # #!/usr/bin/env python3
            parts = data.split(b"\n", 1)[0].decode().split()
            return shutil.which(parts[-1]) if len(parts) >= 2 else None
        return first or None
    if data[:2] == b"MZ":                       # a Windows .exe launcher: the last shebang inside
        hits = list(_PY_EXE.finditer(data[-65536:]))
        return hits[-1].group(1).decode("utf-8", "replace").strip() if hits else None
    return None


# ── pipx ──────────────────────────────────────────────────────────────────────

def pipx_exe() -> str | None:
    return shutil.which("pipx")


def pipx_venvs_dir() -> str | None:
    """pipx's venvs folder, from pipx itself; None without pipx."""
    exe = pipx_exe()
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "environment", "--value", "PIPX_LOCAL_VENVS"],
                             capture_output=True, text=True, timeout=30)
        v = out.stdout.strip()
        return v or None
    except (OSError, subprocess.SubprocessError):
        return None


def venv_python(venv: Path) -> Path:
    win = venv / "Scripts" / "python.exe"
    return win if win.exists() else venv / "bin" / "python"


def pipx_name_of(prefix: str, venvs_dir: str | None) -> str:
    """The pipx venv's name when `prefix` is one, else ''."""
    p = Path(prefix)
    if venvs_dir and os.path.normcase(str(p.parent)) == os.path.normcase(str(Path(venvs_dir))):
        return p.name
    # without pipx on PATH: ~/.local/share/pipx/venvs/<name>, ~/.local/pipx/venvs/<name>, ~/pipx/venvs/<name>
    if p.parent.name == "venvs" and any("pipx" in part.lower() for part in p.parent.parts):
        return p.name
    return ""


# ── finding and asking the environments ───────────────────────────────────────

def which_all(cmd: str, path: str | None = None) -> list[str]:
    """Every copy of a command on PATH, not only the first (an older copy shadowed by a newer
    one is still an installed copy)."""
    found, seen = [], set()
    for d in (path if path is not None else os.environ.get("PATH", "")).split(os.pathsep):
        if not d:
            continue
        p = shutil.which(cmd, path=d)
        if p and os.path.normcase(os.path.abspath(p)) not in seen:
            seen.add(os.path.normcase(os.path.abspath(p)))
            found.append(p)
    return found


def candidates() -> list[tuple[str, str]]:
    """(python, found_by) for every place a tool may live."""
    out = [(sys.executable, "panteon")]
    for t in TOOLS:
        for c in t.commands:
            for p in which_all(c):
                py = python_of_launcher(p)
                if py:
                    out.append((py, c))
    vd = pipx_venvs_dir()
    if vd and Path(vd).is_dir():
        for v in sorted(Path(vd).iterdir()):
            py = venv_python(v)
            if py.exists():
                out.append((str(py), "pipx"))
    return out


def probe(python: str, timeout: int = 60) -> dict:
    """Ask one Python what it is and which pantheon packages it holds."""
    want = json.dumps(sorted(norm(p) for p in PACKAGES))
    r = subprocess.run([python, "-I", "-c", _PROBE, want], capture_output=True, text=True,
                       timeout=timeout, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1:] or ["no answer"])
    return json.loads(r.stdout.strip().splitlines()[-1])


def classify(info: dict, venvs_dir: str | None) -> tuple[str, str]:
    """(kind, pipx name) of a probed environment."""
    name = pipx_name_of(info["prefix"], venvs_dir)
    if name:
        return "pipx", name
    if info.get("conda"):
        return "conda", ""
    if os.path.normcase(info["prefix"]) != os.path.normcase(info["base_prefix"]):
        return "venv", ""
    if info.get("managed"):
        return "managed", ""
    return "system", ""


def discover(cands: list[tuple[str, str]] | None = None, prober=probe,
             venvs_dir: str | None = "?") -> list[Env]:
    """Every environment holding a pantheon package (and panteon's own), one per prefix."""
    if venvs_dir == "?":
        venvs_dir = pipx_venvs_dir()
    cands = candidates() if cands is None else cands
    by_python: dict[str, list[str]] = {}
    for py, how in cands:
        key = os.path.normcase(os.path.abspath(py))        # never resolve: a venv's python is a link
        by_python.setdefault(key, [py, []])[1].append(how)
    envs: dict[str, Env] = {}
    for py, hows in by_python.values():
        try:
            info = prober(py)
        except Exception as e:                              # a stale launcher, a broken venv
            envs.setdefault("!" + py, Env(python=py, kind="?", found_by=hows, error=str(e)))
            continue
        key = os.path.normcase(os.path.abspath(info["prefix"]))
        if key in envs:
            envs[key].found_by += hows
            continue
        kind, name = classify(info, venvs_dir)
        envs[key] = Env(python=info["executable"] or py, prefix=info["prefix"], kind=kind,
                        pipx_name=name, version=info.get("version", ""),
                        has_pip=info.get("has_pip", True), packages=info.get("packages", {}),
                        found_by=hows, leftovers=info.get("leftovers", []))
    return [e for e in envs.values() if e.packages or e.error or "panteon" in e.found_by]
