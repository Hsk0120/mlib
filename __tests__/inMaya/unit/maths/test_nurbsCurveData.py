"""``mlib.maths.nurbsCurveData`` のテスト。

NurbsCurveData の作り方・既定のノット・プロパティの複製と検査・比べ方・書き込み前の検査と、
Maya がファイルへ書く文字列との往復を確かめる。シーンには触れない。
"""

import sys
import unittest

import maya.api.OpenMaya as om2

import mlib

mlib.reload()

from mlib.maths import NurbsCurveData, Vector


class NurbsCurveDataTest(unittest.TestCase):
    """値のクラスとしての動き。"""

    def test_default_and_knots(self):
        """既定は次数3・open・CVなしで、knotsを省くとMayaと同じ一様なノットを作る。"""
        empty = NurbsCurveData()
        self.assertEqual((empty.degree, empty.form, empty.cvs, empty.knots, empty.weights, empty.dimension), (3, "open", [], [], None, 3))
        cases = (
            (dict(degree=3, cvs=[(i, 0, 0) for i in range(4)]), [0, 0, 0, 1, 1, 1]),
            (dict(degree=1, cvs=[(i, 0, 0) for i in range(3)]), [0, 1, 2]),
            (dict(degree=3, form="closed", cvs=[(i, 0, 0) for i in range(5)]), [0, 0, 0, 1, 2, 2, 2]),
            (dict(degree=3, form="periodic", cvs=[(i, 0, 0) for i in range(11)]), list(range(-2, 11))),
            (dict(degree=3, cvs=[(0, 0, 0)]), []),
        )
        for kwargs, knots in cases:
            with self.subTest(kwargs=kwargs):
                self.assertEqual(NurbsCurveData(**kwargs).knots, [float(k) for k in knots])

    def test_properties_are_copies_and_checked(self):
        """プロパティは複製を返し、2成分のCVはzを0にし、MPointはxyzだけ使い、formは大文字も受ける。"""
        data = NurbsCurveData(degree=1, cvs=[(0, 0), om2.MPoint(1, 2, 3)], form="OPEN")
        cvs = data.cvs
        self.assertIsInstance(cvs[0], Vector)
        cvs[0].x = 9.0
        self.assertEqual(data.cvs[1], Vector(1, 2, 3))
        self.assertEqual(data.cvs[0], Vector(0, 0, 0))
        self.assertEqual(data.form, "open")
        self.assertEqual(data.spans, 1)
        invalid = (
            ("degree", 0, ValueError),
            ("degree", True, TypeError),
            ("degree", 1.0, TypeError),
            ("form", "line", ValueError),
            ("form", 1, TypeError),
            ("dimension", 4, ValueError),
            ("dimension", True, TypeError),
            ("cvs", [(1, 2, 3, 4, 5)], ValueError),
            ("cvs", [(float("nan"), 0, 0)], ValueError),
            ("cvs", "abc", TypeError),
            ("knots", [0, float("inf")], ValueError),
            ("knots", "abc", TypeError),
            ("weights", [1, "a"], TypeError),
        )
        for name, value, error in invalid:
            with self.subTest(name=name, value=value), self.assertRaises(error):
                setattr(NurbsCurveData(), name, value)
        data.weights = [1.0, 0.5]
        self.assertEqual(data.weights, [1.0, 0.5])
        data.weights = None
        self.assertIsNone(data.weights)

    def test_copy_equal_and_equivalent(self):
        """copyは別の同じ値、==は完全一致、isEquivalentは許容差で比べ、数が違えばFalse。"""
        data = NurbsCurveData(degree=1, cvs=[(0, 0, 0), (1, 0, 0), (1, 1, 0)])
        copy = data.copy()
        self.assertIsNot(copy, data)
        self.assertEqual(copy, data)
        moved = NurbsCurveData(data, cvs=[(0, 0, 0), (1, 0, 0), (1, 1, 1e-12)])
        self.assertNotEqual(moved, data)
        self.assertTrue(moved.isEquivalent(data))
        self.assertFalse(moved.isEquivalent(data, tolerance=0.0))
        self.assertFalse(NurbsCurveData(degree=1, cvs=[(0, 0, 0), (1, 0, 0)]).isEquivalent(data))
        with self.assertRaises(TypeError):
            data.isEquivalent("abc")
        with self.assertRaises(TypeError):
            NurbsCurveData("abc")
        with self.assertRaises(TypeError):
            hash(data)
        self.assertIn("NurbsCurveData(degree=1", repr(data))

    def test_validate(self):
        """書き込む前の検査は、CVの数・ノットの数と並び・ウェイトの数と値を確かめる。"""
        good = NurbsCurveData(degree=1, cvs=[(0, 0, 0), (1, 0, 0), (1, 1, 0)])
        good._validate("x")
        bad = (
            NurbsCurveData(degree=3, cvs=[(0, 0, 0)]),
            NurbsCurveData(good, knots=[0, 1]),
            NurbsCurveData(good, knots=[0, 2, 1]),
            NurbsCurveData(good, weights=[1, 1]),
            NurbsCurveData(good, weights=[1, 0, 1]),
        )
        for value in bad:
            with self.subTest(value=value), self.assertRaises(ValueError):
                value._validate("x")

    def test_tokens_round_trip(self):
        """Mayaの文字列から作った値は、cmds.setAttrの引数へ同じ値で戻る(有理・2次元を含む)。"""
        text = "2 1 2 yes 2 4 0 0 1 1 3 0 0 1 1 1 0.5 2 0 1"
        data = NurbsCurveData._from_tokens(text.split())
        self.assertEqual((data.degree, data.form, data.dimension, data.weights), (2, "periodic", 2, [1.0, 0.5, 1.0]))
        self.assertEqual(data.cvs[1], Vector(1, 1, 0))
        self.assertEqual(data._set_attr_arguments(), [2, 1, 2, True, 2, (0.0, 0.0, 1.0, 1.0), 4, 3, (0.0, 0.0, 1.0), (1.0, 1.0, 0.5), (2.0, 0.0, 1.0)])
        for broken in ("1 2 0 no 3 3 0 1", "1 2 5 no 3 3 0 1 2 3 0 0 0 1 0 0 1 1 0", "a b c"):
            with self.subTest(broken=broken), self.assertRaises(ValueError):
                NurbsCurveData._from_tokens(broken.split())


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
