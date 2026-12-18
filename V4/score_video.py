"""Compare a full rep of visible joint movement with the same angle on the rig.

wger clips can differ in grip, equipment or stance. A match is a review
candidate. Some stable cycles inform phase timing only.
"""

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks
from video_tracks import references

TRIPLETS = {
    "elbow": ("UpperArm", "Forearm", "Hand"),
    "arm": ("Thigh", "UpperArm", "Forearm"),
    "knee": ("Thigh", "Shin", "Foot"),
    "hip": ("UpperArm", "Thigh", "Shin"),
    "ankle": ("Shin", "Foot", "Toe"),
}
INDICES = {
    "UpperArm": 11,
    "Forearm": 13,
    "Hand": 15,
    "Thigh": 23,
    "Shin": 25,
    "Foot": 27,
    "Toe": 31,
}
GRID = np.arange(64) / 64


def angle(a, b, c):
    u, v = a - b, c - b
    return np.degrees(
        np.arctan2(np.linalg.norm(np.cross(u, v), axis=1), (u * v).sum(axis=1))
    )


def measure(joints, kind):
    if kind == "spread":
        return angle(
            joints["leftShin"],
            (joints["leftThigh"] + joints["rightThigh"]) / 2,
            joints["rightShin"],
        )
    return angle(*(joints[k] for k in TRIPLETS[kind]))


def compare(clip, track, kind, curves=None, *, side_filter=None):
    t, p = track["t"], track["p"]
    if len(t) < 15:
        return {"reason": "short clip"}
    rows = clip["frames"]
    clock = np.array([f["time"] for f in rows]) / clip["duration"]
    choices = []
    for i, side in enumerate(("left", "right")):
        if side_filter and side_filter != side:
            continue
        if kind == "spread":
            keys = {
                s + j: (s + j, INDICES[j] + n)
                for n, s in enumerate(("left", "right"))
                for j in ("Thigh", "Shin")
            }
        else:
            keys = {j: (side + j, INDICES[j] + i) for j in TRIPLETS[kind]}
        model = measure(
            {
                k: np.array([row["positions"][name] for row in rows])
                for k, (name, _) in keys.items()
            },
            kind,
        )
        video = measure({k: p[:, ix, :3] for k, (_, ix) in keys.items()}, kind)
        visible = np.min(p[:, [ix for _, ix in keys.values()], 3], axis=1)
        good = (visible > 0.65) & np.isfinite(video)
        if good.sum() < 15 or np.ptp(model) < 12:
            continue
        signal = gaussian_filter1d(np.interp(t, t[good], video[good]), 1.15)
        extent = np.ptp(np.percentile(signal[good], [5, 95]))
        if extent < 14:
            continue
        # Choose the more visible, active side without optimizing the score.
        choices.append(
            (good.mean() * min(extent, 75), side, model, signal, good, extent)
        )
    if not choices:
        return {"reason": "insufficient tracking or excursion"}
    _, side, model, signal, good, extent = max(choices, key=lambda row: row[0])
    reference = np.interp(GRID, clock, model)
    # One extremum-to-extremum cycle. Try peak and trough boundaries, then
    # keep the direction with more complete cycles. No frame-wise warping.
    alternatives = []
    for sign in (1, -1):
        peaks = find_peaks(
            sign * signal,
            prominence=max(10, 0.4 * extent),
            distance=max(1, int(0.65 / np.median(np.diff(t)))),
        )[0]
        cycles = []
        for a, b in itertools.pairwise(peaks):
            period = t[b] - t[a]
            if (
                not 0.7 < period < 7
                or good[a : b + 1].mean() < 0.85
                or not good[a]
                or not good[b]
            ):
                continue
            if np.max(np.diff(t[a : b + 1][good[a : b + 1]])) > 0.26:
                continue
            wave = np.interp(t[a] + GRID * period, t, signal)
            if not 0.52 * extent < np.ptp(wave) < 1.6 * extent:
                continue
            if not 0.12 < np.argmin(sign * wave) / len(GRID) < 0.88:
                continue
            cycles.append((t[a], period, wave))
        alternatives.append(cycles)
    cycles = max(alternatives, key=len)
    if not cycles:
        return {"reason": "no complete visible repetition"}

    def normalize(x):
        return (x - x.min()) / np.ptp(x)

    wave = np.median([normalize(x) for _, _, x in cycles], axis=0)
    template = normalize(reference)
    if curves is not None:
        curves.extend((template, np.array([normalize(x) for _, _, x in cycles])))
    error = min(np.mean(np.abs(wave - np.roll(template, k))) for k in range(len(GRID)))
    # Align the displayed example to its own cycle rather than the median.
    offset = min(
        range(len(GRID)),
        key=lambda i: np.mean(np.abs(normalize(cycles[0][2]) - np.roll(template, -i))),
    )
    return {
        "side": side,
        "cycles": len(cycles),
        "phase": offset / len(GRID),
        "firstDuration": round(float(cycles[0][1]), 3),
        "firstSecond": round(float(cycles[0][0]), 2),
        "videoSeconds": round(float(np.median([p for _, p, _ in cycles])), 2),
        "videoRange": round(float(np.median([np.ptp(x) for _, _, x in cycles])), 1),
        "modelRange": round(float(np.ptp(reference)), 1),
        "normalizedError": round(float(error), 4),
    }


def evaluate(folder, stage):
    pairs = {
        int(i): (n, k)
        for i, n, k in (
            row.split()
            for row in Path(__file__)
            .with_name("video_pairs.txt")
            .read_text()
            .splitlines()
        )
    }
    results = {}
    for vid, item in references().items():
        key, kind = pairs[item["sourceId"]]
        path = folder / "skeletons" / f"{vid}.npz"
        clip = json.loads((stage / "clips" / (key + ".json")).read_text())
        result = {"reason": "no input"}
        if path.exists():
            with np.load(path) as track:
                result = compare(clip, track, kind)
        if "cycles" in result:
            ratio = result["videoRange"] / result["modelRange"]
            result["rangeFlag"] = not 0.58 <= ratio <= 1.55
        results[str(vid)] = dict(
            recipe=key,
            video=item["video"],
            author=item["author"],
            sourceId=item["sourceId"],
            sha256=item["sha256"],
            angle=kind,
            modelSeconds=round(clip["duration"], 2),
            **result,
        )
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("folder", "stage", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    rows = evaluate(args.folder, args.stage)
    report = {
        "license": "CC BY-SA 4.0",
        "source": "https://wger.de/api/v2/video/",
        "changes": "Pose estimation and comparison against EML. No footage included.",
        "videos": rows,
    }
    args.out.write_text(json.dumps(report, indent=1, sort_keys=True) + "\n")
    valid = [r for r in rows.values() if "cycles" in r]
    print(len(valid), "usable pairs,", sum(r["cycles"] for r in valid), "reps")
