import ctypes
from ctypes import wintypes
import threading
from typing import Optional, Tuple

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
VK_SHIFT = 0x10
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_CAPITAL = 0x14
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_M = 0x4D

LRESULT = ctypes.c_ssize_t
HHOOK = wintypes.HANDLE
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long), ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", RECT),
    ]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


# Explicit 64-bit Win32 signatures so HHOOK and LPARAM pointers are never truncated
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = HHOOK
user32.CallNextHookEx.argtypes = [HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
user32.GetKeyboardLayout.restype = wintypes.HKL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
user32.ToUnicodeEx.argtypes = [
    wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_ubyte),
    wintypes.LPWSTR, ctypes.c_int, wintypes.UINT, wintypes.HKL,
]
user32.ToUnicodeEx.restype = ctypes.c_int
user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
user32.ClientToScreen.restype = wintypes.BOOL
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL


def get_caret_or_window_anchor() -> Optional[Tuple[int, int]]:
    """Return screen (x, y) near the active text caret or foreground window."""
    try:
        fg = user32.GetForegroundWindow()
        if not fg:
            return None
        tid = user32.GetWindowThreadProcessId(fg, None)
        gti = GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(GUITHREADINFO)
        if user32.GetGUIThreadInfo(tid, ctypes.byref(gti)):
            if gti.hwndCaret and (gti.rcCaret.right > 0 or gti.rcCaret.bottom > 0):
                pt = POINT(gti.rcCaret.left, gti.rcCaret.bottom)
                if user32.ClientToScreen(gti.hwndCaret, ctypes.byref(pt)):
                    return (pt.x, pt.y + 8)
        rect = RECT()
        if user32.GetWindowRect(fg, ctypes.byref(rect)):
            return (rect.left + max(40, (rect.right - rect.left) // 3), max(60, rect.bottom - 190))
    except Exception:
        pass
    return None


def _vk_to_char(vk: int, scan_code: int) -> str:
    state = (ctypes.c_ubyte * 256)()
    if user32.GetAsyncKeyState(VK_SHIFT) & 0x8000 or user32.GetAsyncKeyState(VK_LSHIFT) & 0x8000 or user32.GetAsyncKeyState(VK_RSHIFT) & 0x8000:
        state[VK_SHIFT] = 0x80
    if user32.GetKeyState(VK_CAPITAL) & 0x0001:
        state[VK_CAPITAL] = 0x01

    fg = user32.GetForegroundWindow()
    tid = user32.GetWindowThreadProcessId(fg, None) if fg else 0
    layout = user32.GetKeyboardLayout(tid)
    buf = ctypes.create_unicode_buffer(8)
    rc = user32.ToUnicodeEx(vk, scan_code, state, buf, 8, 0, layout)
    if rc == 1:
        return buf.value
    return ""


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
    summon_requested = Signal()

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
            user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)

    def _run_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def low_level_handler(nCode: int, wParam: int, lParam: int) -> int:
            if nCode == 0 and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN) and self.enabled:
                kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if kb.flags & 0x10:
                    return user32.CallNextHookEx(self._hook_id, nCode, wParam, lParam)

                vk = kb.vkCode
                ctrl_down = bool(
                    user32.GetAsyncKeyState(VK_CONTROL) & 0x8000
                    or user32.GetAsyncKeyState(VK_LCONTROL) & 0x8000
                    or user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000
                )
                shift_down = bool(
                    user32.GetAsyncKeyState(VK_SHIFT) & 0x8000
                    or user32.GetAsyncKeyState(VK_LSHIFT) & 0x8000
                    or user32.GetAsyncKeyState(VK_RSHIFT) & 0x8000
                )
                alt_down = bool(
                    user32.GetAsyncKeyState(VK_MENU) & 0x8000
                    or user32.GetAsyncKeyState(VK_LMENU) & 0x8000
                    or user32.GetAsyncKeyState(VK_RMENU) & 0x8000
                )

                # Ctrl+Shift+M summons meme picker anywhere
                if ctrl_down and shift_down and vk == VK_M:
                    self.summon_requested.emit()
                    return user32.CallNextHookEx(self._hook_id, nCode, wParam, lParam)

                # Ignore Ctrl/Alt shortcuts (Ctrl+C, Ctrl+V, Alt+Tab, etc.)
                if ctrl_down or alt_down:
                    return user32.CallNextHookEx(self._hook_id, nCode, wParam, lParam)

                if vk in (VK_ESCAPE, VK_RETURN, VK_TAB, VK_SPACE):
                    self.tracker.reset()
                    self.dismiss_requested.emit()
                elif vk == VK_BACK:
                    q = self.tracker.handle_char("\b")
                    self.query_changed.emit(q or "")
                elif vk not in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT, VK_CONTROL, VK_LCONTROL, VK_RCONTROL, VK_MENU, VK_LMENU, VK_RMENU, VK_CAPITAL):
                    ch = _vk_to_char(vk, kb.scanCode)
                    if ch:
                        q = self.tracker.handle_char(ch)
                        self.query_changed.emit(q or "")
            return user32.CallNextHookEx(self._hook_id, nCode, wParam, lParam)

        self._hook_proc = HOOKPROC(low_level_handler)
        self._hook_id = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._hook_proc, None, 0)
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if self._hook_id:
            user32.UnhookWindowsHookEx(self._hook_id)
            self._hook_id = None
