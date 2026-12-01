"""マルチアトリビュート・名前・genericの仕様テスト。

- 「次に使える要素」は ``cmds.connectAttr(nextAvailable=True)`` と同じ規則(``connectTo(nextAvailable=True)`` と
  ``MultiPlug.getNextAvailableElement()`` の既定)。同じ初期状態をcmdsとmlibで作り、選ばれた番号を突き合わせる。
- ``MultiPlug.getElement(i)`` は未作成の要素も参照を返す。
- ``Plug.getName()`` は論理番号を省かない。``getAttrName()`` は無く、代わりに、アトリビュート部分
  (``getName().partition(".")[2]``)を ``getPlug`` へ戻せる。
- generic のアトリビュートへの定数のマトリクス。
"""

import sys
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()
from support.namespaceCase import NamespaceCase

from mlib.maths import Matrix


class _Case(NamespaceCase):
    PREFIX = "mlibSpecMulti_"

    def setUp(self):
        super().setUp()
        self.node = mlib.getNode(self.make("transform", "node"))
        self.source = mlib.getNode(self.make("transform", "source"))
        self.feeder = mlib.getNode(self.make("transform", "feeder"))


class NextAvailableParityTest(_Case):
    """cmds.connectAttr(nextAvailable=True) と同じ要素を選ぶ。"""

    #: (名前, 準備)。準備は (マルチアトリビュートの名前, 接続元のノード名) を受け取ってシーンを作る。
    SETUPS = (
        ("empty", lambda attr, src: None),
        ("value0", lambda attr, src: cmds.setAttr(attr + "[0]", 5)),
        ("values01", lambda attr, src: (cmds.setAttr(attr + "[0]", 5), cmds.setAttr(attr + "[1]", 5))),
        ("conn0_2", lambda attr, src: (cmds.connectAttr(src + ".tx", attr + "[0]"), cmds.connectAttr(src + ".ty", attr + "[2]"))),
        ("conn2", lambda attr, src: cmds.connectAttr(src + ".ty", attr + "[2]")),
        ("conn2_value0", lambda attr, src: (cmds.connectAttr(src + ".ty", attr + "[2]"), cmds.setAttr(attr + "[0]", 4))),
        ("locked0", lambda attr, src: (cmds.setAttr(attr + "[0]", 1), cmds.setAttr(attr + "[0]", lock=True))),
        (
            "conn0_locked1",
            lambda attr, src: (cmds.connectAttr(src + ".tx", attr + "[0]"), cmds.setAttr(attr + "[1]", 1), cmds.setAttr(attr + "[1]", lock=True)),
        ),
    )

    def add_multi(self, node, name):
        cmds.addAttr(node.getName(full=True), longName=name, attributeType="double", multi=True, indexMatters=False)
        return node.getName(full=True) + "." + name

    def chosen_by_cmds(self, attr):
        connected = set(cmds.listConnections(attr, source=True, destination=False, plugs=True, connections=True) or [])
        cmds.connectAttr(self.source.getName(full=True) + ".sx", attr, nextAvailable=True)
        pairs = cmds.listConnections(attr, source=True, destination=False, plugs=True, connections=True) or []
        for destination, source in zip(pairs[::2], pairs[1::2]):
            if source.endswith(".scaleX") and destination not in connected:
                return int(destination.rsplit("[", 1)[1].rstrip("]"))
        raise AssertionError(f"cmds did not connect: {attr}")

    def test_matches_cmds(self):
        """connectTo(nextAvailable=True)・getNextAvailableElement()は各初期状態でcmdsと同じ番号を選ぶ。"""
        for index, (label, setup) in enumerate(self.SETUPS):
            for fast in (False, True):
                with self.subTest(case=label, fast=fast):
                    reference = self.add_multi(self.node, f"ref{index:d}{fast:d}")
                    ours = self.add_multi(self.node, f"our{index:d}{fast:d}")
                    setup(reference, self.feeder.getName(full=True))
                    setup(ours, self.feeder.getName(full=True))
                    expected = self.chosen_by_cmds(reference)
                    multi = mlib.getPlug(ours)
                    self.assertEqual(multi.getNextAvailableElement().getIndex(), expected)
                    element = self.source.getPlug("sx").connectTo(multi, nextAvailable=True, fast=fast)
                    self.assertEqual(element.getIndex(), expected)

    def test_compound_children_count(self):
        """子の接続を持つ要素は使われている扱いで、その次から選ぶ(cmdsと同じ)。"""
        results = []
        for prefix in ("ref", "our"):
            name = self.node.getName(full=True)
            cmds.addAttr(name, longName=prefix + "Pair", attributeType="double2", multi=True, indexMatters=False)
            for axis in "XY":
                cmds.addAttr(name, longName=prefix + "Pair" + axis, attributeType="double", parent=prefix + "Pair")
            cmds.connectAttr(self.feeder.getName(full=True) + ".tx", f"{name}.{prefix}Pair[1].{prefix}PairX")
        cmds.addAttr(self.source.getName(full=True), longName="pair", attributeType="double2")
        for axis in "XY":
            cmds.addAttr(self.source.getName(full=True), longName="pair" + axis, attributeType="double", parent="pair")
        cmds.connectAttr(self.source.getName(full=True) + ".pair", self.node.getName(full=True) + ".refPair", nextAvailable=True)
        results.append(cmds.getAttr(self.node.getName(full=True) + ".refPair", multiIndices=True))
        element = self.source.getPlug("pair").connectTo(self.node.getPlug("ourPair"), nextAvailable=True)
        results.append(cmds.getAttr(self.node.getName(full=True) + ".ourPair", multiIndices=True))
        self.assertEqual(results[0], results[1])
        self.assertEqual(element.getIndex(), 2)

    def test_vacant_is_separate_rule(self):
        """unusedIndexOnly=Trueは値を持つ要素も避ける別の探索(Mayaの規則ではない)。"""
        attr = self.add_multi(self.node, "values")
        cmds.setAttr(attr + "[0]", 1)
        multi = mlib.getPlug(attr)
        self.assertEqual(multi.getNextAvailableElement().getIndex(), 0)
        self.assertEqual(multi.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 1)

    def test_undo_once(self):
        """nextAvailableの接続は1回のUndoで戻る。fastはUndoに積まない。"""
        multi = mlib.getPlug(self.add_multi(self.node, "values"))

        def inputs():
            return cmds.listConnections(multi.getName(full=True), source=True, destination=False) or []

        self.flushUndo()
        self.source.getPlug("sx").connectTo(multi, nextAvailable=True)
        self.assertUndoesInOneStep(lambda: self.assertEqual(inputs(), []), lambda: self.assertEqual(len(inputs()), 1))
        self.flushUndo()
        self.source.getPlug("sy").connectTo(multi, nextAvailable=True, fast=True)
        self.assertUndoEmpty()


class GetElementTest(_Case):
    """getElement(index)は未作成の要素も参照し、getElement()は既存要素だけを返す。"""

    def test_missing_element_reference(self):
        """getElement(index)はまだ無い要素の参照を要素を作らずに返し、引数なしのgetElementは値を書いた後の既存の要素だけを返す。"""
        cmds.addAttr(self.node.getName(full=True), longName="values", attributeType="double", multi=True)
        multi = self.node.getPlug("values")
        element = multi.getElement(4)
        self.assertEqual(element, multi[4])
        self.assertEqual(element.getName(full=True), multi.getName(full=True) + "[4]")
        self.assertNotIn(4, multi)
        self.assertEqual(multi.getElement(), [])
        element.set(2.0)
        self.assertEqual(multi.getElement(), [element])
        self.assertEqual(cmds.getAttr(self.node.getName(full=True) + ".values", multiIndices=True), [4])

    def test_errors(self):
        """getElementは、負の番号と上限を超える番号ではIndexError、boolと文字列の番号ではTypeError。"""
        multi = self.node.getPlug("worldMatrix")
        for index, error in ((-1, IndexError), (2147483648, IndexError), (True, TypeError), ("1", TypeError)):
            with self.subTest(index=index):
                with self.assertRaises(error):
                    multi.getElement(index)


class PlugNamesTest(_Case):
    """getNameは論理番号を省かず、アトリビュート部分はgetPlugへ戻せる。getAttrNameは無い。"""

    def test_names(self):
        """Plug.getNameは論理番号つきのショート名のパスを返し、そのアトリビュート部分はgetPlugとcmds.objExistsへそのまま渡せる。"""
        name = self.node.getName()
        cmds.addAttr(self.node.getName(full=True), longName="items", shortName="its", attributeType="compound", numberOfChildren=1, multi=True)
        cmds.addAttr(self.node.getName(full=True), longName="weight", shortName="wt", attributeType="double", parent="items")
        for path, short in (
            ("worldMatrix[0]", "wm[0]"),
            ("worldMatrix", "wm"),
            ("translateX", "tx"),
            ("items[3].weight", "its[3].wt"),
            ("parentInverseMatrix[0]", "pim[0]"),
        ):
            with self.subTest(path=path):
                plug = self.node.getPlug(path)
                self.assertFalse(hasattr(plug, "getAttrName"))
                self.assertEqual(plug.getName(), name + "." + short)
                self.assertEqual(self.node.getPlug(plug.getName().partition(".")[2]), plug)
                self.assertTrue(cmds.objExists(plug.getName()))


class GenericMatrixTest(_Case):
    """genericのアトリビュートへの定数のマトリクス。"""

    def test_dynamic_generic_accepts_matrix(self):
        """matrixを受け付ける動的genericは通常・fastとも書け、cmdsで同じ値を読める。"""
        cmds.addAttr(self.node.getName(full=True), longName="anything", dataType=["matrix", "string"])
        plug = self.node.getPlug("anything")
        value = Matrix()
        value.setElement(3, 0, 5.0)
        for fast in (False, True):
            with self.subTest(fast=fast):
                plug.set(Matrix(), fast=fast)
                plug.set(value, fast=fast)
                self.assertEqual(plug.get(), value)
                self.assertEqual(cmds.getAttr(plug.getName(full=True))[12], 5.0)
        self.flushUndo()
        plug.set(Matrix())
        self.assertUndoesInOneStep(lambda: self.assertEqual(plug.get(), value), lambda: self.assertEqual(plug.get(), Matrix()))
        self.flushUndo()
        plug.set(value, fast=True)
        self.assertUndoEmpty()

    def test_dynamic_generic_accepts_transformation_matrix(self):
        """matrixを受け付ける動的genericへ om2.MTransformationMatrix も通常・fastとも書ける。"""
        cmds.addAttr(self.node.getName(full=True), longName="anything", dataType=["matrix", "string"])
        plug = self.node.getPlug("anything")
        expected = Matrix()
        expected.setElement(3, 1, 7.0)
        for fast in (False, True):
            with self.subTest(fast=fast):
                plug.set(Matrix(), fast=fast)
                plug.set(om2.MTransformationMatrix(expected), fast=fast)
                self.assertEqual(plug.get(), expected)
                self.assertEqual(cmds.getAttr(plug.getName(full=True))[13], 7.0)

    def test_choice_input_raises_type_error(self):
        """choice.inputはMayaが定数のマトリクスを保存・復元できないため、通常・fastともTypeErrorで変更しない。"""
        choice = mlib.getNode(self.make("choice", "pick"))
        element = choice.getPlug("input")[0]
        for fast in (False, True):
            with self.subTest(fast=fast):
                with self.assertRaisesRegex(TypeError, "holdMatrix"):
                    element.set(Matrix(), fast=fast)
                self.assertEqual(element.set(Matrix(), safe=True, fast=fast), 1)
        self.assertEqual(cmds.getAttr(choice.getName(full=True) + ".input", multiIndices=True) or [], [])

    def test_locked_generic_fast(self):
        """fastでもロック中のgenericはRuntimeError。"""
        cmds.addAttr(self.node.getName(full=True), longName="anything", dataType=["matrix", "string"])
        plug = self.node.getPlug("anything")
        plug.setLocked(True)
        with self.assertRaises(RuntimeError):
            plug.set(Matrix(), fast=True)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
