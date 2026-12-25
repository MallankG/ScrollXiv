"""Command line: scrollxiv-gen make | render | publish | work | doctor | eval."""

from __future__ import annotations

import argparse
import functools
import signal
import socket
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from .pipeline.config import Settings, load_settings
from .pipeline.errors import ConfigError, NeedsHuman, PipelineError, QuotaExhausted
from .schema import PaperText, Storyboard

EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2
EXIT_NEEDS_PERSON = 3
EXIT_LATER = 75  # the usual code for "try again later"
EXIT_STOPPED = 130

say = functools.partial(print, flush=True)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="scrollxiv-gen", description="Turns a research paper into a short vertical explainer video."
    )
    commands = p.add_subparsers(dest="command", required=True, metavar="command")

    def add(name: str, text: str) -> argparse.ArgumentParser:
        c = commands.add_parser(name, help=text, description=text)
        c.add_argument("--out", type=Path, default=Path("out"), help="folder for results (default: out)")
        return c

    def drawing(c: argparse.ArgumentParser, quality: str = "final") -> None:
        c.add_argument(
            "--voice", choices=["kokoro", "fake"], default="kokoro", help="fake is silent, for tests"
        )
        c.add_argument("--quality", choices=["draft", "final"], default=quality)
        c.add_argument(
            "--sandbox",
            choices=["docker", "none"],
            default="docker",
            help="none renders without Docker and then never uses model-written code",
        )

    make = add("make", "Make a video from an arXiv paper. Run it again to continue a stopped one.")
    make.add_argument("paper", help="arXiv id or link, for example 1706.03762")
    drawing(make)
    make.add_argument("--no-review", action="store_true", help="skip the draft that a vision model looks at")

    render = add("render", "Render a finished storyboard file. Uses no models.")
    render.add_argument("storyboard", type=Path)
    render.add_argument("--passages", type=Path, help="paper.json with the text the storyboard cites")
    drawing(render)

    publish = commands.add_parser("publish", help="Send a finished video to your ScrollXiv worker.")
    publish.add_argument("folder", type=Path, help="the folder that contains video.json")
    publish.add_argument("--api", help="worker address (default: SCROLLXIV_API)")

    work = add("work", "Take jobs from your ScrollXiv worker and publish the results. Stop with Ctrl-C.")
    work.add_argument("--api", help="worker address (default: SCROLLXIV_API)")
    work.add_argument("--once", action="store_true", help="do one job, then stop")
    work.add_argument("--name", default=socket.gethostname()[:60], help="name of this computer in the queue")
    drawing(work)
    work.add_argument("--no-review", action="store_true", help="skip the draft that a vision model looks at")

    add("doctor", "Check that this computer has everything it needs.")

    ev = add("eval", "Make the test papers and measure the results.")
    ev.add_argument(
        "--papers", type=Path, default=Path(__file__).resolve().parents[2] / "evals" / "papers.json"
    )
    ev.add_argument("--only", help="comma separated paper ids")
    ev.add_argument("--limit", type=int, help="only the first N papers")
    ev.add_argument("--measure-only", action="store_true", help="measure existing videos, make nothing")
    drawing(ev)
    ev.add_argument("--no-review", action="store_true")
    return p


# These three are replaced in tests.


def make_llm(settings: Settings) -> Any:
    from .pipeline.llm import LLM

    return LLM(settings, say=lambda text: say(f"   {text}"))


def make_renderer() -> Any:
    from .pipeline.renderer import RealRenderer

    return RealRenderer()


def make_downloader(settings: Settings) -> Any:
    from .pipeline.fetch import Downloader

    return Downloader(settings.cache_dir, hf_token=settings.key("HF_TOKEN"))


def _maker(args: argparse.Namespace, settings: Settings) -> Any:
    from .pipeline.run import Maker, Options

    options = Options(args.voice, args.quality, args.sandbox, review=not getattr(args, "no_review", False))
    return Maker(make_llm(settings), make_renderer(), make_downloader(settings), options, say)


def _api(args: argparse.Namespace, settings: Settings) -> Any:
    from .pipeline.api import Api

    base = args.api or settings.api
    if not base:
        raise ConfigError("Which worker? Add --api https://your-worker-address or set SCROLLXIV_API.")
    return Api(base, settings.key("WORKER_TOKEN"))


def _read(path: Path, shape: Any) -> Any:
    try:
        return shape.model_validate_json(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise PipelineError(f"Cannot open {path}.") from error
    except ValueError as error:
        raise PipelineError(f"{path} is not in the expected format:\n{str(error)[:800]}") from error


def _run(args: argparse.Namespace, settings: Settings) -> int:
    if args.command == "make":
        _maker(args, settings).make(args.paper, args.out)
    elif args.command == "render":
        from .pipeline.run import Maker, Options

        board = _read(args.storyboard, Storyboard)
        paper = _read(args.passages, PaperText) if args.passages else None
        options = Options(args.voice, args.quality, args.sandbox, review=False)
        maker = Maker(None, make_renderer(), None, options, say)  # type: ignore[arg-type]
        maker.render_only(board, paper, args.out / args.storyboard.stem)
    elif args.command == "publish":
        from .pipeline.api import publish

        publish(_api(args, settings), args.folder, say=say)
    elif args.command == "work":
        from .pipeline.work import Jobs

        good = Jobs(_api(args, settings), _maker(args, settings), args.out, args.name, say=say).run(args.once)
        return EXIT_OK if good else EXIT_FAILED
    elif args.command == "doctor":
        from .pipeline.doctor import examine, tell

        return EXIT_OK if tell(examine(settings, args.out), say) else EXIT_FAILED
    elif args.command == "eval":
        return _eval(args, settings)
    return EXIT_OK


def _eval(args: argparse.Namespace, settings: Settings) -> int:
    from .pipeline.evaluate import evaluate, load_papers, report

    papers = load_papers(args.papers)
    if args.only:
        wanted = [p.strip() for p in args.only.split(",")]
        papers = [p for p in papers if p["id"] in wanted]
    papers = papers[: args.limit] if args.limit else papers
    if not papers:
        raise PipelineError("No test papers match.")
    maker = None if args.measure_only else _maker(args, settings)
    rows, paused = evaluate(papers, args.out, maker, say)
    path = args.out / f"eval-{datetime.now():%Y%m%d-%H%M%S}.json"
    say("")
    say(report(rows, path))
    say(f"\nSaved to {path}. Now score the videos by hand with evals/scoring.md.")
    return EXIT_LATER if paused else EXIT_OK


def _stop(*_: object) -> None:
    raise KeyboardInterrupt


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    signal.signal(signal.SIGTERM, _stop)  # stop as cleanly as Ctrl-C
    try:
        return _run(args, load_settings())
    except QuotaExhausted as error:
        say(f"\n{error}\nYour progress is saved. Run the same command again after that time.")
        return EXIT_LATER
    except NeedsHuman as error:
        say("\nThe script still has claims the paper does not clearly support:")
        for reason in error.reasons:
            say(f"  - {reason}")
        say("Nothing was rendered. Try again after changing a prompt, or skip this paper.")
        return EXIT_NEEDS_PERSON
    except ConfigError as error:
        print(f"\nSettings problem: {error}", file=sys.stderr)
        return EXIT_USAGE
    except PipelineError as error:
        print(f"\nThat did not work: {error}", file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        say("\nStopped. Finished steps are saved.")
        return EXIT_STOPPED
