"""Sprechtexte mit Kokoro in WAV-Dateien (24 kHz, mono, 16 bit).

Laeuft im eigenen venv mit torch und kokoro (Einrichtung: KOKORO.md), nicht im
venv der App. make_video.py ruft es als Kindprozess und schickt die Auftraege
als JSON auf stdin:

    {"phonemes": {"Callers": "kˈɔːlɐz", ...},
     "jobs": [{"text": "...", "lang": "de", "wav": "C:/.../abc.wav"}, ...]}

Die Modelle werden einmal je Sprache geladen, dann alle Saetze gesprochen.
"""
import json
import re
import sys

RATE = 24000
VOICES = {"en": "am_michael", "de": "thorsten"}
THORSTEN = "Thorsten-Voice/Kokoro"   # Kokoro auf dem Thorsten-Datensatz


def mark_terms(text, phonemes):
    """Ersetzt jeden Begriff aus phonemes (ganzes Wort, Gross/klein wie
    geschrieben) durch einen Platzhalter und liefert (text, {platzhalter: lautschrift}).
    Platzhalter statt des Worts selbst: Die Lautschrift-Ausnahmen gelten sonst
    fuer jede Schreibweise, "AM" traefe auch das deutsche "am"."""
    overrides = {}
    for i, (term, ps) in enumerate(sorted(phonemes.items(), key=lambda kv: -len(kv[0]))):
        token = "qqx" + chr(ord("a") + i)
        text, n = re.subn(rf"\b{re.escape(term)}\b", token, text)
        if n:
            overrides[token] = ps
    return text, overrides


def pipeline(lang):
    """(KPipeline, Stimme) je Sprache."""
    from kokoro import KModel, KPipeline
    if lang == "en":
        return KPipeline(lang_code="a", repo_id="hexgrad/Kokoro-82M"), VOICES["en"]
    import torch
    from huggingface_hub import hf_hub_download
    model = KModel(repo_id="hexgrad/Kokoro-82M",
                   config=hf_hub_download(THORSTEN, "config.json"),
                   model=hf_hub_download(THORSTEN, "model.pth")).eval()
    pipe = KPipeline(lang_code="d", repo_id="hexgrad/Kokoro-82M", model=model)
    g2p = pipe.g2p   # laut Model Card: kurzes ue als y, sonst klingt es falsch
    pipe.g2p = lambda t: (lambda ps, tok: (ps.replace("ʏ", "y"), tok))(*g2p(t))
    voice = torch.load(hf_hub_download(THORSTEN, "voices/thorsten.pt"),
                       map_location="cpu", weights_only=True)
    return pipe, voice


def main():
    import numpy as np
    import soundfile as sf
    request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    loaded = {}
    for job in request["jobs"]:
        lang, text = job["lang"], job["text"]
        if lang not in VOICES:
            sys.exit(f"[Kokoro] Keine Stimme fuer '{lang}' (nur {', '.join(VOICES)})")
        if lang not in loaded:
            loaded[lang] = pipeline(lang)
        pipe, voice = loaded[lang]
        if lang == "de":
            from misaki import de as misaki_de
            text, overrides = mark_terms(text, request["phonemes"])
            for token, ps in overrides.items():
                misaki_de._OVERRIDES[misaki_de.normalize_for_lookup(token)] = ps
        audio = [a.numpy() if hasattr(a, "numpy") else a
                 for _, _, a in pipe(text, voice=voice)]
        if not audio:
            sys.exit(f"[Kokoro] Kein Ton fuer: {job['text']}")
        sf.write(job["wav"], np.concatenate(audio), RATE, subtype="PCM_16")


if __name__ == "__main__":
    main()
