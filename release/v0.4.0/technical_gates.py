"""Check the versioned candidate's Stage 1, snapshot and rights boundaries."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import parse_qsl, urlsplit


def require(condition: bool, error: str) -> None:
    if not condition:
        raise ValueError(error)


def sha(path: Path) -> str:
    with path.open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def main() -> None:
    if len(sys.argv) != 4:
        raise SystemExit("Usage: technical_gates.py PREDECESSOR BUNDLE OUTPUT")
    frozen, candidate, result = (Path(value).absolute() for value in sys.argv[1:])
    sys.path.insert(0, str(frozen / "scripts"))
    from build import load_composite_input_manifest, snapshot_records
    from check_release_evidence import (
        MAX_EVIDENCE_BYTES,
        MAX_PROFILE_AGGREGATE_BYTES,
        MAX_PROFILE_CHECKSUM_ENTRIES,
        validate_checksum_manifest,
    )

    config = read(Path(__file__).with_name("lane.json"))
    descriptor = read(candidate / "okf-explorer.json")
    require(config["release_at"] is descriptor["release_at"] is None, "Candidate has a release date")
    require(config["owner_decision"] is None, "Candidate must remain approval-neutral")
    require(descriptor["version"] == config["product_version"], "Product version differs")
    require(descriptor["okf_version"] == config["core_version"], "Core version differs")
    require(descriptor["publication_state"] == "unreleased-candidate", "Candidate publication state differs")
    profile_log = subprocess.check_output([
        sys.executable, "-I", "-B", str(frozen / "scripts/check_domain_profile.py"),
        "domain-profile/domain-profile.json", "--equivalent", "domain-profile/domain-profile.yaml",
    ], cwd=frozen, text=True, timeout=60).strip()
    profile_root, _ = validate_checksum_manifest(
        frozen / "domain-profile/CHECKSUMS.sha256", "# pack-root-sha256: ",
        max_artefact_bytes=MAX_EVIDENCE_BYTES, max_entries=MAX_PROFILE_CHECKSUM_ENTRIES,
        max_aggregate_bytes=MAX_PROFILE_AGGREGATE_BYTES,
    )
    prior_receipt = read(frozen / "bundle/build-receipt.json")
    require(profile_root == prior_receipt["domain_profile_pack_root_sha256"], "Stage 1 pack changed")

    governed_sources = [
        row for row in prior_receipt["governed_inputs"] if row["path"].startswith("source/")
    ]
    for row in governed_sources:
        member = frozen / row["path"]
        require(member.is_file() and not member.is_symlink() and member.stat().st_size == row["bytes"],
                f"Invalid frozen source member {row['path']}")
        require(sha(member) == row["sha256"], f"Frozen source changed at {row['path']}")
    snapshot_path = frozen / "source/snapshots/2026-07-29T091915Z"
    records, snapshot = snapshot_records(snapshot_path)
    composite = load_composite_input_manifest(snapshot_path)
    require(len(records) == 2170, "Unexpected acquisition denominator")

    for name in ("data/catalogue.json", "data/rights.json", "data/provenance.json", "okf-bundle.jsonld"):
        require(sha(candidate / name) == sha(frozen / "bundle" / name), f"Metadata changed at {name}")
    catalogue = read(candidate / "data/catalogue.json")
    rights = read(candidate / "data/rights.json")
    governed = catalogue["records"]
    ids = {record["record_id"] for record in governed}
    require(len(ids) == catalogue["record_count"] == len(governed) == 2203, "Primary record coverage differs")
    require(len(rights["records"]) == len(ids), "Rights and catalogue record sets differ in size")
    require(rights["release_approved"] is False, "Candidate bytes assert approval")
    forbidden_query = {"signature", "token", "access_token", "x-amz-sig", "x-amz-signature", "sig"}
    examined_urls = 0
    for record in governed:
        for field in ("rights_ref", "rights_state", "access_state", "authority_role", "caveat_ids", "evidence_refs"):
            require(bool(record[field]), f"{record['record_id']} lacks {field}")
        for url in [record["canonical_source_url"], *record["equivalent_urls"]]:
            target = urlsplit(url)
            require(target.scheme in {"http", "https"} and target.hostname
                    and not target.username and not target.password,
                    f"{record['record_id']} has an unsafe source route")
            require(not any(key.lower() in forbidden_query for key, _ in parse_qsl(target.query)),
                    f"{record['record_id']} has a signed or credentialled source route")
            examined_urls += 1
    result_document = {
        "schema": "hmlr-v040-technical-gates.v1",
        "candidate_root": (candidate / "CHECKSUMS.sha256").read_text().strip().splitlines()[-1].split()[-1],
        "G1": {"status": "pass", "profile_pack_root": profile_root, "validation": profile_log},
        "G2": {"status": "pass", "source_files_rehashed": len(governed_sources),
               "acquisition_records": len(records), "source_snapshot": snapshot["snapshot_id"],
               "snapshot_manifest_sha256": snapshot["source_manifest_sha256"],
               "composite_schema": composite.get("schema"), "network_access": "none"},
        "G3": {"status": "technical-evidence-pass", "primary_records": len(ids),
               "checked_official_routes": examined_urls, "source_payloads_unchanged": True,
               "scope": "Automated checks and retained metadata. Independent review is separate."},
    }
    with result.open("x") as handle:
        json.dump(result_document, handle, indent=2)
        handle.write("\n")


if __name__ == "__main__":
    main()
