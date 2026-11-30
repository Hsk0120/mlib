"""追加アトリビュートの表示名とカテゴリの照会を検証する。"""

import sys
import tempfile
import unittest
from pathlib import Path

import maya.cmds as cmds
from support.namespaceCase import NamespaceCase

import mlib


class PlugMetadataTest(NamespaceCase):
    UNLOCK_NODES = True

    def make_extra(self, **flags):
        name = self.make()
        cmds.addAttr(name, longName="extraValue", attributeType="double", **flags)
        return mlib.getPlug(name + ".extraValue")

    def test_nice_name_undo_reset_and_connections(self):
        """setNiceNameは値を返さず名前・値・接続を保ち、Undo・Redoでき、空文字列で既定の表示名へ戻る。"""
        source, destination = self.make_extra(), self.make_extra()
        source.set(4)
        destination.connect(source)
        original_name = destination.getName(full=True)
        before = destination.getAttributeName(kind="nice")
        self.flushUndo()
        self.assertIsNone(destination.setNiceName("Weight Display"))
        self.assertEqual(destination.getAttributeName(kind="nice"), "Weight Display")
        self.assertEqual(destination.getName(full=True), original_name)
        self.assertEqual(destination.get(), 4)
        self.assertEqual(destination.getConnections(input=True), source)
        cmds.undo()
        self.assertEqual(destination.getAttributeName(kind="nice"), before)
        self.assertUndoEmpty()
        cmds.redo()
        self.assertEqual(destination.getAttributeName(kind="nice"), "Weight Display")
        destination.setNiceName("")
        self.assertEqual(destination.getAttributeName(kind="nice"), before)
        cmds.undo()
        self.assertEqual(destination.getAttributeName(kind="nice"), "Weight Display")

    def test_categories_and_uncreated_elements(self):
        """getCategoriesは要素でも同じ値を返して要素を作らず、要素へのsetNiceNameはTypeError。"""
        plug = self.make_extra(category=["rig", "export"], multi=True)
        element = plug[9]
        standard = mlib.getPlug(self.make() + ".tx")
        self.flushUndo()
        self.assertEqual(set(plug.getCategories()), {"rig", "export"})
        self.assertEqual(element.getCategories(), plug.getCategories())
        self.assertEqual(plug.getIndices(), [])
        self.assertEqual(standard.getCategories(), [])
        self.assertUndoEmpty()
        plug.setNiceName("Samples")
        self.assertEqual(element.getAttributeName(kind="nice"), "Samples[9]")
        with self.assertRaises(TypeError):
            element.setNiceName("One Sample")

    def test_rejections_are_before_changes(self):
        """setNiceNameは文字列以外がTypeError、ヌル文字がValueError、ロック中がRuntimeError、標準のアトリビュートがTypeErrorで、表示名を変えない。"""
        plug = self.make_extra()
        before = plug.getAttributeName(kind="nice")
        for value in (None, 1, False):
            with self.assertRaises(TypeError):
                plug.setNiceName(value)
        with self.assertRaises(ValueError):
            plug.setNiceName("invalid\x00name")
        plug.setLocked(True)
        with self.assertRaises(RuntimeError):
            plug.setNiceName("locked")
        plug.setLocked(False)
        node = plug.getName(full=True).split(".")[0]
        cmds.lockNode(node, lock=True)
        with self.assertRaises(RuntimeError):
            plug.setNiceName("locked")
        cmds.lockNode(node, lock=False)
        with self.assertRaises(TypeError):
            mlib.getPlug(node + ".tx").setNiceName("standard")
        self.assertEqual(plug.getAttributeName(kind="nice"), before)
        cmds.delete(node)
        with self.assertRaises(RuntimeError):
            plug.getCategories()

    def test_compound_definition_children_and_proxy(self):
        """コンパウンドアトリビュートとその子にsetNiceNameでき、マルチの要素の子とプロキシのアトリビュートはTypeError。"""
        node = self.make()
        cmds.addAttr(node, longName="group", attributeType="compound", numberOfChildren=1)
        cmds.addAttr(node, longName="childValue", attributeType="double", parent="group", category="nested")
        group, child = mlib.getPlug(node + ".group"), mlib.getPlug(node + ".childValue")
        group.setNiceName("Group Display")
        child.setNiceName("Child Display")
        self.assertEqual(group.getAttributeName(kind="nice"), "Group Display")
        self.assertEqual(child.getAttributeName(kind="nice"), "Child Display")
        self.assertEqual(child.getCategories(), ["nested"])
        cmds.addAttr(node, longName="array", attributeType="compound", numberOfChildren=1, multi=True)
        cmds.addAttr(node, longName="arrayChild", attributeType="double", parent="array")
        with self.assertRaises(TypeError):
            mlib.getPlug(node + ".array[3].arrayChild").setNiceName("Element Child")
        cmds.addAttr(node, longName="proxyValue", proxy=child.getName(full=True))
        with self.assertRaises(TypeError):
            mlib.getPlug(node + ".proxyValue").setNiceName("Proxy")

    def test_file_roundtrip_reference_and_plural(self):
        """複数形で設定した表示名とカテゴリはma・mbの保存と読み込みで保たれ、リファレンスのアトリビュートへのsetNiceNameはRuntimeError。"""
        plug = self.make_extra(category="rig")
        other = self.make_extra()
        mlib.ls(plug.getName(full=True), other.getName(full=True)).setNiceName("Display")
        self.assertEqual(other.getAttributeName(kind="nice"), "Display")
        node = plug.getName(full=True).split(".")[0]
        with tempfile.TemporaryDirectory() as directory:
            for extension, file_type in (("ma", "mayaAscii"), ("mb", "mayaBinary")):
                path = str(Path(directory) / ("metadata." + extension))
                cmds.select(node, replace=True)
                cmds.file(path, force=True, exportSelected=True, type=file_type)
                namespace = self.ns + "Import" + extension
                self.extra_namespaces.append(namespace)
                imported = cmds.file(path, i=True, namespace=namespace, returnNewNodes=True)
                name = next(name for name in imported if cmds.attributeQuery("extraValue", node=name, exists=True))
                restored = mlib.getPlug(name + ".extraValue")
                self.assertEqual(restored.getAttributeName(kind="nice"), "Display")
                self.assertIn("rig", restored.getCategories())
                cmds.file(path, reference=True, namespace=self.ns + "Ref" + extension)
                reference = cmds.file(path, query=True, referenceNode=True)
                try:
                    referenced = next(name for name in cmds.referenceQuery(reference, nodes=True) if cmds.attributeQuery("extraValue", node=name, exists=True))
                    with self.assertRaises(RuntimeError):
                        mlib.getPlug(referenced + ".extraValue").setNiceName("Forbidden")
                finally:
                    cmds.file(removeReference=True, referenceNode=reference)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
