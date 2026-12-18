# V4 muscle simulation and calibration

The current local comparison uses model `74998b4` and EML `30c98d5` as the baseline. Playback uses the same 51-pivot body in both views. The revised EML `02bc9fb` includes small numeric profiles for offline playback. It requires neither videos nor a simulation engine on the phone. [Comparison controls](#review-and-reproduction) include a synchronized WebGL viewer, reference tempo, view rotation and a real-person video review page.

## What changed

[All 716 recipes](simulation.json) went through the [MyoSim](https://github.com/MyoHub/myo_sim) full-body model in MuJoCo. EML prescribes the movement. [The solver](muscles.py) estimates the muscle recruitment required to follow that movement, given a generic body, assumed loads and estimated supports. This is inverse dynamics. The body cannot independently plan a lift, recover from a perturbation or predict an individual's performance.

1. The solver fits long-bone directions and a trunk axis to the EML pose using a free pelvis and 23 independent joint coordinates. Polynomial constraints couple lumbar, scapular and knee coordinates. A failed fit gets another attempt from its worst frame in both directions. Fingers and wrists are incompletely observed.
2. It differentiates the pose on a uniform grid near 16 Hz, computes inertial and gravitational demand and estimates nonnegative vertical reactions at candidate supports. It assumes 16 kg for a barbell, 10 kg for an EZ bar, 8 kg for a kettlebell, 5 kg per dumbbell or plate and 3 kg for a medicine ball. It does not model cable tension, friction, water resistance or the inertia of each implement.
3. The solver uses muscle length, velocity, passive forces and moment arms to fit bounded excitation for 416 actuators. It integrates activation and relaxation in steps up to 2 ms. The remaining joint torque and unsupported force are recorded. A threshold failure retains the previous EML response. The limits are authoring heuristics.
4. [The exporter](bake.py) samples abdominal activity, lumbar loading and bilateral elbow, knee, shoulder and hip responses at 25 points. The renderer uses these controls to adjust bracing and contours. Free standing poses can give through the upper trunk and shoulder girdle. Eligible phases can change speed under load. Existing contact checks and authored highlights remain active. Breathing remains an oscillator with load-dependent bracing. No internal diaphragm, measured respiratory traces or measured muscle activity are included.

| Acceptance check | Failure count |
| --- | ---: |
| 95th percentile long-bone direction error over 15° | 21 |
| Mean residual base force over 250 N | 10 |
| RMS reserve torque over 55% of RMS demand | 0 |
| Accepted for muscle playback | 685 |

The 31 fallbacks include back-rack squats with elbow angles beyond the fitted model's range, swimming without fluid forces and Turkish get-ups with uncertain support. Separate timing profiles can still be used. Every calibration checks the resolved recipe fingerprint. Edited recipes and new chains retain general EML movement. Use `Program.compile` for the original authored trajectory.

## What was measured

**Optical markers.** [Capital University of Physical Education and Sports](https://doi.org/10.5281/zenodo.18399031), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). [Optical processing](optical.py) uses 120 Hz marker recordings, aligns cycles, takes medians per participant and applies bounded upper-body corrections. One high-knees file with invalid timing was rejected. The split assigns participant numbers divisible by four to evaluation. The 4,972 fitting cycles and 1,268 evaluation cycles come from five activity matches. The 8 km/h treadmill condition is a proxy for the EML run.

The values below are mean absolute differences in degrees for seven centered trunk, shoulder, arm and elbow angle trajectories. Centering removes fixed offsets. Evaluation informed design choices, including keeping authored squat elbow flexion because performers used different arm positions. These are development results.

| Exercise | Previous | Revised |
| --- | ---: | ---: |
| Bodyweight squat | 5.306 | 5.105 |
| Lunge | 3.069 | 2.631 |
| High knees | 10.121 | 6.113 |
| Jumping jack | 6.062 | 4.465 |
| Treadmill run | 9.116 | 5.516 |
| Mean across five exercises | 6.735 | 4.766 |

**Camera comparisons.** [91 wger recordings](video_comparison.json) by Goulart cover [68 candidate exercises](video_pairs.txt). Source video URLs, hashes, selected joints and failure reasons are in the report. The recordings, derived measurements and [timing results](timing.json) are under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Changes include MediaPipe landmark estimation, filtering, normalization and time alignment. The videos stay outside the repositories.

- 70 clips yielded 277 complete, visible cycles. A large range discrepancy excludes another 14 clips from automatic synchronization. That leaves 56 clips, 50 exercises and 222 repetitions. Differences in stance, grip, framing and equipment remain possible.
- The comparison measures one visible angle per clip. It normalizes range and duration and allows one circular phase offset. Mean absolute trajectory error across those 56 clips fell from 12.12% to 10.23% of normalized range. The same set informed tuning. A better score cannot establish that the range, cadence, balance or form is correct.
- [Timing fits](fit_timing.py) used repeatable recordings with at least three complete cycles, up to four phases and no prior MM-Fit clock. The standing bar press keeps its authored path. The algorithm fits phase-local coefficients with the last cycle left out. In 31 of 32 fitted exercises that last cycle scored better. Mean error fell from 13.75% to 10.51%. Seated leg curl worsened from 4.5% to 5.1%. This compares repetitions from the same recording, with selection and tracking informed by the clip as a whole.
- The six earlier [MM-Fit profiles](COMPARISON.md) remain in use. Their average normalized trajectory error on the Simple Trainer development observations went from 5.67% to 5.63%. Two of the six also have optical corrections. Across all sources, **41 distinct recipes** have movement-specific capture or camera corrections. The other 675 have no such calibration. MoveKit previews provide a separate animation comparison and supply no human capture data.

## Review and reproduction

See [local review](COMPARISON.md#local-review) for site builds and required database paths. With the review server running, use `/human` for wger or `/review` for MoveKit. Select a recording and load it explicitly. If the range or tracking check failed, mark two successive starts yourself. Playback and scrubbing then follow the same repetition. The server binds to loopback.

For authoring, use Python 3.12 with [the pinned packages](requirements-authoring.txt) and sibling EML on PYTHONPATH. Run from the model root with absolute paths. OLD and NEW are the baseline and revised website build directories. Use a fresh scratch directory for WORK. The old clips must predate these profiles to avoid feeding the corrections back into the fit. The committed profiles let you build NEW without any source footage.

Place the [marker archive](https://doi.org/10.5281/zenodo.18399031) at `$WORK/optical.zip` and [Pose Landmarker Full](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task) at `$WORK/pose.task`. The optional fetch flag downloads missing licensed wger clips and checks their SHA-256 values. Omit it for a local cache.

```sh
export PYTHONPATH="$PWD/../eml:$PWD/V4"
python -m unittest test_muscles
python V4/muscles.py "$OLD" "$WORK/tracks" --workers 3
python V4/optical.py "$OLD" "$WORK/markers" --archive "$WORK/optical.zip" --out "$WORK/optical.json"
python V4/optical.py "$NEW" "$WORK/markers"
python V4/bake.py "$OLD" "$WORK/tracks" "$WORK/optical.json" "$WORK/baked.py" "$WORK/simulation.json"
python V4/video_tracks.py "$WORK" --fetch
python V4/score_video.py "$WORK" "$OLD" "$WORK/before.json"
python V4/score_video.py "$WORK" "$NEW" "$WORK/after.json"
python V4/fit_timing.py "$WORK" "$OLD" "$WORK/video_timing.py"
python V4/fit_timing.py "$WORK" "$OLD" "$WORK/last-reps.json" --compare "$NEW"
python V4/check_surface.py --stage "$NEW"
python V4/compare_player.py "$OLD" "$NEW" "$WORK/preview.html" --all
```

Compare the generated modules against `eml/baked.py` and `eml/video_timing.py` in EML. Review any changes before updating the corresponding reports and rebuilding NEW. The full comparison embeds both clips for all 716 exercises. Omit `--all` for 20 examples. Both files run locally in a WebGL 2 browser.
