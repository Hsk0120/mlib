"""Transform の空間・回転・シアー・親子付けの共通化(担当 2B)の約束を固定する。

対象: ``getRotate(order=)`` の二段規則、``getShear/setShear``、``resetAttrs`` の戻り値、
``setParent(relative=)``、``mfn()`` と派生クラスの override、廃止した入口が無いこと。
期待値は cmds と om2 で独立に求める。

あわせて次も確かめる。

- Transform・Joint・ミラー軸・エラー文の約束を固定する。
"""

import inspect
import math
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.maths import EulerRotate, Matrix, Shear, Translate
from mlib.maths.eulerRotate import ORDER_NAMES
from mlib.nodes import Camera, Mesh, Node, NurbsCurve, Transform
from mlib.plugs import Plug

TOLERANCE = 1e-9

#: Transform から取り除いた入口。別名も残さない。


REMOVED_NAMES = ("transformFn", "reset", "resetPivot", "freeze", "getEuler", "getJointOrientQuaternion", "getShearing", "setShearing")


class _SpecCase(NamespaceCase):
    """このテストファイルの名前空間の先頭と、共通基底からの差分。"""

    PREFIX = "mlibSpecXformSpace_"


def _world_quaternion(name):
    """cmds の worldMatrix から om2 で回転クォータニオンを独立に求める。"""
    matrix = om2.MMatrix(cmds.getAttr(name + ".worldMatrix[0]"))
    return om2.MTransformationMatrix(matrix).rotation(asQuaternion=True)


class RemovedApiTest(unittest.TestCase):
    """廃止した名前が残っていないこと。"""

    def test_removed_names_are_absent(self):
        """廃止した名前(transformFn・reset・freezeなど)はTransformに無い。"""
        for name in REMOVED_NAMES:
            with self.subTest(name=name):
                self.assertFalse(hasattr(Transform, name))

    def test_renamed_names_are_present(self):
        """置き換え先のmfn・resetAttrs・getShear・setShear・getRotate・setParentがTransformにあって呼び出せる。"""
        for name in ("mfn", "resetAttrs", "getShear", "setShear", "getRotate", "setParent"):
            with self.subTest(name=name):
                self.assertTrue(callable(getattr(Transform, name)))

    def test_setparent_signature_has_no_short_relative(self):
        """setParentの引数はrelativeを持ち、短縮名のrは無く、fastはキーワード専用。"""
        parameters = inspect.signature(Transform.setParent).parameters
        self.assertIn("relative", parameters)
        self.assertNotIn("r", parameters)
        self.assertEqual(parameters["fast"].kind, inspect.Parameter.KEYWORD_ONLY)


class MfnTest(_SpecCase):
    """mfn() はそのノードで最も具体的な om2 function set を毎回新規に返す。"""

    def test_transform_mfn(self):
        """transformのmfnはそのノードを指すMFnTransformを、呼ぶたびに新しく返す。"""
        name = self.make()
        node = Node(name)
        fn = node.mfn()
        self.assertIsInstance(fn, om2.MFnTransform)
        self.assertEqual(fn.fullPathName(), cmds.ls(name, long=True)[0])
        self.assertIsNot(fn, node.mfn())

    def test_shape_overrides(self):
        """Mesh・NurbsCurve・Cameraのmfnは、それぞれMFnMesh・MFnNurbsCurve・MFnCameraを返す。"""
        mesh = cmds.listRelatives(cmds.polyCube(name=self.name("cube#"), constructionHistory=False)[0], shapes=True, fullPath=True)[0]
        curve = cmds.listRelatives(cmds.curve(name=self.name("curve#"), degree=1, point=[(0, 0, 0), (1, 0, 0)]), shapes=True, fullPath=True)[0]
        camera = cmds.listRelatives(cmds.camera(name=self.name("camera#"))[0], shapes=True, fullPath=True)[0]
        cases = ((mesh, Mesh, om2.MFnMesh), (curve, NurbsCurve, om2.MFnNurbsCurve), (camera, Camera, om2.MFnCamera))
        for name, wrapper, fn_class in cases:
            with self.subTest(wrapper=wrapper.__name__):
                node = Node(name)
                self.assertIsInstance(node, wrapper)
                fn = node.mfn()
                self.assertIs(type(fn), fn_class)
                self.assertEqual(fn.fullPathName(), name)


class GetRotateOrderTest(_SpecCase):
    """getRotate(order=) の二段規則。"""

    def test_default_matches_channels_and_cmds(self):
        """orderを省いたgetRotateは、ノードのrotateOrderを持つEulerRotateで、rotateのチャンネルの値(ラジアン)と一致する。"""
        for rotate_order in range(6):
            with self.subTest(rotateOrder=rotate_order):
                node = self._rotated(rotate_order)
                rotate = node.getRotate()
                expected = [math.radians(v) for v in cmds.getAttr(str(node) + ".rotate")[0]]
                self.assertIsInstance(rotate, EulerRotate)
                self.assertEqual(rotate.order, rotate_order)
                self.assertSequenceAlmostEqual(rotate, expected)

    def test_order_equal_to_node_order_matches_default(self):
        """getRotateのorderにノードのrotateOrderと同じ番号・名前を渡すと、省いたときと同じ値になる。"""
        for rotate_order in range(6):
            with self.subTest(rotateOrder=rotate_order):
                node = self._rotated(rotate_order)
                for ws in (False, True):
                    default = node.getRotate(worldSpace=ws)
                    by_int = node.getRotate(worldSpace=ws, order=rotate_order)
                    by_name = node.getRotate(worldSpace=ws, order=ORDER_NAMES[rotate_order])
                    self.assertSequenceAlmostEqual(by_int, default)
                    self.assertSequenceAlmostEqual(by_name, default)
                    self.assertEqual(by_int.order, rotate_order)
                    self.assertEqual(by_name.order, rotate_order)

    def test_other_order_is_plain_decomposition(self):
        """getRotateのorderがノードのrotateOrderと違うときは、マトリクスの回転をその順序へ分解した値を返す。"""
        node = self._rotated(3)
        for ws in (False, True):
            if ws:
                quaternion = _world_quaternion(str(node))
            else:
                quaternion = om2.MTransformationMatrix(om2.MMatrix(cmds.getAttr(str(node) + ".matrix"))).rotation(asQuaternion=True)
            for order in (0, 1, 2, 4, 5):
                with self.subTest(ws=ws, order=order):
                    rotate = node.getRotate(worldSpace=ws, order=order)
                    expected = quaternion.asEulerRotation().reorder(order)
                    self.assertEqual(rotate.order, order)
                    self.assertSequenceAlmostEqual(rotate, (expected.x, expected.y, expected.z))

    def test_order_zero_equals_former_geteuler(self):
        """order=0(xyz)は旧 getEuler(quaternion.asEulerRotation())と同じ値。"""
        node = self._rotated(5)
        for ws in (False, True):
            with self.subTest(ws=ws):
                attribute = ".worldMatrix[0]" if ws else ".matrix"
                matrix = om2.MMatrix(cmds.getAttr(str(node) + attribute))
                expected = om2.MTransformationMatrix(matrix).rotation(asQuaternion=True).asEulerRotation()
                rotate = node.getRotate(worldSpace=ws, order=0)
                self.assertEqual(rotate.order, 0)
                self.assertSequenceAlmostEqual(rotate, (expected.x, expected.y, expected.z))
                self.assertSequenceAlmostEqual(node.getRotate(worldSpace=ws, order="XYZ"), rotate)

    def test_roundtrip_with_setrotate_keeps_channels(self):
        """getRotateの戻り値をそのままsetRotateへ渡しても、rotateのチャンネルの値は変わらない。"""
        node = self._rotated(4)
        before = cmds.getAttr(str(node) + ".rotate")[0]
        node.setRotate(node.getRotate())
        self.assertSequenceAlmostEqual(cmds.getAttr(str(node) + ".rotate")[0], before, places=6)

    def test_invalid_order_and_flags(self):
        """getRotateは範囲外の番号・知らない名前・bool・小数のorderでValueError、worldSpaceがbool以外ならTypeError。"""
        node = self._rotated(0)
        for order in (6, -1, "abc", True, 1.5):
            with self.subTest(order=order):
                with self.assertRaises(ValueError):
                    node.getRotate(order=order)
        with self.assertRaises(TypeError):
            node.getRotate("yes")

    def test_zero_scale_axis_raises_for_both_rules(self):
        """スケールが0の軸を持つノードのgetRotateは、orderの指定によらずValueError。"""
        node = self._rotated(0)
        cmds.setAttr(str(node) + ".scaleY", 0.0)
        for order in (None, 0, 3):
            with self.subTest(order=order):
                with self.assertRaises(ValueError):
                    node.getRotate(order=order)

    def _rotated(self, rotate_order, rotate=(35.0, -70.0, 120.0), parent_rotate=(10.0, 20.0, 30.0)):
        parent = self.make(text="parent#")
        cmds.setAttr(parent + ".rotate", *parent_rotate)
        name = self.make(text="child#", parent=parent)
        cmds.setAttr(name + ".rotateOrder", rotate_order)
        cmds.setAttr(name + ".rotate", *rotate)
        return Node(name)


class ShearTest(_SpecCase):
    """getShear/setShear は Maya のアトリビュート名に揃えた入口。"""

    def test_getshear_local_matches_cmds(self):
        """getShearはShearを返し、ローカルの値はshearアトリビュートのgetAttrと一致する。"""
        name = self.make()
        cmds.setAttr(name + ".shear", 0.25, -0.5, 0.75)
        shear = Node(name).getShear()
        self.assertIsInstance(shear, Shear)
        self.assertSequenceAlmostEqual(shear, cmds.getAttr(name + ".shear")[0])
        self.assertSequenceAlmostEqual(Node(name).getShear(worldSpace=False), shear)

    def test_getshear_world_matches_om2(self):
        """getShear(worldSpace=True)は、worldMatrixをMTransformationMatrixで分解したシアーと一致する。"""
        parent = self.make(text="parent#")
        cmds.setAttr(parent + ".shear", 0.1, 0.2, 0.3)
        cmds.setAttr(parent + ".rotate", 10.0, 20.0, 30.0)
        name = self.make(text="child#", parent=parent)
        cmds.setAttr(name + ".shear", 0.25, -0.5, 0.75)
        matrix = om2.MMatrix(cmds.getAttr(name + ".worldMatrix[0]"))
        expected = om2.MTransformationMatrix(matrix).shear(om2.MSpace.kTransform)
        self.assertSequenceAlmostEqual(Node(name).getShear(worldSpace=True), expected)

    def test_setshear_undo_fast_get(self):
        """setShearは値を返さず1回のUndoで戻り、fast=TrueはUndoに残らず、get=Trueは書き込まずに値だけを返す。"""
        name = self.make()
        node = Node(name)
        values = (0.25, -0.5, 0.75)

        def unchanged():
            self.assertSequenceAlmostEqual(cmds.getAttr(name + ".shear")[0], (0.0, 0.0, 0.0))

        def changed():
            self.assertSequenceAlmostEqual(cmds.getAttr(name + ".shear")[0], values)

        self.flushUndo()
        self.assertIsNone(node.setShear(values))
        self.assertUndoesInOneStep(unchanged, changed)

        self.flushUndo()
        self.assertIsNone(node.setShear(values, fast=True))
        changed()
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
        cmds.setAttr(name + ".shear", 0.0, 0.0, 0.0)

        preview = node.setShear(values, get=True)
        self.assertSequenceAlmostEqual(preview, values)
        unchanged()

    def test_setshear_world_writes_only_shear(self):
        """setShear(worldSpace=True)はワールドのシアーを指定の値にし、rotate・scaleのチャンネルを変えない。"""
        parent = self.make(text="parent#")
        cmds.setAttr(parent + ".rotate", 10.0, 20.0, 30.0)
        cmds.setAttr(parent + ".scale", 2.0, 1.0, 1.0)
        name = self.make(text="child#", parent=parent)
        cmds.setAttr(name + ".rotate", -15.0, 25.0, 5.0)
        before = (cmds.getAttr(name + ".rotate")[0], cmds.getAttr(name + ".scale")[0])
        node = Node(name)
        node.setShear((0.2, 0.1, -0.3), worldSpace=True)
        self.assertSequenceAlmostEqual(node.getShear(worldSpace=True), (0.2, 0.1, -0.3), places=6)
        self.assertSequenceAlmostEqual(cmds.getAttr(name + ".rotate")[0], before[0])
        self.assertSequenceAlmostEqual(cmds.getAttr(name + ".scale")[0], before[1])

    def test_setshear_invalid_inputs(self):
        """setShearはfastがbool以外・worldSpaceの二重指定でTypeError、ロックがあればRuntimeError、safe=Trueなら書ける軸だけ書く。"""
        node = Node(self.make())
        with self.assertRaises(TypeError):
            node.setShear((0.1, 0.2, 0.3), fast="yes")
        with self.assertRaises(TypeError):
            node.setShear((0.1, 0.2, 0.3), True, worldSpace=True)
        cmds.setAttr(str(node) + ".shearXY", lock=True)
        with self.assertRaises(RuntimeError):
            node.setShear((0.1, 0.2, 0.3))
        node.setShear((0.1, 0.2, 0.3), safe=True)
        self.assertSequenceAlmostEqual(cmds.getAttr(str(node) + ".shear")[0], (0.0, 0.2, 0.3))


class ResetAttrsTest(_SpecCase):
    """Transform.resetAttrs の既定は Node と同じくキー設定可能な全アトリビュートを戻す。"""

    #: 既定で戻すtransformのアトリビュート(キー設定可能な数値。shearはキー設定不可のため含まない)。
    KEYABLE = ("visibility", "translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ", "scaleX", "scaleY", "scaleZ")

    def test_default_resets_keyable_attributes(self):
        """引数なしのresetAttrsはキー設定可能なアトリビュートだけを戻して(shearは残る)Plugsで返し、1回のUndoで戻る。"""
        name = self._dirty()
        node = Node(name)
        self.flushUndo()
        plugs = node.resetAttrs()
        self.assertIsInstance(plugs, mlib.Plugs)
        self.assertTrue(all(isinstance(plug, Plug) for plug in plugs))
        self.assertEqual([plug.getAttributeName() for plug in plugs], list(self.KEYABLE))
        self.assertValues(name, [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.1, 0.2, 0.3)])
        self.assertTrue(cmds.getAttr(name + ".visibility"))
        self.assertUndoesInOneStep(
            lambda: self.assertValues(name, [(1.0, 2.0, 3.0), (10.0, 20.0, 30.0), (2.0, 3.0, 4.0), (0.1, 0.2, 0.3)]),
            lambda: self.assertValues(name, [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.1, 0.2, 0.3)]),
        )

    def test_plugs_mixed_with_names(self):
        """resetAttrsはPlugと名前を混ぜた並びを受け付け、ほかのノードのPlugを渡すとValueError。"""
        name = self._dirty()
        node = Node(name)
        plugs = node.resetAttrs([node.getPlug("tx"), "scale", node.shear])
        self.assertEqual([plug.getAttributeName() for plug in plugs], ["translateX", "scale", "shear"])
        self.assertValues(name, [(0.0, 2.0, 3.0), (10.0, 20.0, 30.0), (1.0, 1.0, 1.0), (0.0, 0.0, 0.0)])
        other = Node(self.make())
        with self.assertRaisesRegex(ValueError, "のものではありません"):
            node.resetAttrs([other.getPlug("tx")])

    def test_explicit_attributes(self):
        """resetAttrsのattributesはtuple・list・名前1つで指定でき、指定したアトリビュートだけを戻す。"""
        name = self._dirty()
        node = Node(name)
        for flags in ({"attributes": ("tx", "scale")}, {"attributes": ["tx", "scale"]}):
            with self.subTest(flags=flags):
                cmds.setAttr(name + ".translateX", 1.0)
                cmds.setAttr(name + ".scale", 2.0, 3.0, 4.0)
                plugs = node.resetAttrs(**flags)
                self.assertEqual([plug.getAttributeName() for plug in plugs], ["translateX", "scale"])
                self.assertEqual(cmds.getAttr(name + ".translate")[0], (0.0, 2.0, 3.0))
                self.assertEqual(cmds.getAttr(name + ".scale")[0], (1.0, 1.0, 1.0))
                self.assertSequenceAlmostEqual(cmds.getAttr(name + ".rotate")[0], (10.0, 20.0, 30.0))
        self.assertEqual([plug.getAttributeName() for plug in node.resetAttrs("rotate")], ["rotate"])
        self.assertSequenceAlmostEqual(cmds.getAttr(name + ".rotate")[0], (0.0, 0.0, 0.0))

    def test_fast_has_no_undo(self):
        """resetAttrs(fast=True)は通常と同じ値へ戻し、Undoに残らない。"""
        name = self._dirty()
        self.flushUndo()
        plugs = Node(name).resetAttrs(fast=True)
        self.assertEqual(len(plugs), len(self.KEYABLE))
        self.assertValues(name, [(0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.1, 0.2, 0.3)])
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))

    def test_invalid_inputs(self):
        """resetAttrsはfastがbool以外・名前でもPlugでもない要素でTypeError、無い名前でAttributeError、ロックがあればRuntimeError。"""
        node = Node(self._dirty())
        with self.assertRaises(TypeError):
            node.resetAttrs(fast=1)
        with self.assertRaises(TypeError):
            node.resetAttrs([1, 2])
        with self.assertRaises(AttributeError):
            node.resetAttrs("noSuchAttribute")
        cmds.setAttr(str(node) + ".translateX", lock=True)
        with self.assertRaises(RuntimeError):
            node.resetAttrs("translate")

    def _dirty(self):
        name = self.make()
        cmds.setAttr(name + ".translate", 1.0, 2.0, 3.0)
        cmds.setAttr(name + ".rotate", 10.0, 20.0, 30.0)
        cmds.setAttr(name + ".scale", 2.0, 3.0, 4.0)
        cmds.setAttr(name + ".shear", 0.1, 0.2, 0.3)
        cmds.setAttr(name + ".visibility", False)
        return name

    def _values(self, name):
        return [cmds.getAttr(name + "." + attr)[0] for attr in ("translate", "rotate", "scale", "shear")]

    def assertValues(self, name, expected):
        for actual, wanted in zip(self._values(name), expected):
            self.assertSequenceAlmostEqual(actual, wanted)


class SetParentTest(_SpecCase):
    """setParent の relative と Undo。"""

    def test_relative_keeps_local_values(self):
        """setParent(relative=True)は値を返さず、ローカルのtranslateを変えずに親を付ける。"""
        for flags in ({"relative": True},):
            with self.subTest(flags=flags):
                parent, child = self._pair()
                node = Node(child)
                self.assertIsNone(node.setParent(parent, **flags))
                self.assertEqual(cmds.listRelatives(str(node), parent=True, fullPath=True)[0], cmds.ls(parent, long=True)[0])
                self.assertSequenceAlmostEqual(cmds.getAttr(str(node) + ".translate")[0], (1.0, 2.0, 3.0))

    def test_default_keeps_world_matrix(self):
        """既定のsetParentはworldMatrixを保ってローカルの値を変え、1回のUndoで親なしへ戻る。"""
        parent, child = self._pair()
        world = cmds.getAttr(child + ".worldMatrix[0]")
        node = Node(child)
        self.flushUndo()
        node.setParent(parent)
        self.assertSequenceAlmostEqual(cmds.getAttr(str(node) + ".worldMatrix[0]"), world, places=6)
        self.assertNotEqual(tuple(round(v, 6) for v in cmds.getAttr(str(node) + ".translate")[0]), (1.0, 2.0, 3.0))
        self.assertFalse(cmds.undoInfo(query=True, undoQueueEmpty=True))
        cmds.undo()
        self.assertIsNone(cmds.listRelatives(str(node), parent=True))
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))

    def test_world_and_noop(self):
        """setParent(None)はワールド直下へ出し、すでにワールド直下なら何もせずUndoにも残らない。"""
        parent, child = self._pair()
        node = Node(child)
        node.setParent(parent, relative=True)
        node.setParent(None, relative=True)
        self.assertIsNone(cmds.listRelatives(str(node), parent=True))
        self.assertSequenceAlmostEqual(cmds.getAttr(str(node) + ".translate")[0], (1.0, 2.0, 3.0))
        self.flushUndo()
        node.setParent(None)
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))

    def test_fast_relative_matches_cmds(self):
        """setParent(relative=True, fast=True)はUndoに残らず、cmds.parent(relative=True)と同じローカルのマトリクスになる。"""
        parent, child = self._pair()
        reference_child = self.make(text="reference#")
        cmds.setAttr(reference_child + ".translate", 1.0, 2.0, 3.0)
        cmds.parent(reference_child, parent, relative=True)
        node = Node(child)
        self.flushUndo()
        node.setParent(parent, relative=True, fast=True)
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
        self.assertSequenceAlmostEqual(cmds.getAttr(str(node) + ".matrix"), cmds.getAttr(reference_child + ".matrix"))

    def test_invalid_inputs(self):
        """setParentはrelativeを位置で渡す・fastがbool以外でTypeError、自身の子を親にするとRuntimeError。"""
        parent, child = self._pair()
        node = Node(child)
        with self.assertRaises(TypeError):
            node.setParent(parent, True)
        with self.assertRaises(TypeError):
            node.setParent(parent, fast="yes")
        node.setParent(parent, relative=True)
        with self.assertRaises(RuntimeError):
            Node(parent).setParent(node)

    def _pair(self):
        parent = self.make(text="parent#")
        cmds.setAttr(parent + ".translate", 5.0, 0.0, 0.0)
        cmds.setAttr(parent + ".rotate", 0.0, 90.0, 0.0)
        child = self.make(text="child#")
        cmds.setAttr(child + ".translate", 1.0, 2.0, 3.0)
        return parent, child


class ConstraintSupportTest(_SpecCase):
    """addConstraint の対応型は Constraint 派生の登録型から求め、抽象型 constraint は除く。"""

    def test_supported_and_unsupported_types(self):
        """addConstraintのtypeが抽象型のconstraint・知らない名前・コンストレイントでない型ならValueError、parentならparentConstraintを作る。"""
        source = self.make(text="source#")
        target = Node(self.make(text="target#"))
        for type_name in ("constraint", "bogus", "transform"):
            with self.subTest(type=type_name):
                with self.assertRaises(ValueError):
                    target.addConstraint(source, type=type_name)
        created = target.addConstraint(source, type="parent")
        self.assertEqual(cmds.nodeType(str(created)), "parentConstraint")


class ReplacementTest(_SpecCase):
    """廃止した入口の代替が同じ結果を返す。"""

    def test_offset_parent_matrix_via_plug(self):
        """offsetParentMatrixはgetPlugのset・getでMatrixとして読み書きでき、cmds.getAttrの値と一致する。"""
        node = Node(self.make())
        value = Matrix(om2.MTransformationMatrix().setTranslation(om2.MVector(1.0, 2.0, 3.0), om2.MSpace.kTransform).asMatrix())
        node.getPlug("offsetParentMatrix").set(value)
        self.assertTrue(om2.MMatrix(cmds.getAttr(str(node) + ".offsetParentMatrix")).isEquivalent(value))
        self.assertTrue(node.getPlug("offsetParentMatrix").get().isEquivalent(value))

    def test_reset_pivot_via_setpivot(self):
        """setPivot((0, 0, 0), worldSpace=True, kind="both")はrotatePivot・scalePivotをワールドの原点へ移し、worldMatrixを変えない。"""
        name = self.make()
        cmds.setAttr(name + ".translate", 1.0, 2.0, 3.0)
        cmds.setAttr(name + ".rotatePivot", 0.5, 0.5, 0.5)
        cmds.setAttr(name + ".scalePivot", 0.5, 0.5, 0.5)
        world = cmds.getAttr(name + ".worldMatrix[0]")
        node = Node(name)
        node.setPivot((0.0, 0.0, 0.0), worldSpace=True, kind="both")
        self.assertSequenceAlmostEqual(cmds.xform(name, query=True, worldSpace=True, rotatePivot=True), (0.0, 0.0, 0.0))
        self.assertSequenceAlmostEqual(cmds.xform(name, query=True, worldSpace=True, scalePivot=True), (0.0, 0.0, 0.0))
        self.assertSequenceAlmostEqual(cmds.getAttr(name + ".worldMatrix[0]"), world)

    def test_joint_orient_quaternion_via_getquaternion(self):
        """ジョイントのgetQuaternion(rotate=False)は、jointOrientだけのクォータニオンを返す。"""
        joint = cmds.createNode("joint", name=self.name("joint#"), skipSelect=True)
        cmds.setAttr(joint + ".jointOrient", 10.0, 20.0, 30.0)
        cmds.setAttr(joint + ".rotate", 40.0, 50.0, 60.0)
        quaternion = Node(joint).getQuaternion(rotate=False)
        expected = om2.MEulerRotation(*(math.radians(v) for v in (10.0, 20.0, 30.0))).asQuaternion()
        self.assertSequenceAlmostEqual(quaternion, (expected.x, expected.y, expected.z, expected.w))


_EQUIVALENT_AXES = (("x", "YZ", "zy", "X", 0), ("y", "XZ", "ZX", "zx", 1), ("z", "XY", "YX", "xy", 2))


class _SpecCaseTranslationMirrorErrors(NamespaceCase):
    """このテストファイルの名前空間の先頭と、共通基底からの差分。"""

    PREFIX = "mlibSpecTransMirErr_"
    CLEAR_SELECTION = True


class TranslationTest(_SpecCaseTranslationMirrorErrors):
    """getTranslation/setTranslation の基準位置と、旧名を残さないこと。"""

    def setUp(self):
        super().setUp()
        self.parent_name = self.make("transform", "parent")
        cmds.setAttr(self.parent_name + ".translate", 10, 0, 0)
        self.name_ = self.make("transform", "node", parent=self.parent_name)
        cmds.setAttr(self.name_ + ".translate", 1, 2, 3)
        cmds.setAttr(self.name_ + ".rotatePivot", 0, 1, 0)
        self.node = Node(self.name_)

    def test_default_is_rotate_pivot_not_translate_channel(self):
        """既定 at=2 は回転ピボットの位置で、translate チャンネルの値は t.get()。"""
        pivot = cmds.xform(self.name_, query=True, worldSpace=True, rotatePivot=True)
        self.assertSequenceAlmostEqual(self.node.getTranslation(worldSpace=True), pivot)
        self.assertSequenceAlmostEqual(self.node.getTranslation(), (1, 3, 3))
        self.assertSequenceAlmostEqual(self.node.t.get(), (1, 2, 3))
        self.assertSequenceAlmostEqual(self.node.getTranslation(at=1), (1, 2, 3))
        self.assertIsInstance(self.node.getTranslation(), Translate)
        self.assertSequenceAlmostEqual(self.node.getTranslation(worldSpace=True, at=4), (11, 2, 3))

    def test_set_translation_moves_rotate_pivot_with_one_undo(self):
        """setTranslation は回転ピボットを指定位置へ合わせ、Undo 1回で戻る。fast は Undo に残さない。"""
        self.assertEqual(self.node.setTranslation((20, 5, 0), worldSpace=True, get=True), [10.0, 4.0, 0.0])
        self.assertSequenceAlmostEqual(cmds.getAttr(self.name_ + ".translate")[0], (1, 2, 3))
        cmds.flushUndo()
        self.assertIsNone(self.node.setTranslation((20, 5, 0), worldSpace=True))
        self.assertSequenceAlmostEqual(cmds.xform(self.name_, query=True, worldSpace=True, rotatePivot=True), (20, 5, 0))
        cmds.undo()
        self.assertSequenceAlmostEqual(cmds.getAttr(self.name_ + ".translate")[0], (1, 2, 3))
        cmds.flushUndo()
        self.assertIsNone(self.node.setTranslation((4, 5, 6), at=1, fast=True))
        self.assertSequenceAlmostEqual(cmds.getAttr(self.name_ + ".translate")[0], (4, 5, 6))
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))

    def test_former_names_are_removed_with_hint(self):
        """旧名 getTranslate/setTranslate は無く、AttributeError が新しい名前を案内する。"""
        for old, new in (("getTranslate", "getTranslation"), ("setTranslate", "setTranslation")):
            with self.subTest(old=old):
                self.assertFalse(hasattr(Transform, old))
                with self.assertRaisesRegex(AttributeError, new):
                    getattr(self.node, old)

    def test_spread_components_and_space_keyword_are_guided(self):
        """成分を分けた呼出しと space= は、新しい名前で案内する TypeError。"""
        with self.assertRaisesRegex(TypeError, r"setTranslation\(\(x, y, z\)\)"):
            self.node.setTranslation(1, 2, 3)
        with self.assertRaisesRegex(TypeError, "worldSpace=True"):
            self.node.getTranslation(space="world")


if __name__ == "__main__":
    unittest.main(verbosity=2)
