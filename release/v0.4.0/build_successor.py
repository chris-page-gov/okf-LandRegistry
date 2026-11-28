"""Assemble a versioned, offline HM Land Registry Core 0.3 review candidate."""
from __future__ import annotations

import argparse
from collections.abc import Iterable
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
from shutil import copyfile
import subprocess
import sys
import tarfile

from versioned_site import STYLE, pages


PRODUCT = "0.4.0"
CORE = "0.3"
PREDECESSOR_COMMIT = "88343c37cdc437a73078bd179707d16cb5919baf"
PREDECESSOR_RELEASE_ROOT = "6a29e38e7bb805aafb7f36ba8d1fa4ce976875f45997049cd4808d6ede7f75e1"
PREDECESSOR_DESCRIPTOR_SHA256 = "36d21eee6b3fcf85ea1a9f9a6501e39d73acba3aef9904c4120075878d4b4b5d"
SOURCE_PROOF_SHA256 = "86aa9b75b0970f76e5e72e6fb64f749d515a453b0d3674100e94b604032a792c"
SPEC = (
    "https://github.com/open-knowledge-format/open-knowledge-format/blob/"
    "527e81aff55992be21507e97004286789126f88c/SPEC.md"
)
HMLR = "https://www.gov.uk/government/organisations/land-registry"
CLAIM = (
    "Independent, metadata-only review candidate using a frozen snapshot. "
    "Use the source links to check current arrangements. "
    "This candidate does not establish ownership, priority or an exact legal boundary."
)
ROOT_MARKER = "# release-root-sha256: "
MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_BUNDLE_BYTES = 1024 * 1024 * 1024
MAX_ENTRIES = 2000
GZIP_LEVEL = 9
RIGHTS_ROUTE = "rights/rights-76093b40870d2f36982d4ca5"
RIGHTS_IRI = "https://chris-page-gov.github.io/okf-LandRegistry/rights/RIGHT-GOVUK"
ENDPOINT_LABEL_AUTHORITY = (
    "https://github.com/chris-page-gov/okf-LandRegistry/blob/"
    "88343c37cdc437a73078bd179707d16cb5919baf/bundle/data/rights.json"
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def serialise(document: object) -> bytes:
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def safe_member(root: Path, path: str) -> Path:
    relative = PurePosixPath(path)
    require(relative.as_posix() == path and not relative.is_absolute()
            and ".." not in relative.parts and "\\" not in path, f"Unsafe path {path}")
    candidate = root / relative
    require(candidate.resolve().is_relative_to(root) and candidate.is_file()
            and not candidate.is_symlink(), f"Unsafe input member {path}")
    return candidate


def ref(root: Path, path: str) -> dict[str, object]:
    file = safe_member(root, path)
    return {"path": path, "bytes": file.stat().st_size, "sha256": sha256(file)}


DISPLAY_TYPES = {
    "LinguisticSystem": "Language",
    "Activity": "Provenance activity",
    "Agent": "Agent",
    "Catalog": "Catalogue",
    "CreativeWork": "Creative work",
    "SoftwareSourceCode": "Software source code",
    "Dataset": "Dataset",
    "DataService": "Data service",
    "Collection": "Collection",
    "PublicService": "Public service",
    "Service": "Service",
    "Entity": "Evidence entity",
    "Location": "Location",
    "Plan": "Plan",
    "CatalogRecord": "Catalogue record",
    "RightsStatement": "Rights statement",
    "PublicOrganisation": "Public organisation",
}
TOPIC = "http://xmlns.com/foaf/0.1/primaryTopic"


def source_title(node: dict) -> str | None:
    for field in ("schema:name", "dcterms:title", "skos:prefLabel"):
        value = node.get(field)
        if isinstance(value, str) and value.strip():
            return value
    return None


def add_endpoint_labels(predecessor: Path, output: Path, descriptor: dict) -> dict:
    """Advertise a label for every governed route, including non-primary nodes."""
    frozen = json.loads(safe_member(predecessor, "okf-bundle.jsonld").read_bytes())
    nodes = {row["@id"]: row for row in frozen["@graph"] if row.get("route")}
    require(len(nodes) == 10951, "Frozen label route inventory changed")
    require(nodes[RIGHTS_IRI]["route"] == RIGHTS_ROUTE, "Frozen rights endpoint route changed")
    require(source_title(nodes[RIGHTS_IRI]) == "GOV.UK and HM Land Registry page metadata",
            "Frozen rights endpoint label changed")
    entries = []
    for iri, node in sorted(nodes.items(), key=lambda item: item[1]["route"]):
        class_iri = node["@type"][0]
        type_key = class_iri.rsplit("#", 1)[-1].rsplit("/", 1)[-1]
        heading = source_title(node)
        if heading is None and type_key == "CatalogRecord":
            topic_heading = source_title(nodes[node[TOPIC]["@id"]])
            require(topic_heading is not None, f"Catalogue-record topic has no title: {iri}")
            heading = f"Catalogue record for {topic_heading}"
        require(heading is not None and len(heading) <= 512, f"Missing or oversized label: {iri}")
        entries.append({
            "route": node["route"], "iri": iri, "label": heading, "language": "en-GB",
            "type": DISPLAY_TYPES[type_key], "label_authority": {
                "class": "domain-profile",
                "source": ENDPOINT_LABEL_AUTHORITY if iri == RIGHTS_IRI else
                          ENDPOINT_LABEL_AUTHORITY.replace("data/rights.json", "okf-bundle.jsonld"),
            },
        })

    snapshot = descriptor["snapshot"]
    label_index = {
        "schema": "okf-explorer-endpoint-label-index.v1",
        "snapshot": snapshot,
        "generated_at": descriptor["generated_at"],
        "default_language": "en-GB",
        # The Reader's intrinsic check rejects opaque identifiers. Broad
        # prefixes would also reject readable evidence titles containing paths.
        "opaque_identifier_patterns": [],
        "entries": entries,
        "counts": {"entries": len(entries)},
    }
    compressed = io.BytesIO()
    with gzip.GzipFile(filename="", fileobj=compressed, mode="wb", mtime=0) as stream:
        stream.write(serialise(label_index))
    write(output, "data/explorer/labels/index.json.gz", compressed.getvalue())
    label_ref = ref(output, "data/explorer/labels/index.json.gz")

    manifest_path = output / "data/explorer/manifest.json"
    manifest = json.loads(manifest_path.read_bytes())
    manifest["indexes"]["endpoint_labels"] = label_ref
    # The manifest root covers every projection member plus the typed runtime.
    projection_root = output / "data/explorer"
    references = [ref(output, path.relative_to(output).as_posix())
                  for path in sorted(projection_root.rglob("*"))
                  if path.is_file() and path != manifest_path]
    runtime_path = manifest["indexes"]["relationship_runtime"]["path"]
    references.append(ref(output, runtime_path))
    references.sort(key=lambda item: item["path"])
    root_hash = hashlib.sha256(serialise(references)).hexdigest()
    manifest["integrity"]["manifest_root_sha256"] = root_hash
    write_manifest = serialise(manifest)
    manifest_path.write_bytes(write_manifest)
    manifest_ref = ref(output, "data/explorer/manifest.json")

    descriptor["data_plane_manifest_root_sha256"] = root_hash
    descriptor["entrypoints"]["endpoint_labels"] = label_ref
    descriptor["entrypoint_integrity"]["endpoint_labels"] = label_ref
    descriptor["entrypoint_integrity"]["data_manifest"] = manifest_ref
    descriptor["entrypoints"]["data_manifest"] = manifest_ref
    return {"label": label_ref, "data_manifest": manifest_ref, "manifest_root_sha256": root_hash}


def write(root: Path, name: str, data: str | bytes) -> None:
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as handle:
        handle.write(data.encode() if isinstance(data, str) else data)


def copy_members(source: Path, output: Path, members: Iterable[str]) -> None:
    for name in members:
        target = output / name
        target.parent.mkdir(parents=True, exist_ok=True)
        require(not target.exists(), f"Duplicate candidate member {name}")
        copyfile(safe_member(source, name), target)


def source_proof(root: Path) -> dict:
    manifest = safe_member(root, "manifest.json")
    require(sha256(manifest) == SOURCE_PROOF_SHA256, "Unexpected Core 0.3 source proof")
    document = json.loads(manifest.read_bytes())
    require(document["source_core"] == CORE, "Unexpected Core standard")
    require(len(document["files"]) == len({item["path"] for item in document["files"]}),
            "Duplicate source proof member")
    for item in document["files"]:
        require(ref(root, item["path"]) == item, f"Source proof changed at {item['path']}")
    return document


def predecessor_manifest(root: Path) -> dict[str, str]:
    lines = (root / "CHECKSUMS.sha256").read_text().splitlines()
    members = {}
    for line in lines:
        if line.startswith(ROOT_MARKER):
            continue
        digest, name = line.split("  ", 1)
        require(name not in members and sha256(safe_member(root, name)) == digest,
                f"Frozen predecessor changed at {name}")
        members[name] = digest
    root_hash = hashlib.sha256(
        "".join(f"{value}  {name}\n" for name, value in members.items()).encode()
    ).hexdigest()
    require(root_hash == PREDECESSOR_RELEASE_ROOT
            and lines.count(ROOT_MARKER + root_hash) == 1, "Unexpected predecessor checksum root")
    require(members["okf-explorer.json"] == PREDECESSOR_DESCRIPTOR_SHA256,
            "Unexpected predecessor descriptor")
    return members


def package_markdown(source: Path, output: Path, members: list[dict]) -> None:
    destination = output / "source" / "okf-core-0.3-source.tar.gz"
    destination.parent.mkdir()
    with destination.open("xb") as stream:
        with gzip.GzipFile(fileobj=stream, filename="", mtime=0, mode="wb",
                           compresslevel=GZIP_LEVEL) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|", format=tarfile.USTAR_FORMAT) as archive:
                for member in sorted(members, key=lambda item: item["path"]):
                    path = member["path"]
                    source_file = safe_member(source, path)
                    info = tarfile.TarInfo(path.removeprefix("source/"))
                    info.mode = 0o644
                    info.mtime = 0
                    info.size = member["bytes"]
                    with source_file.open("rb") as handle:
                        archive.addfile(info, handle)


def checksums(root: Path) -> tuple[str, int, int]:
    members = sorted((path for path in root.rglob("*") if path.is_file()),
                     key=lambda path: path.relative_to(root).as_posix())
    require(len(members) < MAX_ENTRIES, "Candidate file count exceeds the package ceiling")
    require(all(path.stat().st_size <= MAX_FILE_BYTES for path in members),
            "A candidate member exceeds the single-artefact ceiling")
    size = sum(path.stat().st_size for path in members)
    require(size < MAX_BUNDLE_BYTES, "Candidate exceeds the site byte ceiling")
    manifest = "".join(f"{sha256(path)}  {path.relative_to(root).as_posix()}\n" for path in members)
    root_hash = hashlib.sha256(manifest.encode()).hexdigest()
    write(root, "CHECKSUMS.sha256", manifest + ROOT_MARKER + root_hash + "\n")
    return root_hash, len(members) + 1, size + (root / "CHECKSUMS.sha256").stat().st_size


QUESTION_ROUTE = "dataset/record-d40ae47538ebfbf57eff5917"
QUESTION_TITLE = "Where can I find HM Land Registry’s Form DB and verify its catalogue entry?"
QUESTION_RECORD_SHARD = "data/explorer/datasets-001.json"
LANDING_TITLE = "HM Land Registry metadata · Core 0.3 review candidate"


def question_packet(out: Path, assertion_members: list[dict]) -> dict:
    records = json.loads(safe_member(out, QUESTION_RECORD_SHARD).read_bytes())
    record, = (row for row in records if row["route"] == QUESTION_ROUTE)
    require(record["title"] == "Exact line of boundary: registration (DB)", "Form DB record changed")
    require(record["url"] == "https://www.gov.uk/government/publications/exact-line-of-boundary-registration-db",
            "Unexpected source route for Form DB")
    found = []
    for chunk in assertion_members:
        for row in json.loads(safe_member(out, chunk["path"]).read_bytes()):
            if row["source_route"] == QUESTION_ROUTE and row["predicate"]["@id"] in {
                "http://purl.org/dc/terms/publisher", "http://purl.org/dc/terms/rights"
            }:
                found.append({"assertion": row, "shard": chunk})
    require(len(found) == 2, "Incomplete Form DB publication or rights evidence")
    return {
        "schema": "hmlr-core03-question-evidence.v1", "core_version": CORE,
        "product_version": PRODUCT, "question": QUESTION_TITLE,
        "scope": CLAIM, "reader_route": QUESTION_ROUTE, "source_record": ref(out, QUESTION_RECORD_SHARD),
        "official_source": {"title": record["title"], "url": record["url"]},
        "assertions": sorted(found, key=lambda item: item["assertion"]["@id"]),
        "read_with": {"reader": "okf-explorer.json", "graph_manifest": "graph-manifest.json",
                      "source_manifest": "source/manifest.json"},
    }


def build(predecessor: Path, proof: Path, output: Path) -> dict:
    revision = subprocess.check_output(
        ["git", "-C", predecessor.parent, "rev-parse", "HEAD"], text=True, timeout=15
    ).strip()
    require(revision == PREDECESSOR_COMMIT, "Unexpected predecessor checkout revision")
    frozen_members = predecessor_manifest(predecessor)
    source = source_proof(proof)
    require(source["concepts"] == 10951 and source["typed_assertions"] == 22267,
            "Unexpected source or assertion count")
    old_descriptor = json.loads(safe_member(predecessor, "okf-explorer.json").read_bytes())
    require(old_descriptor["okf_version"] == "0.2" and old_descriptor["version"] == "0.3.0",
            "Unexpected predecessor product or Core version")

    output.mkdir(mode=0o700)
    # Reader data and governed graph serialisations carry their original bytes.
    retained = [name for name in frozen_members if name.startswith("data/")]
    retained += ["okf-bundle.yamlld", "okf-bundle.jsonld", "context.jsonld", "styles.css", "favicon.svg"]
    copy_members(predecessor, output, retained)
    for name in retained:
        require(sha256(safe_member(output, name)) == frozen_members[name], f"Frozen member changed at {name}")

    source_members = [row for row in source["files"] if row["path"].startswith("source/")]
    package_markdown(proof, output, source_members)
    copy_members(proof, output, ["source/index.md"])
    copy_members(proof, output, ["proof/record-routes.json", "proof/frozen-graph-header.json"])
    copy_members(proof, output, [row["path"] for row in source["assertion_chunks"]])
    markdown = {
        "schema": "hmlr-okf-core-source-manifest.v1", "okf_version": CORE, "specification": SPEC,
        "entry": ref(output, "source/index.md"),
        "archive": ref(output, "source/okf-core-0.3-source.tar.gz"),
        "records": source["concepts"],
        "members": [{**row, "path": row["path"].removeprefix("source/")} for row in source_members],
    }
    write(output, "source/manifest.json", serialise(markdown))
    chunks = [{**ref(output, row["path"]), "assertions": row["assertions"]}
              for row in source["assertion_chunks"]]
    graph = {
        "schema": "hmlr-governed-graph-manifest.v1", "core_source": ref(output, "source/manifest.json"),
        "record_route_index": ref(output, "proof/record-routes.json"),
        "typed_relationships": {
            "assertion_count": source["typed_assertions"],
            "sorted_assertion_ids_sha256": source["typed_assertion_ids_sha256"], "chunks": chunks,
        },
        "retained_full_semantic_serialisations": {
            "source_core": "0.2", "semantic_profile": old_descriptor["profile"],
            "frozen_graph_header": ref(output, "proof/frozen-graph-header.json"),
            "jsonld": ref(output, "okf-bundle.jsonld"), "yamlld": ref(output, "okf-bundle.yamlld"),
        },
        "reader_data_manifest": ref(output, "data/explorer/manifest.json"),
        "reader_typed_relationship_runtime": ref(output, "data/semantic/runtime-manifest.json"),
        "reader_primary_records": old_descriptor["counts"]["records"],
        "semantic_route_identities": source["concepts"],
    }
    write(output, "graph-manifest.json", serialise(graph))
    packet = question_packet(output, chunks)
    write(output, "ai-context.json", serialise(packet))
    for name, document in pages(LANDING_TITLE, CLAIM, packet["official_source"]["url"]).items():
        write(output, name, document)
    write(output, "release.css", STYLE)
    write(output, ".nojekyll", "\n")
    write(output, "log.md", "# Candidate history\n\n## 2026-11-28\n\n"
          "Prepared an approval-neutral Core 0.3 source and Reader candidate from frozen metadata.\n")

    descriptor = {**old_descriptor, "@id": "urn:okf:hmlr:core-0.3:product:0.4.0",
                  "title": LANDING_TITLE, "description": CLAIM + " This is not legal advice.",
                  "version": PRODUCT, "okf_version": CORE,
                  "core_conformance": "OKF Core 0.3 Markdown source with a retained large-corpus Reader projection",
                  "publication_state": "unreleased-candidate", "release_at": None}
    descriptor.pop("profile", None)
    descriptor["semantic_descriptor"] = "okf-bundle.yamlld"
    descriptor["entrypoints"] = {name: value for name, value in old_descriptor["entrypoints"].items()
                                if name != "catalogue_html"}
    descriptor["entrypoints"].update({
        "okf_index": "source/index.md", "core_source_manifest": "source/manifest.json",
        "catalogue_html": "catalogue-index.html",
        "core03_graph_manifest": "graph-manifest.json", "ai_context": "ai-context.json",
    })
    descriptor["entrypoint_integrity"] = {**old_descriptor["entrypoint_integrity"],
        **{name: ref(output, path) for name, path in descriptor["entrypoints"].items()
           if name in {"okf_index", "core_source_manifest", "core03_graph_manifest", "ai_context"}}}
    label_bindings = add_endpoint_labels(predecessor, output, descriptor)
    graph["reader_data_manifest"] = label_bindings["data_manifest"]
    (output / "graph-manifest.json").write_bytes(serialise(graph))
    descriptor["entrypoint_integrity"]["core03_graph_manifest"] = ref(output, "graph-manifest.json")
    descriptor["extensions"] = {name: value for name, value in old_descriptor.get("extensions", {}).items()
                                if name not in {"okf-bundle-wiki-semantic.v1", "okf-pages-publication.v1"}}
    descriptor["extensions"].update({
        "hmlr_core03_successor": {"specification": SPEC, "frozen_source_commit": PREDECESSOR_COMMIT,
                                  "predecessor_release_root_sha256": PREDECESSOR_RELEASE_ROOT,
                                  "predecessor_core": "0.2", "product_version": PRODUCT,
                                  "reader_projection": "Frozen records and typed assertions with a complete governed display index",
                                  "retained_semantic_profile": old_descriptor["profile"]}})
    for name, value in descriptor["entrypoints"].items():
        path = value["path"] if isinstance(value, dict) else value
        if path != "./" and not path.startswith("https://"):
            safe_member(output, path)
        if name in descriptor["entrypoint_integrity"]:
            require(ref(output, path) == descriptor["entrypoint_integrity"][name],
                    f"Reader entry point changed at {name}")
    write(output, "okf-explorer.json", serialise(descriptor))
    release_root, files, size = checksums(output)
    return {"schema": "hmlr-core03-local-build.v1", "state": "unreleased-candidate",
            "product_version": PRODUCT, "core_version": CORE, "files": files, "bytes": size,
            "candidate_root_sha256": release_root, "descriptor": ref(output, "okf-explorer.json"),
            "predecessor_revision": revision, "predecessor_release_root_sha256": PREDECESSOR_RELEASE_ROOT,
            "verified_predecessor_checksum_members": len(frozen_members),
            "reused_governed_members": len(retained), "candidate_source_proof": SOURCE_PROOF_SHA256,
            "builder_sha256": sha256(Path(__file__))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predecessor", type=Path, required=True)
    parser.add_argument("--proof", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    predecessor_path = args.predecessor.resolve(strict=True)
    proof_path = args.proof.resolve(strict=True)
    output = args.output.resolve()
    require(not output.is_relative_to(predecessor_path.parent) and not output.is_relative_to(proof_path),
            "Build into a fresh output directory outside the inputs")
    sys.stdout.buffer.write(serialise(build(predecessor_path, proof_path, output)))


if __name__ == "__main__":
    main()
