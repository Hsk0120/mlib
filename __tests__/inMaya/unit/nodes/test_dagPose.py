"""DagPoseの作成・取得・復元とUndoを実Mayaで検証する。

あわせて次も確かめる。

- Reference・Container・DagPose・マテリアル系・Constraint・AnimCurve の参照の少ないAPIの約束を固定する(担当C)。
"""

import sys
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

    def test_create_validation(self):
        """createDagPoseは、対象が空のlistのときとnameが空文字のときにValueErrorになる。"""
        with self.assertRaises(ValueError):
            mlib.createDagPose([])
        with self.assertRaises(ValueError):
            mlib.createDagPose(self.root, name="")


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
