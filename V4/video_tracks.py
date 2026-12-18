"""Local pose measurements from wger and public-domain DVIDS videos. No video is shipped."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import urlopen

import numpy as np
from reference_data import recordings


def track(model, path):
    import cv2
    import mediapipe as mp

    vision = mp.tasks.vision
    options = vision.PoseLandmarkerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
        running_mode=vision.RunningMode.VIDEO,
        num_poses=1,
    )
    movie = cv2.VideoCapture(str(path))
    rate = movie.get(cv2.CAP_PROP_FPS)
    stride = max(1, round(rate / 12))
    index = 0
    samples, times = [], []
    with vision.PoseLandmarker.create_from_options(options) as tracker:
        while movie.grab():
            if index % stride == 0:
                ok, pixels = movie.retrieve()
                if not ok:
                    break
                scale = min(1.0, 768 / max(pixels.shape[:2]))
                pixels = cv2.resize(pixels, None, fx=scale, fy=scale)
                image = mp.Image(
                    image_format=mp.ImageFormat.SRGB,
                    data=cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB),
                )
                detection = tracker.detect_for_video(image, round(1000 * index / rate))
                times.append(index / rate)
                points = np.full((33, 4), np.nan)
                if detection.pose_world_landmarks:
                    points = [
                        [p.x, p.y, p.z, p.visibility]
                        for p in detection.pose_world_landmarks[0]
                    ]
                samples.append(points)
            index += 1
    movie.release()
    return np.array(times), np.array(samples)


def references():
    return json.loads(Path(__file__).with_name("video_comparison.json").read_text())[
        "videos"
    ]


def extract(folder, fetch=False, extended=False):
    cache = folder / "skeletons"
    cache.mkdir(parents=True, exist_ok=True)
    (folder / "videos").mkdir(exist_ok=True)
    rows = recordings() if extended else references()
    for key, row in rows.items():
        if not re.fullmatch(r"[wd]?[0-9]+", key):
            raise ValueError(key)
        movie = folder / "videos" / f"{key}.mp4"
        out = cache / (movie.stem + ".npz")
        if out.exists():
            continue
        if not movie.exists() and fetch:
            url = row["video"]
            if not url.startswith(
                (
                    "https://wger.de/media/exercise-video/",
                    "https://d34w7g4gy10iej.cloudfront.net/video/",
                )
            ):
                raise ValueError(url)
            with urlopen(url, timeout=90) as response:
                data = response.read(64 * 1024 * 1024)
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise ValueError(f"Changed source {url}")
            movie.write_bytes(data)
        if hashlib.sha256(movie.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError(movie)
        t, p = track(folder / "pose.task", movie)
        if not len(t):
            raise ValueError(f"No frames decoded from {movie}")
        np.savez_compressed(out, t=t, p=p)
        print(movie.name, len(t), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--fetch", action="store_true", help="Download missing source files"
    )
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Use the combined DVIDS and wger inventory",
    )
    args = parser.parse_args()
    extract(args.folder, args.fetch, args.extended)
