"""Windows-user-scoped password protection and explicit clipboard access."""

import ctypes
import os
import threading
from ctypes import wintypes

LEASE_LOCK = threading.Lock()
LEASES = set()

class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]


def crypt(data, protect):
    if os.name != "nt":
        raise ValueError("De wachtwoordkluis is beschikbaar in Windows.")
    raw = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
    incoming, output = Blob(len(data), raw), Blob()
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    function = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                         ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    kernel32.LocalFree.argtypes, kernel32.LocalFree.restype = [ctypes.c_void_p], ctypes.c_void_p
    try:
        if not function(ctypes.byref(incoming), None, None, None, None, 1, ctypes.byref(output)):
            raise ValueError("Windows kon het wachtwoord niet verwerken voor dit gebruikersaccount.")
        return ctypes.string_at(output.data, output.size)
    finally:
        if output.data:
            ctypes.memset(output.data, 0, output.size)
            kernel32.LocalFree(output.data)
        ctypes.memset(raw, 0, len(raw))


def put_on_clipboard(text):
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    pointer = ctypes.c_void_p
    kernel.GlobalAlloc.argtypes, kernel.GlobalAlloc.restype = [wintypes.UINT, ctypes.c_size_t], pointer
    kernel.GlobalLock.argtypes, kernel.GlobalLock.restype = [pointer], pointer
    kernel.GlobalUnlock.argtypes = [pointer]
    kernel.GlobalFree.argtypes, kernel.GlobalFree.restype = [pointer], pointer
    user.SetClipboardData.argtypes, user.SetClipboardData.restype = [wintypes.UINT, pointer], pointer
    user.RegisterClipboardFormatW.argtypes, user.RegisterClipboardFormatW.restype = [wintypes.LPCWSTR], wintypes.UINT
    user.OpenClipboard.argtypes = [pointer]
    user.GetDesktopWindow.restype = pointer
    user.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    pointer, pointer, pointer, pointer]
    user.CreateWindowExW.restype = pointer
    user.DestroyWindow.argtypes = [pointer]
    # A short-lived native window provides a clipboard owner without exposing the secret to the renderer.
    owner = user.CreateWindowExW(0, "STATIC", "Jesse clipboard", 0, 0, 0, 0, 0, None, None, None, None)
    if not owner or not user.OpenClipboard(owner):
        if owner:
            user.DestroyWindow(owner)
        raise ValueError("Windows kan het klembord momenteel niet openen.")
    data = text.encode("utf-16-le") + b"\0\0"
    handle = kernel.GlobalAlloc(2, len(data))
    if not handle:
        user.CloseClipboard()
        user.DestroyWindow(owner)
        raise ValueError("Windows kon geen klembordgeheugen maken.")
    try:
        address = kernel.GlobalLock(handle)
        if not address:
            raise ValueError("Windows kon het klembordgeheugen niet schrijven.")
        ctypes.memmove(address, data, len(data))
        kernel.GlobalUnlock(handle)
        if not user.EmptyClipboard() or not user.SetClipboardData(13, handle):
            raise ValueError("Windows kon het wachtwoord niet naar het klembord kopiëren.")
        handle = None  # Windows owns the uploaded data now.
        for name in ("CanIncludeInClipboardHistory", "CanUploadToCloudClipboard"):
            fmt = user.RegisterClipboardFormatW(name)
            option = kernel.GlobalAlloc(0x42, 4)  # MOVABLE and zero-filled DWORD
            if not fmt or not option or not user.SetClipboardData(fmt, option):
                if option:
                    kernel.GlobalFree(option)
        sequence = user.GetClipboardSequenceNumber()
    finally:
        if handle:
            kernel.GlobalFree(handle)
        user.CloseClipboard()
        user.DestroyWindow(owner)

    def clear():
        try:
            if user.GetClipboardSequenceNumber() == sequence and user.OpenClipboard(None):
                try:
                    if user.GetClipboardSequenceNumber() == sequence:
                        user.EmptyClipboard()
                finally:
                    user.CloseClipboard()
        finally:
            with LEASE_LOCK:
                LEASES.discard(clear)

    with LEASE_LOCK:
        LEASES.add(clear)
    timer = threading.Timer(30, clear)
    timer.daemon = True
    timer.start()


def expire_clipboard():
    with LEASE_LOCK:
        leases = list(LEASES)
    for clear in leases:
        clear()
