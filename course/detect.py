import argparse
import csv
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit


COURSE = Path(__file__).resolve().parent
DATA = COURSE / "data"
RUNS = COURSE / "runs"
WEIGHTS = RUNS / "gesture-yolo" / "weights" / "best.pt"
CLASSES = ("open", "fist")
THRESHOLDS = (0.25, 0.50)
IMAGE_SIZE = 320

os.environ.setdefault("YOLO_CONFIG_DIR", str(DATA / "ultralytics"))


def train(args):
    from ultralytics import YOLO

    if not all(any((DATA / "images" / split).glob("*.jpg")) for split in ("train", "val")):
        raise SystemExit("Prepare the training and validation images first.")

    config = DATA / "gestures.yaml"
    config.write_text(json.dumps({
        "path": str(DATA),
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "names": CLASSES,
    }, indent=2), encoding="utf-8")

    base_model = DATA / "yolo11n.pt"
    model = YOLO(str(base_model) if base_model.is_file() else base_model.name)
    model.train(data=str(config), project=str(RUNS), name="gesture-yolo", exist_ok=True,
                imgsz=IMAGE_SIZE, epochs=args.epochs, batch=8, workers=0, seed=42,
                device=args.device, freeze=10, mosaic=0.0, plots=False, amp=False)
    print(f"Best weights: {WEIGHTS}")


def intersection_over_union(first, second):
    left = max(first[0], second[0])
    top = max(first[1], second[1])
    right = min(first[2], second[2])
    bottom = min(first[3], second[3])
    intersection = max(0, right - left) * max(0, bottom - top)
    first_area = (first[2] - first[0]) * (first[3] - first[1])
    second_area = (second[2] - second[0]) * (second[3] - second[1])
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0


def read_labels(image):
    label_file = DATA / "labels" / "test" / (image.stem + ".txt")
    if not label_file.is_file():
        raise SystemExit(f"Missing test label (use an empty label for negatives): {label_file}")
    labels = []
    for line in label_file.read_text(encoding="utf-8").splitlines():
        class_id, x, y, width, height = map(float, line.split())
        labels.append((int(class_id), (x - width / 2, y - height / 2,
                                      x + width / 2, y + height / 2)))
    return labels


def predictions(result):
    boxes = result.boxes.cpu()
    return sorted(zip(boxes.cls.int().tolist(), boxes.conf.tolist(), boxes.xyxyn.tolist()),
                  key=lambda item: item[1], reverse=True)


def count_detections(detections, labels, confidence):
    remaining = list(labels)
    true_positives = false_positives = 0
    for class_id, score, box in detections:
        if score < confidence:
            continue
        overlap, index = max(
            ((intersection_over_union(box, target), index)
             for index, (label, target) in enumerate(remaining) if label == class_id),
            default=(0, -1),
        )
        if overlap >= 0.50:
            true_positives += 1
            remaining.pop(index)
        else:
            false_positives += 1
    return true_positives, false_positives, len(remaining)


def load_detector(weights):
    from ultralytics import YOLO

    if not weights.is_file():
        raise SystemExit(f"Model weights not found: {weights}")

    model = YOLO(str(weights))
    if tuple(model.names.values()) != CLASSES:
        raise SystemExit(f"Expected class names {CLASSES}, got {model.names}")
    return model


def evaluate(args):
    images = sorted((DATA / "images" / "test").glob("*.jpg"))
    if not images:
        raise SystemExit("No test images were found.")

    labels = {image.name: read_labels(image) for image in images}
    model = load_detector(args.weights)
    totals = {threshold: [0, 0, 0] for threshold in THRESHOLDS}
    results = model.predict([str(image) for image in images], imgsz=IMAGE_SIZE, conf=0.24,
                            device=args.device, stream=True, verbose=False, batch=8)
    for result in results:
        detections = predictions(result)
        ground_truth = labels[Path(result.path).name]
        for threshold, counts in totals.items():
            for index, count in enumerate(count_detections(detections, ground_truth, threshold)):
                counts[index] += count

    RUNS.mkdir(exist_ok=True)
    output = RUNS / "threshold-comparison.csv"
    with output.open("w", newline="", encoding="utf-8") as file:
        table = csv.writer(file)
        table.writerow(("confidence", "images", "tp", "fp", "fn", "precision", "recall"))
        for threshold, (tp, fp, fn) in totals.items():
            precision = tp / (tp + fp) if tp + fp else 0
            recall = tp / (tp + fn) if tp + fn else 0
            row = (f"{threshold:.2f}", len(images), tp, fp, fn, f"{precision:.4f}", f"{recall:.4f}")
            table.writerow(row)
            print(*row, sep=" | ")

    print(f"Comparison: {output}")


def serve(args):
    import cv2
    import numpy as np

    dist = COURSE.parent / "dist"
    if not (dist / "index.html").is_file():
        raise SystemExit("Build the frontend first with npm run build.")

    model = load_detector(args.weights)
    # Warm up before the browser starts sending frames.
    model.predict(np.zeros((360, 480, 3), dtype=np.uint8), imgsz=IMAGE_SIZE,
                  conf=args.confidence, device=args.device, verbose=False)
    lock = Lock()

    class Handler(SimpleHTTPRequestHandler):
        def do_POST(self):
            if urlsplit(self.path).path != "/api/detect":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self.send_error(400, "Invalid content length")
                return
            if not 0 < size <= 1_000_000 or self.headers.get_content_type() != "image/jpeg":
                self.send_error(400, "Expected a JPEG image under 1 MB")
                return
            try:
                image = cv2.imdecode(np.frombuffer(self.rfile.read(size), dtype=np.uint8), cv2.IMREAD_COLOR)
            except cv2.error:
                image = None
            if image is None:
                self.send_error(400, "Invalid JPEG")
                return

            with lock:
                result = model.predict(image, imgsz=IMAGE_SIZE, conf=args.confidence,
                                       device=args.device, verbose=False)[0]
                detection = next(iter(predictions(result)), None)
            payload = None
            if detection is not None:
                class_id, score, box = detection
                payload = {"gesture": CLASSES[class_id], "confidence": score, "box": box}

            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:
                return  # The browser stopped or moved to a different page.

        def log_request(self, code="-", size="-"):
            if urlsplit(self.path).path != "/api/detect" or str(code) != "200":
                super().log_request(code, size)

    with ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(dist))) as server:
        print(f"Demo: http://127.0.0.1:{args.port}/?course=1", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description="Two-gesture object detection course project")
    commands = parser.add_subparsers(dest="command", required=True)
    train_parser = commands.add_parser("train")
    train_parser.add_argument("--epochs", type=int, default=12)
    train_parser.add_argument("--device", default="cpu")
    train_parser.set_defaults(action=train)
    for command, action in (("evaluate", evaluate), ("serve", serve)):
        subparser = commands.add_parser(command)
        subparser.add_argument("--weights", type=Path, default=WEIGHTS)
        subparser.add_argument("--device", default="cpu")
        subparser.set_defaults(action=action)
        if command == "serve":
            subparser.add_argument("--port", type=int, default=8765)
            subparser.add_argument("--confidence", type=float, default=THRESHOLDS[1])

    args = parser.parse_args()
    args.action(args)


if __name__ == "__main__":
    main()
