"""The same trip with the real renderer: real animation, layout checks, sound file and captions."""

from pathlib import Path

import pytest

from scrollxiv_gen.pipeline.renderer import RealRenderer
from scrollxiv_gen.pipeline.run import Maker, Options

from .conftest import PAPER_ID, StandInWorker

pytestmark = pytest.mark.slow


def test_make_and_publish_with_the_real_renderer(
    llm, downloader, worker: StandInWorker, tmp_path: Path
) -> None:
    from scrollxiv_gen.pipeline.api import Api, publish

    said: list[str] = []
    options = Options(voice="fake", quality="draft", sandbox="none")
    maker = Maker(llm, RealRenderer(), downloader(), options, said.append)
    made = maker.make(PAPER_ID, tmp_path)
    result = made.package.result
    text = "\n".join(said)
    assert Path(result.video).stat().st_size > 50_000, text
    assert Path(result.captions).read_text().startswith("WEBVTT")
    assert result.width * 16 == result.height * 9
    beats = made.package.storyboard.beats()
    assert [t.beat for t in result.timeline] == [b.id for b in beats]
    assert result.timeline[0].sources[0].id == "s1.p1"
    assert result.duration >= result.timeline[-1].end - 0.1
    # The written storyboard is good, so no scene should have needed the plain fallback.
    assert not any(s.used_fallback for s in result.scenes), text
    assert all(llm_image.data[:2] == b"\xff\xd8" for _, r in llm.sent for llm_image in r.images)
    publish(Api(worker.url, worker.token), made.folder, say=said.append)
    assert worker.problems == [] and len(worker.videos) == 1
