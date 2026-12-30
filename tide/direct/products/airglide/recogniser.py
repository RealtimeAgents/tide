"""recogniser.py LANGUAGE...: have macOS fetch what its speech recogniser needs to work in these
languages on the Mac itself, as it does when Dictation is switched on for one.

macOS offers programs no such request, so this makes the one that its Speech framework keeps to
itself, _requestOfflineDictationSupportWithCompletion:. A completion is a block, laid out by hand here."""

import ctypes
import sys
import time

objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
ctypes.CDLL("/System/Library/Frameworks/Speech.framework/Speech")
objc.objc_getClass.restype = objc.sel_registerName.restype = ctypes.c_void_p


def send(to, message, *given, returns=ctypes.c_void_p):
    kinds = [ctypes.c_char_p if isinstance(one, bytes) else ctypes.c_void_p for one in given]
    call = ctypes.CFUNCTYPE(returns, ctypes.c_void_p, ctypes.c_void_p, *kinds)
    return call(("objc_msgSend", objc))(to, objc.sel_registerName(message), *given)


class Descriptor(ctypes.Structure):
    _fields_ = [("reserved", ctypes.c_ulong), ("size", ctypes.c_ulong)]


class Block(ctypes.Structure):
    _fields_ = [
        ("isa", ctypes.c_void_p),
        ("flags", ctypes.c_int),
        ("reserved", ctypes.c_int),
        ("invoke", ctypes.c_void_p),
        ("descriptor", ctypes.POINTER(Descriptor)),
    ]


# Nothing to do at the end: the recogniser itself tells whether it works.
ended = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p)(lambda *_: None)
completion = Block(
    ctypes.addressof(ctypes.c_void_p.in_dll(ctypes.CDLL(None), "_NSConcreteGlobalBlock")),
    1 << 28,  # a global block
    0,
    ctypes.cast(ended, ctypes.c_void_p).value,
    ctypes.pointer(Descriptor(0, ctypes.sizeof(Block))),
)


def works(recogniser):
    return send(recogniser, b"supportsOnDeviceRecognition", returns=ctypes.c_bool)


for language in sys.argv[1:]:
    name = send(objc.objc_getClass(b"NSString"), b"stringWithUTF8String:", language.encode())
    locale = send(objc.objc_getClass(b"NSLocale"), b"localeWithLocaleIdentifier:", name)
    recogniser = send(objc.objc_getClass(b"SFSpeechRecognizer"), b"alloc")
    recogniser = send(recogniser, b"initWithLocale:", locale)
    if not works(recogniser):
        request = b"_requestOfflineDictationSupportWithCompletion:"
        send(recogniser, request, ctypes.addressof(completion), returns=None)
    for _ in range(300):
        if works(recogniser):
            break
        time.sleep(1)
    else:
        sys.exit(f"macOS does not recognise {language} on this Mac")
    print(f"macOS recognises {language} on this Mac")
