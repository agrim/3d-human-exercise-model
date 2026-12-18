"""Offline, prescribed-motion inverse dynamics with the MyoSim full body.

Run from the model root. No MuJoCo dependencies are required on the phone.
Positions in metres, angles in radians, loads in N, moments in Nm.
"""

import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import mujoco as mj
import myo_sim
import numpy as np
from scipy.ndimage import gaussian_filter1d
from scipy.optimize import nnls
from scipy.spatial.transform import Rotation

# V4 is Y-up and faces +Z. MyoSim is Z-up and faces -Y.
C = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]])
SIDES = ("left", "right")
# Model segment endpoints, matched to V4 pivots. Fit directions to avoid
# imposing the dimensions of either body on the other.
SEGMENTS = [("pelvis", "neck", "femur_l", "chest_r", 0.62)]
for side in SIDES:
    suffix = "_" + side[0]
    for a, b, x, y, length in [
        ("UpperArm", "Forearm", "humerus", "ulna", 0.285),
        ("Forearm", "Hand", "ulna", "lunate", 0.25),
        ("Thigh", "Shin", "femur", "tibia", 0.412),
        ("Shin", "Foot", "tibia", "talus", 0.405),
        ("Foot", "Toe", "calcn", "toes", 0.15),
    ]:
        SEGMENTS.append((side + a, side + b, x + suffix, y + suffix, length))
# Surface channel order is the one used by dynamics.py.
CHANNELS = ["rect_abd", "lumbar"]
for side in SIDES:
    CHANNELS.extend(
        j + "_" + side[0]
        for j in ("elbow_flexion", "knee_angle", "shoulder_elv", "hip_flexion")
    )


def unit(v):
    return v / np.maximum(1e-8, np.linalg.norm(v, axis=-1, keepdims=True))


class Body:
    def __init__(self):
        m, d = myo_sim.load("myofullbody")
        self.m, self.d = m, d
        assert m.nu == m.na == 416 and np.all(
            m.actuator_gaintype == mj.mjtGain.mjGAIN_MUSCLE
        )
        # We prescribe accelerations. Support forces and reserve moments are
        # explicit below. Do not also count the engine's floor contact forces.
        m.opt.disableflags |= mj.mjtDisableBit.mjDSBL_CONTACT
        self.ix = {m.joint(i).name: int(m.jnt_qposadr[i]) for i in range(1, m.njnt)}
        self.dep = m.jnt_qposadr[m.eq_obj1id]
        self.src = m.jnt_qposadr[np.maximum(0, m.eq_obj2id)]
        self.poly = m.eq_data[:, :5].copy()
        self.poly[m.eq_obj2id < 0, 1:] = 0
        assert not set(self.dep).intersection(self.src)
        self.free = np.array(
            [
                self.ix[x]
                for x in ["flex_extension", "lat_bending", "axial_rotation"]
                + [
                    joint + "_" + s
                    for s in "lr"
                    for joint in (
                        "elv_angle",
                        "shoulder_elv",
                        "shoulder_rot",
                        "elbow_flexion",
                        "hip_flexion",
                        "hip_adduction",
                        "hip_rotation",
                        "knee_angle",
                        "ankle_angle",
                        "subtalar_angle",
                    )
                ]
            ]
        )
        self.P = np.eye(m.nv)[:, self.free - 1].copy()
        self.src_col = np.array(
            [list(self.free).index(i) if i in self.free else 0 for i in self.src]
        )
        self.bounds = m.jnt_range[m.dof_jntid[self.free - 1]].T
        self.bones = sorted({x for row in SEGMENTS for x in row[2:4]})
        self.ids = [m.body(name).id for name in self.bones]
        self.base, self.end = np.array(
            [[self.bones.index(k) for k in row[2:4]] for row in SEGMENTS]
        ).T
        self.other = self.bones.index("femur_r")
        self.lengths = np.array([r[4] for r in SEGMENTS])[:, None]
        self.jac = np.empty((len(self.ids), 3, m.nv))
        self.groups = [
            np.array(
                [i for i in range(m.nu) if m.actuator(i).name.startswith("rect_abd")]
            )
        ]
        self.moments = np.empty((m.nu, m.nv))
        self.joints = ["flex_extension"] + CHANNELS[2:]
        self.columns = [list(self.free).index(self.ix[k]) for k in self.joints]

    def couple(self):
        # Dependent scapular, lumbar and knee coordinates and their exact
        # velocity map. Virtual work gives the corresponding moment map P.T.
        q = self.d.qpos
        x = q[self.src]
        a, b, c, e, f = self.poly.T
        q[self.dep] = a + x * (b + x * (c + x * (e + x * f)))
        self.P[self.dep - 1, self.src_col] = b + x * (2 * c + x * (3 * e + x * 4 * f))

    def fit(self, frame, previous, rotation=0.0, tilt=0.0):
        m, d = self.m, self.d
        p = frame["positions"]
        pelvis = C @ Rotation.from_quat(frame["rotations"]["pelvis"]).as_matrix() @ C.T
        # EML sometimes bakes lumbar flexion into the root rotation. Register
        # the pelvis separately and let the original trunk and limb vectors
        # determine how much lumbar flexion the model has to recover.
        if tilt:
            pelvis = pelvis @ Rotation.from_euler("x", -tilt, degrees=True).as_matrix()
        d.qpos[:] = m.qpos0
        d.qpos[:3] = C @ p["pelvis"] + pelvis @ np.array([0.0, -0.06, 0.08])
        d.qpos[3:7] = Rotation.from_matrix(pelvis).as_quat(scalar_first=True)
        target = unit(
            np.array([np.subtract(p[b], p[a]) for a, b, *_ in SEGMENTS]) @ C.T
        )
        for i, s in enumerate("lr"):
            arm, fore, thigh, shin, _ = target[1 + 5 * i : 6 + 5 * i] @ pelvis
            sign = 1 if s == "l" else -1
            for key, value in [
                ("shoulder_elv", np.arccos(np.clip(-arm[2], -1, 1))),
                ("elv_angle", np.arctan2(-arm[1], max(0.05, sign * arm[0]))),
                ("elbow_flexion", np.arccos(np.clip(arm @ fore, -1, 1))),
                ("hip_flexion", np.arctan2(-thigh[1], -thigh[2])),
                ("knee_angle", np.arccos(np.clip(thigh @ shin, -1, 1))),
            ]:
                d.qpos[self.ix[key + "_" + s]] = value
        seed = np.clip(d.qpos[self.free], *self.bounds)
        x = seed if previous is None else previous[self.free]
        if previous is None and rotation:
            x = x.copy()
            x[[5, 15]] = rotation
        for _ in range(20 if previous is None else 6):
            d.qpos[self.free] = x
            self.couple()
            mj.mj_kinematics(m, d)
            mj.mj_comPos(m, d)
            pos = d.xpos[self.ids]
            delta = pos[self.end] - pos[self.base]
            delta[0] += 0.5 * (pos[self.base[0]] - pos[self.other])
            direction = unit(delta)
            residual = (target - direction) * self.lengths
            for i, k in enumerate(self.ids):
                mj.mj_jacBody(m, d, self.jac[i], None, k)
            J = (self.jac[self.end] - self.jac[self.base]) @ self.P
            J[0] += 0.5 * (self.jac[self.base[0]] - self.jac[self.other]) @ self.P
            J -= direction[:, :, None] * (direction[:, None, :] @ J)
            J *= (self.lengths / np.linalg.norm(delta, axis=1, keepdims=True))[
                :, :, None
            ]
            J = J.reshape(-1, len(x))
            H = J.T @ J + 0.003 * np.eye(len(x))
            g = J.T @ residual.ravel() + 0.0002 * (seed - x)
            step = np.linalg.solve(H, g)
            for _ in range(3):
                pinned = (
                    (x + step < self.bounds[0]) & (x <= self.bounds[0] + 1e-6)
                ) | ((x + step > self.bounds[1]) & (x >= self.bounds[1] - 1e-6))
                if not pinned.any():
                    break
                H[pinned, :] = 0
                H[pinned, pinned] = 1
                g[pinned] = 0
                step = np.linalg.solve(H, g)
            x = np.clip(x + np.clip(step, -0.35, 0.35), *self.bounds)
            if np.max(abs(step)) < 0.0001:
                break
        # Angular discrepancy of the fitted long bones, excluding foot axes.
        error = np.degrees(np.arccos(np.clip((target * direction).sum(axis=1), -1, 1)))
        return d.qpos.copy(), error[[1, 2, 3, 4, 6, 7, 8, 9]]

    def water(self, force, surface):
        """Segment buoyancy and quadratic drag relative to still water."""
        m, d = self.m, self.d
        ids = np.flatnonzero(m.body_mass > 0)
        mass = m.body_mass[ids]
        # Equivalent spheres approximate volume and wetted cross section.
        volume = mass / 985.0
        radius = np.cbrt(3 * volume / (4 * np.pi))
        h = np.clip(1 + (surface - d.xipos[ids, 2]) / radius, 0, 2)
        fraction = h * h * (3 - h) / 4
        velocity = np.zeros(6)
        for i, b in enumerate(ids):
            if fraction[i] <= 0:
                continue
            mj.mj_objectVelocity(m, d, mj.mjtObj.mjOBJ_BODY, b, velocity, 0)
            v = velocity[3:]
            drag = -0.5 * 1000 * 0.47 * np.pi * radius[i] ** 2 * np.linalg.norm(v) * v
            drag[2] += volume[i] * 1000 * 9.81
            mj.mj_applyFT(m, d, -fraction[i] * drag, np.zeros(3), d.xipos[b], b, force)

    def external(self, frame, gear, force, context):
        m, d = self.m, self.d
        # Assign weight to nearby hands. EML does not encode actual weights.
        for name, kg in gear:
            pos = np.array(frame["equipment"][name]["position"])
            hands = [
                s
                for s in SIDES
                if np.linalg.norm(pos - frame["positions"][s + "Hand"]) < 0.26
            ]
            if "barbell" in name or kg >= 12:
                hands = list(SIDES)
            for s in hands:
                b = m.body("lunate_" + s[0]).id
                mj.mj_applyFT(
                    m,
                    d,
                    [0, 0, kg * 9.81 / len(hands)],
                    np.zeros(3),
                    d.xpos[b],
                    b,
                    force,
                )
        # Nonnegative vertical reactions matching the floating base force and
        # pitch/roll moment. Keep the unbalanced wrench as a diagnostic.
        name, kinds, level, platforms = context
        contacts = []
        pos = frame["positions"]
        if "swim" in name:
            self.water(force, level)
            return
        # Resolve elevated supports before falling back to the ground.
        if "pedal" in kinds:
            contacts.extend(["calcn_l", "calcn_r"])
        if "parallel-bars" in kinds or "inverted-" in name:
            contacts.extend(["lunate_l", "lunate_r"])
        if "body-saw" in name:
            contacts.extend(["ulna_l", "ulna_r"])
        for label, offset in platforms:
            socket = frame["equipment"][label]["sockets"]["support"]
            for side in SIDES:
                ball = frame["landmarks"][side + "Ball"]
                if (
                    abs(ball[1] - socket[1] - offset) < 0.018
                    and abs(ball[2] - socket[2]) < 0.25
                    and abs(ball[0] - socket[0]) < 0.45
                ):
                    contacts.append("toes_" + side[0])
        if (
            "foam-roll" in kinds
            and "thoracic-extension" in name
            and pos["chest"][1] < 0.22
        ):
            contacts.append("torso")
        if "kettlebell-push-up" in name:
            for side in SIDES:
                palm = frame["landmarks"][side + "Palm"]
                if palm[1] < 0.14 and any(
                    np.linalg.norm(np.subtract(palm, item["position"])) < 0.18
                    for item in frame["equipment"].values()
                ):
                    contacts.append("lunate_" + side[0])
        if (
            "suspension-hamstring" in name
            or "suspension-hip" in name
            or "stability-ball-leg-curl" in name
        ):
            contacts.extend(["torso", "calcn_l", "calcn_r"])
        if "open-book" in name or "clamshell" in name:
            contacts.extend(["torso", "pelvis"])
        if "frog-rock" in name:
            contacts.extend(["tibia_l", "tibia_r", "lunate_l", "lunate_r"])
        if (
            "push-up" in name and "plyometric" not in name and "jump" not in name
        ) or "renegade-row" in name:
            for side in SIDES:
                if pos[side + "Hand"][1] < pos[side + "UpperArm"][1] - 0.12:
                    contacts.append("lunate_" + side[0])
        if pos["pelvis"][1] < 0.17:
            contacts.append("pelvis")
        if pos["chest"][1] < 0.16:
            contacts.append("torso")
        if "pedal-cycle" in kinds:
            contacts.extend(["calcn_l", "calcn_r", "lunate_l", "lunate_r"])
            if name not in ("mk-cycling-sprint", "mk-hill-climb-repeats"):
                contacts.append("pelvis")
        if any(
            k in name
            for k in (
                "pull-up",
                "chin-up",
                "hang",
                "toes-to-bar",
                "parallel-bar",
                "parralel-bar",
                "dip-bar",
                "muscle-up",
            )
        ):
            contacts.extend(["lunate_l", "lunate_r"])
        if any(
            k in name
            for k in (
                "rowing-machine",
                "rowing-sprint",
                "rowing-intervals",
                "leg-press",
            )
        ):
            contacts.append("pelvis")
        if (
            "prone-support" in kinds
            or "back-extension" in name
            or "roman-chair" in name
        ):
            contacts.append("pelvis")
        if (
            any("bench" in k for k in kinds)
            and abs(pos["chest"][1] - pos["pelvis"][1]) < 0.21
        ):
            contacts.extend(["torso", "pelvis"])
        for s in SIDES:
            if pos[s + "Shin"][1] < 0.105:
                contacts.append("tibia_" + s[0])
            for bone, point in [
                ("calcn", s + "Heel"),
                ("toes", s + "Ball"),
                ("lunate", s + "Palm"),
            ]:
                if frame["landmarks"][point][1] < (
                    0.035 if bone == "lunate" else level + 0.035
                ):
                    contacts.append(bone + "_" + s[0])
        for item in frame.get("supports", []):
            body = item["body"]
            if body in ("pelvis", "chest", "spine", "head"):
                contacts.append({"chest": "torso", "spine": "torso"}.get(body, body))
            elif body.endswith(("Forearm", "Shin", "Thigh")):
                prefix = {"Forearm": "ulna", "Shin": "tibia", "Thigh": "femur"}
                for s in SIDES:
                    if body.startswith((s, "both")):
                        contacts.append(
                            next(v for k, v in prefix.items() if body.endswith(k))
                            + "_"
                            + s[0]
                        )
        if contacts:
            columns = []
            for body in sorted(set(contacts)):
                b = m.body(body).id
                v = np.zeros(m.nv)
                mj.mj_applyFT(m, d, [0.0, 0.0, 1.0], np.zeros(3), d.xpos[b], b, v)
                columns.append(v)
            A = np.array(columns).T
            w, _ = nnls(
                np.vstack([A[:6], 0.025 * np.eye(len(columns))]),
                np.r_[force[:6], np.zeros(len(columns))],
            )
            force -= A @ w

    def solve(self, q, v, acc, frame, gear, context):
        m, d = self.m, self.d
        d.qpos[:] = q
        self.couple()
        d.qvel[:] = v
        d.act[:] = 0
        mj.mj_forward(m, d)
        d.qacc[:] = acc
        force = np.zeros(m.nv)
        mj.mj_rne(m, d, 1, force)
        force -= d.qfrc_passive
        self.external(frame, gear, force, context)
        passive = d.actuator_force.copy()
        d.act[:] = 1
        mj.mj_fwdActuation(m, d)
        strength = d.actuator_force - passive
        mj.mju_sparse2dense(
            self.moments,
            d.actuator_moment,
            d.moment_rownnz,
            d.moment_rowadr,
            d.moment_colind,
        )
        R = self.moments @ self.P
        torque = force @ self.P - passive @ R
        A = (R * strength[:, None]).T
        # Box-constrained regularized recruitment. Column scaling avoids
        # allowing strong lumbar extensors to swamp small shoulder moments.
        norm = np.sqrt(np.sum(A * A, axis=1) + 16)
        B = A / norm[:, None]
        y = torque / norm
        a = np.zeros(m.nu)
        z = a
        step = 0.97 / (np.max(np.abs(B @ B.T).sum(axis=1)) + 0.018)
        for j in range(32):
            nxt = np.clip(z + step * ((y - B @ z) @ B - 0.018 * z), 0, 1)
            z = nxt + (j / (j + 3)) * (nxt - a)
            a = nxt
        weights = np.abs(A[self.columns])
        weights /= np.maximum(1e-6, weights.sum(axis=1, keepdims=True))
        return a, weights, A, torque, np.linalg.norm(force[:3])


def velocity(m, q, dt):
    v = np.zeros((len(q), m.nv))
    for i in range(len(q) - 1):
        mj.mj_differentiatePos(m, v[i], dt, q[i], q[i + 1])
    v[-1] = v[-2]
    v[1:-1] = (v[1:-1] + v[:-2]) / 2
    return v


def input_clip(path):
    # The baseline contains the previous response. Regenerate only the
    # catalog entries whose display setup has changed. Their new document
    # hashes have no baked tracks, avoiding feedback from the current bake.
    from eml import Program, load
    from eml.alignment import POSES, aligned

    if path.stem in POSES:
        source = Program(load(path.parent.parent / "recipes" / path.name))
        display = aligned(source)
        if source is display:
            raise ValueError(f"Changed alignment input {path.stem}")
        return display.demonstration(16)
    return json.loads(path.read_bytes())


def process(path, body):
    clip = input_clip(path)
    frames = clip["frames"]
    period = clip["duration"]
    times = np.array([f["time"] for f in frames])
    loop = clip["repeat"]["mode"] != "once"
    masses = {
        "barbell": 16,
        "ez-bar": 10,
        "dumbbell": 5,
        "kettlebell": 8,
        "medicine-ball": 3,
        "weight-plate": 5,
    }
    gear = [
        (item["id"], masses[item["kind"]])
        for item in clip["equipment"]
        if item["kind"] in masses
    ]
    kinds = {item["kind"] for item in clip["equipment"]}
    level = min(
        f["landmarks"][s + k][1]
        for s in SIDES
        for k in ("Ball", "Heel")
        for f in frames
    )
    # The balance block socket is at its base, 5 cm below the top.
    platforms = [
        (item["id"], 0.05 if item["kind"] == "balance-block" else 0.0)
        for item in clip["equipment"]
        if item["kind"] in ("step", "raised-step", "balance-block", "high-step")
        and "support" in frames[0]["equipment"][item["id"]]["sockets"]
    ]
    context = clip["id"], kinds, level if 0 < level < 0.125 else 0.0, platforms
    if "swim" in clip["id"]:
        # Fixed waterline. The limbs leave and re-enter the water.
        surface = np.median([f["positions"]["pelvis"][1] for f in frames]) + 0.125
        context = clip["id"], kinds, surface, platforms
    poses, errors = [], []
    for f in frames:
        q, e = body.fit(f, poses[-1] if poses else None)
        poses.append(q)
        errors.append(e)
    # An extended arm can make humeral rotation ambiguous. Retry the
    # entire sequence from the worst frame in both directions. Avoid
    # switching between local minima independently at each frame.
    if np.percentile(errors, 95) > 15:
        pivot = int(np.argmax(np.mean(errors, axis=1)))
        for rotation in (0.0, -1.5, 1.9):
            retry = [None] * len(frames)
            residuals = [None] * len(frames)
            retry[pivot], residuals[pivot] = body.fit(frames[pivot], None, rotation)
            for step in (-1, 1):
                for i in range(pivot + step, len(frames) if step > 0 else -1, step):
                    retry[i], residuals[i] = body.fit(frames[i], retry[i - step])
            if np.percentile(residuals, 95) < np.percentile(errors, 95):
                poses, errors = retry, residuals
    # For deep hip flexion fit a single pelvis registration for the take.
    # Evaluate unchanged target vectors and limits, while fitting the trunk direction.
    tilt = 0
    if (
        np.percentile(errors, 95) > 15
        and np.percentile(np.array(errors)[:, [2, 6]], 95) > 15
    ):
        for angle in (12, 24, 36):
            retry, residuals = [], []
            for frame in frames:
                q, e = body.fit(frame, retry[-1] if retry else None, tilt=angle)
                retry.append(q)
                residuals.append(e)
            if np.percentile(residuals, 95) < np.percentile(errors, 95):
                poses, errors, tilt = retry, residuals, angle
            if np.percentile(errors, 95) < 12:
                break
    # Uniform samples for physical derivatives, independent of the authored
    # phase boundaries. Differentiate quaternions on SO(3).
    n = max(16, round(period * 16))
    grid = np.linspace(0, period, n + 1)
    dt = period / n
    poses = np.array(poses)
    for i in range(1, len(poses)):
        if poses[i, 3:7] @ poses[i - 1, 3:7] < 0:
            poses[i, 3:7] *= -1
    q = np.array([np.interp(grid, times, x) for x in poses.T]).T
    q[:, 3:7] = unit(q[:, 3:7])
    v = gaussian_filter1d(
        velocity(body.m, q, dt), 0.95, axis=0, mode="wrap" if loop else "nearest"
    )
    acc = np.gradient(v, dt, axis=0)
    results = [
        body.solve(x, y, z, frames[np.argmin(abs(times - t))], gear, context)
        for t, x, y, z in zip(grid, q, v, acc)
    ]
    commands, weights, A, torques, root = map(np.array, zip(*results))
    # Integrate MuJoCo's muscle activation / deactivation law with the
    # actuator-specific time constants. Repeat the lead-in for cyclic motion.
    on, off = body.m.actuator_dynprm[:, :2].T
    steps = int(np.ceil(dt / 0.002))
    state = commands[0].copy()
    active = []
    for i in range(-n if loop else 0, n + 1):
        target = commands[i % n if loop else i]
        for _ in range(steps):
            k = 0.5 + 1.5 * state
            tau = np.where(target > state, on * k, off / k)
            state += (target - state) * (1 - np.exp(-dt / steps / tau))
        active.append(state.copy())
    active = np.array(active[-n - 1 :])
    reserve = torques - (A @ active[:, :, None])[:, :, 0]
    response = np.sqrt((weights @ (active**2)[:, :, None])[:, :, 0])
    abs_load = active[:, body.groups[0]].mean(axis=1)
    signals = gaussian_filter1d(
        np.column_stack([abs_load, response]),
        1.05,
        axis=0,
        mode="wrap" if loop else "nearest",
    )
    if loop:
        signals[-1] = signals[0]
    assert np.all(np.isfinite(signals)) and np.isfinite(reserve).all()
    metrics = {
        "meanAngle": float(np.mean(errors)),
        "p95Angle": float(np.percentile(errors, 95)),
        "rmsReserve": float(np.mean(reserve**2) ** 0.5),
        "rmsDemand": float(np.mean(torques**2) ** 0.5),
        "rootForce": float(np.mean(root)),
        "peak": float(signals.max()),
    }
    if tilt:
        metrics["pelvisRegistrationDegrees"] = tilt
    return (
        signals,
        metrics,
        {
            "qpos": q,
            "time": grid,
            "activations": active,
            "excitation": commands,
            "reserve": reserve,
            "demand": torques,
            "baseResidual": root,
            "angles": np.array(errors),
        },
    )


def worker(path):
    global body
    if body is None:
        body = Body()
    signals, metrics, detail = process(path, body)
    np.savez_compressed(output / (path.stem + ".npz"), signals=signals, **detail)
    return path.stem, {k: round(v, 4) for k, v in metrics.items()}


def init(directory):
    global output, body
    output, body = directory, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--ids", nargs="+")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    clips = sorted((args.stage / "clips").glob("*.json"))
    clips = [
        p
        for p in clips
        if p.stem != "squat-and-curl" and (not args.ids or p.stem in args.ids)
    ]
    if not clips:
        parser.error("No clips selected")
    with ProcessPoolExecutor(
        args.workers, initializer=init, initargs=(args.output,)
    ) as pool:
        for name, metrics in pool.map(worker, clips):
            print(name, metrics, flush=True)
            (args.output / (name + ".json")).write_text(json.dumps(metrics))


if __name__ == "__main__":
    main()
