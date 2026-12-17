"""V4 editable bind-space shapes, baked once on the uncollapsed Blender surface."""
import numpy as np

# Stable indices in the Metal and WebGL readers. Left has positive bind X.
NAMES = ("Rib expansion", "Abdominal pressure",
         "Elbow.L", "Knee.L", "Shoulder.L", "Hip.L",
         "Elbow.R", "Knee.R", "Shoulder.R", "Hip.R", "Supported ribs")


def xyz(data, field):
    v = np.empty(len(data) * 3, dtype=np.float32)
    data.foreach_get(field, v)
    return v.reshape(-1, 3)[:, [0, 2, 1]] * [1, 1, -1]


def smooth(a, b, v):
    t = np.clip((v - a) / (b - a), 0, 1)
    return t*t*(3 - 2*t)


def create_keys(obj, cuts):
    mesh = obj.data
    mesh.update()
    p = xyz(mesh.vertices, "co")
    x, y, z = p.T
    # Restore pad clearance at the back of the thigh and between the scapulae.
    seat = smooth(.46, .54, y)*(1-smooth(.625, .76, y))*(1-smooth(.10, .15, abs(x)))
    spine = smooth(1.23, 1.292, y)*(1-smooth(1.33, 1.38, y))*(1-smooth(.033, .064, abs(x)))
    z += .004*seat*(1-smooth(-.05, -.01, z)) + .007*spine*(1-smooth(-.08, -.04, z))
    mesh.vertices.foreach_set("co", (p[:, [0, 2, 1]] * [1, -1, 1]).astype(np.float32).ravel())
    mesh.update()
    normal = xyz(mesh.vertices, "normal")
    corners, bary = (np.array(column) for column in zip(*cuts))
    n = len(x)
    edges = np.array([e.vertices[:] for e in mesh.edges])
    i, j = np.concatenate((edges, edges[:, ::-1])).T
    length = np.linalg.norm(p[i] - p[j], axis=1)
    # Relax a membrane over connected edges. Short contour cuts should
    # transmit displacement across the seam, even between different muscles.
    stiffness = .011 / np.maximum(.001, length)
    degree = np.bincount(i, stiffness, minlength=n)
    group = np.zeros((len(mesh.materials), n))
    for f in mesh.polygons:
        group[f.material_index, list(f.vertices)] += f.area
    group /= np.maximum(group.sum(0), 1e-14)

    def region(*names):
        return group[[mesh.materials.find(name) for name in names]].sum(0)

    obj.shape_key_add(name="Basis")
    def bake(name, load, fixed, iterations=32):
        # Solve (tether + graph Laplacian) u = load with zero-displacement
        # boundaries. Solve on welded skin before splitting material batches.
        tether = 0.85
        u = load.copy()
        u[fixed] = 0
        for _ in range(iterations):
            for axis in range(3):
                pull = np.bincount(i, stiffness*u[j, axis], minlength=n)
                u[:, axis] = (tether*load[:, axis] + pull) / (tether + degree)
            u[fixed] = 0
        if name.startswith(("Elbow.", "Shoulder.")):
            # The folded axillary surface can place opposing muscle fibres
            # less than a millimetre apart. Couple those layers in a local
            # trilinear cage so the packed deformation preserves orientation.
            influence = (smooth(.092, .132, abs(x))*(1-smooth(.162, .20, abs(x)))
                         * smooth(1.255, 1.305, y)*(1-smooth(1.365, 1.412, y)))
            ids = np.flatnonzero(influence > 0)
            grid = p[ids] / .016
            nodes = np.floor(grid).astype(int)[:, None, :] + np.indices((2, 2, 2)).reshape(3, -1).T
            weights = np.prod(1-abs(grid[:, None, :]-nodes), axis=2)
            _, index = np.unique(nodes.reshape(-1, 3), axis=0, return_inverse=True)
            total = np.bincount(index, weights.ravel())
            for axis in range(3):
                avg = np.bincount(index, (weights*u[ids, axis, None]).ravel()) / np.maximum(total, 1e-12)
                target = np.sum(weights*avg[index].reshape(weights.shape), axis=1)
                u[ids, axis] += influence[ids]*(target-u[ids, axis])
        # Each clipped muscle edge inherits the displacement of its parent
        # triangle. Solving thin contour slivers independently can invert them.
        u[-len(cuts):] = np.einsum("ij,ijk->ik", bary, u[corners])
        shape = obj.shape_key_add(name=name, from_mix=False)
        shape.value = 0.0
        coords = (p+u)[:, [0, 2, 1]] * [1, -1, 1]
        shape.data.foreach_set("co", coords.astype(np.float32).ravel())
        print(name, "peak displacement mm", round(np.linalg.norm(u, axis=1).max()*1000, 2))

    # Rib attachments on the posterior spine. Give the lower arcs greater
    # lateral travel and the upper arcs greater lift at the sternum.
    torso = region("pectorals", "upperPectorals", "serratusAnterior", "obliques",
                   "abdominals", "lats", "spinalErectors", "rhomboids")
    wall = smooth(-.075, .06, z) * (1-smooth(.138, .170, abs(x)))
    attachment = (y < .935) | (y > 1.455) | (abs(x) > .175) | (z < -.073)
    ribs = np.zeros_like(p)
    for level, lift, spread, advance in [
        (1.126, .003, .009, .005), (1.17, .005, .011, .009),
        (1.215, .007, .010, .013), (1.26, .009, .008, .015),
        (1.305, .010, .006, .014), (1.35, .008, .004, .011),
        (1.394, .004, .002, .005),
    ]:
        influence = np.exp(-.5*((y-level)/.028)**2) / 1.56
        ribs += influence[:, None] * np.column_stack((
            spread*x/.135, lift*(z+.07)/.20, advance*smooth(-.035, .105, z)))
    bake(NAMES[0], ribs * (wall*(.50+.50*torso))[:, None], attachment)
    lateral = np.zeros_like(ribs)
    lateral[:, 0] = 1.65*ribs[:, 0]
    lateral[:, 1] = .28*ribs[:, 1]
    bake("Supported ribs", lateral * (wall*torso)[:, None], attachment)
    # Distribute the abdominal load along the surface normals. The pelvis,
    # lumbar support and upper costal margin absorb the boundary tension.
    pressure = region("abdominals", "obliques", "serratusAnterior")
    pressure *= smooth(.955, 1.054, y) * (1-smooth(1.082, 1.206, y)) * wall
    bake(NAMES[1], normal * (.014*pressure)[:, None], attachment)

    for side, suffix in [(1, "L"), (-1, "R")]:
        other = side*x <= 0
        # Shorten the anterior belly towards its centre, transferring
        # thickness from the opposing extensor surface. Keep the wrists fixed.
        flex = region("biceps", "brachialis")
        ext = region("triceps")
        upper = smooth(1.126, 1.207, y)*(1-smooth(1.285, 1.37, y))
        arm = normal * ((.014*flex-.005*ext)*upper)[:, None]
        arm[:, 1] += (.14*flex-.055*ext)*upper*(1.26-y)
        bake("Elbow."+suffix, arm, other | (y<1.108) | (y>1.39) | (abs(x)<.11))

        # The lateral cap follows elevation, drawing the pectoral insertion
        # upwards and spreading the surface into the upper back.
        cap = region("anteriorDeltoids", "lateralDeltoids", "posteriorDeltoids")
        insertion = region("pectorals", "upperPectorals") * smooth(.025, .145, abs(x))
        blade = region("rotatorCuff", "upperTrapezius", "rhomboids", "lats") * smooth(1.18, 1.39, y)
        shoulder = normal * (.008*cap-.003*insertion+.003*blade)[:, None]
        shoulder[:, 1] += .009*cap + .015*insertion + .011*blade
        shoulder[:, 0] += side*(.006*insertion+.004*blade)
        bake("Shoulder."+suffix, shoulder, other | (y<1.145) | (y>1.49) | (abs(x)<.018))

        quad, ham = region("quadriceps"), region("hamstrings")
        mid = smooth(.455, .61, y) * (1-smooth(.675, .82, y))
        knee = normal * ((.009*ham*smooth(.59, .692, y)-.004*quad)*mid)[:, None]
        knee[:, 1] += (.08*ham-.05*quad)*mid*(.65-y)
        knee += normal*(.005*region("gastrocnemius", "soleus"))[:, None]
        bake("Knee."+suffix, knee, other | (y<.155) | (y>.84) | (abs(x)>.176))
        hip = normal * (.008*region("glutes", "hipAbductors")-.005*ham)[:, None]
        hip[:, 1] += .006*region("hipFlexors") - .005*region("glutes")
        # Keep the seated support patch under the ischium stationary.
        hip *= smooth(.806, .894, y)[:, None]
        bake("Hip."+suffix, hip, other | (y<.79) | (y>1.04) | (abs(x)>.17))
    mesh.update()


def pack_keys(obj, source_indices):
    keys = obj.data.shape_keys.key_blocks
    base = xyz(keys[0].data, "co")
    def normals(key):
        a = np.asarray(key.normals_vertex_get()).reshape(-1, 3)
        return a[:, [0, 2, 1]] * [1, 1, -1]

    rest = normals(keys[0])
    slots = np.zeros((len(base), len(NAMES), 8), dtype=np.int16)
    for channel, name in enumerate(NAMES):
        key = keys[name]
        delta = xyz(key.data, "co") - base
        if not np.isfinite(delta).all() or abs(delta).max() > .0254:
            raise ValueError(f"{name} exceeds the 25.4 mm component range")
        slots[:, channel, :3] = np.rint(delta * 1000000)
        slots[:, channel, 3] = channel+1
        slots[:, channel, 4:7] = np.clip(np.rint((normals(key)-rest)*125), -127, 127)
    active = (slots[:, :, :3] != 0).any(2) | (slots[:, :, 4:7] != 0).any(2)
    # In the armpit several falloffs overlap. Preserve positional influences
    # ahead of normal-only neighbours and bound the omitted displacement.
    slots[~active] = 0
    strength = np.linalg.norm(slots[:, :, :3], axis=2)
    priority = strength + .001*np.linalg.norm(slots[:, :, 4:7], axis=2)
    order = np.argsort(-priority, axis=1, kind="stable")
    loss = np.take_along_axis(strength, order[:, 4:], axis=1).sum(1).max()*.001
    if loss > .5:
        raise ValueError(f"Shape packing would lose {loss:.3f} mm")
    print(f"Maximum packed influence loss: {loss:.3f} mm")
    packed = np.take_along_axis(slots, order[:, :4, None], axis=1)
    # Keep micrometre precision for narrow contour triangles. WebGL can
    # consume each record directly as one SHORT4 and one BYTE4 attribute.
    out = np.empty((*packed.shape[:2], 12), dtype=np.int8)
    out[:, :, :8] = packed[:, :, :4].astype("<i2").view(np.int8)
    out[:, :, 8:] = packed[:, :, 4:]
    return out[source_indices].tobytes()
