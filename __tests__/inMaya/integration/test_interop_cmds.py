"""maya.cmds との受け渡しの正式仕様(各公開APIのdocstring)をMaya内で検証する。

- mlib のオブジェクト(Node・Plug・Component・コレクション)は ``str()`` で
  maya.cmds が一意に解決できる名前を返し、maya.cmds へそのまま渡せる。
- 短い名前が重複するノード(``grp1|dup`` と ``grp2|dup``)の Plug も一意に扱える。
- mlib のコマンドは Plug・コンポーネント・om2 オブジェクトも受け付ける。

各テストは専用の一時ネームスペースを現在のネームスペースにして作成し、
tearDown でネームスペースごと削除する。
"""

import sys
import unittest
import uuid

import maya.api.OpenMaya as om2
import maya.cmds as cmds
import maya.mel as mel

import mlib

mlib.reload()
from mlib.common.selection import Selection
from mlib.components import Faces, Vertex, Vertices
from mlib.core.attributeType import attributeType, is_internal_data_type
from mlib.maths import EulerRotate, Translate
from mlib.nodes import Joint, Joints, Mesh, Node
from mlib.plugs import CompoundPlug, MultiPlug, Plug


class _InteropCase(unittest.TestCase):
    """一時ネームスペースを現在のネームスペースにして検証する基底クラス。"""

    def setUp(self):
        self.namespace = "mlibInterop_" + uuid.uuid4().hex[:12]
        cmds.namespace(add=self.namespace)
        cmds.namespace(setNamespace=":" + self.namespace)
        cmds.select(clear=True)

    def tearDown(self):
        cmds.namespace(setNamespace=":")
        cmds.select(clear=True)
        if cmds.namespace(exists=":" + self.namespace):
            cmds.namespace(removeNamespace=":" + self.namespace, deleteNamespaceContent=True)

    def ns(self, name):
        """一時ネームスペース付きの名前を返す。"""
        return self.namespace + ":" + name

    def create(self, node_type, name, parent=None):
        """ノードを作成して mlib のラッパーを返す。"""
        kwargs = {"name": name}
        if parent is not None:
            kwargs["parent"] = parent.getName(full=True)
        return Node(cmds.createNode(node_type, **kwargs))

    def duplicates(self):
        """短い名前が重複する grp1|dup と grp2|dup を作成する。"""
        grp1 = self.create("transform", "grp1")
        grp2 = self.create("transform", "grp2")
        return self.create("transform", "dup", grp1), self.create("transform", "dup", grp2)

    def cube(self, name="cube"):
        """構築履歴なしの立方体の Transform と Mesh を返す。"""
        transform = Node(cmds.polyCube(name=name, constructionHistory=False)[0])
        return transform, transform.getShape()


class DuplicateShortNameTest(_InteropCase):
    """短い名前が重複するノードの Plug を一意に扱えることを検証する。"""

    def test_plugs_resolve_with_unique_names(self):
        """短い名前が重なるノードのPlugは型が正しく、strが一意なパス付きの名前でcmds.lsに1件だけ一致する。"""
        dup1, dup2 = self.duplicates()
        self.assertEqual(dup1.getName(short=True), dup2.getName(short=True))
        expected = {"tx": ("DoubleLinearPlug", "translateX"), "t": ("Double3Plug", "translate"), "v": ("BoolPlug", "visibility")}
        for attribute, (class_name, longName) in expected.items():
            with self.subTest(attribute=attribute):
                plug = dup1.getPlug(attribute)
                self.assertEqual(type(plug).__name__, class_name)
                self.assertEqual(str(plug), self.ns("grp1|") + self.ns("dup.") + longName)
                self.assertEqual(plug.getName(full=True), str(plug))
                self.assertEqual(len(cmds.ls(str(plug))), 1)
        world = dup1.getPlug("worldMatrix")
        self.assertIsInstance(world, MultiPlug)
        element = world[0]
        self.assertEqual(type(element).__name__, "MatrixPlug")
        self.assertEqual(str(element), dup1.getName() + ".worldMatrix[0]")
        self.assertEqual(world[0].getName(full=True), element.getName(full=True))

    def test_cmds_get_and_set_single_values(self):
        """短い名前が重なるノードのPlugをcmds.setAttr・getAttrへ渡すと、そのノードだけの値を読み書きする。"""
        dup1, dup2 = self.duplicates()
        cmds.setAttr(dup1.getPlug("tx"), 3.0)
        # 一意な名前のため、単一の値が返る(複数一致のリストやエラーにならない)。
        self.assertEqual(cmds.getAttr(dup1.getPlug("tx")), 3.0)
        self.assertEqual(cmds.getAttr(dup2.getPlug("tx")), 0.0)
        cmds.setAttr(str(dup2.getPlug("t")), *Translate(1.0, 2.0, 3.0))
        self.assertEqual(cmds.getAttr(str(dup2.getPlug("t"))), [(1.0, 2.0, 3.0)])
        self.assertEqual(dup1.getPlug("tx").get(), 3.0)
        dup2.getPlug("v").set(False)
        self.assertFalse(cmds.getAttr(str(dup2.getPlug("v"))))
        self.assertTrue(cmds.getAttr(str(dup1.getPlug("v"))))
        matrix = cmds.getAttr(dup1.getPlug("worldMatrix")[0])
        self.assertEqual(len(matrix), 16)
        self.assertAlmostEqual(matrix[12], 3.0)
        self.assertAlmostEqual(cmds.getAttr(dup2.getPlug("worldMatrix")[0])[13], 2.0)

    def test_connections_between_duplicates(self):
        """短い名前が重なるノードへのconnectTo・getConnections・disconnectAllは対象のノードだけに働き、接続先にMPlugと完全な名前も渡せる。"""
        dup1, dup2 = self.duplicates()
        source = self.create("transform", "source")
        source.getPlug("tx").connectTo(dup1.getPlug("tx"))
        source.getPlug("tx").connectTo(dup2.getPlug("tx"))
        # 以前は MPlug.name() による重複判定で2件目が失われていた。
        self.assertEqual(
            sorted(plug.getName(full=True) for plug in source.getConnections(source=False, destination=True, skipConversionNodes=True)),
            sorted([dup1.getName() + ".translateX", dup2.getName() + ".translateX"]),
        )
        self.assertTrue(cmds.isConnected(source.getPlug("tx"), dup2.getPlug("tx")))
        self.assertTrue(dup1.getPlug("tx").isConnected(source.getPlug("tx")))
        dup2.getPlug("tx").disconnectAll()
        self.assertFalse(cmds.isConnected(str(source.getPlug("tx")), str(dup2.getPlug("tx"))))
        self.assertEqual(dup1.getPlug("tx").getConnections(input=True).getName(full=True), source.getName() + ".translateX")
        # 接続先に MPlug や一意なアトリビュート名も指定できる。
        source.getPlug("ty").connectTo(dup2.getPlug("ty").mplug())
        source.getPlug("tz").connectTo(dup2.getPlug("tz").getName(full=True))
        self.assertTrue(cmds.isConnected(source.getPlug("ty"), dup2.getPlug("ty")))
        self.assertTrue(cmds.isConnected(source.getPlug("tz"), dup2.getPlug("tz")))

    def test_selection_with_duplicate_short_names(self):
        """短い名前が重なるノードのPlug・名前・MPlugをSelectionへ入れると4件を区別し、selectで選んだ結果を取り直せる。"""
        dup1, dup2 = self.duplicates()
        selection = Selection([dup1.getPlug("tx"), dup2.getPlug("tx"), dup1.getName() + ".ty", dup2.getPlug("tz").mplug()])
        self.assertEqual(len(selection.getPlugs()), 4)
        self.assertEqual(len({plug.getName(full=True) for plug in selection.getPlugs()}), 4)
        selection.select()
        self.assertEqual(len(cmds.ls(selection=True)), 4)
        captured = Selection([om2.MGlobal.getActiveSelectionList()])
        self.assertEqual({plug.getName(full=True) for plug in captured.getPlugs()}, {plug.getName(full=True) for plug in selection.getPlugs()})

    def test_unresolved_index_plug_is_still_rejected(self):
        """要素番号を省いたマルチのコンパウンドアトリビュートの子はgetPlugがRuntimeErrorで、getPlugsにも含まれない。"""
        from mlib.plugs.plug import Plug

        _, mesh = self.cube()
        # 要素を指定した名前は解決でき、アトリビュート型はアトリビュート定義から求める(要素は作らない)。
        name = mesh.getName() + ".instObjGroups[0].objectGroups[0].objectGrpCompList"
        resolved = Plug._resolve_input(name)
        self.assertEqual(attributeType(resolved.mplug()), "componentList")
        self.assertEqual(resolved.getName(full=True), name)
        self.assertEqual(mesh.getPlug("instObjGroups[0].objectGroups[0].objectGrpCompList").getName(full=True), name)
        # 要素を指定しない子は cmp[-1].child のような maya.cmds で解決できないプラグになるため拒否する。
        # マルチアトリビュートであるコンパウンドアトリビュートの子のマルチアトリビュート(cmp[-1].childArray)も同じ(MultiPlug でも str() を解決できない)。
        for name in ("objectGrpCompList", "objectGroups"):
            with self.subTest(name=name):
                with self.assertRaises(RuntimeError):
                    mesh.getPlug(name)
                self.assertFalse(mesh.hasAttr(name))
        self.assertEqual(mesh.getPlug("instObjGroups[0].objectGroups").getName(full=True), mesh.getName() + ".instObjGroups[0].objectGroups")
        # plugs() は未確定のインデックスを含むプラグを含まない(マルチアトリビュートのPlug を含め、すべて解決できる)。
        plugs = mesh.getPlugs()
        self.assertTrue(any(plug.isMulti() for plug in plugs))
        self.assertFalse(any("[-1]" in plug.mplug().name() for plug in plugs))

    def test_display_layer_members_with_duplicate_names(self):
        """短い名前が重なる2つのノードをdisplayLayerへ加えると、getMembersが両方を完全パスで返す。"""
        dup1, dup2 = self.duplicates()
        layer = mlib.getNode(cmds.createDisplayLayer(name="lay", empty=True))
        layer.addMembers(dup1, dup2)
        # editDisplayLayerMembers の既定の問い合わせは葉の名前('dup')だけを返すため、
        # 完全パスで受け取って解決する。
        self.assertEqual(sorted(member.getName(full=True) for member in layer.getMembers()), sorted([dup1.getName(full=True), dup2.getName(full=True)]))


class NamingSpecTest(_InteropCase):
    """名前の追従・ネームスペース・入れ子のマルチアトリビュート・インスタンスを検証する。"""

    def test_names_follow_rename_and_reparent(self):
        """名前の変更と親の変更のあともNode・Plugのstrが今の最短の一意な名前を返す。"""
        group = self.create("transform", "grp")
        node = self.create("transform", "item")
        plug = node.getPlug("tx")
        cmds.rename(node, ":" + self.ns("renamed"))
        self.assertEqual(str(node), self.ns("renamed"))
        self.assertEqual(str(plug), self.ns("renamed.translateX"))
        cmds.parent(node, group)
        other = self.create("transform", "renamed")
        # 同名ノードができると最短一意名はパスになる。
        self.assertEqual(str(node), self.ns("grp|") + self.ns("renamed"))
        self.assertEqual(str(plug), self.ns("grp|") + self.ns("renamed.translateX"))
        cmds.setAttr(plug, 2.0)
        self.assertEqual(node.getPlug("tx").get(), 2.0)
        self.assertEqual(other.getPlug("tx").get(), 0.0)

    def test_namespace_and_dg_node_names(self):
        """名前空間つきのノードとマルチアトリビュートの要素のstrは名前空間を含み、cmds.setAttrへ渡せる。"""
        node = self.create("transform", "nsNode")
        self.assertEqual(str(node), self.ns("nsNode"))
        self.assertEqual(str(node.getPlug("tx")), self.ns("nsNode.translateX"))
        network = self.create("network", "net")
        network.addAttr("values", attributeType="double", multi=True)
        element = network.getPlug("values")[3]
        self.assertEqual(str(element), self.ns("net.values[3]"))
        cmds.setAttr(element, 1.5)
        self.assertEqual(element.get(), 1.5)
        self.assertEqual(network.getPlug("values").get(), {3: 1.5})

    def test_nested_multi_compound_child(self):
        """マルチのコンパウンドアトリビュートの要素の子(pnts[2].pntx)のstrをcmds.setAttr・getAttrへ渡せる。"""
        _, mesh = self.cube()
        element = mesh.getPlug("pnts")[2]
        self.assertIsInstance(element, CompoundPlug)
        child = element["pntx"]
        self.assertEqual(str(child), mesh.getName() + ".pnts[2].pntx")
        cmds.setAttr(child, 0.25)
        self.assertAlmostEqual(cmds.getAttr(child), 0.25)
        self.assertAlmostEqual(child.get(), 0.25)
        self.assertAlmostEqual(cmds.getAttr(str(element))[0][0], 0.25)

    def test_instanced_shape(self):
        """インスタンスのシェイプのworldMatrixの要素とVertexは、パス付きの名前でそのインスタンスの値を返す。"""
        transform, _ = self.cube()
        instance = cmds.instance(transform, name="cubeInstance")[0]
        shape = Node(cmds.listRelatives(instance, shapes=True, fullPath=True)[0])
        self.assertIn("cubeInstance", shape.getName(full=True))
        elements = shape.getPlug("worldMatrix").getElement()
        self.assertEqual([element.mplug().logicalIndex() for element in elements], [0, 1])
        cmds.setAttr(instance + ".tx", 5.0)
        for element in elements:
            self.assertIn("|", str(element).split(".")[0])
            self.assertEqual(len(cmds.ls(str(element))), 1)
        self.assertAlmostEqual(cmds.getAttr(elements[1])[12], 5.0)
        self.assertAlmostEqual(cmds.getAttr(elements[0])[12], 0.0)
        vertex = Vertex(shape, 0)
        self.assertAlmostEqual(cmds.xform(vertex, query=True, worldSpace=True, translation=True)[0], 4.5)

    def test_invalid_node_names_are_empty(self):
        """削除したノードとそのPlugのstr・getNameは空文字列で、reprはinvalidと表示する。"""
        node = self.create("transform", "doomed")
        plug = node.getPlug("tx")
        cmds.delete(node)
        self.assertEqual(str(node), "")
        self.assertEqual(str(plug), "")
        self.assertEqual(plug.getName(), "")
        self.assertEqual(repr(plug), "<DoubleLinearPlug invalid>")

    def test_plug_names_equal_node_name_and_attribute_path(self):
        """Plugの完全な名前はどのノード・アトリビュートでもノードの名前とアトリビュートパスをつないだものになる。"""
        # fullName() は短い名前が一意なノードで MPlug.name() をそのまま返す(高速経路)。
        # どのノード・アトリビュートでも「Node.name() + '.' + アトリビュートパス」と同じ名前になること。
        from mlib.plugs.plug import Plug

        transform, mesh = self.cube()
        cmds.setAttr(mesh.getName() + ".pnts[2].pntx", 1.0)
        cmds.aliasAttr("myAlias", transform.getName() + ".ty")
        base = cmds.polyCube(name="base")[0]
        target = cmds.polyCube(name="target")[0]
        blend = mlib.getNode(cmds.blendShape(target, base, name="blend")[0])
        average = self.create("plusMinusAverage", "pma")
        cmds.setAttr(average.getName() + ".input3D[3].input3Dx", 1.0)
        dup1, dup2 = self.duplicates()
        box, _ = self.cube("box")
        instance = cmds.instance(box.getName(full=True), name="box1")[0]
        instanced = Node(cmds.listRelatives(instance, shapes=True, fullPath=True)[0])
        underworld = mlib.createNode("transform", name="under", parent=mesh)  # cubeShape->under
        self.assertIn("->", underworld.getName())
        checked = 0
        for node in (transform, mesh, blend, average, dup1, dup2, instanced, underworld, Node("time1")):
            names = cmds.listAttr(node.getName(full=True), multi=True) or []
            plugs = []
            for name in names:
                try:
                    plugs.append(node.getPlug(name))
                except (AttributeError, RuntimeError):
                    continue
            plugs.extend(instanced.getPlug("worldMatrix").getElement() if node is instanced else [])
            for plug in plugs:
                with self.subTest(plug=plug.getName(full=True)):
                    self.assertEqual(plug.getName(full=True), node.getName() + "." + Plug._plug_path(plug.mplug()))
                    checked += 1
        self.assertGreater(checked, 500)
        self.assertEqual(str(transform.getPlug("ty")), transform.getName() + ".myAlias")
        self.assertEqual(str(blend.getPlug("weight[0]")), blend.getName() + ".target")
        self.assertIn("|", str(instanced.getPlug("castsShadows")).split(".")[0])


class PassToMayaCmdsTest(_InteropCase):
    """mlib のオブジェクトを maya.cmds へそのまま渡せることを検証する。"""

    def test_as_string(self):
        """名前変換・コンパウンドアトリビュート・マルチアトリビュート入力・名前変更後の追従を検証する。"""
        node, mesh = self.cube()
        vertex = Vertex(mesh, 0)
        translate = node.getPlug("translate")
        array = node.getPlug("worldMatrix")
        for value in (node, mesh, vertex, translate, array):
            self.assertEqual(value.asString(), str(value))
        cmds.setAttr(translate.asString(), 1, 2, 3, type="double3")
        self.assertEqual(cmds.getAttr(translate.asString()), [(1.0, 2.0, 3.0)])
        self.assertEqual(cmds.getAttr(array.asString(), size=True), 1)
        self.assertEqual(translate[0].get(), 1.0)
        self.assertEqual(array[0].asString(), str(array[0]))
        cmds.select(vertex.asString())
        old_name = node.asString()
        cmds.rename(node.asString(), ":" + self.ns("renamed"))
        self.assertNotEqual(node.asString(), old_name)
        for value in (node, mesh, vertex, translate, array):
            self.assertEqual(value.asString(), str(value))

    def test_nodes_plugs_and_components(self):
        """Node・Plug・Vertex・Vertices・Selection・Jointsをcmdsのparent・xform・connectAttr・selectへそのまま渡せる。"""
        parent = self.create("transform", "parent")
        child = self.create("transform", "child")
        cmds.parent(child, parent)
        self.assertEqual(cmds.listRelatives(child, parent=True, fullPath=True), [parent.getName(full=True)])
        created = cmds.createNode("transform", name="created", parent=parent)
        self.assertEqual(cmds.listRelatives(created, parent=True, fullPath=True), [parent.getName(full=True)])
        cmds.xform(child, translation=(1.0, 2.0, 3.0))
        self.assertEqual(cmds.xform(child, query=True, translation=True), [1.0, 2.0, 3.0])
        cmds.connectAttr(parent.getPlug("tx"), child.getPlug("ty"))
        self.assertTrue(cmds.isConnected(parent.getPlug("tx"), child.getPlug("ty")))
        self.assertEqual(cmds.getAttr(child.getPlug("ty")), 0.0)

        _, mesh = self.cube()
        vertex = Vertex(mesh, 0)
        vertices = Vertices(mesh, [1, 2])
        cmds.select(vertex)
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 1)
        cmds.select(vertices)
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 2)
        cmds.select([child, parent.getPlug("tx"), vertex])
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 3)
        cmds.select(Selection([child, vertex]))
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 2)
        cmds.xform(vertex, worldSpace=True, translation=(0.0, 5.0, 0.0))
        self.assertAlmostEqual(vertex.getPosition(worldSpace=True)[1], 5.0)

        joints = Joints([cmds.createNode("joint", name="jointA"), cmds.createNode("joint", name="jointB")])
        cmds.select(joints)
        self.assertEqual(len(cmds.ls(selection=True)), 2)

    def test_objects_that_cannot_be_passed_directly(self):
        """MultiPlugとom2.MObjectはcmdsへ直接渡すと例外になり、strにした名前とmlib.selectは受け付ける。"""
        network = self.create("network", "net")
        network.addAttr("values", attributeType="double", multi=True)
        multi_plug = network.getPlug("values")
        multi_plug[0].set(1.0)
        multi_plug[2].set(3.0)
        # MultiPlug は [] で要素を返すため maya.cmds がシーケンスとして扱い失敗する。
        with self.assertRaises((TypeError, ValueError, RuntimeError)):
            cmds.getAttr(multi_plug, size=True)
        self.assertEqual(cmds.getAttr(str(multi_plug), size=True), 2)
        self.assertEqual(cmds.getAttr(multi_plug.getName(full=True), size=True), 2)
        # om2.MObject の str() は repr のため名前として解決できない。
        with self.assertRaises((TypeError, ValueError, RuntimeError)):
            cmds.select(network.mnode())
        # mlib のコマンドはどちらも受け付ける。
        self.assertTrue(cmds.objExists(str(multi_plug)))
        mlib.select(network.mnode())
        self.assertEqual(cmds.ls(selection=True), [network.getName()])

    def test_maths_values(self):
        """EulerRotateはasDegreesで、Translateは*で展開してcmds.xform・setAttrへ渡せる。"""
        node = self.create("transform", "node")
        rotation = EulerRotate(10.0, 20.0, 30.0, unit="deg")
        # 回転成分はラジアン。度を受け取る maya.cmds のフラグには asDegrees() を使う。
        cmds.xform(node, rotation=rotation.asDegrees())
        self.assertAlmostEqual(cmds.getAttr(node.getPlug("rx")), 10.0)
        self.assertAlmostEqual(cmds.getAttr(node.getPlug("rz")), 30.0)
        # double3 の setAttr は成分を * で展開する。
        cmds.setAttr(str(node.getPlug("t")), *Translate(1.0, 2.0, 3.0))
        self.assertEqual(cmds.getAttr(str(node.getPlug("t"))), [(1.0, 2.0, 3.0)])


class MlibCommandInputTest(_InteropCase):
    """mlib のコマンドが Plug・コンポーネント・om2 オブジェクトを受け付けることを検証する。"""

    def test_select(self):
        """mlib.selectはPlug・MPlug・MObject・MDagPath・コンポーネント・Selection・入れ子の列を受け、対応しない値はTypeError。"""
        dup1, dup2 = self.duplicates()
        _, mesh = self.cube()
        vertex = Vertex(mesh, 0)
        vertices = Vertices(mesh, [1, 2])
        cases = [
            (dup1.getPlug("tx"), [dup1.getPlug("tx").getName(full=True)]),
            (dup1.getPlug("tx").mplug(), [dup1.getPlug("tx").getName(full=True)]),
            (dup1.mnode(), [dup1.getName()]),
            (dup2.mpath(), [dup2.getName()]),
        ]
        for value, expected in cases:
            with self.subTest(value=type(value).__name__):
                mlib.select(value)
                self.assertEqual(cmds.ls(selection=True), expected)
        mlib.select(vertex)
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 1)
        mlib.select(vertices)
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 2)
        mlib.select(Selection([dup1, vertex]))
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 2)
        mlib.select([dup1, [dup2.mnode(), (item for item in [vertex])], vertices])
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 5)
        mlib.select([])
        self.assertEqual(cmds.ls(selection=True), [])
        with self.assertRaises(TypeError):
            mlib.select([object()])
        with self.assertRaises(TypeError):
            mlib.select(dup1.getPlug("tx").mplug().attribute())

    def test_delete(self):
        """mlib.deleteはFaces・MObject・MDagPathを受け、空の列はValueError、Plugを含む入力はTypeErrorで何も消さない。"""
        _, mesh = self.cube()
        mlib.delete(Faces(mesh, [0, 1]))
        self.assertEqual(mesh.getNumPolygons(), 4)
        a = self.create("transform", "a")
        b = self.create("transform", "b")
        c = self.create("transform", "c")
        mlib.delete([a.mnode(), b.mpath()])
        mlib.delete(c.getPlug("tx").mplug().node())
        for node in (a, b, c):
            self.assertFalse(node.isValid())
        with self.assertRaises(ValueError):
            mlib.delete([])
        # maya.cmds.delete はアトリビュート名を渡してもエラーを表示するだけで何もしないため、Plug は拒否する。
        d = self.create("transform", "d")
        d.addAttr("values", attributeType="double", multi=True)
        for value in (d.getPlug("tx"), d.getPlug("tx").mplug(), d.getPlug("values"), [d, d.getPlug("ty")], Selection([d, d.getPlug("tz")])):
            with self.subTest(value=type(value).__name__):
                with self.assertRaises(TypeError):
                    mlib.delete(value)
                self.assertTrue(d.isValid())
        mlib.delete(d.getPlug("tx").getNode())
        self.assertFalse(d.isValid())

    def test_ls_duplicate_and_createNode(self):
        """mlib.ls・createNodeのparent・duplicateはMObjectとMDagPathを受け付ける。"""
        a = self.create("transform", "a")
        b = self.create("transform", "b")
        result = mlib.ls(a.mnode(), [b.mpath()])
        self.assertEqual([node.getName(full=True) for node in result], [a.getName(full=True), b.getName(full=True)])
        self.assertEqual(mlib.ls([]), [])
        self.assertEqual(len(mlib.ls([], type="joint")), 0)
        self.assertEqual([node.getName(full=True) for node in mlib.ls(self.ns("a"))], [a.getName(full=True)])

        child = mlib.createNode("transform", name="child", parent=a.mnode())
        self.assertEqual(child.getParent().getName(full=True), a.getName(full=True))
        child2 = mlib.createNode("transform", name="child2", p=b.mpath())
        self.assertEqual(child2.getParent().getName(full=True), b.getName(full=True))
        copy = mlib.duplicate(b.mpath(), name="bCopy")
        self.assertTrue(copy.isValid())
        self.assertNotEqual(copy.getName(full=True), b.getName(full=True))

    def test_setKeyframe_and_drivenKey(self):
        """Plugをcmds.setKeyframeへ渡せ、DrivenKeyはドライバーにMPlugを受けてキーどおりに駆動する。"""
        node = self.create("transform", "keyed")
        cmds.setKeyframe(node.getPlug("tx"), time=1, value=2.0)
        self.assertEqual(cmds.keyframe(node.getPlug("tx"), query=True, valueChange=True), [2.0])
        cmds.setKeyframe([node.getPlug("ty"), node.getPlug("tz")], time=1)
        self.assertEqual(cmds.keyframe(node.getPlug("ty"), query=True, keyframeCount=True), 1)
        self.assertEqual(cmds.keyframe(node.getPlug("tz"), query=True, keyframeCount=True), 1)

        driver = self.create("transform", "driver")
        driven = self.create("transform", "driven")
        relation = mlib.DrivenKey(driver.getPlug("tx").mplug(), driven.getPlug("ty"))
        relation.setKey(0.0, 0.0)
        relation.setKey(1.0, 2.0)
        self.assertTrue(relation.exists())
        driver.getPlug("tx").set(1.0)
        self.assertAlmostEqual(driven.getPlug("ty").get(), 2.0)

    def test_constraint_resolves_owner_nodes(self):
        """addConstraintはPlugやMDagPathの列を所有ノードへ解決してターゲットにする。"""
        source = self.create("transform", "source")
        target = self.create("transform", "target")
        constraint = mlib.getNode(target.mnode()).addConstraint(source.getPlug("tx"), type="point")
        self.assertEqual([Node(name).getName(full=True) for name in cmds.pointConstraint(constraint, query=True, targetList=True)], [source.getName(full=True)])
        other = self.create("transform", "other")
        target.addConstraint([other.mpath()], type="orient")
        self.assertTrue(target.getPlug("rx").isConnected(destination=False))

    def test_node_constructor_accepts_wrappers(self):
        """NodeはNode・Plug・MPlug・アトリビュート名・Vertexから所有ノードを作り、削除済みはRuntimeError、数値はTypeError。"""
        joint = Node(cmds.createNode("joint", name="jnt"))
        copy = Node(joint)
        self.assertIsNot(copy, joint)
        self.assertIsInstance(copy, Joint)
        self.assertEqual(copy.getName(full=True), joint.getName(full=True))
        self.assertIsInstance(Node(joint.getPlug("tx")), Joint)
        self.assertEqual(Node(joint.getPlug("tx").mplug()).getName(full=True), joint.getName(full=True))
        self.assertEqual(mlib.getNode(joint.getPlug("tx")).getName(full=True), joint.getName(full=True))
        self.assertEqual(Node(joint.getName() + ".tx").getName(full=True), joint.getName(full=True))
        _, mesh = self.cube()
        self.assertIsInstance(Node(Vertex(mesh, 0)), Mesh)
        transform, _ = self.cube("instanced")
        instance = cmds.instance(transform, name="instancedCopy")[0]
        instanced_shape = Node(cmds.listRelatives(instance, shapes=True, fullPath=True)[0])
        self.assertEqual(Node(instanced_shape).getName(full=True), instanced_shape.getName(full=True))
        cmds.delete(joint)
        with self.assertRaises(RuntimeError):
            Node(copy)
        with self.assertRaises(TypeError):
            Node(12345)


class NodeArgumentRulesTest(_InteropCase):
    """ノードが必要な引数(parent・constraint の target・Node(...))の規則を検証する。"""

    def test_createNode_parent_resolves_owner_node(self):
        """createNodeのparentはPlug・MPlug・名前・Componentを所有ノードへ解決し、削除済みのPlugはValueError、複数のコンポーネントはTypeError。"""
        group = mlib.createNode("transform", name="g")
        expected_parent = group.getName(full=True)
        # maya.cmds.createNode はプラグ名の parent を黙って無視してワールド直下に作るが、
        # mlib は所有ノードを親にする。
        for index, parent in enumerate(
            [group.getPlug("tx"), group.getPlug("tx").mplug(), group.getPlug("worldMatrix"), group.getName() + ".translateX", group.getPlug("worldMatrix")[0]]
        ):
            with self.subTest(parent=type(parent).__name__):
                created = mlib.createNode("transform", name=f"k{index:d}", parent=parent)
                self.assertEqual(created.getParent().getName(full=True), expected_parent)
        child = mlib.createNode("transform", name="viaCreate", p=group.getPlug("ty"))
        self.assertEqual(child.getParent().getName(full=True), expected_parent)
        # Component は所有シェイプを親にする(シェイプを直接指定した場合と同じ配置)。
        _, mesh = self.cube()
        by_shape = mlib.createNode("transform", name="byShape", parent=mesh)
        by_vertex = mlib.createNode("transform", name="byVertex", parent=Vertex(mesh, 0))
        self.assertTrue(by_shape.getName(full=True).startswith(mesh.getName(full=True) + "->"))
        self.assertTrue(by_vertex.getName(full=True).startswith(mesh.getName(full=True) + "->"))
        doomed = mlib.createNode("transform", name="doomed")
        doomed_plug = doomed.getPlug("tx")
        cmds.delete(doomed)
        with self.assertRaises(ValueError):
            mlib.createNode("transform", name="orphan", parent=doomed_plug)
        with self.assertRaises(TypeError):
            mlib.createNode("transform", name="many", parent=Vertices(mesh, [0, 1]))

    def test_constraint_sources_must_be_transforms_for_transform_types(self):
        """parent・point等のaddConstraintはtransform以外のターゲットをTypeErrorにしてコンストレイントを作らず、geometry等はシェイプを受ける。"""
        transform, mesh = self.cube()
        transform.getPlug("tx").set(5.0)
        network = self.create("network", "net")
        # parent/point などは拘束元の transform の値を使う。maya.cmds はシェイプを拘束元にすると
        # ターゲットの無い(追従しない)拘束を黙って作るため、Transform 以外は TypeError。
        shape_sources = {
            "shape": mesh,
            "shape Plug": mesh.getPlug("castsShadows"),
            "Vertex": Vertex(mesh, 0),
            "Vertices": Vertices(mesh, [0, 1]),
            "vertex name": transform.getName() + ".vtx[0]",
            "shape MPlug": mesh.getPlug("castsShadows").mplug(),
            "DG node": network,
        }
        for kind in ("parent", "point", "orient", "scale", "aim", "poleVector"):
            for label, source in shape_sources.items():
                with self.subTest(kind=kind, source=label):
                    target = self.create("transform", "t_{}_{}".format(kind, label.replace(" ", "")))
                    before = set(cmds.ls(type="constraint") or [])
                    with self.assertRaises(TypeError):
                        mlib.getNode(target).addConstraint(source, type=kind)
                    self.assertEqual(set(cmds.ls(type="constraint") or []), before)
        # Transform の Plug は所有 Transform を拘束元にする(拘束先が追従する)。
        followed = self.create("transform", "followed")
        constraint = mlib.getNode(followed).addConstraint(transform.getPlug("tx"), type="point")
        self.assertEqual([node.getName(full=True) for node in constraint.getTargets()], [transform.getName(full=True)])
        self.assertAlmostEqual(followed.getPlug("tx").get(), 5.0)
        # シェイプを使う型はシェイプ・Component を拘束元にできる。
        for kind in ("geometry", "normal", "pointOnPoly"):
            for label, source in (("shape Plug", mesh.getPlug("castsShadows")), ("Vertex", Vertex(mesh, 0))):
                with self.subTest(kind=kind, source=label):
                    target = self.create("transform", "s_{}_{}".format(kind, label.replace(" ", "")))
                    result = mlib.getNode(target).addConstraint(source, type=kind)
                    self.assertEqual([node.getName(full=True) for node in result.getTargets()], [transform.getName(full=True)])

    def test_constraint_string_sources_resolve_owner_nodes(self):
        """addConstraintはアトリビュート名・頂点名の文字列を所有ノードへ解決し、一意でない名前・無い名前はRuntimeError、空文字列とNoneはTypeError。"""
        dup1, dup2 = self.duplicates()
        dup2.getPlug("tx").set(5.0)
        target = self.create("transform", "target")
        # "node.attribute" の文字列も所有ノードを拘束元にする(maya.cmds へプラグ名のまま
        # 渡すと拘束元として扱われない)。
        constraint = mlib.getNode(target).addConstraint(dup2.getName() + ".tx", type="point")
        self.assertEqual([node.getName(full=True) for node in constraint.getTargets()], [dup2.getName(full=True)])
        self.assertAlmostEqual(cmds.getAttr(target.getPlug("tx")), 5.0)
        _, mesh = self.cube()
        other = self.create("transform", "other")
        geometry = other.addConstraint(mesh.getName() + ".vtx[0]", type="geometry")
        self.assertEqual([node.getName(full=True) for node in geometry.getTargets()], [mesh.getTransform().getName(full=True)])
        for source, error in ((dup1.getName(short=True), RuntimeError), (self.ns("missing"), RuntimeError), ("", TypeError), (None, TypeError)):
            with self.subTest(source=source):
                with self.assertRaises(error):
                    mlib.getNode(target).addConstraint(source, type="point")

    def duplicate_cubes(self):
        """短い名前が重複する |cg1|cb と |cg2|cb(シェイプはどちらも cbShape)を作成する。"""
        groups = [self.create("transform", f"cg{index:d}") for index in (1, 2)]
        first = cmds.parent(cmds.polyCube(name="cb", constructionHistory=False)[0], groups[0].getName(full=True))[0]
        copy = cmds.parent(cmds.duplicate(first)[0], groups[1].getName(full=True))[0]
        copy = cmds.rename(copy, "cb")
        cmds.rename(cmds.listRelatives(copy, shapes=True, fullPath=True)[0], "cbShape")
        self.assertEqual(len(cmds.ls(self.ns("cbShape"))), 2)
        return groups

    def test_node_resolution_errors(self):
        """Nodeとmlib.getNodeは一意でない名前・無い名前・空や削除済みのAPIオブジェクトをRuntimeError、アトリビュートのMObjectをTypeErrorにする。"""
        dup1, _ = self.duplicates()
        _, mesh = self.cube()
        self.duplicate_cubes()
        # 同名ノードがあるとプラグ名・コンポーネント名も複数に一致し、最初の一致を黙って返さない。
        for name in (dup1.getName(short=True) + ".tx", dup1.getName(short=True), self.ns("cbShape.vtx[0]"), self.ns("cb.worldMatrix[0]")):
            with self.subTest(name=name):
                self.assertEqual(len(cmds.ls(name)), 2)
                with self.assertRaises(RuntimeError) as context:
                    Node(name)
                self.assertIn("名前が一意ではありません", str(context.exception))
                with self.assertRaises(RuntimeError):
                    mlib.getNode(name)
        with self.assertRaises(RuntimeError) as context:
            Node(self.ns("doesNotExist"))
        self.assertIn("見つかりません", str(context.exception))
        # Components は所有シェイプ、アトリビュートの MObject は TypeError、空・削除済みは RuntimeError。
        self.assertIsInstance(mlib.getNode(Vertices(mesh, [0, 1])), Mesh)
        with self.assertRaises(TypeError):
            mlib.getNode(mesh.getPlug("visibility").mplug().attribute())
        with self.assertRaises(RuntimeError):
            mlib.getNode(om2.MObject())
        with self.assertRaises(RuntimeError):
            mlib.getNode(om2.MDagPath())
        doomed = self.create("transform", "doomed")
        handle_object, path = doomed.mnode(), doomed.mpath()
        cmds.delete(doomed)
        for value in (handle_object, path):
            with self.subTest(value=type(value).__name__):
                with self.assertRaises(RuntimeError):
                    mlib.getNode(value)

    def test_patterns_matching_multiple_nodes_are_not_resolved_to_the_first(self):
        """複数のノードに一致するパターンはNode・mlib.getNodeでRuntimeErrorになり、1件だけ一致するパターンはそのノードを返す。"""
        # 以前の Node(...)/mlib.getNode はパターンの最初の一致を返していた。現在は RuntimeError で、
        # パターンは mlib.ls で扱う(一致が1つだけのパターンはそのノードを返す)。
        bulk = [self.create("transform", f"bulk{index:d}") for index in range(3)]
        lonely = self.create("transform", "lonely1")
        pattern = self.ns("bulk*")
        self.assertEqual(len(cmds.ls(pattern)), 3)
        for factory in (Node, mlib.getNode):
            with self.subTest(factory=factory.__name__):
                with self.assertRaises(RuntimeError) as context:
                    factory(pattern)
                self.assertIn("名前が一意ではありません", str(context.exception))
        self.assertEqual(mlib.getNode(self.ns("lonely*")).getName(full=True), lonely.getName(full=True))
        self.assertEqual(sorted(node.getName(full=True) for node in mlib.ls(pattern)), sorted(node.getName(full=True) for node in bulk))


class InstanceSpecificWrapperTest(_InteropCase):
    """インスタンスのパスを保持するラッパーと、名前からのインスタンスの解決を検証する。"""

    def instanced_box(self):
        """|box と |grpB|box1 の2つのインスタンスを持つシェイプを作成する。"""
        box, _ = self.cube("box")
        group = self.create("transform", "grpB")
        instance = cmds.instance(box.getName(full=True), name="box1")[0]
        instance = cmds.parent(instance, group.getName(full=True))[0]
        second = Node(cmds.listRelatives(instance, shapes=True, fullPath=True)[0])
        first = Node(cmds.listRelatives(box.getName(full=True), shapes=True, fullPath=True)[0])
        self.assertNotEqual(first.getName(full=True), second.getName(full=True))
        return first, second, group

    def test_deleting_the_held_instance_does_not_retarget(self):
        """ノードが残っていても消失したインスタンスへ操作しない。"""
        first, second, group = self.instanced_box()
        vertex = Vertex(second, 1)
        cmds.delete(group.getName(full=True) + "|" + self.ns("box1"))
        self.assertTrue(second.isValid())
        for operation in (lambda: second.getName(full=True), second.getName, lambda: vertex.getName(full=True)):
            with self.assertRaises(RuntimeError):
                operation()
        self.assertTrue(first.isValid())

    def test_names_keep_the_instance(self):
        """インスタンスのシェイプのPlug・Vertexの名前から解決したノードは、同じインスタンスのパスを保つ。"""
        from mlib.plugs.plug import Plug

        first, second, _ = self.instanced_box()
        plug = second.getPlug("castsShadows")
        self.assertEqual(mlib.getNode(str(plug)).getName(full=True), second.getName(full=True))
        self.assertEqual(mlib.getNode(plug.getName(full=True)).getName(full=True), second.getName(full=True))
        self.assertEqual(Plug._resolve_input(str(plug)).getNode().getName(full=True), second.getName(full=True))
        self.assertEqual(mlib.getNode(str(first.getPlug("castsShadows"))).getName(full=True), first.getName(full=True))
        self.assertEqual(Node(str(Vertex(second, 0))).getName(full=True), second.getName(full=True))
        self.assertEqual([item.getNode().getName(full=True) for item in Selection([str(plug)]).getPlugs()], [second.getName(full=True)])
        # 現在の選択(MSelectionList)はアトリビュートのインスタンスを保持しないが、インスタンスごとの
        # アトリビュート(worldMatrix[1])は要素番号のインスタンスとして取得できる。
        world = second.getPlug("worldMatrix")[1]
        cmds.select(str(world))
        captured = Selection.capture()
        self.assertEqual([item.getNode().getName(full=True) for item in captured.getPlugs()], [second.getName(full=True)])
        self.assertEqual([item.getName(full=True) for item in captured.getPlugs()], [world.getName(full=True)])

    def test_transform_name_keeps_the_instance_of_shape_attributes(self):
        """transformの名前でシェイプのアトリビュートを指すと、その名前が指すインスタンスのシェイプへ解決する。"""
        from mlib.plugs.plug import Plug

        box, _ = self.cube("box")
        instance = cmds.ls(cmds.instance(box.getName(full=True), name="box1")[0], long=True)[0]
        shape = instance + "|" + self.ns("boxShape")
        # transform の名前でシェイプのアトリビュートを指す場合も、名前が指すインスタンスのシェイプになる。
        for text in (instance + ".castsShadows", self.ns("box1.castsShadows")):
            with self.subTest(text=text):
                self.assertEqual(Plug._resolve_input(text).getNode().getName(full=True), shape)
                self.assertEqual(mlib.getNode(text).getName(full=True), shape)
                self.assertEqual([item.getNode().getName(full=True) for item in Selection([text]).getPlugs()], [shape])
        self.assertEqual(
            Plug._resolve_input(box.getName(full=True) + ".castsShadows").getNode().getName(full=True), box.getName(full=True) + "|" + self.ns("boxShape")
        )

    def test_world_space_attributes_follow_indirect_instances(self):
        """祖先がインスタンスのノードはworldMatrixの要素とgetMatrix・getTranslationのworldSpaceが自分のインスタンスの値になる。"""
        group = self.create("transform", "g")
        child = self.create("transform", "child", group)
        first = self.create("transform", "grandchild", child)
        instance = cmds.ls(cmds.instance(group.getName(full=True), name="gi")[0], long=True)[0]
        cmds.setAttr(instance + ".translateX", 10)
        second = Node(instance + "|" + self.ns("child") + "|" + self.ns("grandchild"))
        self.assertEqual(second.mpath().instanceNumber(), 1)
        # 祖先のインスタンス化による間接インスタンスも、評価前から要素として扱う。
        world = second.getPlug("worldMatrix")
        self.assertEqual([plug.getName(full=True) for plug in world.getElement()], [world.getName(full=True) + "[0]", world.getName(full=True) + "[1]"])
        self.assertEqual(sorted(world.get()), [0, 1])
        self.assertEqual(world[1].getName(full=True), world.getName(full=True) + "[1]")
        # getMatrix(ws=True) はラッパーが保持するインスタンスの worldMatrix を使う。
        self.assertEqual(list(second.getMatrix(worldSpace=True)), cmds.getAttr(world.getName(full=True) + "[1]"))
        self.assertAlmostEqual(next(iter(second.getTranslation(worldSpace=True, at=4))), 10.0)
        self.assertAlmostEqual(next(iter(first.getTranslation(worldSpace=True, at=4))), 0.0)
        self.assertEqual(list(first.getMatrix(worldSpace=True)), cmds.getAttr(first.getName(full=True) + ".worldMatrix[0]"))


class ComponentNamedAttributeTest(_InteropCase):
    """コンポーネント名としても解釈されるアトリビュート(pnts・controlPoints)の名前を検証する。"""

    def test_str_plug_round_trips(self):
        """pnts[3]やcontrolPoints[1]のstrはPlugへ解決し直せて接続にも使え、コンポーネントの名前と範囲指定はTypeError。"""
        from mlib.plugs.plug import Plug

        transform, mesh = self.cube("pc")
        point = mesh.getPlug("pnts")[3]
        # MSelectionList は "pcShape.pnts[3]" を頂点として登録するが、アトリビュートとして解決できる。
        self.assertEqual(Plug._resolve_input(str(point)).getName(full=True), point.getName(full=True))
        self.assertEqual(Plug._resolve_input(str(point) + ".pntx").getName(full=True), point.getName(full=True) + ".pntx")
        self.assertEqual(Plug._resolve_input(mesh.getName() + ".pt[3].px").getName(full=True), point.getName(full=True) + ".pntx")
        self.assertEqual(Plug._resolve_input(transform.getName() + ".pnts[3]").getName(full=True), point.getName(full=True))
        source = self.create("transform", "src")
        source.getPlug("translate").connectTo(str(point))
        self.assertTrue(cmds.isConnected(str(source.getPlug("translate")), str(point)))
        self.assertTrue(point.isConnected(str(source.getPlug("translate"))))
        curve = Node(cmds.curve(degree=1, point=[(0, 0, 0), (1, 0, 0)], name="crv")).getShape()
        control_point = curve.getPlug("controlPoints")[1]
        self.assertEqual(Plug._resolve_input(str(control_point)).getName(full=True), control_point.getName(full=True))
        # ノードを求める場合は、コンポーネントと同じく所有シェイプになる。
        self.assertEqual(mlib.getNode(str(point)).getName(full=True), mesh.getName(full=True))
        # コンポーネントの名前・範囲指定はアトリビュートではない。
        for text in (mesh.getName() + ".vtx[3]", mesh.getName() + ".pnts[0:3]"):
            with self.subTest(text=text):
                with self.assertRaises(TypeError):
                    Plug._resolve_input(text)

    def test_resolving_does_not_create_tweaks(self):
        """controlPoints・pnts・worldMatrixの名前をPlugへ解決しても、マルチアトリビュートの要素は作られない。"""
        from mlib.plugs.plug import Plug

        transform, mesh = self.cube("pc")
        # mesh の controlPoints[i] を問い合わせると Maya は pnts[i] を作り、範囲外の pnts[40] を
        # 問い合わせると pnts[7] を作る。Plug の生成ではどちらも残さない。
        for suffix in (".controlPoints[2]", ".pnts[40]", ".controlPoints[40]", ".cp[5].xv"):
            with self.subTest(suffix=suffix):
                Plug._resolve_input(mesh.getName() + suffix)
                self.assertEqual(list(mesh.getPlug("pnts").mplug().getExistingArrayAttributeIndices()), [])
        # ワールド空間アトリビュートも要素を作らない(アトリビュート型の判定で評価も起こさない)。
        world = transform.getPlug("worldMatrix").mplug()
        before = list(world.getExistingArrayAttributeIndices())
        Plug._resolve_input(transform.getName() + ".worldMatrix[7]")
        transform.getPlug("worldMatrix[0]")
        self.assertEqual(list(world.getExistingArrayAttributeIndices()), before)
        self.assertNotIn(7, before)


class PlugCreationSideEffectTest(_InteropCase):
    """Plug の生成がシーンを変更しないこと(マルチアトリビュートの要素を作らない・異常終了しないこと)を検証する。"""

    def existing(self, plug):
        return list(plug.mplug().getExistingArrayAttributeIndices())

    def test_plug_creation_never_creates_elements(self):
        """存在しない要素のPlugを作ってもマルチアトリビュートの要素は増えず、setで書き込んだときに初めてできる。"""
        from mlib.plugs.plug import Plug

        averages = [self.create("plusMinusAverage", f"pma{index:d}") for index in range(3)]
        # 同じアトリビュートを何度 Plug にしても(以前はキャッシュの状態で結果が変わっていた)要素は作られない。
        Plug._resolve_input(averages[0].getName() + ".input1D[10]")
        Plug._resolve_input(averages[1].getName() + ".input1D[10]")
        averages[1].getPlug("input1D[12]")
        Selection([averages[2].getName() + ".input1D[11]"])
        for average in averages:
            self.assertEqual(self.existing(average.getPlug("input1D")), [])
        meshes = [self.cube(f"cube{index:d}")[1] for index in range(2)]
        for mesh in meshes:
            child = Plug._resolve_input(mesh.getName() + ".pnts[50].pntx")
            self.assertEqual(child.getName(full=True), mesh.getName() + ".pnts[50].pntx")
            self.assertEqual(self.existing(mesh.getPlug("pnts")), [])
        # 動的アトリビュートも要素を作らない。
        network = self.create("network", "net")
        network.addAttr("values", attributeType="double", multi=True)
        Plug._resolve_input(network.getName() + ".values[4]")
        network.getPlug("values")[2].set(0)
        self.assertEqual(self.existing(network.getPlug("values")), [2])
        Plug(network, network.getPlug("values").mplug().elementByLogicalIndex(7))
        self.assertEqual(self.existing(network.getPlug("values")), [2])
        # 既存要素・接続された要素はそのまま。
        source = self.create("transform", "source")
        cmds.connectAttr(source.getPlug("tx"), averages[0].getName() + ".input1D[3]")
        self.assertTrue(Plug._resolve_input(averages[0].getName() + ".input1D[3]").isConnected(destination=False))
        self.assertEqual(self.existing(averages[0].getPlug("input1D")), [3])
        # 要素は参照への書込みで作成する。
        created = averages[1].getPlug("input1D")[5]
        created.set(0)
        self.assertEqual(self.existing(averages[1].getPlug("input1D")), [5])
        self.assertEqual(created.getName(full=True), averages[1].getName() + ".input1D[5]")

    def test_blend_shape_weight_plugs_do_not_create_target_elements(self):
        """blendShapeのweightの要素のPlugを作っても、parentDirectory等のマルチアトリビュートの要素は増えない。"""
        from mlib.plugs.plug import Plug

        base = cmds.polyCube(name="base")[0]
        target = cmds.polyCube(name="target")[0]
        blend = mlib.getNode(cmds.blendShape(target, base, name="blend")[0])
        arrays = ("weight", "parentDirectory", "nextTarget", "targetVisibility", "targetParentVisibility", "inputTarget[0].inputTargetGroup")
        before = {name: self.existing(blend.getPlug(name)) for name in arrays}
        # maya.cmds で weight[5] の型を問い合わせると parentDirectory[5] なども作られる。
        weight = Plug._resolve_input(blend.getName() + ".weight[5]")
        self.assertEqual(type(weight).__name__, "FloatPlug")
        blend.getPlug("weight[7]")
        mlib.DrivenKey(self.create("transform", "driver").getPlug("tx"), blend.getName() + ".weight[0]")
        Selection([blend.getName() + ".weight[6]"])
        self.assertEqual({name: self.existing(blend.getPlug(name)) for name in arrays}, before)

    def test_internal_attributes_resolve_without_errors_or_changes(self):
        """meshの内部アトリビュートとpatchUVIdsの無い要素は、要素を作らずにPlugにでき、未作成の内部データのgetはRuntimeError。"""
        from mlib.plugs.plug import Plug

        _, mesh = self.cube()
        arrays = ("edge", "face", "vrts", "uvpt", "pnts")
        before = {name: self.existing(mesh.getPlug(name)) for name in arrays}
        # mesh の内部アトリビュートは maya.cmds.getAttr(type=True) では例外になるが、アトリビュート定義から型を求める。
        for path, expected in (("edge[1]", "long3"), ("face[1]", "polyFaces"), ("vrts[10]", "float3"), ("uvpt[16]", "float2"), ("edge[500]", "long3")):
            with self.subTest(plug=path):
                plug = mesh.getPlug(path)
                self.assertEqual(attributeType(plug.mplug()), expected)
                self.assertEqual(Plug._resolve_input(plug.getName(full=True)).mplug(), plug.mplug())
        self.assertEqual({name: self.existing(mesh.getPlug(name)) for name in arrays}, before)
        # nurbsSurface の patchUVIds の存在しない要素は、maya.cmds で型を問い合わせると Maya が
        # 異常終了する。Plug の生成は maya.cmds へ問い合わせないため安全に扱える。
        surface = Node(cmds.sphere(name="surface", constructionHistory=False)[0]).getShape()
        patch = surface.getPlug("patchUVIds")
        count = len(self.existing(patch))
        for plug in (Plug._resolve_input(surface.getName() + ".patchUVIds[999]"), surface.getPlug("patchUVIds[998]")):
            self.assertEqual(plug.mplug().logicalIndex() in (998, 999), True)
        self.assertEqual(len(self.existing(patch)), count)
        # 内部のデータ型の存在しない要素は、値を読むと Maya が異常終了する場合があるため、
        # 未作成の内部データの値取得を拒否する(maya.cmds・MPlugのどちらでも読まない)。
        self.assertTrue(is_internal_data_type(patch.mplug()))
        for call in (lambda: surface.getPlug("patchUVIds[3]").get(),):
            with self.assertRaises(RuntimeError):
                call()
        self.assertEqual(len(self.existing(patch)), count)
        self.assertEqual(patch.get(), {})
        for plug in (mesh.getPlug("pnts"), mesh.getPlug("outMesh"), surface.getPlug("local")):
            self.assertFalse(is_internal_data_type(plug.mplug()))

    def test_generic_attributes_read_matrices_without_changing_reference_type(self):
        """genericアトリビュートのPlugは基底のPlugのままで、getは接続元に応じてMatrix・tuple・floatを返す。"""
        from mlib.plugs.plug import Plug

        source = self.create("transform", "src")
        source.getPlug("t").set((2.0, 0.0, 0.0))
        choices = {}
        for label, plug in (("matrix", source.getPlug("worldMatrix[0]")), ("double3", source.getPlug("translate")), ("double", source.getPlug("tx"))):
            choice = self.create("choice", "choice_" + label)
            cmds.connectAttr(str(plug), choice.getName() + ".input[0]")
            choices[label] = choice
        # genericの参照は基底Plugを維持し、値の取得時にMatrixへ変換する。
        for path in ("output", "input[0]"):
            with self.subTest(path=path):
                plug = choices["matrix"].getPlug(path)
                self.assertIs(type(plug), Plug)
                self.assertEqual(type(plug.get()).__name__, "Matrix")
                self.assertAlmostEqual(list(plug.get())[12], 2.0)
        # 数値の組を保持する generic アトリビュートは子を持たないため基底の Plug のまま(get() は tuple)。
        output = choices["double3"].getPlug("output")
        self.assertIs(type(output), Plug)
        self.assertEqual(output.get(), (2.0, 0.0, 0.0))
        self.assertIs(type(choices["double"].getPlug("output")), Plug)
        self.assertEqual(choices["double"].getPlug("output").get(), 2.0)
        # 存在しない要素の Plug は値を読まない(要素を作らない)。
        choices["matrix"].getPlug("input[5]")
        Plug._resolve_input(choices["matrix"].getName() + ".input[6]")
        self.assertEqual(self.existing(choices["matrix"].getPlug("input")), [0])

    def test_value_dependent_attributes_avoid_evaluation(self):
        """genericアトリビュートのPlugの作成と接続の取得は上流のexpressionを評価せず、dragFieldのgeometryも要素を作らない。"""
        # 入力接続のある要素は接続元のアトリビュートの型を使い、上流を評価しない。
        from mlib.plugs.plug import Plug

        counter = "mlibInteropEval_" + uuid.uuid4().hex[:8]
        source = self.create("transform", "src")
        middle = self.create("transform", "mid")
        cmds.expression(
            string=f"global int ${counter}; ${counter}++; {middle.getName()}.rx = {source.getName()}.tx * 2; {middle.getName()}.tx = {source.getName()}.tx;",
            name="counter",
        )
        choice = self.create("choice", "choice")
        cmds.connectAttr(middle.getPlug("worldMatrix[0]"), choice.getName() + ".input[0]")
        driven = self.create("transform", "driven")
        cmds.connectAttr(middle.getPlug("rx"), driven.getPlug("tx"))  # unitConversion(generic アトリビュート)を経由する
        cmds.getAttr(driven.getPlug("tx"))
        cmds.getAttr(choice.getName() + ".output")

        def count():
            # GUI では $tmp などの一般的な名前が別の型のグローバル変数として既に存在するため、固有の名前で読む。
            return int(mel.eval(f"global int ${counter}; ${counter}_read = ${counter};"))

        cmds.setAttr(source.getPlug("tx"), 5.0)
        before = count()
        destinations = middle.getPlug("rx").getConnections(output=True)
        element = choice.getPlug("input[0]")
        self.assertEqual(count(), before)
        self.assertIs(type(element), Plug)
        self.assertEqual([type(plug).__name__ for plug in destinations], ["Plug"])
        # 出力参照も値を読まない。実際のgetで初めてDGを評価する。
        output = choice.getPlug("output")
        self.assertIs(type(output), Plug)
        self.assertEqual(count(), before)
        self.assertIsInstance(output.get(), mlib.Matrix)
        # 読み取りできない generic アトリビュート(transform 系ノード共通の geometry)は値を読まない。
        # field は geometry の評価で falloffCurve[0] などの要素を作るため、読むとシーンが変わる。
        field = Node(cmds.createNode("dragField", name="drag", skipSelect=True))
        arrays = ("falloffCurve", "curveRadius", "axialMagnitude")
        before = {name: self.existing(field.getPlug(name)) for name in arrays}
        self.assertIs(type(field.getPlug("geometry")), Plug)
        Plug._resolve_input(field.getName() + ".geometry")
        self.assertGreater(len(field.getPlugs()), 100)
        self.assertEqual({name: self.existing(field.getPlug(name)) for name in arrays}, before)

    def test_chained_value_dependent_sources_evaluate_only_when_read(self):
        """genericアトリビュートが連なる接続では、Plugの作成では上流を評価せず、getで初めて評価する。"""
        # genericの参照作成では接続元を評価せず、getで現在の値を読む。
        counter = "mlibInteropChain_" + uuid.uuid4().hex[:8]
        source = self.create("transform", "src")
        middle = self.create("transform", "mid")
        cmds.expression(
            string=f"global int ${counter}; ${counter}++; {middle.getName()}.rx = {source.getName()}.tx * 2; {middle.getName()}.tx = {source.getName()}.tx;",
            name="counter",
        )
        driven = self.create("transform", "driven")
        cmds.connectAttr(middle.getPlug("rx"), driven.getPlug("tx"))  # unitConversion(generic アトリビュート)を経由する
        conversion = cmds.listConnections(str(driven.getPlug("tx")), source=True, destination=False, type="unitConversion")[0]
        upstream = self.create("choice", "upstream")
        cmds.connectAttr(middle.getPlug("worldMatrix[0]"), upstream.getName() + ".input[0]")
        chains = {}
        for label, output in (("unitConversion", conversion + ".output"), ("choice", upstream.getName() + ".output")):
            downstream = self.create("choice", "down_" + label)
            cmds.connectAttr(output, downstream.getName() + ".input[0]")
            chains[label] = downstream

        def count():
            # GUI では $tmp などの一般的な名前が別の型のグローバル変数として既に存在するため、固有の名前で読む。
            return int(mel.eval(f"global int ${counter}; ${counter}_read = ${counter};"))

        for label, expected in (("unitConversion", Plug), ("choice", None)):
            with self.subTest(source=label):
                cmds.getAttr(chains[label].getName() + ".input[0]")
                cmds.setAttr(source.getPlug("tx"), float(count() + 1))
                before = count()
                element = chains[label].getPlug("input[0]")
                self.assertEqual(count(), before)
                self.assertIs(type(element), Plug)
                value = element.get()
                self.assertGreater(count(), before)
                if expected is None:
                    self.assertIsInstance(value, mlib.Matrix)

    def test_reference_creation_does_not_have_value_evaluation_side_effects(self):
        """constraintGeometryのPlugを作ってもworldMeshの要素は増えない(cmds.getAttrの型の問い合わせでは増える)。"""
        # generic参照の構築は値を読まない。cmds型照会による評価副作用とは区別する。
        from mlib.plugs.plug import Plug

        def existing_after(read):
            transform, mesh = self.cube("gcube")
            instance = cmds.instance(transform.getName(full=True), name="gcubeInst")[0]
            locator = self.create("transform", "loc")
            constraint = cmds.geometryConstraint(instance, locator.getName(full=True))[0]
            before = list(mesh.getPlug("worldMesh").mplug().getExistingArrayAttributeIndices())
            read(constraint + ".constraintGeometry")
            after = list(mesh.getPlug("worldMesh").mplug().getExistingArrayAttributeIndices())
            cmds.delete(constraint, locator.getName(full=True), instance, transform.getName(full=True))
            return before, after

        mlib_result = existing_after(Plug._resolve_input)
        cmds_result = existing_after(lambda name: cmds.getAttr(name, type=True))
        self.assertEqual(mlib_result, ([1], [1]))
        self.assertEqual(cmds_result, ([1], [0, 1]))

    def test_plugs_of_deleted_nodes_do_not_touch_nodes_with_the_same_name(self):
        """削除したノードのMultiPlugの操作はRuntimeErrorで、同じ名前で作り直したノードに要素を作らない。"""
        network = self.create("network", "net")
        network.addAttr("values", attributeType="double", multi=True)
        network.getPlug("values")[2].set(1.0)
        multi_plug = network.getPlug("values")
        name = network.getName()
        cmds.delete(network.getName(full=True))
        replacement = self.create("network", "net")
        replacement.addAttr("values", attributeType="double", multi=True)
        self.assertEqual(replacement.getName(), name)
        # 削除済みノードの名前で問い合わせると、同じ名前の新しいノードに要素ができてしまう。
        calls = {
            "element": lambda: multi_plug.getElement(2),
            "getitem": lambda: multi_plug[2],
            "elements": multi_plug.getElement,
            "elementPhysical": lambda: multi_plug.getElement(0, physical=True),
            "connectedIndices": lambda: multi_plug.getIndices(connected=True),
            "get": multi_plug.get,
            "remove": lambda: multi_plug.removeElement(2),
            "getNextAvailableElement": multi_plug.getNextAvailableElement,
            "Plug": lambda: Plug(network, multi_plug.mplug().elementByLogicalIndex(4)),
        }
        for label, call in calls.items():
            with self.subTest(call=label):
                with self.assertRaises(RuntimeError):
                    call()
        self.assertEqual(self.existing(replacement.getPlug("values")), [])

    def test_message_multi_elements_exist_once_connected(self):
        """message型のマルチアトリビュートのgetNextAvailableElementは、接続するまで同じ番号を返し、接続後は次の番号を返す。"""
        network = self.create("network", "net")
        network.addAttr("links", attributeType="message", multi=True)
        multi_plug = network.getPlug("links")
        first = multi_plug.getNextAvailableElement(startIndex=0)
        self.assertEqual(first.getName(full=True), network.getName() + ".links[0]")
        # message 型の要素は値を持たないため作成できず、接続するまでは同じ番号を返す。
        self.assertEqual(multi_plug.getElement(), [])
        self.assertEqual(multi_plug.getNextAvailableElement(startIndex=0).getName(full=True), first.getName(full=True))
        self.create("network", "src").getPlug("message").connectTo(first)
        self.assertEqual([plug.getName(full=True) for plug in multi_plug.getElement()], [first.getName(full=True)])
        self.assertEqual(multi_plug.getNextAvailableElement(startIndex=0).getName(full=True), network.getName() + ".links[1]")


class PlugValidityTest(_InteropCase):
    """所有ノード・動的アトリビュートが削除された Plug を安全に扱えることを検証する。"""

    def test_deleted_dynamic_attribute(self):
        """削除した動的アトリビュートのPlugは無効でstrが空文字列、get・set等はRuntimeError、同じ名前で追加し直しても無効のまま。"""
        node = self.create("transform", "t")
        plug = node.addAttr("foo", attributeType="double")
        multi_plug = node.addAttr("arr", attributeType="double", multi=True)
        multi_plug[2].set(3.0)
        cmds.addAttr(node.getName(), longName="cmp", attributeType="double3")
        for axis in "XYZ":
            cmds.addAttr(node.getName(), longName="cmp" + axis, attributeType="double", parent="cmp")
        compound = node.getPlug("cmp")
        child = compound[0]
        self.assertTrue(plug.isValid())
        for name in ("foo", "arr", "cmp"):
            cmds.deleteAttr(node.getName() + "." + name)
        # 削除済みのアトリビュートの MPlug で値を読み書きすると Maya が異常終了するため、RuntimeError にする。
        for item in (plug, multi_plug, compound, child):
            with self.subTest(plug=type(item).__name__):
                self.assertFalse(item.isValid())
                self.assertEqual(str(item), "")
                self.assertEqual(repr(item), f"<{type(item).__name__} invalid>")
                self.assertFalse(cmds.objExists(str(item)))
                with self.assertRaises(RuntimeError):
                    item.get()
        for call in (
            lambda: plug.set(1.0),
            lambda: plug.set(1.0, fast=True),
            lambda: compound.set((1, 2, 3)),
            multi_plug.getElement,
            lambda: multi_plug[2],
            multi_plug.getNextAvailableElement,
            lambda: compound[0],
            plug.reset,
            child.getParent,
        ):
            with self.assertRaises(RuntimeError):
                call()
        with self.assertRaises(ValueError):
            mlib.select(plug)
        # 同じ名前で追加し直しても、古い Plug は別のアトリビュートとして無効のまま。
        node.addAttr("foo", attributeType="double")
        self.assertFalse(plug.isValid())
        with self.assertRaises(RuntimeError):
            plug.get()
        self.assertTrue(node.getPlug("foo").isValid())
        self.assertEqual(node.getPlug("foo").get(), 0.0)

    def test_raw_mplug_of_deleted_dynamic_attribute(self):
        """削除したアトリビュートの生のMPlugは、名前への変換とmlib.selectがValueError、Plugへの解決がRuntimeError。"""
        # 生の MPlug も、削除済みのアトリビュートなら名前へ変換せず ValueError にする(以前は "t." や
        # "t.foo" を返し、mlib.select がノードを黙って選択していた)。
        from mlib.core.object import Object
        from mlib.plugs.plug import Plug

        state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(state=True)
        try:
            for label in ("undoable", "without undo"):
                with self.subTest(delete=label):
                    node = self.create("transform", "t")
                    mplug = om2.MPlug(node.addAttr("foo", attributeType="double").mplug())
                    self.assertTrue(Plug._mplug_attribute_exists(mplug))
                    self.assertEqual(Object._input_name(mplug), node.getName() + ".foo")
                    if label == "undoable":
                        cmds.deleteAttr(node.getName() + ".foo")
                    else:
                        cmds.undoInfo(stateWithoutFlush=False)
                        try:
                            cmds.deleteAttr(node.getName() + ".foo")
                        finally:
                            cmds.undoInfo(stateWithoutFlush=True)
                    self.assertFalse(Plug._mplug_attribute_exists(mplug))
                    cmds.select(clear=True)
                    for call in (lambda: Object._input_name(mplug), lambda: mlib.select(mplug), lambda: Object._input_names([mplug])):
                        with self.assertRaises(ValueError):
                            call()
                    self.assertEqual(cmds.ls(selection=True), [])
                    with self.assertRaises(RuntimeError):
                        Plug._resolve_input(mplug)
                    cmds.delete(node.getName(full=True))
        finally:
            cmds.undoInfo(state=state)

    def test_node_arguments_reject_deleted_attributes(self):
        """アトリビュートだけ削除されたPlug・MPlugをノードの引数へ渡すとDeletedAttributeError(ValueError)で、Undoで戻れば解決できる。"""
        # 所有ノードは有効なままアトリビュートだけが削除された Plug・MPlug は、ノードが必要な引数でも
        # 所有ノードへ解決せず、mlib のコマンド(mlib.select など)と同じく ValueError にする。
        # クラスの親は1つにする決まりのため、RuntimeError の派生ではない。
        from mlib.nodes.node import Node
        from mlib.plugs.plug import DeletedAttributeError

        parent = self.create("transform", "parent")
        child = self.create("transform", "child", parent)
        target = self.create("transform", "target")
        plugs = {"parent": parent.addAttr("foo", attributeType="double"), "child": child.addAttr("foo", attributeType="double")}
        mplugs = {key: om2.MPlug(plug.mplug()) for key, plug in plugs.items()}
        self.assertEqual(mlib.getNode(mplugs["child"]).getName(full=True), child.getName(full=True))
        self.assertTrue(parent.isAncestorOf(plugs["child"], direct=True))
        state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(state=True)
        try:
            cmds.deleteAttr(parent.getName() + ".foo")
            cmds.deleteAttr(child.getName() + ".foo")
            with self.assertRaises(ValueError):
                mlib.getNode(mplugs["child"])
            # Undo でアトリビュートが戻れば、同じ Plug・MPlug を再び所有ノードへ解決できる。
            cmds.undo()
            for value in (plugs["child"], mplugs["child"]):
                self.assertEqual(mlib.getNode(value).getName(full=True), child.getName(full=True))
                self.assertTrue(parent.isAncestorOf(value, direct=True))
            cmds.deleteAttr(child.getName() + ".foo")
        finally:
            cmds.undoInfo(state=state)
        calls = {
            "Node": Node,
            "mlib.getNode": mlib.getNode,
            "to_node": Node._resolve_input,
            "constraint source": lambda value: mlib.getNode(target).addConstraint(value, type="point"),
            "constraint target": lambda value: mlib.getNode(value).addConstraint(target, type="point"),
            "addConstraint": lambda value: target.addConstraint(value, type="point"),
            "matchTransform": target.matchTransform,
        }
        for value in (plugs["child"], mplugs["child"]):
            for label, call in calls.items():
                with self.subTest(value=type(value).__name__, call=label):
                    with self.assertRaises(ValueError) as context:
                        call(value)
                    self.assertIsInstance(context.exception, DeletedAttributeError)
                    self.assertNotIsInstance(context.exception, RuntimeError)
            with self.assertRaises(ValueError):
                mlib.select(value)
        self.assertEqual(cmds.ls(self.ns("*"), type="pointConstraint"), [])
        # 判定メソッドは削除済みの対象に False を返す(削除前は True)。
        for value in (plugs["child"], mplugs["child"]):
            with self.subTest(owner="child", value=type(value).__name__):
                self.assertFalse(parent.isAncestorOf(value, direct=True))
                self.assertFalse(parent.isAncestorOf(value))

    def test_parent_queries_return_false_for_deleted_api_objects(self):
        """isAncestorOfは削除したノードを指すPlug・MObject・MDagPath・MPlugにFalseを返し、空のMObjectと無い名前はRuntimeError。"""
        parent = self.create("transform", "parent")
        child = self.create("transform", "child", parent)
        values = (child, child.getPlug("tx"), child.mnode(), child.mpath(), om2.MPlug(child.getPlug("tx").mplug()))
        for value in values:
            self.assertTrue(parent.isAncestorOf(value, direct=True))
        cmds.delete(child.getName(full=True))
        # 削除済みのノードを指す om2 オブジェクトも、削除済みの Node と同じく False(Node(...) は
        # RuntimeError)。空の MObject・存在しない名前は従来どおり RuntimeError。
        for value in values:
            with self.subTest(value=type(value).__name__):
                self.assertFalse(parent.isAncestorOf(value, direct=True))
                self.assertFalse(parent.isAncestorOf(value))
        with self.assertRaises(RuntimeError):
            mlib.getNode(values[2])
        for value in (om2.MObject(), self.ns("missing")):
            with self.subTest(value=repr(value)):
                with self.assertRaises(RuntimeError):
                    parent.isAncestorOf(value, direct=True)

    def test_renamed_attribute_and_undo(self):
        """名前を変えたアトリビュートのPlugは有効なままで、削除をUndoで取り消すと同じPlugで再び読める。"""
        node = self.create("transform", "t")
        plug = node.addAttr("foo", attributeType="double")
        plug.set(2.0)
        cmds.renameAttr(node.getName() + ".foo", "bar")
        # 名前を変更したアトリビュートは同じアトリビュートのまま有効。
        self.assertTrue(plug.isValid())
        self.assertEqual(str(plug), node.getName() + ".bar")
        self.assertEqual(plug.get(), 2.0)
        state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(state=True)
        try:
            cmds.deleteAttr(node.getName() + ".bar")
            self.assertFalse(plug.isValid())
            cmds.undo()
            # Undo で削除を取り消したアトリビュートは、同じ Plug で再び扱える。
            self.assertTrue(plug.isValid())
            self.assertEqual(plug.get(), 2.0)
        finally:
            cmds.undoInfo(state=state)

    def test_deleted_node_plug_raises_instead_of_returning_stale_value(self):
        """削除したノードのPlugは無効でstrが空文字列、get・setとノードのgetPlugはRuntimeError。"""
        node = self.create("transform", "t")
        plug = node.getPlug("tx")
        plug.set(3.0)
        cmds.delete(node.getName(full=True))
        self.assertFalse(plug.isValid())
        self.assertEqual(str(plug), "")
        with self.assertRaises(RuntimeError):
            plug.get()
        with self.assertRaises(RuntimeError):
            plug.set(1.0)
        with self.assertRaises(RuntimeError):
            node.getPlug("t")

    def test_plugs_of_nodes_deleted_without_undo(self):
        """Undoに残らない削除のあと、Plugの名前は空文字列で、アトリビュートの問い合わせ・get・set・connectToはRuntimeError。"""
        # Undo の対象から外れた削除(Undo 無効時の削除や flushUndo)では、削除済みノードの MPlug の
        # 名前・アトリビュートの問い合わせで Maya が異常終了するため、名前は空文字列、問い合わせは RuntimeError。
        node = self.create("transform", "t")
        node.addAttr("arr", attributeType="double", multi=True)[0].set(1.0)
        cmds.addAttr(node.getName(), longName="cmp", attributeType="double3")
        for axis in "XYZ":
            cmds.addAttr(node.getName(), longName="cmp" + axis, attributeType="double", parent="cmp")
        plugs = [node.getPlug("arr[0]"), node.getPlug("arr"), node.getPlug("cmpX"), node.getPlug("cmp"), node.getPlug("tx"), node.getPlug("worldMatrix[0]")]
        state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(stateWithoutFlush=False)
        try:
            cmds.delete(node.getName(full=True))
        finally:
            cmds.undoInfo(stateWithoutFlush=state)
        for plug in plugs:
            with self.subTest(plug=type(plug).__name__):
                self.assertFalse(plug.isValid())
                self.assertEqual(str(plug), "")
                self.assertEqual(plug.getName(), "")
                self.assertEqual(repr(plug), f"<{type(plug).__name__} invalid>")
                self.assertFalse(cmds.objExists(str(plug)))
                calls = [
                    plug.getAttributeName,
                    lambda: plug.getAttributeName(kind="short"),
                    lambda: plug.getAttributeName(kind="nice"),
                    plug.isLocked,
                    plug.getFlags,
                    plug.isConnected,
                    lambda: plug.isConnected(source=False),
                    lambda: plug.isConnected(destination=False),
                    plug.getDefault,
                    plug.getRange,
                    lambda: plug.getRange(soft=True),
                    plug.getParent,
                    lambda: plug.getParent(all=True),
                    lambda: plug.getConnections(input=True),
                    lambda: plug.getConnections(output=True),
                    plug.get,
                    lambda: plug.connectTo(self.create("transform", "x").getPlug("tx")),
                ]
                if not isinstance(plug, MultiPlug):
                    calls.append(lambda: plug.set(1.0))  # マルチアトリビュート全体の set() は常に TypeError
                for call in calls:
                    with self.assertRaises(RuntimeError):
                        call()
                # 構造の判定は例外にしない。要素が実在するかの確認(elements=True)も、無効なら False を返すだけ。
                self.assertIsInstance(plug.isMulti(), bool)
                self.assertIsInstance(plug.isMulti(element=True), bool)
                self.assertIsInstance(plug.isCompound(child=True), bool)
                self.assertFalse(plug.isValid(checkElementExists=True))

    def test_deleted_extension_attribute(self):
        """deleteExtensionで消した拡張アトリビュートのPlugは無効でstrが空文字列、getはRuntimeError。"""
        node_type = "network"
        name = "mlibInteropExt" + uuid.uuid4().hex[:8]
        cmds.addExtension(nodeType=node_type, longName=name, attributeType="double")
        try:
            network = self.create(node_type, "net")
            plug = network.getPlug(name)
            plug.set(2.0)
            self.assertTrue(plug.isValid())
            self.assertEqual(plug.get(), 2.0)
            cmds.deleteExtension(nodeType=node_type, attribute=name, forceDelete=True)
            self.assertFalse(plug.isValid())
            self.assertEqual(str(plug), "")
            with self.assertRaises(RuntimeError):
                plug.get()
        finally:
            if cmds.attributeQuery(name, type=node_type, exists=True):
                cmds.deleteExtension(nodeType=node_type, attribute=name, forceDelete=True)


class NodePlugPathTest(_InteropCase):
    """Node.getPlug() がアトリビュートパス・エイリアスを解決することを検証する。"""

    def test_attribute_paths(self):
        """getPlugは要素番号・短縮名・エイリアスを含むパスを正しい型のPlugにし、無いパスはAttributeError、要素番号を省いた子はRuntimeError。"""
        from mlib.plugs.plug import Plug

        average = self.create("plusMinusAverage", "pma")
        transform = self.create("transform", "t")
        base = cmds.polyCube(name="base")[0]
        target = cmds.polyCube(name="target")[0]
        blend = mlib.getNode(cmds.blendShape(target, base, name="blend")[0])
        group = "inputTarget[0].inputTargetGroup"
        before = list(blend.getPlug(group).mplug().getExistingArrayAttributeIndices())
        cases = [
            (average, "input1D[3]", "FloatPlug"),
            (average, "input3D[2].input3Dx", "FloatPlug"),
            (average, "input3D[2]", "CompoundPlug"),
            (average, "i3[2].i3x", "FloatPlug"),
            (transform, "worldMatrix[0]", "MatrixPlug"),
            (transform, "wm[0]", "MatrixPlug"),
            (blend, group + "[7].inputTargetItem[6000].inputComponentsTarget", "Plug"),
            (blend, "weight[0]", "FloatPlug"),
            (blend, "target", "FloatPlug"),  # weight[0] のエイリアス
        ]
        for node, path, class_name in cases:
            with self.subTest(path=path):
                plug = node.getPlug(path)
                self.assertEqual(type(plug).__name__, class_name)
                self.assertEqual(Plug._resolve_input(plug.getName(full=True)).mplug(), plug.mplug())
                self.assertTrue(node.hasAttr(path))
        self.assertEqual(blend.getPlug("weight[0]").mplug(), blend.getPlug("target").mplug())
        self.assertEqual(list(blend.getPlug(group).mplug().getExistingArrayAttributeIndices()), before)
        self.assertEqual(list(average.getPlug("input1D").mplug().getExistingArrayAttributeIndices()), [])
        for path in ("input1D[3].foo", "missing[0]", "input1D[0:3]", "operation[0]", "missing.child"):
            with self.subTest(path=path):
                with self.assertRaises(AttributeError):
                    average.getPlug(path)
                self.assertFalse(average.hasAttr(path))
        # マルチアトリビュートの要素の番号を含まないマルチアトリビュートであるコンパウンドアトリビュートの子は maya.cmds で解決できないため拒否する
        # (子がマルチアトリビュートの場合も同じ。inputTarget[-1].inputTargetGroup の MultiPlug は作らない)。
        with self.assertRaises(RuntimeError):
            average.getPlug("input3Dx")
        self.assertFalse(average.hasAttr("input3Dx"))
        for path in ("inputTargetGroup", "inputTargetItem", "inputComponentsTarget"):
            with self.subTest(path=path):
                with self.assertRaises(RuntimeError):
                    blend.getPlug(path)
                self.assertFalse(blend.hasAttr(path))
        self.assertEqual(type(blend.getPlug(group)).__name__, "MultiPlug")
        # Python のアトリビュートアクセスでは hasattr/getattr の既定値が使えるよう AttributeError にする。
        for node, name in ((average, "input3Dx"), (blend, "inputTargetGroup"), (average, "missingAttr")):
            with self.subTest(attribute=name):
                self.assertFalse(hasattr(node, name))
                self.assertIsNone(getattr(node, name, None))
                with self.assertRaises(AttributeError):
                    getattr(node, name)
        self.assertTrue(hasattr(average, "input1D"))
        # "親.子" の名前は findPlug の解決(Maya のバージョンで異なる)に従うが、いずれも拒否する。
        with self.assertRaises((RuntimeError, AttributeError)):
            average.getPlug("input3D.input3Dx")
        self.assertFalse(average.hasAttr("input3D.input3Dx"))


class NodeConstructionTest(_InteropCase):
    """Node(...) が入力を1回だけ解決して、型に応じたラッパーを返すことを検証する。"""

    def test_node_input_is_resolved_once(self):
        """Node・Transform・mlib.getNodeは入力を1回だけ解決して実際の型のラッパーを返し、JointにtransformはTypeError。"""
        from mlib.nodes import Transform
        from mlib.nodes import node as node_module

        joint = cmds.createNode("joint", name="jnt")
        transform = cmds.createNode("transform", name="xf")
        network = cmds.createNode("network", name="net")
        calls = []
        original = node_module._resolve_node

        def counting(value):
            calls.append(value)
            return original(value)

        node_module._resolve_node = counting
        try:
            # 未登録型(network)は動的クラスになるため、クラス名で比較する。
            cases = [
                (Node, joint, Joint),
                (Node, transform, Transform),
                (Node, network, "Network"),
                (Transform, joint, Joint),
                (Node, Node(joint).mnode(), Joint),
                (mlib.getNode, joint, Joint),
            ]
            for factory, value, expected in cases:
                with self.subTest(factory=getattr(factory, "__name__", factory), value=str(value)):
                    del calls[:]
                    result = factory(value)
                    if isinstance(expected, str):
                        self.assertEqual(type(result).__name__, expected)
                        self.assertIsInstance(result, Node)
                    else:
                        self.assertIs(type(result), expected)
                    self.assertTrue(result.isValid())
                    self.assertEqual(len(calls), 1)
        finally:
            node_module._resolve_node = original
        # 呼び出したクラスの派生でないラッパーも初期化されている。
        with self.assertRaises(TypeError):
            Joint(transform)


class CommandEdgeCaseTest(_InteropCase):
    """mlib のコマンドの細かな規則(None・曖昧な名前・文字列のアトリビュート名)を検証する。"""

    def test_ls_accepts_none_like_maya_cmds(self):
        """mlib.lsはcmds.lsと同じくNoneを受けて空の結果を返す。"""
        joint = self.create("joint", "j")
        children = cmds.listRelatives(joint.getName(full=True), children=True)
        self.assertIsNone(children)
        self.assertEqual(mlib.ls(children), [])
        self.assertEqual(len(mlib.ls(children, type="joint")), 0)
        self.assertEqual(cmds.ls(children, type="joint"), [])

    def test_objExists_matches_maya_cmds_for_strings(self):
        """mlib.objExistsは短い名前・アトリビュート名・無い名前でcmds.objExistsと同じ値を返し、短い名前が重なっても存在すればTrue。"""
        dup1, _ = self.duplicates()
        for name in (dup1.getName(short=True), dup1.getName(short=True) + ".tx", self.ns("missing"), dup1.getName()):
            with self.subTest(name=name):
                self.assertEqual(mlib.objExists(name), bool(cmds.objExists(name)))
        self.assertTrue(mlib.objExists(dup1.getName(short=True)))

    def test_drivenKey_accepts_plug_name_strings(self):
        """DrivenKeyとDrivenKey.findはPlugの名前の文字列(エイリアスを含む)を受け、一意でないドライバー名はRuntimeError、ノード名はTypeError。"""
        from mlib.plugs.plug import Plug

        base = cmds.polyCube(name="base")[0]
        target = cmds.polyCube(name="tgt")[0]
        blend = mlib.getNode(cmds.blendShape(target, base, name="bs")[0])
        weight = blend.getPlug("weight")[0]
        self.assertEqual(str(weight), self.ns("bs.tgt"))
        driver = self.create("transform", "driver")
        relation = mlib.DrivenKey(driver.getPlug("tx"), str(weight))
        relation.setKey(0.0, 0.0)
        relation.setKey(1.0, 1.0)
        self.assertEqual(relation.getDrivenPlug().getName(full=True), weight.getName(full=True))
        found = mlib.DrivenKey.find(str(weight))
        self.assertEqual(len(found), 1)
        self.assertEqual(len(mlib.DrivenKey.find(self.ns("bs.weight[0]"))), 1)
        network = self.create("network", "net")
        network.addAttr("vals", attributeType="double", multi=True)
        network.getPlug("vals")[2].set(0)
        dup1, dup2 = self.duplicates()
        for driven in (self.ns("net.vals[2]"), str(dup2.getPlug("ty")), self.ns("bs.weight[0]")):
            with self.subTest(driven=driven):
                relation = mlib.DrivenKey(dup1.getPlug("tx"), driven)
                self.assertEqual(relation.getDrivenPlug().getName(full=True), Plug._resolve_input(driven).getName(full=True))
        with self.assertRaises(RuntimeError):
            mlib.DrivenKey(dup1.getName(short=True) + ".tx", dup2.getPlug("tz"))  # 2つの dup に一致する
        with self.assertRaises(TypeError):
            mlib.DrivenKey(driver.getName(), dup2.getPlug("tz"))


class LargeComponentCollectionTest(_InteropCase):
    """多数の要素を持つコレクションを範囲指定の名前で受け渡すことを検証する。"""

    def test_large_collections_use_range_names(self):
        """1万個を超えるVerticesは範囲指定の名前1つにまとまり、mlib.selectで全部を選べる。"""
        from mlib.core.object import Object

        plane = Node(cmds.polyPlane(name="plane", subdivisionsX=100, subdivisionsY=100, constructionHistory=False)[0])
        mesh = plane.getShape()
        vertices = Vertices(mesh)
        self.assertEqual(len(vertices), 10201)
        self.assertEqual(Object._input_names(vertices), [mesh.getName(full=True) + ".vtx[0:10200]"])
        mlib.select(vertices)
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 10201)
        subset = Vertices(mesh, list(range(0, 10201, 2)))
        mlib.select(subset)
        self.assertEqual(len(cmds.ls(selection=True, flatten=True)), 5101)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
