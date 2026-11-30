"""専門ノードの照会・更新をMaya標準APIと照合する。"""

import sys
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds
from support.namespaceCase import NamespaceCase

import mlib


class CurveDerivativesTest(NamespaceCase):
    def test_derivatives_and_space(self):
        """getAtParamのderivativesはom2のgetDerivativesAtParamとローカル・ワールドの両方で一致し、範囲外のパラメーターはValueError。"""
        name = cmds.curve(name=self.name("curve"), degree=3, point=[(0, 0, 0), (1, 3, 0), (3, 2, 0), (4, 0, 1)])
        cmds.setAttr(name + ".scale", 2, 3, 4)
        curve = mlib.Node(name).getShape()
        self.flushUndo()
        for world in (False, True):
            with self.subTest(world=world):
                values = curve.getAtParam(0.4, world, secondOrder=True, resultType="derivatives")
                direct = curve.mfn().getDerivativesAtParam(0.4, space=om2.MSpace.kWorld if world else om2.MSpace.kObject, dUU=True)
                self.assertEqual(len(values), 3)
                for actual, expected in zip(values, direct):
                    self.assertSequenceAlmostEqual(actual, list(expected)[:3])
                self.assertEqual(len(curve.getAtParam(0.4, resultType="derivatives")), 2)
        self.assertUndoEmpty()
        with self.assertRaises(ValueError):
            curve.getAtParam(-10, resultType="derivatives")
        with self.assertRaises(TypeError):
            curve.getAtParam(0.4, False, ws=False, resultType="derivatives")
        with self.assertRaises(TypeError):
            curve.getAtParam(0.4, secondOrder=1, resultType="derivatives")

    def test_degenerate_derivative_is_zero(self):
        """2点が同じ位置のカーブでは、getAtParamのderivativesの1階微分の長さが0になる。"""
        name = cmds.curve(name=self.name("zero"), degree=1, point=[(1, 1, 1), (1, 1, 1)])
        curve = mlib.Node(name).getShape()
        self.assertAlmostEqual(curve.getAtParam(0.5, resultType="derivatives")[1].length(), 0)

    def test_periodic_endpoint_derivatives(self):
        """周期カーブでは、パラメーター範囲の始点と終点でgetAtParamのderivativesが一致する。"""
        name = cmds.circle(name=self.name("periodic"), constructionHistory=False)[0]
        curve = mlib.Node(name).getShape()
        start, end = curve.getParamRange()
        first = curve.getAtParam(start, secondOrder=True, resultType="derivatives")
        last = curve.getAtParam(end, secondOrder=True, resultType="derivatives")
        for a, b in zip(first, last):
            self.assertSequenceAlmostEqual(a, b)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
