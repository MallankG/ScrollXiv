"""Runs one scene in its own process: `python -m scrollxiv_gen.render.runner job.json out_dir`.

This is the only program that runs inside the sandbox. It writes result.json, and scene.mp4 when
asked to render. Problems with the scene are results, not crashes.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import traceback
from pathlib import Path
from typing import ClassVar


def _short(error: BaseException, code_file: str | None) -> str:
    text = f"{type(error).__name__}: {error}"
    if code_file:
        lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == code_file]
        if lines:
            text = f"line {lines[-1]}: {text}"
    return text[:600]


def _scene_class(job: dict):
    from .kit import PaperScene

    if job["template"] != "Custom":
        from .templates import SCENES

        return type(job["template"], (SCENES[job["template"]],), {"raw_params": job["params"]})
    import types

    from . import kit
    from .custom import KIT_MODULE, check_code

    bad = check_code(job["code"])
    if bad:
        raise PermissionError("; ".join(bad))
    sys.modules.setdefault("kit", kit)
    sys.modules.setdefault(KIT_MODULE, kit)
    module = types.ModuleType("custom_scene")
    exec(compile(job["code"], "<scene>", "exec"), module.__dict__)
    found = [
        v
        for v in vars(module).values()
        if isinstance(v, type)
        and issubclass(v, PaperScene)
        and v is not PaperScene
        and v.__module__ == "custom_scene"
    ]
    if len(found) != 1:
        raise ValueError("the code must define exactly one class based on PaperScene")
    return found[0]


def run(job: dict, out: Path) -> dict:
    from manim import tempconfig

    from .kit import BeatTiming

    check = job["mode"] == "check"
    issues: list[dict] = []
    seen: set[tuple] = set()

    def add(beat, kind, message):
        if (beat, kind, message) not in seen:
            seen.add((beat, kind, message))
            issues.append({"beat_id": beat, "kind": kind, "message": message})

    work = Path(tempfile.mkdtemp(prefix="scene-"))
    out = out.resolve()
    os.chdir(work)
    settings = {
        "pixel_width": job["width"],
        "pixel_height": job["height"],
        "frame_width": 8.0,
        "frame_height": 8.0 * 16 / 9,
        "frame_rate": job["fps"],
        "media_dir": "media",  # relative, because LaTeX is not allowed to touch absolute paths
        "verbosity": "ERROR",
        "progress_bar": "none",
        "disable_caching": True,
        "dry_run": check,
        "write_to_movie": not check,
        "output_file": "scene",
        "format": "mp4",
        # The video is encoded once more when the scenes are joined, so keep this copy clean.
        "video_encoder_options": {"crf": "14", "preset": "veryfast"},
    }
    code_file = "<scene>" if job["template"] == "Custom" else None
    frames = 0
    try:
        with tempconfig(settings):
            base = _scene_class(job)

            class Run(base):
                timings: ClassVar = [
                    BeatTiming(t["id"], t["duration"], [tuple(w) for w in t["words"]]) for t in job["beats"]
                ]
                end_frames = job["end_frames"]

                def after_play(self):
                    if check:
                        from .layout import problems

                        for kind, message in problems(self.mobjects):
                            add(self.current_beat, kind, message)

                def before_fade(self):
                    self.after_play()

            Run.__name__ = base.__name__
            scene = Run()
            scene.render()
            frames = scene.frame
            for beat, kind, message in scene.problems:
                add(beat, kind, message)
            if scene.beats_done < len(scene.timings):
                missing = [t.id for t in scene.timings[scene.beats_done :]]
                add(missing[0], "error", f"no `with self.beat(...)` for {', '.join(missing)}")
            if not check:
                made = Path(str(scene.renderer.file_writer.movie_file_path)).resolve()
                shutil.copyfile(made, out / "scene.mp4")
    except Exception as error:
        beat = getattr(locals().get("scene"), "current_beat", None)
        add(beat, "error", _short(error, code_file))
        (out / "trace.txt").write_text(traceback.format_exc()[-4000:])
    finally:
        os.chdir(out)
        shutil.rmtree(work, ignore_errors=True)
    return {"issues": issues, "frames": frames}


def main() -> None:
    job = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    (out / "result.json").write_text(json.dumps(run(job, out)))


if __name__ == "__main__":
    main()
