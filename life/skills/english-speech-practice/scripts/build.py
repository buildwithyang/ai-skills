"""Build a shadowing practice script from <out_dir>/parts.json (and optional <out_dir>/notes.md).

Writes <out_dir>/listening_dialogue.json and <out_dir>/listening_dialogue.txt.
Each part becomes five turns: the speaker's short speech, the coach's key words (each said twice),
the coach's key sentence (twice), the speaker modelling one sentence slowly, and the coach saying it again.
A last part joins all speeches plus the closing line, for shadowing the whole talk.

usage: python3 build.py <out_dir>
"""
from pathlib import Path
import json, re, sys

SPEECH = "Speak as a student giving a clear, simple talk in natural British English. Slow, steady pace. Leave a short pause after every sentence. Stress the key words slightly. Do not read any stage directions."
COACH = "Sound like a friendly pronunciation coach. Say each key word or key sentence slowly and clearly. Leave a clear pause after each one so the listener can repeat it."
MODEL = "Say this sentence slowly and clearly, as a model for a learner to repeat. Pause briefly between the parts."


def build(out: Path):
    spec = json.loads((out / "parts.json").read_text())
    speaker, coach = spec.get("speaker", "Speaker"), spec.get("coach", "Coach")
    parts = spec["parts"]
    for p in parts:
        missing = {"title", "title_zh", "speech", "words", "sentence", "model"} - p.keys()
        assert not missing, f"part {p.get('title')!r} lacks {sorted(missing)}"
        for s in (p["sentence"], p["model"]):
            assert re.search(r"[.?!]$", s.strip()), f"end the sentence with . ? or !: {s!r}"
    sections = []
    for p in parts:
        words = [w.rstrip(".") for w in p["words"]]
        sections.append({"title": p["title"], "title_zh": p["title_zh"], "turns": [
            {"speaker": speaker, "kind": "speech", "text": p["speech"], "cue": SPEECH},
            {"speaker": coach, "kind": "repeat", "text": "Key words. " + " ".join(f"{w}. {w}." for w in words), "cue": COACH},
            {"speaker": coach, "kind": "repeat", "text": f"Key sentence. {p['sentence']} Once more. {p['sentence']}", "cue": COACH},
            {"speaker": speaker, "kind": "repeat", "text": p["model"], "cue": MODEL},
            {"speaker": coach, "kind": "repeat", "text": f"Again. {p['model']}", "cue": COACH},
        ]})
    whole = " ".join(p["speech"] for p in parts) + (" " + spec["closing"] if spec.get("closing") else "")
    sections.append({"title": "The whole speech, without stops", "title_zh": "完整演讲(不停顿, 用来跟读)",
                     "turns": [{"speaker": speaker, "kind": "speech", "text": whole, "cue": SPEECH}]})
    meta = {"title": spec["title"], "speaker": speaker, "coach": coach}
    (out / "listening_dialogue.json").write_text(json.dumps(sections, ensure_ascii=False, indent=1) + "\n")
    (out / "script-info.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1) + "\n")
    write_txt(out, sections, meta)

    text = " ".join(t["text"] for s in sections for t in s["turns"]).lower()
    print(f"parts {len(parts)} + whole speech ({len(whole.split())} words)")
    for p in parts:
        n = len(p["speech"].split())
        print(f"  {n:4d} words  {p['title']}" + ("   <- over 120, split it" if n > 120 else ""))
    print("key word counts:", ", ".join(f"{w.lower()}={text.count(w.lower())}" for p in parts for w in p["words"]))


def write_txt(out: Path, sections, meta, stamps=None):
    """stamps: optional list of start times (seconds), one per turn in order."""
    stamp = lambda x: f"[{int(x) // 60:02d}:{int(x) % 60:02d}] "
    lines = [f"{meta['title']}: a practice speech in simple English",
             f"{meta['speaker']}: the speaker. {meta['coach']}: repeats the key words and key sentences.",
             "After each repeated word or sentence there is a silent gap: say it aloud.", ""]
    k = 0
    for i, s in enumerate(sections, 1):
        head = stamp(stamps[k]) if stamps else ""
        lines += [f"PART {i} {head}{s['title']}  ·  {s['title_zh']}", ""]
        for t in s["turns"]:
            tag = " (repeat)" if t["speaker"] == meta["speaker"] and t["kind"] == "repeat" else ""
            lines += [f"{stamp(stamps[k]) if stamps else ''}{t['speaker']}{tag}: {t['text']}", ""]
            k += 1
    notes = out / "notes.md"
    if notes.exists():
        lines += ["", "=" * 60, "NOT READ ALOUD  ·  不朗读", "=" * 60, "", notes.read_text().strip(), ""]
    (out / "listening_dialogue.txt").write_text("\n".join(lines))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(Path(sys.argv[1]).resolve())
