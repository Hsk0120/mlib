"""XformMatrixの公開メソッドの引数を、表から網羅して確かめる(段1〜3)。

結果は、XformMatrixが持つxformのデータの37個の値と突き合わせる。
数学型はシーンを変えないので、Undo・fast の性質は当てはまらない(表は ``writes=False``)。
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

from mlib.maths import Matrix, Transformation, XformMatrix


def _xform(case):
    """translate・rotate・jointOrient・inverseScaleを持つ値を返す。"""
    return XformMatrix(translate=(1.0, 2.0, 3.0), rotate=(0.1, 0.2, 0.3), jointOrient=(0.0, 0.0, 0.4), inverseScale=(2.0, 2.0, 2.0))


def _value(case, target):
    return list(target._xform_values()) if isinstance(target, XformMatrix) else None


def _constructor(cls):
    """コンストラクターを、``__init__`` の署名と docstring を持つ関数にする。"""

    def construct(*args, **kwargs):
        return cls(*args, **kwargs)

    signature = inspect.signature(cls.__init__)
    construct.__signature__ = signature.replace(parameters=list(signature.parameters.values())[1:])
    construct.__doc__ = cls.__init__.__doc__
    return construct


def _xyz(value):
    """3成分の値を、比べられる数の並びにする(MPoint の w は除く)。"""
    return list(value)[:3]


#: 3成分の候補(なし・タプル・リスト・om2 の型)。
XYZ = (None, (1.0, 2.0, 3.0), [0, 0, 0], om2.MVector(-1.0, 0.5, 4.0), om2.MPoint(2.0, -2.0, 2.0))
#: 回転の候補(なし・XYZ のラジアン・回転順序つきのオイラー回転・クォータニオン)。
ROTATIONS = (None, (0.1, -0.2, 0.3), om2.MEulerRotation(0.5, 0.0, 0.25, om2.MEulerRotation.kYZX), om2.MQuaternion(0.0, 0.0, 0.7071, 0.7071))
#: 3成分の値をそのまま持つ引数の名前。
VECTORS = ("translate", "scale", "shear", "rotatePivot", "rotatePivotTranslate", "scalePivot", "scalePivotTranslate", "inverseScale")


def _expect_init(case, call):
    """成分の引数は、その値をそのまま持つ。segmentScaleCompensateは指定した値(省略時はvalueの値かTrue)。"""
    kwargs = {name: value for name, value in call.kwargs.items() if value is not None}
    case.assertIs(type(call.result), XformMatrix)
    for name in VECTORS:
        if name in kwargs:
            case.assertSequenceAlmostEqual(_xyz(getattr(call.result, name)), _xyz(kwargs[name]), places=9)
    for name in ("rotateAxis", "jointOrient"):
        if isinstance(kwargs.get(name), om2.MQuaternion):
            case.assertSequenceAlmostEqual(list(getattr(call.result, name)), list(kwargs[name]), places=12)
    if "rotateOrder" in kwargs and not isinstance(kwargs.get("rotate"), om2.MEulerRotation):
        case.assertEqual(call.result.rotateOrder, kwargs["rotateOrder"])
    flag = kwargs.get("segmentScaleCompensate")
    if flag is None:
        flag = kwargs["value"].segmentScaleCompensate if isinstance(kwargs.get("value"), XformMatrix) else True
    case.assertIs(call.result.segmentScaleCompensate, flag)
    if list(kwargs) == ["value"] and not isinstance(kwargs["value"], XformMatrix):
        source = kwargs["value"] if isinstance(kwargs["value"], Transformation) else Transformation(kwargs["value"])
        case.assertTrue(call.result.matrix.isEquivalent(source.matrix, 1e-9))


def _expect_equivalent(case, call):
    """segmentScaleCompensateが同じで、成分の差の最大が tolerance 以下なら True。"""
    mine, theirs = call.target._xform_values(), call.kwargs["other"]._xform_values()
    difference = max(abs(a - b) for a, b in zip(mine[:-1], theirs[:-1]))
    expected = mine[-1] == theirs[-1] and difference <= call.kwargs.get("tolerance", 1e-10) + 1e-12
    case.assertIs(call.result, expected)


def _expect_copy(case, call):
    case.assertIs(type(call.result), XformMatrix)
    case.assertIsNot(call.result, call.target)
    case.assertEqual(call.result, call.target)


def _expect_transformation(case, call):
    """Transformation で、合成したマトリクスが自身の matrix と同じ。"""
    case.assertIs(type(call.result), Transformation)
    case.assertTrue(call.result.matrix.isEquivalent(call.target.matrix, 1e-12))


METHODS = (
    Method(
        "isEquivalent",
        _xform,
        args=(XformMatrix(),),
        values={
            "other": (
                XformMatrix(),
                _xform(None),
                XformMatrix(_xform(None), translate=(1.25, 2.0, 3.0)),
                XformMatrix(_xform(None), segmentScaleCompensate=False),
            )
        },
        replace=("other",),
        invalid={"other": (Matrix(), Transformation(), (1.0, 2.0, 3.0), "abc", None)},
        expect=_expect_equivalent,
        state=_value,
        writes=False,
    ),
    Method(
        "__init__",
        _xform,
        function=_constructor(XformMatrix),
        values={
            "value": (None, _xform(None), Transformation(translate=(1.0, 2.0, 3.0), jointOrient=(0.1, 0.0, 0.0)), Matrix(), list(Matrix())),
            "translate": XYZ,
            "rotate": ROTATIONS,
            "rotateOrder": (None, 0, 3, 5),
            "scale": (None, (1.0, 1.0, 1.0), (2.0, 0.5, -1.0), om2.MVector(3.0, 3.0, 3.0)),
            "shear": (None, (0.0, 0.0, 0.0), (0.1, 0.2, 0.3)),
            "rotateAxis": ROTATIONS,
            "jointOrient": ROTATIONS,
            "rotatePivot": XYZ,
            "rotatePivotTranslate": XYZ,
            "scalePivot": XYZ,
            "scalePivotTranslate": XYZ,
            "inverseScale": (None, (1.0, 1.0, 1.0), (2.0, 4.0, 0.5)),
            "segmentScaleCompensate": (None, True, False),
        },
        replace=("value", "translate", "rotate", "rotateOrder", "scale", "shear", "rotateAxis", "jointOrient", "inverseScale", "segmentScaleCompensate"),
        invalid={
            "value": (list(range(15)), "abc", 1.0, object()),
            "rotateOrder": (6, -1, 1.5, "a", True),
            "inverseScale": ((0.0, 1.0, 1.0), "abc"),
            "segmentScaleCompensate": (1, "yes"),
        },
        expect=_expect_init,
        state=_value,
        writes=False,
    ),
    Method("copy", _xform, expect=_expect_copy, state=_value, writes=False),
    Method("asTransformation", _xform, expect=_expect_transformation, state=_value, writes=False),
)


class XformMatrixArgumentSweepTest(ArgumentSweepCase):
    """XformMatrixの公開メソッドの引数を網羅する。"""

    METHODS = METHODS


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
