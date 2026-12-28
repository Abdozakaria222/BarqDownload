"""Checks the voice can be understood: Whisper writes down what it hears, next to what was written."""
import json
import os
import re
import sys

from faster_whisper import WhisperModel

out = sys.argv[1]
lines = json.load(open(os.path.join(out, "lines.json"), encoding="utf-8"))
model = WhisperModel(os.environ.get("WHISPER", "medium"), device="cpu", compute_type="int8")


def plain(t):
    t = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", t)  # no vowel marks
    t = re.sub(r"[إأآا]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"[^\w\s]", " ", t).split()


report = []
def audio16k(path):
    """The WAV as 16 kHz numbers for Whisper (no PyAV needed)."""
    import wave
    import numpy as np
    with wave.open(path, "rb") as wf:
        rate, n, ch = wf.getframerate(), wf.getnframes(), wf.getnchannels()
        a = np.frombuffer(wf.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    t = np.arange(0, len(a) / rate, 1 / 16000.0)
    return np.interp(t, np.arange(len(a)) / rate, a).astype(np.float32)


for x in lines:
    segs, _ = model.transcribe(audio16k(os.path.join(out, x["file"])), language="ar", beam_size=5, word_timestamps=True)
    segs = list(segs)
    heard = " ".join(s.text.strip() for s in segs)
    x["words"] = [{"w": w.word.strip(), "s": round(w.start, 3), "e": round(w.end, 3)} for s in segs for w in (s.words or [])]
    want, got = plain(x["text"]), plain(heard)
    found = sum(1 for w in want if w in got)
    x.update(heard=heard, words_found=f"{found}/{len(want)}")
    report.append(x)
    print(x["file"], x["words_found"], "|", heard)
json.dump(report, open(os.path.join(out, "heard.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
