"""Honda pilot pipeline. STAGE file words: frames | clips <ids|all> | final
Everything is cached in honda/out by content hash, so nothing paid is ever generated twice."""
import base64, hashlib, json, os, subprocess, sys, time, urllib.request, wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
H = os.path.join(ROOT, "honda"); OUT = os.path.join(H, "out"); os.makedirs(OUT, exist_ok=True)
CS = os.path.join(ROOT, "charsheet", "out")
spec = json.load(open(os.path.join(H, "script.json")))
STAGE = open(os.path.join(H, "STAGE")).read().split()
LIMIT = float(os.environ.get("SPEND_LIMIT", "12"))
SPEND_F = os.path.join(OUT, "spend.json")
spend = json.load(open(SPEND_F)) if os.path.exists(SPEND_F) else {"total": 0.0, "items": []}


def pay(what, usd):
    if spend["total"] + usd > LIMIT:
        sys.exit(f"STOP: {what} would bring spend to ${spend['total'] + usd:.2f} > limit ${LIMIT}")
    spend["total"] = round(spend["total"] + usd, 3); spend["items"].append([what, usd, time.strftime("%H:%M:%S")])
    json.dump(spend, open(SPEND_F, "w"), indent=1)


def hsh(*a): return hashlib.sha1(json.dumps(a, sort_keys=True).encode()).hexdigest()[:10]


def fal(model, payload):
    req = urllib.request.Request(f"https://fal.run/{model}", data=json.dumps(payload).encode(),
                                 headers={"Authorization": f"Key {os.environ['FAL_KEY']}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=900) as r: return json.load(r)
    except urllib.error.HTTPError as e:
        sys.exit(f"fal error {model}: {e} {e.read().decode(errors='ignore')[:600]}")


def run(*cmd): subprocess.run(cmd, check=True)
def dur_of(p): return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", p]))


# ---------- reference images ----------
refs = {k: open(os.path.join(CS, v + ".url")).read().strip() for k, v in spec["base_refs"].items()}


def image(name, prompt, ref_names, aspect):
    urls = [refs[r] for r in ref_names]
    key = hsh(prompt, urls, spec["style"], aspect)
    png, urlf = os.path.join(OUT, f"{name}_{key}.png"), os.path.join(OUT, f"{name}_{key}.url")
    if not os.path.exists(urlf):
        pay(f"image {name}", 0.08)
        res = fal("fal-ai/nano-banana-2/edit", {"prompt": f"{prompt} {spec['style']}", "image_urls": urls, "num_images": 1, "aspect_ratio": aspect})
        u = res["images"][0]["url"]; urllib.request.urlretrieve(u, png); open(urlf, "w").write(u); print("image", name, key)
    return png, open(urlf).read().strip()


for s in spec["sheets"]:
    _, refs[s["name"]] = image("sheet_" + s["name"], s["prompt"], s["refs"], s["aspect"])
frames = {}
if "frames" in STAGE or "clips" in STAGE or "final" in STAGE:
    for sh in spec["shots"]:
        frames[sh["id"]] = image("frame_" + sh["id"], sh["frame"], sh["refs"], "9:16")

# ---------- clips (Veo 3.1 Fast, image-to-video with audio) ----------
def clip_path(sh):
    return os.path.join(OUT, f"clip_{sh['id']}_{hsh(sh['veo'], frames[sh['id']][1], sh['dur'])}.mp4")


_hist = None
def recover(sh):
    """Find an earlier successful Veo request with the same frame + prompt (paid already) and reuse its output."""
    global _hist
    if _hist is None:
        _hist = []
        try:
            u = "https://api.fal.ai/v1/models/requests/by-endpoint?endpoint_id=fal-ai/veo3.1/fast/image-to-video&expand=payloads&status=success&limit=100&start=" + time.strftime("%Y-%m-%dT00:00:00Z", time.gmtime(time.time() - 3 * 86400))
            req = urllib.request.Request(u, headers={"Authorization": f"Key {os.environ['FAL_KEY']}"})
            with urllib.request.urlopen(req, timeout=60) as r: _hist = json.load(r).get("items", [])
            print("fal history:", len(_hist), "requests")
        except Exception as e:
            print("history unavailable", e)
    for it in _hist:
        ji, jo = it.get("json_input") or {}, it.get("json_output") or {}
        if ji.get("image_url") == frames[sh["id"]][1] and ji.get("prompt") == sh["veo"] and (jo.get("video") or {}).get("url"):
            return jo["video"]["url"]
    return None


if "clips" in STAGE:
    want = STAGE[STAGE.index("clips") + 1].split(",")
    for sh in spec["shots"]:
        if want != ["all"] and sh["id"] not in want: continue
        p = clip_path(sh)
        if os.path.exists(p): print("clip cached", sh["id"]); continue
        old = recover(sh)
        if old: urllib.request.urlretrieve(old, p); print("clip recovered (no cost)", sh["id"]); continue
        pay(f"veo {sh['id']} {sh['dur']}s", 0.15 * sh["dur"])
        res = fal("fal-ai/veo3.1/fast/image-to-video", {"prompt": sh["veo"], "image_url": frames[sh["id"]][1], "duration": f"{sh['dur']}s",
                                                         "aspect_ratio": "9:16", "resolution": "1080p", "generate_audio": True})
        urllib.request.urlretrieve(res["video"]["url"], p); print("clip", sh["id"], dur_of(p))

if "final" not in STAGE:
    print("spend so far:", spend["total"]); sys.exit(0)

# ---------- narration (ElevenLabs, Brian) ----------
EL_VOICE = "nPczCjzI2devNBz1zQrb"


def speak(text):
    key = hsh(text, EL_VOICE, "v4tags")
    wav, js = os.path.join(OUT, f"vo_{key}.wav"), os.path.join(OUT, f"vo_{key}.json")
    if os.path.exists(js): return wav, json.load(open(js))
    for model in ("eleven_v4", "eleven_v3"):
        body = {"text": text, "model_id": model, "voice_settings": {"stability": 0.0, "similarity_boost": 0.8, "style": 0.6, "speed": 1.05}}
        try:
            req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{EL_VOICE}/with-timestamps?output_format=mp3_44100_128",
                                         data=json.dumps(body).encode(), headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=180) as r: res = json.loads(r.read()); break
        except urllib.error.HTTPError as e:
            print("EL", model, e, e.read()[:300])
    mp3 = wav[:-4] + ".mp3"; open(mp3, "wb").write(base64.b64decode(res["audio_base64"]))
    run("ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ac", "2", "-ar", "48000", wav)
    al = res["alignment"]; words, cur, st, depth = [], "", None, 0
    print("VO", model, text[:40])
    for c, t0, t1 in zip(al["characters"], al["character_start_times_seconds"], al["character_end_times_seconds"]):
        if c == "[": depth += 1; continue
        if c == "]": depth -= 1; continue
        if depth: continue
        if c.isspace():
            if cur: words.append([cur, st, last]); cur = ""
        else:
            if not cur: st = t0
            cur += c; last = t1
    if cur: words.append([cur, st, last])
    json.dump(words, open(js, "w")); return wav, words


# ---------- assemble ----------
W = os.path.join(OUT, "work"); os.makedirs(W, exist_ok=True)
VF = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,fps=30,format=yuv420p"
parts, t, vo_items, cap_words = [], 0.0, [], []
for sh in spec["shots"]:
    src = clip_path(sh)
    if not os.path.exists(src): sys.exit(f"missing clip {sh['id']}")
    n = os.path.join(W, f"n_{sh['id']}.mp4")
    run("ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vf", VF, "-af", "aresample=48000", "-ac", "2", "-c:v", "libx264", "-crf", "16", "-preset", "medium", "-c:a", "pcm_s16le", n.replace(".mp4", ".mkv"))
    n = n.replace(".mp4", ".mkv"); d = dur_of(n); parts.append(n)
    if sh.get("vo"):
        wav, words = speak(sh["vo"]); at = t + sh.get("vo_at", 0.3)
        vo_items.append((wav, at)); cap_words += [[w, at + a, at + b, "vo"] for w, a, b in words]
        print("VO-LEN", sh["id"], round(dur_of(wav), 2), "of", round(d - sh.get("vo_at", 0.3), 2))
    else:  # dialogue shot: transcribe the Veo audio for captions
        try:
            from faster_whisper import WhisperModel
            m = WhisperModel("small.en", device="cpu", compute_type="int8")
            segs, _ = m.transcribe(n, word_timestamps=True, vad_filter=True)
            ws = [w for sg in segs for w in sg.words]
            print("WHISPER", sh["id"], " ".join(w.word for w in ws))
            lines = sh.get("lines") or []
            if ws and lines:
                a0, a1 = ws[0].start, ws[-1].end
                toks = [x for ln in lines for x in ln.split()]
                step = (a1 - a0) / max(1, len(toks))
                for k, x in enumerate(toks): cap_words.append([x, t + a0 + k * step, t + a0 + (k + 1) * step - 0.02, "dlg"])
        except Exception as e: print("whisper failed", e)
    t += d
# end card: last frame of the final shot, darkened, slow zoom
last = os.path.join(W, "last.png")
run("ffmpeg", "-y", "-loglevel", "error", "-sseof", "-0.1", "-i", parts[-1], "-frames:v", "1", last)
E = spec["end"]; end_mkv = os.path.join(W, "n_end.mkv")
run("ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", "30", "-i", last, "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
    "-vf", f"zoompan=z='1+0.0009*on':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s=1080x1920:fps=30,eq=brightness=-0.22:saturation=0.8,gblur=sigma=6,format=yuv420p",
    "-t", str(E["dur"]), "-c:v", "libx264", "-crf", "16", "-c:a", "pcm_s16le", end_mkv)
end_start = t; parts.append(end_mkv)
wav, words = speak(E["vo"]); vo_items.append((wav, end_start + 0.25))
lst = os.path.join(W, "list.txt"); open(lst, "w").write("".join(f"file '{p}'\n" for p in parts))
cat = os.path.join(W, "cat.mkv"); run("ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", cat)
total = dur_of(cat)
# narration bus + ducked scene audio
inputs, fl = ["-i", cat], []
for i, (wv, at) in enumerate(vo_items):
    inputs += ["-i", wv]; fl.append(f"[{i + 1}:a]adelay={int(at * 1000)}|{int(at * 1000)},volume=1.0[v{i}]")
fl.append("".join(f"[v{i}]" for i in range(len(vo_items))) + f"amix=inputs={len(vo_items)}:normalize=0,apad[nar]")
fl.append("[nar]asplit=2[nk][nm]")
fl.append("[0:a]volume=0.95[scn];[scn][nk]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=350[duck]")
fl.append(f"[duck][nm]amix=inputs=2:normalize=0,atrim=0:{total:.3f},loudnorm=I=-14:TP=-1.5:LRA=9[mix]")
mix = os.path.join(W, "mix.wav")
run("ffmpeg", "-y", "-loglevel", "error", *inputs, "-filter_complex", ";".join(fl), "-map", "[mix]", "-ar", "48000", mix)


# ---------- captions + titles (ASS) ----------
def ts(x): x = max(0, x); return f"{int(x // 3600)}:{int(x % 3600 // 60):02d}:{x % 60:05.2f}"
HL = {"toyota", "honda", "rejected", "useless", "thirty", "school", "two", "years", "war", "earthquake", "same", "everyone", "name", "trust", "me"}
cap_words = [w for w in cap_words if w[1] < end_start - 0.05 and w[0].strip()]
cap_words.sort(key=lambda w: w[1])
chunks, cur = [], []
for w in cap_words:
    if cur and (len(cur) >= 3 or w[1] - cur[-1][2] > 0.35 or cur[-1][0][-1] in ".,?!…" or cur[-1][3] != w[3]):
        chunks.append(cur); cur = []
    cur.append(w)
if cur: chunks.append(cur)
ev = []
for i, c in enumerate(chunks):
    a = c[0][1]; b = max(c[-1][2] + 0.12, a + 0.35)
    if i + 1 < len(chunks): b = min(b, chunks[i + 1][0][1])
    txt = " ".join((r"{\c&H0028C8FF&}" + w[0].upper() + r"{\c&H00FFFFFF&}") if w[0].strip(".,?!…\"'").lower() in HL else w[0].upper() for w in c)
    style = "Dlg" if c[0][3] == "dlg" else "Cap"
    ev.append(f"Dialogue: 1,{ts(a)},{ts(b)},{style},,0,0,0,,{{\\fad(40,40)\\t(0,90,\\fscx108\\fscy108)\\t(90,180,\\fscx100\\fscy100)}}{txt}")
hk = spec["hook"]
ev.append(f"Dialogue: 2,{ts(0)},{ts(3.4)},Hook,,0,0,0,,{{\\fad(0,250)}}{hk[0]}\\N{{\\c&H0028C8FF&}}{hk[1]}")
L = E["lines"]
ev.append(f"Dialogue: 2,{ts(end_start + 0.2)},{ts(total)},End,,0,0,0,,{{\\fad(250,0)}}{L[0]}\\N{L[1]}")
ev.append(f"Dialogue: 2,{ts(end_start + 0.9)},{ts(total)},Sig,,0,0,0,,{{\\fad(300,0)}}{L[2]}")
ev.append(f"Dialogue: 2,{ts(end_start + 1.8)},{ts(total)},Cta,,0,0,0,,{{\\fad(200,0)}}{E['cta']}")
ass = os.path.join(W, "subs.ass")
open(ass, "w").write("""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Poppins,82,&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,7,3,2,70,70,560,1
Style: Dlg,Poppins,74,&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,7,3,2,70,70,560,1
Style: Hook,Poppins,96,&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,8,4,8,60,60,250,1
Style: End,Poppins,104,&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,8,4,5,60,60,120,1
Style: Sig,Poppins,54,&H00D8D8D8,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,5,2,5,60,60,-140,1
Style: Cta,Poppins,58,&H00FFFFFF,&H00FFFFFF,&H001A7AFF,&H00000000,-1,0,0,0,100,100,0,0,3,18,0,2,60,60,330,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ev) + "\n")
final = os.path.join(OUT, "honda_rejected.mp4")
run("ffmpeg", "-y", "-loglevel", "error", "-i", cat, "-i", mix, "-map", "0:v", "-map", "1:a",
    "-vf", f"subtitles={ass}:fontsdir={os.path.join(ROOT, 'fonts')}", "-c:v", "libx264", "-crf", "20", "-preset", "slow", "-maxrate", "9M", "-bufsize", "18M",
    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", final)
print("FINAL", final, f"{dur_of(final):.1f}s", "spend", spend["total"])
