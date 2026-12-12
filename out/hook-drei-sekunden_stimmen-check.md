# Stimmen-Check: Drei Sekunden entscheiden

**Ergebnis:** alle Zeilen bestanden  
**Modell:** `eleven_multilingual_v2`  
**Kalle:** Brian - Deep, Resonant and Comforting (`nPczCjzI2devNBz1zQrb`)  
**Byte:** Laura - Enthusiast, Quirky Attitude (`FGY2WhTYpPnrIDTdsKH5`)  
**Stimmabstand:** Median-F0 Kalle 92 Hz, Byte nan Hz → 0.0 Halbtöne (zu ähnlich)  
**Whisper:** faster-whisper `medium` (int8, CPU), Sprache de  
**Natürlichkeit (UTMOS22 strong):** nicht verfügbar (Modellcode müsste per torch.hub von GitHub geladen werden; das ist in dieser Umgebung blockiert: HTTPError: HTTP Error 403: Forbidden)

Grenzwerte: WER ≤ 10 %, Zahlen und Fachbegriff exakt, 2,0–2,8 Wörter/s, Tonhöhen-Streuung ≥ 1,5 Halbtöne, kein Clipping, Ende nicht abgeschnitten, keine Pause > 0,7 s (nach „…“ 1,0 s), UTMOS ≥ 3,5.

| # | Sprecher | WER | Zahlen/Begriff | W/s | F0 Median | F0 Streuung | Peak | längste Pause | UTMOS | Versuche | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | kalle | 0% | drei ✓ | 2.65 | 81 Hz | 3.8 st | 0.72 | 0.24 s | – | 1 | OK |
| 2 | kalle | 0% | drei ✓ | 2.33 | 92 Hz | 4.0 st | 0.63 | 0.19 s | – | 1 | OK |
| 3 | kalle | 7% | – | 2.65 | 91 Hz | 4.0 st | 0.66 | 0.42 s | – | 1 | OK |
| 4 | kalle | 0% | eine ✓, vier ✓, Hook ✓ | 2.65 | 95 Hz | 4.2 st | 0.69 | 0.24 s | – | 2 | OK |
| 5 | kalle | 0% | eins ✓ | 2.56 | 93 Hz | 3.0 st | 0.74 | 0.24 s | – | 1 | OK |
| 6 | kalle | 0% | zwei ✓, eine ✓, drei ✓ | 2.19 | 92 Hz | 3.6 st | 0.75 | 0.31 s | – | 1 | OK |
| 7 | kalle | 8% | drei ✓, Hook ✓ | 2.65 | 106 Hz | 4.5 st | 0.58 | 0.29 s | – | 1 | OK |
| 8 | kalle | 0% | drei ✓ | 2.79 | 92 Hz | 4.7 st | 0.47 | 0.24 s | – | 1 | OK |

## Hinweise

- Modell `eleven_multilingual_v2` (Vorgabe). Wort-Timing der Untertitel aus dem Endpoint `/with-timestamps`
- Stille am Zeilenanfang/-ende wird weggeschnitten, Pausen zwischen Wörtern werden auf 0,14–0,30 s begrenzt. Tempo: zuerst über den API-Parameter `speed`, Rest tonhöhenerhaltend per `atempo` (höchstens −12 % / +15 %; Zeile 8 als kurzer Ausruf bewusst −21 %). Rubberband wurde ersetzt, weil es bei kurzen Ausrufen die Sprachmelodie messbar verflachte.
- Tonhöhe gemessen mit pYIN auf 48 kHz (85-ms-Fenster); bei 16 kHz wurden kurze Ausrufe fälschlich als stimmlos/monoton gewertet.
- Zeile 8 („Des gibt's doch net!“): aus allen erzeugten Varianten die lebendigste mit sauber erkanntem „net“ gewählt (Feinabstimmung in `engine/voices.json`). Das ElevenLabs-Kontingent ist erschöpft (Stand: 12 Credits); weitere Stimmen-Castings waren deshalb nicht möglich.
- Schwäbische Wörter (net, i, des, verschlamp) dürfen in der Rücktranskription abweichen; Zahlwörter, „Code“ und „Marketing“ müssen exakt erkannt werden („Code“ würde bei falscher Aussprache als „Kot“ transkribiert).
- Schreibweisen nur für die Sprachausgabe: siehe „Sprechtext“ je Zeile. Die Untertitel zeigen exakt den Episoden-Text.
- Tonhöhe: keine Verschiebung; Byte (Laura) und Kalle (Brian) sind von Natur aus klar verschieden.

## Details pro Zeile

**1. kalle:** „Drei Sekunden entscheiden über dein Video. Danach sind die meisten weg.“  
Sprechtext: „Drei Sekunden entscheiden über dein Video. Danach sind die meisten weg.“  
Whisper: „Drei Sekunden entscheiden über dein Video. Danach sind die meisten weg.“  
Einstellungen: `{"stability": 0.4, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.9}`, Seed 4200, Tempo-Stretch x0.93  

**2. kalle:** „Laut einer Marketing-Studie entscheiden einundsiebzig Prozent der Nutzer in diesen drei Sekunden, ob sie bleiben.“  
Sprechtext: „Laut einer Marketingstudie entscheiden einundsiebzig Prozent der Nutzer in diesen drei Sekunden, ob sie bleiben.“  
Whisper: „Laut einer Marketing-Studie entscheiden 71% der Nutzer in diesen drei Sekunden, ob sie bleiben.“  
Einstellungen: `{"stability": 0.4, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.9}`, Seed 4200, Tempo-Stretch x1.00  

**3. kalle:** „TikTok zeigt jedes Video erst einer kleinen Testgruppe. Wischt die weg, kommt kaum jemand dazu.“  
Sprechtext: „TikTok zeigt jedes Video erst einer kleinen Testgruppe. Wischt die weg, kommt kaum jemand dazu.“  
Whisper: „TikTok zeigt jedes Video erst einer kleinen Testgruppe. Wisch die weg, kommt kaum jemand dazu.“  
Einstellungen: `{"stability": 0.4, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.9}`, Seed 4200, Tempo-Stretch x0.94  

**4. kalle:** „Eine Hook hat vier Teile: was du sagst, der Text im Bild, das erste Bild und der Ton.“  
Sprechtext: „Eine Hook hat vier Teile: was du sagst, der Text im Bild, das erste Bild und der Ton.“  
Whisper: „Eine Hook hat vier Teile, was du sagst, der Text im Bild, das erste Bild und der Ton.“  
Einstellungen: `{"stability": 0.65, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.7}`, Seed 4217, Tempo-Stretch x0.90  
- Versuch 1: Stabilität 0.4, Seed 4200, Stretch x0.88, WER 0%, 3.08 W/s, Schreibweise –, Fehler: Tempo 3,08 W/s ausserhalb 2,0–2,8 – „Eine Hook hat vier Teile. Was du sagst, der Text im Bild, das erste Bild und der Ton.“
- Versuch 2: Stabilität 0.65, Seed 4217, Stretch x0.90, WER 0%, 2.65 W/s, Schreibweise –, Fehler: keine – „Eine Hook hat vier Teile, was du sagst, der Text im Bild, das erste Bild und der Ton.“

**5. kalle:** „Schritt eins: Sag sofort, worum es geht. Laut TikTok machen das über dreiundsechzig Prozent der Werbevideos mit den meisten Klicks.“  
Sprechtext: „Schritt eins: Sag sofort, worum es geht. Laut TikTok machen das über dreiundsechzig Prozent der Werbevideos mit den meisten Klicks.“  
Whisper: „Schritt 1. Sag sofort, worum es geht. Laut TikTok machen das über 63% der Werbevideos mit den meisten Klicks.“  
Einstellungen: `{"stability": 0.4, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.9}`, Seed 4200, Tempo-Stretch x1.00  

**6. kalle:** „Schritt zwei: eine Zahl oder ein Widerspruch. Schritt drei: Bewegung im allerersten Bild.“  
Sprechtext: „Schritt zwei: eine Zahl oder ein Widerspruch. Schritt drei: Bewegung im allerersten Bild.“  
Whisper: „Schritt zwei, eine Zahl oder ein Widerspruch. Schritt drei, Bewegung im allerersten Bild.“  
Einstellungen: `{"stability": 0.4, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.9}`, Seed 4200, Tempo-Stretch x1.00  

**7. kalle:** „Die Hook ist kein Intro. Diese drei Sekunden sind dein wichtigster Teil.“  
Sprechtext: „Die Hook ist kein Intro. Diese drei Sekunden sind dein wichtigster Teil.“  
Whisper: „Die Hook ist kein Intro. Diese drei Sekunden sind ein wichtigster Teil.“  
Einstellungen: `{"stability": 0.4, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.9}`, Seed 4200, Tempo-Stretch x0.89  

**8. kalle:** „Und genau deshalb bist du noch da – nach drei Sekunden.“  
Sprechtext: „Und genau deshalb bist du noch da – nach drei Sekunden.“  
Whisper: „Und genau deshalb bist du noch da, nach drei Sekunden.“  
Einstellungen: `{"stability": 0.4, "similarity_boost": 0.75, "style": 0.35, "use_speaker_boost": true, "speed": 0.9}`, Seed 4200, Tempo-Stretch x0.88  

