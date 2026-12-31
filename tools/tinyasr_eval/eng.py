"""The engines under test behind one call: audio -> text."""
import sys, json, ctypes as C
from pathlib import Path
import numpy as np
sys.path.append("/home/user/locivox")
W = Path("/tmp/w")
_lib = None

def lib():
    global _lib
    if _lib is None:
        L = C.CDLL(str(W / "libtinyasr.so"))
        v = C.c_void_p
        for n, r, a in (
            ("tinyasr_load_file", v, [C.c_char_p, C.c_char_p, C.c_char_p, C.c_size_t]),
            ("tinyasr_set_threads", None, [v, C.c_uint32]),
            ("tinyasr_file_new", v, [v, C.c_char_p, C.c_uint32, C.c_char_p, C.c_size_t]),
            ("tinyasr_file_push", None, [v, v, C.c_size_t]),
            ("tinyasr_file_finish", None, [v]),
            ("tinyasr_file_next", C.c_char_p, [v]),
            ("tinyasr_file_free", None, [v]),
            ("tinyasr_session_new", v, [v, C.c_char_p, v, C.c_uint32, C.c_int, C.c_char_p, C.c_size_t]),
            ("tinyasr_session_push", C.c_char_p, [v, v, C.c_size_t]),
            ("tinyasr_session_finish", C.c_char_p, [v]),
            ("tinyasr_session_free", None, [v]),
        ):
            f = getattr(L, n); f.restype = r; f.argtypes = a
        _lib = L
    return _lib

class Tiny:
    def __init__(self, model, lang, beam=4, threads=2):
        L = lib(); err = C.create_string_buffer(512)
        self.m = L.tinyasr_load_file(str(W / f"t/{model}.tzf").encode(), str(W / "t/silero_vad.onnx").encode(), err, 512)
        assert self.m, err.value
        L.tinyasr_set_threads(self.m, threads)
        self.lang, self.beam = lang.encode(), beam
    def __call__(self, a):
        L = lib(); err = C.create_string_buffer(512)
        f = L.tinyasr_file_new(self.m, self.lang, self.beam, err, 512); assert f, err.value
        L.tinyasr_file_push(f, a.ctypes.data, len(a)); L.tinyasr_file_finish(f)
        words = []
        while (r := L.tinyasr_file_next(f)) is not None:
            words += [w["text"] for w in json.loads(r)]
        L.tinyasr_file_free(f)
        return " ".join(words)

def current(name, threads=2):
    from src.dictation.engines import SherpaEngine, PairEngine
    from src.dictation.catalog import LANGUAGES
    from src.dictation.latin import tidy
    if name in ("hi", "mr"):
        e = SherpaEngine(W / "m" / name, threads, "sherpa-ctc"); g = LANGUAGES["hindi" if name == "hi" else "marathi"]
    elif name in ("en", "enb"):
        e = SherpaEngine(W / "m" / name, threads, "sherpa-transducer"); g = LANGUAGES["english"]
    else:  # hinglish, as the app does it
        e = PairEngine(SherpaEngine(W / "m/hi", threads, "sherpa-ctc"), SherpaEngine(W / "m/en", threads, "sherpa-transducer"))
        g = LANGUAGES["hinglish"]
        return lambda a: tidy(e.transcribe(a, g), g)
    return lambda a: e.transcribe(a, g)

def make(spec, threads=2):
    kind, *x = spec.split(":")
    if kind == "cur":
        return current(x[0], threads)
    return Tiny(x[0], x[1], int(x[2]) if len(x) > 2 else 4, threads)
