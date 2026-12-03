"""NurbsCurveDataの公開メソッドの引数を、表から網羅して確かめる(段1〜3)。

結果は、NurbsCurveDataが持つ次数・形・次元・CV・ノット・ウェイトと突き合わせる。
数学型と同じくシーンを変えないので、Undo・fast の性質は当てはまらない(表は ``writes=False``)。
表の書き方と段の意味は ``support/argumentSweep.py`` と ``__tests__/README.md`` を参照する。
"""

import inspect
import sys
import unittest

import maya.api.OpenMaya as om2

import mlib

mlib.reload()

from support.argumentSweep import ArgumentSweepCase
from support.argumentTable import Method

from mlib.maths import NurbsCurveData


def _curve(case):
    """次数1・3つのCVの値を返す。"""
    return NurbsCurveData(degree=1, cvs=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0)])


def _value(case, target):
    return list(target._key()) if isinstance(target, NurbsCurveData) else None


def _constructor(cls):
    """コンストラクターを、``__init__`` の署名と docstring を持つ関数にする。"""

    def construct(*args, **kwargs):
        return cls(*args, **kwargs)

    signature = inspect.signature(cls.__init__)
    construct.__signature__ = signature.replace(parameters=list(signature.parameters.values())[1:])
    construct.__doc__ = cls.__init__.__doc__
    return construct


def _expect_init(case, call):
    """指定した成分はその値を持ち、knotsを省いてほかを指定したときは CVの数+次数-1個の一様なノットになる。"""
    kwargs = {name: value for name, value in call.kwargs.items() if value is not None}
    result = call.result
    case.assertIs(type(result), NurbsCurveData)
    if "degree" in kwargs:
        case.assertEqual(result.degree, kwargs["degree"])
    if "form" in kwargs:
        case.assertEqual(result.form, kwargs["form"].lower())
    if "dimension" in kwargs:
        case.assertEqual(result.dimension, kwargs["dimension"])
    if "cvs" in kwargs:
        case.assertEqual(len(result.cvs), len(list(kwargs["cvs"])))
    if "weights" in kwargs:
        case.assertEqual(result.weights, [float(item) for item in kwargs["weights"]])
    if "knots" in kwargs:
        case.assertEqual(result.knots, [float(item) for item in kwargs["knots"]])
    elif any(name in kwargs for name in ("degree", "form", "cvs")) and result.spans >= 1:
        case.assertEqual(len(result.knots), len(result.cvs) + result.degree - 1)
    elif "value" in kwargs:
        case.assertEqual(result.knots, kwargs["value"].knots)


def _expect_equivalent(case, call):
    """数と種類が同じで、成分の差の最大が tolerance 以下なら True。"""
    mine, other = call.target, call.kwargs["other"]
    tolerance = call.kwargs.get("tolerance", 1e-10)
    same = (mine.degree, mine.form, mine.dimension, len(mine.cvs), len(mine.knots), mine.weights is None) == (
        other.degree,
        other.form,
        other.dimension,
        len(other.cvs),
        len(other.knots),
        other.weights is None,
    )
    if same:
        differences = [abs(a - b) for p, q in zip(mine.cvs, other.cvs) for a, b in zip(p, q)] + [abs(a - b) for a, b in zip(mine.knots, other.knots)]
        same = max(differences, default=0.0) <= tolerance + 1e-12
    case.assertIs(call.result, same)


def _expect_copy(case, call):
    case.assertIs(type(call.result), NurbsCurveData)
    case.assertIsNot(call.result, call.target)
    case.assertEqual(call.result, call.target)


#: CVの候補(なし・3成分・2成分・om2 の型)。
CVS = (None, [(0, 0, 0), (1, 0, 0), (1, 1, 0)], [(0, 0), (2, 0), (2, 2), (0, 2)], [om2.MPoint(0, 0, 0), om2.MVector(1, 1, 1)])


METHODS = (
    Method(
        "isEquivalent",
        _curve,
        args=(NurbsCurveData(),),
        values={
            "other": (
                NurbsCurveData(),
                _curve(None),
                NurbsCurveData(_curve(None), cvs=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 1e-11)]),
                NurbsCurveData(_curve(None), form="periodic"),
            )
        },
        replace=("other",),
        invalid={"other": ((1.0, 2.0, 3.0), "abc", None)},
        expect=_expect_equivalent,
        state=_value,
        writes=False,
    ),
    Method(
        "__init__",
        _curve,
        function=_constructor(NurbsCurveData),
        values={
            "value": (None, _curve(None)),
            "degree": (None, 1, 2),
            "form": (None, "open", "closed", "PERIODIC"),
            "cvs": CVS,
            "knots": (None, [0, 1, 2], (0.0, 0.5, 1.0, 2.0)),
            "weights": (None, [1.0, 0.5, 1.0]),
            "dimension": (None, 2, 3),
        },
        replace=("value", "degree", "form", "cvs", "knots", "weights", "dimension"),
        invalid={
            "value": ("abc", 1.0, object()),
            "degree": (0, -1, 1.5, "a", True),
            "form": ("line", 1),
            "cvs": ("abc", [(1, 2, 3, 4, 5)], [(float("nan"), 0, 0)]),
            "knots": ("abc", [0, float("inf")]),
            "weights": ("abc", [1, "a"]),
            "dimension": (1, 4, True, "3"),
        },
        expect=_expect_init,
        state=_value,
        writes=False,
    ),
    Method("copy", _curve, expect=_expect_copy, state=_value, writes=False),
)


class NurbsCurveDataArgumentSweepTest(ArgumentSweepCase):
    """NurbsCurveDataの公開メソッドの引数を網羅する。"""

    METHODS = METHODS


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
