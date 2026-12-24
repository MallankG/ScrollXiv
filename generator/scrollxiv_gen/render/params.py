"""What each template accepts. No manim here, so the pipeline can import it anywhere.

Every template is filled in with plain JSON. Limits are set so that anything that
passes these checks also fits on the screen.
"""

from __future__ import annotations

import math
import re
from itertools import pairwise
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)

Role = Literal["main", "compare", "problem", "result", "math", "quiet"]

_CONTROL = re.compile(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u206f\ufeff]")


def _clean(value: str) -> str:
    value = re.sub(r"\s+", " ", value)
    if _CONTROL.search(value):
        raise ValueError("contains invisible control characters")
    if not value.strip():
        raise ValueError("must not be empty")
    return value.strip()


def _finite(value: float) -> float:
    if not math.isfinite(value) or abs(value) > 1e15:
        raise ValueError("must be a normal number between -1e15 and 1e15")
    return value


# TeX that could read files, run programs or redefine the language.
_TEX_BAD = re.compile(
    r"\\(input|include|includegraphics|openin|openout|read|write|immediate|special|catcode|csname|"
    r"def|edef|gdef|xdef|let|futurelet|newcommand|renewcommand|providecommand|usepackage|"
    r"documentclass|loop|repeat|everymath|output|jobname|directlua|verbatiminput|lstinputlisting|"
    r"newread|newwrite|expandafter|begingroup|afterassignment|aftergroup|makeatletter)(?![a-zA-Z])"
    r"|\^\^"
)


def check_tex(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be empty")
    bad = _TEX_BAD.search(value)
    if bad:
        raise ValueError(f"TeX command {bad.group(0)} is not allowed")
    if "$" in value:
        raise ValueError("write the formula without $ signs")
    depth = 0
    for i, char in enumerate(value):
        if char in "{}" and (i == 0 or value[i - 1] != "\\"):
            depth += 1 if char == "{" else -1
        if depth < 0:
            break
    if depth != 0:
        raise ValueError("curly braces do not match")
    return value


Text20 = Annotated[str, Field(max_length=20), AfterValidator(_clean)]
Text30 = Annotated[str, Field(max_length=30), AfterValidator(_clean)]
Text40 = Annotated[str, Field(max_length=40), AfterValidator(_clean)]
Text70 = Annotated[str, Field(max_length=70), AfterValidator(_clean)]
Text110 = Annotated[str, Field(max_length=110), AfterValidator(_clean)]
Text160 = Annotated[str, Field(max_length=160), AfterValidator(_clean)]
Token = Annotated[str, Field(max_length=14), AfterValidator(_clean)]
Tex = Annotated[str, Field(max_length=160), AfterValidator(check_tex)]
Number = Annotated[float, AfterValidator(_finite)]


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pace: list[Annotated[int, Field(ge=0, le=20)]] | None = Field(
        None,
        max_length=20,
        description="Usually leave out. How many visual steps each sentence covers, e.g. [1, 2, 1]",
    )


class HookQuestion(Params):
    question: Text110
    emphasis: list[Text30] = Field(
        default_factory=list, max_length=4, description="Words of the question to colour"
    )
    visual: Literal["sentence", "typing", "dots", "none"] = Field(
        "none",
        description="sentence: words with arrows from `focus` to `candidates`. typing: `tokens` "
        "appear one by one, each costing one run. dots: a field of dots, `share` of them light up.",
    )
    tokens: list[Token] = Field(default_factory=list, max_length=12)
    focus: int | None = None
    candidates: list[int] = Field(default_factory=list, max_length=3)
    label: Text40 | None = Field(None, description="Small label for the visual")
    count: int = Field(168, ge=10, le=240, description="dots only: how many dots")
    share: float = Field(
        0.02, ge=0, le=1, description="dots only: the part that stays lit. 0 adds one tiny new dot instead"
    )

    @model_validator(mode="after")
    def _check(self) -> HookQuestion:
        if self.visual in ("sentence", "typing") and not self.tokens:
            raise ValueError(f"visual '{self.visual}' needs tokens")
        for i in [*self.candidates, *([] if self.focus is None else [self.focus])]:
            if not 0 <= i < max(len(self.tokens), 1):
                raise ValueError(f"index {i} is outside tokens (0 to {len(self.tokens) - 1})")
        if self.candidates and self.focus is None:
            raise ValueError("candidates need a focus")
        if self.focus in self.candidates:
            raise ValueError("focus cannot be one of the candidates")
        return self


class TokenAttention(Params):
    title: Text70
    tokens: list[Token] = Field(min_length=2, max_length=10)
    focus: int = Field(ge=0, description="Index of the word that looks at the others")
    weights: list[Number] = Field(description="One per token, 0 or more; scaled to 100%")
    meaning: Text20 | None = Field(None, description="What the focus word now means, e.g. 'the cup'")
    all_pairs: bool = Field(False, description="End by showing every word looking at every other")
    illustrative: bool = Field(True, description="Adds a small 'example numbers' note")

    @model_validator(mode="after")
    def _check(self) -> TokenAttention:
        if self.focus >= len(self.tokens):
            raise ValueError(f"focus must be below {len(self.tokens)}")
        if len(self.weights) != len(self.tokens):
            raise ValueError(f"weights needs exactly {len(self.tokens)} numbers")
        if min(self.weights) < 0 or sum(self.weights) <= 0:
            raise ValueError("weights must be 0 or more and not all 0")
        return self


class ScoreItem(Params):
    label: Text20
    score: Number


class ScoresToWeights(Params):
    title: Text70
    query: Text20 = Field(description="What is being compared with every item")
    items: list[ScoreItem] = Field(min_length=1, max_length=7)
    score_name: Text20 = "match score"
    weight_name: Text20 = "share of attention"
    illustrative: bool = True


Matrix = Annotated[
    list[Annotated[list[Number], Field(min_length=1, max_length=4)]],
    Field(min_length=1, max_length=4),
]


class MatrixMultiply(Params):
    title: Text70
    left: Matrix
    right: Matrix
    left_label: Text20 = "A"
    right_label: Text20 = "B"
    result_label: Text20 = "A times B"
    illustrative: bool = True

    @model_validator(mode="after")
    def _check(self) -> MatrixMultiply:
        for name, m in (("left", self.left), ("right", self.right)):
            if len({len(row) for row in m}) != 1:
                raise ValueError(f"all rows of {name} must have the same length")
        if len(self.left[0]) != len(self.right):
            raise ValueError(f"left has {len(self.left[0])} columns but right has {len(self.right)} rows")
        return self


class LowRank(Params):
    title: Text70
    rows: int = Field(ge=2, le=1_000_000)
    cols: int = Field(ge=2, le=1_000_000)
    rank: int = Field(ge=1, le=1_000)
    big_name: Text20 = "W"
    left_name: Text20 = "B"
    right_name: Text20 = "A"
    big_label: Text30 = "frozen"
    small_label: Text30 = "trained"
    illustrative: bool = True

    @model_validator(mode="after")
    def _check(self) -> LowRank:
        if self.rank * (self.rows + self.cols) >= self.rows * self.cols:
            raise ValueError("rank is too high: the two thin matrices would not be smaller")
        return self


class NeuralNet(Params):
    title: Text70
    layers: list[Annotated[int, Field(ge=1, le=10)]] = Field(min_length=2, max_length=6)
    layer_labels: list[Text20] = Field(default_factory=list, max_length=6)
    steps: list[Literal["build", "forward", "backward", "freeze", "adapters"]] = Field(
        default_factory=lambda: ["build", "forward"],
        min_length=1,
        max_length=6,
        description="What happens, in order. adapters: small trainable parts beside each layer",
    )
    notes: list[Text40] = Field(default_factory=list, max_length=6, description="One short caption per step")

    @model_validator(mode="after")
    def _check(self) -> NeuralNet:
        if self.layer_labels and len(self.layer_labels) != len(self.layers):
            raise ValueError("layer_labels needs one label per layer")
        if self.notes and len(self.notes) != len(self.steps):
            raise ValueError("notes needs one caption per step")
        if self.steps[0] != "build":
            raise ValueError("the first step must be build")
        return self


class FlowNode(Params):
    id: Text20
    label: Text30
    detail: Text40 | None = None
    role: Role = "main"


class FlowEdge(Params):
    source: Text20
    target: Text20
    label: Text20 | None = None


class FlowDiagram(Params):
    title: Text70
    nodes: list[FlowNode] = Field(min_length=1, max_length=10)
    edges: list[FlowEdge] = Field(default_factory=list, max_length=14)

    @model_validator(mode="after")
    def _check(self) -> FlowDiagram:
        ids = [n.id for n in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("node ids must be unique")
        for e in self.edges:
            for end in (e.source, e.target):
                if end not in ids:
                    raise ValueError(f"edge uses unknown node '{end}'")
            if e.source == e.target:
                raise ValueError(f"node '{e.source}' cannot point to itself")
        flow_ranks(self)
        return self


def flow_ranks(p: FlowDiagram) -> list[list[str]]:
    """Rows of the diagram, top to bottom. Edges that point back are ignored for placing."""
    order = [n.id for n in p.nodes]
    rank = {n: 0 for n in order}
    forward = [(e.source, e.target) for e in p.edges if order.index(e.source) < order.index(e.target)]
    for node in order:
        for a, b in forward:
            if a == node:
                rank[b] = max(rank[b], rank[a] + 1)
    if not p.edges:  # a plain list: one per row
        rank = {n: i for i, n in enumerate(order)}
    rows = [[n for n in order if rank[n] == r] for r in range(max(rank.values()) + 1)]
    if max(len(r) for r in rows) > 3:
        raise ValueError("at most 3 nodes can sit side by side; connect them or use fewer")
    if len(rows) > 7:
        raise ValueError("at most 7 steps deep; use fewer nodes in a line")
    return rows


class Bar(Params):
    label: Text30
    value: Annotated[Number, Field(ge=0)]
    role: Role = "compare"
    note: Text30 | None = None


class BarCompare(Params):
    title: Text70
    bars: list[Bar] = Field(min_length=1, max_length=10)
    unit: Text20 | None = Field(None, description="Shown after each value, e.g. 'BLEU' or '%'")
    decimals: int = Field(0, ge=0, le=3)
    callout: Text70 | None = Field(None, description="One-line conclusion shown at the end")


class Series(Params):
    label: Text20
    points: list[tuple[Number, Number]] = Field(min_length=2, max_length=60)
    role: Role = "main"

    @model_validator(mode="after")
    def _check(self) -> Series:
        xs = [p[0] for p in self.points]
        if any(b <= a for a, b in pairwise(xs)):
            raise ValueError("x values must increase from point to point")
        return self


class Marker(Params):
    x: Number
    label: Text30


class LinePlot(Params):
    title: Text70
    x_label: Text30
    y_label: Text30
    series: list[Series] = Field(min_length=1, max_length=4)
    marker: Marker | None = None
    illustrative: bool = Field(True, description="Set to false only when the points are real data")

    @model_validator(mode="after")
    def _check(self) -> LinePlot:
        if self.marker:
            xs = [p[0] for s in self.series for p in s.points]
            if not min(xs) <= self.marker.x <= max(xs):
                raise ValueError("marker.x is outside the plotted range")
        return self


class FormulaStep(Params):
    tex: Tex = Field(description="The whole formula so far, in LaTeX without $")
    note: Text70 = Field(description="Plain words for what was just added")


class FormulaBuild(Params):
    title: Text70
    steps: list[FormulaStep] = Field(min_length=1, max_length=5)


class Event(Params):
    when: Text20
    label: Text40
    detail: Text70 | None = None
    role: Role = "main"


class Timeline(Params):
    title: Text70
    events: list[Event] = Field(min_length=1, max_length=10)


class Side(Params):
    label: Text30
    points: list[Text40] = Field(min_length=1, max_length=4)
    value: Text20 | None = Field(None, description="A big number or word for this side")


class BeforeAfter(Params):
    title: Text70
    before: Side
    after: Side


class Compare(Params):
    value: Number
    label: Text30


class KeyNumber(Params):
    title: Text70
    value: Number
    decimals: int = Field(0, ge=0, le=3)
    prefix: Annotated[str, Field(max_length=3)] = ""
    suffix: Annotated[str, Field(max_length=6)] = ""
    label: Text70
    compare: Compare | None = Field(None, description="An older number to measure against")
    points: list[Text70] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def _room(self):
        if self.compare and len(self.points) > 1:
            raise ValueError("with compare there is room for only one of the points")
        return self


class GridItem(Params):
    label: Text30
    detail: Text40 | None = None
    role: Role = "main"


class GridOfItems(Params):
    title: Text70
    items: list[GridItem] = Field(min_length=1, max_length=10)


class Lane(Params):
    label: Text30
    tokens: list[Token] = Field(min_length=1, max_length=12)
    chunks: list[Annotated[int, Field(ge=1, le=12)]] = Field(
        min_length=1, max_length=12, description="How many tokens come out at each step"
    )
    role: Role = "main"

    @model_validator(mode="after")
    def _check(self) -> Lane:
        if sum(self.chunks) != len(self.tokens):
            raise ValueError(f"chunks add up to {sum(self.chunks)}, not {len(self.tokens)} tokens")
        return self


class StepRace(Params):
    title: Text70
    lanes: list[Lane] = Field(min_length=1, max_length=3)
    step_name: Text20 = "step"
    illustrative: bool = True


class Round(Params):
    draft: list[Token] = Field(min_length=1, max_length=5)
    accepted: int = Field(ge=0)
    correction: Token | None = Field(None, description="The checker's own word after the kept ones")

    @model_validator(mode="after")
    def _check(self) -> Round:
        if self.accepted > len(self.draft):
            raise ValueError("accepted cannot be more than the number of draft tokens")
        return self


class ProposeVerify(Params):
    title: Text70
    prompt: list[Token] = Field(min_length=1, max_length=5)
    rounds: list[Round] = Field(min_length=1, max_length=3)
    drafter: Text20 = "Small model"
    checker: Text20 = "Big model"
    illustrative: bool = True


class EndCard(Params):
    takeaway: Text160
    emphasis: list[Text30] = Field(default_factory=list, max_length=4)
    limits: list[Text70] = Field(default_factory=list, max_length=3)
    limits_title: Text30 = "Keep in mind"
    paper: Text110 | None = Field(None, description="Paper title for the closing line")


class PlainText(Params):
    """Not offered to models. `fallback_scene` uses it."""

    lines: list[Annotated[str, Field(max_length=400), AfterValidator(_clean)]] = Field(min_length=1)


MODELS: dict[str, type[Params]] = {
    m.__name__: m
    for m in (
        HookQuestion,
        TokenAttention,
        ScoresToWeights,
        MatrixMultiply,
        LowRank,
        NeuralNet,
        FlowDiagram,
        BarCompare,
        LinePlot,
        FormulaBuild,
        Timeline,
        BeforeAfter,
        KeyNumber,
        GridOfItems,
        StepRace,
        ProposeVerify,
        EndCard,
        PlainText,
    )
}


def validate_params(template: str, params: dict[str, Any]) -> list[str]:
    """Problems in plain words, or an empty list."""
    if template not in MODELS:
        return [
            f"unknown template '{template}'; choose one of {', '.join(m for m in MODELS if m != 'PlainText')}"
        ]
    try:
        MODELS[template].model_validate(params)
    except ValidationError as error:
        out = []
        for e in error.errors():
            where = ".".join(str(x) for x in e["loc"]) or template
            out.append(f"{where}: {e['msg'].removeprefix('Value error, ')}")
        return out
    return []
