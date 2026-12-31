"""tinyasr with the same 0.5 s of silence first that the app gives its own models; and its streaming mode, fed at full speed."""
import sys, json, pickle, ctypes as C
exec(open("/tmp/w/s/score.py").read().split("for p in sorted")[0])
sys.path.insert(0, "/tmp/w/s")
from eng import make, lib
clips = pickle.load(open("/tmp/w/clips.pkl", "rb")); z = np.zeros(8000, np.float32)
def stream(t, a):
    L = lib(); err = C.create_string_buffer(512)
    s = L.tinyasr_session_new(t.m, t.lang, None, 4, 0, err, 512); out = []
    def take(r): out.extend(w["text"] for e in json.loads(r) if e["type"] == "commit" for w in e["words"])
    for i in range(0, len(a), 1600):
        x = a[i:i + 1600]; take(L.tinyasr_session_push(s, x.ctypes.data, len(x)))
    take(L.tinyasr_session_finish(s)); L.tinyasr_session_free(s)
    return " ".join(out)
done = {tuple(x) for x in (("tiny:hi-mr-ur:hi","mix-lecture"),("tiny:hi-mr-ur:hi:1","mix-lecture"))}
for spec, st, g in (("tiny:hi-mr-ur:hi", "mix-lecture", "hi"), ("tiny:hi-mr-ur:hi:1", "mix-lecture", "hi"), ("tiny:hi-mr-ur:hi", "hi-everyday", "hi"), ("tiny:hi-mr-ur:hi:1", "hi-everyday", "hi"), ("tiny:hi-mr-ur:hi", "hi-read", "hi"), ("tiny:hi-mr-ur:mr", "mr-everyday", "mr"), ("tiny:hi-mr-ur:mr", "mr-read", "mr"), ("tiny:en-ru-uk:en", "en-read", ""), ("tiny:en-ru-uk:en", "en-lecture", "")):
    f = make(spec)
    for mode, run in (("file+lead", lambda a: f(np.concatenate([z, a]))), ("stream", lambda a: stream(f, a))):
        if mode == "stream" and spec.endswith(":1"): continue
        if (spec, st) in done or (spec, st, mode) == ("tiny:hi-mr-ur:hi", "hi-everyday", "file+lead"): continue
        o = [dict(refs=r, hyp=run(a)) for a, r in clips[st]]
        json.dump(o, open(f"out/{mode}~{spec}~{st}.txt", "w"), ensure_ascii=False)
        L = (lambda x: x if not re.search("[\u0900-\u097f]", x) else in_latin(clean(x), g)) if g else (lambda x: x)
        short = sum(len(r["hyp"].split()) < 0.6 * len(r["refs"][0].split()) for r in o)
        print("%-10s %-20s %-12s WER %5.1f CER %5.1f | empty %d short %d" % ((mode, spec, st) + score(o, L) + (sum(not r["hyp"] for r in o), short)), flush=True)
