"""Optional GPU worker: claims queued jobs, extracts shots and posts them to the backend.

Runs on Google Colab (free T4). Shot detection: TransNetV2. Speech: faster-whisper.
On-screen text: PaddleOCR on one sharp frame per shot.
"""

import argparse
import base64
import os
import tempfile
import time
from pathlib import Path

import requests

MAX_SHOT_SECONDS = 12.0
MIN_SHOT_SECONDS = 1.0
OCR_MIN_SCORE = 0.6
THUMBNAIL_WIDTH = 240
# PaddleOCR names that differ from ISO 639-1 codes.
PADDLE_LANGS = {"zh": "ch", "ja": "japan", "ko": "korean", "sr": "rs_cyrillic"}


# ---------- Pure helpers (unit-tested without a GPU) ----------

def normalise_shots(scenes, duration):
    """Cover the whole video, merge flashes and split long takes into claim-sized shots."""
    edges = sorted({0.0, float(duration), *(float(s) for s, _ in scenes if 0 < s < duration)})
    merged = [edges[0]]
    for edge in edges[1:-1]:
        if edge - merged[-1] >= MIN_SHOT_SECONDS and duration - edge >= MIN_SHOT_SECONDS:
            merged.append(edge)
    merged.append(edges[-1])
    shots = []
    for start, end in zip(merged, merged[1:]):
        parts = max(1, int(-(-(end - start) // MAX_SHOT_SECONDS)))
        step = (end - start) / parts
        shots.extend((start + i * step, start + (i + 1) * step) for i in range(parts))
    return shots


def assign_words(shots, words):
    """Put each (start, end, text) word into the shot that contains its midpoint."""
    texts = [""] * len(shots)
    for start, end, text in words:
        middle = (start + end) / 2
        index = next((i for i, (_, stop) in enumerate(shots) if middle < stop), len(shots) - 1)
        texts[index] += text
    return [" ".join(t.split()) for t in texts]


def ocr_lines(result):
    """Confident text lines from one PaddleOCR 3.x result."""
    return [
        text.strip() for text, score in zip(result["rec_texts"], result["rec_scores"])
        if score >= OCR_MIN_SCORE and len(text.strip()) > 1
    ]


# ---------- GPU extraction ----------

class Extractor:
    def __init__(self, whisper_model="large-v3-turbo"):
        import torch
        from faster_whisper import WhisperModel
        from transnetv2_pytorch import TransNetV2

        cuda = torch.cuda.is_available()
        if not cuda:
            print("No GPU found. In Colab choose Runtime > Change runtime type > T4 GPU.")
        self.torch = torch
        self.shot_model = TransNetV2(device="cuda" if cuda else "cpu")  # loads its own weights
        self.shot_model.eval()
        self.whisper = WhisperModel(
            whisper_model, device="cuda" if cuda else "cpu",
            compute_type="float16" if cuda else "int8",
        )
        self.ocr_models = {}

    def ocr_for(self, language):
        name = PADDLE_LANGS.get(language, language)
        if name not in self.ocr_models:
            from paddleocr import PaddleOCR

            options = {
                "use_doc_orientation_classify": False, "use_doc_unwarping": False,
                "use_textline_orientation": False, "device": "cpu",
            }
            try:
                self.ocr_models[name] = PaddleOCR(lang=name, **options)
            except ValueError:
                print(f"PaddleOCR has no model for '{language}'; reading Latin text only.")
                self.ocr_models[name] = PaddleOCR(lang="en", **options)
        return self.ocr_models[name]

    def transcribe(self, path, hint):
        segments, info = self.whisper.transcribe(
            str(path), language=None if hint == "auto" else hint, word_timestamps=True,
            vad_filter=True,
        )
        words = [(w.start, w.end, w.word) for s in segments for w in (s.words or [])]
        return words, info.language, float(info.language_probability)

    def extract(self, path, hint, max_seconds):
        import cv2

        capture = cv2.VideoCapture(str(path))
        fps = capture.get(cv2.CAP_PROP_FPS) or 25.0
        duration = min(capture.get(cv2.CAP_PROP_FRAME_COUNT) / fps, float(max_seconds))
        if duration <= 0:
            raise RuntimeError("the file has no readable video frames")

        with self.torch.no_grad():
            scenes = self.shot_model.get_scene_timestamps(str(path))
        shots = normalise_shots(scenes, duration)
        try:
            words, language, confidence = self.transcribe(path, hint)
        except (IndexError, ValueError) as exc:  # no audio track
            print(f"No speech read: {exc}")
            words, language, confidence = [], hint if hint != "auto" else "en", 0.0
        speech = assign_words(shots, [w for w in words if w[0] < duration])

        ocr = self.ocr_for(language)
        payload = []
        for (start, end), text in zip(shots, speech):
            frame = self.keyframe(cv2, capture, fps, start, end)
            lines = ocr_lines(ocr.predict(frame)[0]) if frame is not None else []
            payload.append({
                "start_sec": round(start, 2), "end_sec": round(end, 2), "asr_text": text,
                "ocr_text": "\n".join(dict.fromkeys(lines))[:10_000], "detected_lang": language,
                "keyframe_url": self.thumbnail(cv2, frame),
            })
        capture.release()
        return {
            "detected_language": language, "language_confidence": min(max(confidence, 0), 1),
            "duration_sec": round(duration, 2), "shots": payload,
        }

    @staticmethod
    def keyframe(cv2, capture, fps, start, end):
        """The sharpest of five evenly spaced frames, which gives OCR the best chance."""
        best, best_score = None, -1.0
        for i in range(1, 6):
            capture.set(cv2.CAP_PROP_POS_FRAMES, int((start + (end - start) * i / 6) * fps))
            ok, frame = capture.read()
            if not ok:
                continue
            score = cv2.Laplacian(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var()
            if score > best_score:
                best, best_score = frame, score
        return best

    @staticmethod
    def thumbnail(cv2, frame):
        if frame is None:
            return None
        height = int(frame.shape[0] * THUMBNAIL_WIDTH / frame.shape[1])
        small = cv2.resize(frame, (THUMBNAIL_WIDTH, height))
        ok, data = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 60])
        return "data:image/jpeg;base64," + base64.b64encode(data).decode() if ok else None


# ---------- Backend polling ----------

class Backend:
    def __init__(self, url, key):
        self.url = url.rstrip("/")
        self.http = requests.Session()
        self.http.headers["X-Worker-Key"] = key

    def claim(self):
        response = self.http.post(f"{self.url}/api/worker/claim-job", timeout=90)
        if response.status_code == 204:
            return None
        response.raise_for_status()
        return response.json()

    def download(self, job, folder):
        path = Path(folder) / "video.mp4"
        if job["media_path"]:
            with self.http.get(self.url + job["media_path"], stream=True, timeout=120) as response:
                response.raise_for_status()
                with path.open("wb") as handle:
                    for block in response.iter_content(1 << 20):
                        handle.write(block)
            return path
        import yt_dlp

        options = {
            "outtmpl": str(Path(folder) / "video.%(ext)s"), "noplaylist": True, "quiet": True,
            "format": "best[height<=720]/best", "max_filesize": 200 * 1024 * 1024,
        }
        with yt_dlp.YoutubeDL(options) as downloader:
            downloader.download([job["source_url"]])
        return next(Path(folder).glob("video.*"))

    def submit(self, video_id, payload):
        response = self.http.post(
            f"{self.url}/api/worker/{video_id}/submit-extraction", json=payload, timeout=120
        )
        response.raise_for_status()


def run(backend, extractor, poll_seconds=10, max_jobs=None):
    done = 0
    while max_jobs is None or done < max_jobs:
        try:
            job = backend.claim()
        except requests.RequestException as exc:
            if getattr(exc.response, "status_code", None) in (401, 409):
                raise SystemExit(f"The backend refused this worker: {exc.response.text}")
            print(f"Backend not reachable, retrying: {type(exc).__name__}")
            time.sleep(poll_seconds)
            continue
        if job is None:
            time.sleep(poll_seconds)
            continue
        print(f"Job {job['video_id']}: started")
        with tempfile.TemporaryDirectory() as folder:
            try:
                path = backend.download(job, folder)
                payload = extractor.extract(path, job["language_hint"], job["max_video_seconds"])
            except Exception as exc:  # report every failure so the job never hangs
                print(f"Job {job['video_id']}: failed: {exc}")
                payload = {"error": f"{type(exc).__name__}: {exc}"[:500]}
        try:
            backend.submit(job["video_id"], payload)
            print(f"Job {job['video_id']}: sent {len(payload.get('shots', []))} shots")
        except requests.RequestException as exc:
            print(f"Job {job['video_id']}: could not send the result: {exc}")
        done += 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", default=os.environ.get("BACKEND_URL"))
    parser.add_argument("--key", default=os.environ.get("WORKER_API_KEY"))
    parser.add_argument("--whisper-model", default="large-v3-turbo")
    args = parser.parse_args()
    if not args.backend or not args.key:
        parser.error("set BACKEND_URL and WORKER_API_KEY (or use --backend and --key)")
    run(Backend(args.backend, args.key), Extractor(args.whisper_model))
