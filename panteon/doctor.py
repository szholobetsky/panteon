"""panteon doctor - what this computer has for the pantheon and what is missing, with how to fix it.

Nothing is changed: every check only reads (files, PATH, the system's autostart lists, Ollama's
/api/tags and /api/show, the pages on the pantheon's ports). Each finding has a level:
  ok    fine
  note  worth knowing, nothing breaks
  warn  something will not work, or works from the wrong copy
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from .envs import discover, pipx_exe, which_all
from .tools import AUTOSTART, BY_PACKAGE, TOOLS, norm


@dataclass
class Finding:
    section: str
    level: str          # ok / note / warn
    text: str
    fix: str = ""


# ── environments ──────────────────────────────────────────────────────────────

def _source_dir(url: str) -> Path | None:
    if not url.startswith("file:"):
        return None
    from urllib.parse import unquote, urlparse
    p = unquote(urlparse(url).path)
    if re.match(r"^/[A-Za-z]:", p):             # file:///C:/Projects/x
        p = p[1:]
    return Path(p)


def _repo_version(src: Path) -> str:
    try:
        m = re.search(r'^version\s*=\s*"([^"]+)"', (src / "pyproject.toml").read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def check_envs(envs) -> list[Finding]:
    out = []
    S = "Python"
    if not envs:
        out.append(Finding(S, "warn", "no environment holds a pantheon tool", "pip install panteon  (Linux: pipx install --include-deps panteon)"))
    for e in envs:
        if e.error:
            out.append(Finding(S, "warn", f"{e.python}: could not be read ({e.error})",
                               "a launcher left from a removed environment? reinstall the tool or remove the launcher"))
            continue
        v = tuple(int(x) for x in (e.version or "0.0").split(".")[:2])
        if v < (3, 10):
            out.append(Finding(S, "warn", f"{e.label}: Python {e.version} - the pantheon needs 3.10 or newer"))
        for path in e.leftovers:
            out.append(Finding(S, "note", f"{e.label}: a folder pip left half removed: {path}",
                               "delete that folder (pip itself ignores it)"))
        if e.kind == "managed" and e.packages:
            out.append(Finding(S, "warn", f"{e.label}: tools in a system Python the OS manages - pip cannot update them",
                               "pipx install --include-deps panteon"))
        stale = []
        for key, info in sorted(e.packages.items()):
            if not info.get("editable"):
                continue
            src = _source_dir(info.get("source", ""))
            if not src:
                continue
            if (src / ".git").is_file():        # a submodule's .git is a file pointing into the parent repo
                out.append(Finding(S, "warn", f"{key} runs from a git submodule copy: {src}",
                                   f"if an independent clone exists, pip install -e <that clone>"))
            rv = _repo_version(src)
            if rv and rv != info.get("version"):
                stale.append((key, info.get("version"), rv, src))
        if stale:
            out.append(Finding(S, "note", f"{e.label}: {len(stale)} editable install(s) with old version metadata "
                               "(the code is the clone's; only the recorded version is old): "
                               + ", ".join(f"{k} {a}->{b}" for k, a, b, _ in stale),
                               "pip install -e <the clone>  for each: " + " ".join(f'"{x}"' for *_, x in stale)))
    if envs and not any(f.level == "warn" for f in out):
        n = sum(len(e.packages) for e in envs)
        out.insert(0, Finding(S, "ok", f"{n} package(s) in {len(envs)} environment(s)"))
    return out


def check_path(envs) -> list[Finding]:
    out = []
    S = "PATH"
    have = set()
    for e in envs:
        have |= set(e.packages)
    for t in TOOLS:
        if norm(t.package) in have and t.commands and not which_all(t.commands[0]):
            out.append(Finding(S, "warn", f"{t.package} is installed but the command '{t.commands[0]}' is not on PATH",
                               "pipx: pipx install --include-deps panteon (or pipx inject); else add the environment's Scripts/bin folder to PATH"))
    exe = pipx_exe()
    if exe:
        try:
            bindir = subprocess.run([exe, "environment", "--value", "PIPX_BIN_DIR"], capture_output=True,
                                    text=True, timeout=30).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            bindir = ""
        on_path = [os.path.normcase(os.path.abspath(p)) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
        if bindir and os.path.normcase(os.path.abspath(bindir)) not in on_path:
            out.append(Finding(S, "warn", f"pipx's folder {bindir} is not on PATH", "pipx ensurepath  (then open a new terminal)"))
    if not shutil.which("git"):
        out.append(Finding(S, "warn", "git not found: mokosh (history), svitovyd, boyan and vyrii's Git need it",
                           "install git"))
    if not out:
        out.append(Finding(S, "ok", "every installed tool's command is on PATH; git found"))
    return out


# ── Ollama ────────────────────────────────────────────────────────────────────

CLASSES = [  # (class, Ollama capability, who uses it, a model to try)
    ("chat", "completion", "vyrii, 1bcoder, alkonost, khors", "ollama pull granite4.1:3b"),
    ("embedding", "embedding", "simargl (search), radogast (drift), vyrii's RAG", "ollama pull granite-embedding:30m"),
    ("decision", "decision", "jev: 1bcoder /jev, /flow glossary --jev", ""),
    ("vision", "vision", "pictures in a chat", ""),
    ("thinking", "thinking", "Thinking in vyrii / khors", ""),
    ("tools", "tools", "models that call tools", ""),
]


def _norm_host(h: str) -> str:
    h = (h or "").strip().rstrip("/")
    if not h:
        return ""
    for p in ("ollama://",):
        if h.startswith(p):
            h = h[len(p):]
    if not h.startswith(("http://", "https://")):
        h = "http://" + h
    if h.count(":") < 2:
        h += ":11434"
    return h.replace("://localhost:", "://127.0.0.1:")


def _read_json(p: Path) -> dict:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _yaml_key(p: Path, key: str) -> str:
    """One top-level `key: value` of a yaml file, without a yaml library."""
    try:
        m = re.search(rf"^{key}:\s*['\"]?([^'\"\s#]+)", p.read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def configured() -> dict:
    """What the tools' own settings name: Ollama addresses and models (where each one is read)."""
    home = Path.home()
    b_host = _yaml_key(home / ".1bcoder" / "config.yml", "host")
    jev = _read_json(home / ".1bcoder" / "jev.json")
    sim = _read_json(home / ".simargl" / "config.json")
    hosts = {"this computer": "http://127.0.0.1:11434"}
    if os.environ.get("OLLAMA_HOST"):
        hosts["$OLLAMA_HOST"] = _norm_host(os.environ["OLLAMA_HOST"])
    openai = {}
    if b_host.startswith("openai://"):
        openai["1bcoder"] = "http://" + b_host[len("openai://"):]
    elif b_host:
        hosts["1bcoder"] = _norm_host(b_host)
    if sim.get("ollama_host"):
        hosts["simargl"] = _norm_host(sim["ollama_host"])
    if jev.get("host"):
        hosts["jev"] = _norm_host(jev["host"])
    rad = _yaml_key(home / ".radogast" / "config.yaml", "ollama_host")
    if rad:
        hosts["radogast"] = _norm_host(rad)
    sim_model = sim.get("model") or "ollama://granite-embedding:30m"
    models = [  # (who, model, the host it is asked at)
        ("1bcoder", _yaml_key(home / ".1bcoder" / "config.yml", "model"), hosts.get("1bcoder", hosts["this computer"])),
        ("jev", jev.get("model", ""), hosts.get("jev", hosts.get("1bcoder", hosts["this computer"]))),
        ("simargl (new indexes)", sim_model[len("ollama://"):].split("@")[0] if sim_model.startswith("ollama://") else "",
         hosts.get("simargl", hosts["this computer"])),
    ]
    return {"hosts": hosts, "openai": openai, "models": [m for m in models if m[1]]}


def _get(url: str, body: dict | None = None, timeout: float = 4):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ollama_inventory(host: str, getter=_get) -> dict | None:
    """{model: [capabilities]} at an Ollama host; None when it does not answer."""
    try:
        names = [m["name"] for m in getter(host + "/api/tags").get("models", [])]
    except Exception:
        return None

    def caps(n):
        try:
            return n, getter(host + "/api/show", {"model": n}, 10).get("capabilities") or []
        except Exception:
            return n, []
    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(ex.map(caps, names))


def _has(inv: dict, model: str) -> bool:
    return model in inv or (":" not in model and model + ":latest" in inv)


def check_ollama(conf: dict | None = None, getter=_get) -> list[Finding]:
    conf = conf or configured()
    out = []
    S = "Ollama"
    by_host: dict[str, list[str]] = {}
    for who, h in conf["hosts"].items():
        by_host.setdefault(h, []).append(who)
    invs = {}
    for h, whos in by_host.items():
        inv = ollama_inventory(h, getter)
        invs[h] = inv
        named = ", ".join(whos)
        if inv is None:
            lvl = "note" if whos == ["this computer"] and len(by_host) > 1 else "warn"
            out.append(Finding(S, lvl, f"{h} ({named}) does not answer",
                               "start Ollama there (ollama serve), or fix the address in that tool's settings"))
            continue
        out.append(Finding(S, "ok", f"{h} ({named}): {len(inv)} model(s)"))
        for cls, cap, who, pull in CLASSES:
            # an embedding model is only an embedding model (qwen3-embedding says "thinking" too)
            have = [m for m, c in inv.items() if cap in c and (cap == "embedding" or "embedding" not in c)]
            if have:
                shown = ", ".join(have[:4]) + (f" +{len(have) - 4}" if len(have) > 4 else "")
                out.append(Finding(S, "ok", f"  {cls}: {shown}"))
            else:
                lvl = "warn" if cls in ("chat", "embedding") else "note"
                out.append(Finding(S, lvl, f"  no {cls} model at {h} - used by {who}", pull))
    for who, model, h in conf["models"]:
        inv = invs.get(h)
        if inv is None:
            continue
        if not _has(inv, model):
            out.append(Finding(S, "warn", f"{who} is set to '{model}', which {h} does not have",
                               f"ollama pull {model}   (or choose another model in {who.split()[0]}'s settings)"))
    for who, url in conf.get("openai", {}).items():
        try:
            n = len(_get(url.rstrip("/") + "/v1/models").get("data", []))
            out.append(Finding(S, "ok", f"{url} ({who}, OpenAI-compatible): {n} model(s)"))
        except Exception:
            out.append(Finding(S, "warn", f"{url} ({who}, OpenAI-compatible) does not answer"))
    return out


# ── autostart ─────────────────────────────────────────────────────────────────

def _text_has(p: Path, name: str) -> bool:
    try:
        b = p.read_bytes()
    except OSError:
        return False
    low = name.lower()
    return low.encode() in b.lower() or low.encode("utf-16-le") in b.lower()


def _run(argv, timeout=30) -> str:
    try:
        r = subprocess.run(argv, capture_output=True, timeout=timeout)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


# Task Scheduler through its COM object: the user's tasks with their programs, Windows' own
# \Microsoft folder skipped (`schtasks /query /v` takes ~20 s)
_TASKS_PS = r"""
$s = New-Object -ComObject Schedule.Service; $s.Connect()
function Walk($f) {
  foreach ($t in $f.GetTasks(1)) { foreach ($a in $t.Definition.Actions) { if ($a.Type -eq 0) { $t.Path + '|' + $a.Path + ' ' + $a.Arguments } } }
  foreach ($c in $f.GetFolders(0)) { if ($c.Name -ne 'Microsoft') { Walk $c } }
}
Walk ($s.GetFolder('\'))
"""
_tasks_cache: list = []


def _windows_tasks() -> list[str]:
    if not _tasks_cache:
        _tasks_cache.append(_run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _TASKS_PS],
                                 timeout=60).splitlines())
    return _tasks_cache[0]


def autostart_places(name: str, platform: str | None = None) -> list[str]:
    """Where `name` is set to start with the system or at log-in (empty = nowhere found)."""
    platform = platform or sys.platform
    found = []
    home = Path.home()
    if platform.startswith("win"):
        for d in (Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Start Menu/Programs/Startup",
                  Path(os.environ.get("PROGRAMDATA", "")) / "Microsoft/Windows/Start Menu/Programs/StartUp"):
            if d.is_dir():
                found += [f"Startup folder: {f.name}" for f in d.iterdir() if name in f.name.lower() or _text_has(f, name)]
        try:
            import winreg
            for root, rname in ((winreg.HKEY_CURRENT_USER, "HKCU"), (winreg.HKEY_LOCAL_MACHINE, "HKLM")):
                try:
                    with winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                        i = 0
                        while True:
                            try:
                                vn, vv, _ = winreg.EnumValue(k, i)
                            except OSError:
                                break
                            if name in f"{vn} {vv}".lower():
                                found.append(f"{rname}\\...\\Run: {vn}")
                            i += 1
                except OSError:
                    pass
        except ImportError:
            pass
        for line in _windows_tasks():
            path, _, action = line.partition("|")
            if name in action.lower():
                found.append(f"Task Scheduler: {path}")
    elif platform == "darwin":
        for d in (home / "Library/LaunchAgents", Path("/Library/LaunchAgents"), Path("/Library/LaunchDaemons")):
            if d.is_dir():
                found += [f"{d}/{f.name}" for f in d.glob("*.plist") if _text_has(f, name)]
    else:
        for scope, argv in (("systemd --user", ["systemctl", "--user", "list-unit-files", "--no-legend"]),
                            ("systemd", ["systemctl", "list-unit-files", "--no-legend"])):
            for line in _run(argv).splitlines():
                parts = line.split()
                if parts and name in parts[0].lower() and len(parts) > 1 and parts[1] in ("enabled", "static", "alias"):
                    found.append(f"{scope}: {parts[0]} ({parts[1]})")
        for d in (home / ".config/autostart", Path("/etc/xdg/autostart")):
            if d.is_dir():
                found += [f"{d}/{f.name}" for f in d.glob("*.desktop") if _text_has(f, name)]
        for line in _run(["crontab", "-l"]).splitlines():
            if line.strip().startswith("@reboot") and name in line.lower():
                found.append("crontab: @reboot")
    return list(dict.fromkeys(found))


HOW_AUTOSTART = {
    "vyrii": ("Linux: a systemd user unit (systemctl --user enable ...) or ~/.config/autostart/vyrii.desktop; "
              "Windows: Task Scheduler 'At log on' or a shortcut in the Startup folder; macOS: a LaunchAgent. "
              "Opened to the network (--bind 0.0.0.0)? Turn its password on first."),
    "syryn": 'sudo "$(command -v syryn)" install   (a systemd service that starts on every boot)',
}


def check_autostart(envs, platform: str | None = None, places=autostart_places) -> list[Finding]:
    platform = platform or sys.platform
    out = []
    S = "Autostart"
    have = set()
    for e in envs:
        have |= set(e.packages)
    for name in AUTOSTART:
        t = BY_PACKAGE[name]
        if t.platforms and not any(platform.startswith(p) for p in t.platforms):
            continue
        if norm(name) not in have:
            continue
        where = places(name, platform)
        if where:
            out.append(Finding(S, "ok", f"{name} starts with the system: " + "; ".join(where)))
        else:
            out.append(Finding(S, "note", f"{name} is not set to start with the system (if this computer should serve it, add it)",
                               HOW_AUTOSTART.get(name, "")))
    return out


# ── the pages on their ports ─────────────────────────────────────────────────

def _page(port: int, timeout: float = 1.5):
    """(answers, title or a status) of http://127.0.0.1:port/."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        if s.connect_ex(("127.0.0.1", port)) != 0:
            return False, ""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=timeout) as r:
            html = r.read(65536).decode("utf-8", "replace")
        m = re.search(r"<title>([^<]*)</title>", html, re.I)
        return True, (m.group(1).strip() if m else "")
    except urllib.error.HTTPError as e:
        return True, f"HTTP {e.code}" + (" (asks a password)" if e.code == 401 else "")
    except Exception as e:
        return True, f"no page ({type(e).__name__})"


def check_ports(pager=_page) -> list[Finding]:
    out = []
    S = "Ports"
    running = []
    for t in TOOLS:
        if not t.port:
            continue
        up, title = pager(t.port)
        if not up:
            continue
        short = t.commands[0] if t.commands else t.package
        if short.lower() in title.lower() or "password" in title:
            running.append(f"{short} :{t.port}")
        else:
            out.append(Finding(S, "warn", f"port {t.port} ({short}'s default) is held by something else: {title or 'no title'}",
                               f"start {short} with --port <another port>, and tell vyrii's tools bar"))
    out.insert(0, Finding(S, "ok", "running: " + (", ".join(running) if running else "none of the pantheon's pages")))
    return out


# ── all ──────────────────────────────────────────────────────────────────────

def run(envs=None) -> list[Finding]:
    envs = discover() if envs is None else envs
    return (check_envs(envs) + check_path(envs) + check_ollama() + check_autostart(envs) + check_ports())
