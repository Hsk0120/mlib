# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Transformノードを、マトリクスを使って操作する。"""

import math
import numbers
import os
from contextlib import nullcontext
from typing import Any, Dict
import maya.api.OpenMaya as om2
import maya.cmds as cmds
import maya.mel as mel
from maya.api.OpenMaya import MSpace
from ..components.pointComponent import PointComponent, _write_points
from ..core import geometryEdit
from ..core.attributeType import value_reader
from ..core.fastWrite import require_writable, writable_compound
from ..core.nodeEdit import require_editable
from ..decorator import _edit_context, _merge_flags, _pick_alias, _require_bool, _transform_argument_hints, nativeUnits, undoChunk, undoTransaction
from ..maths import EulerRotate, Matrix, Quaternion, Scale, Shear, Transformation, Translate, Vector
from ..maths.eulerRotate import orderIndex
from ..plugs.plug import Plug
from ..util import _UNSET, _angle_unit, _color_value, _finite, _finite_vector, _from_radians, _require_number, _to_radians, _world_space, mirrorArguments
from .dagNode import DagNode, _require_index
from .node import Node, Nodes
from typing import Iterable, Literal, Sequence
from mlib.components.component import Component
from mlib.components.component import Components
from mlib.components.pointComponent import PointComponents
from mlib.nodes.constraint import Constraint
from mlib.nodes.shadingEngine import ShadingEngine
from mlib.nodes.shape import Shape
from typing import overload
import pathlib

_TRANSFORM_SOURCE_CONSTRAINTS: frozenset
_LIMIT_FLAGS: dict
_LIMIT_TYPES: dict
_ROTATE_ORDER_NAMES: tuple
_transform_attributes: dict
_NEAR_ZERO_AXIS: float
_SAME_ROTATION_TOLERANCE: float
_CURVE_SHAPES_FORMAT: str
_CURVE_SHAPES_VERSION: int
_CURVE_FORM_NAMES: dict
_CURVE_FORM_NUMBERS: dict

def _transform_attribute(name: str) -> om2.MObject:
    """transformノード型のアトリビュートのMObjectを取得する。

    最初の1回だけMayaに問い合わせ、その後は保持した値を返す。
    jointなど、transformの派生型も同じアトリビュートのMObjectを共有する。そのため、
    ``om2.MPlug(node, attribute)`` で、名前で探さずにMPlugを作れる。

    Args:
        name (str): アトリビュートのロング名(``matrix``・``worldMatrix`` など)。

    Returns:
        om2.MObject: transformノード型のアトリビュート。
    """
    ...

def _match_scale_signs(quaternion: om2.MQuaternion, scale: Iterable[float], shear: Iterable[float], scale_references: Iterable[Iterable[float]]) -> tuple:
    """分解したスケールの符号の組み合わせを、基準のスケールの符号に揃える。

    2つの軸のスケールの符号を同時に反転し、残りの軸のまわりに180度回せば、マトリクスは変わらない
    (Dを2つの軸が-1の対角マトリクスとすると、S·Sh·R = (S·D)·(D·Sh·D)·(D·R))。
    ただし、行列式(determinant)の符号は変えられない。そのため、scale_referencesを先頭から順に調べ、
    反転が必要な軸が0個か2個(行列式の符号と合う)の最初の基準に揃える。
    どの基準とも合わない(違う軸が奇数個の)場合は、入力(om2の決まり)のまま返す。

    Args:
        quaternion (om2.MQuaternion): 分解した回転。
        scale (Iterable[float]): 分解したスケール。
        shear (Iterable[float]): 分解したシアー(XY、XZ、YZ)。
        scale_references (Iterable[Iterable[float]]): 符号を合わせる基準のスケールの候補。
            優先する順に並べる(setScaleで指定された値、今のscaleチャンネルの値など)。

    Returns:
        tuple: (quaternion, scale, shear)。scaleとshearは3つの要素のtuple。
    """
    ...

def _rotation_quaternion(transformation: om2.MTransformationMatrix, matrix: om2.MMatrix) -> om2.MQuaternion:
    """マトリクスの回転の部分を、誤差の少ないクォータニオンで求める。

    ``MTransformationMatrix.rotation(asQuaternion=True)`` は、中間の軸が±90度に近い(ジンバルの近くの)回転で
    1e-6ほどの誤差を持つ。分解したスケールとシアーを取り除いた回転のマトリクスから、``MQuaternion.setValue`` で求め直す。

    Args:
        transformation (om2.MTransformationMatrix): matrixを分解したもの。スケールとシアーを使う。
        matrix (om2.MMatrix): 分解する元のマトリクス。

    Returns:
        om2.MQuaternion: 回転の部分。
    """
    ...

def _closest_euler(quaternion: om2.MQuaternion, reference: om2.MEulerRotation) -> om2.MEulerRotation:
    """回転をreferenceの回転順序で表し、referenceにいちばん近い同じ回転の解を返す。

    Args:
        quaternion (om2.MQuaternion): 変換する回転。
        reference (om2.MEulerRotation): 基準の回転。回転順序と、解を選ぶのに使う。

    Returns:
        om2.MEulerRotation: referenceと同じ回転順序で、referenceにいちばん近い解。
            ``MEulerRotation.closestSolution`` で求め、360度の周期と、中間の軸を反転した別の解も考えに入れる。
            referenceそのものが同じ回転(クォータニオンの成分の差が1e-10以下)なら、referenceの値をそのまま返す
            (ジンバルの近くでは、クォータニオンからの分解の誤差で、referenceから離れた別の解を選ぶことがあるため)。
    """
    ...

def _unwritable_channel_message(plug: Plug) -> str | None:
    """チャンネルへの書き込みが失敗したときに、原因になった子を示すメッセージを作る。

    子がロックされている・入力が接続されているチャンネルへの書き込みの失敗に使う。

    Args:
        plug (Plug): 書き込みに失敗した、translate・rotateなどのコンパウンドアトリビュート。

    Returns:
        str | None: 例外のメッセージ。書き込みを妨げている子(または自身)が見つからなければNone。
    """
    ...

def _curve_number(value: object, label: str) -> float:
    """カーブ形状のデータの数値を確かめる。

    Args:
        value (object): 確かめる値。
        label (str): 例外のメッセージに使う名前。

    Returns:
        float: 有限な数値。

    Raises:
        ValueError: boolか数値でない場合、またはNaN・無限大の場合。
    """
    ...

def _curve_color(value: object, label: str) -> int | tuple[float, float, float] | None:
    """カーブ形状のデータの表示色を確かめる。

    Args:
        value (object): カラー番号、(r, g, b)、またはNone。
        label (str): 例外のメッセージに使う名前。

    Returns:
        int | tuple[float, float, float] | None: :meth:`DagNode.setColor` へ渡せる値。

    Raises:
        ValueError: 表示色として正しくない場合。
    """
    ...

def _checked_curve_shapes(data: dict) -> tuple[object, list[dict]]:
    """カーブ形状のデータを確かめ、適用に使う形に揃える。シーンは変えない。

    Args:
        data (dict): :meth:`Transform.getCurveShapesData` の形の辞書。

    Returns:
        tuple[object, list[dict]]: Transformの表示色と、確かめたShapeごとの辞書のリスト。

    Raises:
        TypeError: dataが辞書でない場合。
        ValueError: キーが無い場合、または値が正しくない場合。
    """
    ...

def _rotation_components(rotate_axis: bool, rotate: bool, joint_orient: bool) -> tuple[bool, bool, bool]:
    """getQuaternion・setQuaternionの回転の成分の指定を確かめる。

    Args:
        rotate_axis (bool): rotate_axisを含めるか。
        rotate (bool): rotateを含めるか。
        joint_orient (bool): joint_orientを含めるか。

    Returns:
        tuple[bool, bool, bool]: (rotate_axis, rotate, joint_orient)。

    Raises:
        TypeError: どれかがboolでない場合。
    """
    ...

def _quaternion_value(value: om2.MQuaternion | Iterable[float]) -> om2.MQuaternion:
    """クォータニオンの入力を確かめて、``om2.MQuaternion`` へ変える。

    Args:
        value (om2.MQuaternion | Iterable[float]): クォータニオン、またはXYZWの4つの数値。

    Returns:
        om2.MQuaternion: 新しい値。

    Raises:
        TypeError: クォータニオンでも数値の並びでもない場合。
        ValueError: 成分の数が4でない場合、または有限でない場合。
    """
    ...

def _euler_values(rotation):
    """MEulerRotationの3成分(rad)をtupleにする。"""
    ...

def _point_values(point):
    """MPointのXYZをtupleにする。"""
    ...
_CHANNEL_KINDS: dict
_TRANSFORM_READERS: dict

def _vector_of_three(value: Iterable[float]) -> tuple:
    """値が3つの成分の並びであることだけを確かめて、tupleにする。有限かどうかは調べない。

    Args:
        value (Iterable[float]): 確かめる値。

    Returns:
        tuple: 3つの成分。

    Raises:
        TypeError: 並びでない場合。
        ValueError: 成分の数が3でない場合。
    """
    ...

def _require_path(path: object) -> None:
    """ファイルのパスの引数が、文字列かos.PathLikeかを確かめる。

    Args:
        path (object): 確かめる値。

    Returns:
        None: 値を返さない。

    Raises:
        TypeError: 文字列でもos.PathLikeでもない場合。
    """
    ...

def _finite_matrix(matrix: object) -> Matrix:
    """マトリクスの引数を確かめて、Matrixにする。

    マトリクスを分解・変換する計算の入力なので、有限かどうかはcheckに関係なく確かめる。

    Args:
        matrix (object): Matrix・om2.MMatrix・16個の数値の並び。

    Returns:
        Matrix: 確かめた値。Matrixを渡したときはそのもの。

    Raises:
        TypeError: マトリクスでも数値の並びでもない場合(Noneを含む)。
        ValueError: 16個の値でない場合、または有限でない値がある場合。
    """
    ...

def _require_at(at: object) -> None:
    """getTranslation・setTranslationのatが、int(boolを除く)かを確かめる。

    Args:
        at (object): 確かめる値。

    Returns:
        None: 値を返さない。

    Raises:
        TypeError: intでない場合(有限でない数・小数を含む)。
    """
    ...


class Transform(DagNode):
    """Transformノードを扱うクラス。移動・回転・スケールなどの値を調べたり設定したりする。

    このクラスのオブジェクトは、ノードとそのDAGパスを持つ。

    - マトリクス・移動/回転/スケール(TRS)・ピボットを扱う。Shapeの頂点やCVの編集とは別のものとして扱う。
    - 距離はcm、角度はradを基本にする。MayaのUIの単位には左右されない。
    - ローカル側の基準が何かは、メソッドごとに違う。
    - 通常の変更はmaya.cmdsで行い、Undoに記録する。fastがあるメソッドでは、OpenMayaで直接書き換える。
    - safeを持つ設定のメソッドは、書き込めない成分をそのまま残す。ただし、目標の値と一致することや、
      全体を元に戻すことは保証しない。

    Examples:
        >>> import mlib
        >>> node = mlib.getNode("pCube1")
        >>> node.setTranslation((0.0, 5.0, 0.0), worldSpace=True)
        >>> rotate = node.getRotate(worldSpace=False)
        >>> node.addConstraint(mlib.getNode("locator1"), type="parent", maintainOffset=True)
    """
    def addConstraint(self, sources: Node | str | Plug | Component | Components | om2.MObject | om2.MDagPath | om2.MPlug | Iterable, *, type: str = ..., typ: str = ..., maintainOffset: bool = ..., mo: bool = ..., createCache: Sequence[float] = ..., cc: Sequence[float] = ..., decompRotationToChild: bool = ..., dr: bool = ..., deleteCache: bool = ..., dc: bool = ..., edit: bool = ..., e: bool = ..., layer: str = ..., l: str = ..., name: str = ..., n: str = ..., query: bool = ..., q: bool = ..., remove: bool = ..., rm: bool = ..., skipRotate: str | Sequence[str] = ..., sr: str | Sequence[str] = ..., skipTranslate: str | Sequence[str] = ..., st: str | Sequence[str] = ..., targetList: bool = ..., tl: bool = ..., weight: float = ..., w: float = ..., weightAliasList: bool = ..., wal: bool = ..., offset: Sequence[float] = ..., o: Sequence[float] = ..., skip: str | Sequence[str] = ..., sk: str | Sequence[str] = ..., scaleCompensate: bool = ..., sc: bool = ..., aimVector: Sequence[float] = ..., aim: Sequence[float] = ..., upVector: Sequence[float] = ..., u: Sequence[float] = ..., worldUpObject: Node | Plug | Component | str | om2.MObject | om2.MDagPath | om2.MPlug = ..., wuo: Node | Plug | Component | str | om2.MObject | om2.MDagPath | om2.MPlug = ..., worldUpType: str = ..., wut: str = ..., worldUpVector: Sequence[float] = ..., wu: Sequence[float] = ..., **kwargs) -> Constraint:
        """指定したターゲットで自身を動かすコンストレイントを作る。

        選択されているものから対象を補うことはしない。通常のcmdsでの更新を、Undoが有効なら1回にまとめる。
        途中で失敗しても、それまでの変更は戻さない。

        Args:
            sources (Node | str | Plug | Component | Components | om2.MObject | om2.MDagPath | om2.MPlug | Iterable):
                ターゲット。1つか、その並びで指定する。Plug・MPlugはそれを持つノード、Component・Componentsは
                それを持つShapeとして扱う。アトリビュートやコンポーネントの名前の文字列も同じ。
                parent・point・orient・scale・aim・poleVectorでは、Transform(Joint・IkHandleを含む)になる入力だけを受け付ける。
            type (str): コンストレイントの種類。parent、point、orient、scale、aim、poleVector、
                geometry、normal、tangent、pointOnPolyのどれか。末尾にConstraintを付けた名前も指定できる。既定はparent。
            typ (str): typeの別名。同時指定は不可。
            maintainOffset (bool): MayaのmaintainOffset。parent・point・orient・scale・aimのときだけ渡す。既定はFalse。
            mo (bool): maintainOffsetの別名。同時指定は不可。
            createCache (Sequence[float]): MayaのcreateCacheフラグ。開始・終了時刻の2値をUI時間単位で指定する。
            cc (Sequence[float]): createCacheの別名。同時指定は不可。
            decompRotationToChild (bool): MayaのdecompRotationToChildフラグ。既定はMayaに任せる。
            dr (bool): decompRotationToChildの別名。同時指定は不可。
            deleteCache (bool): MayaのdeleteCacheフラグ。既定はMayaに任せる。
            dc (bool): deleteCacheの別名。同時指定は不可。
            edit (bool): Trueなら作成専用のこのメソッドでは拒否する。
            e (bool): editの別名。同時指定は不可。
            layer (str): Mayaのlayerフラグ。既定はMayaに任せる。
            l (str): layerの別名。同時指定は不可。
            name (str): Mayaのnameフラグ。既定はMayaに任せる。
            n (str): nameの別名。同時指定は不可。
            query (bool): Trueなら作成専用のこのメソッドでは拒否する。
            q (bool): queryの別名。同時指定は不可。
            remove (bool): Mayaのremoveフラグ。既定はMayaに任せる。
            rm (bool): removeの別名。同時指定は不可。
            skipRotate (str | Sequence[str]): MayaのskipRotateフラグ。既定はMayaに任せる。
            sr (str | Sequence[str]): skipRotateの別名。同時指定は不可。
            skipTranslate (str | Sequence[str]): MayaのskipTranslateフラグ。既定はMayaに任せる。
            st (str | Sequence[str]): skipTranslateの別名。同時指定は不可。
            targetList (bool): MayaのtargetListフラグ。既定はMayaに任せる。
            tl (bool): targetListの別名。同時指定は不可。
            weight (float): Mayaのweightフラグ。既定はMayaに任せる。
            w (float): weightの別名。同時指定は不可。
            weightAliasList (bool): MayaのweightAliasListフラグ。既定はMayaに任せる。
            wal (bool): weightAliasListの別名。同時指定は不可。
            offset (Sequence[float]): Mayaのoffsetフラグ。(x, y, z)の3値を指定する。
            o (Sequence[float]): offsetの別名。同時指定は不可。
            skip (str | Sequence[str]): Mayaのskipフラグ。既定はMayaに任せる。
            sk (str | Sequence[str]): skipの別名。同時指定は不可。
            scaleCompensate (bool): MayaのscaleCompensateフラグ。既定はMayaに任せる。
            sc (bool): scaleCompensateの別名。同時指定は不可。
            aimVector (Sequence[float]): MayaのaimVectorフラグ。(x, y, z)の3値を指定する。
            aim (Sequence[float]): aimVectorの別名。同時指定は不可。
            upVector (Sequence[float]): MayaのupVectorフラグ。(x, y, z)の3値を指定する。
            u (Sequence[float]): upVectorの別名。同時指定は不可。
            worldUpObject (Node | Plug | Component | str | om2.MObject | om2.MDagPath | om2.MPlug): ワールドアップの基準にするノード。
                Plug・Componentは、それを持つノードとして扱う。Componentsは指定できない。
            wuo (Node | Plug | Component | str | om2.MObject | om2.MDagPath | om2.MPlug): worldUpObjectの別名。同時指定は不可。
            worldUpType (str): MayaのworldUpTypeフラグ。既定はMayaに任せる。
            wut (str): worldUpTypeの別名。同時指定は不可。
            worldUpVector (Sequence[float]): MayaのworldUpVectorフラグ。(x, y, z)の3値を指定する。
            wu (Sequence[float]): worldUpVectorの別名。同時指定は不可。
            **kwargs: 選んだMayaのコンストレイントのコマンドへそのまま渡す、ほかの作成フラグ。

        Returns:
            Constraint: 種類に合ったクラスのオブジェクト。同じ種類のコンストレイントがすでにあれば、
                Mayaの規則でそこへターゲットが追加されることがある。

        Raises:
            TypeError: 種類の名前・ターゲットの型・ロング名と短縮名のフラグの指定が正しくない場合、
                または上に書いた6種類で、ターゲットがTransformでない場合。
            ValueError: 対応していない種類の場合、ターゲットが空の場合、query・editにTrueを指定した場合、
                またはworldUpObjectが無効な場合。
            RuntimeError: ノードが無効な場合、ターゲットの名前からノードを特定できない場合(存在しない場合や、
                複数のノードに一致する場合)、またはMayaが作成を拒否した場合。
            DeletedAttributeError: 削除されたアトリビュートのPlug・MPlugの場合。ValueErrorの派生クラス。

        Note:
            PoleVectorにはRP IKハンドル、Geometry・Normal・PointOnPolyには対応する形状、TangentにはNURBSカーブが必要。
        """
        ...
    def deleteConstraints(self, *, fast: bool = ...) -> list[str]:
        """自身に働いているコンストレイントと、その入力側のpairBlendを削除する。

        - 上流へたどるのは、pairBlend・unitConversionだけ。unitConversionは削除せずに残す。
        - ターゲットのTransformとanimCurveは削除しない。姿勢を保つこと・ベイク・入力のつなぎ直しはしない。
        - 削除しないものへも出力を共有していないか、削除するものがリファレンス・ロックされていないかを、先に確かめる。

        Args:
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。Trueなら入力を外してからOpenMayaで削除する。
                Falseならcmds.deleteで削除し、Undoが有効なら1回にまとめる。設定は変えない。
                後で失敗しても、接続を外したことや削除したことは自動では戻さない。

        Returns:
            list[str]: 削除したノードの、削除前の完全な名前を並べ替えたリスト。対象が無ければ空リスト。

        Raises:
            TypeError: fastがboolでない場合。
            RuntimeError: 無効なオブジェクトの場合、出力を共有している場合、削除するものがリファレンス・ロックされている場合、
                またはMayaの処理が失敗した場合。
        """
        ...
    def mfn(self) -> om2.MFnTransform:
        """このTransformのfunction setを取得する。

        Transformに使えるもののうち、最も具体的な ``om2.MFnTransform`` を返す。呼び出すたびに、
        このオブジェクトが持つDAGパスから新しく作る。Jointなどの派生型も、このfunction setを使う。

        Returns:
            om2.MFnTransform: このTransformのfunction set。

        Raises:
            RuntimeError: 保持していたDAGパスが無効な場合。
        """
        ...
    def scaleGeometry(self, scale: float | Iterable[float], worldSpace: bool = ..., *, pivot: Iterable[float] = ..., indices: Iterable[int | tuple[int, int]] | None = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> None:
        """直下のShape(中間オブジェクトを除く)の頂点やCVを、拡大・縮小する。

        Transformのマトリクスは変えない。Shapeごとに確かめて書き換えるため、後のShapeで拒否されても、
        先に変えたShapeはそのまま残る。形状を共有しているインスタンスでは、すべてのインスタンスに影響する。

        Args:
            scale (float | Iterable[float]): 倍率。1つの数ならXYZに同じ倍率、3つならXYZごとの倍率。
            worldSpace (bool): Trueならワールド空間、Falseなら各Shapeのオブジェクト空間で拡大・縮小する。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            pivot (Iterable[float]): 拡大・縮小の中心。worldSpaceで選んだ空間での位置で、単位はcm。既定は原点。
            indices (Iterable[int | tuple[int, int]] | None): 対象の頂点またはCVの番号。どのShapeにも同じ番号を使う。
                Noneならすべてが対象。サーフェスでは(U, V)の組で指定する。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。Trueで使えるのは、ヒストリの無いメッシュとカーブだけ。
                Falseなら通常の方法で書き込み、Undoが有効なら1回にまとめる。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: worldSpace・fast・checkや番号の型が正しくない場合、またはworldSpaceとwsを同時に指定した場合。
            ValueError: 倍率・中心の指定が正しくない場合、メッシュ・NURBS以外のShapeがある場合、
                またはworldSpace=Trueでワールドへの変換がほぼ特異な場合。
            IndexError: 番号が範囲外の場合。
            RuntimeError: 自身が無効な場合、fastでないメッシュ・カーブで対象の点がロックされている場合、
                check=Trueで点へ書き込めない場合、またはMayaが変更を拒否した場合。
            NotImplementedError: fastで、NURBSサーフェスや入力のヒストリがあるShapeがある場合。
        """
        ...
    def mirrorGeometry(self, axis: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., worldSpace: bool = ..., *, pivot: Iterable[float] = ..., indices: Iterable[int] | None = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> None:
        """直下のShape(MeshとNurbsCurve。中間オブジェクトを除く)の頂点やCVを、中心pivotに対して反転する。

        処理は各Shapeの ``Mesh.mirror()``・``NurbsCurve.mirror()`` と同じ。
        すべてのShapeについて、入力・番号の範囲・fastで書き換えられる条件を先に確かめてから、
        1回のUndoにまとめて行う(fastではUndoに記録しない)。

        Transformのマトリクスとトポロジーは変えない。マイナスのスケールで反転するのとは違う
        (位置と向きを反転するには :meth:`mirrorTransform` を使う)。
        形状を共有しているインスタンスでは、すべてのインスタンスに影響する。

        Args:
            axis (Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int): 反転の指定。
                反転する軸 ``"x"``・``"y"``・``"z"``、ミラー面 ``"YZ"``・``"XZ"``・``"XY"``、
                または0・1・2で指定する。xはYZ、yはXZ、zはXYと同じ。文字の順番と大文字・小文字は問わない。既定は ``"x"``。
            worldSpace (bool): Trueならワールド空間、Falseなら各Shapeのオブジェクト空間で反転する。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            pivot (Iterable[float]): 反転の中心のXYZ(cm)。worldSpaceで選んだ空間での位置。
                既定は原点で、Transformのピボットは使わない。
            indices (Iterable[int] | None): 対象の頂点またはCVの番号。どのShapeにも同じ番号を使う。
                Noneならすべてが対象。空なら何も変えない。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。Shapeが無ければ何もしない。

        Raises:
            TypeError: worldSpace・fast・checkがboolでない場合、axisが文字列でもintでもない場合、番号の型が正しくない場合、
                またはworldSpaceとwsを同時に指定した場合。
            ValueError: axis・pivotが正しくない場合、Mesh・NurbsCurve以外のShapeがある場合、またはworldSpace=Trueで
                変換のマトリクスがほぼ特異な場合。
            IndexError: 番号がどれかのShapeの範囲外の場合。
            RuntimeError: Transformが無効な場合、Shapeがロックされているかリファレンスの場合、
                書き込む点のアトリビュート(pnts・controlPoints)がロックされている場合、またはMayaが書き込みを拒否した場合。
                Mayaはこれらのロックを見ずに書くため、ロックとリファレンスはcheckに関係なく書く前に確かめる。
            NotImplementedError: fast=Trueで、入力のヒストリがあるShapeがある場合。
        """
        ...
    @overload
    def getPivot(self, worldSpace: bool = ..., *, kind: str = ..., pivotTranslate: Literal[True], ws: bool = ...) -> Vector: ...
    @overload
    def getPivot(self, worldSpace: bool = ..., *, kind: str = ..., pivotTranslate: Literal[False] = ..., ws: bool = ...) -> Translate: ...
    @overload
    def getPivot(self, worldSpace: bool = ..., *, kind: str = ..., pivotTranslate: bool = ..., ws: bool = ...) -> Translate | Vector:
        """回転ピボットかスケールピボットの位置を、cmで取得する。

        ``pivotTranslate=True`` なら、ピボットの位置ではなく、ピボットを動かしたときの姿勢の補正値
        (rotatePivotTranslate・scalePivotTranslate)を取得する。ワールド空間では選んだチャンネルだけを換算し、
        ほかのピボットの補正は合算しない。JointではsegmentScaleCompensateが有効なときinverseScaleも反映する。

        Args:
            worldSpace (bool): Trueならワールド空間。Falseなら、xformのobjectSpaceに当たる
                MSpace.kPreTransform(pivotTranslate=Trueではローカル空間)。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            kind (str): どのピボットか。rotateは回転ピボット、scaleはスケールピボット。既定は ``"rotate"``。
            pivotTranslate (bool): Trueなら、ピボットの補正値を取得する。既定はFalse。

        Returns:
            Translate | Vector: 位置の新しい値。ノードとは切り離されている。UIの距離の単位に関係なくcm。
                pivotTranslate=Trueなら、cm単位の補正のベクトル(Vector)。

        Raises:
            TypeError: worldSpace・pivotTranslateがboolでない場合、またはworldSpaceとwsを同時に指定した場合。
            ValueError: kindがrotateでもscaleでもない場合、またはpivotTranslate=Trueで補正に使うJointのinverseScaleに0がある場合。
            RuntimeError: ノードが無効な場合。
        """
        ...
    def setPivot(self, value: Iterable[float], worldSpace: bool = ..., *, kind: str = ..., pivotTranslate: bool = ..., preserve: bool = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> None:
        """ピボットを動かす。

        既定ではノードの姿勢を保つ。
        ``pivotTranslate=True`` なら、ピボットの位置ではなく、姿勢の補正値(rotatePivotTranslate・scalePivotTranslate)だけを
        書き換える。ピボットの位置・translate・rotate・scaleは変えないので、ノードの姿勢が変わることがある。
        ワールド空間でも、ほかのピボットの補正を含まない独立したベクトルを指定する。
        ピボット(rotatePivot等)と補正値(rotatePivotTranslate等)の成分のロック・入力の接続は、checkに関係なく
        書き込む前に確かめる(Mayaは例外にせず、黙って何も書かないため)。

        Args:
            value (Iterable[float]): 新しいピボットの位置。XYZの3つの値で、UIの距離の単位に関係なくcm。
                pivotTranslate=Trueなら、cm単位のXYZの補正のベクトル。
            worldSpace (bool): Trueならワールド空間。Falseなら、xformのobjectSpaceに当たる
                MSpace.kPreTransform(pivotTranslate=Trueではローカル空間)。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            kind (str): どのピボットか。rotate・scale・bothのどれか。bothなら両方を同じ位置にする。
                pivotTranslate=Trueではrotateかscale。既定は ``"rotate"``。
            pivotTranslate (bool): Trueなら、ピボットの補正値を書き換える。既定はFalse。preserve・fastとは同時に指定できない。
            preserve (bool): Trueなら、ピボットの補正値を調整してマトリクスを保つ。既定はTrue。
                Falseなら補正しないので、姿勢が変わることがある。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: preserve・pivotTranslate・fast・checkがboolでない場合、対象がJointの場合、worldSpaceとwsを同時に指定した場合、
                pivotTranslate=Trueとpreserve・fastを同時に指定した場合、
                またはvalueが数値の並びでない(成分に数値以外がある)場合。
            ValueError: kindが正しくない場合、座標の数や値(有限か)が正しくない場合、
                またはpivotTranslate=Trueで、空間の変換が特異な場合・JointのinverseScaleに0がある場合。
            RuntimeError: ノードが無効な場合、変えるピボットや補正値(preserve=Trueのとき)の成分が
                ロックされている・入力が接続されている場合、またはMayaが設定を拒否した場合。
                ロックは通常でもfastでも書き換える前に確かめ、そのときは何も変えない。

        Note:
            Jointはピボットを単独で動かせないため、書き換える前に拒否する(pivotTranslate=Trueは補正値だけなのでJointでも書ける)。
        """
        ...
    def centerPivot(self, components: str | PointComponents | Iterable[PointComponent] | None = ..., *, fast: bool = ..., check: bool = ...) -> None:
        """回転ピボットとスケールピボットを、バウンディングボックスの中心へ動かす。

        通常はxform(centerPivots=True)で動かす。fastでは、APIで求めた中心をsetPivotへ渡す。
        preserve=Trueで、ピボットの補正値を調整する。

        ``components`` を渡すと、その頂点・CVのワールドのバウンディングボックスの中心へ両方のピボットを動かす
        (setPivot(preserve=True)を1回呼ぶ)。今の選択は使わず、変えない。

        Args:
            components (str | PointComponents | Iterable[PointComponent] | None): 中心を求める頂点・CV、またはその範囲。
                直下のShapeのものを指定する。既定のNoneなら、ノードのバウンディングボックスの中心を使う。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: fast・checkがboolでない場合、fastで対象がJointの場合、componentsに点以外の対象がある場合、
                またはcomponentsを渡して対象がJointの場合。
            ValueError: componentsが空の場合、または別のTransformの下のコンポーネントの場合。
            RuntimeError: 無効なオブジェクトの場合、ピボットや補正値の成分がロックされている・入力が接続されている場合
                (通常でもfastでも書き換える前に確かめる)、またはMayaが書き換えを拒否した場合。
        """
        ...
    def zeroTransformPivots(self) -> None:
        """回転ピボット・スケールピボットとその補正値を0にし、姿勢が変わらないようにtranslateを書き換える。

        ``cmds.xform(zeroTransformPivots=True)`` と同じ。
        ``setPivot((0, 0, 0), kind="both")`` は、補正値(rotatePivotTranslateなど)で姿勢を保つ。
        それに対して、こちらは補正値も0にし、そのずれをtranslateへ移す。
        書き換えるアトリビュートのロックと入力の接続は、書き換える前に確かめる
        (xformはそれらを黙って飛ばし、姿勢が変わってしまうため)。
        Undoが有効なら、1回のUndoで戻せる。fast引数は持たない。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: ノードが無効な場合、またはtranslate・ピボット・補正値の成分がロックされている・入力が接続されている場合。
        """
        ...
    def ungroup(self, *, world: bool = ...) -> Nodes[Transform]:
        """子を親(またはワールド)の下へ移して、グループを解く。

        ``cmds.ungroup`` に当たる。子はワールドでの姿勢を保ったまま移す。
        自身がShapeを持っていなければ、自身を削除する。Shapeを持っていれば、子だけを移して自身は残す(Mayaと同じ)。
        Undoが有効なら、1回のUndoで戻せる。

        Args:
            world (bool): Trueなら子をワールドの直下へ移す。既定はFalseで、自身の親の下へ移す。

        Returns:
            Nodes[Transform]: 移した子。元の子の順に並ぶ。子が無ければ空の集まり。

        Raises:
            TypeError: worldがboolでない場合。
            RuntimeError: ノードが無効な場合、またはMayaが処理を拒否した場合(ロックされたノードなど)。

        Examples:
            >>> group = mlib.createGroup()
            >>> child = mlib.createNode("transform", parent=group)
            >>> children = group.ungroup()
        """
        ...
    def getChildren(self, *, shapes: bool = ..., intermediates: bool = ..., allDescendents: bool = ..., sortBy: str = ..., leaves: bool = ..., includeSelf: bool = ..., underWorld: bool = ..., type: str | list[str] | tuple[str, ...] | None = ...) -> Nodes[DagNode]:
        """条件に合う子、または子孫を取得する。

        Args:
            shapes (bool): TrueならShapeも含める。既定はFalse(Transformだけ)。
            intermediates (bool): Trueなら中間オブジェクトも含める。既定はFalse。
            allDescendents (bool): Trueなら子孫すべてを取得する。既定は直接の子だけ。
            sortBy (str): 並べる順。depthFirstかbreadthFirst。既定は ``"depthFirst"``。
            leaves (bool): Trueなら、子にTransformを持たないTransform(末端)だけを、下の階層までたどって取得する。既定はFalse。
            includeSelf (bool): Trueなら自身も対象にする。自身が末端のときに自身も取得したいときはTrueにする。既定はFalse。
            underWorld (bool): Trueなら、Shapeの下のアンダーワールドも調べる。既定はFalse。
            type (str | list[str] | tuple[str, ...] | None): 結果をMayaのノード型で絞る。派生した型も含む(例: ``type="joint"``)。
                規則は :meth:`~mlib.nodes.dagNode.DagNode.getChildren` と同じ。既定はNone。

        Returns:
            Nodes[DagNode]: たどった順(sortByの順。兄弟どうしはDAGの子の順)に並んだノード。
                当てはまるものが無い場合と、ノードそのものが無効な場合は空の集まり。

        Raises:
            TypeError: shapes・intermediates・allDescendents・leaves・includeSelf・underWorldがboolでない場合、
                またはtypeが文字列・文字列のlistかtuple・Noneのどれでもない場合。
            ValueError: sortByが不正な場合、leavesとshapesを同時に指定した場合、
                またはtypeに空文字列を指定した場合。
            RuntimeError: ノードは有効だが、保持するDAGパスが無効な場合。
        """
        ...
    def getUnusedIntermediateShapes(self) -> Nodes[Shape]:
        """直下にある、使われていない中間オブジェクトのShapeのうち、削除できるものを取得する。

        出力の接続が無い中間オブジェクトのShapeが対象になる。shadingEngineへの通常のメンバーとしての接続は、
        出力の接続として数えない。入力のヒストリだけが残っているShapeも対象になる。

        次のShapeは除く。

        - リファレンスのもの・ノードがロックされているもの
        - インスタンスになっているもの・子のDAGノードを持つもの

        子のTransformより下は調べない。シーンは変えない。

        Returns:
            Nodes[Shape]: 削除の候補。DAGの子の順に並ぶ。無ければ空の集まり。

        Raises:
            RuntimeError: Transformが無効な場合、またはMayaからの取得が失敗した場合。
        """
        ...
    def deleteUnusedIntermediateShapes(self, *, fast: bool = ...) -> None:
        """直下にある、使われていない中間オブジェクトのShapeだけを削除する。

        判定はgetUnusedIntermediateShapes()と同じで、使われているもの・リファレンスのもの・ロックされているもの・
        インスタンスのものなどは残す。Transformや上流のヒストリのノードは削除しない。
        Maya標準の削除を1回のUndoにまとめ、途中で失敗したら元に戻す。
        通常の方法(fast=False)は、Undoが有効な状態で使う。

        Args:
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。TrueならShapeだけを直接削除する。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: fastがboolでない場合。
            RuntimeError: Transformが無効な場合、または削除が失敗した場合。
        """
        ...
    def addShape(self, shape: Shape | str, *, fast: bool = ...) -> None:
        """シェイプをこのTransformの下へ移す。

        :meth:`~mlib.nodes.shape.Shape.setParent` と同じ操作を、受け取る側から行う。
        シェイプはローカルの形のまま移る。元のTransformは削除しない。

        Args:
            shape (Shape | str): 移すシェイプ。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: shapeがシェイプでない場合、またはfastがboolでない場合。
            RuntimeError: 自身かシェイプが無効な場合、シェイプがインスタンス化されている場合、
                fastで、シェイプ・元の親・自身がロックされているかリファレンスのノードの場合、
                またはMayaが親の変更を拒否した場合。
            NotImplementedError: fastで、自身に同じ名前の子がある場合。
        """
        ...
    def replaceShapes(self, source: Transform | Shape | str, worldSpace: bool = ..., *, keepSource: bool = ..., ws: bool = ...) -> None:
        """自身のShapeを、sourceのShape(中間オブジェクトを除く)に置き換える。

        コントローラーの形を差し替えるための操作。

        - 自身の直下にあるShape(中間オブジェクトも含む)を削除する。
        - sourceのShapeを ``cmds.parent(shape=True)`` で自身の直下へ移す。
        - 移したShapeの名前を ``<自身の名前>Shape`` に変える。2つ目からは ``<自身の名前>Shape<番号>`` にする。

        自身のtranslate・rotate・scale・pivot・接続・子のTransformは変えない。
        全体を1回のUndoにまとめ、途中で失敗したら元に戻す。

        Args:
            source (Transform | Shape | str): 形をもらう元。Transformなら直下のShape(中間オブジェクトを除く)すべて、
                Shapeならそれ1つを使う。
            worldSpace (bool): Trueなら、元のTransformのワールドでの変換を形状に焼き込み、ワールドでの
                見た目を保つ。False(既定)なら、Shapeのローカル座標をそのまま使う(``parent -relative -shape``)。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            keepSource (bool): Trueなら、sourceを複製して使い、元のノードは変えない。Falseなら、sourceの
                Shapeを移す。Shapeが無くなり子も残らなかった元のTransformは削除する。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: keepSource・worldSpaceがboolでない場合、sourceがTransformでもShapeでもない場合、
                またはworldSpaceとwsを同時に指定した場合。
            ValueError: sourceが自身・自身のShape・中間オブジェクトのShapeの場合、または使えるShapeが無い場合。
            RuntimeError: 自身かsourceが無効な場合、またはロック・リファレンスなどのためにMayaが変更を拒否した場合。
        """
        ...
    def getCurveShapesData(self) -> dict:
        """直下のカーブ形状(中間オブジェクトでないnurbsCurveのShape)を、JSONに書ける辞書で取得する。

        Shapeごとに、次の値をDAGの子の順に記録する。自身の表示色も記録する。

        - 名前(名前空間を除いた短い名前)
        - 次数・フォーム・ノット
        - オブジェクト空間でのCVの位置(cm。UIの長さの単位には左右されない)
        - 描画のオーバーライドの表示色・lineWidth

        bezierCurveなどのほかの種類のShapeと、中間オブジェクトのShapeは含めない。シーンは変えない。

        Returns:
            dict: ``{"color": 表示色, "shapes": [...]}``。``shapes`` の各要素は
                ``{"name", "degree", "form", "knots", "points", "color", "lineWidth"}`` を持つ辞書。
                ``form`` は ``"open"``・``"closed"``・``"periodic"`` のどれか。``points`` は ``[x, y, z]`` のリスト。表示色は :meth:`~mlib.nodes.dagNode.DagNode.getColor` と同じ
                (カラー番号・(r, g, b)・None)。

        Raises:
            RuntimeError: 自身が無効な場合。
        """
        ...
    def setCurveShapesData(self, data: dict) -> None:
        """:meth:`getCurveShapesData` の形のデータで、直下のカーブ形状を作り直す。

        - 直下の中間オブジェクトでないnurbsCurveのShapeを削除し、データのShapeを順に作る(数は違ってもよい)。
        - ほかの種類のShape・中間オブジェクトのShape・子のTransformは残す。
        - CVの位置はオブジェクト空間なので、自身の位置・回転・スケールに対する形を保つ。
        - 新しいShapeの名前は、保存した名前に自身の名前空間を付けたもの。同じ名前がすでにあれば、
          Mayaが番号を付けて重ならないようにする。
        - 各Shapeと自身の表示色(Noneなら ``overrideEnabled`` を無効にする)と、lineWidthも戻す。
        - 削除したShapeの接続とヒストリは戻らない。

        データは、何かを変える前にすべて確かめる。全体を1回のUndoにまとめ、途中で失敗したら元に戻す。

        Args:
            data (dict): :meth:`getCurveShapesData` の形の辞書。``lineWidth`` を省いたShapeは-1(既定の太さ)になる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: dataが辞書でない場合。
            ValueError: データのキーが無い場合、または値が正しくない場合(シーンは変えない)。
            RuntimeError: 自身が無効な場合、またはロック・リファレンスなどのためにMayaが変更を拒否した場合。
        """
        ...
    def exportCurveShapes(self, path: str | os.PathLike) -> pathlib.Path:
        """直下のカーブ形状を、ヘッダー付きのJSONファイルへ書き出す。

        内容は :meth:`getCurveShapesData` と同じで、形式の名前は ``"mlib.curveShapes"`` (版1)。
        同じフォルダーの一時ファイルへ書いてから置き換える。フォルダーは作らない。

        Args:
            path (str | os.PathLike): 書き出し先。

        Returns:
            pathlib.Path: 書き出したファイルの絶対パス。

        Raises:
            TypeError: pathが文字列・os.PathLikeでない場合。
            RuntimeError: 自身が無効な場合。
            OSError: 書き出しに失敗した場合。
        """
        ...
    def importCurveShapes(self, path: str | os.PathLike) -> None:
        """:meth:`exportCurveShapes` のファイルを読み込み、直下のカーブ形状を作り直す。

        作り直し方は :meth:`setCurveShapesData` と同じ。

        Args:
            path (str | os.PathLike): 読み込むファイル。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: pathが文字列・os.PathLikeでない場合。
            ValueError: JSONとして読めない場合、形式の名前や版が違う場合、またはデータが正しくない場合(シーンは変えない)。
            RuntimeError: 自身が無効な場合、またはMayaが変更を拒否した場合。
            OSError: 読み込みに失敗した場合。
        """
        ...
    @overload
    def getShape(self, *, index: int = ..., intermediates: bool = ..., all: Literal[True]) -> Nodes[Shape]: ...
    @overload
    def getShape(self, *, index: int = ..., intermediates: bool = ..., all: Literal[False] = ...) -> Shape | None: ...
    @overload
    def getShape(self, *, index: int = ..., intermediates: bool = ..., all: bool = ...) -> Shape | Nodes[Shape] | None:
        """指定した番号のShapeを取得する。

        ``all=True`` なら直下のShapeすべてを取得する。

        Args:
            index (int): Shapeの番号(0始まり)。既定は0。負の数は範囲外として扱う(後ろから数えない)。
                all=Trueとは同時に指定できない。
            intermediates (bool): ``True`` なら中間オブジェクトのShapeも含めて数える。既定はFalse。
            all (bool): Trueなら、条件に合う直下のShapeすべてを集まりで返す。既定はFalse。

        Returns:
            Shape | Nodes[Shape] | None: 指定した番号のShape。範囲外(負の数を含む)ならNone。
                all=Trueなら、条件に合うShapeの集まり(無ければ空)。

        Raises:
            TypeError: indexがintでない場合、intermediates・allがboolでない場合、またはall=Trueとindexを同時に指定した場合。
            RuntimeError: ノードが破棄されている場合。
        """
        ...
    def getTransform(self) -> Transform:
        """Transform自身を取得する。

        Returns:
            Transform: 自身。
        """
        ...
    def setParent(self, parent: Node | str | om2.MObject | om2.MDagPath | None = ..., *, relative: bool = ..., add: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """Transformの親を変える。

        Args:
            parent (Node | str | om2.MObject | om2.MDagPath | None): 新しい親。Noneならワールドの直下。
                ``Node(parent)`` で扱える型を受け付ける(Plug・Componentは、それを持つノードとして扱う)。既定はNone。
            relative (bool): Trueなら、親を変える前のローカルの変換をそのまま保つ。既定はFalseで、
                Mayaの既定の動き(ワールドでの姿勢を保つ)になる。
            add (bool): Trueなら、今の親はそのままにして、親をもう1つ加える。parentがNoneのときは使わない。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。ワールドでの位置を保つ既定の動きでは、
                ピボットのどれかが0でないと、cmds.parentより遅い。
                ワールドでの姿勢は通常と同じになるが、ピボットの値は動かさず、translateで合わせる
                (通常の方法では、Mayaがピボットの値を動かす)。ピボットがすべて0のときは、
                新しいローカルのマトリクスをそのまま分解した値を書く。今の値に近い回転や、
                今の値と同じ符号のスケールは選ばないので、rotate・scaleの値が通常の方法と違うことがある。
                Joint・インスタンス・親の追加には対応していない(NotImplementedError)。
                通常の方法では、Jointはcmds.parentの動きに従う。relative=Falseのときだけ、
                親のjointのscaleをinverseScaleへ接続する(relative=Trueでは接続しない。Mayaの仕様)。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: relative・add・fast・checkがboolでない場合、parentがノードとして扱えない値の場合、
                またはfastで、parentがTransformでない場合。
            ValueError: parentに削除済みのノード(のPlug・MObject・MDagPath)を渡した場合。
            RuntimeError: 自身が無効な場合、parentが見つからない名前の場合、parentが自身か自身の子孫の場合(fastでも同じ)、
                またはfastで、ロック・リファレンスのために変えられない場合。
            NotImplementedError: fastで、Joint・インスタンス・add=Trueを指定した場合。
        """
        ...
    def matchTransform(self, target: Transform | str | om2.MObject | om2.MDagPath, *, position: bool = ..., rotation: bool = ..., scale: bool = ..., pivots: bool = ...) -> None:
        """自身の位置・回転・スケールなどを、指定したTransformに合わせる。

        選択されているものは使わない。
        空間・joint・ピボットの扱いは、maya.cmds.matchTransformと同じ。Undoが有効なら、1つのチャンクに記録する。
        fast引数は持たない。シアーが一致することや、マトリクス全体が同じになることは保証しない。

        Args:
            target (Transform | str | om2.MObject | om2.MDagPath): 合わせる先のTransformかjoint。
                mlib.Node._resolve_inputが受け付ける型を指定できる(Plugは、それを持つノードとして扱う)。
            position (bool): Trueなら位置を合わせる。既定はTrue。
            rotation (bool): Trueなら回転を合わせる。既定はTrue。
            scale (bool): Trueならスケールを合わせる。既定はTrue。
            pivots (bool): Trueなら回転ピボット・スケールピボットも合わせる。既定はFalse。

        Returns:
            None: 値を返さない。すべてのフラグがFalseなら何も変えない。

        Raises:
            TypeError: targetがTransformではない場合、またはposition・rotation・scale・pivotsがboolでない場合。
            RuntimeError: 自身かtargetのノードが無効な場合、またはMayaが変更を拒否した場合。
            DeletedAttributeError: targetに、アトリビュートが削除されたPlug・MPlugを渡した場合
                (ValueErrorの派生クラス)。
        """
        ...
    def mirrorTransform(self, axis: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., worldSpace: bool = ..., *, pivot: Iterable[float] = ..., fast: bool = ..., check: bool = ..., ws: bool = ...) -> None:
        """位置と向きを、指定した空間でビヘイビアミラーする。

        回転の決まりはMatrix.mirrorと同じ。マイナスのスケールで形状を反転するのとは違う。

        - Shapeの頂点やCVは変えない。子孫は、普通の親子関係として一緒に動く。
        - 指定した空間でのスケールとシアーを保つ。ただし、親に均一でないスケールがある場合は、
          ローカルのスケールとシアーが変わることがある。

        Args:
            axis (Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int): 反転の指定。
                反転する軸 ``"x"``・``"y"``・``"z"``、ミラー面 ``"YZ"``・``"XZ"``・``"XY"``、
                または0・1・2で指定する。xはYZ、yはXZ、zはXYと同じ。文字の順番と大文字・小文字は問わない。既定は ``"x"``。
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間で反転する。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            pivot (Iterable[float]): 反転の中心。worldSpaceで選んだ空間での位置で、内部の距離の単位のcm。既定は ``(0.0, 0.0, 0.0)``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: worldSpace・fast・checkがboolでない場合、axisが文字列でもintでもない場合、またはworldSpaceとwsを同時に指定した場合。
            ValueError: axis・pivotが正しくない場合、親のマトリクスが特異な場合、
                または対応していないピボット・rotateAxisがある場合。
            RuntimeError: ノードが無効な場合、またはロックや入力の接続のために書き換えられない場合。

        Note:
            setMatrix()と同じ制約があり、0でないピボットや、TransformのrotateAxisがあると、書き換える前に拒否する。
        """
        ...
    def getShadingEngines(self) -> Nodes[ShadingEngine]:
        """直下のShape(中間オブジェクトを除く)が使っているシェーディンググループのセットを取得する。

        Returns:
            Nodes[ShadingEngine]: 直下の中間オブジェクトでないShapeが使っているセット。インスタンスのパスを保つ。
        """
        ...
    def getMatrix(self, worldSpace: bool = ..., *, exclusive: bool = ..., inverse: bool = ..., ws: bool = ...) -> Matrix:
        """指定した空間の、評価済みのマトリクスを取得する。

        - exclusive=Falseのローカルの値は、``matrix`` アトリビュートを使う。offsetParentMatrixは含まない。
        - ワールドの値は、このオブジェクトが持つDAGパスのinclusiveMatrixを使う。offsetParentMatrixも含む。

        Args:
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            exclusive (bool): Trueなら、自身を除いた親側のマトリクスを取得する(OpenMayaのexclusiveMatrix)。
                worldSpace=Trueなら、持っているDAGパスのexclusiveMatrix。
                Falseなら、親のパスのinclusiveMatrix * exclusiveMatrixInverseで求める。既定はFalse。
            inverse (bool): Trueなら、選んだマトリクスの逆マトリクスを取得する。既定はFalse。

        Returns:
            Matrix: 呼び出した時点のマトリクスのコピー。シーンとは切り離されている。

        Raises:
            TypeError: exclusive・inverseがboolでない場合、またはworldSpaceとwsを同時に指定した場合。
            RuntimeError: ノード、または保持するDAGパスが無効な場合。
        """
        ...
    def setMatrix(self, matrix: Matrix | Iterable[float], worldSpace: bool = ..., *, get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> dict[str, Translate | EulerRotate | Scale | Shear] | None:
        """マトリクスを分解して、translate・rotate・scale・shearのうち値が変わるものに設定する。

        - ピボット・rotateAxis・jointOrient・offsetParentMatrixは変えない。
        - スケールの符号と、同じ回転になるオイラー角の解は、今のチャンネルの値に近いものを選ぶ。
        - 分解した値が今のチャンネルの値(距離はcm・角度はradの内部の値)と完全に同じチャンネルは書き込まない。
          書き込まないチャンネルは、ロック・接続されていても例外にしない。attributeChangedの通知とUndoの記録も、
          書き込んだチャンネルの分だけになる(通常・fast・safeのどれでも同じ)。
        - safeで書けない成分を残した結果、渡したマトリクスと一致しないことがある。
        - Jointでも、ピボット(rotatePivot・rotatePivotTranslate・scalePivot・scalePivotTranslate)はtransformと
          同じ式でマトリクスに入るものとして分解する。Mayaのjointはピボットをtransformと同じ式では扱わないため、
          ピボットが0でないJointでは、書き込んだ後の :meth:`getMatrix` が渡したマトリクスと一致しないことがある
          (translateがずれる)。ピボットがすべて0のJointと、Transformでは一致する。

        Args:
            matrix (Matrix | Iterable[float]): 設定するマトリクス。Matrix以外なら16個の値(行の順)で指定する。
            worldSpace (bool): Trueなら、ワールドのマトリクスとして受け取り、持っているDAGパスのexclusiveMatrixInverseで
                ローカルへ変換する。既定はFalseで、``matrix`` アトリビュートと同じ空間。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            get (bool): Trueなら書き込まずに、設定する予定のローカルの値を返す。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。書けない成分はそのままにして、書ける成分だけを変える。

        Returns:
            dict[str, Translate | EulerRotate | Scale | Shear] | None: 通常は値を返さない。
                get=Trueなら、translate・rotate・scale・shearの辞書(距離はcm・角度はrad)。
                safe・fastに関係なく計算だけを行い、書き込めるかや、safeを当てた後の結果は確かめない。

        Raises:
            TypeError: safe・get・checkがboolでない場合、fastがboolでない場合、matrixがマトリクスでも数値の並びでもない場合(Noneを含む)、
                ``space=`` を指定した場合(``worldSpace=True`` を使うよう案内する)、またはworldSpaceとwsを同時に指定した場合。
            ValueError: マトリクスが正しくない(16個でない・有限でない値がある)・分解できない場合、またはワールドを指定したときに親側のマトリクスの
                逆が求められない場合。
            RuntimeError: ノードが無効な場合、またはMayaが書き込みを拒否した場合(ロック・入力の接続がある成分と、
                ``safe=True`` を案内する)。
        """
        ...
    def getTransformation(self) -> Transformation:
        """ローカルのトランスフォームの値を、ピボットや回転順序も含めて取得する。

        translate・rotate・scale・shear・回転順序・rotateAxis・ピボット4種を読む。Jointなら、jointOrientと、
        segmentScaleCompensateが有効なときのinverseScaleも入れる。offsetParentMatrixは含まない。

        Returns:
            Transformation: 距離がcm、角度がラジアンの値。シーンとはつながっていない。

        Raises:
            RuntimeError: ノードが無効な場合。

        Examples:
            >>> node = mlib.getNode("pCube1")
            >>> value = node.getTransformation()
            >>> value.translate = (0, 5, 0)
            >>> mlib.getNode("pSphere1").setTransformation(value)
        """
        ...
    def setTransformation(self, value: Transformation, *, fast: bool = ..., check: bool = ...) -> None:
        """トランスフォームの値を、ピボットや回転順序も含めてローカルのアトリビュートへ設定する。

        回転順序・rotateAxis・ピボット4種・(Jointなら)jointOrientを書いてから、translate・rotate・scale・shearを書く。
        今の値と同じアトリビュートには書き込まない。inverseScaleとoffsetParentMatrixは変えない。
        Undoが有効なら、1回のUndoで戻せる。

        Args:
            value (Transformation): 設定する値。距離はcm、角度はラジアン。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: valueがTransformationでない場合、またはfastがboolでない場合。
            RuntimeError: ノードが無効な場合、またはロック・入力の接続のためにMayaが書き込みを拒否した場合。
        """
        ...
    def getTranslation(self, worldSpace: bool = ..., *, at: int = ..., ws: bool = ...) -> Translate:
        """基準の位置を取得する。

        既定は回転ピボットの位置。
        既定の ``at=2`` は回転ピボットの位置で、MayaのLocal Axisの表示やコンストレイントが、ノードの位置として
        使う基準になる。translateチャンネルの値ではない。translateチャンネルの値は
        ``node.t.get()`` (または ``node.getPlug("translate").get()``)で取得する。
        ワールド空間の値は ``cmds.xform(query=True, worldSpace=True, rotatePivot=True)`` と同じ。Jointでは、Mayaと同じく回転ピボットは
        オブジェクト空間の原点として扱われ、``at=2`` はマトリクスの原点(``at=4``)と同じ位置になる。

        Args:
            worldSpace (bool): Trueならワールド空間、Falseなら親側の空間で表した位置。
                getPivotのオブジェクト空間とは違う。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            at (int): どこを基準にするか。0以下は親の原点、1はtranslate、2は回転ピボット(既定)、
                3はスケールピボット、4以上はマトリクスの原点。

        Returns:
            Translate: cmで表した位置。ノードとは切り離されている。既定のat=2では、translateチャンネルの値ではない。

        Raises:
            TypeError: worldSpaceがboolでない場合、worldSpaceとwsを同時に指定した場合、またはatがintでない場合。
        """
        ...
    def setTranslation(self, value: Iterable[float], worldSpace: bool = ..., *, at: int = ..., relative: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> Translate | None:
        """指定した基準の位置へ動かす。

        ピボットと回転は変えない。
        既定の ``at=2`` では、回転ピボットの位置(MayaのLocal Axisの表示やコンストレイントが、ノードの位置として
        使う基準)がvalueに合うように、translateを書き換える。translateチャンネルへ値をそのまま書くときは、
        ``node.t.set((x, y, z))`` を使う。

        at=0以下では、位置をそのまま設定するのではなく、入力を親の空間へ変換した値から今のtranslateを
        引いた値を設定する。例えば、今が2で入力が5なら、translateは3になる。

        ``relative=True`` は、今の位置からvalueだけ動かす(``cmds.move(relative=True)`` に当たる)。
        ``worldSpace=False`` なら親の空間の軸(translateチャンネル)に沿ってvalueを足し、``worldSpace=True`` なら
        ワールドの軸に沿ってvalueだけ動くようにtranslateを書き換える。

        Args:
            value (Iterable[float]): cmで表した位置。relative=Trueなら移動量。
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            at (int): どこを基準にするか。getTranslationと同じ。既定は2(回転ピボット)。relative=Trueとは同時に指定できない。
            relative (bool): Trueなら、今の位置にvalueを足す。既定はFalse。
            get (bool): Trueなら書き込まずに、設定する予定のローカルのtranslateの値だけを返す。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。書けない成分は無視して、書ける成分だけを変える。

        Returns:
            Translate | None: 通常は値を返さない。get=Trueなら、設定する予定のtranslateの値(cm。シーンとは切り離されている)。
                safeを指定しても、書き込めるかを反映した最終的な結果の予想ではない。

        Raises:
            TypeError: safe・get・checkがboolでない場合、worldSpaceがboolでない場合、``space=`` を指定した場合(``worldSpace=True`` を使うよう案内する)、
                worldSpaceとwsを同時に指定した場合、``setTranslation(1, 2, 3)`` のように
                成分を分けて渡した場合、relativeがboolでない場合、atがintでない場合、relative=Trueとatを同時に指定した場合、
                またはrelative=Trueでvalueが数値の並びでない場合。
            ValueError: valueの値の数が3でない場合(MPointは除く)。relative=Trueかcheck=Trueで、値が有限でない場合。
            RuntimeError: ノードが無効な場合、またはロック・入力の接続がある成分のために書き込めない場合
                (原因の成分と ``safe=True`` を案内する)。

        Examples:
            >>> node = mlib.getNode("pCube1")
            >>> node.setTranslation((0, 1, 0), relative=True)            # 親の空間で上へ1cm
            >>> node.setTranslation((5, 0, 0), ws=True, relative=True)   # ワールドのX方向へ5cm
        """
        ...
    def getRotate(self, worldSpace: bool = ..., *, order: str | int | None = ..., ws: bool = ...) -> EulerRotate:
        """指定した空間のマトリクスの回転を、オイラー角の回転として取得する。

        rotateAxisと、Jointの場合はjointOrientも含めた回転を返す。スケールの符号は、今のチャンネルの値に合わせる。

        回転順序と、同じ回転になる解のどれを選ぶかは、次の2つの規則に従う。

        * ``order`` を省いた場合と、ノードのrotateOrderと同じ順序を指定した場合は、ノードの
          rotateOrderで表す。同じ回転になる解は、Transformでは今のrotateチャンネルに、
          Jointでは0の回転にいちばん近いものを選ぶ(``setRotate`` と行き来してもチャンネルの値が変わらない)。
        * それ以外の順序を指定した場合は、クォータニオンを ``asEulerRotation().reorder(order)``
          でそのまま分解した値を返す(解は選び直さない)。``order=0`` (xyz)は、以前の ``getEuler`` と同じ値になる。

        Args:
            worldSpace (bool): Trueならワールド、既定のFalseならローカルのマトリクスの回転を取得する。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            order (str | int | None): 戻り値の回転順序。``"xyz"`` などの名前か、om2の番号
                (``MEulerRotation.kXYZ`` 〜 ``kZYX``。MayaのrotateOrderと同じ0〜5)で指定する。
                NoneならノードのrotateOrder。既定はNone。

        Returns:
            EulerRotate: 回転の値。中身はradで、ノードとは切り離されている。回転順序は ``order`` の指定のとおり
                (省いたときはノードのrotateOrder)。度の3つの値は ``getRotate().asDegrees()`` で取得する。

        Raises:
            TypeError: worldSpaceがboolでない場合、またはworldSpaceとwsを同時に指定した場合。
            ValueError: orderに対応していない場合、またはマトリクスを分解できない場合。
                どれかのスケールの軸の長さが1e-10以下の場合も含む(Mayaはscaleの0を1e-12として計算する)。
        """
        ...
    def setRotate(self, value: Iterable[float] | EulerRotate | Quaternion, worldSpace: bool = ..., *, relative: bool = ..., get: bool = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> EulerRotate | None:
        """指定した空間での回転を設定する。

        書き込むrotateには、今の値にいちばん近い同じ回転の解を使う。

        - 3つの数値は、ノードのrotateOrderの順に読む。EulerRotateは、値そのものが持つ回転順序を使う。
        - rotateAxisと、Jointの場合はjointOrientを保ち、マトリクスを通してチャンネルの値を計算する。
        - 書き込むのはrotateチャンネルだけで、translate・scale・shearは書き込まない。
          これらはロック・接続されていても例外にせず、通知やUndoの記録もrotateの分だけになる(通常・fast・safeのどれでも同じ)。
        - ピボットが0でない場合は、cmds.setAttrでrotateを設定したときと同じく、ピボットのまわりに回る。

        ``relative=True`` は、今の向きからvalueだけ回す(``cmds.rotate(relative=True)`` に当たる)。
        ``worldSpace=False`` なら自身のローカルの軸で(``objectSpace=True``)、``worldSpace=True`` ならワールドの軸で回す。
        書き込む値は、今のチャンネルの値にいちばん近い同じ回転の解にする(90度ずつ4回回すと、rotateは360になる)。

        Args:
            value (Iterable[float] | EulerRotate | Quaternion): 回転の値。relative=Trueなら回転量。EulerRotate・Quaternionの代わりに、
                それぞれの元になっているOpenMayaの型も受け付ける。書き込むときはノードのrotateOrderに揃える。
            worldSpace (bool): Trueならワールド、既定のFalseならローカルのマトリクスでの回転として設定する。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            relative (bool): Trueなら、今の向きからvalueだけ回す。既定はFalse。
            get (bool): Trueなら書き込まずに、設定する予定のローカルのrotateの値を返す。既定はFalse。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 3つの数値の角度の単位。既定の ``"deg"`` は度、``"rad"`` は
                ラジアン(``"degree"``・``"radians"`` などの別名も使える)。EulerRotate・Quaternionは自分の
                単位(rad)を持つので、unitに関係なく換算しない。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。書けない成分はそのままにする。目標の回転と一致することは保証しない。

        Returns:
            EulerRotate | None: 通常は値を返さない。get=Trueなら、設定する予定のrotateの値(rad。回転順序はノードのrotateOrder。
                シーンとは切り離されている)。safeを当てた後の最終的な結果を予想する値ではない。

        Raises:
            TypeError: safe・get・checkがboolでない場合、fastがboolでない場合、unitが文字列でもNoneでもない場合、``space=`` を指定した場合
                (``worldSpace=True`` を使うよう案内する)、worldSpaceとwsを同時に指定した場合、
                成分を分けて渡した場合、relativeがboolでない場合、
                またはvalueが数値の並びでも回転の値でもない場合(成分に数値以外がある場合を含む)。
            ValueError: unitが対応していない単位の名前の場合、値が3つでない場合、マトリクスを分解できない場合、
                必要な親のマトリクスの逆が求められない場合、またはvalueの3つの数値が有限でない場合。
            RuntimeError: ノードが無効な場合、またはアトリビュートに書き込めない場合(ロック・入力の接続がある
                成分と、``safe=True`` を案内する)。

        Examples:
            >>> node = mlib.getNode("pCube1")
            >>> node.setRotate((0, 90, 0), relative=True)             # 自身のY軸の周りに90度
            >>> node.setRotate((0, 0, 45), ws=True, relative=True)    # ワールドのZ軸の周りに45度
        """
        ...
    def getRotateOrder(self) -> str:
        """回転順序(``rotateOrder``)を名前で取得する。

        Returns:
            str: ``"xyz"``・``"yzx"``・``"zxy"``・``"xzy"``・``"yxz"``・``"zyx"`` のいずれか。

        Raises:
            RuntimeError: ノードが無効な場合。
        """
        ...
    def setRotateOrder(self, order: str | int, *, preserve: bool, fast: bool = ..., check: bool = ...) -> None:
        """回転順序(``rotateOrder``)を変える。

        既定では、見た目の向きが変わらないように ``rotate`` も変える。

        - ``preserve=True``: ``cmds.xform(rotateOrder=..., preserve=True)`` と同じ。新しい回転順序で同じ向きに
          なる ``rotate`` を書き込む(アニメーションのキーは変えない)。
        - ``preserve=False``: ``rotateOrder`` だけを書き換えるので、向きが変わる。

        Undoが有効なら、1回のUndoで戻せる。``fast=True`` は ``MFnTransform.setRotationOrder`` で書く(向きを保つ決まりは同じ)。

        Args:
            order (str | int): ``"xyz"`` などの名前(大文字・小文字は問わない)、またはMayaの番号(0〜5)。
            preserve (bool): Trueなら向きを保つ。FalseならrotateOrderだけを書き換える。省けない(回転順序だけを変えるのか、向きを保つのかで結果が大きく違うため)。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: preserve・fast・checkがboolでない場合。
            ValueError: 対応していない回転順序の場合。
            RuntimeError: ノードが無効な場合、または ``rotateOrder``・``rotate`` のロック・入力の接続のために
                Mayaが書き込みを拒否した場合。
        """
        ...
    def getScale(self, worldSpace: bool = ..., *, ws: bool = ...) -> Scale:
        """指定した空間でのスケールの値を取得する。

        Args:
            worldSpace (bool): Trueならワールドでの値。Falseならscaleチャンネルの値。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。

        Returns:
            Scale: XYZの3つの値(単位なし)。ノードとは切り離されている。ローカルでは、SSCを除いた
                チャンネルの値。ワールドでは、APIの決まりでマトリクスを分解した値で、符号がチャンネルと
                同じとは限らない。

        Raises:
            TypeError: worldSpaceがboolでない場合、またはworldSpaceとwsを同時に指定した場合。
        """
        ...
    def setScale(self, value: Iterable[float] | float, worldSpace: bool = ..., *, relative: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> Scale | None:
        """scaleチャンネルだけを設定する。

        ワールドを指定したときは、求めるスケールをローカルで設定する値へ変換する。
        変換しても、書き込むのはscaleだけで、rotateやshearは変えない。

        ``relative=True`` は、今のscaleチャンネルにvalueを掛ける(``cmds.scale(relative=True)`` に当たる。足すのではない)。

        Args:
            value (Iterable[float] | float): XYZのスケールの3つの値(単位なし)。relative=Trueなら倍率で、
                1つの数ならXYZに同じ倍率、3つなら軸ごとの倍率。
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間。relative=Trueとは同時に指定できない。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            relative (bool): Trueなら、今のscaleチャンネルにvalueを掛ける。既定はFalse。
            get (bool): Trueなら書き込まずに、チャンネルの値を返す。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。書けない成分は無視して、書ける成分だけを変える。

        Returns:
            Scale | None: 通常は値を返さない。get=Trueなら、ローカルで設定する予定のscaleの値(シーンとは切り離されている)。

        Raises:
            TypeError: safe・get・checkがboolでない場合、worldSpace・fastがboolでない場合、``space=`` を指定した場合(``worldSpace=True`` を使うよう
                案内する)、worldSpaceとwsを同時に指定した場合、成分を分けて渡した場合、relativeがboolでない場合、
                relative=TrueとworldSpace=Trueを同時に指定した場合、
                またはrelative=Trueでvalueが数値でも数値の並びでもない(boolも含む)場合。
            ValueError: valueが3つの有限の値でない場合。
            RuntimeError: ノードが無効な場合、またはロック・入力の接続がある成分のために書き込めない場合
                (原因の成分と ``safe=True`` を案内する)。

        Examples:
            >>> node = mlib.getNode("pCube1")
            >>> node.setScale(2, relative=True)              # XYZとも2倍
            >>> node.setScale((1, 0.5, 1), relative=True)    # Yだけ半分
        """
        ...
    def getShear(self, worldSpace: bool = ..., *, ws: bool = ...) -> Shear:
        """指定した空間でのシアーの値を取得する。

        Args:
            worldSpace (bool): Trueならワールドでの値。Falseならshearチャンネルの値。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。

        Returns:
            Shear: XY・XZ・YZの3つの値(単位なし)。ノードとは切り離されている。
                ローカルではチャンネルの値、ワールドではAPIの決まりでマトリクスを分解した値。

        Raises:
            TypeError: worldSpaceがboolでない場合、またはworldSpaceとwsを同時に指定した場合。
        """
        ...
    def setShear(self, value: Iterable[float], worldSpace: bool = ..., *, relative: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> Shear | None:
        """shearチャンネルだけを設定する。

        ワールドを指定したときは、求めるシアーをローカルで設定する値へ変換する。
        変換しても、書き込むのはshearだけで、rotateやscaleは変えない。

        ``relative=True`` は、今のshearチャンネルのXY・XZ・YZそれぞれにvalueを掛ける(``MFnTransform.shearBy`` と同じ。
        足すのでもマトリクスの合成でもなく、0の成分は0のまま)。

        Args:
            value (Iterable[float]): XY・XZ・YZのシアーの3つの値(単位なし)。relative=Trueなら成分ごとの倍率。
                ``fractions.Fraction`` などfloatでない実数も、floatにして書く。
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間。relative=Trueとは同時に指定できない。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            relative (bool): Trueなら、今のshearチャンネルにvalueを掛ける。既定はFalse。
            get (bool): Trueなら書き込まずに、チャンネルの値を返す。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。書けない成分は無視して、書ける成分だけを変える。

        Returns:
            Shear | None: 通常は値を返さない。get=Trueなら、ローカルで設定する予定のXY・XZ・YZの値(シーンとは切り離されている)。

        Raises:
            TypeError: safe・get・checkがboolでない場合、worldSpace・fast・relativeがboolでない場合、worldSpaceとwsを同時に指定した場合、
                relative=TrueとworldSpace=Trueを同時に指定した場合、またはrelative=Trueでvalueが数値の並びでない場合。
            ValueError: valueが3つの有限の値でない場合。
            RuntimeError: ノードが無効な場合、またはロック・入力の接続がある成分のために書き込めない場合
                (原因の成分と ``safe=True`` を案内する)。
        """
        ...
    def getQuaternion(self, worldSpace: bool = ..., *, rotateAxis: bool = ..., rotate: bool = ..., jointOrient: bool = ..., ws: bool = ...) -> Quaternion:
        """選んだ回転の成分を合わせた回転を、クォータニオンで取得する。

        既定ではrotateAxisを含めない。

        - ローカル空間では、rotateAxis・rotate・(Jointの)jointOrientの順に、選んだ回転を合成する。
        - ワールド空間では、このオブジェクトが持つDAGパスのマトリクスから求め、含めない回転の成分を取り除く。

        rotateAxis・rotate・jointOrientで指定できる組み合わせは、setQuaternionと同じではない。

        Args:
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            rotateAxis (bool): TrueならrotateAxisを含める。既定はFalse。
            rotate (bool): Trueならrotateを含める。既定はTrue。
            jointOrient (bool): TrueならjointOrientを含める。既定はTrue。

        Returns:
            Quaternion: 指定した成分を合成した回転。ノードとは切り離されている。成分の順はXYZW。

        Raises:
            TypeError: rotateAxis・rotate・jointOrientがboolでない場合、またはworldSpaceとwsを同時に指定した場合。
            ValueError: 回転の成分と空間の指定が、対応していない組み合わせの場合。
        """
        ...
    def setQuaternion(self, value: Quaternion | om2.MQuaternion | Iterable[float], worldSpace: bool = ..., *, rotateAxis: bool = ..., rotate: bool = ..., jointOrient: bool = ..., preserve: bool = ..., get: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ..., ws: bool = ...) -> EulerRotate | None:
        """回転の成分の指定に従って、rotate・jointOrient・rotateAxisのどれかを設定する。

        受け付ける組み合わせでは、書き込む先は次のようになる。

        - rotate=True: rotate
        - rotate=Falseで、JointでjointOrient=True: jointOrient
        - それ以外のrotate=False: rotateAxis

        rotateAxis・rotate・jointOrientで指定できる組み合わせは、getQuaternionと同じではない。
        preserve=TrueではrotateAxisとrotateを同時に変更して、現在時刻の姿勢を保つ。
        アニメーション全体の動きは保たない。補正先も書ける必要があるため、checkに関係なく両方を先に検査する。

        Args:
            value (Quaternion | om2.MQuaternion | Iterable[float]): xyzwの回転。
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間。既定はFalse。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            rotateAxis (bool): Trueなら、入力にrotateAxisを含むものとして扱う。既定はFalse。
            rotate (bool): Trueならrotateを書き換える。FalseならjointOrientかrotateAxisを書き換える。既定はTrue。
            jointOrient (bool): Trueなら、入力にjointOrientを含むものとして扱う。既定はTrue。
            preserve (bool): rotateAxisを設定するときだけ指定できる姿勢維持。既定はFalse。
                safe=Trueでの部分更新には対応しない。get=Trueでは従来どおりrotateAxisの値だけ返す。
            get (bool): Trueなら書き込まずに、計算したオイラー角の値を返す。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。書けない成分は無視して、書ける成分だけを変える。

        Returns:
            EulerRotate | None: get=Falseなら値を返さない。get=Trueなら、書き込む先のオイラー角の値を
                EulerRotate(rad)で返す。このとき、safe・fastの指定に関係なくシーンは変えない。
                入力のQuaternionや、XYZWの4つの値を返すものではない。
                rotateに設定する予定の値はノードのrotateOrderの順、ほかの書き込み先はXYZの順。

        Raises:
            TypeError: safe・get・check・fast・preserve・worldSpaceがboolでない場合、valueがクォータニオンでも数値の並びでもない場合、
                rotateAxis・rotate・jointOrientがboolでない場合、またはworldSpaceとwsを同時に指定した場合。
            ValueError: valueの値の数が4でない・有限でない場合、または回転の成分と空間の指定が対応していない組み合わせの場合。
                preserve=TrueでrotateAxis以外を設定する場合、またはsafe=Trueで書き込む場合。
            RuntimeError: preserve=Trueの補正対象がロック・接続・リファレンス等で編集できない場合。
        """
        ...
    def makeIdentity(self, *, apply: bool = ..., a: bool = ..., jointOrient: bool = ..., jo: bool = ..., normal: int = ..., n: int = ..., preserveNormals: bool = ..., pn: bool = ..., rotate: bool = ..., r: bool = ..., scale: bool = ..., s: bool = ..., translate: bool = ..., t: bool = ..., query: bool = ..., q: bool = ..., edit: bool = ..., e: bool = ..., **kwargs: object) -> None:
        """自身を対象にcmds.makeIdentityを実行する。

        省略したフラグはMayaの既定に従う。通常更新をUndo有効時にまとめ、途中失敗の変更は戻さない。

        Args:
            apply (bool): Mayaのapplyフラグ。既定はMayaに任せる。
            a (bool): applyの別名。同時指定は不可。
            jointOrient (bool): MayaのjointOrientフラグ。既定はMayaに任せる。
            jo (bool): jointOrientの別名。同時指定は不可。
            normal (int): Mayaのnormalフラグ。既定はMayaに任せる。
            n (int): normalの別名。同時指定は不可。
            preserveNormals (bool): MayaのpreserveNormalsフラグ。既定はMayaに任せる。
            pn (bool): preserveNormalsの別名。同時指定は不可。
            rotate (bool): Mayaのrotateフラグ。既定はMayaに任せる。
            r (bool): rotateの別名。同時指定は不可。
            scale (bool): Mayaのscaleフラグ。既定はMayaに任せる。
            s (bool): scaleの別名。同時指定は不可。
            translate (bool): Mayaのtranslateフラグ。既定はMayaに任せる。
            t (bool): translateの別名。同時指定は不可。
            query (bool): Mayaのqueryフラグ。既定はMayaに任せる。
            q (bool): queryの別名。同時指定は不可。
            edit (bool): Mayaのeditフラグ。既定はMayaに任せる。
            e (bool): editの別名。同時指定は不可。
            **kwargs (object): MayaのmakeIdentityへ渡す追加フラグ。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 長短フラグを同時指定した場合。
            RuntimeError: ノードが無効、またはMayaが拒否した場合。
        """
        ...
    def getOffsetParentMatrix(self) -> Matrix:
        """``offsetParentMatrix`` アトリビュートの値を取得する。

        ワールドマトリクスは ``matrix(ローカル) * offsetParentMatrix * 親のワールドマトリクス`` になる。

        Returns:
            Matrix: 呼び出した時点の値のコピー。シーンとは切り離されている。

        Raises:
            RuntimeError: ノードが無効な場合。
        """
        ...
    def setOffsetParentMatrix(self, matrix: Matrix | om2.MMatrix | Sequence[float], *, fast: bool = ..., check: bool = ...) -> None:
        """``offsetParentMatrix`` アトリビュートにマトリクスを設定する。

        translate・rotateなどのチャンネルは変えないので、ワールドでの位置は変わる
        (位置を保ったまま移すには :meth:`freezeToOffsetParent` を使う)。

        Args:
            matrix (Matrix | om2.MMatrix | Sequence[float]): 設定するマトリクス。16個の数値でもよい。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: fastがboolでない場合、またはmatrixがマトリクスでも数値の並びでもない場合(Noneを含む)。
            ValueError: matrixをマトリクスへ変換できない場合、または有限でない値がある場合。
            RuntimeError: ノードが無効な場合、またはロック・入力の接続のためにMayaが設定を拒否した場合。
        """
        ...
    def freezeToOffsetParent(self) -> None:
        """今のローカルの変換を ``offsetParentMatrix`` へ移し、変換のチャンネルを初期値に戻す。

        translate・rotate・shearを0、scaleを1にする(Jointは ``jointOrient`` も0にする)。
        ワールドでの位置・向き・大きさが変わらないように、``offsetParentMatrix`` を
        ``(初期化後のmatrix)^-1 * 初期化前のmatrix * 初期化前のoffsetParentMatrix`` にする。

        - ピボット・``rotateAxis``・``rotateOrder`` は変えず、その分も ``offsetParentMatrix`` で補う
          (初期化した後に回転させると、ピボットとrotateAxisはこれまでどおり効く)。
        - Jointの ``segmentScaleCompensate`` の補正(inverseScale)は、親のスケールに合わせて動く値なので0にしない。
          呼び出した時点のワールドを保つように補う。

        書き込む前に、すべての対象が書き込めるかを確かめる。ロック・入力の接続(アニメーションのキーを含む)があれば、
        何も変えずにRuntimeErrorにする。fast引数は持たない。
        Undoが有効なら1回で戻せる。途中で失敗したら元に戻す。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: ノードが無効な場合、または対象のチャンネル・offsetParentMatrixがロックされている・入力が接続されている場合。

        Note:
            初期化した後のローカルのマトリクスは、scaleが0だったtransformやinverseScaleが0のJointでも特異にならない
            (Mayaはマトリクスの計算で0のスケールをとても小さい値に置き換える)ので、逆マトリクスは確かめずに求める。
        """
        ...
    def eulerFilter(self, *, indirect: bool = ...) -> None:
        """rotateX/Y/Zの時間のアニメーションカーブ(animCurveTA)に、オイラーフィルターをかける。

        3本のカーブを1回の ``cmds.filterCurve(filter="euler")`` にまとめて渡す(Mayaのグラフエディターの
        Euler Filterと同じ)。既定では、入力に直接(単位変換のノードを飛ばして)つながっているanimCurveTAだけを対象にする。
        ``indirect=True`` なら、:meth:`Plug.getAnimCurve(indirect=True) <mlib.plugs.Plug.getAnimCurve>` と同じく、
        アニメーションレイヤーやpairBlendの先の、キーを打つ先のカーブも対象にする。
        キーが無ければ何もしない。fast引数は持たない。Undoが有効なら1回で戻せる。

        Args:
            indirect (bool): Trueなら、レイヤーやpairBlendの先のカーブも対象にする。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: indirectがboolでない場合。
            RuntimeError: ノードが無効な場合、またはMayaがフィルターを拒否した場合。
        """
        ...
    def getClosestAxisToVector(self, direction: Vector | Iterable[float], *, includeNegative: bool = ...) -> str:
        """自身のローカルの軸のうち、ワールド空間での向きがいちばん近いものを求める。

        各ローカルの軸をワールドマトリクス(回転とスケールだけ。移動は無視する)で変換し、
        正規化してからdirectionとの内積を比べ、いちばん大きいものを選ぶ。
        ワールドで長さ0になる軸(``offsetParentMatrix`` などで軸が0になった場合)は選ばない。
        すべての軸が長さ0なら ``"x"`` を返す。scaleの0は、Mayaがとても小さい値に置き換えるので長さ0にはならず、
        その軸の向きで比べる。

        Args:
            direction (Vector | Iterable[float]): 比べるワールド空間での向きのベクトル。
            includeNegative (bool): Trueなら、マイナス方向の軸(-x・-y・-z)も候補に入れる。既定はTrue。

        Returns:
            str: いちばん近い軸の名前("x"・"y"・"z"。includeNegativeがTrueなら
                "-x"・"-y"・"-z" も返ることがある)。

        Raises:
            TypeError: directionが3つの数値の並びでもベクトルでもない場合、またはincludeNegativeがboolでない場合。
            ValueError: directionの値の数が3でない・有限でない場合、またはdirectionが長さ0のベクトルの場合。
            RuntimeError: ノードが無効な場合。
        """
        ...
    def getLimits(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ...) -> dict[str, tuple[float | None, float | None]]:
        """移動・回転・スケールの制限を、:meth:`setLimits` と同じ形の辞書で取得する。

        9つのチャンネル(``translateX``〜``scaleZ``)すべてについて ``(最小, 最大)`` を返す。制限が無効な側は ``None`` になる。
        ``node.setLimits(**other.getLimits())`` で、別のノードへ同じ制限を写せる(無効な側の値は写さない)。
        距離はcm、角度は ``unit`` の単位(既定は度)。UIの単位には左右されない。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 回転の数値の単位。既定の ``"deg"`` は度、``"rad"`` はラジアン(別名も使える)。

        Returns:
            dict[str, tuple[float | None, float | None]]: チャンネルの名前ごとの ``(最小, 最大)``。

        Raises:
            TypeError: unitが文字列でもNoneでもない場合。
            ValueError: unitが対応していない単位の名前の場合。
            RuntimeError: ノードが無効な場合。

        Examples:
            >>> node = mlib.getNode("pCube1")
            >>> node.setLimits(rotateZ=(-45, 90))
            >>> node.getLimits()["rotateZ"]
        """
        ...
    def setLimits(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., **limits: tuple[float | None, float | None] | None) -> None:
        """移動・回転・スケールの制限を、``cmds.transformLimits`` で設定する。

        ``setLimits(translateX=(0, 10), rotateZ=(-45, 90), scaleY=(None, 2))`` のように、チャンネルの名前
        (``translateX``〜``scaleZ`` のロング名)に ``(最小, 最大)`` を渡す。

        - 片側を ``None`` にすると、その側の制限を無効にする(値は変えない)。
        - 値全体を ``None`` にすると、両側の制限を無効にする。
        - 指定しないチャンネルは変えない。

        距離はcm、角度は ``unit`` の単位(既定は度)で指定し、Mayaの今のUIの単位に換算して渡す。
        すべての指定を確かめてから、1回の ``cmds.transformLimits`` で設定する。Undoが有効なら、1回のUndoで戻せる。
        OpenMayaで制限のアトリビュートを書いても速くならないため、fast引数は持たない。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 回転の数値の単位。既定の ``"deg"`` は度、``"rad"`` はラジアン(別名も使える)。
            **limits (tuple[float | None, float | None] | None): チャンネルの名前ごとの ``(最小, 最大)``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 対応していないチャンネルの名前の場合、値が2つの要素の並びでもNoneでもない場合、
                要素が数値でもNoneでもない場合、またはunitが文字列でもNoneでもない場合。
            ValueError: unitが対応していない単位の名前の場合。
            RuntimeError: ノードが無効な場合、またはMayaが設定を拒否した場合(最小が最大より大きい場合など)。
        """
        ...
    def _set_pivot_translation(self, value: Iterable[float], world_space: bool, kind: str, check: bool) -> None:
        """ピボットの姿勢の補正値を書き換える(``setPivot(pivotTranslate=True)`` の本体)。

        Args:
            value (Iterable[float]): cm単位のXYZの補正のベクトル。
            world_space (bool): 確かめ済みの空間。Trueならワールド空間。
            kind (str): rotateかscale。
            check (bool): Trueなら値が有限かと書き込めるかを先に確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 値やフラグの型が不正な場合。
            ValueError: kind・成分の数が不正な場合、check=Trueで値が有限でない場合、空間の変換が特異な場合。
            RuntimeError: ノードが無効な場合、ピボットか補正値の成分に書き込めない場合。
        """
        ...
    def _color_targets(self, to_shape: bool) -> list[DagNode]:
        """表示色を読み書きするノードを返す。

        Args:
            to_shape (bool): 確かめたto_shapeの指定。

        Returns:
            list[DagNode]: to_shapeがTrueなら直下の中間オブジェクトでないShape(無ければ自身)、Falseなら自身。
        """
        ...
    def _curve_shapes(self) -> list[Shape]:
        """直下の中間オブジェクトでないnurbsCurveのShapeを返す。bezierCurveなどの派生型は含めない。

        Returns:
            list[Shape]: DAGの子の順に並んだShape。
        """
        ...
    def _pivot_translation_basis(self, kind: str) -> om2.MMatrix:
        """補正チャンネルのベクトルをワールド空間へ換算するマトリクスを返す。

        Args:
            kind (str): 検証済みのrotateまたはscale。

        Returns:
            om2.MMatrix: 自身の回転・Jointのスケール補正・親空間のうち必要な成分。

        Raises:
            ValueError: 有効なスケール補正のinverseScaleに0がある場合。
        """
        ...
    def _local_matrix(self, matrix: Matrix | Iterable[float], ws: bool) -> Matrix:
        """setMatrixの入力を検証し、ローカル空間のマトリクスへ変換する。シーンは更新しない。

        Args:
            matrix (Matrix | Iterable[float]): 適用するマトリクス。
            ws (bool): 検証済みのワールド空間指定。Trueなら、このオブジェクトが持つDAGパスのexclusiveMatrixInverseを掛ける。

        Returns:
            Matrix: ローカル空間のマトリクス。

        Raises:
            TypeError: マトリクスでも数値の並びでもない場合。
            ValueError: マトリクスが不正(16個でない・有限でない値がある)、またはワールド指定時の親が反転不能な場合。
            RuntimeError: ノードが無効な場合。
        """
        ...
    @staticmethod
    def _detach_inputs(objects: Iterable[om2.MObject]) -> None:
        """削除しない上流のノードが、孤立したヒストリとして一緒に削除されないようにする。

        削除するノードの入力の接続を、先に外しておく。

        Args:
            objects (Iterable[om2.MObject]): 削除する予定のノード。

        Returns:
            None: 値を返さない。

        Note:
            APIで直接書き換えるので、Undoには記録しない。削除に使うmodifierとは別に、先に確定させる。
        """
        ...
    def _set_parent_fast(self, parent: Node | None, relative: bool, add: bool, *, validate_only: bool = ..., check: bool = ...) -> None:
        """対応しているTransformかだけを確かめて、APIで親を変える。

        Args:
            parent (Node | None): 新しい親。Noneならワールド。
            relative (bool): Trueなら、ローカルの変換を保つ。
            add (bool): Trueなら、今の親に加える。Trueには対応していない。
            validate_only (bool): Trueなら、すべてを先に確かめるためだけに使い、DAGは変えない
                (mlibの中では使わないが、複数のJointの親をまとめて変える利用側が、変える前に全部を確かめるために使う)。
            check (bool): Trueなら、親を変える前に、translate・rotate・scale・shearへ書き込めるかを確かめる。
                Falseでは確かめない(MFnTransformは、ロックや入力の接続がある成分を例外にせず飛ばす)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: parentがTransformでない場合。
            RuntimeError: リファレンス・ロック・循環・特異なマトリクスのために変えられない場合。
            NotImplementedError: Joint・インスタンス・親の追加の場合。
        """
        ...
    def _set_world_translation_at_once(self, value: Iterable[float]) -> bool:
        """回転ピボットをワールドの位置へ合わせる設定を、``cmds.xform`` の1回で行う。

        ワールドからローカルへの換算をMayaに任せる。回転ピボットとその移動がどちらも0のときだけ使う
        (0でないと、``xform`` は回転ピボットではなく原点を目標へ合わせるので、結果が変わる)。
        ``xform`` はロックや入力の接続がある成分を例外にせず飛ばすので、translateへ書き込めないときは使わない。

        Args:
            value (Iterable[float]): ワールド空間の位置。単位はcm。

        Returns:
            bool: 書き込んだらTrue。条件に合わない場合と、Mayaが拒否した場合は、何も書かずにFalse
                (呼び出し元が、これまでの計算と書き込みで処理する)。
        """
        ...
    def _write_local_matrix_fast(self, matrix: Matrix) -> bool:
        """ローカルのマトリクスをそのまま分解して、translate・rotate・scale・shearへOpenMayaで書く。

        fastの親の変更で、ワールドでの姿勢を保つために使う。Mayaの分解の結果をそのまま書くので、
        今の値に近い回転や、今の値と同じ符号のスケールは選ばない(姿勢は同じ)。rotateAxisは保つ。
        書き込めることは呼び出し元が確かめる。

        Args:
            matrix (Matrix): 新しいローカルのマトリクス。

        Returns:
            bool: 書き込んだらTrue。ピボットのどれかが0でない場合と、マトリクスが特異な場合は、
                何も書かずにFalse(呼び出し元が、ピボットを含めた計算で書く)。
        """
        ...
    def _require_not_own_descendant(self, target: Transform):
        """親にしようとするノードが、自身または自身の子孫でないことを確かめる。

        Mayaはこの場合 ``Not enough objects or values.`` などの原因が分かりにくいエラーになるため、
        変更の前に分かる文言で拒否する。インスタンスでも判定できるよう、targetの全パスの祖先を調べる。

        Args:
            target (Transform): 新しい親。

        Raises:
            RuntimeError: targetが自身、または自身の子孫の場合。
        """
        ...
    def _transform_fn(self) -> om2.MFnTransform:
        """保持するノードのMFnTransformを返す(作成は初回の1回だけ)。

        ローカルの値を読むたびに関数セットを作り直さないために覚えておく。値は覚えない。
        ノードが有効(:meth:`isValid`)であることを呼び出し側で確かめてから使う。

        Returns:
            om2.MFnTransform: このノードの関数セット。
        """
        ...
    def _static_value(self, name: str) -> tuple[float, ...] | object:
        """ノード型に組み込みの数値アトリビュートの内部単位の値を、Plugのオブジェクトを作らずに読む。

        ``getPlug(name).get()`` と同じ読取関数(距離cm・角度rad)をMPlugへ直接適用する。
        translate・rotate・scale・shearとピボットは、MFnTransformでまとめて読む。
        ただしJointの ``rotatePivot`` は、MFnTransformが0を返すため、アトリビュートの値ではなく0になる。
        コンパウンドアトリビュートは子の値のtuple、単一の値はその値を返す。計算の途中で何度も読む
        translate・ピボット等のために使い、値はキャッシュしない。ノードが無効な場合と
        読取関数を持たない型は、従来どおり ``getPlug(name).get()`` の結果・例外に委ねる。

        Args:
            name (str): 静的アトリビュートのロング名。

        Returns:
            tuple[float, ...] | object: コンパウンドアトリビュートなら子の値のtuple、それ以外は値。
        """
        ...
    def _inverse_scale_values(self):
        """jointの有効なinverseScaleを返す。joint以外では、大きさ1のスケールを返す。"""
        ...
    def _scale_channel_value(self, value: Iterable[float], ws: bool, shear: bool = ...) -> list[float]:
        """ワールドのscale/shear要求を、SSCを除いたチャンネル値へ変換する。

        Args:
            value (Iterable[float]): 3つの成分。scaleならXYZ、shearならXY・XZ・YZ。
            ws (bool): Trueならワールド空間、Falseならローカル空間。
            shear (bool): Trueならshear、Falseならscaleとして扱う。

        Returns:
            list[float]: 書き込むチャンネルの値。Fractionなどの実数もfloatにする。

        Raises:
            TypeError: valueが並びでない場合、または成分に数値以外がある場合。
            ValueError: 成分の数が3でない場合、または有限でない成分がある場合。
        """
        ...
    def _component_quaternion(self, name: str) -> om2.MQuaternion:
        """回転アトリビュートをQuaternionへ変換する。

        rotateはノードの回転順序、rotateAxis・jointOrient等はXYZで解釈する。

        Args:
            name (str): 回転アトリビュート名。

        Returns:
            om2.MQuaternion: 新しい回転値。
        """
        ...
    def _rotate_order(self) -> int:
        """ノードのrotateOrderをom2の回転順序の番号として取得する。

        Returns:
            int: 0(xyz)〜5(zyx)。om2.MEulerRotation.kXYZ〜kZYXと同じ番号。
        """
        ...
    def _require_pivots_writable(self, kinds: Iterable[str], preserve: bool) -> None:
        """変更するピボットと補償値の全成分が書き込めるか、更新前に検査する。

        Args:
            kinds (Iterable[str]): 検査するピボットの種類(rotate/scale)。
            preserve (bool): Trueなら補償値(rotatePivotTranslate等)も検査する。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: いずれかの成分がロック・入力接続・書込み不能の場合。
        """
        ...
    def _channel_state(self) -> tuple:
        """現在のscaleチャンネル値とrotateチャンネル値を内部単位で取得する。

        分解の解を現在のチャンネル値に近づけるための基準に使う。

        Returns:
            tuple: (scaleの3成分のtuple, rotateのom2.MEulerRotation)。rotateは
            ラジアンで、順序はノードのrotateOrder。ノードが無効なら
            ((1.0, 1.0, 1.0), XYZ順序の0回転)。
        """
        ...
    def _decompose_like_channels(self, matrix: Matrix, scale_reference: Iterable[float] | None = ...) -> tuple:
        """マトリクスを分解し、スケールの符号の組み合わせを基準のスケールへ揃える。

        om2.MTransformationMatrixの規約(行列式が負ならZが負)で分解してから、
        :func:`_match_scale_signs` で符号を揃える。基準はscale_reference (指定時)、
        次に現在のscaleチャンネル値の順に、行列式の符号と合う最初のもの。これにより
        scaleが(-1, 1, 1)のようなミラーのノードでも、取得・設定の往復でチャンネル値の
        符号と回転が保たれ、``setScale`` では要求した符号がそのまま入る。

        Args:
            matrix (Matrix): 分解するマトリクス。
            scale_reference (Iterable[float] | None): 最優先で符号を合わせるスケール
                (``setScale`` で要求した値)。Noneなら現在のscaleチャンネル値だけ。

        Returns:
            tuple: (translate(Translate), quaternion(om2.MQuaternion),
            scale(tuple), shear(tuple), reference(om2.MEulerRotation))。referenceは
            現在のrotateチャンネル値で、Eulerの解を選ぶ基準に使う。

        Raises:
            ValueError: マトリクスを分解できない場合(いずれかのスケール軸がゼロなど)。
        """
        ...
    def _replace_components(self, matrix: Matrix, rotate: Iterable[float] | EulerRotate | Quaternion | None = ..., scale: Iterable[float] | None = ..., shear: Iterable[float] | None = ...) -> Matrix:
        """マトリクスの回転・スケール・シアーの一部を置き換えた新しいマトリクスを返す。

        置き換えない成分は :meth:`_decompose_like_channels` の分解値(スケールの符号を
        現在のチャンネルへ揃えた値)を使う。平行移動はマトリクスの値をそのまま保つ。

        Args:
            matrix (Matrix): 元のマトリクス。
            rotate (Iterable[float] | EulerRotate | Quaternion | None): 新しい回転。
                3成分はXYZ順序のラジアン。Noneは現在の値。
            scale (Iterable[float] | None): 新しいスケール。Noneは現在の値。
            shear (Iterable[float] | None): 新しいシアー。Noneは現在の値。

        Returns:
            Matrix: 合成し直した新しいマトリクス。

        Raises:
            ValueError: 元のマトリクスを分解できない場合、または入力が不正な場合。
        """
        ...
    def _rotate_reference(self, reference: om2.MEulerRotation) -> om2.MEulerRotation:
        """:meth:`getRotate` がEulerの解を選ぶ基準を返す。

        transformではマトリクスの回転とrotateチャンネルが同じ回転(rotateAxisが0の場合)
        なので、現在のrotateチャンネル値をそのまま基準にする。

        Args:
            reference (om2.MEulerRotation): 現在のrotateチャンネル値。

        Returns:
            om2.MEulerRotation: 基準の回転(順序はノードのrotateOrder)。
        """
        ...
    def _channel_rotate(self, quaternion: om2.MQuaternion, reference: om2.MEulerRotation) -> om2.MEulerRotation:
        """ローカルマトリクスの回転を、rotateチャンネルへ書き込む値へ変換する。

        transformではrotateAxisを除いてrotateチャンネルの回転を求める。

        Args:
            quaternion (om2.MQuaternion): ローカルマトリクスの回転。
            reference (om2.MEulerRotation): 現在のrotateチャンネル値。

        Returns:
            om2.MEulerRotation: ノードのrotateOrderで表した、referenceに最も近い解。
        """
        ...
    def _set_rotate_axis_preserving_fast(self, rotation: om2.MEulerRotation) -> None:
        """rotateAxisとrotateをOpenMayaで補正し、現在の姿勢を保つ。

        Args:
            rotation (om2.MEulerRotation): rotateAxisへ設定するXYZ順の角度(rad)。

        Returns:
            None: 値を返さない。
        """
        ...
    def _quaternion_channel_values(self, value: om2.MQuaternion | Iterable[float], ws: bool, ra: bool, r: bool, jo: bool) -> tuple[str, om2.MEulerRotation]:
        """回転の指定から書込み先とEuler値だけを求め、シーンは変更しない。

        Args:
            value (om2.MQuaternion | Iterable[float]): 入力回転。
            ws (bool): 検証済みのワールド空間指定。
            ra (bool): 入力へrotateAxisを含めるか。
            r (bool): rotateを更新するか。
            jo (bool): jointOrientを含めるか。

        Returns:
            tuple[str, om2.MEulerRotation]: 書込み先名とrad単位の計算値。
        """
        ...
    def _apply_local_matrix(self, matrix: Matrix, scale_reference: Iterable[float] | None = ..., *, fast: bool = ..., check: bool = ...) -> None:
        """ローカルマトリクスの各成分をMayaアトリビュートへ適用する。

        マトリクスを1回だけ分解し、平行移動・回転・スケール・シアーのうち現在値と
        異なるものを順に書き込む(:meth:`_apply_channel_values`)。
        分解はom2.MTransformationMatrixの規約に、次の2点の選択を加えたもの。

        * スケールの符号の組み合わせは、行列式の符号が許す限りscale_reference
          (``setScale`` で要求した値)、次に現在のscaleチャンネルに揃える
          (:meth:`_decompose_like_channels`)。
        * 回転はノードのrotateOrderで表し、等価な解のうち現在のrotateチャンネル値に
          最も近いものを選ぶ(``om2.MEulerRotation.closestSolution``)。

        同じマトリクスの再適用で、不要なスケール符号や等価なEuler解の変化を避ける。
        計算値は距離cm・角度radで、書込みは共通のPlug処理へ委譲する。
        ピボット・rotateAxis・jointOrient・SSCの補正を含める。

        Args:
            matrix (Matrix): ローカル空間のマトリクス。
            scale_reference (Iterable[float] | None): 最優先で符号を合わせるスケール。
                Noneなら現在のscaleチャンネル値に合わせる。
            fast (bool): Trueなら各チャンネルをOpenMayaで更新する。
            check (bool): Trueなら、書き込む前に、書き込めるかを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: マトリクスを分解できない場合。
            RuntimeError: Mayaがアトリビュートの書き込みを拒否した場合。
        """
        ...
    def _apply_channel_values(self, values: dict[str, Iterable[float]], safe: bool = ..., *, fast: bool = ..., writable_checked: bool = ..., check: bool = ...) -> None:
        """計算済みの内部単位値のうち、現在値と異なるものだけを辞書の保持順に設定する。

        書込み値が現在のチャンネル値(内部単位)と完全に一致するチャンネルは書き込まない。
        書き込まないチャンネルはロック・接続されていても例外にせず、通知・Undoの記録も残らない。

        Args:
            values (dict[str, Iterable[float]]): チャンネル名と設定値。
            safe (bool): 書けない成分を残す。通常時は失敗を伝播する。
            fast (bool): 子のPlugへ渡す更新モード。
            writable_checked (bool): Trueなら、呼び出し元が4つのチャンネルへ書き込めることを確かめ済み。
                fastの書き込みで、確かめ直しを省く。
            check (bool): Trueなら、書き込む前に、書き込むすべてのチャンネルへ書き込めるかを確かめる
                (safe=Trueでは、書けない成分を残すため前もっては確かめない)。

        Returns:
            None: 値を返さない。
        """
        ...
    def _changed_channels(self, values: dict[str, Iterable[float]]) -> list[tuple[str, tuple]]:
        """書き込む値のうち、今のチャンネルの値と違うものを、辞書の保持順に返す。シーンは変えない。

        Args:
            values (dict[str, Iterable[float]]): チャンネル名と設定値(内部単位)。

        Returns:
            list[tuple[str, tuple]]: チャンネル名と、tupleにした設定値の組。
        """
        ...
    def _channel_equals(self, name: str, value: tuple | object) -> bool:
        """内部単位の書込み値が、チャンネルの現在値と完全に一致するかを返す。

        Args:
            name (str): 組み込みの数値アトリビュートのロング名。
            value (tuple | object): 書込み予定の値。コンパウンドアトリビュートは成分のtuple。

        Returns:
            bool: 成分数と各成分が完全に一致すればTrue。読取れない場合はFalse(書込みへ委ねる)。
        """
        ...
    def _write_channel_directly(self, name: str, value: Iterable[float], fast: bool) -> bool:
        """translate・rotate・scale・shearへ、Plugのオブジェクトを作らずに内部単位の3つの値を書く。

        通常は ``cmds.setAttr`` を1回呼び、fastはMPlugへ直接書く。書き込めるかは前もって確かめない。
        Mayaが拒否した場合(ロック・入力の接続)と、数値でない値の場合はFalseを返し、呼び出し元が
        これまでの書き込みで例外にする(fastでは、拒否された子より前の子は書かれている)。

        Args:
            name (str): チャンネル名。
            value (Iterable[float]): 3つの値。距離はcm、角度はラジアン。
            fast (bool): TrueならOpenMayaで直接更新する。

        Returns:
            bool: 書き込めたらTrue。
        """
        ...
    def _set_channel_value(self, name: str, value: Iterable[float], safe: bool = ..., *, fast: bool = ..., check: bool = ...) -> int | None:
        """内部単位のチャンネル値を、基底Plug.setへ渡す。

        Double3の回転変換を再実行せず、入力された順序の数値を使う。
        通常更新はMayaに従い、fastは接続済み入力への直接書込みを拒否する。
        参照取得・tuple化の失敗はsafeで抑制しない。

        Args:
            name (str): 設定するチャンネル名。
            value (Iterable[float]): 数値列。距離cm、角度rad。
            safe (bool): Plug.setに対応する書込み失敗を数えるか。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、書き込む前に、書き込めるかを確かめる。

        Returns:
            int | None: safe=FalseならNone。safe=Trueなら失敗の数(成功は0)。
                translate・rotate・scale・shearへ直接書けたときもNone。
        """
        ...
    def _matrix_channel_values(self, matrix: Matrix | om2.MMatrix, scale_reference: Iterable[float] | None = ...) -> dict[str, Translate | EulerRotate | Scale | Shear]:
        """マトリクスからtranslate/rotate/scale/shearの設定値を計算する。シーンは更新しない。

        Args:
            matrix (Matrix | om2.MMatrix): ローカル空間のマトリクス。
            scale_reference (Iterable[float] | None): 最優先でスケールの符号を合わせる値
                (:meth:`_decompose_like_channels` と同じ)。Noneなら今のscaleチャンネルの値に合わせる。

        Returns:
            dict[str, Translate | EulerRotate | Scale | Shear]: translate・rotate・scale・shearの値(距離はcm・角度はrad)。

        Raises:
            ValueError: マトリクスを分解できない場合。
        """
        ...
