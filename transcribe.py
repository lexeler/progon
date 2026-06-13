#!/usr/bin/env python3
# Прогон: расшифровка любого видео через GigaAM на сервере.
# Запуск:  python3 transcribe.py "/путь/к/файлу.mp4"
import sys, os, subprocess, time, re, tempfile

NUC  = "nuc"
SSH  = ["-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=5"]
DYN  = "dynaudnorm=p=0.9:m=10:f=200:g=15"
IMG  = "texpin-app:latest"
HERE = os.path.dirname(os.path.abspath(__file__))

def sh(remote):
    return subprocess.run(["ssh"] + SSH + [NUC, remote],
                          capture_output=True, text=True).stdout.strip()
def bar(pct, label):
    pct = max(0, min(100, int(pct)))
    print(f"\r[{pct:3d}%] {label}".ljust(60), end="", flush=True)

def main():
    if len(sys.argv) < 2:
        print("Использование: python3 transcribe.py \"/путь/к/файлу.mp4\"")
        sys.exit(1)
    src = os.path.abspath(sys.argv[1])
    if not os.path.isfile(src):
        print("Файл не найден:", src); sys.exit(1)
    folder = os.path.dirname(src)
    print("Файл:", src)
    dur = float(subprocess.run(["ffprobe","-v","error","-show_entries","format=duration",
            "-of","csv=p=0",src], capture_output=True, text=True).stdout.strip() or 0)

    # 1) извлечение + нормализация
    wav = tempfile.mktemp(suffix=".wav")
    p = subprocess.Popen(["ffmpeg","-y","-fflags","+genpts","-err_detect","ignore_err",
            "-i",src,"-vn","-af",DYN,"-ac","1","-ar","16000","-c:a","pcm_s16le",
            "-progress","pipe:1","-nostats",wav],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    for line in p.stdout:
        m = re.match(r"out_time_us=(\d+)", line)
        if m and dur > 0:
            bar(int(m.group(1))/1e6/dur*100, "извлечение и нормализация звука")
    p.wait()
    bar(100, "звук готов"); print()

    # 2) загрузка
    LS = os.path.getsize(wav)
    sh("rm -rf /tmp/progon && mkdir -p /tmp/progon/t1")
    for k in range(10):
        bar(0, f"загрузка на сервер (попытка {k+1})")
        subprocess.run(["scp"] + SSH + ["-q", wav, f"{NUC}:/tmp/progon/t1/audio.wav"])
        if sh("stat -c%s /tmp/progon/t1/audio.wav 2>/dev/null") == str(LS):
            break
        time.sleep(4)
    bar(100, "загружено"); print()
    subprocess.run(["scp"] + SSH + ["-q", os.path.join(HERE,"_server.py"), f"{NUC}:/tmp/progon/t.py"])

    # 3) распознавание
    sh(f"docker rm -f progon_tx >/dev/null 2>&1; docker run -d --name progon_tx "
       f"-e HF_HOME=/cache -v /home/lexeler/diar-cache:/cache -v /tmp/progon:/data "
       f"{IMG} python /data/t.py >/dev/null 2>&1")
    while True:
        if sh("[ -f /tmp/progon/t1/words.json ] && echo yes") == "yes":
            break
        st = sh('docker logs progon_tx 2>&1 | grep -oE "t1 [0-9]+/[0-9]+" | tail -1')
        m = re.search(r"(\d+)/(\d+)", st)
        if m:
            bar(int(m.group(1))/int(m.group(2))*100, f"распознавание речи  {st}")
        else:
            bar(0, "загрузка модели...")
        time.sleep(12)
    bar(100, "распознавание готово"); print()

    # 4) раскладка рядом с mp4
    pf = os.path.join(folder, "расшифровка_фразы.txt")
    wf = os.path.join(folder, "расшифровка_слова.json")
    for k in range(6):
        a = subprocess.run(["scp"]+SSH+["-q", f"{NUC}:/tmp/progon/t1/phrases.txt", pf]).returncode
        b = subprocess.run(["scp"]+SSH+["-q", f"{NUC}:/tmp/progon/t1/words.json", wf]).returncode
        if a == 0 and b == 0:
            break
        time.sleep(3)
    sh("rm -rf /tmp/progon; docker rm -f progon_tx >/dev/null 2>&1")
    try: os.remove(wav)
    except: pass
    n = sum(1 for _ in open(pf, encoding="utf-8")) if os.path.exists(pf) else 0
    print(f"\n[✓] Готово! ({n} фраз)\n   {pf}\n   {wf}")

if __name__ == "__main__":
    main()
