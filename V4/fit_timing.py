"""Fit a conservative phase clock to complete, repeatable single-camera reps."""

import argparse
import json
from pathlib import Path

import numpy as np
from eml import Program, load
from scipy.optimize import least_squares
from score_video import GRID, compare

HEADER = '''"""Joint timing measurements from wger videos by Goulart, CC BY-SA 4.0.
https://creativecommons.org/licenses/by-sa/4.0/
Adapted by estimating joint angles and fitting phase-local offsets.
Full source URLs and authors by video ID are in V4/video_comparison.json.
"""
'''


def mismatch(reference, wave):
    return min(np.mean(abs(np.roll(reference, i) - wave)) for i in range(len(GRID)))


def fit(template, waves, ends):
    train = np.median(waves[:-1], axis=0)
    deviation = np.median([np.mean(abs(t - train)) for t in waves[:-1]])
    if deviation > 0.125:
        return None
    return fit_wave(template, train, ends)


def fit_wave(template, train, ends):
    """Fit a phase clock to a normalized, complete cycle."""
    idx = np.searchsorted(ends, GRID, side="right")
    start = np.r_[0.0, ends[:-1]][idx]
    width = ends[idx] - start
    u = np.pi * (GRID - start) / width

    def profile(coeff):
        times = GRID + width * (
            coeff[0] * np.sin(2 * u) + coeff[1:][idx] * np.sin(u) ** 2
        )
        return np.interp(times, GRID, template, period=1)

    shift = min(
        range(len(GRID)), key=lambda i: np.mean(abs(template - np.roll(train, i)))
    )
    target = np.roll(train, shift)
    limits = np.array([0.048] + [0.088] * len(ends))
    result = least_squares(
        lambda x: np.r_[profile(x) - target, 1.6 * x],
        np.zeros(len(limits)),
        bounds=(-limits, limits),
        max_nfev=50,
    )
    before = mismatch(template, train)
    after = mismatch(profile(result.x), train)
    if before > 0.265 or after > before - 0.004:
        return None
    return result.x.round(5).tolist(), before, after


def run(folder, baseline, report):
    directory = Path(__file__).parent
    measurements = json.loads((directory / "video_comparison.json").read_text())[
        "videos"
    ]
    simulations = json.loads((directory / "simulation.json").read_text())["exercises"]
    selected = json.loads((folder / "timing.json").read_text()) if report else {}
    groups = {}
    for vid, row in measurements.items():
        key = row["recipe"]
        if report and (key not in selected or selected[key][1] != vid):
            continue
        if key == "overhead-press" or simulations[key]["videoTiming"]:
            continue
        doc = json.loads((baseline / "recipes" / (key + ".json")).read_text())
        if len(doc["phases"]) > 4 or doc["repeat"]["mode"] != "loop":
            continue
        clip = json.loads((baseline / "clips" / (key + ".json")).read_text())
        with np.load(folder / "skeletons" / (vid + ".npz")) as data:
            curves = []
            stats = compare(clip, data, row["angle"], curves)
        if not curves or stats["cycles"] < 3:
            continue
        model, waves = curves
        if report:
            groups[key] = float(mismatch(model, waves[-1]))
            continue
        if not 0.58 <= stats["videoRange"] / stats["modelRange"] <= 1.55:
            continue
        ends = np.array(Program(load(baseline / "recipes" / (key + ".json"))).end_times)
        result = fit(model, waves, ends / ends[-1])
        if result:
            coeff, old, new = result
            if key not in groups or len(waves) > groups[key][0]:
                groups[key] = (len(waves), vid, coeff, float(old), float(new))
    return groups


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("folder", "stage", "out"):
        p.add_argument(key, type=Path)
    p.add_argument(
        "--compare", type=Path, help="Revised site for final-cycle comparisons"
    )
    a = p.parse_args()
    if a.compare:
        prev = run(a.folder, a.stage, True)
        after = run(a.folder, a.compare, True)
        selection = json.loads((a.folder / "timing.json").read_text())
        scores = {
            k: {
                "videoId": v[1],
                "trainingCycles": v[0] - 1,
                "lastBefore": round(prev[k], 6),
                "lastAfter": round(after[k], 6),
            }
            for k, v in selection.items()
        }
        a.out.write_text(json.dumps(scores, indent=2, sort_keys=True) + "\n")
        print(
            len(scores),
            "last reps",
            np.mean(list(prev.values())),
            np.mean(list(after.values())),
        )
    else:
        rows = run(a.folder, a.stage, False)
        results = json.loads(Path(__file__).with_name("simulation.json").read_text())[
            "exercises"
        ]
        data = {results[k]["fingerprint"]: (v[1], v[2]) for k, v in rows.items()}
        a.out.write_text(
            HEADER
            + "\nTIMING = {\n"
            + "".join(f'    "{k}": {v!r},\n' for k, v in sorted(data.items()))
            + "}\n"
        )
        (a.folder / "timing.json").write_text(json.dumps(rows))
        print(len(rows), sorted(rows))
