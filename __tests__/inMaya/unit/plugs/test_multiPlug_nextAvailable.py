"""MultiPlug.getNextAvailableElement(startIndex, *, checkLocked, checkChildren, unusedIndexOnly=False) の約束を固定する。

戻り値は常に要素のPlugで、番号は ``getIndex()`` で取る(``asPlug`` 引数は無い)。

3 つの探索規則(``getNextAvailableElement()`` = 最後の接続要素の次から入力・ロック・子の入力を避ける、
``getNextAvailableElement(unusedIndexOnly=True)`` = 既存番号に無い最初の番号、``appendMessage`` = 最大番号+1)の違いと、
``connect(nextAvailable=True)``(0 から探す)との差、フラグの組合せ、不正入力の例外型、
旧 ``getNextAvailableIndex`` が無いことを確かめる。期待値は maya.cmds(``getAttr multiIndices``・
``listConnections``)で独立に求める。
"""

import unittest
import uuid

import maya.cmds as cmds

import mlib
from mlib import plugs


class _MultiSpecCase(unittest.TestCase):
    """専用の名前空間とマルチアトリビュート付きのnetworkノードを用意し、終了時に削除する。"""

    def setUp(self):
        self.namespace = ":specPlugMulti_" + uuid.uuid4().hex
        self.before = set(cmds.ls(long=True) or [])
        cmds.namespace(add=self.namespace)
        self.undo_state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(state=True)
        self.net = self.make("network")
        # Plug.getName(full=True) とcmdsの照会はノードの一意名なので同じ形で比べる。
        self.name = self.net.getName()
        cmds.addAttr(self.name, longName="vals", attributeType="double", multi=True)
        cmds.addAttr(self.name, longName="msgs", attributeType="message", multi=True)
        cmds.addAttr(self.name, longName="pairs", attributeType="compound", numberOfChildren=2, multi=True)
        cmds.addAttr(self.name, longName="px", attributeType="double", parent="pairs")
        cmds.addAttr(self.name, longName="py", attributeType="double", parent="pairs")
        self.values = self.net.getPlug("vals")
        self.src = self.make("transform")
        self.sn = self.src.getName()
        cmds.flushUndo()

    def tearDown(self):
        for name in sorted(set(cmds.ls(long=True) or []) - self.before, key=len, reverse=True):
            if cmds.objExists(name):
                try:
                    cmds.lockNode(name, lock=False)
                    cmds.delete(name)
                except RuntimeError:
                    pass  # Mayaが自動で作る削除できないノードは残す。
        if cmds.namespace(exists=self.namespace):
            cmds.namespace(removeNamespace=self.namespace, deleteNamespaceContent=True)
        cmds.undoInfo(state=self.undo_state)

    def make(self, kind="network"):
        """Mayaコマンドで作成したノードを取得する。"""
        return mlib.getNode(cmds.createNode(kind, name=self.namespace + ":n#", skipSelect=True))

    def existing(self, attr="vals"):
        """cmdsで既存要素の論理番号を取得する。"""
        return sorted(cmds.getAttr(self.name + "." + attr, multiIndices=True) or [])

    def connect(self, src_attr, index, attr="vals"):
        """cmdsで要素へ入力接続する。"""
        cmds.connectAttr(self.sn + "." + src_attr, f"{self.name}.{attr}[{index}]")

    def assertVacant(self, index, attr="vals"):
        """unusedIndexOnlyの結果が「既存番号に無く、それより小さい番号はすべて既存」であることを確かめる。"""
        existing = self.existing(attr)
        self.assertNotIn(index, existing)
        self.assertTrue(all(i in existing for i in range(index)))


class DefaultSearchSpecTest(_MultiSpecCase):
    """既定(unusedIndexOnly=False): 最後の接続要素の次から、入力接続・ロック・子の入力を避ける。"""

    def test_empty_multi(self):
        """空のマルチアトリビュートは0。unusedIndexOnlyも0。appendMessageは0。"""
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=5).getIndex(), 5)
        self.assertEqual(self.values.getNextAvailableElement(5, unusedIndexOnly=True).getIndex(), 5)
        self.assertEqual(self.existing(), [])

    def test_values_do_not_block_default_search(self):
        """値を持つだけの要素は既定では候補になり、unusedIndexOnlyでは避ける。"""
        cmds.setAttr(self.name + ".vals[0]", 1.0)
        cmds.setAttr(self.name + ".vals[2]", 2.0)
        self.assertEqual(self.existing(), [0, 2])
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=2).getIndex(), 2)
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 1)
        self.assertVacant(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex())
        self.assertEqual(self.values.getNextAvailableElement(startIndex=2, unusedIndexOnly=True).getIndex(), 3)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=1, unusedIndexOnly=True).getIndex(), 1)

    def test_starts_after_last_connected_and_skips_gaps(self):
        """start<0は最後の接続要素の次から。途中の空き(2〜4)は飛ばす。start指定は途中の空きも返す。"""
        self.connect("tx", 1)
        self.connect("ty", 5)
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 6)
        self.assertEqual(self.values.getNextAvailableElement(-1).getIndex(), 6)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=-7).getIndex(), 6)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=0).getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=1).getIndex(), 2)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=5).getIndex(), 6)
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=1, unusedIndexOnly=True).getIndex(), 2)
        self.assertEqual(self.existing(), [1, 5])
        # 接続先として実際に使える番号であることをcmdsで確かめる。
        index = self.values.getNextAvailableElement().getIndex()
        cmds.connectAttr(self.sn + ".tz", f"{self.name}.vals[{index}]")
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 7)

    def test_output_connections_do_not_block(self):
        """出力接続だけの要素は入力できるので候補になる。既定の開始位置はnumConnectedElementsに基づく。"""
        cmds.setAttr(self.name + ".vals[3]", 1.0)
        cmds.connectAttr(self.name + ".vals[3]", self.sn + ".tx")
        self.assertEqual(self.values.getNextAvailableElement(startIndex=3).getIndex(), 3)
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 4)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=3, unusedIndexOnly=True).getIndex(), 4)

    def test_check_locked(self):
        """checkLocked=Trueはロックされた要素を避け、Falseは避けない。unusedIndexOnlyは既存番号で判断する。"""
        self.connect("tx", 0)
        cmds.setAttr(self.name + ".vals[1]", lock=True)
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 2)
        self.assertEqual(self.values.getNextAvailableElement(checkLocked=False).getIndex(), 1)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=1).getIndex(), 2)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=1, checkLocked=False).getIndex(), 1)
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(), len(self.existing()))
        self.assertVacant(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex())
        self.assertEqual(
            self.values.getNextAvailableElement(unusedIndexOnly=True, checkLocked=False).getIndex(),
            self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(),
        )

    def test_locked_multi(self):
        """マルチアトリビュート全体のロックは既定でRuntimeError。checkLocked=FalseとunusedIndexOnly=Trueは例外にしない。"""
        cmds.setAttr(self.name + ".vals", lock=True)
        with self.assertRaises(RuntimeError):
            self.values.getNextAvailableElement()
        with self.assertRaises(RuntimeError):
            self.values.getNextAvailableElement(startIndex=3)
        self.assertEqual(self.values.getNextAvailableElement(checkLocked=False).getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True, checkLocked=True).getIndex(), 0)

    def test_check_children(self):
        """checkChildren=Trueはコンパウンドアトリビュートである要素の子の入力・ロックも避け、Falseは要素自身だけを見る。"""
        pairs = self.net.getPlug("pairs")
        cmds.connectAttr(self.sn + ".tx", self.name + ".pairs[0].px")
        cmds.setAttr(self.name + ".pairs[1].py", lock=True)
        self.assertEqual(pairs.getNextAvailableElement(startIndex=0).getIndex(), 2)
        self.assertEqual(pairs.getNextAvailableElement(startIndex=0, checkChildren=False).getIndex(), 0)
        self.assertEqual(pairs.getNextAvailableElement(startIndex=0, checkLocked=False).getIndex(), 1)
        self.assertEqual(pairs.getNextAvailableElement(startIndex=0, checkLocked=False, checkChildren=False).getIndex(), 0)
        self.assertEqual(pairs.getNextAvailableElement(unusedIndexOnly=True).getIndex(), len(self.existing("pairs")))
        self.assertVacant(pairs.getNextAvailableElement(unusedIndexOnly=True).getIndex(), "pairs")

    def test_returns_element_plug(self):
        """既定で番号ではなく要素Plugを返す(番号はgetIndex())。要素は作成されない。asPlug引数は無い。"""
        self.connect("tx", 0)
        for vacant in (False, True):
            with self.subTest(vacant=vacant):
                index = self.values.getNextAvailableElement(unusedIndexOnly=vacant).getIndex()
                plug = self.values.getNextAvailableElement(unusedIndexOnly=vacant)
                self.assertIsInstance(plug, plugs.Plug)
                self.assertNotIsInstance(plug, plugs.MultiPlug)
                self.assertEqual(plug.getIndex(), index)
                self.assertEqual(plug.getMulti().getName(full=True), self.values.getName(full=True))
                self.assertEqual(plug.getName(full=True), f"{self.name}.vals[{index}]")
        self.assertEqual(self.existing(), [0])
        with self.assertRaises(TypeError):
            self.values.getNextAvailableElement(asPlug=True)


class ComparisonSpecTest(_MultiSpecCase):
    """appendMessage・connect(nextAvailable=True)との探索規則の対比。"""

    def test_append_message_uses_max_plus_one(self):
        """appendMessageは最大番号+1(穴を再利用しない)。getNextAvailableElement()は最後の接続の次、unusedIndexOnlyは0から。"""
        msgs = self.net.getPlug("msgs")
        other = self.make("transform")
        cmds.connectAttr(self.sn + ".message", self.name + ".msgs[4]")
        self.assertEqual(msgs.getNextAvailableElement().getIndex(), 5)
        self.assertEqual(msgs.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 0)
        self.assertEqual(msgs.getNextAvailableElement(startIndex=0).getIndex(), 0)
        index = msgs.appendMessage(other)
        self.assertEqual(index, 5)
        self.assertEqual(cmds.listConnections(self.name + ".msgs[5]", plugs=True), [other.getName() + ".message"])
        cmds.disconnectAttr(self.sn + ".message", self.name + ".msgs[4]")
        cmds.removeMultiInstance(self.name + ".msgs[4]", b=True)
        self.assertEqual(self.existing("msgs"), [5])
        self.assertEqual(msgs.appendMessage(self.src), 6)
        self.assertEqual(msgs.getNextAvailableElement(startIndex=0).getIndex(), 0)
        self.assertEqual(msgs.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 0)
        self.assertEqual(msgs.getNextAvailableElement().getIndex(), 7)

    def test_connect_next_available_matches_get_next_available(self):
        """connect(nextAvailable=True)はgetNextAvailableElement()と同じ要素(最後の接続の次)を選ぶ(Mayaの規則と同じ)。"""
        self.connect("tx", 3)
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 4)
        target = self.values.connect(self.src.getPlug("ty"), nextAvailable=True)
        self.assertEqual(target.getIndex(), 4)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=0).getIndex(), 0)
        self.assertEqual(self.values.getNextAvailableElement().getIndex(), 5)
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 0)

    def test_vacant_matches_cmds_multi_indices(self):
        """unusedIndexOnlyの結果はcmds.getAttr(multiIndices)に無く、それより小さい番号は全て既存。"""
        for index in (0, 1, 2, 5, 8):
            cmds.setAttr(f"{self.name}.vals[{index}]", float(index))
        self.connect("tx", 3)
        self.assertEqual(self.existing(), [0, 1, 2, 3, 5, 8])
        self.assertEqual(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex(), 4)
        self.assertVacant(self.values.getNextAvailableElement(unusedIndexOnly=True).getIndex())
        for start, expected in ((0, 4), (4, 4), (5, 6), (8, 9), (20, 20)):
            with self.subTest(start=start):
                self.assertEqual(self.values.getNextAvailableElement(startIndex=start, unusedIndexOnly=True).getIndex(), expected)
                self.assertNotIn(expected, self.existing())


class ArgumentSpecTest(_MultiSpecCase):
    """不正入力・上限・旧名。"""

    def test_type_errors(self):
        """startIndexはbool以外の整数、checkLocked/checkChildren/unusedIndexOnlyはbool限定。"""
        for start in (True, "0", 1.5, None):
            with self.subTest(start=repr(start)):
                with self.assertRaises(TypeError):
                    self.values.getNextAvailableElement(start)
        for flag in ("checkLocked", "checkChildren", "unusedIndexOnly"):
            with self.subTest(flag=flag):
                # 文言は渡した引数の名前を案内する。
                with self.assertRaisesRegex(TypeError, f"^{flag}は"):
                    self.values.getNextAvailableElement(**{flag: 1})
        with self.assertRaises(TypeError):
            self.values.getNextAvailableElement(0, True, True, True)

    def test_index_limit(self):
        """上限(2147483647)を超えるstartはIndexError。上限そのものは返せる。"""
        limit = 2147483647
        self.assertEqual(self.values.getNextAvailableElement(startIndex=limit).getIndex(), limit)
        self.assertEqual(self.values.getNextAvailableElement(startIndex=limit, unusedIndexOnly=True).getIndex(), limit)
        for vacant in (False, True):
            with self.subTest(vacant=vacant):
                with self.assertRaises(IndexError):
                    self.values.getNextAvailableElement(startIndex=limit + 1, unusedIndexOnly=vacant)
        self.assertEqual(self.existing(), [])

    def test_invalid_plug(self):
        """削除済みのアトリビュートはRuntimeError。"""
        cmds.deleteAttr(self.name, attribute="vals")
        with self.assertRaises(RuntimeError):
            self.values.getNextAvailableElement()
        with self.assertRaises(RuntimeError):
            self.values.getNextAvailableElement(unusedIndexOnly=True)

    def test_old_name_is_removed(self):
        """getNextAvailableIndexは無い。非マルチアトリビュートのPlugにgetNextAvailableElementは無い。"""
        self.assertFalse(hasattr(self.values, "getNextAvailableIndex"))
        self.assertFalse(hasattr(plugs.MultiPlug, "getNextAvailableIndex"))
        with self.assertRaises(AttributeError):
            self.values.getNextAvailableIndex()
        with self.assertRaises(AttributeError):
            self.values[0].getNextAvailableElement()
        with self.assertRaises(AttributeError):
            self.src.getPlug("tx").getNextAvailableElement()

    def test_does_not_record_undo_or_create_elements(self):
        """探索は読み取りで、Undoに記録せず要素も作らない。"""
        self.connect("tx", 2)
        cmds.flushUndo()
        self.values.getNextAvailableElement()
        self.values.getNextAvailableElement(startIndex=10)
        self.values.getNextAvailableElement(unusedIndexOnly=True)
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
        self.assertEqual(self.existing(), [2])


class ContainerProtocolSpecTest(_MultiSpecCase):
    """in・reprが論理番号と型を表し、要素を作らないことを確かめる。"""

    def test_has_no_len(self):
        """len を持つと maya.cmds が位置の並びとして展開し、論理番号と違う要素を黙って扱うため持たない。"""
        cmds.setAttr(self.name + ".vals[2]", 1.0)
        with self.assertRaises(TypeError):
            len(self.values)
        self.assertTrue(self.values)

    def test_contains_logical_index(self):
        """inは論理番号が存在するときだけTrueを返す(負の番号はFalse)。"""
        cmds.setAttr(self.name + ".vals[2]", 1.0)
        cmds.setAttr(self.name + ".vals[10]", 2.0)
        for index, expected in ((2, True), (10, True), (0, False), (1, False), (3, False), (-1, False)):
            with self.subTest(index=index):
                self.assertIs(index in self.values, expected)

    def test_contains_element_plug(self):
        """inは存在する要素のPlugでTrue、存在しない要素・別のマルチアトリビュートの要素でFalseを返す。"""
        cmds.setAttr(self.name + ".vals[2]", 1.0)
        self.assertIn(self.values[2], self.values)
        self.assertNotIn(self.values[5], self.values)
        self.assertNotIn(self.net.getPlug("msgs")[2], self.values)
        self.assertNotIn(self.net.getPlug("pairs"), self.values)

    def test_contains_type_errors(self):
        """inにboolやstrやfloatやNoneを渡すとTypeError。"""
        for value in (True, "2", 2.0, None):
            with self.subTest(value=repr(value)):
                with self.assertRaises(TypeError):
                    value in self.values

    def test_protocol_does_not_create_elements_or_record_undo(self):
        """inとreprは要素を作らず、Undoにも積まない。"""
        cmds.flushUndo()
        5 in self.values
        self.values[7] in self.values
        repr(self.values)
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
        self.assertEqual(self.existing(), [])

    def test_repr_shows_wrapper_type(self):
        """reprはMultiPlug・CompoundPlug・DoublePlugなどラッパーの型名とフルの名前を表示する。"""
        pairs = self.net.getPlug("pairs")
        self.assertEqual(repr(self.values), f"MultiPlug({self.values.getName(full=True)!r})")
        self.assertEqual(repr(pairs[0]), f"CompoundPlug({pairs[0].getName(full=True)!r})")
        self.assertEqual(repr(pairs[0]["px"]), "DoublePlug({!r})".format(pairs[0]["px"].getName(full=True)))
        translate = self.src.getPlug("translate")
        self.assertEqual(repr(translate), f"Double3Plug({translate.getName(full=True)!r})")
        self.assertEqual(repr(translate[0]), f"DoubleLinearPlug({translate[0].getName(full=True)!r})")

    def test_compound_has_no_len(self):
        """コンパウンドアトリビュートのPlugはlenを持たずTypeError。"""
        with self.assertRaises(TypeError):
            len(self.src.getPlug("translate"))

    def test_invalid_repr_shows_wrapper_type(self):
        """削除されたMultiPlugのreprは<MultiPlug invalid>で、inはRuntimeError。"""
        values = self.values
        cmds.delete(self.name)
        self.assertEqual(repr(values), "<MultiPlug invalid>")
        with self.assertRaises(RuntimeError):
            2 in values


if __name__ == "__main__":
    unittest.main()
