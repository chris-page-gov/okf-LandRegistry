"""Bind the retained release-gate journey definitions to the new descriptor."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    repository = Path(__file__).resolve().parents[2]
    descriptor = json.loads((args.bundle / "okf-explorer.json").read_bytes())
    if descriptor["version"] != "0.4.0" or descriptor["okf_version"] != "0.3":
        raise ValueError("Expected the versioned Core 0.3 release candidate")
    args.output.mkdir(parents=True, exist_ok=False)
    candidates = {
        "product": "explorer-v0.3.0-journeys.json",
        "calibration": "explorer-search-calibration-v0.3.0.json",
    }
    for name, filename in candidates.items():
        path = repository / "evaluation" / filename
        source = path.read_text().replace(
            "HM Land Registry public-estate OKF", descriptor["title"]
        )
        document = json.loads(source)
        document["expected_identity"] = {
            "id": descriptor["@id"], "schema": descriptor["schema"],
            "version": descriptor["version"], "snapshot": descriptor["snapshot"],
        }
        document["title"] = "Land Registry v0.4.0 exact candidate " + name
        with (args.output / (name + ".json")).open("x") as handle:
            json.dump(document, handle, indent=2)
            handle.write("\n")


if __name__ == "__main__":
    main()
