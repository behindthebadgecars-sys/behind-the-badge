# Behind The Badge – regels voor nieuwe verhalen (gebruikt door de Redacteur-taak)

Formaat: stories/SXX.json, zelfde schema als S01–S10 (mode "film", cast, scenes met text/shots/fx/hud/big/sync/quote).

Les uit S01 (6 dec, 4.019 weergaven): gemiddelde kijktijd 1,7 s van 103 s, 0,25% volledig bekeken, 228 likes, 6 volgers.
De kijkcurve zakt al in de eerste 1–2 seconden in: de opening houdt mensen niet vast. Daarom:
- Eerste zin max. 8 woorden en meteen de clou/twist (bijv. "This Ferrari had a tractor part inside.").
- Vanaf frame 0 een grote hook-tekst in beeld (veld "hook" in scène 0) en direct beweging; geen rustige opbouw.
- Totale lengte 35–55 seconden (ca. 400–600 tekens tekst), niet 70–100.

Inhoud
- Elk feit gecontroleerd met minstens 2 betrouwbare bronnen (fabrikant-archief, encyclopedie, gerenommeerde media); bronnen in "sources".
- Legendes of onzekere verhalen expliciet hedgen ("as the story goes").
- Hook in de jij-vorm in de eerste zin; korte zinnen; cliffhangers ("But…", "And then…").
- Laatste scène eindigt met "Send this to …" en "And follow for more." + tags SEND THIS TO A FRIEND (y 1020) en FOLLOW FOR MORE (y 1160, blauw).
- 400–600 tekens tekst per verhaal (ElevenLabs-budget 32.340 tekens/maand).
- 4–5 shots met "video" (clips) per verhaal.

Beeld (lessen uit batch 1)
- Nooit merknamen, logo's of emblemen in prompts; voertuigen "unbranded".
- Geen teksten/borden in beeld vragen.
- Tellers: type "counter" met from/to (niet "tally" voor een aantal).
- Gebruik geen tekens die het lettertype niet heeft (→, ➜, emoji) in big/fx-teksten.
- sync/at-woorden moeten letterlijk in de tekst van die scène staan.
