"""Baut aus Whisper-Transkripten ein Markdown-Repo fuer eine durchnummerierte Vortragsreihe (jede Sprache).
Aufruf: python repo-reihe.py <config.json>
config: src, out, reihe, sprecher, sprache ("en"/"ar"), titel_weg (Regex, wird vom Videotitel entfernt),
        gruppe (Vortraege je Sammeldatei, z. B. 10), fehlend (Liste nicht verfuegbarer Videos, optional)
Ergebnis: vortraege/<nr>-<slug>.md (ein Vortrag je Datei), lesen/<von>-<bis>.md (Sammeldateien),
          INHALT.md, vortraege.json, rohdaten/<nr>-<slug>.json"""
import glob, json, os, re, shutil, sys, unicodedata
sys.stdout.reconfigure(encoding="utf-8")
cfg = json.load(open(sys.argv[1], encoding="utf-8"))
SRC, OUT, AR = cfg["src"], cfg["out"], cfg["sprache"] == "ar"
GRUPPE = cfg.get("gruppe", 10)
HALLU = re.compile(r"نانسي قنقر|اشتركوا في القناة|thank(s| you) for watching|subtitles by|amara\.org", re.I)
RTL_AUF, RTL_ZU = ([' <div dir="rtl">'.strip(), ""], ["</div>", ""]) if AR else ([], [])


def ts(sec):
    sec = int(sec); h, r = divmod(sec, 3600); m, s = divmod(r, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def slug(t):
    t = unicodedata.normalize("NFKD", t)
    s = re.sub(r"[^a-z0-9]+", "-", "".join(c for c in t if c.isascii()).lower()).strip("-")
    return s[:60]


def absaetze(segs, ziel=60):
    """Segmente zu Absaetzen von ~60 s, Bruch nach Satzende, spaetestens nach 120 s."""
    out, cur, start = [], [], None
    for s in segs:
        t = s["text"].strip()
        if not t: continue
        if start is None: start = s["start"]
        cur.append(t)
        dauer = s["end"] - start
        if (dauer >= ziel and t[-1:] in ".?!؟۔") or dauer >= ziel * 2:
            out.append((start, " ".join(cur))); cur, start = [], None
    if cur: out.append((start, " ".join(cur)))
    return out


vortraege = []
for p in sorted(glob.glob(os.path.join(SRC, "*.json"))):
    base = os.path.basename(p)[:-5]
    m = re.match(r"^(\d{3}) - (.*) \[([\w-]{11})\]$", base)
    idx, rest, vid = int(m.group(1)), m.group(2), m.group(3)
    titel = re.sub(cfg.get("titel_weg", r"$^"), "", rest).strip(" -.")
    titel = re.sub(r"^\d+\s*[-–.]?\s*", "", titel).strip(" -")  # fuehrende Vortragsnummer
    j = json.load(open(p, encoding="utf-8"))
    s = slug(titel) or "vortrag"
    # Bekannte Whisper-Halluzinationen in Stille (Rohdaten bleiben unveraendert)
    segs = [x for x in j["segments"] if not HALLU.search(x["text"])]
    weg = len(j["segments"]) - len(segs)
    if weg and segs and re.fullmatch(r"\s*(شكرا|شكراً)( لكم)?[.!]?\s*", segs[-1]["text"]) \
            and segs[-1]["avg_logprob"] < -0.4:
        segs.pop(); weg += 1
    if weg: print(f"  {idx:03d}: {weg} Halluzinations-Segmente entfernt")
    vortraege.append(dict(idx=idx, vid=vid, titel=titel, dauer=j["duration"], segs=segs,
                          datei=f"vortraege/{idx:03d}-{s}.md", roh=f"rohdaten/{idx:03d}-{s}.json", src=p))

for unter in ("vortraege", "lesen", "rohdaten"):
    if os.path.isdir(os.path.join(OUT, unter)): shutil.rmtree(os.path.join(OUT, unter))
    os.makedirs(os.path.join(OUT, unter))

hinweis = (f"Automatisch transkribiert mit Whisper large-v3 ({'Arabisch' if AR else 'Englisch'}). "
           "Zeitstempel sind Links zur Stelle im Video.")
meta, maxkb = [], 0
for v in vortraege:
    url = f"https://www.youtube.com/watch?v={v['vid']}"
    body = []
    for start, text in absaetze(v["segs"]):
        body += [f"**[{ts(start)}]({url}&t={int(start)}s)** {text}", ""]
    v["body"] = body
    kopf = [f"# {v['titel']}", "",
            f"- Reihe: {cfg['reihe']} – {cfg['sprecher']}",
            f"- Playlist-Nr.: {v['idx']} · Dauer {ts(v['dauer'])}",
            f"- Video: {url}", "", hinweis, "", "## Transkript", ""]
    ziel = os.path.join(OUT, v["datei"])
    open(ziel, "w", encoding="utf-8", newline="\n").write("\n".join(kopf + RTL_AUF + body + RTL_ZU))
    maxkb = max(maxkb, os.path.getsize(ziel) // 1024)
    shutil.copyfile(v["src"], os.path.join(OUT, v["roh"]))
    meta.append(dict(playlist_nr=v["idx"], titel=v["titel"], video_id=v["vid"], dauer_s=round(v["dauer"]),
                     datei=v["datei"], rohdaten=v["roh"]))

# Sammeldateien zum Lesen
lesen = {}
for k in range(0, len(vortraege), GRUPPE):
    gr = vortraege[k:k + GRUPPE]
    fn = f"lesen/{gr[0]['idx']:03d}-{gr[-1]['idx']:03d}.md"
    lines = [f"# {cfg['reihe']} – Vorträge {gr[0]['idx']}–{gr[-1]['idx']}", "", f"{cfg['sprecher']}. {hinweis}", "",
             "## Inhalt", ""]
    lines += [f"- [{v['idx']}. {v['titel']}](#v{v['idx']:03d}) · {ts(v['dauer'])}" for v in gr] + [""]
    for v in gr:
        url = f"https://www.youtube.com/watch?v={v['vid']}"
        lines += [f'<a id="v{v["idx"]:03d}"></a>', "", f"## {v['idx']}. {v['titel']}", "",
                  f"Dauer {ts(v['dauer'])} · [Video]({url}) · [Einzeldatei](../{v['datei']})", "",
                  ] + RTL_AUF + v["body"] + RTL_ZU
        lesen[v["idx"]] = fn
    open(os.path.join(OUT, fn), "w", encoding="utf-8", newline="\n").write("\n".join(lines))
for m in meta: m["sammeldatei"] = lesen[m["playlist_nr"]]

idx = ["# Inhaltsverzeichnis", "", f"{cfg['reihe']} – {cfg['sprecher']}. Alle Vorträge in Playlist-Reihenfolge.", "",
       "| Nr. | Titel | Dauer | Text | Video |", "|---:|---|---:|---|---|"]
for v in vortraege:
    idx.append(f"| {v['idx']} | {v['titel']} | {ts(v['dauer'])} | [lesen]({v['datei']}) | "
               f"[▶](https://www.youtube.com/watch?v={v['vid']}) |")
for f in cfg.get("fehlend", []): idx.append(f"| {f} | (Video nicht verfügbar) | – | – | – |")
open(os.path.join(OUT, "INHALT.md"), "w", encoding="utf-8", newline="\n").write("\n".join(idx) + "\n")
json.dump(meta, open(os.path.join(OUT, "vortraege.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
std = sum(v["dauer"] for v in vortraege) / 3600
print(f"Vortraege: {len(vortraege)}, {std:.1f} h, groesste Einzeldatei {maxkb} KB")
for v in vortraege[:3] + vortraege[-2:]: print(" ", v["datei"], "|", v["titel"])
