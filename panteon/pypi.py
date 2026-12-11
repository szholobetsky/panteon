"""The latest release of each package on PyPI (its JSON API), asked in parallel."""
from __future__ import annotations

import json
import re
import urllib.request
from concurrent.futures import ThreadPoolExecutor

URL = "https://pypi.org/pypi/{}/json"


def latest_one(package: str, timeout: float = 15) -> str | None:
    req = urllib.request.Request(URL.format(package), headers={"User-Agent": "panteon"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)["info"]["version"]
    except Exception:
        return None


def latest(packages, timeout: float = 15) -> dict[str, str | None]:
    """{package: latest version or None (not on PyPI / no network)}."""
    packages = list(packages)
    with ThreadPoolExecutor(max_workers=8) as ex:
        return dict(zip(packages, ex.map(lambda p: latest_one(p, timeout), packages)))


def vkey(v: str) -> tuple:
    """A sortable key of a plain release version: '0.1.10' > '0.1.9'; a pre-release
    ('0.2.0rc1') counts below its release. Enough for the pantheon's own numbering."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)(.*)$", v or "")
    if not m:
        return ((), 0)
    nums = tuple(int(x) for x in m.group(1).split("."))
    nums = nums + (0,) * (4 - len(nums)) if len(nums) < 4 else nums
    return (nums, 0 if m.group(2).strip() else 1)


def newer(latest_v: str | None, installed: str | None) -> bool:
    return bool(latest_v and installed) and vkey(latest_v) > vkey(installed)
