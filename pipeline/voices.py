"""Voice A/B samples (S02 opening). Writes public/voices/*.mp3. Never fails the build."""
import os, json, urllib.request
OUT = "public/voices"; os.makedirs(OUT, exist_ok=True)
KEY = os.environ.get("ELEVENLABS_API_KEY")
PLAIN = ("Mercedes is named after a ten-year-old girl. Nice, 1900. Her father races Daimler cars under a secret name. Hers. "
         "He sells so many Daimlers, the factory starts listening. So he orders a whole series of new cars. On one condition. They carry her name.")
TAGGED = ("[excited] Mercedes is named after a ten-year-old girl! [curious] Nice, 1900. Her father races Daimler cars under a secret name... "
          "[whispers] Hers. [excited] He sells so many Daimlers, the factory starts listening. So he orders a whole series of new cars. "
          "[dramatic pause] On one condition... [shouts] They carry her name!")
BRIAN, LIAM = "nPczCjzI2devNBz1zQrb", "TX3LPaxmHKxFdv7VOQHJ"
TESTS = [
    ("A_Brian_v2_energiek", BRIAN, "eleven_multilingual_v2", PLAIN, {"stability": 0.2, "similarity_boost": 0.8, "style": 0.9, "use_speaker_boost": True, "speed": 1.12}),
    ("B_Brian_v3_expressief", BRIAN, "eleven_v3", TAGGED, {"stability": 0.0, "similarity_boost": 0.8, "style": 0.6, "speed": 1.1}),
    ("C_Liam_v3_jong_snel", LIAM, "eleven_v3", TAGGED, {"stability": 0.0, "similarity_boost": 0.8, "style": 0.6, "speed": 1.12}),
    ("D_Brian_v4", BRIAN, "eleven_v4", TAGGED, {"stability": 0.0, "similarity_boost": 0.8, "style": 0.6, "speed": 1.1}),
]
res = {}
for name, vid, model, text, vs in TESTS:
    p = f"{OUT}/{name}.mp3"
    if not KEY: break
    try:
        body = {"text": text, "model_id": model, "voice_settings": vs}
        req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_128",
                                     data=json.dumps(body).encode(), headers={"xi-api-key": KEY, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r: open(p, "wb").write(r.read())
        res[name] = "ok"
    except Exception as e:
        try: msg = e.read().decode()[:300]
        except Exception: msg = str(e)
        res[name] = "failed: " + msg
    print("voice test", name, res[name])
json.dump(res, open(f"{OUT}/results.json", "w"), indent=1)
