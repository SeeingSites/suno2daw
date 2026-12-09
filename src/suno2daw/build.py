"""Write a SoundCraft command script that builds the session, and run it with ``soundcraft-cli``.

The script (``session.steps``, one ``command-id JSON`` per line) is the record of how the session was
built: it can be read, edited and rerun with ``soundcraft-cli script session.steps --save song.scraft``.

Timeline: one bar of lead-in, then bar 2 beat 1 = the song's first downbeat. The original audio (the
mix and every stem) is placed so it lines up with the MIDI. It sits on muted reference tracks, apart
from the vocal stem, which stays audible because it is usually the part people keep.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from .analyze import Analysis
from .roles import Role

REVERB_BUS = "Verb Bus"
LEAD_IN_BARS = 1


def lead_in_beats(a: Analysis) -> float:
    return float(LEAD_IN_BARS * a.beats_per_bar)


def audio_offset_seconds(a: Analysis) -> float:
    """Where the original audio starts so its first downbeat lands on bar 2."""
    return lead_in_beats(a) * a.seconds_per_beat - a.first_downbeat


@dataclass
class Part:
    key: str  # role key, e.g. "bass" or "vocals:2"
    role: Role
    midi: Path | None  # cleaned MIDI, if transcribed
    stem: Path | None  # the separated audio stem
    track_name: str = ""
    notes: int = 0

    def __post_init__(self) -> None:
        if not self.track_name:
            suffix = self.key.split(":")[1] if ":" in self.key else ""
            self.track_name = f"{self.role.name} {suffix}".strip()


@dataclass
class SessionPlan:
    analysis: Analysis
    parts: list[Part]
    mix: Path | None = None
    keep_vocal_audio: bool = True
    steps: list[tuple[str, dict]] = field(default_factory=list)

    def build_steps(self) -> list[tuple[str, dict]]:
        a = self.analysis
        s: list[tuple[str, dict]] = []
        add = lambda cmd, **p: s.append((cmd, p))  # noqa: E731
        add("event.tempo", bpm=round(a.bpm, 3))
        add("event.meter", numerator=a.beats_per_bar, denominator=4)
        add("event.add_key_change", key=a.key)
        add("markers.add", name="Song start", at=f"bars_beats:{LEAD_IN_BARS + 1}|1|000")

        if any(p.role.reverb_send_db is not None and p.midi for p in self.parts):
            add("mix.new_bus", name=REVERB_BUS)
            add("track.new", kind="aux", format="stereo", name="Verb")
            add("track.input", tracks=["Verb"], input=REVERB_BUS)
            add("mix.insert", track="Verb", plugin="plate_reverb")

        for p in self.parts:
            if not p.midi:
                continue
            r, name = p.role, p.track_name
            add("file.import_midi", path=str(p.midi.resolve()))
            add("mix.instrument", track=name, plugin=r.instrument, params=r.instrument_params)
            for plugin, params in r.inserts:
                add("mix.insert", track=name, plugin=plugin, params=params)
            if r.reverb_send_db is not None:
                add("mix.send", track=name, bus=REVERB_BUS, level_db=r.reverb_send_db)
            add("mix.volume", tracks=[name], db=r.volume_db)
            add("track.color", tracks=[name], color=r.color)

        offset = {"seconds": round(audio_offset_seconds(a), 6)}
        audio_tracks: list[tuple[Path, str, bool]] = []
        for p in self.parts:
            if p.stem is None:
                continue
            is_vocal = p.key.startswith("vocals")
            if is_vocal and self.keep_vocal_audio:
                audio_tracks.append((p.stem, "Vocals" + p.track_name[len("Vocal Melody"):], False))
            else:
                audio_tracks.append((p.stem, f"Ref {p.track_name}", True))
        if self.mix is not None:
            audio_tracks.append((self.mix, "Ref Original Mix", True))
        for path, name, muted in audio_tracks:
            add("file.import_audio", path=str(path.resolve()), at=offset)
            add("track.rename", track=path.stem, name=name)
            if muted:
                add("mix.mute", tracks=[name], value=True)
        self.steps = s
        return s

    def write_script(self, path: str | Path) -> Path:
        path = Path(path)
        lines = [f"{cmd} {json.dumps(params, separators=(',', ':'))}" for cmd, params in self.build_steps()]
        path.write_text("\n".join(lines) + "\n")
        return path


def find_soundcraft_cli(explicit: str | None = None) -> str | None:
    from .session import find_cli
    try:
        return find_cli(explicit)
    except RuntimeError:
        return None


def run_script(cli: str, script: Path, save: Path, bounce: Path | None = None,
               stems_dir: Path | None = None) -> dict:
    """Run the steps with ``soundcraft-cli script``; returns the bounce report (peak, LUFS) if any."""
    cmd = [cli, "script", str(script), "--save", str(save)]
    if bounce is not None:
        bounce.parent.mkdir(parents=True, exist_ok=True)
        cmd += ["--bounce", str(bounce)]
    env = {**__import__("os").environ, "SOUNDCRAFT_NO_PREFS": "1"}
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if proc.returncode != 0:
        raise RuntimeError(f"soundcraft-cli failed ({proc.returncode}):\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    report: dict = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line.startswith("{") and '"lufs"' in line:
            report = json.loads(line)
    if stems_dir is not None:
        stems_dir.mkdir(parents=True, exist_ok=True)
        cmd2 = [cli, "run", "--in", str(save), "--cmd",
                "file.bounce_stems=" + json.dumps({"dir": str(stems_dir.resolve())})]
        proc2 = subprocess.run(cmd2, capture_output=True, text=True, env=env)
        if proc2.returncode != 0:
            raise RuntimeError(f"stem bounce failed:\n{proc2.stdout[-2000:]}\n{proc2.stderr[-2000:]}")
    return report
