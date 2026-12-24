"""Rules for scene code written by a model.

This is the first gate: an allow-list over the syntax tree, checked before the code runs anywhere.
The Docker sandbox is the second gate and the one that must hold if this one is fooled.
"""

from __future__ import annotations

import ast
import builtins

KIT_MODULE = "scrollxiv_gen.render.kit"
MAX_CODE = 12_000

ALLOWED_IMPORTS = {"manim", "numpy", "math", "kit", KIT_MODULE}

# Names that exist without an import. Everything else built in is refused.
ALLOWED_BUILTINS = {
    "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "int", "isinstance", "len",
    "list", "map", "max", "min", "pow", "range", "reversed", "round", "set", "sorted", "str", "sum", "super",
    "tuple", "zip", "True", "False", "None", "ValueError",
}  # fmt: skip

# Parts of manim that touch files, programs or settings.
DENIED_NAMES = {
    "config", "tempconfig", "SVGMobject", "ImageMobject", "ImageMobjectFromCamera", "Code", "TexTemplate",
    "TexTemplateLibrary", "TexFontTemplates", "SceneFileWriter", "logger", "console", "cli_ctx_settings",
    "register_font", "get_video_metadata", "BarChartFromFile", "ManimConfig", "ManimFrame", "error_console",
    "Manager", "session_spec", "main",
}  # fmt: skip

# numpy is large and can read files or load libraries, so only its maths is allowed.
NUMPY_ALLOWED = {
    "abs", "add", "all", "allclose", "any", "arange", "arccos", "arcsin", "arctan", "arctan2", "argmax", "argmin",
    "argsort", "array", "asarray", "average", "bool_", "ceil", "clip", "column_stack", "concatenate", "copy", "cos",
    "cosh", "cross", "cumprod", "cumsum", "deg2rad", "degrees", "diag", "diff", "divide", "dot", "e", "einsum",
    "empty", "exp", "expand_dims", "eye", "flip", "float32", "float64", "floor", "full", "hstack", "hypot", "identity",
    "inf", "inner", "int32", "int64", "interp", "isclose", "isfinite", "isnan", "linalg", "linspace", "log", "log10",
    "log1p", "log2", "logspace", "matmul", "max", "maximum", "mean", "median", "meshgrid", "min", "minimum", "mod",
    "multiply", "nan", "ndarray", "norm", "ones", "ones_like", "outer", "percentile", "pi", "power", "prod", "rad2deg",
    "radians", "random", "ravel", "repeat", "reshape", "roll", "round", "sign", "sin", "sinh", "sort", "sqrt",
    "square", "stack", "std", "subtract", "sum", "tan", "tanh", "tile", "trace", "transpose", "tri", "tril", "triu",
    "unique", "var", "vstack", "where", "zeros", "zeros_like",
    # numpy.random and numpy.linalg
    "RandomState", "choice", "default_rng", "det", "eig", "eigh", "integers", "inv", "normal", "permutation", "qr",
    "rand", "randint", "randn", "seed", "shuffle", "solve", "standard_normal", "svd", "uniform",
}  # fmt: skip

# Attributes that lead to files, frames, code objects, or out of a value into the interpreter.
DENIED_ATTRIBUTES = {
    "camera", "ctypeslib", "dump", "dumps", "f_back", "f_builtins", "f_globals", "f_locals", "file_writer", "format",
    "format_map", "fromfile", "func_globals", "genfromtxt", "gi_code", "gi_frame", "load", "loadtxt", "memmap", "mro",
    "os", "render", "renderer", "save", "savetxt", "savez", "sys", "subprocess", "tb_frame", "tofile", "tex_template",
    "add_sound", "interactive_embed", "embed", "ctypes", "data_source", "session_spec", "save_image", "show",
    "timings", "end_frames", "problems", "beats_done", "beat_ids", "layout",
}  # fmt: skip

ALLOWED_NODES = (
    ast.Module, ast.Import, ast.ImportFrom, ast.alias, ast.ClassDef, ast.FunctionDef, ast.arguments, ast.arg,
    ast.Return, ast.Assign, ast.AugAssign, ast.AnnAssign, ast.For, ast.While, ast.If, ast.With, ast.withitem,
    ast.Expr, ast.Pass, ast.Break, ast.Continue, ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.Lambda, ast.IfExp, ast.Dict,
    ast.Set, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp, ast.comprehension, ast.Compare, ast.Call,
    ast.keyword, ast.FormattedValue, ast.JoinedStr, ast.Constant, ast.Attribute, ast.Subscript, ast.Starred, ast.Name,
    ast.List, ast.Tuple, ast.Slice, ast.expr_context, ast.boolop, ast.operator, ast.unaryop, ast.cmpop,
)  # fmt: skip


def check_code(code: str) -> list[str]:
    """Reasons to refuse this code, or an empty list. Never runs it."""
    if len(code) > MAX_CODE:
        return [f"the code is longer than {MAX_CODE} characters"]
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as error:
        return [f"the code does not parse: {error}"]
    problems: list[str] = []

    def bad(node: ast.AST, why: str) -> None:
        problems.append(f"line {getattr(node, 'lineno', '?')}: {why}")

    numpy_names = {"np", "numpy"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            numpy_names |= {a.asname for a in node.names if a.name == "numpy" and a.asname}

    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            bad(node, f"{type(node).__name__} is not allowed")
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name not in ALLOWED_IMPORTS:
                    bad(node, f"import of '{a.name}' is not allowed; use manim, numpy, math or kit")
        elif isinstance(node, ast.ImportFrom):
            if node.level or node.module not in ALLOWED_IMPORTS:
                bad(node, f"import from '{node.module}' is not allowed; use manim, numpy, math or kit")
            for a in node.names:
                if (
                    a.name.startswith("_")
                    or a.name in DENIED_NAMES
                    or (node.module == "numpy" and a.name not in NUMPY_ALLOWED)
                ):
                    bad(node, f"import of '{a.name}' is not allowed")
        elif isinstance(node, ast.Name):
            name = node.id
            if name.startswith("_") and name != "_":
                bad(node, f"name '{name}' is not allowed")
            elif name in DENIED_NAMES:
                bad(node, f"'{name}' is not allowed")
            elif isinstance(node.ctx, ast.Load) and hasattr(builtins, name) and name not in ALLOWED_BUILTINS:
                bad(node, f"built-in '{name}' is not allowed")
        elif isinstance(node, ast.Attribute):
            name = node.attr
            if name.startswith("_") and name != "__init__":
                bad(node, f"attribute '{name}' is not allowed")
            elif name == "__init__" and not (
                isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "super"
            ):
                bad(node, "'__init__' is only allowed as super().__init__")
            elif name in DENIED_ATTRIBUTES or name in DENIED_NAMES:
                bad(node, f"attribute '{name}' is not allowed")
            elif _root(node) in numpy_names and name not in NUMPY_ALLOWED:
                bad(node, f"numpy.{name} is not allowed")
        elif isinstance(node, ast.FunctionDef):
            if node.decorator_list:
                bad(node, "decorators are not allowed")
            if node.name.startswith("_") and node.name != "__init__":
                bad(node, f"method name '{node.name}' is not allowed")
        elif isinstance(node, ast.ClassDef):
            if node.decorator_list or node.keywords:
                bad(node, "class decorators and options are not allowed")
        elif isinstance(node, ast.arg):
            if node.arg.startswith("__"):
                bad(node, f"argument '{node.arg}' is not allowed")
        elif isinstance(node, ast.keyword):
            if node.arg and (node.arg.startswith("_") or node.arg in {"tex_template", "tex_environment"}):
                bad(node.value, f"option '{node.arg}' is not allowed")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            from .params import _TEX_BAD

            found = _TEX_BAD.search(node.value)
            if found:
                bad(node, f"TeX command '{found.group(0)}' is not allowed")
            if "__" in node.value:
                bad(node, "text with double underscores is not allowed")
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
    scenes = [c for c in classes if any(isinstance(b, ast.Name) and b.id == "PaperScene" for b in c.bases)]
    if len(scenes) != 1:
        problems.append("the code must define exactly one class based on PaperScene")
    elif not any(isinstance(n, ast.FunctionDef) and n.name == "construct" for n in scenes[0].body):
        problems.append("the scene class needs a construct method")
    for node in tree.body:
        if not isinstance(
            node, (ast.Import, ast.ImportFrom, ast.ClassDef, ast.FunctionDef, ast.Assign, ast.Expr)
        ):
            bad(node, "only imports, constants, functions and classes may be at the top level")
        if isinstance(node, ast.Expr) and not isinstance(node.value, ast.Constant):
            bad(node, "calls at the top level are not allowed")
    return problems


def _root(node: ast.AST) -> str | None:
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else None


CUSTOM_GUIDE = """\
Write one Python scene for a vertical video. Only `manim`, `numpy`, `math` and `kit` can be imported.

from manim import *
from kit import *

class Demo(PaperScene):
    def construct(self):
        title = self.make_title("Two waves add up", emphasis=["add up"])   # top of the screen, wraps by itself
        area = self.body                      # Box with left, right, bottom, top, cx, cy, width, height
        with self.beat("s3.b1"):              # one block per sentence, in order; pads to the sentence length
            self.play(rise(*title.words), run_time=0.8)
            wave = FunctionGraph(np.sin, x_range=[-3, 2.6], color=color_of("main")).move_to([area.cx, 2, 0])
            self.play(Create(wave), run_time=1.5)
        with self.beat("s3.b2") as beat:
            beat.wait_for("second")           # hold until that word is spoken
            box = chip("second wave", "compare").move_to([area.cx, 0, 0])
            self.play(pop(box), run_time=0.6)

Rules
- The frame is 8 wide and 14.22 high; (0, 0) is the middle. Keep everything inside self.body, below the title.
- Bottom 3.4 units and, below the middle, the right 1.2 units belong to the app. Never draw there.
- Every sentence must move something that explains it. Total run_time in a beat must be shorter than the sentence.
- Colours by meaning: main blue, compare yellow, problem red, result green, math purple. Use color_of(role).
- Do not put text on lines or other text. Text may sit fully inside a box.

Kit
- Label(text, size=0.4, color=TEXT, weight="NORMAL"|"MEDIUM"|"BOLD", max_width=None).place(x, y, "left"|"center"|"right")
- Paragraph(text, size=0.4, width=6.2, max_height=None, align="left", emphasis=[...]).place(x, top)  # .words for word by word
- formula(tex, width=6, height=1.6)   chip(text, role, strong=False)   card(width, height, color, fill)
- arrow(start, end, color) has .path and .head   link(start, end, color) is a plain curve
- Counter(value, decimals, size, color, suffix="", anchor=(x, y), align="left").count_to(value, start) animates a number
- Animations: rise(*mobs), pop(*mobs), dim(mob, 0.4), send([paths], role) runs lights along lines
- Sizes: TITLE 0.66, BIG 0.52, BODY 0.40, SMALL 0.32, TINY 0.27. Never smaller than TINY.
- ignore_layout(mob) marks decoration that may overlap other things.

Not allowed: other imports, files, open, eval, getattr, names starting with an underscore, decorators, try, config, images, SVG.
"""
