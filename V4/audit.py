"""Check reference measurements against exported playback and write the catalog CSV."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from calibrate import measure
from reference_data import HERE, review_data


def audit(previous, stage, folder, output):
    records, timing = review_data()
    ranges = json.loads((HERE / "ranges.json").read_text())
    catalog = json.loads((HERE / "simulation.json").read_text())["exercises"]
    by_recipe = defaultdict(list)
    for i, row in records.items():
        k = row["recipe"]
        by_recipe[k].append(i)
        clip = json.loads((stage / "clips" / f"{k}.json").read_text())
        with np.load(folder / "skeletons" / f"{i}.npz") as data:
            after = measure(clip, data, row)
            if any(row.get(field) != value for field, value in after.items()):
                raise ValueError(f"Stale video comparison {i} for {k}")
            if ranges.get(k, {}).get("reference") != i:
                continue
            old = json.loads((previous / "clips" / f"{k}.json").read_text())
            before = measure(old, data, row)
            target = after["videoRange"]
            if (
                after["side"] != before["side"]
                or abs(after["modelRange"] - target)
                >= abs(before["modelRange"] - target)
                or ranges[k]
                != {
                    "reference": i,
                    "side": after["side"],
                    "angle": row["angle"],
                    "video": target,
                    "before": before["modelRange"],
                    "after": after["modelRange"],
                }
            ):
                raise ValueError(f"Check range for {k} against {i}")

    rows = []
    calibrated = set()
    for item in json.loads((stage / "catalog.json").read_text()):
        k = item["id"]
        if k not in catalog:
            continue
        sim = catalog[k]
        refs = sorted(by_recipe[k])
        sources = [
            label
            for label, present in (
                ("Optical", sim["optical"]),
                ("MM-Fit", sim["videoTiming"]),
                ("Camera timing", k in timing),
                ("Camera range", k in ranges),
            )
            if present
        ]
        if sources:
            calibrated.add(k)
        cycles = sum(records[i].get("cycles", 0) for i in refs)
        usable = [i for i in refs if records[i].get("rangeFlag") is False]
        reach = ranges.get(k, {})
        rows.append(
            [
                item["title"],
                k,
                ", ".join(x["id"] for x in item["movekit"]),
                "Fallback" if sim["excluded"] else "Accepted",
                ", ".join(sources) or "No individual capture",
                sim["optical"] or "",
                timing.get(k, ""),
                reach.get("reference", ""),
                reach.get("angle", ""),
                reach.get("before", ""),
                reach.get("after", ""),
                reach.get("video", ""),
                ", ".join(refs),
                cycles,
                ", ".join(usable),
                sim["p95Angle"],
                sim["rootForce"],
                round(sim["rmsReserve"] / sim["rmsDemand"], 4),
                " ".join(records[i]["source"] for i in refs),
            ]
        )
    if {row[1] for row in rows} != catalog.keys() or len(rows) != len(catalog):
        raise ValueError("Catalog mismatch")
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            [
                "Exercise",
                "Recipe",
                "MoveKit ID",
                "MyoSim",
                "Individual calibration",
                "Optical activity",
                "Timing video",
                "Range video",
                "Range joint",
                "Previous (degrees)",
                "Revised (degrees)",
                "Video (degrees)",
                "Review IDs",
                "Tracked cycles",
                "Videos passing range check",
                "Limb error p95 (degrees)",
                "Base residual (N)",
                "Reserve / demand",
                "Sources (wger CC BY-SA 4.0 and DVIDS public domain)",
            ]
        )
        writer.writerows(rows)
    print(len(rows), "recipes,", len(records), "videos,", len(calibrated), "calibrated")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("previous", "stage", "folder", "output"):
        parser.add_argument(key, type=Path)
    args = parser.parse_args()
    audit(args.previous, args.stage, args.folder, args.output)
