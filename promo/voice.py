"""The Arabic voice of the promo: every line of narration.txt becomes a WAV file (Piper, the voice ar_JO-kareem)."""
import json
import os
import sys
import wave

from piper import PiperVoice

model, text_file, out = sys.argv[1], sys.argv[2], sys.argv[3]
speed = float(os.environ.get("LENGTH_SCALE", "0.92"))
os.makedirs(out, exist_ok=True)
voice = PiperVoice.load(model)
lines = [x.strip() for x in open(text_file, encoding="utf-8") if x.strip() and not x.startswith("#")]
info = []
for i, text in enumerate(lines, 1):
    path = os.path.join(out, f"{i:02d}.wav")
    with wave.open(path, "wb") as wf:
        try:
            from piper import SynthesisConfig  # piper-tts 1.3 and later
            voice.synthesize_wav(text, wf, syn_config=SynthesisConfig(length_scale=speed))
        except ImportError:
            voice.synthesize(text, wf, length_scale=speed)
    with wave.open(path, "rb") as wf:
        seconds = wf.getnframes() / wf.getframerate()
    info.append({"file": os.path.basename(path), "seconds": round(seconds, 3), "text": text})
    print(f"{i:02d} {seconds:6.2f}s {text}")
json.dump(info, open(os.path.join(out, "lines.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
