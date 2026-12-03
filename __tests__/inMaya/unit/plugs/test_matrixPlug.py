"""``mlib.plugs.matrixPlug`` のテスト。

MatrixPlug の ``get(xform=True)`` と、``set`` に XformMatrix を渡したときの書き込み(dataType と attributeType の違い・
fast の例外・check・Undo 1回)を確かめる。
"""

import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.maths import Matrix, Transformation, XformMatrix


def set_attr_line(plug):
    """getSetAttrCmds の値の行(名前の部分を除く)を返す。"""
    lines = plug.mplug().getSetAttrCmds(om2.MPlug.kAll, False)
    return [line.split("-type", 1)[1] for line in lines if "-type" in line]


def sample():
    """jointOrient・rotateAxis・ピボット・segmentScaleCompensate=False を持つ値を返す。"""
    return XformMatrix(
        rotateOrder=3,
        translate=(1.0, 2.0, 3.0),
        rotate=(0.1, 0.2, 0.3),
        scale=(1.5, 2.0, 0.5),
        shear=(0.1, 0.0, 0.2),
        rotateAxis=om2.MQuaternion(0.1, 0.2, 0.3, 0.9),
        jointOrient=om2.MQuaternion(0.0, 0.0, 0.38268343236508978, 0.92387953251128674),
        rotatePivot=(0.5, 0.0, 0.0),
        scalePivotTranslate=(0.0, 0.25, 0.0),
        inverseScale=(2.0, 3.0, 4.0),
        segmentScaleCompensate=False,
    )


class MatrixPlugXformTest(NamespaceCase):
    """dataType・attributeType で足したマトリクスのアトリビュートと xform のデータ。"""

    PREFIX = "mlibMatrixPlug_"

    def _holder(self):
        node = self.make("transform", "holder#")
        cmds.addAttr(node, longName="dm", dataType="matrix")
        cmds.addAttr(node, longName="am", attributeType="matrix")
        return mlib.getNode(node)

    def test_write_stored_world_matrix(self):
        """dagPoseのworldMatrixは保存されて書き込めるので書け(Undo1回)、transformのworldMatrixはTypeError。"""
        joint = self.make("joint", "j#")
        pose = cmds.dagPose(joint, save=True, name=self.ns + ":pose")
        plug = mlib.getPlug(f"{pose}.worldMatrix[0]")
        value = plug.get()
        value[12] = 5.0
        self.assertIsNone(plug.set(value))
        self.assertEqual(cmds.getAttr(f"{pose}.worldMatrix[0]")[12], 5.0)
        cmds.undo()
        self.assertEqual(cmds.getAttr(f"{pose}.worldMatrix[0]")[12], 0.0)
        with self.assertRaises(TypeError):
            mlib.getPlug(f"{joint}.worldMatrix[0]").set(mlib.Matrix())

    def test_get_xform_from_plain_matrix(self):
        """ふつうのマトリクスの値はxform=Trueで分解したXformMatrix(ピボット・jointOrientは0、inverseScaleは1、segmentScaleCompensateはTrue)。"""
        node = self.make("transform", "plain#")
        cmds.setAttr(node + ".translate", 1.0, 2.0, 3.0)
        cmds.setAttr(node + ".rotate", 10.0, 20.0, 30.0)
        plug = mlib.getNode(node).getPlug("matrix")
        self.assertIs(type(plug), mlib.MatrixPlug)
        self.assertIsInstance(plug.get(), Matrix)
        value = plug.get(xform=True)
        self.assertIs(type(value), XformMatrix)
        self.assertSequenceAlmostEqual(list(value.matrix), cmds.getAttr(node + ".matrix"))
        self.assertEqual(tuple(value.jointOrient), (0.0, 0.0, 0.0, 1.0))
        self.assertEqual(tuple(value.inverseScale), (1.0, 1.0, 1.0))
        self.assertIs(value.segmentScaleCompensate, True)
        with self.assertRaises(TypeError):
            plug.get(xform=1)

    def test_data_type_keeps_xform(self):
        """dataType="matrix"へXformMatrixを書くとxformのデータのまま残り、get(xform=True)で同じ値に戻る。未設定はNone。"""
        node = self._holder()
        plug = node.getPlug("dm")
        self.assertIsNone(plug.get(xform=True))
        value = sample()
        plug.set(value)
        self.assertTrue(om2.MFnMatrixData(plug.mplug().asMObject()).isTransformation())
        self.assertEqual(plug.get(xform=True), value)
        self.assertSequenceAlmostEqual(list(plug.get()), list(value.matrix))

    def test_attribute_type_composes(self):
        """attributeType="matrix"はxformのデータを持てず、Mayaが合成したふつうのマトリクスになる(値はmatrixと同じ)。"""
        node = self._holder()
        plug = node.getPlug("am")
        value = sample()
        value.segmentScaleCompensate = True
        plug.set(value)
        self.assertFalse(om2.MFnMatrixData(plug.mplug().asMObject()).isTransformation())
        self.assertSequenceAlmostEqual(list(plug.get()), list(value.matrix))

    def test_transformation_is_written_as_matrix(self):
        """Transformationを渡すと、今までどおりasMatrix()のふつうのマトリクスとして書く。"""
        node = self._holder()
        plug = node.getPlug("dm")
        plug.set(Transformation(translate=(1.0, 2.0, 3.0), jointOrient=(0.5, 0.0, 0.0)))
        self.assertFalse(om2.MFnMatrixData(plug.mplug().asMObject()).isTransformation())
        self.assertSequenceAlmostEqual(list(plug.get()), list(Matrix(translate=(1.0, 2.0, 3.0))))

    def test_fast_check_and_undo(self):
        """fast=TrueのXformMatrixはNotImplementedError、check=Trueはロックと有限でない値を拒否し、書き込みはUndo 1回で戻る。"""
        node = self._holder()
        plug = node.getPlug("dm")
        plug.set(Matrix())
        before = set_attr_line(plug)
        with self.assertRaises(NotImplementedError):
            plug.set(sample(), fast=True)
        with self.assertRaises(NotImplementedError):
            plug.set(sample(), fast=True, safe=True)
        self.assertEqual(set_attr_line(plug), before)
        bad = sample()
        bad._translate = (float("nan"), 0.0, 0.0)
        with self.assertRaises(ValueError):
            plug.set(bad, check=True)
        self.assertEqual(set_attr_line(plug), before)
        cmds.setAttr(plug.getName(full=True), lock=True)
        with self.assertRaises(RuntimeError):
            plug.set(sample(), check=True)
        with self.assertRaises(RuntimeError):
            plug.set(sample())
        self.assertEqual(plug.set(sample(), safe=True), 1)
        cmds.setAttr(plug.getName(full=True), lock=False)
        self.assertEqual(set_attr_line(plug), before)
        self.flushUndo()
        plug.set(sample(), check=True)
        self.assertUndoesInOneStep(lambda: self.assertEqual(set_attr_line(plug), before), lambda: self.assertEqual(plug.get(xform=True), sample()))

    def test_get_xform_at_time(self):
        """time と xform=True を組み合わせると、その時刻の値をXformMatrixで返す。"""
        cmds.select(clear=True)
        joint = cmds.joint(name=self.name("timed"))
        cmds.setAttr(joint + ".jointOrient", 0.0, 0.0, 45.0)
        cmds.setKeyframe(joint + ".translateX", time=1, value=1.0)
        cmds.setKeyframe(joint + ".translateX", time=10, value=9.0)
        plug = mlib.MatrixPlug(mlib.getNode(joint), mlib.getNode(joint).getPlug("xformMatrix").mplug())
        self.assertIs(type(plug), mlib.MatrixPlug)
        value = plug.get(time=10, xform=True)
        self.assertIs(type(value), XformMatrix)
        self.assertAlmostEqual(value.translate.x, 9.0)
        self.assertAlmostEqual(value.jointOrient.z, 0.38268343236508978)
        self.assertIsInstance(plug.get(time=10), Matrix)


if __name__ == "__main__":
    unittest.main()
