import sys, pickle, resource, time
sys.path.insert(0, "/tmp/w/s")
import psutil
from eng import make
clips = pickle.load(open("/tmp/w/clips.pkl", "rb"))["en-read"][:8]
import sherpa_onnx
from src.dictation import engines, latin
base = psutil.Process().memory_info().rss
t = time.perf_counter(); f = make(sys.argv[1]); load = time.perf_counter() - t
for a, _ in clips: f(a)
print(sys.argv[1], "load %.1f s | resident +%d MB, peak +%d MB" % (load, (psutil.Process().memory_info().rss - base) / 1e6, (resource.getrusage(0).ru_maxrss * 1024 - base) / 1e6))
