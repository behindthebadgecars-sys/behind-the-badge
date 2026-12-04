# Behind The Badge

Daily animated car stories for TikTok ([@behindthebadge.cars](https://www.tiktok.com/@behindthebadge.cars)).

- `stories/` – one JSON per video: scenes, narration text, caption and the sources the facts were checked against.
- `engine.py` – draws every frame (cinematic diorama style), captions, music and sound effects. Everything is drawn by code: no logos or images of others.
- `pipeline/render_all.py` – Kokoro text-to-speech voice-over per scene, renders new or changed stories, writes `public/` with the videos and `manifest.json` (post date + caption per video).
- `.github/workflows/render.yml` – runs the pipeline on GitHub Actions and publishes `public/` to GitHub Pages.

Change the voice with repository variables `BTB_VOICE` (default `am_michael`), `BTB_LANG`, `BTB_SPEED`.

Fonts: Poppins (Indian Type Foundry), SIL Open Font License 1.1.
