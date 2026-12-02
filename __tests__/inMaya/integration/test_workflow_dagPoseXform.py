"""dagPose の ``xformMatrix`` を XformMatrix で読み書きする流れを確かめる。

読んだ値を別の要素へ書くと Maya の保存する行が同じになること、書いた値を ``dagPose -restore`` が戻すこと、
segmentScaleCompensate が no の場合、単位を m・deg にした場合、入力の接続がある要素の場合を見る。
"""

import math
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.maths import XformMatrix


def value_line(plug):
    """getSetAttrCmds の値の部分(``-type`` より後)を返す。"""
    lines = [line for line in plug.mplug().getSetAttrCmds(om2.MPlug.kAll, False) if "-type" in line]
    return lines[0].split("-type", 1)[1] if lines else None


class DagPoseXformTest(NamespaceCase):
    """dagPose の xformMatrix の往復。"""

    PREFIX = "mlibDagPoseXform_"

    def _chain(self, ssc=True):
        cmds.select(clear=True)
        root = cmds.joint(name=self.name("root"))
        child = cmds.joint(name=self.name("child"), position=(1, 2, 3))
        cmds.setAttr(root + ".s", 2, 3, 4)
        cmds.setAttr(child + ".jo", 10, 20, 30)
        cmds.setAttr(child + ".r", 5, 6, 7)
        cmds.setAttr(child + ".ra", 3, 4, 5)
        cmds.setAttr(child + ".rotateOrder", 3)
        cmds.setAttr(child + ".ssc", ssc)
        cmds.select(clear=True)
        return root, child

    def test_copy_element_is_identical(self):
        """読んだ値を別の要素へ書くと、segmentScaleCompensateがyes・noのどちらでもgetSetAttrCmdsの値が同じになる。"""
        for ssc in (True, False):
            with self.subTest(ssc=ssc):
                root, child = self._chain(ssc)
                pose = cmds.dagPose(root, child, save=True, name=self.name("pose#"))
                source = mlib.getPlug(f"{pose}.xformMatrix[1]")
                target = mlib.getPlug(f"{pose}.xformMatrix[9]")
                value = source.get()
                self.assertIs(value.segmentScaleCompensate, ssc)
                self.assertTrue(value_line(source).rstrip(";").endswith("yes" if ssc else "no"))
                target.set(value)
                self.assertEqual(value_line(target), value_line(source))
                cmds.delete(cmds.ls(self.ns + ":*"))

    def test_restore_uses_written_value(self):
        """書き換えた値をdagPose -restoreが戻す(rotate・jointOrient・rotateAxis・segmentScaleCompensate)。"""
        root, child = self._chain(True)
        pose = cmds.dagPose(root, child, save=True, name=self.name("pose"))
        plug = mlib.getPlug(f"{pose}.xformMatrix[1]")
        value = plug.get()
        value.rotate = (0.1, 0.2, 0.3)
        value.jointOrient = (0.0, 0.0, math.radians(45.0))
        value.rotateAxis = (math.radians(15.0), 0.0, 0.0)
        value.segmentScaleCompensate = False
        plug.set(value)
        cmds.dagPose(pose, restore=True)
        self.assertSequenceAlmostEqual(cmds.getAttr(child + ".r")[0], [math.degrees(v) for v in (0.1, 0.2, 0.3)], places=6)
        self.assertSequenceAlmostEqual(cmds.getAttr(child + ".jo")[0], [0.0, 0.0, 45.0], places=6)
        self.assertSequenceAlmostEqual(cmds.getAttr(child + ".ra")[0], [15.0, 0.0, 0.0], places=6)
        self.assertFalse(cmds.getAttr(child + ".ssc"))
        self.assertEqual(plug.get(), value)

    def test_units_do_not_change_values(self):
        """単位をm・degにしても、読む値・書く値は内部単位(cm・ラジアン)のままで、Maya の行も変わらない。"""
        root, child = self._chain(True)
        pose = cmds.dagPose(root, child, save=True, name=self.name("pose"))
        source = mlib.getPlug(f"{pose}.xformMatrix[1]")
        expected = source.get()
        line = value_line(source)
        for linear, angle in (("m", "deg"), ("mm", "rad")):
            with self.subTest(linear=linear, angle=angle):
                cmds.currentUnit(linear=linear, angle=angle)
                self.assertEqual(value_line(source), line)
                self.assertEqual(source.get(), expected)
                self.assertEqual(tuple(expected.translate), (1.0, 2.0, 3.0))
                target = mlib.getPlug(f"{pose}.xformMatrix[5]")
                target.set(expected)
                self.assertEqual(value_line(target), line)
                cmds.currentUnit(linear="cm", angle="deg")

    def test_connected_element(self):
        """入力の接続がある要素は接続元をたどって読み、書き込みはMayaが拒否する(RuntimeError)。"""
        root, child = self._chain(False)
        pose = cmds.dagPose(root, child, save=True, name=self.name("pose"))
        cmds.connectAttr(child + ".xformMatrix", f"{pose}.xformMatrix[4]")
        plug = mlib.getPlug(f"{pose}.xformMatrix[4]")
        self.assertEqual(plug.get(), mlib.getPlug(child + ".xformMatrix").get())
        with self.assertRaises(RuntimeError):
            plug.set(XformMatrix(), check=True)
        with self.assertRaises(RuntimeError):
            plug.set(XformMatrix())


if __name__ == "__main__":
    unittest.main()
