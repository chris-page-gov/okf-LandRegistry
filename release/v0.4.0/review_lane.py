"""Verify v0.4.0 release evidence and bind an owner decision to the exact set."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone


LANE = Path(__file__).resolve().parent
GATES = tuple(f"G{i}" for i in range(1, 9))
REVISION = "okf-hmlr-v040-pre-g9.v1"


def require(condition: bool, problem: str) -> None:
    if not condition:
        raise ValueError(problem)


def read(path: Path) -> dict:
    require(path.is_file() and not path.is_symlink(), f"Expected regular file: {path}")
    return json.loads(path.read_bytes())


def reference(root: Path, path: str) -> dict:
    relative = PurePosixPath(path)
    require(relative.as_posix() == path and not relative.is_absolute() and ".." not in relative.parts,
            f"Invalid evidence path: {path}")
    asset = root
    for part in relative.parts:
        asset /= part
        require(not asset.is_symlink(), f"Evidence path contains a symlink: {path}")
    require(asset.is_file(), f"Expected regular evidence file: {path}")
    with asset.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    return {"path": path, "bytes": asset.stat().st_size, "sha256": digest}


def write(path: Path, payload: dict) -> None:
    with path.open("x") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")


def check_receipts(root: Path, candidate: dict, receipts: list[dict]) -> None:
    require([row["gate"] for row in receipts] == list(GATES), "Evidence requires exactly G1–G8 in order")
    for binding in receipts:
        path = binding["evidence"]["path"]
        require(reference(root, path) == binding["evidence"], f"Stale gate receipt: {path}")
        result = read(root / path)
        require(result["gate"] == binding["gate"] and result["candidate"] == candidate,
                f"Gate receipt has different scope: {path}")
        require(result["status"] in {"pass", "fail", "not_run"} and result["checks"],
                f"Gate receipt has invalid status or no checks: {path}")
        for ref in result["evidence"]:
            require(reference(root, ref["path"]) == ref, f"Gate input differs: {ref['path']}")
        if result["status"] == "pass":
            require(all(check["status"] == "pass" for check in result["checks"]),
                    f"Gate pass contains a failure: {path}")


def fully_passed(root: Path, receipts: list[dict]) -> bool:
    return all(read(root / row["evidence"]["path"])["status"] == "pass" for row in receipts)


def assemble(root: Path, output: Path, candidate: dict, review: str) -> dict:
    lane = read(LANE / "lane.json")
    receipts = [{"gate": gate, "evidence": reference(root, f"receipts/{gate}.json")} for gate in GATES]
    check_receipts(root, candidate, receipts)
    review_ref = reference(root, review)
    separate_review = read(root / review)
    require(separate_review["candidate"] == candidate, "Independent review is for different bytes")
    require(separate_review["reviewer"] != candidate["builder"] and separate_review["independent"] is True,
            "Release review must be independent of the candidate builder")
    require(separate_review.get("coverage") == list(GATES), "Independent review must address all eight gates")
    for checked in separate_review["examined"]:
        require(reference(root, checked["path"]) == checked, "Independent review evidence changed")
    all_passed = fully_passed(root, receipts)
    approved_review = separate_review["disposition"] == "recommend_owner_review"
    manifest = {
        "schema": REVISION, "version": lane["product_version"],
        "core_version": lane["core_version"], "planned_delivery_url": lane["planned_delivery_url"],
        "status": "ready_for_owner_review" if all_passed and approved_review else "blocked",
        "candidate": candidate, "receipts": receipts, "independent_review": review_ref,
        "human_audit": lane["human_audit"],
        "claims": lane["approved_claims_for_owner_consideration"],
        "risk_register": reference(root, "risk-register.json"),
        "residual_risk_ids": [r["id"] for r in read(root / "risk-register.json")["risks"]],
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "release_authority": None,
    }
    write(output, manifest)
    return manifest


def verify_vote(root: Path, manifest_path: str, decision_path: Path) -> dict:
    manifest_ref = reference(root, manifest_path)
    pre_g9 = read(root / manifest_path)
    require(pre_g9["schema"] == REVISION and pre_g9["status"] == "ready_for_owner_review",
            "G1–G8 and independent review must pass before an approval can bind")
    check_receipts(root, pre_g9["candidate"], pre_g9["receipts"])
    require(fully_passed(root, pre_g9["receipts"]), "A versioned release gate has not passed")
    for key in ("independent_review", "risk_register"):
        ref = pre_g9[key]
        require(reference(root, ref["path"]) == ref, f"Pre-G9 binding changed: {key}")
    vote = read(decision_path)
    binding = {key: pre_g9[key] for key in (
        "version", "core_version", "planned_delivery_url", "candidate",
        "receipts", "independent_review", "risk_register", "residual_risk_ids", "human_audit", "claims",
    )}
    binding["pre_g9_manifest"] = manifest_ref
    require(vote.get("schema") == "okf-hmlr-v040-owner-decision.v1"
            and vote.get("decision") == "approve"
            and vote.get("binding") == binding, "Owner decision lacks an exact candidate binding")
    owner = vote["owner"]
    reviewer = read(root / pre_g9["independent_review"]["path"])
    require(reviewer["candidate"] == pre_g9["candidate"] and reviewer["independent"] is True
            and reviewer["disposition"] == "recommend_owner_review" and reviewer["coverage"] == list(GATES),
            "Independent review does not recommend this exact candidate")
    require(isinstance(owner, str) and bool(owner.strip())
            and owner != reviewer["reviewer"] and owner != pre_g9["candidate"]["builder"],
            "Owner must be a separately attributable identity")
    decided = datetime.fromisoformat(vote["decided_at"])
    require(decided.tzinfo is not None and decided >= datetime.fromisoformat(pre_g9["generated_at"]),
            "Owner decision predates evidence or has no time zone")
    return vote


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="command", required=True)
    seal = commands.add_parser("assemble")
    seal.add_argument("root", type=Path)
    seal.add_argument("candidate", type=Path)
    seal.add_argument("independent_review")
    seal.add_argument("output", type=Path)
    verify = commands.add_parser("verify-owner-decision")
    verify.add_argument("root", type=Path)
    verify.add_argument("manifest")
    verify.add_argument("decision", type=Path)
    options = p.parse_args()
    if options.command == "assemble":
        doc = assemble(options.root, options.output, read(options.candidate), options.independent_review)
        print(doc["status"])
    else:
        verify_vote(options.root, options.manifest, options.decision)
        print("Owner binding is exact. Authenticate the owner through the controlled review procedure.")


if __name__ == "__main__":
    main()
