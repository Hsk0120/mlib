"""DAG階層の保存姿勢とバインドポーズを扱う。"""

import json
import math
import shlex

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from .. import logger
from ..core.attributeType import _set_attr_commands
from ..core.nodeEdit import require_editable
from ..core.object import Object
from ..decorator import _pick_alias, _require_bool, nativeUnits, undoChunk, undoTransaction
from ..maths import Matrix
from ..util import _UNSET, _world_space
from .node import Node, Nodes

#: restore()がメンバーを戻すときに書く、Transformのアトリビュート。
_RESTORE_ATTRIBUTES = (
    "rotateOrder",
    "translate",
    "rotate",
    "scale",
    "shear",
    "rotatePivot",
    "rotatePivotTranslate",
    "scalePivot",
    "scalePivotTranslate",
    "rotateAxis",
)
#: Jointのときだけ書くアトリビュート。
_JOINT_RESTORE_ATTRIBUTES = ("jointOrient", "segmentScaleCompensate")
#: 単位を変換するだけのノードの型。接続を外すとMayaが消すので、記録にはその先の接続元を使う。
_CONVERSION_TYPES = (om2.MFn.kUnitConversion, om2.MFn.kUnitToTimeConversion, om2.MFn.kTimeToUnitConversion)
#: suspend=Trueで外したものを記録するために、dagPoseへ足すアトリビュート(記録に出てくるノードのmessage)。
_SUSPENDED_NODES = "mlibSuspendedNodes"
#: suspend=Trueで外したものの記録(JSONの文字列)。
_SUSPENDED_RECORDS = "mlibSuspendedRecords"


def _restore_attributes(joint):
    """メンバーを戻すときに書くアトリビュートの名前を返す。

    Args:
        joint (bool): TrueならJointだけのアトリビュートも含める。

    Returns:
        tuple[str, ...]: アトリビュートのロング名。
    """
    return _RESTORE_ATTRIBUTES + _JOINT_RESTORE_ATTRIBUTES if joint else _RESTORE_ATTRIBUTES


def _find_plug(name, attribute):
    """ノードの名前とアトリビュートのパスから、om2のPlugを取得する。

    Args:
        name (str): ノードの名前。
        attribute (str): アトリビュートのパス。

    Returns:
        om2.MPlug: 見つけたPlug。
    """
    if "[" in attribute or "." in attribute:
        return om2.MSelectionList().add(f"{name}.{attribute}").getPlug(0)
    # rotatePivot・scalePivotは「ノード.名前」で選ぶとピボットのコンポーネントになるため、名前でアトリビュートを探す。
    node = om2.MSelectionList().add(name).getDependNode(0)
    return om2.MFnDependencyNode(node).findPlug(attribute, False)


def _plug_path(plug):
    """Plugの、ノード名を除いたアトリビュートのパスを返す(cmdsへ渡せる形)。

    Args:
        plug (om2.MPlug): 対象のPlug。

    Returns:
        str: ``worldMatrix[0]`` ・ ``input3D[0].input3Dx`` のようなロング名のパス。
    """
    return plug.partialName(includeNonMandatoryIndices=True, includeInstancedIndices=True, useLongNames=True)


def _origin(plug):
    """接続元を返す。単位を変換するだけのノードは、その入力の接続元までたどる。

    Args:
        plug (om2.MPlug): 接続先のPlug。

    Returns:
        om2.MPlug: 記録する接続元のPlug。
    """
    source = plug.source()
    while any(source.node().hasFn(kind) for kind in _CONVERSION_TYPES):
        upstream = om2.MFnDependencyNode(source.node()).findPlug("input", False)
        if not upstream.isDestination:
            break
        source = upstream.source()
    return source


def _related_plugs(name, attribute):
    """ロックを調べるPlugの名前を、親・自身・子の順に返す。

    Args:
        name (str): ノードの名前。
        attribute (str): アトリビュートのパス。

    Returns:
        list[str]: Plugの名前。親から先に並ぶ(親のロックを外してから子のロックを調べるため)。
    """
    plug = _find_plug(name, attribute)
    plugs = []
    if plug.isChild:
        plugs.append(f"{name}.{_plug_path(plug.parent())}")
    plugs.append(f"{name}.{attribute}")
    if plug.isCompound:
        plugs.extend(f"{name}.{_plug_path(plug.child(i))}" for i in range(plug.numChildren()))
    return plugs


def _unlock(plugs):
    """ロックされたPlugのロックを外す。

    Args:
        plugs (list[str]): 調べるPlugの名前。親から先に並べる。

    Returns:
        list[str]: ロックを外したPlugの名前。外した順に並ぶ(逆の順にかけ直す)。
    """
    unlocked = []
    for plug in plugs:
        if cmds.getAttr(plug, lock=True):
            cmds.setAttr(plug, lock=False)
            unlocked.append(plug)
    return unlocked


def _relock(plugs):
    """_unlock()で外したロックを、逆の順にかけ直す。

    Args:
        plugs (list[str]): _unlock()の戻り値を並べたもの。

    Returns:
        None: 値を返さない。
    """
    for plug in reversed(plugs):
        cmds.setAttr(plug, lock=True)


def _leaf_values(name, attributes):
    """アトリビュートの末端(コンパウンドなら子)の今の値を読む。

    距離cm・角度radのUIの単位(``nativeUnits``)の中で呼ぶ。

    Args:
        name (str): ノードの名前。
        attributes (Iterable[str]): アトリビュートのロング名。

    Returns:
        dict[str, tuple[str, object]]: 末端の名前から、(元のアトリビュートの名前, 値)への対応。
    """
    values = {}
    for attribute in attributes:
        for leaf in cmds.attributeQuery(attribute, node=name, listChildren=True) or [attribute]:
            values[leaf] = (attribute, cmds.getAttr(f"{name}.{leaf}"))
    return values


def _same_value(left, right):
    """記録する値が変わっていないかを比べる。

    Args:
        left (object): 前の値。
        right (object): 後の値。

    Returns:
        bool: 同じならTrue。数値は1e-10までの差を同じとみなす。
    """
    if isinstance(left, float) or isinstance(right, float):
        return math.isclose(left, right, rel_tol=0.0, abs_tol=1e-10)
    return left == right


def _disconnect_drivers(name, attributes):
    """アトリビュート(とその子)への入力の接続を外し、外した接続の記録を返す。

    Args:
        name (str): ノードの名前。
        attributes (Iterable[str]): アトリビュートのロング名。

    Returns:
        list[tuple]: (接続先のノード名, 接続先のアトリビュート, 接続元のノード名, 接続元のアトリビュート, None)。
    """
    records = []
    for attribute in attributes:
        plug = _find_plug(name, attribute)
        targets = [plug] if plug.isDestination or not plug.isCompound else [plug.child(i) for i in range(plug.numChildren())]
        for target in targets:
            if not target.isDestination:
                continue
            origin = _origin(target)
            path = _plug_path(target)
            records.append((name, path, Node(origin.node())._full_name(), _plug_path(origin), None))
            cmds.disconnectAttr(target.source().name(), f"{name}.{path}")
    return records


def _ik_handles(names):
    """メンバーを関節に含むikHandleを返す。

    Args:
        names (list[str]): メンバーの完全パス。

    Returns:
        list[str]: ikHandleの完全パス。
    """
    targets = set(names)
    handles = []
    for handle in cmds.ls(type="ikHandle", long=True) or []:
        joints = cmds.ikHandle(handle, query=True, jointList=True) or []
        if targets.intersection(cmds.ls(joints, long=True) or []):
            handles.append(handle)
    return handles


def _write_suspended(pose, records):
    """外したものの記録を、dagPoseのアトリビュートへ足す。

    記録に出てくるノードはmessageで接続して持つので、名前が変わっても戻せる。
    すでに値の記録がある末端の値は、最初の記録を残して足さない。

    Args:
        pose (str): dagPoseの名前。
        records (list[tuple]): (ノード名, アトリビュート, 接続元のノード名またはNone, 接続元のアトリビュートまたはNone,
            値またはNone)。

    Returns:
        None: 値を返さない。
    """
    if not records:
        return
    if not cmds.attributeQuery(_SUSPENDED_NODES, node=pose, exists=True):
        cmds.addAttr(pose, longName=_SUSPENDED_NODES, attributeType="message", multi=True)
    if not cmds.attributeQuery(_SUSPENDED_RECORDS, node=pose, exists=True):
        cmds.addAttr(pose, longName=_SUSPENDED_RECORDS, dataType="string")
    nodes = _find_plug(pose, _SUSPENDED_NODES)
    known = []
    for index in nodes.getExistingArrayAttributeIndices():
        element = nodes.elementByLogicalIndex(index)
        if element.isDestination:
            known.append((element.source().node(), index))
    next_index = max(nodes.getExistingArrayAttributeIndices(), default=-1) + 1

    def slot(name):
        nonlocal next_index
        obj = om2.MSelectionList().add(name).getDependNode(0)
        for other, index in known:
            if other == obj:
                return index
        index = next_index
        next_index += 1
        cmds.connectAttr(f"{name}.message", f"{pose}.{_SUSPENDED_NODES}[{index}]")
        known.append((obj, index))
        return index

    stored = json.loads(cmds.getAttr(f"{pose}.{_SUSPENDED_RECORDS}") or "[]")
    values = {(row[0], row[1]) for row in stored if row[2] is None}
    for name, attribute, source, source_attribute, value in records:
        target = slot(name)
        if source is None:
            if (target, attribute) in values:
                continue
            values.add((target, attribute))
            stored.append([target, attribute, None, None, value])
        else:
            stored.append([target, attribute, slot(source), source_attribute, None])
    cmds.setAttr(f"{pose}.{_SUSPENDED_RECORDS}", json.dumps(stored), type="string")


def _restore_local_values(name, value, joint):
    """保存したxformのデータのローカルの値を、Transformへ書く。今の値と同じアトリビュートには書かない。

    距離cm・角度radのUIの単位(``nativeUnits``)の中で呼ぶ。

    Args:
        name (str): 書き込む先のTransformの完全パス。
        value (XformMatrix): 保存したxformのデータ。
        joint (bool): TrueならjointOrient・segmentScaleCompensateも書く。

    Returns:
        None: 値を返さない。

    Raises:
        RuntimeError: 変える値のアトリビュートがロック・接続などで書き込めない場合。
    """
    targets = [
        ("rotateOrder", value.rotateOrder),
        ("translate", tuple(value.translate)),
        ("rotate", tuple(value.rotate)),
        ("scale", tuple(value.scale)),
        ("shear", tuple(value.shear)),
        ("rotatePivot", tuple(value.rotatePivot)),
        ("rotatePivotTranslate", tuple(value.rotatePivotTranslate)),
        ("scalePivot", tuple(value.scalePivot)),
        ("scalePivotTranslate", tuple(value.scalePivotTranslate)),
        ("rotateAxis", tuple(value.rotateAxis.asEulerRotation())),
    ]
    if joint:
        targets.append(("jointOrient", tuple(value.jointOrient.asEulerRotation())))
        targets.append(("segmentScaleCompensate", value.segmentScaleCompensate))
    for attribute, target in targets:
        plug = f"{name}.{attribute}"
        current = cmds.getAttr(plug)
        if isinstance(target, tuple):
            current = current[0]
            if all(math.isclose(a, b, rel_tol=0.0, abs_tol=1e-10) for a, b in zip(current, target)):
                continue
            cmds.setAttr(plug, *target)
        else:
            if current == target:
                continue
            cmds.setAttr(plug, target)


class DagPose(Node):
    """dagPoseノードを扱うクラス。DAGのメンバーの保存した姿勢と、バインドポーズを扱う。

    membersの接続と、保存したマトリクスや親の情報を、調べたり変えたりできる。
    バインドポーズも同じノード型なので、isBindPose()で見分ける。

    - reset()は、保存した姿勢を今の姿勢で上書きする。
    - restore()は、シーンの姿勢を保存した姿勢へ戻す。
    - merge()は、保存した情報をまとめ、skinCluster.bindPoseをつなぎ直す。

    skinCluster.bindPreMatrixの設定し直しはしない。作成は ``mlib.createDagPose`` で行う。

    保存・復元・メンバーの変更にはMaya標準の ``cmds.dagPose`` を使い、fast引数は無い
    (階層を補ったり姿勢を戻したりするMayaの決まりを、om2で作り直さないため)。

    Examples:
        >>> import mlib
        >>> pose = mlib.DagPose.fromSkinCluster(mlib.getNode("skinCluster1"))
        >>> pose.isBindPose()
        >>> pose.getNotAtPose()
        >>> pose.restore(worldSpace=True)
    """

    #: 保存情報を持つマルチアトリビュート。membersと共通の論理番号を使う。
    _POSE_ARRAYS = ("members", "parents", "worldMatrix", "xformMatrix", "global")

    @classmethod
    def fromSkinCluster(cls, skinCluster):
        """skinClusterに接続されているバインドポーズを取得する。

        Args:
            skinCluster (Node | str): 調べるskinCluster。

        Returns:
            DagPose | None: bindPoseアトリビュートに接続されたポーズ。接続されていなければNone。

        Raises:
            TypeError: skinClusterがノードとして扱えない型(数値など)の場合。
            ValueError: skinCluster以外を指定した場合。
            RuntimeError: 無効なノードの場合、またはdagPose以外が接続されている場合。
        """
        skin = Node._resolve_input(skinCluster)
        if not skin.isValid():
            raise RuntimeError("無効なskinClusterは使えません")
        if not skin.isType("skinCluster"):
            raise ValueError("skinClusterを指定してください")
        source = skin.getPlug("bindPose").getConnections(input=True)
        if source is None:
            return None
        pose = source.getNode()
        if not pose.isType("dagPose"):
            raise RuntimeError("skinCluster.bindPoseがdagPoseに接続されていません")
        return pose

    def isBindPose(self):
        """バインドポーズとして保存されたノードか調べる。

        Returns:
            bool: bindPoseアトリビュートがTrueならTrue。

        Raises:
            RuntimeError: 無効なノードの場合。
        """
        self._pose_name()
        return bool(self.getPlug("bindPose").mplug().asBool())

    def getMemberIndices(self, member=None):
        """今も接続されているメンバーの論理番号を取得する。

        ``member`` を渡すと、そのメンバーの論理番号を1つ返す。
        membersマルチアトリビュートにある番号のうち、入力が接続されている要素だけを返す。
        接続が外れた空の要素は除く。抜けた番号は詰めないので、worldMatrix・xformMatrixの番号と対応したままになる。

        Args:
            member (Node | str | None): メンバーのノード。既定のNoneなら、すべてのメンバーの番号を返す。

        Returns:
            list[int] | int: membersの論理番号。小さい順に並ぶ。並びの位置(物理番号)ではない。
                memberを渡したときは、members・worldMatrix・xformMatrixに共通の、そのメンバーの論理番号。

        Raises:
            TypeError: memberに対応しない型を指定した場合。
            ValueError: memberがこのポーズのメンバーでない場合。
            RuntimeError: 無効なノードの場合、またはmemberの名前のノードが見つからない場合。
        """
        if member is None:
            return [index for index, _ in self._member_sources()]
        name = self._pose_name()
        node = Node._resolve_input(member)
        target = node.mnode()
        for index, source in self._member_sources():
            if source.node() == target:
                return index
        raise ValueError(f"{name}のメンバーではありません: {node._full_name()}")

    def getMembers(self):
        """メンバーを取得する。

        membersマルチアトリビュートの論理番号の順に並べる。

        Returns:
            Nodes: メンバー。getMemberIndices()と同じ順に並ぶ。

        Raises:
            RuntimeError: 無効なノードの場合。
        """
        return Nodes._wrap([Node(source.node()) for _, source in self._member_sources()])

    def getMatrix(self, member, worldSpace=_UNSET, *, ws=_UNSET):
        """指定したメンバーの、保存したマトリクスを取得する。

        membersと同じ論理番号で、worldMatrixかxformMatrixを読む。
        今のTransformのマトリクスを調べたり、姿勢を戻したりはしない。

        Args:
            member (Node | str): このポーズのメンバー。
            worldSpace (bool): Trueなら保存したワールドマトリクス、Falseなら保存したローカルの
                マトリクス(xformMatrix)を取得する。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。

        Returns:
            Matrix: 保存したマトリクスの新しいコピー。変えてもポーズやシーンは変わらない。

        Raises:
            TypeError: worldSpaceがbool以外の場合、memberが使えない型の場合、またはworldSpaceとwsを同時に指定した場合。
            ValueError: このポーズのメンバーでない場合。
            RuntimeError: 無効なdagPoseの場合、またはmemberの名前のノードが見つからない場合。
        """
        worldSpace = _pick_alias(worldSpace, ws, "worldSpace", "ws", default=False)
        ws = _world_space(worldSpace)
        index = self.getMemberIndices(member)
        attribute = "worldMatrix" if ws else "xformMatrix"
        plug = self.getPlug(attribute).mplug().elementByLogicalIndex(index)
        return Matrix._wrap(om2.MFnMatrixData(plug.asMObject()).matrix())

    def getNotAtPose(self):
        """保存した姿勢から外れているメンバーを取得する。

        ``cmds.dagPose(query=True, atPose=True)`` で調べる(Bind Poseメニューの判定と同じ)。
        どこまでの差を許すかはMayaの判定に従う。

        Returns:
            Nodes: 保存した姿勢から外れているメンバー。全員が保存した姿勢なら空の集まり
                (``not pose.getNotAtPose()`` で、全員が保存した姿勢にあるかを判定できる)。

        Raises:
            RuntimeError: 無効なdagPoseの場合。
        """
        names = cmds.dagPose(self._pose_name(), query=True, atPose=True) or []
        return Nodes._wrap([Node(name) for name in names])

    def getSkinClusters(self):
        """このポーズをバインドポーズとして使っているskinClusterを取得する。

        Returns:
            SkinClusters: messageからskinCluster.bindPoseへの接続先。同じものは1回だけ含む。

        Raises:
            RuntimeError: 無効なdagPoseの場合。
        """
        self._pose_name()
        nodes = []
        for plug in self.getPlug("message").mplug().destinations():
            if plug.node().hasFn(om2.MFn.kSkinClusterFilter) and om2.MFnAttribute(plug.attribute()).name == "bindPose":
                node = Node(plug.node())
                if node not in nodes:
                    nodes.append(node)
        # 循環参照の回避: 同じパッケージ内で相互に参照するため、使う時点で読み込む。
        from .skinCluster import SkinClusters

        return SkinClusters._wrap(nodes)

    def restore(self, worldSpace=_UNSET, *, members=None, unlock=False, suspend=False, ws=_UNSET):
        """保存した姿勢へ戻す。

        ``members`` ・ ``unlock`` ・ ``suspend`` をどれも省くと、Mayaの ``dagPose -restore`` で全メンバーを戻す
        (Mayaのこのコマンドは、メンバーを指定しても全メンバーを戻す)。

        それ以外は、対象のメンバー(``members`` を省くと全メンバー)を1つずつ戻す。保存したxformのデータ
        (xformMatrix)から、rotateOrder・translate・rotate・scale・shear・ピボット4種・rotateAxisと、Jointなら
        jointOrient・segmentScaleCompensateを書く。今の値と同じアトリビュートには書かないので、
        変えないアトリビュートのロックは妨げにならない。``worldSpace=True`` なら、そのうえで保存した
        ワールドマトリクスの位置へ置く(親から先に処理する)。

        ``suspend=True`` なら、アニメーション・コンストレイント・リグのノードに動かされていても戻せるように、
        書くアトリビュートとoffsetParentMatrixへの入力の接続を外し、メンバーを関節に含むikHandleの
        ikBlendを0にする(接続されていれば外す)。外したものと、戻す前の値(接続されていなかった値)は
        このノードに記録し、:meth:`resume` で元へ戻す。時間を変えても戻した姿勢のままになる。
        記録はシーンに保存され、2回続けたときは最初の値を残す。

        Args:
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間で戻す。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            members (Node | str | Iterable[Node | str] | None): 戻すメンバー。既定はNoneで、全メンバーを戻す。
            unlock (bool): Trueなら、書くアトリビュート・offsetParentMatrix・ikBlendのロック(リファレンスの
                ファイルでかけたロックを含む)を外してから戻し、終わったらかけ直す。既定はFalse。
            suspend (bool): Trueなら、入力の接続とIKを外して戻し、外したものをこのノードに記録する。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: worldSpace・unlock・suspendがbool以外の場合、membersに使えない型を指定した場合、
                またはworldSpaceとwsを同時に指定した場合。
            ValueError: membersが空の場合、またはTransform以外かこのポーズのメンバー以外を含む場合。
            RuntimeError: 無効なノードの場合、membersの名前のノードが見つからない場合、
                Mayaが姿勢を戻すのを拒否した場合、または変える値のアトリビュートや外す接続が
                ロック・接続などで書き込めない場合(このときは何も変えない)。

        Examples:
            >>> import mlib
            >>> pose = mlib.DagPose.fromSkinCluster(mlib.getNode("skinCluster1"))
            >>> mlib.getNode("joint2").getPlug("rotateZ").set(30)
            >>> pose.restore(members=["joint2"])
            >>> pose.restore(worldSpace=True, unlock=True, suspend=True)
            >>> pose.resume()
        """
        worldSpace = _pick_alias(worldSpace, ws, "worldSpace", "ws", default=False)
        ws = _world_space(worldSpace)
        _require_bool(unlock, "unlock")
        _require_bool(suspend, "suspend")
        if members is None and not unlock and not suspend:
            with undoChunk("mlibDagPoseRestore"):
                cmds.dagPose(self._pose_name(), restore=True, g=ws)
            return
        pose = self._pose_name()
        if members is None:
            names = [node._full_name() for node in self.getMembers()]
            if not names:
                return
        else:
            names = self._transform_names(members)
        indices = [self.getMemberIndices(name) for name in names]
        joints = [Node(name).isType("joint") for name in names]
        # 親から先に処理する(ワールド空間の位置は親の今の姿勢で決まるため)。
        order = sorted(range(len(names)), key=lambda i: names[i].count("|"))
        xforms = self.getPlug("xformMatrix")
        with undoTransaction("mlibDagPoseRestore"), nativeUnits():
            handles = _ik_handles(names) if suspend else []
            unlocked = []
            if unlock:
                for name, joint in zip(names, joints):
                    for attribute in (*_restore_attributes(joint), "offsetParentMatrix"):
                        unlocked.extend(_unlock(_related_plugs(name, attribute)))
                for handle in handles:
                    unlocked.extend(_unlock(_related_plugs(handle, "ikBlend")))
            records = []
            before = {}
            if suspend:
                for name, joint in zip(names, joints):
                    before[name] = _leaf_values(name, _restore_attributes(joint))
                    records.extend(_disconnect_drivers(name, (*_restore_attributes(joint), "offsetParentMatrix")))
                for handle in handles:
                    records.extend(_disconnect_drivers(handle, ("ikBlend",)))
                    blend = cmds.getAttr(f"{handle}.ikBlend")
                    if blend != 0:
                        records.append((handle, "ikBlend", None, None, blend))
                        cmds.setAttr(f"{handle}.ikBlend", 0)
            for i in order:
                _restore_local_values(names[i], xforms[indices[i]].get(), joints[i])
                if ws:
                    Node(names[i]).setMatrix(self.getMatrix(names[i], worldSpace=True), worldSpace=True)
            if suspend:
                connected = {(record[0], record[1]) for record in records if record[2] is not None}
                for name, values in before.items():
                    after = _leaf_values(name, {attribute for attribute, _ in values.values()})
                    for leaf, (attribute, value) in values.items():
                        if (name, leaf) in connected or (name, attribute) in connected:
                            continue
                        if not _same_value(value, after[leaf][1]):
                            records.append((name, leaf, None, None, value))
                _write_suspended(pose, records)
            _relock(unlocked)

    def resume(self):
        """``restore(suspend=True)`` で外したものを元へ戻す。

        記録した入力の接続をつなぎ直し、ikBlendと、戻す前の値(接続されていなかった値)を書き戻してから、
        このノードの記録を消す。記録の新しいものから順に戻すので、2回続けて外したときも最初の状態になる。
        ロックされたアトリビュートは、一時的にロックを外して書き、かけ直す。
        記録したノードが削除されていれば、その項目は飛ばして警告を出す。記録が無ければ何もしない。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: 無効なノードの場合、またはつなぎ直す先に別の接続がある場合(このときは何も変えない)。

        Examples:
            >>> import mlib
            >>> pose = mlib.DagPose.fromSkinCluster(mlib.getNode("skinCluster1"))
            >>> pose.restore(worldSpace=True, unlock=True, suspend=True)
            >>> pose.resume()
        """
        pose = self._pose_name()
        if not cmds.attributeQuery(_SUSPENDED_RECORDS, node=pose, exists=True):
            return
        nodes = _find_plug(pose, _SUSPENDED_NODES) if cmds.attributeQuery(_SUSPENDED_NODES, node=pose, exists=True) else None
        names = {}
        if nodes is not None:
            for index in nodes.getExistingArrayAttributeIndices():
                element = nodes.elementByLogicalIndex(index)
                if element.isDestination:
                    names[index] = Node(element.source().node())._full_name()
        records = json.loads(cmds.getAttr(f"{pose}.{_SUSPENDED_RECORDS}") or "[]")
        with undoTransaction("mlibDagPoseResume"):
            for target, attribute, source, source_attribute, value in reversed(records):
                if target not in names or (source is not None and source not in names):
                    logger.warning("記録したノードが削除されているため、戻せません: %s", attribute)
                    continue
                plug = f"{names[target]}.{attribute}"
                unlocked = _unlock(_related_plugs(names[target], attribute))
                if source is None:
                    # 値はradで記録している。接続はUIの単位で変換ノードの係数が決まるので、nativeUnitsの外でつなぐ。
                    with nativeUnits():
                        cmds.setAttr(plug, value)
                else:
                    origin = f"{names[source]}.{source_attribute}"
                    current = _find_plug(names[target], attribute)
                    if current.isDestination:
                        if _origin(current) != _find_plug(names[source], source_attribute):
                            raise RuntimeError(f"つなぎ直す先に別の接続があります: {plug}")
                    else:
                        cmds.connectAttr(origin, plug)
                _relock(unlocked)
            if nodes is not None:
                cmds.deleteAttr(f"{pose}.{_SUSPENDED_NODES}")
            cmds.deleteAttr(f"{pose}.{_SUSPENDED_RECORDS}")

    def reset(self, members=None):
        """保存した姿勢を、シーンの今の姿勢で上書きする。

        ノードを保存した姿勢へ動かすrestore()とは逆に、保存している側だけを変える。
        skinCluster.bindPreMatrixやウェイトは変えない。
        対象をすべて確かめてからMayaの ``dagPose -reset`` を呼び、1回のUndoにまとめる。

        Args:
            members (Node | str | Iterable[Node | str] | None): 上書きするメンバー。Noneなら全メンバー。
                Noneでメンバーが1つも無ければ、何も変えない。既定はNone。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 使えない型を指定した場合。
            ValueError: 指定したものが空の場合、またはTransform以外かメンバー以外を含む場合。
            RuntimeError: 無効なノードの場合、またはMayaが上書きを拒否した場合。
        """
        with undoChunk("mlibDagPoseReset"):
            name = self._pose_name()
            if members is None:
                names = [node._full_name() for node in self.getMembers()]
                if not names:
                    return
            else:
                names = self._transform_names(members)
                for target in names:
                    self.getMemberIndices(target)
            cmds.dagPose(names, reset=True, name=name)

    def addMembers(self, *members):
        """TransformやJointを、今の姿勢でポーズへ加える。

        Mayaの ``dagPose -addToPose`` を使う。姿勢を戻すのに要る親の情報も、Mayaの決まりで保存する。
        すでにメンバーのものは飛ばし、その保存した姿勢も変えない(変えるにはreset()を使う)。

        Args:
            *members (Node | str | Iterable[Node | str]): 加えるノード。空にはできない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 使えない型を指定した場合。
            ValueError: 何も指定しなかった場合、またはTransform以外を含む場合。
            RuntimeError: 無効なノードの場合、またはMayaが追加を拒否した場合。
        """
        with undoChunk("mlibDagPoseAddMembers"):
            name = self._pose_name()
            names = self._transform_names(members)
            current = [source.node() for _, source in self._member_sources()]
            names = [target for target in names if not any(Node(target).mnode() == obj for obj in current)]
            if names:
                cmds.dagPose(names, addToPose=True, name=name)

    def removeMembers(self, *members, all=False):
        """メンバーをポーズから外す。

        ``all=True`` なら、すべてのメンバーを外す。
        シーンのノードそのものは削除しない。
        Mayaは、残るメンバーの祖先(姿勢を戻すのに要る親)をポーズから外さない。そのため、外すメンバーを
        DAGの深いものから1つずつ ``cmds.dagPose(remove=True)`` で外し、外さずに残るメンバーの祖先を外そうとしたときは
        何も変えずにValueErrorにする。全体を1回のUndoで戻せる。

        Args:
            all (bool): Trueなら、すべてのメンバーを外す(メンバーが無ければ何もしない)。既定はFalse。
            *members (Node | str | Iterable[Node | str]): 外すメンバー。all=Falseでは空にはできない。all=Trueとは同時に指定できない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 使えない型を指定した場合、allがboolでない場合、またはmembersとall=Trueを同時に指定した場合。
            ValueError: all=Falseで何も指定しなかった場合、Transform以外かメンバー以外を含む場合、
                または外さずに残るメンバーの祖先を含む場合。
            RuntimeError: 無効なノードの場合、またはMayaが外すのを拒否した場合(外せずに残ったメンバーがある場合を含む)。
        """
        _require_bool(all, "all")
        if all and members:
            raise TypeError("membersとall=Trueは同時に指定できません")
        name = self._pose_name()
        if all:
            members = (self.getMembers(),)
            if not members[0]:
                return
        names = self._transform_names(members)
        removing = {self.getMemberIndices(target) for target in names}
        paths = {index: Node(source.node()).mpath().fullPathName() for index, source in self._member_sources()}
        ancestors = [paths[index] for index in removing]
        for index, path in paths.items():
            if index in removing:
                continue
            for ancestor in ancestors:
                if path.startswith(f"{ancestor}|"):
                    raise ValueError(f"残るメンバーの祖先は外せません: {ancestor}(子孫のメンバー: {path})")
        # Mayaは1回のコマンドでは、外す子より先に親を外さないため、深いものから1つずつ外す。
        ordered = sorted(removing, key=lambda index: paths[index].count("|"), reverse=True)
        with undoChunk("mlibDagPoseRemoveMembers"):
            for index in ordered:
                cmds.dagPose(paths[index], remove=True, name=name)
        left = [paths[index] for index in self.getMemberIndices() if index in removing]
        if left:
            raise RuntimeError(f"Mayaがメンバーを外しませんでした: {', '.join(left)}")

    def merge(self, sources, *, currentPose=False, deleteSources=True):
        """ほかのポーズをこのポーズへまとめる。

        まとめた後、skinClusterのbindPoseがつながる先を、このポーズへ揃える。

        - currentPose=False: 保存した姿勢・親の情報・xformの内部情報が食い違っていれば、
          何も変える前にエラーにする。
        - currentPose=True: 食い違っていてもかまわない。このポーズのメンバーも含めて、今の姿勢を保存する。

        すでにある論理番号は、間が空いていてもそのまま使う。ジョイントの姿勢・ウェイト・bindPreMatrixは変えない。

        変える前に、入力・食い違い・ロック・リファレンス・削除できるかを確かめ、変更は1回のUndoにまとめる。
        Undoが有効なら、途中で失敗したときにUndoで元に戻す(undoTransaction)。ただし、必ず戻せるとは限らない。

        Args:
            sources (DagPose | str | Iterable[DagPose | str]): まとめる元のdagPose。
                このポーズ自身や、2回以上指定したものは無視する。空にはできず、自身を除いた後も1つ以上必要。
            currentPose (bool): Trueなら、保存した姿勢ではなく今の姿勢と階層を保存する。既定はFalse。
            deleteSources (bool): Trueなら、まとめた後に元のポーズを削除する。既定はTrue。
                元のポーズに、メンバー・親の情報・skinCluster.bindPose・joint.bindPoseからの
                保存したマトリクス以外の接続があればエラーにする。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: currentPose・deleteSourcesがbool以外の場合、またはsourcesが使えない型の場合。
            ValueError: 何も指定しなかった場合(このポーズ自身だけを指定した場合を含む)、dagPose以外を含む場合、
                保存した情報が食い違う場合、通常のポーズとバインドポーズが混ざっている場合、
                またはどのポーズにもメンバーが無い場合。
            RuntimeError: sourcesの名前のノードが見つからない場合、ロック・リファレンス・インスタンス・不正な保存情報がある場合、
                deleteSources=Trueで元のポーズに上記以外の接続がある場合、またはMayaでの変更が失敗した場合。
        """
        _require_bool(currentPose, "currentPose")
        _require_bool(deleteSources, "deleteSources")
        name, poses, others = self._merge_collect_poses(sources)
        if not others:
            raise ValueError(f"このポーズ自身のほかに、まとめる元のポーズを1つ以上指定してください: {name}")
        rows, target_rows, skins = self._merge_collect_rows(poses, currentPose, deleteSources)
        self._merge_check_targets(skins)

        with undoTransaction("mlibDagPoseMerge"):
            temp = None
            if currentPose:
                # 一時的な通常ポーズなら既存bindPoseを再利用せず、現在姿勢のxform内部情報
                # (jointOrient等)もMaya自身が正しく保存する。
                temp = Node(cmds.dagPose(list(rows), save=True, selection=True))
                rows = temp._merge_snapshot()
            indices = self._merge_allocate_indices(rows, target_rows)
            self._merge_write_rows(name, rows, target_rows, indices, currentPose)
            if temp is not None:
                cmds.delete(temp._full_name())
            for skin in skins.values():
                cmds.connectAttr(f"{name}.message", f"{skin._full_name()}.bindPose", force=True)
            if deleteSources:
                cmds.delete([pose._full_name() for pose in others])

    def _member_sources(self):
        """接続されたmembers要素の論理番号と接続元を取得する。

        Returns:
            list[tuple[int, om2.MPlug]]: 論理番号の昇順の(番号, 接続元のPlug)。
        """
        self._pose_name()
        members = self.getPlug("members").mplug()
        result = []
        for index in members.getExistingArrayAttributeIndices():
            plug = members.elementByLogicalIndex(index)
            if plug.isDestination:
                result.append((index, plug.source()))
        return result

    def _merge_collect_poses(self, sources):
        """対象自身と統合元を入力順に解決し、同じポーズを一度だけ扱う。

        Args:
            sources (object): 統合元のポーズ入力。

        Returns:
            tuple: 対象名、対象を先頭とするポーズ辞書、対象自身を除いた統合元のlist。

        Raises:
            TypeError: sourcesが使えない型の場合。
            ValueError: sourcesが空の場合、または削除済みのノードかdagPose以外を含む場合。
            RuntimeError: このポーズが無効な場合、またはsourcesの名前のノードが見つからない場合。
        """
        name = self._pose_name()
        nodes = Nodes._resolve_inputs(sources)
        if not nodes:
            raise ValueError("元のポーズを1つ以上指定してください")
        poses = {name: self}
        for value in nodes:
            node = Node._resolve_input(value)
            if not node.isValid() or not node.isType("dagPose"):
                raise ValueError(f"dagPoseを指定してください: {value}")
            poses.setdefault(node._full_name(), node)
        others = [pose for key, pose in poses.items() if key != name]
        return name, poses, others

    def _merge_collect_rows(self, poses, current_pose, delete_sources):
        """保存行とskinClusterを集め、姿勢の競合と統合元の削除可否を検査する。

        Args:
            poses (dict): 対象を先頭とするポーズ辞書。
            current_pose (bool): 保存姿勢の競合を許容し、現在の姿勢を後で保存するか。
            delete_sources (bool): 統合元の削除可否を検査するか。

        Returns:
            tuple: 統合する保存行、対象の既存保存行、再接続するskinCluster辞書。

        Raises:
            ValueError: 通常のポーズとバインドポーズが混ざっている場合、current_poseがFalseで保存した情報が
                食い違う場合、またはどのポーズにもメンバーが無い場合。
            RuntimeError: 不正な保存情報がある場合、またはdelete_sourcesがTrueで統合元を削除できない場合。
        """
        rows = {}
        target_rows = {}
        skins = {}
        bind_pose = self.isBindPose()
        for pose in poses.values():
            if pose.isBindPose() != bind_pose:
                raise ValueError("バインドポーズと通常のポーズは混ぜられません")
            snapshot = pose._merge_snapshot()
            if pose is self:
                target_rows = snapshot
            for member, row in snapshot.items():
                if not current_pose and member in rows:
                    if not self._merge_rows_equal(rows[member], row):
                        raise ValueError(f"保存されたポーズが矛盾しています: {member}")
                else:
                    rows[member] = row
            if pose is not self:
                for skin in pose.getSkinClusters():
                    skins[skin._full_name()] = skin
                if delete_sources:
                    pose._merge_check_delete()
        if not rows:
            raise ValueError("空のポーズはマージできません")
        return rows, target_rows, skins

    def _merge_check_targets(self, skins):
        """対象の保存先とskinClusterの再接続先が編集できることを検査する。

        Args:
            skins (dict): 再接続するskinCluster辞書。

        Raises:
            RuntimeError: 対象かskinClusterがロック・リファレンスのノードの場合、
                または保存先かbindPoseのアトリビュートがロックされている場合。
        """
        require_editable(self.mnode())
        for attr in self._POSE_ARRAYS:
            plug = self.getPlug(attr).mplug()
            if plug.isLocked or any(plug.elementByLogicalIndex(i).isLocked for i in plug.getExistingArrayAttributeIndices()):
                raise RuntimeError(f"ポーズのアトリビュートがロックされています: {plug.name()}")
        for skin in skins.values():
            require_editable(skin.mnode())
            if skin.getPlug("bindPose").mplug().isLocked:
                raise RuntimeError(f"bindPoseがロックされています: {skin._full_name()}")

    def _merge_allocate_indices(self, rows, target_rows):
        """既存の疎な保存番号を保ち、未登録メンバーへ後続の番号を割り当てる。

        Args:
            rows (dict): 統合する保存行。
            target_rows (dict): 対象の既存保存行。

        Returns:
            dict: メンバー名から保存先の論理番号への対応。
        """
        used = set()
        for attr in self._POSE_ARRAYS:
            used.update(self.getPlug(attr).mplug().getExistingArrayAttributeIndices())
        next_index = max(used, default=-1) + 1
        indices = {member: row["index"] for member, row in target_rows.items()}
        for member in rows:
            if member not in indices:
                indices[member] = next_index
                next_index += 1
        return indices

    def _merge_write_rows(self, name, rows, target_rows, indices, current_pose):
        """メンバー・マトリクス・親情報を既存の順序でMayaの保存先へ書き込む。

        Args:
            name (str): 対象ポーズの名前。
            rows (dict): 統合する保存行。
            target_rows (dict): 対象の既存保存行。
            indices (dict): メンバー名から保存先の論理番号への対応。
            current_pose (bool): 既存メンバーも現在姿勢の行で更新するか。
        """
        for member, row in rows.items():
            index = indices[member]
            if member not in target_rows:
                cmds.connectAttr(f"{member}.message", f"{name}.members[{index}]")
            if not current_pose and member in target_rows:
                continue
            for attr in ("worldMatrix", "xformMatrix"):
                plug = self.getPlug(attr).mplug().elementByLogicalIndex(index)
                if plug.isDestination:
                    cmds.disconnectAttr(plug.source().name(), plug.name())
                self._merge_set_matrix(f"{name}.{attr}[{index}]", row[attr])
            cmds.setAttr(f"{name}.global[{index}]", row["global"])
            dest = self.getPlug("parents").mplug().elementByLogicalIndex(index)
            if dest.isDestination:
                cmds.disconnectAttr(dest.source().name(), dest.name())
            parent = row["parent"]
            if parent is None:
                src = f"{name}.world"
            elif row["externalParent"]:
                src = f"{parent}.message"
            else:
                src = f"{name}.members[{indices[parent]}]"
            cmds.connectAttr(src, dest.name())

    @staticmethod
    def _merge_set_matrix(destination, values):
        """完全なxformデータをcmdsの複合引数へ変換してUndo可能に設定する。

        Args:
            destination (str): 設定先のアトリビュート名。
            values (tuple): _merge_matrix_payload()の戻り値。
        """
        if values[0] == "xform":
            args = ["xform", values[1:4], values[4:7], values[7]]
            args.extend(values[i : i + 3] for i in range(8, 26, 3))
            args.extend((values[26:30], values[30:34], values[34:37], values[37]))
            cmds.setAttr(destination, *args, type="matrix")
        else:
            cmds.setAttr(destination, values, type="matrix")

    @staticmethod
    def _merge_matrix_payload(plug):
        """Mayaの保存表現からcmds.setAttr用の完全なmatrixデータを読む。

        16要素のマトリクスへ変換するとjointOrient・pivot等のxform情報が失われる。
        Maya生成のsetAttrを実行せず、数値・bool・xformマーカーだけを取り出す。

        Args:
            plug (om2.MPlug): worldMatrixまたはxformMatrixの要素。

        Returns:
            tuple: setAttrの引数に変換できる値の並び。

        Raises:
            ValueError: 有限でない数値を含む場合。
            RuntimeError: matrix型の1つのsetAttrで表せないデータの場合。
        """
        commands = _set_attr_commands(plug, longNames=True)
        if len(commands) != 1:
            raise RuntimeError(f"対応していないマトリクスのデータです: {plug.name()}")
        tokens = shlex.split(commands[0].strip().rstrip(";"))
        if "-type" not in tokens:
            raise RuntimeError(f"対応していないマトリクスのデータです: {plug.name()}")
        start = tokens.index("-type")
        if tokens[start + 1] != "matrix":
            raise RuntimeError(f"マトリクスのデータが必要です: {plug.name()}")
        values = []
        for token in tokens[start + 2 :]:
            if token == "xform":
                values.append(token)
            elif token in ("yes", "no"):
                values.append(token == "yes")
            else:
                value = float(token)
                if not math.isfinite(value):
                    raise ValueError(f"ポーズのデータが有限な数値ではありません: {plug.name()}")
                values.append(value)
        if values and values[0] == "xform":
            # rotationOrderはcmdsが整数を要求する。
            values[7] = int(values[7])
        return tuple(values)

    def _merge_snapshot(self):
        """メンバー・親の対応・完全な保存姿勢を取得し、不正な接続を拒否する。

        Returns:
            dict: メンバーの完全パスから保存行(index・parent・externalParent・
                worldMatrix・xformMatrix・global)への対応。

        Raises:
            ValueError: 保存したマトリクスに有限でない数値がある場合。
            RuntimeError: Transform以外・インスタンス・重複したメンバーがある場合、保存した親が無いか
                対応しない場合、または保存した情報が駆動されている場合。
        """
        members = self.getPlug("members").mplug()
        indices = {}
        for index, source in self._member_sources():
            node = Node(source.node())
            if not node.isType("transform") or source.partialName(useLongNames=True) != "message":
                raise RuntimeError(f"対応していないポーズのメンバーです: {members.name()}[{index}]")
            if om2.MFnDagNode(source.node()).isInstanced():
                raise RuntimeError(f"ポーズのメンバーがインスタンスです: {node._full_name()}")
            indices[index] = node._full_name()
        if len(set(indices.values())) != len(indices):
            raise RuntimeError(f"ポーズのメンバーが重複しています: {self._full_name()}")
        world = self.getPlug("world").mplug()
        rows = {}
        for index, member in indices.items():
            parent_plug = self.getPlug("parents").mplug().elementByLogicalIndex(index)
            if not parent_plug.isDestination:
                raise RuntimeError(f"保存された親がありません: {member}")
            source = parent_plug.source()
            external_parent = False
            if source == world:
                parent = None
            elif source.isElement and source.array() == members and source.logicalIndex() in indices:
                parent = indices[source.logicalIndex()]
            elif source.node().hasFn(om2.MFn.kTransform) and source.partialName(useLongNames=True) == "message":
                parent = Node(source.node())._full_name()
                external_parent = True
            else:
                raise RuntimeError(f"対応していない保存された親です: {member}")
            row = {"index": index, "parent": parent, "externalParent": external_parent}
            member_node = Node(member)
            for attr in ("worldMatrix", "xformMatrix", "global"):
                plug = self.getPlug(attr).mplug().elementByLogicalIndex(index)
                if plug.isDestination:
                    source = plug.source()
                    # Maya標準のbindPoseはjoint.bindPoseから保存ワールドマトリクスを受け取る。
                    expected = member_node.getPlug("bindPose").mplug() if member_node.isType("joint") else None
                    if attr != "worldMatrix" or source != expected or source.isDestination:
                        raise RuntimeError(f"ポーズのデータが駆動されています: {plug.name()}")
                    plug = source
                row[attr] = plug.asBool() if attr == "global" else self._merge_matrix_payload(plug)
            rows[member] = row
        return rows

    @staticmethod
    def _merge_rows_equal(left, right):
        """同じメンバーの親・復元範囲・xformの内部情報まで比較する。

        Args:
            left (dict): 保存行。
            right (dict): 保存行。

        Returns:
            bool: 一致すればTrue。
        """
        if any(left[key] != right[key] for key in ("parent", "externalParent", "global")):
            return False
        for attr in ("worldMatrix", "xformMatrix"):
            a, b = left[attr], right[attr]
            if len(a) != len(b):
                return False
            for x, y in zip(a, b):
                if isinstance(x, str) or isinstance(y, str):
                    if x != y:
                        return False
                elif not math.isclose(x, y, rel_tol=0.0, abs_tol=1e-10):
                    return False
        return True

    def _merge_check_delete(self):
        """統合元の削除で失われる外部接続とロックを事前に検査する。

        Raises:
            RuntimeError: ロック・リファレンスのノードの場合、またはメンバー・親の情報・bindPose以外の接続がある場合。
        """
        require_editable(self.mnode())
        fn = self._dependency_fn()
        for plug in fn.getConnections():
            for other in plug.connectedTo(True, True):
                if other.node() == fn.object():
                    continue
                attr = om2.MFnAttribute(plug.attribute()).name
                other_attr = om2.MFnAttribute(other.attribute()).name
                if attr == "members" and plug.isDestination and other_attr == "message":
                    continue
                if attr == "parents" and plug.isDestination and other_attr == "message" and other.node().hasFn(om2.MFn.kTransform):
                    continue
                if attr == "worldMatrix" and plug.isDestination and other_attr == "bindPose" and other.node().hasFn(om2.MFn.kJoint):
                    continue
                if attr == "message" and other_attr == "bindPose" and other.node().hasFn(om2.MFn.kSkinClusterFilter):
                    continue
                raise RuntimeError(f"元のポーズに別の接続があります: {plug.name()}")

    @staticmethod
    def _transform_names(members):
        """対象を有効なTransformの完全パスに揃える。

        Args:
            members (object): 単体または反復可能な対象。

        Returns:
            list[str]: 入力順・重複なしの完全パス。

        Raises:
            TypeError: 対応しない型の場合。
            ValueError: 空入力、または有効なTransform以外を含む場合。
            RuntimeError: 名前のノードが見つからない場合。
        """
        names = []
        for name in Object._input_names(members, allow_plugs=False):
            node = Node(name)
            if not node.isValid() or not node.isType("transform"):
                raise ValueError(f"有効なtransformかjointを指定してください: {name}")
            if node._full_name() not in names:
                names.append(node._full_name())
        if not names:
            raise ValueError("transformかjointを1つ以上指定してください")
        return names

    def _pose_name(self):
        """有効なdagPoseの名前を返す。削除済みならRuntimeError。"""
        self._require_valid("値の取得")
        return self._full_name()
