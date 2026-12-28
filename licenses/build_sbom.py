#!/usr/bin/env python3
"""Regenerate licenses/sbom.json from the current first-party tree and third-party inventory."""
import hashlib
import json
import os
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE_DIGEST = "sha256:239247b4474bd06f64928957080b8b3f0e6b889288c1d1c9cbe77ad489628254"

COMPONENTS = [
    {"name": "python:3.11-slim-bookworm", "version": "3.11-slim-bookworm", "license": "Python-2.0+Debian-DFSG",
     "source": "https://hub.docker.com/_/python", "sha256": BASE_DIGEST, "bundled": True, "scope": "base-image"},
    {"name": "Python", "version": "3.11.18", "license": "PSF-2.0", "source": "https://www.python.org/",
     "sha256": "22e747b1e8a04719d4af2094133a0479b33728d2e4d03ab01539064dc6f45cfb", "bundled": True, "scope": "base-image-runtime"},
    {"name": "SQLite", "version": "3.40.1", "license": "Public-Domain", "source": "https://www.sqlite.org/",
     "sha256": "2e6eef9a727f081f0d453b4e5e6cbd8b9ef8b6f86cbf7681cbad444d3b0b55c8", "bundled": True, "scope": "base-image-runtime"},
    {"name": "Debian GNU/Linux", "version": "12-bookworm-slim", "license": "Debian-DFSG", "source": "https://www.debian.org/legal/licenses/",
     "sha256": BASE_DIGEST, "bundled": True, "scope": "base-image-os"},
    {"name": "R3 Corda", "version": "4.11", "license": "Apache-2.0", "source": "https://github.com/corda/corda",
     "sha256": "not-bundled", "bundled": False, "scope": "design-reference"},
    {"name": "Hyperledger Sawtooth", "version": "1.2", "license": "Apache-2.0", "source": "https://github.com/hyperledger/sawtooth-core",
     "sha256": "not-bundled", "bundled": False, "scope": "design-reference"},
    {"name": "reinledger-benchmark", "version": "1.0.0", "license": "Apache-2.0",
     "source": "first-party-repository", "sha256": "per-file", "bundled": True, "scope": "first-party"},
]

SCAN_ROOTS = ["harbor/reinledger/environment/app", "harbor/reinledger/solution", "harbor/reinledger/tests"]


def main():
    files = []
    for rel_root in SCAN_ROOTS:
        base = os.path.join(ROOT, *rel_root.split("/"))
        for cur, dirs, names in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in ("__pycache__", ".pytest_cache"))
            for name in sorted(names):
                if name.endswith(".pyc") or name.endswith(".pyo"):
                    continue
                path = os.path.join(cur, name)
                rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
                with open(path, "rb") as handle:
                    data = handle.read()
                files.append({"path": rel, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()})
    files.sort(key=lambda f: f["path"])
    sbom = {"format": "REIN-SBOM-1.0", "generated_utc": datetime.now(timezone.utc).isoformat(),
            "project": {"name": "reinledger-benchmark", "version": "1.0.0", "license": "Apache-2.0",
                        "spdx": "Apache-2.0", "seed": 20261228},
            "components": COMPONENTS, "files": files, "file_count": len(files)}
    with open(os.path.join(HERE, "sbom.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(sbom, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print("SBOM_OK files=%d components=%d" % (len(files), len(COMPONENTS)))


if __name__ == "__main__":
    main()