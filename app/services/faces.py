from __future__ import annotations

import hashlib
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.config import get_config
from app.exceptions import JobCancelled
from app.logger import logger
from app.services.probe import probe

MODEL_NAME = "face_detection_yunet_2023mar.onnx"
MODEL_COMMIT = "f12e12798e8314f7c074a6656816c048dcc95b7a"
MODEL_URL = f"https://github.com/opencv/opencv_zoo/raw/{MODEL_COMMIT}/models/face_detection_yunet/{MODEL_NAME}"
MODEL_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"
SCORE_THRESHOLD = 0.7

_download_failed = False  # lean: cached for the process lifetime; restart the server to retry after going online


@dataclass
class FaceSample:
    t: float
    x: int
    y: int
    w: int
    h: int
    eye_x: float
    eye_y: float


def _model_path() -> Path | None:
    global _download_failed
    path = get_config().data_dir / "models" / MODEL_NAME
    if path.exists():
        return path
    if _download_failed:
        return None
    tmp = path.with_name(f".{MODEL_NAME}.{threading.get_ident()}")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        resp = httpx.get(MODEL_URL, follow_redirects=True, timeout=60)
        resp.raise_for_status()
        digest = hashlib.sha256(resp.content).hexdigest()
        if digest != MODEL_SHA256:
            raise ValueError(f"YuNet model sha256 mismatch: {digest}")
        tmp.write_bytes(resp.content)
        tmp.replace(path)
    except (OSError, ValueError, httpx.HTTPError) as exc:
        tmp.unlink(missing_ok=True)
        _download_failed = True
        logger.warning("YuNet model download failed: %s", exc)
        return None
    return path


def sample_faces(src: Path, fps: float = 2.0, *, cancel: threading.Event | None = None) -> list[FaceSample] | None:
    """Largest face per sampled frame, in display pixels. None means the detector is unavailable."""
    try:
        import cv2
    except ImportError as exc:
        logger.warning("Face detector unavailable, falling back to centre crop: %s", exc)
        return None
    model = _model_path()
    if model is None:
        logger.warning("Face detector unavailable, falling back to centre crop: no model")
        return None
    try:
        # OpenCV 5 warns "setPreferableTarget Targets are not supported by the new graph engine" on every create.
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
        detector: Any = cv2.FaceDetectorYN.create(str(model), "", (320, 320), SCORE_THRESHOLD)
    except (AttributeError, cv2.error) as exc:
        logger.warning("Face detector unavailable, falling back to centre crop: %s", exc)
        return None

    video = probe(src).video
    # ffprobe rotation is counter-clockwise; undo it to get display orientation (as ffmpeg autorotate does).
    rotate = {90: cv2.ROTATE_90_COUNTERCLOCKWISE, 180: cv2.ROTATE_180, 270: cv2.ROTATE_90_CLOCKWISE}.get(
        video.rotation if video else 0
    )
    cap = cv2.VideoCapture(str(src), cv2.CAP_FFMPEG)
    cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 0)
    step = max(1, round((cap.get(cv2.CAP_PROP_FPS) or (video.fps if video else 0) or 25.0) / fps))
    samples: list[FaceSample] = []
    try:
        idx = 0
        while cap.grab():
            if cancel is not None and cancel.is_set():
                raise JobCancelled()
            if idx % step == 0:
                ok, frame = cap.retrieve()
                if not ok:
                    break
                if rotate is not None:
                    frame = cv2.rotate(frame, rotate)
                h, w = frame.shape[:2]
                detector.setInputSize((w, h))
                _, faces = detector.detect(frame)
                if faces is not None and len(faces):
                    f = max(faces, key=lambda r: r[2] * r[3])
                    samples.append(
                        FaceSample(
                            t=cap.get(cv2.CAP_PROP_POS_MSEC) / 1000,  # pts-based, matches scene cuts on VFR
                            x=int(f[0]),
                            y=int(f[1]),
                            w=int(f[2]),
                            h=int(f[3]),
                            eye_x=float(f[4] + f[6]) / 2,
                            eye_y=float(f[5] + f[7]) / 2,
                        )
                    )
            idx += 1
    finally:
        cap.release()
    return samples
