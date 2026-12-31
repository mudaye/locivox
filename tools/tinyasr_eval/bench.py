"""usage: bench.py engine-spec set [set...]  -> writes out/<spec>~<set>.json (refs, hypothesis, seconds)"""
import sys, json, time, pickle
sys.path.insert(0, "/tmp/w/s")
from eng import make
clips = pickle.load(open("/tmp/w/clips.pkl", "rb"))
spec = sys.argv[1]
f = make(spec)
f(clips["en-read"][0][0])  # warm up
for s in sys.argv[2:]:
    out = []
    for a, refs in clips[s]:
        t = time.perf_counter(); h = f(a); out.append(dict(refs=refs, hyp=h, t=time.perf_counter() - t, s=len(a) / 16000))
    json.dump(out, open(f"/tmp/w/out/{spec}~{s}.json", "w"), ensure_ascii=False)
    print(spec, s, "s per 10 s:", round(10 * sum(o["t"] for o in out) / sum(o["s"] for o in out), 2), flush=True)
