# V5 movement studio

[Open the interactive model](https://agrim.github.io/3d-human-exercise-model/) · [Try a MoveKit ID](https://agrim.github.io/3d-human-exercise-model/?movekit=357)

Build from the matching EML `V5` branch. The local detailed site offers the [GNM-derived shapes](../V5/README.md) on all 716 Studio exercises and the [squat and curl example](../V3/Examples/squat-and-curl.json). The standalone EML site keeps the compact body. Select **Show exercise roles** to restore phase-specific colors. The public links above follow the deployed version.

EML's `website/build.py` owns the shared player, compiler and MoveKit bridge. Run its model build with this checkout as the `--model` argument. It checks the rig, mesh, shape archive and motion keys before export. Serve over HTTPS or loopback. The browser verifies the buffers and loads the alternate shapes on demand. See the matching EML `website/README.md` for local build and browser checks.

Exercise data by [MoveKit](https://movekit.com), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The site associates selected names, aliases and identifiers with independently authored movements. [Model credits](../V5/Resources/ATTRIBUTION.md)
