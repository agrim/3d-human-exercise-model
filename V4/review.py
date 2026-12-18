"""Private development comparison. Serve a local model build, never proxy preview media."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path


def matches(stage, database, trainer):
    def read(path):
        return json.loads(path.read_text(encoding="utf-8"))

    source = {d["id"]: d for d in read(database/"data/exercises.json")["exercises"]}
    app = {d["id"]: d["slug"] for d in read(trainer/"Resources/MoveKitCatalog.json")}
    result = {}
    local = set()
    for clip in read(stage/"catalog.json"):
        if not clip["movekit"]:
            local.add(clip["id"])
        for match in clip["movekit"]:
            key, slug = match["id"], match["slug"]
            url = source[key]["preview"]
            if (key in result or app[key] != slug or source[key]["slug"] != slug
                    or url != f"https://previews.movekit.com/exercises/{slug}/video.mp4"):
                raise ValueError(f"Review source mismatch for {key}")
            result[key] = dict(title=clip["title"], recipe=clip["id"], url=url)
    if result.keys() != source.keys() or not (app.keys() - result.keys()) <= local:
        raise ValueError("The three catalog snapshots disagree")
    return result


class Review(SimpleHTTPRequestHandler):
    def do_GET(self):
        route = self.path.partition("?")[0]
        if route == "/human-matches":
            rows = json.loads(Path(__file__).with_name("video_comparison.json").read_text())["videos"]
            results = {}
            for key,row in rows.items():
                recipe = row['recipe']
                url = row["video"]
                if not url.startswith("https://wger.de/media/exercise-video/"):
                    raise ValueError("Unexpected reference host")
                results[key] = dict(row, title=recipe.removeprefix("mk-").replace("-", " ").title(), url=url)
            body = json.dumps(results).encode()
            mime = "application/json"
        elif route in ("/human","/review"):
            body = Path(__file__).with_name("review.html").read_bytes()
            mime = "text/html"
        elif route == "/matches":
            body = json.dumps(self.server.catalog).encode()
            mime = "application/json"
        else:
            return super().do_GET()
        self.send_response(200)
        self.send_header("Content-Type", mime+"; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("stage", "database", "trainer"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--port", type=int, default=8948)
    args = parser.parse_args()
    catalog = matches(args.stage, args.database, args.trainer)
    handler = partial(Review, directory=str(args.stage.resolve()))
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
        server.catalog = catalog
        print(f"{len(catalog)} matches at http://127.0.0.1:{args.port}/review", flush=True)
        server.serve_forever()
