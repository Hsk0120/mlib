"""Maya API 2.0のMPlugを、アトリビュートを扱うオブジェクトとして包む。"""

import math
import re
from contextlib import contextmanager, nullcontext
from functools import partial
from operator import methodcaller
from typing import TYPE_CHECKING

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds

from ..core.attributeType import (
    _convert_angles,
    _convert_times,
    _convert_units,
    _from_seconds,
    _leaf_unit_kind,
    _plain_angle_unit,
    _plain_time_unit,
    _reads_parent_with_cmds,
    _time_quantity,
    attributeType,
    is_internal_data_type,
    typed_data,
    value_reader,
)
from ..core.fastWrite import _ancestor_plugs, require_supported_type, set_attr, set_plug
from ..core.listMethods import _ListMethods
from ..core.nodeEdit import require_editable
from ..core.object import Object, _missing_member_message
from ..decorator import _edit_context, _pick_alias, _require_bool, _undo_recording, _validated_flags, undoChunk
from ..util import _UNSET, _angle_unit, _finite, _remove_namespaces, _require_number, _time_unit

if TYPE_CHECKING:
    from typing import Any, Callable, Dict, Literal, Optional, Union

    from ..nodes.node import Node

#: マルチアトリビュート全体へのset()を拒否するときの文言。
_MULTI_SET_MESSAGE = "マルチアトリビュート全体ではなく、マルチアトリビュートの要素へ設定してください"
#: マルチアトリビュート全体へのreset()を拒否するときの文言。
_MULTI_RESET_MESSAGE = "マルチアトリビュート全体ではなく、マルチアトリビュートの要素をリセットしてください"

#: アトリビュートパスの1区切り(``pnts[2]``、``pntx`` など)。アトリビュート名と、続く論理番号の並び。
_PLUG_PATH_TOKEN = re.compile(r"(\w+)((?:\[\d+\])*)\Z")

#: 区切り内の論理番号(``[2]`` の ``2``)。
_PLUG_PATH_INDEX = re.compile(r"\[(\d+)\]")

#: マルチアトリビュートの要素の論理番号の上限(``MPlug.logicalIndex()`` が返す符号付き32ビット整数の最大値)。
#: ``MPlug.elementByLogicalIndex()`` はこれを超える番号を黙って別の番号へ変換する
#: (``2147483648``〜``4294967295`` は負の番号、``4294967296`` は ``0``)ため、アトリビュートパスでは
#: 範囲外として扱う。
MAX_LOGICAL_INDEX = 2147483647

#: cmds.setAttrへ値をそのまま(型名付きで、長さ指定なし)渡せば済む、数値の並びのデータ型(doubleArrayなど)。
_SCALAR_ARRAY_TYPES = frozenset(("doubleArray", "floatArray", "Int32Array", "Int64Array"))

#: cmds.setAttrへ ``長さ, *値, type=...`` の形で渡す必要がある、並びのデータ型(stringArrayなど)。
_LENGTH_PREFIXED_ARRAY_TYPES = frozenset(("stringArray", "vectorArray", "floatVectorArray", "pointArray", "matrixArray", "componentList"))

#: ``cmds.getAttr`` で値を読める、typedアトリビュートのデータの種類。ほかの種類(mesh・nurbsSurfaceなどの形状のデータ、
#: Maya内部のdataPolyComponent・attributeAlias・polyFacesなど)は、cmdsでも値を表示できない。
_CMDS_READABLE_DATA = frozenset(
    (
        om2.MFnData.kString,
        om2.MFnData.kComponentList,
        om2.MFnData.kNumeric,
        om2.MFnData.kMatrix,
        om2.MFnData.kDoubleArray,
        om2.MFnData.kFloatArray,
        om2.MFnData.kIntArray,
        om2.MFnData.kStringArray,
        om2.MFnData.kPointArray,
        om2.MFnData.kVectorArray,
        om2.MFnData.kMatrixArray,
        om2.MFnData.kAny,
    )
)

#: ``MFnDependencyNode.attributeClass()`` が、ノードに無いアトリビュート(削除済みの動的アトリビュートなど)に返す値。
_INVALID_ATTRIBUTE = om2.MFnDependencyNode.kInvalidAttr

#: ``MFnDependencyNode.attributeClass()`` が、ノード型に組み込みの(静的な)アトリビュートに返す値。
_NORMAL_ATTRIBUTE = om2.MFnDependencyNode.kNormalAttr

#: set()の前に数値を換算する単位の種類(角度は度からrad、時間はフレームから秒)。
_BOTH_UNIT_KINDS = frozenset(("angle", "time"))


def _require_finite_value(value):
    """set()へ渡した値に、有限でない数値(NaN・無限大)が無いかを確かめる。

    数値、数値の並び(入れ子も含む)、om2のベクトル・点・オイラー回転・クォータニオン・マトリクスと
    単位付きの値を調べる。文字列・整数・bool・その他の値は調べない。

    Args:
        value (object): 書き込む値。

    Returns:
        None: 値を返さない。

    Raises:
        ValueError: 有限でない数値がある場合(文言にアトリビュート名は含めない)。
    """
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"valueは有限な数値で指定してください: {value}")
        return
    if isinstance(value, (om2.MAngle, om2.MDistance, om2.MTime)):
        _require_finite_value(float(value.value))
        return
    if isinstance(value, om2.MTransformationMatrix):
        value = value.asMatrix()
    if isinstance(value, (om2.MMatrix, om2.MFloatMatrix)):
        items = [value.getElement(row, column) for row in range(4) for column in range(4)]
    elif isinstance(value, (om2.MVector, om2.MFloatVector, om2.MEulerRotation)):
        items = (value.x, value.y, value.z)
    elif isinstance(value, (om2.MPoint, om2.MFloatPoint, om2.MQuaternion)):
        items = (value.x, value.y, value.z, value.w)
    elif isinstance(value, (list, tuple)):
        items = value
    else:
        return
    for item in items:
        if type(item) is float:
            # 数値だけの並び(よくある場合)は、要素ごとの呼び出しを省く。
            if not math.isfinite(item):
                raise ValueError(f"valueは有限な数値で指定してください: {item}")
        else:
            _require_finite_value(item)


def _instance_count(multi):
    """ワールド空間のマルチアトリビュートなら、持ち主のDAGノードのインスタンス数を返す。

    ``worldMatrix`` などのワールド空間のアトリビュートでは、インスタンス番号(0～インスタンス数-1)の
    要素を、評価の前でもあるものとして扱う(:class:`MultiPlug` と同じ決まり)。

    Args:
        multi (om2.MPlug): マルチアトリビュートのPlug。

    Returns:
        int: 間接的なインスタンスを含むインスタンス数。ワールド空間のアトリビュートでなければ0。
    """
    node = multi.node()
    if not node.hasFn(om2.MFn.kDagNode) or not om2.MFnAttribute(multi.attribute()).worldSpace:
        return 0
    return om2.MFnDagNode(node).instanceCount(True)


def _is_ramp(mplug):
    """マルチアトリビュートが、MRampAttributeで扱えるランプのアトリビュートか判定する。

    ランプは、位置・値・補間の3つの子を持つコンパウンドアトリビュートの、マルチアトリビュート。
    その形のものだけを ``om2.MRampAttribute`` で確かめる(ほかのマルチアトリビュートで例外の処理を走らせないため)。

    Args:
        mplug (om2.MPlug): マルチアトリビュート全体のPlug。

    Returns:
        bool: ランプのアトリビュートならTrue。
    """
    if not mplug.isCompound or mplug.numChildren() != 3:
        return False
    try:
        om2.MRampAttribute(mplug)
    except (TypeError, RuntimeError):
        return False
    return True


def _is_xform_matrix(mplug):
    """xformのデータを持つ ``xformMatrix`` (transformの派生か、dagPoseの要素)かを判定する。

    Mayaの型名はふつうのマトリクスと同じ ``"matrix"`` なので、ノードの型とアトリビュートの名前で選ぶ。

    Args:
        mplug (om2.MPlug): 型名が ``"matrix"`` のアトリビュートのPlug。

    Returns:
        bool: transform(jointを含む派生)かdagPoseの ``xformMatrix`` ならTrue。
    """
    node = mplug.node()
    if not (node.hasFn(om2.MFn.kTransform) or node.hasFn(om2.MFn.kDagPose)):
        return False
    return om2.MFnAttribute(mplug.attribute()).name == "xformMatrix"


def _attribute_class(fn, attribute_handle, attribute):
    """アトリビュートがノードにあるかと、静的なアトリビュートかを判定する。

    ``addAttr`` で足した動的アトリビュート(``addExtension`` で足した拡張アトリビュートを含む)は削除できる。
    削除したアトリビュートのMPlugで値を読み書きすると、Mayaが異常終了する。
    削除しても、UndoのためにアトリビュートのMObjectが残っている場合があり、``MObjectHandle.isValid()``
    だけでは判定できない。そのため、ノードの ``MFnDependencyNode.attributeClass()`` で確かめる
    (ノードに無いアトリビュートは ``kInvalidAttr``)。

    - 同じ名前で足し直したアトリビュートは、別のアトリビュートとして扱う。
    - Undoで削除を取り消したアトリビュートと、名前を変えたアトリビュートは、同じアトリビュートのまま。

    Args:
        fn (om2.MFnDependencyNode): ノードの関数セット。ノードが有効(削除されていない)であること。
        attribute_handle (om2.MObjectHandle): アトリビュートのMObjectのハンドル。
        attribute (om2.MObject): アトリビュートのMObject。

    Returns:
        int: ``MFnDependencyNode`` の ``kNormalAttr`` (静的アトリビュート)・``kLocalDynamicAttr``・
            ``kExtensionAttr``、またはノードに無いアトリビュートの ``kInvalidAttr``。
    """
    if not attribute_handle.isValid():
        return _INVALID_ATTRIBUTE
    return fn.attributeClass(attribute)


def _key_flags_to_ui(mplug, kwargs, unit, time_unit, ui_units):
    """setKeyframeのフラグの時刻と値を、Mayaが受け取るUIの単位へ換算する。

    Args:
        mplug (om2.MPlug): キーを打つアトリビュート。
        kwargs (dict): setKeyframeのフラグ。
        unit (str | None): 角度の値の単位。
        time_unit (str | None): 時刻と時間の値の単位。
        ui_units (bool): Trueなら値をUI単位のまま渡す。

    Returns:
        dict: 換算したフラグ(新しい辞書)。

    Raises:
        TypeError: 単位の型が不正、または秒の時刻に数値以外を指定した場合。
        ValueError: 単位名が不正、またはuiUnitsと単位の同時指定の場合。
    """
    _require_bool(ui_units, "uiUnits")
    if ui_units and (unit is not None):
        raise ValueError("unitはuiUnits=Trueと同時に指定できません")
    seconds = _time_unit(time_unit) == "sec"
    flags = dict(kwargs)
    if seconds:
        for flag in ("time", "t"):
            if flag in flags:
                flags[flag] = _frames_from_seconds(flags[flag])
    if ui_units:
        return flags
    angle = _angle_unit(unit)
    for flag in ("value", "v"):
        if flag not in flags or isinstance(flags[flag], bool) or not isinstance(flags[flag], (int, float)):
            continue
        attribute = mplug.attribute()
        if not attribute.hasFn(om2.MFn.kUnitAttribute):
            continue
        kind = om2.MFnUnitAttribute(attribute).unitType()
        value = float(flags[flag])
        if kind == om2.MFnUnitAttribute.kAngle:
            radians = value if angle == "rad" else math.radians(value)
            flags[flag] = om2.MAngle(radians).asUnits(om2.MAngle.uiUnit())
        elif kind == om2.MFnUnitAttribute.kDistance:
            flags[flag] = om2.MDistance(value).asUnits(om2.MDistance.uiUnit())
        elif kind == om2.MFnUnitAttribute.kTime and seconds:
            flags[flag] = om2.MTime(value, om2.MTime.kSeconds).asUnits(om2.MTime.uiUnit())
    return flags


def _move_key_flags(plug, time, time_offset, value_offset, unit, time_unit):
    """キーを動かす ``cmds.keyframe`` のフラグを作る(時刻の範囲・UI単位の移動量)。

    Args:
        plug (Plug): キーを動かすアトリビュート。
        time (float | Sequence[float] | None): 時刻、または両端を含む範囲。Noneは全キー。
        time_offset (float): 時刻の移動量。
        value_offset (float): 値の移動量(角度は度・距離はcm)。
        unit (str | None): 角度の単位。
        time_unit (str | None): 時刻の単位。

    Returns:
        dict: ``time``(指定時)・``timeChange``・``valueChange`` のフラグ。

    Raises:
        TypeError: 型が不正な場合。
        ValueError: 非有限値、または単位名が未対応の場合。
    """
    for name, offset in (("timeOffset", time_offset), ("valueOffset", value_offset)):
        _require_number(offset, name)
        if not math.isfinite(offset):
            raise ValueError(f"{name}は有限な数値で指定してください")
    flags = _cut_key_flags(time, time_unit)
    converted = _key_flags_to_ui(plug.mplug(), {"time": float(time_offset), "value": float(value_offset)}, unit, time_unit, ui_units=False)
    flags["timeChange"] = converted["time"]
    flags["valueChange"] = converted["value"]
    return flags


def _move_plug_keys(name, flags):
    """1つのアトリビュートのキーを相対移動する。

    範囲を省くと、キーが1つだけのカーブをMayaが動かさないため、全キーは番号で指定する。

    Args:
        name (str): アトリビュートの完全名。
        flags (dict): :func:`_move_key_flags` のフラグ。
    """
    flags = dict(flags)
    if "time" not in flags:
        count = cmds.keyframe(name, query=True, keyframeCount=True) or 0
        if not count:
            return
        flags["index"] = (0, count - 1)
    cmds.keyframe(name, edit=True, relative=True, **flags)


def _cut_key_flags(time, time_unit):
    """キーの削除範囲を ``cmds.cutKey`` のフラグへ変換する。

    Args:
        time (float | Sequence[float] | None): 時刻、または両端を含む範囲。Noneは全キー。
        time_unit (str | None): timeの単位。Noneと ``"frame"`` は現在のUIの時間単位でのフレーム、``"sec"`` は秒。

    Returns:
        dict: ``{"time": (start, end)}`` (UI時間単位のフレーム)。Noneなら空の辞書。

    Raises:
        TypeError: timeが数値・2つの数値の並び・None以外の場合。
        ValueError: 有限でない、または開始が終了より大きい場合。
    """
    unit = _time_unit(time_unit)
    if time is None:
        return {}
    values = tuple(time) if isinstance(time, (list, tuple)) else (time, time)
    if len(values) != 2:
        raise TypeError(f"timeは数値か(start, end)の数値の組で指定してください: {time}")
    for v in values:
        _require_number(v, "time")
    if not all(math.isfinite(v) for v in values):
        raise ValueError("timeは有限な数値で指定してください")
    if values[0] > values[1]:
        raise ValueError(f"timeの範囲のstartはend以下にしてください: {values}")
    if unit == "sec":
        values = _frames_from_seconds(values)
    return {"time": (float(values[0]), float(values[1]))}


def _key_tangent_flags(in_tangent_type, out_tangent_type):
    """接線の型の指定を確かめ、``cmds.keyTangent`` のフラグへ変換する。

    Args:
        in_tangent_type (str | None): 入力側の接線の型。Noneは変えない。
        out_tangent_type (str | None): 出力側の接線の型。Noneは変えない。

    Returns:
        dict[str, str]: ``inTangentType``・``outTangentType`` のフラグ(小文字)。

    Raises:
        ValueError: どちらもNoneの場合、対応していない接線の型の場合、またはfixedの場合。
    """
    # nodes.animCurveはplugsを参照するため、循環importを避けて関数内で読み込む。
    from ..nodes.animCurve import _TANGENT_TYPES

    flags = {}
    for key, value in (("inTangentType", in_tangent_type), ("outTangentType", out_tangent_type)):
        if value is None:
            continue
        if not isinstance(value, str) or value.lower() not in _TANGENT_TYPES or value.lower() == "fixed":
            raise ValueError(f"{key}は対応している接線の型(fixed以外)で指定してください: {value}")
        flags[key] = value.lower()
    if not flags:
        raise ValueError("inTangentTypeかoutTangentTypeを指定してください")
    return flags


def _frames_from_seconds(value):
    """setKeyframeのtimeへ渡す秒の数値(または数値の並び)を、現在のUIの時間単位でのフレームへ換算する。

    Args:
        value (float | Sequence[float]): 秒の時刻。tuple/listは範囲などの並びとして要素ごとに換算する。

    Returns:
        float | tuple[float, ...] | list[float]: フレームの時刻。並びは入力と同じ型で返す。

    Raises:
        TypeError: 数値・数値の並び以外(範囲の文字列など)の場合。
    """

    def convert(item):
        """秒の数値1つをフレームへ換算する。"""
        _require_number(item, "time")
        return om2.MTime(item, om2.MTime.kSeconds).asUnits(om2.MTime.uiUnit())

    if isinstance(value, (list, tuple)):
        return type(value)(convert(item) for item in value)
    return convert(value)


def _multi_element_exists(mplug):
    """Plug(と、途中のマルチアトリビュートの要素)がシーンにあるか判定する。

    マルチアトリビュートの要素は、すでにある論理番号(``getExistingArrayAttributeIndices()``。
    値を持つ要素と、接続された要素)に含まれていれば、あるものとする。値を読まないので、
    無い要素を作ってしまうことはない。

    Args:
        mplug (om2.MPlug): 判定するPlug。

    Returns:
        bool: Plugと、途中のすべてのマルチアトリビュートの要素があればTrue。
    """
    return all(current.logicalIndex() in current.array().getExistingArrayAttributeIndices() for current in _ancestor_plugs(mplug) if current.isElement)


class DeletedAttributeError(ValueError):
    """``deleteAttr`` で削除したアトリビュートのPlug・MPlugを、ノードを受け取る引数に渡した場合の例外。

    ノードは残っていてアトリビュートだけが削除されたPlug・MPlugを、そのノードとして扱うと、
    削除されたものを黙って受け付けてしまう。そのため、``Node._resolve_input``・``Node(...)``/``mlib.getNode``・
    ``Transform.addConstraint()`` のターゲットやコンストレイント先などでも例外にする。

    mlibのコマンド(``Object._input_name``)と同じく、``ValueError`` の派生クラス
    (クラスの親は1つにする決まりのため、``RuntimeError`` の派生ではない)。
    """


class MissingAttributeError(AttributeError):
    """指定した名前のアトリビュートが見つからない場合の例外。

    ``mlib.getPlug("node.nope")`` と ``node.getPlug("nope")`` のどちらもこの例外を送出する(文言は
    ``アトリビュートが見つかりません: <ノード名>.<アトリビュート名>``)。
    ``AttributeError`` の派生クラス(クラスの親は1つにする決まりのため、``RuntimeError`` の派生ではない)。
    ``node.nope`` のように書いた場合は、近い名前の候補を含む ``AttributeError`` を送出し、
    この例外を ``__cause__`` に入れる。
    """


class Plug(Object):
    """アトリビュートを扱うクラス。値・接続・状態(ロックなど)を扱う。

    このクラスのオブジェクトは、持ち主のノード(Node)と、MPlugを1つずつ持つ。

    名前を返すメソッドの規則(``pCube1.translateX``・``wm[0]`` の例):

    .. list-table::
       :header-rows: 1

       * - メソッド
         - 内容
         - 例
       * - :meth:`getName`
         - ``<ノードの最短名>.<ショート名のパス>``。論理番号を含む。表示・ログ向け
         - ``pCube1.tx``・``pCube1.wm[0]``
       * - ``getName(full=True)`` / ``str(plug)``
         - ``<ノードの一意名>.<ロング名のパス>``。エイリアスがあれば使う。Mayaコマンドへ渡す名前
         - ``pCube1.translateX``・``pCube1.worldMatrix[0]``
       * - :meth:`getAttributeName`
         - アトリビュート自身のロング名。ノード名・親・論理番号を含まない
         - ``translateX``・``worldMatrix``
       * - ``getAttributeName("short")``
         - アトリビュート自身のショート名。ノード名・親・論理番号を含まない
         - ``tx``・``wm``
       * - ``getAttributeName("nice")``
         - UI表示用の名前
         - ``Translate X``・``World Matrix``

    ノード名を除いたパスが必要な場合は ``plug.getName().partition(".")[2]`` (ショート名)、
    同じノードの別インスタンスへ移す場合は ``other.getPlug(plug.getName().partition(".")[2])`` とする
    (Mayaのノード名は ``.`` を含まない)。

    作られるオブジェクトのクラスは、マルチアトリビュート、登録した型、コンパウンドアトリビュートの順に選ぶ。
    取得するときに値は評価しない。generic/kAnyは基底のPlugのままにし、getのときに値を読み解く。
    通常の編集はUndoが有効なら記録する。fastがある操作では、fast=TrueならUndoなしで直接更新する。

    Mayaのコマンドへは、getName(full=True)で文字列にして渡す。名前は、名前の変更や親の変更に追従する。
    特にMultiPlugとコンパウンドアトリビュートのPlugは、cmdsが並びとして展開してしまうので、文字列にする必要がある。

    ノードや動的アトリビュートを削除すると、isValidはFalse、名前は空文字列になる。
    値の読み書き・接続の取得・子の取得はRuntimeErrorになる。削除をUndoすれば、再び有効になる。

    Examples:
        >>> plug = mlib.getPlug("pCube1.translateX")
        >>> plug.set(5.0)
        >>> plug.get()
        >>> plug.connectTo("pSphere1.translateX")
        >>> plug.setFlags(locked=True)
    """

    _registry = None  #: ルートの初期化が構築して注入する型登録表。
    #: get()が値を読む関数。初回のget()でアトリビュート定義から選ぶ(value_reader)。
    _reader: "Optional[Union[Callable[..., Any], Literal[False]]]" = None
    #: get()が数値を換算する単位の種類。初回のget()でアトリビュート定義から決める(_leaf_unit_kind)。
    _leaf_unit: "Optional[str]" = None
    _unit_kinds_cache = None  #: _unit_kinds()が初回にアトリビュート定義から決める、換算する単位の種類。
    _node: "Node"  #: プラグを所有するノードラッパー。
    _mplug: "om2.MPlug"  #: 保持するMPlug。
    _attribute: "om2.MObject"  #: アトリビュート定義のMObject。
    _attribute_handle: "om2.MObjectHandle"  #: アトリビュートの有効性の判定に使うハンドル。

    def __new__(cls, node, mplug):
        """作るオブジェクトのクラスを選ぶ。

        マルチアトリビュート・登録したアトリビュートの型・コンパウンドアトリビュートの順に調べる。

        - 登録した型との照合には、``cmds.getAttr(type=True)`` と同じ型名を使う。型名はアトリビュートの
          定義から求め(:func:`mlib.core.attributeType.attributeType`)、maya.cmdsへは問い合わせない。
          そのため、まだ無いマルチアトリビュートの要素のPlugを作っても、要素は作られない。
        - generic/kAnyは今の値を読まず、基底のPlugにする。
        - 型名が ``"matrix"`` でも、transform(jointを含む派生)とdagPoseの ``xformMatrix`` は、ノードの型と
          アトリビュートの名前で :class:`~mlib.plugs.xformMatrixPlug.XformMatrixPlug` にする。
        - マトリクスなどの値の型は、get()を呼んだときに読み解く。そのため、Plugを作るときや接続を調べるときに、
          クラスを選ぶためのDGの評価は起きない。値の型が変わっても、同じPlugを使い続けられる。

        Args:
            node (Node): Plugの持ち主のノード。
            mplug (om2.MPlug): 包むMaya API 2.0のPlug。

        Returns:
            Plug: 合った派生クラスのインスタンス。派生クラスから直接呼んだ場合は、そのクラスにする。

        Raises:
            RuntimeError: 次のどれかの場合。

                - ノードかアトリビュートが削除されている。削除されたPlugから要素・子・親のPlugを
                  取得した場合も含む(``Node.getPlug()`` と同じ決まり)。
                - 決まっていない(-1)論理番号を途中に含む(``cmp[-1].child`` や
                  ``inputTarget[-1].inputTargetGroup`` のような、maya.cmdsで扱えないPlug)。
                - MPlugの持ち主のノードがnodeと違う(静的アトリビュート・動的アトリビュートとも。
                  持ち主でないノードを渡した誤り)。
        """
        if cls is Plug:
            handle = node._handle
            if handle is None or not handle.isValid():
                raise RuntimeError("無効な(削除された)ノードのPlugは作成できません")
            if not mplug.isNull and mplug.node() != node._mobject:
                # 所有ノードではないnodeを渡した誤用。静的アトリビュートは同じ型の別ノードにも存在し
                # attributeClass()では検出できないため、MPlugの所有ノードと比べる。
                raise RuntimeError("MPlugが指定したノードのものではありません(持ち主のノードを渡してください)")
            attribute = mplug.attribute()
            attribute_handle = om2.MObjectHandle(attribute)
            attribute_class = _attribute_class(node._dependency_fn(), attribute_handle, attribute)
            if attribute_class == _INVALID_ATTRIBUTE:
                raise RuntimeError("削除されたアトリビュートのPlugは作成できません")
            if Plug._has_unresolved_index(mplug):
                raise RuntimeError(
                    f"マルチアトリビュートの要素の論理番号が未解決(-1)のPlugは作成できません: {mplug.partialName(False, True, True, True, False, True)}"
                )
            target = Plug._target_class(mplug)
            # 選んだクラスの__new__だけを呼び、__init__は呼び出し元(Plug(...))の1回に任せる。
            instance = target.__new__(target, node, mplug) if target is not cls else super().__new__(cls)
            # 静的アトリビュートかどうかの判定結果と、判定に使ったアトリビュートとハンドルを__init__へ
            # 引き継ぎ、判定と取得を繰り返さない(同じmplugのアトリビュートなので__init__で取り直す値と同じ)。
            instance._pending_static_attribute = (attribute_class == _NORMAL_ATTRIBUTE, attribute, attribute_handle)
            return instance
        return super().__new__(cls)

    def __init__(self, node, mplug):
        """持ち主のノードを共有し、MPlugのコピーと、アトリビュートが有効か調べるためのハンドルを持つ。

        MPlugをコピーしても、指す先はシーンの同じアトリビュートで、値を別に複製するわけではない。

        Args:
            node (Node): Plugの持ち主のノード。
            mplug (om2.MPlug): 包むMaya API 2.0のPlug。

        Returns:
            None: 値を返さない。
        """
        self._node = node
        self._mplug = om2.MPlug(mplug)
        self._identity_path = f".{mplug.partialName(includeNonMandatoryIndices=True, includeInstancedIndices=True)}"
        self._identity_hash = hash((hash(node), self._identity_path))
        # 静的アトリビュートは削除されない(ノードが有効な間は常に存在する)ため、判定は一度だけ行う。
        pending = vars(self).pop("_pending_static_attribute", None)
        if pending is not None:
            static, self._attribute, self._attribute_handle = pending
        else:
            attribute = self._attribute = self._mplug.attribute()
            # アトリビュートが破棄されたこと(Undoの対象から外れた削除)を検出するためのハンドル。
            self._attribute_handle = om2.MObjectHandle(attribute)
            handle = node._handle
            static = handle is not None and handle.isValid() and _attribute_class(node._dependency_fn(), self._attribute_handle, attribute) == _NORMAL_ATTRIBUTE
        self._static_attribute = static

    def __eq__(self, other):
        """同じアトリビュートを指しているか比べる。削除されたものには問い合わせず、Falseにする。

        Args:
            other: 比較・演算の相手。
        """
        if not isinstance(other, Plug):
            return NotImplemented
        if not (self._node.isAlive() and other._node.isAlive() and self._attribute_handle.isAlive() and other._attribute_handle.isAlive()):
            return False
        return self._identity_path == other._identity_path and self._mplug == other._mplug

    def __hash__(self):
        """作ったときのノードとアトリビュートのパスから求めた、変わらないハッシュ値を返す。"""
        return self._identity_hash

    def __repr__(self):
        """デバッグ用の表示を返す。クラス名と、ノード名を含むPlugの名前を表示する。

        クラス名は ``Plug``, ``MultiPlug``, ``CompoundPlug`` などの実際の型になる。そのため、
        マルチアトリビュート全体か、コンパウンドアトリビュートかを表示で見分けられる。

        Returns:
            str: ``MultiPlug('pma.input1D')`` のような文字列。ノードかアトリビュートが削除されていれば、
                ``<Plug invalid>`` のように、クラス名と無効であることを表示する。
        """
        cls = type(self).__name__
        name = self._full_name()
        if not name:
            return f"<{cls} invalid>"
        return f"{cls}({name!r})"

    def __rshift__(self, destination):
        """``self >> destination`` で、自身からdestinationへ接続する。

        :meth:`connectTo` の通常の処理と同じ。``a >> b.x`` は ``a >> (b.x)`` として評価される
        (属性の参照が演算子より先に行われる)。Undoに記録する通常の処理だけで、fastは無い。
        演算の結果として、接続先のPlugを返す。

        Args:
            destination (Plug | om2.MPlug | str): 接続先。マルチアトリビュート全体は受け付けない(空いている要素を選ぶには
                ``self.connectTo(multi, nextAvailable=True)`` を使う)。

        Returns:
            Plug: 実際の接続先(destinationから求めたPlug)。

        Raises:
            TypeError: destinationが対応していない型の場合。
            ValueError: 空文字列か空のMPlugを渡した場合。
            AttributeError: 文字列で渡した名前のアトリビュート(またはノード)が見つからない場合(``MissingAttributeError``)。
            RuntimeError: すでに同じ接続がある・すでに入力がある・ロックされている・Plugが無効な場合、
                またはマルチアトリビュート全体へ接続しようとした場合(:meth:`connect` と同じ)。
        """
        return self.connectTo(destination)

    def __lshift__(self, source):
        """``self << source`` で、sourceから自身へ接続する。

        :meth:`connect` の通常の処理と同じ。自身を返す。

        Args:
            source (Plug | om2.MPlug | str): 接続元。

        Returns:
            Plug: 自身。

        Raises:
            TypeError: sourceが対応していない型の場合。
            ValueError: 空文字列か空のMPlugを渡した場合。
            AttributeError: 文字列で渡した名前のアトリビュート(またはノード)が見つからない場合(``MissingAttributeError``)。
            RuntimeError: すでに同じ接続がある・すでに入力がある・ロックされている・Plugが無効な場合
                (:meth:`connect` と同じ)。
        """
        self.connect(source)
        return self

    def __floordiv__(self, destination):
        """``self // destination`` で、自身からdestinationへの直接の接続を切る。

        :meth:`disconnect` の通常の処理と同じ。destinationを返す。

        Args:
            destination (Plug | om2.MPlug | str): 接続先。

        Returns:
            Plug: destinationから求めた接続先のPlug。

        Raises:
            TypeError: destinationが対応していない型の場合。
            ValueError: 空文字列か空のMPlugを渡した場合。
            AttributeError: 文字列で渡した名前のアトリビュート(またはノード)が見つからない場合(``MissingAttributeError``)。
            RuntimeError: 自身からdestinationへの接続が無い場合、またはPlugが無効な場合。
        """
        destination = Plug._resolve_input(destination)
        destination.disconnect(self)
        return destination

    def __getattr__(self, name):
        """無いメソッドやアトリビュートを参照したとき、近い名前を案内するAttributeErrorにする。

        Args:
            name (str): 参照した名前。

        Raises:
            AttributeError: 常に送出する。``'Plug'にメソッド'<name>'はありません`` の形で、近い名前の
                メソッドと、maya.cmdsやほかのライブラリの名前に当たるmlibの書き方を案内する。
        """
        if name.startswith("_"):
            raise AttributeError(name)
        raise AttributeError(_missing_member_message(self, name))

    def getNode(self):
        """このPlugの持ち主のノードを取得する。

        Returns:
            Node: このオブジェクトが持っているノードそのもの。新しいオブジェクトは作らない。
        """
        return self._node

    def isValid(self, *, checkElementExists=False):
        """ノードとアトリビュートが有効か判定する。

        ロック・接続・アトリビュートの定義によって読み書きできるかどうかは判定しない。
        既定では、まだ作られていないマルチアトリビュートの要素(``multi[5]`` で取得しただけの要素)も
        ``True`` になる。``checkElementExists=True`` なら、自身と、上にあるマルチアトリビュートの要素が
        すべて実際にあることも確かめる。値の評価や要素の作成は行わない。

        Args:
            checkElementExists (bool): Trueなら、通るマルチアトリビュートの要素がすべて実在することも確かめる。既定はFalse。

        Returns:
            bool: ノードが有効で、アトリビュートがあれば ``True``
                (動的アトリビュートは ``deleteAttr`` で削除されることがある)。
                Undoでノードやアトリビュートが戻れば、再び ``True`` になる。
                ``checkElementExists=True`` では、まだ無い要素を通る場合に ``False``。

        Raises:
            TypeError: checkElementExistsがboolでない場合。
        """
        _require_bool(checkElementExists, "checkElementExists")
        handle = self._node._handle
        if handle is None or not handle.isValid() or not self._attribute_exists():
            return False
        if not checkElementExists:
            return True
        plug = self._mplug
        while plug.isChild or plug.isElement:
            if plug.isElement:
                index = plug.logicalIndex()
                plug = plug.array()
                if index not in plug.getExistingArrayAttributeIndices():
                    return False
            else:
                plug = plug.parent()
        return True

    def isInstancedAttribute(self):
        """DAGノードのインスタンス別アトリビュート定義か調べる。

        接続の有無や、現在インスタンス化されているかの判定ではない。

        Returns:
            bool: MFnDagNodeがインスタンス別の定義と判定すればTrue。非DAGノードはFalse。
        """
        self._require_valid()
        node = self._mplug.node()
        return node.hasFn(om2.MFn.kDagNode) and om2.MFnDagNode(node).isInstancedAttribute(self._mplug.attribute())

    def isExactlyEqual(self, other):
        """同じアトリビュートと同じネットワーク上のPlugか調べる。

        通常の==による参照先の比較に加え、MPlug.isExactlyEqualのネットワーク識別も比較する。
        API 2.0にこの照会がないMayaではNotImplementedError。

        Args:
            other (Plug): 比較するPlug。

        Returns:
            bool: Mayaが両者を完全に同じPlugと判定した場合はTrue。

        Raises:
            TypeError: otherがPlugでない場合。
            RuntimeError: どちらかのアトリビュートが無効な場合。
            NotImplementedError: このMayaのAPI 2.0が照会を提供しない場合。
        """
        if not isinstance(other, Plug):
            raise TypeError("otherはPlugで指定してください")
        self._require_valid()
        other._require_valid()
        if not hasattr(om2.MPlug, "isExactlyEqual"):
            raise NotImplementedError("このMayaのAPI 2.0はPlugの完全一致照会に対応していません")
        return self._mplug.isExactlyEqual(other._mplug)

    def getNumConnectedChildren(self):
        """接続を持つ直接の子アトリビュート数を取得する。

        コンパウンドアトリビュートでないPlug(子を持たないPlug)では0を返す。

        Returns:
            int: MPlug.numConnectedChildrenによる数。子孫の総数ではない。コンパウンドでなければ0。

        Raises:
            RuntimeError: アトリビュートが無効、またはMayaが照会を拒否した場合。
        """
        self._require_valid()
        mplug = self._mplug
        if not mplug.isCompound:
            return 0
        return mplug.numConnectedChildren()

    def getSetAttrCmds(self, *, valueSelector="all", useLongNames=False):
        """このPlugと子孫の値を設定するMELのsetAttr文を取得する。

        文は実行しない。Mayaが出力する単位・表記を保持するため、別のシーンへ適用する際は
        名前や単位を確認する。値の取得に伴ってDGが評価される場合がある。

        Args:
            valueSelector (str): all(全値)、nonDefault(非既定値)、changed(Mayaが変更ありと判定した値)。既定all。
            useLongNames (bool): Trueならアトリビュートの長名を使う。既定はFalse。

        Returns:
            list[str]: Mayaが生成したMEL文。出力対象がなければ空リスト。

        Raises:
            TypeError: 引数の型が不正な場合。
            ValueError: valueSelectorが未対応の場合。
            RuntimeError: Plugが無効、またはMayaが値の出力を拒否した場合。
        """
        if not isinstance(valueSelector, str):
            raise TypeError("valueSelectorは文字列で指定してください")
        selectors = {"all": om2.MPlug.kAll, "nonDefault": om2.MPlug.kNonDefault, "changed": om2.MPlug.kChanged}
        if valueSelector not in selectors:
            raise ValueError("valueSelectorはall・nonDefault・changedのいずれかで指定してください")
        _require_bool(useLongNames, "useLongNames")
        self._require_valid("MEL文の取得")
        return list(self.mplug().getSetAttrCmds(selectors[valueSelector], useLongNames))

    def getAttributeClass(self):
        """アトリビュート定義が標準・ローカル・拡張のどれに属するか取得する。

        Returns:
            int: MFnDependencyNodeのkNormalAttr・kLocalDynamicAttr・kExtensionAttr定数。

        Raises:
            RuntimeError: Plugが無効な場合。
        """
        self._require_valid("アトリビュート分類の取得")
        return self.getNode()._dependency_fn().attributeClass(self.mplug().attribute())

    def isNewAttribute(self):
        """現在のシーンで追加されたアトリビュートか調べる。

        リファレンス元で定義された追加アトリビュートと、読込後に追加されたものを区別する。

        Returns:
            bool: 現在のシーンで追加された定義ならTrue。

        Raises:
            RuntimeError: Plugが無効な場合。
        """
        self._require_valid("追加元の取得")
        return self.getNode()._dependency_fn().isNewAttribute(self.mplug().attribute())

    def mplug(self):
        """内部で持っているMPlugを、そのまま取得する。

        コピーは作らず、有効かどうかも確かめ直さない。

        Returns:
            om2.MPlug: 内部で持っているMPlug。アトリビュートの値を別に複製したものではない。
        """
        return self._mplug

    def getName(self, *, full=False, removeNamespace=False):
        """Plugの名前を取得する。

        既定は短い名前、``full=True`` ならmaya.cmdsで1つに決まる名前。
        既定は ``<Node.getName()>.<ショート名のパス>`` の形で、ノード名は重ならない範囲で最も短い名前になる。
        要素の論理番号は常に含む(``tt.wm[0]``・``bs.it[0].itg[3].tw[2]``)。エイリアスは使わない。
        表示やログ向けの短い書き方なので、Mayaのコマンドへ渡す名前には ``full=True`` を使う。
        ``node.getPlug(plug.getName().partition(".")[2])`` で同じPlugを取得し直せる。

        ``full=True`` では ``<Node.getName()の名前>.<アトリビュートのパス>`` の形で、アトリビュートの部分は
        ロング名と必要な論理番号を含み、エイリアスがあればそれを使う(``str(plug)`` と同じ)。
        ``removeNamespace=True`` なら、既定の名前のノードの部分からネームスペースを取り除く(``ns:ctrl.tx`` → ``ctrl.tx``)。
        ほかの名前のメソッドとの違いは :class:`Plug` の表を参照する。

        Args:
            full (bool): Trueなら、maya.cmdsで1つに決まる名前を返す。removeNamespaceとは同時に指定できない。既定はFalse。
            removeNamespace (bool): Trueなら、ノードの部分のネームスペースを取り除く。既定はFalse。

        Returns:
            str: Plugの名前。ノードかアトリビュートが削除されている場合は空文字列。

        Raises:
            TypeError: full・removeNamespaceがboolでない場合、または両方をTrueにした場合。
        """
        if full is not False or removeNamespace is not False:
            _require_bool(full, "full")
            _require_bool(removeNamespace, "removeNamespace")
            if full and removeNamespace:
                raise TypeError("full=TrueはremoveNamespaceと同時に指定できません")
            if full:
                return self._full_name()
        if not self.isValid():
            return ""
        partial = self._mplug.partialName(includeNodeName=False, includeNonMandatoryIndices=True, includeInstancedIndices=True, useLongNames=False)
        name = f"{self.getNode().getName()}.{partial}"
        return _remove_namespaces(name) if removeNamespace else name

    def getAttributeName(self, *, kind="long"):
        """アトリビュート自身の名前を取得する(``translateX``・``tx``・``Translate X``)。

        :meth:`getName` (``full=True`` を含む)と違い、ノード名・親のコンパウンドアトリビュート・要素の論理番号は
        含まない(アトリビュートの定義の名前)。``bs.it[0].itg[3].tw[2]`` なら ``targetWeights``。
        Plugのパスが必要なら :meth:`getName` (既定はショート名のパス、``full=True`` ならロング名のパス)を使う。
        無効なときは、空文字列を返す :meth:`getName` と違って例外にする。

        Args:
            kind (str): 名前の種類。``"long"``(既定。ロング名)・``"short"``(ショート名)・
                ``"nice"``(Attribute Editorなどに表示する名前。``translateX`` なら ``"Translate X"``)。

        Returns:
            str: アトリビュートの名前。要素の番号や階層は含まない。

        Raises:
            ValueError: kindが ``"long"``・``"short"``・``"nice"`` のどれでもない場合。
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        if kind not in ("long", "short", "nice"):
            raise ValueError(f"kindはlong・short・niceのいずれかで指定してください: {kind}")
        self._require_valid()
        if kind == "nice":
            return cmds.attributeName(self._full_name(), nice=True)
        fn = om2.MFnAttribute(self._mplug.attribute())
        return fn.name if kind == "long" else fn.shortName

    def setNiceName(self, name):
        """ローカルの追加アトリビュートにUI表示名を設定する。

        ロング名・ショート名・値・接続は変更しない。定義全体の変更なのでマルチ要素からは呼べない。
        cmds.addAttrでUndo可能に編集する。高速化する用途がないためfast引数は持たない。

        Args:
            name (str): 表示名。空文字列なら上書きを解除し、Mayaの既定の表示名へ戻す。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: nameが文字列以外、標準アトリビュート・マルチ要素・プロキシの場合。
            ValueError: nameにNUL文字を含む場合。
            RuntimeError: 対象が無効・ロック・参照ノードの場合、またはMayaが変更を拒否した場合。
        """
        if not isinstance(name, str):
            raise TypeError("nameはstrで指定してください")
        if "\x00" in name:
            raise ValueError("nameにNUL文字は指定できません")
        self._require_valid()
        require_editable(self._node.mnode())
        if self._static_attribute or any(plug.isElement for plug in _ancestor_plugs(self._mplug)) or self.isProxy():
            raise TypeError("表示名の変更は追加アトリビュートの定義にだけ対応しています")
        if self.isLocked():
            raise RuntimeError("ロックされたアトリビュートの表示名は変更できません")
        with _edit_context("mlibPlugSetNiceName", fast=False, single=True):
            cmds.addAttr(f"{self._node._full_name()}.{self.getAttributeName()}", edit=True, niceName=name)

    def getCategories(self):
        """アトリビュート定義に登録されたカテゴリ名を取得する。

        Returns:
            list[str]: Mayaの返す順のカテゴリ名。未登録なら空リスト。
                マルチ要素でも要素共通の定義を調べ、値の評価や要素の作成は行わない。

        Raises:
            RuntimeError: ノードかアトリビュートが無効な場合。
        """
        self._require_valid()
        return list(cmds.attributeQuery(self.getAttributeName(), node=self._node._full_name(), categories=True) or [])

    def getType(self):
        """アトリビュートのMayaでの型名を取得する。

        アトリビュートの定義から求め、値は評価しない。``cmds.getAttr(<Plugの名前>, type=True)`` と同じ型名
        (``doubleLinear``・``double3``・``matrix``・``string`` など)を返す。
        :meth:`Node.getType` がMayaのnodeType名を返すのと同じ考え方で、
        Pythonのクラスを調べるときは ``type(plug)`` を使う。

        Returns:
            str | None: 定義上のMayaの型名。マルチアトリビュート全体では、要素の型名。
                generic/kAnyなど、値によって型が決まるアトリビュートでは、値を評価せずにNoneを返す。
                値を取得したあとでもNoneのまま。

        Raises:
            RuntimeError: ノードまたはアトリビュートが無効な場合。
        """
        self._require_valid()
        return attributeType(self._mplug)

    def isMulti(self, *, element=False):
        """マルチアトリビュートか(``element=True`` なら、マルチアトリビュートの要素か)判定する。

        ``isMulti``/``isCompound`` はPlugの構造を見るだけなので、
        無効なPlug(:meth:`isValid` が ``False``)でも例外にしない。

        Args:
            element (bool): Trueなら、マルチアトリビュート全体かではなく、その要素(``multi[2]``)かを判定する。既定はFalse。

        Returns:
            bool: マルチアトリビュート全体のPlugなら ``True``。``element=True`` では、要素のPlugなら ``True``。

        Raises:
            TypeError: elementがboolでない場合。
        """
        _require_bool(element, "element")
        return self._mplug.isElement if element else self._mplug.isArray

    def isCompound(self, *, child=False):
        """コンパウンドアトリビュートか(``child=True`` なら、コンパウンドアトリビュートの子か)判定する。

        Args:
            child (bool): Trueなら、子を持つかではなく、コンパウンドアトリビュートの子(``translate`` の ``tx``)かを
                判定する。既定はFalse。

        Returns:
            bool: 子のPlugを持つなら ``True``。``child=True`` では、子のPlugなら ``True``。

        Raises:
            TypeError: childがboolでない場合。
        """
        _require_bool(child, "child")
        return self._mplug.isChild if child else self._mplug.isCompound

    def getParent(self, *, all=False, includeMulti=False):
        """コンパウンドアトリビュートの子なら、親のPlugを取得する。

        ``all=True`` なら、上にあるコンパウンドアトリビュートを近い順にすべて取得する。
        このときは、マルチアトリビュートの要素も通って上へたどる(``bs.it[0].itg[3].tw[2]`` なら
        ``bs.it[0].itg[3]``・``bs.it[0]``)。``all=False`` を繰り返した結果とは同じにならない
        (``bs.it[0].itg[3]`` はマルチアトリビュートの要素で、コンパウンドアトリビュートの子ではないので、
        ``getParent()`` は ``None``、``getParent(all=True)`` は ``bs.it[0]`` を返す)。

        Args:
            all (bool): Trueなら、上にあるコンパウンドアトリビュートをすべて返す。既定はFalseで、すぐ上の親だけ。
            includeMulti (bool): Trueなら、途中のマルチアトリビュート全体のPlugも含める。``all=True`` のときだけ指定できる。
                上の例では ``bs.it[0].itg[3].tw``・``bs.it[0].itg[3]``・``bs.it[0].itg``・``bs.it[0]``・``bs.it`` になる。既定はFalse。

        Returns:
            Plug | Plugs | None: 親のPlug。子でない場合は ``None``。
                ``all=True`` では、上にあるPlugを近い順に並べたPlugs(いちばん上のアトリビュートでは空)。

        Raises:
            TypeError: all・includeMultiがboolでない場合、または ``all=False`` で ``includeMulti=True`` を指定した場合。
            RuntimeError: ノードかアトリビュートが削除されている場合。子かどうかにかかわらず例外にする
                (削除されたMPlugは、子かどうかを正しく返さないため)。
        """
        _require_bool(all, "all")
        _require_bool(includeMulti, "includeMulti")
        if includeMulti and not all:
            raise TypeError("includeMultiはall=Trueのときだけ指定できます")
        self._require_valid()
        if not all:
            if not self._mplug.isChild:
                return None
            return Plug(self._node, self._mplug.parent())
        result = []
        mplug = self._mplug
        while mplug.isChild or mplug.isElement:
            if mplug.isElement:
                mplug = mplug.array()
                if includeMulti:
                    result.append(Plug(self._node, mplug))
                continue
            mplug = mplug.parent()
            result.append(Plug(self._node, mplug))
        return Plugs._from_plugs(result)

    def getMulti(self):
        """マルチアトリビュートの要素なら、マルチアトリビュート全体のPlugを取得する。

        Returns:
            MultiPlug | None: マルチアトリビュート全体のPlug。要素でない場合は ``None``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        if not self._mplug.isElement:
            return None
        return Plug(self._node, self._mplug.array())

    def getIndex(self):
        """マルチアトリビュートの要素の、論理番号を取得する。

        Returns:
            int: 要素の論理番号(``multi[index]`` のindex)。並びの上での位置ではない。

        Raises:
            TypeError: マルチアトリビュートの要素でない場合。
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        if not self._mplug.isElement:
            raise TypeError(f"getIndexにはマルチアトリビュートの要素が必要です: {self._full_name()}")
        return self._mplug.logicalIndex()

    def getSiblings(self):
        """コンパウンドアトリビュートの子であれば、同じ親を持つ他の子を取得する(``tx`` なら ``ty``・``tz``)。

        Returns:
            Plugs: 自身を除く兄弟の子を定義順に並べたリスト。子プラグでない場合は空の集まり。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        if not self._mplug.isChild:
            return Plugs._from_plugs([])
        parent = self._mplug.parent()
        siblings = (parent.child(index) for index in range(parent.numChildren()))
        return Plugs._from_plugs([Plug(self._node, mplug) for mplug in siblings if mplug != self._mplug])

    def getDescendants(self, *, maxDepth=None, leaves=False):
        """子アトリビュートと既存のマルチ要素を再帰的に取得する。

        自身を含めず、深さ優先で返す。子は定義順、要素は論理番号順。
        値を評価せず、未作成要素も作らない。空のマルチアトリビュートは末端に含めない。

        Args:
            maxDepth (int | None): たどる深さ。1は直接の子と要素、0は空。Noneは制限なし。既定はNone。
            leaves (bool): Trueなら子も要素も持たない定義のPlugだけを返す。
                深さの上限で打ち切った親は含めない。既定はFalse。

        Returns:
            Plugs: 保持順の新しい参照。値は読み取らない。

        Raises:
            TypeError: maxDepthが整数・None以外(boolを含む)、またはleavesがboolでない場合。
            ValueError: maxDepthが負の場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合。
        """
        _require_bool(leaves, "leaves")
        if maxDepth is not None:
            if isinstance(maxDepth, bool) or not isinstance(maxDepth, int):
                raise TypeError("maxDepthはintかNoneで指定してください")
            if maxDepth < 0:
                raise ValueError("maxDepthは0以上で指定してください")
        self._require_valid()
        result = []
        stack = [(self, 0)]
        while stack:
            plug, depth = stack.pop()
            branch = plug.isMulti() or plug.isCompound()
            if depth and (not leaves or not branch):
                result.append(plug)
            if maxDepth is not None and depth >= maxDepth:
                continue
            if plug.isMulti():
                children = plug.getElement()
            elif plug.isCompound():
                children = plug.getChildren()
            else:
                continue
            stack.extend((child, depth + 1) for child in reversed(list(children)))
        return Plugs._from_plugs(result)

    def isDirty(self):
        """アトリビュートのデータがdirtyか調べる。

        cmds.isDirtyのデータの状態を返す。値の評価は要求しない。

        Returns:
            bool: データが再評価を必要とする場合はTrue。

        Raises:
            RuntimeError: アトリビュートが無効な場合、またはMayaが照会を拒否した場合。
        """
        self._require_valid("状態の取得")
        return bool(cmds.isDirty(self._full_name(), datablock=True))

    def setDirty(self):
        """アトリビュートと依存先をdirtyにして再評価を要求する。

        cmds.dgdirtyを使う。値や接続を設定する操作ではなく、Undo対象ではない。
        fast引数は持たない(評価状態の変更をMayaのコマンドへ委譲するため)。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: アトリビュートが無効な場合、またはMayaが要求を拒否した場合。
        """
        self._require_valid("再評価の要求")
        cmds.dgdirty(self._full_name())

    def evaluate(self):
        """アトリビュートのDG評価を要求する。

        cmds.dgevalを使い、値は返さない。値も必要な場合はgetを使う。
        シミュレーションの順次再生を代替しない。Undo対象ではない。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: アトリビュートが無効な場合、またはMayaが評価を拒否した場合。
        """
        self._require_valid("評価の要求")
        cmds.dgeval(self._full_name())

    def getFlags(self):
        """アトリビュートの状態(ロック・keyable・Channel Box表示・Channel Boxに出ていないか)をまとめて取得する。

        :meth:`setFlags` と対になる。``plug.getFlags()["keyable"]`` のように1つだけ取り出して使える。

        - ``"locked"``: ロックされているか(:meth:`isLocked` と同じ)。
        - ``"keyable"``: キーを打てるか。``setAttr(keyable=...)`` でPlugごとに変えた設定を反映する
          (アトリビュートの定義の既定値だけを見る ``MFnAttribute.keyable`` とは違う)。
        - ``"channelBox"``: Channel Boxに表示するフラグ。keyableだから表示されている、という分は含まない。
        - ``"hidden"``: Channel Boxに出ていないか。keyableでもChannel Box表示でもなければ、出ていないとみなす。
          コンパウンドアトリビュート(``t`` など)は、Channel Boxに子(``tx`` など)が並ぶので、
          下の末端の子がすべて隠れている場合にTrueになる。
          ``addAttr(hidden=True)`` で付ける、アトリビュートの定義のhiddenフラグ(``cmds.attributeQuery(hidden=True)``)とは別のもの。

        Returns:
            dict[str, bool]: ``"locked"``・``"keyable"``・``"channelBox"``・``"hidden"`` をキーにした新しい辞書。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        mplug = self._mplug
        leaves = [child for child in self._compound_descendants() if not child.isCompound] or [mplug]
        return {
            "locked": mplug.isLocked,
            "keyable": mplug.isKeyable,
            "channelBox": mplug.isChannelBox,
            "hidden": not any(leaf.isKeyable or leaf.isChannelBox for leaf in leaves),
        }

    def setFlags(self, *, locked=None, keyable=None, channelBox=None, children=False, leaves=False, fast=False):
        """アトリビュートの状態(ロック・keyable・Channel Box表示)をまとめて変える。

        指定しなかった状態は変えない。今の状態は :meth:`getFlags` で取得する。
        Mayaの ``setAttr(keyable=..., channelBox=...)`` は、コンパウンドアトリビュートの親にだけ効く。
        子のkeyableやChannel Box表示は変わらない(ロックだけは、親のロックが子へ引き継がれる)。
        ``children=True`` なら、自身に続けて、コンパウンドアトリビュートの子(孫より下も)へ同じ状態を設定する。
        ``leaves=True`` なら、自身は変えずに、コンパウンドアトリビュートの末端の子だけへ設定する。
        どちらも、マルチアトリビュートの要素へは広げない。

        Mayaでは、keyableとChannel Box表示のフラグは同時にTrueにならない。``keyable=True`` はChannel Box表示のフラグを外し、
        ``channelBox=True`` はkeyableを外す(``channelBox=True`` だけを指定したときは ``keyable=False`` も指定したものとして扱う)。
        どちらの場合も、1回のUndoで元の2つの状態へ戻る。

        .. list-table::
           :header-rows: 1

           * - やりたいこと
             - 書き方
             - ``getFlags()["hidden"]``
           * - キーを打てる状態でChannel Boxに出す
             - ``setFlags(keyable=True)``
             - False
           * - キーを打てない状態でChannel Boxに出す
             - ``setFlags(channelBox=True)``
             - False
           * - Channel Boxから隠す
             - ``setFlags(keyable=False, channelBox=False)``
             - True

        ``translate`` のようなコンパウンドアトリビュートを子ごと出す・隠すときは ``children=True`` を足す。

        Args:
            locked (bool | None): ロックするかどうか。既定はNone。
            keyable (bool | None): キーを打てるかどうか。既定はNone。
            channelBox (bool | None): Channel Boxに表示するかどうか。キーを打てるアトリビュートは、Falseでも表示される。既定はNone。
            children (bool): Trueなら、コンパウンドアトリビュートの下の子にも同じ状態を設定する。
                既定はFalseで、自身だけを変える。leavesとは同時に指定できない。
            leaves (bool): Trueなら、コンパウンドアトリビュートの末端の子だけを設定し、自身(親)は変えない。
                コンパウンドアトリビュートでなければ自身を変える。既定はFalse。childrenとは同時に指定できない。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 状態がboolでもNoneでもない場合、children・leaves・fastがboolでない場合、
                またはchildrenとleavesを同時にTrueにした場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが更新を拒否した場合。
        """
        _require_bool(fast, "fast")
        _require_bool(children, "children")
        _require_bool(leaves, "leaves")
        if children and leaves:
            raise TypeError("childrenとleavesは同時に指定できません")
        flags = _validated_flags(locked, keyable, channelBox)
        if flags.get("channelBox") and "keyable" not in flags:
            flags["keyable"] = False
        self._require_valid()
        if not flags:
            return
        if leaves:
            targets = [mplug for mplug in self._compound_descendants() if not mplug.isCompound] or [self._mplug]
        else:
            targets = [self._mplug]
            if children:
                targets.extend(self._compound_descendants())
        if fast:
            for mplug in targets:
                for flag, value in flags.items():
                    setattr(mplug, {"lock": "isLocked", "keyable": "isKeyable", "channelBox": "isChannelBox"}[flag], value)
            return
        # MayaはkeyableをTrueにするとChannel Box表示のフラグを外すが、Undoでは戻さない。
        # 先にChannel Box表示を外す書き込みを分けて、Undoで元の2つの状態へ戻るようにする。
        clear_first = [bool(flags.get("keyable")) and mplug.isChannelBox for mplug in targets]
        # 自身だけの1回のsetAttrなら、チャンクを開かない。
        with undoChunk("mlibPlugSetFlags") if len(targets) > 1 or any(clear_first) else nullcontext():
            for mplug, clear in zip(targets, clear_first):
                name = self._full_name() if mplug is self._mplug else Plug(self._node, mplug)._full_name()
                if clear:
                    set_attr(name, channelBox=False, fast=False)
                set_attr(name, **flags, fast=False)

    def isConnected(self, other=None, *, source=True, destination=True):
        """指定した向きの、直接の接続があるか判定する。

        ``other`` を渡すと、そのPlugとつながっているかを判定する。
        子やマルチアトリビュートの要素に別々につながっている接続や、変換ノードの先の接続までは調べない。

        引数の名前は :meth:`getConnections` と同じで、調べる相手の側を表す
        (``source`` は入力元、``destination`` は出力先)。向きを取り違えやすいので注意する。

        - 入力がある(自身が接続先になっている)か: ``isConnected(destination=False)``
        - 出力がある(自身が接続元になっている)か: ``isConnected(source=False)``

        Args:
            other (Plug | om2.MPlug | str | None): 相手のPlug。文字列なら ``"node.attribute"`` の形のアトリビュート名。
                既定はNoneで、相手を決めずに接続があるかだけを調べる。
            source (bool): Trueなら、入力(接続元から入ってくる接続。otherを渡したときはotherから自身への接続)を調べる。既定はTrue。
            destination (bool): Trueなら、出力(接続先へ出ていく接続。otherを渡したときは自身からotherへの接続)を調べる。既定はTrue。

        Returns:
            bool: 指定した向きに接続があれば ``True``。両方Falseなら ``False``。

        Raises:
            TypeError: sourceかdestinationがboolでない場合。otherがPlug・MPlug・アトリビュート名・Noneのどれでもない場合、
                または文字列がアトリビュートを指していない場合。
            ValueError: otherが空文字列の場合、または空のMPlugの場合。
            AttributeError: 文字列で渡した名前のアトリビュート(またはノード)が見つからない場合(``MissingAttributeError``)。
            RuntimeError: ノードかアトリビュートが削除されている場合。
                otherの文字列が複数のアトリビュートに一致する場合や、
                otherのPlug・MPlugのノードかアトリビュートが削除されている場合も含む。
        """
        self._require_valid()
        _require_bool(source, "source")
        _require_bool(destination, "destination")
        if other is not None:
            other = Plug._resolve_input(other)
            other._require_valid()
            return any(connected == other.mplug() for connected in self._mplug.connectedTo(source, destination))
        if source and destination:
            return self._mplug.isConnected
        return (source and self._mplug.isDestination) or (destination and self._mplug.isSource)

    def isFromReferencedFile(self):
        """このPlugの接続が、リファレンスしたファイルの中で作られたものか判定する。

        ``MPlug.isFromReferencedFile`` と同じ。リファレンスのノードのアトリビュートでも、接続が無い場合や、
        読み込んだ側のシーンで作った接続ならFalseになる。
        ノードがリファレンスから来たものかは、:meth:`Node.isFromReferencedFile` で調べる。

        Returns:
            bool: リファレンスしたファイルで作られた接続の一部なら ``True``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        return self._mplug.isFromReferencedFile

    def isProxy(self):
        """プロキシアトリビュートか判定する。

        プロキシアトリビュートは、``addAttr(proxy=...)`` で作る、別のノードのアトリビュートの代わりになるもの。

        Returns:
            bool: プロキシアトリビュートなら ``True``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        return om2.MFnAttribute(self._mplug.attribute()).isProxyAttribute

    def getProxyMaster(self):
        """プロキシアトリビュートの元のアトリビュートを取得する。

        元は、``addAttr(proxy=...)`` で指定したアトリビュート。Mayaはプロキシを元からの入力の接続として
        持っているので、その接続元を返す。プロキシのプロキシでは、すぐ上の元(1段上のプロキシ)を返し、
        いちばん元まではたどらない(繰り返し呼べば、いちばん元に着く)。

        Returns:
            Plug | None: 元のアトリビュートのPlug。プロキシでない場合や、元との接続が切れている場合は ``None``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        if not self.isProxy():
            return None
        sources = self._mplug.connectedTo(True, False)
        if not sources or sources[0].isNull:
            return None
        return Plug(self._node_from_mplug(sources[0]), sources[0])

    def isSettable(self):
        """今、値を設定できるか判定する。

        Mayaのsettableの判定と同じ基準で、``maya.cmds.getAttr(settable=True)`` と同じ値を
        ``MPlug.isFreeToChange()`` で求める。自身・親・子のロックと、入力の接続を反映する。
        定義のwritableは判定に含めない(cmdsと同じく、``worldMatrix`` などの出力のアトリビュートもTrueになる)。
        値の型や範囲、実行時のエラーまで含めて、set()が成功することを保証するものではない。

        Returns:
            bool: 自身・親・子に、ロックも入力の接続も無ければ ``True``。

        Raises:
            RuntimeError: ノードまたはアトリビュートが無効な場合。
        """
        self._require_valid()
        # isFreeToChangeはenum(kFreeToChange == 0)を返すため、bool評価でなく比較で判定する。
        return self._mplug.isFreeToChange() == om2.MPlug.kFreeToChange

    def getRange(self, *, soft=False, unit=None, timeUnit=None, uiUnits=False):
        """アトリビュートの定義の最小値と最大値を取得する。

        数値は :meth:`get` と同じ決まりで返す。
        角度は度(``unit="rad"`` でラジアン)、距離はcm、時間は現在のUIの時間単位でのフレーム(``timeUnit="sec"`` で秒)、
        数値は ``float`` を返す(角度・距離・時間を ``MAngle``/``MDistance``/``MTime`` のまま返さない)。
        対象は、数値・角度・距離・時間のアトリビュートだけ。それ以外は ``(None, None)``。
        制限があるかどうかは、``None`` かどうかで判定する(``plug.getRange()[0] is not None``)。

        Args:
            soft (bool): Trueなら、ソフト最小値・ソフト最大値(UIスライダーの下限・上限)を返す。
                入力できる値そのものは制限しない値。既定はFalse。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 角度の単位。None(既定)と ``"deg"`` は度、``"rad"`` はラジアン(``"degree"`` などの別名も使える)。
                角度以外では使わない。uiUnits=Trueとは同時に指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): 時間の単位。None(既定)と ``"frame"`` は現在のUIの時間単位でのフレーム、
                ``"sec"`` は秒(``"frames"`` / ``"seconds"`` などの別名も使える)。時間以外では使わない。
                uiUnits=Trueとは同時に指定できない。
            uiUnits (bool): Trueなら、現在のUIの単位(UIの角度・距離の単位)の数値で返す。既定はFalse。

        Returns:
            tuple[float | tuple[float, ...] | None, float | tuple[float, ...] | None]: ``(最小値, 最大値)``。
                制限が無い側と、対応しないアトリビュート型では ``None``。数値のコンパウンドアトリビュートは子ごとのtuple。

        Raises:
            TypeError: soft・uiUnitsがboolでない場合、またはunit・timeUnitが文字列でもNoneでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合。
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        _require_bool(soft, "soft")
        _require_bool(uiUnits, "uiUnits")
        angle_unit = _plain_angle_unit(unit, uiUnits) if unit is not None or uiUnits else "deg"
        time_unit = _plain_time_unit(timeUnit, uiUnits) if timeUnit is not None or uiUnits else "frame"
        fn = self._range_attribute_fn()
        if fn is None:
            return (None, None)
        sides = ((fn.hasSoftMin, fn.getSoftMin), (fn.hasSoftMax, fn.getSoftMax)) if soft else ((fn.hasMin, fn.getMin), (fn.hasMax, fn.getMax))
        low, high = (self._plain_range_value(getter(), angle_unit, uiUnits, time_unit) if has() else None for has, getter in sides)
        return (low, high)

    def setRange(self, minimum=_UNSET, maximum=_UNSET, *, soft=False, unit="deg", timeUnit="frame"):
        """動的アトリビュートの定義の最小値・最大値を設定する。

        ``cmds.addAttr(edit=True, minValue=..., maxValue=...)`` と同じ。現在の値そのものは変えない。
        **省略した側は変えず、Noneを渡した側は制限を外す** (もともと制限が無い側へのNoneは何も変えない)
        (``setRange(0)`` は最小値だけを0にし、``setRange(0, None)`` は最小値を0にして最大値の制限を外す。
        最大値だけなら ``setRange(maximum=10)``)。
        値の単位は :meth:`Node.addAttr` の ``minValue`` と同じ。

        - 角度は ``unit`` の単位で、既定は度。
        - 距離はcm。
        - 時間は ``timeUnit`` の単位で、既定は現在のUIの時間単位でのフレーム。
        - ``om2.MAngle`` などの単位付きの値は、そのまま使う。

        アトリビュートの定義を変えるので、マルチアトリビュートの要素では全要素に効く。
        1回の ``cmds.addAttr`` で更新し、Undoが有効なら1回のUndoで戻せる
        (Noneで制限を外した側だけは、MayaのUndoでは制限が戻らない)。
        fast引数は無い(addAttr -eは1回が十数µsで、OpenMayaにしても差が小さいため)。

        Args:
            minimum (float | om2.MAngle | om2.MDistance | om2.MTime | None): 最小値。Noneは制限を外す。省略した側は変えない。
            maximum (float | om2.MAngle | om2.MDistance | om2.MTime | None): 最大値。Noneは制限を外す。省略した側は変えない。
            soft (bool): Trueなら、ソフト最小値・ソフト最大値(UIスライダーの下限・上限)を設定する。既定はFalse。
                Mayaにはソフトリミットを消す手段が無いので、Noneは渡せない。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 角度の数値の単位。既定は ``"deg"`` で度、``"rad"`` はラジアン。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 時間の数値の単位。既定は ``"frame"`` で現在のUIの時間単位でのフレーム、
                ``"sec"`` は秒。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 次のどれかの場合。minimumとmaximumの両方を省略した。softがboolでない。
                静的な(ノードの型に組み込みの)アトリビュート。数値・単位の型でないアトリビュート。
                コンパウンドアトリビュート。両方を指定したときのマルチアトリビュート全体。
                値が数値・単位付きの値・Noneのどれでもない。unit・timeUnitが文字列でもNoneでもない。
            ValueError: unit・timeUnitが対応していない単位名の場合、値が有限でない場合、最小値が最大値より大きい場合、
                または片側だけを指定して、設定済みの反対側と矛盾する場合
                (Mayaは逆になった範囲を警告だけで無視するので、何も変えずに例外にする。ソフトリミットの片側は確かめない)。
            RuntimeError: ノードまたはアトリビュートが無効な場合、またはMayaが変更を拒否した場合。
            NotImplementedError: ``soft=True`` でNoneを渡した場合。変更前に拒否する。
        """
        _require_bool(soft, "soft")
        if minimum is _UNSET and maximum is _UNSET:
            raise TypeError("setRangeにはminimumかmaximumを指定してください")
        angle_unit = _angle_unit(unit)
        time_unit = _time_unit(timeUnit)
        fn = self._range_attribute_fn()
        if self._static_attribute:
            raise TypeError(f"setRangeは動的アトリビュートだけに対応しています: {self._full_name()}")
        if fn is None:
            raise TypeError(f"setRangeには数値か単位付きのアトリビュートが必要です: {self._full_name()}")
        both = minimum is not _UNSET and maximum is not _UNSET
        # double3などのコンパウンドは、片側だけでもMayaが警告だけを出して何も変えない。
        if self.isCompound() or (both and self.isMulti()):
            raise TypeError("単一の数値か単位付きの動的アトリビュートを指定してください")
        if soft and (minimum is None or maximum is None):
            raise NotImplementedError("setRange(soft=True)はNoneに対応していません: Mayaはソフトリミットを削除できません")
        options: Dict[str, Any] = {}
        numbers = {}
        for side, value in (("Min", minimum), ("Max", maximum)):
            if value is _UNSET:
                continue
            if value is None:
                # 制限の無い側へhasMinValue=Falseを渡すと、Mayaは逆に0の制限を作るので、制限のある側だけ外す。
                if fn.hasMin() if side == "Min" else fn.hasMax():
                    options[f"has{side}Value"] = False
                continue
            number = self._range_input(fn, value, angle_unit, "setRange", time_unit)
            _finite(number, "minimum" if side == "Min" else "maximum")
            numbers[side] = number
            flag = f"soft{side}" if soft else side.lower()
            options[f"{flag}Value"] = number
        if both:
            if len(numbers) == 2 and numbers["Min"] > numbers["Max"]:
                raise ValueError("minimumはmaximum以下で指定してください")
        elif not soft:
            self._require_range_order(fn, numbers, angle_unit, time_unit)
        if not options:
            # 制限の無い側へNoneを渡しただけなら、変えるものが無い。
            return
        name = f"{self._node._full_name()}.{om2.MFnAttribute(self._attribute).name}"
        cmds.addAttr(name, edit=True, **options)

    def getDefault(self, *, unit=None, timeUnit=None, uiUnits=False):
        """アトリビュートの既定値を取得する。

        数値は :meth:`get` と同じ決まりで返す。
        角度は度(``unit="rad"`` でラジアン)、距離はcm、時間は現在のUIの時間単位でのフレーム(``timeUnit="sec"`` で秒)、
        数値は ``float``/``bool``/``int``、enumは ``int`` を返す。
        scale・double3・float3のような数値のコンパウンドアトリビュートは、子の既定値の ``tuple``
        (例 ``(1.0, 1.0, 1.0)``)を返す。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 角度の単位。None(既定)と ``"deg"`` は度、``"rad"`` はラジアン(``"degree"`` などの別名も使える)。
                角度以外では使わない。uiUnits=Trueとは同時に指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): 時間の単位。None(既定)と ``"frame"`` は現在のUIの時間単位でのフレーム、
                ``"sec"`` は秒(``"frames"`` / ``"seconds"`` などの別名も使える)。時間以外では使わない。
                uiUnits=Trueとは同時に指定できない。
            uiUnits (bool): Trueなら現在のUI単位(UIの角度・距離の単位)の数値で返す
                (コンパウンドアトリビュートは子ごとに換算したtuple)。既定はFalse。

        Returns:
            object | None: 既定値。対応しないアトリビュート型(文字列・message・マトリクス・
                数値以外の汎用のコンパウンドアトリビュートなど)では ``None``。

        Raises:
            TypeError: uiUnitsがboolでない場合、またはunit・timeUnitが文字列でもNoneでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合。
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        _require_bool(uiUnits, "uiUnits")
        angle_unit = _plain_angle_unit(unit, uiUnits) if unit is not None or uiUnits else "deg"
        time_unit = _plain_time_unit(timeUnit, uiUnits) if timeUnit is not None or uiUnits else "frame"
        value = self._raw_default()
        if value is None or (isinstance(value, int) and self._mplug.attribute().hasFn(om2.MFn.kEnumAttribute)):
            return value
        return self._plain_range_value(value, angle_unit, uiUnits, time_unit)

    def setDefault(self, value, *, unit=None, uiUnits=False, fast=False):
        """追加アトリビュートの既定値を変更する。

        現在値と接続は変更しない。
        非参照ノードの単一の数値・bool・enum・角度・距離に対応する。
        未取得の現在値が新しい既定値へ追従しないよう、変更前にget()で値を評価する。
        通常はcmds.addAttrを使うが、Maya 2022～2027ではUndoすると変更前の既定値ではなく0になる。
        Redoは指定値へ戻す。元の既定値を復元するUndoは保証しない。

        Args:
            value (bool | int | float | om2.MAngle | om2.MDistance): 新しい既定値。
                角度は度、距離はcm。単位付きの値は自身の単位を使う。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 角度の数値の単位(deg/rad)。None(既定)は度。uiUnits=Trueとは同時に指定できない。
            uiUnits (bool): Trueなら角度・距離の数値を現在のUI単位(``currentUnit -angle``・``-linear``)として扱う。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。Undo設定は変更しない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 対象が未対応の型・マルチ・コンパウンド・子・プロキシ、または入力の型が不正な場合。
            ValueError: 数値が有限でない、範囲外、enumの欠番、または単位が不正な場合。
            RuntimeError: 対象が無効・ロック・参照ノードの場合、またはMayaが変更を拒否した場合。
        """
        _require_bool(fast, "fast")
        _require_bool(uiUnits, "uiUnits")
        self._require_valid()
        require_editable(self._node.mnode())
        plug = self._mplug
        if self._static_attribute or plug.isArray or plug.isElement or plug.isCompound or plug.isChild or self.isProxy():
            raise TypeError("既定値の変更は単一の追加アトリビュートだけに対応しています")
        if self.isLocked():
            raise RuntimeError("ロックされたアトリビュートの既定値は変更できません")
        attr = plug.attribute()
        angle_unit = _plain_angle_unit(unit, uiUnits)
        if attr.hasFn(om2.MFn.kEnumAttribute):
            fn = om2.MFnEnumAttribute(attr)
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError("enumの既定値はintで指定してください")
            self._enum_field_name(attr, value)
            number = value
        else:
            fn = self._range_attribute_fn()
            if fn is None:
                raise TypeError("この型の既定値変更には対応していません")
            if isinstance(fn, om2.MFnUnitAttribute):
                if fn.unitType() == om2.MFnUnitAttribute.kTime:
                    raise TypeError("時間型の既定値変更には対応していません")
                if uiUnits and isinstance(value, (int, float)) and not isinstance(value, bool):
                    if fn.unitType() == om2.MFnUnitAttribute.kDistance:
                        value = om2.MDistance(value, om2.MDistance.uiUnit())
                    elif fn.unitType() == om2.MFnUnitAttribute.kAngle:
                        value = om2.MAngle(value, om2.MAngle.uiUnit())
                number = self._range_input(fn, value, angle_unit, "setDefault")
            elif fn.numericType() == om2.MFnNumericData.kBoolean:
                _require_bool(value, "value")
                number = value
            else:
                number = self._range_input(fn, value, angle_unit, "setDefault")
                limits = {om2.MFnNumericData.kByte: (0, 255), om2.MFnNumericData.kShort: (-32768, 32767), om2.MFnNumericData.kInt: (-2147483648, 2147483647)}
                if fn.numericType() in limits:
                    if isinstance(value, bool) or not isinstance(value, int):
                        raise TypeError("整数型の既定値はintで指定してください")
                    lower, upper = limits[fn.numericType()]
                    if not lower <= value <= upper:
                        raise ValueError("既定値が整数型の範囲外です")
                    number = value
                elif fn.numericType() not in (om2.MFnNumericData.kFloat, om2.MFnNumericData.kDouble):
                    raise TypeError("この数値型の既定値変更には対応していません")
                if fn.numericType() == om2.MFnNumericData.kFloat and abs(number) > 3.4028234663852886e38:
                    raise ValueError("既定値がfloat型の範囲外です")
            if not math.isfinite(number):
                raise ValueError("既定値は有限の数値で指定してください")
            if fn.hasMin() and number < self._range_input(fn, fn.getMin(), angle_unit, "setDefault"):
                raise ValueError("既定値が最小値を下回っています")
            if fn.hasMax() and number > self._range_input(fn, fn.getMax(), angle_unit, "setDefault"):
                raise ValueError("既定値が最大値を上回っています")
        # 未評価の値は定義の既定値を参照するため、変更前に現在値を取得する。
        self.get()
        if fast:
            if isinstance(fn, om2.MFnUnitAttribute):
                number = (
                    om2.MAngle(number, om2.MAngle.kRadians)
                    if fn.unitType() == om2.MFnUnitAttribute.kAngle
                    else om2.MDistance(number, om2.MDistance.kCentimeters)
                )
            fn.default = number
        else:
            # addAttrは1コマンド。既定値のUndoにあるMaya標準の制限は補償しない。
            cmds.addAttr(self._full_name(), edit=True, defaultValue=number)

    def isDefaultValue(self):
        """今の値が、アトリビュートの定義の既定値と同じか判定する(``MPlug.isDefaultValue``)。

        値を評価して比べる。入力の接続があるアトリビュートは、接続元から評価した値で判定する。
        コンパウンドアトリビュートは、子がすべて既定値ならTrue。

        Returns:
            bool: 既定値なら ``True``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        return self._mplug.isDefaultValue()

    def getAlias(self):
        """このPlugに設定されているエイリアス名を取得する。

        Returns:
            str | None: エイリアス名。設定されていない場合は ``None``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        return self._node._dependency_fn().plugsAlias(self._mplug) or None

    def setAlias(self, name=None, *, skipExisting=False, fast=False):
        """エイリアス(別名)を設定する。

        解除もできる。

        Args:
            name (str | None): エイリアス名。Noneか空文字列なら解除する。既定はNone。
            skipExisting (bool): Trueなら、すでに目的の状態のときは何もしない。既定はFalse。自身がすでに同じエイリアスを持っていれば、何も変えない(何度実行してもよい)。ほかのアトリビュートが使っているエイリアスは、既定と同じく例外にする。Falseでは、同じエイリアスを設定し直してもMayaのエラー(RuntimeError)になる。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。対応していない操作は、更新する前に拒否する。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: skipExisting・fastがboolでない場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaがエイリアスを拒否した場合。
        """
        _require_bool(fast, "fast")
        _require_bool(skipExisting, "skipExisting")
        with nullcontext() if fast else undoChunk("mlibPlugSetAlias"):
            self._require_valid()
            if skipExisting and name and self.getNode()._dependency_fn().plugsAlias(self._mplug) == name:
                return
            if fast:
                fn = self.getNode()._dependency_fn()
                alias = name or fn.plugsAlias(self._mplug)
                if alias:
                    fn.setAlias(alias, self._mplug.partialName(useLongNames=True), self._mplug, bool(name))
            elif name:
                cmds.aliasAttr(name, self._full_name())
            elif cmds.aliasAttr(self._full_name(), query=True):
                cmds.aliasAttr(self._full_name(), remove=True)

    def setKey(self, *, unit=None, timeUnit=None, uiUnits=False, **kwargs):
        """このアトリビュートにキーを打つ。

        ``value`` / ``v`` は、:meth:`get` と同じ決まりの数値(角度は度、距離はcm、時間はフレーム)で受け取る。
        fast引数は無い。時間の大半はキーの確認とカーブの取得にかかり、OpenMayaで書いても速くならないため。
        カーブへ直接キーを打つときは、:meth:`AnimCurve.addKey <mlib.nodes.animCurve.AnimCurve.addKey>` の ``fast`` を使う。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 角度のvalueの単位。None(既定)と ``"deg"`` は度、``"rad"`` はラジアン。
                角度以外のアトリビュートでは使わない。uiUnits=Trueとは同時に指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): ``time`` / ``t`` と、時間のアトリビュートのvalueの単位。None(既定)と ``"frame"`` は
                現在のUIの時間単位でのフレーム(setKeyframeと同じ)、``"sec"`` / ``"second"`` / ``"seconds"`` は秒。
                ``"sec"`` では、timeに数値か数値の並びだけを受け付け、setKeyframeへ渡す前にフレームへ換算する。
            uiUnits (bool): Trueなら、valueを現在のUIの単位(UIの角度・距離の単位)の数値で受け取る。既定はFalse。
            **kwargs: MayaのsetKeyframeのフラグ(``time``・``value``・``inTangentType`` など)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: unit・timeUnitが文字列でもNoneでもない場合、uiUnitsがboolでない場合、
                または ``timeUnit="sec"`` で、time/tに数値でも数値の並びでもないもの
                (``"1:10"`` のような範囲の文字列など)を指定した場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合。
            RuntimeError: ノードかアトリビュートが削除されている場合、またはMayaがキーの設定を拒否した場合。
        """
        kwargs = _key_flags_to_ui(self._mplug, kwargs, unit, timeUnit, uiUnits)
        # setKeyframeの1回だけなので、チャンクを開かない。
        self._require_valid()
        cmds.setKeyframe(self._full_name(), **kwargs)

    def removeKey(self, *, time=None, timeUnit="frame"):
        """このアトリビュートのキーを削除する。

        ``cmds.cutKey(plug, time=..., clear=True)`` と同じ。キーのクリップボードは変えない。
        すべてのキーを削除すると、Mayaと同じく、空になったカーブも削除される(アトリビュートは最後の値のまま)。
        カーブを直接操作するときは ``AnimCurve.getKeyframes(...)`` が返す :meth:`Keyframes.delete <mlib.common.keyframe.Keyframes.delete>` を使う。
        fast引数は無い(OpenMayaでキーを1つずつ消す方が、cmds.cutKeyより遅いため)。

        Args:
            time (float | Sequence[float] | None): 削除する時刻、または両端を含む範囲 ``(start, end)``。
                Noneは全キー。既定はNone。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): timeの単位。既定の ``"frame"`` は現在のUIの時間単位でのフレーム、``"sec"`` は秒。

        Returns:
            None: 値を返さない。キーが無ければ何もしない。

        Raises:
            TypeError: timeが数値・2つの数値の並び・Noneのどれでもない場合、またはtimeUnitが文字列でもNoneでもない場合。
            ValueError: timeが有限でない場合、範囲の開始が終了より大きい場合、またはtimeUnitが対応していない単位名の場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが削除を拒否した場合。
        """
        flags = _cut_key_flags(time, timeUnit)
        with undoChunk("mlibPlugRemoveKey"):
            self._require_valid()
            cmds.cutKey(self._full_name(), clear=True, **flags)

    def moveKey(self, *, time=None, timeOffset=0, valueOffset=0, unit="deg", timeUnit="frame"):
        """このアトリビュートのキーの、時刻と値をずらす。

        ``cmds.keyframe(plug, edit=True, relative=True)`` と同じ。Mayaと同じく、時刻をずらしたキーは、
        動かさない隣のキーを越えない。カーブを直接操作するときは
        :meth:`Keyframes.move <mlib.common.keyframe.Keyframes.move>` (``AnimCurve.getKeyframes(...)`` の戻り値)を使う。fast引数は無い。

        Args:
            time (float | Sequence[float] | None): 動かすキーの時刻、または両端を含む範囲 ``(start, end)``。
                Noneならすべてのキー。既定はNone。
            timeOffset (float): 時刻をずらす量。既定は0。
            valueOffset (float): 値をずらす量。:meth:`get` と同じ決まりの数値(角度は度、距離はcm)。既定は0。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 角度のvalueOffsetの単位。既定の ``"deg"`` は度、``"rad"`` はラジアン。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): time・timeOffsetの単位。既定の ``"frame"`` は現在のUIの時間単位でのフレーム、
                ``"sec"`` は秒。

        Returns:
            None: 値を返さない。キーが無ければ何もしない。

        Raises:
            TypeError: timeが数値・2つの数値の並び・Noneのどれでもない場合、ずらす量が数値でない場合、
                または単位の型が不正な場合。
            ValueError: 有限でない値がある場合、範囲の開始が終了より大きい場合、または単位名が対応していない場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが移動を拒否した場合。
        """
        flags = _move_key_flags(self, time, timeOffset, valueOffset, unit, timeUnit)
        with undoChunk("mlibPlugMoveKey"):
            self._require_valid()
            _move_plug_keys(self._full_name(), flags)

    def setKeyTangent(self, *, inTangentType=None, outTangentType=None, time=None, timeUnit="frame"):
        """このアトリビュートのキーの、接線の型をまとめて変える。

        ``cmds.keyTangent(plug, edit=True, time=..., inTangentType=..., outTangentType=...)`` と同じ。
        時刻か範囲で選んだキーをまとめて変える。カーブの1つのキーの角度・ウェイトまで変えるときは
        :meth:`Keyframe.setTangent <mlib.common.keyframe.Keyframe.setTangent>` (``AnimCurve.getKeyframes(...)`` の要素)を使う。
        Mayaのコマンドの1回なので、Undoが有効なら1回で戻せる。fast引数は持たない(1回のcmdsで全キーを処理するため)。

        Args:
            inTangentType (str | None): 入力側の接線の型(``"auto"``・``"linear"``・``"flat"`` など。``"fixed"`` は使えない)。Noneなら変えない。既定はNone。
            outTangentType (str | None): 出力側の接線の型。Noneなら変えない。既定はNone。
            time (float | Sequence[float] | None): 変えるキーの時刻、または両端を含む範囲 ``(start, end)``。Noneならすべてのキー。既定はNone。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): timeの単位。既定の ``"frame"`` は現在のUIの時間単位でのフレーム、``"sec"`` は秒。

        Returns:
            None: 値を返さない。範囲にキーが無ければ何もしない。

        Raises:
            TypeError: timeが数値・2つの数値の並び・Noneのどれでもない場合、またはtimeUnitが文字列でもNoneでもない場合。
            ValueError: 接線の型を1つも指定しない場合、対応していない接線の型かfixedを指定した場合、timeが有限でない場合、
                範囲の開始が終了より大きい場合、またはtimeUnitが対応していない単位名の場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが変更を拒否した場合。
        """
        flags = dict(_key_tangent_flags(inTangentType, outTangentType), **_cut_key_flags(time, timeUnit))
        self._require_valid()
        # keyTangentの1回だけなので、チャンクを開かない。
        cmds.keyTangent(self._full_name(), edit=True, **flags)

    def getAnimLayers(self, *, selected=False, exact=False):
        """このアトリビュートへの入力をさかのぼって、アニメーションレイヤーを取得する。

        上のレイヤーから順に並べる。

        Args:
            selected (bool): Trueなら、選択しているレイヤーだけにする。既定はFalse。
            exact (bool): Trueなら、selected=Trueのときにベースレイヤーも選択されているかで絞る。既定はFalse。

        Returns:
            Nodes: animLayerのノード。条件に合えば、最後にベースレイヤーを含む。名前は ``getAnimLayers().getNames()`` で取得する。

        Raises:
            TypeError: selected・exactがboolでない場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合。
        """
        _require_bool(selected, "selected")
        _require_bool(exact, "exact")
        # 循環参照の回避: nodesがplugsを参照するため、使う時点で読み込む。
        from ..nodes.node import Node, Nodes

        return Nodes._wrap([Node._from_name(name) for name in self._anim_layer_names(selected, exact)])

    def getEnumNames(self, *, value=None, name=None, current=False):
        """enumアトリビュートのフィールドを取得する。

        名前と値を相互に変換する指定もここにある。

        - 引数なし: すべてのフィールドを ``(名前, 値)`` の組で返す。値の小さい順に並べ、``a=1:b=5`` のように
          値が飛んでいる定義では、フィールドのある値だけを含む。
        - ``current=True``: 今の値(``get()``)のフィールド名を返す。
        - ``value=3``: その値のフィールド名を返す。
        - ``name="b"``: その名前のフィールドの値を返す(大文字・小文字を区別して、完全に一致するものを探す)。

        Args:
            value (int | None): 名前を調べるenumの値。boolは受け付けない。既定はNone。
            name (str | None): 値を調べるフィールド名。既定はNone。
            current (bool): Trueなら、今の値のフィールド名を返す。既定はFalse。

        Returns:
            list[tuple[str, int]] | str | int: 引数なしは ``(フィールド名, enumの値)`` の新しいlist。
                ``current=True``・``value`` はフィールド名、``name`` はenumの値。

        Raises:
            TypeError: enumアトリビュートでない場合、valueが整数でない場合、currentがboolでない場合、
                またはvalue・name・currentのうち2つ以上を同時に指定した場合。
            ValueError: 値に対応するフィールドが無い場合(``a=1:b=5`` で3を指定した場合など、欠けている値)、
                またはnameに一致するフィールドが無い場合(文言には、使えるフィールド名を並べる)。
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        _require_bool(current, "current")
        if (value is not None) + (name is not None) + current > 1:
            raise TypeError("value・name・currentは同時に指定できません")
        self._require_valid()
        attr = self._enum_attribute("getEnumNames")
        if current:
            return self._enum_field_name(attr, int(self.get()))
        if value is not None:
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"enumの値はintで指定してください: {value}")
            return self._enum_field_name(attr, value)
        enum_fn = om2.MFnEnumAttribute(attr)
        result = []
        for field_value in range(enum_fn.getMin(), enum_fn.getMax() + 1):
            try:
                field = enum_fn.fieldName(field_value)
            except RuntimeError:
                continue  # フィールドの無い欠番の値。
            if field == name:
                return field_value
            result.append((field, field_value))
        if name is not None:
            raise ValueError(f"{self._full_name()}に{name!r}というenumのフィールドはありません(使える名前: {', '.join(repr(field) for field, _ in result)})")
        return result

    def setEnumNames(self, names):
        """enumアトリビュートのフィールド名を、渡した順に設定し直す。

        fast引数は無い(API 2.0には、すでにあるenumのフィールドを削除する手段が無いため)。

        Args:
            names (Iterable[str]): フィールド名の並び。値0から順に割り当てる。空の名前は使えない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: enumアトリビュートでない場合、または名前が文字列でない場合。
            ValueError: 並びが空の場合、空の名前がある場合、または区切り文字(``:``・``=``)を含む名前がある場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが変更を拒否した場合。
        """
        with undoChunk("mlibPlugSetEnumNames"):
            self._require_valid()
            self._enum_attribute("setEnumNames")
            if isinstance(names, str):
                raise TypeError("namesは文字列の並びで指定してください")
            names = list(names)
            if any(not isinstance(name, str) for name in names):
                raise TypeError("enumの名前は文字列で指定してください")
            if not names or any(not name or ":" in name or "=" in name for name in names):
                raise ValueError("enumの名前は空にできません。':'と'='も使えません")
            cmds.addAttr(self._full_name(), edit=True, enumName=":".join(names))

    def isLocked(self):
        """Plugがロックされているか判定する。

        Returns:
            bool: ロックされている場合は ``True``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        return self._mplug.isLocked

    def setLocked(self, state=True, *, leaves=False, fast=False):
        """ロックを設定する。

        Args:
            state (bool): Trueならロックする。既定はTrue。
            leaves (bool): Trueなら、コンパウンドアトリビュートの末端の子だけを設定し、自身(親)は変えない。
                自身と、その下の子の両方へ設定するには、:meth:`setFlags` の ``children=True`` を使う。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。対応していない操作は、更新する前に拒否する。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: stateがboolでもNoneでもない場合、またはleaves・fastがboolでない場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが更新を拒否した場合。
        """
        self.setFlags(locked=state, leaves=leaves, fast=fast)

    def isMuted(self):
        """アトリビュートがミュートされているか判定する。

        Returns:
            bool: ミュートされている場合は ``True``。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        self._require_valid()
        source = self._mplug.source()
        if source.isNull:
            return False
        node = om2.MFnDependencyNode(source.node())
        return node.typeName == "mute" and node.findPlug("mute", False).asBool()

    def setMuted(self, state=True):
        """ミュートを設定する。

        Trueなら今の値で止め、Falseなら解除する。

        - アニメーションの無いチャンネルにTrueを指定しても、Mayaが警告を出すだけで何もしない
          (muteノードは作られず、:meth:`isMuted` はFalseのまま)。例外にはしない。
        - コンパウンドアトリビュートでは、入力の接続がある子だけが対象になる(``cmds.mute`` と同じ)。

        ``cmds.mute`` を使い、Undoが有効なら1つのチャンクに記録する。fast引数は無い。

        Args:
            state (bool): Trueならミュートする。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: stateがboolでない場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合、またはMayaが更新を拒否した場合。
        """
        with undoChunk("mlibPlugSetMuted"):
            self._require_valid()
            _require_bool(state, "state")
            if state:
                cmds.mute(self._full_name())
            else:
                cmds.mute(self._full_name(), disable=True, force=True)

    def delete(self, *, unlock=False, fast=False):
        """このアトリビュートをノードから削除する。

        使えるのは、あとから足したアトリビュート(addAttrで足したカスタムアトリビュート)だけ。
        ノードの型に組み込みの静的なアトリビュートを削除しようとすると、Mayaが拒否する。
        接続があれば、unlockにかかわらず、Mayaが自動で接続を切ってから削除する。

        Args:
            unlock (bool): Trueなら、ロックされていても一時的に解除してから削除する。既定はFalse。
                Falseのときにロックされたアトリビュートを削除しようとすると、RuntimeErrorになる。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。対応していない操作は、更新する前に拒否する。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: unlock・fastがboolでない場合。
            RuntimeError: ノードかアトリビュートが削除されている場合。または、unlock=Falseでロックされている場合や、
                静的なアトリビュートを削除しようとした場合など、Mayaが削除を拒否した場合。
        """
        _require_bool(unlock, "unlock")
        _require_bool(fast, "fast")
        with nullcontext() if fast else undoChunk("mlibPlugDelete"):
            self._require_valid()
            if fast:
                attribute = self._mplug.attribute()
                fn = om2.MFnAttribute(attribute)
                if not fn.dynamic or not fn.parent.isNull():
                    raise RuntimeError("削除できるのは最上位の動的アトリビュートだけです")
                if self.isLocked() and not unlock:
                    raise RuntimeError(f"アトリビュートがロックされています: {self._full_name()}")
                modifier = om2.MDGModifier()
                modifier.removeAttribute(self.getNode().mnode(), attribute)
                if unlock and self.isLocked():
                    self._mplug.isLocked = False
                modifier.doIt()
            else:
                if unlock and self.isLocked():
                    set_attr(self._full_name(), lock=False, fast=False)
                cmds.deleteAttr(self._full_name())

    def get(self, *, unit=None, timeUnit=None, uiUnits=False, time=None):
        """今の値を評価して取得する。

        値はキャッシュしない。単位は次のとおり。

        - 角度のアトリビュート(doubleAngleなど。rotateX・jointOrientの子など)の数値は、既定では度。
        - 距離はcm。
        - 時間のアトリビュート(``time1.outTime`` など)は、既定では現在のUIの時間単位でのフレーム。

        角度・時間のコンパウンドアトリビュートは、子ごとに換算する。
        rotateのEulerRotateのように、自分の単位を持つ値は換算しない(中身はrad)。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 数値の角度の単位。None(既定)と ``"deg"`` / ``"degree"`` /
                ``"degrees"`` は度、``"rad"`` / ``"radian"`` / ``"radians"`` はラジアン。
                角度以外のアトリビュートでは使わない。uiUnits=Trueとは同時に指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): 数値の時間の単位。None(既定)と ``"frame"`` / ``"frames"`` は
                現在のUIの時間単位(``currentUnit -time``)でのフレーム、``"sec"`` / ``"second"`` /
                ``"seconds"`` は秒。時間以外のアトリビュートでは使わない。uiUnits=Trueとは同時に指定できない。
            uiUnits (bool): Trueなら、単位付きの数値を現在のUIの単位へ換算する。既定はFalseで、
                角度は度(unitの指定に従う)、距離はcm、時間はフレーム(timeUnitの指定に従う)。
            time (float | om2.MTime | None): 評価する時刻。数値はUI時間単位のフレーム。Noneは現在の評価コンテキスト。
                現在フレームは動かさない。timeUnitは返す値の換算用で、評価時刻には適用しない。
                シミュレーションの順次再生と同じ結果は保証しない。既定はNone。

        Returns:
            object: 型に合った値。

                - CompoundPlug.getは、子の値を定義順に並べたtuple。
                - MultiPlug.getは、論理番号をキーにしたdict。
                - APIで読む ``doubleArray`` などのデータ型はlist。各要素は、vectorArrayならXYZ、
                  pointArrayならXYZW、matrixArrayなら16成分のtuple。
                - 一度も値を入れていないデータはNone、空のデータは空のlist。ただし文字列(``dataType="string"``)は、
                  一度も値を入れていなくても空文字列 ``""`` を返す(``cmds.getAttr`` はNone)。
                - generic/kAnyは、今の値に合わせてMatrix・数値・tupleなどを返す。

                マトリクスや ``doubleArray`` などのデータ型の成分と、単位の無い値は換算しない。

        Raises:
            TypeError: uiUnitsがboolでない場合、unit・timeUnitが文字列でもNoneでもない場合、
                またはtimeが数値・MTime・Noneのどれでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、uiUnits=Trueと同時に指定した場合、
                またはtimeが有限でない場合。
            RuntimeError: アトリビュートが無効な場合、または値を読み取れない場合。
            NotImplementedError: 指定時刻の取得に対応しない型(cmdsで読むgeneric・messageなど)の場合、
                またはmeshなどの形状のデータ・Maya内部のdataPolyComponentなど、値を読み取れないデータ型に値が入っている場合。

        Note:
            まだ作られていないマルチアトリビュートの要素(``multi[9]`` のように取得しただけの要素)を読むと、
            ``cmds.getAttr`` と同じく、Mayaがその要素を作る(以後は ``getIndices()`` に現れる)。
            取得しただけでは要素は作られない。
        """
        if time is not None:
            return self._get_at_time(time, unit, timeUnit, uiUnits)
        _require_bool(uiUnits, "uiUnits")
        angle_unit = _plain_angle_unit(unit, uiUnits)
        time_unit = _plain_time_unit(timeUnit, uiUnits)
        value = self._get_value()
        if uiUnits:
            return _convert_units(self._mplug, value)
        kind = self._leaf_unit
        if kind is None:
            # 単位の種類は定義で決まるので、Plugごとに一度だけ調べる。
            kind = self._leaf_unit = _leaf_unit_kind(self._mplug)
        if kind != "tree":
            # 子も要素も持たないPlug。角度と時間の数値だけを換算する。
            if type(value) is float or type(value) is int:
                if kind == "angle":
                    return math.degrees(value) if angle_unit == "deg" else value
                if kind == "time":
                    return _from_seconds(value, time_unit) if time_unit == "frame" else value
            return value
        value = _convert_angles(self._mplug, value, angle_unit, to_internal=False)
        return _convert_times(self._mplug, value, time_unit, to_internal=False)

    def set(self, value, *, unit=None, timeUnit=None, uiUnits=False, fast=False, check=False, safe=False):
        """値を設定する。

        ロックの解除や接続の切断、失敗したときの自動の巻き戻しはしない。
        通常はcmds.setAttrで更新し、Undoが有効なら記録する。

        safe=Trueなら、本体で起きたRuntimeError・TypeError・ValueErrorを、例外にせず失敗の数に変える。
        コンパウンドアトリビュートの値で失敗したときは、子ごとにやり直す。成功した子の変更は残る。

        Args:
            value (object): 設定する値。角度の数値は既定では度(unitで変えられる)、距離はcm、
                時間は既定では現在のUIの時間単位でのフレーム(timeUnitで変えられる)。
                EulerRotate・Quaternion・MAngle・MTimeのように、自分の単位を持つ値は換算しない。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 数値の角度の単位。None(既定)と ``"deg"`` / ``"degree"`` /
                ``"degrees"`` は度、``"rad"`` / ``"radian"`` / ``"radians"`` はラジアン。
                角度以外のアトリビュートでは使わない。uiUnits=Trueとは同時に指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): 数値の時間の単位。None(既定)と ``"frame"`` / ``"frames"`` は
                現在のUIの時間単位でのフレーム、``"sec"`` / ``"second"`` / ``"seconds"`` は秒。
                時間以外のアトリビュートでは使わない。uiUnits=Trueとは同時に指定できない。
            uiUnits (bool): Trueなら、現在のUIの単位の数値として受け取る。既定はFalseで、
                角度は度(unitの指定に従う)、距離はcm、時間はフレーム(timeUnitの指定に従う)。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。対応している型だけを直接更新し、Undoの設定は変えない。
                値の意味と確かめ方は通常と同じ(整数型・enum・boolへの小数は四捨五入する。
                数値型への文字列や、文字列型への数値はRuntimeError)。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、値が有限か(NaN・無限大でないか)と、書き込めるか(ロック・入力の接続・書き込めない定義が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。失敗を数えて返す(数える失敗の種類はRaisesを参照)。Falseでは例外を送出する。

        Returns:
            int | None: 通常は値を返さない。safe=Trueなら、成功は0、子ごとにやり直したときは失敗数の合計。
                アトリビュートが無効な場合、値を成分に分けられない場合、やり直しを終えられない失敗は1。
                変更されなかった成分の正確な数は保証しない。

        Raises:
            TypeError: safe・fast・checkがboolでない場合、またはマルチアトリビュート全体に設定しようとした場合。
                safe=Trueでも例外にする。safe=Falseなら、unit・timeUnitが文字列でもNoneでもない場合や、
                値が不正な場合にも送出する。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合
                (safe=Trueでは1を返す)。safe=Falseなら、値の変換などに失敗した場合にも送出する。
            RuntimeError: safe=Falseで、アトリビュートが無効な場合や、ロック・入力の接続などで書き込めない場合。
            NotImplementedError: fastに対応していない型(messageなど)の場合。ロックなど書き込めるかどうかより先に調べ、
                safe=Trueでも、途中まで書き込む前に拒否する。

        Note:
            fastでは、値や書き込めるかどうかより先に、すべての子の型が対応しているか確かめる。
            呼び出し方の誤りや、上に書いた以外の例外は、safe=Trueでもまとめて抑えることはしない。
        """
        return self._set_template(value, safe, fast=fast, check=check, unit=unit, timeUnit=timeUnit, uiUnits=uiUnits)

    def setIfChanged(self, value, *, unlock=False, fast=False, check=False):
        """今の値と違うときだけ書き込む。

        1つの値(スカラー)だけを扱う。getで今の値を取得し、Pythonの ``==`` で比べる。

        - 同じなら、書き込めるかどうかの確認もロックの変更もせず、Falseを返す。
        - 違えばsetで書き込む。失敗したら例外にする。

        Args:
            value (bool | int | float | str): 比べて設定する値。数値は誤差を許さずに比べる。
                単位は :meth:`get` / :meth:`set` の既定(角度は度、距離はcm、時間は現在のUIの時間単位でのフレーム)。
            unlock (bool): Trueなら、このアトリビュート自身のロックを一時的に外す。書き込みが成功しても
                失敗しても、あとでロックし直す。親のロックや入力の接続は外さない。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。中で呼ぶsetや状態の更新にも同じ値を渡す。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            bool: 書き込んだらTrue。値が同じで書き込まなかったらFalse。

        Raises:
            TypeError: unlock・fast・checkがboolでない場合、またはスカラーでない値を指定した場合。
            ValueError: check=Trueで、値が有限でない(NaN・無限大の)場合。
            RuntimeError: アトリビュートが無効な場合、check=Trueでロック・入力の接続がある場合、
                またはMayaがアトリビュートの更新を拒否した場合。

        Note:
            通常は、値とロックの変更を、Undoが有効なら同じチャンクに記録する。
            fastではUndoの設定を変えない。途中まで書いた値を自動で戻すこともしない。
        """
        _require_bool(unlock, "unlock")
        _require_bool(fast, "fast")
        _require_bool(check, "check")
        with nullcontext() if fast else undoChunk("mlibPlugSetIfChanged"):
            if not isinstance(value, (bool, int, float, str)):
                raise TypeError("setIfChangedはスカラーの値だけに対応しています")
            if self.get() == value:
                return False
            locked = self.isLocked()
            if unlock and locked:
                self.setFlags(locked=False, fast=fast)
            try:
                self.set(value, fast=fast, check=check)
            finally:
                if unlock and locked:
                    self.setFlags(locked=True, fast=fast)
            return True

    def reset(self, *, fast=False, check=False):
        """数値・単位付き・enumのアトリビュートを、定義の既定値へ戻す。

        - 単位付きのアトリビュートは、既定値を内部単位(cm・rad・秒)に換算し、``unit="rad"``・``timeUnit="sec"`` でsetへ渡す。
        - コンパウンドアトリビュートは、定義順に子を戻す。途中で失敗したら例外を送出する。
          ``check=True`` なら、書く前にすべての子を確かめる。成功した子を自動で元に戻すことはしない。

        接続の切断やロックの解除はしない。

        Args:
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。通常は、Undoが有効なら子の変更を同じチャンクに記録する。
                fastは子にもそのまま渡し、Undoには記録しない。

        Raises:
            TypeError: マルチアトリビュート全体・文字列・messageなど、既定値を扱えないアトリビュートの場合、
                またはfast・checkがboolでない場合。
            RuntimeError: アトリビュートが無効な場合、またはロックや入力の接続などで変更できない場合。enumの既定値がフィールドの
                最小〜最大の外にある場合(``a=1:b=5`` の既定値0など)も、Mayaの設定どおり
                書き込みを拒否してRuntimeErrorになる(値は変えない)。

        Note:
            ``fast=True`` はOpenMayaで直接更新する(Undoなし)。既定の ``False`` は通常の処理。
            fastがboolでなければTypeError。fastで書き終えた変更は、自動では戻さない。
        """
        _require_bool(fast, "fast")
        with nullcontext() if fast else undoChunk("mlibPlugReset"):
            if self.isMulti():
                raise TypeError(_MULTI_RESET_MESSAGE)
            self._require_valid()
            if self._mplug.isCompound:
                if check:
                    # 途中の子で止まって一部だけ戻らないよう、書く前にすべての子を確かめる。
                    self._require_writable()
                for index in range(self._mplug.numChildren()):
                    Plug(self._node, self._mplug.child(index)).reset(fast=fast, check=check)
                return
            value = self._raw_default()
            if value is None:
                raise TypeError(f"{self._full_name()}に対応している既定値がありません")
            if isinstance(value, om2.MAngle):
                value = value.asRadians()
            elif isinstance(value, om2.MDistance):
                value = value.asCentimeters()
            elif isinstance(value, om2.MTime):
                value = value.asUnits(om2.MTime.kSeconds)
            self.set(value, unit="rad", timeUnit="sec", fast=fast, check=check)

    def getConnections(
        self,
        *,
        source=_UNSET,
        s=_UNSET,
        destination=_UNSET,
        d=_UNSET,
        type=_UNSET,
        t=_UNSET,
        exactType=_UNSET,
        et=_UNSET,
        skipConversionNodes=_UNSET,
        scn=_UNSET,
        asPair=False,
        asNode=False,
        checkChildren=True,
        checkElements=True,
        index=None,
        input=False,
        output=False,
    ):
        """接続している相手を取得する。

        既定では、直接つながっているPlugを返す(``cmds.listConnections`` と同じ)。
        ``skipConversionNodes=True`` (または ``scn=True``)なら、
        unitConversion系(unitConversion・unitToTimeConversion・timeToUnitConversion)のノードを飛ばして、
        その先のPlugを返す。

        まず自身の入力・出力を調べ、続けてマルチアトリビュートのすでにある要素か、子を順に下へたどる。
        型で絞り、最初に出てきた順で重複を除いてから、indexを当てはめる。

        このPlug自身の入力元・出力先だけが要るときは、``input=True``・``output=True`` を使う
        (子やマルチアトリビュートの要素に別々につながっている接続までは調べない)。

        - ``getConnections(input=True)``: 自身の入力元を1つ返す。無ければ ``None``
          (``source=True, destination=False, checkChildren=False, checkElements=False, index=0`` と同じ)。
          接続が無いかどうかは ``plug.getConnections(input=True) is None`` で判定できる。
        - ``getConnections(output=True)``: 自身の出力先をPlugsで返す。無ければ空
          (``source=False, destination=True, checkChildren=False, checkElements=False`` と同じ)。

        ``getConnections(destination=False)`` は、これらとは違う。子・要素の接続も集めたPlugsを返すので、
        ``is None`` の判定には使えない。

        短縮名(``s``・``d``・``t``・``et``・``scn``)は ``cmds.listConnections`` のフラグと同じで、
        同じフラグの長い名前と同時には指定できない。ペアで返す指定は ``asPair`` だけ
        (``cmds.listConnections`` の ``connections``・``c`` は受けない)。

        Args:
            source (bool): 入力を含めるか。既定はTrue。
            s (bool): sourceの短縮名。
            destination (bool): 出力を含めるか。既定はTrue。
            d (bool): destinationの短縮名。
            type (str | None): 相手のNodeの型。既定はNone。
            t (str | None): typeの短縮名。
            exactType (bool): Trueなら型名が完全に一致するものだけ。Falseなら派生した型も含む。既定はFalse。
            et (bool): exactTypeの短縮名。
            skipConversionNodes (bool): 既定はFalseで、直接つながっているPlugを返す(``cmds.listConnections`` と同じ)。
                Trueなら、unitConversion系のノードを飛ばす。
            scn (bool): skipConversionNodesの短縮名。
            asPair (bool): Trueなら(自身側のPlug, 相手側)の組で返す。入力の向きでも同じ順番。既定はFalse。
            asNode (bool): Trueなら、相手側をNodeで返す。ペアの自身側はPlugのまま。既定はFalse。
            checkChildren (bool): Trueなら、コンパウンドアトリビュートの子も調べる。既定はTrue。
            checkElements (bool): Trueなら、マルチアトリビュートのすでにある要素も調べる。既定はTrue。
            index (int | None): 絞り込んだ結果の、Pythonでの位置の番号。負の数も使える。範囲外ならNone。既定はNone。
            input (bool): Trueなら、このPlug自身の入力元を1件(無ければNone)で返す。既定はFalse。
                output・index、向き(s・d・source・destination)とたどり方(checkChildren・checkElements)の指定とは
                同時に指定できない。型・ペア・Nodeで返す指定・変換ノードを飛ばす指定は使える。
            output (bool): Trueなら、このPlug自身の出力先を返す。既定はFalse。
                input、向きとたどり方の指定とは同時に指定できない。indexは使える。

        Returns:
            Plugs | Nodes | list | Plug | Node | tuple | None: 既定は相手のPlugs。indexを指定したら1件かNone。
                ``input=True`` は入力元のPlugかNone(接続が無い場合や、型の条件に合わない場合)。
                ``output=True`` は出力先のPlugs(接続が無ければ空)。
                asPairなら(自身側のPlug, 相手側)、asNodeなら相手のNode。
                重複は、通常は相手のPlugごと、asNodeでは相手のNodeごと、asPairでは自身側も含めた組ごとにまとめる。
                値やノードは複製しない。

        Raises:
            TypeError: boolの引数がboolでない場合、type(t)が文字列でもNoneでもない場合、indexがintでもNoneでもない場合、
                同じフラグの長い名前と短縮名を同時に指定した場合(値に関係なく)、
                または同時に指定できない引数と一緒に指定した場合。
            ValueError: type(t)が空文字列の場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合。
        """
        source = _require_bool(_pick_alias(source, s, "source", "s", default=True), "source")
        destination = _require_bool(_pick_alias(destination, d, "destination", "d", default=True), "destination")
        type = _pick_alias(type, t, "type", "t", default=None)
        exactType = _require_bool(_pick_alias(exactType, et, "exactType", "et", default=False), "exactType")
        skipConversionNodes = _require_bool(_pick_alias(skipConversionNodes, scn, "skipConversionNodes", "scn", default=False), "skipConversionNodes")
        for value, name in ((asPair, "asPair"), (asNode, "asNode"), (checkChildren, "checkChildren"), (checkElements, "checkElements")):
            _require_bool(value, name)
        _require_bool(input, "input")
        _require_bool(output, "output")
        if type is not None:
            if not isinstance(type, str):
                raise TypeError("typeは文字列かNoneで指定してください")
            if not type:
                raise ValueError("typeは空でない文字列で指定してください")
        if index is not None and (isinstance(index, bool) or not isinstance(index, int)):
            raise TypeError("indexはintかNoneで指定してください")
        self._require_valid()
        if input or output:
            if input and output:
                raise TypeError("inputとoutputは同時に指定できません")
            if not (source and destination and checkChildren and checkElements) or (input and index is not None):
                raise TypeError(
                    "input・outputは、向き(s・d・source・destination)とたどり方(checkChildren・checkElements)の指定(inputはindexも)とは同時に指定できません"
                )
            skip = bool(skipConversionNodes)
            if not (type or exactType or asPair or asNode or index is not None):
                # 絞り込みの無い、いちばんよく使う形は、MPlugへ直接問い合わせる。
                return self._source_plug(skip) if input else Plugs._from_plugs(self._destination_plugs(skip))
            if input:
                source, destination, index = True, False, 0
            else:
                source, destination = False, True
            checkChildren = checkElements = False
        pairs = []

        def visit(plug):
            """このPlugと、その下の接続を集める(直接の接続か、変換ノードを飛ばした接続)。"""
            mp = plug.mplug()
            for incoming, enabled in ((True, source), (False, destination)):
                if not enabled:
                    continue
                if skipConversionNodes:
                    if incoming:
                        src = mp.source()
                        targets = [] if src.isNull else [src]
                    else:
                        targets = mp.destinations()
                else:
                    targets = mp.connectedTo(incoming, not incoming)
                pairs.extend((plug, Plug(self._node_from_mplug(p), p)) for p in targets)
            if mp.isArray and checkElements:
                for element in plug.getElement():
                    visit(element)
            elif mp.isCompound and checkChildren:
                for child in plug.getChildren():
                    visit(child)

        visit(self)
        return self._connection_results(pairs, type, exactType, asPair, asNode, index)

    def getAnimCurve(self, layer=None, *, indirect=False, suitableType=False, timeInput=None):
        """このPlugのアニメーションカーブ(animCurveノード)を取得する。

        - ``layer`` を指定しなければ、直接つながっているanimCurveだけを探す。pairBlendや
          アニメーションレイヤーを通した、間接的なanimCurveは探さない。
        - ``indirect=True`` なら、直接つながっているanimCurveが無いときに、``cmds.setKeyframe`` がキーを打つ先の
          カーブ(選んでいる・優先するアニメーションレイヤーのカーブや、pairBlendの先のカーブ)を
          ``cmds.keyframe(plug, q=True, name=True)`` の先頭で取得する。
        - ``layer`` を指定すると、そのアニメーションレイヤーでこのPlugの値を持つカーブを、
          ``cmds.animLayer(layer, q=True, findCurveForPlug=...)`` で取得する。
        - ベースレイヤー(``cmds.animLayer(q=True, root=True)``)を指定し、Plugがどのレイヤーにも
          入っていない場合は、直接つながっているanimCurveを返す。
        - ``suitableType=True`` なら、カーブではなく、**このPlugの値の型に合うアニメーションカーブのノード型の名前**
          (``animCurveTA`` など)を返す。**つながっているカーブの型ではない**。カーブがつながっていなくても答え、
          カーブや接続は作らない(これからカーブを作るときに、どの型で作るかを調べるためのもの)。
          つながっているカーブの型は ``plug.getAnimCurve().getType()`` で取得する。

        Args:
            layer (Node | str | None): アニメーションレイヤー(animLayerノード)か、その名前。既定はNone。
            indirect (bool): Trueなら、直接のカーブが無いときに、レイヤーやpairBlendの先のカーブも探す。
                layerとは同時に指定できない。既定はFalse。
            suitableType (bool): Trueなら、このPlugに合うアニメーションカーブのノード型の名前を返す。既定はFalse。
                layer・indirectとは同時に指定できない。
            timeInput (bool | None): ``suitableType=True`` のときだけ指定できる。True(省略したときも同じ)なら
                時間入力のカーブ(``animCurveT*``)、Falseなら単位なし入力のカーブ(``animCurveU*``。ドリブンキー用)の型。

        Returns:
            Node | str | None: animCurveノード。無ければ ``None``。
                ``suitableType=True`` では ``animCurveTA`` などの型名。Mayaが適切な型を決められない場合は ``None``。

        Raises:
            TypeError: layerがanimLayerノード・名前・Noneのどれでもない場合、indirect・suitableTypeがboolでない場合、
                timeInputがboolでもNoneでもない場合。suitableType=Trueとlayer・indirect=Trueを同時に指定した場合、
                またはsuitableType=FalseでtimeInputを指定した場合。
            ValueError: layerとindirect=Trueを同時に指定した場合。
            RuntimeError: ノードかアトリビュートが削除されている場合、layerの名前に当たる
                レイヤーが見つからない場合、またはMayaが型の照会を拒否した場合。
        """
        _require_bool(indirect, "indirect")
        _require_bool(suitableType, "suitableType")
        if timeInput is not None:
            _require_bool(timeInput, "timeInput")
            if not suitableType:
                raise TypeError("timeInputはsuitableType=Trueのときだけ指定できます")
        if suitableType:
            if indirect or layer is not None:
                raise TypeError("suitableType=Trueはlayer・indirectと同時に指定できません")
            self._require_valid("アニメーションカーブ型の取得")
            fn = oma2.MFnAnimCurve()
            curve_type = fn.unitlessAnimCurveTypeForPlug(self._mplug) if timeInput is False else fn.timedAnimCurveTypeForPlug(self._mplug)
            names = {
                oma2.MFnAnimCurve.kAnimCurveTA: "animCurveTA",
                oma2.MFnAnimCurve.kAnimCurveTL: "animCurveTL",
                oma2.MFnAnimCurve.kAnimCurveTT: "animCurveTT",
                oma2.MFnAnimCurve.kAnimCurveTU: "animCurveTU",
                oma2.MFnAnimCurve.kAnimCurveUA: "animCurveUA",
                oma2.MFnAnimCurve.kAnimCurveUL: "animCurveUL",
                oma2.MFnAnimCurve.kAnimCurveUT: "animCurveUT",
                oma2.MFnAnimCurve.kAnimCurveUU: "animCurveUU",
            }
            return names.get(curve_type)
        if indirect and layer is not None:
            raise ValueError("layerとindirect=Trueは同時に指定できません")
        self._require_valid()
        if layer is not None:
            return self._layer_anim_curve(layer)
        sources = self._mplug.connectedTo(True, False)
        if sources and sources[0].node().hasFn(om2.MFn.kAnimCurve):
            return self._node_from_mplug(sources[0])
        if not indirect or not sources:
            return None
        # レイヤー・pairBlendの先のどのカーブへキーを打つかは、Mayaのkeyframeの照会と同じ決まりにする。
        names = cmds.keyframe(self._full_name(), query=True, name=True) or []
        if not names:
            return None
        # nodes.nodeが ..plugs.plugを逆方向importするため、循環回避のためここで遅延importする。
        from ..nodes.node import Node

        return Node(names[0])

    def getLayeredPlug(self, layer=None):
        """アニメーションレイヤーで、このPlugの値を受け持つ入力のPlugを取得する。

        返すのは、レイヤーごとのブレンドノード(``animBlendNodeAdditive`` など)の入力(``inputB``)。
        ここにそのレイヤーのキーのanimCurveがつながる(キーを打つときや、カーブを調べるときの対象)。
        :meth:`getAnimLayers` と同じく、プロキシ・mute・pairBlendを通ってブレンドのつながりをたどる。

        Args:
            layer (Node | str | None): アニメーションレイヤー(animLayerノード)か、その名前。既定はNone。

                - None(既定)なら、Plugが入っているいちばん上のレイヤー(どのレイヤーにも入っていなければ自身)。
                - ベースレイヤー(``cmds.animLayer(q=True, root=True)``)なら、ブレンドのつながりのいちばん手前の入力
                  (どのレイヤーにも入っていなければ自身)。

        Returns:
            Plug | None: レイヤーの入力のPlug。指定したレイヤーにPlugが入っていなければ ``None``。

        Raises:
            TypeError: layerがanimLayerノード・名前・Noneのどれでもない場合。
            RuntimeError: ノードかアトリビュートが削除されている場合、またはlayerの名前に当たる
                レイヤーが見つからない場合。
        """
        self._require_valid()
        layer_name = None if layer is None else self._anim_layer_name(layer)
        inputs, base = self._layer_inputs()
        if layer_name is None:
            return inputs[0][1] if inputs else self
        if layer_name == cmds.animLayer(query=True, root=True):
            return base
        for name, plug in inputs:
            if name == layer_name:
                return plug
        return None

    def connect(self, source, *, force=_UNSET, f=_UNSET, lock=_UNSET, l=_UNSET, nextAvailable=_UNSET, na=_UNSET, unlock=False, skipExisting=False, fast=False):
        """sourceから自身へ接続する。

        接続先を返す。既定では、すでに同じ接続があっても例外にする。
        通常はcmds.connectAttrを使い、Undoが有効なら記録する。fastではMDGModifierを使う。
        一時的に外したロックは逆の順に戻す。ただし戻すのに失敗したら例外になり、残りは戻さない。
        接続し終えた変更は、そのあとの失敗だけでは自動で戻さない。

        Args:
            source (Plug | om2.MPlug | str): 接続元。
            force (bool): Trueなら、すでにある入力を置き換える。ロックは外さない(ロックされた接続先へはunlock=Trueも指定する)。既定はFalse。
            f (bool): forceの短縮名。forceとは同時に指定できない。
            lock (bool): Trueなら、接続したあとにロックする。Falseでも、もとのロックは戻す。既定はFalse。
            l (bool): lockの短縮名。lockとは同時に指定できない。
            nextAvailable (bool): Trueなら、マルチアトリビュート全体に対して、``cmds.connectAttr(nextAvailable=True)`` と
                同じ決まりで要素を選ぶ(:meth:`MultiPlug.getNextAvailableElement` の既定と同じ)。接続のある最後の要素の次から、
                入力の接続・ロック・子の入力の接続が無い要素を探す。値を持つだけの要素も候補になり、途中の空きは使わない。
            na (bool): nextAvailableの短縮名。nextAvailableとは同時に指定できない。
            unlock (bool): Trueなら、接続先と、その上のコンパウンドアトリビュート・マルチアトリビュートのロックを一時的に外し、
                逆の順にロックし直す。接続元のロックは変えない。既定はFalse。
            skipExisting (bool): Trueなら、すでに目的の状態のときは何もしない。既定はFalse。接続元から接続先への同じ接続(unitConversionなどの変換ノードを通したものを含む)がすでにあれば、何も変えず(ロックもlockの指定も変えない)、成功したときと同じく接続先を返す(何度実行してもよい)。nextAvailableでは、接続元がすでにつながっている要素があれば、その要素を返す。ほかの入力がある・ロックされているなどの失敗は、既定と同じく例外にする。Falseでは、同じ接続があってもRuntimeErrorになる。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            Plug: 実際の接続先。nextAvailableでは選んだ要素。取得し直すことがあるので、selfと同じオブジェクトとは限らない。

        Raises:
            TypeError: 接続元が指定されていない場合や対応していない型の場合、boolの引数(force・lock・nextAvailable・unlock・
                skipExisting・fastと短縮名)がboolでない場合、または同じフラグの長い名前と短縮名を同時に指定した場合(値に関係なく)。
            ValueError: 空文字列か空のMPlugを渡した場合。
            AttributeError: 文字列で渡した名前のアトリビュート(またはノード)が見つからない場合(``MissingAttributeError``)。
            RuntimeError: 次のどれかの場合。同じ接続がすでにある(skipExisting=Falseのとき)。自分自身へ接続しようとした。
                forceなしで入力を置き換えようとした。ロックされている(unlock=Falseのとき)。接続やロックの復元に失敗した。
                接続元・接続先のノードかアトリビュートが削除されている場合も、何も変えずに送出する
                (接続元については、削除前のアトリビュートのパスを文言に入れる)。
        """
        _require_bool(fast, "fast")
        _require_bool(skipExisting, "skipExisting")
        _require_bool(unlock, "unlock")
        force = _require_bool(_pick_alias(force, f, "force", "f", default=False), "force")
        lock = _require_bool(_pick_alias(lock, l, "lock", "l", default=False), "lock")
        nextAvailable = _require_bool(_pick_alias(nextAvailable, na, "nextAvailable", "na", default=False), "nextAvailable")
        # 通常の接続は1回のconnectAttrなので、チャンクを開かない。ロックの操作と、マルチアトリビュートの
        # 要素への接続(接続前の値をUndoへ記録する)は、1回のUndoにまとめる。
        chunk = not fast and (lock or unlock or (self.isValid() and self._under_multi_element(self._mplug)))
        with undoChunk("mlibPlugConnect") if chunk else nullcontext():
            self._require_valid()
            source = Plug._resolve_input(source)
            if not source.isValid():
                # 削除済みの接続元をMayaへ渡すと名前が空になり、どれが原因か分からない。
                raise RuntimeError(f"接続元が無効です(ノードかアトリビュートが削除されています): {source._label()} -> {self._full_name()}")
            if source.mplug() == self.mplug():
                # cmds.connectAttrは自己接続を拒否するが、MDGModifierは通すためfastでも揃えて拒否する。
                raise RuntimeError(f"アトリビュートを自分自身へは接続できません: {self._full_name()}")
            if skipExisting:
                existing = self._existing_connection_target(source, nextAvailable)
                if existing is not None:
                    return existing
            if self.isLocked() and not unlock:
                raise RuntimeError(f"アトリビュートがロックされています: {self._full_name()}")
            # 親のマルチアトリビュートを先に解除する。親がロックされたまま空き番号を探すと
            # 全要素がロック扱いになり、探索が終わらなくなる。
            # 一時解除しない場合は何もしない区間なので、generatorを作らずnullcontextにする。
            with self._temporarily_unlocked_connection_path(enabled=True, fast=fast) if unlock else nullcontext():
                target = self
                if self.isMulti() and nextAvailable:
                    # cmds.connectAttr(nextAvailable=True)と同じ規則(MultiPlug.getNextAvailableElementの既定)。
                    target = self.getNextAvailableElement()
                current = target._source_plug(skipConversionNodes=False)
                if current is not None and target._has_input_from(source):
                    raise RuntimeError(f"すでに接続されています: {source._full_name()} -> {target._full_name()}")
                keep_self = target is self and not self.mplug().isNetworked
                # fastで自身を返す場合、名前はエラー表示だけに使うので必要になるまで求めない。
                target_name = None if fast and keep_self else target._full_name()
                if fast:
                    if current is not None and not force:
                        raise RuntimeError(f"接続先にはすでに入力があります: {target_name or target._full_name()}")
                    modifier = om2.MDGModifier()
                    if current is not None:
                        modifier.disconnect(current.mplug(), target.mplug())
                    modifier.connect(source.mplug(), target.mplug())
                    modifier.doIt()
                    if lock:
                        target.mplug().isLocked = True
                else:
                    if current is None:
                        target._record_connection_value()
                    cmds.connectAttr(source._full_name(), target_name, force=force)
                    if lock:
                        target.setFlags(locked=True, fast=False)
            if keep_self:
                return self
            assert target_name is not None  # 自身を返さない場合は接続前に名前を求めている。
            return Plug._resolve_input(target_name)

    def disconnect(self, source=None, *, unlock=False, nextAvailable=_UNSET, na=_UNSET, fast=False):
        """指定した入力元との、直接の接続を切る。

        子の接続まではたどらず、変換ノードも飛ばさない。変換ノードは削除しない。
        通常はcmds.disconnectAttrを使い、Undoが有効なら記録する。fastではMDGModifierを使う。
        ロックを戻すのに失敗したら、例外にしてそこで止める。切断し終えたものは戻さない。

        Args:
            source (Plug | om2.MPlug | str | None): 入力元。省略するかNoneなら、今の直接の入力。
            unlock (bool): Trueなら、接続先とその上のロックを一時的に外し、逆の順にロックし直す。入力元のロックは変えない。
                既定はFalse。
            nextAvailable (bool): Trueなら、マルチアトリビュートの中で、sourceへ直接つながっている要素の接続をすべて切る。
                sourceを指定したときだけ効く。``cmds.disconnectAttr(nextAvailable=True)`` は最初に見つかった1つだけを切るが、
                mlibではつながっている要素をすべて切る(Mayaとの違い)。既定はFalse。
            na (bool): nextAvailableの短縮名。nextAvailableとは同時に指定できない。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            Plug | list[Plug]: 1つだけ切ったときは、切った入力元のPlug(自身ではない)。

                - sourceを渡した場合は、そのPlug(Plugならそのオブジェクト、MPlug・名前なら、それから求めたPlug)。
                - 省略した場合は、切る前に今の直接の入力として取得したPlug。名前から取得し直さない。

                接続から得た(networkedの)MPlugを持っている場合は、切る前に、同じアトリビュートを指す
                networkedでないMPlugへ持ち替える(自身も同じ。切ったあとも安全に比べたり使ったりできる)。
                マルチアトリビュートの中を探した場合は、接続先の要素のlist。

        Raises:
            TypeError: sourceがboolなど対応していない型の場合、unlock・fast・nextAvailable(na)がboolでない場合、
                またはnextAvailableとnaを同時に指定した場合(値に関係なく)。
            ValueError: 空文字列か空のMPlugを渡した場合。
            AttributeError: 文字列で渡した名前のアトリビュート(またはノード)が見つからない場合(``MissingAttributeError``)。
            RuntimeError: 入力や指定した接続が無い場合、または切断やロックの復元に失敗した場合。

        Note:
            マルチアトリビュートの中を探した場合は、すでにある順に切る。途中で失敗しても、それまでに切った接続は戻さない。
            接続が無いときに何もしない入力の切断には ``disconnectAll(destination=False)`` を使う。
        """
        _require_bool(unlock, "unlock")
        _require_bool(fast, "fast")
        nextAvailable = _require_bool(_pick_alias(nextAvailable, na, "nextAvailable", "na", default=False), "nextAvailable")
        # 1件の切断は1回のdisconnectAttrなので、チャンクを開かない。ロックの一時解除と複数の要素の切断はまとめる。
        with undoChunk("mlibPlugDisconnect") if not fast and (unlock or nextAvailable) else nullcontext():
            self._require_valid()
            if isinstance(source, bool):
                raise TypeError("sourceは入力のPlugの参照で指定してください(boolは指定できません)。方向の指定にはdisconnectAllを使います")
            if source is not None:
                source = Plug._resolve_input(source)
            if self.isMulti() and nextAvailable and source is not None:
                targets = [p for p in self.getElement() if p._source_plug(False) == source]
                if not targets:
                    raise RuntimeError(f"入力の接続が見つかりません: {self._full_name()}")
                names = [target._full_name() for target in targets]
                for target in targets:
                    target.disconnect(source, unlock=unlock, fast=fast)
                return [Plug._resolve_input(name) for name in names]
            if source is None:
                # 現在の直接入力はconnectedTo(True, False)の先頭なので、接続済みの再判定を省く。
                source = self._source_plug(skipConversionNodes=False)
                if source is None:
                    raise RuntimeError(f"入力の接続が見つかりません: {self._full_name()}")
            else:
                # isConnected(source, destination=False)と同じ判定。自身の検証は済んでいる。
                source._require_valid()
                source_mplug = source.mplug()
                if not any(connected == source_mplug for connected in self._mplug.connectedTo(True, False)):
                    raise RuntimeError(f"入力の接続が見つかりません: {self._full_name()}")
            # 接続から得たMPlug(networked)は切断すると破棄され、後の比較・使用でMayaが異常終了する。
            # 返すsrcと自身は、切断前に同じアトリビュートを指す非networkedのMPlugへ持ち替える。
            source._mplug = Plug._unnetworked(source._mplug)
            self._mplug = Plug._unnetworked(self._mplug)
            with self._temporarily_unlocked_connection_path(enabled=True, fast=fast) if unlock else nullcontext():
                if fast:
                    modifier = om2.MDGModifier()
                    modifier.disconnect(source.mplug(), self.mplug())
                    modifier.doIt()
                else:
                    cmds.disconnectAttr(source._full_name(), self._full_name())
            # 入力元は手元のPlugをそのまま返す(名前からの取り直しはしない)。
            return source

    def disconnectAll(self, *, source=True, destination=True, fast=False):
        """直接の接続を、入力、出力の順にすべて切る。

        ロックは外さない。子やマルチアトリビュートの要素に別々につながっている接続までは調べず、変換ノードも削除しない。
        通常は、Undoが有効なら同じチャンクに記録する。途中で失敗しても、それまでに切った接続は戻さない。

        入力だけを切るときは ``disconnectAll(destination=False)`` と書く。:meth:`disconnect` と違い、
        入力が無ければ何もしない(例外にしない)。変換ノードを飛ばさずに今の入力を調べて切る。

        Args:
            source (bool): Trueなら入力の接続を切る。既定はTrue。
            destination (bool): Trueなら出力の接続をすべて切る。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            None: 値を返さない。接続が無い場合や、両方Falseの場合は何も変えない。
                disconnectが1件のときに返す入力元は返さない。

        Raises:
            TypeError: source・destination・fastがboolでない場合。
            RuntimeError: アトリビュートが無効な場合、またはロックなどで切断できない場合。
        """
        _require_bool(fast, "fast")
        _require_bool(source, "source")
        _require_bool(destination, "destination")
        # 入力だけなら1回のdisconnectAttrなので、チャンクを開かない。
        with undoChunk("mlibPlugDisconnectAll") if destination and not fast else nullcontext():
            self._require_valid()
            if source:
                current = self._source_plug(skipConversionNodes=False)
                if current is not None:
                    self.disconnect(current, fast=fast)
            if destination:
                for target in self._destination_plugs(skipConversionNodes=False):
                    target.disconnect(self, fast=fast)

    def connectTo(self, destination, *, skipExisting=False, fast=False, **kwargs):
        """自身からdestinationへ接続する。

        接続先のPlugを返す。destinationをPlugにしてから、``destination.connect(self, **kwargs)`` で接続する。
        Undoの扱い、force時のロックの復元、マルチアトリビュートの空き番号の選び方(``nextAvailable=True`` は
        ``cmds.connectAttr(nextAvailable=True)`` と同じ決まり)はconnectと同じ。
        fast・skipExistingの指定は、そのままconnectへ渡す。``>>`` 演算子にはskipExistingが無く、同じ接続があると例外にする。

        Args:
            destination (Plug | om2.MPlug | str): 接続先。
            skipExisting (bool): Trueなら、すでに目的の状態のときは何もしない。既定はFalse。同じ接続がすでにあれば何もせず接続先を返す(:meth:`connect` のskipExisting)。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。対応していない操作は、更新する前に拒否する。
            **kwargs: connectのforce・f・lock・l・nextAvailable・na・unlock。

        Returns:
            Plug: 実際の接続先。skipExistingですでにある接続を見つけた場合も、その接続先。

        Raises:
            TypeError: 接続先が指定されていない場合や対応していない型の場合、またはfast・skipExistingがboolでない場合
                (:meth:`connect` と同じ)。
            ValueError: 空文字列か空のMPlugを渡した場合。
            AttributeError: 文字列で渡した名前のアトリビュート(またはノード)が見つからない場合(``MissingAttributeError``)。
            RuntimeError: 同じ接続がすでにある(skipExisting=Falseのとき)・forceなしで入力を置き換えようとした・
                ロックされている・接続に失敗した場合、または接続元・接続先が削除されている場合(:meth:`connect` と同じ)。
        """
        _require_bool(fast, "fast")
        return Plug._resolve_input(destination).connect(self, **kwargs, skipExisting=skipExisting, fast=fast)

    def insertInput(self, node, inputAttribute, outputAttribute, *, unlock=False):
        """今の入力の接続の間に、ノードを挟む。

        ``入力元 → node.inputAttribute`` と ``node.outputAttribute → 自身`` の2つの接続にする。

        - 入力元は、unitConversion系を飛ばした先のPlug(``getConnections(input=True, skipConversionNodes=True)``)。
          挟んだあとに変換ノードが要るかどうかは、Mayaが決める。
        - 入力の接続が無い場合は、``node.outputAttribute → 自身`` だけを接続する。
        - 既定ではロックを外さない。接続先(自身か ``node.inputAttribute``)がロックされていれば、:meth:`connect` の
          既定(``unlock=False``)と同じく例外にする。

        cmdsで接続し、1回のUndoで戻せる。

        Args:
            node (Node | str): 挟むノード。
            inputAttribute (str): もとの入力元をつなぐ、nodeのアトリビュート名。
            outputAttribute (str): 自身へつなぐ、nodeのアトリビュート名。
            unlock (bool): Trueなら、接続先(自身と ``node.inputAttribute``)と、その上のコンパウンドアトリビュート・
                マルチアトリビュートのロックを一時的に外して接続し、逆の順にロックし直す(:meth:`connect` の ``unlock`` と同じ)。
                接続元のロックは変えない。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: nodeが対応していない型の場合、inputAttribute・outputAttributeが文字列でない場合、
                またはunlockがboolでない場合。
            ValueError: inputAttribute・outputAttributeが空文字列の場合。
            AttributeError: nodeにその名前のアトリビュートが無い場合(``MissingAttributeError``)。
            RuntimeError: 自身かnodeが無効な場合、nodeの名前に当たるノードが無い場合、
                接続先がロックされている場合(unlock=Falseのとき)、nodeの入力側にすでに入力の接続がある場合、
                またはMayaが接続を拒否した場合。
        """
        _require_bool(unlock, "unlock")
        for label, value in (("inputAttribute", inputAttribute), ("outputAttribute", outputAttribute)):
            if not isinstance(value, str):
                raise TypeError(f"{label}はstrで指定してください")
            if not value:
                raise ValueError(f"{label}は空でない文字列で指定してください")
        with undoChunk("mlibPlugInsertInput"):
            # nodes.nodeが ..plugs.plugを逆方向importするため、使う時点で読み込む。
            from ..nodes.node import Node

            self._require_valid()
            target = Node._resolve_input(node)
            input_plug = target.getPlug(inputAttribute)
            output_plug = target.getPlug(outputAttribute)
            source = self._source_plug()
            if source is not None and input_plug.isConnected(destination=False):
                raise RuntimeError(f"入力アトリビュートにはすでに接続があります: {input_plug._full_name()}")
            self.connect(output_plug, force=True, unlock=unlock)
            if source is not None:
                input_plug.connect(source, unlock=unlock)

    def _full_name(self):
        """maya.cmdsで1つに決まるPlugの名前(:meth:`getName` の ``full=True``)を、引数の検査なしで取得する。

        ``<Node.getName()の名前>.<アトリビュートのパス>`` の形で、名前の変更や親の付け替えに追従する。
        アトリビュートの部分はロング名と必要な論理番号を含み、エイリアスがあればそれを使う。

        Returns:
            str: 1つに決まるPlugの名前。ノードやアトリビュートが削除されていれば空文字列。
        """
        node = self._node
        handle = node._handle
        if handle is None or not handle.isValid():
            return ""
        fn = node._fn_cache
        if fn is None:
            fn = node._dependency_fn()
        if not self._static_attribute and (not self._attribute_handle.isValid() or fn.attributeClass(self._attribute) == _INVALID_ATTRIBUTE):
            return ""  # _attribute_exists()と同じ判定(str()のたびに呼ばれるため直接書く)。
        dag_path = node._dag_path
        if dag_path is None:
            # DGノードの名前はシーン内で一意(MayaはDAGノードとの重複も許さない)。
            return self._mplug.name()
        # インスタンス化されたノードとアンダーワールドのノード(``shape->node``)は、
        # Node.name()がパスを含むため、同じ表記になるよう下の経路で求める。
        if dag_path.isValid() and not dag_path.isInstanced() and dag_path.pathCount() == 1 and fn.hasUniqueName():
            return self._mplug.name()
        # plug_path()と同じ引数。頻繁に呼ばれるため関数呼び出しを省いて直接問い合わせる。
        return f"{node.getName()}.{self._mplug.partialName(False, True, True, True, False, True)}"

    #: ``str(plug)`` は ``getName(full=True)`` と同じ(maya.cmdsは文字列以外の引数に ``str()`` を
    #: 適用するため、Plugをそのまま ``cmds.getAttr(plug)`` のように渡せる)。頻繁に呼ばれるため、
    #: 呼び出しを1段省けるよう同じ関数を割り当てる。
    __str__ = _full_name

    def _anim_layer_names(self, selected=False, exact=False):
        """このアトリビュートへの入力をさかのぼって、アニメーションレイヤーの名前を取得する。

        上のレイヤーから順に並べる。

        Args:
            selected (bool): Trueなら、選択しているレイヤーだけにする。既定はFalse。
            exact (bool): Trueなら、selected=Trueのときにベースレイヤーも選択されているかで絞る。既定はFalse。

        Returns:
            list[str]: レイヤーの名前。条件に合えば、最後にベースレイヤーを含む。
        """
        self._require_valid()
        current = self
        visited = set()
        result = []
        while om2.MFnAttribute(current.mplug().attribute()).isProxyAttribute:
            name = current._full_name()
            if name in visited:
                return []
            visited.add(name)
            current = current._source_plug()
            if current is None:
                return []
        axis = current.getAttributeName(kind="short")[-1].upper()
        visited.clear()
        while True:
            source = current._source_plug()
            if source is None or source._full_name() in visited:
                break
            visited.add(source._full_name())
            node = source.getNode()
            kind = node.getType()
            if kind == "mute":
                current = node.getPlug("input")
                continue
            if kind == "pairBlend":
                suffix = source.getAttributeName(kind="short")[-2:]
                mode = node.getPlug("rm" if suffix.startswith("r") else f"{suffix}m").get()
                driver = mode if mode in (1, 2) else node.getPlug("currentDriver").get()
                current = node.getPlug(f"i{suffix}{'2' if driver == 2 else '1'}")
                continue
            # listConnections(type="animLayer")と同じく、messageの出力先のanimLayerを接続順に集める。
            targets = (om2.MFnDependencyNode(target.node()) for target in node._dependency_fn().findPlug("message", False).destinations())
            layers = [target.name() for target in targets if target.typeName == "animLayer"]
            if not layers or not node.hasAttr("inputA"):
                break
            layer = layers[0]
            if layer not in result and (not selected or cmds.animLayer(layer, query=True, selected=True)):
                result.append(layer)
            suffix = axis if kind == "animBlendNodeAdditiveRotation" else ""
            current = node.getPlug(f"inputA{suffix}")
        base = cmds.animLayer(query=True, root=True)
        if base and base not in result and (not (selected and exact) or cmds.animLayer(base, query=True, selected=True)):
            result.append(base)
        return result

    def _anim_layer_name(self, layer):
        """animLayerノードまたはその名前を検証し、一意な名前を返す。

        Args:
            layer (Node | str): animLayerノードまたはその名前。

        Returns:
            str: animLayerノードの名前。

        Raises:
            TypeError: layerがanimLayerノード・名前以外の場合。
            RuntimeError: layerの名前を解決できない場合。
        """
        # nodes.nodeが ..plugs.plugを逆方向importするため、使う時点で読み込む。
        from ..nodes.node import Node

        if isinstance(layer, bool) or not isinstance(layer, (str, Node)):
            raise TypeError("layerはanimLayerノードか、その名前か、Noneで指定してください")
        layer_node = Node._resolve_input(layer)
        if not layer_node.isType("animLayer"):
            raise TypeError(f"layerはanimLayerノードで指定してください: {layer_node._full_name()}")
        return layer_node._full_name()

    def _layer_inputs(self):
        """アニメーションレイヤーのブレンドのつながりを上からたどり、各レイヤーの入力を集める。

        :meth:`getAnimLayers` と同じ決まり(プロキシの元・muteのinput・pairBlendで使っている入力)でたどる。

        Returns:
            tuple[list[tuple[str, Plug]], Plug]: 上から順の(レイヤー名, ブレンドノードのinputB)の組と、
                つながりのいちばん手前の入力(最後のブレンドノードのinputA。レイヤーが無ければ自身)。
        """
        current = self
        visited = set()
        while om2.MFnAttribute(current.mplug().attribute()).isProxyAttribute:
            name = current._full_name()
            if name in visited:
                return [], self
            visited.add(name)
            current = current._source_plug()
            if current is None:
                return [], self
        axis = current.getAttributeName(kind="short")[-1].upper()
        visited.clear()
        inputs = []
        base = self
        while True:
            source = current._source_plug()
            if source is None or source._full_name() in visited:
                break
            visited.add(source._full_name())
            node = source.getNode()
            kind = node.getType()
            if kind == "mute":
                current = node.getPlug("input")
                continue
            if kind == "pairBlend":
                suffix = source.getAttributeName(kind="short")[-2:]
                mode = node.getPlug("rm" if suffix.startswith("r") else f"{suffix}m").get()
                driver = mode if mode in (1, 2) else node.getPlug("currentDriver").get()
                current = node.getPlug(f"i{suffix}{'2' if driver == 2 else '1'}")
                continue
            # listConnections(type="animLayer")と同じく、messageの出力先のanimLayerを接続順に集める。
            targets = (om2.MFnDependencyNode(target.node()) for target in node._dependency_fn().findPlug("message", False).destinations())
            layers = [target.name() for target in targets if target.typeName == "animLayer"]
            if not layers or not node.hasAttr("inputA"):
                break
            suffix = axis if kind == "animBlendNodeAdditiveRotation" else ""
            inputs.append((layers[0], node.getPlug(f"inputB{suffix}")))
            current = base = node.getPlug(f"inputA{suffix}")
        return inputs, base

    def _raw_default(self):
        """アトリビュートの定義の既定値を、単位付きのom2の値のまま返す。

        アトリビュートの複製やリセットで使う。

        Returns:
            object | None: 既定値(MAngle・MDistance・MTime・数値・tuple・enumのint)。対応していない型ならNone。

        Raises:
            RuntimeError: ノードが無効な場合、またはアトリビュートが削除されている場合。
        """
        self._require_valid()
        attr = self._mplug.attribute()
        if attr.hasFn(om2.MFn.kNumericAttribute):
            return om2.MFnNumericAttribute(attr).default
        if attr.hasFn(om2.MFn.kUnitAttribute):
            return om2.MFnUnitAttribute(attr).default
        if attr.hasFn(om2.MFn.kEnumAttribute):
            return om2.MFnEnumAttribute(attr).default
        return None

    def _layer_anim_curve(self, layer):
        """アニメーションレイヤーで、このPlugの値を持つanimCurveを取得する。

        getAnimCurveでlayerを指定したときに使う。

        Args:
            layer (Node | str): animLayerノードか、その名前。

        Returns:
            Node | None: animCurveノード。無ければNone。

        Raises:
            TypeError: layerがanimLayerノードでも名前でもない場合。
            RuntimeError: layerの名前に当たるレイヤーが見つからない場合。
        """
        # nodes.nodeが ..plugs.plugを逆方向importするため、使う時点で読み込む。
        from ..nodes.node import Node

        name = self._anim_layer_name(layer)
        curves = cmds.animLayer(name, query=True, findCurveForPlug=self._full_name())
        if curves:
            return Node._from_name(curves[0])
        if name == cmds.animLayer(query=True, root=True) and self._anim_layer_names() == [name]:
            # どのレイヤーにも属さないプラグのベースのカーブは直接接続されている(findCurveForPlugは返さない)。
            return self.getAnimCurve()
        return None

    def _source_plug(self, skipConversionNodes=True):
        """このPlug自身の入力元のPlugを返す(``getConnections(input=True)`` の絞り込みなしの本体)。

        有効かどうかは呼び出し側が確かめておく。子・マルチアトリビュートの要素の接続は調べない。

        Args:
            skipConversionNodes (bool): Trueなら、unitConversion系のノードを飛ばした先のPlugを返す。

        Returns:
            Plug | None: 入力元のPlug。未接続ならNone。
        """
        sources = [self._mplug.source()] if skipConversionNodes else self._mplug.connectedTo(True, False)
        return Plug(self._node_from_mplug(sources[0]), sources[0]) if sources and not sources[0].isNull else None

    def _destination_plugs(self, skipConversionNodes=True):
        """このPlug自身の出力先のPlugを返す(``getConnections(output=True)`` の絞り込みなしの本体)。

        有効かどうかは呼び出し側が確かめておく。子・マルチアトリビュートの要素の接続は調べない。

        Args:
            skipConversionNodes (bool): Trueなら、unitConversion系のノードを飛ばした先のPlugを返す。

        Returns:
            list[Plug]: 出力先のPlug。未接続なら空リスト。
        """
        targets = self._mplug.destinations() if skipConversionNodes else self._mplug.connectedTo(False, True)
        return [Plug(self._node_from_mplug(plug), plug) for plug in targets]

    def _set_template(self, value, safe, *, fast, check=False, unit=None, timeUnit=None, uiUnits=False, _writer=None, **options):
        """set()の共通の流れを受け持つ。

        受け持つのは、safeでのUndoのまとめ・マルチアトリビュート全体の拒否・fastに対応していない型の事前の確認・
        safeでの例外の吸収。派生クラスが上書きするのは、値を書き込む :meth:`_set_value` と、
        safeでやり直す :meth:`_set_children_safely` だけ。Undoチャンクの名前は ``mlib<クラス名>Set``。

        Args:
            value (object): 書き込む値。
            safe (bool): Trueなら、失敗を例外にせず数える。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、書き込む前に値が有限かを確かめ、書き込めるかの確認を書き込み側へ指示する。
            unit (str | None): 数値の角度の単位。Noneは度。ここで一度だけラジアンへ換算し、
                書き込みとsafeのやり直しには内部単位の値を渡す。
            timeUnit (str | None): 数値の時間の単位。Noneはフレーム。unitと同じく、ここで一度だけ秒へ換算する。
            uiUnits (bool): Trueなら、UIの単位の数値。unit・timeUnitとは同時に指定できない。
            _writer (callable | None): 内部専用。値の書き込みに使う関数(既定は自身の ``_set_value``)。
                Transformが、Double3の回転の変換を通さずに基底の書き込みを使うときに ``Plug._set_value`` を渡す。
            **options: ``_set_value`` と ``_set_children_safely`` へ渡す追加の指定。

        Returns:
            int | None: safe=Falseなら値を返さない。safe=Trueなら、成功は0、失敗は失敗の数。

        Raises:
            TypeError: safe・fast・checkがboolでない場合、またはマルチアトリビュート全体に設定しようとした場合。
                safe=Trueでも例外にする。safe=Falseなら、unit・timeUnitが文字列でもNoneでもない場合にも送出する。
            ValueError: safe=Falseで、unit・timeUnitが対応していない場合、またはuiUnits=Trueと同時に指定した場合。
                safe=Trueでは、どちらも書き込む前の失敗として1を返す。
            NotImplementedError: fastに対応していない型の場合。safe=Trueでも例外にする。
        """
        _require_bool(safe, "safe")
        _require_bool(fast, "fast")
        _require_bool(check, "check")
        options["uiUnits"] = uiUnits
        options["check"] = check
        # 通常の書き込みは1回のsetAttrなので、チャンクを開かない(子ごとに書く経路は、その場所で開く)。
        # safeのやり直しは子ごとに書くため、1回のUndoにまとめる。
        with undoChunk(f"mlib{type(self).__name__}Set") if safe and not fast else nullcontext():
            if self.isMulti():
                raise TypeError(_MULTI_SET_MESSAGE)
            if safe and fast and self.isValid() and self.mplug().isCompound:
                # 未対応の子を、ロックや入力値の失敗に読み替えて部分更新しない。
                require_supported_type(self.mplug())
            try:
                # uiUnitsの型の誤りは従来どおり書込み側で扱い、ここではTrueだけをUI単位とみなす。
                angle_unit = _plain_angle_unit(unit, uiUnits is True)
                time_unit = _plain_time_unit(timeUnit, uiUnits is True)
            except (TypeError, ValueError):
                if not safe:
                    raise
                return 1
            if (angle_unit == "deg" or time_unit == "frame") and self.isValid():
                # 角度・時間の数値を一度だけrad・秒へ換算する。以降の書込み・再試行は内部単位で扱う。
                # その単位の成分を持たないPlugは、子をたどらない。
                kinds = self._unit_kinds()
                if "angle" in kinds:
                    value = _convert_angles(self._mplug, value, angle_unit)
                if "time" in kinds:
                    value = _convert_times(self._mplug, value, time_unit)
            if check:
                try:
                    # NaN・無限大はMayaがそのまま受け取るので、確かめる指定のときは書き込む前に拒否する。
                    _require_finite_value(value)
                except ValueError as error:
                    if not safe:
                        raise ValueError(f"{error}: {self._full_name() if self.isValid() else '<無効なPlug>'}") from None
                    return 1
            try:
                writer = self._set_value if _writer is None else partial(_writer, self)
                writer(value, fast=fast, **options)
            except NotImplementedError:
                raise
            except (RuntimeError, TypeError, ValueError):
                if not safe:
                    raise
                options.pop("check")
                return self._set_children_safely(value, fast=fast, **options)
            return 0 if safe else None

    def _set_value(self, value, *, uiUnits=False, fast=False, check=False):
        """値の型と単位を揃えて、指定した方法(cmdsかOpenMaya)で書き込む。

        safeのやり直しとUndoチャンクは、呼び出し元で扱う。

        Args:
            value (object): 書き込む値。
            uiUnits (bool): TrueならUI単位から内部単位へ変換する。
            fast (bool): TrueならOpenMayaで直接更新する。
            check (bool): Trueなら、書き込む前に、書き込めるかを確かめる。

        Returns:
            None: 値を返さない。
        """
        _require_bool(uiUnits, "uiUnits")
        self._require_valid()
        if check:
            self._require_writable()
        if uiUnits:
            value = _convert_units(self._mplug, value, to_ui=False)
        # 数値・文字列はマトリクスの入力に当たらないため、型の判定(attributeType)を省く。
        if not isinstance(value, (int, float, str)) and attributeType(self._mplug) is None:
            # mlib.reload()でmathsが作り直された後も現在のMatrix型を返すため、使う時点で読み込む。
            from ..maths import Matrix

            if isinstance(value, om2.MTransformationMatrix):
                # MatrixはMTransformationMatrixを直接受け付けないため、マトリクスへ変換してから渡す。
                self._set_generic_matrix(Matrix(value.asMatrix()), fast)
                return
            if isinstance(value, om2.MMatrix) or (isinstance(value, (list, tuple)) and len(value) == 16):
                self._set_generic_matrix(Matrix(value), fast)
                return
        if fast:
            # 単位を持つ値は、通常(cmds)と同じく自身の単位で読み、OpenMayaの書き込みへは内部単位の数値で渡す。
            if isinstance(value, om2.MAngle):
                value = value.asRadians()
            elif isinstance(value, om2.MDistance):
                value = value.asCentimeters()
            elif isinstance(value, om2.MTime):
                value = value.asUnits(om2.MTime.kSeconds)
            # 書き込めるかは、確かめる指定なら上で確かめ済み。それ以外はMayaの拒否に任せる。
            set_plug(self._mplug, value, _skip_writable_check=True)
            return
        value = _convert_units(self._mplug, value)
        if isinstance(value, str):
            set_attr(self._full_name(), value, type="string", fast=False)
            return
        if isinstance(value, (list, tuple)):
            attr_type = attributeType(self._mplug)
            if attr_type in _SCALAR_ARRAY_TYPES:
                set_attr(self._full_name(), value, type=attr_type, fast=False)
            elif attr_type in _LENGTH_PREFIXED_ARRAY_TYPES:
                set_attr(self._full_name(), len(value), *value, type=attr_type, fast=False)
            else:
                set_attr(self._full_name(), *value, fast=False)
            return
        set_attr(self._full_name(), value, fast=False)

    def _set_children_safely(self, value, *, uiUnits=False, fast=False):
        """失敗したコンパウンドアトリビュートの値を、子の定義順に1つずつやり直し、失敗の数を返す。

        子の値に分けられない場合や、やり直しを終えられない失敗は1とする。書き込めた子は戻さない。

        Args:
            value (object): 最初の設定へ渡した値。
            uiUnits (bool): 子のsetへ渡す単位の指定。
            fast (bool): 子のsetへ渡す、更新の方法。

        Returns:
            int: 子の失敗の数。子の値に分けられない失敗は1。
        """
        if not self.isValid() or not self.mplug().isCompound:
            return 1
        try:
            _require_bool(uiUnits, "uiUnits")
            values = tuple(value)
            if len(values) != self.mplug().numChildren():
                return 1
            failures = 0
            for index, child_value in enumerate(values):
                # 値は_set_templateで内部単位へ換算済み(uiUnitsはUI単位のまま)。
                failures += self[index].set(
                    child_value, safe=True, unit=None if uiUnits else "rad", timeUnit=None if uiUnits else "sec", uiUnits=uiUnits, fast=fast
                )
            return failures
        except NotImplementedError:
            raise
        except (RuntimeError, TypeError, ValueError):
            return 1

    def _get_value(self):
        """アトリビュートの値を評価して取得する。

        最初に呼んだときに読み取り関数を選んで覚えておき、値そのものは毎回読み直す。
        generic/kAnyがマトリクスかどうかも値を読むときに調べ、Pythonのクラスは変えない。

        - bool/int/float系の数値、角度・距離・時間の単位付き、enum、文字列と、対応している型付きの並びは、
          Maya API 2.0で直接読む。MELコマンドを往復しないので速い。角度はrad、距離はcm、時間は秒(内部単位)で返す。
        - messageアトリビュート・componentListなど、om2で読む関数が無いものは ``cmds.getAttr`` で読む。
          meshの頂点(vrts)の子は、子では0になるので、親の値を ``cmds.getAttr`` で読んでその成分を返す。
        - cmdsでも値を表示できないtyped data(meshなどの形状のデータ、Maya内部のdataPolyComponent・attributeAliasなど)は、
          値が入っていなければNone、入っていればNotImplementedError。

        Returns:
            object: アトリビュートの値。文字列・数値・並び・Noneなど、実際のアトリビュートの型による。
                ``cmds.getAttr`` で読んだ結果が、tupleを1つだけ入れたリストなら、そのtupleを返す。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合
                (:meth:`isValid` が ``False``。削除前の古い値は返さない)。
                Maya内部のデータ型(nurbsSurfaceの ``patchUVIds`` など)の、まだ無い
                マルチアトリビュートの要素の場合も含む(値を読むとMayaが異常終了することがあるため。
                :func:`mlib.core.attributeType.is_internal_data_type`)。
            NotImplementedError: cmdsでも値を表示できないtyped dataに、値が入っている場合。
        """
        self._require_valid()
        reader = self._reader
        if reader is None:
            # アトリビュートの型は変わらないため、読み方はPlugごとに一度だけ選ぶ。
            reader = self._reader = value_reader(self._attribute)
        if reader is not False:
            return reader(self._mplug)

        if is_internal_data_type(self._mplug) and not _multi_element_exists(self._mplug):
            raise RuntimeError(f"内部データ型の、存在しないマルチアトリビュートの要素は読み取れません: {self._full_name()}")
        if self._attribute.hasFn(om2.MFn.kTypedAttribute) and om2.MFnTypedAttribute(self._attribute).attrType() not in _CMDS_READABLE_DATA:
            # cmds.getAttrでも値を表示できない型(Noneを返してエラーを表示する)。値が入っていなければNone。
            try:
                if typed_data(self._mplug).isNull():
                    return None
            except RuntimeError:
                pass
            raise NotImplementedError(f"このデータ型の値はPlugでは読み取れません({attributeType(self._mplug)}): {self._full_name()}")
        if attributeType(self._mplug) is None and om2.MFnAttribute(self._attribute).readable:
            # generic/kAnyの参照型は固定し、実際の値を読む時だけマトリクスを判定する。
            # 数値などMObjectを持たない値は、従来のcmds読取へ委譲する。
            try:
                data = self._mplug.asMObject()
            except RuntimeError:
                data = None
            if data is not None and not data.isNull() and data.hasFn(om2.MFn.kMatrixData):
                # 同上(mlib.reload()後も現在のMatrix型を返す)。
                from ..maths import Matrix

                return Matrix._wrap(om2.MFnMatrixData(data).matrix())
        if self._mplug.isChild and _reads_parent_with_cmds(self._attribute):
            parent = self._mplug.parent()
            index = next(i for i in range(parent.numChildren()) if parent.child(i).attribute() == self._attribute)
            values = cmds.getAttr(f"{self.getNode()._full_name()}.{parent.partialName(includeNonMandatoryIndices=True, useLongNames=True)}")
            return values[0][index]
        value = cmds.getAttr(self._full_name())
        if isinstance(value, list) and len(value) == 1 and isinstance(value[0], tuple):
            return tuple(value[0])
        return value

    @staticmethod
    def _under_multi_element(mplug):
        """Plugが、マルチアトリビュート・その要素・要素の下のアトリビュートのどれかかを判定する。

        Args:
            mplug (om2.MPlug): 調べるPlug。

        Returns:
            bool: 自身がマルチアトリビュートか、自身か親のどれかがマルチアトリビュートの要素ならTrue。
        """
        if mplug.isArray:
            return True
        current = mplug
        while True:
            if current.isElement:
                return True
            if not current.isChild:
                return False
            current = current.parent()

    def _record_connection_value(self):
        """今の(接続されていない)値をUndoに記録し、接続をUndoしたときに元の値へ戻せるようにする。

        対象は、マルチアトリビュートの要素とその下のアトリビュートだけ。それ以外は、接続のUndoで
        Mayaが元の値へ戻す(``blendWeighted.input[n]`` のような要素は、Undoで値が0になる)。
        まだ無いマルチアトリビュートの要素は作らない。対象は、数値・単位付き・enumなど、
        共通の数値の操作で扱えるものだけ。Undoが無効なら記録されないので、同じ値の書き込みそのものを省く。
        """
        mp = self._mplug
        if not self._under_multi_element(mp):
            return
        for current in _ancestor_plugs(mp):
            if current.isElement and current.logicalIndex() not in current.array().getExistingArrayAttributeIndices():
                return
        attribute = mp.attribute()
        fn = om2.MFnAttribute(attribute)
        if not fn.writable or fn.isProxyAttribute or mp.isArray:
            return
        # 未初期化matrix/typed、proxyは同値の取得自体が成立しない場合がある。
        # 接続のUndoで定数が失われる数値・単位・enumだけをここで記録する。
        if attribute.hasFn(om2.MFn.kNumericAttribute) or attribute.hasFn(om2.MFn.kUnitAttribute) or attribute.hasFn(om2.MFn.kEnumAttribute):
            if not _undo_recording():
                return
            self.set(self.get(unit="rad", timeUnit="sec"), unit="rad", timeUnit="sec")

    def _compound_descendants(self):
        """コンパウンドアトリビュートの子孫のMPlugを、親から定義順に返す。

        Returns:
            list[om2.MPlug]: 子孫のMPlug。コンパウンドアトリビュートでなければ空。マルチアトリビュートの要素は含めない。
        """
        result = []

        def visit(mplug):
            """子を親の直後に並べる。"""
            if not mplug.isCompound:
                return
            for index in range(mplug.numChildren()):
                child = mplug.child(index)
                result.append(child)
                visit(child)

        visit(self._mplug)
        return result

    def _has_input_from(self, source):
        """sourceからの入力があるか判定する。直接の入力と、unitConversionなどの変換ノードを通した入力の両方を見る。

        Args:
            source (Plug): 接続元。

        Returns:
            bool: Mayaが同じ接続とみなす入力がある場合はTrue。
        """
        direct = self._mplug.connectedTo(True, False)
        if not direct:
            return False
        source_mplug = source.mplug()
        if direct[0] == source_mplug:
            return True
        upstream = self._mplug.source()
        return not upstream.isNull and upstream == source_mplug

    def _existing_connection_target(self, source, next_available):
        """skipExisting=Trueの接続で、既にある同じ接続の接続先を返す。

        Args:
            source (Plug): 接続元。
            next_available (bool): マルチアトリビュートの要素から探すか。

        Returns:
            Plug | None: 同じ接続の接続先。無ければNone。
        """
        if next_available and self.isMulti():
            for element in self.getElement():
                if element._has_input_from(source):
                    return element
            return None
        return self if self._has_input_from(source) else None

    def _get_at_time(self, time, unit, time_unit, ui_units, **options):
        """現在時刻を動かさず、指定の評価コンテキストでgetを呼ぶ。

        Args:
            time (float | om2.MTime): UI時間単位のフレームか、単位を持つ時刻。
            unit (str | None): 返す角度の単位。
            time_unit (str | None): 返す時間の値の単位。
            ui_units (bool): Trueなら返す数値をUI単位へ換算する。
            **options: getへそのまま渡す、派生クラスの追加の指定(MatrixPlugの ``transformation``)。

        Returns:
            object: 通常のgetと同じ型の値。

        Raises:
            TypeError: timeの型が不正な場合。
            ValueError: timeが有限でない場合。
            NotImplementedError: cmds.getAttrでの読み取りが必要な型の場合。
        """
        when = om2.MTime(time) if isinstance(time, om2.MTime) else om2.MTime(_finite(time, "time"), om2.MTime.uiUnit())
        _finite(when.asUnits(om2.MTime.kSeconds), "time")
        self._require_valid()
        leaves = self.getDescendants(leaves=True) if self.isMulti() or self.isCompound() else [self]
        for leaf in leaves:
            if type(leaf).get is Plug.get and value_reader(leaf._attribute) is False:
                raise NotImplementedError(f"指定時刻の取得はOpenMayaで読み取れる型だけに対応しています: {leaf._full_name()}")
        # 時刻のコンテキストの下では、まだ評価していない要素(値だけの要素)が数えられないことがあるので、
        # マルチアトリビュートの要素は今のコンテキストで先に集め、コンテキストの下では値だけを読む。
        elements = list(self.getElement()) if self.isMulti() else None
        # Mayaが参照するコンテキストを評価終了まで保持する。式の一時値にすると参照が失われる。
        context = om2.MDGContext(when)
        previous = context.makeCurrent()
        try:
            if elements is not None:
                return {element.mplug().logicalIndex(): element.get(unit=unit, timeUnit=time_unit, uiUnits=ui_units, **options) for element in elements}
            return self.get(unit=unit, timeUnit=time_unit, uiUnits=ui_units, **options)
        finally:
            previous.makeCurrent()

    def _require_range_order(self, fn, numbers, angle_unit, time_unit):
        """片側だけを設定するときに、設定済みの反対側と矛盾しないことを確かめる。

        Mayaは、最小と最大が逆になる値を、警告を出すだけで無視するため。

        Args:
            fn (om2.MFnNumericAttribute | om2.MFnUnitAttribute): 対象の定義。
            numbers (dict[str, float]): ``"Min"`` か ``"Max"`` をキーにした、``cmds.addAttr`` の単位へ換算した設定値。
            angle_unit (str): 角度の数値の単位。
            time_unit (str): 時間の数値の単位。

        Raises:
            ValueError: 最小値が既存の最大値より大きい、または最大値が既存の最小値より小さい場合。
        """
        for kind, number in numbers.items():
            opposite = "Max" if kind == "Min" else "Min"
            if not getattr(fn, f"has{opposite}")():
                continue
            limit = getattr(fn, f"get{opposite}")()
            if isinstance(limit, tuple):
                continue
            limit = self._range_input(fn, limit, angle_unit, "setRange", time_unit)
            if (kind == "Min" and number > limit) or (kind == "Max" and number < limit):
                raise ValueError(f"setRangeの値が現在の{'最小値' if opposite == 'Min' else '最大値'}と矛盾します: {self._full_name()}")

    def _range_input(self, fn, value, angle_unit, method, time_unit="frame"):
        """setRangeの値を、``cmds.addAttr`` が受け取る単位の数値へ換算する。

        ``cmds.addAttr`` は角度をrad、距離をcm、時間を現在の時間単位で受け取る(:meth:`Node.addAttr` と同じ換算)。

        Args:
            fn (om2.MFnNumericAttribute | om2.MFnUnitAttribute): 対象の定義。
            value (object): 数値または単位付きの値。
            angle_unit (str): 角度の数値の単位(``"deg"`` / ``"rad"``)。
            method (str): 例外メッセージに使うメソッド名。
            time_unit (str): 時間の数値の単位(``"frame"`` / ``"sec"``)。

        Returns:
            float: 換算した値。

        Raises:
            TypeError: 数値・対応する単位付きの値以外の場合。
        """
        if isinstance(fn, om2.MFnUnitAttribute):
            unit_type = fn.unitType()
            cls, internal = {
                om2.MFnUnitAttribute.kAngle: (om2.MAngle, om2.MAngle.kRadians),
                om2.MFnUnitAttribute.kDistance: (om2.MDistance, om2.MDistance.kCentimeters),
                om2.MFnUnitAttribute.kTime: (om2.MTime, om2.MTime.kSeconds),
            }[unit_type]
            if isinstance(value, cls):
                quantity = value
            elif isinstance(value, (int, float)) and not isinstance(value, bool):
                if cls is om2.MAngle:
                    quantity = om2.MAngle(value, om2.MAngle.kDegrees if angle_unit == "deg" else om2.MAngle.kRadians)
                elif cls is om2.MTime:
                    quantity = _time_quantity(value, time_unit)
                else:
                    quantity = cls(value, internal)
            else:
                raise TypeError(f"{method}には数値か{cls.__name__}を指定してください: {value}")
            return quantity.asUnits(om2.MTime.uiUnit() if cls is om2.MTime else internal)
        _require_number(value, method)
        return float(value)

    def _set_generic_matrix(self, matrix, fast):
        """generic/kAnyのアトリビュートへ定数のマトリクスを書き込む。

        通常は ``cmds.setAttr(type="matrix")`` を使い、fastではマトリクスのデータをMPlugへ直接設定する。
        Mayaの ``setAttr`` がマトリクスのデータを受け付けないアトリビュート(``choice.input`` などの組み込みの
        generic)では、保存したシーンをMayaが読み込めなくなる(``setAttr`` の行がエラーになり、値が失われる)。
        そのため、fastでも書き込まずにTypeErrorにする。

        Args:
            matrix (Matrix): 書き込む値。
            fast (bool): TrueならOpenMayaで直接更新する。

        Raises:
            TypeError: アトリビュートがマトリクスのデータを受け付けない場合。
            RuntimeError: ロック・入力接続・書込み禁止の場合。
        """
        name = self._full_name()
        message = f"{name}に定数のマトリクスを設定できません: Mayaはこのアトリビュートにマトリクスのデータを受け付けません(保存したシーンで復元できません)。代わりにholdMatrix.outMatrixのようなマトリクスの出力を接続してください"
        if not fast:
            try:
                set_attr(name, *tuple(matrix), type="matrix", fast=False)
            except RuntimeError as error:
                if "does not accept data of type" in str(error):
                    raise TypeError(message) from None
                raise
            return
        accepted = (
            None if self._static_attribute else cmds.addAttr(f"{self._node._full_name()}.{om2.MFnAttribute(self._attribute).name}", query=True, dataType=True)
        )
        if not accepted or "matrix" not in accepted:
            raise TypeError(message)
        try:
            self._mplug.setMObject(om2.MFnMatrixData().create(matrix))
        except RuntimeError:
            self._require_writable()  # 拒否された理由が分かれば、その文言の例外にする。
            raise

    @staticmethod
    def _connection_results(pairs, node_type, exact, as_pair, as_node, index):
        """接続の組を相手のノードの型で絞り、最初に出てきた順のPlug・Nodeの一覧にする。

        重複を除いたあとでindexを当てはめる。組で返すときは、入力の向きでも自身側を先にする。

        Args:
            pairs (Iterable[tuple[Plug, Plug]]): (自身側, 相手側)の並び。
            node_type (str | None): 相手のMayaのノード型。Noneなら型で絞らない。
            exact (bool): Trueならノード型名が完全に一致するものだけ。Falseなら派生した型も含める。
            as_pair (bool): Trueなら、自身側と相手側の組で返す。
            as_node (bool): Trueなら、相手側だけをNodeにする。
            index (int | None): 結果の、Pythonでの位置の番号。負の数も使える。

        Returns:
            Plugs | Nodes | list | Plug | Node | tuple | None: 一覧(PlugならPlugs、NodeならNodes、組ならlist)、
                またはindexで選んだ1件。範囲外ならNone。
        """
        result, seen = [], set()
        for local, remote in pairs:
            node = remote.getNode()
            if node_type and not (node.getType() == node_type if exact else node.isType(node_type)):
                continue
            key = (local._full_name() if as_pair else None, node._full_name() if as_node else remote._full_name())
            if key in seen:
                continue
            seen.add(key)
            target = node if as_node else remote
            result.append((local, target) if as_pair else target)
        if index is not None:
            try:
                return result[index]
            except IndexError:
                return None
        if as_pair:
            return result
        if as_node:
            # 循環参照の回避: nodesがplugsを参照するため、使う時点で読み込む。
            from ..nodes.node import Nodes

            return Nodes._wrap(result)
        return Plugs._from_plugs(result)

    @contextmanager
    def _temporarily_unlocked_connection_path(self, enabled, *, fast=False):
        """接続先とその上のロックを一時的に外し、外した逆の順にロックし直す。

        もとからロックされていたPlugだけを戻す。接続を変えたことでnetworkedのMPlugが
        使えなくなる場合に備え、戻すときは覚えておいたアトリビュートのパスからPlugを取得し直す。

        Args:
            enabled (bool): Trueなら自身と上位のロックを一時解除する。
            fast (bool): ロックの解除と復元へ同じ更新経路を渡す。

        Yields:
            None: 接続の編集を行う区間。

        Note:
            解除途中の失敗は解除処理が復元を試みる。編集後の復元失敗はその例外を送出し、
            残りの復元を行わない。編集も失敗していれば、その例外を ``__context__`` に残す。
            接続の変更や値をロールバックするコンテキストではない。
        """
        unlocked = self._unlock_connection_path(fast=fast) if enabled else []
        # networked MPlugは接続変更で失効するため、復元先は変更前のパスを保持し、
        # 復元時に所有ノードから現在の参照を取り直す。
        paths = [self._plug_path(plug.mplug()) for plug in unlocked]
        try:
            yield
        finally:
            for path in reversed(paths):
                self.getNode().getPlug(path).setFlags(locked=True, fast=fast)

    def _unlock_connection_path(self, *, fast=False):
        """自身とその上のロックを一時的に外し、あとでロックし直すPlugを返す。

        Args:
            fast (bool): ロックを外すときと、途中で失敗してロックし直すときに渡す、更新の方法。

        Returns:
            list[Plug]: 実際にロックを外したPlug。上から自身への順に並ぶ。
        """
        chain = [Plug(self.getNode(), plug) for plug in _ancestor_plugs(self.mplug())]
        unlocked = []
        try:
            for item in reversed(chain):
                if item.isLocked():
                    item.setFlags(locked=False, fast=fast)
                    unlocked.append(item)
        except Exception:
            for item in reversed(unlocked):
                item.setFlags(locked=True, fast=fast)
            raise
        return unlocked

    @staticmethod
    def _plug_path(mplug):
        """ノード名を除いた、maya.cmdsで解決できるアトリビュートパスを返す。

        ロング名と、必要な論理番号(``worldMatrix[0]``、``pnts[2].pntx`` 等)・
        インスタンス番号を含み、エイリアスがあればエイリアス名を使う
        (``MPlug.name()`` のアトリビュート部分と同じ表記)。

        Args:
            mplug (om2.MPlug): 対象のプラグ。

        Returns:
            str: ``translateX`` や ``worldMatrix[0]`` のようなアトリビュートパス。
        """
        # 名前付き引数より位置引数の方が呼び出しが速いため、位置で渡す。順に
        # includeNodeName, includeNonMandatoryIndices, includeInstancedIndices,
        # useAlias, useFullAttributePath, useLongNames。
        return mplug.partialName(False, True, True, True, False, True)

    @staticmethod
    def _mplug_attribute_exists(mplug, node=None):
        """MPlugのアトリビュートが、持ち主のノードにあるか判定する(ノードは有効であること)。

        ``deleteAttr`` で削除した動的アトリビュートのMPlugは、UndoのためにアトリビュートのMObjectが
        残っている場合があり、``MObjectHandle.isValid()`` だけでは判定できない。そのため、ノードの
        ``MFnDependencyNode.attributeClass()`` で確かめる(ノードに無いアトリビュートは ``kInvalidAttr``)。

        Args:
            mplug (om2.MPlug): 判定するPlug。
            node (om2.MObject | None): 持ち主のノード。分かっているときに指定する。

        Returns:
            bool: アトリビュートが存在する場合はTrue。
        """
        attribute = mplug.attribute()
        if attribute.isNull():
            return False
        if node is None:
            node = mplug.node()
        fn = om2.MFnDependencyNode(node)
        return _attribute_class(fn, om2.MObjectHandle(attribute), attribute) != _INVALID_ATTRIBUTE

    @staticmethod
    def _mplug_name(mplug):
        """MPlugを、``Plug._full_name()`` と同じ形の、1つに決まるPlugの名前にする。

        持ち主のノードが、Undoで戻せない形で削除された(``flushUndo`` のあと・Undoが無効・シーンの
        切り替え)MPlugでは、``MPlug.node()`` を呼んだ時点でMayaが異常終了し、APIでは見分けられない。
        削除をまたいで持ち続けるなら、mlibのPlugを使う。

        Args:
            mplug (om2.MPlug): 変換するMPlug。

        Returns:
            str: ``<ノードの最短一意名>.<アトリビュートパス>``。

        Raises:
            ValueError: 空のMPlugの場合、ノードが削除されている場合、またはアトリビュートが削除されている(``deleteAttr``)場合。
        """
        # nodes → plugsの循環importを避けるため、使う時点で読み込む。
        from ..nodes.node import Node

        if mplug.isNull:
            raise ValueError("MPlugにnullは指定できません")
        node = mplug.node()
        if not om2.MObjectHandle(node).isValid():
            raise ValueError("削除されたノードのMPlugは指定できません")
        if not Plug._mplug_attribute_exists(mplug, node):
            raise ValueError("削除されたアトリビュートを指すMPlugは指定できません")
        return f"{Node._unique_node_name(node)}.{Plug._plug_path(mplug)}"

    @staticmethod
    def _deleted_attribute_error(plug):
        """ノードは残っていてアトリビュートだけが削除されたPlugなら、送出する例外を返す。

        当てはまらなければNoneを返す。

        Args:
            plug (Plug): 判定するmlibのPlug。

        Returns:
            DeletedAttributeError | None: アトリビュートが ``deleteAttr`` で削除されていれば、送出する例外。
                ノードが削除されている場合(無効なノードとして扱う)と、有効なPlugではNone。
        """
        if plug.getNode().isValid() and not plug.isValid():
            return DeletedAttributeError("アトリビュートが削除されたPlugのノードは解決できません")
        return None

    @staticmethod
    def _find_plug(mobject, name):
        """ノードのアトリビュート名(ロング名・ショート名・エイリアス)からMPlugを求める。

        ``MFnDependencyNode.findPlug()`` はエイリアスを扱わない。そのため、見つからなければ
        エイリアスの一覧(``bs.smile`` → ``weight[0]`` など)からアトリビュートのパスを求めて探す。

        Args:
            mobject (om2.MObject): 持ち主のノード。
            name (str): アトリビュート名。

        Returns:
            om2.MPlug | None: 見つかったPlug。アトリビュートが無ければNone。
        """
        fn = om2.MFnDependencyNode(mobject)
        try:
            return fn.findPlug(name, False)
        except RuntimeError:
            pass
        for alias, attribute_path in fn.getAliasList():
            if alias == name:
                return Plug._attribute_path_plug(mobject, attribute_path)
        return None

    @staticmethod
    def _has_out_of_range_index(attribute_path):
        """アトリビュートパスが :data:`MAX_LOGICAL_INDEX` を超える論理番号を含むか判定する。

        Args:
            attribute_path (str): ノード名を含まないアトリビュートパス(``input1D[4294967296]`` など)。

        Returns:
            bool: 範囲外の番号を含む場合はTrue。
        """
        return any(int(index) > MAX_LOGICAL_INDEX for index in _PLUG_PATH_INDEX.findall(attribute_path))

    @staticmethod
    def _has_unresolved_index(mplug):
        """論理番号が決まっていない(-1の)マルチアトリビュートの要素を途中に含むPlugか判定する。

        コンパウンドアトリビュートでもあるマルチアトリビュートの子を、``findPlug("input3Dx")`` のように
        要素を指定せずに取得すると、``input3D[-1].input3Dx`` のようなPlugになり、maya.cmdsでは扱えない。

        Args:
            mplug (om2.MPlug): 判定するPlug。

        Returns:
            bool: 決まっていない番号を含めばTrue。
        """
        current = mplug
        while True:
            if current.isElement:
                if current.logicalIndex() < 0:
                    return True
                current = current.array()
            elif current.isChild:
                current = current.parent()
            else:
                return False

    @staticmethod
    def _attribute_path_plug(mobject, attribute_path, first=None):
        """ノードとアトリビュートのパス(``input1D[3]``、``pnts[2].pntx`` など)からMPlugを求める。

        ``.`` で区切った各部分のアトリビュート名(ロング名・ショート名。先頭はエイリアスも使える)と、
        ``[i]`` の論理番号を順にたどる。まだ無いマルチアトリビュートの要素もPlugとして返すが、
        要素は作らない(シーンを変えない)。

        Args:
            mobject (om2.MObject): 持ち主のノード。
            attribute_path (str): ノード名を含まないアトリビュートのパス。
            first (om2.MPlug | None): 先頭の部分のアトリビュート名に当たるPlugがすでに分かっているときに指定する
                (transformからシェイプへ広げて探した場合など)。

        Returns:
            om2.MPlug | None: 見つかったPlug。アトリビュートとして扱えない場合はNone。たとえば、無いアトリビュート、
                範囲の指定、マルチアトリビュートでないアトリビュートへの番号、:data:`MAX_LOGICAL_INDEX` を超える番号、
                マルチアトリビュートの要素の番号を指定していない子のアトリビュートなど。
        """
        mplug = None
        for token in attribute_path.split("."):
            match = _PLUG_PATH_TOKEN.match(token)
            if match is None:
                return None
            name, indices = match.groups()
            if mplug is None:
                mplug = first if first is not None else Plug._find_plug(mobject, name)
                if mplug is None:
                    return None
            else:
                if mplug.isArray or not mplug.isCompound:
                    return None
                for child_index in range(mplug.numChildren()):
                    child = mplug.child(child_index)
                    attribute = om2.MFnAttribute(child.attribute())
                    if name in (attribute.name, attribute.shortName):
                        mplug = child
                        break
                else:
                    return None
            for digits in _PLUG_PATH_INDEX.findall(indices):
                index = int(digits)
                if not mplug.isArray or index > MAX_LOGICAL_INDEX:
                    # 範囲外の番号はelementByLogicalIndex()が別の番号へ変換してしまう
                    # (input1D[4294967296] がinput1D[0] を指す)ため、解決できない名前として扱う。
                    return None
                mplug = mplug.elementByLogicalIndex(index)
        if mplug is None or Plug._has_unresolved_index(mplug):
            # 子アトリビュート名だけを指定した場合などの未確定(-1)の番号はmaya.cmdsで解決できない。
            return None
        return mplug

    @staticmethod
    def _plug_from_path(text):
        """``"node.attr[i].child"`` の形の文字列から、ノードの部分とアトリビュートのパスをたどってMPlugを求める。

        meshの ``pnts[i]``、nurbsCurve・nurbsSurface・latticeの ``controlPoints[i]`` のように、
        コンポーネントの名前としても読めるアトリビュートは、MSelectionListが頂点・CVとして登録してしまい、
        Plugとして取り出せない。そのため、Plugの入力を求めるときは、この関数で求め直す
        (maya.cmdsの ``connectAttr``/``setAttr`` などと同じく、アトリビュートとして扱う)。
        transformの名前でシェイプのアトリビュートを指す場合(``pCube1.pnts[3]``)は、
        ただ1つのシェイプ(中間オブジェクトを除く)へ広げて探す。

        Args:
            text (str): アトリビュートを指す名前。

        Returns:
            tuple[om2.MObject | om2.MDagPath, om2.MPlug] | None: 持ち主のノード(DAGノードなら、
                名前が指すインスタンスのMDagPath)とPlug。アトリビュートとして扱えない場合
                (無いアトリビュート、範囲の指定、マルチアトリビュートでないアトリビュートへの番号など)はNone。
        """
        node_part, separator, attribute_path = text.partition(".")
        if not separator or not attribute_path:
            return None
        owner = om2.MSelectionList()
        try:
            owner.add(node_part)
        except RuntimeError:
            return None
        if owner.length() != 1:
            return None
        mobject = owner.getDependNode(0)
        dag_path = owner.getDagPath(0) if mobject.hasFn(om2.MFn.kDagNode) else None
        match = _PLUG_PATH_TOKEN.match(attribute_path.split(".", 1)[0])
        if match is None:
            return None
        first = Plug._find_plug(mobject, match.group(1))
        if first is None:
            # transformの名前でシェイプのアトリビュートを指す場合は、唯一のシェイプで探す。
            if dag_path is None or not mobject.hasFn(om2.MFn.kTransform):
                return None
            shape_path = om2.MDagPath(dag_path)
            try:
                shape_path.extendToShape()
            except RuntimeError:
                return None
            mobject, dag_path = shape_path.node(), shape_path
            first = Plug._find_plug(mobject, match.group(1))
            if first is None:
                return None
        mplug = Plug._attribute_path_plug(mobject, attribute_path, first)
        if mplug is None:
            return None
        return (dag_path if dag_path is not None else mobject), mplug

    @staticmethod
    def _unnetworked(mplug):
        """接続から得た(networkedの)MPlugを、同じアトリビュートを指す、networkedでないMPlugにする。

        networkedのMPlugは、接続を切ると破棄される。切断したあとも使うものは、これで持ち替える。

        Args:
            mplug (om2.MPlug): 変換するMPlug。

        Returns:
            om2.MPlug: networkedでなければそのまま。networkedなら、マルチアトリビュートの要素・子をたどって作り直したMPlug。
        """
        if not mplug.isNetworked:
            return mplug
        if mplug.isElement:
            return Plug._unnetworked(mplug.array()).elementByLogicalIndex(mplug.logicalIndex())
        if mplug.isChild:
            return Plug._unnetworked(mplug.parent()).child(mplug.attribute())
        return om2.MPlug(mplug.node(), mplug.attribute())

    @staticmethod
    def _resolve_input(value):
        """渡されたものをmlibのPlugにする。

        文字列は、maya.cmdsと同じ決まりで探す。``str(plug)``・``plug._full_name()`` が返す形
        (``grp1|dup.translateX``、``bs.weight[0]``、エイリアス名、``cubeShape.pnts[2].pntx`` など)も使える。

        - インスタンス化されたDAGノードのアトリビュートでは、名前が指すインスタンスのノードを持ち主にする。
        - コンポーネントの名前としても読めるアトリビュート(meshの ``pnts[i]``、nurbsCurve・latticeの
          ``controlPoints[i]`` など)は、``connectAttr`` などと同じく、アトリビュートとして扱う。

        Args:
            value (Plug | om2.MPlug | str): Plug、MPlug、または ``"node.attribute"`` の形のアトリビュート名。

        Returns:
            Plug: valueがPlugならそのまま返す(削除されていても例外にしない。``Plug.isValid()`` で
                確かめる)。それ以外は、アトリビュートの型に合ったPlug。

        Raises:
            TypeError: 対応していない型の場合、または文字列がアトリビュートを指していない場合。
            ValueError: 空文字列の場合、または空のMPlugの場合。
            MissingAttributeError: 文字列のアトリビュート(またはノード)が無い場合。
                ``AttributeError`` の派生クラス。
            RuntimeError: 文字列が複数のものに一致する場合。
                MPlugのノードが削除されている場合や、アトリビュートが ``deleteAttr`` で削除されている場合も含む
                (``Node(...)``・``Plug(...)`` を作るときと同じ。Undoで戻せない形で削除された
                ノードのMPlugは見分けられず、Mayaが異常終了する)。
        """
        # Nodeとの循環importを避け、所有ノードの解決に使うクラスをここで取得する。
        from ..nodes.node import Node, _not_unique_message

        if isinstance(value, Plug):
            return value
        if isinstance(value, om2.MPlug):
            if value.isNull:
                raise ValueError("MPlugにnullは指定できません")
            return Plug(Node(value.node()), value)
        if not isinstance(value, str):
            raise TypeError(f"Plug・om2.MPlug・アトリビュート名のどれかを指定してください: {type(value).__name__}")
        if not value:
            raise ValueError("アトリビュート名は空でない文字列で指定してください")
        selection = om2.MSelectionList()
        try:
            selection.add(value)
        except RuntimeError as error:
            matches = cmds.ls(value, long=True) or []
            if len(matches) > 1:
                raise RuntimeError(_not_unique_message(value, matches)) from error
            raise MissingAttributeError(f"アトリビュートが見つかりません: {value}") from error
        if selection.length() != 1:
            raise RuntimeError(_not_unique_message(value, cmds.ls(value, long=True) or [value]))
        try:
            mplug = selection.getPlug(0)
        except TypeError as error:
            # pnts[i]・controlPoints[i] などは頂点・CVとして登録されるため、アトリビュートパスを辿る。
            resolved = Plug._plug_from_path(value)
            if resolved is None:
                raise TypeError(f"名前がアトリビュートを指していません: {value}") from error
            owner, mplug = resolved
            return Plug(Node(owner), mplug)
        mobject, dag_path = Node._selection_owner(selection, 0, value, plug=True)
        # 選択リストから取得したばかりの有効な所有ノードなので、Node(...)の入力解決を省いて同じ型で包む。
        return Plug._wrap_owned(Node._wrap_resolved(mobject, dag_path), mplug)

    def _enum_attribute(self, caller):
        """有効性を確かめ済みの前提で、enumアトリビュートの定義を返す。

        Args:
            caller (str): エラー表示に使うメソッド名。

        Returns:
            om2.MObject: enumアトリビュートの定義。

        Raises:
            TypeError: enumアトリビュートでない場合。
        """
        attr = self._mplug.attribute()
        if not attr.hasFn(om2.MFn.kEnumAttribute):
            raise TypeError(f"{caller}にはenumアトリビュートが必要です: {self._full_name()}")
        return attr

    def _enum_field_name(self, attr, value):
        """enumの値に対応するフィールド名を返す。

        Args:
            attr (om2.MObject): enumアトリビュートの定義。
            value (int): enum値。

        Returns:
            str: フィールド名。

        Raises:
            ValueError: 対応するフィールドが無い場合(MayaのRuntimeErrorを読み替える)。
        """
        try:
            return om2.MFnEnumAttribute(attr).fieldName(value)
        except RuntimeError as error:
            raise ValueError(f"{self._full_name()}に値{value}のenumのフィールドはありません") from error

    def _label(self):
        """エラーの表示に使う名前を返す。削除されていても、作ったときのアトリビュートのパスで示す。

        Returns:
            str: 有効なら ``getName(full=True)`` と同じ名前。無効なら、ノード名(削除されていれば
                ``<削除されたノード>``)と、作ったときのアトリビュートのパス。
        """
        name = self._full_name()
        if name:
            return name
        node = self._node
        handle = node._handle
        owner = node.getName() if handle is not None and handle.isValid() else "<削除されたノード>"
        return owner + self._identity_path

    def _attribute_exists(self):
        """アトリビュートが、まだノードにあるか判定する(ノードは有効であること)。

        よく呼ばれる :meth:`_require_valid`・:meth:`_full_name` は、呼び出しの負荷を
        避けるため、同じ判定を直接書いている(変えるときは両方を揃えること)。

        Returns:
            bool: 静的アトリビュート、または削除されていない動的アトリビュートの場合はTrue。
        """
        if self._static_attribute:
            return True
        if not self._attribute_handle.isValid():
            return False
        return self._node._dependency_fn().attributeClass(self._attribute) != _INVALID_ATTRIBUTE

    def _require_valid(self, action="使用"):
        """ノードとアトリビュートが有効か確かめる。

        削除した動的アトリビュートのMPlugで値を読み書きすると、Mayaが異常終了する。削除したノードの
        MPlugは古い値を返す(Undoで戻せない形の削除では、問い合わせただけで異常終了することもある)。
        そのため、MPlugやアトリビュートを扱う前に必ず確かめる。

        - 静的アトリビュートは、ノードが有効な間は必ずあるので、ノードを確かめるだけで済む。
        - 動的アトリビュートは、ノードの ``MFnDependencyNode.attributeClass()`` で、あるかどうかを確かめる
          (:meth:`_attribute_exists`)。

        Args:
            action (str): 例外メッセージに使う動作の名詞句(``無効なPlugのため、{action}はできません``)。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        node = self._node
        handle = node._handle
        if handle is None or not handle.isValid():
            raise RuntimeError(f"無効なPlugのため、{action}はできません(ノードが削除されています)")
        if self._static_attribute:
            return
        # _attribute_exists()と同じ判定。get()/set()のたびに呼ばれるため直接書く。
        fn = node._fn_cache
        if fn is None:
            fn = node._dependency_fn()
        if not self._attribute_handle.isValid() or fn.attributeClass(self._attribute) == _INVALID_ATTRIBUTE:
            raise RuntimeError(f"無効なPlugのため、{action}はできません(アトリビュートが削除されています)")

    def _range_value(self, value, angle_unit, ui_units, time_unit=None):
        """getRange等の戻り値を、uiUnits・unit・timeUnitの指定に従って換算する。

        Args:
            value (object): 定義から読んだ値(単位付きオブジェクト・数値・tuple)。
            angle_unit (str | None): ``"deg"`` / ``"rad"``。Noneは角度を換算しない。
            ui_units (bool): Trueなら現在のUI単位の数値へ換算する。
            time_unit (str | None): ``"frame"`` / ``"sec"``。Noneは時間を換算しない。

        Returns:
            object: 換算した値。
        """
        if ui_units:
            return _convert_units(self._mplug, value)

        def convert(item):
            """単位付きの値1つを、指定された数値の単位へ換算する。"""
            if angle_unit is not None and isinstance(item, om2.MAngle):
                return item.asDegrees() if angle_unit == "deg" else item.asRadians()
            if time_unit is not None and isinstance(item, om2.MTime):
                return item.asUnits(om2.MTime.uiUnit() if time_unit == "frame" else om2.MTime.kSeconds)
            return item

        if isinstance(value, tuple):
            return tuple(convert(item) for item in value)
        return convert(value)

    def _plain_range_value(self, value, angle_unit, ui_units, time_unit):
        """定義から読んだ値を、get()と同じ規則の数値(角度・時間は指定の単位、距離はcm)へ換算する。

        Args:
            value (object): 定義から読んだ値(単位付きオブジェクト・数値・tuple)。
            angle_unit (str): ``"deg"`` / ``"rad"``。
            ui_units (bool): Trueなら現在のUI単位の数値へ換算する。
            time_unit (str): ``"frame"`` / ``"sec"``。

        Returns:
            object: 換算した値。
        """
        if ui_units:
            return self._range_value(value, angle_unit, ui_units=True, time_unit=time_unit)

        def convert(item):
            """単位付きの値1つを、get()と同じ規則の数値へ換算する。"""
            if isinstance(item, om2.MDistance):
                return item.asCentimeters()
            return item

        value = self._range_value(value, angle_unit, ui_units=False, time_unit=time_unit)
        return tuple(convert(item) for item in value) if isinstance(value, tuple) else convert(value)

    def _range_attribute_fn(self):
        """有効なことを確かめてから、範囲(最小・最大)を調べられる型のFunction Setを返す。

        Returns:
            om2.MFnNumericAttribute | om2.MFnUnitAttribute | None: 数値・単位付きの型のFunction Set。
                対応していないアトリビュートの型ならNone。
        """
        self._require_valid()
        attr = self._mplug.attribute()
        if attr.hasFn(om2.MFn.kNumericAttribute):
            return om2.MFnNumericAttribute(attr)
        if attr.hasFn(om2.MFn.kUnitAttribute):
            return om2.MFnUnitAttribute(attr)
        return None

    @staticmethod
    def _target_class(mplug):
        """MPlugに合ったPlugのクラスを選ぶ。

        マルチアトリビュート・登録したアトリビュートの型・コンパウンドアトリビュートの順に調べる
        (規則は :meth:`__new__` の説明を参照)。

        Args:
            mplug (om2.MPlug): 包むMaya API 2.0のPlug。

        Returns:
            type: Plug、またはその派生クラス。
        """
        if mplug.isArray:
            if _is_ramp(mplug):
                # RampPlugはMultiPlugを継承し、MultiPlugはPlugを継承するため循環importになる。
                from .rampPlug import RampPlug

                return RampPlug
            # 同上(MultiPlugはPlugを継承する)。
            from .multiPlug import MultiPlug

            return MultiPlug
        registry = Plug._registry
        if registry is not None:
            type_name = attributeType(mplug)
            if type_name == "matrix" and _is_xform_matrix(mplug):
                # XformMatrixPlugはPlugを継承するため循環importになる。
                from .xformMatrixPlug import XformMatrixPlug

                return XformMatrixPlug
            resolved_class = registry.lookup(type_name)
            if resolved_class is not None:
                return resolved_class
        if mplug.isCompound:
            # 同上(CompoundPlugはPlugを継承する)。
            from .compoundPlug import CompoundPlug

            return CompoundPlug
        return Plug

    @staticmethod
    def _wrap_owned(node, mplug):
        """持ち主が分かっているMPlugから、``Plug(node, mplug)`` と同じPlugを作る。

        有効なノードから今取得したMPlugに使う。ノードが有効か、MPlugの持ち主がnodeかは確かめない
        (呼び出し元が保証する)。アトリビュートの有無と、決まっていない論理番号は確かめる。

        Args:
            node (Node): Plugの持ち主のノード。有効であること。
            mplug (om2.MPlug): nodeから取得したMPlug。

        Returns:
            Plug: 型に合ったクラスの新しいオブジェクト。

        Raises:
            RuntimeError: アトリビュートが削除されている場合、または決まっていない(-1)論理番号を含む場合。
        """
        attribute = mplug.attribute()
        attribute_handle = om2.MObjectHandle(attribute)
        attribute_class = _attribute_class(node._dependency_fn(), attribute_handle, attribute)
        if attribute_class == _INVALID_ATTRIBUTE:
            raise RuntimeError("削除されたアトリビュートのPlugは作成できません")
        if (mplug.isElement or mplug.isChild) and Plug._has_unresolved_index(mplug):
            raise RuntimeError(
                f"マルチアトリビュートの要素の論理番号が未解決(-1)のPlugは作成できません: {mplug.partialName(False, True, True, True, False, True)}"
            )
        instance = object.__new__(Plug._target_class(mplug))
        instance._node = node
        instance._mplug = om2.MPlug(mplug)
        identity_path = instance._identity_path = f".{mplug.partialName(includeNonMandatoryIndices=True, includeInstancedIndices=True)}"
        instance._identity_hash = hash((hash(node), identity_path))
        instance._attribute = attribute
        instance._attribute_handle = attribute_handle
        instance._static_attribute = attribute_class == _NORMAL_ATTRIBUTE
        return instance

    def _unit_kinds(self):
        """このPlugとその下に、数値を換算する単位(角度・時間)の成分があるかを返す。

        単位は定義で決まるので、Plugごとに一度だけ調べる。孫を持つPlugとマルチアトリビュートは、
        たどらずに両方あるものとして扱う(換算する側が成分ごとに調べる)。

        Returns:
            frozenset[str]: ``"angle"`` と ``"time"`` のうち、成分があるもの。
        """
        kinds = self._unit_kinds_cache
        if kinds is None:
            mplug = self._mplug
            if mplug.isArray:
                found = {"tree"}
            elif mplug.isCompound:
                found = {_leaf_unit_kind(mplug.child(index)) for index in range(mplug.numChildren())}
            else:
                found = {_leaf_unit_kind(mplug)}
            kinds = self._unit_kinds_cache = _BOTH_UNIT_KINDS if "tree" in found else frozenset(found & _BOTH_UNIT_KINDS)
        return kinds

    def _static_entry(self):
        """静的アトリビュートのPlugを作り直すための情報を返す。持ち主のノードが名前ごとに覚える。

        静的アトリビュートは削除も改名もできないので、ノードが有効な間は同じ情報からPlugを作れる。
        登録した型のクラスは覚えず、型名から毎回選ぶ(型の登録を後から変えても、新しい登録が使われる)。

        Returns:
            tuple: :meth:`_from_static_entry` へ渡す情報。
        """
        mplug = self._mplug
        fixed = type_name = None
        if mplug.isArray:
            fixed = type(self)
        else:
            type_name = attributeType(mplug)
            if type_name == "matrix" and _is_xform_matrix(mplug):
                # 型名でなくノードの型とアトリビュートの名前で選んだクラスなので、そのまま覚える。
                fixed = type(self)
        return om2.MPlug(mplug), self._attribute, self._attribute_handle, self._identity_path, self._identity_hash, fixed, type_name, mplug.isCompound

    @staticmethod
    def _from_static_entry(node, entry):
        """ノードが覚えた静的アトリビュートの情報から、新しいPlugを作る。

        ``Plug(node, mplug)`` と同じクラスと中身になる。持ち主・未解決の論理番号・アトリビュートの
        有無は、覚えたときに確かめてあるので調べ直さない。ノードが有効なことは呼び出し元が確かめる。

        Args:
            node (Node): Plugの持ち主のノード。情報を覚えたノードと同じオブジェクト。
            entry (tuple): :meth:`_static_entry` が返した情報。

        Returns:
            Plug: 型に合ったクラスの新しいオブジェクト。
        """
        mplug, attribute, attribute_handle, identity_path, identity_hash, target, type_name, compound = entry
        if target is None:
            registry = Plug._registry
            if registry is not None:
                target = registry.lookup(type_name)
            if target is None:
                if compound:
                    # CompoundPlugはPlugを継承するため循環importになる。
                    from .compoundPlug import CompoundPlug

                    target = CompoundPlug
                else:
                    target = Plug
        instance = object.__new__(target)
        instance._node = node
        instance._mplug = om2.MPlug(mplug)
        instance._identity_path = identity_path
        instance._identity_hash = identity_hash
        instance._attribute = attribute
        instance._attribute_handle = attribute_handle
        instance._static_attribute = True
        return instance

    def _require_writable(self):
        """このPlugと、コンパウンドアトリビュートのすべての子に書き込めるか確かめる。シーンは変えない。

        Raises:
            RuntimeError: アトリビュートが無効な場合、ロックや入力の接続がある場合、または書き込めない定義の場合。
        """
        # テストがfastWrite.require_writableを差し替えて呼出し回数を数えるため、呼出し時に参照する。
        from ..core.fastWrite import require_writable

        self._require_valid()

        def check(plug):
            """コンパウンドアトリビュートの子と、マルチアトリビュートのすでにある要素だけを確かめる。まだ無い要素は作らない。"""
            require_writable(plug)
            if plug.isArray:
                for index in plug.getExistingArrayAttributeIndices():
                    check(plug.elementByLogicalIndex(index))
            elif plug.isCompound:
                for index in range(plug.numChildren()):
                    check(plug.child(index))

        check(self._mplug)

    @staticmethod
    def _node_from_mplug(mplug):
        """MPlugの持ち主のノードから、登録した型に合ったNodeを作る。

        Args:
            mplug (om2.MPlug): 持ち主のノードを取得するPlug。

        Returns:
            Node: 持ち主のノードの型に合ったオブジェクト。
        """
        # nodes.nodeが ..plugs.plugを逆方向importするため、
        # 循環回避のためここで遅延importする(mlibで意図的な相互依存の一つ)。
        from ..nodes.node import Node, _resolve_node

        # Node(mplug.node())と同じ解決(DAGは最初のパス)・型選択を、生成の入口の再判定なしで行う。
        return Node._wrap_resolved(*_resolve_node(mplug.node()))


class Plugs(_ListMethods):
    """アトリビュート(Plug)を、渡した順に重複を除いて持つコレクション。

    :class:`~mlib.nodes.node.Nodes` と同じく、同じアトリビュート(``Plug`` の ``==`` が等しいもの)は
    先に出てきた方だけを残し、渡した順を保つ。

    - ``len``・番号での取得(sliceならPlugs)・``for``・``bool``・``in``・``+``・``==``・:meth:`sort` が使える。
    - 自分に無い公開メソッドの名前(``get``・``set`` など)は、各要素の同じ名前のメソッドへ転送し、戻り値を同じ順のリストで返す。
    - Pythonのlistと同じ名前の ``append``・``extend``・``insert``・``remove``・``pop``・``index``・``count``・``clear``・``reverse`` と、
      番号への代入・``del``・``+=`` も使える。足す値は作るときと同じ決まりで確かめ、すでにある要素は足さない。
    - コピーやスライスは同じPlugを共有する。値は持たない。
    - ``maya.cmds`` へ渡すと、cmdsが並びとして各Plugの名前に展開する(マルチアトリビュート全体や
      コンパウンドアトリビュートのPlugも、要素としては名前になる)。
    - ``==`` を定義しているので、listと同じくハッシュ値を持たない。

    .. code-block:: python

        import mlib

        plugs = mlib.ls("pCube1.tx", "pCube1.ty")
        for plug in plugs:
            print(plug._full_name())

    Examples:
        >>> plugs = mlib.Plugs(["pCube1.tx", "pCube1.ty"])
        >>> plugs.append("pCube1.tz")
        >>> plugs.set(0.0)
        >>> plugs.get()
    """

    __hash__ = None  # type: ignore[assignment]

    #: 要素へ解決できない値として扱う例外。名前に当たるアトリビュートやノードが無いときは ``MissingAttributeError`` になる。
    _UNRESOLVED_ERRORS = (TypeError, ValueError, RuntimeError, MissingAttributeError)

    def __init__(self, plugs=()):
        """渡されたものをPlugにして、重複を除いて持つ。

        Args:
            plugs (Plug | om2.MPlug | str | Iterable[Plug | om2.MPlug | str]): アトリビュート、
                または ``"node.attribute"`` の形の名前。その並び(入れ子でもよい)。名前1つでも受け付ける。既定は ``()``。

        Raises:
            TypeError: アトリビュートを指さない値や、対応していない型を含む場合。
            ValueError: 空文字列や空のMPlugを含む場合。
            AttributeError: 名前に当たるアトリビュートが見つからない場合(``MissingAttributeError``)。
            RuntimeError: 無効な(削除された)アトリビュートを含む場合。
        """
        items = []
        for value in Object._flatten_inputs(plugs):
            plug = Plug._resolve_input(value)
            if not plug.isValid():
                raise RuntimeError("無効なアトリビュートは収集できません")
            items.append(plug)
        self._items = list(dict.fromkeys(items))

    def __getattr__(self, name):
        """1つのPlugのメソッドを、すべての要素へ呼ぶ関数として取得する。

        このクラスに無い公開メソッドの名前(``get``・``set`` など)を取得すると、関数が返る。
        その関数は、各要素の同じ名前のメソッドを同じ引数で順に呼び、戻り値を同じ順のリストで返す
        (:class:`~mlib.nodes.node.Nodes` と同じ)。

        - 呼ぶ前に、すべての要素がそのメソッドを持つことを確かめる。
        - 通常は1回のUndoにまとめる。``fast=True`` は、そのまま各メソッドへ渡す。
        - 要素が無いときは :class:`Plug` のメソッドの名前を受け付け、空のリストを返す。

        Args:
            name (str): 1つのPlugの公開メソッドの名前。

        Returns:
            Callable[..., list]: 各要素のメソッドを呼び、戻り値を要素の順のリストで返す関数。

        Raises:
            AttributeError: ``_`` で始まる名前の場合、またはどの要素(空なら :class:`Plug`)も持たないメソッドの名前の場合。
        """
        items = self.__dict__.get("_items")
        classes = [type(plug) for plug in items] if items else [Plug]
        if name.startswith("_") or items is None or not any(callable(getattr(cls, name, None)) for cls in classes):
            raise AttributeError(f"{type(self).__name__!r}オブジェクトにアトリビュート{name!r}はありません")

        def forward(*args, **kwargs):
            missing = [plug for plug in items if not callable(getattr(type(plug), name, None))]
            if missing:
                raise TypeError(f"{type(self).__name__}.{name}()には、すべての要素が{name}()に対応している必要があります。{missing[0]!r}は対応していません")
            with _edit_context(f"mlib{type(self).__name__}{name[:1].upper()}{name[1:]}", bool(kwargs.get("fast", False))):
                return [getattr(plug, name)(*args, **kwargs) for plug in items]

        forward.__name__ = name
        forward.__qualname__ = f"{type(self).__name__}.{name}"
        forward.__doc__ = f"各要素の {name}() を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"
        return forward

    def __iter__(self):
        """持っている順に、要素を1つずつ返す。

        Returns:
            Iterator[Plug]: 持っているPlugのイテレーター。
        """
        return iter(self._items)

    def __len__(self):
        """持っている要素の数を返す。

        Returns:
            int: 要素の数。
        """
        return len(self._items)

    def __getitem__(self, index):
        """位置の番号でPlugを、sliceで一部のコレクションを取得する。

        Args:
            index (int | slice): Pythonのリストと同じ番号。負の数も同じ決まりで扱う。

        Returns:
            Plug | Plugs: 同じPlug、または同じPlugを共有する新しいコレクション。
        """
        if not isinstance(index, slice):
            return self._items[index]
        return type(self)._from_plugs(self._items[index])

    def __repr__(self):
        """コレクションの名前と、持っているPlugを表示する。

        Returns:
            str: ``Plugs([Plug('pCube1.translateX'), ...])`` のような文字列。
        """
        return f"{type(self).__name__}({self._items!r})"

    def __eq__(self, other):
        """同じPlugを同じ順に持っているか比べる。

        Args:
            other (Plugs | list | tuple): 比べる相手。

        Returns:
            bool: 要素の数が同じで、各位置のPlugが ``==`` で等しければTrue。対応していない型にはNotImplemented。
        """
        if not isinstance(other, (list, tuple, Plugs)):
            return NotImplemented
        others = other._items if isinstance(other, Plugs) else other
        return len(self._items) == len(others) and all(a == b for a, b in zip(self._items, others))

    def __add__(self, other):
        """ほかのPlugs・list・tupleを後ろへつないだ、新しいコレクションを返す。

        作るときと同じ決まりでPlugにし、重複は先に出てきた方を残す。

        Args:
            other (Plugs | list | tuple): 後ろへつなぐPlug・名前の並び。

        Returns:
            Plugs: 左辺と同じ型の新しいコレクション。自身と相手は変えない。

        Raises:
            TypeError: 相手が対応していない型の場合、またはアトリビュートでないものを含む場合。
            AttributeError: 見つからないアトリビュートを含む場合(``MissingAttributeError``)。
            RuntimeError: 無効なアトリビュートを含む場合。
        """
        if not isinstance(other, (list, tuple, Plugs)):
            return NotImplemented
        return type(self)(self._items + list(other))

    def __radd__(self, other):
        """左辺がlist・tupleのときの ``+`` で、新しいコレクションを返す。

        Args:
            other (list | tuple): 前へつなぐPlug・名前の並び。

        Returns:
            Plugs: 右辺(自身)と同じ型の新しいコレクション。

        Raises:
            TypeError: 相手が対応していない型の場合、またはアトリビュートでないものを含む場合。
            AttributeError: 見つからないアトリビュートを含む場合(``MissingAttributeError``)。
            RuntimeError: 無効なアトリビュートを含む場合。
        """
        if not isinstance(other, (list, tuple)):
            return NotImplemented
        return type(self)(list(other) + self._items)

    def sort(self, *, key=None, reverse=False):
        """持っている並びを、その場で並べ替える。

        ``key`` を省略したら、アトリビュートの完全な名前(``Plug.getName(full=True)``)の順にする。
        並べ替わるのはこのコレクションだけで、スライスや ``+`` で作った別のコレクションの順番は変わらない
        (各要素のPlugは共有している)。

        Args:
            key (Callable[[Plug], object] | None): 各Plugから、比べるための値を返す関数。Noneなら完全な名前で比べる。既定はNone。
            reverse (bool): Trueなら大きい順。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: keyが呼び出せない場合、またはreverseがboolでない場合。
        """
        _require_bool(reverse, "reverse")
        if key is not None and not callable(key):
            raise TypeError("keyは呼び出せるオブジェクトかNoneで指定してください")
        self._items.sort(key=methodcaller("_full_name") if key is None else key, reverse=reverse)

    def getNames(self, *, full=False, removeNamespace=False):
        """持っている順に、アトリビュートの名前を返す。

        既定は :meth:`Plug.getName` を並べたもの。``full=True`` なら完全なアトリビュート名
        (``Plug.getName(full=True)`` を並べたもの。``maya.cmds`` へ渡すときに使う)。

        Args:
            full (bool): Trueなら、完全なアトリビュート名を返す。removeNamespaceとは同時に指定できない。既定はFalse。
            removeNamespace (bool): Trueなら、ノードの部分のネームスペースを取り除く(:meth:`Plug.getName` と同じ)。既定はFalse。

        Returns:
            list[str]: 各Plugの名前。無効なPlugは空文字列。

        Raises:
            TypeError: full・removeNamespaceがboolでない場合、または両方をTrueにした場合。
        """
        _require_bool(full, "full")
        _require_bool(removeNamespace, "removeNamespace")
        if full and removeNamespace:
            raise TypeError("full=TrueはremoveNamespaceと同時に指定できません")
        if full:
            return [plug._full_name() for plug in self._items]
        return [plug.getName(removeNamespace=removeNamespace) for plug in self._items]

    @classmethod
    def _from_plugs(cls, plugs):
        """すでにPlugになっている並びから、重複を除いて作る。Plugにし直す処理は省く(lsの結果で使う)。

        Args:
            plugs (Iterable[Plug]): 解決済みで有効なPlug。

        Returns:
            Plugs: 新しいコレクション。
        """
        result = object.__new__(cls)
        result._items = list(dict.fromkeys(plugs))
        return result

    def _resolve_item(self, value):
        """追加する値をPlugへ解決し、有効かを確かめる。

        Args:
            value (Plug | om2.MPlug | str): アトリビュート、または ``"node.attribute"`` の形の名前。

        Returns:
            Plug: 解決したアトリビュート。

        Raises:
            TypeError: アトリビュートを指さない値や、対応していない型の場合。
            AttributeError: 名前に当たるアトリビュートが見つからない場合(``MissingAttributeError``)。
            RuntimeError: 無効なアトリビュートの場合。
        """
        plug = Plug._resolve_input(value)
        if not plug.isValid():
            raise RuntimeError("無効なアトリビュートは収集できません")
        return plug
