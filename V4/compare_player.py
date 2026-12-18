"""Build an offline comparison of two muscle-enabled V4 model sites."""

import argparse
import base64
import gzip
import html
import json
from pathlib import Path

from reference_data import (
    capture_data,
    loop_data,
    review_data,
    tracked_videos,
    watch_data,
)

HERE = Path(__file__).parent
EXAMPLES = [
    "overhead-press",
    "push-up",
    "band-pull-apart",
    "ab-wheel-rollout",
    "cable-chest-fly",
    "mk-hanging-leg-raise",
    "mk-barbell-hack-squat",
    "mk-dumbbell-deadlift",
    "chin-up",
    "dead-bug",
    "mk-machine-hip-thrust",
    "mk-step-up",
    "mk-kettlebell-single-arm-row",
    "mk-zercher-squat",
    "mk-smith-machine-front-squat",
    "single-leg-romanian-deadlift",
    "mk-decline-push-up",
    "incline-bench-press",
    "sumo-deadlift",
    "mk-zottman-curl",
]


def pack(data):
    if not isinstance(data, bytes):
        data = json.dumps(data, separators=(",", ":"), allow_nan=False).encode()
    return base64.b64encode(gzip.compress(data, compresslevel=5, mtime=0)).decode()


def reduced(path):
    clip = json.loads(path.read_text())
    for f in clip["frames"]:
        for key in ["landmarks", "diagnostics", "root"]:
            f.pop(key, None)
    return clip


def build(old, new, out, include_all, *, tracked_only=False):
    score = json.loads((HERE / "simulation.json").read_text())
    videos, fits = review_data()
    ranges = json.loads((HERE / "ranges.json").read_text())
    watched = watch_data()
    measured = tracked_videos()
    captures = capture_data()
    loops = {r["recipe"]: r for r in loop_data().values()}
    by_key = {}
    for v in videos.values():
        key = v["recipe"]
        if v.get("rangeFlag") is False and v["cycles"] > by_key.get(key, {}).get(
            "cycles", 0
        ):
            by_key[key] = v
    template = (HERE / "comparison.html").read_text()
    for filename in ("vertices.bin", "indices.bin", "model.json", "equipment.json"):
        if (old / filename).read_bytes() != (new / filename).read_bytes():
            raise ValueError("Expected the same geometry and equipment in both builds")
        template = template.replace(
            "@@" + filename + "@@", pack((new / filename).read_bytes())
        )
    template = template.replace(
        "@@renderer@@",
        (new / "mesh.js").read_text().replace("export class Atlas", "class Atlas"),
    )
    template = template.replace(
        "@@credits@@",
        html.escape(
            (new / "ATTRIBUTION.md").read_text() + "\n" + (new / "LICENSE").read_text()
        ),
    )
    cases = list(EXAMPLES)
    if tracked_only:
        cases = sorted(k for k, row in captures.items() if "after" in row)
    elif include_all:
        cases.extend(sorted(set(score["exercises"]) - set(cases)))
    rows = []
    for key in cases:
        payload = [reduced(d / "clips" / (key + ".json")) for d in (old, new)]
        metrics = score["exercises"][key]
        reference = videos[fits[key]] if key in fits else by_key.get(key)
        capture = score["optical"].get(key)
        pace = (
            capture["train"][2] if capture else reference and reference["videoSeconds"]
        )
        text = (
            "Optical motion capture"
            if capture
            else "Video timing"
            if metrics["videoTiming"] or key in fits
            else ""
        )
        if key in ranges:
            text = " + ".join(filter(None, [text, "Video range"]))
            reference = reference or videos[ranges[key]["reference"]]
        loop = loops.get(key, {})
        if "after" in loop:
            text = "Filmed timing"
        if "after" in captures.get(key, {}):
            text = "Measured timing"
        if key in measured:
            watched[key] = measured[key][0]
        if not reference:
            reference = next((r for r in videos.values() if r["recipe"] == key), None)
        state = "V4 fallback" if metrics["excluded"] else "Muscle simulation"
        rows.append(
            {
                "id": key,
                "title": payload[1]["title"],
                "data": pack(payload),
                "source": text,
                "state": state,
                "reference": reference,
                "watch": watched.get(key),
                "loop": loop.get("source"),
                "pace": pace,
                "capture": bool(capture),
            }
        )
    out.write_text(
        template.replace(
            "@@cases@@",
            json.dumps(rows, ensure_ascii=True, separators=(",", ":")).replace(
                "</", "<\\/"
            ),
        )
    )
    print(len(rows), "comparisons", out.stat().st_size, "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old", "new", "out"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--all", action="store_true")
    mode.add_argument(
        "--tracked-only",
        action="store_true",
        help="Only the latest measured timing changes",
    )
    args = parser.parse_args()
    build(args.old, args.new, args.out, args.all, tracked_only=args.tracked_only)
