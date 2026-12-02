"""XformMatrixPlug の公開メソッドの引数を、表から網羅して確かめる(段1〜3)。

表の書き方と段の意味は ``support/argumentSweep.py`` と ``__tests__/README.md`` を参照する。
"""

import sys
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.argumentSweep import ArgumentSweepCase
from support.argumentTable import Method

from mlib.maths import Matrix, XformMatrix

#: 段1の時刻(MTime)の候補。
MTIME = (om2.MTime(5.0, om2.MTime.uiUnit()),)


def _joint(case):
    """jointOrient を持つ子のジョイントを作り、その xformMatrix の Plug を返す。"""
    root = case.make("joint", "root#")
    child = case.make("joint", "child#", parent=root)
    cmds.setAttr(child + ".translate", 1.0, 2.0, 3.0)
    cmds.setAttr(child + ".jointOrient", 10.0, 20.0, 30.0)
    cmds.setKeyframe(child + ".translateX", time=1, value=1.0)
    cmds.setKeyframe(child + ".translateX", time=10, value=9.0)
    return mlib.getNode(child).getPlug("xformMatrix")


def _pair(case):
    """複数形の確かめ用に、2つのジョイントの (Plugs, 単数の並び) を返す。"""
    singles = [_joint(case), _joint(case)]
    return mlib.Plugs(singles), singles


def _expect_get(case, call):
    """xform を省くか True なら XformMatrix、False なら Matrix。time を渡さなければ合成したマトリクスが cmds.getAttr と同じ。"""
    if call.kwargs.get("xform", True):
        case.assertIsInstance(call.result, XformMatrix)
        matrix = call.result.matrix
    else:
        case.assertIsInstance(call.result, Matrix)
        matrix = call.result
    if call.kwargs.get("time") is None:
        case.assertSequenceAlmostEqual([matrix[i, j] for i in range(4) for j in range(4)], cmds.getAttr(call.target.getName(full=True)), places=6)


class XformMatrixPlugArgumentSweepTest(ArgumentSweepCase):
    """XformMatrixPlug の公開メソッドの引数を網羅する。"""

    METHODS = (Method("get", _joint, values={"time": MTIME}, expect=_expect_get, plural=_pair),)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
