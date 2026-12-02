"""``mlib.plugs.xformMatrixPlug`` のテスト。

transform の派生・dagPose の ``xformMatrix`` だけが XformMatrixPlug に選ばれ、``get()`` が xform のデータの
37個の値をすべて読み、``set()`` が xform のデータのまま書くことを確かめる。
"""

import math
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.maths import Matrix, XformMatrix


def value_line(plug):
    """getSetAttrCmds の値の部分(``-type`` より後)を返す。"""
    lines = [line for line in plug.mplug().getSetAttrCmds(om2.MPlug.kAll, False) if "-type" in line]
    return lines[0].split("-type", 1)[1] if lines else None


class XformMatrixPlugTest(NamespaceCase):
    """クラスの選ばれ方と、get・set。"""

    PREFIX = "mlibXformMatrixPlug_"

    def _chain(self):
        cmds.select(clear=True)
        root = cmds.joint(name=self.name("root"))
        child = cmds.joint(name=self.name("child"), position=(1, 2, 3))
        cmds.setAttr(root + ".s", 2, 3, 4)
        cmds.setAttr(child + ".jo", 0, 0, 45)
        cmds.setAttr(child + ".ra", 5, 0, 0)
        cmds.setAttr(child + ".rotateOrder", 2)
        cmds.setAttr(child + ".ssc", 0)
        cmds.select(clear=True)
        return root, child

    def test_class_selection(self):
        """transformの派生とdagPoseのxformMatrixだけがXformMatrixPlugで、getTypeはmatrix。dagPose全体はMultiPlug。"""
        root, child = self._chain()
        pose = cmds.dagPose(root, child, save=True, name=self.name("pose"))
        locator = cmds.spaceLocator(name=self.name("loc"))[0]
        handle = cmds.ikHandle(startJoint=root, endEffector=child, name=self.name("ik"))[0]
        for name in (f"{child}.xformMatrix", f"{locator}.xformMatrix", f"{handle}.xformMatrix", f"{pose}.xformMatrix[1]"):
            with self.subTest(name=name):
                plug = mlib.getPlug(name)
                self.assertIs(type(plug), mlib.XformMatrixPlug)
                self.assertEqual(plug.getType(), "matrix")
        node = mlib.getNode(child)
        # 2回目はノードが覚えた静的アトリビュートの情報から作るので、その経路でも同じクラスになることを確かめる。
        for _ in range(2):
            self.assertIs(type(node.getPlug("xformMatrix")), mlib.XformMatrixPlug)
        self.assertIs(type(mlib.getPlug(f"{pose}.xformMatrix")), mlib.MultiPlug)
        self.assertIs(type(mlib.getPlug(f"{pose}.xformMatrix").getElement(1)), mlib.XformMatrixPlug)
        for name in (f"{child}.matrix", f"{pose}.worldMatrix[1]", f"{child}.offsetParentMatrix"):
            with self.subTest(name=name):
                self.assertIs(type(mlib.getPlug(name)), mlib.MatrixPlug)
        other = self.make("network", "net#")
        cmds.addAttr(other, longName="xformMatrix", dataType="matrix")
        self.assertIs(type(mlib.getPlug(other + ".xformMatrix")), mlib.MatrixPlug)

    def test_get_reads_all_values(self):
        """jointのxformMatrixは、jointOrient(xyzw)・rotateAxis・回転順序・親のスケール・segmentScaleCompensateまで読める。"""
        _root, child = self._chain()
        plug = mlib.getPlug(child + ".xformMatrix")
        value = plug.get()
        self.assertIs(type(value), XformMatrix)
        self.assertEqual(tuple(value.translate), (1.0, 2.0, 3.0))
        self.assertEqual(value.rotateOrder, 2)
        self.assertSequenceAlmostEqual(list(value.jointOrient), [0.0, 0.0, 0.38268343236508978, 0.92387953251128674])
        self.assertSequenceAlmostEqual(list(value.rotateAxis), list(om2.MEulerRotation(math.radians(5.0), 0.0, 0.0).asQuaternion()))
        self.assertSequenceAlmostEqual(list(value.inverseScale), [2.0, 3.0, 4.0])
        self.assertIs(value.segmentScaleCompensate, False)
        self.assertSequenceAlmostEqual(list(value.matrix), cmds.getAttr(child + ".matrix"))
        matrix = plug.get(xform=False)
        self.assertIsInstance(matrix, Matrix)
        locator = cmds.spaceLocator(name=self.name("loc"))[0]
        plain = mlib.getPlug(locator + ".xformMatrix").get()
        self.assertEqual(plain, XformMatrix())

    def test_dag_pose_round_trip_and_undo(self):
        """dagPoseの要素から読んだ値を別の要素へ書くと、getSetAttrCmdsの値が同じになり、Undo 1回で戻る。値の無い要素はNone。"""
        root, child = self._chain()
        pose = cmds.dagPose(root, child, save=True, name=self.name("pose"))
        source = mlib.getPlug(f"{pose}.xformMatrix[1]")
        target = mlib.getPlug(f"{pose}.xformMatrix[7]")
        self.assertIsNone(target.get())
        self.flushUndo()
        target.set(source.get())
        self.assertUndoesInOneStep(lambda: self.assertIsNone(value_line(target)), lambda: self.assertEqual(value_line(target), value_line(source)))
        target.set(Matrix(translate=(1.0, 2.0, 3.0)))
        self.assertFalse(om2.MFnMatrixData(target.mplug().asMObject()).isTransformation())
        self.assertEqual(target.get(), XformMatrix(translate=(1.0, 2.0, 3.0)))
        with self.assertRaises(NotImplementedError):
            target.set(source.get(), fast=True)

    def test_connected_element_reads_source(self):
        """入力の接続がある要素は、接続元(choiceを通しても)をたどってxformのデータを読む。"""
        root, child = self._chain()
        pose = cmds.dagPose(root, child, save=True, name=self.name("pose"))
        choice = self.make("choice", "choice#")
        cmds.connectAttr(child + ".xformMatrix", choice + ".input[0]")
        cmds.connectAttr(choice + ".output", f"{pose}.xformMatrix[3]")
        value = mlib.getPlug(f"{pose}.xformMatrix[3]").get()
        self.assertEqual(value, mlib.getPlug(child + ".xformMatrix").get())
        self.assertIs(value.segmentScaleCompensate, False)


if __name__ == "__main__":
    unittest.main()
