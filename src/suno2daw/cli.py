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

    i = sub.add_parser("inspect", help="session summary: tracks, clip ids, instruments, inserts (JSON)")
    i.add_argument("session", type=Path)
    i.add_argument("--full", action="store_true", help="SoundCraft's complete session JSON")

    n = sub.add_parser("notes", help="every note of one track's MIDI clips (JSON, 480 ticks per beat)")
    n.add_argument("session", type=Path)
    n.add_argument("track")

    ed = sub.add_parser("edit", help="run SoundCraft commands on a session and save it (backed up first)")
    ed.add_argument("session", type=Path)
    ed.add_argument("commands", nargs="+", metavar="'id={json}'",
                    help="e.g. 'mix.volume={\"tracks\":[\"Bass\"],\"db\":-4}'")
    ed.add_argument("--bounce", type=Path, help="render the result to this file")

    u = sub.add_parser("undo", help="restore the session as it was before the last edit")
    u.add_argument("session", type=Path)

    b = sub.add_parser("bundle", help="pack a session and its audio into one .scraftz (for SoundCraft in the browser)")
    b.add_argument("session", type=Path)
    b.add_argument("-o", "--out", type=Path, help="output file (default: next to the session, .scraftz)")

    sub.add_parser("commands", help="every SoundCraft command id with its parameters")
    sub.add_parser("doctor", help="check the installation")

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
        elif args.cmd == "inspect":
            from .session import inspect
            print(json.dumps(inspect(args.session, full=args.full), indent=2))
        elif args.cmd == "notes":
            from .session import notes
            print(json.dumps(notes(args.session, args.track), indent=2))
        elif args.cmd == "edit":
            from .session import edit
            print(json.dumps(edit(args.session, args.commands, bounce=args.bounce), indent=2))
        elif args.cmd == "undo":
            from .session import undo
            print(f"restored {args.session} from {undo(args.session).name}")
        elif args.cmd == "bundle":
            from .session import bundle
            print(json.dumps(bundle(args.session, args.out), indent=2))
        elif args.cmd == "commands":
            import subprocess
            from .session import find_cli
            subprocess.run([find_cli(), "commands"], check=True)
        elif args.cmd == "doctor":
            return doctor()
    except (RuntimeError, ValueError, FileNotFoundError) as err:
        print(f"suno2daw: {err}", file=sys.stderr)
        return 1
    return 0


def doctor() -> int:
    """Report what is installed, so a person or an agent can see what is missing."""
    import importlib.util
    import platform
    import subprocess
    ok = True

    def line(good: bool, what: str, fix: str = "") -> None:
        nonlocal ok
        ok &= good
        print(f"[{'ok' if good else 'MISSING'}] {what}" + ("" if good or not fix else f"  ->  {fix}"))

    print(f"suno2daw {__version__}, Python {platform.python_version()} on {platform.system()} {platform.machine()}")
    line(sys.version_info[:2] in ((3, 10), (3, 11)), "Python 3.10 or 3.11", "Basic Pitch needs 3.10/3.11")
    line(importlib.util.find_spec("basic_pitch") is not None, "Basic Pitch (pitched transcription)",
         "pip install 'suno2daw[transcribe]'")
    line(importlib.util.find_spec("demucs") is not None, "Demucs (stem separation)",
         "pip install 'suno2daw[separate]', or always pass --stems")
    from .session import find_cli
    try:
        cli = find_cli()
        ver = subprocess.run([cli, "--version"], capture_output=True, text=True).stdout.strip()
        line(True, f"SoundCraft CLI: {cli} ({ver})")
    except RuntimeError as e:
        line(False, "SoundCraft CLI", str(e))
    import os
    models = os.environ.get("SUNO2DAW_MODELS")
    if models:
        # Hugging Face stores weights as hash-named blobs: count real files over 10 MB.
        weights = [f for f in Path(models).rglob("*")
                   if f.is_file() and not f.is_symlink() and f.stat().st_size > 10_000_000]
        line(bool(weights), f"Demucs weights bundled in {models} ({len(weights)} files)",
             "they download on first use (Hugging Face or dl.fbaipublicfiles.com)")
    print("ready" if ok else "not ready: fix the MISSING lines above")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
