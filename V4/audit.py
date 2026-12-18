"""Check reference measurements against exported playback and write the catalog CSV."""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from calibrate import measure
from eml.capture_timing import CAPTURE
from fit_capture import motion, scores
from fit_timing import mismatch
from fitloops import wave
from reference_data import (
    HERE,
    capture_data,
    loop_data,
    review_data,
    tracked_videos,
    watch_data,
)


def audit(previous, stage, folder, output, index=None):
    records, timing = review_data()
    watched = watch_data()
    measured = tracked_videos()
    captures = capture_data()
    raw = json.loads((HERE / "captures.json").read_text())
    if {r["fingerprint"] for r in captures.values() if "after" in r} != CAPTURE.keys():
        raise ValueError("Playback and capture report differ")
    for k, row in captures.items():
        if not row.get("before"):
            continue
        views = {i: raw[i] for i in row["before"]}
        clip = json.loads((stage / "clips" / (k + ".json")).read_text())
        if scores(clip, views) != row.get("after", row["before"]):
            raise ValueError(f"Stale capture for {k}")
    loops = {}
    for i, row in loop_data().items():
        k = row["recipe"]
        if k in loops:
            raise ValueError(f"Duplicate loop for {k}")
        loops[k] = row
        if "after" not in row:
            continue
        clip = json.loads((stage / "clips" / (k + ".json")).read_text())
        with np.load(folder / "skeletons" / (i + ".npz")) as data:
            for parity, metric in ((None, "after"), (1, "checkAfter")):
                curves = wave(clip, data, row["angle"], row["side"], parity)
                if not curves or round(float(mismatch(*curves[:2])), 6) != row[metric]:
                    raise ValueError(f"Check playback for {k} against {i}")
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
    videos = []
    calibrated = set()
    for item in json.loads((stage / "catalog.json").read_text()):
        k = item["id"]
        if k not in catalog:
            continue
        sim = catalog[k]
        loop = loops.get(k, {})
        watch = watched.get(k, {})
        tracked = measured.get(k, [])
        fit = captures.get(k, {})
        scores_before = fit.get("before", {})
        scores_after = fit.get("after", {})
        links = tracked or ([watch] if watch else [])
        old_error = (
            np.mean([v["mean"] for v in scores_before.values()])
            if scores_before
            else None
        )
        error = (
            np.mean([v["mean"] for v in scores_after.values()])
            if scores_after
            else None
        )
        clip = json.loads((stage / "clips" / (k + ".json")).read_text())
        metrics = motion(clip)
        if not np.all(np.isfinite(metrics)):
            raise ValueError(f"Check movement for {k}")
        refs = sorted(by_recipe[k])
        sources = [
            label
            for label, present in (
                ("Tracked timing", bool(scores_after)),
                ("Optical", sim["optical"]),
                ("MM-Fit", sim["videoTiming"]),
                ("Camera timing", k in timing),
                ("Camera range", k in ranges),
                ("Filmed loop timing", "after" in loop),
            )
            if present
        ]
        if sources:
            calibrated.add(k)
        cycles = sum(records[i].get("cycles", 0) for i in refs)
        usable = [i for i in refs if records[i].get("rangeFlag") is False]
        reach = ranges.get(k, {})
        videos.append(
            {
                "id": k,
                "name": item["title"],
                "code": ", ".join(x["id"] for x in item["movekit"]),
                "links": links,
                "loop": loop.get("source"),
                "fitted": bool(sources),
                "sources": sources,
                "variant": any(r.get("variant") for r in links),
                "tracked": bool(tracked),
                "count": len(scores_before),
                "before": old_error,
                "after": error,
                "camera": [records[i]["source"] for i in refs],
            }
        )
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
                loop.get("source", ""),
                loop.get("reason", "Timing fitted" if loop else ""),
                loop.get("before", ""),
                loop.get("after", ""),
                " ".join(r["source"] for r in links),
                " | ".join(
                    r.get(
                        "note", "Related variation" if r.get("variant") else "Candidate"
                    )
                    for r in links
                ),
                fit.get("reason", "New timing" if scores_after else ""),
                " ".join(scores_before),
                round(old_error, 6) if old_error is not None else "",
                round(error, 6) if error is not None else "",
                *metrics.round(6),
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
                "StrengthLog demonstration",
                "Loop assessment",
                "Loop error before",
                "Loop error after",
                "YouTube links",
                "Video observations",
                "Calibration review",
                "Scored references",
                "Normalized timing error before",
                "Normalized timing error after",
                "Peak joint speed (m/s)",
                "RMS acceleration per coordinate (m/s²)",
                "RMS jerk per coordinate (m/s³)",
            ]
        )
        writer.writerows(rows)
    if index:
        page = (HERE / "video_index.html").read_text()
        payload = json.dumps(videos, ensure_ascii=True).replace("<", "\\u003c")
        index.write_text(page.replace("@@rows@@", payload), encoding="utf-8")
    print(
        len(rows),
        "recipes,",
        len(records),
        "camera clips,",
        len(loops),
        "loops,",
        sum(map(len, measured.values())),
        "YouTube samples,",
        len(calibrated),
        "calibrated",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("previous", "stage", "folder", "output"):
        parser.add_argument(key, type=Path)
    parser.add_argument("--index", type=Path, help="Write an offline video directory")
    args = parser.parse_args()
    audit(args.previous, args.stage, args.folder, args.output, args.index)
