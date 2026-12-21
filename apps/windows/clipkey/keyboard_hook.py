import ctypes
from ctypes import wintypes
import threading
from typing import Callable, Optional

from PySide6.QtCore import QObject, Signal

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_SYSKEYDOWN = 0x0104
VK_BACK = 0x08
VK_RETURN = 0x0D
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_TAB = 0x09

HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class WordBufferTracker:
    """Ephemeral in-memory word buffer (never persisted to disk)."""

    def __init__(self, max_len: int = 32, trigger_mode: str = "auto", trigger_prefix: str = ";") -> None:
        self.buffer = ""
        self.max_len = max_len
        self.trigger_mode = trigger_mode
        self.trigger_prefix = trigger_prefix

    def reset(self) -> str:
        self.buffer = ""
        return ""

    def handle_char(self, ch: str) -> Optional[str]:
        if ch in ("\r", "\n", "\t", " "):
            self.buffer = ""
            return ""
        if ch == "\b":
            self.buffer = self.buffer[:-1]
        elif len(ch) == 1 and ch.isprintable():
            self.buffer = (self.buffer + ch)[-self.max_len :]
        return self.current_query()

    def current_query(self) -> str:
        if not self.buffer:
            return ""
        if self.trigger_mode == "prefix":
            if self.buffer.startswith(self.trigger_prefix) and len(self.buffer) > len(self.trigger_prefix):
                return self.buffer[len(self.trigger_prefix) :]
            return ""
        return self.buffer


class GlobalKeyboardListener(QObject):
    query_changed = Signal(str)
    dismiss_requested = Signal()

    def __init__(self, trigger_mode: str = "auto", trigger_prefix: str = ";") -> None:
        super().__init__()
        self.tracker = WordBufferTracker(trigger_mode=trigger_mode, trigger_prefix=trigger_prefix)
        self.enabled = True
        self._thread: Optional[threading.Thread] = None
        self._thread_id: Optional[int] = None
        self._hook_id = None
        self._hook_proc = None

    def set_config(self, enabled: bool, trigger_mode: str, trigger_prefix: str) -> None:
        self.enabled = enabled
        self.tracker.trigger_mode = trigger_mode
        self.tracker.trigger_prefix = trigger_prefix
        if not enabled:
            self.tracker.reset()
            self.dismiss_requested.emit()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT

    def _run_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def low_level_handler(nCode: int, wParam: int, lParam: int) -> int:
            if nCode == 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN) and self.enabled:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                # Ignore injected events (like our own Ctrl+V)
                if kb.flags & 0x10:
                    return user32.CallNextHookEx(self._hook_id, nCode, wParam, lParam)

                vk = kb.vkCode
                if vk in (VK_ESCAPE, VK_RETURN, VK_TAB, VK_SPACE):
                    self.tracker.reset()
                    self.dismiss_requested.emit()
                elif vk == VK_BACK:
                    q = self.tracker.handle_char("\b")
                    self.query_changed.emit(q or "")
                else:
                    # Convert vkCode to unicode char using current keyboard state
                    state = (ctypes.c_ubyte * 256)()
                    user32.GetKeyboardState(state)
                    buf = ctypes.create_unicode_buffer(4)
                    rc = user32.ToUnicode(vk, kb.scanCode, state, buf, 4, 0)
                    if rc == 1:
                        q = self.tracker.handle_char(buf.value)
                        self.query_changed.emit(q or "")
            return user32.CallNextHookEx(self._hook_id, nCode, wParam, lParam)

        self._hook_proc = HOOKPROC(low_level_handler)
        h_mod = kernel32.GetModuleHandleW(None)
        self._hook_id = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, h_mod, 0)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if self._hook_id:
            user32.UnhookWindowsHookEx(self._hook_id)
            self._hook_id = None
