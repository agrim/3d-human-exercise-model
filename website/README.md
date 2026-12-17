# V4 movement studio

[Open the interactive model](https://agrim.github.io/3d-human-exercise-model/) · [Try a MoveKit ID](https://agrim.github.io/3d-human-exercise-model/?movekit=357)

Build from the matching EML `v4` branch. The model site uses the detailed V4 shape keys with EML 1.1 demonstration clips. The standalone EML site keeps the compact body. It includes the [squat and curl](../V3/Examples/squat-and-curl.json) example, an exercise browser and a selector for each muscle region. Select **Show exercise roles** to restore phase-specific colors.

The EML [static builder](https://github.com/agrim/exercise-markup-language/tree/main/website) owns the shared player, compiler and MoveKit bridge. Run its model build with this checkout as the `--model` argument. It checks the rig, mesh and geometry credits byte for byte before export. Publish the generated directory to the gh-pages branch.

Exercise data by [MoveKit](https://movekit.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The site associates selected names, aliases and identifiers with independently authored movements. [V3 model credits](../Revision/Sources/ExerciseDummy/Resources/ATTRIBUTION.md)
