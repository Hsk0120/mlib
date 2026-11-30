"""``mlib.nodes.node`` のテスト。

- 複数形のコレクション(Nodes・Joints・コンポーネント)から単数のメソッドを呼べることと、
"""

import sys
import unittest
from unittest import mock

import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase


class _Case(NamespaceCase):
    """transform 2つ・joint 2つ・polyCube を用意する。"""

    PREFIX = "mlibCollectionForward_"
    CLEAR_SELECTION = True

    def setUp(self):
        super().setUp()
        self.a = cmds.createNode("transform", name=self.ns + ":a")
        self.b = cmds.createNode("transform", name=self.ns + ":b")
        cmds.select(clear=True)
        self.j1 = cmds.joint(name=self.ns + ":j1", position=(0, 0, 0))
        self.j2 = cmds.joint(name=self.ns + ":j2", position=(1, 0, 0))
        cmds.select(clear=True)
        self.cube = cmds.polyCube(name=self.ns + ":cube")[0]

    def nodes(self, *names):
        return mlib.Nodes([cmds.ls(name, long=True)[0] for name in names])


class NodesForwardingTest(_Case):
    """Nodes・Joints から単数のメソッドを呼ぶ。"""

    def test_query_and_write_return_lists(self):
        """NodesからsetTranslationとgetTranslationを呼ぶと各要素へ転送され、結果を要素数ぶんのlistで返し、wsはworldSpaceと同じになる。"""
        nodes = self.nodes(self.a, self.b)
        result = nodes.setTranslation((1, 2, 3))
        self.assertIsInstance(result, list)
        self.assertEqual(len(result), 2)
        positions = nodes.getTranslation()
        self.assertEqual([tuple(p) for p in positions], [(1, 2, 3), (1, 2, 3)])
        self.assertEqual(nodes.getTranslation(ws=True), nodes.getTranslation(worldSpace=True))

    def test_joints_forward_joint_methods(self):
        """JointsからJointのgetRadiusを呼ぶと、各ジョイントのradiusをlistで返す。"""
        joints = mlib.Joints([self.j1, self.j2])
        self.assertEqual(joints.getRadius(), [cmds.getAttr(self.j1 + ".radius"), cmds.getAttr(self.j2 + ".radius")])
        self.assertEqual(len(joints.getTranslation(worldSpace=True)), 2)

    def test_existing_collection_methods_keep_priority(self):
        """Nodesが自分で持つsetColorは転送より優先され、listでなくNoneを返す。"""
        nodes = self.nodes(self.a, self.b)
        self.assertIsNone(nodes.setColor(13))
        self.assertEqual(nodes.getColor(), [13, 13])

    def test_undo_once(self):
        """Nodesから転送したsetTranslationは、1回のUndoで全ノードの値が戻る。"""
        nodes = self.nodes(self.a, self.b)
        self.flushUndo()
        nodes.setTranslation((5, 0, 0))
        cmds.undo()
        self.assertEqual(cmds.getAttr(self.a + ".tx"), 0)
        self.assertEqual(cmds.getAttr(self.b + ".tx"), 0)

    def test_missing_methods(self):
        """無い名前と非公開の名前はAttributeError、メソッドを持たない要素が混ざるNodesへの書き込みはTypeErrorで何も書かない。"""
        nodes = self.nodes(self.a, self.b)
        with self.assertRaises(AttributeError):
            nodes.noSuchMethod
        with self.assertRaises(AttributeError):
            nodes._items_missing
        mixed = mlib.Nodes([cmds.ls(self.a, long=True)[0], cmds.createNode("multiplyDivide", name=self.ns + ":md")])
        with self.assertRaises(TypeError):
            mixed.setTranslation((9, 0, 0))
        self.assertEqual(cmds.getAttr(self.a + ".tx"), 0)

    def test_empty_collection(self):
        """空のNodesのgetNameは空のlistを返し、空のJointsでも無い名前はAttributeErrorになる。"""
        self.assertEqual(mlib.Nodes().getName(), [])
        with self.assertRaises(AttributeError):
            mlib.Joints().noSuchMethod


class SelectNamesCallEachTest(_Case):
    """Node.select・Nodes.getNames/select/callEach。"""

    def test_node_select(self):
        """Node.selectは選択を置き換え、add=Trueで追加し、deselect=Trueで選択から外す。"""
        node = mlib.getNode(self.a)
        node.select()
        self.assertEqual(cmds.ls(selection=True, long=True), cmds.ls(self.a, long=True))
        mlib.getNode(self.b).select(add=True)
        self.assertEqual(len(cmds.ls(selection=True)), 2)
        mlib.getNode(self.a).select(deselect=True)
        self.assertEqual(cmds.ls(selection=True, long=True), cmds.ls(self.b, long=True))

    def test_nodes_select_and_names(self):
        """Nodes.getNamesは各要素のgetNameと同じ名前を返し、Nodes.selectは全要素を選択し、空のNodesのselectは選択を空にする。"""
        nodes = self.nodes(self.a, self.b)
        self.assertEqual(nodes.getNames(), [node.getName() for node in nodes])
        nodes.select()
        self.assertEqual(cmds.ls(selection=True, long=True), cmds.ls([self.a, self.b], long=True))
        mlib.Nodes().select()
        self.assertEqual(cmds.ls(selection=True), [])

    def test_nodes_get_names_flags(self):
        """Nodes.getNamesはNode.getNameと同じ引数(full・short・removeNamespace)を受ける。"""
        nodes = self.nodes(self.a, self.b)
        self.assertEqual(nodes.getNames(short=True), [node.getName(short=True) for node in nodes])
        self.assertEqual(nodes.getNames(short=True, removeNamespace=True), [node.getName(short=True, removeNamespace=True) for node in nodes])
        self.assertEqual(nodes.getNames(full=True), [node.getName(full=True) for node in nodes])
        for flags in ({"full": True, "short": True}, {"removeNamespace": True}, {"short": 1}):
            with self.subTest(flags=flags), self.assertRaises(TypeError):
                nodes.getNames(**flags)

    def test_select_undo_and_invalid(self):
        """NodeとNodesのselectは1回のUndoで選択が戻り、削除済みのノードはRuntimeError、長い名前と短縮名の同時指定はTypeErrorになる。"""
        cmds.select(self.a, replace=True)
        self.flushUndo()
        mlib.getNode(self.b).select()
        cmds.undo()
        self.assertEqual(cmds.ls(selection=True, long=True), cmds.ls(self.a, long=True))
        self.flushUndo()
        self.nodes(self.a, self.b).select(deselect=True)
        cmds.undo()
        self.assertEqual(cmds.ls(selection=True, long=True), cmds.ls(self.a, long=True))
        node = mlib.createNode("transform", name=self.ns + ":gone")
        cmds.delete(node.getName(full=True))
        with self.assertRaisesRegex(RuntimeError, "のため、選択はできません"):
            node.select()
        with self.assertRaises(TypeError):
            mlib.getNode(self.a).select(add=True, af=True, addFirst=True)

    def test_call_each(self):
        """Nodes.callEachは名前で各要素のメソッドを呼んで1回のUndoで戻り、str以外と無いメソッドはTypeError、空文字と非公開の名前はValueErrorになる。"""
        nodes = self.nodes(self.a, self.b)
        self.flushUndo()
        nodes.callEach("setTranslation", (0, 4, 0))
        self.assertEqual(nodes.callEach(methodName="getTranslation"), nodes.getTranslation())
        cmds.undo()
        self.assertEqual(cmds.getAttr(self.b + ".ty"), 0)
        with self.assertRaises(TypeError):
            nodes.callEach(1)
        for name in ("", "_forward", "__init__"):
            with self.assertRaises(ValueError):
                nodes.callEach(name)
        with self.assertRaises(TypeError):
            nodes.callEach("noSuchMethod")

    def test_call_each_forwards_method_keyword(self):
        """転送先のmethod引数と、呼び出すメソッドの名前を別々に渡せる。"""
        nodes = self.nodes(self.a, self.b)
        with mock.patch.object(type(nodes[0]), "example", lambda self, method: method, create=True):
            self.assertEqual(nodes.callEach(methodName="example", method="position"), ["position", "position"])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
