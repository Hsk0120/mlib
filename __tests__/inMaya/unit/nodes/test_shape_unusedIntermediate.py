"""未使用中間Shapeの選別とUndo可能な削除を検証する。"""

import sys
import unittest
import uuid
from unittest import mock

import maya.cmds as cmds

import mlib

mlib.reload()


class UnusedIntermediateShapesTest(unittest.TestCase):
    def setUp(self):
        self.ns = "unusedShape_" + uuid.uuid4().hex
        cmds.namespace(add=self.ns)
        self.transform = mlib.getNode(cmds.polyCube(name=self.ns + ":mesh")[0])

    def tearDown(self):
        cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)

    def intermediate(self, node_type="mesh"):
        shape = cmds.createNode(node_type, name=self.ns + ":unused", parent=self.transform.getName(full=True))
        cmds.setAttr(shape + ".intermediateObject", True)
        return mlib.getNode(shape)

    def test_delete_multiple_types_undo_redo_and_parent_survives(self):
        """deleteUnusedIntermediateShapesは複数の型の未使用の中間シェイプを消してUndo・Redoでき、表示シェイプと空になる親は残る。"""
        shapes = [self.intermediate(t) for t in ("mesh", "nurbsCurve", "nurbsSurface")]
        names = [s.getName(full=True) for s in shapes]
        self.assertEqual(self.transform.getUnusedIntermediateShapes(), shapes)
        visible = self.transform.getShape().getName(full=True)
        self.assertIsNone(self.transform.deleteUnusedIntermediateShapes())
        self.assertTrue(cmds.objExists(visible))
        self.assertTrue(all(not cmds.objExists(n) for n in names))
        cmds.undo()
        self.assertTrue(all(cmds.objExists(n) for n in names))
        cmds.redo()
        self.assertTrue(all(not cmds.objExists(n) for n in names))
        parent = cmds.createNode("transform", name=self.ns + ":empty")
        only = cmds.createNode("mesh", parent=parent, name=self.ns + ":only")
        cmds.setAttr(only + ".intermediateObject", True)
        mlib.getNode(parent).deleteUnusedIntermediateShapes()
        self.assertTrue(cmds.objExists(parent))

    def test_keeps_skin_history_and_custom_consumers(self):
        """スキンの履歴とmessageでつながる中間シェイプは残し、未使用のものだけを対象にする。"""
        joint = cmds.createNode("joint", name=self.ns + ":joint")
        skin = mlib.getNode(cmds.skinCluster(joint, self.transform.getName(full=True), name=self.ns + ":skin")[0])
        cmds.rename(skin.getBindPose().getName(full=True), self.ns + ":pose")
        unused = self.intermediate()
        message_used = self.intermediate()
        consumer = cmds.createNode("network", name=self.ns + ":consumer")
        cmds.addAttr(consumer, longName="sourceShape", attributeType="message")
        cmds.connectAttr(message_used.getName(full=True) + ".message", consumer + ".sourceShape")
        self.assertEqual(self.transform.getUnusedIntermediateShapes(), [unused])
        self.transform.deleteUnusedIntermediateShapes()
        self.assertTrue(message_used.isValid())
        self.assertEqual(self.transform.getSkinClusters(), [skin])

    def test_shading_membership_input_history_and_upstream_survive(self):
        """入力履歴を持つ未使用の中間シェイプを消しても上流のノードは残り、Undoでシェイプと接続が戻る。"""
        other = cmds.polyCube(name=self.ns + ":other")[0]
        shape = cmds.listRelatives(other, shapes=True, fullPath=True)[0]
        generator = cmds.listConnections(shape + ".inMesh", source=True, destination=False)[0]
        cmds.rename(generator, self.ns + ":generator")
        generator = self.ns + ":generator"
        shape = cmds.parent(shape, self.transform.getName(full=True), shape=True, relative=True)[0]
        cmds.setAttr(shape + ".intermediateObject", True)
        self.assertEqual(self.transform.getUnusedIntermediateShapes(), [mlib.getNode(shape)])
        self.transform.deleteUnusedIntermediateShapes()
        self.assertTrue(cmds.objExists(generator))
        cmds.undo()
        self.assertTrue(cmds.objExists(shape))
        self.assertTrue(cmds.isConnected(generator + ".output", shape + ".inMesh"))

    def test_keeps_custom_set_membership_and_indirect_instances(self):
        """セットのメンバーの中間シェイプと、親のトランスフォームがインスタンス化された中間シェイプは対象にしない。"""
        member = self.intermediate()
        object_set = cmds.sets(empty=True, name=self.ns + ":set")
        cmds.sets(member.getName(full=True), add=object_set)
        self.assertEqual(self.transform.getUnusedIntermediateShapes(), [])
        unused = self.intermediate()
        cmds.instance(self.transform.getName(full=True), name=self.ns + ":instance")
        self.assertEqual(self.transform.getUnusedIntermediateShapes(), [])
        self.transform.deleteUnusedIntermediateShapes()
        self.assertTrue(unused.isValid())

    def test_skips_locks_instances_and_descendants(self):
        """ロックされたもの・インスタンスのシェイプ・子孫の中間シェイプは対象にせず、消すものが無ければUndoにも残さない。"""
        locked = self.intermediate()
        cmds.lockNode(locked.getName(full=True), lock=True)
        instanced = self.intermediate()
        other = cmds.createNode("transform", name=self.ns + ":other")
        cmds.parent(instanced.getName(full=True), other, add=True, shape=True)
        child = cmds.createNode("transform", name=self.ns + ":child", parent=self.transform.getName(full=True))
        descendant = cmds.createNode("mesh", name=self.ns + ":descendant", parent=child)
        cmds.setAttr(descendant + ".intermediateObject", True)
        try:
            self.assertEqual(self.transform.getUnusedIntermediateShapes(), [])
            undo_name = cmds.undoInfo(query=True, undoName=True)
            self.transform.deleteUnusedIntermediateShapes()
            self.assertEqual(cmds.undoInfo(query=True, undoName=True), undo_name)
            self.assertTrue(cmds.objExists(descendant))
        finally:
            cmds.lockNode(locked.getName(full=True), lock=False)

    def test_failure_rolls_back(self):
        """削除の途中でRuntimeErrorになると、先に消した中間シェイプも元に戻る。"""
        first, second = self.intermediate(), self.intermediate()
        names = [first.getName(full=True), second.getName(full=True)]
        original = cmds.delete

        def fail_after_first(nodes, **kwargs):
            if isinstance(nodes, list) and nodes == names:
                original(nodes[0])
                raise RuntimeError("Injected deletion failure")
            return original(nodes, **kwargs)

        with mock.patch("maya.cmds.delete", side_effect=fail_after_first):
            with self.assertRaisesRegex(RuntimeError, "Injected"):
                self.transform.deleteUnusedIntermediateShapes()
        self.assertTrue(all(cmds.objExists(n) for n in names))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
