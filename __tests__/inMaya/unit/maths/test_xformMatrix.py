"""``mlib.maths.xformMatrix`` のテスト。

XformMatrix が xform のデータの37個の値をそのまま持ち、Maya のアトリビュートの名前のプロパティで読み書きでき、
合成したマトリクスが Maya の joint・transform のローカルのマトリクスと一致することを確かめる。
"""

import math
import random
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.maths import EulerRotate, Matrix, Quaternion, Scale, Shear, Transformation, Translate, XformMatrix


def random_xform(rng, flag=True):
    """乱数の37個の値(長さ1でないクォータニオンを含む)を返す。"""
    values = [rng.uniform(-10.0, 10.0) for _ in range(36)]
    values[6] = rng.randint(0, 5)
    values[33:36] = [rng.choice((-1.0, 1.0)) * rng.uniform(0.1, 4.0) for _ in range(3)]
    return [*values, flag]


class ValueTest(unittest.TestCase):
    """シーンに触れない値としての動き。"""

    def test_defaults_and_types(self):
        """引数なしは何も変換しない値で、各プロパティはmlibの数学型の複製を返し、親を持たない。"""
        value = XformMatrix()
        self.assertEqual(value._xform_values(), (1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0, *([0.0] * 18), 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0, True))
        types = {
            "translate": Translate,
            "rotate": EulerRotate,
            "scale": Scale,
            "shear": Shear,
            "rotateAxis": Quaternion,
            "jointOrient": Quaternion,
            "rotatePivot": Translate,
            "rotatePivotTranslate": Translate,
            "scalePivot": Translate,
            "scalePivotTranslate": Translate,
            "inverseScale": Scale,
            "matrix": Matrix,
        }
        for name, cls in types.items():
            with self.subTest(name=name):
                self.assertIs(type(getattr(value, name)), cls)
        self.assertIs(value.segmentScaleCompensate, True)
        self.assertEqual(value.rotateOrder, 0)
        self.assertEqual(XformMatrix.__mro__, (XformMatrix, object))
        self.assertIs(mlib.XformMatrix, XformMatrix)
        translate = value.translate
        translate.x = 5.0
        self.assertEqual(tuple(value.translate), (0.0, 0.0, 0.0))
        with self.assertRaises(TypeError):
            hash(value)

    def test_setters_round_trip(self):
        """3成分のプロパティは代入した値をそのまま読め、MPointはXYZだけを使う。"""
        value = XformMatrix()
        for name in ("translate", "scale", "shear", "rotatePivot", "rotatePivotTranslate", "scalePivot", "scalePivotTranslate", "inverseScale"):
            with self.subTest(name=name):
                setattr(value, name, (0.5, -2.0, 3.0))
                self.assertEqual(tuple(getattr(value, name)), (0.5, -2.0, 3.0))
                setattr(value, name, om2.MPoint(1.0, 2.0, 4.0))
                self.assertEqual(tuple(getattr(value, name)), (1.0, 2.0, 4.0))

    def test_rotation_and_order(self):
        """rotateにオイラー回転を渡すと回転順序も入り、rotateOrderの代入は向きを保ち、クォータニオンは今の回転順序で入る。"""
        value = XformMatrix(rotateOrder=2, rotate=(0.1, 0.2, 0.3))
        self.assertEqual((value.rotate.x, value.rotate.y, value.rotate.z, value.rotateOrder), (0.1, 0.2, 0.3, 2))
        before = value.rotate.asQuaternion()
        value.rotateOrder = 5
        self.assertEqual(value.rotate.order, 5)
        self.assertTrue(value.rotate.asQuaternion().isEquivalent(before, 1e-12))
        value.rotate = om2.MEulerRotation(0.3, 0.2, 0.1, om2.MEulerRotation.kYZX)
        self.assertEqual(value.rotateOrder, 1)
        target = om2.MEulerRotation(0.4, -0.2, 0.9).asQuaternion()
        value.rotate = target
        self.assertEqual(value.rotateOrder, 1)
        rotation = value.rotate.asQuaternion()
        self.assertTrue(rotation.isEquivalent(target, 1e-12) or rotation.isEquivalent(-target, 1e-12))

    def test_quaternions_keep_raw_values(self):
        """rotateAxis・jointOrientのクォータニオンは長さ1でなくても正規化せず、xyzwの順でそのまま持つ。"""
        value = XformMatrix(rotateAxis=om2.MQuaternion(0.1, 0.2, 0.3, 0.4), jointOrient=om2.MQuaternion(1.0, 2.0, 3.0, 4.0))
        self.assertEqual(tuple(value.rotateAxis), (0.1, 0.2, 0.3, 0.4))
        self.assertEqual(tuple(value.jointOrient), (1.0, 2.0, 3.0, 4.0))
        self.assertEqual(value._xform_values()[25:33], (0.1, 0.2, 0.3, 0.4, 1.0, 2.0, 3.0, 4.0))
        value.jointOrient = (0.0, 0.0, math.pi / 4.0)
        self.assertTrue(value.jointOrient.isEquivalent(om2.MEulerRotation(0.0, 0.0, math.pi / 4.0).asQuaternion(), 1e-12))

    def test_inverse_scale_is_parent_scale(self):
        """inverseScaleは親のスケールそのもので、xformのデータには逆数で入り、読むと1/値に戻る。"""
        value = XformMatrix(inverseScale=(2.0, 4.0, 0.5))
        self.assertEqual(value._xform_values()[33:36], (0.5, 0.25, 2.0))
        restored = XformMatrix._from_xform(value._xform_values())
        self.assertEqual(tuple(restored.inverseScale), (2.0, 4.0, 0.5))

    def test_segment_scale_compensate_changes_matrix(self):
        """segmentScaleCompensateがTrueなら1/inverseScaleを掛け、FalseならinverseScaleを使わない(値は残る)。"""
        value = XformMatrix(translate=(1.0, 2.0, 3.0), inverseScale=(2.0, 2.0, 2.0))
        on = value.matrix
        self.assertTrue(on.isEquivalent(Matrix(scale=(0.5, 0.5, 0.5), translate=(1.0, 2.0, 3.0)), 1e-12))
        value.segmentScaleCompensate = False
        self.assertTrue(value.matrix.isEquivalent(Matrix(translate=(1.0, 2.0, 3.0)), 1e-12))
        self.assertEqual(tuple(value.inverseScale), (2.0, 2.0, 2.0))
        self.assertEqual(tuple(value.asTransformation().inverseScale), (1.0, 1.0, 1.0))
        value.segmentScaleCompensate = True
        self.assertEqual(tuple(value.asTransformation().inverseScale), (2.0, 2.0, 2.0))

    def test_transformation_conversion(self):
        """Transformationから作ると全部の値が写ってsegmentScaleCompensateはTrue、asTransformationで同じマトリクスに戻る。"""
        source = Transformation(
            rotateOrder=3,
            translate=(1, 2, 3),
            rotate=(0.1, 0.2, 0.3),
            scale=(2, 3, 4),
            shear=(0.1, 0.2, 0.3),
            rotateAxis=(0.05, 0.1, 0.15),
            rotatePivot=(1, 0, 2),
            rotatePivotTranslate=(0.1, 0.2, 0.3),
            scalePivot=(0, 1, 0),
            scalePivotTranslate=(0.3, 0.2, 0.1),
            jointOrient=(0.2, 0.1, 0.3),
            inverseScale=(2, 2, 4),
        )
        value = XformMatrix(source)
        self.assertIs(value.segmentScaleCompensate, True)
        self.assertEqual(value.rotateOrder, 3)
        self.assertEqual(tuple(value.inverseScale), (2.0, 2.0, 4.0))
        self.assertTrue(value.matrix.isEquivalent(source.matrix, 1e-9))
        back = value.asTransformation()
        self.assertIs(type(back), Transformation)
        self.assertTrue(back.isEquivalent(source, 1e-9))
        matrix = Matrix(translate=(1, 2, 3), rotate=(0.1, 0.2, 0.3), scale=(2, 2, 2))
        self.assertTrue(XformMatrix(matrix).matrix.isEquivalent(matrix, 1e-9))
        self.assertTrue(XformMatrix(om2.MTransformationMatrix(om2.MMatrix(matrix))).matrix.isEquivalent(matrix, 1e-9))

    def test_xform_round_trip_is_exact(self):
        """乱数の37個の値(長さ1でないクォータニオン・負の逆数を含む)を_from_xformで読み、_xform_valuesで同じ値に戻る。"""
        rng = random.Random(7)
        for index in range(200):
            values = random_xform(rng, flag=bool(index % 2))
            with self.subTest(index=index):
                value = XformMatrix._from_xform(values)
                self.assertEqual(list(value._xform_values()), [*values[:6], int(values[6]), *values[7:]])
                self.assertEqual(value.copy()._xform_values(), value._xform_values())

    def test_from_xform_accepts_text(self):
        """getSetAttrCmdsの文字列(数とyes・no)を受け、数・最後の値・回転順序・逆数の0の誤りは例外になる。"""
        text = "1 1 1 0 0 0 3 1 2 3 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0 0 0.38268343236508978 0.92387953251128674 1 1 1 no".split()
        value = XformMatrix._from_xform(text)
        self.assertEqual(value.rotateOrder, 3)
        self.assertIs(value.segmentScaleCompensate, False)
        self.assertAlmostEqual(value.jointOrient.z, 0.38268343236508978)
        with self.assertRaises(ValueError):
            XformMatrix._from_xform(text[:-1])
        with self.assertRaises(TypeError):
            XformMatrix._from_xform([*text[:-1], "maybe"])
        with self.assertRaises(TypeError):
            XformMatrix._from_xform(["a", *text[1:]])
        with self.assertRaises(ValueError):
            XformMatrix._from_xform([*text[:6], "6", *text[7:]])
        with self.assertRaises(ValueError):
            XformMatrix._from_xform([*text[:33], "0", *text[34:]])

    def test_equality_copy_and_repr(self):
        """==はXformMatrixだけを比べ、segmentScaleCompensateの違いも区別し、isEquivalentは許容差で比べ、reprは主な値を表す。"""
        value = XformMatrix(translate=(1.0, 2.0, 3.0), jointOrient=(0.2, 0.0, 0.0))
        clone = value.copy()
        self.assertIsNot(clone, value)
        self.assertEqual(clone, value)
        clone.segmentScaleCompensate = False
        self.assertNotEqual(clone, value)
        self.assertFalse(clone.isEquivalent(value, 1.0))
        near = XformMatrix(value, translate=(1.0, 2.0, 3.0 + 1e-12))
        self.assertNotEqual(near, value)
        self.assertTrue(near.isEquivalent(value))
        self.assertFalse(near.isEquivalent(value, 0.0))
        for other in (1, None, Matrix(), Transformation(), "a"):
            with self.subTest(other=other):
                self.assertFalse(value == other)
                self.assertTrue(value != other)
        with self.assertRaises(TypeError):
            value.isEquivalent(Transformation())
        with self.assertRaises(ValueError):
            value.isEquivalent(clone, -1.0)
        text = repr(value)
        self.assertTrue(text.startswith("XformMatrix(translate=(1.0, 2.0, 3.0), rotate=EulerRotate("))
        self.assertTrue(text.endswith("segmentScaleCompensate=True)"))

    def test_invalid_inputs(self):
        """型の誤りはTypeError、成分の数・NaN・無限大・範囲外の回転順序・inverseScaleの0はValueErrorで、値は変わらない。"""
        value = XformMatrix()
        cases = (
            ("translate", "abc", TypeError),
            ("translate", 5, TypeError),
            ("translate", (1.0, 2.0), ValueError),
            ("scale", (1.0, float("nan"), 1.0), ValueError),
            ("rotate", (float("inf"), 0.0, 0.0), ValueError),
            ("jointOrient", om2.MQuaternion(float("nan"), 0.0, 0.0, 1.0), ValueError),
            ("rotateAxis", "abc", TypeError),
            ("rotateOrder", 6, ValueError),
            ("rotateOrder", True, TypeError),
            ("rotateOrder", 1.0, TypeError),
            ("inverseScale", (0.0, 1.0, 1.0), ValueError),
            ("inverseScale", (1.0, 1.0, -0.0), ValueError),
            ("segmentScaleCompensate", 1, TypeError),
            ("segmentScaleCompensate", None, TypeError),
        )
        for name, bad, error in cases:
            with self.subTest(name=name, bad=bad):
                with self.assertRaises(error):
                    setattr(value, name, bad)
        self.assertEqual(value, XformMatrix())
        with self.assertRaises(TypeError):
            XformMatrix(segmentScaleCompensate="yes")
        with self.assertRaises(ValueError):
            XformMatrix(inverseScale=(1, 0, 1))


class MayaParityTest(NamespaceCase):
    """合成したマトリクスが、Maya のノードのローカルのマトリクスと一致する。"""

    PREFIX = "mlibXformMatrix_"

    def _chain(self, ssc):
        cmds.select(clear=True)
        root = cmds.joint(name=self.name("root"))
        cmds.setAttr(root + ".s", 2, 3, 4)
        child = cmds.joint(name=self.name("child"), position=(1, 2, 3))
        cmds.setAttr(child + ".jo", 10, 20, 30)
        cmds.setAttr(child + ".r", 5, 6, 7)
        cmds.setAttr(child + ".ra", 3, 4, 5)
        cmds.setAttr(child + ".rotateOrder", 4)
        cmds.setAttr(child + ".ssc", ssc)
        return child

    def test_joint_matrix_matches_maya(self):
        """jointOrient・rotateAxis・inverseScale・segmentScaleCompensateを入れたmatrixがjointのmatrixアトリビュートと一致する。"""
        for ssc in (True, False):
            with self.subTest(ssc=ssc):
                child = self._chain(ssc)
                value = XformMatrix(
                    rotateOrder=4,
                    translate=cmds.getAttr(child + ".t")[0],
                    rotate=[math.radians(v) for v in (5, 6, 7)],
                    rotateAxis=[math.radians(v) for v in (3, 4, 5)],
                    jointOrient=[math.radians(v) for v in (10, 20, 30)],
                    inverseScale=(2, 3, 4),
                    segmentScaleCompensate=ssc,
                )
                self.assertSequenceAlmostEqual(list(value.matrix), cmds.getAttr(child + ".matrix"))
                cmds.delete(cmds.ls(self.ns + ":*"))


if __name__ == "__main__":
    unittest.main()
