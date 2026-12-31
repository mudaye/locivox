import sys, json, glob, unicodedata, re
import numpy as np
sys.path.append("/home/user/locivox")
from src.dictation.text import word_errors, clean
from src.dictation.latin import in_latin
def letters(x): return [c for c in unicodedata.normalize("NFC", x.lower()) if unicodedata.category(c)[0] in "LMN"]
def cer(a, b):
    a, b = letters(a), letters(b); row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        p, row[0] = row[0], i
        for j, y in enumerate(b, 1): p, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, p + (x != y))
    return row[-1], len(a)
def score(o, f=lambda x: x):
    E = W = CE = C = 0
    for r in o:
        h = f(r["hyp"])
        e, n = min((word_errors(f(q), h) for q in r["refs"]), key=lambda p: p[0] / max(1, p[1])); E += e; W += n
        e, n = min((cer(f(q), h) for q in r["refs"]), key=lambda p: p[0] / max(1, p[1])); CE += e; C += n
    return 100 * E / W, 100 * CE / C
for p in sorted(glob.glob("/tmp/w/out/*.json"), key=lambda p: (p.split("~")[1], p)):
    spec, st = p.split("/")[-1][:-5].split("~")
    if spec.startswith("live"): continue
    o = json.load(open(p))
    w, c = score(o)
    line = "%-12s %-28s WER %5.1f CER %5.1f" % (st, spec, w, c)
    if st.startswith("mix") or (st.startswith("hi-") ):
        # both sides through the app's Latin-letter step, so that script does not count as a mistake
        lat = o if spec == "cur:hinglish" else o
        f = lambda x: x
        def L(x): return x if not re.search("[\u0900-\u097f]", x) else in_latin(clean(x), "hi")
        w2, c2 = score(o, L); line += " | in Latin letters WER %5.1f CER %5.1f" % (w2, c2)
    h = " ".join(r["hyp"] for r in o)
    line += " | Latin-script words %d%%, digits %d" % (100 * len(re.findall(r"\b[A-Za-z]+\b", h)) / max(1, len(h.split())), len(re.findall(r"\d+", h)))
    print(line)
