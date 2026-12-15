"""Generate character / key-art images with fal (Nano Banana 2). Reads charsheet/prompts.json, writes charsheet/out/*.png"""
import json, os, sys, time, urllib.request

KEY = os.environ["FAL_KEY"]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = json.load(open(os.path.join(ROOT, "charsheet", "prompts.json")))
OUT = os.path.join(ROOT, "charsheet", "out")
os.makedirs(OUT, exist_ok=True)
STYLE = spec["style"]


def call(model, payload):
    req = urllib.request.Request(f"https://fal.run/{model}", data=json.dumps(payload).encode(),
                                 headers={"Authorization": f"Key {KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return json.load(r)


ok = 0
for item in spec["images"]:
    payload = {"prompt": f"{item['prompt']} {STYLE}", "num_images": 1, "aspect_ratio": item.get("aspect", "9:16")}
    model = spec.get("model", "fal-ai/nano-banana-2")
    if item.get("refs"):
        model = model + "/edit"
        payload["image_urls"] = [u for u in item["refs"]]
    try:
        t = time.time(); res = call(model, payload)
        url = res["images"][0]["url"]
        path = os.path.join(OUT, item["name"] + ".png")
        urllib.request.urlretrieve(url, path)
        open(os.path.join(OUT, item["name"] + ".url"), "w").write(url)
        print("ok", item["name"], f"{time.time() - t:.0f}s"); ok += 1
    except Exception as e:
        body = getattr(e, "read", lambda: b"")().decode(errors="ignore")
        print("FAIL", item["name"], e, body[:500])
print(f"{ok}/{len(spec['images'])} images")
sys.exit(0 if ok else 1)
