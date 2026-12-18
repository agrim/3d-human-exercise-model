"""Measure filmed exercise loops, with interleaved frame checks on the same take."""

import argparse
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
from calibrate import measure as camera
from eml import Program, load
from eml.capture_timing import CAPTURE
from eml.ground import preview_fps
from eml.loop_timing import LOOPS
from eml.retime import clock, fingerprint
from fit_timing import fit_wave, mismatch
from reference_data import review_data
from scipy.ndimage import gaussian_filter1d
from score_video import GRID, INDICES, TRIPLETS, angle, measure
from video_tracks import track as extract

HERE = Path(__file__).parent


def wave(clip, track, kind, side, parity):
    """Compare the filmed loop once. Interpolate only short visibility gaps."""
    indices = {}

    def joint_angle(joints):
        if kind == "armSpread":
            left = joints["leftForearm"] - joints["leftUpperArm"]
            right = joints["rightForearm"] - joints["rightUpperArm"]
            return angle(left, np.zeros_like(left), right)
        return measure(joints, kind)

    if kind in ("spread", "armSpread"):
        for offset, hand in enumerate(("left", "right")):
            for j in ("Thigh", "Shin") if kind == "spread" else ("UpperArm", "Forearm"):
                indices[hand + j] = (hand + j, INDICES[j] + offset)
    else:
        for j in TRIPLETS[kind]:
            indices[j] = (side + j, INDICES[j] + int(side == "right"))
    frames = clip["frames"]
    u = np.array([f["time"] for f in frames]) / clip["duration"]
    rig = joint_angle(
        {
            k: np.array([f["positions"][name] for f in frames])
            for k, (name, _) in indices.items()
        }
    )
    t, p = track["t"], track["p"]
    if len(t) < 18 or not np.all(np.diff(t) > 0):
        return None
    v = joint_angle({k: p[:, ix, :3] for k, (_, ix) in indices.items()})
    visibility = p[:, [ix for _, ix in indices.values()], 3].min(axis=1)
    good = (visibility > 0.65) & np.isfinite(v)
    if (
        good.mean() < 0.90
        or np.max(np.diff(np.flatnonzero(good))) > 3
        or not good[0]
        or not good[-1]
    ):
        return None
    if parity is not None:
        good = good & (np.arange(len(t)) % 2 == parity)
    if good.sum() < 8:
        return None
    t = t / (t[-1] + np.median(np.diff(t)))
    filmed = np.interp(GRID, t[good], v[good], period=1)
    filmed = gaussian_filter1d(filmed, 1.15, mode="wrap")
    template = np.interp(GRID, u, rig)
    extent = float(np.ptp(filmed))
    model = float(np.ptp(template))
    if min(extent, model) < 18 or not 0.58 <= extent / model <= 1.55:
        return None
    if abs(v[0] - v[-1]) > max(12, 0.24 * extent):
        return None

    def norm(x):
        return (x - x.min()) / np.ptp(x)

    # Reject mismatched rep counts or incomplete movement.
    for x in (norm(filmed), norm(template)):
        variation = np.abs(x - np.roll(x, 1)).sum()
        if variation > 3.25:
            return None
    return norm(template), norm(filmed), float(visibility.mean()), extent, model


def choose(clip, track, angle):
    pairs = []
    for side in ("left", "right"):
        full = wave(clip, track, angle, side, None)
        train = wave(clip, track, angle, side, 0)
        check = wave(clip, track, angle, side, 1)
        if full and train and check:
            pairs.append((full[2], side, full, train, check))
    return max(pairs, default=None)


def extract_loops(folder):
    """Track locally supplied originals without copying footage into the site."""
    (folder / "skeletons").mkdir(exist_ok=True)
    for i, row in json.loads((HERE / "loops.json").read_text()).items():
        if not i.startswith("s") or not i[1:].isdigit():
            raise ValueError(i)
        asset = folder / "gif" / (i + ".gif")
        if hashlib.sha256(asset.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(f"Source changed for {i}")
        t, p = extract(folder / "pose.task", asset)
        np.savez_compressed(folder / "skeletons" / (i + ".npz"), t=t, p=p)


@patch.dict(CAPTURE, {}, clear=True)
@patch.dict(LOOPS, {}, clear=True)
def evaluate(stage, folder, output):
    sources = json.loads((HERE / "loops.json").read_text())
    other, _ = review_data(include_loops=False)
    results = {}
    coeffs = {}
    for i, row in sources.items():
        k = row["recipe"]
        print(i, k, flush=True)
        recipe = Program(load(stage / "recipes" / (k + ".json")))
        tag = fingerprint(recipe)
        clip = json.loads((stage / "clips" / (k + ".json")).read_text())
        stats = results[i] = {"recipe": k}
        if (
            row.get("variant")
            or not row["angle"]
            or recipe.repeat["mode"] != "loop"
            or any(recipe.repeat.get("travel", []))
            or clock(recipe)
        ):
            stats["reason"] = "Review only"
            continue
        with np.load(folder / "skeletons" / (i + ".npz")) as f:
            track = dict(f)
        pair = choose(clip, track, row["angle"])
        if not pair:
            stats["reason"] = "Visibility, range or loop mismatch"
            continue
        visibility, side, full, train, check = pair
        before = mismatch(*full[:2])
        check_before = mismatch(*check[:2])
        stats.update(
            side=side,
            visible=round(visibility, 4),
            before=round(float(before), 6),
            checkBefore=round(float(check_before), 6),
            videoRange=round(full[3], 1),
            modelRange=round(full[4], 1),
        )
        fit = fit_wave(*train[:2], np.array(recipe.end_times) / recipe.duration)
        if fit is None:
            stats["reason"] = "No consistent training improvement"
            continue
        for gain in (0.75, 0.40):
            coeff = [round(v * gain, 6) for v in fit[0]]
            with patch.dict(LOOPS, {tag: (i, coeff)}):
                candidate = recipe.demonstration(preview_fps(recipe, 16))
            if any(f["diagnostics"] for f in candidate["frames"]):
                continue
            after = wave(candidate, track, row["angle"], side, None)
            test = wave(candidate, track, row["angle"], side, 1)
            if not after or not test:
                continue
            error = mismatch(*after[:2])
            check_error = mismatch(*test[:2])
            if error > before - 0.003 or check_error > check_before - 0.003:
                continue
            cross = {}
            for j, ref in other.items():
                if ref["recipe"] != k:
                    continue
                with np.load(folder / "skeletons" / (j + ".npz")) as data:
                    trial = camera(candidate, data, ref)
                if (
                    ref.get("rangeFlag") is False
                    and trial.get("normalizedError", 1) > ref["normalizedError"] + 0.005
                ):
                    break
                cross[j] = trial
            else:
                stats.update(
                    after=round(float(error), 6),
                    checkAfter=round(float(check_error), 6),
                    otherViews=cross,
                )
                coeffs[tag] = (i, coeff)
                break
        if tag not in coeffs:
            stats["reason"] = "Playback or alternate view check"
    (output / "loop_scores.json").write_text(
        json.dumps(results, indent=1, sort_keys=True) + "\n"
    )
    (output / "loop_timing.py").write_text(
        '"""Phase offsets from filmed StrengthLog demonstrations. Credits by ID in V4/loops.json."""\n\nLOOPS = {\n'
        + "".join(f'    "{k}": {v!r},\n' for k, v in sorted(coeffs.items()))
        + "}\n"
    )
    print(len(coeffs), "timing fits")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stage", "folder", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--extract", action="store_true", help="Track local, hash-matched GIFs first"
    )
    args = parser.parse_args()
    if args.extract:
        extract_loops(args.folder)
    evaluate(args.stage, args.folder, args.output)
