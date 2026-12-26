# V5 body shapes

In Exercise Studio open **Inspect → Body shape**. In Simple Trainer open **About → Body shape**. Pause on a squat or a supported row and change the silhouette without moving the camera or advancing the repetition. Both apps remember the choice locally. The detailed web player has the same three options while the page is open.

**Standard** is the original [V4 detailed mesh](../V4/README.md). **Narrow** and **Broad** apply coefficients of −1.5 and +1.5 to one transferred component of [Google GNM Body v4.0](https://github.com/google/GNM/blob/main/gnm/shape/README_BODY.md). They illustrate variation in build. They do not estimate body composition, strength, measurements or the effect of a different build on movement.

## What travels with the player

The existing detailed model keeps its topology, 51 joint pivots, wrist correction, hand bindings, muscle groups and eleven corrective channels. Its V4 identifier still describes that base. The optional V5 layer consists of [an index](Resources/surface.json), a 6,726,243-byte binary, [credits](Resources/ATTRIBUTION.md) and the [upstream license](Resources/GNM-LICENSE.txt). The full Google model and the simulation tools stay on the authoring machine.

1. [The transfer](transfer.py) checks the source hashes, matches ten limb segments and registers 64 donor controls to the EML pose. It projects `body_000` symmetrically onto the existing mesh. The resulting field moves up to 21,639 of the 67,803 vertices. Material seams share 16,996 slots. The hands, feet and wrist twist vertices stay fixed.
2. [The catalog compiler](catalog.py) resolves each distinct source and compiles the native and web preview grids, including the higher sampling rate for scheduled contacts. EML adds a `surfaceKey` to an opted-in display clip. It includes the resolved document, rig, used equipment and a quantized signature of the sampled motion and dynamics. A shared exercise ID alone cannot select a mask.
3. [The contact sweep](contacts.py) evaluates the skinned surface with V4 breathing and muscle motion against the floor and bounding boxes for the rendered equipment. It includes every sample and the midpoint between adjacent samples on both grids. Each slot keeps the minimum clearance across its copies and the entire motion. A 12 mm protected band and a gradual fade limit the displacement. The same mask applies throughout playback, avoiding changes in body shape during a repetition.
4. [The bake](bake.py) widens the fade as needed to preserve face orientation. [The kernel](sweep.cpp) checks the signed area across the coefficient range at rest, at each corrective extreme and with all correctives applied. It also checks the two endpoints at float precision. The smallest measured area ratio was 0.183455. These are sampled geometry checks. They cannot rule out all self-intersections or contacts between samples.
5. [Metal](../Revision/Sources/ExerciseDummy/BodySurface.swift) and EML's WebGL viewer restore the original bind surface before changing shape. They decode one zlib-compressed mask, apply offsets in micrometers and update normals across seams. The lit and shadow passes use the same mesh. Unknown keys, edited motions without a match, legacy recipes and the compact model use Standard. The browser requests the binary on demand.

## Coverage

[Per-recipe results](coverage.json) contain the source fingerprint, products, grid sizes, mask, retained displacement, clearance bound and minimum orientation ratio. The 716 Studio recipes and 727 Trainer recipes share 684 exact documents. Another 32 IDs have distinct versions and 11 additional recipes belong to Trainer. Including the squat-and-curl example gives 760 distinct documents, 1,486 motion keys and 686 unique masks.

| Catalog | Native poses | Additional midpoints | Shapes | Offline muscle profiles |
| --- | ---: | ---: | ---: | ---: |
| Simple Trainer | 31,795 | 31,068 | 3 per exercise | 726 of 727 |
| Exercise Studio | 31,194 | 30,478 | 3 per exercise | 716 of 716 |
| Squat and curl example | 61 | 60 | 3 | General V4 response |

The [supplemental MyoSim run](trainer_simulation.json) uses the V4 [acceptance checks](../V4/bake.py) on the 43 Trainer-specific variants. Two supine leg curls include upper-back support. The Spiderman stretch uses one pelvis registration throughout the take. The figure-four heels-elevated dumbbell hip thrust exceeds the 15° pose threshold at the 95th percentile (53.90°). It retains the general V4 muscle response and its own validated shape mask. All of these calculations are for display only.

## Reproduce locally

Use the three matching V5 checkouts with Git LFS objects present. Ordinary builds use the committed resources. For an offline rebuild, use Python 3.12 with NumPy, SciPy, jsonschema, MuJoCo and myo-sim at the versions in [the authoring requirements](../V4/requirements-authoring.txt), plus a C++17 compiler. Use the [v4.0 Body archive](https://huggingface.co/google/gnm-v4/blob/main/v4_0/gnm_body.npz) with SHA-256 `262c7a3ff1a3b28926b3b251324a58c465eace7a8d1950c9da28f41db3556353`. The transfer verifies it before loading.

Run from the model root. Set the paths below to the local checkouts and the downloaded archive. All generated intermediates go into a new directory. Run with Python assertions enabled.

```sh
set -e
MODEL="$PWD"
EML="$(cd ../eml && pwd)"
TRAINER="$(cd ../../apps/simplifit && pwd)"
BODY=/path/to/gnm_body.npz
WORK="$(mktemp -d)"

(cd "$WORK" && python "$MODEL/V5/trainer_muscles.py" --eml "$EML" --trainer "$TRAINER" \
  --out trainer_profiles.py --report trainer_simulation.json)
cmp "$WORK/trainer_profiles.py" "$EML/eml/trainer_profiles.py"
cmp "$WORK/trainer_simulation.json" V5/trainer_simulation.json
python V5/transfer.py "$BODY" --out "$WORK/mode.i16"
python V5/catalog.py --eml "$EML" --trainer "$TRAINER" --out "$WORK"
python V5/bake.py "$WORK" --out "$WORK/Resources" --report "$WORK/coverage.json"
cmp "$WORK/Resources/surface.bin" V5/Resources/surface.bin
cmp "$WORK/Resources/surface.json" V5/Resources/surface.json
cmp "$WORK/coverage.json" V5/coverage.json
python "$TRAINER/Scripts/validate-movekit.py" --stage "$WORK/trainer"
python V5/verify.py "$WORK" --stage "$WORK/trainer" --contacts
```

[The independent decoder](verify.py) reads the committed files, checks seams and locked vertices, checks every compiled key and runs the V4 full support checks on 15 bench and floor exercises for each shape. Replace the stage path with a built detailed website to check its exported clips. For interactive playback and rendering, use the Studio integration tests, Trainer's `ExerciseAnatomyRenderingTests/testEveryBuiltInRendersFromItsBundledRecipe` and the matching EML checkout's `website/render-check.mjs`.
