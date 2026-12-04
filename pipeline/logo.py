"""AI emblem for the profile picture (fal FLUX dev), text added by code so it is always sharp."""
import json, os, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from images import _req
from PIL import Image, ImageDraw, ImageFont, ImageFilter
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public", "logo"); os.makedirs(OUT, exist_ok=True)
FONT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts", "Poppins-Bold.ttf")
P = ["premium automotive emblem logo, polished chrome and brushed steel heraldic shield badge, glowing orange accent line, "
     "sleek silhouette of a classic sports car embossed in the center, dark charcoal background, centered, symmetrical, "
     "studio product lighting, 3D render, ultra clean, no text, no letters",
     "luxury car club badge, round chrome emblem with orange enamel ring, stylized speed wings, embossed classic sports car profile, "
     "dark background, centered, 3D metal render, no text, no letters",
     "minimal modern logo mark, orange and chrome shield with a single bold swoosh shaped like a car roofline, dark background, "
     "centered, glossy 3D, no text, no letters"]
key = os.environ.get("FAL_KEY")
if not key: print("no FAL_KEY"); sys.exit()
for i, p in enumerate(P):
    for seed in (11, 23):
        path = os.path.join(OUT, f"emblem_{i}_{seed}.png")
        if os.path.exists(path): continue
        try:
            res = json.loads(_req("https://fal.run/fal-ai/flux/dev", json.dumps({"prompt": p, "seed": seed, "num_images": 1,
                              "image_size": {"width": 1024, "height": 1024}}).encode(), {"Authorization": f"Key {key}", "Content-Type": "application/json"}))
            open(path, "wb").write(_req(res["images"][0]["url"]))
            im = Image.open(path).convert("RGB"); d = ImageDraw.Draw(im); f = ImageFont.truetype(FONT, 64)
            t = "BEHIND THE BADGE"; w = d.textlength(t, font=f)
            sh = Image.new("RGBA", im.size, (0, 0, 0, 0)); ImageDraw.Draw(sh).text(((1024 - w) / 2, 902), t, font=f, fill=(0, 0, 0, 220))
            im.paste(sh.filter(ImageFilter.GaussianBlur(6)), (0, 0), sh.filter(ImageFilter.GaussianBlur(6)))
            d.text(((1024 - w) / 2, 896), t, font=f, fill=(255, 255, 255))
            im.save(os.path.join(OUT, f"logo_{i}_{seed}.png")); print("logo", i, seed, "ok")
        except Exception as e: print("logo failed", e)
