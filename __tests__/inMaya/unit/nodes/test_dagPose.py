"""DagPoseの作成・取得・復元とUndoを実Mayaで検証する。

あわせて次も確かめる。

- Reference・Container・DagPose・マテリアル系・Constraint・AnimCurve の参照の少ないAPIの約束を固定する(担当C)。
"""

import os
import shutil
import sys
import tempfile
import unittest
import uuid

import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.nodes import DagPose, Node


class DagPoseTest(unittest.TestCase):
    def setUp(self):
        self.ns = "mlibPose_" + uuid.uuid4().hex
        cmds.namespace(add=self.ns)
        self.root = cmds.createNode("joint", name=self.ns + ":root")
        self.child = cmds.createNode("joint", name=self.ns + ":child", parent=self.root)
        cmds.setAttr(self.root + ".tx", 10)
        cmds.setAttr(self.child + ".tx", 3)

    def tearDown(self):
        cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)

    def pose(self, **kwargs):
        return mlib.createDagPose(self.root, name=self.ns + ":pose", **kwargs)

    @staticmethod
    def at_pose(pose):
        return not cmds.dagPose(pose.getName(full=True), query=True, atPose=True)

    @staticmethod
    def members(pose):
        return set(cmds.ls(cmds.dagPose(pose.getName(full=True), query=True, members=True) or [], long=True))

    def test_discovery(self):
        """createDagPoseで作ったポーズはgetNodeでDagPoseとして取得でき、bindPoseはオフで、子を含む2つのメンバーを持つ。"""
        pose = self.pose()
        self.assertIsInstance(mlib.getNode(pose.getName(full=True)), mlib.DagPose)
        self.assertFalse(cmds.getAttr(pose.getName(full=True) + ".bindPose"))
        self.assertEqual(len(self.members(pose)), 2)

    def test_restore_undo_redo(self):
        """restoreは値を返さず保存した姿勢へ戻し、UndoとRedoができ、worldSpace=Trueでも戻せる。"""
        pose = self.pose()
        cmds.setAttr(self.child + ".ty", 4)
        self.assertIsNone(pose.restore())
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 0)
        cmds.undo()
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 4)
        cmds.redo()
        self.assertTrue(self.at_pose(pose))
        cmds.setAttr(self.root + ".tx", 20)
        pose.restore(worldSpace=True)
        self.assertAlmostEqual(cmds.getAttr(self.root + ".tx"), 10)

    def test_bind_pose_from_skin_cluster(self):
        """DagPose.fromSkinClusterはskinClusterのバインドポーズを返し、接続が無ければNone、skinCluster以外はValueErrorになる。"""
        mesh = cmds.polyCube(name=self.ns + ":mesh")[0]
        skin = cmds.skinCluster([self.root, self.child], mesh, name=self.ns + ":skin")[0]
        pose_name = cmds.listConnections(skin + ".bindPose", source=True, destination=False)[0]
        cmds.rename(pose_name, self.ns + ":bindPose")
        pose = mlib.getNode(self.ns + ":bindPose")
        self.assertEqual(mlib.DagPose.fromSkinCluster(skin).getName(full=True), pose.getName(full=True))
        cmds.disconnectAttr(pose.getName(full=True) + ".message", skin + ".bindPose")
        self.assertIsNone(mlib.DagPose.fromSkinCluster(skin))
        with self.assertRaises(ValueError):
            mlib.DagPose.fromSkinCluster(self.root)

    def make_skin(self):
        mesh = cmds.polyCube(name=self.ns + ":mesh")[0]
        name = cmds.skinCluster([self.root, self.child], mesh, name=self.ns + ":skin")[0]
        skin = mlib.getNode(name)
        cmds.rename(skin.getBindPose().getName(full=True), self.ns + ":bindPose")
        return skin

    def test_skin_restore(self):
        """SkinCluster.restoreBindPoseは値を返さずバインドポーズへ戻し、worldSpace=Falseでも同じで、どちらもUndoできる。"""
        skin = self.make_skin()
        pose = skin.getBindPose()
        self.assertIsInstance(pose, mlib.DagPose)
        cmds.setAttr(self.child + ".ty", 4)
        self.assertIsNone(skin.restoreBindPose())
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 0)
        cmds.undo()
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 4)
        cmds.redo()
        self.assertTrue(self.at_pose(pose))
        cmds.setAttr(self.child + ".ty", 7)
        self.assertIsNone(skin.restoreBindPose(worldSpace=False))
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 0)
        cmds.undo()
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 7)

    def test_skin_missing_pose(self):
        """バインドポーズの接続を外すと、getBindPoseはNoneを返し、restoreBindPoseはRuntimeErrorになる。"""
        skin = self.make_skin()
        pose = skin.getBindPose()
        cmds.disconnectAttr(pose.getName(full=True) + ".message", skin.getName(full=True) + ".bindPose")
        self.assertIsNone(skin.getBindPose())
        with self.assertRaises(RuntimeError):
            skin.restoreBindPose()

    def test_explicit_targets_and_creation_undo(self):
        """createDagPoseは渡した対象だけを保存して選択を変えず、bindPose=Trueを設定し、作成をUndoとRedoできる。"""
        other = cmds.createNode("transform", name=self.ns + ":other")
        cmds.select(other)
        pose = self.pose(bindPose=True)
        name = pose.getName(full=True)
        self.assertTrue(cmds.getAttr(name + ".bindPose"))
        self.assertNotIn(cmds.ls(other, long=True)[0], self.members(pose))
        self.assertEqual(cmds.ls(selection=True), [other])
        cmds.undo()
        self.assertFalse(cmds.objExists(name))
        cmds.redo()
        self.assertTrue(cmds.objExists(name))

    def test_restore_members_local(self):
        """restore(members=)は指定したメンバーだけを戻し、jointOrient・rotateAxis・segmentScaleCompensateも戻し、Undo1回で戻る。"""
        cmds.setAttr(self.child + ".jointOrient", 0, 0, 20)
        cmds.setAttr(self.child + ".rotateAxis", 5, 0, 0)
        cmds.setAttr(self.child + ".rotateOrder", 2)
        pose = self.pose()
        cmds.setAttr(self.root + ".rotateZ", 15)
        cmds.setAttr(self.child + ".rotate", 10, 20, 30)
        cmds.setAttr(self.child + ".jointOrient", 0, 0, 0)
        cmds.setAttr(self.child + ".rotateAxis", 0, 0, 0)
        cmds.setAttr(self.child + ".rotateOrder", 0)
        cmds.setAttr(self.child + ".segmentScaleCompensate", False)
        self.assertIsNone(pose.restore(members=[self.child]))
        self.assertAlmostEqual(cmds.getAttr(self.root + ".rotateZ"), 15)
        for attribute, expected in (("rotate", (0, 0, 0)), ("jointOrient", (0, 0, 20)), ("rotateAxis", (5, 0, 0))):
            for value, target in zip(cmds.getAttr(f"{self.child}.{attribute}")[0], expected):
                self.assertAlmostEqual(value, target, places=6)
        self.assertEqual(cmds.getAttr(self.child + ".rotateOrder"), 2)
        self.assertTrue(cmds.getAttr(self.child + ".segmentScaleCompensate"))
        cmds.undo()
        self.assertAlmostEqual(cmds.getAttr(self.child + ".rotateX"), 10)
        self.assertEqual(cmds.getAttr(self.child + ".rotateOrder"), 0)

    def test_restore_members_world_space(self):
        """restore(members=, worldSpace=True)は、親が動いたままでも保存したワールドの位置へ置く。"""
        pose = self.pose()
        world = cmds.xform(self.child, query=True, worldSpace=True, translation=True)
        cmds.setAttr(self.root + ".tx", 50)
        cmds.setAttr(self.child + ".ty", 4)
        pose.restore(members=self.child, worldSpace=True)
        self.assertAlmostEqual(cmds.getAttr(self.root + ".tx"), 50)
        for value, target in zip(cmds.xform(self.child, query=True, worldSpace=True, translation=True), world):
            self.assertAlmostEqual(value, target, places=5)

    def test_restore_members_locks(self):
        """変えないアトリビュートのロックは妨げにならず、変える値がロックされていればRuntimeErrorで何も変えない。"""
        pose = self.pose()
        cmds.setAttr(self.child + ".scale", lock=True)
        cmds.setAttr(self.child + ".ty", 4)
        pose.restore(members=self.child)
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 0)
        cmds.setAttr(self.child + ".ty", 4)
        cmds.setAttr(self.child + ".rz", 30)
        cmds.setAttr(self.child + ".ty", lock=True)
        with self.assertRaises(RuntimeError):
            pose.restore(members=self.child)
        self.assertAlmostEqual(cmds.getAttr(self.child + ".rz"), 30)

    def test_restore_members_validation(self):
        """membersが空・メンバー以外・Transform以外ならValueErrorで、何も変えない。"""
        pose = self.pose()
        other = cmds.createNode("joint", name=self.ns + ":other")
        material = cmds.createNode("lambert", name=self.ns + ":material")
        cmds.setAttr(self.child + ".ty", 4)
        for members in ([], other, [self.child, other], material):
            with self.subTest(members=members):
                with self.assertRaises(ValueError):
                    pose.restore(members=members)
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 4)

    def make_driven(self):
        """rootをアニメーション、childを単位の変換を通る接続とコンストレイントで動かし、10フレームへ進める。"""
        cmds.setAttr(self.child + ".jointOrient", 0, 0, 20)
        pose = self.pose()
        cmds.setKeyframe(self.root, attribute="rotateZ", time=1, value=0)
        cmds.setKeyframe(self.root, attribute="rotateZ", time=10, value=40)
        multiply = cmds.createNode("multiplyDivide", name=self.ns + ":md")
        cmds.setAttr(multiply + ".input1X", 25)
        cmds.connectAttr(multiply + ".outputX", self.child + ".rotateY")
        locator = cmds.spaceLocator(name=self.ns + ":loc")[0]
        cmds.setAttr(locator + ".translate", 1, 2, 3)
        cmds.pointConstraint(locator, self.child)
        cmds.currentTime(10)
        return pose

    def snapshot(self):
        values = [cmds.getAttr(self.root + ".rotateZ"), *cmds.getAttr(self.child + ".translate")[0], cmds.getAttr(self.child + ".rotateY")]
        connections = sorted(cmds.listConnections([self.root, self.child], source=True, destination=False, connections=True, plugs=True) or [])
        return values, connections

    def assert_snapshot(self, expected):
        cmds.currentTime(5)
        cmds.currentTime(10)
        values, connections = self.snapshot()
        for value, target in zip(values, expected[0]):
            self.assertAlmostEqual(value, target, places=5)
        self.assertEqual(connections, expected[1])

    def is_suspended(self, pose):
        return cmds.attributeQuery("mlibSuspendedRecords", node=pose.getName(full=True), exists=True)

    def test_restore_suspend(self):
        """suspend=Trueは、アニメーション・単位の変換を通る接続・コンストレイントを外して戻し、時間を変えても戻した姿勢のままで、resume()で接続と値が戻る。"""
        pose = self.make_driven()
        expected = self.snapshot()
        with self.assertRaises(RuntimeError):
            pose.restore(members=self.child)
        self.assertIsNone(pose.restore(suspend=True))
        self.assertFalse(pose.getNotAtPose())
        cmds.currentTime(5)
        self.assertFalse(pose.getNotAtPose())
        self.assertFalse(cmds.listConnections(self.child + ".rotateY", source=True, destination=False))
        self.assertTrue(self.is_suspended(pose))
        self.assertIsNone(pose.resume())
        self.assert_snapshot(expected)
        self.assertFalse(self.is_suspended(pose))
        self.assertIsNone(pose.resume())

    def test_restore_suspend_undo_twice(self):
        """suspend=TrueのrestoreはUndo1回で接続と記録ごと戻り、2回続けてもresume()で最初の状態へ戻る。"""
        pose = self.make_driven()
        expected = self.snapshot()
        pose.restore(worldSpace=True, suspend=True)
        cmds.undo()
        self.assert_snapshot(expected)
        self.assertFalse(self.is_suspended(pose))
        pose.restore(suspend=True)
        cmds.setAttr(self.child + ".rotateY", 5)
        pose.restore(suspend=True)
        pose.resume()
        self.assert_snapshot(expected)

    def test_restore_suspend_ik(self):
        """suspend=Trueは、メンバーを関節に含むikHandleのikBlendを、キーの接続を外して0にし、resume()で戻す。"""
        tip = cmds.createNode("joint", name=self.ns + ":tip", parent=self.child)
        cmds.setAttr(tip + ".tx", 3)
        pose = self.pose()
        handle = cmds.ikHandle(startJoint=self.root, endEffector=tip, name=self.ns + ":ik")[0]
        cmds.setKeyframe(handle, attribute="translateY", time=1, value=0)
        cmds.setKeyframe(handle, attribute="translateY", time=10, value=3)
        cmds.setKeyframe(handle, attribute="ikBlend", time=1, value=1)
        cmds.currentTime(10)
        rotate = cmds.getAttr(self.root + ".rotateZ")
        self.assertGreater(abs(rotate), 1.0)
        pose.restore(suspend=True)
        cmds.currentTime(5)
        self.assertFalse(pose.getNotAtPose())
        self.assertEqual(cmds.getAttr(handle + ".ikBlend"), 0)
        self.assertFalse(cmds.listConnections(handle + ".ikBlend", source=True, destination=False))
        pose.resume()
        cmds.currentTime(10)
        self.assertTrue(cmds.listConnections(handle + ".ikBlend", source=True, destination=False))
        self.assertAlmostEqual(cmds.getAttr(self.root + ".rotateZ"), rotate, places=4)

    def test_restore_unlock(self):
        """unlock=Trueは、変える値と外す接続のロックを外して戻してからかけ直し、resume()も一時的にロックを外して戻す。"""
        pose = self.pose()
        cmds.setKeyframe(self.child, attribute="rotateZ", value=30)
        cmds.setAttr(self.child + ".rotateZ", lock=True)
        cmds.setAttr(self.child + ".ty", 4)
        cmds.setAttr(self.child + ".translate", lock=True)
        with self.assertRaises(RuntimeError):
            pose.restore(suspend=True)
        self.assertFalse(self.is_suspended(pose))
        pose.restore(unlock=True, suspend=True)
        self.assertFalse(pose.getNotAtPose())
        self.assertTrue(cmds.getAttr(self.child + ".rotateZ", lock=True))
        self.assertTrue(cmds.getAttr(self.child + ".translate", lock=True))
        pose.resume()
        self.assertAlmostEqual(cmds.getAttr(self.child + ".rotateZ"), 30)
        self.assertAlmostEqual(cmds.getAttr(self.child + ".ty"), 4)
        self.assertTrue(cmds.listConnections(self.child + ".rotateZ", source=True, destination=False))
        self.assertTrue(cmds.getAttr(self.child + ".rotateZ", lock=True))
        self.assertTrue(cmds.getAttr(self.child + ".translate", lock=True))

    def test_resume_conflict_and_deleted(self):
        """つなぎ直す先に別の接続があればresume()はRuntimeErrorで何も変えず、接続元が削除されていればその項目を飛ばす。"""
        pose = self.make_driven()
        pose.restore(suspend=True)
        other = cmds.createNode("multiplyDivide", name=self.ns + ":other")
        cmds.connectAttr(other + ".outputX", self.child + ".rotateY")
        with self.assertRaises(RuntimeError):
            pose.resume()
        self.assertTrue(self.is_suspended(pose))
        self.assertFalse(cmds.listConnections(self.root + ".rotateZ", source=True, destination=False))
        cmds.delete(other, self.ns + ":md")
        pose.resume()
        self.assertFalse(self.is_suspended(pose))
        self.assertFalse(cmds.listConnections(self.child + ".rotateY", source=True, destination=False))
        self.assertTrue(cmds.listConnections(self.root + ".rotateZ", source=True, destination=False))

    def test_skin_restore_suspend(self):
        """SkinCluster.restoreBindPoseもunlock・suspendを受け、getBindPose().resume()で戻せる。"""
        skin = self.make_skin()
        cmds.setKeyframe(self.child, attribute="rotateZ", value=30)
        skin.restoreBindPose(unlock=True, suspend=True)
        self.assertAlmostEqual(cmds.getAttr(self.child + ".rotateZ"), 0)
        skin.getBindPose().resume()
        self.assertAlmostEqual(cmds.getAttr(self.child + ".rotateZ"), 30)

    def test_create_validation(self):
        """createDagPoseは、対象が空のlistのときとnameが空文字のときにValueErrorになる。"""
        with self.assertRaises(ValueError):
            mlib.createDagPose([])
        with self.assertRaises(ValueError):
            mlib.createDagPose(self.root, name="")


class DagPoseReferenceTest(unittest.TestCase):
    """リファレンスのファイルでかけたロックとアニメーションを外して戻し、保存して開き直してから戻す。"""

    def setUp(self):
        self.directory = tempfile.mkdtemp()
        path = os.path.join(self.directory, "mlibPoseReference.ma")
        cmds.file(new=True, force=True)
        root = cmds.createNode("joint", name="root")
        child = cmds.createNode("joint", name="child", parent=root)
        cmds.setAttr(child + ".tx", 3)
        cmds.dagPose(root, child, save=True, name="pose")
        cmds.setKeyframe(child, attribute="rotateZ", time=1, value=0)
        cmds.setKeyframe(child, attribute="rotateZ", time=10, value=40)
        cmds.setAttr(child + ".rotateZ", lock=True)
        cmds.file(rename=path)
        cmds.file(save=True, type="mayaAscii")
        cmds.file(new=True, force=True)
        cmds.file(path, reference=True, namespace="ref")
        cmds.currentTime(10)

    def tearDown(self):
        cmds.file(new=True, force=True)
        shutil.rmtree(self.directory, ignore_errors=True)

    def test_reference_suspend_saved(self):
        """unlock・suspendで戻した記録はシーンに保存され、開き直してからresume()で接続とロックが戻る。"""
        pose = mlib.getNode("ref:pose")
        # リファレンスのノードの値も、xformのデータとして読める。
        index = pose.getMemberIndices("ref:child")
        self.assertAlmostEqual(pose.getPlug("xformMatrix")[index].get().translate.x, 3)
        pose.restore(unlock=True, suspend=True)
        cmds.currentTime(5)
        self.assertAlmostEqual(cmds.getAttr("ref:child.rotateZ"), 0)
        self.assertTrue(cmds.getAttr("ref:child.rotateZ", lock=True))
        scene = os.path.join(self.directory, "mlibPoseShot.ma")
        cmds.file(rename=scene)
        cmds.file(save=True, type="mayaAscii")
        cmds.file(scene, open=True, force=True)
        cmds.currentTime(10)
        self.assertAlmostEqual(cmds.getAttr("ref:child.rotateZ"), 0)
        mlib.getNode("ref:pose").resume()
        cmds.currentTime(10)
        self.assertAlmostEqual(cmds.getAttr("ref:child.rotateZ"), 40)
        self.assertTrue(cmds.getAttr("ref:child.rotateZ", lock=True))
        self.assertFalse(cmds.attributeQuery("mlibSuspendedRecords", node="ref:pose", exists=True))


class _SpecCase(NamespaceCase):
    """このテストファイルの名前空間の先頭と、共通基底からの差分。"""

    PREFIX = "mlibSpecNodeMisc_"
    CLEAR_SELECTION = True


class DagPoseSpecTest(_SpecCase):
    """取得した DagPose の型と削除後の restore。"""

    def setUp(self):
        super().setUp()
        self.a = cmds.joint(name=self.name("a"))
        self.b = cmds.joint(name=self.name("b"), position=(1, 0, 0))
        cmds.select(clear=True)
        self.pose = cmds.dagPose(self.a, self.b, save=True, name=self.name("pose"))
        self.node = Node(self.pose)

    def test_deleted_pose(self):
        """取得は DagPose。削除済みのポーズの restore は RuntimeError。"""
        self.assertIsInstance(self.node, DagPose)
        cmds.delete(self.pose)
        with self.assertRaisesRegex(RuntimeError, "無効なDagPoseのため"):
            self.node.restore()


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
