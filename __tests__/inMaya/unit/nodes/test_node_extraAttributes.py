"""ユーザー定義アトリビュートの追加・列挙・型付きPlugを検証する。"""

import contextlib
import sys
import unittest

import maya.cmds as cmds

import mlib

mlib.reload()


class ExtraAttributesTest(unittest.TestCase):
    """専用ノードのアトリビュートのみ操作する。"""

    def setUp(self):
        self.node = mlib.createNode("transform")

    def tearDown(self):
        cmds.delete(self.node.getName(full=True))

    def test_types_values_and_list(self):
        """addAttrは型ごとに対応するPlugのクラスを返して値を読み書きでき、getPlugs(userDefined=True)は足したものだけを返す。"""
        cases = [
            ("double", "DoublePlug", 1.5),
            ("float", "FloatPlug", 2.5),
            ("long", "LongPlug", 3),
            ("short", "ShortPlug", 4),
            ("bool", "BoolPlug", True),
            ("doubleAngle", "DoubleAnglePlug", 35),
            ("doubleLinear", "DoubleLinearPlug", 7),
            ("time", "TimePlug", 10),
        ]
        for index, (kind, class_name, value) in enumerate(cases):
            plug = self.node.addAttr(f"extra{index:d}", at=kind, keyable=True)
            self.assertEqual(type(plug).__name__, class_name)
            plug.set(value)
            self.assertAlmostEqual(plug.get(), value)
        string = self.node.addAttr("textValue", dataType="string")
        self.assertIsInstance(string, mlib.StringPlug)
        string.set("日本語")
        self.assertEqual(string.get(), "日本語")
        enum = self.node.addAttr("mode", attributeType="enum", enumName="off:on", defaultValue=1)
        self.assertIsInstance(enum, mlib.EnumPlug)
        self.assertEqual(enum.getEnumNames(current=True), "on")
        self.assertEqual(enum.getEnumNames(name="off"), 0)
        message = self.node.addAttr("link", attributeType="message")
        self.assertIsInstance(message, mlib.MessagePlug)
        self.node.getPlug("message").connectTo(message)
        self.assertEqual(message.getConnections(input=True), self.node.getPlug("message"))
        self.assertEqual(len(self.node.getPlugs(userDefined=True, children=False)), len(cases) + 3)
        self.assertNotIn(self.node.getPlug("translate"), self.node.getPlugs(userDefined=True, children=False))

    def test_compound_multi_and_undo(self):
        """double3は子を含めて4つ、multi=TrueはMultiPlugで返り、addAttrはUndoで消え、atとattributeTypeの同時指定はTypeError。"""
        compound = self.node.addAttr("vectorValue", attributeType="double3")
        self.assertIsInstance(compound, mlib.Double3Plug)
        self.assertEqual(len(self.node.getPlugs(userDefined=True, children=False)), 1)
        self.assertEqual(len(self.node.getPlugs(userDefined=True, children=True)), 4)
        array = self.node.addAttr("weights", attributeType="double", multi=True)
        self.assertIsInstance(array, mlib.MultiPlug)
        self.assertIsInstance(array[0], mlib.DoublePlug)
        self.node.addAttr("undoValue", attributeType="long")
        cmds.undo()
        self.assertFalse(self.node.hasAttr("undoValue"))
        with self.assertRaises(TypeError):
            self.node.addAttr("duplicateFlags", attributeType="double", at="double")

    def test_api_order_children_and_live_changes(self):
        """定義順・子・改名・削除Undoを反映する(getPlugs(userDefined=True) は cmds.listAttr 順)。"""
        self.node.addAttr("first", at="double", hidden=True)
        self.node.addAttr("vector", at="double3")
        self.node.addAttr("last", dt="string")
        expected = cmds.listAttr(self.node.getName(full=True), userDefined=True)
        with contextlib.nullcontext():
            self.assertEqual([p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=False)], ["first", "vector", "last"])
            self.assertEqual([p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=True)], expected)
        cmds.renameAttr(self.node.getName(full=True) + ".first", "renamed")
        cmds.deleteAttr(self.node.getName(full=True) + ".vector")
        self.assertEqual([p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=False)], ["renamed", "last"])
        cmds.undo()
        # Mayaは削除Undoで定義を末尾へ再追加する。元の順序を仮定せず標準照会と比較する。
        restored = cmds.listAttr(self.node.getName(full=True), userDefined=True)
        self.assertEqual(
            [p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=False)], [p for p in restored if p in {"renamed", "vector", "last"}]
        )
        self.assertEqual([p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=True)], restored)
        cmds.redo()
        self.assertEqual([p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=False)], ["renamed", "last"])

    def test_sparse_compound_multi_roots_do_not_expand(self):
        """マルチアトリビュートであるコンパウンドアトリビュートの子を解決せず、空のマルチアトリビュート・疎なマルチアトリビュートを維持する。"""
        name = self.node.getName(full=True)
        cmds.addAttr(name, longName="items", attributeType="compound", numberOfChildren=1, multi=True)
        cmds.addAttr(name, longName="amount", attributeType="double", parent="items")
        self.node.addAttr("empty", at="double", multi=True)
        cmds.setAttr(name + ".items[7].amount", 2)
        undo_name = cmds.undoInfo(query=True, undoName=True)
        with contextlib.nullcontext():
            self.assertEqual([p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=False)], ["items", "empty"])
            roots = self.node.getPlugs(userDefined=True, children=False)
            self.assertTrue(all(isinstance(p, mlib.MultiPlug) for p in roots))
            # 番号なしのマルチアトリビュートであるコンパウンドアトリビュートの子は、通常のNode.plugと同じく公開Plugにできない。
            with self.assertRaises(RuntimeError):
                self.node.getPlugs(userDefined=True, children=True)
        self.assertEqual(cmds.getAttr(name + ".items", multiIndices=True), [7])
        self.assertIsNone(cmds.getAttr(name + ".empty", multiIndices=True))
        self.assertEqual(cmds.undoInfo(query=True, undoName=True), undo_name)

    def test_nested_compound_order(self):
        """入れ子のコンパウンドアトリビュートの定義でもMayaの列挙順と型を保持する。"""
        name = self.node.getName(full=True)
        cmds.addAttr(name, longName="outer", attributeType="compound", numberOfChildren=2)
        cmds.addAttr(name, longName="inner", attributeType="double3", parent="outer")
        for axis in "XYZ":
            cmds.addAttr(name, longName="inner" + axis, attributeType="double", parent="inner")
        cmds.addAttr(name, longName="enabled", attributeType="bool", parent="outer")
        expected = [self.node.getPlug(p) for p in cmds.listAttr(name, userDefined=True)]
        self.assertEqual(self.node.getPlugs(userDefined=True, children=True), expected)
        self.assertEqual([p.getAttributeName() for p in self.node.getPlugs(userDefined=True, children=False)], ["outer"])

    def test_invalid_node_and_include_children(self):
        """無効入力をAPIに渡す前に拒否する。"""
        with self.assertRaises(TypeError):
            self.node.getPlugs(userDefined=True, children=1)
        deleted = mlib.createNode("network")
        cmds.delete(deleted.getName(full=True))
        for method in (lambda: deleted.getPlugs(userDefined=True), lambda: deleted.getPlugs(userDefined=True, children=False)):
            with self.assertRaises(RuntimeError):
                method()


class AddAttrUndoTest(unittest.TestCase):
    """addAttrは、コマンドが1回でも複数でも、1回のUndoで戻る。"""

    def setUp(self):
        self.undo_state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(state=True)
        self.name = cmds.createNode("transform", name="mlibAddAttrUndo#")
        self.node = mlib.getNode(self.name)

    def tearDown(self):
        cmds.undoInfo(state=self.undo_state)
        if cmds.objExists(self.name):
            cmds.delete(self.name)

    def test_each_form_undoes_in_one_step(self):
        """addAttrは既定値・channelBox・string・double3・getPlug=Falseのどの形でも、1回のUndoで消える。"""
        cases = {
            "plain": {"type": "double"},
            "withDefault": {"type": "double", "defaultValue": 2.5, "minValue": 0.0},
            "channelBox": {"type": "double", "channelBox": True},
            "string": {"type": "string"},
            "children": {"type": "double3"},
            "noPlug": {"type": "long", "getPlug": False},
        }
        for label, flags in cases.items():
            with self.subTest(case=label):
                attr = "undo_" + label
                cmds.flushUndo()
                self.node.addAttr(attr, **flags)
                self.assertTrue(cmds.attributeQuery(attr, node=self.name, exists=True))
                self.assertFalse(cmds.undoInfo(query=True, undoQueueEmpty=True))
                cmds.undo()
                self.assertFalse(cmds.attributeQuery(attr, node=self.name, exists=True))
                self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
                cmds.redo()
                self.assertTrue(cmds.attributeQuery(attr, node=self.name, exists=True))
                cmds.undo()

    def test_fast_leaves_no_undo(self):
        """fast=TrueのaddAttrはアトリビュートを作り、Undoに積まない。"""
        cmds.flushUndo()
        self.node.addAttr("undo_fast", type="double", fast=True)
        self.assertTrue(cmds.attributeQuery("undo_fast", node=self.name, exists=True))
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
