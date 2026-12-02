"""``mlib.nodes.shape`` のテスト。

- 入口(作成関数・objExists・Time・キーの追加/削除・Shapeの親変更・setPreferredAngle)の約束を固定する。
"""

import sys
import unittest

import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase


class _SpecCase(NamespaceCase):
    """このテストファイルの名前空間の先頭と、UI単位・選択の補助。"""

    PREFIX = "mlibSpecEntry_"

    def setUp(self):
        """UI単位・時刻を保存して名前空間を用意する。"""
        super().setUp()
        self.linear = cmds.currentUnit(query=True, linear=True)
        self.time = cmds.currentTime(query=True)
        self.range = (cmds.playbackOptions(query=True, minTime=True), cmds.playbackOptions(query=True, maxTime=True))

    def tearDown(self):
        """UI単位・時刻を戻す。"""
        cmds.currentUnit(linear=self.linear)
        cmds.playbackOptions(minTime=self.range[0], maxTime=self.range[1])
        cmds.currentTime(self.time)
        super().tearDown()

    def assert_one_undo(self, action):
        """actionを1回のUndoで戻せ、作ったノードが消えることを確かめる。"""
        before = set(cmds.ls(long=True))
        cmds.flushUndo()
        result = action()
        self.assertTrue(set(cmds.ls(long=True)) - before)
        cmds.undo()
        self.assertEqual(set(cmds.ls(long=True)), before)
        cmds.redo()
        return result


class ShapeSetParentTest(_SpecCase):
    """Shape.setParent・Transform.addShapeはローカルの形を保ってシェイプを移す。"""

    def test_normal_and_fast(self):
        """通常は1回のUndoで戻り、fastはUndoに記録しない。同名の子があればfastは拒否する。"""
        for fast in (False, True):
            with self.subTest(fast=fast):
                target = mlib.createNode("transform", name=self.name(f"target{fast:d}"), skipSelect=True)
                target.getPlug("tx").set(5)
                shape = mlib.createCircle(radius=1, name=self.name(f"circle{fast:d}"))
                old = shape.getParent()
                cmds.flushUndo()
                self.assertIsNone(shape.setParent(target, fast=fast))
                self.assertEqual(shape.getParent(), target)
                self.assertEqual(old.getShape(all=True), [])
                self.assertTrue(old.isValid())
                if fast:
                    self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
                else:
                    cmds.undo()
                    self.assertEqual(shape.getParent(), old)
        target = mlib.createNode("transform", name=self.name("dup"), skipSelect=True)
        first = mlib.createLocator(name=self.name("loc"))
        target.addShape(first)
        self.assertEqual(target.getShape(all=True), [first])
        other = mlib.createNode("transform", name=self.name("other"), skipSelect=True)
        twin = mlib.createNode("locator", name=first.getName(short=True), parent=other, skipSelect=True)
        with self.assertRaises(NotImplementedError):
            twin.setParent(target, fast=True)
        with self.assertRaises(TypeError):
            target.addShape(other)

    def test_fast_set_parent_to_locked_transform(self):
        """fastでも、ロックされたTransformへはRuntimeErrorで移さない(OpenMayaは移せてしまうため先に確かめる)。"""
        target = cmds.createNode("transform", name=self.name("lockedTarget"))
        shape = mlib.createLocator(name=self.name("lockedLoc"))
        old = shape.getParent()
        cmds.lockNode(target, lock=True)
        try:
            with self.assertRaises(RuntimeError):
                shape.setParent(target, fast=True)
            self.assertEqual(shape.getParent(), old)
            self.assertIsNone(cmds.listRelatives(target, shapes=True))
        finally:
            cmds.lockNode(target, lock=False)


class ShapeScaleGeometrySurfaceCheckTest(_SpecCase):
    """NURBSサーフェスのscaleGeometryは、check=Trueのときだけ点のロックを書く前に確かめる。"""

    def make_surface(self, name):
        """履歴なしのNURBS平面を作り、シェイプと(U, V)のCVの数を返す。"""
        transform = cmds.nurbsPlane(name=self.name(name), constructionHistory=False, patchesU=2, patchesV=3)[0]
        shape = mlib.getNode(transform).getShape()
        count_v = len(cmds.ls(f"{shape.getName(full=True)}.cv[0][*]", flatten=True))
        return shape, count_v

    def position(self, shape, u, v):
        """CVのオブジェクト空間の位置を返す。"""
        return cmds.xform(f"{shape.getName(full=True)}.cv[{u}][{v}]", query=True, translation=True, objectSpace=True)

    def assert_scaled(self, actual, origin):
        """原点を中心に2倍した位置になっていることを確かめる。"""
        for value, expected in zip(actual, origin):
            self.assertAlmostEqual(value, expected * 2.0, places=6)

    def test_check_refuses_locked_point(self):
        """check=Trueで対象のCVがロックされていればRuntimeErrorで何も書かず、別のCVなら書く。"""
        shape, count_v = self.make_surface("lockedPoint")
        cmds.setAttr(f"{shape.getName(full=True)}.controlPoints[{1 * count_v + 2}]", lock=True)
        before = self.position(shape, 1, 2)
        with self.assertRaises(RuntimeError):
            shape.scaleGeometry(2.0, indices=[(0, 0), (1, 2)], check=True)
        self.assertEqual(self.position(shape, 1, 2), before)
        origin = self.position(shape, 0, 0)
        shape.scaleGeometry(2.0, indices=[(0, 0)], check=True)
        self.assert_scaled(self.position(shape, 0, 0), origin)

    def test_check_refuses_locked_array(self):
        """controlPoints全体のロックも、check=TrueならRuntimeErrorで何も書かない。"""
        shape, _count_v = self.make_surface("lockedArray")
        cmds.setAttr(f"{shape.getName(full=True)}.controlPoints", lock=True)
        before = self.position(shape, 0, 0)
        with self.assertRaises(RuntimeError):
            shape.scaleGeometry(2.0, check=True)
        self.assertEqual(self.position(shape, 0, 0), before)

    def test_without_check_does_not_look_at_locks(self):
        """check=Falseならロックを確かめず、例外にしない(cmds.xformがロックした点を飛ばす)。"""
        shape, count_v = self.make_surface("noCheck")
        cmds.setAttr(f"{shape.getName(full=True)}.controlPoints[{1 * count_v + 2}]", lock=True)
        origin = self.position(shape, 0, 0)
        shape.scaleGeometry(2.0, indices=[(0, 0), (1, 2)])
        self.assert_scaled(self.position(shape, 0, 0), origin)

    def test_transform_passes_check(self):
        """Transform.scaleGeometryのcheck=Trueも、サーフェスのロックしたCVをRuntimeErrorにする。"""
        shape, _count_v = self.make_surface("viaTransform")
        cmds.setAttr(f"{shape.getName(full=True)}.controlPoints", lock=True)
        with self.assertRaises(RuntimeError):
            shape.getParent().scaleGeometry(2.0, check=True)


if __name__ == "__main__":
    result = unittest.main(exit=False, verbosity=2).result
    sys.exit(0 if result.wasSuccessful() else 1)
