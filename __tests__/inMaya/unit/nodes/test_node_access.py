"""ノードの名前・アトリビュートへのアクセスの約束を固定する。

対象: ``node.tx = 5`` の代入(Plug.setと同じ書込み・Undo 1回・度)、Mayaアトリビュートの無い名前への
代入のAttributeError、存在しないメソッドの案内付きAttributeError(Node・Plug・Component)、
無効なノードの getName・getName(short=True) の RuntimeError(str() は空文字列)、``|`` を含む名前の拒否、
一意でない名前の候補の表示、rename/setNamespace が自身を返すこと。
"""

import sys
import unittest

import maya.cmds as cmds

import mlib

mlib.reload()
from support.namespaceCase import NamespaceCase

from mlib.nodes import Node


class _SpecCase(NamespaceCase):
    """このテストファイルの名前空間の先頭と、共通基底からの差分。"""

    PREFIX = "mlibSpecNodeAccess_"


class SetAttrTest(_SpecCase):
    """Node.__setattr__ は Maya アトリビュートへの書込み。"""

    def test_assign_matches_plug_set_and_undoes_once(self):
        """node.tx = 5のような代入はcmds.getAttrで同じ値になり、1回のUndoで戻る。"""
        name = self.make()
        node = Node(name)
        cases = (
            ("tx", 5.0, "translateX", 5.0),
            ("rx", 90.0, "rotateX", 90.0),
            ("t", (1.0, 2.0, 3.0), "translate", [(1.0, 2.0, 3.0)]),
            ("visibility", False, "visibility", False),
        )
        for attribute, value, long_name, expected in cases:
            with self.subTest(attribute=attribute):
                before = cmds.getAttr(name + "." + long_name)
                self.flushUndo()
                setattr(node, attribute, value)
                after = cmds.getAttr(name + "." + long_name)
                self.assertEqual(after, expected)
                self.assertUndoesInOneStep(
                    lambda: self.assertEqual(cmds.getAttr(name + "." + long_name), before),
                    lambda: self.assertEqual(cmds.getAttr(name + "." + long_name), after),
                )

    def test_angles_are_degrees_like_plug_set(self):
        """角度のアトリビュートへの代入は、Plug.setと同じく度として書かれる。"""
        name = self.make()
        node = Node(name)
        node.ry = 45
        node.getPlug("rz").set(45)
        self.assertAlmostEqual(cmds.getAttr(name + ".ry"), 45.0)
        self.assertAlmostEqual(cmds.getAttr(name + ".ry"), cmds.getAttr(name + ".rz"))

    def test_unknown_name_raises_and_adds_nothing(self):
        """無いアトリビュート名への代入はAttributeErrorで、インスタンスに名前を足さない。"""
        node = Node(self.make())
        with self.assertRaisesRegex(AttributeError, "^'Transform'にMayaのアトリビュート'noSuchAttr'はありません"):
            node.noSuchAttr = 1
        self.assertNotIn("noSuchAttr", vars(node))

    def test_private_and_class_names_keep_python_behavior(self):
        """先頭が_の名前への代入はPythonのインスタンスに値を持ち、Mayaのアトリビュートを作らない。"""
        node = Node(self.make())
        node._scratch = 3
        self.assertEqual(node._scratch, 3)
        self.assertFalse(cmds.attributeQuery("_scratch", node=str(node), exists=True))

    def test_locked_and_invalid_targets(self):
        """ロックしたアトリビュートへの代入と、削除したノードへの代入はRuntimeError。"""
        name = self.make()
        node = Node(name)
        cmds.setAttr(name + ".tx", lock=True)
        with self.assertRaises(RuntimeError):
            node.tx = 2
        cmds.delete(name)
        with self.assertRaisesRegex(RuntimeError, "無効な"):
            node.tx = 2


class MissingMemberTest(_SpecCase):
    """存在しないメソッドの AttributeError の文言。"""

    def test_node_message_suggests_close_methods_and_mlib_ways(self):
        """Nodeに無い名前のAttributeErrorは、近い名前とmlibでの書き方(getPlug(name).get()など)を案内し、hasattrはFalseを返す。"""
        joint = Node(self.make("joint"))
        with self.assertRaises(AttributeError) as context:
            joint.orientJoint
        message = str(context.exception)
        self.assertTrue(message.startswith("'Joint'にメソッドやMayaのアトリビュート'orientJoint'はありません"), message)
        self.assertIn("orient()を使います", message)
        self.assertIn("近い名前: orient", message)
        for name, hint in (
            ("getAttr", "getPlug(name).get()"),
            ("setAttr", "getPlug(name).set(value)"),
            ("lockAndHide", "setAttrFlags("),
            ("listConnections", "getConnections()"),
            ("listRelatives", "getChildren()かgetParent()"),
            ("nodeType", "getType()"),
        ):
            with self.subTest(name=name):
                with self.assertRaisesRegex(AttributeError, hint.replace("(", r"\(").replace(")", r"\)") + ".*を使います"):
                    getattr(joint, name)
        self.assertFalse(hasattr(joint, "noSuchThing"))
        self.assertIsNone(getattr(joint, "noSuchThing", None))

    def test_plug_and_component_messages(self):
        """PlugとVertexに無い名前のAttributeErrorは、型名と近い名前や代わりのメソッドを文言に含む。"""
        node = Node(self.make())
        with self.assertRaisesRegex(AttributeError, "^'DoubleLinearPlug'にメソッド'lockAndHide'はありません。setFlags"):
            node.tx.lockAndHide
        with self.assertRaisesRegex(AttributeError, "近い名前: .*isLocked"):
            node.tx.isLockd
        with self.assertRaisesRegex(AttributeError, "にメソッドや子のアトリビュート'w'はありません"):
            node.translate.w
        cube = cmds.polyCube(name=self.name("cube"), constructionHistory=False)[0]
        vertex = mlib.ls(cube + ".vtx[0]")[0]
        with self.assertRaisesRegex(AttributeError, "^'Vertex'にメソッド'getPositon'はありません。近い名前: getPosition"):
            vertex.getPositon


class NameTest(_SpecCase):
    """名前の取得・改名の約束。"""

    def test_invalid_node_name_raises_but_str_is_empty(self):
        """Undoで取り消されたノードのgetNameはRuntimeErrorで、strは空文字、reprは<Transform invalid>になる。"""
        cmds.flushUndo()
        node = mlib.createNode("transform", name=self.name("undone"))
        cmds.undo()
        self.assertFalse(node.isValid())
        for flags in ({}, {"short": True}):
            with self.subTest(flags=flags):
                with self.assertRaisesRegex(RuntimeError, r"Transformは削除されたか、Undoで取り消されました。使う前にisValid\(\)で確かめてください"):
                    node.getName(**flags)
        self.assertEqual(str(node), "")
        self.assertEqual(repr(node), "<Transform invalid>")

    def test_pipe_in_names_is_rejected_before_creation(self):
        """名前に|を含むcreateNodeとrenameは、fastでも通常でもValueErrorで、ノードを作らない。"""
        for fast in (False, True):
            with self.subTest(fast=fast):
                before = set(cmds.ls(long=True))
                with self.assertRaisesRegex(ValueError, r"に'\|'は使えません"):
                    mlib.createNode("transform", name=self.name("grp|child"), fast=fast)
                self.assertEqual(set(cmds.ls(long=True)), before)
                node = Node(self.make())
                with self.assertRaisesRegex(ValueError, r"に'\|'は使えません"):
                    node.rename("a|b", fast=fast)

    def test_rename_and_set_namespace_return_self(self):
        """renameとsetNamespaceは値を返さず(None)、renameは1回のUndoで元の名前へ戻る。"""
        node = Node(self.make(text="orig"))
        for fast in (False, True):
            with self.subTest(fast=fast):
                self.assertIsNone(node.rename(self.name("renamed"), fast=fast))
                self.assertEqual(node.getName(short=True), self.name("renamed"))
                self.assertIsNone(node.setNamespace(self.ns, fast=fast))
        self.flushUndo()
        node.rename(self.name("again"))
        self.assertUndoesInOneStep(
            lambda: self.assertEqual(node.getName(short=True), self.name("renamed")), lambda: self.assertEqual(node.getName(short=True), self.name("again"))
        )

    def test_not_unique_message_lists_paths(self):
        """同じ名前が4個あるときのgetNodeのRuntimeErrorは、一致した数・3個までのパス・mlib.lsの案内を文言に含む。"""
        groups = [self.make(text=f"grp{index}") for index in range(4)]
        for group in groups:
            self.make(text="dup", parent=group)
        name = self.name("dup")
        with self.assertRaises(RuntimeError) as context:
            mlib.getNode(name)
        message = str(context.exception)
        self.assertIn(f"名前が一意ではありません: {name!r}は4個のオブジェクトに一致します", message)
        self.assertIn("、ほか1個", message)
        self.assertIn(f"mlib.ls({name!r})", message)
        self.assertEqual(sum(f"'|{group}|{name}'" in message for group in groups), 3)
        with self.assertRaisesRegex(RuntimeError, f"名前が一意ではありません: '{name}.tx'"):
            mlib.getPlug(name + ".tx")


class NoDuplicateErrorLogTest(_SpecCase):
    """例外を送出する前に logger.error で同じ内容を表示しない。"""

    def test_node_not_found_does_not_log(self):
        """ノードが見つからない・名前が一意でないRuntimeErrorでは、ERROR以上のログを出さない。"""
        import logging

        records = []

        class _Collect(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = _Collect()
        logger = mlib.logger.getLogger()
        logger.addHandler(handler)
        try:
            with self.assertRaisesRegex(RuntimeError, "ノードが見つかりません"):
                mlib.getNode(self.name("missing"))
            for group in (self.make(text="g1"), self.make(text="g2")):
                self.make(text="same", parent=group)
            with self.assertRaisesRegex(RuntimeError, "名前が一意ではありません"):
                mlib.getNode(self.name("same"))
        finally:
            logger.removeHandler(handler)
        self.assertEqual([record.getMessage() for record in records if record.levelno >= logging.ERROR], [])


class StaticPlugTest(_SpecCase):
    """同じ名前を繰り返し取得しても、毎回の取得と同じ結果になる(静的アトリビュートは覚えた情報から作る)。"""

    def test_repeated_get_returns_equal_new_plugs(self):
        """getPlugは呼ぶたびに新しいPlugを返し、型・等価・ハッシュ・名前は同じになる。"""
        name = self.make()
        node = Node(name)
        for attr in ("tx", "translateX", "t", "translate", "visibility", "worldMatrix", "message", "rotateOrder"):
            with self.subTest(attr=attr):
                first = node.getPlug(attr)
                second = node.getPlug(attr)
                other = Node(name).getPlug(attr)
                self.assertIsNot(first, second)
                self.assertIs(type(second), type(first))
                self.assertIs(type(second), type(other))
                self.assertEqual(second, first)
                self.assertEqual(hash(second), hash(first))
                self.assertEqual(second.getName(full=True), first.getName(full=True))
                self.assertEqual(str(getattr(node, attr)), first.getName(full=True))
        node.tx = 3
        self.assertEqual(node.getPlug("tx").get(), 3.0)
        self.assertEqual(node.tx.get(), cmds.getAttr(name + ".tx"))

    def test_has_attr_and_missing_name(self):
        """hasAttrはあるアトリビュートでTrue、無い名前と空文字でFalseを返し、strでない値はTypeError。"""
        node = Node(self.make())
        for _ in range(2):
            self.assertTrue(node.hasAttr("tx"))
            self.assertFalse(node.hasAttr("noSuchAttribute"))
            self.assertFalse(node.hasAttr(""))
            for value in (None, 1.5):
                with self.assertRaises(TypeError):
                    node.hasAttr(value)

    def test_deleted_node_is_rejected_and_undo_restores(self):
        """削除したノードのhasAttrはFalse、getPlugはRuntimeErrorで、Undoで戻すと再び取得できる。"""
        name = self.make()
        node = Node(name)
        node.getPlug("tx")
        cmds.delete(name)
        self.assertFalse(node.hasAttr("tx"))
        with self.assertRaises(RuntimeError):
            node.getPlug("tx")
        cmds.undo()
        self.assertTrue(node.hasAttr("tx"))
        self.assertEqual(node.getPlug("tx").getName(full=True), name + ".translateX")

    def test_dynamic_attribute_follows_delete_and_recreate(self):
        """動的なアトリビュートを消して別の型で作り直すと、getPlugは新しい型のPlugを返し、改名もhasAttrに反映される。"""
        name = self.make()
        node = Node(name)
        cmds.addAttr(name, longName="custom", attributeType="double")
        self.assertEqual(type(node.getPlug("custom")).__name__, "DoublePlug")
        self.assertTrue(node.hasAttr("custom"))
        cmds.deleteAttr(name + ".custom")
        self.assertFalse(node.hasAttr("custom"))
        with self.assertRaises(AttributeError):
            node.getPlug("custom")
        cmds.addAttr(name, longName="custom", dataType="string")
        self.assertEqual(type(node.getPlug("custom")).__name__, "StringPlug")
        cmds.renameAttr(name + ".custom", "renamed")
        self.assertFalse(node.hasAttr("custom"))
        self.assertTrue(node.hasAttr("renamed"))

    def test_unresolved_child_stays_rejected(self):
        """要素を指定しないマルチアトリビュートの子(input3Dx)は、何度呼んでもgetPlugがRuntimeErrorでhasAttrはFalse。"""
        node = Node(self.make("plusMinusAverage"))
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                node.getPlug("input3Dx")
            self.assertFalse(node.hasAttr("input3Dx"))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
