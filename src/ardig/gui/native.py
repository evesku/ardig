"""Hvor i C++ programmet sto da det krasjet.

Python ser bare sin egen kode, men QGIS, Qt og GDAL er skrevet i C++, og krasjer ofte i en
egen tråd der det ikke er noe Python. Da skrives bibliotekene og funksjonene i loggen.
Dette kjører mens programmet er i ferd med å falle, så alt som går galt her, ties i hjel.
"""

from __future__ import annotations

import ctypes
import os
import sys

DEPTH = 60
"""Så mange nivåer skrives."""
TITLE = "Stedet i C++ (nærmest feilen først)"
_kept: list[object] = []
"""C holder bare adressen til funksjonene, så Python må ta vare på dem."""


def install(out: int) -> None:
    """Skriv til filen ``out`` ved harde krasj. Må kalles før ``faulthandler.enable``."""
    try:
        (_windows if sys.platform == "win32" else _posix)(out)
    except (OSError, AttributeError):
        pass  # ARDig virker uten.


def _posix(out: int) -> None:
    libc = ctypes.CDLL(None)
    handler_type = ctypes.CFUNCTYPE(None, ctypes.c_int)
    libc.backtrace.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int]
    libc.backtrace_symbols_fd.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int, ctypes.c_int]
    libc.signal.argtypes = [ctypes.c_int, handler_type]

    def aborted(_number: int) -> None:
        frames = (ctypes.c_void_p * DEPTH)()
        os.write(out, f"{TITLE}:\n".encode())
        libc.backtrace_symbols_fd(frames, libc.backtrace(frames, DEPTH), out)

    handler = handler_type(aborted)
    _kept.append(handler)
    # Bare SIGABRT. Etter en SIGSEGV ville den samme feilen kommet om og om igjen.
    libc.signal(6, handler)


def _windows(out: int) -> None:
    from ctypes import wintypes

    kernel, ntdll = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    crt, helper = ctypes.CDLL("ucrtbase"), ctypes.WinDLL("dbghelp")

    class Symbol(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.ULONG),
            ("type", wintypes.ULONG),
            ("reserved", ctypes.c_uint64 * 2),
            ("index", wintypes.ULONG),
            ("length", wintypes.ULONG),
            ("base", ctypes.c_uint64),
            ("flags", wintypes.ULONG),
            ("value", ctypes.c_uint64),
            ("address", ctypes.c_uint64),
            ("register", wintypes.ULONG),
            ("scope", wintypes.ULONG),
            ("tag", wintypes.ULONG),
            ("name_length", wintypes.ULONG),
            ("longest", wintypes.ULONG),
            ("name", ctypes.c_char * 512),
        ]

    ntdll.RtlCaptureStackBackTrace.argtypes = [
        wintypes.ULONG,
        wintypes.ULONG,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.c_void_p,
    ]
    ntdll.RtlCaptureStackBackTrace.restype = wintypes.USHORT
    kernel.GetModuleHandleExW.argtypes = [wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.HMODULE)]
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    helper.SymInitialize.argtypes = [wintypes.HANDLE, ctypes.c_char_p, wintypes.BOOL]
    helper.SymFromAddr.argtypes = [
        wintypes.HANDLE,
        ctypes.c_uint64,
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.POINTER(Symbol),
    ]

    def frame(process: int, address: int) -> str:
        module, path = wintypes.HMODULE(), ctypes.create_unicode_buffer(1024)
        # 4 er at adressen er inni modulen, 2 at den ikke skal holdes på.
        if not kernel.GetModuleHandleExW(4 | 2, address, ctypes.byref(module)):
            return f"  ukjent modul, {address:#x}"
        kernel.GetModuleFileNameW(module, path, len(path))
        text = f"  {os.path.basename(path.value)}+{address - module.value:#x}"
        symbol, offset = Symbol(), ctypes.c_uint64()
        symbol.size, symbol.longest = 88, 511  # 88 er størrelsen i C med ett tegn i navnet.
        if helper.SymFromAddr(process, address, ctypes.byref(offset), ctypes.byref(symbol)):
            name = ctypes.string_at(ctypes.addressof(symbol) + Symbol.name.offset)
            text += f"  {name.decode('ascii', 'replace')}+{offset.value:#x}"
        return text

    def report(what: str) -> None:
        frames = (ctypes.c_void_p * DEPTH)()
        count = ntdll.RtlCaptureStackBackTrace(0, DEPTH, frames, None)
        head = f"{TITLE}, {what}, tråd {kernel.GetCurrentThreadId():#010x}:"
        os.write(out, f"{head}\n".encode())
        process = kernel.GetCurrentProcess()
        helper.SymSetOptions(0x2 | 0x4)  # Lesbare navn, og hent dem først når de trengs.
        helper.SymInitialize(process, None, True)
        for address in frames[:count]:
            os.write(out, (frame(process, address) + "\n").encode("utf-8", "backslashreplace"))

    signal_type = ctypes.CFUNCTYPE(None, ctypes.c_int)
    filter_type = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.POINTER(ctypes.POINTER(wintypes.DWORD)))

    def aborted(_number: int) -> None:
        report("abort")

    def unhandled(pointers) -> int:
        report(f"unntak {pointers[0][0]:#010x}")
        return 0  # Windows tar det videre som før.

    handlers = signal_type(aborted), filter_type(unhandled)
    _kept.extend(handlers)
    crt.signal.argtypes = [ctypes.c_int, signal_type]
    crt.signal(22, handlers[0])  # SIGABRT
    kernel.SetUnhandledExceptionFilter.argtypes = [filter_type]
    kernel.SetUnhandledExceptionFilter(handlers[1])
