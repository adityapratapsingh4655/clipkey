import io
import struct
import time
from pathlib import Path
from typing import List

import win32clipboard
import win32con
import win32api


def set_clipboard_text(text: str) -> None:
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
    finally:
        win32clipboard.CloseClipboard()


def set_clipboard_files(paths: List[Path]) -> None:
    """Place one or more local file paths on Windows Clipboard as CF_HDROP (File Explorer copy format)."""
    files = "\0".join(str(p.resolve()) for p in paths) + "\0\0"
    encoded = files.encode("utf-16le")
    # DROPFILES struct: pFiles(I), pt.x(i), pt.y(i), fNC(I), fWide(I) = 20 bytes
    header = struct.pack("IiiII", 20, 0, 0, 0, 1)
    payload = header + encoded
    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_HDROP, payload)
    finally:
        win32clipboard.CloseClipboard()


def set_clipboard_image_and_file(image_path: Path) -> None:
    """Put both CF_DIB (bitmap) and CF_HDROP on clipboard so chat apps accept image paste directly."""
    from PIL import Image

    with Image.open(image_path) as img:
        output = io.BytesIO()
        img.convert("RGB").save(output, "BMP")
        dib_data = output.getvalue()[14:]  # strip 14-byte BMP file header

    files = str(image_path.resolve()) + "\0\0"
    hdrop = struct.pack("IiiII", 20, 0, 0, 0, 1) + files.encode("utf-16le")

    win32clipboard.OpenClipboard()
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32con.CF_DIB, dib_data)
        win32clipboard.SetClipboardData(win32con.CF_HDROP, hdrop)
    finally:
        win32clipboard.CloseClipboard()


def send_ctrl_v() -> None:
    VK_CONTROL = 0x11
    VK_V = 0x56
    KEYEVENTF_KEYUP = 0x0002
    time.sleep(0.04)
    win32api.keybd_event(VK_CONTROL, 0, 0, 0)
    win32api.keybd_event(VK_V, 0, 0, 0)
    time.sleep(0.02)
    win32api.keybd_event(VK_V, 0, KEYEVENTF_KEYUP, 0)
    win32api.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)


def send_clip_to_active_window(
    media_type: str,
    text_content: str = "",
    local_media_path: str = "",
    auto_paste: bool = True,
) -> None:
    if media_type == "text":
        set_clipboard_text(text_content)
    elif media_type in ("image", "gif") and local_media_path:
        p = Path(local_media_path)
        if media_type == "gif":
            set_clipboard_files([p])
        else:
            set_clipboard_image_and_file(p)
    elif media_type == "video" and local_media_path:
        set_clipboard_files([Path(local_media_path)])
    else:
        return

    if auto_paste:
        send_ctrl_v()
