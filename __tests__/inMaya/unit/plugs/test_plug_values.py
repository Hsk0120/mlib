"""Plugの型照会・範囲と既定値の単位・enum名・エイリアス・マルチアトリビュートの要素の情報の約束を固定する。

対象: ``getType()`` がMayaの型名を返すこと(旧 ``getDataType`` の契約)、
``getRange(soft=, uiUnits=)``・``getDefault(uiUnits=)``、``getEnumNames(value=, name=, current=)``、
``getAlias()``・``getMulti()``・``getIndex()``、``setLocked``・``setFlags(locked=, children=)``(``lock``/``unlock`` は無い)、
廃止した名前(``getDataType``・``getPlugName``・``lock``・``getEnumFieldName``・``getNextAvailableElement`` 等)が
無いこと。期待値は maya.cmds / OpenMaya で独立に求める。
"""

import math
import unittest
import uuid

import maya.cmds as cmds

import mlib
from mlib import plugs


class _ValueSpecCase(unittest.TestCase):
    """専用の名前空間・Undo・単位を用意し、終了時に元へ戻す。"""

    def setUp(self):
        self.namespace = ":specPlugValues_" + uuid.uuid4().hex
        self.before = set(cmds.ls(long=True) or [])
        cmds.namespace(add=self.namespace)
        self.undo_state = cmds.undoInfo(query=True, state=True)
        self.units = (cmds.currentUnit(query=True, linear=True), cmds.currentUnit(query=True, angle=True), cmds.currentUnit(query=True, time=True))
        cmds.undoInfo(state=True)
        cmds.currentUnit(linear="cm", angle="deg", time="film")
        self.node = self.make("transform")
        # Plug.getName(full=True) はノードの一意名(ルートの "|" 無し)で始まるので、同じ形で期待値を作る。
        self.name = self.node.getName()

    def tearDown(self):
        cmds.currentUnit(linear=self.units[0], angle=self.units[1], time=self.units[2])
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

    def add(self, name, **flags):
        """cmds.addAttrでアトリビュートを追加し、そのPlugを返す。"""
        cmds.addAttr(self.name, longName=name, **flags)
        return self.node.getPlug(name)

    def assertUndoEmpty(self):
        """Undoの記録が追加されていないことを確かめる。"""
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))


class GetTypeSpecTest(_ValueSpecCase):
    """getType()はMayaの型名(cmds.getAttr type=True)を返し、Pythonクラスはtype(plug)で調べる。"""

    def test_get_type_matches_cmds_type_name(self):
        """登録型・未登録型とも、getType()はcmds.getAttr(type=True)の型名と一致する。"""
        cases = (
            ("bool", dict(attributeType="bool"), plugs.BoolPlug),
            ("double", dict(attributeType="double"), plugs.DoublePlug),
            ("doubleLinear", dict(attributeType="doubleLinear"), plugs.DoubleLinearPlug),
            ("doubleAngle", dict(attributeType="doubleAngle"), plugs.DoubleAnglePlug),
            ("float", dict(attributeType="float"), plugs.FloatPlug),
            ("long", dict(attributeType="long"), plugs.LongPlug),
            ("short", dict(attributeType="short"), plugs.ShortPlug),
            ("enum", dict(attributeType="enum", enumName="a:b"), plugs.EnumPlug),
            ("time", dict(attributeType="time"), plugs.TimePlug),
            ("string", dict(dataType="string"), plugs.StringPlug),
            ("matrix", dict(attributeType="matrix"), plugs.MatrixPlug),
            ("message", dict(attributeType="message"), plugs.MessagePlug),
            ("byte", dict(attributeType="byte"), plugs.Plug),
            ("doubleArray", dict(dataType="doubleArray"), plugs.Plug),
        )
        for type_name, flags, cls in cases:
            with self.subTest(type=type_name):
                plug = self.add("attr_" + type_name, **flags)
                self.assertEqual(plug.getType(), type_name)
                self.assertEqual(plug.getType(), cmds.getAttr(plug.getName(full=True), type=True))
                self.assertIs(type(plug), cls)
                self.assertNotIsInstance(plug.getType(), type)

    def test_builtin_attributes(self):
        """組込みアトリビュートもcmdsと同じ型名。コンパウンドアトリビュート全体はコンパウンドアトリビュートの型名、子は子の型名。"""
        for attr in ("translate", "translateX", "rotateX", "rotateOrder", "visibility", "worldMatrix[0]"):
            with self.subTest(attr=attr):
                plug = self.node.getPlug(attr)
                self.assertEqual(plug.getType(), cmds.getAttr(self.name + "." + attr, type=True))
        self.assertEqual(self.node.getPlug("translate").getType(), "double3")
        self.assertEqual(self.node.getPlug("translateX").getType(), "doubleLinear")

    def test_multi_whole_returns_element_type_and_generic_is_none(self):
        """マルチアトリビュート全体は要素の型名、generic(値で型が決まる)はNone。値を読んでも変わらない。"""
        values = self.add("vals", attributeType="long", multi=True)
        self.assertIsInstance(values, plugs.MultiPlug)
        self.assertEqual(values.getType(), "long")
        self.assertEqual(values[3].getType(), "long")
        choice = mlib.getNode(cmds.createNode("choice", name=self.namespace + ":c#", skipSelect=True))
        element = choice.getPlug("input")[0]
        self.assertIsNone(element.getType())
        cmds.setAttr(choice.getName(full=True) + ".input[0]", 1.5)
        self.assertIsNone(element.getType())
        self.assertIsNone(choice.getPlug("output").getType())

    def test_invalid_plug_raises(self):
        """削除済みのアトリビュート・ノードではRuntimeError。"""
        plug = self.add("gone", attributeType="double")
        cmds.deleteAttr(self.name, attribute="gone")
        with self.assertRaises(RuntimeError):
            plug.getType()
        tx = self.node.getPlug("tx")
        cmds.delete(self.name)
        with self.assertRaises(RuntimeError):
            tx.getType()


class RemovedNamesSpecTest(_ValueSpecCase):
    """廃止した名前は属性として存在しない(別名も残さない)。"""

    def test_removed_methods_are_absent(self):
        """旧名はAttributeError。クラス辞書にも無い。"""
        tx = self.node.getPlug("tx")
        values = self.add("vals", attributeType="double", multi=True)
        for name in ("getDataType", "getPlugName", "getEnumFieldName", "getNextAvailableElement", "getNextAvailableIndex"):
            with self.subTest(name=name):
                self.assertFalse(hasattr(tx, name))
                self.assertFalse(hasattr(plugs.Plug, name))
                with self.assertRaises(AttributeError):
                    getattr(tx, name)
        for name in ("getNextAvailableIndex", "getDataType", "getPlugName"):
            with self.subTest(array=name):
                self.assertFalse(hasattr(values, name))
                self.assertFalse(hasattr(plugs.MultiPlug, name))
        self.assertTrue(hasattr(values, "getNextAvailableElement"))
        self.assertTrue(hasattr(plugs.MultiPlug, "getNextAvailableElement"))
        self.assertIs(plugs.Plug.setLocked, plugs.Plug.__dict__["setLocked"])

    def test_removed_keyword_arguments(self):
        """getConnections(pcls=)は受け付けない。"""
        tx = self.node.getPlug("tx")
        with self.assertRaises(TypeError):
            tx.getConnections(pcls=plugs.Plug, skipConversionNodes=True)


class RangeUnitsSpecTest(_ValueSpecCase):
    """getRange(softの有無)・getDefaultは get() と同じ数値、uiUnits=TrueはUI単位の数値。"""

    def test_distance_range_in_ui_units(self):
        """doubleLinearの範囲はcmの数値。uiUnits=TrueはUI単位(cm→m切替に追従)の数値。"""
        plug = self.add("dist", attributeType="doubleLinear", minValue=-10, maxValue=20, softMinValue=-5, softMaxValue=15, defaultValue=2.5)
        getters = (
            ("minimum", lambda **kw: plug.getRange(**kw)[0], -10.0),
            ("maximum", lambda **kw: plug.getRange(**kw)[1], 20.0),
            ("softMinimum", lambda **kw: plug.getRange(soft=True, **kw)[0], -5.0),
            ("softMaximum", lambda **kw: plug.getRange(soft=True, **kw)[1], 15.0),
        )
        # getDefaultはget()と同じくcmの数値(UI単位によらない)、uiUnits=TrueはUI単位の数値。
        self.assertIsInstance(plug.getDefault(), float)
        self.assertAlmostEqual(plug.getDefault(), 2.5)
        self.assertAlmostEqual(plug.getDefault(uiUnits=True), 2.5)
        for name, getter, cm_value in getters:
            with self.subTest(getter=name, unit="cm"):
                internal = getter()
                self.assertIsInstance(internal, float)
                self.assertAlmostEqual(internal, cm_value)
                ui = getter(uiUnits=True)
                self.assertIsInstance(ui, float)
                self.assertAlmostEqual(ui, cm_value)
        cmds.currentUnit(linear="m")
        self.assertAlmostEqual(plug.getDefault(), 2.5)
        self.assertAlmostEqual(plug.getDefault(uiUnits=True), 0.025)
        for name, getter, cm_value in getters:
            with self.subTest(getter=name, unit="m"):
                self.assertAlmostEqual(getter(uiUnits=True), cm_value / 100.0)
                # 既定は get() と同じく UI 単位によらない cm。
                self.assertAlmostEqual(getter(), cm_value)
        # cmds.attributeQuery の範囲も UI 単位で返るので突き合わせる。
        self.assertAlmostEqual(plug.getRange(uiUnits=True)[0], cmds.attributeQuery("dist", node=self.name, minimum=True)[0])
        self.assertAlmostEqual(plug.getRange(uiUnits=True)[1], cmds.attributeQuery("dist", node=self.name, maximum=True)[0])
        self.assertAlmostEqual(plug.getRange(soft=True, uiUnits=True)[0], cmds.attributeQuery("dist", node=self.name, softMin=True)[0])
        self.assertAlmostEqual(plug.getRange(soft=True, uiUnits=True)[1], cmds.attributeQuery("dist", node=self.name, softMax=True)[0])

    def test_angle_range_in_ui_units(self):
        """doubleAngleの範囲・既定値は度の数値。uiUnits=TrueはUI単位の数値でcmds.attributeQueryと一致。

        cmds.addAttrのminValue/maxValue/defaultValueは内部単位(radian)の生の数値として保存される
        (-90 は -90 radian)ので、uiUnits=True の値は度に換算した値になる。unitを指定すると数値で返す。
        """
        angle = self.add("ang", attributeType="doubleAngle", minValue=-90, maxValue=180, defaultValue=45)
        self.assertIsInstance(angle.getRange()[0], float)
        self.assertAlmostEqual(angle.getRange()[0], math.degrees(-90.0))
        self.assertAlmostEqual(angle.getRange(unit="rad")[0], -90.0)
        self.assertAlmostEqual(angle.getRange(unit="deg")[1], math.degrees(180.0))
        self.assertAlmostEqual(angle.getRange(uiUnits=True)[0], math.degrees(-90.0))
        self.assertAlmostEqual(angle.getRange(uiUnits=True)[1], math.degrees(180.0))
        self.assertAlmostEqual(angle.getDefault(uiUnits=True), math.degrees(45.0))
        self.assertAlmostEqual(angle.getDefault(unit="degrees"), math.degrees(45.0))
        with self.assertRaises(ValueError):
            angle.getRange(unit="deg", uiUnits=True)
        self.assertAlmostEqual(angle.getRange(uiUnits=True)[0], cmds.attributeQuery("ang", node=self.name, minimum=True)[0])
        self.assertAlmostEqual(angle.getDefault(uiUnits=True), cmds.attributeQuery("ang", node=self.name, listDefault=True)[0])
        self.assertAlmostEqual(angle.getDefault(uiUnits=True), cmds.getAttr(angle.getName(full=True)))
        self.assertAlmostEqual(angle.getDefault(uiUnits=True), angle.get(uiUnits=True))
        self.assertIsInstance(angle.getDefault(), float)
        self.assertAlmostEqual(angle.getDefault(), angle.get())
        self.assertAlmostEqual(angle.getDefault(unit="rad"), 45.0)
        cmds.currentUnit(angle="rad")
        self.assertAlmostEqual(angle.getRange(uiUnits=True)[0], -90.0)
        self.assertAlmostEqual(angle.getRange(uiUnits=True)[0], angle.getRange(unit="rad")[0])
        self.assertAlmostEqual(angle.getRange()[0], math.degrees(-90.0))
        self.assertAlmostEqual(angle.getRange(uiUnits=True)[0], cmds.attributeQuery("ang", node=self.name, minimum=True)[0])

    def test_time_range_in_ui_units(self):
        """timeの範囲は現在のUI時間単位のフレームの数値で、uiUnits=True・cmds.attributeQueryと一致。"""
        time = self.add("tm", attributeType="time", minValue=0, maxValue=48, defaultValue=24)
        for unit in ("film", "ntsc"):
            with self.subTest(unit=unit):
                cmds.currentUnit(time=unit)
                self.assertIsInstance(time.getRange()[1], float)
                self.assertIsInstance(time.getRange(uiUnits=True)[1], float)
                self.assertAlmostEqual(time.getRange(uiUnits=True)[1], time.getRange()[1])
                self.assertAlmostEqual(time.getRange(uiUnits=True)[1], cmds.attributeQuery("tm", node=self.name, maximum=True)[0])
                self.assertIsInstance(time.getDefault(), float)
                self.assertAlmostEqual(time.getDefault(), time.get())
                self.assertAlmostEqual(time.getDefault(uiUnits=True), time.getDefault())
                self.assertAlmostEqual(time.getDefault(timeUnit="sec"), time.get(timeUnit="sec"))
                self.assertAlmostEqual(time.getDefault(uiUnits=True), cmds.attributeQuery("tm", node=self.name, listDefault=True)[0])

    def test_plain_numbers_and_compounds(self):
        """単位の無い数値はuiUnitsで変わらず、数値のコンパウンドアトリビュートは子ごとに換算したtuple。"""
        plain = self.add("num", attributeType="double", minValue=-1, maxValue=1, defaultValue=0.5)
        self.assertEqual(plain.getRange(), (-1.0, 1.0))
        self.assertEqual(plain.getRange(), plain.getRange(uiUnits=True))
        self.assertTrue(all(type(value) is float for value in plain.getRange(uiUnits=True)))
        self.assertEqual(plain.getDefault(), plain.getDefault(uiUnits=True))
        self.assertIsInstance(plain.getDefault(uiUnits=True), float)
        self.assertEqual(self.node.getPlug("scale").getDefault(), (1.0, 1.0, 1.0))
        self.assertEqual(self.node.getPlug("scale").getDefault(uiUnits=True), (1.0, 1.0, 1.0))
        cmds.currentUnit(angle="rad")
        rotate = self.node.getPlug("rotate").getDefault(uiUnits=True)
        self.assertEqual(rotate, (0.0, 0.0, 0.0))
        self.assertIsNone(self.node.getPlug("message").getDefault())
        self.assertIsNone(self.node.getPlug("message").getDefault(uiUnits=True))
        self.assertEqual(plain.getRange(soft=True), (None, None))
        self.assertEqual(plain.getRange(soft=True, uiUnits=True), (None, None))
        self.assertEqual(self.node.getPlug("rotateOrder").getDefault(uiUnits=True), 0)

    def test_ui_units_argument_errors(self):
        """uiUnitsはbool限定のキーワード引数。"""
        tx = self.node.getPlug("tx")
        for name, kwargs in (("getRange", {}), ("getRange", {"soft": True}), ("getDefault", {})):
            with self.subTest(getter=name, kwargs=kwargs):
                with self.assertRaises(TypeError):
                    getattr(tx, name)(uiUnits=1, **kwargs)
                with self.assertRaises(TypeError):
                    getattr(tx, name)(True, **kwargs)


class EnumNamesSpecTest(_ValueSpecCase):
    """getEnumNames()と、その current=True・value=・name=。"""

    def listed(self, attr):
        """cmds.attributeQuery(listEnum)の文字列を(名前, 値)の組へ展開する。"""
        result, value = [], 0
        for field in cmds.attributeQuery(attr, node=self.name, listEnum=True)[0].split(":"):
            if "=" in field:
                field, number = field.split("=")
                value = int(number)
            result.append((field, value))
            value += 1
        return result

    def test_enum_name_of_current_value_and_value(self):
        """current=Trueは現在値の名前、value=はその値の名前(name=の逆引き)。"""
        plug = self.add("kind", attributeType="enum", enumName="a=1:b=5:c")
        # 既定値 0 にはフィールドが無いので現在値の名前は ValueError(値を補正しない)。
        self.assertEqual(cmds.getAttr(plug.getName(full=True)), 0)
        with self.assertRaises(ValueError):
            plug.getEnumNames(current=True)
        cmds.setAttr(plug.getName(full=True), 1)
        self.assertEqual(plug.getEnumNames(current=True), "a")
        cmds.setAttr(plug.getName(full=True), 5)
        self.assertEqual(plug.getEnumNames(current=True), "b")
        self.assertEqual(plug.getEnumNames(current=True), cmds.getAttr(plug.getName(full=True), asString=True))
        # value=None は指定していない扱いで、すべてのフィールドを返す。
        self.assertEqual(plug.getEnumNames(value=None), plug.getEnumNames())
        for value, name in ((1, "a"), (5, "b"), (6, "c")):
            with self.subTest(value=value):
                self.assertEqual(plug.getEnumNames(value=value), name)
                self.assertEqual(plug.getEnumNames(name=name), value)
        rotate_order = self.node.getPlug("rotateOrder")
        self.assertEqual(rotate_order.getEnumNames(value=5), "zyx")
        self.assertEqual(rotate_order.getEnumNames(value=0), "xyz")

    def test_enum_names_value_errors(self):
        """欠番はValueError、bool・float・strはTypeError、enum以外はTypeError。"""
        plug = self.add("kind", attributeType="enum", enumName="a=1:b=5:c")
        for value in (0, 2, 3, 4, 7, -1):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    plug.getEnumNames(value=value)
        for value in (True, 1.0, "a"):
            with self.subTest(value=repr(value)):
                with self.assertRaises(TypeError):
                    plug.getEnumNames(value=value)
        cmds.setAttr(plug.getName(full=True), 3)
        with self.assertRaises(ValueError):
            plug.getEnumNames(current=True)
        tx = self.node.getPlug("tx")
        with self.assertRaises(TypeError):
            tx.getEnumNames(current=True)
        with self.assertRaises(TypeError):
            tx.getEnumNames(value=0)
        with self.assertRaises(TypeError):
            tx.getEnumNames()

    def test_enum_names_lists_fields_in_value_order(self):
        """getEnumNames()は(名前, 値)を値の昇順に返し、欠番は含まない。cmds.attributeQuery(listEnum)と一致。"""
        plug = self.add("kind", attributeType="enum", enumName="a=1:b=5:c")
        names = plug.getEnumNames()
        self.assertEqual(names, [("a", 1), ("b", 5), ("c", 6)])
        self.assertEqual(names, self.listed("kind"))
        self.assertIsInstance(names, list)
        self.assertIsNot(plug.getEnumNames(), names)
        rotate_order = self.node.getPlug("rotateOrder").getEnumNames()
        self.assertEqual([name for name, _ in rotate_order], ["xyz", "yzx", "zxy", "xzy", "yxz", "zyx"])
        self.assertEqual(rotate_order, self.listed("rotateOrder"))
        for name, value in rotate_order:
            self.assertEqual(self.node.getPlug("rotateOrder").getEnumNames(value=value), name)
        cmds.setAttr(plug.getName(full=True), 6)
        self.assertEqual(plug.getEnumNames(), names)

    def test_enum_names_follow_set_enum_names(self):
        """setEnumNamesの後は新しい一覧を返す。"""
        plug = self.add("kind", attributeType="enum", enumName="a:b")
        plug.setEnumNames(["x", "y", "z"])
        self.assertEqual(plug.getEnumNames(), [("x", 0), ("y", 1), ("z", 2)])
        self.assertEqual(plug.getEnumNames(value=2), "z")


class AliasMultiIndexSpecTest(_ValueSpecCase):
    """getAlias/getMulti/getIndex。"""

    def test_get_alias(self):
        """エイリアス名を返し、無ければNone。cmds.aliasAttrと一致。"""
        tx = self.node.getPlug("tx")
        self.assertIsNone(tx.getAlias())
        cmds.aliasAttr("moveX", self.name + ".translateX")
        self.assertEqual(tx.getAlias(), "moveX")
        self.assertEqual(cmds.aliasAttr(self.name + ".translateX", query=True), "moveX")
        values = self.add("vals", attributeType="double", multi=True)
        cmds.aliasAttr("second", self.name + ".vals[2]")
        self.assertEqual(values[2].getAlias(), "second")
        self.assertIsNone(values[0].getAlias())
        self.assertIsNone(values.getAlias())
        cmds.aliasAttr(self.name + ".translateX", remove=True)
        self.assertIsNone(tx.getAlias())
        tx.setAlias("viaMlib")
        self.assertEqual(tx.getAlias(), "viaMlib")

    def test_get_multi_and_index_on_elements(self):
        """要素はgetMulti()でマルチアトリビュート全体(MultiPlug)、getIndex()で論理番号。"""
        values = self.add("vals", attributeType="double", multi=True)
        element = values[7]
        array = element.getMulti()
        self.assertIsInstance(array, plugs.MultiPlug)
        self.assertEqual(array.getName(full=True), values.getName(full=True))
        self.assertEqual(element.getIndex(), 7)
        self.assertEqual(self.node.getPlug("vals[12]").getIndex(), 12)
        self.assertEqual(self.node.getPlug("worldMatrix")[0].getIndex(), 0)
        self.assertEqual(self.node.getPlug("worldMatrix")[0].getMulti().getName(full=True), self.name + ".worldMatrix")
        # 要素の子はgetMulti()がNone(子であって要素ではない)。
        cmds.addAttr(self.name, longName="pairs", attributeType="compound", numberOfChildren=2, multi=True)
        cmds.addAttr(self.name, longName="px", attributeType="double", parent="pairs")
        cmds.addAttr(self.name, longName="py", attributeType="double", parent="pairs")
        child = self.node.getPlug("pairs")[3].px
        self.assertIsNone(child.getMulti())
        with self.assertRaises(TypeError):
            child.getIndex()
        self.assertEqual(child.getParent().getIndex(), 3)
        self.assertEqual(child.getParent().getMulti().getName(full=True), self.name + ".pairs")
        # 参照を作っただけでは要素は作られない。
        self.assertIsNone(cmds.getAttr(self.name + ".vals", multiIndices=True))

    def test_get_multi_and_index_on_non_elements(self):
        """要素でないPlugはgetMulti()がNone、getIndex()はTypeError。削除済みはRuntimeError。"""
        values = self.add("vals", attributeType="double", multi=True)
        for plug in (self.node.getPlug("tx"), self.node.getPlug("t"), values):
            with self.subTest(plug=plug.getName()):
                self.assertIsNone(plug.getMulti())
                with self.assertRaises(TypeError):
                    plug.getIndex()
        element = values[1]
        cmds.deleteAttr(self.name, attribute="vals")
        with self.assertRaises(RuntimeError):
            element.getMulti()
        with self.assertRaises(RuntimeError):
            element.getIndex()


class LockSpecTest(_ValueSpecCase):
    """lock()/unlock()は無く、ロックはsetLocked/setFlagsで扱う。"""

    def lock(self, *attrs):
        """cmdsでロックして記録を消す。"""
        for attr in attrs:
            cmds.setAttr(self.name + "." + attr, lock=True)
        cmds.flushUndo()

    def test_set_locked_changes_only_the_plug_and_undo_once(self):
        """setLocked(False)は自身のロックだけを外す(上位の継承ロックは外さない)。1回のUndoで戻る。"""
        self.lock("tx")
        tx = self.node.getPlug("tx")
        self.assertIsNone(tx.setLocked(False))
        self.assertFalse(cmds.getAttr(self.name + ".tx", lock=True))
        cmds.undo()
        self.assertTrue(cmds.getAttr(self.name + ".tx", lock=True))
        self.assertUndoEmpty()
        # 親がロックされていると、子のロックを外しても親から継承したロックが残る(MPlugの判定)。
        self.lock("t")
        tx.setLocked(False)
        self.assertTrue(tx.isLocked())
        # 上位の解除は親を明示する(旧unlock()が行っていた処理)。
        self.assertIsNone(tx.getParent().setLocked(False))
        self.assertFalse(tx.isLocked())
        self.assertFalse(cmds.getAttr(self.name + ".t", lock=True))

    def test_children_and_fast(self):
        """setFlags(locked=False, children=True)は自身と子を外す(旧unlock(below=True)の代わり)。fastはUndoに記録しない。"""
        for fast in (False, True):
            with self.subTest(fast=fast):
                self.lock("t", "tx", "tz")
                self.node.getPlug("t").setFlags(locked=False, children=True, fast=fast)
                for attr in ("t", "tx", "ty", "tz"):
                    self.assertFalse(cmds.getAttr(self.name + "." + attr, lock=True))
                if fast:
                    self.assertUndoEmpty()
                else:
                    cmds.undo()
                    self.assertTrue(cmds.getAttr(self.name + ".t", lock=True))
                    self.assertTrue(cmds.getAttr(self.name + ".tz", lock=True))
                    self.assertUndoEmpty()
                for attr in ("tx", "ty", "tz", "t"):
                    cmds.setAttr(self.name + "." + attr, lock=False)

    def test_removed_methods(self):
        """lock・unlock・mute・unmuteはAttributeErrorで、案内にset系の名前を出す。"""
        tx = self.node.getPlug("tx")
        for name, hint in (("lock", "setLocked(True)"), ("unlock", "setLocked(False)"), ("mute", "setMuted(True)"), ("unmute", "setMuted(False)")):
            with self.subTest(name=name):
                self.assertFalse(hasattr(plugs.Plug, name))
                with self.assertRaises(AttributeError) as context:
                    getattr(tx, name)
                self.assertIn(hint + "を使います", str(context.exception))


class SpecialDataSpecTest(_ValueSpecCase):
    """meshの頂点(vrts)の読み取りと、cmdsでも値を表示できないデータ型。"""

    def mesh(self):
        transform = cmds.polyCube(name=self.namespace + ":cube", constructionHistory=False)[0]
        return cmds.listRelatives(transform, shapes=True, fullPath=True)[0]

    def test_mesh_vertex_values(self):
        """vrtsの要素とその子は、親の値(頂点の位置)を返す。controlPointsも頂点の位置。"""
        shape = self.mesh()
        self.assertEqual(mlib.getPlug(shape + ".vrts[3]").get(), cmds.getAttr(shape + ".vrts[3]")[0])
        self.assertEqual(mlib.getPlug(shape + ".vrts[3].vrty").get(), cmds.getAttr(shape + ".vrts[3]")[0][1])
        point = cmds.pointPosition(shape + ".vtx[3]", local=True)
        for value, target in zip(mlib.getPlug(shape + ".cp[3]").get(), point):
            self.assertAlmostEqual(value, target)

    def test_unreadable_data(self):
        """cmdsでも値を表示できないデータ型は、値があればNotImplementedError、値が無ければNone。"""
        shape = self.mesh()
        with self.assertRaises(NotImplementedError):
            mlib.getPlug(shape + ".outMesh").get()
        self.assertIsNone(self.add("emptyMesh", dataType="mesh").get())


if __name__ == "__main__":
    unittest.main()
