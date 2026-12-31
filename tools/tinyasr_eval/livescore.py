import json, glob, pickle
exec(open("/tmp/w/s/score.py").read().split("for p in sorted")[0])
for p in sorted(glob.glob("out/live*~x.json")):
    k = p.split("/")[-1][:-7]; mode, lang, size = k.split(":"); o = json.load(open(p))
    L = lambda x: x if not re.search("[\u0900-\u097f]", x) else in_latin(clean(x), lang)
    f = L if lang != "en" else (lambda x: x)
    base = json.load(open({"en": "out/tiny:en-ru-uk:en~en-read.json", "hi": "out/tiny:hi-mr-ur:hi~hi-everyday.json", "mr": "out/tiny:hi-mr-ur:mr~mr-everyday.json"}[lang]))
    cur = json.load(open({"en": "out/cur:en~en-read.json", "hi": "out/cur:hi~hi-everyday.json", "mr": "out/cur:mr~mr-everyday.json"}[lang]))
    if size == "short": print(k, "live WER %.1f" % score(o, f)[0], "| same clips: file mode %.1f, current %.1f" % (score(base[:20], f)[0], score(cur[:20], f)[0]))
    else: print(k, "live WER %.1f" % score(o, f)[0])
