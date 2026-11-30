"""``mlib.components.vertex`` のテスト。

- 形状ラッパーと標準コンストレイントを Maya 内で検証する。
"""

import importlib
import sys
import unittest
import uuid

import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.components import Vertex

mlib_cmds = importlib.import_module("mlib.cmds")


class ShapesConstraintsTest(unittest.TestCase):
    """専用名前空間に作成したノードだけで動作を確認する。"""

    def setUp(self):
        self.selection = cmds.ls(selection=True, long=True) or []
        self.previous_namespace = cmds.namespaceInfo(currentNamespace=True, absoluteName=True)
        self.namespace = ":mlibShapesConstraints_" + uuid.uuid4().hex
        cmds.namespace(add=self.namespace)
        cmds.namespace(set=self.namespace)

    def tearDown(self):
        cmds.namespace(set=self.previous_namespace)
        cmds.namespace(removeNamespace=self.namespace, deleteNamespaceContent=True)
        if self.selection:
            cmds.select(self.selection, replace=True)
        else:
            cmds.select(clear=True)

    def getTransform(self):
        return mlib_cmds.createNode("transform")

    def mirror_shapes(self):
        """非対称カーブと履歴付きメッシュを変換済みの親の下へ作成する。"""
        cube = mlib.Node(cmds.polyCube()[0])
        curve = mlib.Node(cmds.curve(degree=1, point=[(1, 2, 3), (4, 1, -2), (2, 5, 1)]))
        parent = self.getTransform()
        cmds.setAttr(parent.getName(full=True) + ".translate", 4, -2, 3)
        cmds.setAttr(parent.getName(full=True) + ".rotate", 23, 41, -17)
        cmds.setAttr(parent.getName(full=True) + ".scale", 2, 0.7, 1.3)
        cmds.parent(cube.getName(full=True), curve.getName(full=True), parent.getName(full=True), relative=True)
        return [cube.getShape(), curve.getShape()]

    def positions(self, shape, ws=False):
        """API の内部距離単位で形状の全位置を返す。"""
        points = shape.getPoints(ws)
        return [tuple(point)[:3] for point in points]

    def assert_positions(self, actual, expected):
        """全成分を許容誤差付きで比較する。"""
        self.assertEqual(len(actual), len(expected))
        for point, reference in zip(actual, expected):
            for component, value in zip(point, reference):
                # Mesh の座標保存精度を考慮し、距離単位変更時も相対誤差で比較する。
                self.assertAlmostEqual(component, value, delta=max(1e-5, abs(value) * 1e-6))

    def test_component_collections_and_live_positions(self):
        """getVertices・getCVsは重複を除いた順の複数形を返し、位置は毎回シーンから読み、名前の変更に追従し、削除後はRuntimeError。"""
        for shape in self.mirror_shapes():
            is_mesh = isinstance(shape, mlib.Mesh)
            component_type = mlib.Vertex if is_mesh else mlib.CV
            collection_type = mlib.Vertices if is_mesh else mlib.CVs
            collection = shape.getVertices([2, 0, 2]) if is_mesh else shape.getCVs([2, 0, 2])
            self.assertIsInstance(collection, collection_type)
            self.assertEqual(collection.indices, (2, 0))
            self.assertEqual(len(collection), 2)
            self.assertEqual([item.index for item in collection], [2, 0])
            self.assertIsInstance(collection[0], component_type)
            self.assertEqual(collection[-1].index, 0)
            self.assertIsInstance(collection[:1], collection_type)
            self.assertEqual(collection[:1].indices, (2,))
            self.assertEqual(collection[0].getPosition(), collection.getPosition()[0])
            single = shape.getVertices(2) if is_mesh else shape.getCVs(2)
            cmds.xform(single.getName(full=True), objectSpace=True, translation=(0.25, 0.5, -0.75))
            self.assert_positions([single.getPosition()], [(0.25, 0.5, -0.75)])
            old_name = single.getName(full=True)
            shape.rename("renamedMirrorShape")
            self.assertNotEqual(single.getName(full=True), old_name)
            self.assertTrue(cmds.objExists(single.getName(full=True)))
            other_type = mlib.CVs if is_mesh else mlib.Vertices
            with self.assertRaises(TypeError):
                other_type(shape, [])
            cmds.delete(shape.getName(full=True))
            with self.assertRaises(RuntimeError):
                single.getPosition()

    def test_xyz_and_mesh_components(self):
        """getPositionはx・y・zで読め、Edges・Faces・UVsの数がメッシュと一致し、カーブから作るとTypeError。"""
        mesh, curve = self.mirror_shapes()
        for item in (mesh.getVertices(0), curve.getCVs(0)):
            position = item.getPosition()
            for index, axis in enumerate("xyz"):
                self.assertAlmostEqual(getattr(item.getPosition(), axis), position[index])
            cmds.xform(item.getName(full=True), worldSpace=True, translation=(3, 4, 5))
            self.assert_positions([item.getPosition(worldSpace=True)], [(3, 4, 5)])
        self.assertEqual(len(mesh.getEdges()), mesh.getNumEdges())
        self.assertEqual(len(mesh.getFaces()), mesh.getNumPolygons())
        self.assertEqual(len(mesh.getEdges(0).getVertices()), 2)
        self.assertEqual(len(mesh.getFaces(0).getVertices()), 4)
        self.assertEqual(len(mesh.getEdges().getVertices()), mesh.getNumVertices())
        self.assertEqual(len(mesh.getFaces().getVertices()), mesh.getNumVertices())
        self.assertEqual(len(mesh.getUVs()), mesh.getNumUVs())
        uv = mesh.getUVs(0)
        self.assertEqual(len(uv.getPosition()), 2)
        self.assertEqual(mesh.getUVs([0]).getPosition(), [uv.getPosition()])
        for collection in (mlib.Edges, mlib.Faces, mlib.UVs):
            with self.assertRaises(TypeError):
                collection(curve)


class VertexSetColorTest(NamespaceCase):
    """単数のVertexのsetColorは、既定でUndoに載る通常の書き込みにする。"""

    PREFIX = "mlibVertexColor_"

    def test_default_set_color_is_undoable(self):
        """fastを省くとヒストリのあるメッシュにも書け、cmdsと同じ色になり、Undo 1回で戻る。"""
        transform = cmds.polyCube(name=self.name("cube"))[0]
        mesh = mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])
        vertex = Vertex(mesh, 2)
        self.assertIsNone(vertex.getColor())
        self.flushUndo()
        self.assertIsNone(vertex.setColor((0.25, 0.5, 0.75)))
        self.assertSequenceAlmostEqual(cmds.polyColorPerVertex(vertex.getName(full=True), query=True, rgb=True), (0.25, 0.5, 0.75), places=5)
        self.assertUndoesInOneStep(
            lambda: self.assertIsNone(vertex.getColor()), lambda: self.assertSequenceAlmostEqual(vertex.getColor(), (0.25, 0.5, 0.75, 1.0), places=5)
        )


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
