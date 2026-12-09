"""Synthetic benchmark: known MIDI -> rendered stems (SoundCraft) -> suno2daw -> score against the truth.

    python bench/synthetic.py --soundcraft /path/to/soundcraft-cli --work /tmp/bench

Writes a 16-bar arrangement (drums, bass, keys, synth arp, lead "vocal" line) at 104 BPM, renders every
part to its own stem with SoundCraft's built-in instruments, starting OFFSET seconds in (so the first
downbeat is not at 0), runs the full suno2daw pipeline on those stems and prints note-level precision,
recall and F1 for each part. A note counts as found when its pitch matches and its onset is within
TOL beats (an eighth of a beat by default) on the session grid.

This is an easy case (clean synthesized stems, no separation bleed). It measures the transcription and
cleanup stages, and catches regressions in tempo, downbeat and grid alignment.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from suno2daw.notes import DRUM_CHANNEL, PPQ, BeatNote, write_midi  # noqa: E402

BPM = 104.0
OFFSET = 0.73  # seconds of silence before the first downbeat
BARS = 16
PROG = [(57, "min"), (53, "maj"), (48, "maj"), (55, "maj")]  # Am F C G
TOL = 0.125


def chord(root: int, kind: str) -> list[int]:
    return [root, root + (3 if kind == "min" else 4), root + 7]


def song() -> dict[str, list[BeatNote]]:
    parts: dict[str, list[BeatNote]] = {k: [] for k in ("Drums", "Bass", "Keys", "Synth", "Vocal")}
    lead_phrase = [(0, 1.5, 0), (1.5, 0.5, 2), (2, 1, 4), (3, 1, 2), (4, 2, 0), (6, 1, -1), (7, 1, -3)]
    for b in range(BARS):
        o = b * 4.0
        root, kind = PROG[b % 4]
        tones = chord(root, kind)
        d = parts["Drums"]
        for beat in (0, 2):
            d.append(BeatNote(o + beat, o + beat + 0.25, 36, 112))
        if b % 2 == 1:
            d.append(BeatNote(o + 2.5, o + 2.75, 36, 96))
        for beat in (1, 3):
            d.append(BeatNote(o + beat, o + beat + 0.25, 38, 110))
        for e in range(8):
            pitch = 46 if (e == 7 and b % 4 == 3) else 42
            d.append(BeatNote(o + e / 2, o + e / 2 + 0.25, pitch, 80 if e % 2 == 0 else 64))
        bass_rhythm = [(0, 0.75), (1, 0.5), (1.5, 0.5), (2, 0.75), (3, 0.5), (3.5, 0.5)]
        for i, (s, l) in enumerate(bass_rhythm):
            p = root - 24 + (12 if i == 4 else 0)
            parts["Bass"].append(BeatNote(o + s, o + s + l, p, 104))
        for s in (0, 1.5, 2.5):
            for p in tones:
                parts["Keys"].append(BeatNote(o + s, o + s + (1.25 if s == 0 else 0.75), p, 88))
        for i in range(8):
            p = tones[i % 3] + 12
            parts["Synth"].append(BeatNote(o + i / 2, o + i / 2 + 0.45, p, 76))
        if b % 2 == 0 and b < BARS - 1:
            for s, l, step in lead_phrase:
                scale = [57, 59, 60, 62, 64, 65, 67, 69, 71, 72]  # A minor from A3
                idx = 4 + step + (b // 2) % 2
                parts["Vocal"].append(BeatNote(o + s, o + s + l * 0.9, scale[max(0, min(9, idx))] + 12, 100))
    return parts


INSTRUMENTS = {
    "Drums": ("drum_synth", {}),
    "Bass": ("subtractive_synth", {"cutoff": 900.0, "amp_sustain": 80.0, "amp_release": 40.0}),
    "Keys": ("subtractive_synth", {"cutoff": 3500.0, "amp_decay": 700.0, "amp_sustain": 50.0, "amp_release": 150.0}),
    "Synth": ("subtractive_synth", {"cutoff": 5000.0, "amp_decay": 300.0, "amp_sustain": 40.0, "amp_release": 100.0}),
    "Vocal": ("subtractive_synth", {"cutoff": 2500.0, "osc_mix": 0.0, "amp_attack": 15.0, "amp_release": 80.0}),
}


def render_stems(cli: str, work: Path, parts: dict[str, list[BeatNote]]) -> Path:
    truth = work / "truth"
    stems = work / "stems"
    stems.mkdir(parents=True, exist_ok=True)
    lines = [f'event.tempo {{"bpm":{BPM}}}']
    for name, notes in parts.items():
        ch = DRUM_CHANNEL if name == "Drums" else 0
        mid = write_midi(truth / f"{name}.mid", notes, BPM, name=name, channel=ch)
        plugin, params = INSTRUMENTS[name]
        lines.append(f"file.import_midi {json.dumps({'path': str(mid), 'at': {'seconds': OFFSET}})}")
        lines.append(f"mix.instrument {json.dumps({'track': name, 'plugin': plugin, 'params': params})}")
    end = OFFSET + (BARS * 4 + 2) * 60 / BPM
    lines.append("file.bounce_stems " + json.dumps({"dir": str(stems), "end": {"seconds": end}}))
    script = work / "render.steps"
    script.write_text("\n".join(lines) + "\n")
    proc = subprocess.run([cli, "script", str(script)], capture_output=True, text=True,
                          env={**__import__("os").environ, "SOUNDCRAFT_NO_PREFS": "1"})
    if proc.returncode:
        raise SystemExit(proc.stdout + proc.stderr)
    return stems


def f1(ref: list[BeatNote], est: list[BeatNote], shift: float) -> dict:
    used, hit = set(), 0
    for r in ref:
        for i, e in enumerate(est):
            if i not in used and e.pitch == r.pitch and abs(e.start - (r.start + shift)) <= TOL:
                used.add(i)
                hit += 1
                break
    p = hit / len(est) if est else 0.0
    rc = hit / len(ref) if ref else 0.0
    return {"ref": len(ref), "est": len(est), "precision": round(p, 3), "recall": round(rc, 3),
            "f1": round(2 * p * rc / (p + rc), 3) if p + rc else 0.0}


def read_beats(path: Path) -> list[BeatNote]:
    import mido
    mid = mido.MidiFile(path)
    out, on = [], {}
    for tr in mid.tracks:
        t = 0
        for m in tr:
            t += m.time
            if m.type == "note_on" and m.velocity:
                on[m.note] = (t, m.velocity)
            elif m.type in ("note_off", "note_on") and m.note in on:
                s, v = on.pop(m.note)
                out.append(BeatNote(s / mid.ticks_per_beat, t / mid.ticks_per_beat, m.note, v))
    return sorted(out, key=lambda n: (n.start, n.pitch))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--soundcraft", required=True)
    ap.add_argument("--work", type=Path, required=True)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    args.work.mkdir(parents=True, exist_ok=True)
    parts = song()
    stems = render_stems(args.soundcraft, args.work, parts)

    from suno2daw.pipeline import Options, run
    out = args.work / "project"
    report = run(Options(out=out, stems=stems, soundcraft_cli=args.soundcraft, log=lambda m: print(m, file=sys.stderr)))
    a = report["analysis"]
    results = {"tempo": {"truth": BPM, "detected": a["bpm"]},
               "first_downbeat": {"truth": OFFSET, "detected": a["first_downbeat"]},
               "key": a["key"], "parts": {}}
    shift = 4.0  # suno2daw's one-bar lead-in
    for p in report["parts"]:
        name = Path(p["stem"]).stem.split(" - ")[-1]
        if not p["midi"] or name not in parts:
            continue
        results["parts"][name] = {
            "raw": f1(parts[name], read_beats(out / "midi" / "raw" / Path(p["midi"]).name), shift),
            "clean": f1(parts[name], read_beats(Path(p["midi"])), shift),
        }
    if args.json:
        print(json.dumps(results, indent=2))
        return
    print(f"tempo {a['bpm']} (truth {BPM}); first downbeat {a['first_downbeat']}s (truth {OFFSET}); key {a['key']}")
    print(f"{'part':8} {'raw F1':>7} {'clean F1':>9} {'clean P':>8} {'clean R':>8}  notes ref/est")
    for name, r in results["parts"].items():
        c = r["clean"]
        print(f"{name:8} {r['raw']['f1']:7.2f} {c['f1']:9.2f} {c['precision']:8.2f} {c['recall']:8.2f}  "
              f"{c['ref']}/{c['est']}")


if __name__ == "__main__":
    main()
