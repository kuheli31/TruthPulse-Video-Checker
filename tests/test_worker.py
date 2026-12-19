import json
from pathlib import Path

from worker import gpu_extractor as worker

FOLDER = Path(worker.__file__).parent


def test_shots_cover_the_video_without_gaps():
    shots = worker.normalise_shots([(0, 2), (2, 2.3), (2.3, 30)], 30)
    assert shots[0][0] == 0 and shots[-1][1] == 30
    assert all(a[1] == b[0] for a, b in zip(shots, shots[1:]))
    assert all(1 <= end - start <= 12 for start, end in shots)
    assert worker.normalise_shots([], 5) == [(0, 5)]


def test_words_go_to_the_shot_that_contains_them():
    words = [(0.1, 0.5, " one"), (1.8, 2.4, " two"), (9, 11, " late")]
    assert worker.assign_words([(0, 2), (2, 5)], words) == ["one", "two late"]


def test_weak_ocr_is_dropped():
    result = {"rec_texts": ["BREAKING", "x", "blur"], "rec_scores": [0.9, 0.99, 0.2]}
    assert worker.ocr_lines(result) == ["BREAKING"]


def test_failed_job_is_reported():
    sent = []

    class Backend:
        def claim(self):
            return {"video_id": "v", "language_hint": "auto", "max_video_seconds": 120}

        def download(self, job, folder):
            raise RuntimeError("no file")

        def submit(self, video_id, payload):
            sent.append((video_id, payload))

    worker.run(Backend(), extractor=None, max_jobs=1)
    assert sent == [("v", {"error": "RuntimeError: no file"})]


def test_notebook_matches_the_script_and_requirements():
    cells = json.loads((FOLDER / "colab_worker.ipynb").read_text(encoding="utf-8"))["cells"]
    sources = ["".join(c["source"]) for c in cells]
    script = (FOLDER / "gpu_extractor.py").read_text(encoding="utf-8")
    assert "%%writefile gpu_extractor.py\n" + script in sources
    install = next(s for s in sources if s.startswith("%pip"))
    for line in (FOLDER / "requirements-gpu.txt").read_text(encoding="utf-8").splitlines():
        if line and not line.startswith(("#", "requests")):
            assert line in install, line


def test_backend_requirements_stay_light():
    lines = (FOLDER.parent / "requirements.txt").read_text(encoding="utf-8").lower().splitlines()
    installed = " ".join(line for line in lines if not line.startswith("#"))
    for heavy in ("torch", "tensorflow", "whisper", "paddle", "opencv", "transformers"):
        assert heavy not in installed
