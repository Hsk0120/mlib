"""選択の分類・名前変更追跡・欠落・Undo/RedoをMayaで検証する。

あわせて次も確かめる。

- mlib.common の公開APIの約束を固定する仕様テスト(担当D)。
- コンポーネント・Selectionの読みやすいrepr、Selection.getItems・getChannelBoxPlugsの仕様テスト。
- スキンのウェイト編集向けの照会・編集の契約を固定する。
"""

import math
import sys
import unittest
import uuid
from unittest import mock

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.common import selection as selection_module
from mlib.common.environment import Environment
from mlib.common.selection import Selection
from mlib.components import Edges, Vertex, Vertices
from mlib.nodes import Node, SkinCluster
from mlib.plugs import Plug, Plugs


class SelectionTest(unittest.TestCase):
    def setUp(self):
        self.ns = "mlibSelection_" + uuid.uuid4().hex
        cmds.namespace(add=self.ns)
        self.mesh = cmds.polyCube(name=self.ns + ":mesh")[0]
        self.joint = cmds.createNode("joint", name=self.ns + ":joint")

    def tearDown(self):
        cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)

    def test_capture_mixed_and_snapshot(self):
        """captureはノードと頂点の混ざった選択を保持し、selectで選び直せて、Undo・Redoで選択が戻る。"""
        cmds.select([self.joint, self.mesh + ".vtx[1:3]"], replace=True)
        selection = mlib.Selection.capture()
        cmds.select(clear=True)
        self.assertEqual(len(selection), 4)
        self.assertEqual(len(selection.getNodes(type="joint")), 1)
        self.assertEqual(selection.getComponents()[0].indices, (1, 2, 3))
        self.assertEqual(len(selection.getOwners()), 2)
        self.assertEqual(len(selection.filter(type="vtx")), 3)
        selection.select()
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 4)
        cmds.undo()
        self.assertEqual(cmds.ls(selection=True), [])
        cmds.redo()
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 4)

    def test_rename_and_missing_validation(self):
        """selectは名前の変更に追従し、削除された対象は既定で飛ばし、missing="error"ならRuntimeError、不正なmissingはValueError。"""
        selection = Selection([self.joint, self.mesh + ".f[0]"])
        renamed = cmds.rename(self.joint, self.ns + ":renamed")
        selection.select()
        self.assertIn(renamed, cmds.ls(selection=True))
        cmds.delete(self.mesh)
        cmds.select(clear=True)
        with self.assertRaises(RuntimeError):
            selection.select(onMissing="error")
        self.assertEqual(cmds.ls(selection=True), [])
        selection.select()
        self.assertEqual(cmds.ls(selection=True), [renamed])
        with self.assertRaises(ValueError):
            selection.select(onMissing="invalid")

    def test_plug_reference_and_delete(self):
        """getPlugsはアトリビュートの名前の変更に追従し、削除後は空になり、select(missing="error")はRuntimeError。"""
        cmds.addAttr(self.joint, longName="amount", attributeType="double")
        selection = Selection([self.joint + ".amount"])
        self.assertEqual(len(selection.getPlugs()), 1)
        self.assertEqual(len(selection.filter(type="plug")), 1)
        cmds.renameAttr(self.joint + ".amount", "renamed")
        self.assertTrue(selection.getPlugs()[0].getName(full=True).endswith(".renamed"))
        cmds.deleteAttr(self.joint + ".renamed")
        self.assertEqual(selection.getPlugs(), [])
        with self.assertRaises(RuntimeError):
            selection.select(onMissing="error")

    def test_add_remove_and_empty(self):
        """selectのadd・deselectは今の選択へ足す・外すで、どちらもUndoで戻り、空のSelectionのselectは選択を空にする。"""
        selection = Selection(self.joint)
        cmds.select(self.mesh)
        selection.select(add=True)
        self.assertIn(self.joint, cmds.ls(selection=True))
        cmds.undo()
        self.assertEqual(cmds.ls(selection=True), [self.mesh])
        cmds.redo()
        selection.select(deselect=True)
        self.assertEqual(cmds.ls(selection=True), [self.mesh])
        cmds.undo()
        self.assertIn(self.joint, cmds.ls(selection=True))
        Selection().select()
        self.assertEqual(cmds.ls(selection=True), [])

    def test_component_kinds_and_objectset(self):
        """Selectionはエッジ・フェース・UV・CVの範囲名を要素ごとに展開し、objectSetは名前のまま選択できる。"""
        curve = cmds.curve(name=self.ns + ":curve", degree=1, point=[(0, 0, 0), (1, 0, 0)])
        for suffix in ("e[0:1]", "f[0:1]", "map[0:1]"):
            selection = Selection(self.mesh + "." + suffix)
            self.assertEqual(len(selection), 2)
            self.assertEqual(len(selection.getComponents()), 1)
        self.assertEqual(len(Selection(curve + ".cv[*]")), 2)
        name = cmds.sets(self.mesh, name=self.ns + ":set")
        Selection(name).select()
        self.assertEqual(cmds.ls(selection=True), [name])

    def test_instanced_path_preserved(self):
        """インスタンスのパスで作った頂点のSelectionは、selectでそのインスタンスのパスを選ぶ。"""
        instance = cmds.instance(self.mesh, name=self.ns + ":instance")[0]
        selection = Selection(instance + ".vtx[0]")
        selection.select()
        self.assertIn(instance, cmds.ls(selection=True, long=True)[0])


def _maya_year():
    """現在のMayaの年版を cmds から独立に求める。

    Returns:
        int: 2027などの年版。
    """
    return int(str(cmds.about(version=True)).split(".")[0])


class SelectionSpecTest(unittest.TestCase):
    """Selectionの展開・重複除去・選択反映・Undoを固定する。"""

    def setUp(self):
        """一時名前空間に立方体とtransformを作り、選択を保存する。"""
        self.ns = "mlibSpecDSel_" + uuid.uuid4().hex[:8]
        cmds.namespace(add=self.ns)
        self.mesh = cmds.polyCube(name=self.ns + ":mesh", constructionHistory=False)[0]
        self.node = cmds.createNode("transform", name=self.ns + ":node")
        self.previous = cmds.ls(selection=True, long=True)

    def tearDown(self):
        """選択を戻し、一時名前空間を削除する。"""
        cmds.select(clear=True)
        cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)
        existing = [name for name in self.previous if cmds.objExists(name)]
        if existing:
            cmds.select(existing, replace=True)

    def test_empty_and_duplicates(self):
        """空の集合は長さ0。同じ完全名は最初の1件だけを保持する。"""
        self.assertEqual(len(Selection()), 0)
        selection = Selection([self.node, Node(self.node), "|" + self.node])
        self.assertEqual(len(selection), 1)
        self.assertIsInstance(selection[0], Node)

    def test_ranges_expand_and_slices_are_tuples(self):
        """範囲名は単体コンポーネントへ展開し、sliceはtuple、itemsは独立したlist。"""
        selection = Selection(self.mesh + ".vtx[2:4]")
        self.assertEqual(len(selection), 3)
        self.assertTrue(all(isinstance(item, Vertex) for item in selection))
        self.assertEqual([item.index for item in selection], [2, 3, 4])
        self.assertIsInstance(selection[0:2], tuple)
        items = selection.getItems()
        items.clear()
        self.assertEqual(len(selection), 3)
        self.assertIsInstance(selection[-1], Vertex)

    def test_mixed_items_and_owner(self):
        """ノード・アトリビュート・コンポーネントを保持順で持ち、所有ノードは重複を除く。"""
        selection = Selection([self.node, self.node + ".tx", self.mesh + ".f[0]", self.mesh + ".vtx[0]"])
        self.assertEqual(len(selection), 4)
        self.assertIsInstance(selection[1], Plug)
        self.assertEqual(len(selection.getPlugs()), 1)
        self.assertEqual(len(selection.getComponents()), 2)
        owners = [owner.getName() for owner in selection.getOwners()]
        self.assertEqual(len(owners), 2)
        self.assertEqual(len(selection.filter("plug")), 1)
        self.assertEqual(len(selection.filter("vertex")), len(selection.filter("vtx")))
        self.assertEqual(len(selection.filter("transform")), 1)

    def test_accepts_api_objects_and_selection(self):
        """MObject・MDagPath・MPlug・MSelectionList(DGノードを含む)・Selectionを受け付け、名前で受けた場合と同じになる。"""
        lookup = om2.MSelectionList()
        lookup.add(self.node)
        lookup.add("time1")
        lookup.add(self.node + ".tx")
        dag_path = lookup.getDagPath(0)
        time_object = lookup.getDependNode(1)
        selection = Selection([dag_path, time_object, lookup.getPlug(2)])
        self.assertIs(type(selection[1]), type(Node("time1")))
        self.assertIsInstance(selection[2], Plug)
        self.assertEqual(selection[0].getName(full=True), cmds.ls(self.node, long=True)[0])
        self.assertEqual(selection[1].getName(), "time1")
        self.assertEqual(str(selection[2]), str(mlib.getPlug(self.node + ".tx")))
        from_list = Selection(lookup)
        self.assertEqual([str(item) for item in from_list], [str(item) for item in selection])
        nested = Selection([selection, self.mesh])
        self.assertEqual(len(nested), 4)
        self.assertEqual([str(item) for item in nested][:3], [str(item) for item in selection])

    def test_filter_skips_deleted_items(self):
        """filterは削除された対象を除き、元の選択は変えない。"""
        other = cmds.createNode("transform", name=self.ns + ":other")
        selection = Selection([self.node, other, self.mesh + ".vtx[0]"])
        cmds.delete(other)
        filtered = selection.filter("transform")
        self.assertEqual([item.getName() for item in filtered], [self.node])
        self.assertEqual(len(selection), 3)
        self.assertEqual(len(selection.filter("joint")), 0)

    def test_owners_skip_deleted_items(self):
        """getOwnersは削除されたノード・アトリビュートを除き、残りの持ち主は cmds.ls の完全名と一致する。"""
        other = cmds.createNode("transform", name=self.ns + ":ownerGone")
        cmds.addAttr(self.node, longName="mlibGone", attributeType="double")
        selection = Selection([other, self.node + ".mlibGone", self.mesh + ".vtx[0]"])
        self.assertEqual(len(selection.getOwners()), 3)
        cmds.delete(other)
        cmds.deleteAttr(self.node + ".mlibGone")
        owners = selection.getOwners()
        shape = cmds.listRelatives(self.mesh, shapes=True, fullPath=True)[0]
        self.assertEqual([owner.getName(full=True) for owner in owners], [shape])

    def test_capture_is_a_snapshot(self):
        """captureは現在選択を取得時点の順で保持し、その後の選択変更に追従しない。"""
        cmds.select(self.node, self.mesh + ".vtx[1]", replace=True)
        captured = Selection.capture()
        cmds.select(clear=True)
        self.assertEqual(len(captured), 2)
        self.assertIsInstance(captured[0], Node)
        self.assertIsInstance(captured[1], Vertex)
        captured.select()
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 2)

    def test_unsupported_item_is_rejected(self):
        """非対応型はTypeError、存在しない名前はRuntimeError。"""
        with self.assertRaises(TypeError):
            Selection([5])
        with self.assertRaises(RuntimeError):
            Selection([self.ns + ":missing"])

    def test_select_modes_and_undo(self):
        """置き換え・add・deselectで選択を変え、1回のUndoで直前の選択へ戻る。"""
        cmds.select(self.node, replace=True)
        Selection(self.mesh).select(add=True)
        self.assertEqual(len(cmds.ls(selection=True)), 2)
        Selection(self.node).select(deselect=True)
        self.assertEqual(cmds.ls(selection=True), [self.mesh])
        cmds.undo()
        self.assertEqual(len(cmds.ls(selection=True)), 2)
        Selection().select()
        self.assertEqual(cmds.ls(selection=True), [])
        Selection().select(add=True)
        self.assertEqual(cmds.ls(selection=True), [])

    def test_select_validation(self):
        """add・deselectの不正(bool以外・同時指定)はTypeError、missingの不正はValueError。missing=errorは変更前に失敗する。"""
        selection = Selection([self.node])
        with self.assertRaises(TypeError):
            selection.select(add=1)
        with self.assertRaises(TypeError):
            selection.select(add=True, deselect=True)
        with self.assertRaises(TypeError):
            selection.select(mode="add")
        with self.assertRaises(ValueError):
            Selection().select(onMissing="ignore")
        cmds.select(self.mesh, replace=True)
        cmds.delete(self.node)
        with self.assertRaises(RuntimeError):
            selection.select(onMissing="error")
        self.assertEqual(cmds.ls(selection=True), [self.mesh])
        self.assertEqual(selection.getNodes(), [])
        self.assertEqual(len(selection), 1)


class _Case(NamespaceCase):
    PREFIX = "mlibSpecRepr_"

    def setUp(self):
        super().setUp()
        transform = cmds.polyCube(name=self.name("box"), constructionHistory=False)[0]
        self.mesh = mlib.getNode(cmds.listRelatives(transform, shapes=True, fullPath=True)[0])
        self.mesh_name = self.mesh.getName()


class SelectionReadableReprTest(_Case):
    def test_repr_and_get_items(self):
        """Selectionのreprは要素のreprを並べて多いときは省略と件数を付け、getItemsは独立したlistを返す。"""
        transform = self.mesh.getParent()
        plug = transform.getPlug("translateX")
        selection = Selection([transform, Vertex(self.mesh, 1), plug])
        self.assertEqual(repr(selection), f"Selection([{transform!r}, Vertex('{self.mesh_name}.vtx[1]'), {plug!r}])")
        items = selection.getItems()
        self.assertFalse(hasattr(selection, "items"))
        self.assertEqual(items, [transform, Vertex(self.mesh, 1), plug])
        items.append("extra")
        self.assertEqual(len(selection), 3)
        self.assertEqual(repr(Selection()), "Selection([])")
        many = Selection([Vertices(self.mesh), Edges(self.mesh)])
        text = repr(many)
        self.assertTrue(text.startswith("Selection([Vertex("))
        self.assertTrue(text.endswith(", ...], count=20)"))
        self.assertEqual(text.count("Vertex("), 8)
        self.assertEqual(text.count("Edge("), 2)

    @unittest.skipUnless(cmds.about(batch=True), "Batch-only empty result")
    def test_channel_box_plugs_are_empty_in_batch(self):
        """バッチモードではSelection.getChannelBoxPlugsは空を返す。"""
        self.assertEqual(Selection.getChannelBoxPlugs(), [])

    @unittest.skipIf(cmds.about(batch=True), "Requires the Maya GUI channel box")
    def test_channel_box_plugs_match_cmds_in_gui(self):
        """GUIでは、現在のChannel Boxの照会結果から組み立てたPlugと一致する。"""
        name = "mainChannelBox"
        expected = []
        for attributes_flag, objects_flag in selection_module._CHANNEL_BOX_SECTIONS:
            attributes = cmds.channelBox(name, query=True, **{attributes_flag: True}) or []
            for owner in cmds.channelBox(name, query=True, **{objects_flag: True}) or [] if attributes else []:
                expected.extend(mlib.getPlug(owner + "." + attribute).getName(full=True) for attribute in attributes if cmds.objExists(owner + "." + attribute))
        actual = [plug.getName(full=True) for plug in Selection.getChannelBoxPlugs()]
        self.assertEqual(actual, list(dict.fromkeys(expected)))

    def test_channel_box_plugs_from_simulated_channel_box(self):
        """Channel Boxの各区分の選択を、区分の順・選択順のPlugへ変換し、存在しない組合せと重複を除く。"""
        transform = self.mesh.getParent().getName(full=True)
        mesh = self.mesh.getName(full=True)
        other = self.make("transform", "other")
        answers = {
            "selectedMainAttributes": ["ty", "tx"],
            "mainObjectList": [transform, other],
            "selectedShapeAttributes": ["castsShadows", "noSuchAttr"],
            "shapeObjectList": [mesh],
            "selectedHistoryAttributes": None,
            "historyObjectList": [transform],
            "selectedOutputAttributes": ["tx"],
            "outputObjectList": [transform],
        }
        original_about = cmds.about
        original_channel_box = cmds.channelBox
        original_mel = selection_module.mel

        class _Mel:
            @staticmethod
            def eval(command):
                return "mainChannelBox"

        def about(*args, **kwargs):
            if kwargs.get("batch") or kwargs.get("b"):
                return False
            return original_about(*args, **kwargs)

        def channel_box(name, **kwargs):
            if kwargs.get("exists"):
                return True
            for flag, value in answers.items():
                if kwargs.get(flag):
                    return value
            raise AssertionError(kwargs)

        cmds.about = about
        cmds.channelBox = channel_box
        selection_module.mel = _Mel
        try:
            plugs = Selection.getChannelBoxPlugs()
        finally:
            cmds.about = original_about
            cmds.channelBox = original_channel_box
            selection_module.mel = original_mel
        self.assertEqual(
            [plug.getName(full=True) for plug in plugs],
            [mlib.getPlug(name).getName(full=True) for name in (transform + ".ty", transform + ".tx", other + ".ty", other + ".tx", mesh + ".castsShadows")],
        )


class ChannelBoxFallbackTest(_Case):
    """Channel Boxの名前が取れない・Channel Boxが無い・何も選んでいない場合を、代役で確かめる。"""

    def setUp(self):
        super().setUp()
        self.state = {"name": "mlibFakeChannelBox", "exists": True, "queried": []}

        def mel_eval(command):
            if isinstance(self.state["name"], Exception):
                raise self.state["name"]
            return self.state["name"]

        def channel_box(name, **kwargs):
            if kwargs.get("exists"):
                self.state["queried"].append(name)
                return self.state["exists"]
            # どの区分も、何も選んでいない。
            return None

        for patcher in (
            mock.patch.object(Environment, "isBatch", return_value=False),
            mock.patch.object(selection_module.mel, "eval", mel_eval),
            mock.patch.object(cmds, "channelBox", channel_box),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_nothing_selected_is_empty(self):
        """何も選んでいなければ空のPlugs。"""
        plugs = Selection.getChannelBoxPlugs()
        self.assertIsInstance(plugs, Plugs)
        self.assertEqual(len(plugs), 0)
        self.assertEqual(self.state["queried"], ["mlibFakeChannelBox"])

    def test_missing_variable_uses_main_channel_box(self):
        """名前の変数が読めなければmainChannelBoxを調べ、無ければ空。"""
        self.state["name"] = RuntimeError("no variable")
        self.state["exists"] = False
        self.assertEqual(len(Selection.getChannelBoxPlugs()), 0)
        self.assertEqual(self.state["queried"], ["mainChannelBox"])
        self.state["name"] = ""
        self.assertEqual(len(Selection.getChannelBoxPlugs()), 0)


def _distance(first, second):
    """2点の距離(Python 3.7 には math.dist が無いため)。"""
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(first, second)))


class _SkinCase(NamespaceCase):
    """root→mid→tip の chain と、それにバインドした円柱を作る。"""

    def chain(self):
        cmds.select(clear=True)
        self.root = cmds.joint(name=self.name("root"), position=(0, -2, 0))
        self.mid = cmds.joint(name=self.name("mid"), position=(0, 0, 0))
        self.tip = cmds.joint(name=self.name("tip"), position=(0, 2, 0))
        cmds.select(clear=True)
        return [self.root, self.mid, self.tip]

    def skinned(self, max_influences=3):
        joints = self.chain()
        self.mesh = cmds.polyCylinder(name=self.name("geo"), height=4, subdivisionsHeight=8)[0]
        self.skin = SkinCluster(cmds.skinCluster(joints, self.mesh, toSelectedBones=True, maximumInfluences=max_influences)[0])
        cmds.select(clear=True)
        return self.skin

    def raw(self, skin=None):
        skin = skin or self.skin
        return [round(value, 6) for value in skin.getWeights([self.root, self.mid, self.tip])]


class SoftSelectionTest(_SkinCase):
    def tearDown(self):
        cmds.softSelect(softSelectEnabled=self.soft_state)
        super().tearDown()

    def setUp(self):
        super().setUp()
        self.soft_state = cmds.softSelect(query=True, softSelectEnabled=True)

    def test_without_soft_select(self):
        """ソフト選択が無効なら、選んだ頂点を重み1で返す。"""
        cmds.softSelect(softSelectEnabled=False)
        plane = cmds.polyPlane(name=self.name("p"))[0]
        cmds.select(plane + ".vtx[3]", plane + ".vtx[5]")
        result = Selection.getSoftSelection()
        self.assertEqual(list(result.values()), [{3: 1.0, 5: 1.0}])
        self.assertEqual(next(iter(result)), mlib.getNode(plane).getShape())
        cmds.select(clear=True)
        self.assertEqual(Selection.getSoftSelection(), {})

    def test_component_on_transform_path_uses_shape(self):
        """TransformのDAGパスで選んだ頂点も、Shape(Mesh)をキーにして返す。"""
        cmds.softSelect(softSelectEnabled=False)
        plane = cmds.polyPlane(name=self.name("p"))[0]
        lookup = om2.MSelectionList()
        lookup.add(plane)
        component = om2.MFnSingleIndexedComponent().create(om2.MFn.kMeshVertComponent)
        om2.MFnSingleIndexedComponent(component).addElements([1, 2])
        active = om2.MSelectionList()
        active.add((lookup.getDagPath(0), component))
        om2.MGlobal.setActiveSelectionList(active)
        result = Selection.getSoftSelection()
        self.assertEqual(list(result.values()), [{1: 1.0, 2: 1.0}])
        self.assertEqual(next(iter(result)), mlib.getNode(plane).getShape())

    def test_with_soft_select(self):
        """ソフト選択が有効なら、選んだ頂点は1、周りの頂点は0〜1の重みになる。"""
        cmds.softSelect(softSelectEnabled=True, softSelectDistance=0.5, softSelectFalloff=0)
        plane = cmds.polyPlane(name=self.name("p"), subdivisionsX=10, subdivisionsY=10)[0]
        cmds.select(plane + ".vtx[60]")
        weights = next(iter(Selection.getSoftSelection().values()))
        self.assertAlmostEqual(weights[60], 1.0)
        self.assertGreater(len(weights), 1)
        self.assertTrue(all(0.0 < value <= 1.0 for value in weights.values()))


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
