# V5 exercise human for Simple Trainer

Use the local `V5` branches of this repository and EML together. The matching EML viewer revision is `e5a2f44c065e05721309c4c142b6778cb6c010df`. Try **Overhead Press** in `python3 V3/preview.py`. Hold a pose where the bar passes the face, then switch **Body shape** between **Narrow**, **Standard** and **Broad**. In Exercise Studio on iPhone, open **Inspect** to find the same control.

**Standard** keeps the V4 mesh. The alternate shapes use one transferred component of Google GNM Body and an exercise-specific contact mask. The 51 joint pivots, phase timing, muscle groups, grips and camera stay in place. An edited or unsupported motion plays on Standard. The shapes are illustrative and use no personal measurements. [V5 design, coverage and offline build](V5/README.md)

**Dumbbell Shoulder Press** shows the seated variation. Play **Plank** to see breathing with a stationary skeleton. See the [movement comparison](V4/COMPARISON.md) for real-video timing checks, simulation limits and the local MoveKit reviewer.

[Open the detailed Blender master](V4/ExerciseHuman.blend) · [Geometry profiles and shape editing](V4/README.md)

The detailed body is the default in the local preview and iOS Exercise Studio. Use `python3 V3/preview.py --compact` or the Xcode build setting `EXERCISE_GEOMETRY=compact` for the compact profile.

## V4 motion

[Muscle simulation and real-person comparisons](V4/SIMULATION.md) cover the offline calculation for all 716 exercises, with 716 accepted muscle profiles and 194 distinct exercises with measured timing, range or optical corrections. See the [per-exercise simulations](V4/simulation.json) and [filmed timing results](V4/loop_scores.json). The [review index](V4/watch.json) contains 626 YouTube links. [Motion tracking](V4/captures.json) sampled 325 YouTube demonstrations across 271 exercises. [Playback checks](V4/capture_scores.json) accepted 44 additional timing profiles across all sources. The other 522 catalog entries still lack individual corrections.

- The spine turns with a reach, the clavicles share the lift with the upper arms and the neck helps steady the head. For a closer look, watch **Overhead Press** from the front, **Running Intervals** from the side and **Skater Bound** from behind. **Cycling Sprint** shows a continuous crank turn with both hands held on the bars.
- EML’s `Program.demonstration` estimates weight transfer using the combined center of mass, its acceleration, and planted foot contacts. It also adjusts motion within the authored phases of 144 exercises using video-derived trajectories. It solves the contacts again so standing lifters can move through the ankles, knees and hips while maintaining their stance. Seated movements respect the pads. The model keeps the authored joint tracks for holds and travelling repetitions.
- Metal and WebGL blend 11 editable Blender shape keys before skinning. When the chest rests against a pad, the lower ribs expand sideways. Breathing expands the upper abdomen and rib cage with a short delay between them. Damped springs respond to joint angle and estimated load, changing elbow, shoulder, hip and knee contours independently of exercise highlights. Equipment remains rigid. The Metal shadow pass uses the same surface as the visible body.
- These cues approximate changes in shape. The offline solver estimates muscle recruitment and vertical support reactions. The renderer has no internal diaphragm geometry. Use `Program.compile` for the authored reference frames.

## Published studio

**[Try the interactive 3D studio](https://agrim.github.io/3d-human-exercise-model/)** · [MoveKit example](https://agrim.github.io/3d-human-exercise-model/?movekit=326) · [Build the site](website/README.md)

The [WebGL 2 studio](https://agrim.github.io/3d-human-exercise-model/) includes 716 catalog movements and the squat-and-curl authoring example. Each of the 697 MoveKit IDs has a dedicated Exercise Markup Language (EML) recipe. The review sampled two views per catalog entry across 18 batches. The current release includes corrections to support points, single-leg poses, machine geometry and camera framing. Compare [the dumbbell squat](https://agrim.github.io/3d-human-exercise-model/?movekit=106) with [the kettlebell version](https://agrim.github.io/3d-human-exercise-model/?movekit=298). See [coverage and review limits](https://github.com/agrim/exercise-markup-language/tree/440d0631fa848de541e74cf45e9f4b07f865173a/integrations/movekit).

Exercise data by [MoveKit](https://movekit.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Names and identifiers were linked to independently authored EML movements. Media and commercial instructions are excluded.

V4 uses the uncollapsed MakeHuman-derived surface with 51 EML joint pivots and 28 highlightable muscle groups. The detailed mesh uses 7.43 MB of runtime buffers. The compact option uses 1.29 MB. Only the selected mesh is staged for the iOS app.

[Detailed model and shape editing](V4/README.md) · [Original compact model](V3/README.md)

Author custom exercises with EML’s Python `Recipe` builder. Run `python3 V3/preview.py --recipe V3/Examples/squat_and_curl.py` to play the chain on the V4 human. Add `--export my-exercise.json` to produce a portable EML file for Exercise Studio or Simple Trainer. [Chained authoring and setup](V3/README.md#author-a-chained-exercise)

## Exercise Studio for iOS

Exercise Studio opens on the anatomy model. The caption names the exercise and the primary (red-orange) and secondary (amber) muscle groups. Gray tissue is unhighlighted. Drag to orbit, pinch to zoom, or tap **Pause** to hold a posture. The curved-arrow **Reset view** button restores the exercise’s camera angle and framing without changing its pose or playback.

- **Exercises** searches the 716 catalog exercises by name, muscle or MoveKit ID and lists personal exercises under **My EML**. **Create custom EML** opens the step builder. **Load EML** accepts an existing JSON file, pasted source or a working example.
- **Inspect** pauses the movement. Read its instructions, examine muscle groups, or choose an authored position such as **Press** or **Lower** to see that pose. The list follows the recipe’s own phases, including for custom exercises; it does not repeat entries for every rep. Static holds have no unnecessary position selector.

The app compiles [Exercise Markup Language](https://github.com/agrim/exercise-markup-language) recipes on the device and renders their anatomy and equipment with Metal. The built-in catalog and new manual drafts use EML 1.1. Existing 1.0 documents use their original definitions and equipment. A personal recipe is separate from the built-in catalog even when the IDs match.

**Load EML → Preview** lets you examine an unsaved recipe. If the compiler detects a movement problem, the model pauses at a measured pose. **Inspect → Movement checks** shows the phase, time and measurement; selecting a finding takes you to that sample. **Save and play** and **Export EML** require a conforming v1.1 exercise. [See the posture and apparatus review](Revision/Review/PostureV11/README.md).

## Build an exercise by hand

Open **Exercises → Create custom EML**, name the exercise and choose a starting pose. **Add step** opens a phase: give it a name and duration, then pick one or more movements. The searchable list comes directly from EML’s libraries (101 coordinated movements in v1). For finer control, set an angle on an individual joint or on both sides. The setup also supports stance, equipment, muscle roles and repetition settings.

For a simple curl, use **Standing**, add **Bend** with **Bend Elbows**, then add **Return** with no movements or joint overrides. Each step describes its endpoint relative to the starting pose, so the empty second step brings the arms back down. **Hold previous position** keeps the preceding endpoint instead. You can insert, reorder and delete steps. Each step inherits the exercise’s primary and secondary muscles unless you choose different roles for that step.

When EML publishes verified movements for the chosen starting pose, the picker groups them at the top. Grounded macros such as **Squat Down** plant the feet by default. **Starting pose → Fixed points** can pin a hand or foot to its starting position for a personal exercise. An individual step can inherit, replace or release those contacts. Abruptly releasing a contact that would make the body jump fails validation.

**Export EML** checks the recipe with EML’s reference compiler and opens Files with a portable JSON document. It leaves the draft open and does not save to the library. **Save and play** checks the recipe, adds it to **My EML** and starts the anatomy model. Later, open **Inspect → Edit steps** to continue working on a builder-created exercise. **Inspect → Export EML** shares any saved personal recipe. The editable form stays on the device; the exported file contains EML only and can also be loaded in the browser viewer.

[Try an exercise built and exported on the simulator: Standing Curl and Return](Revision/Review/AnatomyViewer/standing-curl-and-return.json). Load it in Exercise Studio or in the [localhost anatomy viewer](http://127.0.0.1:8766/). In Exercise Studio, select **Inspect → Curl** to hold the peak contraction while you rotate or magnify the anatomy.

[Read the manual builder, camera controls and viewport verification](Revision/Review/AnatomyViewer/README.md).

## Build and run

Use Xcode on macOS with an iOS 17 or newer simulator or device. Check out the wrapper and EML in sibling folders, then prepare the embedded Python runtime before opening the Xcode project. The following commands assume you are in the wrapper root.

```sh
git -C ../eml switch V5
git lfs pull --include="V5/Resources/*.bin,V4/Resources/*.bin,Revision/Sources/ExerciseDummy/Resources/*.bin"
bash Revision/Runtime/bootstrap.sh
open HumanExerciseModels.xcodeproj
```

To build against another location, pass `EML_ROOT=/absolute/path/to/eml` as an Xcode build setting. Build the **HumanExerciseModels** scheme. Each build stages the EML compiler and recipes together with the selected anatomy buffers. Rebuild after changing EML in the checkout. Installed apps play from their own bundle, including when the Mac or viewer is offline. Only the build machine needs to fetch the compiler dependencies.

## Compare with the browser

From the wrapper root, run `python3 V3/preview.py` with the EML virtual environment prepared. Open the local viewer, choose an exercise, then press **Play**. You can orbit, scrub the timeline, or load a custom EML JSON file. [Open the local viewer](http://127.0.0.1:8766/?id=overhead-press)

## Repository layout

- [Revision/Preview](Revision/Preview) contains the iOS catalog, EML editor and playback UI.
- [Revision/Runtime](Revision/Runtime) embeds the EML compiler for iOS. [ExerciseDummy](Revision/Sources/ExerciseDummy) interprets the compiled frames and renders the anatomy, equipment and muscle colors.
- The EML repository owns the language, fluent authoring API, catalog and reference joint profile. This repository owns the Blender master, exercise renderer and iOS wrapper. [EML project](https://github.com/agrim/exercise-markup-language) · [V3 Blender master and build scripts](V3)
