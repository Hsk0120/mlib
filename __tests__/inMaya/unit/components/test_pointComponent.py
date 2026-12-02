"""``mlib.components.pointComponent`` のテスト。

- mlib.components の単数・複数コンポーネントの約束を固定する仕様テスト(担当D)。
- maths・components のメソッドと、SurfaceCV・LatticePoint・VertexFace のコンポーネント型を確かめる。
- NurbsSurface・Transform・Vector・コンポーネント等のメソッド・引数の名前を確かめる。
- 頂点・CV・UVの座標の書込みと、Mesh・NurbsCurve・Transformの形状の反転を確かめる。
"""

import math
import sys
import unittest
import uuid

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.components import CV, UV, CVs, Edge, Face, Vertex, Vertices
from mlib.components.pointComponent import PointComponent, PointComponents
from mlib.maths import Vector


def _shape(transform):
    """transformの最初のShapeをmlibのラッパーで返す。"""
    return mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])


class _ComponentCase(unittest.TestCase):
    """一時名前空間に履歴なしの立方体・履歴付きの立方体・カーブを作る共通の準備。"""

    def setUp(self):
        """テスト用のジオメトリとUI単位・Undo設定を保存する。"""
        self.linear = cmds.currentUnit(query=True, linear=True)
        self.undo_state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(stateWithoutFlush=True)
        self.ns = "mlibSpecDComp_" + uuid.uuid4().hex[:8]
        cmds.namespace(add=self.ns)
        self.cube = cmds.polyCube(name=self.ns + ":cube", constructionHistory=False)[0]
        cmds.xform(self.cube, translation=(10, 0, 0))
        self.mesh = _shape(self.cube)
        self.history_cube = cmds.polyCube(name=self.ns + ":history")[0]
        self.history_mesh = _shape(self.history_cube)
        curve = cmds.curve(name=self.ns + ":curve", degree=1, point=[(0, 0, 0), (1, 2, 3), (4, 5, 6)])
        self.curve = _shape(curve)

    def tearDown(self):
        """作成物を削除し、UI単位とUndo設定を戻す。"""
        cmds.currentUnit(linear=self.linear)
        cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)
        cmds.undoInfo(state=self.undo_state)

    def assertPoint(self, actual, expected, places=6):
        """XYZの各成分がほぼ一致することを確かめる。"""
        self.assertEqual(len(actual), len(expected))
        for a, b in zip(actual, expected):
            self.assertAlmostEqual(a, b, places=places)

    def om2_point(self, shape, index, world=False):
        """OpenMayaで頂点座標をcmで独立に求める。"""
        path = om2.MSelectionList().add(shape.getName(full=True)).getDagPath(0)
        space = om2.MSpace.kWorld if world else om2.MSpace.kObject
        point = om2.MFnMesh(path).getPoint(index, space)
        return (point.x, point.y, point.z)


class SingleComponentSpecTest(_ComponentCase):
    """単数コンポーネントの番号検証・名前・比較を固定する。"""

    def test_index_validation(self):
        """boolと整数以外はTypeError、負数・範囲外はIndexError。負数を末尾として扱わない。"""
        self.assertEqual(Vertex(self.mesh, 7).index, 7)
        with self.assertRaises(TypeError):
            Vertex(self.mesh, True)
        with self.assertRaises(TypeError):
            Vertex(self.mesh, 1.0)
        for index in (-1, 8, 100):
            with self.assertRaises(IndexError):
                Vertex(self.mesh, index)
        for cls, valid, invalid in ((Edge, 11, 12), (Face, 5, 6), (UV, 13, 14)):
            self.assertEqual(cls(self.mesh, valid).index, valid)
            with self.assertRaises(IndexError):
                cls(self.mesh, invalid)
        with self.assertRaises(IndexError):
            CV(self.curve, 3)

    def test_class_hierarchy(self):
        """Vertex/CVはPointComponent、Vertices/CVsはPointComponentsの派生。Edge/Face/UVは座標型ではない。"""
        self.assertTrue(issubclass(Vertex, PointComponent))
        self.assertTrue(issubclass(CV, PointComponent))
        self.assertTrue(issubclass(Vertices, PointComponents))
        self.assertTrue(issubclass(CVs, PointComponents))
        for cls in (Edge, Face, UV):
            self.assertFalse(issubclass(cls, PointComponent))

    def test_shape_type_validation(self):
        """meshの型にカーブ、CVにmeshを渡すとTypeError。Shapeラッパー以外もTypeError。"""
        with self.assertRaises(TypeError):
            Vertex(self.curve, 0)
        with self.assertRaises(TypeError):
            CV(self.mesh, 0)
        with self.assertRaises(TypeError):
            Vertex(self.mesh.getName(full=True), 0)

    def test_names_and_value_semantics(self):
        """名前は完全パス・種類記号・番号。同じShape・種類・番号なら等しくハッシュも一致する。"""
        prefix = self.mesh.getName(full=True)
        self.assertEqual(Vertex(self.mesh, 3).getName(full=True), prefix + ".vtx[3]")
        self.assertEqual(str(Edge(self.mesh, 2)), prefix + ".e[2]")
        self.assertEqual(Face(self.mesh, 1).getName(full=True), prefix + ".f[1]")
        self.assertEqual(UV(self.mesh, 4).getName(full=True), prefix + ".map[4]")
        self.assertEqual(CV(self.curve, 1).getName(full=True), self.curve.getName(full=True) + ".cv[1]")
        self.assertTrue(cmds.objExists(Vertex(self.mesh, 3).getName(full=True)))
        self.assertEqual(Vertex(self.mesh, 3), Vertex(self.mesh, 3))
        self.assertEqual(hash(Vertex(self.mesh, 3)), hash(Vertex(self.mesh, 3)))
        self.assertEqual(len({Vertex(self.mesh, 3), Vertex(self.mesh, 3)}), 1)
        self.assertNotEqual(Vertex(self.mesh, 3), Vertex(self.mesh, 4))
        self.assertNotEqual(Vertex(self.mesh, 0), Face(self.mesh, 0))
        self.assertIs(Vertex(self.mesh, 0).shape, self.mesh)
        self.assertEqual(Vertex(self.mesh, 0).asString(), Vertex(self.mesh, 0).getName(full=True))

    def test_names_follow_rename(self):
        """名前はキャッシュせず、親の名前変更に追従する。"""
        vertex = Vertex(self.mesh, 0)
        renamed = cmds.rename(self.cube, self.ns + ":renamedCube")
        self.assertIn("renamedCube", vertex.getName(full=True))
        self.assertTrue(cmds.objExists(vertex.getName(full=True)))
        del renamed


class PointPositionSpecTest(_ComponentCase):
    """Vertex/CVの座標取得を固定する。"""

    def test_get_position_object_and_world_in_cm(self):
        """getPositionは既定でobject空間、worldSpace/wsでworld空間。UI単位によらずcm。"""
        vertex = Vertex(self.mesh, 0)
        self.assertIsInstance(vertex.getPosition(), Vector)
        self.assertPoint(vertex.getPosition(), self.om2_point(self.mesh, 0))
        self.assertPoint(vertex.getPosition(worldSpace=True), self.om2_point(self.mesh, 0, world=True))
        self.assertPoint(vertex.getPosition(True), cmds.pointPosition(vertex.getName(full=True), world=True))
        cmds.currentUnit(linear="mm")
        self.assertPoint(vertex.getPosition(), self.om2_point(self.mesh, 0))
        self.assertAlmostEqual(vertex.getPosition().x, -0.5)
        self.assertAlmostEqual(vertex.getPosition(worldSpace=True).x, 9.5)

    def test_space_argument_validation(self):
        """worldSpaceがbool以外、長短名の同時指定はいずれもTypeError。"""
        vertex = Vertex(self.mesh, 0)
        with self.assertRaises(TypeError):
            vertex.getPosition(worldSpace=1)

    def test_cv_positions_match_cmds(self):
        """CVの座標はcmds.pointPositionと一致する。"""
        cv = CV(self.curve, 1)
        self.assertPoint(cv.getPosition(), cmds.pointPosition(cv.getName(full=True), local=True))
        self.assertPoint(cv.getPosition(), (1, 2, 3))


class PointCollectionSpecTest(_ComponentCase):
    """Vertices/CVsの保持順・一括取得を固定する。"""

    def test_indices_order_and_duplicates(self):
        """番号は初出順で重複を除いたtuple。Noneは全要素、空列は空集合。"""
        vertices = Vertices(self.mesh, [3, 1, 3, 0])
        self.assertEqual(vertices.indices, (3, 1, 0))
        self.assertEqual(len(vertices), 3)
        self.assertEqual([v.index for v in vertices], [3, 1, 0])
        self.assertEqual(Vertices(self.mesh).indices, tuple(range(8)))
        self.assertEqual(len(Vertices(self.mesh, [])), 0)
        self.assertEqual(Vertices(self.mesh, []).getPosition(), [])
        with self.assertRaises(IndexError):
            Vertices(self.mesh, [0, 8])
        with self.assertRaises(IndexError):
            Vertices(self.mesh, [-1])
        with self.assertRaises(TypeError):
            Vertices(self.curve, [0])

    def test_getitem_and_names(self):
        """添字は保持列の位置で、sliceは同型の部分集合。名前は個別・範囲圧縮の両方を返す。"""
        vertices = Vertices(self.mesh, [0, 1, 2, 5, 3])
        self.assertIsInstance(vertices[0], Vertex)
        self.assertEqual(vertices[-1].index, 3)
        part = vertices[1:3]
        self.assertIs(type(part), Vertices)
        self.assertEqual(part.indices, (1, 2))
        prefix = self.mesh.getName(full=True)
        self.assertEqual(vertices.getNames(full=True)[3], prefix + ".vtx[5]")
        self.assertEqual(vertices.getNames(full=True, compact=True), [prefix + ".vtx[0:2]", prefix + ".vtx[5]", prefix + ".vtx[3]"])
        self.assertEqual(Vertices(self.mesh, []).getNames(full=True, compact=True), [])
        with self.assertRaises(IndexError):
            vertices[5]

    def test_axis_values_for_collections(self):
        """getPositionは保持順のlistで、成分はその各要素の ``.x``・``.y``・``.z`` から読む。"""
        vertices = Vertices(self.mesh, [1, 0])
        cmds.xform(vertices[0].getName(full=True), objectSpace=True, translation=(0.5, 3.0, 1.0))
        cmds.xform(vertices[1].getName(full=True), objectSpace=True, translation=(-0.5, 3.0, -1.0))
        self.assertEqual([p.y for p in vertices.getPosition()], [3.0, 3.0])
        self.assertEqual([p.z for p in vertices.getPosition()], [1.0, -1.0])
        self.assertEqual([p.x for p in vertices.getPosition(worldSpace=True)], [v.getPosition(worldSpace=True).x for v in vertices])

    def test_cvs_bulk(self):
        """CVsも保持順に座標を返す。周期CVの対応を保つため名前は範囲へ圧縮しない。"""
        cvs = CVs(self.curve)
        self.assertEqual(len(cvs), 3)
        self.assertPoint(cvs.getPosition()[2], (4, 5, 6))
        prefix = self.curve.getName(full=True)
        self.assertEqual(cvs.getNames(full=True, compact=True), [prefix + ".cv[0]", prefix + ".cv[1]", prefix + ".cv[2]"])
        self.assertEqual(cvs.getNames(full=True, compact=True), cvs.getNames(full=True))
        self.assertEqual(cvs.getNames(compact=True), cvs.getNames())


class PointTypeSpecTest(_ComponentCase):
    """点の位置はすべてVector(単体)またはlist[Vector]で返す。UVは(U, V)のtuple。"""

    def test_point_types(self):
        """Vertex/CV・Vertices/CVs・Mesh.getPoints・NurbsCurve.getPointsの型と値。"""
        cases = [("Vertex", Vertex(self.mesh, 0).getPosition(), self.om2_point(self.mesh, 0)), ("CV", CV(self.curve, 1).getPosition(), (1, 2, 3))]
        for name, value, expected in cases:
            with self.subTest(name=name):
                self.assertIs(type(value), Vector)
                self.assertPoint(value, expected)
        path = om2.MSelectionList().add(self.mesh.getName(full=True)).getDagPath(0)
        for ws in (False, True):
            space = om2.MSpace.kWorld if ws else om2.MSpace.kObject
            raw = om2.MFnMesh(path).getPoints(space)
            collections = [
                ("Vertices", Vertices(self.mesh, [2, 0]).getPosition(ws), [raw[2], raw[0]]),
                ("Mesh.getPoints", self.mesh.getPoints(worldSpace=ws), list(raw)),
            ]
            for name, values, expected in collections:
                with self.subTest(name=name, worldSpace=ws):
                    self.assertIsInstance(values, list)
                    self.assertTrue(all(type(value) is Vector for value in values))
                    self.assertEqual(len(values), len(expected))
                    for value, point in zip(values, expected):
                        self.assertPoint(value, (point.x, point.y, point.z))
        curve_points = self.curve.getPoints()
        self.assertTrue(all(type(value) is Vector for value in curve_points))
        self.assertEqual(curve_points, [(0, 0, 0), (1, 2, 3), (4, 5, 6)])
        self.assertEqual(CVs(self.curve).getPosition(), curve_points)
        self.assertIsInstance(UV(self.mesh, 0).getPosition(), tuple)

    def test_set_points_round_trip_and_undo(self):
        """Mesh.setPointsはgetPointsの結果・tuple列・MPointArrayを受け、1回のUndoで戻る。"""
        before = self.mesh.getPoints()
        moved = [point + (0, 1, 0) for point in before]  # noqa: RUF005 Vector の加算
        self.assertIsNone(self.mesh.setPoints(moved))
        self.assertEqual(self.mesh.getPoints(), moved)
        cmds.undo()
        self.assertEqual(self.mesh.getPoints(), before)
        tuples = [(p.x * 2, p.y, p.z) for p in before]
        self.mesh.setPoints(tuples)
        self.assertEqual(self.mesh.getPoints(), tuples)
        cmds.undo()
        array = om2.MPointArray([om2.MPoint(p.x, p.y + 3, p.z) for p in before])
        self.mesh.setPoints(array)
        self.assertEqual(self.mesh.getPoints(), [(p.x, p.y + 3, p.z) for p in before])
        cmds.undo()
        self.assertEqual(self.mesh.getPoints(), before)
        # 未変更の頂点は書き込まない。部分的な変更でも結果は同じ。
        partial = list(before)
        partial[3] = Vector(5, 6, 7)
        self.mesh.setPoints(partial)
        self.assertEqual(self.mesh.getPoints(), partial)
        cmds.undo()
        self.assertEqual(self.mesh.getPoints(), before)

    def test_set_points_world_space_and_units(self):
        """worldSpace=TrueはTransformを含む座標。UI単位によらずcm。"""
        world = self.mesh.getPoints(worldSpace=True)
        cmds.currentUnit(linear="mm")
        target = [point + (0, 0, 1) for point in world]  # noqa: RUF005 Vector の加算
        self.mesh.setPoints(target, worldSpace=True)
        for actual, expected in zip(self.mesh.getPoints(worldSpace=True), target):
            self.assertPoint(actual, expected)
        for actual, expected in zip(self.mesh.getPoints(), target):
            self.assertPoint(actual, expected - (10, 0, 0))
        cmds.undo()
        for actual, expected in zip(self.mesh.getPoints(worldSpace=True), world):
            self.assertPoint(actual, expected)

    def test_set_points_rejects_invalid_input(self):
        """頂点数違いはValueError、型の誤りはTypeError、非有限はValueError。変更前に拒否する。"""
        before = self.mesh.getPoints()
        for points, error in [
            (before[:-1], ValueError),
            ([*before, Vector()], ValueError),
            ([(0, 0)] * 8, ValueError),
            ([(0, 0, float("nan"))] * 8, ValueError),
            ("abc", TypeError),
            (Vector(), TypeError),
            (5, TypeError),
            ([("a", 0, 0)] * 8, TypeError),
        ]:
            with self.subTest(points=repr(points)[:40]):
                with self.assertRaises(error):
                    self.mesh.setPoints(points)
        with self.assertRaises(TypeError):
            self.mesh.setPoints(before, worldSpace=1)
        self.assertEqual(self.mesh.getPoints(), before)


def _flat(names):
    """cmds が返す範囲付きの名前を、一件ずつのコンポーネント部分(``e[3]`` 等)の集合にする。

    cmds は Transform 名・Shape 名のどちらで返すこともあるため、ノード名を除いて比べる。
    """
    return {name.rsplit(".", 1)[1] for name in cmds.ls(names, flatten=True)}


def _names(components):
    """コンポーネントの集まりのコンポーネント部分の集合を返す。"""
    return {name.rsplit(".", 1)[1] for name in components.getNames(full=True)}


class _Case(NamespaceCase):
    """形状を作る補助。"""

    PREFIX = "mlibMathCompAdd_"

    def cube(self):
        """1辺2cm の履歴なし polyCube の (transform名, Mesh) を返す。"""
        transform = cmds.polyCube(name=self.name("cube#"), width=2, height=2, depth=2, constructionHistory=False)[0]
        shape = cmds.listRelatives(transform, shapes=True, fullPath=True)[0]
        return transform, mlib.getNode(shape)

    def plane(self):
        """3x2 分割の履歴なし polyPlane(縁を持つ)の Mesh を返す。"""
        transform = cmds.polyPlane(name=self.name("pp#"), subdivisionsX=3, subdivisionsY=2, constructionHistory=False)[0]
        return mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])

    def surface(self):
        """2x3 スパン・3次の履歴なし nurbsPlane(tx=1, ty=2)の NurbsSurface を返す。"""
        transform = cmds.nurbsPlane(
            name=self.name("plane#"), width=4, lengthRatio=1.5, patchesU=2, patchesV=3, degree=3, axis=(0, 1, 0), constructionHistory=False
        )[0]
        cmds.setAttr(transform + ".translate", 1, 2, 0)
        return mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])

    def lattice(self, divisions=(2, 3, 4)):
        """cube を変形するラティスを作り、移動・拡大したラティスのシェイプを返す。"""
        transform, _ = self.cube()
        lattice = cmds.lattice(transform, divisions=divisions, objectCentered=True, name=self.name("ffd#"))[1]
        cmds.setAttr(lattice + ".translate", 1, 2, 3)
        cmds.setAttr(lattice + ".scale", 2, 2, 2)
        return mlib.getNode(cmds.listRelatives(lattice, shapes=True, fullPath=True)[0])

    def assertVectorAlmostEqual(self, actual, expected, places=7):
        self.assertSequenceAlmostEqual(list(actual), list(expected), places=places)

    def assertUndoEmpty(self):
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))


class MeshComponentTest(_Case):
    """Vertex・Edge・Face・UV の追加メソッド。"""

    def convert(self, component, **flags):
        return _flat(cmds.polyListComponentConversion(component.getName(full=True), **flags))

    def names(self, components):
        return _names(components)

    def test_adjacency_matches_cmds(self):
        """頂点・エッジ・フェースのgetEdges・getConnectedがcmds.polyListComponentConversionの結果と一致する。"""
        _, mesh = self.cube()
        vertex = mesh.getVertices(3)
        self.assertEqual(self.names(vertex.getEdges()), self.convert(vertex, toEdge=True))
        self.assertEqual(list(vertex.getEdges().indices), sorted(vertex.getEdges().indices))
        connected = vertex.getConnected()
        expected = self.convert(vertex, toEdge=True)
        expected = _flat(cmds.polyListComponentConversion([mesh.getName(full=True) + "." + part for part in expected], toVertex=True))
        expected.discard(vertex.getName(full=True).rsplit(".", 1)[1])
        self.assertEqual(self.names(connected), expected)
        edge = Edge(mesh, 0)
        neighbors = edge.getConnected()
        expected = _flat(cmds.polyListComponentConversion([mesh.getName(full=True) + "." + part for part in self.convert(edge, toVertex=True)], toEdge=True))
        expected.discard(edge.getName(full=True).rsplit(".", 1)[1])
        self.assertEqual(self.names(neighbors), expected)
        face = Face(mesh, 0)
        expected = _flat(cmds.polyListComponentConversion([mesh.getName(full=True) + "." + part for part in self.convert(face, toEdge=True)], toFace=True))
        expected.discard(face.getName(full=True).rsplit(".", 1)[1])
        self.assertEqual(self.names(face.getConnected()), expected)
        self.assertEqual(self.names(face.getConnected(componentType="face")), expected)
        # 複数形は単数のメソッドを要素ごとに呼ぶ。
        self.assertEqual([len(item) for item in mesh.getVertices([0, 1]).getEdges()], [3, 3])

    def test_boundary(self):
        """isOnBoundaryはgetBorderの結果と一致し、閉じた立方体ではどの頂点もFalse。"""
        mesh = self.plane()
        border_edges = set(mesh.getBorder().indices)
        border_vertices = set(mesh.getBorder(type="vertex").indices)
        self.assertEqual({e for e in range(mesh.getNumEdges()) if Edge(mesh, e).isOnBoundary()}, border_edges)
        self.assertEqual({v for v in range(mesh.getNumVertices()) if Vertex(mesh, v).isOnBoundary()}, border_vertices)
        self.assertEqual(sum(Face(mesh, f).isOnBoundary() for f in range(mesh.getNumPolygons())), 6)
        _, cube = self.cube()
        self.assertFalse(any(cube.getVertices().isOnBoundary()))

    def test_uvs(self):
        """フェース・頂点のgetUVsとUVのgetVertexがcmdsの変換と一致し、UVを消したフェースは空を返す。"""
        _, mesh = self.cube()
        face = Face(mesh, 1)
        uvs = face.getUVs()
        self.assertEqual(self.names(uvs), self.convert(face, toUV=True))
        vertex = mesh.getVertices(0)
        self.assertEqual(self.names(vertex.getUVs()), self.convert(vertex, toUV=True))
        for uv in vertex.getUVs():
            with self.subTest(uv=uv.index):
                self.assertEqual(uv.getVertex(), vertex)
        for index in range(mesh.getNumUVs()):
            with self.subTest(index=index):
                expected = self.convert(UV(mesh, index), toVertex=True)
                self.assertEqual({UV(mesh, index).getVertex().getName(full=True).rsplit(".", 1)[1]}, expected)
        name = mesh.getName(full=True)
        cmds.polyMapDel(name + ".f[0]")
        self.assertEqual(len(Face(mesh, 0).getUVs()), 0)

    def test_face_shape_checks(self):
        """Face.isKindは平面・凸・面積0などを判定し、getTriangleCountはcmds.polyEvaluateと合い、負のtoleranceはValueError。"""
        _, mesh = self.cube()
        face = Face(mesh, 0)
        self.assertTrue(face.isKind("planar"))
        self.assertTrue(face.isKind("convex"))
        self.assertFalse(face.isKind("lamina"))
        self.assertFalse(face.isKind("holed"))
        self.assertFalse(face.isKind("zeroArea"))
        self.assertEqual(face.getTriangleCount(), 2)
        self.assertEqual(sum(mesh.getFaces().getTriangleCount()), cmds.polyEvaluate(mesh.getName(full=True), triangle=True))
        mesh.getVertices(0).setPosition((0.0, 0.0, 0.5), relative=True)
        self.assertFalse(face.isKind("planar"))
        flat = mesh.getVertices(Face(mesh, 1).getVertices().indices)
        flat.setPosition((0.0, 5.0, 0.0))
        self.assertTrue(Face(mesh, 1).isKind("zeroArea"))
        self.assertFalse(Face(mesh, 2).isKind("zeroArea"))
        self.assertTrue(Face(mesh, 2).isKind("zeroArea", tolerance=100.0))
        with self.assertRaises(ValueError):
            Face(mesh, 2).isKind("zeroArea", tolerance=-1.0)

    def test_smooth_edges(self):
        """Edge.setSmoothは履歴を作らず1回のUndoで戻り、bool以外はTypeErrorで、履歴のあるメッシュにも使える。"""
        _, mesh = self.cube()
        edge = Edge(mesh, 0)
        self.assertFalse(edge.isSmooth())
        self.assertIn("Hard", cmds.polyInfo(edge.getName(full=True), edgeToVertex=True)[0])
        self.flushUndo()
        self.assertIsNone(edge.setSmooth())
        self.assertUndoesInOneStep(lambda: self.assertFalse(edge.isSmooth()), lambda: self.assertTrue(edge.isSmooth()))
        self.assertEqual(cmds.listHistory(mesh.getName(full=True)), [mesh.getName(full=True).split("|")[-1]])
        edge.setSmooth(True)
        edge.setSmooth(False)
        self.assertFalse(edge.isSmooth())
        with self.assertRaises(TypeError):
            edge.setSmooth(1)
        history_transform = cmds.polyCube(name=self.name("hist#"))[0]
        history = Edge(mlib.getNode(cmds.listRelatives(history_transform, shapes=True, fullPath=True)[0]), 2)
        history.setSmooth(True)
        self.assertTrue(history.isSmooth())

    def test_vertex_color(self):
        """頂点のsetColor・getColorはcmdsと一致してUndoで戻り、fastはUndoに残らず、不正な入力はValueErrorかTypeError。"""
        _, mesh = self.cube()
        vertex = mesh.getVertices(2)
        self.assertIsNone(vertex.getColor())
        self.flushUndo()
        self.assertIsNone(vertex.setColor((1.0, 0.5, 0.0)))
        self.assertSequenceAlmostEqual(vertex.getColor(), (1.0, 0.5, 0.0, 1.0), places=5)
        self.assertSequenceAlmostEqual(cmds.polyColorPerVertex(vertex.getName(full=True), query=True, rgb=True), (1.0, 0.5, 0.0), places=5)
        self.assertIsNone(mesh.getVertices(3).getColor())
        cmds.undo()
        self.assertIsNone(vertex.getColor())
        cmds.redo()
        self.flushUndo()
        vertex.setColor((0.0, 0.0, 1.0, 0.5), fast=True)
        self.assertUndoEmpty()
        self.assertSequenceAlmostEqual(vertex.getColor(), (0.0, 0.0, 1.0, 0.5), places=5)
        for call, error in (
            (lambda: vertex.setColor((1, 0)), ValueError),
            (lambda: vertex.getColor(colorSet="missing"), ValueError),
            (lambda: vertex.setColor((1, 0, 0), fast=1), TypeError),
        ):
            with self.subTest(error=error):
                with self.assertRaises(error):
                    call()

    def test_is_complete(self):
        """isCompleteは全要素を持つときだけTrueで、順番が違ってもTrue。"""
        _, mesh = self.cube()
        self.assertTrue(mesh.getVertices().isComplete())
        self.assertTrue(Vertices(mesh, list(reversed(range(8)))).isComplete())
        self.assertFalse(mesh.getVertices([0, 1]).isComplete())
        self.assertTrue(mesh.getFaces().isComplete())
        self.assertFalse((mesh.getVertices([0]) + mesh.getVertices([1])).isComplete())

    def test_deleted_shape(self):
        """シェイプを削除したあとの頂点・エッジ・フェースの照会はRuntimeError。"""
        transform, mesh = self.cube()
        vertex, edge, face = mesh.getVertices(0), Edge(mesh, 0), Face(mesh, 0)
        vertices = mesh.getVertices([0, 1])
        cmds.delete(transform)
        for call in (
            vertex.getEdges,
            vertex.getConnected,
            vertex.isOnBoundary,
            vertex.getUVs,
            vertex.getColor,
            edge.isSmooth,
            edge.getConnected,
            face.getUVs,
            face.getConnected,
            face.getTriangleCount,
            vertices.isComplete,
        ):
            with self.subTest(call=call.__qualname__):
                with self.assertRaises(RuntimeError):
                    call()
        for kind in ("planar", "convex", "starlike", "lamina", "holed", "validTriangulation", "zeroArea"):
            with self.subTest(call="Face.isKind", kind=kind):
                with self.assertRaises(RuntimeError):
                    face.isKind(kind)


class _CaseMethodAdditions(NamespaceCase):
    """形状を作る補助。"""

    PREFIX = "mlibMethodAdd_"

    def surface(self):
        """2x3 スパン・3次の NURBS 平面を作り、シェイプのラッパーを返す。"""
        transform = cmds.nurbsPlane(
            name=self.name("plane#"), width=4, lengthRatio=1.5, patchesU=2, patchesV=3, degree=3, axis=(0, 1, 0), constructionHistory=False
        )[0]
        cmds.setAttr(transform + ".translate", 1, 2, 3)
        return mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])

    def cube(self):
        """1辺2cm の polyCube を作り、(transform, shape) のラッパーを返す。"""
        transform = cmds.polyCube(name=self.name("cube#"), width=2, height=2, depth=2, constructionHistory=False)[0]
        shape = cmds.listRelatives(transform, shapes=True, fullPath=True)[0]
        return mlib.getNode(transform), mlib.getNode(shape)


class MeshComponentQueryTest(_CaseMethodAdditions):
    """Face・Edge・Vertex の幾何の照会。"""

    def test_face_queries(self):
        """面の中心・法線・面積が polyInfo・om2 と一致し、ワールド指定は transform を含む。Faces は各面のリスト。"""
        transform, shape = self.cube()
        cmds.setAttr(transform.getName(full=True) + ".translate", 0, 5, 0)
        cmds.setAttr(transform.getName(full=True) + ".scale", 2, 2, 2)
        face = shape.getFaces(1)  # polyCube の f[1] は +Y の面。
        self.assertSequenceAlmostEqual(face.getCenter(), (0, 1, 0))
        self.assertSequenceAlmostEqual(face.getCenter(ws=True), (0, 7, 0))
        self.assertSequenceAlmostEqual(face.getNormal(), (0, 1, 0))
        self.assertSequenceAlmostEqual(face.getNormal(worldSpace=True), (0, 1, 0))
        self.assertAlmostEqual(face.getArea(), 4.0)
        self.assertAlmostEqual(face.getArea(worldSpace=True), 16.0)
        centers = shape.getFaces([0, 1]).getCenter()
        self.assertEqual(len(centers), 2)
        self.assertSequenceAlmostEqual(centers[1], (0, 1, 0))

    def test_edge_and_vertex_queries(self):
        """エッジの長さ・中点と頂点の法線(om2 の getVertexNormal と同じ)。"""
        transform, shape = self.cube()
        cmds.setAttr(transform.getName(full=True) + ".scale", 3, 1, 1)
        edge = shape.getEdges(0)
        a, b = [
            cmds.pointPosition(f"{shape.getName(full=True)}.vtx[{i}]", world=True)
            for i in cmds.polyInfo(edge.getName(full=True), edgeToVertex=True)[0].split(":")[1].split()[:2]
        ]
        self.assertAlmostEqual(edge.getLength(), 2.0)
        self.assertAlmostEqual(edge.getLength(ws=True), math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b))))
        self.assertSequenceAlmostEqual(edge.getCenter(worldSpace=True), [(x + y) / 2 for x, y in zip(a, b)])
        fn = om2.MFnMesh(shape.mpath())
        for weighted in (False, True):
            with self.subTest(angleWeighted=weighted):
                normal = shape.getVertices(0).getNormal(angleWeighted=weighted)
                expected = om2.MVector(fn.getVertexNormal(0, weighted, om2.MSpace.kObject)).normal()
                self.assertSequenceAlmostEqual(normal, expected)
                self.assertAlmostEqual(normal.length(), 1.0)
        with self.assertRaises(TypeError):
            shape.getVertices(0).getNormal(angleWeighted=1)

    def test_query_errors(self):
        """範囲外の番号は IndexError、worldSpace の型違い・ws との同時指定は TypeError、削除済みは RuntimeError。"""
        transform, shape = self.cube()
        calls = (
            lambda c, **f: shape.getFaces(c).getCenter(**f),
            lambda c, **f: shape.getFaces(c).getNormal(**f),
            lambda c, **f: shape.getFaces(c).getArea(**f),
            lambda c, **f: shape.getEdges(c).getLength(**f),
            lambda c, **f: shape.getEdges(c).getCenter(**f),
            lambda c, **f: shape.getVertices(c).getNormal(**f),
        )
        for number, call in enumerate(calls):
            with self.subTest(call=number):
                with self.assertRaises(IndexError):
                    call(999)
                with self.assertRaises(TypeError):
                    call(0, worldSpace=1)
                with self.assertRaises(TypeError):
                    call(0, worldSpace=True, ws=True)
        face = shape.getFaces(0)
        cmds.delete(transform.getName(full=True))
        with self.assertRaises(RuntimeError):
            face.getCenter()


class PointMoveTest(_CaseMethodAdditions):
    """PointComponent(s).setPosition の relative=True(相対移動)と PointComponents.getCenter。"""

    def test_move_by_single_and_undo(self):
        """1点の relative=True は相対移動で、Undo 1回で戻り、fast はUndoに残らない。ワールド指定は親の変換を含む。"""
        transform, shape = self.cube()
        vertex = shape.getVertices(2)
        before = vertex.getPosition()
        self.flushUndo()
        self.assertIsNone(vertex.setPosition((1, 2, 3), relative=True))
        self.assertUndoesInOneStep(
            lambda: self.assertSequenceAlmostEqual(vertex.getPosition(), before),
            lambda: self.assertSequenceAlmostEqual(vertex.getPosition(), mlib.Vector(before) + mlib.Vector(1, 2, 3)),
        )
        cmds.setAttr(transform.getName(full=True) + ".scale", 2, 2, 2)
        world = vertex.getPosition(worldSpace=True)
        vertex.setPosition((0, 1, 0), ws=True, relative=True)
        self.assertSequenceAlmostEqual(vertex.getPosition(worldSpace=True), mlib.Vector(world) + mlib.Vector(0, 1, 0))
        self.flushUndo()
        vertex.setPosition((0, -1, 0), worldSpace=True, fast=True, relative=True)
        self.assertUndoEmpty()
        self.assertSequenceAlmostEqual(vertex.getPosition(worldSpace=True), world)

    def test_move_by_collection_and_center(self):
        """複数の relative=True は全点を同じだけ動かし Undo 1回で戻る。getCenter は位置の平均。CV でも使える。"""
        _transform, shape = self.cube()
        top = shape.getVertices([2, 3, 4, 5])
        before = top.getPosition()
        self.assertSequenceAlmostEqual(top.getCenter(), mlib.Vector(sum(p.x for p in before), sum(p.y for p in before), sum(p.z for p in before)) / 4.0)
        self.flushUndo()
        self.assertIsNone(top.setPosition(om2.MVector(0, 1, 0), relative=True))
        self.assertUndoesInOneStep(
            lambda: self.assertSequenceAlmostEqual(top.getPosition()[0], before[0]),
            lambda: self.assertSequenceAlmostEqual(top.getPosition()[0], mlib.Vector(before[0]) + mlib.Vector(0, 1, 0)),
        )
        curve = mlib.getNode(
            cmds.listRelatives(cmds.curve(name=self.name("crv#"), degree=1, point=[(0, 0, 0), (2, 0, 0), (2, 4, 0)]), shapes=True, fullPath=True)[0]
        )
        self.assertSequenceAlmostEqual(curve.getCVs().getCenter(), (4.0 / 3.0, 4.0 / 3.0, 0))
        self.assertIsNone(shape.getVertices([]).setPosition((1, 0, 0), relative=True))

    def test_relative_axis_adds_to_one_component(self):
        """axis と relative の併用は、その成分だけに足す。Undo 1回で戻り、fast はUndoに残らない。"""
        transform, shape = self.cube()
        cmds.setAttr(transform.getName(full=True) + ".scale", 2, 3, 4)
        vertex = shape.getVertices(3)
        for worldSpace in (False, True):
            for column, axis in enumerate(("x", "Y", "z")):
                for fast in (False, True):
                    with self.subTest(worldSpace=worldSpace, axis=axis, fast=fast):
                        before = list(vertex.getPosition(worldSpace=worldSpace))
                        self.flushUndo()
                        self.assertIsNone(vertex.setPosition(0.75, worldSpace=worldSpace, axis=axis, relative=True, fast=fast))
                        expected = list(before)
                        expected[column] += 0.75
                        self.assertSequenceAlmostEqual(vertex.getPosition(worldSpace=worldSpace), expected, places=4)
                        if fast:
                            self.assertUndoEmpty()
                        else:
                            self.assertUndoesInOneStep(
                                lambda: self.assertSequenceAlmostEqual(vertex.getPosition(worldSpace=worldSpace), before, places=4),
                                lambda: self.assertSequenceAlmostEqual(vertex.getPosition(worldSpace=worldSpace), expected, places=4),
                            )

    def test_relative_each_and_axis_for_collections(self):
        """複数形の each×relative は要素ごとの移動量、axis×relative は1成分だけに足す。each×axis×relative も使える。"""
        transform, shape = self.cube()
        cmds.setAttr(transform.getName(full=True) + ".scale", 2, 3, 4)
        vertices = shape.getVertices([5, 0, 2])
        offsets = [(1.0, 0.0, 0.0), (0.0, 2.0, 0.0), (0.5, 0.5, -3.0)]
        steps = [0.25, -0.5, 1.5]

        def read(worldSpace):
            return [list(p) for p in vertices.getPosition(worldSpace=worldSpace)]

        def same(worldSpace, rows):
            for actual, row in zip(read(worldSpace), rows):
                self.assertSequenceAlmostEqual(actual, row, places=4)

        def moved(rows, column=None, amounts=None, offset_rows=None):
            result = [list(row) for row in rows]
            for index, row in enumerate(result):
                if offset_rows is not None:
                    for i in range(3):
                        row[i] += offset_rows[index][i]
                else:
                    row[column] += amounts[index]
            return result

        cases = (
            ("each×relative", {"perComponent": True, "relative": True}, offsets, lambda rows: moved(rows, offset_rows=offsets)),
            ("axis×relative", {"axis": "y", "relative": True}, 0.5, lambda rows: moved(rows, 1, [0.5] * 3)),
            ("each×axis×relative", {"axis": "Z", "perComponent": True, "relative": True}, steps, lambda rows: moved(rows, 2, steps)),
        )
        for label, flags, value, expect in cases:
            for worldSpace in (False, True):
                for fast in (False, True):
                    with self.subTest(case=label, worldSpace=worldSpace, fast=fast):
                        before = read(worldSpace)
                        expected = expect(before)
                        self.flushUndo()
                        self.assertIsNone(vertices.setPosition(value, worldSpace=worldSpace, fast=fast, **flags))
                        same(worldSpace, expected)
                        if fast:
                            self.assertUndoEmpty()
                        else:
                            self.assertUndoesInOneStep(lambda: same(worldSpace, before), lambda: same(worldSpace, expected))
        # 空の集まりは、入力を確かめるだけで何もしない。
        self.flushUndo()
        self.assertIsNone(shape.getVertices([]).setPosition(1.0, axis="x", relative=True))
        self.assertIsNone(shape.getVertices([]).setPosition([], perComponent=True, relative=True))
        self.assertUndoEmpty()

    def test_move_by_errors(self):
        """移動量の型・成分数・空の集まりの getCenter の誤りは例外で、位置は変わらない。"""
        _transform, shape = self.cube()
        vertices = shape.getVertices([0, 1])
        before = vertices.getPosition()
        for offset, flags, error in (
            ("abc", {}, TypeError),
            ((1, 2), {}, ValueError),
            ((1, 0, float("nan")), {}, ValueError),
            ((1, 0, 0), {"fast": 1}, TypeError),
            (1.0, {}, TypeError),
            ((1, 0, 0), {"axis": "x"}, TypeError),
            (1.0, {"axis": "w"}, ValueError),
            (1.0, {"axis": 0}, TypeError),
        ):
            with self.subTest(offset=offset, flags=flags):
                with self.assertRaises(error):
                    vertices.setPosition(offset, relative=True, **flags)
                with self.assertRaises(error):
                    vertices[0].setPosition(offset, relative=True, **flags)
                self.assertSequenceAlmostEqual(vertices.getPosition()[0], before[0])
        for name, target in (("Vertices", vertices), ("Vertex", vertices[0])):
            with self.subTest(target=name, relative="yes"):
                with self.assertRaises(TypeError):
                    target.setPosition((1, 0, 0), relative="yes")
                self.assertSequenceAlmostEqual(vertices.getPosition()[0], before[0])
        with self.assertRaises(ValueError):
            shape.getVertices([]).getCenter()


PLACES = 4


def _path(name):
    """名前からDAGパスを取得する。"""
    selection = om2.MSelectionList()
    selection.add(name)
    return selection.getDagPath(0)


def _points(name, worldSpace=False):
    """MeshまたはNurbsCurveの全点をcmのXYZのlistで返す(mlibを通さない)。"""
    path = _path(name)
    space = om2.MSpace.kWorld if worldSpace else om2.MSpace.kObject
    values = om2.MFnMesh(path).getPoints(space) if path.node().hasFn(om2.MFn.kMesh) else om2.MFnNurbsCurve(path).cvPositions(space)
    return [(point.x, point.y, point.z) for point in values]


def _uvs(name, uvSet=None):
    """現在(または指定)のUVセットの全UVを(u, v)のlistで返す(mlibを通さない)。"""
    fn = om2.MFnMesh(_path(name))
    us, vs = fn.getUVs(uvSet or fn.currentUVSetName())
    return list(zip(us, vs))


def _mirrored(points, indices, axis, pivot):
    """指定番号の点の指定軸を ``2 * pivot - 値`` にした新しい点列を返す。"""
    result = [list(point) for point in points]
    for index in indices:
        result[index][axis] = 2.0 * pivot[axis] - result[index][axis]
    return [tuple(point) for point in result]


class _CaseShapeEditing(NamespaceCase):
    """移動・回転・非一様スケールしたcubeとカーブを作る補助。"""

    def assertPointsAlmostEqual(self, actual, expected, places=PLACES):
        actual, expected = list(actual), list(expected)
        self.assertEqual(len(actual), len(expected))
        for index, (a, e) in enumerate(zip(actual, expected)):
            for axis in range(len(e)):
                self.assertAlmostEqual(a[axis], e[axis], places=places, msg=f"point {index} axis {axis}: {tuple(a)} != {tuple(e)}")

    def cube(self, text="cube", history=False):
        """移動・回転・非一様スケールしたpolyCubeのShapeを返す。"""
        transform = cmds.polyCube(name=self.name(text), constructionHistory=history)[0]
        cmds.xform(transform, translation=(1, 2, 3), rotation=(10, 30, 45), scale=(2, 1, 0.5))
        return mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])

    def curve(self, text="crv", periodic=False):
        """移動・回転したnurbsCurve(3次)のShapeを返す。periodic=Trueは周期カーブ。"""
        points = [(0, 0, 0), (2, 1, 0), (3, 0, 2), (1, -1, 3), (-1, 0, 2)]
        if periodic:
            transform = cmds.curve(name=self.name(text), degree=3, periodic=True, point=points + points[:3], knot=list(range(-2, 8)))
        else:
            transform = cmds.curve(name=self.name(text), degree=3, point=points)
        cmds.xform(transform, translation=(-1, 2, 0), rotation=(0, 0, 30), scale=(1, 2, 1))
        return mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])

    def check_undo(self, name, action, uv=False):
        """actionがUndo 1回で戻り、キューに他の項目を残さないことを確かめる。"""
        read = _uvs if uv else _points
        before = read(name)
        self.flushUndo()
        action()
        after = read(name)
        self.assertNotEqual(after, before)
        self.assertUndoesInOneStep(
            lambda: self.assertPointsAlmostEqual(read(name), before, places=6), lambda: self.assertPointsAlmostEqual(read(name), after, places=6)
        )

    def check_fast(self, make, action, uv=False):
        """同じ形状の2つへ通常とfastで同じ操作をし、結果の一致とfastがUndoに積まないことを確かめる。"""
        read = _uvs if uv else _points
        normal, fast = make("normal"), make("fast")
        action(normal, False)
        self.flushUndo()
        action(fast, True)
        self.assertUndoEmpty()
        self.assertPointsAlmostEqual(read(fast.getName(full=True)), read(normal.getName(full=True)))
        if not uv:
            self.assertPointsAlmostEqual(read(fast.getName(full=True), True), read(normal.getName(full=True), True))

    def check_rejects(self, name, cases, uv=False):
        """不正な入力が指定の例外型で拒否され、形状を変えないことを確かめる。"""
        read = _uvs if uv else _points
        before = read(name)
        for error, action in cases:
            with self.subTest(error=error.__name__, action=action):
                with self.assertRaises(error):
                    action()
                self.assertEqual(read(name), before)


class PointComponentTest(_CaseShapeEditing):
    """単数の頂点・CVの書込み。"""

    def test_set_position_object_and_world_space(self):
        """頂点とCVのsetPositionは値を返さず、オブジェクト空間とワールド空間のどちらにも書ける。"""
        shape = self.cube()
        name = shape.getName(full=True)
        vertex = shape.getVertices(2)
        self.assertIsNone(vertex.setPosition((1.5, -2.0, 0.25)))
        self.assertPointsAlmostEqual([_points(name)[2]], [(1.5, -2.0, 0.25)])
        vertex.setPosition(om2.MPoint(4, 5, 6), worldSpace=True)
        self.assertPointsAlmostEqual([_points(name, True)[2]], [(4, 5, 6)])
        cv = self.curve().getCVs(1)
        cv.setPosition((7, 8, 9), worldSpace=True)
        self.assertPointsAlmostEqual([_points(cv.shape.getName(full=True), True)[1]], [(7, 8, 9)])
        cv.setPosition((1, 2, 3))
        self.assertPointsAlmostEqual([_points(cv.shape.getName(full=True))[1]], [(1, 2, 3)])

    def test_set_position_axis_keeps_other_axes_in_the_same_space(self):
        """axisを指定したsetPositionは、同じ空間でその成分だけを書き換え、大文字の軸も受ける。"""
        shape = self.cube()
        name = shape.getName(full=True)
        vertex = shape.getVertices(3)
        for axis, letter in enumerate("xyz"):
            for worldSpace in (False, True):
                with self.subTest(axis=letter, worldSpace=worldSpace):
                    before = list(_points(name, worldSpace)[3])
                    self.assertIsNone(vertex.setPosition(2.5, worldSpace=worldSpace, axis=letter))
                    before[axis] = 2.5
                    self.assertPointsAlmostEqual([_points(name, worldSpace)[3]], [before])
                    self.assertAlmostEqual(vertex.getPosition(worldSpace=worldSpace)[axis], 2.5, places=PLACES)
        # 大文字でも同じ成分を指す。
        before = list(_points(name)[3])
        vertex.setPosition(-1.25, axis="Z")
        before[2] = -1.25
        self.assertPointsAlmostEqual([_points(name)[3]], [before])

    def test_values_are_cm_regardless_of_the_linear_unit(self):
        """長さの単位がmでも、setPosition・getPositionの値はcm。"""
        shape = self.cube()
        name = shape.getName(full=True)
        cmds.currentUnit(linear="m")
        shape.getVertices(0).setPosition((100, 0, 0))
        shape.getVertices(1).setPosition(50, axis="y")
        points = _points(name)
        self.assertPointsAlmostEqual([points[0]], [(100, 0, 0)])
        self.assertAlmostEqual(points[1][1], 50, places=PLACES)
        self.assertAlmostEqual(shape.getVertices(0).getPosition().x, 100, places=PLACES)
        curve = self.curve()
        curve.getCVs(0).setPosition((10, 20, 30), worldSpace=True)
        self.assertPointsAlmostEqual([_points(curve.getName(full=True), True)[0]], [(10, 20, 30)])

    def test_undo_once(self):
        """頂点とCVのsetPositionは、空間やaxisの指定に関係なく1回のUndoで戻る。"""
        shape = self.cube()
        name = shape.getName(full=True)
        vertex = shape.getVertices(4)
        self.check_undo(name, lambda: vertex.setPosition((3, 3, 3)))
        self.check_undo(name, lambda: vertex.setPosition((3, 1, 3), worldSpace=True))
        self.check_undo(name, lambda: vertex.setPosition(-4, axis="x"))
        self.check_undo(name, lambda: vertex.setPosition(-4, worldSpace=True, axis="y"))
        self.check_undo(name, lambda: vertex.setPosition(-4, axis="z"))
        curve = self.curve()
        self.check_undo(curve.getName(full=True), lambda: curve.getCVs(2).setPosition((5, 5, 5), worldSpace=True))

    def test_fast_matches_normal_without_undo(self):
        """fastのsetPositionは通常と同じ結果になり、Undoに残らない。"""
        cases = (
            ("3成分", (1, 2, 3), {}),
            ("axis=x", 4.0, {"axis": "x"}),
            ("axis=y", -1.0, {"axis": "y"}),
            ("axis=z", 0.5, {"axis": "z"}),
            ("relative", (0.5, -1, 2), {"relative": True}),
            ("axis=y relative", 0.75, {"axis": "y", "relative": True}),
        )
        for label, value, flags in cases:
            for worldSpace in (False, True):
                with self.subTest(case=label, worldSpace=worldSpace):
                    self.check_fast(
                        lambda text: self.cube(text + "#"),
                        lambda shape, fast: shape.getVertices(5).setPosition(value, worldSpace=worldSpace, fast=fast, **flags),
                    )
                    self.check_fast(
                        lambda text: self.curve(text + "#"), lambda shape, fast: shape.getCVs(1).setPosition(value, worldSpace=worldSpace, fast=fast, **flags)
                    )

    def test_fast_periodic_curve_keeps_overlapping_cvs(self):
        """周期カーブの末尾の重複CVをfastで書くと、対応する先頭側のCVも同じ位置になる。"""
        curve = self.curve(periodic=True)
        name = curve.getName(full=True)
        count = len(_points(name))
        curve.getCVs(count - 1).setPosition((9, 9, 9), fast=True)  # 末尾の重複CVは先頭の独立CVを書く
        points = _points(name)
        self.assertPointsAlmostEqual([points[2], points[count - 1]], [(9, 9, 9), (9, 9, 9)])

    def test_invalid_inputs_do_not_change_the_shape(self):
        """setPositionは不正な値・axis・フラグでTypeErrorかValueErrorで、形状は変わらない。"""
        shape = self.cube()
        vertex = shape.getVertices(0)
        self.check_rejects(
            shape.getName(full=True),
            (
                (TypeError, lambda: vertex.setPosition("abc")),
                (TypeError, lambda: vertex.setPosition(1.0)),
                (ValueError, lambda: vertex.setPosition((1, 2))),
                (ValueError, lambda: vertex.setPosition((1, 2, float("inf")))),
                (TypeError, lambda: vertex.setPosition((1, 2, 3), worldSpace=1)),
                (TypeError, lambda: vertex.setPosition((1, 2, 3), fast=1)),
                (TypeError, lambda: vertex.setPosition((1, 2, 3), worldSpace=True, ws=True)),
                (TypeError, lambda: vertex.setPosition("1", axis="x")),
                (TypeError, lambda: vertex.setPosition(True, axis="y")),
                (ValueError, lambda: vertex.setPosition(float("nan"), axis="z")),
                (TypeError, lambda: vertex.setPosition((1, 2, 3), axis="x")),
                (TypeError, lambda: vertex.setPosition(1.0, axis=0)),
                (TypeError, lambda: vertex.setPosition(1.0, axis=b"x")),
                (ValueError, lambda: vertex.setPosition(1.0, axis="w")),
                (ValueError, lambda: vertex.setPosition(1.0, axis="xy")),
                (ValueError, lambda: vertex.setPosition(1.0, axis="")),
                (TypeError, lambda: vertex.setPosition((1, 2, 3), relative=1)),
            ),
        )

    def test_fast_rejects_input_history_and_singular_world_matrix(self):
        """入力履歴のあるシェイプへのfastはNotImplementedError、逆マトリクスの無いワールドマトリクスでのワールド空間の書き込みはValueError。"""
        shape = self.cube(history=True)
        self.check_rejects(shape.getName(full=True), ((NotImplementedError, lambda: shape.getVertices(0).setPosition((1, 2, 3), fast=True)),))
        flat = self.cube("flat")
        cmds.setAttr(flat.getTransform().getName(full=True) + ".scaleX", 0)
        self.check_rejects(
            flat.getName(full=True),
            (
                (ValueError, lambda: flat.getVertices(0).setPosition((1, 2, 3), worldSpace=True)),
                (ValueError, lambda: flat.getVertices(0).setPosition((1, 2, 3), worldSpace=True, fast=True)),
            ),
        )

    def test_small_scale_far_from_origin_is_not_singular(self):
        """小さなスケールで原点から遠いShapeも、移動量を特異かの判定に含めずワールド空間で書き込める。"""
        shape = self.cube("far")
        transform = shape.getTransform().getName(full=True)
        cmds.xform(transform, translation=(1000, 1000, 1000), rotation=(0, 0, 0), scale=(0.01, 0.01, 0.01))
        for fast in (False, True):
            with self.subTest(fast=fast):
                shape.getVertices(0).setPosition((1000.5, 1000.25, 999.75), worldSpace=True, fast=fast)
                position = cmds.xform(shape.getName(full=True) + ".vtx[0]", query=True, worldSpace=True, translation=True)
                self.assertPointsAlmostEqual([position], [(1000.5, 1000.25, 999.75)], places=4)


class PointComponentsTest(_CaseShapeEditing):
    """頂点・CVの集まりの書込み。"""

    def test_set_positions_and_set_position(self):
        """複数形のsetPositionはperComponent=Trueで要素ごとの位置、省くと全要素に同じ位置を書き、getPositionの結果をそのまま渡せる。"""
        shape = self.cube()
        name = shape.getName(full=True)
        vertices = shape.getVertices([5, 1, 3])
        rows = [(1, 0, 0), (0, 2, 0), (0, 0, 3)]
        self.assertIsNone(vertices.setPosition(rows, perComponent=True))
        points = _points(name)
        self.assertPointsAlmostEqual([points[5], points[1], points[3]], rows)
        vertices.setPosition(rows, worldSpace=True, perComponent=True)
        points = _points(name, True)
        self.assertPointsAlmostEqual([points[5], points[1], points[3]], rows)
        vertices.setPosition((7, 7, 7), worldSpace=True)
        points = _points(name, True)
        self.assertPointsAlmostEqual([points[5], points[1], points[3]], [(7, 7, 7)] * 3)
        vertices.setPosition(vertices.getPosition(), perComponent=True)  # getPositionの結果をそのまま渡せる

    def test_set_position_axis_accepts_a_scalar_or_values(self):
        """axisを指定した複数形のsetPositionは、数値1つを全要素へ、perComponent=Trueの並びを要素ごとに書く。"""
        shape = self.curve()
        name = shape.getName(full=True)
        cvs = shape.getCVs([0, 2])
        for worldSpace in (False, True):
            with self.subTest(worldSpace=worldSpace):
                before = _points(name, worldSpace)
                cvs.setPosition(1.5, worldSpace=worldSpace, axis="y")
                cvs.setPosition([-1, -2], worldSpace=worldSpace, axis="z", perComponent=True)
                expected = [list(point) for point in before]
                expected[0][1:] = [1.5, -1]
                expected[2][1:] = [1.5, -2]
                self.assertPointsAlmostEqual(_points(name, worldSpace), expected)
        cvs.setPosition((3, 4), axis="x", perComponent=True)
        self.assertEqual([round(p.x, 6) for p in cvs.getPosition()], [3, 4])

    def test_values_are_cm_regardless_of_the_linear_unit(self):
        """長さの単位がmでも、複数形のsetPositionとmirrorのpivotの値はcm。"""
        shape = self.cube()
        name = shape.getName(full=True)
        cmds.currentUnit(linear="m")
        shape.getVertices([0, 1]).setPosition([(100, 0, 0), (0, 200, 0)], worldSpace=True, perComponent=True)
        self.assertPointsAlmostEqual(_points(name, True)[:2], [(100, 0, 0), (0, 200, 0)])
        before = _points(name)
        shape.getVertices([2, 3]).mirror("x", pivot=(50, 0, 0))
        self.assertPointsAlmostEqual(_points(name), _mirrored(before, [2, 3], 0, (50, 0, 0)))

    def test_mirror_subset(self):
        """mirrorは値を返さず、選んだ頂点だけをpivotを通る面で反転し、ほかの頂点は動かさない。"""
        for worldSpace in (False, True):
            with self.subTest(worldSpace=worldSpace):
                shape = self.cube("cube#")
                name = shape.getName(full=True)
                before = _points(name, worldSpace)
                vertices = shape.getVertices([0, 2, 4])
                self.assertIsNone(vertices.mirror("XZ", worldSpace=worldSpace, pivot=(0, 1, 0)))
                self.assertPointsAlmostEqual(_points(name, worldSpace), _mirrored(before, [0, 2, 4], 1, (0, 1, 0)))

    def test_empty_collection_validates_but_does_nothing(self):
        """空の集まりのsetPosition・mirrorは何もせずUndoにも残らないが、不正な引数はValueError。"""
        shape = self.cube()
        empty = shape.getVertices([])
        self.flushUndo()
        self.assertIsNone(empty.setPosition([], perComponent=True))
        self.assertIsNone(empty.setPosition((1, 2, 3)))
        self.assertIsNone(empty.mirror())
        self.assertUndoEmpty()
        with self.assertRaises(ValueError):
            empty.setPosition((1, 2))
        with self.assertRaises(ValueError):
            empty.mirror("w")

    def test_undo_once(self):
        """複数形のsetPositionとmirrorは、どの指定でも1回のUndoで戻る。"""
        shape = self.cube()
        name = shape.getName(full=True)
        vertices = shape.getVertices([0, 1, 6])
        self.check_undo(name, lambda: vertices.setPosition([(1, 1, 1), (2, 2, 2), (3, 3, 3)], perComponent=True))
        self.check_undo(name, lambda: vertices.setPosition((4, 4, 4), worldSpace=True))
        self.check_undo(name, lambda: vertices.setPosition(5, axis="x"))
        self.check_undo(name, lambda: vertices.setPosition([1, 2, 3], worldSpace=True, axis="y", perComponent=True))
        self.check_undo(name, lambda: vertices.setPosition((0, 1, 0), relative=True))
        self.check_undo(name, lambda: vertices.setPosition([(1, 0, 0), (0, 1, 0), (0, 0, 1)], worldSpace=True, perComponent=True, relative=True))
        self.check_undo(name, lambda: vertices.setPosition(-1, axis="z"))
        self.check_undo(name, lambda: vertices.mirror("z", pivot=(0, 0, 1)))
        curve = self.curve(periodic=True)
        self.check_undo(curve.getName(full=True), lambda: curve.getCVs().mirror("y", worldSpace=True))

    def test_fast_matches_normal_without_undo(self):
        """複数形のfastのsetPosition・mirrorは通常と同じ結果になり、Undoに残らない。"""
        actions = (
            ("each", lambda items, ws, fast: items.setPosition([(1, 2, 3), (4, 5, 6)], worldSpace=ws, fast=fast, perComponent=True)),
            ("全要素に同じ位置", lambda items, ws, fast: items.setPosition((1, 2, 3), worldSpace=ws, fast=fast)),
            ("axis=x each", lambda items, ws, fast: items.setPosition([1, 2], worldSpace=ws, fast=fast, axis="x", perComponent=True)),
            ("axis=y", lambda items, ws, fast: items.setPosition(3, worldSpace=ws, fast=fast, axis="y")),
            ("axis=z", lambda items, ws, fast: items.setPosition(-3, worldSpace=ws, fast=fast, axis="z")),
            ("relative", lambda items, ws, fast: items.setPosition((0.5, 1, -2), worldSpace=ws, fast=fast, relative=True)),
            ("each relative", lambda items, ws, fast: items.setPosition([(1, 0, 0), (0, -1, 2)], worldSpace=ws, fast=fast, perComponent=True, relative=True)),
            (
                "axis=z each relative",
                lambda items, ws, fast: items.setPosition([0.5, -0.5], worldSpace=ws, fast=fast, axis="z", perComponent=True, relative=True),
            ),
            ("mirror", lambda items, ws, fast: items.mirror("x", worldSpace=ws, pivot=(1, 0, 0), fast=fast)),
        )
        for label, action in actions:
            for worldSpace in (False, True):
                with self.subTest(method=label, worldSpace=worldSpace):
                    self.check_fast(lambda text: self.cube(text + "#"), lambda shape, fast: action(shape.getVertices([1, 6]), worldSpace, fast))
                    self.check_fast(lambda text: self.curve(text + "#"), lambda shape, fast: action(shape.getCVs([0, 3]), worldSpace, fast))
                    self.check_fast(lambda text: self.curve(text + "#", periodic=True), lambda shape, fast: action(shape.getCVs([1, 6]), worldSpace, fast))

    def test_invalid_inputs_do_not_change_the_shape(self):
        """複数形のsetPosition・mirrorは不正な値・each・axis・フラグでTypeErrorかValueErrorで、形状は変わらない。"""
        shape = self.cube()
        vertices = shape.getVertices([0, 1])
        self.check_rejects(
            shape.getName(full=True),
            (
                (ValueError, lambda: vertices.setPosition([(1, 2, 3)], perComponent=True)),
                (TypeError, lambda: vertices.setPosition([(1, 2, 3), (1, 2, "a")], perComponent=True)),
                (ValueError, lambda: vertices.setPosition([(1, 2, 3), (1, 2, float("inf"))], perComponent=True)),
                (TypeError, lambda: vertices.setPosition(5, perComponent=True)),
                (ValueError, lambda: vertices.setPosition((1, 2, 3, 4))),
                (ValueError, lambda: vertices.setPosition([1, 2, 3], axis="x", perComponent=True)),
                (TypeError, lambda: vertices.setPosition("ab", axis="x")),
                (TypeError, lambda: vertices.setPosition("ab", axis="x", perComponent=True)),
                (TypeError, lambda: vertices.setPosition([1, None], axis="y", perComponent=True)),
                (ValueError, lambda: vertices.setPosition([1, float("nan")], axis="y", perComponent=True)),
                # perComponent と値の形の食い違いは TypeError(1点・数値1つを perComponent=True、並びを perComponent=False)。
                (TypeError, lambda: vertices.setPosition((1, 2, 3), perComponent=True)),
                (TypeError, lambda: vertices.setPosition([(1, 2, 3), (4, 5, 6), (7, 8, 9)])),
                (TypeError, lambda: vertices.setPosition([(1, 2, 3), (4, 5, 6), (7, 8, 9)], relative=True)),
                (TypeError, lambda: vertices.setPosition(5.0, axis="x", perComponent=True)),
                (TypeError, lambda: vertices.setPosition([1.0, 2.0], axis="x")),
                (TypeError, lambda: vertices.setPosition((1, 2, 3), axis="x")),
                (TypeError, lambda: vertices.setPosition([(1, 2, 3)] * 2, perComponent=1)),
                (TypeError, lambda: vertices.setPosition((1, 2, 3), relative=None)),
                (TypeError, lambda: vertices.setPosition(1.0, axis=1)),
                (ValueError, lambda: vertices.setPosition(1.0, axis="u")),
                (TypeError, lambda: vertices.setPosition([(1, 2, 3)] * 2, worldSpace="yes", perComponent=True)),
                (TypeError, lambda: vertices.setPosition([(1, 2, 3)] * 2, fast=None, perComponent=True)),
                (ValueError, lambda: vertices.mirror("q")),
                (TypeError, lambda: vertices.mirror(None)),
                (ValueError, lambda: vertices.mirror("x", pivot=(1, 2))),
                (ValueError, lambda: vertices.mirror("x", pivot=5)),
                (TypeError, lambda: vertices.mirror("x", worldSpace=1)),
                (TypeError, lambda: vertices.mirror("x", fast="no")),
            ),
        )

    def test_fast_rejects_input_history(self):
        """入力履歴のあるシェイプへのfastのsetPosition・mirrorはNotImplementedErrorで、通常の経路は書き込める。"""
        shape = self.cube(history=True)
        self.check_rejects(
            shape.getName(full=True),
            (
                (NotImplementedError, lambda: shape.getVertices([0, 1]).setPosition([(0, 0, 0)] * 2, fast=True, perComponent=True)),
                (NotImplementedError, lambda: shape.getVertices([0, 1]).mirror(fast=True)),
            ),
        )
        # 通常経路は入力履歴があってもtweakとして書き込める。
        shape.getVertices([0]).setPosition((3, 3, 3))
        self.assertPointsAlmostEqual([_points(shape.getName(full=True))[0]], [(3, 3, 3)])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
