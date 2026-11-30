"""mlib.nodes.displayLayer の DisplayLayer ラッパーを検証するMaya内テスト。

あわせて次も確かめる。

- セット・表示レイヤー・シェーディング所属のAPI経路を検証する。
"""

import sys
import unittest
from unittest import mock

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from mlib.nodes import Node
from mlib.nodes import displayLayer as display_layer_module
from mlib.nodes.displayLayer import DisplayLayer


class DisplayLayerTest(unittest.TestCase):
    """メンバー追加・除外・カレントレイヤー切り替えを検証する。"""

    def setUp(self):
        self.created = []
        self.a = mlib.createNode(type="transform", name="mlibDisplayLayerA")
        self.b = mlib.createNode(type="transform", name="mlibDisplayLayerB")
        self.created.extend([self.a.getName(), self.b.getName()])
        layer_name = cmds.createDisplayLayer(name="mlibDisplayLayerTest", empty=True)
        self.created.append(layer_name)
        self.layer = Node(layer_name)
        self.previous_current = cmds.editDisplayLayerGlobals(query=True, currentDisplayLayer=True)

    def tearDown(self):
        if cmds.objExists("defaultLayer"):
            cmds.editDisplayLayerGlobals(currentDisplayLayer=self.previous_current or "defaultLayer")
        for node in reversed(self.created):
            if cmds.objExists(node):
                cmds.delete(node)

    def test_node_resolves_to_display_layer_wrapper(self):
        """displayLayerのノードをNodeで取得するとDisplayLayerになる。"""
        self.assertIsInstance(self.layer, DisplayLayer)

    def test_members_empty_by_default(self):
        """作ったばかりの空のレイヤーのgetMembersは空を返す。"""
        self.assertEqual(self.layer.getMembers(), [])

    def test_add_members_and_members(self):
        """addMembersは値を返さず、渡した2つのノードがgetMembersに入る。"""
        result = self.layer.addMembers(self.a, self.b)
        self.assertIsNone(result)
        self.assertEqual({member.getName() for member in self.layer.getMembers()}, {self.a.getName(), self.b.getName()})

    def test_remove_members_moves_back_to_default_layer(self):
        """removeMembersは値を返さず、外したノードはdefaultLayerへ戻る。"""
        self.layer.addMembers(self.a, self.b)
        result = self.layer.removeMembers(self.a)
        self.assertIsNone(result)
        self.assertEqual([member.getName() for member in self.layer.getMembers()], [self.b.getName()])
        self.assertIn(self.a.getName(), cmds.editDisplayLayerMembers("defaultLayer", query=True) or [])

    def test_set_current(self):
        """setCurrentでこのレイヤーがカレントの表示レイヤーになる。"""
        self.layer.setCurrent()
        self.assertEqual(cmds.editDisplayLayerGlobals(query=True, currentDisplayLayer=True), self.layer.getName())

    def test_members_without_display_layer_api(self):
        """MFnDisplayLayerが無い版(2022/2023)の経路でも、メンバーがeditDisplayLayerMembersの照会と一致する。"""

        class _WithoutDisplayLayerApi:
            """MFnDisplayLayerだけを持たないom2の代わり。"""

            def __getattr__(self, name):
                if name == "MFnDisplayLayer":
                    raise AttributeError(name)
                return getattr(om2, name)

        self.layer.addMembers(self.a, self.b)
        default = Node("defaultLayer")
        with mock.patch.object(display_layer_module, "om2", _WithoutDisplayLayerApi()):
            members = self.layer.getMembers()
            default_members = default.getMembers()
        self.assertEqual(type(members).__name__, type(self.layer.getMembers()).__name__)
        expected = cmds.editDisplayLayerMembers(self.layer.getName(), query=True, fullNames=True) or []
        self.assertEqual(sorted(member.getName(full=True) for member in members), sorted(expected))
        expected_default = cmds.editDisplayLayerMembers("defaultLayer", query=True, fullNames=True) or []
        self.assertEqual(sorted(member.getName(full=True) for member in default_members), sorted(expected_default))
        self.layer.removeMembers(self.a, self.b)
        with mock.patch.object(display_layer_module, "om2", _WithoutDisplayLayerApi()):
            self.assertEqual(list(self.layer.getMembers()), [])

    def test_remove_all_members(self):
        """removeMembers(all=True) はすべてのメンバーを defaultLayer へ移す。members との同時指定は TypeError。"""
        self.layer.addMembers(self.a, self.b)
        with self.assertRaises(TypeError):
            self.layer.removeMembers(self.a, all=True)
        with self.assertRaises(TypeError):
            self.layer.removeMembers(all=1)
        self.assertEqual(len(self.layer.getMembers()), 2)
        self.layer.removeMembers(all=True)
        self.assertEqual(list(self.layer.getMembers()), [])


class ConsolidatedSetsLayersTest(unittest.TestCase):
    """Maya標準の所属表現と通常Undoを確認する。"""

    def setUp(self):
        """隔離した新規シーンを用意する。"""
        cmds.file(new=True, force=True)
        cmds.undoInfo(state=True)

    def tearDown(self):
        """既定レイヤーへ戻して検証シーンを破棄する。"""
        cmds.editDisplayLayerGlobals(currentDisplayLayer="defaultLayer")
        cmds.file(new=True, force=True)

    def test_display_layer_exclusion_recursion_default_and_current(self):
        """子Shapeを含む排他移動とdefaultLayer・カレント設定を確認する。"""
        cube = mlib.getNode(cmds.polyCube(name="layerCube")[0])
        first = mlib.DisplayLayer(cmds.createDisplayLayer(empty=True))
        second = mlib.DisplayLayer(cmds.createDisplayLayer(empty=True))
        first.addMembers(cube)
        expected = cmds.editDisplayLayerMembers(first.getName(), query=True, fullNames=True)
        self.assertEqual([node.getName(full=True) for node in first.getMembers()], expected)
        cmds.flushUndo()
        second.addMembers(cube)
        self.assertEqual(first.getMembers(), [])
        self.assertEqual({node.getName(full=True) for node in second.getMembers()}, set(expected))
        self.assertEqual([node.getName(full=True) for node in second.getMembers()], cmds.editDisplayLayerMembers(second.getName(), query=True, fullNames=True))
        second.removeMembers(cube)
        self.assertEqual(second.getMembers(), [])
        default = mlib.DisplayLayer("defaultLayer")
        expected_default = cmds.editDisplayLayerMembers("defaultLayer", query=True, fullNames=True)
        self.assertEqual([node.getName(full=True) for node in default.getMembers()], expected_default)
        second.setCurrent()
        self.assertEqual(cmds.editDisplayLayerGlobals(query=True, currentDisplayLayer=True), second.getName())
        if hasattr(om2, "MFnDisplayLayer"):
            with mock.patch.object(cmds, "editDisplayLayerMembers", side_effect=AssertionError("cmds layer read used")):
                default.getMembers()
                second.getMembers()

    def test_default_layer_members_with_same_short_names_without_display_layer_api(self):
        """MFnDisplayLayerが無い版の経路でも、短い名前が重なるdefaultLayerのメンバーをフルパスで区別して返す。"""

        class _WithoutDisplayLayerApi:
            """MFnDisplayLayerだけを持たないom2の代わり。"""

            def __getattr__(self, name):
                if name == "MFnDisplayLayer":
                    raise AttributeError(name)
                return getattr(om2, name)

        children = []
        for group_name in ("layerGroupA", "layerGroupB"):
            group = cmds.createNode("transform", name=group_name)
            children.append(cmds.ls(cmds.createNode("transform", name="layerTwin", parent=group), long=True)[0])
        default = mlib.DisplayLayer("defaultLayer")
        with mock.patch.object(display_layer_module, "om2", _WithoutDisplayLayerApi()):
            members = [node.getName(full=True) for node in default.getMembers()]
        for child in children:
            self.assertIn(child, members)
        self.assertEqual(sorted(members), sorted(cmds.editDisplayLayerMembers("defaultLayer", query=True, fullNames=True)))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
