"""Verify an independent reader-candidate closure and compare two unreleased archives."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile
from test_endpoint_labels import check as verify_endpoint_label


ARCHIVE_TIMESTAMP = "2026-11-28T00:00:00Z"
EXPECTED_ASSERTION_COUNT = 22267
FROZEN_COMMIT = "88343c37cdc437a73078bd179707d16cb5919baf"
FROZEN_RELEASE_ROOT = "6a29e38e7bb805aafb7f36ba8d1fa4ce976875f45997049cd4808d6ede7f75e1"
FROZEN_DESCRIPTOR_HASH = "36d21eee6b3fcf85ea1a9f9a6501e39d73acba3aef9904c4120075878d4b4b5d"
FROZEN_GRAPH_HASH = "68ad7d1ce1b919cbb11f90d79205a14853c1db4b7d9776faebbaac3e64e8489b"

if not __debug__:
    raise SystemExit("Candidate verification requires assertions enabled")


def sum_file(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def check_ref(root: Path, ref: dict) -> bytes:
    name = ref["path"]
    path = root / name
    assert path.resolve().is_relative_to(root) and not path.is_symlink(), name
    data = path.read_bytes()
    assert len(data) == ref["bytes"], name
    assert hashlib.sha256(data).hexdigest() == ref["sha256"], name
    return data


def check_candidate(root: Path, predecessor: Path, receipt: dict, proof: Path) -> dict:
    from check_release_approval import validate_release_approval
    from check_release_transition import _parse_manifest

    checksums = root / "CHECKSUMS.sha256"
    release_root = validate_release_approval(checksums, receipt["candidate_root_sha256"])
    listed, parsed_root = _parse_manifest(checksums.read_bytes())
    assert parsed_root == release_root
    tree = list(root.rglob("*"))
    assert all(not item.is_symlink() and (item.is_file() or item.is_dir()) for item in tree)
    assert {item[1] for item in listed} | {"CHECKSUMS.sha256"} == {
        path.relative_to(root).as_posix() for path in tree if path.is_file()
    }
    descriptor = json.loads(check_ref(root, receipt["descriptor"]))
    assert descriptor["version"] == "0.4.0"
    assert descriptor["okf_version"] == "0.3"
    assert descriptor["release_at"] is None
    assert descriptor["publication_state"] == "unreleased-candidate"

    for name, reference in descriptor["entrypoint_integrity"].items():
        target = descriptor["entrypoints"][name]
        assert reference["path"] == (target["path"] if isinstance(target, dict) else target)
        check_ref(root, reference)
    predecessor_revision = subprocess.check_output(
        ["git", "-C", predecessor.parent, "rev-parse", "HEAD"], text=True, timeout=15
    ).strip()
    assert predecessor_revision == receipt["predecessor_revision"] == FROZEN_COMMIT
    assert validate_release_approval(predecessor / "CHECKSUMS.sha256", FROZEN_RELEASE_ROOT) == receipt["predecessor_release_root_sha256"]
    old_bytes = (predecessor / "okf-explorer.json").read_bytes()
    assert hashlib.sha256(old_bytes).hexdigest() == FROZEN_DESCRIPTOR_HASH
    old = json.loads(old_bytes)
    assert descriptor["snapshot"] == old["snapshot"]
    labels = verify_endpoint_label(root, predecessor, proof)
    manifest = json.loads(check_ref(root, labels["data_manifest_reference"]))
    manifest["indexes"].pop("endpoint_labels")
    original_manifest = json.loads(check_ref(predecessor, old["entrypoint_integrity"]["data_manifest"]))
    manifest["integrity"]["manifest_root_sha256"] = original_manifest["integrity"]["manifest_root_sha256"]
    assert manifest == original_manifest
    content = json.loads(check_ref(root, descriptor["entrypoint_integrity"]["core03_graph_manifest"]))
    records = json.loads(check_ref(root, content["record_route_index"]))
    declared_source = json.loads(check_ref(root, content["core_source"]))
    assert len(records) == declared_source["records"] == content["semantic_route_identities"] == 10951
    assert content["reader_primary_records"] == descriptor["counts"]["records"] == 2203
    graph_members = content["typed_relationships"]["chunks"]
    assert content["reader_data_manifest"] == labels["data_manifest_reference"]
    assert content["reader_typed_relationship_runtime"] == old["entrypoints"]["relationship_runtime"]
    frozen_bytes = (predecessor / "okf-bundle.jsonld").read_bytes()
    assert hashlib.sha256(frozen_bytes).hexdigest() == FROZEN_GRAPH_HASH
    frozen = json.loads(frozen_bytes)
    frozen_graph = frozen.pop("@graph")
    frozen_nodes = {row["@id"]: row for row in frozen_graph}
    assert len(frozen_nodes) == len(frozen_graph)
    archive_header = content["retained_full_semantic_serialisations"]["frozen_graph_header"]
    assert json.loads(check_ref(root, archive_header)) == frozen

    source_rows = {row["path"]: row for row in declared_source["members"]}
    codes = {row["concept_path"]: (route, row["semantic_iri"]) for route, row in records.items()}
    verified_graph = set()
    check_ref(root, declared_source["archive"])
    with tarfile.open(root / declared_source["archive"]["path"], mode="r:gz") as archive:
        members = archive.getmembers()
        assert len(members) == len(source_rows)
        assert {item.name for item in members} == source_rows.keys()
        source_paths = {record["concept_path"] for record in records.values()}
        assert source_paths | {"index.md"} == source_rows.keys()
        for item in members:
            expected = source_rows[item.name]
            assert item.isfile() and item.size == expected["bytes"]
            with archive.extractfile(item) as entry:
                data = entry.read()
            assert hashlib.sha256(data).hexdigest() == expected["sha256"]
            if item.name in codes:
                route, identity = codes[item.name]
                start, yaml, end = data.splitlines()
                assert start == end == b"---", item.name
                node = json.loads(yaml)["x-hmlr-source-node"]
                assert node == frozen_nodes[identity] and node["route"] == route
                assert identity not in verified_graph
                verified_graph.add(identity)
    ids = set()
    packet = json.loads(check_ref(root, descriptor["entrypoint_integrity"]["ai_context"]))
    source_rows = json.loads(check_ref(root, packet["source_record"]))
    source, = (row for row in source_rows if row["route"] == packet["reader_route"])
    assert source["title"] == packet["official_source"]["title"]
    assert source["url"] == packet["official_source"]["url"]
    expected_question_rows = {row["assertion"]["@id"]: row for row in packet["assertions"]}
    found = set()
    for member in graph_members:
        values = json.loads(check_ref(root, member))
        assert len(values) == member["assertions"]
        for assertion in values:
            identity = assertion["@id"]
            assert identity not in ids, identity
            assert assertion == frozen_nodes[identity] and identity not in verified_graph
            ids.add(identity)
            verified_graph.add(identity)
            endpoints = (("source_route", "rdf:subject"), ("target_route", "rdf:object"))
            for route, key in endpoints:
                assert records[assertion[route]]["semantic_iri"] == assertion[key]["@id"]
            if identity in expected_question_rows:
                binding = expected_question_rows[identity]
                assert binding["shard"] == member and binding["assertion"] == assertion
                found.add(identity)
    assert found == expected_question_rows.keys()
    assert verified_graph == frozen_nodes.keys()
    assert len(ids) == content["typed_relationships"]["assertion_count"] == EXPECTED_ASSERTION_COUNT
    canonical_ids = json.dumps(sorted(ids), separators=(",", ":"), ensure_ascii=False).encode()
    assert hashlib.sha256(canonical_ids).hexdigest() == content["typed_relationships"]["sorted_assertion_ids_sha256"]
    return {"candidate_root_sha256": release_root, "descriptor": receipt["descriptor"],
            "source_members": len(declared_source["members"]), "chunk_count": len(graph_members),
            "semantic_objects_equal_to_frozen": len(verified_graph),
            "rights_endpoint": labels,
            "relationships": len(ids), "ai_packet_assertions": len(found),
            "listed_candidate_files": len(listed) + 1}


def archive_pair(roots: tuple[Path, Path], output: Path) -> dict:
    from package_release import create_candidate_archive

    zip_a, zip_b = (output / name for name in ("candidate-a.zip", "candidate-b.zip"))
    first, second = (create_candidate_archive(bundle=root, output=target, version="0.4.0",
                                              candidate_at=ARCHIVE_TIMESTAMP)
                     for root, target in zip(roots, (zip_a, zip_b)))
    assert first["sha256"] == second["sha256"] and first["bytes"] == second["bytes"]
    with zipfile.ZipFile(zip_a) as archive:
        assert archive.testzip() is None
        prefix = "okf-landregistry-0.4.0/"
        expected = {prefix + path.relative_to(roots[0]).as_posix()
                    for path in roots[0].rglob("*") if path.is_file()}
        assert len(archive.infolist()) == len(expected)
        assert set(archive.namelist()) == expected
        for name in sorted(expected):
            with archive.open(name) as handle:
                assert hashlib.file_digest(handle, "sha256").hexdigest() == sum_file(roots[0] / name.removeprefix(prefix))
    return {"archive_a": first, "archive_b": second, "archived_members_validated": len(expected),
            "archive_bytes_match": True, "archive_headroom_bytes": 50_000_000 - first["bytes"]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("predecessor_checkout", type=Path)
    parser.add_argument("bundle_a", type=Path)
    parser.add_argument("bundle_b", type=Path)
    parser.add_argument("receipt_a", type=Path)
    parser.add_argument("receipt_b", type=Path)
    parser.add_argument("archive_directory", type=Path)
    parser.add_argument("result", type=Path)
    parser.add_argument("source_proof", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.predecessor_checkout / "scripts"))
    left, right = (json.loads(path.read_bytes()) for path in (args.receipt_a, args.receipt_b))
    assert left == right, "The two candidate roots or descriptor bytes differ"
    roots = (args.bundle_a.resolve(strict=True), args.bundle_b.resolve(strict=True))
    args.archive_directory.mkdir(exist_ok=False)
    result = {"schema": "hmlr-core03-local-reproducible-archive.v1",
              "status": "passed",
              "scope": "Local checksum, source, AI packet, typed graph and archive checks for review. No G9 or release authority.",
              "candidate": check_candidate(roots[0], args.predecessor_checkout / "bundle", left, args.source_proof),
              "archive": archive_pair(roots, args.archive_directory)}
    args.result.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
