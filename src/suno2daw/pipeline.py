"""The whole run: song -> stems -> analysis -> MIDI -> SoundCraft session -> Claude Code project folder."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from string import Template

import numpy as np
import soundfile as sf

from . import analyze as an
from .bleed import PitchEnergy, drop_weak, remove_bleed, stem_level_db
from .build import Part, SessionPlan, audio_offset_seconds, find_soundcraft_cli, lead_in_beats, run_script
from .clean import clean_part, retime
from .notes import DRUM_CHANNEL, write_midi
from .roles import find_stems, role_of
from .transcribe import transcribe


@dataclass
class Options:
    out: Path
    mix: Path | None = None
    stems: Path | None = None
    bpm: float | None = None
    snap_to_key: bool = False
    quantize_strength: float = 1.0
    parts: set[str] | None = None  # only these roles (e.g. {"drums", "bass"})
    keep_vocal_audio: bool = True
    soundcraft_cli: str | None = None
    render: bool = True
    demucs_model: str = "htdemucs_6s"
    stem_gate_db: float = -30.0  # skip stems this far below the mix
    remove_bleed: bool = True
    log: callable = print
    extra: dict = field(default_factory=dict)


def _sum_stems(stems: dict[str, Path], dest: Path) -> Path:
    data, sr = [], None
    for p in stems.values():
        x, r = sf.read(str(p), always_2d=True)
        if sr is None:
            sr = r
        if r != sr:
            raise ValueError(f"stems have different sample rates ({p})")
        data.append(x[:, :2] if x.shape[1] >= 2 else np.repeat(x, 2, axis=1))
    n = max(len(x) for x in data)
    mix = np.sum([np.pad(x, ((0, n - len(x)), (0, 0))) for x in data], axis=0)
    peak = np.max(np.abs(mix)) or 1.0
    sf.write(str(dest), mix / max(1.0, peak), sr)
    return dest


def run(opt: Options) -> dict:
    out = opt.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    log = opt.log

    # 1. Stems.
    if opt.stems:
        stem_dir = opt.stems.resolve()
        log(f"using stems in {stem_dir}")
    else:
        if not opt.mix:
            raise ValueError("give a song file, or --stems with a folder of stems")
        from .separate import separate
        log(f"separating {opt.mix.name} with Demucs ({opt.demucs_model}); this takes a few minutes on CPU")
        stem_dir = separate(opt.mix, out / "separated", model=opt.demucs_model)
    stems = find_stems(stem_dir)
    if opt.parts:
        stems = {k: v for k, v in stems.items() if k.split(":")[0] in opt.parts}
    if not stems:
        raise ValueError(f"no stems recognised in {stem_dir} (names should say drums, bass, vocals, ...)")
    log("stems: " + ", ".join(f"{k}={v.name}" for k, v in stems.items()))
    mix = opt.mix.resolve() if opt.mix else _sum_stems(stems, out / "stems_sum.wav")

    # 2. Analysis.
    drums = next((p for k, p in stems.items() if k.startswith("drums")), None)
    harmony = [p for k, p in stems.items() if k.split(":")[0] in ("bass", "piano", "guitar", "other")]
    a = an.analyze(mix, drums=drums, harmony=harmony or None, bpm=opt.bpm)
    a.save(out / "analysis.json")
    log(f"tempo {a.bpm:.2f} BPM, key {a.key} (confidence {a.key_confidence:.2f}), "
        f"first downbeat at {a.first_downbeat:.3f}s")

    # 3. Skip stems that hold only residue (the vocal stem of an instrumental, say).
    levels = {k: stem_level_db(p, mix) for k, p in stems.items()}
    gated = {k for k, db in levels.items() if db < opt.stem_gate_db}
    for k in sorted(gated):
        log(f"  skipping {k}: {levels[k]:.1f} dB below the mix (gate {opt.stem_gate_db:.0f} dB)")
    stems = {k: p for k, p in stems.items() if k not in gated}

    # 4. Transcribe every part, then remove bleed between stems, then clean each part.
    lead = lead_in_beats(a)
    parts = [Part(key, role_of(key), None, stem) for key, stem in stems.items()]
    raw: dict[str, list] = {}
    for part in parts:
        if part.role.transcriber != "none":
            raw[part.key] = transcribe(part.stem, part.role)
    pitched = {k: v for k, v in raw.items() if role_of(k).transcriber != "drums"}
    if opt.remove_bleed and pitched:
        energies = {k: PitchEnergy(stems[k]) for k in pitched}
        if len(pitched) > 1:
            pitched, dropped = remove_bleed(pitched, energies)
            if any(dropped.values()):
                log("  bleed removed: " + ", ".join(f"{k} -{n}" for k, n in dropped.items() if n))
        for k in pitched:
            pitched[k], n_weak = drop_weak(pitched[k], energies[k])
            if n_weak:
                log(f"  {k}: dropped {n_weak} notes with no energy at their pitch")
        raw.update(pitched)
    for part in parts:
        if part.key not in raw:
            continue
        role, notes = part.role, raw[part.key]
        ch = DRUM_CHANNEL if role.transcriber == "drums" else 0
        write_midi(out / "midi" / "raw" / f"{part.track_name}.mid", retime(notes, a, lead), a.bpm,
                   name=part.track_name, channel=ch)
        cleaned = clean_part(notes, role, a, lead, snap_to_key=opt.snap_to_key, strength=opt.quantize_strength)
        part.midi = write_midi(out / "midi" / f"{part.track_name}.mid", cleaned, a.bpm,
                               name=part.track_name, channel=ch)
        part.notes = len(cleaned)
        log(f"  {part.track_name}: {len(notes)} raw notes -> {len(cleaned)} after cleanup")

    # 5. Session.
    plan = SessionPlan(a, parts, mix=mix, keep_vocal_audio=opt.keep_vocal_audio)
    script = plan.write_script(out / "session.steps")
    report = {
        "analysis": json.loads((out / "analysis.json").read_text()),
        "audio_offset_seconds": round(audio_offset_seconds(a), 4),
        "skipped_stems": {k: round(levels[k], 1) for k in sorted(gated)},
        "parts": [{"part": p.key, "track": p.track_name, "stem": str(p.stem), "notes": p.notes,
                   "midi": str(p.midi) if p.midi else None} for p in parts],
        "script": str(script),
    }
    cli = find_soundcraft_cli(opt.soundcraft_cli)
    if cli and opt.render:
        log("building the SoundCraft session and rendering a preview")
        bounce = run_script(cli, script, out / "song.scraft", out / "renders" / "preview.wav")
        report["session"] = str(out / "song.scraft")
        report["preview"] = bounce
    elif not cli:
        log("soundcraft-cli not found: wrote session.steps; build it later with "
            "`soundcraft-cli script session.steps --save song.scraft`")
    write_project_files(out, a, parts, cli)
    (out / "report.json").write_text(json.dumps(report, indent=2))
    return report


def write_project_files(out: Path, a: an.Analysis, parts: list[Part], cli: str | None) -> None:
    """CLAUDE.md (the producer brief) and .mcp.json (SoundCraft's MCP server, confined to this folder)."""
    (out / "renders").mkdir(exist_ok=True)
    tracks = "\n".join(
        f"| {p.track_name} | {p.role.instrument if p.midi else 'audio'} | {p.notes if p.midi else '-'} | "
        f"{p.stem.name if p.stem else '-'} |" for p in parts)
    tpl = Template(resources.files("suno2daw").joinpath("templates/CLAUDE.md").read_text())
    (out / "CLAUDE.md").write_text(tpl.substitute(
        bpm=f"{a.bpm:.2f}", key=a.key, key_conf=f"{a.key_confidence:.2f}", beats_per_bar=a.beats_per_bar,
        offset=f"{audio_offset_seconds(a):.3f}", duration=f"{a.duration:.1f}", tracks=tracks))
    server = {"command": cli or "soundcraft-cli",
              "args": ["mcp", "--automation-read-root", str(out), "--automation-write-root", str(out)],
              "env": {"SOUNDCRAFT_NO_PREFS": "1"}}
    (out / ".mcp.json").write_text(json.dumps({"mcpServers": {"soundcraft": server}}, indent=2) + "\n")
    shutil.copy(resources.files("suno2daw").joinpath("templates/producer-checklist.md"),
                out / "producer-checklist.md")
