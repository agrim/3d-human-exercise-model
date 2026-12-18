"""Compare licensed demonstrations and validate each candidate clock on actual playback."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
from eml import Program, load
from eml.capture_timing import CAPTURE
from eml.ground import preview_fps
from eml.loop_timing import LOOPS
from eml.reference_timing import CORRECTIONS
from eml.retime import fingerprint
from eml.video_timing import TIMING
from fit_timing import fit, mismatch
from reference_data import recordings
from score_video import compare

HERE = Path(__file__).parent
HEADER = '''"""Playback timing from public-domain DVIDS and CC BY-SA 4.0 wger recordings.
Derived joint trajectory coefficients shared under CC BY-SA 4.0.
https://creativecommons.org/licenses/by-sa/4.0/
Sources and authors in V4/references.json and V4/video_comparison.json (w + numeric ID).
DoD visual information does not imply or constitute DoD endorsement.
"""
'''


def measure(clip, track, row, curves=None):
    # The front leg is the loaded leg in split squats. The rear leg can
    # become visible above the excursion threshold after depth changes.
    side = (
        "left"
        if row["recipe"]
        in (
            "mk-barbell-bulgarian-split-squat",
            "mk-dumbbell-bulgarian-split-squat",
            "mk-barbell-split-squat",
            "mk-suspension-lunge",
        )
        else None
    )
    return compare(clip, track, row["angle"], curves, side_filter=side)


@patch.dict(CAPTURE, {}, clear=True)
@patch.dict(LOOPS, {}, clear=True)
def evaluate(stage, folder, output):
    metrics = json.loads((HERE / "simulation.json").read_text())["exercises"]
    by_key = {}
    for i, row in recordings().items():
        by_key.setdefault(row["recipe"], {})[i] = row
    results, selected, profiles = {}, {}, {}
    for k, references in sorted(by_key.items()):
        print(k, flush=True)
        p = Program(load(stage / "recipes" / (k + ".json")))
        tag = fingerprint(p)
        if tag != metrics[k]["fingerprint"]:
            raise ValueError(k)
        rate = preview_fps(p, 16)
        with patch.dict(CORRECTIONS, {}, clear=True):
            base = p.demonstration(rate)
        locked = (
            tag in TIMING
            or metrics[k]["videoTiming"]
            or metrics[k]["optical"]
            or k == "overhead-press"
            or p.repeat["mode"] != "loop"
            or any(p.repeat.get("travel", []))
        )
        ends = np.array(p.end_times) / p.duration
        tracks = {}
        options = []
        for i, row in references.items():
            with np.load(folder / "skeletons" / (i + ".npz")) as data:
                track = tracks[i] = dict(data)
            curves = []
            stats = measure(base, track, row, curves)
            results[i] = dict(**stats, modelSeconds=round(base["duration"], 2))
            if not curves:
                continue
            template, waves = curves
            flagged = not 0.58 <= stats["videoRange"] / stats["modelRange"] <= 1.55
            results[i]["rangeFlag"] = flagged
            if locked or flagged or len(waves) < 2:
                continue
            result = fit(template, waves, ends)
            if not result:
                continue
            for gain in (1.0, 0.5):
                coeff = [round(v * gain, 6) for v in result[0]]
                # Evaluate the complete pipeline, including contact IK, speed
                # checks and fallback. A final cycle gates release, so this is
                # a development comparison, not an independent benchmark.
                with patch.dict(CORRECTIONS, {tag: (i, coeff)}):
                    candidate = p.demonstration(rate)
                trial = []
                after = measure(candidate, track, row, trial)
                if (
                    not trial
                    or stats["side"] != after["side"]
                    or stats["cycles"] != after["cycles"]
                ):
                    continue
                last = mismatch(template, waves[-1])
                revised = mismatch(trial[0], waves[-1])
                if (
                    revised >= last
                    or after["normalizedError"] > stats["normalizedError"] - 0.002
                ):
                    continue
                # Protect any additional usable camera angles of this exercise below.
                options.append(
                    (len(waves), gain, i, coeff, float(last), float(revised), candidate)
                )
        for _, _, i, coeff, last, revised, candidate in sorted(options, reverse=True):
            changes = {}
            for j, row in references.items():
                if results[j].get("rangeFlag", True):
                    continue
                after = measure(candidate, tracks[j], row)
                if (
                    "cycles" not in after
                    or after["normalizedError"] > results[j]["normalizedError"] + 0.005
                ):
                    break
                changes[j] = after
            else:
                for j, after in changes.items():
                    stats = results[j]
                    stats["before"] = stats["normalizedError"]
                    stats.update(after)
                # Report actual playback even for views excluded from selection.
                for j, row in references.items():
                    if results[j].get("rangeFlag"):
                        stats = results[j]
                        stats["excludedBefore"] = stats["normalizedError"]
                        stats.update(measure(candidate, tracks[j], row))
                selected[k] = {
                    "reference": i,
                    "trainingCycles": results[i]["cycles"] - 1,
                    "finalBefore": round(last, 6),
                    "finalAfter": round(revised, 6),
                }
                profiles[tag] = (i, coeff)
                break
    (output / "camera_scores.json").write_text(
        json.dumps({"fits": selected, "videos": results}, indent=1, sort_keys=True)
        + "\n"
    )
    (output / "reference_timing.py").write_text(
        HEADER
        + "\nCORRECTIONS = {\n"
        + "".join(f'    "{tag}": {v!r},\n' for tag, v in sorted(profiles.items()))
        + "}\n"
    )
    print(
        len(results),
        "recordings,",
        len(by_key),
        "exercises,",
        len(selected),
        "new fits",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("stage", "folder", "output"):
        parser.add_argument(arg, type=Path)
    a = parser.parse_args()
    evaluate(a.stage, a.folder, a.output)
