# Whisper large-v3 auf Modal (statt Kaggle). Gleiche Einstellungen wie kernel-template/transcribe.py.
# Audio liegt im Volume "whisper-daten" unter /audio/<projekt>/<originalname>.mp3,
# Ergebnisse landen unter /out/<projekt>/<originalname>.json/.txt (gleiches Format wie bei Kaggle).
# Aufruf: modal run whisper_modal.py --projekt jazariyya --sprache ar
import json
import time

import modal

MODEL = "large-v3"
app = modal.App("whisper-transkription")
vol = modal.Volume.from_name("whisper-daten", create_if_missing=True)


def modell_laden():
    from faster_whisper import download_model
    download_model(MODEL)


image = (
    modal.Image.from_registry("nvidia/cuda:12.4.1-cudnn-runtime-ubuntu22.04", add_python="3.11")
    .pip_install("faster-whisper", "av<16")
    .run_function(modell_laden)
)


@app.cls(image=image, gpu="L4", volumes={"/data": vol}, timeout=3 * 3600, max_containers=10)
class Whisper:
    @modal.enter()
    def laden(self):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(MODEL, device="cuda", compute_type="float16")

    @modal.method()
    def transkribiere(self, projekt: str, stem: str, sprache: str) -> dict:
        import os
        out = f"/data/out/{projekt}"
        os.makedirs(out, exist_ok=True)
        if os.path.exists(f"{out}/{stem}.json"):
            return {"datei": stem, "status": "schon da"}
        t = time.time()
        segments, info = self.model.transcribe(
            f"/data/audio/{projekt}/{stem}.mp3", language=sprache, beam_size=5, word_timestamps=True,
            condition_on_previous_text=False, vad_filter=False,
        )
        segs = [{
            "start": round(s.start, 2), "end": round(s.end, 2), "text": s.text,
            "avg_logprob": round(s.avg_logprob, 3),
            "words": [{"w": w.word, "s": round(w.start, 2), "e": round(w.end, 2), "p": round(w.probability, 3)}
                      for w in (s.words or [])],
        } for s in segments]
        with open(f"{out}/{stem}.json", "w", encoding="utf-8") as fh:
            json.dump({"model": MODEL, "duration": info.duration, "segments": segs}, fh, ensure_ascii=False)
        with open(f"{out}/{stem}.txt", "w", encoding="utf-8") as fh:
            fh.write("\n".join(f"[{int(s['start']) // 60:02d}:{int(s['start']) % 60:02d}] {s['text'].strip()}"
                               for s in segs))
        vol.commit()
        return {"datei": stem, "audio_s": round(info.duration, 1), "rechen_s": round(time.time() - t, 1),
                "woerter": sum(len(s["text"].split()) for s in segs)}


@app.function(image=image, volumes={"/data": vol})
def dateien(projekt: str) -> list:
    import os
    return sorted(f[:-4] for f in os.listdir(f"/data/audio/{projekt}") if f.endswith(".mp3"))


@app.local_entrypoint()
def main(projekt: str, sprache: str = "ar"):
    stems = dateien.remote(projekt)
    print(f"{projekt}: {len(stems)} Dateien", flush=True)
    w = Whisper()
    ok = fehler = 0
    for r in w.transkribiere.map([projekt] * len(stems), stems, [sprache] * len(stems),
                                 return_exceptions=True, order_outputs=False):
        if isinstance(r, Exception):
            fehler += 1
            print("FEHLER", repr(r), flush=True)
        else:
            ok += 1
            print(time.strftime("%H:%M:%S"), ok, "/", len(stems), r, flush=True)
    print(f"{projekt}: fertig, {ok} ok, {fehler} Fehler", flush=True)
