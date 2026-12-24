"""Real arXiv and Hugging Face. Runs only when asked: LIVE=1 uv run pytest tests/pipeline/test_live.py -s"""

import os
from pathlib import Path

import pytest

from scrollxiv_gen.pipeline.fetch import Downloader, fetch_paper

pytestmark = pytest.mark.skipif(os.environ.get("LIVE") != "1", reason="set LIVE=1 to use the real websites")


@pytest.mark.parametrize("paper_id", ["1706.03762", "2106.09685", "2211.17192", "1412.6980"])
def test_a_real_paper_has_usable_text(paper_id: str, tmp_path: Path) -> None:
    fetched = fetch_paper(paper_id, Downloader(tmp_path))
    paper = fetched.paper
    print(
        f"\n{paper_id} from {fetched.source}: {paper.title} / {len(paper.passages)} passages {fetched.notes}"
    )
    for p in paper.passages[:: max(1, len(paper.passages) // 8)]:
        print(f"  [{p.id}] {p.section}: {p.text[:110]!r}")
    assert fetched.source in ("html", "pdf")  # the copy at Hugging Face is only for emergencies
    assert len(paper.passages) >= 12
    assert len({p.section for p in paper.passages}) >= 4
    assert sum(len(p.text) for p in paper.passages) > 8_000
