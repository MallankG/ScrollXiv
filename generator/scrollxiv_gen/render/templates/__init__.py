"""Scene classes by template name. Importing this loads manim."""

from .maths import FormulaBuild, LinePlot, LowRank, MatrixMultiply, NeuralNet
from .plain import BarCompare, BeforeAfter, EndCard, FlowDiagram, GridOfItems, KeyNumber, PlainText, Timeline
from .words import HookQuestion, ProposeVerify, ScoresToWeights, StepRace, TokenAttention

SCENES = {
    c.__name__: c
    for c in (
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
