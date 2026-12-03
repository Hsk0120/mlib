# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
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
from typing import Iterable, Literal
from mlib.maths.xformMatrix import XformMatrix
from mlib.nodes.skinCluster import SkinClusters
from typing import overload

_RESTORE_ATTRIBUTES: tuple
_JOINT_RESTORE_ATTRIBUTES: tuple
_CONVERSION_TYPES: tuple
_SUSPENDED_NODES: str
_SUSPENDED_RECORDS: str

def _restore_attributes(joint: bool) -> tuple[str, ...]:
    """メンバーを戻すときに書くアトリビュートの名前を返す。

    Args:
        joint (bool): TrueならJointだけのアトリビュートも含める。

    Returns:
        tuple[str, ...]: アトリビュートのロング名。
    """
    ...

def _find_plug(name: str, attribute: str) -> om2.MPlug:
    """ノードの名前とアトリビュートのパスから、om2のPlugを取得する。

    Args:
        name (str): ノードの名前。
        attribute (str): アトリビュートのパス。

    Returns:
        om2.MPlug: 見つけたPlug。
    """
    ...

def _plug_path(plug: om2.MPlug) -> str:
    """Plugの、ノード名を除いたアトリビュートのパスを返す(cmdsへ渡せる形)。

    Args:
        plug (om2.MPlug): 対象のPlug。

    Returns:
        str: ``worldMatrix[0]`` ・ ``input3D[0].input3Dx`` のようなロング名のパス。
    """
    ...

def _origin(plug: om2.MPlug) -> om2.MPlug:
    """接続元を返す。単位を変換するだけのノードは、その入力の接続元までたどる。

    Args:
        plug (om2.MPlug): 接続先のPlug。

    Returns:
        om2.MPlug: 記録する接続元のPlug。
    """
    ...

def _related_plugs(name: str, attribute: str) -> list[str]:
    """ロックを調べるPlugの名前を、親・自身・子の順に返す。

    Args:
        name (str): ノードの名前。
        attribute (str): アトリビュートのパス。

    Returns:
        list[str]: Plugの名前。親から先に並ぶ(親のロックを外してから子のロックを調べるため)。
    """
    ...

def _unlock(plugs: list[str]) -> list[str]:
    """ロックされたPlugのロックを外す。

    Args:
        plugs (list[str]): 調べるPlugの名前。親から先に並べる。

    Returns:
        list[str]: ロックを外したPlugの名前。外した順に並ぶ(逆の順にかけ直す)。
    """
    ...

def _relock(plugs: list[str]) -> None:
    """_unlock()で外したロックを、逆の順にかけ直す。

    Args:
        plugs (list[str]): _unlock()の戻り値を並べたもの。

    Returns:
        None: 値を返さない。
    """
    ...

def _leaf_values(name: str, attributes: Iterable[str]) -> dict[str, tuple[str, object]]:
    """アトリビュートの末端(コンパウンドなら子)の今の値を読む。

    距離cm・角度radのUIの単位(``nativeUnits``)の中で呼ぶ。

    Args:
        name (str): ノードの名前。
        attributes (Iterable[str]): アトリビュートのロング名。

    Returns:
        dict[str, tuple[str, object]]: 末端の名前から、(元のアトリビュートの名前, 値)への対応。
    """
    ...

def _same_value(left: object, right: object) -> bool:
    """記録する値が変わっていないかを比べる。

    Args:
        left (object): 前の値。
        right (object): 後の値。

    Returns:
        bool: 同じならTrue。数値は1e-10までの差を同じとみなす。
    """
    ...

def _disconnect_drivers(name: str, attributes: Iterable[str]) -> list[tuple]:
    """アトリビュート(とその子)への入力の接続を外し、外した接続の記録を返す。

    Args:
        name (str): ノードの名前。
        attributes (Iterable[str]): アトリビュートのロング名。

    Returns:
        list[tuple]: (接続先のノード名, 接続先のアトリビュート, 接続元のノード名, 接続元のアトリビュート, None)。
    """
    ...

def _ik_handles(names: list[str]) -> list[str]:
    """メンバーを関節に含むikHandleを返す。

    Args:
        names (list[str]): メンバーの完全パス。

    Returns:
        list[str]: ikHandleの完全パス。
    """
    ...

def _write_suspended(pose: str, records: list[tuple]) -> None:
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
    ...

def _restore_local_values(name: str, value: XformMatrix, joint: bool) -> None:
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
    ...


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
    @classmethod
    def fromSkinCluster(cls, skinCluster: Node | str) -> DagPose | None:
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
        ...
    def isBindPose(self) -> bool:
        """バインドポーズとして保存されたノードか調べる。

        Returns:
            bool: bindPoseアトリビュートがTrueならTrue。

        Raises:
            RuntimeError: 無効なノードの場合。
        """
        ...
    @overload
    def getMemberIndices(self, member: Node | str) -> int: ...
    @overload
    def getMemberIndices(self, member: None = ...) -> list[int]: ...
    @overload
    def getMemberIndices(self, member: Node | str | None = ...) -> list[int] | int:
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
        ...
    def getMembers(self) -> Nodes:
        """メンバーを取得する。

        membersマルチアトリビュートの論理番号の順に並べる。

        Returns:
            Nodes: メンバー。getMemberIndices()と同じ順に並ぶ。

        Raises:
            RuntimeError: 無効なノードの場合。
        """
        ...
    def getMatrix(self, member: Node | str, worldSpace: bool = ..., *, ws: bool = ...) -> Matrix:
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
        ...
    def getNotAtPose(self) -> Nodes:
        """保存した姿勢から外れているメンバーを取得する。

        ``cmds.dagPose(query=True, atPose=True)`` で調べる(Bind Poseメニューの判定と同じ)。
        どこまでの差を許すかはMayaの判定に従う。

        Returns:
            Nodes: 保存した姿勢から外れているメンバー。全員が保存した姿勢なら空の集まり
                (``not pose.getNotAtPose()`` で、全員が保存した姿勢にあるかを判定できる)。

        Raises:
            RuntimeError: 無効なdagPoseの場合。
        """
        ...
    def getSkinClusters(self) -> SkinClusters:
        """このポーズをバインドポーズとして使っているskinClusterを取得する。

        Returns:
            SkinClusters: messageからskinCluster.bindPoseへの接続先。同じものは1回だけ含む。

        Raises:
            RuntimeError: 無効なdagPoseの場合。
        """
        ...
    def restore(self, worldSpace: bool = ..., *, members: Node | str | Iterable[Node | str] | None = ..., unlock: bool = ..., suspend: bool = ..., ws: bool = ...) -> None:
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
        ...
    def resume(self) -> None:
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
        ...
    def reset(self, members: Node | str | Iterable[Node | str] | None = ...) -> None:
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
        ...
    def addMembers(self, *members: Node | str | Iterable[Node | str]) -> None:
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
        ...
    def removeMembers(self, *members: Node | str | Iterable[Node | str], all: bool = ...) -> None:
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
        ...
    def merge(self, sources: DagPose | str | Iterable[DagPose | str], *, currentPose: bool = ..., deleteSources: bool = ...) -> None:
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
        ...
    def _member_sources(self) -> list[tuple[int, om2.MPlug]]:
        """接続されたmembers要素の論理番号と接続元を取得する。

        Returns:
            list[tuple[int, om2.MPlug]]: 論理番号の昇順の(番号, 接続元のPlug)。
        """
        ...
    def _merge_collect_poses(self, sources: object) -> tuple:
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
        ...
    def _merge_collect_rows(self, poses: dict, current_pose: bool, delete_sources: bool) -> tuple:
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
        ...
    def _merge_check_targets(self, skins: dict):
        """対象の保存先とskinClusterの再接続先が編集できることを検査する。

        Args:
            skins (dict): 再接続するskinCluster辞書。

        Raises:
            RuntimeError: 対象かskinClusterがロック・リファレンスのノードの場合、
                または保存先かbindPoseのアトリビュートがロックされている場合。
        """
        ...
    def _merge_allocate_indices(self, rows: dict, target_rows: dict) -> dict:
        """既存の疎な保存番号を保ち、未登録メンバーへ後続の番号を割り当てる。

        Args:
            rows (dict): 統合する保存行。
            target_rows (dict): 対象の既存保存行。

        Returns:
            dict: メンバー名から保存先の論理番号への対応。
        """
        ...
    def _merge_write_rows(self, name: str, rows: dict, target_rows: dict, indices: dict, current_pose: bool):
        """メンバー・マトリクス・親情報を既存の順序でMayaの保存先へ書き込む。

        Args:
            name (str): 対象ポーズの名前。
            rows (dict): 統合する保存行。
            target_rows (dict): 対象の既存保存行。
            indices (dict): メンバー名から保存先の論理番号への対応。
            current_pose (bool): 既存メンバーも現在姿勢の行で更新するか。
        """
        ...
    @staticmethod
    def _merge_set_matrix(destination: str, values: tuple):
        """完全なxformデータをcmdsの複合引数へ変換してUndo可能に設定する。

        Args:
            destination (str): 設定先のアトリビュート名。
            values (tuple): _merge_matrix_payload()の戻り値。
        """
        ...
    @staticmethod
    def _merge_matrix_payload(plug: om2.MPlug) -> tuple:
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
        ...
    def _merge_snapshot(self) -> dict:
        """メンバー・親の対応・完全な保存姿勢を取得し、不正な接続を拒否する。

        Returns:
            dict: メンバーの完全パスから保存行(index・parent・externalParent・
                worldMatrix・xformMatrix・global)への対応。

        Raises:
            ValueError: 保存したマトリクスに有限でない数値がある場合。
            RuntimeError: Transform以外・インスタンス・重複したメンバーがある場合、保存した親が無いか
                対応しない場合、または保存した情報が駆動されている場合。
        """
        ...
    @staticmethod
    def _merge_rows_equal(left: dict, right: dict) -> bool:
        """同じメンバーの親・復元範囲・xformの内部情報まで比較する。

        Args:
            left (dict): 保存行。
            right (dict): 保存行。

        Returns:
            bool: 一致すればTrue。
        """
        ...
    def _merge_check_delete(self):
        """統合元の削除で失われる外部接続とロックを事前に検査する。

        Raises:
            RuntimeError: ロック・リファレンスのノードの場合、またはメンバー・親の情報・bindPose以外の接続がある場合。
        """
        ...
    @staticmethod
    def _transform_names(members: object) -> list[str]:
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
        ...
    def _pose_name(self):
        """有効なdagPoseの名前を返す。削除済みならRuntimeError。"""
        ...
