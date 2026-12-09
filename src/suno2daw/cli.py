"""Command line: ``suno2daw run|analyze|ears|compare``."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="suno2daw", description=__doc__)
    ap.add_argument("--version", action="version", version=f"suno2daw {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="song (or stems) -> MIDI -> SoundCraft session + Claude Code project")
    r.add_argument("song", nargs="?", type=Path, help="the mixed song (wav/mp3/flac); optional with --stems")
    r.add_argument("-o", "--out", type=Path, required=True, help="output project folder")
    r.add_argument("--stems", type=Path, help="folder of stems to use instead of separating the song")
    r.add_argument("--bpm", type=float, help="tempo override (when detection picks half or double time)")
    r.add_argument("--snap-key", action="store_true", help="move out-of-key notes to the nearest scale tone")
    r.add_argument("--quantize", type=float, default=1.0, metavar="0..1", help="quantize strength (default 1)")
    r.add_argument("--parts", help="comma list of parts to transcribe: drums,bass,piano,guitar,other,vocals")
    r.add_argument("--no-vocal-audio", action="store_true", help="mute the vocal stem too")
    r.add_argument("--soundcraft", help="path to soundcraft-cli (default: found on PATH)")
    r.add_argument("--no-render", action="store_true", help="write the steps without building the session")
    r.add_argument("--model", default="htdemucs_6s", help="Demucs model (default htdemucs_6s)")
    r.add_argument("--stem-gate", type=float, default=-30.0, metavar="DB",
                   help="skip stems quieter than this relative to the mix (default -30)")
    r.add_argument("--keep-bleed", action="store_true", help="don't remove notes that bleed between stems")

    a = sub.add_parser("analyze", help="tempo, downbeat and key of a song")
    a.add_argument("song", type=Path)
    a.add_argument("--drums", type=Path, help="drum stem, for a steadier beat grid")
    a.add_argument("--bpm", type=float)

    e = sub.add_parser("ears", help="loudness, tonal balance and width of a render (JSON)")
    e.add_argument("audio", type=Path)

    c = sub.add_parser("compare", help="compare a render with a reference: what to change")
    c.add_argument("render", type=Path)
    c.add_argument("reference", type=Path)
    c.add_argument("--json", action="store_true")

    args = ap.parse_args(argv)
    try:
        if args.cmd == "run":
            from .pipeline import Options, run
            opt = Options(
                out=args.out, mix=args.song, stems=args.stems, bpm=args.bpm, snap_to_key=args.snap_key,
                quantize_strength=args.quantize,
                parts=set(args.parts.split(",")) if args.parts else None,
                keep_vocal_audio=not args.no_vocal_audio, soundcraft_cli=args.soundcraft,
                render=not args.no_render, demucs_model=args.model,
                stem_gate_db=args.stem_gate, remove_bleed=not args.keep_bleed,
                log=lambda m: print(m, file=sys.stderr),
            )
            report = run(opt)
            print(json.dumps(report, indent=2))
            print(f"\nDone. Open the project with Claude Code:\n  cd {args.out} && claude", file=sys.stderr)
        elif args.cmd == "analyze":
            from .analyze import analyze
            res = analyze(args.song, drums=args.drums, bpm=args.bpm)
            print(json.dumps(res.__dict__, indent=2))
        elif args.cmd == "ears":
            from .ears import analyse
            print(json.dumps(analyse(args.audio).as_dict(), indent=2))
        elif args.cmd == "compare":
            from .ears import compare
            res = compare(args.render, args.reference)
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print(f"render {res['render']['lufs']} LUFS vs reference {res['reference']['lufs']} LUFS")
                print("band balance vs reference (dB): " +
                      ", ".join(f"{k} {v:+.1f}" for k, v in res["band_diff_db"].items()))
                for n in res["notes"]:
                    print(f"- {n}")
    except (RuntimeError, ValueError, FileNotFoundError) as err:
        print(f"suno2daw: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
