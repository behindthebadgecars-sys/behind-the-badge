"""Make short voice samples so Ray can pick the narrator. Runs once (skips if samples exist)."""
import os, json, urllib.request
OUT = "public/voices"; os.makedirs(OUT, exist_ok=True)
KEY = os.environ.get("ELEVENLABS_API_KEY")
TEXT = ("Legend says this man was told to go back to his tractors. So he built a car to beat Ferrari. "
        "Italy, 1948. The war is over. But Ferruccio Lamborghini sees something nobody else does.")
VOICES = {"1_Brian": "nPczCjzI2devNBz1zQrb", "2_Adam": "pNInz6obpgDQGcFmaJgB",
          "3_Daniel": "onwK4e9ZLuTAKqWW03F9", "4_Bill": "pqHfZKP75CvOlQylNhV4"}
for name, vid in VOICES.items():
    p = f"{OUT}/{name}.mp3"
    if os.path.exists(p) or not KEY: continue
    try:
        body = {"text": TEXT, "model_id": "eleven_multilingual_v2",
                "voice_settings": {"stability": 0.30, "similarity_boost": 0.8, "style": 0.55, "use_speaker_boost": True}}
        req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_128",
                                     data=json.dumps(body).encode(), headers={"xi-api-key": KEY, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r: open(p, "wb").write(r.read())
        print("voice sample", name)
    except Exception as e:
        print("voice sample failed", name, e)
