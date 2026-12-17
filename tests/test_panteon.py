"""panteon: launchers, environment kinds, the update plan. No network, nothing installed."""
import os
import sys
from pathlib import Path

import pytest

from panteon import envs, update
from panteon.envs import Env, classify, discover, pipx_name_of, python_of_launcher
from panteon.pypi import newer, vkey


# ── launchers ────────────────────────────────────────────────────────────────

def test_script_shebang(tmp_path):
    f = tmp_path / "vyrii"
    f.write_text("#!/home/u/.local/share/pipx/venvs/panteon/bin/python\nimport sys\n")
    assert python_of_launcher(str(f)) == "/home/u/.local/share/pipx/venvs/panteon/bin/python"


def test_script_quoted_shebang(tmp_path):
    f = tmp_path / "vyrii"
    f.write_text('#!"/opt/my python/bin/python3"\nimport sys\n')
    assert python_of_launcher(str(f)) == "/opt/my python/bin/python3"


def test_script_long_path_sh_form(tmp_path):
    # what pip writes when the interpreter's path is too long or has spaces
    f = tmp_path / "simargl"
    f.write_text("#!/bin/sh\n'''exec' \"/very/long path/venv/bin/python\" \"$0\" \"$@\"\n' '''\nimport sys\n")
    assert python_of_launcher(str(f)) == "/very/long path/venv/bin/python"


def test_windows_exe_launcher(tmp_path):
    f = tmp_path / "simargl.exe"
    f.write_bytes(b"MZ" + b"\0" * 500 + b"#!C:\\Py\\Python312\\python.exe\r\n" + b"PK\x03\x04zipdata")
    assert python_of_launcher(str(f)) == "C:\\Py\\Python312\\python.exe"


def test_windows_exe_quoted(tmp_path):
    f = tmp_path / "simargl.exe"
    f.write_bytes(b"MZ" + b"\0" * 100 + b'#!"C:\\Program Files\\Py\\python.exe"\r\n' + b"PK")
    assert python_of_launcher(str(f)) == "C:\\Program Files\\Py\\python.exe"


def test_not_a_launcher(tmp_path):
    f = tmp_path / "x.bat"
    f.write_text("@echo off\n")
    assert python_of_launcher(str(f)) is None
    assert python_of_launcher(str(tmp_path / "missing")) is None


def test_which_all_finds_shadowed_copies(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir(); b.mkdir()
    name = "tool.bat" if os.name == "nt" else "tool"
    for d in (a, b):
        p = d / name
        p.write_text("x")
        p.chmod(0o755)
    found = envs.which_all("tool", path=os.pathsep.join([str(a), str(b)]))
    assert [Path(p).parent for p in found] == [a, b]


# ── kinds ────────────────────────────────────────────────────────────────────

def _info(prefix, base=None, **kw):
    d = {"prefix": prefix, "base_prefix": base or prefix, "executable": prefix + "/bin/python",
         "managed": False, "conda": False, "has_pip": True, "packages": {}, "version": "3.12.0"}
    d.update(kw)
    return d


def test_pipx_name_from_pipx_and_by_shape():
    assert pipx_name_of("/h/.local/share/pipx/venvs/panteon", "/h/.local/share/pipx/venvs") == "panteon"
    assert pipx_name_of("/h/.local/share/pipx/venvs/vyrii", None) == "vyrii"      # no pipx on PATH
    assert pipx_name_of("/h/.local/pipx/venvs/vyrii", None) == "vyrii"           # older pipx
    assert pipx_name_of("/h/project/venvs/x", None) == ""
    assert pipx_name_of("/h/project/.venv", "/h/.local/share/pipx/venvs") == ""


def test_classify():
    vd = "/h/.local/share/pipx/venvs"
    assert classify(_info("/h/.local/share/pipx/venvs/panteon", "/usr"), vd) == ("pipx", "panteon")
    assert classify(_info("/h/p/.venv", "/usr"), vd) == ("venv", "")
    assert classify(_info("/h/miniconda3/envs/x", conda=True), vd) == ("conda", "")
    assert classify(_info("/usr", managed=True), vd) == ("managed", "")
    assert classify(_info("C:/Py312"), None) == ("system", "")


def test_discover_one_env_per_prefix_and_drops_empty():
    infos = {
        "/v/bin/python": _info("/v", "/usr", packages={"vyrii": {"version": "0.1.0"}}),
        "/v/bin/python3": _info("/v", "/usr", packages={"vyrii": {"version": "0.1.0"}}),
        "/other/bin/python": _info("/other", "/usr"),                # holds nothing of ours
    }
    got = discover([("/v/bin/python", "vyrii"), ("/v/bin/python3", "simargl"),
                    ("/other/bin/python", "pipx")], prober=infos.__getitem__, venvs_dir=None)
    assert len(got) == 1 and got[0].kind == "venv"
    assert got[0].found_by == ["vyrii", "simargl"]


def test_discover_keeps_a_broken_env_with_its_error():
    def bad(py):
        raise RuntimeError("no such file")
    got = discover([("/gone/bin/python", "vyrii")], prober=bad, venvs_dir=None)
    assert got[0].error and got[0].kind == "?"


# ── versions ─────────────────────────────────────────────────────────────────

def test_versions():
    assert newer("0.1.10", "0.1.9")
    assert not newer("0.1.9", "0.1.10")
    assert not newer("0.1.9", "0.1.9")
    assert newer("0.2.0", "0.2.0rc1")
    assert not newer(None, "0.1.0") and not newer("0.1.0", None)
    assert vkey("1.0") == vkey("1.0.0")


# ── the plan ─────────────────────────────────────────────────────────────────

LATEST = {"vyrii": "0.1.28", "simargl": "0.1.11", "boyan": "0.1.0", "magura": None}


def _env(kind, packages, **kw):
    return Env(python="/e/bin/python", prefix="/e", kind=kind, packages=packages, **kw)


def test_plan_venv_only_outdated_and_not_editable():
    e = _env("venv", {"vyrii": {"version": "0.1.20"},
                      "simargl": {"version": "0.1.11"},
                      "boyan": {"version": "0.0.1", "editable": True, "source": "file:///c/boyan"},
                      "magura": {"version": "0.1.0"}})
    [st] = update.plan([e], LATEST)
    assert st.upgrades == [("vyrii", "0.1.20", "0.1.28")]
    assert st.command == ["/e/bin/python", "-m", "pip", "install", "-U", "vyrii"]
    why = dict(st.skipped)
    assert "editable" in why["boyan"] and "PyPI" in why["magura"]


def test_plan_pipx_uses_runpip(monkeypatch):
    monkeypatch.setattr(update, "pipx_exe", lambda: "/usr/bin/pipx")
    e = _env("pipx", {"vyrii": {"version": "0.1.20"}, "simargl": {"version": "0.1.1"}}, pipx_name="panteon")
    [st] = update.plan([e], LATEST)
    assert st.command == ["/usr/bin/pipx", "runpip", "panteon", "install", "-U", "simargl", "vyrii"]


def test_plan_pipx_without_pipx_falls_back_to_the_venvs_pip(monkeypatch):
    monkeypatch.setattr(update, "pipx_exe", lambda: None)
    e = _env("pipx", {"vyrii": {"version": "0.1.20"}}, pipx_name="vyrii")
    [st] = update.plan([e], LATEST)
    assert st.command[:3] == ["/e/bin/python", "-m", "pip"]
    e.has_pip = False
    [st] = update.plan([e], LATEST)
    assert st.command is None and "pipx is not on PATH" in st.blocked


def test_plan_managed_system_python_is_never_touched():
    e = _env("managed", {"vyrii": {"version": "0.1.20"}})
    [st] = update.plan([e], LATEST)
    assert st.command is None and "pipx install panteon" in st.blocked and "panteon install" in st.blocked


def test_plan_user_site_gets_user_flag():
    e = _env("system", {"vyrii": {"version": "0.1.20", "user": True}})
    [st] = update.plan([e], LATEST)
    assert st.command[-1] == "--user"
    e2 = _env("system", {"vyrii": {"version": "0.1.20", "user": False}})
    [st2] = update.plan([e2], LATEST)
    assert "--user" not in st2.command


def test_plan_only():
    e = _env("venv", {"vyrii": {"version": "0.1.20"}, "simargl": {"version": "0.1.1"}})
    [st] = update.plan([e], LATEST, only={"simargl"})
    assert [u[0] for u in st.upgrades] == ["simargl"]


@pytest.mark.parametrize("kind, packages, code, says", [
    ("system", {"vyrii": {"version": "0.1.28"}}, 0, "Nothing newer on PyPI"),
    ("managed", {"vyrii": {"version": "0.1.20"}}, 1, "see NOT UPDATED above"),
    ("venv", {"magura": {"version": "0.1.0"}}, 1, "PyPI did not answer about some"),
    ("venv", {"boyan": {"version": "0.0.1", "editable": True}}, 0, "Nothing newer on PyPI"),
])
def test_update_says_what_it_compared(monkeypatch, capsys, kind, packages, code, says):
    import argparse
    from panteon import cli
    monkeypatch.setattr(cli, "_hint_missing", lambda: None)
    monkeypatch.setattr(cli, "_gather", lambda offline: ([_env(kind, packages)], LATEST))
    assert cli.cmd_update(argparse.Namespace(only=None, dry_run=False, yes=True)) == code
    out = capsys.readouterr().out
    assert says in out
    if kind == "system":
        assert "0.1.28   (PyPI: 0.1.28)" in out


def test_probe_reads_this_python():
    info = envs.probe(sys.executable)
    assert os.path.normcase(info["prefix"]) == os.path.normcase(sys.prefix)
    assert set(info) >= {"executable", "base_prefix", "managed", "conda", "has_pip", "packages"}


# ── doctor ───────────────────────────────────────────────────────────────────

from panteon import doctor


def test_probe_finds_pip_leftovers(tmp_path, monkeypatch, capsys):
    import json
    (tmp_path / "~yrii-0.1.24.dist-info").mkdir()
    (tmp_path / "~umpy-1.0.dist-info").mkdir()                 # not ours
    monkeypatch.setattr(sys, "path", sys.path + [str(tmp_path)])
    monkeypatch.setattr(sys, "argv", ["-c", json.dumps(["vyrii"])])
    exec(envs._PROBE, {"__name__": "__probe__"})
    info = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert [Path(p).name for p in info["leftovers"]] == ["~yrii-0.1.24.dist-info"]


def _inv(models):
    def get(url, body=None, timeout=4):
        if url.endswith("/api/tags"):
            return {"models": [{"name": m} for m in models]}
        if url.endswith("/api/show"):
            return {"capabilities": models[body["model"]]}
        raise AssertionError(url)
    return get


def test_ollama_classes_missing_embedding_and_configured_model():
    conf = {"hosts": {"this computer": "http://127.0.0.1:11434"}, "openai": {},
            "models": [("simargl (new indexes)", "granite-embedding:30m", "http://127.0.0.1:11434"),
                       ("1bcoder", "gemma3:1b", "http://127.0.0.1:11434")]}
    got = doctor.check_ollama(conf, getter=_inv({"gemma3:1b": ["completion"],
                                                 "qwen3-embedding:0.6b-x": ["completion", "thinking"]}))
    text = "\n".join(f"{f.level} {f.text} {f.fix}" for f in got)
    assert "ok   chat: gemma3:1b" in text
    assert "warn   no embedding model" in text and "ollama pull granite-embedding:30m" in text
    assert "note   no decision model" in text
    assert "simargl (new indexes) is set to 'granite-embedding:30m'" in text
    assert "1bcoder is set to" not in text


def test_ollama_an_embedding_model_counts_only_as_embedding():
    conf = {"hosts": {"this computer": "http://h:11434"}, "openai": {}, "models": []}
    got = doctor.check_ollama(conf, getter=_inv({"qwen3-embedding:0.6b": ["embedding", "thinking"]}))
    text = "\n".join(f.text for f in got)
    assert "embedding: qwen3-embedding:0.6b" in text and "no thinking model" in text


def test_ollama_down():
    def down(*a, **k):
        raise OSError("refused")
    conf = {"hosts": {"this computer": "http://h:11434"}, "openai": {}, "models": [("1bcoder", "x", "http://h:11434")]}
    got = doctor.check_ollama(conf, getter=down)
    assert got[0].level == "warn" and "does not answer" in got[0].text and len(got) == 1


def test_autostart_reports_both_ways():
    e = Env(python="p", prefix="/e", kind="venv", packages={"vyrii": {"version": "1"}, "syryn": {"version": "1"}})
    got = doctor.check_autostart([e], "linux", places=lambda n, p: ["systemd: syryn.service (enabled)"] if n == "syryn" else [])
    by = {f.text.split()[0]: f for f in got}
    assert by["vyrii"].level == "note" and "systemd user unit" in by["vyrii"].fix
    assert by["syryn"].level == "ok"
    # syryn is Linux only: not asked on Windows
    got = doctor.check_autostart([e], "win32", places=lambda n, p: [])
    assert [f.text.split()[0] for f in got] == ["vyrii"]


def test_autostart_linux_desktop_file(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(doctor, "_run", lambda argv, timeout=30: "")
    (tmp_path / ".config" / "autostart").mkdir(parents=True)
    (tmp_path / ".config" / "autostart" / "x.desktop").write_text("[Desktop Entry]\nExec=/home/u/.local/bin/vyrii\n")
    assert doctor.autostart_places("vyrii", "linux")
    assert doctor.autostart_places("syryn", "linux") == []


def test_ports_someone_else_on_our_port():
    def pager(port):
        return {5000: (True, "Vyrii"), 8099: (True, "Jupyter"), 8090: (True, "HTTP 401 (asks a password)")}.get(port, (False, ""))
    got = doctor.check_ports(pager)
    assert "vyrii :5000" in got[0].text and "alkonost :8090" in got[0].text
    assert any(f.level == "warn" and "8099" in f.text and "Jupyter" in f.text for f in got)


def test_envs_submodule_and_stale_metadata(tmp_path):
    clone = tmp_path / "vyrii"
    clone.mkdir()
    (clone / ".git").write_text("gitdir: ../.git/modules/vyrii\n")
    (clone / "pyproject.toml").write_text('[project]\nname = "vyrii"\nversion = "0.1.29"\n')
    e = Env(python="p", prefix="/e", kind="system", version="3.12.0",
            packages={"vyrii": {"version": "0.1.24", "editable": True, "source": clone.as_uri()}})
    got = doctor.check_envs([e])
    assert any(f.level == "warn" and "submodule" in f.text for f in got)
    assert any(f.level == "note" and "vyrii 0.1.24->0.1.29" in f.text for f in got)


# ── panteon install ──────────────────────────────────────────────────────────

from panteon import install as inst
from panteon.tools import BY_PACKAGE


def _tools(*names):
    return [BY_PACKAGE[n] for n in names]


def test_install_wanted_platforms():
    lin = {t.package for t in inst.wanted("linux")}
    win = {t.package for t in inst.wanted("win32")}
    assert "syryn" in lin and "syryn" not in win
    assert "panteon" not in lin


def test_install_pipx_only_what_is_lacking():
    env = Env(python="py", prefix="/p/venvs/panteon", kind="pipx", pipx_name="panteon",
              packages={"vyrii": {"version": "1"}, "boyan": {"version": "1"}})
    has = lambda cmd: cmd == "vyrii"                       # vyrii runs; boyan hidden; magura absent
    pl = inst.make_plan(env, _tools("vyrii", "boyan", "magura"), has, pipx="pipx")
    assert pl.present == ["vyrii"] and pl.hidden == ["boyan"] and pl.absent == ["magura"]
    assert pl.commands == [["pipx", "inject", "--include-apps", "panteon", "magura"],
                           ["pipx", "inject", "--include-apps", "--force", "panteon", "boyan"]]


def test_install_nothing_to_do():
    env = Env(python="py", kind="pipx", pipx_name="panteon")
    pl = inst.make_plan(env, _tools("vyrii", "boyan"), lambda c: True, pipx="pipx")
    assert not pl.commands and not pl.blocked and pl.present == ["vyrii", "boyan"]


def test_install_venv_pip_and_path_note():
    env = Env(python="py", kind="venv", packages={"boyan": {"version": "1"}})
    pl = inst.make_plan(env, _tools("boyan", "magura"), lambda c: False, scripts="/v/bin")
    assert pl.commands == [["py", "-m", "pip", "install", "magura"]]
    assert pl.notes and "/v/bin" in pl.notes[0] and "boyan" in pl.notes[0]


def test_install_user_flag_follows_panteon():
    env = Env(python="py", kind="system", packages={"panteon": {"version": "1", "user": True}})
    pl = inst.make_plan(env, _tools("boyan"), lambda c: False)
    assert pl.commands == [["py", "-m", "pip", "install", "boyan", "--user"]]


def test_install_managed_and_no_pipx_are_blocked():
    pl = inst.make_plan(Env(python="py", kind="managed"), _tools("boyan"), lambda c: False)
    assert pl.blocked and not pl.commands
    pl = inst.make_plan(Env(python="py", kind="pipx", pipx_name="panteon"), _tools("boyan"),
                        lambda c: False, pipx=None)
    assert pl.blocked and not pl.commands


def test_install_finder_looks_in_extra_dirs(tmp_path):
    name = "zz_pantheon_test_cmd"
    exe = tmp_path / (name + (".exe" if os.name == "nt" else ""))
    exe.write_text("")
    exe.chmod(0o755)
    assert not inst.command_finder([])(name)
    assert inst.command_finder([str(tmp_path)])(name)


# ── uninstall ────────────────────────────────────────────────────────────────
from panteon import uninstall as un


def _e(kind, prefix, pk, name="", has_pip=True):
    return Env(python=prefix + "/python", prefix=prefix, kind=kind, pipx_name=name,
               has_pip=has_pip, packages={k: {"version": "1", **v} for k, v in pk.items()})


def test_uninstall_pipx_whole_venvs_and_own_last_by_hand_on_windows():
    own = _e("pipx", "/px/panteon", {"panteon": {}, "vyrii": {}, "chur": {}}, "panteon")
    alone = _e("pipx", "/px/yasna", {"yasna": {}}, "yasna")
    steps = un.plan([own, alone], "pipx", platform="win32", prefix="/px/panteon")
    assert [s.env.pipx_name for s in steps] == ["yasna", "panteon"]          # own environment last
    assert steps[0].commands == [["pipx", "uninstall", "yasna"]]
    assert steps[1].own and steps[1].commands == []
    assert steps[1].by_hand == [["pipx", "uninstall", "panteon"]]           # a running venv cannot go
    linux = un.plan([own], "pipx", platform="linux", prefix="/px/panteon")
    assert linux[0].commands == [["pipx", "uninstall", "panteon"]] and not linux[0].by_hand


def test_uninstall_foreign_pipx_venv_gets_uninject():
    v = _e("pipx", "/px/mytools", {"vyrii": {}, "khors": {}}, "mytools")
    st = un.plan([v], "pipx", prefix="/elsewhere")[0]
    assert st.commands == [["pipx", "uninject", "mytools", "khors", "vyrii"]]


def test_uninstall_only_keeps_the_venv():
    own = _e("pipx", "/px/panteon", {"panteon": {}, "vyrii": {}}, "panteon")
    st = un.plan([own], "pipx", only=un.by_command({"vyrii"}), prefix="/x")[0]
    assert st.commands == [["pipx", "uninject", "panteon", "vyrii"]]


def test_uninstall_editable_kept_unless_asked():
    v = _e("venv", "/v", {"vyrii": {"editable": True, "source": "file:///c/Projects/vyrii"}, "yasna": {}})
    st = un.plan([v], None, prefix="/x")[0]
    assert st.remove == ["yasna"] and st.kept[0][0] == "vyrii"
    assert st.commands == [["/v/python", "-m", "pip", "uninstall", "-y", "yasna"]]
    st = un.plan([v], None, editable=True, prefix="/x")[0]
    assert st.remove == ["vyrii", "yasna"]


def test_uninstall_own_pip_env_panteon_by_hand_on_windows():
    v = _e("system", "/py", {"panteon": {}, "vyrii": {}})
    st = un.plan([v], None, platform="win32", prefix="/py")[0]
    assert st.commands == [["/py/python", "-m", "pip", "uninstall", "-y", "vyrii"]]
    assert st.by_hand == [["/py/python", "-m", "pip", "uninstall", "-y", "panteon"]]


def test_uninstall_managed_blocked_and_names():
    st = un.plan([_e("managed", "/usr", {"vyrii": {}})], None, prefix="/x")[0]
    assert st.blocked and not st.commands
    assert un.by_command({"gamayun"}) == {"gamayun-ontology"}
    assert un.unknown({"gamayun", "vyrii", "nope"}) == ["nope"]
    assert un.plan([_e("venv", "/v", {})], None, prefix="/x") == []
