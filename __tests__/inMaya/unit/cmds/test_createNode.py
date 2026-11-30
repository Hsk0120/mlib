"""mlib.createNode(作成の唯一の入口)の約束(仕様)を固定する。

対象: フラグ(長短名・同時指定の拒否・parent の受付型・shared/skipSelect の通常/fast 突き合わせ)、
戻り値の型(実際の nodeType に対応するラッパー。未登録型は Maya の継承に沿う)、未知型の拒否
(unknown ノードを残さない)、fast のロック/参照された親の拒否、1 回の Undo と fast が Undo に
残らないこと、Maya 標準の連番・自動親・名前空間・選択に従うこと、および廃止した作成経路
(``Node.create``・``Node(name, create=True)``・``SkinCluster(x, create=False)``)が無いこと。
Container.create / DagContainer.create の再定義(name 位置引数との互換と members)も確かめる。

期待値は maya.cmds で独立に求める。クラスの同一性には依存せず、``type(node).__name__`` と
``isinstance`` で比べる(動的クラスの生成前後で同じ結果になる)。

あわせて次も確かめる。

- mlib.cmds の7入口(getNode・getPlug・createNode・ls・delete・duplicate・select)の仕様テスト(担当D)。
"""

import os
import sys
import tempfile
import unittest
import uuid

import maya.cmds as cmds

import mlib

mlib.reload()

from mlib.components import Vertex, Vertices
from mlib.nodes import Container, DagContainer, DagNode, Joint, Mesh, Node, SkinCluster, Transform


class _CreateCase(unittest.TestCase):
    """専用の一時名前空間でノードを作り、Undo の設定と選択を元に戻す。"""

    def setUp(self):
        self.ns = "mlibSpecCreateNode_" + uuid.uuid4().hex[:12]
        cmds.namespace(add=self.ns)
        self.undo_state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(state=True)
        self.selection = cmds.ls(selection=True, long=True)

    def tearDown(self):
        for name in cmds.ls(self.ns + ":*", long=True) or []:
            if cmds.objExists(name) and cmds.lockNode(name, query=True, lock=True)[0]:
                cmds.lockNode(name, lock=False)
        if cmds.namespace(exists=self.ns):
            cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)
        cmds.undoInfo(state=self.undo_state)
        cmds.select(self.selection, replace=True) if self.selection else cmds.select(clear=True)

    def name(self, text):
        return self.ns + ":" + text

    def make(self, kind="transform", text="node#", parent=None):
        flags = {"name": self.name(text), "skipSelect": True}
        if parent is not None:
            flags["parent"] = parent
        return cmds.createNode(kind, **flags)

    def nodes(self):
        """一時名前空間内のノードの UUID 集合を返す。"""
        return set(cmds.ls(self.ns + ":*", uuid=True) or [])

    @staticmethod
    def selection_roles(created, seed):
        """作成対象・自動親・既存選択を名前に依存しない役割へ変換する。"""
        roles = {cmds.ls(created, long=True)[0]: "created", cmds.ls(seed, long=True)[0]: "seed"}
        parents = cmds.listRelatives(created, parent=True, fullPath=True) or []
        if parents:
            roles[parents[0]] = "parent"
        return [roles.get(name, name) for name in cmds.ls(selection=True, long=True) or []]


class ResultTypeTest(_CreateCase):
    """戻り値は実際の nodeType に対応するラッパーで、getType は Maya の型名を返す。"""

    def test_registered_types(self):
        """登録型は対応クラス、getType は cmds.nodeType と同じ。"""
        for kind, wrapper in (("transform", Transform), ("joint", Joint), ("mesh", Mesh)):
            for fast in (False, True):
                with self.subTest(kind=kind, fast=fast):
                    node = mlib.createNode(kind, name=self.name(kind + "#"), fast=fast, skipSelect=True)
                    self.assertIs(type(node), wrapper)
                    self.assertEqual(node.getType(), cmds.nodeType(node.getName(full=True)))
                    self.assertEqual(node.getType(), kind)
                    self.assertEqual(Node(node.getName(full=True)), node)

    def test_unregistered_types_follow_maya_inheritance(self):
        """未登録型(airField・network)も unknown にせず、isinstance が Maya の継承に沿う。"""
        for fast in (False, True):
            with self.subTest(fast=fast):
                field = mlib.createNode("airField", name=self.name("field#"), fast=fast, skipSelect=True)
                self.assertEqual(field.getType(), "airField")
                self.assertEqual(field.getType(), cmds.nodeType(field.getName(full=True)))
                self.assertIsInstance(field, Transform)
                self.assertIsInstance(field, DagNode)
                self.assertNotIsInstance(field, Joint)
                self.assertIs(type(field), Node._registry.wrapper_class("airField"))
                self.assertEqual(field.getType(inherited=True), cmds.nodeType(field.getName(full=True), inherited=True))
                network = mlib.createNode("network", name=self.name("net#"), fast=fast, skipSelect=True)
                self.assertEqual(network.getType(), "network")
                self.assertIsInstance(network, Node)
                self.assertNotIsInstance(network, DagNode)
                self.assertIs(type(network), Node._registry.wrapper_class("network"))

    def test_shape_without_parent_returns_shape_with_auto_parent(self):
        """親を省略した shape は shape を返し、getParent は Maya が自動生成した transform。"""
        for fast in (False, True):
            with self.subTest(fast=fast):
                before = set(cmds.ls(uuid=True))
                mesh = mlib.createNode("mesh", name=self.name("meshShape#"), fast=fast)
                self.assertIs(type(mesh), Mesh)
                self.assertEqual(cmds.nodeType(mesh.getName(full=True)), "mesh")
                parent = mesh.getParent()
                self.assertIs(type(parent), Transform)
                self.assertEqual(cmds.listRelatives(mesh.getName(full=True), parent=True, fullPath=True), [parent.getName(full=True)])
                # 自動親は現在の名前空間(ルート)に作られるため、名前空間外の分も含めて 2 つ増える。
                self.assertEqual(len(set(cmds.ls(uuid=True)) - before), 2)
                cmds.delete(parent.getName(full=True))

    def test_version_compatible_type_names_are_created(self):
        """cmds.createNode が受け付ける版の互換名(2027 の addDoubleLinear→addDL 等)は作成できる。"""
        for kind in ("addDoubleLinear", "multDoubleLinear"):
            with self.subTest(kind=kind):
                node = mlib.createNode(kind, name=self.name(kind), skipSelect=True)
                self.assertEqual(node.getType(), cmds.nodeType(self.name(kind)))
                self.assertIn(node.getType(), (kind, kind.replace("DoubleLinear", "DL")))
                self.assertIs(type(node), Node._registry.wrapper_class(node.getType()))


class FlagTest(_CreateCase):
    """長短名・同時指定・parent の受付型・shared/skipSelect の通常/fast 突き合わせ。"""

    def test_long_and_short_names(self):
        """name/n・parent/p・skipSelect/ss・shared/s は同じ意味で Maya へ渡る。"""
        parent = mlib.createNode("transform", name=self.name("parent"), ss=True)
        self.assertEqual(parent.getName(), self.name("parent"))
        for fast in (False, True):
            with self.subTest(fast=fast):
                long_child = mlib.createNode("joint", name=self.name("long#"), parent=parent, skipSelect=True, shared=False, fast=fast)
                short_child = mlib.createNode("joint", n=self.name("short#"), p=parent, ss=True, s=False, fast=fast)
                for child in (long_child, short_child):
                    self.assertIs(type(child), Joint)
                    self.assertEqual(child.getParent(), parent)
                    self.assertEqual(cmds.listRelatives(child.getName(full=True), parent=True, fullPath=True), [parent.getName(full=True)])

    def test_conflicting_flags_and_invalid_type_are_rejected_before_creation(self):
        """長短名の同時指定・fast の非 bool・cmds に無い query/edit は TypeError、type の不正は ValueError。"""
        before = self.nodes()
        for kwargs in (
            dict(name="a", n="b"),
            dict(parent=":", p=":"),
            dict(skipSelect=True, ss=True),
            dict(shared=True, s=True),
            dict(fast=1),
            dict(fast=None),
            dict(query=True),
            dict(q=True),
            dict(edit=True),
            dict(e=True),
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(TypeError):
                    mlib.createNode("transform", name=self.name("rejected"), **kwargs)
        for value in ("", 5, None):
            for fast in (False, True):
                with self.subTest(type=value, fast=fast):
                    with self.assertRaisesRegex(ValueError, "typeは空でない文字列で指定してください"):
                        mlib.createNode(value, fast=fast)
        self.assertEqual(self.nodes(), before)
        self.assertFalse(cmds.objExists(self.name("rejected")))

    def test_parent_accepts_node_references(self):
        """parent は Node・名前・Plug(所有ノード)・MDagPath・MObject・MPlug を受け、所有ノードの下に作る。"""
        parent = Node(self.make("transform", "owner"))
        inputs = (
            ("Node", parent),
            ("str", parent.getName(full=True)),
            ("Plug", parent.getPlug("translateX")),
            ("MDagPath", parent.mpath()),
            ("MObject", parent.mnode()),
            ("MPlug", parent.getPlug("translateX").mplug()),
        )
        for label, value in inputs:
            for fast in (False, True):
                with self.subTest(parent=label, fast=fast):
                    child = mlib.createNode("transform", name=self.name("child#"), parent=value, fast=fast, skipSelect=True)
                    self.assertEqual(child.getParent(), parent)
                    self.assertEqual(cmds.listRelatives(child.getName(full=True), parent=True, fullPath=True), [parent.getName(full=True)])
        # Component は所有シェイプへ解決する。shape は transform の親になれないため fast は Maya が拒否する。
        mesh_transform = cmds.polyCube(name=self.name("cube"), constructionHistory=False)[0]
        mesh = Node(mesh_transform).getShape()
        before = self.nodes()
        with self.assertRaises((RuntimeError, TypeError)):
            mlib.createNode("transform", name=self.name("underShape"), parent=Vertex(mesh, 0), fast=True)
        self.assertEqual(self.nodes(), before)

    def test_parent_validation(self):
        """parent の空文字は ValueError、未解決は RuntimeError、複数対象(Components)は TypeError。何も作らない。"""
        mesh_transform = cmds.polyCube(name=self.name("cube"), constructionHistory=False)[0]
        mesh = Node(mesh_transform).getShape()
        before = self.nodes()
        for fast in (False, True):
            with self.subTest(fast=fast):
                with self.assertRaises(ValueError):
                    mlib.createNode("transform", name=self.name("x"), parent="", fast=fast)
                with self.assertRaises(RuntimeError):
                    mlib.createNode("transform", name=self.name("x"), parent=self.name("missing"), fast=fast)
                with self.assertRaises(TypeError):
                    mlib.createNode("transform", name=self.name("x"), parent=Vertices(mesh, [0, 1]), fast=fast)
                with self.assertRaises(TypeError):
                    mlib.createNode("transform", name=self.name("x"), parent=12, fast=fast)
        self.assertEqual(self.nodes(), before)
        self.assertFalse(cmds.objExists(self.name("x")))

    def test_skip_select_matches_cmds(self):
        """skipSelect の有無による選択は、通常・fast とも cmds.createNode と一致する(自動親を含む)。"""
        seed = self.make("transform", "seed")
        for kind in ("transform", "joint", "multiplyDivide", "mesh"):
            for skip in (False, True):
                cmds.select(seed, replace=True)
                native = cmds.createNode(kind, name=self.name("native#"), skipSelect=skip)
                expected = self.selection_roles(native, seed)
                for fast in (False, True):
                    with self.subTest(kind=kind, skipSelect=skip, fast=fast):
                        cmds.select(seed, replace=True)
                        created = mlib.createNode(kind, name=self.name("wrapped#"), skipSelect=skip, fast=fast)
                        self.assertEqual(self.selection_roles(created.getName(full=True), seed), expected)
                        if kind == "mesh":
                            cmds.delete(created.getParent().getName(full=True))
                if kind == "mesh":
                    cmds.delete(cmds.listRelatives(native, parent=True, fullPath=True))

    def test_shared_returns_existing_node_of_same_type(self):
        """ルート名前空間の shared=True は、同名・同型のノードがあれば通常・fast とも作成せずそのノードを返す。

        cmds.createNode は同名・同型があると作成せず None を返す(ルート名前空間のみ)。mlib はその場合も
        既存ノードのラッパーを返す。
        """
        name = "mlibSpecCreateNodeShared_" + uuid.uuid4().hex[:8]
        existing = Node(cmds.createNode("transform", name=name, skipSelect=True))
        try:
            self.assertIsNone(cmds.createNode("transform", name=name, shared=True, skipSelect=True))
            for fast in (False, True):
                with self.subTest(fast=fast):
                    before = set(cmds.ls(uuid=True))
                    node = mlib.createNode("transform", name=name, shared=True, fast=fast, skipSelect=True)
                    self.assertEqual(node, existing)
                    self.assertIs(type(node), Transform)
                    self.assertEqual(set(cmds.ls(uuid=True)), before)
        finally:
            cmds.delete(name)
        # 同名が無ければ通常どおり作る。
        created = mlib.createNode("transform", name=self.name("newShared"), s=True, ss=True)
        self.assertEqual(created.getName(), self.name("newShared"))

    def test_shared_in_namespace(self):
        """名前空間付きの shared=True は、cmds が既存を再利用せず連番名で作るため通常経路もそれに従う。

        fast は名前で既存の同型ノードを探す近似のため既存ノードを返す(docstring に明記した差)。
        """
        existing = Node(self.make("transform", "nsShared"))
        normal = mlib.createNode("transform", name=self.name("nsShared"), shared=True, skipSelect=True)
        self.assertNotEqual(normal, existing)
        self.assertTrue(normal.getName(short=True).startswith(self.name("nsShared")))
        self.assertEqual(normal.getType(), "transform")
        before = self.nodes()
        fast = mlib.createNode("transform", name=self.name("nsShared"), shared=True, fast=True, skipSelect=True)
        self.assertEqual(fast, existing)
        self.assertEqual(self.nodes(), before)

    def test_shared_with_different_type(self):
        """shared=True で同名ノードの型が違う場合、通常は cmds と同じく連番名で作り、fast は RuntimeError。"""
        self.make("network", "mixed")
        normal = mlib.createNode("transform", name=self.name("mixed"), shared=True, skipSelect=True)
        self.assertIs(type(normal), Transform)
        self.assertNotEqual(normal.getName(), self.name("mixed"))
        self.assertEqual(cmds.nodeType(self.name("mixed")), "network")
        before = self.nodes()
        with self.assertRaisesRegex(RuntimeError, "shared=True"):
            mlib.createNode("transform", name=self.name("mixed"), shared=True, fast=True, skipSelect=True)
        self.assertEqual(self.nodes(), before)

    def test_fast_rejects_unsupported_flags_before_creation(self):
        """fast=True で対応しないフラグは作成前に NotImplementedError。通常は Maya がフラグを判定する。"""
        before = self.nodes()
        with self.assertRaises(NotImplementedError):
            mlib.createNode("transform", name=self.name("x"), fast=True, mlibUnknownFlag=1)
        with self.assertRaises(TypeError):
            mlib.createNode("transform", name=self.name("x"), mlibUnknownFlag=1)
        self.assertEqual(self.nodes(), before)


class RejectionTest(_CreateCase):
    """未知型・ロック/参照された親の拒否と、拒否時に何も残さないこと。"""

    def test_unknown_type_is_rejected_without_leaving_nodes(self):
        """未知の nodeType は通常・fast とも RuntimeError で、unknown ノードを作らず選択も保つ。"""
        keep = self.make("transform", "keepSelected")
        for fast in (False, True):
            with self.subTest(fast=fast):
                cmds.select(keep, replace=True)
                before = set(cmds.ls(type=["unknown", "unknownDag", "unknownTransform"]) or [])
                with self.assertRaisesRegex(RuntimeError, "Mayaにないノード型です: mlibSpecNoSuchType"):
                    mlib.createNode("mlibSpecNoSuchType", name=self.name("unknownNode"), fast=fast)
                self.assertFalse(cmds.objExists(self.name("unknownNode")))
                self.assertEqual(set(cmds.ls(type=["unknown", "unknownDag", "unknownTransform"]) or []), before)
                self.assertEqual(cmds.ls(selection=True), [keep])
        # 通常経路の作成と削除は対になり、Undo しても unknown ノードは現れない。
        cmds.undo()
        self.assertFalse(cmds.objExists(self.name("unknownNode")))

    def test_fast_rejects_locked_parent(self):
        """fast=True でロックされた親は RuntimeError で、ノードを作らない(通常は Maya が作成を許す)。"""
        parent = self.make("transform", "locked")
        cmds.lockNode(parent, lock=True)
        try:
            before = self.nodes()
            with self.assertRaisesRegex(RuntimeError, "ロックされているか、リファレンスです"):
                mlib.createNode("transform", name=self.name("child"), parent=parent, fast=True)
            self.assertEqual(self.nodes(), before)
            self.assertFalse(cmds.objExists(self.name("child")))
        finally:
            cmds.lockNode(parent, lock=False)

    def test_fast_rejects_referenced_parent(self):
        """fast=True で参照ファイル由来の親は RuntimeError で、ノードを作らない。"""
        tmp_dir = tempfile.mkdtemp()
        ref_path = os.path.join(tmp_dir, "mlibSpecCreateNodeRef.ma")
        ref_namespace = "mlibSpecCreateNodeRefNs_" + uuid.uuid4().hex[:8]
        helper = cmds.createNode("transform", name="mlibSpecCreateNodeRefHelper")
        cmds.select(helper, replace=True)
        cmds.file(ref_path, exportSelected=True, type="mayaAscii", force=True)
        cmds.delete(helper)
        cmds.select(clear=True)
        reference_nodes = set(cmds.ls(type="reference") or [])
        cmds.file(ref_path, reference=True, namespace=ref_namespace, returnNewNodes=False)
        reference_node = next(iter(set(cmds.ls(type="reference")) - reference_nodes))
        try:
            parent = cmds.ls(ref_namespace + ":mlibSpecCreateNodeRefHelper", long=True)[0]
            self.assertTrue(cmds.referenceQuery(parent, isNodeReferenced=True))
            before = set(cmds.ls(uuid=True))
            with self.assertRaisesRegex(RuntimeError, "ロックされているか、リファレンスです"):
                mlib.createNode("transform", name=self.name("child"), parent=parent, fast=True)
            self.assertEqual(set(cmds.ls(uuid=True)), before)
        finally:
            cmds.file(removeReference=True, referenceNode=reference_node)
            if cmds.namespace(exists=ref_namespace):
                cmds.namespace(removeNamespace=ref_namespace, deleteNamespaceContent=True)
            if os.path.exists(ref_path):
                os.remove(ref_path)
            if os.path.isdir(tmp_dir):
                os.rmdir(tmp_dir)


class UndoTest(_CreateCase):
    """通常は 1 回の Undo/Redo で作成(自動親を含む)を戻し、fast は Undo に残らない。"""

    def test_one_undo_and_redo(self):
        """作成は 1 回の Undo で消え、Redo で戻る。mesh は自動親も一緒に戻る。"""
        for kind in ("transform", "joint", "multiplyDivide", "mesh"):
            with self.subTest(kind=kind):
                cmds.flushUndo()
                created = mlib.createNode(kind, name=self.name("undo#"))
                name = created.getName(full=True)
                parent_name = created.getParent().getName(full=True) if kind == "mesh" else None
                cmds.undo()
                self.assertFalse(cmds.objExists(name))
                self.assertFalse(created.isValid())
                if parent_name is not None:
                    self.assertFalse(cmds.objExists(parent_name))
                self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
                cmds.redo()
                self.assertTrue(cmds.objExists(name))
                self.assertTrue(created.isValid())
                if parent_name is not None:
                    self.assertTrue(cmds.objExists(parent_name))
                    cmds.delete(parent_name)

    def test_joint_under_joint_is_one_undo_step(self):
        """jointの下へ作ると、作成とinverseScaleの接続を1つのチャンク(mlibCreateNode)にまとめ、Undo 1回で両方を戻す。"""
        parent = mlib.createNode("joint", name=self.name("parentJoint"), skipSelect=True)
        cmds.flushUndo()
        child = mlib.createNode("joint", name=self.name("childJoint"), parent=parent, skipSelect=True)
        name = child.getName(full=True)
        self.assertEqual(cmds.listConnections(name + ".inverseScale", source=True, destination=False, plugs=True), [parent.getName() + ".scale"])
        self.assertEqual(cmds.undoInfo(query=True, undoName=True), "mlibCreateNode")
        cmds.undo()
        self.assertFalse(cmds.objExists(name))
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
        cmds.redo()
        self.assertTrue(cmds.objExists(name))
        self.assertEqual(cmds.listConnections(name + ".inverseScale", source=True, destination=False, plugs=True), [parent.getName() + ".scale"])

    def test_without_parent_opens_no_chunk(self):
        """親を指定しない作成は1回のcreateNodeなので、Undoチャンク(mlibCreateNode)を開かない。"""
        cmds.flushUndo()
        mlib.createNode("transform", name=self.name("single"), skipSelect=True)
        self.assertNotEqual(cmds.undoInfo(query=True, undoName=True), "mlibCreateNode")
        self.assertFalse(cmds.undoInfo(query=True, undoQueueEmpty=True))

    def test_fast_is_not_recorded(self):
        """fast=True は Undo キューに記録せず、直前の記録もそのまま。"""
        cmds.flushUndo()
        node = mlib.createNode("transform", name=self.name("fast"), fast=True)
        self.assertTrue(cmds.objExists(self.name("fast")))
        self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
        normal = mlib.createNode("transform", name=self.name("normal"))
        marker = cmds.undoInfo(query=True, undoName=True)
        mlib.createNode("joint", name=self.name("fastChild"), parent=node, fast=True)
        self.assertEqual(cmds.undoInfo(query=True, undoName=True), marker)
        cmds.undo()
        self.assertTrue(cmds.objExists(self.name("fast")))
        self.assertTrue(cmds.objExists(self.name("fastChild")))
        self.assertFalse(cmds.objExists(self.name("normal")))
        self.assertFalse(normal.isValid())


class MayaNamingTest(_CreateCase):
    """名前の衝突・名前空間は Maya の規則に従う。"""

    def test_name_clash_uses_maya_numbering(self):
        """同名があれば取得せず、Maya の連番名で別ノードを作る。異なる型の同名も同様。"""
        original = self.make("transform", "repeated")
        for fast in (False, True):
            with self.subTest(fast=fast):
                node = mlib.createNode("transform", name=self.name("repeated"), fast=fast, skipSelect=True)
                self.assertNotEqual(node.getName(), self.name("repeated"))
                self.assertTrue(node.getName(short=True).startswith(self.name("repeated")))
                self.assertNotEqual(cmds.ls(node.getName(full=True), uuid=True), cmds.ls(original, uuid=True))
        occupied = self.make("network", "differentType")
        node = mlib.createNode("transform", name=self.name("differentType"), skipSelect=True)
        self.assertEqual(cmds.nodeType(occupied), "network")
        self.assertEqual(node.getType(), "transform")
        self.assertNotEqual(node.getName(), occupied)

    def test_explicit_and_current_namespaces_follow_maya_names(self):
        """明示した名前空間と現在の名前空間は、Maya の名前解決どおりに使われる。"""
        explicit = mlib.createNode("transform", name=":" + self.name("explicit"), skipSelect=True)
        self.assertEqual(cmds.ls(explicit.getName(full=True), long=True), ["|" + self.name("explicit")])
        cmds.namespace(set=self.ns)
        try:
            for fast in (False, True):
                with self.subTest(fast=fast):
                    current = mlib.createNode("joint", name="current#", fast=fast, skipSelect=True)
                    self.assertTrue(current.getName(short=True).startswith(self.ns + ":current"))
                    self.assertEqual(cmds.ls(current.getName(full=True), long=True), ["|" + current.getName(short=True)])
        finally:
            cmds.namespace(set=":")


class RemovedCreationPathsTest(_CreateCase):
    """Node.create・Node(name, create=True)・SkinCluster(x, create=False) は無い。"""

    def test_node_create_classmethod_is_absent(self):
        """Node とその派生に create は無く、呼べば AttributeError。"""
        for wrapper in (Node, DagNode, Transform, Joint, Mesh, SkinCluster):
            with self.subTest(wrapper=wrapper.__name__):
                self.assertFalse(hasattr(wrapper, "create"))
                with self.assertRaises(AttributeError):
                    wrapper.create("transform", name=self.name("absent"))
        self.assertFalse(cmds.objExists(self.name("absent")))

    def test_constructor_create_keyword_is_rejected(self):
        """create キーワードは TypeError で、ノードを作らない。取得は従来どおり。"""
        existing = self.make("transform", "existing")
        before = self.nodes()
        for wrapper in (Node, Transform, Joint):
            for value in (True, False):
                with self.subTest(wrapper=wrapper.__name__, create=value):
                    with self.assertRaises(TypeError):
                        wrapper(self.name("viaConstructor"), create=value)
        with self.assertRaises(TypeError):
            SkinCluster(self.name("skin"), create=False)
        with self.assertRaises(TypeError):
            Transform(existing, create=True)
        self.assertEqual(self.nodes(), before)
        self.assertFalse(cmds.objExists(self.name("viaConstructor")))
        self.assertIs(type(Node(existing)), Transform)


class ContainerBuilderTest(_CreateCase):
    """mlib.createContainer は members の位置引数とキーワード専用の name を受ける作成関数。dag=True なら DagContainer。"""

    def test_create_signature(self):
        """members は位置・キーワードのどちらでも指定でき、作成後に所属する。name はキーワード専用。"""
        member_a, member_b = Node(self.make("network", "a")), Node(self.make("network", "b"))
        for wrapper, dag in ((Container, False), (DagContainer, True)):
            with self.subTest(wrapper=wrapper.__name__):

                def create(*args, dag=dag, **kwargs):
                    """dag を固定して createContainer を呼ぶ。"""
                    return mlib.createContainer(*args, dag=dag, **kwargs)

                prefix = wrapper.__name__
                positional = create(name=self.name(prefix + "Pos"))
                self.assertIs(type(positional), wrapper)
                self.assertEqual(positional.getName(short=True), self.name(prefix + "Pos"))
                self.assertEqual(positional.getMembers(), [])
                keyword = create(name=self.name(prefix + "Kw"), members=[member_a, member_b])
                self.assertEqual(keyword.getName(short=True), self.name(prefix + "Kw"))
                self.assertEqual(set(keyword.getMembers()), {member_a, member_b})
                self.assertEqual(cmds.container(query=True, findContainer=[member_a.getName()]), keyword.getName())
                keyword.removeMembers(member_a, member_b)
                single = create(member_a, name=self.name(prefix + "Single"))
                with self.assertRaises(TypeError):
                    create([], self.name(prefix + "Bad"))
                self.assertEqual(single.getMembers(), [member_a])
                single.removeMembers(member_a)

    def test_dag_defaults_to_false(self):
        """dagを省くと、cmds.container と同じ container(DAGでない)を作る。"""
        node = mlib.createContainer(name=self.name("defaultKind"))
        self.assertIs(type(node), Container)
        self.assertEqual(cmds.nodeType(node.getName(full=True)), "container")
        self.assertEqual(cmds.nodeType(cmds.container(name=self.name("cmdsKind"))), "container")

    def test_dag_flag(self):
        """dag の既定の名前・Undoチャンク名・Undo 1回。dag が bool でなければ TypeError でノードを作らない。"""
        member = Node(self.make("transform", "dagMember"))
        cases = ((False, Container, "container", "mlibCreateContainer"), (True, DagContainer, "dagContainer", "mlibCreateDagContainer"))
        previous = cmds.namespaceInfo(currentNamespace=True, absoluteName=True)
        # 名前を省いたときも一時名前空間に作り、tearDown で消えるようにする。
        cmds.namespace(set=":" + self.ns)
        try:
            for dag, wrapper, default_name, chunk in cases:
                with self.subTest(dag=dag):
                    cmds.flushUndo()
                    node = mlib.createContainer(members=[member], dag=dag)
                    self.assertIs(type(node), wrapper)
                    self.assertTrue(node.getName(short=True).startswith(self.name(default_name)), node.getName(short=True))
                    self.assertEqual(cmds.undoInfo(query=True, undoName=True), chunk)
                    self.assertEqual(node.getMembers(), [member])
                    full = node.getName(full=True)
                    cmds.undo()
                    self.assertFalse(cmds.objExists(full))
                    self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
        finally:
            cmds.namespace(set=previous)
        before = self.nodes()
        for value in (1, "yes", None):
            with self.subTest(dag=value), self.assertRaises(TypeError):
                mlib.createContainer(name=self.name("badDag"), dag=value)
        with self.assertRaises(TypeError):
            mlib.createContainer((), self.name("badDag"))
        self.assertEqual(self.nodes(), before)

    def test_rejects_missing_and_foreign_members(self):
        """存在しない名前・ほかのcontainerのメンバーを含むと RuntimeError で、containerを作らずノードも増えない。"""
        member = Node(self.make("transform", "freeMember"))
        for dag in (False, True):
            other = mlib.createContainer([Node(self.make("transform", "foreign#"))], name=self.name("other#"), dag=dag)
            foreign = other.getMembers()[0]
            # 名前とNodeは同じ並びに混ぜられない(TypeError)ので、名前だけ・Nodeだけの並びで確かめる。
            for members in ([self.name("missing")], [member.getName(), self.name("missing")], [foreign], [member, foreign]):
                with self.subTest(dag=dag, members=members):
                    before = sorted(cmds.ls(uuid=True))
                    with self.assertRaises(RuntimeError):
                        mlib.createContainer(members, name=self.name("rejected"), dag=dag)
                    self.assertEqual(sorted(cmds.ls(uuid=True)), before)
                    self.assertFalse(cmds.container(query=True, findContainer=[member.getName(full=True)]))
                    self.assertEqual(other.getMembers(), [foreign])

    def test_same_member_twice_is_added_once(self):
        """同じノードを2回渡しても、1回だけ加える。"""
        member = Node(self.make("transform", "twice"))
        for dag in (False, True):
            with self.subTest(dag=dag):
                owner = mlib.createContainer([member, member], name=self.name("twice#"), dag=dag)
                self.assertEqual(owner.getMembers(), [member])
                owner.removeMembers(member)

    def test_container_create_node_uses_real_type(self):
        """Container.createNode は実際の型のラッパーを返して所属させ、未知型は拒否する。"""
        owner = mlib.createContainer(name=self.name("owner"))
        node = owner.createNode("multiplyDivide")
        self.assertEqual(node.getType(), "multiplyDivide")
        self.assertEqual(node.getName(short=True), self.name("owner") + "_multiplyDivide")
        self.assertEqual(owner.getMembers(), [node])
        before = self.nodes()
        with self.assertRaises(RuntimeError):
            owner.createNode("mlibSpecNoSuchType")
        self.assertEqual(self.nodes(), before)


class _CmdsCase(unittest.TestCase):
    """一時名前空間・選択・Undo設定の保存と復元を共通にする。"""

    def setUp(self):
        """一時名前空間を作り、選択とUndo設定を保存する。"""
        self.undo_state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(stateWithoutFlush=True)
        self.selection = cmds.ls(selection=True, long=True)
        self.ns = "mlibSpecDCmds_" + uuid.uuid4().hex[:8]
        cmds.namespace(add=self.ns)

    def tearDown(self):
        """一時名前空間を中身ごと削除し、選択とUndo設定を戻す。"""
        cmds.select(clear=True)
        if cmds.namespace(exists=self.ns):
            for node in cmds.ls(self.ns + ":*", long=True) or []:
                if cmds.objExists(node) and cmds.lockNode(node, query=True, lock=True)[0]:
                    cmds.lockNode(node, lock=False)
            cmds.namespace(removeNamespace=self.ns, deleteNamespaceContent=True)
        existing = [name for name in self.selection if cmds.objExists(name)]
        if existing:
            cmds.select(existing, replace=True)
        cmds.undoInfo(state=self.undo_state)

    def name(self, leaf):
        """一時名前空間内の名前を返す。"""
        return self.ns + ":" + leaf

    def transforms(self):
        """一時名前空間内のtransformの数を返す。"""
        return len(cmds.ls(self.ns + ":*", type="transform") or [])


class CreateNodeSpecTest(_CmdsCase):
    """createNodeのフラグ・Undo・fastを固定する。"""

    def test_flags_and_result(self):
        """name/n・parent/p・skipSelect/ssはMayaへ渡り、実際の型のラッパーを返す。"""
        parent = mlib.createNode("transform", name=self.name("parent"))
        self.assertEqual(parent.getName(), self.name("parent"))
        child = mlib.createNode("joint", n=self.name("child"), p=parent)
        self.assertEqual(type(child).__name__, "Joint")
        self.assertEqual(cmds.listRelatives(child.getName(full=True), parent=True, fullPath=True)[0], parent.getName(full=True))
        cmds.select(clear=True)
        mlib.createNode("transform", name=self.name("quiet"), ss=True)
        self.assertEqual(cmds.ls(selection=True), [])
        mlib.createNode("transform", name=self.name("loud"))
        self.assertEqual(cmds.ls(selection=True), [self.name("loud")])

    def test_conflicting_flags_are_rejected_before_creation(self):
        """長短名の同時指定・fastの非bool・cmdsに無いquery/editはノードを作る前にTypeError。"""
        before = self.transforms()
        # query/edit は cmds.createNode に無いフラグで、他の不明なフラグと同様に Maya が TypeError にする。
        for kwargs in (
            dict(name="a", n="b"),
            dict(parent=":", p=":"),
            dict(skipSelect=True, ss=True),
            dict(shared=True, s=True),
            dict(query=True),
            dict(q=True),
            dict(edit=True),
            dict(e=True),
            dict(fast=1),
        ):
            with self.assertRaises(TypeError, msg=repr(kwargs)):
                mlib.createNode("transform", **kwargs)
        self.assertEqual(self.transforms(), before)

    def test_parent_validation(self):
        """parentが空文字ならValueError、存在しなければRuntimeError。"""
        before = self.transforms()
        with self.assertRaises(ValueError):
            mlib.createNode("transform", name=self.name("x"), parent="")
        with self.assertRaises(RuntimeError):
            mlib.createNode("transform", name=self.name("x"), parent=self.name("missing"))
        self.assertEqual(self.transforms(), before)

    def test_one_undo_and_fast_not_recorded(self):
        """通常は1回のUndoで作成を戻し、fast=TrueはUndoへ記録しない。"""
        mlib.createNode("transform", name=self.name("normal"))
        cmds.undo()
        self.assertFalse(cmds.objExists(self.name("normal")))
        cmds.select(clear=True)
        marker = cmds.undoInfo(query=True, undoName=True)
        node = mlib.createNode("transform", name=self.name("fast"), fast=True)
        self.assertTrue(cmds.objExists(self.name("fast")))
        self.assertEqual(type(node).__name__, "Transform")
        self.assertEqual(cmds.undoInfo(query=True, undoName=True), marker)

    def test_fast_rejects_unsupported_flags_before_creation(self):
        """fast=Trueで対応しないフラグはノードを作る前にNotImplementedError。"""
        before = self.transforms()
        with self.assertRaises(NotImplementedError):
            mlib.createNode("transform", name=self.name("x"), fast=True, mlibUnknownFlag=1)
        self.assertEqual(self.transforms(), before)
        # name・parent・shared・skipSelectはfastでも受け付ける。
        parent = mlib.createNode("transform", name=self.name("fastParent"), fast=True, ss=True)
        child = mlib.createNode("transform", n=self.name("fastChild"), p=parent, fast=True, shared=False)
        self.assertEqual(child.getParent(), parent)

    def test_invalid_type_is_rejected_before_creation(self):
        """未知の型名は作成前にRuntimeErrorで、unknownノードを作らない。"""
        for fast in (False, True):
            with self.subTest(fast=fast):
                before = set(cmds.ls(type="unknown") or [])
                with self.assertRaisesRegex(RuntimeError, "Mayaにないノード型です: mlibNoSuchNodeType"):
                    mlib.createNode("mlibNoSuchNodeType", name=self.name("unknownNode"), fast=fast)
                self.assertFalse(cmds.objExists(self.name("unknownNode")))
                self.assertEqual(set(cmds.ls(type="unknown") or []), before)


class ShadingNodeKindTest(_CreateCase):
    """asLight・asPostProcess・asRenderingは、cmds.shadingNodeと同じ種類で作る。"""

    def test_kinds(self):
        """createNodeのasPostProcess・asRendering・asLightは、指定した型のノードを作る。"""
        for flag, kind in (("asPostProcess", "opticalFX"), ("asRendering", "renderLayer")):
            with self.subTest(flag=flag):
                node = mlib.createNode(kind, name=self.name(flag), **{flag: True})
                self.assertEqual(cmds.nodeType(node.getName(full=True)), kind)
        light = mlib.createNode("pointLight", name=self.name("light"), asLight=True)
        shapes = cmds.listRelatives(light.getName(full=True), shapes=True, fullPath=True) or [light.getName(full=True)]
        self.assertEqual(cmds.nodeType(shapes[0]), "pointLight")

    def test_as_light_returns_requested_type(self):
        """asLight=TrueのcreateNodeはライトのシェイプを返し、parentを指定でき、1回のUndoで消える。"""
        light = mlib.createNode("pointLight", name=self.name("light"), asLight=True)
        self.assertEqual(light.getType(), "pointLight")
        self.assertEqual(light.getTransform().getType(), "transform")
        group = cmds.createNode("transform", name=self.name("lightGroup"))
        spot = mlib.createNode("spotLight", asLight=True, parent=group)
        self.assertEqual(spot.getType(), "spotLight")
        cmds.undo()
        self.assertFalse(spot.isValid())


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
