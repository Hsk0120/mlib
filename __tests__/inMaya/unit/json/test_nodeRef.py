"""``mlib.json.nodeRef`` のテスト。

- mlib.json の基盤(codec・file・名前の対応付け・参照)を確かめる。
"""

import json as std_json
import sys
import unittest

import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.json import NameMapping, NodeRef, PlugRef
from mlib.plugs.plug import MissingAttributeError


class ReferenceTest(NamespaceCase):
    """ノード・Plugの参照。"""

    PREFIX = "mlibSpecJsonRef_"

    def setUp(self):
        super().setUp()
        self.other = self.ns + "B"
        cmds.namespace(add=self.other)
        self.extra_namespaces.append(self.other)
        self.root = cmds.createNode("transform", name=self.name("root"))
        self.joint = cmds.createNode("joint", name=self.name("arm"), parent=self.root)
        self.root_b = cmds.createNode("transform", name=self.other + ":root")
        self.joint_b = cmds.createNode("joint", name=self.other + ":arm", parent=self.root_b)

    def test_node_ref(self):
        """NodeRef.captureは名前・型・DAGパスを記録してJSONを往復でき、resolveはnamespaceMapで別の名前空間のノードを返し、無い名前空間はNoneになる。"""
        ref = NodeRef.capture(self.joint)
        self.assertEqual(ref.name, self.name("arm"))
        self.assertEqual(ref.type, "joint")
        self.assertTrue(ref.dagPath.startswith("|"))
        self.assertEqual(NodeRef._from_data(std_json.loads(std_json.dumps(ref._to_data()))), ref)
        self.assertEqual(ref.resolve().getName(full=True), cmds.ls(self.joint, long=True)[0])
        mapped = ref.resolve(NameMapping(namespaceMap={self.ns: self.other}))
        self.assertEqual(mapped.getName(full=True), cmds.ls(self.joint_b, long=True)[0])
        self.assertIsNone(ref.resolve(NameMapping(namespaceMap={self.ns: "missingNs"})))

    def test_node_ref_type_and_ambiguity(self):
        """NodeRef.resolveは型が違うとNone、同じ名前が2つあるときはDAGパスで1つに決め、DAGパスが無ければNoneを返す。"""
        ref = NodeRef.capture(self.joint)
        full = cmds.ls(self.joint, long=True)[0]
        wrong_type = NodeRef(ref.name, dagPath=ref.dagPath, type="transform")
        self.assertIsNone(wrong_type.resolve())
        twin = cmds.createNode("joint", name=self.name("arm"), parent=cmds.createNode("transform", name=self.name("g")))
        self.assertEqual(ref.resolve().getName(full=True), full)
        self.assertIsNone(NodeRef(ref.name, dagPath=None, type="joint").resolve())
        self.assertTrue(cmds.objExists(twin))

    def test_plug_ref(self):
        """PlugRef.captureはロング名のアトリビュートパスを記録して辞書を往復でき、resolveはnamespaceMapで別の名前空間のPlugを返し、無いアトリビュートはNoneになる。"""
        node = mlib.getNode(self.joint)
        ref = PlugRef.capture(node.getPlug("tx"))
        self.assertEqual(ref.attribute, "translateX")
        self.assertEqual(PlugRef.capture(self.joint + ".worldMatrix[0]").attribute, "worldMatrix[0]")
        self.assertEqual(PlugRef._from_data(ref._to_data()), ref)
        plug = ref.resolve(NameMapping(namespaceMap={self.ns: self.other}))
        self.assertEqual(plug.getNode(), mlib.getNode(self.joint_b))
        self.assertEqual(plug.getAttributeName(kind="short"), "tx")
        self.assertIsNone(PlugRef(ref.node, "noSuchAttr").resolve())

    def test_repr_and_equality(self):
        """3つの参照の表記と、ほかの型との比較を確かめる。"""
        node = NodeRef("chrA:arm", dagPath="|chrA:arm", type="joint")
        plug = PlugRef(node, "translateX")
        self.assertEqual(repr(node), "NodeRef('chrA:arm', type='joint')")
        self.assertEqual(repr(plug), "PlugRef('chrA:arm.translateX')")
        for ref in (node, plug):
            with self.subTest(ref=repr(ref)):
                self.assertNotEqual(ref, "chrA:arm")
                self.assertIs(ref.__eq__(1), NotImplemented)
        self.assertNotEqual(plug, PlugRef(node, "translateY"))
        self.assertEqual(NodeRef("a", dagPath="", type="").dagPath, None)
        self.assertEqual(plug._mapped_name(NameMapping(namespaceMap={"chrA": "chrB"})), "chrB:arm.translateX")

    def test_invalid_arguments(self):
        """参照の作成の不正な引数を、docstringどおりの例外の型にすることを確かめる。"""
        node = NodeRef("a")
        for factory, error in (
            (lambda: NodeRef(1), TypeError),
            (lambda: NodeRef(""), ValueError),
            (lambda: NodeRef("|a"), ValueError),
            (lambda: NodeRef("a", dagPath=1), TypeError),
            (lambda: NodeRef("a", dagPath=None, type=1), TypeError),
            (lambda: PlugRef("a", "tx"), TypeError),
            (lambda: PlugRef(node, 1), TypeError),
            (lambda: PlugRef(node, ""), ValueError),
        ):
            with self.subTest(error=error), self.assertRaises(error):
                factory()
        for ref_type in (NodeRef, PlugRef):
            with self.subTest(ref_type=ref_type.__name__), self.assertRaises(TypeError):
                ref_type._from_data({"name": "a", "node": {"name": "a"}, "attr": "tx"}).resolve("a")

    def test_capture_missing(self):
        """無いノードはRuntimeError、無いアトリビュート・無いノードのPlugはMissingAttributeErrorになることを確かめる。"""
        with self.assertRaises(RuntimeError):
            NodeRef.capture(self.name("noSuchNode"))
        for name in (self.joint + ".noSuchAttr", self.name("nothing") + ".tx"):
            with self.subTest(name=name), self.assertRaises(MissingAttributeError):
                PlugRef.capture(name)

    def test_invalid_data(self):
        """壊れた参照の辞書をValueErrorにすることを確かめる。"""
        node = {"name": "a", "path": None, "type": None}
        for factory, data in (
            (NodeRef._from_data, []),
            (NodeRef._from_data, {"path": "|a"}),
            (NodeRef._from_data, {"name": 1}),
            (NodeRef._from_data, {"name": "a", "type": 5}),
            (PlugRef._from_data, {"node": node}),
            (PlugRef._from_data, {"node": node, "attr": 1}),
            (PlugRef._from_data, {"node": {"name": 1}, "attr": "tx"}),
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                factory(data)

    def test_capture_deleted_and_resolve_missing(self):
        """削除したノード・Plugの記録をRuntimeErrorにすることを確かめる。"""
        node = mlib.getNode(self.joint)
        plug = node.getPlug("tx")
        cmds.delete(self.joint)
        with self.assertRaises(RuntimeError):
            NodeRef.capture(node)
        with self.assertRaises(RuntimeError):
            PlugRef.capture(plug)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
