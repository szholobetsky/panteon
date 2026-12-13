"""The pantheon: every package panteon knows, its commands and its web page's default port.

One list for status, update and (later) setup. A new tool = one line here + one line in
pyproject.toml's dependencies.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Tool:
    package: str                 # the name on PyPI
    commands: tuple = ()         # console commands it installs (used to find where it lives)
    port: int | None = None      # the web UI's default port, None = no page
    about: str = ""
    platforms: tuple = field(default=())   # empty = every platform


TOOLS = [
    Tool("vyrii", ("vyrii",), 5000, "local AI web UI: chat, files, tools bar, process tab"),
    Tool("alkonost", ("alkonost",), 8090, "task board and cockpit of 1bcoder's flows"),
    Tool("khors", ("khors",), None, "md document editor drawer inside vyrii / alkonost"),
    Tool("chur", ("chur",), 8096, "projects as folders of md files: table, search, saved views"),
    Tool("simargl", ("simargl", "simargl-mcp"), 8099, "semantic search over the task history"),
    Tool("magura", ("magura",), 8092, "a term through the code; triangulation"),
    Tool("boyan", ("boyan",), 8094, "the project's own words"),
    Tool("gamayun-ontology", ("gamayun",), 8095, "statistical ontology, no LLM"),
    Tool("svitovyd", ("svitovyd", "svitovyd-mcp"), 8097, "project map"),
    Tool("mokosh", ("mokosh",), 8093, "dataset: commits + tracker tasks"),
    Tool("1bcoder", ("1bcoder",), None, "coding assistant in the terminal"),
    Tool("yasna", ("yasna",), None, "session memory of AI agents"),
    Tool("radogast", ("radogast",), None, "context drift monitor"),
    Tool("syryn", ("syryn",), None, "Bluetooth beacon P:<ip>", ("linux",)),
    Tool("panteon", ("panteon",), None, "this installer: install, status, update, doctor"),
]

PACKAGES = [t.package for t in TOOLS]

# the tools a computer usually serves all the time: doctor checks that they start with the system
AUTOSTART = ["vyrii", "syryn"]
BY_PACKAGE = {t.package: t for t in TOOLS}


def norm(name: str) -> str:
    """PyPI's normalized form (PEP 503): case, '_' and '.' do not matter."""
    import re
    return re.sub(r"[-_.]+", "-", name).lower()
