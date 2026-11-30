"""UVからの頂点番号合わせと形状維持・Undoを実Mayaで検証する。"""

import sys
import unittest
import uuid
from unittest import mock

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib


class MeshReorderTest(unittest.TestCase):
    def setUp(self):
        self.before = set(cmds.ls(long=True))
        cmds.undoInfo(state=True)
        self.reference = mlib.getNode(cmds.polyCube(ch=False)[0]).getShape()
        source = self.reference.mfn()
        self.permutation = [3, 6, 0, 7, 1, 5, 2, 4]
        points = source.getPoints()
        target_points = om2.MPointArray(points)
        for old, new in enumerate(self.permutation):
            point = points[old]
            target_points[new] = om2.MPoint(point.x * 2, point.y + old * 0.2, point.z)
        counts, connects = source.getVertices()
        fn = om2.MFnMesh()
        transform = fn.create(target_points, counts, [self.permutation[v] for v in connects])
        self.target = mlib.getNode(om2.MFnDagNode(transform).fullPathName()).getShape()
        fn = self.target.mfn()
        fn.setUVs(*source.getUVs("map1"), uvSet="map1")
        fn.assignUVs(*source.getAssignedUVs("map1"), uvSet="map1")

    def tearDown(self):
        for name in sorted(set(cmds.ls(long=True)) - self.before, key=len, reverse=True):
            if cmds.objExists(name):
                cmds.delete(name)

    def snapshot(self):
        fn = self.target.mfn()
        return ([tuple(p) for p in fn.getPoints()], tuple(fn.getVertices()[1]), tuple(fn.getUVs()[0]), tuple(fn.getAssignedUVs()[1]))

    def set_matching_positions(self, offset=0):
        points = self.reference.mfn().getPoints()
        for source, target in enumerate(self.permutation):
            p = self.target.mfn().getPoint(target)
            points[source] = om2.MPoint(p.x - offset, p.y, p.z)
        self.reference.mfn().setPoints(points)

    def test_position_preserves_different_uvs_and_undo(self):
        """method="position"のreorderVerticesは、UVが基準と違っても位置で頂点を並べ替えてUVを保ち、UndoとRedoができる。"""
        self.set_matching_positions()
        fn = self.target.mfn()
        u, v = fn.getUVs()
        fn.setUVs([x * 2 + 1 for x in u], [y * 3 - 1 for y in v])
        before = self.snapshot()
        self.assertIsNone(self.target.reorderVertices(self.reference, method="position", uvSet=None))
        after = self.snapshot()
        self.assertEqual(after[0], [before[0][i] for i in self.permutation])
        self.assertEqual(after[2:], before[2:])
        cmds.undo()
        self.assertEqual(self.snapshot(), before)
        cmds.redo()
        self.assertEqual(self.snapshot(), after)

    def test_position_world_space_and_alias(self):
        """移動したメッシュはローカルの位置では合わずValueErrorになり、worldSpace=Trueなら並べ替えられ、fast=TrueはUndoに残さない。"""
        self.set_matching_positions(offset=-5)
        transform = cmds.listRelatives(self.target.getName(full=True), parent=True, fullPath=True)[0]
        cmds.setAttr(transform + ".translateX", 5)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference, method="position")
        previous = cmds.undoInfo(q=True, undoName=True)
        self.target.reorderVertices(self.reference, method="position", worldSpace=True, fast=True)
        self.assertEqual(self.snapshot()[0], [before[0][i] for i in self.permutation])
        self.assertEqual(self.snapshot()[2:], before[2:])
        self.assertEqual(cmds.undoInfo(q=True, undoName=True), previous)
        self.assertEqual(cmds.getAttr(transform + ".translateX"), 5)

    def test_position_tolerance_and_ambiguity(self):
        """位置のずれがtoleranceを超えるとValueErrorで何も変えず、範囲内なら並べ替え、全頂点が同じ位置のメッシュもValueErrorになる。"""
        self.set_matching_positions(offset=0.125)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference, method="position", tolerance=0.1)
        self.assertEqual(self.snapshot(), before)
        self.target.reorderVertices(self.reference, method="position", tolerance=0.13)
        self.assertEqual(self.snapshot()[0], [before[0][i] for i in self.permutation])
        for mesh in (self.reference, self.target):
            mesh.mfn().setPoints([om2.MPoint(0, 0, 0)] * 8)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference, method="position", tolerance=0)
        self.assertEqual(self.snapshot(), before)

    def test_match_flags_validation(self):
        """reorderVerticesは、知らないmethod・bool以外のworldSpaceやws・worldSpaceとwsの同時指定を例外にし、メッシュを変えない。"""
        before = self.snapshot()
        for kwargs in ({"method": "nearest"}, {"method": True}, {"worldSpace": 1}, {"ws": 1}, {"worldSpace": True, "ws": True}):
            with self.assertRaises((ValueError, TypeError)):
                self.target.reorderVertices(self.reference, **kwargs)
        self.assertEqual(self.snapshot(), before)

    def test_reorder_preserves_geometry_uv_undo_redo(self):
        """既定(UVで照らし合わせる)のreorderVerticesは値を返さず、頂点番号を基準に揃えて形状とUVを保ち、UndoとRedoができる。"""
        before = self.snapshot()
        expected = [before[0][i] for i in self.permutation]
        self.assertIsNone(self.target.reorderVertices(self.reference))
        after = self.snapshot()
        self.assertEqual(after[0], expected)
        self.assertEqual(after[1], tuple(self.reference.mfn().getVertices()[1]))
        self.assertEqual(after[2:], before[2:])
        cmds.undo()
        self.assertEqual(self.snapshot(), before)
        cmds.redo()
        self.assertEqual(self.snapshot(), after)

    def test_fast_and_idempotent(self):
        """fast=TrueのreorderVerticesはcmdsのconnectAttrとcreateNodeを呼ばずUndoにも残さず、並べ替え済みのメッシュにもう一度呼んでも変わらない。"""
        previous = cmds.undoInfo(q=True, undoName=True)
        with mock.patch.object(cmds, "connectAttr", side_effect=AssertionError), mock.patch.object(cmds, "createNode", side_effect=AssertionError):
            self.target.reorderVertices(self.reference, fast=True)
        self.assertEqual(cmds.undoInfo(q=True, undoName=True), previous)
        before = self.snapshot()
        self.target.reorderVertices(self.reference)
        self.assertEqual(self.snapshot(), before)

    def test_failure_rolls_back_without_temporary_nodes(self):
        """途中のconnectAttrが失敗すると、reorderVerticesはメッシュを元に戻し、一時的なノードを残さない。"""
        before = self.snapshot()
        nodes = set(cmds.ls(long=True))
        with mock.patch.object(cmds, "connectAttr", side_effect=RuntimeError("injected failure")):
            with self.assertRaises(RuntimeError):
                self.target.reorderVertices(self.reference)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(set(cmds.ls(long=True)), nodes)

    def test_named_uv_set(self):
        """uvSetに名前を渡すとそのUVセットで照らし合わせ、並べ替えた後もUVセットの名前が残る。"""
        for mesh in (self.reference, self.target):
            cmds.polyUVSet(mesh.getName(full=True), rename=True, uvSet="map1", newUVSet="matchUV")
        self.target.reorderVertices(self.reference, uvSet="matchUV")
        self.assertEqual(self.target.mfn().getUVSetNames(), ("matchUV",))

    def test_validation_before_changes(self):
        """負・bool・非有限のtolerance、無いuvSet、UVがすべて同じメッシュはValueErrorになり、メッシュを変えない。"""
        before = self.snapshot()
        for tolerance in (-1, True, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                self.target.reorderVertices(self.reference, tolerance=tolerance)
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference, uvSet="missing")
        self.assertEqual(self.snapshot(), before)
        fn = self.target.mfn()
        u, v = fn.getUVs()
        fn.setUVs([0] * len(u), [0] * len(v))
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)
        self.assertEqual(self.snapshot(), before)

    def test_reference_input_rejected_before_change(self):
        """基準のメッシュが不正(空のuvSet・シェイプが2つ・メッシュ以外・数の違い・フェース無し)なら何も変えずに例外。"""
        before = self.snapshot()
        two_shapes = cmds.polyCube(ch=False)[0]
        extra = cmds.polyCube(ch=False)[0]
        cmds.parent(cmds.listRelatives(extra, shapes=True, fullPath=True)[0], two_shapes, shape=True, relative=True)
        curve = cmds.curve(degree=1, point=[(0, 0, 0), (1, 0, 0)])
        plane = cmds.polyPlane(ch=False)[0]
        empty = [mlib.getNode(om2.MFnDagNode(om2.MFnMesh().create(om2.MPointArray(), [], [])).fullPathName()).getShape() for _ in range(2)]
        for label, reference, kwargs, error in (
            ("empty uvSet", self.reference, {"uvSet": ""}, ValueError),
            ("two shapes", two_shapes, {}, ValueError),
            ("curve", curve, {}, TypeError),
            ("counts", plane, {}, ValueError),
        ):
            with self.subTest(label=label):
                with self.assertRaises(error):
                    self.target.reorderVertices(reference, **kwargs)
                self.assertEqual(self.snapshot(), before)
        with self.assertRaises(ValueError):
            empty[0].reorderVertices(empty[1], method="position")

    def test_uv_set_type_rejected_with_type_error(self):
        """uvSetにstr以外を渡すとTypeError(method="position"でも)。"""
        for method in ("uv", "position"):
            with self.subTest(method=method), self.assertRaises(TypeError):
                self.target.reorderVertices(self.reference, uvSet=1, method=method)

    def test_reversed_winding_and_duplicate_positions_rejected(self):
        """位置は合っても面の巻き方向が逆、または2頂点が同じ基準頂点に当たるならValueError。"""
        self.set_matching_positions()
        reversed_mesh = mlib.getNode(cmds.polyCube(ch=False)[0]).getShape()
        reversed_mesh.mfn().setPoints(self.reference.mfn().getPoints())
        cmds.polyNormal(reversed_mesh.getName(full=True), normalMode=0, constructionHistory=False)
        with self.assertRaises(ValueError):
            reversed_mesh.reorderVertices(self.reference, method="position")
        fn = self.target.mfn()
        fn.setPoint(1, fn.getPoint(0))
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference, method="position")
        self.assertEqual(self.snapshot(), before)

    def test_missing_and_non_finite_data_rejected(self):
        """UVの無いメッシュ・UVや位置に非有限な値があるメッシュは、照らし合わせる前にValueError。"""
        source = self.reference.mfn()
        counts, connects = source.getVertices()
        without_uv = mlib.getNode(om2.MFnDagNode(om2.MFnMesh().create(source.getPoints(), counts, connects)).fullPathName()).getShape()
        with self.assertRaises(ValueError):
            without_uv.reorderVertices(self.reference)
        fn = self.target.mfn()
        u, v = fn.getUVs()
        u = list(u)
        u[0] = float("nan")
        fn.setUVs(u, list(v))
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)
        fn.setPoint(0, om2.MPoint(float("nan"), 0, 0))
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference, method="position")

    def test_isolated_vertex_and_blind_data_rejected(self):
        """どの面にも属さない頂点はUVで照らし合わせられず、ブラインドデータのあるメッシュは作り直せないのでValueError。"""
        source = self.reference.mfn()
        counts, connects = source.getVertices()
        meshes = []
        for _ in range(2):
            points = om2.MPointArray(source.getPoints())
            points.append(om2.MPoint(9, 9, 9))
            mesh = mlib.getNode(om2.MFnDagNode(om2.MFnMesh().create(points, counts, connects)).fullPathName()).getShape()
            fn = mesh.mfn()
            fn.setUVs(*source.getUVs("map1"), uvSet="map1")
            fn.assignUVs(*source.getAssignedUVs("map1"), uvSet="map1")
            meshes.append(mesh)
        self.assertEqual(meshes[0].getNumVertices(), source.numVertices + 1)
        with self.assertRaisesRegex(ValueError, "孤立した頂点"):
            meshes[1].reorderVertices(meshes[0], method="uv")
        type_id = 70000 + int(uuid.uuid4().hex[:4], 16)
        long_name = "mlibReorderBlind" + uuid.uuid4().hex[:6]
        cmds.blindDataType(id=type_id, dataType="int", longDataName=long_name, shortDataName=long_name[-6:])
        name = self.target.getName(full=True)
        cmds.polyBlindData(name + ".vtx[0]", typeId=type_id, associationType="vertex", longDataName=long_name, intData=1)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)
        self.assertEqual(self.snapshot(), before)

    def test_undo_disabled_locked_and_component_sets_rejected(self):
        """Undoが無効な通常の処理はRuntimeError、ロックしたメッシュもRuntimeError、頂点のセットがあればValueError。"""
        before = self.snapshot()
        cmds.undoInfo(state=False)
        try:
            with self.assertRaises(RuntimeError):
                self.target.reorderVertices(self.reference)
        finally:
            cmds.undoInfo(state=True)
        self.assertEqual(self.snapshot(), before)
        name = self.target.getName(full=True)
        cmds.lockNode(name, lock=True)
        try:
            with self.assertRaises(RuntimeError):
                self.target.reorderVertices(self.reference, fast=True)
        finally:
            cmds.lockNode(name, lock=False)
        self.assertEqual(self.snapshot(), before)
        component_set = cmds.sets(name + ".vtx[0:2]")
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)
        cmds.delete(component_set)
        self.assertEqual(self.snapshot(), before)

    def test_history_rejected(self):
        """コンストラクションヒストリーのあるメッシュのreorderVerticesはValueErrorになる。"""
        source = mlib.getNode(cmds.polyCube(ch=True)[0]).getShape()
        with self.assertRaises(ValueError):
            source.reorderVertices(self.target)

    def test_tolerance_and_face_topology(self):
        """UVがわずかにずれたメッシュはtolerance=0でValueErrorになり、ずれより大きいtoleranceなら並べ替えられる。"""
        fn = self.target.mfn()
        u, v = fn.getUVs()
        fn.setUVs([value + 0.00001 for value in u], v)
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference, tolerance=0)
        self.assertEqual(self.snapshot(), before)
        self.target.reorderVertices(self.reference, tolerance=0.0001)
        self.assertEqual(self.snapshot()[0], [before[0][i] for i in self.permutation])

    def test_locked_and_instanced_rejected(self):
        """outMeshをロックしたメッシュのreorderVerticesはRuntimeError、インスタンスのあるメッシュはValueErrorになる。"""
        before = self.snapshot()
        cmds.setAttr(self.target.getName(full=True) + ".outMesh", lock=True)
        with self.assertRaises(RuntimeError):
            self.target.reorderVertices(self.reference)
        cmds.setAttr(self.target.getName(full=True) + ".outMesh", lock=False)
        self.assertEqual(self.snapshot(), before)
        cmds.instance(cmds.listRelatives(self.target.getName(full=True), parent=True, fullPath=True)[0])
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)

    def test_materials_normals_multiple_uvs(self):
        """reorderVerticesはフェースごとのマテリアル・ロックした法線・2つめのUVセット・現在のUVセットを保ち、UndoとRedoでも保つ。"""
        name = self.target.getName(full=True)
        cmds.sets(name + ".f[0:2]", e=True, forceElement="initialShadingGroup")
        cmds.polyUVSet(name, copy=True, uvSet="map1", newUVSet="secondUV")
        cmds.polyUVSet(name, currentUVSet=True, uvSet="secondUV")
        fn = self.target.mfn()
        vertex = fn.getPolygonVertices(0)[0]
        fn.setFaceVertexNormal(om2.MVector(1, 0, 0), 0, vertex)
        fn.lockFaceVertexNormals([0], [vertex])
        before = self.snapshot()
        uv = (tuple(fn.getUVs("secondUV")[0]), tuple(fn.getAssignedUVs("secondUV")[1]))
        materials = self.target.getShadingEngines(perFace=True)
        normals = [tuple(n) for i in range(fn.numPolygons) for n in fn.getFaceVertexNormals(i)]
        self.target.reorderVertices(self.reference)
        fn = self.target.mfn()
        self.assertEqual(self.snapshot()[0], [before[0][i] for i in self.permutation])
        self.assertEqual(self.target.getShadingEngines(perFace=True), materials)
        self.assertEqual((tuple(fn.getUVs("secondUV")[0]), tuple(fn.getAssignedUVs("secondUV")[1])), uv)
        self.assertEqual(fn.currentUVSetName(), "secondUV")
        after_normals = [tuple(n) for i in range(fn.numPolygons) for n in fn.getFaceVertexNormals(i)]
        for a, b in zip(normals, after_normals):
            for x, y in zip(a, b):
                self.assertAlmostEqual(x, y, places=6)
        cmds.undo()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.target.getShadingEngines(perFace=True), materials)
        cmds.redo()
        self.assertEqual(self.target.getShadingEngines(perFace=True), materials)
        self.assertEqual(self.target.mfn().currentUVSetName(), "secondUV")

    def test_fast_with_tweaks_materials_and_uvs(self):
        """頂点を動かしたtweakのあるメッシュは通常の経路でNotImplementedErrorになり、fast=TrueならマテリアルとUVセットを保って並べ替える。"""
        name = self.target.getName(full=True)
        cmds.sets(name + ".f[0:2]", e=True, forceElement="initialShadingGroup")
        cmds.polyUVSet(name, copy=True, uvSet="map1", newUVSet="secondUV")
        cmds.polyUVSet(name, currentUVSet=True, uvSet="secondUV")
        cmds.move(0.3, 0, 0, name + ".vtx[0]", r=True)
        before = self.snapshot()
        materials = self.target.getShadingEngines(perFace=True)
        with self.assertRaises(NotImplementedError):
            self.target.reorderVertices(self.reference)
        self.assertEqual(self.snapshot(), before)
        self.target.reorderVertices(self.reference, fast=True)
        self.assertEqual(self.snapshot()[0], [before[0][i] for i in self.permutation])
        self.assertEqual(self.target.getShadingEngines(perFace=True), materials)
        self.assertEqual(self.target.mfn().getUVSetNames(), ("map1", "secondUV"))
        self.assertEqual(self.target.mfn().currentUVSetName(), "secondUV")

    def test_ambiguous_uv_rejected(self):
        """基準と対象の両方でUVがすべて同じ値だと対応を決められず、reorderVerticesはValueErrorでメッシュを変えない。"""
        for mesh in (self.reference, self.target):
            fn = mesh.mfn()
            u, v = fn.getUVs()
            fn.setUVs([0] * len(u), [0] * len(v))
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)
        self.assertEqual(self.snapshot(), before)

    def test_downstream_and_color_data_rejected(self):
        """outMeshに出力の接続があるメッシュと、カラーセットを持つメッシュのreorderVerticesはValueErrorになる。"""
        destination = cmds.createNode("mesh")
        cmds.connectAttr(self.target.getName(full=True) + ".outMesh", destination + ".inMesh")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)
        self.assertEqual(self.snapshot(), before)
        cmds.disconnectAttr(self.target.getName(full=True) + ".outMesh", destination + ".inMesh")
        cmds.polyColorSet(self.target.getName(full=True), create=True, colorSet="colors")
        with self.assertRaises(ValueError):
            self.target.reorderVertices(self.reference)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
