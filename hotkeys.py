import ctypes
from ctypes import wintypes

from PySide6.QtCore import QObject, QAbstractNativeEventFilter, Signal

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

try:
    user32 = ctypes.windll.user32
except AttributeError:  # Allows importing the application on non-Windows systems.
    user32 = None


class _NativeFilter(QAbstractNativeEventFilter):
    def __init__(self, on_hotkey):
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, eventType, message):
        if user32 is not None and eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
            if msg.message == WM_HOTKEY:
                self._on_hotkey(int(msg.wParam))
        return False, 0


class HotkeyManager(QObject):
    triggered = Signal()
    search_triggered = Signal()

    QUICK_INPUT_ID = 1
    SEARCH_ID = 2

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self._app = app
        self._filter = _NativeFilter(self._dispatch)
        app.installNativeEventFilter(self._filter)
        self._registered_ids = set()

    def register(self, vk: int = ord("I"), modifiers: int = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, hotkey_id: int = QUICK_INPUT_ID) -> bool:
        if user32 is None:
            return False
        if hotkey_id in self._registered_ids:
            self.unregister(hotkey_id)
        ok = user32.RegisterHotKey(None, hotkey_id, modifiers, vk)
        if ok:
            self._registered_ids.add(hotkey_id)
        return bool(ok)

    def _dispatch(self, hotkey_id: int) -> None:
        if hotkey_id == self.QUICK_INPUT_ID:
            self.triggered.emit()
        elif hotkey_id == self.SEARCH_ID:
            self.search_triggered.emit()

    def unregister(self, hotkey_id=None) -> None:
        if user32 is None:
            self._registered_ids.clear()
            return
        ids = list(self._registered_ids) if hotkey_id is None else [hotkey_id]
        for item_id in ids:
            if item_id in self._registered_ids:
                user32.UnregisterHotKey(None, item_id)
                self._registered_ids.discard(item_id)
