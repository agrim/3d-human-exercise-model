# V4 muscle simulation and calibration

All **716** catalog exercises pass the three simulation checks. **194** have individual video or optical corrections. **522** still lack individual calibration. The current comparison uses model `c0fd226` with EML `f465998` on the left and the revision with EML `58fea8e` on the right. Both use the same 51-pivot body. The phone receives numeric profiles only.

## Tracking additional demonstrations

The [measurement inventory](captures.json) records 325 YouTube samples spanning 271 exercises, including two videos each for 54 exercises. A sample means pose estimation was attempted, including recordings where it failed. The [scores](capture_scores.json) also use 235 resegmented tracks from wger, DVIDS and StrengthLog. For attribution see the matching IDs in the source inventories below. Measurements derived from wger are shared under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

- The 319 public video samples used MediaPipe world landmarks at approximately 10 Hz. Videos up to 34 seconds were sampled throughout. Longer tutorials used two or three windows of 10–12 seconds. The six entries with `playerStart` used time-stamped player observations with approximate start seconds. None of these six entered a timing correction. Neither source footage nor skeletons are packaged.
- Visual screening excluded setup gestures, wrong variations and unreliable views. For example the band row now uses standing rows by [Mohsen Amiri](https://www.youtube.com/watch?v=GL6PjQuzsVA) and [OPEX Fitness](https://www.youtube.com/watch?v=j7ABJGauUEk) in place of a seated row. The inventory retains 321 usable repetitions in 103 YouTube recordings covering 91 exercises. A single camera can miss out-of-plane motion or mistake a coaching demonstration for a repetition.
- The [fitter](fit_capture.py) chooses a joint by model excursion, visibility and repetition count. It splits at tracking gaps and rejects incomplete returns, incompatible excursions and excessive angle jumps. Each cycle contains 64 normalized angle samples plus two curves from interleaved observations. With multiple repetitions the final one stays out of the fit. With just one, even observations train the clock and odd observations check it. These are selection checks on the same material.
- The solver penalizes third differences across all joints and recompiles the candidate through contact IK. Per-clip limits on peak speed, RMS acceleration and RMS jerk are 1.15, 1.09 and 1.12 times their previous values. These are engineering guardrails. The checks cannot establish lifelike breathing, balance or muscle deformation. The changes preserve authored phase boundaries, total time and edited recipes.
- **44** new timings passed, 40 using YouTube and four using other recorded movements. Seven passed against multiple videos. Mean normalized error across the 44 exercises moved from 11.63% to 9.99%. The check samples moved from 12.34% to 10.61%. On average, peak joint speed increased 3.1%, RMS acceleration 1.7% and RMS jerk 1.7%. Each exercise has equal weight. Ten exercises had only single-rep checks across their views.
- The earlier fits were rerun from their cached observations. All 150 prior corrections were retained. The new segmentation provided additional comparisons for 129 of those exercises. The 270 earlier camera comparisons, 60 accepted filmed loops and 11 range changes were rechecked against exported playback. The CSV provides speed, acceleration and jerk for every recipe. Compare those values for the same exercise at the same frame rate.

## Earlier video search and loop calibration

We searched the 626 recipes that previously lacked individual corrections. [The video index](watch.json) lists a distinct YouTube video ID for each one. Source discovery used the [Kinetic Place exercise index](https://github.com/kinetic-place/exercises-db) and exercise-specific searches, including alternative equipment names such as TRX for suspension training. Each selected ID returned a video title and channel through YouTube oEmbed at review time. Availability can change. These began as metadata matches. We flagged 100 as related variations or broader demonstrations. Other mismatches may remain. Only results listed as accepted in the tracking report affect timing.

Separately, we tracked 172 filmed exercise loops from the [StrengthLog directory](https://www.strengthlog.com/exercise-directory/). The [source manifest](loops.json) includes links and SHA-256 hashes. Neither the recordings nor skeleton caches are shipped. [The report](loop_scores.json) includes every result. The 60 accepted timing changes preserve EML phase boundaries and total duration. The other 112 include 48 references for visual review only, 52 with insufficient visibility or inconsistent range or cycle, seven without a consistent training improvement and five that failed a playback or alternate-view check.

[The fitter](fitloops.py) measures a selected angle such as elbow flexion or the angle between both upper arms. It compares a single loop to the existing rig and requires visible landmarks, enough excursion, compatible ranges and similar starting and ending positions. It fits timing on alternating frames, then recompiles through EML and requires a lower error on both the intervening frames and the full loop. The two sets come from the same recording and share tracking context. These are development measurements, with no independent repeat implied.

| Normalized angle error across the 60 selected exercises | Before | After |
| --- | ---: | ---: |
| Full loop | 12.29% | 9.07% |
| Intervening frames | 11.92% | 8.70% |

Of 14 comparable secondary camera views, 11 improved. These include all four comparable [standing press](https://www.strengthlog.com/overhead-press/) views. Romanian deadlift w181 and w182 worsened by 0.25 and 0.42 percentage points. Straight-arm pulldown w107 worsened by 0.42 points. These are within the 0.5-point selection tolerance. The earlier camera report preserves prior values. The reviewer and CSV audit apply updated measurements from `otherViews` when loading it. These checks measure relative timing on one angle. They cannot establish three-dimensional accuracy, natural balance or respiration.

## Previous camera calibration

[179 additional references](references.json) include 107 public-domain DVIDS demonstrations and 72 wger videos by Goulart. With the [original 91](video_comparison.json), the [camera report](camera_scores.json) covers 270 recordings mapped to 149 recipes. These are potential matches. Equipment, stance, limb visibility and range vary. Video IDs beginning with `d` identify DVIDS records in this inventory. A `w` prefix identifies a wger video ID. The use of DoD visual information does not imply or constitute DoD endorsement. The wger source clips, derived measurements and timing coefficients are shared under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The inventories include attribution, URLs and SHA-256 hashes. No footage is bundled.

* MediaPipe detected 926 complete cycles across 230 videos and 130 exercises. A further 49 videos were flagged for range differences, leaving 181 videos across 111 exercises for automatic comparison. The other 40 clips had no usable cycle. A static hold can be a valid demonstration without a detectable cycle.
* [Range corrections](ranges.json) adjust 11 poses by hand before solving contacts. Across those 11, mean absolute error in the selected joint excursion dropped from 42.4° to 21.2°. Four split stances use the forward leg consistently. Their knee travel increased from 38.1° to 67.4° against 72.2° to 92.5° on camera. The suspension curl still spans 92.5° against 48.4° in one view. Treat single-camera range estimates as approximate.
* [Timing calibration](calibrate.py) added 46 individual clocks (36 DVIDS, 10 wger). It normalizes one visible angle, holds out the last of at least two cycles from fitting, then checks the complete EML playback. The final cycle and overall score must improve. Other comparable views may lose at most 0.005 normalized units. One secondary rear-delt fly view, w186, went from 0.1739 to 0.1769. Views marked `rangeFlag` are excluded from selection and scored separately. Their previous scores appear as `excludedBefore` when timing changed.
* Mean final-cycle timing error across these 46 decreased from 15.68% to 11.94% of normalized range. The final cycle informs selection, so this is a development comparison. It measures trajectory shape after alignment, without testing absolute cadence, grip or balance. The prior camera, MM-Fit and optical results are documented below. Eight range corrections overlap timing fits. In total 49 additional exercises received individual corrections.

## What changed

[All 716 recipes](simulation.json) went through the [MyoSim](https://github.com/MyoHub/myo_sim) full-body model in MuJoCo. EML prescribes the movement. [The solver](muscles.py) estimates the muscle recruitment required to follow that movement, given a generic body, assumed loads and estimated supports. This is inverse dynamics. The body cannot independently plan a lift, recover from a perturbation or predict an individual's performance.

1. The solver fits long-bone directions and a trunk axis to the EML pose using a free pelvis and 23 independent joint coordinates. Polynomial constraints couple lumbar, scapular and knee coordinates. A failed fit gets another attempt from its worst frame in both directions. Fingers and wrists are incompletely observed.
2. It differentiates the pose on a uniform grid near 16 Hz, computes inertial and gravitational demand and estimates nonnegative vertical reactions at candidate supports. It assumes 16 kg for a barbell, 10 kg for an EZ bar, 8 kg for a kettlebell, 5 kg per dumbbell or plate and 3 kg for a medicine ball. It does not model cable tension, friction, fluid flow or the inertia of each implement.
3. The solver uses muscle length, velocity, passive forces and moment arms to fit bounded excitation for 416 actuators. It integrates activation and relaxation in steps up to 2 ms. The remaining joint torque and unsupported force are recorded. A threshold failure retains the previous EML response. The limits are authoring heuristics.
4. [The exporter](bake.py) samples abdominal activity, lumbar loading and bilateral elbow, knee, shoulder and hip responses at 25 points. The renderer uses these controls to adjust bracing and contours. Free standing poses can give through the upper trunk and shoulder girdle. Eligible phases can change speed under load. Existing contact checks and authored highlights remain active. Breathing remains an oscillator with load-dependent bracing. No internal diaphragm, measured respiratory traces or measured muscle activity are included.

| Acceptance check | Previous V4 | Revised V4 |
| --- | ---: | ---: |
| 95th percentile long-bone direction error over 15° | 21 | 0 |
| Mean residual base force over 250 N | 10 | 0 |
| RMS reserve torque over 55% of RMS demand | 0 | 0 |
| Accepted for muscle playback | 685 | 716 |

* 21 recipes needed pose corrections. Back-rack grips use 90 cm spacing and adjusted elbow directions. Three Turkish get-ups use a planted lead heel and fitted bridge, sweep and overhead positions. Hand and trailing knee targets remain approximate. Other corrections address crossed arms, pelvic rotation and hip flexion in back extensions, prone Y-T raises, toes-to-bar and seated hip switches.
* Three deep hip poses needed a fixed pelvis registration per take. The solver fits the trunk and limbs again against the same vectors. The report records the selected offset.
* Seven swim recipes now include buoyancy and quadratic drag in still water. Equivalent spheres approximate each segment using density 985 kg/m³, water density 1,000 kg/m³, drag coefficient 0.47 and a waterline 12.5 cm above median pelvis height. Stroke propulsion and the swimmer's speed through water remain unmeasured.

Every correction checks the resolved recipe fingerprint. Edited recipes and new chains retain general EML movement. Use `Program.compile` for the original authored trajectory. Passing an inverse dynamics threshold does not establish natural motion or human performance.

## Previous comparison results

The following measurements compare model `74998b4` and EML `30c98d5` with the first simulation build (model `ed2abf9`, EML `02bc9fb`).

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
- The six earlier [MM-Fit profiles](COMPARISON.md) remain in use. Their average normalized trajectory error on the Simple Trainer development observations went from 5.67% to 5.63%. Two of the six also have optical corrections. That build had 41 distinct recipes with individual corrections. MoveKit previews provide a separate animation comparison and supply no human capture data.

## Review and reproduction

See [local review](COMPARISON.md#local-review) for site builds and required database paths. With the review server running, use `/human` for DVIDS and wger or `/review` for MoveKit. Select a recording and load it explicitly. If the range or tracking check failed, mark two successive starts yourself. Playback and scrubbing then follow the same repetition. The server binds to loopback.

For authoring, use Python 3.12 with [the pinned packages](requirements-authoring.txt) and sibling EML on PYTHONPATH. Run from the model root with absolute paths. Use the pre-simulation website (EML `30c98d5`) as OLD, the first simulation build (EML `02bc9fb`) as PREVIOUS, the build before filmed timing (EML `70df3e3`) as BASE, the build before the YouTube pass (EML `f465998`) as FILMED, and the current website as NEW. Use a fresh scratch directory for WORK. The old clips must predate these profiles to avoid feeding the corrections back into the fit. The committed profiles let you build NEW without any source footage.

Place the [marker archive](https://doi.org/10.5281/zenodo.18399031) at `$WORK/optical.zip` and [Pose Landmarker Full](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_full/float16/1/pose_landmarker_full.task) at `$WORK/pose.task`. The optional fetch flag downloads missing wger and DVIDS clips and checks their SHA-256 values. Omit it for a local cache. For the additional loops, place the hash-matched StrengthLog GIFs in `$WORK/gif` under the IDs in `loops.json` (for example `s328.gif`). Omit `--extract` if the tracked skeletons are cached. The audit and measurement commands are optional. For offline viewing from built sites, run the final comparison command alone.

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
python V4/video_tracks.py "$WORK" --fetch --extended
python V4/calibrate.py "$NEW" "$WORK" "$WORK"
python V4/fitloops.py "$BASE" "$WORK" "$WORK" --extract
python V4/fit_capture.py "$FILMED" "$WORK" "$WORK"
python V4/audit.py "$PREVIOUS" "$NEW" "$WORK" "$WORK/V4-Tracked.csv" --index "$WORK/V4-Tracked.html"
python V4/check_surface.py --stage "$NEW"
python V4/compare_player.py "$FILMED" "$NEW" "$WORK/V4-Tracked-Catalog.html" --all
python V4/compare_player.py "$FILMED" "$NEW" "$WORK/V4-Changes.html" --tracked-only
```

Compare the generated modules against `eml/baked.py`, `eml/video_timing.py`, `eml/reference_timing.py` `eml/loop_timing.py` and `eml/capture_timing.py` in EML. Review any changes before updating the corresponding reports and rebuilding NEW. The full comparison embeds both clips for all 716 exercises. Keep the full file beside the video index for direct 3D links. Omit `--all` and choose a different filename for 20 examples. Both files run locally in a WebGL 2 browser.


The new fitter normally uses the committed angle measurements plus the earlier camera skeletons in `WORK/skeletons` for cross-checks. To remeasure from cached poses, add `--manifest V4/captures.json`. YouTube archives live under `WORK/poses/<videoId>.npz` and contain increasing sample seconds `t`, world landmarks and visibility `p` of shape (N, 33, 4), source `duration` and `sha256`. Player samples use relative seconds and `playerStart` in the manifest. Source exclusions persist across remeasurement. Adding a link to the review index alone never changes a clock.
