"""lsの正式名称フィルタ・混合選択・範囲展開を実Mayaで検証する。"""

import sys
import unittest
import uuid

import maya.cmds as cmds

import mlib


class LsComponentsTest(unittest.TestCase):
    def setUp(self):
        self.selection = cmds.ls(sl=True, long=True) or []
        self.ns = "lsComponents_" + uuid.uuid4().hex
        cmds.namespace(add=self.ns)
        self.mesh = cmds.polyCube(name=self.ns + ":mesh", ch=False)[0]
        self.other = cmds.polyCube(name=self.ns + ":other", ch=False)[0]
        self.joint = cmds.createNode("joint", name=self.ns + ":joint")

    def tearDown(self):
        cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)
        cmds.select(self.selection, replace=True) if self.selection else cmds.select(clear=True)

    def test_mixed_selection_and_multiple_meshes(self):
        """ノードと複数のメッシュの頂点が混ざった選択から、typeにvertexを指定すると頂点だけを選択順に返す。"""
        cmds.select([self.joint, self.mesh + ".vtx[1:3]", self.other + ".vtx[0]"], r=True)
        items = mlib.ls(sl=True)
        self.assertEqual(len(items), 5)
        self.assertIsInstance(items[0], mlib.Joint)
        vertices = mlib.ls(sl=True, type="vertex")
        self.assertEqual([v.index for v in vertices], [1, 2, 3, 0])
        self.assertTrue(all(isinstance(v, mlib.Vertex) for v in vertices))
        self.assertEqual(len({v.shape.getName(full=True) for v in vertices}), 2)
        self.assertEqual(mlib.ls(sl=True, type="face"), [])

    def test_component_names_ranges_and_no_conversion(self):
        """範囲指定のコンポーネント名をflattenの有無に関係なく各型で返し、ノードやほかの種類のコンポーネントからは変換しない。"""
        curve = cmds.curve(name=self.ns + ":curve", d=1, p=[(0, 0, 0), (1, 0, 0)])
        for name, path, kind in (
            ("vertex", self.mesh + ".vtx[0:1]", mlib.Vertex),
            ("edge", self.mesh + ".e[0:1]", mlib.Edge),
            ("face", self.mesh + ".f[0:1]", mlib.Face),
            ("uv", self.mesh + ".map[0:1]", mlib.UV),
            ("controlVertex", curve + ".cv[0:1]", mlib.CV),
        ):
            for flatten in (False, True):
                result = mlib.ls(path, type=name, fl=flatten)
                self.assertEqual([v.index for v in result], [0, 1])
                self.assertTrue(all(isinstance(v, kind) for v in result))
        self.assertEqual(mlib.ls(self.mesh, type="vertex"), [])
        self.assertEqual(mlib.ls(self.mesh + ".f[0]", type="vertex"), [])

    def test_invalid_names_empty_and_existing_returns(self):
        """短縮名typも使え、Noneと空は空を返し、ノード・Plugの戻り値の型は変わらず、slとselectionの同時指定はTypeError。"""
        cmds.select(self.mesh + ".vtx[0]", r=True)
        self.assertEqual(len(mlib.ls(sl=True, typ="vertex")), 1)
        for value in (None, []):
            self.assertEqual(mlib.ls(value, type="vertex"), [])
        self.assertIsInstance(mlib.ls(self.joint, typ="joint"), mlib.Joints)
        self.assertIsInstance(mlib.ls(type="skinCluster"), mlib.SkinClusters)
        self.assertIsInstance(mlib.ls(self.mesh + ".translateX")[0], mlib.Plug)
        cmds.addAttr(self.joint, ln="values", at="double", multi=True)
        self.assertIsInstance(mlib.ls(self.joint + ".values")[0], mlib.MultiPlug)
        with self.assertRaises(TypeError):
            mlib.ls(sl=True, selection=True, type="vertex")

    def test_instance_path(self):
        """インスタンスのパスで指定した頂点は、そのインスタンスのパスを保つ。"""
        instance = cmds.instance(self.mesh, name=self.ns + ":instance")[0]
        vertex = mlib.ls(instance + ".vtx[0]", type="vertex")[0]
        self.assertIn(instance, vertex.getName(full=True))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
