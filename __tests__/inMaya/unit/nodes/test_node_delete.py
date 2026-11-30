"""Node.deleteへの委譲と標準削除のUndoを検証する。"""

import unittest
import uuid
from unittest.mock import patch

import maya.cmds as cmds

import mlib


class NodeDeleteTest(unittest.TestCase):
    """親子の一括削除とJoint専用処理との区別を確認する。"""

    def setUp(self):
        self.previous = cmds.namespaceInfo(currentNamespace=True, absoluteName=True)
        self.namespace = ":nodeDelete_" + uuid.uuid4().hex
        cmds.namespace(add=self.namespace)
        cmds.namespace(set=self.namespace)

    def tearDown(self):
        cmds.namespace(set=self.previous)
        cmds.namespace(removeNamespace=self.namespace, deleteNamespaceContent=True)

    def test_command_delegates_and_batch_undo(self):
        """mlib.deleteは重複・親子を含んでもcmds.deleteを1回だけ呼び、1回のUndo・Redoで戻る。"""
        root = mlib.createNode("transform", skipSelect=True)
        child = mlib.createNode("transform", parent=root, skipSelect=True)
        names = [root.getName(full=True), child.getName(full=True)]
        # 2026-10-26 の削除の一括化で、各Node.deleteへの委譲から1回のcmds.deleteへ変わった。
        # 重複・親子を含めてもMayaの1回の削除にまとめることを確かめる。
        with patch.object(cmds, "delete", wraps=cmds.delete) as method:
            mlib.delete([root, child, root])
            self.assertEqual(method.call_count, 1)
        self.assertTrue(all(not cmds.objExists(name) for name in names))
        cmds.undo()
        self.assertTrue(all(cmds.objExists(name) for name in names))
        cmds.redo()
        self.assertTrue(all(not cmds.objExists(name) for name in names))

    def test_instance_delete_and_invalid_node(self):
        """Node.deleteのあとノードは無効になり、もう一度のdeleteはRuntimeError。"""
        node = mlib.createNode("transform", skipSelect=True)
        node.delete()
        self.assertFalse(node.isValid())
        with self.assertRaises(RuntimeError):
            node.delete()

    def test_safe_preserves_incoming_outgoing_and_message(self):
        """skipConnected=Trueは入力・出力・messageの接続があるノードを消さずUndoにも残さず、既定では接続があっても消す。"""
        source = mlib.createNode("multiplyDivide", skipSelect=True)
        destination = mlib.createNode("multiplyDivide", skipSelect=True)
        cmds.connectAttr(source.getName(full=True) + ".outputX", destination.getName(full=True) + ".input1X")
        before_undo = cmds.undoInfo(query=True, undoName=True)
        self.assertIsNone(source.delete(skipConnected=True))
        self.assertIsNone(destination.delete(skipConnected=True))
        self.assertTrue(source.isValid() and destination.isValid())
        self.assertEqual(cmds.undoInfo(query=True, undoName=True), before_undo)
        owner = mlib.createNode("network", skipSelect=True)
        cmds.addAttr(owner.getName(full=True), longName="ref", attributeType="message")
        cmds.connectAttr(source.getName(full=True) + ".message", owner.getName(full=True) + ".ref")
        owner.delete(skipConnected=True)
        self.assertTrue(owner.isValid())
        destination.delete()  # 既定値は従来どおり接続があっても削除する。
        self.assertFalse(destination.isValid())

    def test_safe_protects_connected_descendants_and_shader_membership(self):
        """skipConnected=Trueは、接続のある子孫を持つノードとシェーディングに属するメッシュを消さない。"""
        root = mlib.createNode("transform", skipSelect=True)
        child = mlib.createNode("transform", parent=root, skipSelect=True)
        source = mlib.createNode("multiplyDivide", skipSelect=True)
        cmds.connectAttr(source.getName(full=True) + ".outputX", child.getName(full=True) + ".tx")
        root.delete(skipConnected=True)
        self.assertTrue(root.isValid() and child.isValid())
        mesh = mlib.getNode(cmds.polyCube(ch=False)[0]).getShape()
        mesh.getTransform().delete(skipConnected=True)
        self.assertTrue(mesh.isValid())
        mesh.delete(skipConnected=True)
        self.assertTrue(mesh.isValid())

    def test_safe_validation_and_no_exception_suppression(self):
        """skipConnectedがbool以外ならTypeError、ロックされたノードはskipConnected=TrueでもRuntimeErrorで、どちらもノードは残る。"""
        node = mlib.createNode("transform", skipSelect=True)
        with self.assertRaises(TypeError):
            node.delete(skipConnected="yes")
        self.assertTrue(node.isValid())
        cmds.lockNode(node.getName(full=True), lock=True)
        try:
            with self.assertRaises(RuntimeError):
                node.delete(skipConnected=True)
            self.assertTrue(node.isValid())
        finally:
            cmds.lockNode(node.getName(full=True), lock=False)

    def test_joint_arguments_are_accepted_by_every_node(self):
        """removeInfluence・transferToParent・repairはNode.deleteにもあり、Joint以外では型だけを確かめて削除する。"""
        for flags in ({"removeInfluence": 1}, {"transferToParent": None}, {"repair": "yes"}):
            node = mlib.createNode("transform", skipSelect=True)
            with self.subTest(flags=flags), self.assertRaises(TypeError):
                node.delete(**flags)
            self.assertTrue(node.isValid())
        node = mlib.createNode("transform", skipSelect=True)
        node.delete(removeInfluence=False, transferToParent=False, repair=True)
        self.assertFalse(node.isValid())

    def test_joint_command_uses_standard_delete(self):
        """mlib.deleteはJoint.deleteを呼ばずに子ごと消し、Undoで親子関係も戻る。"""
        joint = mlib.createNode("joint", skipSelect=True)
        child = mlib.createNode("joint", parent=joint, skipSelect=True)
        original = mlib.Joint.delete
        with patch.object(mlib.Joint, "delete", autospec=True, side_effect=original) as method:
            mlib.delete(joint.getName(full=True))
            self.assertEqual(method.call_count, 0)
        self.assertFalse(joint.isValid())
        self.assertFalse(child.isValid())
        cmds.undo()
        self.assertTrue(joint.isValid())
        self.assertEqual(child.getParent().getUuid(), joint.getUuid())

    def test_components_mixed_with_node_and_wildcard(self):
        """mlib.deleteはNodeと名前の混在でTypeError、名前どうしならノードとコンポーネントを消せ、ワイルドカードも受ける。"""
        mesh = mlib.getNode(cmds.polyCube(ch=False)[0]).getShape()
        # 公開済みの入力規則ではNodeと名前の混在は不可。名前へ揃えて実行する。
        with self.assertRaises(TypeError):
            mlib.delete([mesh.getTransform(), mesh.getName(full=True) + ".f[0]"])
        mlib.delete([mesh.getTransform().getName(full=True), mesh.getName(full=True) + ".f[0]"])
        self.assertFalse(mesh.isValid())
        for name in ("matchA", "matchB"):
            mlib.createNode("transform", name=name, skipSelect=True)
        mlib.delete(self.namespace + ":match*")
        self.assertFalse(cmds.ls(self.namespace + ":match*"))


if __name__ == "__main__":
    unittest.main()
