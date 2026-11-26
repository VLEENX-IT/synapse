import ctypes
from ctypes import wintypes

from PySide6.QtCore import QObject, QAbstractNativeEventFilter, Signal

WM_HOTKEY = 0x0312
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000

user32 = ctypes.windll.user32


class _NativeFilter(QAbstractNativeEventFilter):
    def __init__(self, on_hotkey):
        super().__init__()
        self._on_hotkey = on_hotkey

    def nativeEventFilter(self, eventType, message):
        if eventType in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            msg = ctypes.cast(
                int(message), ctypes.POINTER(wintypes.MSG)
            ).contents
            if msg.message == WM_HOTKEY:
                self._on_hotkey(int(msg.wParam))
        return False, 0


class HotkeyManager(QObject):
    triggered = Signal()

    HOTKEY_ID = 1

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self._app = app
        self._filter = _NativeFilter(self._dispatch)
        app.installNativeEventFilter(self._filter)
        self._registered = False

    def register(
        self,
        vk: int = ord("I"),
        modifiers: int = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT,
    ) -> bool:
        if self._registered:
            return True
        ok = user32.RegisterHotKey(None, self.HOTKEY_ID, modifiers, vk)
        self._registered = bool(ok)
        return self._registered

    def _dispatch(self, hotkey_id: int) -> None:
        if hotkey_id == self.HOTKEY_ID:
            self.triggered.emit()

    def unregister(self) -> None:
        if self._registered:
            user32.UnregisterHotKey(None, self.HOTKEY_ID)
            self._registered = False