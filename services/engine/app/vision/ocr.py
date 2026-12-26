from __future__ import annotations

import gc
import threading
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np

from app.config import OCR_IDLE_UNLOAD_SECONDS, OCR_INTER_THREADS, OCR_INTRA_THREADS
from app.vision.capture import get_process_rss_mb


@dataclass
class OcrLine:
    text: str
    score: float
    x1: int
    y1: int
    x2: int
    y2: int


class LowOverheadOcrEngine:
    """
    Lazy-loaded, thread-capped RapidOCR (ONNX Runtime) wrapper.
    - Caps CPU threads to prevent Diablo IV frame-time stutters.
    - Automatically unloads ONNX sessions after idle timeout to reclaim ~100MB RAM.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._engine = None
        self._last_used: float = 0.0
        self._timer: Optional[threading.Timer] = None

    def _ensure_loaded(self) -> None:
        if self._engine is not None:
            return
        from rapidocr_onnxruntime import RapidOCR

        self._engine = RapidOCR(
            intra_op_num_threads=OCR_INTRA_THREADS,
            inter_op_num_threads=OCR_INTER_THREADS,
            det_use_cuda=False,
            cls_use_cuda=False,
            rec_use_cuda=False,
            use_angle_cls=False,  # Game UI text is always horizontal -> saves ~30% latency & RAM
            det_limit_side_len=640,  # Tight bound for tooltip crops -> faster & lower RAM
        )
        self._schedule_idle_check()

    def _schedule_idle_check(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(60.0, self._check_idle)
        self._timer.daemon = True
        self._timer.start()

    def _check_idle(self) -> None:
        with self._lock:
            if self._engine is None:
                return
            if time.monotonic() - self._last_used >= OCR_IDLE_UNLOAD_SECONDS:
                self._engine = None
                gc.collect()
                return
        self._schedule_idle_check()

    def unload(self) -> bool:
        with self._lock:
            was_loaded = self._engine is not None
            self._engine = None
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            gc.collect()
            return was_loaded

    def run(self, image_bgr: np.ndarray) -> list[OcrLine]:
        with self._lock:
            self._ensure_loaded()
            self._last_used = time.monotonic()
            result, _ = self._engine(image_bgr, use_det=True, use_cls=False, use_rec=True)

        if not result:
            return []

        lines: list[OcrLine] = []
        for entry in result:
            box, text, score = entry[0], str(entry[1]).strip(), float(entry[2])
            if not text:
                continue
            xs = [int(p[0]) for p in box]
            ys = [int(p[1]) for p in box]
            lines.append(
                OcrLine(
                    text=text,
                    score=score,
                    x1=min(xs),
                    y1=min(ys),
                    x2=max(xs),
                    y2=max(ys),
                )
            )
        # Sort top-to-bottom, left-to-right
        lines.sort(key=lambda l: (l.y1 // 14, l.x1))
        return lines

    def status(self) -> dict:
        loaded = self._engine is not None
        idle_sec = round(time.monotonic() - self._last_used, 1) if loaded and self._last_used else 0.0
        return {
            "ocr_loaded": loaded,
            "idle_seconds": idle_sec,
            "idle_unload_threshold": OCR_IDLE_UNLOAD_SECONDS,
            "intra_threads": OCR_INTRA_THREADS,
            "rss_mb": get_process_rss_mb(),
        }


ocr_engine = LowOverheadOcrEngine()
