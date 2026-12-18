"""Fit and independently score phase-aligned upper-body cues from optical TRC markers.

Capital University of Physical Education and Sports, doi:10.5281/zenodo.18399031,
CC BY 4.0. Output contains derived, averaged corrections only.
"""

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.signal import find_peaks

MATCH = {
    "Squat": "bodyweight-squat",
    "Lunges": "lunge",
    "HighKnees": "mk-high-knees-running",
    "JumpingJacks": "mk-jumping-jack",
    "Walk_8km": "mk-treadmill-run",
}
GRID = np.arange(48) / 48


def unit(v):
    return v / np.maximum(1e-7, np.linalg.norm(v, axis=-1, keepdims=True))


def read_trc(data):
    lines = data.decode("utf-8-sig").splitlines()
    rate, _, _, count, units = lines[2].split()[:5]
    names = lines[3].split()[2:]
    assert int(count) == len(names) and units == "m"
    # Preserve blank cells. Reject rows with broken column alignment.
    rows = [x.split("\t")[: 2 + 3 * len(names)] for x in lines[5:] if x.strip()]
    if any(len(row) != 2 + 3 * len(names) for row in rows):
        raise ValueError("Incomplete TRC columns")
    arr = np.array([[float(s) if s else np.nan for s in row] for row in rows])
    t = arr[:, 1]
    if np.any(np.diff(t) <= 0) or abs(np.median(np.diff(t)) * float(rate) - 1) > 0.03:
        raise ValueError("Invalid marker times")
    coords = arr[:, 2:].reshape(len(t), -1, 3)
    valid = np.ones(len(t), bool)

    def marker(k):
        a = coords[:, names.index(k)]
        ok = np.isfinite(a).all(axis=1) & (np.linalg.norm(a, axis=1) > 0.01)
        valid[:] &= ok
        if ok.sum() < 20:
            raise ValueError("Missing " + k)
        return gaussian_filter1d(
            np.array([np.interp(t, t[ok], x[ok]) for x in a.T]).T,
            0.03 * float(rate),
            axis=0,
        )

    p = {
        k: marker(k)
        for k in (
            "LASI",
            "RASI",
            "LPSI",
            "RPSI",
            "LSHO",
            "RSHO",
            "LELB",
            "RELB",
            "LWRA",
            "RWRA",
            "LWRB",
            "RWRB",
            "LKNE",
            "RKNE",
            "LANK",
            "RANK",
        )
    }
    # A fixed anatomical frame per recording retains counter-rotation of
    # shoulders and pelvis while removing the subject's facing direction.
    left = np.median(p["LSHO"] - p["RSHO"], axis=0)
    left[1] = 0
    left = unit(left)
    forward = np.cross(left, [0.0, 1.0, 0.0])
    if np.median((p["LASI"] - p["LPSI"]) @ forward) < 0:
        forward *= -1
    basis = np.stack([left, [0.0, 1.0, 0.0], forward], axis=1)
    for key, marker_values in p.items():
        p[key] = marker_values @ basis
    p["hip"] = (p["LASI"] + p["RASI"] + p["LPSI"] + p["RPSI"]) / 4
    for side in "LR":
        p[side + "WR"] = (p[side + "WRA"] + p[side + "WRB"]) / 2
    return t, valid, p


def read_clip(path):
    frames = json.loads(path.read_text())["frames"]
    t = np.array([f["time"] for f in frames])
    p = {}
    for s, name in [("L", "left"), ("R", "right")]:
        for k, j in [
            ("SHO", "UpperArm"),
            ("ELB", "Forearm"),
            ("WR", "Hand"),
            ("KNE", "Shin"),
            ("ANK", "Foot"),
        ]:
            p[s + k] = np.array([f["positions"][name + j] for f in frames])
    p["hip"] = np.array([f["positions"]["pelvis"] for f in frames])
    return t / t[-1], p


def features(p):
    up = unit((p["LSHO"] + p["RSHO"]) / 2 - p["hip"])
    across = unit(p["LSHO"] - p["RSHO"])
    forward = unit(np.cross(across, up))
    out = [
        np.arctan2(up[:, 2], up[:, 1]),
        -np.arctan2(up[:, 0], up[:, 1]),
        -np.arctan2(across[:, 2], across[:, 0]),
    ]
    for s in "LR":
        arm = unit(p[s + "ELB"] - p[s + "SHO"])
        fore = unit(p[s + "WR"] - p[s + "ELB"])
        out.extend(
            [
                -np.arcsin(np.clip((arm * forward).sum(axis=1), -1, 1)),
                -np.arccos(np.clip((arm * fore).sum(axis=1), -1, 1)),
            ]
        )
    return np.degrees(np.array(out).T)


def driver(name, p):
    if name in ("Squat", "Lunges"):
        return -p["hip"][:, 1]
    if name == "JumpingJacks":
        return (p["LWR"] + p["RWR"] - p["LSHO"] - p["RSHO"])[:, 1] * 0.5
    if name == "HighKnees":
        return p["LKNE"][:, 1] - p["RKNE"][:, 1]
    return p["LANK"][:, 2] - p["RANK"][:, 2]


def resample(t, a, g):
    return np.array([np.interp(g, t, v) for v in a.T]).T


def reps(name, ref, t, valid, p):
    y = driver(name, p)
    angles = features(p)
    span = np.ptp(np.percentile(y, [5, 95]))
    if span < 0.11:
        return
    low, high = (1.0, 8.0) if name in ("Squat", "Lunges") else (0.36, 2.25)
    rate = 1 / np.median(np.diff(t))
    peaks = find_peaks(y, prominence=0.5 * span, distance=int(low * rate))[0]
    # Cut on either side of a peak and align to the matching EML event.
    # Use the neighboring intervals separately to accommodate cadence drift.
    phase = GRID[ref.argmax()]
    g = (GRID - phase + 0.5) % 1 - 0.5
    for a, b, c in zip(peaks, peaks[1:], peaks[2:]):
        prev, nxt = t[b] - t[a], t[c] - t[b]
        if (
            not low < min(prev, nxt)
            or max(prev, nxt) > high
            or max(prev, nxt) > 1.45 * min(prev, nxt)
        ):
            continue
        if not valid[a:c].all():
            continue
        sample = t[b] + np.where(g < 0, prev, nxt) * g
        curve = np.interp(sample, t, y)
        if np.corrcoef(curve, ref)[0, 1] < 0.72:
            continue
        trace = resample(t, angles, sample)
        if name == "Lunges" and p["LKNE"][b, 2] < p["RKNE"][b, 2]:
            trace = trace[:, [0, 1, 2, 5, 6, 3, 4]]
            trace[:, 1:3] *= -1
        if np.max(np.abs(np.diff(trace, axis=0))) > 65:
            continue
        yield trace, (prev + nxt) / 2


def extract(archive, stage, cache):
    if (
        hashlib.file_digest(archive.open("rb"), "md5").hexdigest()
        != "b86d930761d3cd85105376559f6e1880"
    ):
        raise ValueError("Unexpected capture archive")
    cache.mkdir(exist_ok=True, parents=True)
    with ZipFile(archive) as z:
        for name, key in MATCH.items():
            t, p = read_clip(stage / "clips" / (key + ".json"))
            template = np.interp(GRID, t, driver(name, p))
            for path in sorted(z.namelist()):
                if not path.endswith("/" + name + ".trc"):
                    continue
                subject = int(Path(path).parent.name)
                try:
                    series = read_trc(z.read(path))
                except ValueError as exc:
                    print(path, exc)
                    continue
                samples = list(reps(name, template, *series))
                if len(samples) >= 3:
                    traces, periods = zip(*samples)
                    np.savez(
                        cache / f"{key}_{subject}.npz", traces=traces, periods=periods
                    )


def learn(stage, cache):
    results = {}
    for name, key in MATCH.items():
        groups = defaultdict(list)
        for path in sorted(cache.glob(key + "_*.npz")):
            subject = int(path.stem.split("_")[-1])
            with np.load(path) as data:
                groups["test" if subject % 4 == 0 else "train"].append(
                    (
                        np.median(data["traces"], axis=0),
                        len(data["traces"]),
                        np.median(data["periods"]),
                    )
                )
        if len(groups["train"]) < 3 or not groups["test"]:
            raise ValueError("Insufficient participants for " + name)
        t, p = read_clip(stage / "clips" / (key + ".json"))
        source = resample(t, features(p), GRID)
        target = np.median([row[0] for row in groups["train"]], axis=0)
        # Correct motion about each performer's mean, retaining differences
        # in anatomy and initial grip. Smooth and cap the corrective angles.
        shift = target - source
        shift -= shift.mean(axis=0)
        shift = gaussian_filter1d(shift, 1.6, axis=0, mode="wrap")
        limits = np.array([6, 4, 6, 14, 13, 14, 13])
        if name == "Squat":
            # Recordings mix clasped hands, folded arms and free reaches.
            # Preserve authored elbow flexion for the free-arm variant.
            limits[4::2] = 0
        if name == "JumpingJacks":
            # Arm abduction makes sagittal swing ill-conditioned overhead.
            limits[3::2] = 0
        if name in ("Squat", "Lunges"):
            shift -= shift[0]
            shift *= np.clip(np.sin(np.pi * GRID) * 3, 0, 1)[:, None] ** 2
        shift = np.clip(0.65 * shift, -limits, limits)
        results[key] = dict(
            source=name,
            correction=shift.round(2).tolist(),
            **{
                k: [
                    len(g),
                    sum(x[1] for x in g),
                    round(float(np.median([x[2] for x in g])), 3),
                ]
                for k, g in groups.items()
            },
        )
    return results


def score(stage, cache):
    for key in MATCH.values():
        t, p = read_clip(stage / "clips" / (key + ".json"))
        signal = resample(t, features(p), GRID)
        errors = []
        for path in sorted(cache.glob(key + "_*.npz")):
            if int(path.stem.split("_")[-1]) % 4 == 0:
                with np.load(path) as data:
                    delta = signal - np.median(data["traces"], axis=0)
                    errors.append(np.abs(delta - delta.mean(axis=0)).mean(axis=0))
        print(key, round(float(np.mean(errors)), 3), np.mean(errors, axis=0).round(2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.archive:
        extract(args.archive, args.stage, args.cache)
    if args.out:
        args.out.write_text(
            json.dumps(learn(args.stage, args.cache), separators=(",", ":"))
        )
    score(args.stage, args.cache)
