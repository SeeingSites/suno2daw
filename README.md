# suno2daw

Turn an AI-generated song into something you can produce: stems, clean MIDI, and an editable
[SoundCraft](https://github.com/storytold/soundcraft) session that Claude (or you) can arrange, re-sound
and mix through SoundCraft's MCP server.

```
song.mp3 ─► stems ─► tempo / downbeat / key ─► MIDI per part ─► bleed removal ─► cleanup ─► SoundCraft session ─► Claude producer loop
            Demucs   librosa beat grid        Basic Pitch +     across stems,     grid,      instruments, buses,     MCP: edit, mix, bounce,
            + gate   + downbeat + key          drum detector     silent stems out  overtones  reference tracks        `suno2daw compare`
```

Built for songs from Suno and other generators, but it works on any fixed-tempo song. Not affiliated with
Suno or ArtCraft.

## What you get

`suno2daw run song.mp3 -o my-song/` writes a folder that is also a ready-to-open Claude Code project:

| File | What it is |
|---|---|
| `song.scraft` | SoundCraft session: one instrument track per part, playing the cleaned MIDI through built-in synths; a plate-reverb bus; every original stem plus the original mix on muted `Ref` tracks, lined up with the MIDI; the real vocal on an audible `Vocals` track |
| `midi/*.mid`, `midi/raw/*.mid` | Cleaned MIDI per part (on the session's grid), and the same before cleanup |
| `analysis.json` | Tempo, first downbeat, key and confidence |
| `session.steps` | The SoundCraft commands that built the session, one per line. Edit and rebuild with `soundcraft-cli script session.steps --save song.scraft` |
| `renders/preview.wav` | A first render of the rebuilt song |
| `CLAUDE.md`, `producer-checklist.md` | A producer brief for Claude: the song's facts, the workflow, and a verified SoundCraft command cheat sheet |
| `.mcp.json` | SoundCraft's MCP server, confined to this folder (it can't read or write anywhere else) |

Then:

```sh
cd my-song && claude
> Fix the bass transcription against Ref Bass, give the keys a warmer patch, and get the mix within 1 LU of the original.
```

Claude can't listen, so it uses `suno2daw compare renders/x.wav <original>`. That reports loudness
(ITU BS.1770, matching SoundCraft's own meter), tonal balance in six bands and stereo width against the
original, with plain-language notes like "air band +4.7 dB vs reference (too much)".

## Install

Python 3.10 or 3.11 (Basic Pitch's dependencies don't support 3.12+ yet).

```sh
pip install "suno2daw[all] @ git+https://github.com/SeeingSites/suno2daw"   # with Basic Pitch and Demucs
# or: pip install "suno2daw[transcribe]" ... and bring your own stems (skip Demucs/PyTorch)
```

SoundCraft (Rust 1.95+; on Linux also `libasound2-dev`):

```sh
./scripts/install-soundcraft.sh        # clones storytold/soundcraft and builds soundcraft-cli into ~/.cargo/bin
```

Without `soundcraft-cli` on your PATH, `suno2daw` still writes the MIDI and `session.steps`. Build the
session later with `soundcraft-cli script session.steps --save song.scraft`.

## Usage

```sh
suno2daw run song.mp3 -o out/                    # separate, transcribe, build, render
suno2daw run --stems suno-stems/ -o out/         # use stems you already have (generator stem export)
suno2daw run song.wav -o out/ --bpm 87           # override tempo when detection picks half or double time
suno2daw run song.wav -o out/ --snap-key         # move out-of-key notes to the nearest scale tone
suno2daw run song.wav -o out/ --parts drums,bass # only some parts
suno2daw run song.wav -o out/ --quantize 0.7     # 70 % quantize, keeps some feel
suno2daw run song.wav -o out/ --stem-gate -40    # keep quieter stems (default skips < -30 dB vs the mix)
suno2daw analyze song.wav                        # tempo, downbeat, key
suno2daw ears render.wav                         # loudness, balance, width as JSON
suno2daw compare render.wav original.wav         # what to change to match the original
```

Stems are recognised by filename: `drums`, `bass`, `vocals`/`vox`, `piano`/`keys`, `guitar`,
`other`/`synth`/`pad`/`strings`. Demucs (`htdemucs_6s`) produces exactly those names.

| Part | Transcribed with | Cleanup | Plays on |
|---|---|---|---|
| drums | band-split onset detector, General MIDI notes (36 kick, 38 snare, 42/46 hats) | 1/16 grid, duplicates merged | `drum_synth` |
| bass | Basic Pitch, split at re-attacks | octave ghosts removed, one note at a time (lowest) | `subtractive_synth` |
| piano, guitar, other | Basic Pitch, split at re-attacks | overtones removed, fragments joined, 1/16 grid | `subtractive_synth` |
| vocals | Basic Pitch with stricter onsets → "Vocal Melody" | one note at a time (highest) | `subtractive_synth`; the real vocal audio stays in the session |

Instruments, ranges, levels and sends per part are in `src/suno2daw/roles.py`.

## How well it works

`bench/synthetic.py` renders a known 16-bar arrangement (drums, bass, keys, synth arp, lead line at
104 BPM, starting 0.73 s in) to stems with SoundCraft. It then runs the pipeline and scores the MIDI
note by note: pitch must match exactly and the onset must be within 1/8 beat. There are two modes.

**From stems** (`--stems`, the best case: clean, isolated parts):

| | Raw F1 | After cleanup F1 | Precision | Recall |
|---|---|---|---|---|
| Drums | 0.91 | 0.91 | 0.99 | 0.83 |
| Bass | 0.55 | 0.76 | 0.82 | 0.71 |
| Keys (chords) | 0.84 | 0.97 | 0.94 | 1.00 |
| Synth arp | 0.81 | 1.00 | 1.00 | 1.00 |
| Lead line | 0.96 | 0.96 | 1.00 | 0.93 |

**From one mixed file** (`--from-mix`: the stems are summed and the full pipeline runs, Demucs
included, as it would on a real song):

| | After cleanup F1 | Precision | Recall |
|---|---|---|---|
| Drums | 0.91 | 0.99 | 0.83 |
| Bass | 0.76 | 0.77 | 0.75 |
| Keys | 0.65 | 0.70 | 0.61 |
| All pitched parts pooled (was each note captured by *some* track?) | 0.72 | 0.71 | 0.72 |

In both modes tempo comes out at 104.0 BPM and the first downbeat within 0.03 s. In from-mix mode
Demucs put the synth arp and the lead into its one "other" stem, which is why the pooled score is the
fair number for those two parts. The empty `guitar` and `vocals` stems (about 45-50 dB under the mix)
were skipped instead of producing hundreds of phantom notes. Demucs varies a little from run to run.

Two steps exist because of what separation does to transcription:
- **Stem gate:** stems more than 30 dB under the mix are skipped (`--stem-gate`). Without it, the
  vocal stem of an instrumental becomes a track of invented notes.
- **Bleed removal:** when one pitch starts at the same moment in two stems, the copy whose fundamental
  is more than 12 dB quieter in its own stem's audio is dropped (`--keep-bleed` turns this off). Notes
  with no energy at their pitch, 15 dB under the stem's median note, are also dropped. Real
  doublings at similar levels survive.

Real songs are denser than this benchmark, so plan on a correction pass. Fixing transcription against
the `Ref` stems is the first item in the producer checklist for that reason.

Known weak spots:
- phantom notes an octave *below* real ones in busy stems. Their measured energy looks like a real
  note's, so no rule removes them yet.
- hi-hats that land exactly on a snare are dropped.
- bass notes re-struck while the previous one is still ringing are sometimes merged.
- tempo changes aren't supported: the grid is one fixed tempo, which suits most generated songs.

Separation of the 41 s benchmark took 16 s on a 4-core cloud CPU (htdemucs_6s, one shift), so about
0.4x the song's length plus model start-up. A GPU is much faster. The first run downloads about 80 MB of model weights from `dl.fbaipublicfiles.com`.

## Tests

```sh
pip install -e ".[transcribe,dev]"
pytest                                                      # unit tests, a few seconds
SOUNDCRAFT_CLI=$(which soundcraft-cli) pytest tests/test_benchmark.py   # the benchmark, ~30 s
SUNO2DAW_FROM_MIX=1 SOUNDCRAFT_CLI=$(which soundcraft-cli) pytest tests/test_benchmark.py  # + Demucs, ~1.5 min
```

## Notes

- **Rights:** check that your generator's terms give you rights to its output before releasing
  anything made from it.
- **SoundCraft** is pre-alpha. The headless parts used here (MIDI import, instruments, inserts, sends,
  bounce, MCP) work well. Its own audio-to-MIDI is monophonic, which is why this tool exists.
- SoundCraft is a Pro Tools-style linear DAW: you arrange on a timeline, and there is no clip-launching
  session view.

## License

MIT. Uses [Basic Pitch](https://github.com/spotify/basic-pitch) (Apache-2.0),
[Demucs](https://github.com/facebookresearch/demucs) (MIT), [librosa](https://librosa.org) (ISC) and
drives [SoundCraft](https://github.com/storytold/soundcraft) (MIT or Apache-2.0).
