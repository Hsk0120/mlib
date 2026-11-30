"""mlib.nodes.cluster の Cluster ラッパーを検証するMaya内テスト。

あわせて次も確かめる。

- Shape 系(Mesh・NurbsCurve・Camera)とデフォーマー(Cluster)の照会の約束を固定する(担当C)。
"""

import sys
import unittest

import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.nodes import Node
from mlib.nodes.cluster import Cluster


class ClusterTest(unittest.TestCase):
    """weightedNode/geometry を検証する。"""

    def setUp(self):
        self.mesh = cmds.polyCube(name="mlibClusterMesh", constructionHistory=False)[0]
        cluster_name, handle_name = cmds.cluster(self.mesh + ".vtx[0:2]")
        self.created = [self.mesh, handle_name]
        self.cluster = Node(cluster_name)
        self.handle_name = handle_name

    def tearDown(self):
        for node in reversed(self.created):
            if cmds.objExists(node):
                cmds.delete(node)

    def test_node_resolves_to_cluster_wrapper(self):
        """clusterノードの名前から作ったNodeは、Clusterのインスタンスになる。"""
        self.assertIsInstance(self.cluster, Cluster)

    def test_weighted_node_returns_handle_transform(self):
        """getWeightedNodeは、clusterのハンドルのtransformをNodeで返す。"""
        weightedNode = self.cluster.getWeightedNode()
        self.assertIsInstance(weightedNode, Node)
        self.assertEqual(weightedNode.getName(), self.handle_name)

    def test_geometry_returns_affected_shape(self):
        """getGeometry(all=True)は変形先のシェイプ1つを返し、引数なしのgetGeometryはその最初の要素を返す。"""
        geometry = self.cluster.getGeometry(all=True)
        self.assertEqual(len(geometry), 1)
        self.assertTrue(geometry[0].getName().startswith(self.mesh))
        self.assertEqual(self.cluster.getGeometry(), geometry[0])


class _SpecCase(NamespaceCase):
    """このテストファイルの名前空間の先頭と、共通基底からの差分。"""

    PREFIX = "mlibSpecNodeGeo_"
    ENABLE_UNDO = False


class DeformerTest(_SpecCase):
    """Cluster の照会。"""

    def test_cluster(self):
        """getWeightedNode は matrix の入力元のハンドル、切断すると None。getGeometry は出力 Shape。"""
        cube = cmds.polyCube(name=self.name("clusterCube"))[0]
        handle = cmds.cluster(cube)[1]
        cluster = cmds.listConnections(handle + ".worldMatrix[0]", type="cluster")[0]
        node = Node(cluster)
        self.assertIsInstance(node, Cluster)
        self.assertEqual(node.getWeightedNode(), Node(handle))
        self.assertEqual(node.getGeometry(), Node(cube).getShape())
        cmds.disconnectAttr(handle + ".worldMatrix[0]", cluster + ".matrix")
        self.assertIsNone(node.getWeightedNode())


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
