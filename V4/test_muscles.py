"""Checks for the optional V4 authoring environment, with sibling EML on PYTHONPATH."""

import json
from pathlib import Path
from unittest import TestCase

import numpy as np
from bake import encode, reject
from eml.baked import MUSCLES, OPTICAL
from eml.video_timing import TIMING
from muscles import Body
from score_video import GRID, compare

HERE = Path(__file__).parent


class AuthoringTests(TestCase):
    def test_bake_and_calibrations_match_catalog(self):
        catalog = json.loads((HERE / "simulation.json").read_text())["exercises"]
        self.assertEqual(len(catalog), 716)
        self.assertEqual(len({row["fingerprint"] for row in catalog.values()}), 716)
        for name, row in catalog.items():
            self.assertEqual(row["excluded"], reject(row), name)
            self.assertEqual(row["fingerprint"] in MUSCLES, not row["excluded"], name)
            self.assertEqual(row["fingerprint"] in OPTICAL, bool(row["optical"]), name)
        self.assertEqual(len(MUSCLES), 716)
        for raw in MUSCLES.values():
            self.assertEqual(len(bytes.fromhex(raw)), 250)
        timing = json.loads((HERE / "timing.json").read_text())
        videos = json.loads((HERE / "video_comparison.json").read_text())["videos"]
        self.assertEqual(len(timing), len(TIMING))
        for name, row in timing.items():
            vid, coeff = TIMING[catalog[name]["fingerprint"]]
            self.assertEqual(row["videoId"], vid)
            self.assertEqual(videos[vid]["recipe"], name)
            self.assertEqual(row["trainingCycles"] + 1, videos[vid]["cycles"])
            self.assertGreaterEqual(row["trainingCycles"], 2)
            self.assertLess(np.pi * (2 * abs(coeff[0]) + max(map(abs, coeff[1:]))), 1.0)

    def test_camera_profiles_are_individual_and_checked(self):
        from eml.reference_timing import CORRECTIONS
        from reference_data import review_data

        rows, fits = review_data()
        catalog = json.loads((HERE / "simulation.json").read_text())["exercises"]
        data = json.loads((HERE / "camera_scores.json").read_text())["fits"]
        self.assertEqual(len(data), len(CORRECTIONS))
        self.assertFalse(CORRECTIONS.keys() & TIMING.keys())
        for k, entry in data.items():
            i, coeff = CORRECTIONS[catalog[k]["fingerprint"]]
            self.assertEqual(fits[k], i)
            self.assertEqual(rows[i]["recipe"], k)
            self.assertFalse(rows[i]["rangeFlag"])
            self.assertGreaterEqual(entry["trainingCycles"], 1)
            self.assertLess(entry["finalAfter"], entry["finalBefore"])
            self.assertLess(rows[i]["normalizedError"], rows[i]["before"])
            self.assertLess(np.pi * (2 * abs(coeff[0]) + max(map(abs, coeff[1:]))), 1)
        for row in rows.values():
            if "before" in row:
                self.assertLessEqual(row["normalizedError"] - row["before"], 0.005001)

    def test_filmed_loop_profiles_and_video_coverage(self):
        from eml.loop_timing import LOOPS
        from reference_data import loop_data, review_data, watch_data

        catalog = json.loads((HERE / "simulation.json").read_text())["exercises"]
        original, timing = review_data(include_loops=False)
        ranges = json.loads((HERE / "ranges.json").read_text())
        missing = {
            k
            for k, r in catalog.items()
            if not (r["optical"] or r["videoTiming"] or k in timing or k in ranges)
        }
        links = watch_data()
        self.assertEqual(missing, links.keys())
        self.assertEqual(len({v["id"] for v in links.values()}), 626)
        matched = set()
        for i, row in loop_data().items():
            key = row["recipe"]
            self.assertIn(key, missing)
            if "after" not in row:
                self.assertTrue(row["reason"])
                continue
            tag = catalog[key]["fingerprint"]
            self.assertFalse(row.get("variant"))
            self.assertEqual(i, LOOPS[tag][0])
            self.assertLess(row["after"], row["before"])
            self.assertLess(row["checkAfter"], row["checkBefore"])
            for j, prior in original.items():
                if prior["recipe"] != key or prior.get("rangeFlag") is not False:
                    continue
                self.assertLessEqual(
                    row["otherViews"][j]["normalizedError"],
                    prior["normalizedError"] + 0.005,
                )
            matched.add(tag)
        self.assertEqual(matched, LOOPS.keys())
        self.assertEqual(len(matched), 60)

    def test_range_changes_match_corrected_poses_and_camera_sides(self):
        from eml.alignment import POSES
        from reference_data import review_data

        rows, _ = review_data()
        catalog = json.loads((HERE / "simulation.json").read_text())["exercises"]
        ranges = json.loads((HERE / "ranges.json").read_text())
        for k, entry in ranges.items():
            row = rows[entry["reference"]]
            self.assertEqual(POSES[k], catalog[k]["fingerprint"])
            self.assertEqual(
                (k, entry["side"], entry["angle"]),
                (row["recipe"], row["side"], row["angle"]),
            )
            self.assertEqual(entry["after"], row["modelRange"])
            self.assertEqual(entry["video"], row["videoRange"])
            self.assertLess(
                abs(entry["after"] - entry["video"]),
                abs(entry["before"] - entry["video"]),
            )

    def test_buoyancy_and_drag_use_immersion_and_velocity(self):
        import mujoco as mj

        body = Body()
        m, d = body.m, body.d
        mj.mj_forward(m, d)
        force = np.zeros(m.nv)
        body.water(force, -10)
        self.assertFalse(np.any(force))
        body.water(force, 10)
        self.assertAlmostEqual(
            force[2], -9.81 * m.body_mass.sum() * 1000 / 985, places=6
        )
        d.qvel[0] = 0.5
        mj.mj_forward(m, d)
        moving = np.zeros(m.nv)
        body.water(moving, 10)
        self.assertGreater(moving[0], 0)
        self.assertAlmostEqual(moving[2], force[2], places=6)

    def test_moment_projection_matches_coordinate_derivative(self):
        body = Body()
        q = body.d.qpos
        q[body.free] = body.bounds.mean(axis=0)
        body.couple()
        initial = q.copy()
        direction = np.linspace(-0.3, 0.4, len(body.free))
        jacobian = body.P.copy()
        q[body.free] += direction * 1e-6
        body.couple()
        np.testing.assert_allclose(
            (q[7:] - initial[7:]) * 1e6, (jacobian @ direction)[6:], atol=1.0e-5
        )

    def test_invalid_signals_are_rejected(self):
        for value in (np.nan, np.inf, -0.01, 1.01):
            with self.assertRaises(ValueError):
                encode(np.full((3, 10), value))

    def test_obscured_tracking_and_time_alignment(self):
        t = np.arange(401) / 50.0
        angle = 1.1 + 0.8 * np.cos(np.pi * t)
        p = np.zeros((len(t), 33, 4))
        p[:, 11, 0] = 1
        p[:, 15, 0] = np.cos(angle)
        p[:, 15, 1] = np.sin(angle)
        clip = {
            "duration": 2.0,
            "frames": [
                {
                    "time": float(x),
                    "positions": {
                        side + joint: p[i, j, :3]
                        for side in ("left", "right")
                        for j, joint in (
                            (11, "UpperArm"),
                            (13, "Forearm"),
                            (15, "Hand"),
                        )
                    },
                }
                for i, x in enumerate(t[:101])
            ],
        }
        track = {"t": t, "p": p}
        self.assertIn("reason", compare(clip, track, "elbow"))
        p[:, [11, 13, 15], 3] = 1
        result = compare(clip, track, "elbow")
        self.assertEqual(result["side"], "left")
        self.assertLess(result["normalizedError"], 1 / len(GRID))
        self.assertEqual(result["videoSeconds"], 2)

    def test_endpoint_reps_require_continuous_tracking(self):
        from fit_capture import cycles

        t = np.arange(41) / 12
        v = 115 + 40 * np.cos(2 * np.pi * t / t[-1])
        visible = np.ones(len(t))
        reps = list(cycles(t, v, visible, 80))
        self.assertEqual(len(reps), 1)
        self.assertEqual(np.shape(reps[0][-1]), (3, 64))
        self.assertFalse(list(cycles(t, v, visible, 24)))
        visible[17:22] = 0
        self.assertFalse(list(cycles(t, v, visible, 80)))
        self.assertFalse(
            list(cycles(t, np.linspace(75, 155, len(t)), np.ones(len(t)), 80))
        )

    def test_capture_corrections_improve_playback_without_spikes(self):
        from eml.capture_timing import CAPTURE
        from reference_data import capture_data, tracked_videos

        sources = json.loads((HERE / "captures.json").read_text())
        catalog = json.loads((HERE / "simulation.json").read_text())["exercises"]
        fitted = set()
        multi = set()
        for k, row in capture_data().items():
            tag = catalog[k]["fingerprint"]
            self.assertEqual(tag, row["fingerprint"])
            if "after" not in row:
                self.assertNotIn(tag, CAPTURE)
                continue
            self.assertEqual(CAPTURE[tag], (k, row["coeff"]))
            self.assertEqual(row["before"].keys(), row["after"].keys())
            for i in row["before"]:
                ref = sources[i]
                self.assertEqual(ref["recipe"], k)
                self.assertFalse(ref.get("exclude"))
                for rep in ref["reps"]:
                    curves = np.asarray(rep["curves"])
                    self.assertEqual(curves.shape, (3, 64))
                    self.assertTrue(np.all((curves >= 0) & (curves <= 1)))
                for metric in ("mean", "check"):
                    self.assertLessEqual(
                        row["after"][i][metric], row["before"][i][metric]
                    )
            for metric in ("mean", "check"):
                gain = np.mean(
                    [
                        row["before"][i][metric] - row["after"][i][metric]
                        for i in row["before"]
                    ]
                )
                self.assertGreaterEqual(gain, 0.002499)
            self.assertTrue(np.all(np.array(row["motionRatio"]) <= [1.15, 1.09, 1.12]))
            fitted.add(tag)
            if len(row["after"]) > 1:
                multi.add(k)
        self.assertEqual(fitted, CAPTURE.keys())
        self.assertIn("band-row", multi)
        self.assertGreater(len(multi), 1)
        self.assertEqual(len(tracked_videos()["band-row"]), 2)
