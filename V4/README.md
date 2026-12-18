# Detailed V4 exercise human

Use [ExerciseHuman.blend](ExerciseHuman.blend) for editing and [Resources](Resources) for playback. The compact body remains in [the original runtime directory](../Revision/Sources/ExerciseDummy/Resources). Both have the same 51 bind pivots, grip sockets, contact landmarks and 28 highlightable muscle groups. The V4 mesh comes from the fitted MPFB body before the mobile polygon reduction.

| Runtime profile | Exported vertices | Triangles | Vertex and index buffers |
| --- | ---: | ---: | ---: |
| Compact | 22,772 | 31,637 | 1,290,524 bytes |
| Detailed | 67,803 | 121,699 | 7,427,052 bytes |

Exported vertices include duplicates where a surface belongs to two material batches. The detailed size includes all shape data. The Blender file stays on the authoring machine.

## Try it

Run `python3 V3/preview.py` from the repository root with the matching EML `v4` checkout beside it. Add `--compact` for the small mesh. The iOS Exercise Studio target stages the detailed mesh by default. Set `EXERCISE_GEOMETRY=compact` in the Xcode build settings for the small profile. The EML static builder selects this detailed mesh when given this checkout with `--model`. A standalone EML build uses EML's compact distribution.

Look at the profile in **Plank** to separate breathing from skeleton movement. Compare **Chest-Supported Dumbbell Row** with a standing exercise to see the front of the chest stay against the pad. In **Overhead Press**, follow the shoulder cap and the upper chest as the arm rises.

## Editing the surface

In Blender, select the anatomy mesh and open **Object Data Properties → Shape Keys**. The object and bone names retain the original rig identifiers. The eleven relative shapes are editable on the full mesh.

- **Rib expansion** raises the anterior chest and widens the lower ribs. **Supported ribs** redirects that movement laterally when the front of the chest rests on equipment. **Abdominal pressure** lets the abdominal wall move ahead of the ribs.
- **Elbow**, **Shoulder**, **Knee** and **Hip** have independent left and right shapes. They respond to the angle between the corresponding bones. Highlight colors remain independent of these changes.

The authoring pass relaxes displacements over adjacent surface vertices and couples the opposing layers near the armpit. The resulting shape keys store actual alternate vertex positions. Playback blends them before skeletal skinning, including their normal changes. The detailed Metal and WebGL players interpolate ten weights baked by EML. Older clips retain the time and joint-angle fallback.

## Motion and breathing

[Simulation and calibration](SIMULATION.md) describes how the current EML branch adds load-dependent shape changes and bracing to the base controls below. It also explains the optical motion corrections, camera timing and recipe-specific fallbacks.

The sibling EML checkout supplies the coordination and contact solvers. They run when a clip is compiled. The Metal and WebGL players interpolate the solved poses. The motion pass uses the existing bind pivots, so it also works with compact geometry.

The spine, clavicles and neck respond to limb motion in the torso's own coordinate frame. Timing offsets let free arms and hands follow through. An overhead press can change the plane of the elbow bend while the hands follow the bar. Supported poses keep smaller movements. If pose or speed diagnostics appear, the solver reduces secondary movement for the whole repetition.

For 27 matching stride and jump recipes the solver places the heels and balls of the feet, bends the toes on push-off and solves the knee positions. Seven cycling recipes use a continuous pedal path with stationary palm targets. These 34 recipes use a minimum 30 Hz preview grid. Editing the resolved recipe disables its specialized path. General coordination and authored contacts remain available to chained EML recipes.

A reduced-order simulation estimates shifts in foot pressure from a lumped center of mass and horizontal acceleration during supported standing movements. The pose solver then restores foot contacts and grip targets. Seated, prone and travelling exercises retain their support rules.

A respiratory oscillator follows changes in gravitational potential during a rep. The abdomen responds ahead of the ribs and adapts to hip flexion. Damped springs allow the surface to lag joint movement. Estimated hand loads and lever arms modulate the shoulder and elbow shapes. These are animation controls. The model has no internal diaphragm geometry, individualized mass measurements or measured muscle forces.

See [the video comparison](COMPARISON.md) for the six movements with measured timing corrections, the eight MoveKit preview checks and the local side-by-side reviewer.

## Exporting the detailed mesh

Preserve vertex order, material boundaries, the rig and key names. Reset sliders to zero before exporting. Use Blender 5.2.1 LTS and run these commands from the repository root.

```sh
BLENDER=/Applications/Blender.app/Contents/MacOS/Blender
"$BLENDER" -b --factory-startup --disable-autoexec V4/ExerciseHuman.blend \
  --python-exit-code 1 --python V3/Authoring/export.py -- V4/Resources
```

To regenerate from the original pinned art, use a fresh directory so hand edits are preserved.

```sh
WORK=$(mktemp -d)
python3 V3/Authoring/fetch_base.py "$WORK/art"
"$BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python V3/Authoring/build.py -- "$WORK/art" ../eml \
  "$WORK/ExerciseHuman.blend" "$WORK/Resources" --detailed
cp V4/Resources/ATTRIBUTION.md "$WORK/Resources/"
```

## Verification and format

With NumPy and SciPy installed, run `python3 V4/check_surface.py` to verify shape channels, material seams, winding and the fixed feet. Add `--stage /path/to/built/studio` to test the deformed surface against floor and equipment geometry in 15 exercises and check the soles and toes through the stride and jump sequences. Run `swift test --package-path Revision` on macOS to compare both bodies using the same five offscreen Metal scenes.

The manifest declares `correctiveFormat: 1`. The first 40 bytes per vertex retain the original layout, followed after the entire bind array by 48 bytes per vertex. Each of four slots contains a little-endian signed 16-bit XYZ displacement in micrometres, a signed 16-bit channel index, three signed bytes for normal changes in increments of 0.008, and one padding byte. A zero channel ends the list. The channel order is defined in [correctives.py](../V3/Authoring/correctives.py). Store the mesh, manifest, indices and [credits](Resources/ATTRIBUTION.md) together.
