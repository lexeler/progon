import gigaam, subprocess, re, json, glob, os
SIL_DB, MIN_SIL, MAX_CHUNK, TARGET = -30, 0.25, 22.0, 18.0

def run(c): return subprocess.run(c, capture_output=True, text=True)
def dur(p): return float(run(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p]).stdout.strip())
def sils(p):
    o = run(["ffmpeg","-i",p,"-af",f"silencedetect=noise={SIL_DB}dB:d={MIN_SIL}","-f","null","-"])
    s = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", o.stderr)]
    e = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", o.stderr)]
    return list(zip(s, e))
def chunks(d, sl):
    out=[]; st=0.0
    while st < d:
        dl = st + MAX_CHUNK
        if dl >= d: out.append((st,d)); break
        mids=[(a+b)/2 for a,b in sl if st+TARGET*0.5 <= (a+b)/2 <= dl]
        if mids: cut=min(mids,key=lambda m:abs(m-(st+TARGET))); out.append((st,cut)); st=cut
        else: out.append((st,dl)); st=dl
    return out

print("loading gigaam...", flush=True)
model = gigaam.load_model("v3_e2e_rnnt")
for wav in sorted(glob.glob("/data/*/audio.wav")):
    name = wav.split("/")[-2]
    out_words = f"/data/{name}/words.json"
    if os.path.exists(out_words):
        print(f"=== {name}: уже есть, пропуск ===", flush=True); continue
    print(f"=== {name}: старт ===", flush=True)
    d = dur(wav); ch = chunks(d, sils(wav)); words=[]
    for i,(a,b) in enumerate(ch):
        cf="/tmp/_c.wav"
        run(["ffmpeg","-y","-loglevel","error","-i",wav,"-ss",f"{a:.3f}","-to",f"{b:.3f}","-ar","16000","-ac","1",cf])
        res = model.transcribe(cf, word_timestamps=True)
        for w in (res.words or []): words.append([round(a+w.start,2), round(a+w.end,2), w.text])
        if i % 30 == 0: print(f"  {name} {i+1}/{len(ch)}", flush=True)
    json.dump(words, open(out_words,"w"), ensure_ascii=False)
    lines=[]; buf=[]
    for ws,we,t in words:
        if buf and ws-buf[-1][1] > 0.8: lines.append((buf[0][0],buf[-1][1]," ".join(x[2] for x in buf))); buf=[]
        buf.append([ws,we,t])
    if buf: lines.append((buf[0][0],buf[-1][1]," ".join(x[2] for x in buf)))
    with open(f"/data/{name}/phrases.txt","w") as f:
        for s,e,txt in lines: f.write(f"[{s:8.2f} - {e:8.2f}]  {txt}\n")
    print(f"  {name} ГОТОВ: {len(words)} слов, {len(lines)} фраз", flush=True)
print("ALL_DONE", flush=True)
