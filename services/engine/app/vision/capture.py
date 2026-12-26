from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
from typing import Optional

import cv2
import mss
import numpy as np


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class RECT(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("PageFaultCount", wintypes.DWORD),
        ("PeakWorkingSetSize", ctypes.c_size_t),
        ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t),
        ("PeakPagefileUsage", ctypes.c_size_t),
    ]


# Ensure physical pixel coordinates match 3440x1440 / DPI-scaled displays
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


_kernel32 = ctypes.windll.kernel32
_psapi = ctypes.windll.psapi
_kernel32.GetCurrentProcess.restype = wintypes.HANDLE
_psapi.GetProcessMemoryInfo.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
    wintypes.DWORD,
]
_psapi.GetProcessMemoryInfo.restype = wintypes.BOOL


def get_process_rss_mb() -> float:
    """Return current Python process working set (RSS) in MB without psutil."""
    try:
        counters = PROCESS_MEMORY_COUNTERS()
        counters.cb = ctypes.sizeof(PROCESS_MEMORY_COUNTERS)
        handle = _kernel32.GetCurrentProcess()
        if _psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return round(counters.WorkingSetSize / (1024 * 1024), 1)
    except Exception:
        pass
    return 0.0


def get_cursor_pos() -> tuple[int, int]:
    pt = POINT()
    ctypes.windll.user32.GetCursorPos(ctypes.byref(pt))
    return int(pt.x), int(pt.y)


def get_foreground_window_info() -> tuple[str, tuple[int, int, int, int]]:
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    buf = ctypes.create_unicode_buffer(256)
    ctypes.windll.user32.GetWindowTextW(hwnd, buf, 256)
    rect = RECT()
    ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return buf.value, (rect.left, rect.top, rect.right, rect.bottom)


@dataclass
class CaptureResult:
    image_bgr: np.ndarray
    cursor_x: int
    cursor_y: int
    region_left: int
    region_top: int
    window_title: str


def capture_around_cursor(
    half_width: int = 1050,
) -> CaptureResult:
    """
    On-demand, zero-polling ROI screen capture around the mouse cursor.
    Always captures full vertical monitor height so tall D4 tooltips (up to 1250px on 1440p)
    are never truncated and width/height proportions stay exact for locate_tooltip_crop.
    """
    cx, cy = get_cursor_pos()
    title, _ = get_foreground_window_info()

    with mss.mss() as sct:
        target_mon = sct.monitors[1]
        for mon in sct.monitors[1:]:
            if (
                mon["left"] <= cx < mon["left"] + mon["width"]
                and mon["top"] <= cy < mon["top"] + mon["height"]
            ):
                target_mon = mon
                break

        mon_left = target_mon["left"]
        mon_top = target_mon["top"]
        mon_right = mon_left + target_mon["width"]
        mon_height = target_mon["height"]

        left = max(mon_left, cx - half_width)
        right = min(mon_right, cx + half_width)

        bbox = {
            "left": int(left),
            "top": int(mon_top),
            "width": max(400, int(right - left)),
            "height": int(mon_height),
        }
        raw = sct.grab(bbox)
        # Drop alpha channel immediately to cut RAM by 25%
        img_bgra = np.asarray(raw, dtype=np.uint8)
        img_bgr = cv2.cvtColor(img_bgra, cv2.COLOR_BGRA2BGR)
        del img_bgra

    return CaptureResult(
        image_bgr=img_bgr,
        cursor_x=cx,
        cursor_y=cy,
        region_left=bbox["left"],
        region_top=bbox["top"],
        window_title=title,
    )


def decode_image_bytes(data: bytes) -> Optional[np.ndarray]:
    arr = np.frombuffer(data, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    return img
