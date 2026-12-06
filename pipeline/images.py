"""Media per shot: AI image (Cloudflare FLUX.2 klein -> FLUX.1 schnell -> Pollinations), depth map
(Depth Anything V2 small) for 2.5D camera moves, and optional AI video clip (fal.ai LTX Video) for
shots marked "video". Everything is cached in out/img/ keyed by prompt."""
import base64, hashlib, json, os, subprocess, time, uuid, urllib.parse, urllib.request

STYLE = ("high-end 3D animated feature film still, stylized human characters with expressive faces, "
         "warm cinematic lighting, rich colorful detail, depth of field, vertical 9:16 composition, "
         "all vehicles are realistic unbranded machines with plain grilles, no emblems, no badges, no hood ornaments, "
         "objects and vehicles have no faces and no eyes, no signs, no billboards, no text, no letters, no logos, no watermark")
IW, IH = 1088, 1920

def _req(url, data=None, headers=None, timeout=240):
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": "btb"})
    with urllib.request.urlopen(req, timeout=timeout) as r: return r.read()

def _multipart(fields):
    b = uuid.uuid4().hex; out = b""
    for k, v in fields.items():
        out += f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    return out + f"--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"

def gen_image(full, path, seed):
    acc, tok = os.environ.get("CF_ACCOUNT_ID"), os.environ.get("CF_API_TOKEN")
    if acc and tok:
        base = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/"
        try:
            body, ct = _multipart({"prompt": full, "width": IW, "height": IH, "seed": seed})
            res = json.loads(_req(base + "@cf/black-forest-labs/flux-2-klein-4b", body, {"Authorization": f"Bearer {tok}", "Content-Type": ct}))
            open(path, "wb").write(base64.b64decode(res["result"]["image"])); print("  cf flux-2-klein ok"); return
        except Exception as e: print("  flux-2-klein failed:", e)
        try:
            res = json.loads(_req(base + "@cf/black-forest-labs/flux-1-schnell", json.dumps({"prompt": full, "seed": seed, "steps": 8}).encode(),
                                  {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}))
            open(path, "wb").write(base64.b64decode(res["result"]["image"])); print("  cf flux-1 ok"); return
        except Exception as e: print("  flux-1 failed:", e)
    fk = os.environ.get("FAL_KEY")
    if fk:
        try:
            res = json.loads(_req("https://fal.run/fal-ai/flux/schnell", json.dumps({"prompt": full, "seed": seed, "num_images": 1,
                                  "image_size": {"width": IW, "height": IH}}).encode(), {"Authorization": f"Key {fk}", "Content-Type": "application/json"}))
            open(path, "wb").write(_req(res["images"][0]["url"])); print("  fal flux ok"); return
        except Exception as e: print("  fal flux failed:", e)
    for k in range(4):
        try:
            img = _req(f"https://image.pollinations.ai/prompt/{urllib.parse.quote(full)}?width=1080&height=1920&seed={seed}&nologo=true&model=flux")
            open(path, "wb").write(img); print("  pollinations ok"); time.sleep(16); return
        except Exception as e:
            print("  pollinations retry", k, e); time.sleep(20 * (k + 1))
    # last resort: never crash -> soft gradient frame so the video still renders
    print("  ALL IMAGE PROVIDERS FAILED, using placeholder")
    from PIL import Image
    import numpy as np
    y = np.linspace(0, 1, IH)[:, None, None]
    arr = (np.array([20, 18, 28]) * (1 - y) + np.array([70, 40, 30]) * y).repeat(IW, 1).astype("uint8")
    Image.fromarray(arr, "RGB").save(path)

_depth = None
def gen_depth(img_path, out_path):
    global _depth
    try:
        from PIL import Image
        if _depth is None:
            from transformers import pipeline
            _depth = pipeline("depth-estimation", model="depth-anything/Depth-Anything-V2-Small-hf", device="cpu")
        d = _depth(Image.open(img_path).convert("RGB"))["depth"]          # PIL L, near = bright
        d.save(out_path); return True
    except Exception as e:
        print("  depth failed:", e); return False

VIDEO_MODEL = os.environ.get("BTB_VIDEO_MODEL", "kling")
DEFAULT_MOTION = {"push": "slow dramatic camera push-in, subtle natural movement of people and objects",
                  "pull": "slow camera pull-back revealing the scene, subtle natural movement",
                  "left": "smooth camera tracking to the left, natural movement in the scene",
                  "right": "smooth camera tracking to the right, natural movement in the scene"}

def gen_clip(img_path, motion, out_path):
    key = os.environ.get("FAL_KEY")
    if not key: return False
    uri = "data:image/jpeg;base64," + base64.b64encode(open(img_path, "rb").read()).decode()
    hdr = {"Authorization": f"Key {key}", "Content-Type": "application/json"}
    jobs = []
    if VIDEO_MODEL == "kling":
        jobs.append(("https://fal.run/fal-ai/kling-video/v2.5-turbo/pro/image-to-video",
                     {"prompt": motion + ", cinematic 3D animated film, dynamic camera, expressive motion", "image_url": uri,
                      "duration": "5", "negative_prompt": "blur, distort, low quality, text, letters, logos, emblems, faces on cars, eyes on objects",
                      "cfg_scale": 0.5}))
    jobs.append(("https://fal.run/fal-ai/ltx-video-13b-distilled/image-to-video",
                 {"prompt": motion + ", smooth cinematic motion, 3D animated movie, vertical frame", "image_url": uri,
                  "aspect_ratio": "9:16", "resolution": "720p", "num_frames": 121, "frame_rate": 24,
                  "negative_prompt": "worst quality, blurry, jittery, distorted, text, letters, faces on cars, cartoon eyes on vehicles"}))
    for url_, body in jobs:
        try:
            res = json.loads(_req(url_, json.dumps(body).encode(), hdr, timeout=900))
            url = (res.get("video") or {}).get("url")
            if not url: print("  clip: no url", str(res)[:200]); continue
            open(out_path, "wb").write(_req(url)); print("  clip ok", url_.split("/fal-ai/")[1].split("/")[0]); return True
        except Exception as e:
            print("  clip failed:", url_.split("/fal-ai/")[1][:30], e)
    return False

def ensure_images(story, cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    ch = story.get("character", ""); n = 0; cast = story.get("cast", {})
    for k, sc in enumerate(story["scenes"]):
        shots = sc.get("shots") or ([{"prompt": sc["prompt"], "move": "push"}] if sc.get("prompt") else [])
        for j, sh in enumerate(shots):
            pr_ = sh["prompt"]
            for tag, desc in cast.items(): pr_ = pr_.replace(tag, desc)
            use_char = ch and "industrialist" in pr_
            setting = story.get("setting", "")
            full = f"{pr_}{', ' + setting if setting else ''}. {ch + '. ' if use_char else ''}{story.get('style', STYLE)}"
            key = hashlib.sha1(f"{full}|{k}|{j}".encode()).hexdigest()[:10]
            p = os.path.join(cache_dir, f"{story['id']}_{k:02d}_{j}_{key}.jpg")
            if not os.path.exists(p):
                print("shot", story["id"], k, j, flush=True)
                try: gen_image(full, p, 1000 + 10 * k + j); n += 1
                except Exception as e: print("  image error", e)
            sh["image"] = p
            dp = p[:-4] + "_depth.png"
            if os.path.exists(dp) or gen_depth(p, dp): sh["depth"] = dp
            motion = sh.get("video") or (DEFAULT_MOTION.get(sh.get("move", "push")) if story.get("all_clips", True) else None)
            if motion:
                vp = p[:-4] + ("_kling.mp4" if VIDEO_MODEL == "kling" else "_clip916.mp4")
                if os.path.exists(vp) or gen_clip(p, motion, vp): sh["clip"] = vp
        if shots:
            sc["shots"] = shots; sc["visual"] = "shots"
    print("new images:", n)
