"""Measure filmed repetitions, fit phase timing and verify the exported rig."""

import argparse
import itertools
import json
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

import numpy as np
from calibrate import measure as camera
from eml import Program, load
from eml.capture_timing import CAPTURE
from eml.ground import preview_fps
from eml.retime import clock, fingerprint
from fit_timing import fit_wave, mismatch
from reference_data import HERE, review_data
from scipy.interpolate import CubicSpline
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares
from scipy.signal import find_peaks
from score_video import GRID, INDICES, TRIPLETS, measure


def read(file):
    return json.loads(file.read_text())


def normalized(y):
    return (y - y.min()) / np.ptp(y)


def angles(clip):
    rows = clip["frames"]
    t = np.array([f["time"] for f in rows]) / clip["duration"]
    for side in ("left", "right"):
        joints = {
            j: np.array([r["positions"][side + j] for r in rows]) for j in INDICES
        }
        for kind in TRIPLETS:
            y = np.interp(GRID, t, measure(joints, kind))
            yield side, kind, y


def cycles(t, values, visible, extent):
    """Segment uninterrupted sightings, including reps bracketed by quiet endpoints."""
    valid = np.flatnonzero((visible > 0.65) & np.isfinite(values))
    if len(valid) < 16:
        return
    for indices in np.split(valid, np.flatnonzero(np.diff(t[valid]) > 0.245) + 1):
        if len(indices) < 16:
            continue
        times = t[indices]
        smooth = gaussian_filter1d(values[indices], 1.05, mode="nearest")

        def turns(sign, smooth=smooth):
            return find_peaks(sign * smooth, prominence=max(9, 0.22 * extent))[0]

        peaks, valleys = turns(1), turns(-1)
        candidates = []
        for starts, middle, sign in [(peaks, valleys, 1), (valleys, peaks, -1)]:
            bounds = np.r_[0, starts, len(indices) - 1]
            take = []
            for a, b in itertools.pairwise(bounds):
                if b - a < 15 or b - a < 0.87 * (indices[b] - indices[a]):
                    continue
                pivots = middle[(middle > a) & (middle < b)]
                if len(pivots) != 1:
                    continue
                m = pivots[0]
                span = sign * ((smooth[a] + smooth[b]) / 2 - smooth[m])
                if span < 16 or not 0.58 <= span / extent <= 1.55:
                    continue
                if abs(smooth[b] - smooth[a]) > 0.20 * span:
                    continue
                # A short plateau is part of the movement. Remove longer idle/setup.
                active = (
                    np.flatnonzero(sign * (smooth[a : b + 1] - smooth[m]) < 0.92 * span)
                    + a
                )
                if not len(active):
                    continue
                while times[active[0]] - times[a] > 0.32:
                    a += 1
                while times[b] - times[active[-1]] > 0.32:
                    b -= 1
                duration = times[b] - times[a]
                if b - a < 15 or not 0.85 <= duration <= 7:
                    continue
                if not 0.18 < (times[m] - times[a]) / duration < 0.82:
                    continue
                y = values[indices[a : b + 1]]
                if np.max(abs(np.diff(y))) > 0.48 * span:
                    continue
                u = (times[a : b + 1] - times[a]) / duration
                result = []
                for group in (slice(None), slice(0, None, 2), slice(1, None, 2)):
                    x = gaussian_filter1d(
                        np.interp(GRID, u[group], y[group]), 2, mode="nearest"
                    )
                    if np.ptp(x) < 14:
                        break
                    z = normalized(x)
                    if abs(z[0] - z[-1]) > 0.24 or abs(z - np.roll(z, 1)).sum() > 2.85:
                        break
                    result.append(z)
                if len(result) == 3:
                    take.append((float(times[a]), float(duration), float(span), result))
            candidates.append(take)
        yield from max(candidates, key=len)


def observe(clip, track, kind=None):
    t, p = track["t"], track["p"]
    if len(t) < 16 or not np.all(np.diff(t) > 0):
        return None
    options = []
    series = sorted(angles(clip), key=lambda x: -np.ptp(x[2]))
    for side, name, y in series:
        if kind and name != kind:
            continue
        if np.ptp(y) < max(17, 0 if kind else 0.60 * np.ptp(series[0][2])):
            continue
        template = normalized(y)
        if abs(template - np.roll(template, 1)).sum() > 2.85:
            continue
        points = {j: p[:, INDICES[j] + int(side == "right")] for j in TRIPLETS[name]}
        visible = np.min([x[:, 3] for x in points.values()], axis=0)
        video = measure({j: x[:, :3] for j, x in points.items()}, name)
        reps = list(cycles(t, video, visible, np.ptp(y)))
        if not reps:
            continue
        # Prefer a large movement on a well observed limb. Never rank by fit error.
        rank = np.ptp(y) * (1 + 0.15 * min(3, len(reps))) * np.mean(visible > 0.65)
        options.append((rank, side, name, y, reps))
    if not options:
        return None
    _, side, name, y, reps = max(options, key=lambda x: x[0])
    return {
        "side": side,
        "angle": name,
        "modelRange": round(float(np.ptp(y)), 2),
        "reps": [
            {
                "start": round(a, 3),
                "seconds": round(d, 3),
                "range": round(span, 2),
                "curves": np.round(w, 4).tolist(),
            }
            for a, d, span, w in reps
        ],
    }


def align(template, y):
    i = min(range(len(GRID)), key=lambda i: abs(template - np.roll(y, i)).mean())
    return np.roll(y, i)


def scores(clip, views):
    rig = {
        (side, name): normalized(y) for side, name, y in angles(clip) if np.ptp(y) > 1
    }
    out = {}
    for i, row in views.items():
        template = rig[row["side"], row["angle"]]
        errors = np.array(
            [[mismatch(template, w) for w in r["curves"]] for r in row["reps"]]
        )
        # The last full repetition is withheld, or use the odd samples on a single take.
        out[i] = {
            "mean": round(float(errors[:, 0].mean()), 6),
            "check": round(float(errors[-1, 0 if len(errors) > 1 else 2]), 6),
        }
    return out


def positions(clip):
    return np.array(
        [[f["positions"][j] for j in clip["joints"]] for f in clip["frames"]]
    )


def motion(clip):
    """Peak speed, RMS acceleration and jerk on the same exported time grid."""
    dt = clip["duration"] / (len(clip["frames"]) - 1)
    v = np.diff(positions(clip), axis=0) / dt
    a = np.diff(v, axis=0) / dt
    jerk = np.diff(a, axis=0) / dt
    return np.array(
        [
            np.max(np.linalg.norm(v, axis=2)),
            np.sqrt(np.mean(a * a)),
            np.sqrt(np.mean(jerk * jerk)),
        ]
    )


def regularize(clip, ends, coeff):
    """Find a nearby clock that avoids abrupt changes across all rig joints."""
    t = np.array([r["time"] for r in clip["frames"]]) / clip["duration"]
    xyz = positions(clip)
    spline = CubicSpline(t, xyz)
    i = np.minimum(np.searchsorted(ends, t), len(ends) - 1)
    start = np.r_[0.0, ends[:-1]][i]
    widths = ends[i] - start
    u = np.pi * (t - start) / widths
    scale = max(1e-8, np.linalg.norm(np.diff(xyz, n=3, axis=0).ravel()))

    def loss(x):
        warp = t + widths * (x[0] * np.sin(2 * u) + x[1:][i] * np.sin(u) ** 2)
        jerk = np.diff(spline(warp), n=3, axis=0)
        return np.r_[x - coeff, 0.095 * jerk.ravel() / scale]

    bounds = np.array([0.048] + [0.088] * len(ends))
    return least_squares(loss, coeff, bounds=(-bounds, bounds), max_nfev=12).x


def train(clip, views, program):
    rig = {(s, n): normalized(y) for s, n, y in angles(clip) if np.ptp(y) > 1}
    ends = np.array(program.end_times) / program.duration
    options = []
    for i, row in views.items():
        template = rig[row["side"], row["angle"]]
        reps = row["reps"]
        train = (
            [align(template, r["curves"][0]) for r in reps[:-1]]
            if len(reps) > 1
            else [row["reps"][0]["curves"][1]]
        )
        target = np.median(train, axis=0)
        if any(np.mean(abs(target - y)) > 0.13 for y in train):
            continue
        result = fit_wave(template, target, ends)
        if result:
            options.append((len(reps), i, np.array(result[0])))
    if not options:
        return
    # Equal weight per video, including when one coach performs many more reps.
    coeff = np.mean([o[2] for o in options], axis=0)
    coeff = regularize(clip, ends, coeff)
    for gain in (0.85, 0.5, 0.25):
        yield [round(float(v), 6) for v in gain * coeff]


def fit(clip, program, views, other, folder):
    tag = fingerprint(program)
    before = scores(clip, views)
    for coeff in train(clip, views, program):
        with patch.dict(CAPTURE, {tag: (program.doc["id"], coeff)}):
            candidate = program.demonstration(preview_fps(program, 16))
        if any(f["diagnostics"] for f in candidate["frames"]):
            continue
        ratio = motion(candidate) / motion(clip)
        if np.any(ratio > [1.15, 1.09, 1.12]):
            continue
        after = scores(candidate, views)
        gains = np.array(
            [[before[i][m] - after[i][m] for m in ("mean", "check")] for i in views]
        )
        if gains.min() < 0 or gains.mean(axis=0).min() < 0.0025:
            continue
        cross = {}
        for i, row in other.items():
            with np.load(folder / "skeletons" / (i + ".npz")) as data:
                trial = camera(candidate, data, row)
            if (
                row.get("rangeFlag") is False
                and trial.get("normalizedError", 1) > row["normalizedError"] + 0.001
            ):
                break
            cross[i] = trial
        else:
            return {
                "coeff": coeff,
                "after": after,
                "otherViews": cross,
                "motionRatio": ratio.round(6).tolist(),
            }
    return {}


def measure_sources(stage, folder, manifest):
    """Refresh motion data from local tracks, preserving manual exclusions."""
    data = {}
    for i, row in sorted(manifest.items()):
        k = row["recipe"]
        yt = row["provider"] == "YouTube"
        path = folder / ("poses" if yt else "skeletons") / (i + ".npz")
        item = data[i] = {
            field: row[field]
            for field in (
                "recipe",
                "provider",
                "author",
                "title",
                "exclude",
                "playerStart",
                "sha256",
            )
            if field in row
        }
        with np.load(path) as track:
            item["samples"] = len(track["t"])
            if yt:
                if "playerStart" in row:
                    item["seconds"] = round(float(track["t"][-1]), 3)
                else:
                    if row.get("sha256", str(track["sha256"])) != str(track["sha256"]):
                        raise ValueError(f"Changed video for {i}")
                    item.update(
                        seconds=round(float(track["duration"]), 3),
                        sha256=str(track["sha256"]),
                    )
            clip = read(stage / "clips" / (k + ".json"))
            result = observe(clip, track, None if yt else row["angle"])
        if result:
            if not item.get("exclude"):
                item.update(result)
            else:
                item.update({key: v for key, v in result.items() if key != "reps"})
        else:
            item["reason"] = "No matching complete repetition"
    return data


def write_sources(path, data):
    lines = [
        " "
        + json.dumps(i)
        + ": "
        + json.dumps(
            r,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
        for i, r in sorted(data.items())
    ]
    path.write_text("{\n" + ",\n".join(lines) + "\n}\n")


@patch.dict(CAPTURE, {}, clear=True)
def evaluate(stage, folder, data, output):
    records, _ = review_data(include_capture=False)
    refs = defaultdict(dict)
    for i, r in records.items():
        refs[r["recipe"]][i] = r
    catalog = read(HERE / "simulation.json")["exercises"]
    sources = defaultdict(dict)
    for i, row in data.items():
        sources[row["recipe"]][i] = row
    existing = read(HERE / "ranges.json")
    results = {}
    profiles = {}
    for k, rows in sorted(sources.items()):
        program = Program(load(stage / "recipes" / (k + ".json")))
        tag = fingerprint(program)
        if tag != catalog[k]["fingerprint"]:
            raise ValueError(k)
        clip = read(stage / "clips" / (k + ".json"))
        result = results[k] = {"fingerprint": tag}
        views = {
            i: r for i, r in rows.items() if r.get("reps") and not r.get("exclude")
        }
        if not views:
            result["reason"] = "No eligible view"
            continue
        result["before"] = scores(clip, views)
        if clock(program) or catalog[k]["optical"] or k in existing:
            result["reason"] = "Existing correction checked"
            continue
        if program.repeat["mode"] != "loop" or any(program.repeat.get("travel", [])):
            result["reason"] = "Nonstationary or nonrepeating"
            continue
        if any(v["mean"] > 0.25 for v in result["before"].values()):
            result["reason"] = "Large baseline discrepancy"
            continue
        trial = fit(clip, program, views, refs[k], folder)
        if trial:
            result.update(trial)
            profiles[tag] = (k, trial["coeff"])
            print(k, *views, flush=True)
        else:
            result["reason"] = "Playback or validation check"
    (output / "capture_scores.json").write_text(
        json.dumps(results, indent=1, sort_keys=True) + "\n"
    )
    (output / "capture_timing.py").write_text(
        '"""Phase timing derived from recorded exercise demonstrations. See V4/capture_scores.json and V4/captures.json."""\n\nCAPTURE = {\n'
        + "".join(f'    "{tag}": {v!r},\n' for tag, v in sorted(profiles.items()))
        + "}\n"
    )
    print(len(profiles), "fits")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stage", "folder", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--manifest", type=Path)
    args = parser.parse_args()
    if args.manifest:
        data = measure_sources(args.stage, args.folder, read(args.manifest))
        write_sources(args.output / "captures.json", data)
    else:
        data = read(HERE / "captures.json")
    evaluate(args.stage, args.folder, data, args.output)
