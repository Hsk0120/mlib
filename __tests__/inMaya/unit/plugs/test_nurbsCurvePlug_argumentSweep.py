"""NurbsCurvePlug の公開メソッドの引数を、表から網羅して確かめる(段1〜3)。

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

from mlib.maths import NurbsCurveData

#: 段1の時刻(MTime)の候補。
MTIME = (om2.MTime(5.0, om2.MTime.uiUnit()),)


def _curve(case):
    """円のカーブを作り、その local の Plug を返す。"""
    transform = cmds.circle(name=case.name("circle#"), constructionHistory=False)[0]
    shape = cmds.listRelatives(transform, shapes=True, fullPath=True)[0]
    return mlib.getNode(shape).getPlug("local")


def _pair(case):
    """複数形の確かめ用に、2つのカーブの (Plugs, 単数の並び) を返す。"""
    singles = [_curve(case), _curve(case)]
    return mlib.Plugs(singles), singles


def _expect_get(case, call):
    """NurbsCurveData で、11個のCVを持つ次数3の periodic のカーブ。"""
    case.assertIsInstance(call.result, NurbsCurveData)
    case.assertEqual((call.result.degree, call.result.form, len(call.result.cvs)), (3, "periodic", 11))


class NurbsCurvePlugArgumentSweepTest(ArgumentSweepCase):
    """NurbsCurvePlug の公開メソッドの引数を網羅する。"""

    METHODS = (Method("get", _curve, values={"time": MTIME}, expect=_expect_get, plural=_pair),)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
