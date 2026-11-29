"""Known security problems in the phone/TV app's libraries (osv.dev, Google's open vulnerability database).

Usage (from the repo):  .venv\\Scripts\\python tools\\android_vulns.py
Asks Gradle for the release build's resolved libraries, then sends their names and versions (public
information, nothing else) to https://api.osv.dev in one batch. Prints each library with known problems
and the version that fixes them; exit code 1 if any were found (part of the release checklist).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / "android"
JBR = r"C:\Program Files\Android\Android Studio\jbr"
LINE = re.compile(r"[+\\]--- ([\w.\-]+):([\w.\-]+):(\S+?)(?: -> (\S+))?(?: \([c*]\))?$")


def resolved(text: str) -> dict[tuple[str, str], str]:
    """group:artifact -> the version Gradle actually uses ("1.0 -> 1.2" means 1.2)."""
    out = {}
    for raw in text.splitlines():
        m = LINE.search(raw.strip())
        if m:
            group, artifact, asked, got = m.groups()
            version = (got or asked).strip()
            if re.match(r"^\d", version):
                out[(group, artifact)] = version
    return out


def gradle_tree() -> str:
    env = dict(os.environ, JAVA_HOME=os.environ.get("JAVA_HOME") or JBR)
    gradlew = ANDROID / ("gradlew.bat" if os.name == "nt" else "gradlew")
    p = subprocess.run([str(gradlew), "-q", ":app:dependencies", "--configuration", "releaseRuntimeClasspath"],
                       cwd=ANDROID, env=env, capture_output=True, text=True, check=True)
    return p.stdout


def osv(packages: dict[tuple[str, str], str]) -> list[tuple[str, str, list[str]]]:
    keys = sorted(packages)
    queries = [{"package": {"ecosystem": "Maven", "name": f"{g}:{a}"}, "version": packages[(g, a)]} for g, a in keys]
    found = []
    for start in range(0, len(queries), 500):
        body = json.dumps({"queries": queries[start:start + 500]}).encode()
        req = Request("https://api.osv.dev/v1/querybatch", data=body, headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=60) as r:  # noqa: S310 - fixed https address
            results = json.load(r)["results"]
        for (g, a), res in zip(keys[start:start + 500], results, strict=True):
            ids = [v["id"] for v in res.get("vulns") or []]
            if ids:
                found.append((f"{g}:{a}", packages[(g, a)], ids))
    return found


def details(vuln_id: str) -> str:
    with urlopen(f"https://api.osv.dev/v1/vulns/{vuln_id}", timeout=30) as r:  # noqa: S310
        v = json.load(r)
    fixed = sorted({e["fixed"] for a in v.get("affected", []) for rg in a.get("ranges", [])
                    for e in rg.get("events", []) if "fixed" in e})
    return f"{vuln_id}: {(v.get('summary') or v.get('details') or '')[:110]} (fixed in {', '.join(fixed) or '?'})"


def main() -> int:
    tree = Path(sys.argv[1]).read_text(encoding="utf-8") if len(sys.argv) > 1 else gradle_tree()
    packages = resolved(tree)
    found = osv(packages)
    print(f"Checked {len(packages)} libraries of the phone/TV app against osv.dev")
    for name, version, ids in found:
        print(f"\n{name} {version}")
        for i in ids:
            print("   " + details(i))
    if not found:
        print("No known vulnerabilities.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
