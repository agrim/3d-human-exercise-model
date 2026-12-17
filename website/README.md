# 3D Human Exercise Model studio

[Open the interactive model](https://agrim.github.io/3d-human-exercise-model/) · [Try a MoveKit ID](https://agrim.github.io/3d-human-exercise-model/?movekit=357)

The studio pairs the V3 geometry with EML 1.1 clips. It includes the [squat and curl](../V3/Examples/squat-and-curl.json) example, an exercise browser and a selector for each muscle region. Select **Show exercise roles** to restore phase-specific colors.

The EML [static builder](https://github.com/agrim/exercise-markup-language/tree/main/website) owns the shared player, compiler and MoveKit bridge. Run its model build with this checkout as the `--model` argument. It checks the rig, mesh and geometry credits byte for byte before export. Publish the generated directory to the gh-pages branch.

## Single-exercise player

[Try the player](https://agrim.github.io/3d-human-exercise-model/embed.html?movekit=298&slug=kettlebell-goblet-squat) or follow **Preview player and copy embed HTML** in the studio. The standalone page offers an HTML snippet with project and attribution links. The frame itself presents only the movement controls. Use at least 300 × 400 CSS pixels. The player needs WebGL 2 and the static model resources in the same directory.

In the [proposed MoveKit integration](https://github.com/movekit-dev/exercise-database/pull/1), the same exercise ID opens the player and its editable [Exercise Markup Language recipe](https://agrim.github.io/exercise-markup-language/?movekit=106&slug=dumbbell-goblet-squat). This example shows the end of the descent. The duration in the catalog refers to MoveKit’s own preview.

![Proposed database dialog with the dumbbell goblet squat and its EML recipe side by side](movekit-example.png)

Supply both `movekit` and `slug` once. The player checks the pair against the published crosswalk before loading the mesh or selected motion. Invalid pairs never substitute a different movement. Play runs one cycle. Select a phase to inspect its endpoint, use the time slider to scrub, or rotate using the camera presets or a drag.

For an optional integration, create the iframe only on a user action. Use `sandbox="allow-scripts"` and `referrerpolicy="no-referrer"`. A sandboxed player sends only `3d-hem:ready` or `3d-hem:unavailable` to the parent. Compare `event.source` to that iframe’s `contentWindow` since its origin is opaque. Keep an alternative available for a slow or blocked frame. The player has no parent commands and needs no credentials. To self-host the same sandbox, serve the public static modules and assets with CORS enabled for anonymous requests.

Run the [shared site checks](https://github.com/agrim/exercise-markup-language/tree/main/website) and, from the EML checkout with the same Playwright dependencies, run `node ../3d-human-exercise-model/website/check-embed.mjs http://127.0.0.1:8943/3d-human-exercise-model/`. The EML website’s `python website/serve.py out/pages` command serves the generated assets with the required CORS header.

Exercise data by [MoveKit](https://movekit.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The site associates selected names, aliases and identifiers with independently authored movements. [V3 model credits](../Revision/Sources/ExerciseDummy/Resources/ATTRIBUTION.md)
