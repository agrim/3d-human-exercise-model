"""Measure rendered EML against Simple Trainer's Apple Vision observations of MM-Fit RGB.
Use only the development recordings. Never read the app's confirmation set.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import least_squares
from scipy.signal import find_peaks

# Video action, resolved EML id, Simple Trainer MoveKit id.
MATCH = {
    "dumbbell_shoulder_press": ("dumbbell-shoulder-press", "122"),
    "squats": ("bodyweight-squat", "56"),
    "lateral_shoulder_raises": ("mk-dumbbell-seated-lateral-raises", "465"),
    "dumbbell_rows": ("mk-dumbbell-row-bilateral", "119"),
    "tricep_extensions": ("overhead-dumbbell-triceps-extension", "123"),
    "jumping_jacks": ("mk-jumping-jack", "297"),
}
GRID = np.linspace(0, 1, 101)


def height(action, y):
    if action == "squats":
        return -y("Hip")
    sign = -1 if action == "tricep_extensions" else 1
    return sign * (y("Wrist") - y("Shoulder"))


def cycles(action, frames):
    def sample(frame):
        if frame["people"] != 1:
            return np.nan
        def y(name):
            a = [frame["joints"].get(side+name) for side in ("left", "right")]
            return (a[0][1]+a[1][1])/2 if all(j and j[2] >= .5 for j in a) else np.nan
        return height(action, y)

    t = np.array([x["seconds"] for x in frames])
    y = np.array([sample(x) for x in frames])
    ok = np.isfinite(y)
    if ok.sum() < 12:
        return
    # Resample by timestamps, not frame indices. Reject large gaps and partial reps.
    clock = np.arange(t[ok][0], t[ok][-1], .02)
    v = gaussian_filter1d(np.interp(clock, t[ok], y[ok]), 3)
    span = np.percentile(v, 95) - np.percentile(v, 5)
    if span < .045:
        return
    troughs = find_peaks(-v, prominence=.42*span, distance=25)[0]
    for a, b in zip(troughs, troughs[1:]):
        period = clock[b]-clock[a]
        if not .55 <= period <= 4:
            continue
        valid = t[ok & (t >= clock[a]-.1) & (t <= clock[b]+.1)]
        if len(valid) < 6 or np.diff(np.r_[clock[a], valid, clock[b]]).max() > .26:
            continue
        trace = np.interp(clock[a]+GRID*period, clock, v)
        if not (.65*span < trace.max()-max(trace[0], trace[-1]) < 1.5*span
                and 20 < trace.argmax() < 80):
            continue
        yield period, (trace-trace.min())/np.ptp(trace)


def archive(app):
    directory = app/"validation/rep-counting-2026-12-05/press-camera/development"
    hashes, groups = {}, {}
    for split in ("train", "validation"):
        def read(kind):
            path = directory/f"{split}.{kind}.jsonl.gz"
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            return [json.loads(line) for line in gzip.open(path)]
        labels = {d["id"]: d for d in read("labels")}
        for take in read("inputs"):
            info = labels[take["id"]]
            action = info["action"]
            reps = list(cycles(action, take["frames"]))
            if reps:
                groups.setdefault((action, split), {}).setdefault(info["participant"], []).extend(reps)
    return hashes, groups


def rendered(stage, action):
    key = MATCH[action][0]
    clip = json.loads((stage/"clips"/(key+".json")).read_text())
    def value(f):
        def y(joint):
            bone = dict(Hip="Thigh", Shoulder="UpperArm", Wrist="Hand")[joint]
            return sum(f["positions"][s+bone][1] for s in ("left","right"))/2
        return height(action, y)
    v = np.array([value(f) for f in clip["frames"]])
    clock = np.array([f["time"] for f in clip["frames"]])/clip["duration"]
    return clip["duration"], np.interp(GRID, clock, (v-v.min())/np.ptp(v))


def fit(before, reference, ends):
    # Each segment ends exactly at its authored time. All share one boundary slope.
    end = np.array(ends)
    i = np.searchsorted(end[1:], GRID)
    width = end[i+1]-end[i]
    u = (GRID-end[i])/width
    def predict(params):
        shift = params[0]*np.sin(2*np.pi*u) + params[1:][i]*np.sin(np.pi*u)**2
        return np.interp(GRID+width*shift, GRID, before)
    def residual(params):
        return np.r_[predict(params)-reference, params*.55]
    return least_squares(residual, np.zeros(len(end)),
                         bounds=([-.055]+[-.105]*(len(end)-1), [.055]+[.105]*(len(end)-1))).x


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    hashes, groups = archive(args.app)
    catalog = {x["id"]: x for x in json.loads((args.app/"Resources/MoveKitCatalog.json").read_text())}
    recipes = {x["id"]: x for x in json.loads((args.candidate/"catalog.json").read_text())}
    results = {}
    for action, (key, external) in MATCH.items():
        assert any(m["id"] == external and m["slug"] == catalog[external]["slug"] for m in recipes[key]["movekit"])
        duration, before = rendered(args.baseline, action)
        seconds, after = rendered(args.candidate, action)
        assert duration == seconds, key
        recipe = json.loads((args.baseline/"recipes"/(key+".json")).read_text())
        ends = np.cumsum([0]+[p["seconds"] for p in recipe["phases"]])/duration
        ends[-1] = 1.
        result = results[key] = dict(moveKit=external, seconds=duration, action=action)
        assert groups[action,"train"].keys().isdisjoint(groups[action,"validation"])
        for split in ("train","validation"):
            participants = groups[action,split]
            traces = np.array([np.median([curve for _, curve in reps], axis=0)
                               for reps in participants.values()])
            curve = np.median(traces, axis=0)
            periods = [t for reps in participants.values() for t,_ in reps]
            result[split] = dict(people=len(participants), reps=len(periods),
                                 seconds=round(float(np.median(periods)), 3),
                                 curve=curve[::5].round(4).tolist())
            if split == "train":
                params = fit(before, curve, ends)
            else:
                for label, values in (("before",before), ("after",after)):
                    result[label] = dict(mae=round(float(abs(traces-values).mean()),5),
                                         curve=values[::5].round(4).tolist())
        result["fit"] = params.round(5).tolist()
        print(key, result["train"]["reps"], result["validation"]["reps"],
              result["before"]["mae"], result["after"]["mae"])
    for which in ("before", "after"):
        print(which, "mean across movements", np.mean([r[which]["mae"] for r in results.values()]))
    args.output.write_text(json.dumps(dict(sources=hashes, exercises=results),indent=2)+"\n")


if __name__ == "__main__":
    main()
