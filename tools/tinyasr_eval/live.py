"""Real-time streaming: feed 100 ms chunks at speaking speed; report the wait after the last chunk, and load."""
import sys, json, time, pickle, ctypes as C
import numpy as np
sys.path.insert(0, "/tmp/w/s")
from eng import make, lib, current
clips = pickle.load(open("/tmp/w/clips.pkl", "rb"))

def words(r): return [w["text"] for e in json.loads(r) if e["type"] == "commit" for w in e["words"]]

CB = C.CFUNCTYPE(C.c_double)
clock = CB(time.monotonic)

def stream(t, a, low=0):
    L = lib(); err = C.create_string_buffer(512)
    s = L.tinyasr_session_new(t.m, t.lang, C.cast(clock, C.c_void_p), 4, low, err, 512); assert s, err.value
    out, busy, first, lag, start = [], 0.0, None, 0.0, time.monotonic()
    for i in range(0, len(a), 1600):
        x = a[i:i + 1600]
        due = start + (i + len(x)) / 16000
        time.sleep(max(0, due - time.monotonic()))
        t0 = time.monotonic(); r = L.tinyasr_session_push(s, x.ctypes.data, len(x)); busy += time.monotonic() - t0
        lag = max(lag, time.monotonic() - due)
        ev = json.loads(r); out += words(r)
        if first is None and any(e["type"] == "commit" or (e["type"] == "partial" and (e["open"] or e["tail"])) for e in ev):
            first = (i + len(x)) / 16000
    t0 = time.monotonic(); behind = max(0, t0 - (start + len(a) / 16000))
    out += words(L.tinyasr_session_finish(s)); wait = time.monotonic() - t0 + behind
    L.tinyasr_session_free(s)
    return " ".join(out), dict(wait=wait, busy=(busy + wait - behind) / (len(a) / 16000), first=first, lag=lag)

res = {}
for model, lang, cur, st in (("en-ru-uk", "en", "en", "en-read"), ("hi-mr-ur", "hi", "hi", "hi-everyday"), ("hi-mr-ur", "mr", "mr", "mr-everyday")):
    t = make(f"tiny:{model}:{lang}"); c = current(cur)
    c(clips[st][0][0])
    for name, items in (("short", clips[st][:20]), ("long", [(np.concatenate([a for a, _ in clips[st][20:28]]), [" ".join(r[0] for _, r in clips[st][20:28])])])):
        for low in (0, 1):
            M = []; O = []
            for a, refs in items:
                h, m = stream(t, a, low); M.append(m); O.append(dict(refs=refs, hyp=h))
            json.dump(O, open(f"/tmp/w/out/live{low}:{lang}:{name}~x.json", "w"), ensure_ascii=False)
            med = lambda k: float(np.median([m[k] for m in M if m[k] is not None]))
            print(lang, name, "low_cpu" if low else "normal", "clips", len(M), "audio s", round(sum(len(a) for a, _ in items) / 16000),
                  "| wait median %.2f max %.2f | busy share %.2f | first words at %.1f s | worst lag %.2f" % (med("wait"), max(m["wait"] for m in M), med("busy"), med("first"), max(m["lag"] for m in M)), flush=True)
        W = []
        for a, _ in items:
            t0 = time.monotonic(); c(a) if name == "short" else [c(a[i:i + 30 * 16000]) for i in range(0, len(a), 30 * 16000)]; W.append(time.monotonic() - t0)
        print(lang, name, "current model read after release: wait median %.2f max %.2f" % (np.median(W), max(W)), flush=True)
