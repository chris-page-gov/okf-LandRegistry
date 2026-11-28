"""Focused contract check for the Core 0.3 Reader rights endpoint label."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from pathlib import Path


ROUTE = "rights/rights-76093b40870d2f36982d4ca5"
IRI = "https://chris-page-gov.github.io/okf-LandRegistry/rights/RIGHT-GOVUK"
LABEL = "GOV.UK and HM Land Registry page metadata"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def reference(root: Path, name: str) -> dict:
    path = root / name
    data = path.read_bytes()
    return {"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def check(candidate: Path, predecessor: Path, proof: Path) -> dict:
    descriptor = json.loads((candidate / "okf-explorer.json").read_bytes())
    manifest_ref = descriptor["entrypoint_integrity"]["data_manifest"]
    label_ref = descriptor["entrypoint_integrity"]["endpoint_labels"]
    require(descriptor["entrypoints"]["data_manifest"] == manifest_ref, "Descriptor manifest binding differs")
    require(descriptor["entrypoints"]["endpoint_labels"] == label_ref, "Descriptor label binding differs")
    require(reference(candidate, manifest_ref["path"]) == manifest_ref, "Data manifest descriptor hash mismatch")
    require(reference(candidate, label_ref["path"]) == label_ref, "Label descriptor hash mismatch")

    manifest = json.loads((candidate / manifest_ref["path"]).read_bytes())
    index_ref = manifest["indexes"]["endpoint_labels"]
    require(index_ref == label_ref, "Manifest and descriptor label bindings differ")
    require(manifest["snapshot"] == descriptor["snapshot"], "Manifest snapshot mismatch")
    require(manifest["integrity"]["manifest_root_sha256"] == descriptor["data_plane_manifest_root_sha256"],
            "Manifest and descriptor plane roots differ")
    projection = candidate / "data/explorer"
    refs = [reference(candidate, path.relative_to(candidate).as_posix())
            for path in sorted(projection.rglob("*"))
            if path.is_file() and path != candidate / manifest_ref["path"]]
    refs.append(reference(candidate, manifest["indexes"]["relationship_runtime"]["path"]))
    refs.sort(key=lambda row: row["path"])
    root_hash = hashlib.sha256((json.dumps(refs, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()).hexdigest()
    require(root_hash == manifest["integrity"]["manifest_root_sha256"], "Data-plane root does not cover label index")

    require(label_ref["path"].endswith(".json.gz"), "Label transport must stay compressed for the Reader")
    labels = json.loads(gzip.decompress((candidate / label_ref["path"]).read_bytes()))
    require(labels["schema"] == "okf-explorer-endpoint-label-index.v1", "Unexpected label schema")
    require(labels["snapshot"] == descriptor["snapshot"], "Label snapshot mismatch")
    require(labels["opaque_identifier_patterns"] == [],
            "Broad custom identifier patterns can hide readable evidence paths")
    authored_routes = json.loads((proof / "proof/record-routes.json").read_bytes())
    by_route = {row["route"]: row for row in labels["entries"]}
    require(len(by_route) == len(labels["entries"]) == labels["counts"]["entries"] == 10951,
            "Endpoint label count or uniqueness differs from the source")
    require(set(by_route) == set(authored_routes), "Display label index would hide a governed route")
    require(all(row["iri"] == authored_routes[route]["semantic_iri"] for route, row in by_route.items()),
            "Display label identity differs from the frozen source route")
    entries = [row for row in labels["entries"] if row["route"] == ROUTE]
    require(len(entries) == 1, "Known rights route must have exactly one label")
    entry = entries[0]
    require(entry["iri"] == IRI and entry["label"] == LABEL, "Rights identity or source label changed")
    require(entry["type"] == "Rights statement" and entry["language"] == "en-GB", "Rights label type/language mismatch")
    require(entry["label_authority"]["class"] == "domain-profile", "Rights label authority class mismatch")

    assertion_count = 0
    proof_manifest = json.loads((proof / "manifest.json").read_bytes())
    for chunk in proof_manifest["assertion_chunks"]:
        candidate_bytes = (candidate / chunk["path"]).read_bytes()
        require(candidate_bytes == (proof / chunk["path"]).read_bytes(),
                f"Frozen assertion chunk changed: {chunk['path']}")
        rows = json.loads(candidate_bytes)
        assertion_count += sum(
            row.get("target_route") == ROUTE
            and isinstance(row.get("target"), dict)
            and row["target"].get("@id") == IRI
            for row in rows
        )
    require(assertion_count == 3736, "Frozen coverage of the known rights endpoint changed")
    require((candidate / "okf-bundle.jsonld").read_bytes() == (predecessor / "okf-bundle.jsonld").read_bytes(),
            "Frozen JSON-LD changed")
    require(descriptor["description"].find("not legal advice") >= 0, "Candidate journey disclaimer missing")
    return {"status": "passed", "route": ROUTE, "iri": IRI, "label": LABEL,
            "all_governed_label_routes": len(by_route),
            "matching_frozen_assertions": assertion_count, "label_reference": label_ref,
            "data_manifest_reference": manifest_ref, "data_plane_root_sha256": root_hash}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate", type=Path)
    parser.add_argument("predecessor", type=Path)
    parser.add_argument("proof", type=Path)
    args = parser.parse_args()
    print(json.dumps(check(args.candidate, args.predecessor, args.proof), indent=2))


if __name__ == "__main__":
    main()
