"""Bind the release-lane source, runtime and dependency lock to the exact archive."""
from datetime import datetime, timezone
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import re
import subprocess
import sys


def sha(path: Path) -> str:
    with path.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def main():
    repository, closure, package, out = (Path(value).resolve() for value in sys.argv[1:])
    candidate = json.loads(closure.read_bytes())
    archived = candidate["archive"]["archive_a"]
    if sha(package) != archived["sha256"] or package.stat().st_size != archived["bytes"]:
        raise ValueError("Candidate archive identity differs")
    versioned = repository / "release/v0.4.0"
    root = candidate["candidate"]["candidate_root_sha256"]
    source = subprocess.check_output(["git", "-C", repository, "rev-parse", "HEAD"], text=True).strip()
    package_lock = repository / "requirements-lock.txt"
    sys.path.insert(0, str(repository / "scripts"))
    from create_release_metadata import locked_packages

    packages = []
    edges = []
    our_id = "SPDXRef-LandRegistryV040"
    packages.append({"name": "okf-landregistry", "SPDXID": our_id, "versionInfo": "0.4.0",
                     "downloadLocation": "NOASSERTION", "filesAnalyzed": False,
                     "licenseConcluded": "NOASSERTION", "licenseDeclared": "NOASSERTION",
                     "copyrightText": "NOASSERTION",
                     "checksums": [{"algorithm": "SHA256", "checksumValue": archived["sha256"]}]})
    for name, locked in locked_packages(package_lock.read_bytes()):
        if version(name) != locked:
            raise ValueError(f"Installed dependency differs: {name}")
        tool_id = "SPDXRef-Tool-" + re.sub(r"[^A-Za-z0-9.-]+", "-", name)
        packages.append({"name": name, "SPDXID": tool_id, "versionInfo": locked,
                         "downloadLocation": "NOASSERTION", "filesAnalyzed": False,
                         "licenseConcluded": "NOASSERTION", "licenseDeclared": "NOASSERTION",
                         "copyrightText": "NOASSERTION"})
        edges.append({"spdxElementId": tool_id, "relatedSpdxElement": our_id,
                      "relationshipType": "BUILD_TOOL_OF"})
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    sbom = {"spdxVersion": "SPDX-2.3", "dataLicense": "CC0-1.0", "SPDXID": "SPDXRef-DOCUMENT",
            "name": "Land Registry v0.4.0 exact candidate",
            "documentNamespace": f"https://spdx.org/spdxdocs/hmlr-v040-{root}",
            "creationInfo": {"created": now, "creators": ["Tool: land-registry-v040-package-metadata"]},
            "documentDescribes": [our_id], "packages": packages, "relationships": edges}
    source_paths = [p for p in sorted(versioned.iterdir()) if p.is_file()]
    source_paths += [package_lock, repository / "contracts/okf-explorer.consumer-lock.json",
                     repository / ".github/workflows/land-registry-v040.yml"]
    provenance = {
        "schema": "okf-hmlr-v040-provenance.v1", "statement_signed": False,
        "product_version": "0.4.0", "candidate_git_commit": source, "candidate_root_sha256": root,
        "archive": {"bytes": archived["bytes"], "sha256": archived["sha256"]},
        "materials": [{"path": p.relative_to(repository).as_posix(), "sha256": sha(p)} for p in source_paths],
        "builder": {"python": sys.version.split()[0],
                    "node": subprocess.check_output(["node", "--version"], text=True).strip(),
                    "source_acquisition": "none"},
    }
    out.mkdir(exist_ok=False)
    for name, payload in (("sbom.spdx.json", sbom), ("provenance.json", provenance)):
        with (out / name).open("x") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")


if __name__ == "__main__":
    main()
