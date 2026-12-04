"""AI images per scene. Provider: Cloudflare Workers AI (FLUX schnell) when CF_ACCOUNT_ID + CF_API_TOKEN
are set, otherwise Pollinations (free, no key). Images are cached in out/img/."""
import base64, hashlib, json, os, time, urllib.parse, urllib.request

STYLE = ("Pixar-style 3D animated movie still, stylized cartoon characters with exaggerated proportions, "
         "warm cinematic lighting, rich colorful detail, depth of field, vertical 9:16 composition, "
         "no text, no letters, no logos, no watermark")

def _get(url, data=None, headers=None, tries=4):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": "btb"})
            with urllib.request.urlopen(req, timeout=180) as r: return r.read()
        except Exception as e:
            print("image retry", k, e); time.sleep(15 * (k + 1))
    raise RuntimeError("image generation failed")

def generate(prompt, path, seed=42, character=""):
    use_char = character and "industrialist" in prompt
    full = f"{prompt}. {character}. {STYLE}" if use_char else f"{prompt}. {STYLE}"
    acc, tok = os.environ.get("CF_ACCOUNT_ID"), os.environ.get("CF_API_TOKEN")
    img = None
    if acc and tok:
        try:
            url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/@cf/black-forest-labs/flux-1-schnell"
            body = json.dumps({"prompt": full, "seed": seed, "steps": 8}).encode()
            res = json.loads(_get(url, body, {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}, tries=2))
            img = base64.b64decode(res["result"]["image"])
        except Exception as e:
            print("CLOUDFLARE FAILED, falling back to Pollinations:", e)
    if img is None:
        q = urllib.parse.quote(full)
        img = _get(f"https://image.pollinations.ai/prompt/{q}?width=1080&height=1920&seed={seed}&nologo=true&model=flux")
        time.sleep(16)                                          # anonymous tier: 1 request / 15 s
    open(path, "wb").write(img)
    return path

def ensure_images(story, cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    ch = story.get("character", "")
    for k, sc in enumerate(story["scenes"]):
        if not sc.get("prompt"): continue
        prov = "img"
        key = hashlib.sha1(f"{sc['prompt']}|{ch}|{k}|{prov}|{STYLE}".encode()).hexdigest()[:8]
        p = os.path.join(cache_dir, f"{story['id']}_{k:02d}_{key}.jpg")
        if not os.path.exists(p):
            print("image", story["id"], k, flush=True); generate(sc["prompt"], p, seed=1000 + k, character=ch)
        sc["image"] = p
