# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""ジョイントのクラスと、ジョイントのコレクションを提供する。"""

import math
from contextlib import contextmanager
from typing import Any, Dict, List
import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds
from ..core.fastWrite import require_writable, set_attr
from ..core.nodeEdit import check_deletion, delete_nodes
from ..decorator import _edit_context, _pick_alias, _require_bool, undoChunk
from ..maths import EulerRotate, Scale, Vector
from ..plugs.plug import Plugs
from ..util import _MIRROR_AXIS_CHOICES, _MIRROR_PLANES, _UNSET, _angle_unit, _finite, _mirror_axis, _world_space
from .node import Node, Nodes, _writable_plug
from .transform import Transform, _closest_euler
from typing import Any, Iterable, Iterator, Literal, Sequence
from mlib._stubtypes import GeneratorContextManager
from mlib.common.namespace import Namespace
from mlib.components.component import Component
from mlib.components.component import Components
from mlib.components.pointComponent import PointComponent
from mlib.components.pointComponent import PointComponents
from mlib.maths.matrix import Matrix
from mlib.maths.quaternion import Quaternion
from mlib.maths.shear import Shear
from mlib.maths.transformation import Transformation
from mlib.maths.translate import Translate
from mlib.nodes.constraint import Constraint
from mlib.nodes.container import Container
from mlib.nodes.dagNode import DagNode
from mlib.nodes.dagPose import DagPose
from mlib.nodes.objectSet import ObjectSet
from mlib.nodes.reference import Reference
from mlib.nodes.shadingEngine import ShadingEngine
from mlib.nodes.shape import Shape
from mlib.nodes.skinCluster import SkinCluster
from mlib.plugs.plug import Plug
from typing import overload
import os
import pathlib

_ORIENTATIONS: tuple
_SECONDARY_AXES: tuple

def _orient_flags(orientation: str, secondary_axis_orient: str, children: bool, zero_scale_orient: bool) -> dict:
    """Joint.orientの引数を検証し、cmds.jointへ渡すフラグを返す。

    Args:
        orientation (str): 主軸・副軸・第3軸の順の軸名、または ``"none"``。
        secondary_axis_orient (str): 副軸を向けるワールド軸。
        children (bool): 子孫jointも処理するか。
        zero_scale_orient (bool): scaleOrientを0にするか。

    Returns:
        dict: ``cmds.joint(edit=True, ...)`` のフラグ。

    Raises:
        TypeError: 文字列・bool以外の場合。
        ValueError: 対応しない軸名の場合。
    """
    ...

def _unlocked_influences(skins: Iterable[SkinCluster], fast: bool = ...) -> GeneratorContextManager[None]:
    """skinClusterのウェイトのロックを一時的に外し、抜けるときに元へ戻す。

    Args:
        skins (Iterable[SkinCluster]): ロックを外すskinCluster。
        fast (bool): Trueならロックの切替えをUndoへ記録しない。

    Yields:
        None: 値を渡さない。

    Raises:
        RuntimeError: lockInfluenceWeightsがロック・入力接続されていて切り替えられない場合。何も変更しない。
    """
    ...

def _influences_by_skin(joints: Iterable[Joint]) -> list[tuple[SkinCluster, list[Joint]]]:
    """jointを、登録先のskinClusterごとにまとめる。

    Args:
        joints (Iterable[Joint]): 調べるjoint。

    Returns:
        list[tuple[SkinCluster, list[Joint]]]: skinClusterと、そこへ登録されたjoint。
    """
    ...

def _remove_influences(groups: list[tuple[SkinCluster, list[Joint]]], transfer_to_parent: bool, repair: bool, fast: bool = ..., deleting: bool = ...) -> None:
    """ウェイトのロックを一時的に外し、全skinClusterを検査してから深いinfluenceから順に解除する。

    Args:
        groups (list[tuple[SkinCluster, list[Joint]]]): skinClusterと解除するjoint。
        transfer_to_parent (bool): 祖先influenceへウェイトを移すか。
        repair (bool): 不正ウェイトを修復してから解除するか。
        fast (bool): Trueならウェイトの書込みをOpenMayaで行い、Undoへ記録しない。
        deleting (bool): Trueなら直後にjointを削除する。

    Returns:
        None: 値を返さない。
    """
    ...

def _delete_joints(joints: Sequence[Joint], skip_connected: bool, fast: bool, remove_influence: bool, transfer_to_parent: bool, repair: bool) -> None:
    """jointを、消える階層のinfluenceを解除してから一括で削除する。

    Args:
        joints (Sequence[Joint]): 削除するjoint。
        skip_connected (bool): Trueなら自身またはDAG子孫にDG接続があるjointを削除しない。
        fast (bool): TrueならUndoなしのOpenMaya更新。
        remove_influence (bool): 削除の前にinfluenceを解除するか。
        transfer_to_parent (bool): 解除するウェイトを残る祖先influenceへ移すか。
        repair (bool): 不正ウェイトを修復してから解除するか。

    Returns:
        None: 値を返さない。

    Raises:
        TypeError: skip_connected・remove_influence・transfer_to_parent・repairがbool以外の場合。
        RuntimeError: 対象が無効、削除できない、またはinfluenceを解除できない場合。
    """
    ...


class Joint(Transform):
    """ジョイントを扱うクラス。回転の移し替えや、スケールの補正の操作を持つ。

    マトリクスや移動・回転・スケールの操作はTransformから受け継ぎ、
    rotateAxis・jointOrient・segmentScaleCompensateも考えて計算する。
    次の3つは、それぞれ別々の操作になっている。

    - segmentScaleCompensate(SSC)の切り替え
    - inverseScaleの接続
    - 姿勢を保ったままの回転の移し替え(jointOrientとrotateの間)

    Examples:
        >>> import mlib
        >>> chain = mlib.createJointChain([(2, 0, 0), (4, 0, -1), (6, 0, 0)], names=["arm_L_jnt", "elbow_L_jnt", "hand_L_jnt"])
        >>> joint = chain[0]
        >>> joint.orient("xyz", secondaryAxisOrient="yup")
        >>> joint.setRadius(2.0)
        >>> joint.mirror("YZ", searchReplace=("_L_", "_R_"))
    """
    def getSegmentScaleCompensate(self) -> bool:
        """segmentScaleCompensateがオンか取得する。

        inverseScaleに親のscaleが接続されているかや、補正が思ったとおりに効くかは確かめない。

        Returns:
            bool: segmentScaleCompensateの今の値。
        """
        ...
    def setSegmentScaleCompensate(self, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> None:
        """segmentScaleCompensateのオン・オフを切り替える。

        segmentScaleCompensateだけを変える。inverseScaleの接続やバインドの情報は変えないので、
        親のスケールによっては、姿勢やスキンの見た目が変わる。

        Args:
            state (bool): Trueなら補正をオン、Falseならオフにする。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: state・fast・checkがbool以外の場合。
            RuntimeError: ロックされている、または入力が接続されているなどで変更できない場合。
        """
        ...
    def getJointOrient(self) -> EulerRotate:
        """jointOrientを取得する。

        XYZの回転順・ラジアンの値をEulerRotateで返す。
        ノードのrotateOrderや、UIの角度の単位は使わない。
        rotateやrotateAxis、親の回転は足し合わせない。

        Returns:
            EulerRotate: jointOrientの値の新しいオブジェクト。無効なノードではXYZとも0になる。
                ノードが有効かはisValidで確かめる。
        """
        ...
    def setJointOrient(self, value: Sequence[float] | EulerRotate, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ...) -> None:
        """jointOrientを設定する。

        jointOrientの値だけを書き換えるので、rotateが同じでもジョイントの向きは変わる。
        向きを変えずにrotateとの間で値を移すときは、:meth:`freezeRotate` を使う。
        jointOrientの回転順はXYZで、ノードのrotateOrderは使わない。

        Args:
            value (Sequence[float] | EulerRotate): XYZの角度。EulerRotateの代わりに、元になっているOpenMayaの型も
                受け付ける。EulerRotateは自分の単位(rad)を持つので、unitに関係なく換算しない。回転順がXYZで
                ない場合は、同じ回転になるXYZの値へ直して書く。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 3つの数値の角度の単位。``"deg"`` は度、``"rad"`` はラジアン。既定は ``"deg"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、値が有限かと、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: valueが3つの数値の並び・EulerRotate以外の場合、fast・checkがbool以外の場合、
                またはunitが文字列・None以外の場合。
            ValueError: valueの要素が3つでない場合、またはunitに使えない単位名を指定した場合。
            RuntimeError: ジョイントが無効な場合、またはjointOrientがロック・入力の接続で書き込めない場合。
        """
        ...
    def resetAttrs(self, attributes: str | Plug | Iterable[str | Plug] | None = ..., *, fast: bool = ..., check: bool = ...) -> Plugs:
        """アトリビュートを既定値へ戻す。

        :meth:`Node.resetAttrs` と同じ。違いは、attributesを省略したときに、キーを設定できるアトリビュートに加えて
        jointOrientも0へ戻すこと(jointOrientはキーを設定できないアトリビュートなので、通常の対象には入らない)。
        jointOrientを戻すと、ジョイントの向きが変わる。jointOrientを残すときは、戻すアトリビュートを明示する。

        Args:
            attributes (str | Plug | Iterable[str | Plug] | None): :meth:`Node.resetAttrs` と同じ。Noneなら、
                jointOrientのXYZのうち、ロック・入力の接続が無い成分も対象にする。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            Plugs: 既定値へ戻したアトリビュート。jointOrientの成分は末尾に並ぶ。すべての変更を1回のUndoにまとめる。

        Raises:
            AttributeError: 指定したアトリビュートが存在しない場合。
            TypeError: 名前・Plug以外を指定した場合、または明示したアトリビュートが既定値へ戻せない型の場合。
            ValueError: 別のノードのPlugを指定した場合。
            RuntimeError: 明示したアトリビュートが、ロックや接続などで書き込めない場合。
        """
        ...
    def freezeRotate(self, *, toRotate: bool = ...) -> None:
        """rotateをjointOrientへ移して0にする。

        ``toRotate=True`` なら逆に、jointOrientをrotateへ移して0にする。
        見た目の姿勢は変わらない。XYZの数値をそのまま足すのではなく、回転として合成する。
        rotateAxis・rotateOrder・移動・スケールはそのまま残る。
        今のフレームだけを処理し、アニメーションはベイクしない。ウェイト・bindPreMatrix・バインドポーズは変えない。
        移す元(既定はrotate、toRotate=TrueではjointOrient)がXYZとも0なら、書き込めるかの確認も書き込みもしない。
        fast引数は無い(処理のほとんどが値の確認と計算で、OpenMayaで書いても速くならないため)。

        Args:
            toRotate (bool): Trueなら、jointOrientをrotateへ移す。既定のFalseは、rotateをjointOrientへ移す。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: toRotateがboolでない場合。
            RuntimeError: ジョイントが無効な場合、rotateかjointOrientがロック・入力の接続などで書き込めない場合、
                または変更に失敗した場合。

        Note:
            Undoが有効なら、1回のUndoで戻せる。途中で失敗しても、それまでに済んだ変更は自動では戻さない。
        """
        ...
    def resetScaleOrientation(self) -> None:
        """ジョイントの回転軸を0にし、子の位置と回転へ補正する。

        Maya標準のjoint(zeroScaleOrient=True)を使う。jointOrientを指定方向へ向け直す操作ではない。
        子のチャンネル値が変わる。fast引数は持たない(補正を含むcmdsで更新するため)。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: 自身または子が参照・ロックされているか、補正チャンネルが編集できない場合。
        """
        ...
    def getHikJointName(self) -> str:
        """HumanIKでのジョイント名を取得する。

        Returns:
            str: Mayaが返すHumanIK名。

        Raises:
            RuntimeError: ジョイントが無効、またはHumanIK名を取得できない場合(未登録など)。
            NotImplementedError: MFnIkJointを持たないMaya版の場合。
        """
        ...
    def orient(self, orientation: Literal["xyz", "yzx", "zxy", "zyx", "yxz", "xzy", "none"] = ..., *, secondaryAxisOrient: Literal["xup", "xdown", "yup", "ydown", "zup", "zdown"] = ..., children: bool = ..., zeroScaleOrient: bool = ...) -> None:
        """ジョイントの向きを、子のジョイントの方へ向けて揃える。

        次のコマンドを実行する(``cmds.joint(edit=True, orientJoint=...)`` と同じ)。

        ``cmds.joint(edit=True, orientJoint=orientation, secondaryAxisOrient=secondaryAxisOrient,
        children=children, zeroScaleOrient=zeroScaleOrient)``

        そのうえで、処理したジョイントのうち子のジョイントを持たない末端のものは、jointOrientを0にする
        (親のジョイントと同じ向きになる。rotateは変えない)。

        - 子のジョイントの位置は変わらない。
        - 末端のジョイントの子にある、ジョイント以外のノードは、jointOrientの変更に合わせて動く。

        fast引数は無い(向きの計算はMaya標準のcmds.jointに任せるため)。Undoが有効なら、1回のUndoで戻せる。

        Args:
            orientation (Literal["xyz", "yzx", "zxy", "zyx", "yxz", "xzy", "none"]): 子のジョイントへ向ける主軸・副軸・第3軸の順。
                ``"none"`` ならjointOrientを0にする。既定は ``"xyz"``。
            secondaryAxisOrient (Literal["xup", "xdown", "yup", "ydown", "zup", "zdown"]): 副軸を向けるワールドの軸。既定は ``"yup"``。
            children (bool): Trueなら子孫のジョイントも同じやり方で処理する。Falseなら自身だけ。既定はTrue。
            zeroScaleOrient (bool): TrueならscaleOrientを0にする。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: orientation・secondaryAxisOrientが文字列でない場合、
                またはchildren・zeroScaleOrientがboolでない場合。
            ValueError: 使えない軸名を指定した場合。
            RuntimeError: ジョイントが無効な場合、またはロック・入力の接続などでMayaが変更を拒否した場合。
        """
        ...
    def mirror(self, plane: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., *, behavior: bool = ..., searchReplace: tuple[str, str] | None = ...) -> Joint:
        """ジョイントのチェーンをミラーした、新しいチェーンを作る。

        自身と子孫のジョイント(と、子のikEffectorなど)を、Maya標準の ``cmds.mirrorJoint`` で複製してミラーする。
        新しいルートは自身と同じ親の下に作られ、Mayaの決まりどおり選択される。元のチェーンは変えない。
        Transformの :meth:`~mlib.nodes.Transform.mirrorTransform` (自身の値をミラーする)とは別の操作。
        fast引数は無い(OpenMayaに同じ機能が無いため)。Undoが有効なら、1回のUndoで戻せる。

        Args:
            plane (Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int): ミラーの面。既定は ``"YZ"``。反転する軸でも指定できる
                (ほかの ``mirror`` の ``axis`` と同じ書き方)。

                - 面: ``"YZ"`` (X方向に左右反転)・``"XZ"``・``"XY"``
                - 軸: ``"x"``・``"y"``・``"z"`` (xはYZ、yはXZ、zはXYと同じ。文字の順や大文字・小文字は問わず、
                  ``"Yz"`` のように混ぜてもよい)
                - 番号: 0・1・2

            behavior (bool): Trueなら ``mirrorBehavior`` でミラーする。既定はTrue。
                回転の向きが反転し、同じ回転の値で逆向きに動く(リグの左右対称でよく使う)。
                Falseなら向き(orientation)をミラーする。
            searchReplace (tuple[str, str] | None): 新しいジョイントの名前の置き換え ``(検索, 置換)``。
                例: ``("L_", "R_")``。NoneならMayaが自動で名前を付ける。

        Returns:
            Joint: 新しいチェーンのルートのジョイント。チェーン全体は ``getChildren(allDescendents=True)``
                や :meth:`getChainFromHere` で取得する。

        Raises:
            TypeError: planeが文字列・int以外の場合、behaviorがbool以外の場合、
                またはsearchReplaceが2つの文字列の組・None以外の場合。
            ValueError: planeに使えない値を指定した場合、またはsearchReplaceの検索文字列が空の場合。
            RuntimeError: ジョイントが無効な場合、またはMayaがミラーを拒否した場合。

        Note:
            Mayaの ``mirrorJoint`` は、新しいジョイントを今の名前空間へ置く。
            別の名前空間へ置くには、searchReplaceで名前空間ごと置き換える。
        """
        ...
    def connectInverseScale(self, source: object | None = ..., *, force: bool = ..., fast: bool = ...) -> None:
        """Transformのscaleを、自身のinverseScaleへ接続する。

        segmentScaleCompensateは変えず、姿勢が変わらないようにする補正もしない。
        接続すると、今の姿勢が変わることがある。

        Args:
            source (object | None): 接続元のノード。Transformとして扱えるものを渡す。Noneなら直接の親を使う。
                親が無ければ何も変えない。既定はNone。
            force (bool): Trueなら、すでにある入力を置き換える。既定はFalse。
                接続先のロックは外さない(:meth:`~mlib.plugs.plug.Plug.connect` のforceと同じ)。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            None: 値を返さない。同じ接続がすでに直接あれば、何も変えない。

        Raises:
            TypeError: sourceがTransformとして扱えない場合、またはforce・fastがbool以外の場合。
            ValueError: 自身を接続元にした場合、または入力の指定が不正な場合。
            RuntimeError: 対象が無効な場合、inverseScaleがロックされている場合、ほかの入力があってforceがFalseの場合、
                または名前の解決・接続に失敗した場合。

        Note:
            Jointsから呼んでも、source=Noneならそれぞれのジョイントの親を使う。
            Undoが有効なら、1回のUndoで戻せる。
        """
        ...
    def disconnectInverseScale(self, *, fast: bool = ...) -> None:
        """inverseScaleへの入力の接続を外す。

        inverseScale、inverseScaleX・Y・Zの順に、直接の入力の接続を外す。接続が無いところは何もしない。
        出力の接続・segmentScaleCompensate・値を戻すこと・姿勢の補正は扱わない。
        外した後の値は、Mayaの動きに従う。

        Args:
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            None: 値を返さない。Jointsからもまとめて実行できる。

        Raises:
            TypeError: fastがbool以外の場合。
            RuntimeError: 対象が無効な場合、ロックされている場合、またはMayaが接続を外せなかった場合。

        Note:
            Undoが有効なら、1つのUndoチャンクに記録する。途中で失敗しても、先に外した接続は自動では戻さない。
        """
        ...
    def getRadius(self) -> float:
        """ジョイントごとの表示の半径を取得する。

        Returns:
            float: radiusアトリビュートの値。Maya全体のjointDisplayScaleとは別の値。
        """
        ...
    def setRadius(self, value: float, *, fast: bool = ..., check: bool = ...) -> None:
        """ジョイントごとの表示の半径を設定する。

        骨の長さやscaleは変えない。

        Args:
            value (float): 0以上の有限な数値。実際の表示の大きさは、Maya全体の表示倍率でも変わる。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。Jointsから呼ぶと、どのジョイントにも同じ値を設定する。

        Raises:
            TypeError: valueが数値でない場合、またはfast・checkがbool以外の場合。
            ValueError: valueが負の数、または有限でない場合。
            RuntimeError: Mayaが変更を拒否した場合。
        """
        ...
    def getPreferredAngle(self) -> EulerRotate:
        """preferredAngleを取得する。

        preferredAngleは、IKがジョイントを曲げる向きの基準になる角度。
        :meth:`getRotate` と同じくEulerRotateで返す。rotateへそのまま入る値なので、回転順序はノードのrotateOrder。

        Returns:
            EulerRotate: preferredAngleの値。中身はradで、ノードとは切り離されている。
                度の3つの値は ``getPreferredAngle().asDegrees()`` で取得する。

        Raises:
            RuntimeError: ジョイントが無効な場合。
        """
        ...
    def setPreferredAngle(self, value: Sequence[float] | EulerRotate | None = ..., *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ...) -> None:
        """preferredAngleを設定する。

        preferredAngleは、IKがジョイントを曲げる向きの基準になる角度。
        valueを省略したときは、今のrotateをpreferredAngleにする。これはSkeleton > Set Preferred Angleや
        ``cmds.joint(edit=True, setPreferredAngles=True)`` と同じ。子孫のジョイントには反映しない。

        Args:
            value (Sequence[float] | EulerRotate | None): XYZの角度。Noneなら今のrotateを使う。EulerRotateの代わりに、
                元になっているOpenMayaの型も受け付ける。EulerRotateは自分の単位(rad)を持つので、unitに関係なく
                換算しない。回転順序がノードのrotateOrderと違う場合は、同じ回転になる値へ直して書く。既定はNone。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 3つの数値の角度の単位。``"deg"`` は度、``"rad"`` はラジアン。既定は ``"deg"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: valueが3つの数値の並び・EulerRotate・None以外の場合、fast・checkがbool以外の場合、
                またはunitが文字列・None以外の場合。
            ValueError: valueの要素が3つでない場合、またはunitに使えない単位名を指定した場合。
            RuntimeError: ジョイントが無効な場合、またはpreferredAngleがロック・入力の接続で書き込めない場合。
        """
        ...
    def assumePreferredAngles(self, *, children: bool = ...) -> None:
        """rotateをpreferredAngleの値へ戻す。

        Skeleton > Assume Preferred Angleや ``cmds.joint(edit=True, assumePreferredAngles=True)`` と同じ。

        Args:
            children (bool): Trueなら子孫のジョイントにも行う。Falseなら自身だけ。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: childrenがbool以外の場合。
            RuntimeError: ジョイントが無効な場合、またはMayaが書き込みを拒否した場合。

        Note:
            Undoが有効なら、1回のUndoで戻せる。rotateがロックされている、または入力が接続されている
            ジョイントをどう扱うかはMayaに従う。
        """
        ...
    def getDegreesOfFreedom(self) -> str:
        """回転できる軸を取得する。

        jointTypeX・Y・Zがオンになっている軸を返す。

        Returns:
            str: 回転できる軸の名前をXYZの順につなげた文字列(``"xyz"``・``"xz"`` など)。
                すべての軸が固定なら空文字列。

        Raises:
            RuntimeError: ジョイントが無効な場合。
        """
        ...
    def setDegreesOfFreedom(self, axes: str, *, fast: bool = ..., check: bool = ...) -> None:
        """回転できる軸を設定する。

        jointTypeX・Y・Zを書き換える。指定しなかった軸は固定する。

        Args:
            axes (str): ``"xyz"``・``"xz"`` などの軸名の並び。順番や大文字・小文字は問わない。
                空文字列ならすべての軸を固定する。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: axesが文字列でない場合、またはfast・checkがbool以外の場合。
            ValueError: x・y・z以外の文字を含む場合、または同じ軸を2回以上含む場合。
            RuntimeError: ジョイントが無効な場合、またはjointTypeがロック・入力の接続で書き込めない場合。

        Note:
            Undoが有効なら、1回のUndoで戻せる。
        """
        ...
    def getInverseScale(self) -> Scale:
        """inverseScaleの値を取得する。

        アトリビュートの値のXYZをそのまま返す。逆数にはせず、segmentScaleCompensateのオン・オフでも値は変えない。

        Returns:
            Scale: inverseScaleの値の新しいオブジェクト。無効なノードではXYZとも0になる。
                補正が実際に効いているかや、ノードが有効かを判断するための値ではない。
        """
        ...
    def getDepth(self) -> int:
        """ジョイントの階層の中での深さを取得する。

        Returns:
            int: 階層の深さ。ルートのジョイントを0として数える。
        """
        ...
    def removeInfluence(self, skinCluster: SkinCluster | str | None = ..., *, transferToParent: bool = ..., repair: bool = ...) -> None:
        """skinClusterのインフルエンスから自身を外す。

        ジョイントのノードは残す。外す前に、すべての対象でインフルエンスになっているかと、
        ウェイトを移せるかを確かめる。そのあと、取得した順に、SkinCluster.removeInfluencesと同じ処理で外す。

        - ウェイトのロックは一時的に外し、終わったら元に戻す。
        - ngSkinTools2のレイヤーは、レイヤーごとにウェイトを移す。

        Undoが有効なら、1つのUndoチャンクに記録する。fast引数は無い。
        途中で失敗しても、それまでに済んだ処理は戻さない。

        Args:
            skinCluster (SkinCluster | str | None): 対象のskinCluster。Noneなら接続しているすべてのskinCluster。既定はNone。
            transferToParent (bool): Trueなら、ウェイトをいちばん近い祖先のインフルエンスへ足す。既定はTrue。
                Falseの場合や、移す先が無い場合は、Maya標準の配り直しに任せる。
            repair (bool): Trueなら、不正なウェイトを直してから外す。直すときに正規化はしない。既定はFalse。

        Returns:
            None: 値を返さない。skinClusterを省略し、どこにもバインドされていなければ何も変えない。

        Raises:
            TypeError: transferToParent・repairがbool以外の場合。
            ValueError: インフルエンスになっていない場合、または最後のインフルエンスを外そうとした場合。
            RuntimeError: ジョイントが無効な場合、ウェイトの要素がロック・入力の接続で書き込めない場合、
                または変更に失敗した場合。
        """
        ...
    def delete(self, *, skipConnected: bool = ..., removeInfluence: bool = ..., transferToParent: bool = ..., repair: bool = ..., fast: bool = ...) -> None:
        """インフルエンスから外してから、自身と子孫を削除する。

        Maya標準の削除では、消えたジョイントの列にウェイトが残ってしまう。
        このメソッドは、自身とDAGの子孫のジョイントを、:meth:`removeInfluence` と同じ処理で各skinClusterから外す。
        ウェイトは、残るジョイントのうちいちばん近い祖先のインフルエンスへ移してから削除する。

        - 残る祖先が無ければ、Maya標準の配り直しに任せる。
        - すべてのインフルエンスが消えるskinClusterは外さず、Maya標準の削除に任せる。
        - ウェイトのロックは一時的に外し、終わったら元に戻す。
        - ngSkinTools2のレイヤーは、レイヤーごとにウェイトを移す。ngSkinTools2を使えない場合も
          エラーにはせず、skinClusterのウェイトだけを書き換える。

        変える前にすべての対象を確かめる。Undoが有効なら、1回のUndoで戻せる。
        ``mlib.delete`` はインフルエンスから外す処理をせず、Maya標準の削除のままになる。
        引数は :meth:`Node.delete <mlib.nodes.node.Node.delete>` と同じ(Joint以外では、インフルエンスの引数に働きは無い)。

        Args:
            skipConnected (bool): Trueなら、接続があるノードは削除しない。既定はFalse。自身かDAGの子孫にDGの接続(skinClusterとの接続も含む)がある場合は、何もしない。
            removeInfluence (bool): Falseなら、インフルエンスから外さず、Maya標準の削除だけを行う。既定はTrue。
            transferToParent (bool): Falseなら、ウェイトを祖先へ移さず、Maya標準の配り直しに任せる。既定はTrue。
            repair (bool): Trueなら、不正なウェイトを直してから外す。直すときに正規化はしない。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。ウェイトの書き込みと削除はOpenMayaで行う。
                OpenMayaに無い、インフルエンスから外す処理だけは、Undoに記録しないcmdsで行う。結果は通常と同じ。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: skipConnected・fast・removeInfluence・transferToParent・repairがbool以外の場合。
            ValueError: 移すウェイトに負の値か有限でない値がある場合。このときは何も変えない。
            RuntimeError: 対象が無効な場合、ロックされたノードやリファレンスのノードを含む場合(このときは何も変えない)、
                ウェイトの要素がロック・入力の接続で書き込めない場合、またはMayaが変更を拒否した場合。
        """
        ...
    def isInfluenceLocked(self) -> bool:
        """スキンのウェイトがロックされているか調べる。

        lockInfluenceWeightsアトリビュートの値を見る。このアトリビュートは、skinClusterへバインドしたときに追加される。

        Returns:
            bool: ロックされていればTrue。アトリビュートが無い(どのskinClusterのインフルエンスでもない)場合はFalse。
        """
        ...
    def setInfluenceLocked(self, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> None:
        """スキンのウェイトをロックする、またはロックを外す。

        lockInfluenceWeightsアトリビュートを書き換える。これはジョイント側のアトリビュートなので、
        どのskinClusterでも同じ値になる。
        いくつものジョイントをまとめて設定するなら、:meth:`SkinCluster.setInfluencesLocked
        <mlib.nodes.skinCluster.SkinCluster.setInfluencesLocked>` を使う。

        Args:
            state (bool): Trueならロックし、Falseならロックを外す。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: state・fast・checkがbool以外の場合。
            RuntimeError: lockInfluenceWeightsが無い(インフルエンスになっていない)場合、
                またはそのアトリビュートがロックされているか入力が接続されている場合。
        """
        ...
    def getBoneSegments(self, worldSpace: bool = ..., *, ws: bool = ...) -> list[tuple[Vector, Vector]]:
        """自身から子のジョイントまでの、ボーンの線分を取得する。

        Args:
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間(親の空間)で取得する。既定はTrue。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。

        Returns:
            list[tuple[Vector, Vector]]: 子のジョイントごとの(始点, 終点)。始点は自身の位置(回転ピボット)。
                子のジョイントが無い場合は、始点と同じ点を終点にした1組だけを返す。位置はcm。

        Raises:
            TypeError: worldSpaceがbool以外の場合、またはworldSpaceとwsを同時に指定した場合。
        """
        ...
    def getTransferTarget(self, skinCluster: SkinCluster | str) -> Joint | None:
        """ウェイトを移す先になる、いちばん近い祖先のインフルエンスを探す。

        Args:
            skinCluster (SkinCluster | str): インフルエンスになっているかを調べるskinCluster。名前でもよい。

        Returns:
            Joint | None: 移す先の祖先のジョイント。見つからない場合は ``None``。

        Raises:
            TypeError: skinClusterがskinClusterのノードとして扱えない値の場合(Noneを含む)。
            RuntimeError: skinClusterの名前のノードが見つからない場合、またはskinClusterが無効な場合。
        """
        ...
    def reparentChildren(self, parentJoint: str | Node | Plug | Component | om2.MObject | om2.MDagPath | om2.MPlug) -> None:
        """子のジョイントを、指定したジョイントの子へ付け替える。

        fast引数は無い(ワールドの位置を保ったままの付け替えは、cmds.parentのほうが速いため)。

        Args:
            parentJoint (str | Node | Plug | Component | om2.MObject | om2.MDagPath | om2.MPlug):
                直接の子のジョイントを付け替える先の親ノード。``Node._input_name`` と同じやり方でノードを決める
                (Plug・MPlugなら、それを持つノード)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: parentJointが使えない型の場合。
            ValueError: parentJointが空文字列の場合、または無効な対象の場合。
            RuntimeError: parentJointのノードが見つからない場合、またはMayaが親の変更を拒否した場合。
        """
        ...
    def getChainFromHere(self, endJoint: Joint | str | None = ...) -> Joints:
        """自身から始まるジョイントのチェーンを、順に取得する。

        Args:
            endJoint (Joint | str | None): チェーンの終わりのジョイント。指定すると、自身からそのジョイントまでの道筋をたどる
                (自身の子孫でなければならない)。
                省略したときは、子のジョイントがちょうど1つのあいだだけたどり、
                枝分かれ(子が0個か2つ以上)に着いたところで止める。

        Returns:
            Joints: 自身からendJointまで、または最初の枝分かれまでのジョイント。自身を含む。

        Raises:
            TypeError: endJointがジョイントとして扱えない値の場合(ジョイントでないノードを含む)。
            ValueError: endJointが自身の子孫でない場合。
            RuntimeError: 自身が無効な場合、またはendJointの名前のノードが見つからない場合。
        """
        ...
    def insertJoints(self, count: int) -> Joints:
        """自身とただ1つの子ジョイントの間に、ジョイントを等間隔に挿入する。

        - 新しいジョイントは、自身から子へ向かう順に親子につなぐ。
        - 元の子ジョイントは、最後の新しいジョイントの子へ付け替える(子のワールドの位置と向きは変わらない)。
        - 新しいジョイントのワールドの向きは、自身と同じにする。jointOrientとrotateは0にし、
          rotateOrder・radius・segmentScaleCompensateは自身の値を写す。
        - inverseScaleは、親のジョイントのscaleへ接続する。
        - 名前は ``<自身の名前>_insert#`` になる(``#`` はMayaの連番)。

        fast引数は無い。Undoが有効なら、1回のUndoで戻せる。

        Args:
            count (int): 挿入する数。1以上。

        Returns:
            Joints: 挿入したジョイント。自身に近い順に並ぶ。

        Raises:
            TypeError: countがintでない場合。
            ValueError: countが1未満の場合、または子ジョイントが無いか2つ以上ある場合。
            RuntimeError: 自身が無効な場合、またはMayaが作成や親の変更を拒否した場合。
        """
        ...
    def getPolePosition(self, distance: float | None = ...) -> Vector:
        """ポールベクターのコントローラーを置く位置を求める。

        自身・子・孫のジョイントの3点を通る平面の上で、チェーンが曲がる側へ離した位置を返す。
        自身から孫への線分へ、子の位置から垂線を下ろす。その垂線の向き(曲がる側)へ、子の位置からdistanceだけ離した点になる。
        IKのpoleVectorのコントローラーを置く位置に使う。シーンは変えない。

        Args:
            distance (float | None): 子の位置から離す距離(cm)。正の有限な数。
                Noneならチェーンの長さ(自身から子までと、子から孫までの長さの和)を使う。既定はNone。

        Returns:
            Vector: ワールド空間の位置(cm)。

        Raises:
            TypeError: distanceが数値・None以外の場合。
            ValueError: distanceが正の有限な数でない場合、子・孫のジョイントがちょうど1つずつでない場合、
                または3点がほぼ一直線に並んでいて曲がる向きが決まらない場合。
            RuntimeError: 自身が無効な場合。
        """
        ...
    def _orient(self, flags: dict) -> None:
        """検証済みのフラグで向きを揃え、末端jointのjointOrientを0にする。

        Args:
            flags (dict): :func:`_orient_flags` が返したcmds.jointのフラグ。

        Returns:
            None: 値を返さない。
        """
        ...
    def _joint_rotate_order(self) -> int:
        """MayaのrotateOrderをAPIの回転順序へ変換する。

        rotateOrderの番号(0=xyz〜5=zyx)はMEulerRotation.kXYZ〜kZYXと同じ並び。

        Returns:
            int: rotateOrderに対応するMaya API 2.0のMEulerRotation定数。
        """
        ...
    def _joint_rotate_transfer_values(self, to_orient: bool = ...) -> tuple[float, float, float] | None:
        """書込み可否を検証し、合成後の回転を現在の角度単位で返す。

        Args:
            to_orient (bool): TrueならjointOrient用XYZ、FalseならrotateOrderのrotate用。

        Returns:
            tuple[float, float, float] | None: 合成値。移送元が0ならNone。

        Raises:
            RuntimeError: 無効joint、ロック、入力接続、書込み不可の場合。
        """
        ...
    def _apply_rotate_transfer(self, values: tuple | None, to_orient: bool = ...) -> None:
        """検証済みの回転移送値をcmdsで適用する。

        Args:
            values (tuple | None): 現在のUI角度単位の3成分。Noneなら更新しない。
            to_orient (bool): TrueならjointOrientへ移しrotateを0にする。

        Returns:
            None: 値を返さない。
        """
        ...
    def _rotate_quaternion(self, attribute: str) -> om2.MQuaternion:
        """jointOrient / rotateAxisをAPI quaternionへ変換する。

        MAngleから明示的に度数法で取得し、ラジアンへ変換する。現在のUI角度単位に依存しない。
        MayaのjointOrientと
        rotateAxisはrotateOrderにかかわらず常にXYZ順序で評価されるため、
        XYZとして解釈する。

        Args:
            attribute (str): 度の3成分として読み取る回転アトリビュート名(jointOrient / rotateAxis)。

        Returns:
            om2.MQuaternion: XYZ順序で解釈した回転。
        """
        ...
    def _rotate_reference(self, reference: om2.MEulerRotation) -> om2.MEulerRotation:
        """:meth:`getRotate` がEulerの解を選ぶ基準を返す。

        jointのgetRotateはjointOrientとrotateAxisを含む回転でrotateチャンネルとは
        別の回転なので、チャンネル値ではなく0回転(ノードのrotateOrder)を基準にする。

        Args:
            reference (om2.MEulerRotation): 現在のrotateチャンネル値(順序だけを使う)。

        Returns:
            om2.MEulerRotation: 0回転。順序はノードのrotateOrder。
        """
        ...
    def _channel_rotate(self, quaternion: om2.MQuaternion, reference: om2.MEulerRotation) -> om2.MEulerRotation:
        """ローカルマトリクスの回転からjointOrientとrotateAxisを除き、rotateの値へ変換する。

        Mayaのjointの回転はrotateAxis、rotate、jointOrientの順に適用されるため、
        rotate = rotateAxis⁻¹ · マトリクスの回転 · jointOrient⁻¹(om2のクォータニオンの積の順序)。

        Args:
            quaternion (om2.MQuaternion): ローカルマトリクスの回転。
            reference (om2.MEulerRotation): 現在のrotateチャンネル値。

        Returns:
            om2.MEulerRotation: ノードのrotateOrderで表した、referenceに最も近い解。
        """
        ...
    def _apply_local_matrix(self, matrix: Matrix, scale_reference: Iterable[float] | None = ..., *, fast: bool = ..., check: bool = ...) -> None:
        """jointOrientとrotateAxisを保持してlocalマトリクスを適用する。

        Transformの共通処理へ委譲し、Jointの回転分離とSSC補償を反映した
        translate・rotate・scale・shearの設定値のうち、現在値と完全に一致しないものだけを書き込む。
        計算値は距離cm・角度radで、UI角度単位が度であることは前提にしない。

        Args:
            matrix (Matrix): 適用するローカルマトリクス。
            scale_reference (Iterable[float] | None): 最優先で符号を合わせるスケール
                (``setScale`` で要求した値)。Noneなら現在のscaleチャンネル値に合わせる。
            fast (bool): Trueなら各チャンネルをOpenMayaで更新する。
            check (bool): Trueなら、書き込む前に、書き込めるかを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: inverseScaleがゼロに近い、またはマトリクスを分解できない場合。
            RuntimeError: Mayaがアトリビュートの書き込みを拒否した場合。
        """
        ...
    def _compound_values(self, attribute: str, angle: bool = ...) -> tuple[float, float, float]:
        """コンパウンドアトリビュートを3要素のtupleとして取得する。

        Args:
            attribute (str): 読み取るコンパウンドアトリビュート名。
            angle (bool): Trueなら、各子を角度アトリビュートとして度数法の値で取得する。
                現在のUI角度単位に関係なく、MAngle.asDegrees()を使用する。
                Falseなら単位変換のない生のdoubleとして取得する。

        Returns:
            tuple[float, float, float]: 最初の子3要素の値。無効なノードでは(0.0, 0.0, 0.0)。
                有効時は子の数を事前検査せず、3要素を読み取る。
        """
        ...


class Joints(Nodes[Joint]):
    """Jointのオブジェクトをまとめて持つコレクション。型や重なりの扱いはNodesと同じ。

    Examples:
        >>> import mlib
        >>> joints = mlib.ls(type="joint")
        >>> joints.setRadius(0.5)
        >>> joints.orient("xyz", secondaryAxisOrient="yup", children=False)
    """
    def __iter__(self) -> Iterator[Joint]: ...
    @overload
    def __getitem__(self, index: int) -> Joint: ...
    @overload
    def __getitem__(self, index: slice) -> Joints: ...
    item_class: Any
    _items: List[Joint]
    def sortedByDepth(self) -> Joints:
        """深いジョイントから順に並べた、新しいコレクションを返す。

        Returns:
            Joints: 深さの順に並べたコレクション。子のジョイントを先に処理したいときに使う。
        """
        ...
    def orient(self, orientation: str = ..., *, secondaryAxisOrient: str = ..., children: bool = ..., zeroScaleOrient: bool = ...) -> None:
        """各ジョイントに、並んでいる順に :meth:`Joint.orient` を行う。

        全体を1つのUndoチャンクに記録する。引数は、処理を始める前に1回だけ確かめる。

        Args:
            orientation (str): :meth:`Joint.orient` と同じ。既定は ``"xyz"``。
            secondaryAxisOrient (str): :meth:`Joint.orient` と同じ。既定は ``"yup"``。
            children (bool): :meth:`Joint.orient` と同じ。既定はTrue。
            zeroScaleOrient (bool): :meth:`Joint.orient` と同じ。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: :meth:`Joint.orient` と同じ。
            ValueError: :meth:`Joint.orient` と同じ。
            RuntimeError: 無効なジョイントを含む場合、またはMayaが変更を拒否した場合。
                先に済んだジョイントの変更は、自動では戻さない。
        """
        ...
    def removeInfluence(self, skinCluster: SkinCluster | str | None = ..., *, transferToParent: bool = ..., repair: bool = ...) -> None:
        """すべてのジョイントをインフルエンスから外す。

        ジョイントのノードは残す。:meth:`Joint.removeInfluence` と同じやり方で、深いジョイントから順に外す。
        親子を一緒に外すと、ウェイトは外さずに残る、いちばん近い祖先のインフルエンスへ集まる。
        ウェイトは最後の移し先へ1回で書き込み、インフルエンスからもまとめて外す。

        - ウェイトのロックは一時的に外し、終わったら元に戻す。
        - ngSkinTools2のレイヤーは、レイヤーごとにウェイトを移す。

        変える前にすべての対象を確かめる。Undoが有効なら、1回のUndoで戻せる。

        Args:
            skinCluster (SkinCluster | str | None): 対象のskinCluster。Noneなら、各ジョイントがインフルエンスになっているすべてのskinCluster。既定はNone。
            transferToParent (bool): :meth:`Joint.removeInfluence` と同じ。既定はTrue。
            repair (bool): :meth:`Joint.removeInfluence` と同じ。既定はFalse。

        Returns:
            None: 値を返さない。skinClusterを省略した場合、どこにもバインドされていないジョイントは変えない。

        Raises:
            TypeError: transferToParent・repairがbool以外の場合。
            ValueError: インフルエンスになっていないジョイントを含む場合、
                またはskinClusterのすべてのインフルエンスを外そうとした場合。このときは何も変えない。
            RuntimeError: 無効なジョイントを含む場合、ウェイトの要素がロック・入力の接続で書き込めない場合、
                またはMayaでの変更が失敗した場合。
        """
        ...
    def delete(self, *, skipConnected: bool = ..., removeInfluence: bool = ..., transferToParent: bool = ..., repair: bool = ..., fast: bool = ...) -> None:
        """すべてのジョイントをインフルエンスから外してから、ジョイントと子孫をまとめて削除する。

        外し方は :meth:`Joint.delete` と同じ。一緒に消える親子はまとめて外すので、
        ウェイトは残る中でいちばん近い祖先のインフルエンスへ集まる。
        変える前にすべての対象を確かめる。Undoが有効なら、1回のUndoで戻せる。
        インフルエンスから外す必要がなく、ノードの種類を問わずまとめて削除したいときは ``mlib.delete`` を使う。

        Args:
            skipConnected (bool): Trueなら、接続があるノードは削除しない。既定はFalse。自身かDAGの子孫にDGの接続があるジョイントだけを除いて削除する。
            removeInfluence (bool): :meth:`Joint.delete` と同じ。既定はTrue。
            transferToParent (bool): :meth:`Joint.delete` と同じ。既定はTrue。
            repair (bool): :meth:`Joint.delete` と同じ。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。詳細は :meth:`Joint.delete` と同じ。

        Returns:
            None: 値を返さない。コレクションが空なら何もしない。

        Raises:
            TypeError: :meth:`Joint.delete` と同じ。
            ValueError: :meth:`Joint.delete` と同じ。
            RuntimeError: :meth:`Joint.delete` と同じ。
        """
        ...
    def setRadius(self, value: float, *, fast: bool = ..., check: bool = ...) -> None:
        """各ジョイントに、並んでいる順に :meth:`Joint.setRadius` を行う。

        Args:
            value (float): :meth:`Joint.setRadius` と同じ。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。通常は1回のUndoにまとめる。

        Raises:
            TypeError: :meth:`Joint.setRadius` と同じ。
            ValueError: :meth:`Joint.setRadius` と同じ。
            RuntimeError: 無効なジョイントを含む場合、またはMayaが変更を拒否した場合。
        """
        ...
    def setSegmentScaleCompensate(self, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> None:
        """各ジョイントに、並んでいる順に :meth:`Joint.setSegmentScaleCompensate` を行う。

        Args:
            state (bool): :meth:`Joint.setSegmentScaleCompensate` と同じ。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。通常は1回のUndoにまとめる。

        Raises:
            TypeError: :meth:`Joint.setSegmentScaleCompensate` と同じ。
            RuntimeError: 無効なジョイントを含む場合、またはMayaが変更を拒否した場合。
        """
        ...
    def getSegmentScaleCompensate(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getSegmentScaleCompensate` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getJointOrient(self) -> list[EulerRotate]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getJointOrient` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setJointOrient(self, value: Sequence[float] | EulerRotate, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.setJointOrient` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def freezeRotate(self, *, toRotate: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.freezeRotate` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def resetScaleOrientation(self) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.resetScaleOrientation` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getHikJointName(self) -> list[str]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getHikJointName` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mirror(self, plane: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., *, behavior: bool = ..., searchReplace: tuple[str, str] | None = ...) -> list[Joint]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.mirror` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def connectInverseScale(self, source: object | None = ..., *, force: bool = ..., fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.connectInverseScale` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def disconnectInverseScale(self, *, fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.disconnectInverseScale` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getRadius(self) -> list[float]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getRadius` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getPreferredAngle(self) -> list[EulerRotate]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getPreferredAngle` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setPreferredAngle(self, value: Sequence[float] | EulerRotate | None = ..., *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.setPreferredAngle` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def assumePreferredAngles(self, *, children: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.assumePreferredAngles` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDegreesOfFreedom(self) -> list[str]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getDegreesOfFreedom` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setDegreesOfFreedom(self, axes: str, *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.setDegreesOfFreedom` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getInverseScale(self) -> list[Scale]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getInverseScale` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDepth(self) -> list[int]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getDepth` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isInfluenceLocked(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.isInfluenceLocked` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setInfluenceLocked(self, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.setInfluenceLocked` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getBoneSegments(self, worldSpace: bool = ..., *, ws: bool = ...) -> list[list[tuple[Vector, Vector]]]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getBoneSegments` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getTransferTarget(self, skinCluster: SkinCluster | str) -> list[Joint | None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getTransferTarget` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def reparentChildren(self, parentJoint: str | Node | Plug | Component | om2.MObject | om2.MDagPath | om2.MPlug) -> list[None]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.reparentChildren` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getChainFromHere(self, endJoint: Joint | str | None = ...) -> list[Joints]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getChainFromHere` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def insertJoints(self, count: int) -> list[Joints]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.insertJoints` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getPolePosition(self, distance: float | None = ...) -> list[Vector]:
        """各要素の :meth:`~mlib.nodes.joint.Joint.getPolePosition` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def addConstraint(self, sources: Node | str | Plug | Component | Components | om2.MObject | om2.MDagPath | om2.MPlug | Iterable, *, type: str = ..., typ: str = ..., maintainOffset: bool = ..., mo: bool = ..., createCache: Sequence[float] = ..., cc: Sequence[float] = ..., decompRotationToChild: bool = ..., dr: bool = ..., deleteCache: bool = ..., dc: bool = ..., edit: bool = ..., e: bool = ..., layer: str = ..., l: str = ..., name: str = ..., n: str = ..., query: bool = ..., q: bool = ..., remove: bool = ..., rm: bool = ..., skipRotate: str | Sequence[str] = ..., sr: str | Sequence[str] = ..., skipTranslate: str | Sequence[str] = ..., st: str | Sequence[str] = ..., targetList: bool = ..., tl: bool = ..., weight: float = ..., w: float = ..., weightAliasList: bool = ..., wal: bool = ..., offset: Sequence[float] = ..., o: Sequence[float] = ..., skip: str | Sequence[str] = ..., sk: str | Sequence[str] = ..., scaleCompensate: bool = ..., sc: bool = ..., aimVector: Sequence[float] = ..., aim: Sequence[float] = ..., upVector: Sequence[float] = ..., u: Sequence[float] = ..., worldUpObject: Node | Plug | Component | str | om2.MObject | om2.MDagPath | om2.MPlug = ..., wuo: Node | Plug | Component | str | om2.MObject | om2.MDagPath | om2.MPlug = ..., worldUpType: str = ..., wut: str = ..., worldUpVector: Sequence[float] = ..., wu: Sequence[float] = ..., **kwargs) -> list[Constraint]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.addConstraint` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def deleteConstraints(self, *, fast: bool = ...) -> list[list[str]]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.deleteConstraints` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mfn(self) -> list[om2.MFnTransform]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.mfn` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def scaleGeometry(self, scale: float | Iterable[float], worldSpace: bool = ..., *, pivot: Iterable[float] = ..., indices: Iterable[int | tuple[int, int]] | None = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.scaleGeometry` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mirrorGeometry(self, axis: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., worldSpace: bool = ..., *, pivot: Iterable[float] = ..., indices: Iterable[int] | None = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.mirrorGeometry` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getPivot(self, worldSpace: bool = ..., *, kind: str = ..., pivotTranslate: bool = ..., ws: bool = ...) -> list[Translate | Vector]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getPivot` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setPivot(self, value: Iterable[float], worldSpace: bool = ..., *, kind: str = ..., pivotTranslate: bool = ..., preserve: bool = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setPivot` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def centerPivot(self, components: str | PointComponents | Iterable[PointComponent] | None = ..., *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.centerPivot` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def zeroTransformPivots(self) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.zeroTransformPivots` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def ungroup(self, *, world: bool = ...) -> list[Nodes[Transform]]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.ungroup` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getChildren(self, *, shapes: bool = ..., intermediates: bool = ..., allDescendents: bool = ..., sortBy: str = ..., leaves: bool = ..., includeSelf: bool = ..., underWorld: bool = ..., type: str | list[str] | tuple[str, ...] | None = ...) -> list[Nodes[DagNode]]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getChildren` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getUnusedIntermediateShapes(self) -> list[Nodes[Shape]]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getUnusedIntermediateShapes` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def deleteUnusedIntermediateShapes(self, *, fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.deleteUnusedIntermediateShapes` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def addShape(self, shape: Shape | str, *, fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.addShape` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def replaceShapes(self, source: Transform | Shape | str, worldSpace: bool = ..., *, keepSource: bool = ..., ws: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.replaceShapes` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getCurveShapesData(self) -> list[dict]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getCurveShapesData` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setCurveShapesData(self, data: dict) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setCurveShapesData` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def exportCurveShapes(self, path: str | os.PathLike) -> list[pathlib.Path]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.exportCurveShapes` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def importCurveShapes(self, path: str | os.PathLike) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.importCurveShapes` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getShape(self, *, index: int = ..., intermediates: bool = ..., all: bool = ...) -> list[Shape | Nodes[Shape] | None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getShape` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getTransform(self) -> list[Transform]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getTransform` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def matchTransform(self, target: Transform | str | om2.MObject | om2.MDagPath, *, position: bool = ..., rotation: bool = ..., scale: bool = ..., pivots: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.matchTransform` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mirrorTransform(self, axis: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., worldSpace: bool = ..., *, pivot: Iterable[float] = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.mirrorTransform` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getShadingEngines(self) -> list[Nodes[ShadingEngine]]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getShadingEngines` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getMatrix(self, worldSpace: bool = ..., *, exclusive: bool = ..., inverse: bool = ..., ws: bool = ...) -> list[Matrix]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getMatrix` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setMatrix(self, matrix: Matrix | Iterable[float], worldSpace: bool = ..., *, get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> list[dict[str, Translate | EulerRotate | Scale | Shear] | None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setMatrix` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getTransformation(self) -> list[Transformation]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getTransformation` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setTransformation(self, value: Transformation, *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setTransformation` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getTranslation(self, worldSpace: bool = ..., *, at: int = ..., ws: bool = ...) -> list[Translate]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getTranslation` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setTranslation(self, value: Iterable[float], worldSpace: bool = ..., *, at: int = ..., relative: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> list[Translate | None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setTranslation` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getRotate(self, worldSpace: bool = ..., *, order: str | int | None = ..., ws: bool = ...) -> list[EulerRotate]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getRotate` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setRotate(self, value: Iterable[float] | EulerRotate | Quaternion, worldSpace: bool = ..., *, relative: bool = ..., get: bool = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> list[EulerRotate | None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setRotate` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getRotateOrder(self) -> list[str]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getRotateOrder` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setRotateOrder(self, order: str | int, *, preserve: bool, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setRotateOrder` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getScale(self, worldSpace: bool = ..., *, ws: bool = ...) -> list[Scale]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getScale` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setScale(self, value: Iterable[float] | float, worldSpace: bool = ..., *, relative: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> list[Scale | None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setScale` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getShear(self, worldSpace: bool = ..., *, ws: bool = ...) -> list[Shear]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getShear` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setShear(self, value: Iterable[float], worldSpace: bool = ..., *, relative: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> list[Shear | None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setShear` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getQuaternion(self, worldSpace: bool = ..., *, rotateAxis: bool = ..., rotate: bool = ..., jointOrient: bool = ..., ws: bool = ...) -> list[Quaternion]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getQuaternion` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setQuaternion(self, value: Quaternion | om2.MQuaternion | Iterable[float], worldSpace: bool = ..., *, rotateAxis: bool = ..., rotate: bool = ..., jointOrient: bool = ..., preserve: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> list[EulerRotate | None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setQuaternion` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def makeIdentity(self, *, apply: bool = ..., a: bool = ..., jointOrient: bool = ..., jo: bool = ..., normal: int = ..., n: int = ..., preserveNormals: bool = ..., pn: bool = ..., rotate: bool = ..., r: bool = ..., scale: bool = ..., s: bool = ..., translate: bool = ..., t: bool = ..., query: bool = ..., q: bool = ..., edit: bool = ..., e: bool = ..., **kwargs: object) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.makeIdentity` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getOffsetParentMatrix(self) -> list[Matrix]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getOffsetParentMatrix` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setOffsetParentMatrix(self, matrix: Matrix | om2.MMatrix | Sequence[float], *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setOffsetParentMatrix` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def freezeToOffsetParent(self) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.freezeToOffsetParent` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def eulerFilter(self, *, indirect: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.eulerFilter` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getClosestAxisToVector(self, direction: Vector | Iterable[float], *, includeNegative: bool = ...) -> list[str]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getClosestAxisToVector` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getLimits(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ...) -> list[dict[str, tuple[float | None, float | None]]]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.getLimits` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setLimits(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., **limits: tuple[float | None, float | None] | None) -> list[None]:
        """各要素の :meth:`~mlib.nodes.transform.Transform.setLimits` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getSetsAndMembers(self, *, renderableOnly: bool = ...) -> list[list[tuple[ObjectSet, list[Components] | None]]]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getSetsAndMembers` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getBindPoses(self, *, asInfluence: bool = ...) -> list[Nodes[DagPose]]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getBindPoses` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mpath(self) -> list[om2.MDagPath]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.mpath` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getRoot(self) -> list[Transform]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getRoot` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getCommonAncestor(self, other: DagNode | str | om2.MObject | om2.MDagPath) -> list[DagNode | None]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getCommonAncestor` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getSiblings(self) -> list[Nodes[DagNode]]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getSiblings` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getOutlinerOrder(self) -> list[int]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getOutlinerOrder` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def reorder(self, *, index: int | None = ..., front: bool = ..., f: bool = ..., back: bool = ..., b: bool = ..., relative: int | None = ..., r: int = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.reorder` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isInUnderworld(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.isInUnderworld` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isInModel(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.isInModel` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getBoundingBox(self, worldSpace: bool = ..., *, includeInvisible: bool = ..., corners: bool = ..., ws: bool = ...) -> list[om2.MBoundingBox | list[Vector]]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getBoundingBox` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isIntermediateObject(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.isIntermediateObject` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getInstances(self, *, includeSelf: bool = ...) -> list[Nodes[DagNode]]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getInstances` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isInstanced(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.isInstanced` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getInstanceIndex(self) -> list[int]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getInstanceIndex` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getParent(self, step: int = ..., *, all: bool = ..., instances: bool = ..., indirect: bool = ...) -> list[Transform | Nodes[Transform] | None]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getParent` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isTemplated(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.isTemplated` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isVisible(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.isVisible` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getObjectGroupComponents(self, groupId: int) -> list[list[Components]]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getObjectGroupComponents` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDrawColor(self, *, kind: Literal["dormant", "active", "hilite", "override"] = ...) -> list[tuple[float, float, float, float] | None]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getDrawColor` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getVisibility(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getVisibility` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDisplayType(self) -> list[str]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.getDisplayType` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setDisplayType(self, displayType: Literal["normal", "template", "reference"], *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.setDisplayType` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setShadingOverride(self, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.setShadingOverride` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def deleteHistory(self, *, keepDeformers: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.dagNode.DagNode.deleteHistory` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def sameNode(self, other: object) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.sameNode` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isValid(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isValid` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isAlive(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isAlive` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mnode(self) -> list[om2.MObject]:
        """各要素の :meth:`~mlib.nodes.node.Node.mnode` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDgTimer(self, metric: int | None = ..., *, kind: Literal["metric", "callbacks", "state"] = ..., timerType: int = ...) -> list[float | list[tuple[str, float]] | int]:
        """各要素の :meth:`~mlib.nodes.node.Node.getDgTimer` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setNodeDgTimingEnabled(self, state: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setNodeDgTimingEnabled` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def resetDgTimer(self) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.resetDgTimer` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getType(self, *, inherited: bool = ...) -> list[str | list[str]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getType` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def hasFn(self, fnType: int) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.hasFn` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getClassification(self) -> list[list[str]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getClassification` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isClassified(self, classification: str) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isClassified` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isType(self, nodeType: str) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isType` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isLocked(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isLocked` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setLocked(self, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setLocked` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isFromReferencedFile(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isFromReferencedFile` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def swapConnections(self, other: Node | str) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.swapConnections` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getContainer(self) -> list[Container | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getContainer` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getReference(self) -> list[Reference | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getReference` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def hasUniqueName(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.hasUniqueName` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getSets(self, *, type: str | None = ...) -> list[Nodes[ObjectSet]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getSets` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isAncestorOf(self, other: Node | str | Plug | Component | Components | om2.MObject | om2.MDagPath | om2.MPlug, *, direct: bool = ...) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isAncestorOf` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getNamespace(self) -> list[Namespace]:
        """各要素の :meth:`~mlib.nodes.node.Node.getNamespace` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setNamespace(self, namespace: str | Namespace, *, fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setNamespace` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def rename(self, name: str, *, ignoreShape: bool = ..., fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.rename` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def duplicate(self, name: str | None = ..., *, suffix: str | None = ..., **kwargs: object) -> list[Node]:
        """各要素の :meth:`~mlib.nodes.node.Node.duplicate` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getConnections(self, *, source: bool = ..., s: bool = ..., destination: bool = ..., d: bool = ..., type: str | None = ..., t: str | None = ..., exactType: bool = ..., et: bool = ..., skipConversionNodes: bool = ..., scn: bool = ..., asPair: bool = ..., asNode: bool = ..., index: int | None = ...) -> list[Plugs | Nodes | list | Plug | Node | tuple | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getConnections` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setKey(self, attributes: str | Iterable[str] | None = ..., *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ..., uiUnits: bool = ..., **kwargs) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setKey` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def removeKey(self, attributes: str | Iterable[str] | None = ..., *, time: float | Sequence[float] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.removeKey` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def moveKey(self, attributes: str | Iterable[str] | None = ..., *, time: float | Sequence[float] | None = ..., timeOffset: float = ..., valueOffset: float = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.moveKey` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setKeyTangent(self, attributes: str | Iterable[str] | None = ..., *, inTangentType: str | None = ..., outTangentType: str | None = ..., time: float | Sequence[float] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setKeyTangent` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getHistory(self, *, type: str | None = ..., future: bool = ...) -> list[Nodes]:
        """各要素の :meth:`~mlib.nodes.node.Node.getHistory` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def findCycles(self) -> list[list[list[Plug]]]:
        """各要素の :meth:`~mlib.nodes.node.Node.findCycles` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setAttrFlags(self, attributes: str | Plug | Iterable[str | Plug], *, locked: bool | None = ..., keyable: bool | None = ..., channelBox: bool | None = ..., children: bool = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setAttrFlags` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getPlugs(self, *, userDefined: bool = ..., children: bool = ..., writable: bool = ..., animatable: bool = ..., **listAttrFlags) -> list[Plugs]:
        """各要素の :meth:`~mlib.nodes.node.Node.getPlugs` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getAttrNames(self, **listAttrFlags) -> list[list[str]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getAttrNames` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getAliases(self) -> list[list[tuple[str, Plug]]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getAliases` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def addAttr(self, longName: str = ..., *, type: str | None = ..., subType: str | None = ..., channelBox: bool = ..., cb: bool = ..., childNames: Sequence[str] | None = ..., childShortNames: Sequence[str] | None = ..., childSuffixes: Sequence[str] | None = ..., proxy: Plug | str | None = ..., pxy: Plug | str | None = ..., getPlug: bool = ..., skipExisting: bool = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ..., attributeType: str = ..., at: str = ..., binaryTag: str = ..., bt: str = ..., cachedInternally: bool = ..., ci: bool = ..., category: str | Sequence[str] = ..., ct: str | Sequence[str] = ..., dataType: str | Sequence[str] = ..., dt: str | Sequence[str] = ..., defaultValue: object = ..., dv: object = ..., disconnectBehaviour: int = ..., dcb: int = ..., edit: bool = ..., e: bool = ..., enforcingUniqueName: bool = ..., eun: bool = ..., enumName: str = ..., en: str = ..., exists: bool = ..., ex: bool = ..., fromPlugin: bool = ..., fp: bool = ..., hasMaxValue: bool = ..., hxv: bool = ..., hasMinValue: bool = ..., hnv: bool = ..., hasSoftMaxValue: bool = ..., hsx: bool = ..., hasSoftMinValue: bool = ..., hsn: bool = ..., hidden: bool = ..., h: bool = ..., indexMatters: bool = ..., im: bool = ..., internalSet: bool = ..., keyable: bool = ..., k: bool = ..., maxValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., max: float | om2.MAngle | om2.MDistance | om2.MTime = ..., minValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., min: float | om2.MAngle | om2.MDistance | om2.MTime = ..., multi: bool = ..., m: bool = ..., niceName: str = ..., nn: str = ..., numberOfChildren: int = ..., nc: int = ..., parent: str = ..., p: str = ..., query: bool = ..., q: bool = ..., readable: bool = ..., r: bool = ..., shortName: str = ..., sn: str = ..., softMaxValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., smx: float | om2.MAngle | om2.MDistance | om2.MTime = ..., softMinValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., smn: float | om2.MAngle | om2.MDistance | om2.MTime = ..., storable: bool = ..., s: bool = ..., usedAsColor: bool = ..., uac: bool = ..., usedAsFilename: bool = ..., uaf: bool = ..., usedAsProxy: bool = ..., uap: bool = ..., worldSpace: bool = ..., ws: bool = ..., writable: bool = ..., w: bool = ..., fast: bool = ..., ln: str = ..., **kwargs) -> list[Plug | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.addAttr` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def moveAttrOrder(self, name: str, offset: int) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.moveAttrOrder` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getPlug(self, name: str) -> list[Plug]:
        """各要素の :meth:`~mlib.nodes.node.Node.getPlug` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def hasAttr(self, name: str) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.hasAttr` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getExternalContent(self) -> list[list[dict[str, str | list[str]]]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getExternalContent` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getUuid(self) -> list[str | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getUuid` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getName(self, *, full: bool = ..., short: bool = ..., removeNamespace: bool = ...) -> list[str]:
        """各要素の :meth:`~mlib.nodes.node.Node.getName` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def asString(self) -> list[str]:
        """各要素の :meth:`~mlib.core.object.Object.asString` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
