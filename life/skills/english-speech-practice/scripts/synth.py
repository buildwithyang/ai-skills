"""Synthesize a shadowing practice speech with Volcengine seed-tts-2.0.

Reads <out_dir>/listening_dialogue.json (from build.py). Every repeated word or sentence is followed by
silence of 1.1 x its own length + 0.5 s, so the listener can say it aloud without pausing the player.
Writes listening_dialogue.mp3, a timed listening_dialogue.txt, listening_dialogue_cues.json,
listening_dialogue_chapters.json and script-metadata.json. Audio units are cached in <out_dir>/.build/audio.

usage: python3 synth.py <out_dir> [--env-file FILE] [--offline] [--rate-speech -15] [--rate-repeat -22]
                        [--voice-speaker ID] [--voice-coach ID] [--cache DIR]
Credentials: TTS_VOLC_APP_ID and TTS_VOLC_ACCESS_KEY, from the environment or --env-file.
"""
from pathlib import Path
import argparse, base64, concurrent.futures, datetime, hashlib, json, os, re, shutil, subprocess, sys, time, urllib.error, urllib.request, uuid, wave

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build import write_txt  # noqa: E402

LABELS = {"Key words.", "Key word.", "Key sentence.", "Once more.", "Again.", "All three."}
RATE_HZ = 24000
ap = argparse.ArgumentParser()
ap.add_argument("out_dir")
ap.add_argument("--env-file")
ap.add_argument("--offline", action="store_true", help="use cached audio only; fail on a cache miss")
ap.add_argument("--rate-speech", type=int, default=-15)
ap.add_argument("--rate-repeat", type=int, default=-22)
ap.add_argument("--voice-speaker", default="en_male_russell_uranus_bigtts")
ap.add_argument("--voice-coach", default="en_female_authoritative-british_uranus_bigtts")
ap.add_argument("--cache", help="audio cache folder (default <out_dir>/.build/audio)")
args = ap.parse_args()

root = Path(args.out_dir).resolve()
cache = Path(args.cache).resolve() if args.cache else root / ".build/audio"
cache.mkdir(parents=True, exist_ok=True)
FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
sections = json.loads((root / "listening_dialogue.json").read_text())
info_path = root / "script-info.json"
info = json.loads(info_path.read_text()) if info_path.exists() else {"title": "Practice speech", "speaker": sections[0]["turns"][0]["speaker"], "coach": "Coach"}
voices = {info["speaker"]: args.voice_speaker, info["coach"]: args.voice_coach}

config = {k: os.environ.get(k, "") for k in ("TTS_VOLC_APP_ID", "TTS_VOLC_ACCESS_KEY")}
if args.env_file:
    for line in Path(args.env_file).expanduser().read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() in config and not config[key.strip()]:
            config[key.strip()] = value.strip().strip('"').strip("'")
if not args.offline:
    assert all(config.values()), "Missing TTS_VOLC_APP_ID or TTS_VOLC_ACCESS_KEY"

# One synthesis unit = (turn index, speaker, text, cue, rate, silence after it: seconds, or None for a repeat gap)
speeches = [t["text"] for s in sections[:-1] for t in s["turns"] if t["kind"] == "speech"]
units, turns = [], []
for si, s in enumerate(sections):
    for ti, t in enumerate(s["turns"]):
        k = len(turns); turns.append({**t, "chapter": si, "first": ti == 0})
        if t["kind"] == "speech" and si == len(sections) - 1:
            rest, pieces = t["text"], []
            for sp in speeches:
                if not rest.startswith(sp):
                    pieces = []; break
                pieces.append(sp); rest = rest[len(sp):].strip()
            if not pieces:  # not a join of the earlier speeches: split into chunks of about 80 words
                pieces, rest, chunk = [], "", []
                for sent in re.split(r"(?<=[.?!])\s+", t["text"]):
                    chunk.append(sent)
                    if sum(len(c.split()) for c in chunk) >= 80:
                        pieces.append(" ".join(chunk)); chunk = []
                rest = " ".join(chunk)
            units += [(k, t["speaker"], p, t["cue"], args.rate_speech, .7) for p in pieces]
            if rest:
                units.append((k, t["speaker"], rest, t["cue"], args.rate_speech, .4))
        elif t["kind"] == "speech":
            units.append((k, t["speaker"], t["text"], t["cue"], args.rate_speech, .5))
        else:
            for part in re.split(r"(?<=[.?!])\s+", t["text"]):
                units.append((k, t["speaker"], part, t["cue"], args.rate_repeat, .25 if part in LABELS else None))


class ServiceError(Exception):
    pass


def pcm_of(path):
    return subprocess.run([FFMPEG, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(RATE_HZ), "pipe:1"],
                          capture_output=True, check=True).stdout


def synth(u):
    _, speaker, text, cue, rate, _ = u
    settings = {"format": "mp3", "sample_rate": RATE_HZ, "speech_rate": rate, "emotion_scale": 4.0, "loudness_rate": 0}
    req_params = {"text": text, "speaker": voices[speaker], "audio_params": settings,
                  "additions": json.dumps({"explicit_language": "en", "context_texts": [cue]})}
    digest = hashlib.sha256(json.dumps(req_params, sort_keys=True).encode()).hexdigest()[:20]
    target = cache / f"{digest}.mp3"; done = target.with_suffix(".json")
    if target.exists() and done.exists():
        return target
    if args.offline:
        raise ServiceError(f"Not cached (offline): {text[:50]!r}")
    for attempt in range(3):
        try:
            req = urllib.request.Request("https://openspeech.bytedance.com/api/v3/tts/unidirectional",
                data=json.dumps({"user": {"uid": "english-speech-practice"}, "req_params": req_params}).encode(),
                headers={"X-Api-App-Id": config["TTS_VOLC_APP_ID"], "X-Api-Access-Key": config["TTS_VOLC_ACCESS_KEY"],
                         "X-Api-Resource-Id": "seed-tts-2.0", "X-Api-Request-Id": uuid.uuid4().hex, "Content-Type": "application/json"})
            audio = bytearray(); complete = False
            with urllib.request.urlopen(req, timeout=180) as resp:
                for raw in resp:
                    line = raw.decode().strip()
                    if not line or line.startswith("event:"):
                        continue
                    if line.startswith("data:"):
                        line = line[5:].strip()
                    if not line.startswith("{"):
                        continue
                    event = json.loads(line); code = int(event.get("code", 0))
                    if code == 20000000:
                        complete = True; break
                    if code:
                        raise ServiceError(f"TTS service code {code}")
                    if event.get("data"):
                        audio.extend(base64.b64decode(event["data"]))
            if not complete or not audio:
                raise ServiceError("Incomplete or empty audio")
            target.write_bytes(audio); pcm = pcm_of(target)
            assert len(pcm) > 4800, "Audio too short"
            done.write_text(json.dumps({"speaker": speaker, "voice": voices[speaker], "text": text, "rate": rate,
                                        "completed": True, "decoded_frames": len(pcm) // 2}) + "\n")
            return target
        except urllib.error.HTTPError as e:
            print(f"HTTP {e.code}, attempt {attempt + 1}", flush=True)
            if e.code in (401, 403):
                raise ServiceError(f"TTS HTTP {e.code}") from None
        except Exception as e:
            print(f"{type(e).__name__}, attempt {attempt + 1}", flush=True)
        if attempt < 2:
            time.sleep(2 * (attempt + 1))
    raise ServiceError(f"Failed after three attempts: {text[:40]!r}")


with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    paths = list(pool.map(synth, units))
print("synthesized", len(units), "units,", len(set(paths)), "distinct audio files", flush=True)

frames = 0; cues = {}; chapters = []; wavpath = cache / "combined.wav"
with wave.open(str(wavpath), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE_HZ)

    def silence(sec):
        global frames
        n = int(sec * RATE_HZ); w.writeframes(b"\0\0" * n); frames += n

    prev = None
    for (k, speaker, text, cue, rate, after), p in zip(units, paths):
        t = turns[k]
        if k != prev:
            if prev is not None:
                silence(1.2 if t["first"] else .45)
            if t["first"]:
                chapters.append({"part": t["chapter"] + 1, "title": sections[t["chapter"]]["title"],
                                 "title_zh": sections[t["chapter"]]["title_zh"], "start": frames / RATE_HZ})
            cues[k] = {"index": k, "part": t["chapter"] + 1, "speaker": speaker, "voice": voices[speaker],
                       "kind": t["kind"], "start": frames / RATE_HZ, "text": t["text"]}
            prev = k
        pcm = pcm_of(p); w.writeframes(pcm); frames += len(pcm) // 2
        cues[k]["end"] = frames / RATE_HZ
        silence(after if after is not None else len(pcm) / 2 / RATE_HZ * 1.1 + .5)  # room to repeat aloud
for j, c in enumerate(chapters):
    c["end"] = chapters[j + 1]["start"] if j + 1 < len(chapters) else frames / RATE_HZ

mp3 = root / "listening_dialogue.mp3"
subprocess.run([FFMPEG, "-v", "error", "-y", "-i", str(wavpath), "-codec:a", "libmp3lame", "-b:a", "96k",
                "-metadata", f"title={info['title']}: practice speech", "-metadata", "artist=AI voices", str(mp3)], check=True)
wavpath.unlink()
cl = [cues[k] for k in sorted(cues)]
(root / "listening_dialogue_cues.json").write_text(json.dumps(cl, ensure_ascii=False, indent=2) + "\n")
(root / "listening_dialogue_chapters.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=2) + "\n")
(root / "script-metadata.json").write_text(json.dumps({
    "date": datetime.date.today().isoformat(), "voices": voices, "status": "audio_complete",
    "duration_seconds": frames / RATE_HZ, "sample_rate": RATE_HZ, "frames": frames,
    "settings": {"format": "mp3", "speech_rate": {"speech": args.rate_speech, "repeat": args.rate_repeat}, "emotion_scale": 4.0, "loudness_rate": 0},
    "repeat_gap": "each repeated word or sentence is followed by silence of 1.1 x its length + 0.5 s",
    "units": len(units), "provider": "Volcengine seed-tts-2.0", "auditory_review": False}, indent=2) + "\n")
write_txt(root, sections, info, [c["start"] for c in cl])

# Checks: full decode, cue order, chapters, unusual pace
decode = subprocess.run([FFMPEG, "-v", "error", "-i", str(mp3), "-f", "null", "-"], capture_output=True, text=True)
ordered = all(c["end"] > c["start"] for c in cl) and all(a["end"] <= b["start"] + 1e-6 for a, b in zip(cl, cl[1:]))
contiguous = all(abs(a["end"] - b["start"]) < 1e-6 for a, b in zip(chapters, chapters[1:]))
pace = []
for u, p in zip(units, paths):
    sec = json.loads(p.with_suffix(".json").read_text())["decoded_frames"] / RATE_HZ
    pace.append((sec / max(len(u[2]), 1), round(sec, 1), u[1], u[2][:60]))
pace = sorted(set(pace))
stamp = lambda x: f"{int(x) // 60:02d}:{int(x) % 60:02d}"
print(json.dumps({"duration": stamp(frames / RATE_HZ), "mp3_bytes": mp3.stat().st_size, "decode_ok": decode.returncode == 0 and not decode.stderr.strip(),
                  "cues": len(cl), "cues_ordered": ordered, "chapters_contiguous": contiguous,
                  "chapters": [(c["part"], stamp(c["start"]), c["title_zh"]) for c in chapters]}, ensure_ascii=False, indent=1))
print("fastest units (s/char):", [(round(a, 3), b, c, d) for a, b, c, d in pace[:3]])
print("slowest units (s/char):", [(round(a, 3), b, c, d) for a, b, c, d in pace[-3:]])
