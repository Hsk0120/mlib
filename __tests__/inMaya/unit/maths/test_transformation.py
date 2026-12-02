"""``mlib.maths.transformation`` のテスト。

Transformation が om2.MTransformationMatrix を継承し、ピボット・回転順序・rotateAxis・jointOrient・inverseScale を
持てること、合成したマトリクスが Maya の transform・joint のローカルのマトリクスと一致することを確かめる。
"""

import math
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.maths import EulerRotate, Matrix, Quaternion, Scale, Shear, Transformation, Translate


def same_rotation(a, b):
    """2つのクォータニオンが同じ回転かを返す(符号の違いは同じ回転とみなす)。"""
    a, b = om2.MQuaternion(a), om2.MQuaternion(b)
    return a.isEquivalent(b, 1e-12) or a.isEquivalent(-b, 1e-12)


class ValueTest(unittest.TestCase):
    """シーンに触れない値としての動き。"""

    def test_is_om2_type_and_defaults(self):
        """Transformationはom2.MTransformationMatrixの派生で、引数なしは単位の変換になる。"""
        value = Transformation()
        self.assertIsInstance(value, om2.MTransformationMatrix)
        self.assertEqual(tuple(value.translate), (0.0, 0.0, 0.0))
        self.assertEqual(tuple(value.scaleValue), (1.0, 1.0, 1.0))
        self.assertEqual(value.rotateOrder, 0)
        self.assertEqual(tuple(value.inverseScale), (1.0, 1.0, 1.0))
        self.assertTrue(value.matrix.isEquivalent(om2.MMatrix(), 1e-12))
        self.assertIs(mlib.Transformation, Transformation)

    def test_property_types_and_copies(self):
        """各プロパティは対応する数学型の複製を返し、書き換えても元の値は変わらない。"""
        value = Transformation(translate=(1, 2, 3), rotate=(0.1, 0.2, 0.3), scale=(2, 3, 4), shear=(0.1, 0.2, 0.3))
        types = {
            "translate": Translate,
            "rotate": EulerRotate,
            "quaternion": Quaternion,
            "scaleValue": Scale,
            "shearValue": Shear,
            "rotateAxis": Quaternion,
            "jointOrient": Quaternion,
            "rotatePivotValue": Translate,
            "rotatePivotTranslate": Translate,
            "scalePivotValue": Translate,
            "scalePivotTranslate": Translate,
            "inverseScale": Scale,
            "matrix": Matrix,
        }
        for name, cls in types.items():
            with self.subTest(name=name):
                self.assertIs(type(getattr(value, name)), cls)
        # 取得した値は複製で、書き換えても自身は変わらない。
        translate = value.translate
        translate.x = 100.0
        self.assertEqual(tuple(value.translate), (1.0, 2.0, 3.0))

    def test_setters_round_trip(self):
        """translate・scaleValue・shearValue・ピボット・inverseScaleは代入した値をそのまま読める。"""
        value = Transformation()
        cases = {
            "translate": (1.0, 2.0, 3.0),
            "scaleValue": (2.0, 3.0, 4.0),
            "shearValue": (0.1, 0.2, 0.3),
            "rotatePivotValue": (0.5, 0.25, -1.0),
            "rotatePivotTranslate": (0.1, 0.0, 0.2),
            "scalePivotValue": (1.0, -2.0, 3.0),
            "scalePivotTranslate": (0.3, 0.2, 0.1),
            "inverseScale": (2.0, 2.0, 4.0),
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                setattr(value, name, expected)
                self.assertEqual(tuple(getattr(value, name)), expected)

    def test_rotation_and_order(self):
        """rotateOrderを変えても回転は保たれ、rotateへの代入は回転順序も変え、quaternionへの代入は回転順序を保つ。"""
        value = Transformation(rotateOrder=2, rotate=(0.1, 0.2, 0.3))
        self.assertEqual(value.rotateOrder, 2)
        self.assertEqual((value.rotate.x, value.rotate.y, value.rotate.z, value.rotate.order), (0.1, 0.2, 0.3, 2))
        before = om2.MQuaternion(value.quaternion)
        value.rotateOrder = 5
        self.assertEqual(value.rotateOrder, 5)
        self.assertTrue(same_rotation(value.quaternion, before))
        value.rotate = om2.MEulerRotation(0.3, 0.2, 0.1, om2.MEulerRotation.kYZX)
        self.assertEqual(value.rotateOrder, om2.MEulerRotation.kYZX)
        target = om2.MEulerRotation(0.4, -0.2, 0.9).asQuaternion()
        value.quaternion = target
        self.assertEqual(value.rotateOrder, om2.MEulerRotation.kYZX)
        self.assertTrue(same_rotation(value.quaternion, target))

    def test_copy_equality_and_matrix_input(self):
        """copyは等しい別の値を返し、jointOrientが違えば等しくなく、ハッシュ不可で、MatrixとMTransformationMatrixから作れる。"""
        value = Transformation(translate=(1, 2, 3), rotate=(0.1, 0.2, 0.3), rotatePivot=(1, 0, 0), jointOrient=(0.2, 0, 0), inverseScale=(2, 2, 2))
        clone = value.copy()
        self.assertIsNot(clone, value)
        self.assertEqual(clone, value)
        self.assertTrue(clone.isEquivalent(value))
        clone.jointOrient = (0.3, 0, 0)
        self.assertNotEqual(clone, value)
        self.assertFalse(clone.isEquivalent(value))
        with self.assertRaises(TypeError):
            hash(value)
        matrix = Matrix(translate=(1, 2, 3), rotate=(0.1, 0.2, 0.3), scale=(2, 2, 2))
        from_matrix = Transformation(matrix)
        self.assertTrue(from_matrix.matrix.isEquivalent(matrix, 1e-9))
        from_om2 = Transformation(om2.MTransformationMatrix(om2.MMatrix(matrix)))
        self.assertTrue(from_om2.isEquivalent(from_matrix))

    def test_invalid_inputs(self):
        """文字列のtranslateとboolのrotateOrderはTypeError、2成分のscaleと範囲外のrotateOrderはValueError、isEquivalentにMatrixはTypeError。"""
        with self.assertRaises(TypeError):
            Transformation(translate="abc")
        with self.assertRaises(ValueError):
            Transformation(scale=(1, 2))
        with self.assertRaises(ValueError):
            Transformation(rotateOrder=6)
        with self.assertRaises(TypeError):
            Transformation(rotateOrder=True)
        with self.assertRaises(TypeError):
            Transformation().isEquivalent(Matrix())

    def test_inverse_scale_rejects_zero(self):
        """inverseScaleへ0(-0.0を含む)の成分を代入するとValueErrorになり、前の値とmatrixは変わらない。"""
        value = Transformation(inverseScale=(2.0, 2.0, 2.0))
        expected = list(value.matrix)
        for bad in ((0.0, 1.0, 1.0), (1, 0, 1), (1.0, 1.0, -0.0)):
            with self.subTest(inverseScale=bad):
                with self.assertRaises(ValueError):
                    value.inverseScale = bad
                self.assertEqual(tuple(value.inverseScale), (2.0, 2.0, 2.0))
                self.assertEqual(list(value.matrix), expected)
        with self.assertRaises(ValueError):
            Transformation(inverseScale=(0, 1, 1))
        value.inverseScale = (-1.0, 1e-9, 3.0)
        self.assertEqual(tuple(value.inverseScale), (-1.0, 1e-9, 3.0))


class MayaParityTest(NamespaceCase):
    """合成したマトリクスが、Maya のノードのローカルのマトリクスと一致する。"""

    PREFIX = "mlibTransformation_"

    def test_transform_matrix_matches_maya(self):
        """ピボット・shear・rotateAxis・回転順序を指定したTransformationのmatrixがtransformのmatrixアトリビュートと一致する。"""
        node = self.make()
        cmds.setAttr(node + ".rotateOrder", 3)
        values = {
            "t": (1, 2, 3),
            "r": (10, 20, 30),
            "s": (1.5, 2, 0.5),
            "sh": (0.1, 0.2, 0.3),
            "ra": (5, 6, 7),
            "rp": (0.5, 1, -1),
            "rpt": (0.1, 0.2, 0.3),
            "sp": (1, 0, 2),
            "spt": (0.3, 0.1, 0.2),
        }
        for name, item in values.items():
            cmds.setAttr(f"{node}.{name}", *item)
        value = Transformation(
            rotateOrder=3,
            translate=values["t"],
            rotate=[math.radians(v) for v in values["r"]],
            scale=values["s"],
            shear=values["sh"],
            rotateAxis=[math.radians(v) for v in values["ra"]],
            rotatePivot=values["rp"],
            rotatePivotTranslate=values["rpt"],
            scalePivot=values["sp"],
            scalePivotTranslate=values["spt"],
        )
        self.assertSequenceAlmostEqual(list(value.matrix), cmds.getAttr(node + ".matrix"))

    def test_joint_matrix_matches_maya(self):
        """jointOrient・rotateAxis・inverseScaleを指定したTransformationのmatrixがjointのmatrixアトリビュートと一致する。"""
        cmds.select(clear=True)
        root = cmds.joint(name=self.name("root"))
        cmds.setAttr(root + ".s", 2, 3, 4)
        child = cmds.joint(name=self.name("child"), position=(1, 2, 3))
        cmds.setAttr(child + ".jo", 10, 20, 30)
        cmds.setAttr(child + ".r", 5, 6, 7)
        cmds.setAttr(child + ".ra", 3, 4, 5)
        value = Transformation(
            translate=cmds.getAttr(child + ".t")[0],
            rotate=[math.radians(v) for v in (5, 6, 7)],
            rotateAxis=[math.radians(v) for v in (3, 4, 5)],
            jointOrient=[math.radians(v) for v in (10, 20, 30)],
            inverseScale=(2, 3, 4),
        )
        self.assertSequenceAlmostEqual(list(value.matrix), cmds.getAttr(child + ".matrix"))


class TransformationBoundaryTest(unittest.TestCase):
    """表示・比較の相手の型・プロパティの入力の境界。"""

    def test_repr(self):
        """reprはtranslate・rotate・scaleを表す。"""
        value = Transformation()
        value.translate = (1.0, 2.0, 3.0)
        value.scaleValue = (2.0, 2.0, 2.0)
        text = repr(value)
        self.assertTrue(text.startswith("Transformation(translate=(1.0, 2.0, 3.0), rotate=EulerRotate("))
        self.assertTrue(text.endswith("scale=(2.0, 2.0, 2.0))"))

    def test_equality_with_other_types(self):
        """om2.MTransformationMatrix系でない相手との==はFalse、!=はTrue。"""
        value = Transformation()
        for other in (1, None, Matrix(), "a"):
            with self.subTest(other=other):
                self.assertFalse(value == other)
                self.assertTrue(value != other)
        self.assertTrue(value == om2.MTransformationMatrix())

    def test_om2_methods_are_not_replaced(self):
        """scale・shear・rotatePivot・scalePivot は om2 のメソッドのまま呼べ、プロパティの値と同じ。"""
        value = Transformation(scale=(2, 3, 4), shear=(0.1, 0.2, 0.3), rotatePivot=(1, 2, 3), scalePivot=(-1, 0, 2))
        space = om2.MSpace.kTransform
        self.assertEqual(tuple(value.scale(space)), tuple(value.scaleValue))
        self.assertEqual(tuple(value.shear(space)), tuple(value.shearValue))
        self.assertEqual(tuple(value.rotatePivot(space))[:3], tuple(value.rotatePivotValue))
        self.assertEqual(tuple(value.scalePivot(space))[:3], tuple(value.scalePivotValue))

    def test_three_values_reject_non_numbers(self):
        """translateなどに数値でない要素・反復できない値を渡すとTypeErrorで、値は変わらない。"""
        value = Transformation()
        for name in ("translate", "rotate", "scaleValue"):
            for bad in ([1, "a", 3], 5, None):
                with self.subTest(name=name, bad=bad):
                    with self.assertRaises(TypeError):
                        setattr(value, name, bad)
        self.assertTrue(value == Transformation())

    def test_rotate_accepts_quaternion(self):
        """rotateへQuaternionを渡すとquaternionと同じ設定になり、om2のsetRotationと一致する。"""
        rotation = om2.MQuaternion(0.5, om2.MVector(0.3, 1.0, -0.2).normal())
        value = Transformation()
        value.rotate = Quaternion(rotation)
        expected = om2.MTransformationMatrix()
        expected.setRotation(rotation)
        self.assertTrue(value.asMatrix().isEquivalent(expected.asMatrix(), 1e-12))
        self.assertTrue(same_rotation(value.quaternion, rotation))


if __name__ == "__main__":
    unittest.main()
