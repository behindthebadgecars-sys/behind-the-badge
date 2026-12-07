import re
"""Behind The Badge pipeline: voice-over (Kokoro TTS) + render + publish folder.

For every story in stories/ that is not yet rendered with the current engine and text:
  1. speak every scene (Kokoro, open-source, Apache-2.0)
  2. render the video with engine.py
Then write public/ (videos + manifest.json) for GitHub Pages.
"""
import hashlib, json, os, shutil, subprocess, sys, datetime
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STORIES, OUT, VO, PUB = (os.path.join(ROOT, d) for d in ("stories", "out", "vo", "public"))
TTS = os.environ.get("BTB_TTS", "chatterbox")          # chatterbox (expressive) or kokoro
VOICE = os.environ.get("BTB_VOICE", "am_michael")
LANG = os.environ.get("BTB_LANG", "a")          # a = American English, b = British
SPEED = float(os.environ.get("BTB_SPEED", "1.05"))
START = datetime.date.fromisoformat(os.environ.get("BTB_START", "2026-12-04"))
for d in (OUT, VO, PUB): os.makedirs(d, exist_ok=True)

_cb = None
_wh = None
def speak_chatterbox(text, path):
    global _cb
    import torch, soundfile as sf
    if _cb is None:
        from chatterbox.tts import ChatterboxTTS
        _cb = ChatterboxTTS.from_pretrained(device="cpu")
    torch.manual_seed(7)
    wav = _cb.generate(text, exaggeration=float(os.environ.get("BTB_EXAG", "0.6")), cfg_weight=float(os.environ.get("BTB_CFG", "0.4")))
    a = wav.squeeze().cpu().numpy().astype(np.float32)
    nz = np.where(np.abs(a) > 0.01)[0]
    if len(nz): a = a[max(0, nz[0] - 600): nz[-1] + 2400]
    sf.write(path, a, _cb.sr, subtype="PCM_16")
    return len(a) / _cb.sr

def word_times(path, text):
    """start time of every word in `text`, measured with faster-whisper."""
    global _wh
    words = text.split()
    try:
        if _wh is None:
            from faster_whisper import WhisperModel
            _wh = WhisperModel("base.en", device="cpu", compute_type="int8")
        segs, _ = _wh.transcribe(path, word_timestamps=True, language="en")
        heard = [(w.word.strip(), w.start, w.end) for s in segs for w in s.words]
    except Exception as e:
        print("whisper failed:", e); return None
    if not heard: return None
    if len(heard) == len(words): return [[w, round(h[1], 3)] for w, h in zip(words, heard)]
    t0, t1 = heard[0][1], heard[-1][2]                      # spread over real speech span
    wts = [len(w) + 2 for w in words]; tot = sum(wts); acc = 0; out = []
    for w, x in zip(words, wts): out.append([w, round(t0 + (t1 - t0) * acc / tot, 3)]); acc += x
    return out

EL_MODEL = os.environ.get("EL_MODEL", "eleven_v4")
EL_VOICE = os.environ.get("BTB_EL_VOICE", "nPczCjzI2devNBz1zQrb")   # premade storyteller voice "Brian"
def speak_elevenlabs(text, path, prev_text="", next_text=""):
    """Try the expressive model first, then fall back (v4 -> v3 -> v2 without audio tags)."""
    last = None
    for m in dict.fromkeys([EL_MODEL, "eleven_v3", "eleven_multilingual_v2"]):
        t = text if m != "eleven_multilingual_v2" else re.sub(r"\[[^\]]*\]\s*", "", text)
        try:
            r = _speak_el(t, path, prev_text, next_text, m); print("  voice model", m); return r
        except Exception as e:
            last = e; print("  voice model", m, "failed:", str(e)[:200])
    raise last

def _speak_el(text, path, prev_text, next_text, EL_MODEL):
    import base64, urllib.request
    if EL_MODEL in ("eleven_v3", "eleven_v4"):
        body = {"text": text, "model_id": EL_MODEL,
                "voice_settings": {"stability": 0.0, "similarity_boost": 0.8, "style": 0.6, "speed": 1.1}}
    else:
        body = {"text": text, "model_id": EL_MODEL, "previous_text": prev_text, "next_text": next_text,
                "voice_settings": {"stability": 0.30, "similarity_boost": 0.8, "style": 0.55, "use_speaker_boost": True}}
    req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{EL_VOICE}/with-timestamps?output_format=mp3_44100_128",
                                 data=json.dumps(body).encode(), headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"], "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r: res = json.loads(r.read())
    mp3 = path[:-4] + ".mp3"; open(mp3, "wb").write(base64.b64decode(res["audio_base64"]))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ac", "1", "-ar", "44100", path], check=True)
    al = res.get("alignment") or {}; chars = al.get("characters", []); st = al.get("character_start_times_seconds", [])
    words, cur, start = [], "", None
    for c, t0 in zip(chars, st):
        if c.isspace():
            if cur: words.append([cur, round(start, 3)]); cur = ""
        else:
            if not cur: start = t0
            cur += c
    if cur: words.append([cur, round(start, 3)])
    clean, inside = [], False
    for w, t in words:
        if w.startswith("["): inside = True
        if not inside: clean.append([w, t])
        if w.endswith("]") or "]" in w: inside = False
    words = clean
    import wave as _w
    with _w.open(path) as wf: dur = wf.getnframes() / wf.getframerate()
    return dur, words

_pipe = None
def speak(text, path):
    if TTS == "chatterbox":
        try: return speak_chatterbox(text, path)
        except Exception as e: print("chatterbox failed, falling back to kokoro:", e)
    global _pipe
    import soundfile as sf
    if _pipe is None:
        from kokoro import KPipeline
        _pipe = KPipeline(lang_code=LANG)
    chunks = []
    for res in _pipe(text, voice=VOICE, speed=SPEED):
        audio = res[2] if isinstance(res, tuple) else getattr(res, "audio", None)
        if audio is None: continue
        if hasattr(audio, "cpu"): audio = audio.cpu().numpy()
        chunks.append(np.asarray(audio, dtype=np.float32))
    a = np.concatenate(chunks) if chunks else np.zeros(2400, np.float32)
    nz = np.where(np.abs(a) > 0.01)[0]                      # trim silence
    if len(nz): a = a[max(0, nz[0] - 600): nz[-1] + 1800]
    sf.write(path, a, 24000, subtype="PCM_16")
    return len(a) / 24000

def story_hash(path):
    h = hashlib.sha1()
    for p in (path, os.path.join(ROOT, "engine.py")): h.update(open(p, "rb").read())
    h.update(f"{TTS}{VOICE}{LANG}{SPEED}{bool(os.environ.get('ELEVENLABS_API_KEY'))}{bool(os.environ.get('CF_API_TOKEN'))}{bool(os.environ.get('FAL_KEY'))}".encode())
    return h.hexdigest()[:10]

def voice_scene(story, k, sc, vp):
    """ElevenLabs -> Chatterbox -> Kokoro; never raises."""
    if os.environ.get("ELEVENLABS_API_KEY"):
        try:
            prev_t = story["scenes"][k - 1]["text"] if k else ""
            next_t = story["scenes"][k + 1]["text"] if k + 1 < len(story["scenes"]) else ""
            say = sc.get("say", sc["text"]); pron = story.get("pronounce", {})
            for disp, spoken in pron.items(): say = re.sub(r"\b%s\b" % re.escape(disp), spoken, say)
            # cache: identical text + context + voice + model never costs credits twice
            key = hashlib.sha1(f"{say}|{prev_t}|{next_t}|{EL_VOICE}|{EL_MODEL}".encode()).hexdigest()[:12]
            vc = os.path.join(OUT, "vocache"); os.makedirs(vc, exist_ok=True)
            cw, cj = os.path.join(vc, f"el_{key}.wav"), os.path.join(vc, f"el_{key}.json")
            if os.path.exists(cw) and os.path.exists(cj):
                shutil.copy(cw, vp); print("  voice cached", key); dur, words = json.load(open(cj))
            else:
                dur, words = speak_elevenlabs(say, vp, prev_t, next_t)
                shutil.copy(vp, cw); json.dump([dur, words], open(cj, "w"))
            back = {v.lower(): k2 for k2, v in pron.items()}
            for w in words:
                core = w[0].strip(".,!?:;'\"…"); 
                if core.lower() in back: w[0] = w[0].replace(core, back[core.lower()])
            return dur, words
        except Exception as e:
            # never publish a video with the robotic fallback voice: skip this story, keep the previous render
            raise RuntimeError(f"ElevenLabs failed, story skipped: {e}")
    try:
        ln = speak(sc["text"], vp); return ln, word_times(vp, sc["text"])
    except Exception as e:
        print("all voices failed, silent scene:", e); return None, None

def build(story, sid, video):
    print("== rendering", sid, flush=True)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from images import ensure_images
    try: ensure_images(story, os.path.join(OUT, "img"))
    except Exception as e: print("media step failed (continuing):", e)
    for k, sc in enumerate(story["scenes"]):
        vp = os.path.join(VO, f"{sid}_{k:02d}_{'el' if os.environ.get('ELEVENLABS_API_KEY') else TTS}.wav")
        ln, wt = voice_scene(story, k, sc, vp)
        if ln: sc["voice"], sc["voice_len"] = vp, ln
        else: sc.pop("voice", None)
        sc["words"] = wt if wt and len(wt) == len(sc["text"].split()) else None
    tmp = os.path.join(OUT, f"_{sid}.json"); json.dump(story, open(tmp, "w"))
    work = os.path.join(OUT, "_work"); os.makedirs(work, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "engine.py"), tmp, work], check=True)
    shutil.move(os.path.join(work, f"btb_{sid}.mp4"), video)
    for old in os.listdir(OUT):
        if old.startswith(sid + "-") and old != os.path.basename(video): os.remove(os.path.join(OUT, old))

manifest = []
EL_USAGE = {}
try:
    import urllib.request
    if os.environ.get("ELEVENLABS_API_KEY"):
        _r = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": os.environ["ELEVENLABS_API_KEY"]})
        _j = json.load(urllib.request.urlopen(_r, timeout=30))
        EL_USAGE = {k: _j.get(k) for k in ("tier", "character_count", "character_limit", "next_character_count_reset_unix")}
        print("ElevenLabs usage:", EL_USAGE)
except Exception as _e: EL_USAGE = {"error": str(_e)}
files = sorted(f for f in os.listdir(STORIES) if f.endswith(".json"))
# RENDER_ONLY (file in repo root): comma/space separated story ids; other stories keep their latest render
_ro = os.path.join(ROOT, "RENDER_ONLY")
ONLY = set(open(_ro).read().replace(",", " ").split()) if os.path.exists(_ro) else set()
if ONLY: print("RENDER_ONLY:", sorted(ONLY))
for i, fn in enumerate(files):
    sp = os.path.join(STORIES, fn); story = json.load(open(sp)); sid = story["id"]
    hsh = story_hash(sp); video = os.path.join(OUT, f"{sid}-{hsh}.mp4")
    _prev = sorted((f for f in os.listdir(OUT) if f.startswith(sid + "-") and f.endswith(".mp4")),
                   key=lambda f: os.path.getmtime(os.path.join(OUT, f)))
    if ONLY and sid not in ONLY and not os.path.exists(video):
        if not _prev:
            print("== skipped (not in RENDER_ONLY, never rendered)", sid); continue
        video = os.path.join(OUT, _prev[-1]); print("== kept (not in RENDER_ONLY)", sid)
    elif not os.path.exists(video):
        try:
            build(story, sid, video)
        except Exception as e:
            import traceback; traceback.print_exc(); print("== FAILED", sid, e)
            if not _prev: continue
            video = os.path.join(OUT, _prev[-1]); print("   using previous render", video)
    else:
        print("== cached", sid)
    os.makedirs(os.path.join(PUB, "videos"), exist_ok=True)
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-i", video, "-af", "volumedetect", "-vn", "-f", "null", "-"], capture_output=True, text=True).stderr
        vol = [l.split("] ")[-1] for l in r.splitlines() if "mean_volume" in l or "max_volume" in l]
    except Exception as e: vol = [str(e)]
    shutil.copy(video, os.path.join(PUB, "videos", f"{sid}.mp4"))
    manifest.append({"id": sid, "video": f"videos/{sid}.mp4", "caption": story.get("caption", ""),
                     "post_date": str(START + datetime.timedelta(days=i)), "sources": story.get("sources", []),
                     "audio": vol, "mb": round(os.path.getsize(video) / 1e6, 1)})
json.dump({"generated": datetime.datetime.utcnow().isoformat() + "Z", "voice": TTS, "elevenlabs": EL_USAGE, "posts": manifest},
          open(os.path.join(PUB, "manifest.json"), "w"), indent=1)
open(os.path.join(PUB, "index.html"), "w").write(
    "<!doctype html><meta charset=utf-8><title>Behind The Badge</title><body style='font-family:sans-serif;background:#111;color:#eee'>"
    "<h1>Behind The Badge – video queue</h1>" + "".join(
        f"<p>{p['post_date']} – {p['id']}<br><video src='{p['video']}' width=270 controls></video><br>{p['caption']}</p>" for p in manifest))
print("manifest:", len(manifest), "videos")
