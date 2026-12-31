"""Choose the recordings: the same seeds and filters as the project's earlier language tests."""
import io,random,pickle,tarfile,sys
from pathlib import Path
import pyarrow.parquet as pq, soundfile as sf, numpy as np
D=Path("/tmp/w/d")
def dec(b):
    a,sr=sf.read(io.BytesIO(b),dtype="float32"); a=a if a.ndim==1 else a.mean(1)
    if sr!=16000:
        import soxr; a=soxr.resample(a,sr,16000).astype("float32")
    return a
out={}
for l,fl in(("hi","hi_in"),("mr","mr_in")):
    t=pq.read_table(D/f"{l}.pq",columns=["text","verbatim","duration","scenario"]).to_pylist()
    ix=[i for i,r in enumerate(t) if r["scenario"]!="Read" and 2.5<r["duration"]<14]; random.Random(2).shuffle(ix); want=set(ix[:100])
    it=[];k=0
    for b in pq.ParquetFile(D/f"{l}.pq").iter_batches(100,columns=["audio"]):
        for r in b.to_pylist():
            if k in want: it.append((dec(r["audio"]["bytes"]),[t[k]["text"],t[k]["verbatim"]]))
            k+=1
    out[l+"-everyday"]=it
    seen={}
    for x in open(D/fl/"dev.tsv",encoding="utf8"):
        x=x.rstrip("\n").split("\t"); seen.setdefault(x[0],x)
    rows=list(seen.values()); random.Random(1).shuffle(rows); rows={x[1]:x[3] for x in rows[:60]}; it=[]
    with tarfile.open(D/fl/"dev.tar.gz") as z:
        for m in z:
            n=m.name.split("/")[-1]
            if n in rows: it.append((dec(z.extractfile(m).read()),[rows[n].replace("|"," ")]))
    out[l+"-read"]=it
for f,c,n in(("cv","sentence","en-read"),("nptel","transcription_normalised","en-lecture")):
    t=pq.read_table(D/f"{f}.pq",columns=[c]+(["client_id"] if f=="cv" else [])).to_pylist()
    ix=list(range(len(t))); random.Random(2).shuffle(ix)
    if f=="cv":  # one recording per speaker first
        s=set(); a=[i for i in ix if not(t[i]["client_id"] in s or s.add(t[i]["client_id"]))]; ix=a+[i for i in ix if i not in set(a)]
    want=set(ix[:150]); it=[];k=0
    for b in pq.ParquetFile(D/f"{f}.pq").iter_batches(100,columns=["audio"]):
        for r in b.to_pylist():
            if k in want:
                a=dec(r["audio"]["bytes"])
                if 2.5<len(a)/16000<20: it.append((a,[t[k][c]]))
            k+=1
    out[n]=it[:100]
pickle.dump(out,open("/tmp/w/clips.pkl","wb"))
for k,v in out.items(): print(k,len(v),round(sum(len(a) for a,_ in v)/16000),"s",v[0][1])
