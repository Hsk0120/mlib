"""明示的なOpenMaya編集の値・Undo・エラー時のコンテキストを検証する。"""

import sys
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import maya.cmds as cmds

import mlib

mlib.reload()


class FastEditTest(unittest.TestCase):
    def setUp(self):
        cmds.file(new=True, force=True)
        cmds.undoInfo(state=True)

    def api_only(self):
        stack = ExitStack()
        for name in ("setAttr", "xform", "polyEditUV", "undoInfo"):
            stack.enter_context(patch.object(cmds, name, side_effect=AssertionError(name)))
        return stack

    def test_plug_and_undo(self):
        """Plug.setのfast=Trueはcmdsを呼ばずUndoにも残さず、fastがbool以外はTypeError、ロック中はRuntimeErrorになる。"""
        node = mlib.getNode(cmds.createNode("transform"))
        sentinel = cmds.createNode("transform")
        cmds.setAttr(sentinel + ".tx", 5)
        undo_name = cmds.undoInfo(query=True, undoName=True)
        with self.api_only():
            node.getPlug("tx").set(12, fast=True)
            node.getPlug("visibility").set(False, fast=True)
        self.assertEqual(cmds.undoInfo(query=True, undoName=True), undo_name)
        cmds.undo()
        self.assertEqual(cmds.getAttr(sentinel + ".tx"), 0)
        self.assertEqual(cmds.getAttr(node.getName(full=True) + ".tx"), 12)
        node.getPlug("tx").set(24)
        cmds.undo()
        self.assertEqual(node.getPlug("tx").get(), 12)
        with self.assertRaises(TypeError):
            node.getPlug("tx").set(0, fast=1)
        cmds.setAttr(node.getName(full=True) + ".tx", lock=True)
        with self.assertRaises(RuntimeError):
            node.getPlug("tx").set(0, fast=True)
        cmds.setAttr(node.getName(full=True) + ".tx", lock=False)
        node.getPlug("tx").set(33)
        cmds.undo()
        self.assertEqual(node.getPlug("tx").get(), 12)

    def test_transform_and_joint(self):
        """transformとjointで、fast=TrueのsetTranslationとsetRotateが通常の書き込みと同じマトリクスになる。"""
        for kind in ("transform", "joint"):
            node = mlib.getNode(cmds.createNode(kind))
            node.setTranslation((2, 3, 4), at=4)
            node.setRotate((15, 20, 30), unit="deg")
            expected = list(node.getMatrix())
            node.setTranslation((0, 0, 0), at=4)
            node.setRotate((0, 0, 0))
            with self.api_only():
                node.setTranslation((2, 3, 4), fast=True, at=4)
                node.setRotate((15, 20, 30), unit="deg", fast=True)
            for a, b in zip(node.getMatrix(), expected):
                self.assertAlmostEqual(a, b, places=7)

    def test_skin(self):
        """normalizeWeightsの0・1・2それぞれで、fast=TrueのSkinCluster.setWeightsが通常の書き込みと同じウェイトになる。"""
        mesh = cmds.polyPlane(ch=False, sx=2, sy=2)[0]
        joints = [cmds.createNode("joint") for _ in range(3)]
        skin = mlib.getNode(cmds.skinCluster(joints, mesh, toSelectedBones=True)[0])
        for normalize in (0, 1, 2):
            cmds.setAttr(skin.getName(full=True) + ".normalizeWeights", normalize)
            skin.setWeights(joints, [0.2, 0.3, 0.5], broadcast=True)
            expected = list(skin.getWeights(joints))
            skin.setWeights(joints, [1, 0, 0], broadcast=True)
            with self.api_only():
                skin.setWeights(joints, [0.2, 0.3, 0.5], fast=True, broadcast=True)
            self.assertEqual(list(skin.getWeights(joints)), expected)

    def test_units_flags_and_ls_joints(self):
        """fastの書き込みはUIの角度・長さの単位に左右されず、lsが返すJointsの移動とsetAttrFlagsもcmdsを呼ばずに書ける。"""
        node = mlib.getNode(cmds.createNode("transform"))
        old_angle = cmds.currentUnit(query=True, angle=True)
        old_linear = cmds.currentUnit(query=True, linear=True)
        try:
            for angle in ("deg", "rad"):
                for linear in ("cm", "m"):
                    cmds.currentUnit(angle=angle, linear=linear)
                    with self.api_only():
                        node.getPlug("rx").set(0.4, unit="rad", fast=True)
                        node.getPlug("tx").set(0.6, fast=True)
                    self.assertAlmostEqual(node.getPlug("rx").mplug().asMAngle().asRadians(), 0.4)
                    self.assertAlmostEqual(node.getPlug("tx").mplug().asMDistance().asCentimeters(), 0.6)
        finally:
            cmds.currentUnit(angle=old_angle, linear=old_linear)
        joints = [cmds.createNode("joint") for _ in range(2)]
        collection = mlib.ls(joints, type="joint")
        self.assertIsInstance(collection, mlib.Joints)
        with self.api_only():
            for joint in collection:
                joint.setTranslation((1, 2, 3), fast=True, at=4)
            node.setAttrFlags(["tx"], locked=True, keyable=False, channelBox=True, fast=True)
        self.assertTrue(cmds.getAttr(node.getName(full=True) + ".tx", lock=True))
        for joint in joints:
            self.assertEqual(cmds.getAttr(joint + ".translate")[0], (1, 2, 3))

    def test_skin_sparse_subset_and_limits(self):
        """インフルエンスを外したskinClusterで、一部のジョイントだけのfastのsetWeightsがmaxInfluencesとロックのもとでも通常と同じ結果になる。"""
        mesh = cmds.polyPlane(ch=False, sx=1, sy=1)[0]
        joints = [cmds.createNode("joint") for _ in range(4)]
        skin = mlib.getNode(cmds.skinCluster(joints, mesh, toSelectedBones=True)[0])
        cmds.skinCluster(skin.getName(full=True), edit=True, removeInfluence=joints[1])
        joints.pop(1)
        for maintain in (False, True):
            cmds.setAttr(skin.getName(full=True) + ".maxInfluences", 1)
            cmds.setAttr(skin.getName(full=True) + ".maintainMaxInfluences", maintain)
            cmds.setAttr(joints[2] + ".liw", True)
            skin.setWeights(joints, [0.2, 0.3, 0.5], broadcast=True)
            skin.setWeights([joints[2]], [0.4, 0.3, 0.2, 0.1])
            expected = list(skin.getWeights(joints))
            skin.setWeights(joints, [0.2, 0.3, 0.5], broadcast=True)
            with self.api_only():
                skin.setWeights([joints[2]], [0.4, 0.3, 0.2, 0.1], fast=True)
            self.assertEqual(list(skin.getWeights(joints)), expected)

    def test_data_types_and_connections(self):
        """fastのPlug.setはstring・doubleArray・matrix・time・enumを書け、範囲外の値と入力接続のあるPlugはRuntimeErrorになる。"""
        node = mlib.getNode(cmds.createNode("network"))
        for name, kind in [("text", "string"), ("numbers", "doubleArray"), ("matrixValue", "matrix")]:
            cmds.addAttr(node.getName(full=True), longName=name, dataType=kind)
        cmds.addAttr(node.getName(full=True), longName="timeValue", attributeType="time")
        cmds.addAttr(node.getName(full=True), longName="choice", attributeType="enum", enumName="a:b:c")
        cmds.addAttr(node.getName(full=True), longName="limited", attributeType="double", minValue=0, maxValue=1)
        for value in (-1, 2):
            with self.assertRaises(RuntimeError):
                node.getPlug("limited").set(value, fast=True)
        self.assertEqual(cmds.getAttr(node.getName(full=True) + ".limited"), 0)
        with self.api_only():
            node.getPlug("text").set("hello", fast=True)
            node.getPlug("numbers").set([1.0, 2.0, 3.0], fast=True)
            node.getPlug("matrixValue").set([1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 2, 3, 4, 1], fast=True)
            node.getPlug("timeValue").set(12, timeUnit="sec", fast=True)
            node.getPlug("choice").set(2, fast=True)
        self.assertEqual(cmds.getAttr(node.getName(full=True) + ".text"), "hello")
        self.assertEqual(list(cmds.getAttr(node.getName(full=True) + ".numbers")), [1, 2, 3])
        self.assertEqual(node.getPlug("timeValue").mplug().asMTime().asUnits(__import__("maya.api.OpenMaya", fromlist=["MTime"]).MTime.kSeconds), 12)
        self.assertEqual(cmds.getAttr(node.getName(full=True) + ".choice"), 2)
        with self.api_only():
            node.getPlug("timeValue").set(36, fast=True)
        self.assertAlmostEqual(node.getPlug("timeValue").mplug().asMTime().asUnits(__import__("maya.api.OpenMaya", fromlist=["MTime"]).MTime.uiUnit()), 36)
        self.assertAlmostEqual(node.getPlug("timeValue").get(), 36)
        a, b = [cmds.createNode("transform") for _ in range(2)]
        cmds.connectAttr(a + ".tx", b + ".tx")
        with self.assertRaises(RuntimeError):
            mlib.getNode(b).getPlug("tx").set(10, fast=True)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
