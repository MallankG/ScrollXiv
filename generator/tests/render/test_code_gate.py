"""The first gate for code written by a model: nothing outside the allow-list may pass."""

from __future__ import annotations

import pytest

from scrollxiv_gen.render import CUSTOM_GUIDE, check_code

from .conftest import CUSTOM

BODY = """
from manim import *
from kit import *
import numpy as np
import math

class Demo(PaperScene):
    def construct(self):
        with self.beat("s1.b1"):
            {}
"""


def test_good_code_passes():
    assert check_code(CUSTOM) == []
    assert (
        check_code(BODY.format("x = np.linspace(0, 1, 5); self.play(FadeIn(Dot()), run_time=math.sin(1))"))
        == []
    )


def test_the_example_in_the_guide_passes():
    start = CUSTOM_GUIDE.index("from manim")
    assert check_code(CUSTOM_GUIDE[start : CUSTOM_GUIDE.index("Rules")]) == []


@pytest.mark.parametrize(
    "line",
    [
        "open('/etc/passwd')",
        "eval('1')",
        "exec('1')",
        "compile('1', 'a', 'exec')",
        "getattr(self, 'x')",
        "setattr(self, 'x', 1)",
        "vars(self)",
        "globals()",
        "type('X', (), {})",
        "breakpoint()",
        "input()",
        "e = eval; e('1')",
        "f = [open][0]",
        "().__class__.__bases__[0].__subclasses__()",
        "self.__dict__",
        "self._private",
        "__import__('os')",
        "__builtins__",
        "import os",
        "import sys",
        "import subprocess",
        "import manim.utils",
        "from manim.utils import file_ops",
        "from os import path",
        "from . import sandbox",
        "from manim import config",
        "from numpy import fromfile",
        "np.load('a.npy')",
        "np.fromfile('a')",
        "np.ctypeslib",
        "np.random.mtrand",
        "np.array([1]).tofile('/tmp/x')",
        "config.media_dir = '/'",
        "ImageMobject('/etc/passwd')",
        "SVGMobject('/etc/passwd')",
        "Code('/etc/passwd')",
        "self.renderer.file_writer",
        "self.camera",
        "self.add_sound('x')",
        "self.problems.clear()",
        "'{0.x}'.format(self)",
        "MathTex('x', tex_template=1)",
        r"MathTex('\\input{/etc/passwd}')",
        r"MathTex('\\write18{ls}')",
        r"MathTex('\\openin5=x')",
        r"MathTex('\\catcode')",
        "'__class__'",
        "global x",
        "del self",
        "raise ValueError",
        "yield 1",
        "x = await y",
        "(x := 5)",
    ],
)
def test_bad_lines_are_refused(line):
    assert check_code(BODY.format(line)), line


@pytest.mark.parametrize(
    "code",
    [
        "",
        "x = 1",
        "class A(PaperScene): pass",
        "class A(PaperScene):\n def construct(self): pass\nclass B(PaperScene):\n def construct(self): pass",
        "print('hi')\nclass A(PaperScene):\n def construct(self): pass",
        "rise(1)\nclass A(PaperScene):\n def construct(self): pass",
        "@staticmethod\ndef f(): pass\nclass A(PaperScene):\n def construct(self): pass",
        "def __getattr__(x): pass\nclass A(PaperScene):\n def construct(self): pass",
        "class A(PaperScene, metaclass=B):\n def construct(self): pass",
        "class A(PaperScene:\n",
        "a" * 20_000,
        "(" * 5000,
        "class A(PaperScene):\n def construct(self):\n  try: 1\n  except Exception: pass",
    ],
)
def test_bad_shapes_are_refused(code):
    assert check_code(code)


def test_messages_name_the_line():
    assert check_code(BODY.format("open('x')"))[0].startswith("line 10:")
