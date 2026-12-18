# V4 movement comparison

For the subsequent full-body inverse dynamics build and comparisons with optical markers and 270 online videos, see [Simulation and calibration](SIMULATION.md).

The comparison uses the EML and Simple Trainer IDs in the table. MoveKit supplies independent watermarked animation previews for development review. Real-person measurements come from Simple Trainer's archived Apple Vision observations of [MM-Fit RGB](https://doi.org/10.5281/zenodo.7672767). No movie or performer imagery goes into the player.

## Whole-body motion revision

The comparison starts from the simulated V4 build (model `5dbae60`, EML `6c3c6a0`). The revised player uses the same geometry, 16 Hz for ordinary web clips and 30 Hz for 34 contact schedules. The earlier build used 16 Hz throughout.

Run `python3 V4/compare_motion.py PREVIOUS_STAGE REVISED_STAGE` on the two static builds. For each movement, the script finds the greatest rotation away from the starting pose across the spine, chest, both clavicles, neck and head, measured locally at each joint. Of 696 moving catalog exercises, 363 previously stayed below half a degree on all six joints. Now 19 do. This identifies motionless joints for review. A low excursion can be intentional, particularly for wrist and ankle exercises. The count excludes 20 holds and the squat-and-curl example.

The detailed mesh check found the lowest point of either sole between 0.66 and 4.87 mm above its support surface across 1,228 planted samples in the stride and jump set. This measures clearance at sampled poses. It does not measure contact pressure or rule out sliding between poses.

Using the same 100 development validation reps as the earlier comparison, the mean of the six normalized trajectory errors fell from 7.27% to 5.67%. Most of the difference comes from the jumping jack, which has just two reps from one person. These data have been examined during development. They measure one axis of a wrist or hip trajectory and cannot establish whole-body realism or breathing accuracy.

| Movement | Simulated V4 | Revised V4 |
| --- | ---: | ---: |
| Seated dumbbell shoulder press | 5.85% | 5.82% |
| Bodyweight squat | 5.97% | 5.97% |
| Seated lateral raise | 8.25% | 7.50% |
| Bilateral dumbbell row | 4.91% | 4.80% |
| Seated overhead triceps extension | 5.25% | 5.08% |
| Jumping jack | 13.40% | 4.82% |

## Earlier V4 timing and motion

Times are seconds per repetition. The MM-Fit time is the median of accepted validation reps. The last two columns measure trajectory error as a percentage of each movement's range. They exclude tempo differences, which are visible in the first three numeric columns.

| Exercise and MoveKit ID | EML | MoveKit ≈ | MM-Fit | Validation reps / people | Previous V4 | Simulated V4 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Seated dumbbell shoulder press · 122 | 3.2 | 3.63 | 2.10 | 48 / 2 | 6.69% | 5.85% |
| Bodyweight squat · 56 | 3.4 | 3.03 | 2.14 | 17 / 2 | 10.53% | 5.97% |
| Seated lateral raise · 465 | 2.5 | 4.13 | 3.46 | 9 / 2 | 10.80% | 8.25% |
| Bilateral dumbbell row · 119 | 2.5 | 2.53 | 1.53 | 16 / 2 | 8.78% | 4.91% |
| Seated overhead triceps extension · 123 | 3.2 | 3.47 | 2.80 | 8 / 1 | 5.72% | 5.25% |
| Jumping jack · 297 | 1.85 | 0.91 | 1.03 | 2 / 1 | 17.78% | 13.40% |
| Standing overhead press · 30 | 3.2 | 2.90 | — | — | — | — |
| Push-up · 198 | 3.4 | 1.84 | — | — | — | — |

The last two exercises had a preview comparison only. The six measured exercises averaged 10.05% before and 7.27% after, giving each exercise equal weight. The average describes the profile of vertical movement over one rep. It cannot establish full 3D accuracy, breathing, tissue mechanics, forces, safety or generalization to other people. The small jumping jack and extension samples make those estimates particularly uncertain.

### Review notes

- The seated press uses back support in EML. MoveKit shows a flat bench. Both show independent weights coming closer at the top. The standing variation keeps the bar path and heel contacts while permitting hip, knee and head adjustments.
- The squat preview keeps the hands together. The EML recipe reaches forward, so compare hip descent. The dumbbell row uses a hip hinge, with the preview viewed from behind. Rotate V4 to compare elbow travel.
- The lateral raise and triceps extension both use seated supports, with different bench designs across renderers. The lateral raise preview has a longer return. EML retains its authored phase durations.
- The jumping jack starts wide in the preview. Compare closed stance to closed stance. Both MM-Fit and MoveKit are considerably quicker than the EML demonstration. The push-up preview also cycles faster. The comparison viewer lets you match rates without changing a recipe.
- MoveKit periods are approximate frame lags of similar images within a clip. The reviewed lags in table order were 87/24, 91/30, 99/24, 76/30, 104/30, approximately 27–28/30, 87/30 and 55–56/30. Variable repetitions and different starting poses prevent exact synchronization by duration alone.

### Method

[compare_video.py](compare_video.py) reads the local Simple Trainer development archive under `validation/rep-counting-2026-12-05/press-camera/development`. This archive is separate from a standard checkout. [video_metrics.json](video_metrics.json) records input hashes, profiles and measurements. The source is [MM-Fit](https://mmfit.github.io/) by David Strömbäck, Sangxia Huang and Valentin Radu, [paper](https://doi.org/10.1145/3432701), RGB release under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The derived data aggregates and normalizes Apple Vision joint tracks.

The script requires one person, both sides and confidence of at least 0.5. It smooths timestamped observations, rejects partial cycles and long gaps, and finds trough-to-trough repetitions. It compares vertical wrist position relative to the shoulder, or vertical hip displacement for the squat. Downward-first motions reverse the sign. Each rep is normalized to its own duration and range. At 101 equally spaced points, take the median curve per participant. Fit to the median of those curves from 174 development reps. Evaluate absolute error against each validation participant's median curve across 100 other reps. Participants are disjoint across splits. The confirmation archive is untouched.

The fit adjusts travel within phases using a common endpoint slope and one asymmetric term per phase. The seated press uses 70% of the fitted amplitude to satisfy wrist velocity continuity. The coefficients are restricted to the six matching resolved documents. The baseline used model revision `c3e4a8c` and EML revision `57d5b22` at 16 fps. The development preview comparison supplied no training data.

## Local review

Build the model site from the matching EML checkout. Supply a fresh output directory. The review script checks every ID and slug against both catalogs, with 697 external entries and 19 additional Simple Trainer movements in this snapshot.

```sh
MODEL="$PWD"
../eml/.venv/bin/python ../eml/website/build.py --model "$MODEL" --movekit "$DATABASE" --out "$STAGE"
python3 V4/review.py "$STAGE" "$DATABASE" "$SIMPLE_TRAINER"
```

Open [local review](http://127.0.0.1:8948/review), choose an exercise and press **Load MoveKit preview**. Mark two successive starts of the same movement. The lower play and scrub controls then drive both views. Each preview streams directly from MoveKit only on request. The local server never proxies or packages it. The ID check does not measure the motion in all 697 videos.

To repeat the numerical checks with NumPy, SciPy, both site builds and the local observation archive available, run

```sh
python3 V4/compare_video.py "$SIMPLE_TRAINER" "$BASELINE" "$STAGE" /tmp/v4-metrics.json
python3 V4/check_surface.py --stage "$STAGE"
```

Exercise metadata by [MoveKit](https://movekit.com), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), linked to EML and Simple Trainer by ID and slug. Comparison used the database checkout at `1bbcca1`. [Preview terms](https://github.com/movekit-dev/exercise-database/blob/main/NOTICE) restrict the videos to development, staging and evaluation. Keep the reviewer separate from production builds.
