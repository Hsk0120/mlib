"""アニメーションカーブの共通の操作。通常の編集はUndoでき、fastはOpenMayaで直接書き込む。"""

import math
from contextlib import contextmanager

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds

from ..common.keyframe import Keyframe, Keyframes
from ..common.units import convertAngle
from ..core.attributeType import _convert_units, _from_seconds, _to_seconds
from ..core.fastWrite import require_writable
from ..core.nodeEdit import delete_nodes
from ..decorator import _edit_context, _require_bool, undoChunk
from ..plugs.plug import Plugs
from ..util import _angle_unit, _from_radians, _time_unit, _to_radians
from .node import Node

#: コマンドの接線名からAPIの接線定数への対応。APIのSmooth等の別表記を外へ出さない。
_TANGENT_TYPES = {
    name: getattr(oma2.MFnAnimCurve, constant)
    for name, constant in (
        ("fixed", "kTangentFixed"),
        ("linear", "kTangentLinear"),
        ("flat", "kTangentFlat"),
        ("spline", "kTangentSmooth"),
        ("step", "kTangentStep"),
        ("slow", "kTangentSlow"),
        ("fast", "kTangentFast"),
        ("clamped", "kTangentClamped"),
        ("plateau", "kTangentPlateau"),
        ("stepnext", "kTangentStepNext"),
        ("auto", "kTangentAuto"),
        ("autocustom", "kTangentAutoCustom"),
        ("autoease", "kTangentAutoEase"),
        ("automix", "kTangentAutoMix"),
    )
    if hasattr(oma2.MFnAnimCurve, constant)
}
#: APIの接線定数からコマンドの接線名への逆引き。
_TANGENT_NAMES = {value: name for name, value in _TANGENT_TYPES.items()}


def _default_tangents():
    """Mayaの設定の既定の接線型(``keyTangent -q -g``)を、fastで使えるAPIの定数で返す。

    Returns:
        tuple[int, int]: 入力・出力の接線型。fastで使えない型(fixed・入力のstep/stepnext等)はautoにする。
    """
    names = cmds.keyTangent(query=True, g=True, inTangentType=True, outTangentType=True) or ["auto", "auto"]
    result = []
    for incoming, tangent_type in zip((True, False), names):
        name = str(tangent_type).lower()
        if name == "fixed" or name not in _TANGENT_TYPES or (incoming and name in ("step", "stepnext")):
            name = "auto"
        result.append(_TANGENT_TYPES[name])
    return tuple(result)


class AnimCurve(Node):
    """animCurveノードのクラス。8種類のカーブのキー・接線・外挿を編集する。

    型名の後ろの2文字が、入力(横軸)と出力(縦軸)の種類を表す(例: animCurveTAは時間→角度)。
    値の単位は次のとおり。

    - 入力がT(時間)なら、既定は現在のUIの時間単位のフレーム。各メソッドの ``timeUnit="sec"`` で秒になる。
    - 入力がU(単位なし)なら、単位の無い数値。
    - 出力がA(角度)なら、既定は度。各メソッドの ``unit="rad"`` でラジアンになる。
    - 出力がL(距離)ならcm、T(時間)ならフレーム(``timeUnit="sec"`` で秒)、U(単位なし)なら単位の無い数値。
    - 接線の角度も、既定は度。

    時間と角度の両方を持つカーブ(animCurveTA)では、unitとtimeUnitを別々に指定する。
    ドライバーのPlugの単位の変換は、DrivenKeyが受け持つ。

    通常の編集は、値をUIの単位へ換算してcmdsへ渡す。Undoが有効なら、1つのチャンクにまとめる。
    fastはUndoの設定を変えず、OpenMayaで直接書き込む。途中で失敗したときに元へ戻ることは保証しない。

    Examples:
        >>> import mlib
        >>> cmds.setKeyframe("pCube1", attribute="rotateY", time=1, value=0)
        >>> curve = mlib.getNode("pCube1_rotateY")
        >>> curve.addKey(10, 90.0, inTangentType="linear", outTangentType="linear")
        >>> curve.evaluate(5)
        >>> curve.setInfinity(post="cycle")
    """

    def isWeighted(self):
        """カーブ全体がウェイト付き接線を使うか調べる。

        キーが0個のカーブでも取得できる。個々の接線のロック状態とは別。

        Returns:
            bool: ウェイト付き接線ならTrue。

        Raises:
            RuntimeError: カーブが無効な場合。
        """
        return self._curve_fn().isWeighted

    def isTimeInput(self):
        """横軸(入力)が時間か判定する。

        Returns:
            bool: 横軸が時間ならTrue、単位なしならFalse。

        Raises:
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        self._require_valid("アトリビュートの取得")
        return self.getType()[9] == "T"

    def getKeyCount(self):
        """キーの数を取得する。

        Returns:
            int: キー数。
        """
        return self._curve_fn().numKeys

    def getKeyInputs(self, *, timeUnit="frame"):
        """各キーの入力(横軸)の値を、キーの番号順に取得する。

        入力が時間(T)のカーブではtimeUnitの単位(既定は現在のUIの時間単位のフレーム)、
        単位なし(U)のカーブでは単位の無い入力値を返す。
        単位なしのカーブでは、ドライバーのPlugのUIでの表示値へは変換しない。

        Args:
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 入力が時間のカーブでの単位。``"frame"`` はフレーム、``"sec"`` は秒。既定は ``"frame"``。
                ``"frames"`` / ``"seconds"`` などの別名も使える。入力が単位なしのカーブでは使わない。

        Returns:
            list[float]: 入力値の新しいリスト。書き換えてもカーブには反映しない。

        Raises:
            TypeError: timeUnitが文字列・None以外の場合。
            ValueError: timeUnitが未対応の単位名の場合。
        """
        time_unit = self._input_time_unit(timeUnit)
        fn = self._curve_fn()
        return [_from_seconds(self._api_number(fn.input(i)), time_unit) for i in range(fn.numKeys)]

    def getKeyValues(self, *, unit="deg", timeUnit="frame"):
        """各キーの出力(縦軸)の値を、キーの番号順に取得する。

        角度はunitの単位(既定は度)、距離はcm、時間はtimeUnitの単位(既定はフレーム)、そのほかは単位の無い値で返す。
        出力が時間のカーブは、MFnAnimCurve.value()のMayaの版による違いを避けるため、time型のキーの値のPlugから読む。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度(A)のカーブでの単位。``"deg"`` は度、``"rad"`` はラジアン。既定は ``"deg"``。
                ``"degree"`` などの別名も使える。ほかのカーブでは使わない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 出力が時間(TT・UT)のカーブでの単位。``"frame"`` は現在のUIの時間単位のフレーム、
                ``"sec"`` は秒。既定は ``"frame"``。ほかのカーブでは使わない。

        Returns:
            list[float]: 出力値の新しいリスト。書き換えてもカーブには反映しない。

        Raises:
            TypeError: unit・timeUnitが文字列・None以外の場合。
            ValueError: unit・timeUnitが未対応の単位名の場合。
        """
        angle_unit = self._output_angle_unit(unit)
        time_unit = _time_unit(timeUnit)
        fn = self._curve_fn()
        if self.getType().endswith("T"):
            return [self.getPlug("ktv")[i][1].get(timeUnit=time_unit) for i in range(fn.numKeys)]
        return [_from_radians(fn.value(i), angle_unit) for i in range(fn.numKeys)]

    def evaluate(self, input, *, unit="deg", timeUnit="frame"):
        """指定した入力の位置で、このカーブだけを評価する。

        現在の時刻は変えない。
        つながった先で合成された結果ではなく、このカーブの補間・外挿の値を返す。
        出力が時間のカーブは、Maya 2022/2023のAPIの違いを補正してから、timeUnitの単位にそろえる。

        Args:
            input (float): 評価する入力の位置。入力が時間(T)のカーブではtimeUnitの単位(既定はフレーム)、
                単位なし(U)のカーブでは単位の無い値。float()で変換し、有限な値か確かめる。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度(A)のカーブでの戻り値の単位。``"deg"`` は度、``"rad"`` はラジアン。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 入力が時間のカーブでのinputの単位と、出力が時間(TT・UT)のカーブでの戻り値の単位。
                ``"frame"`` は現在のUIの時間単位のフレーム、``"sec"`` は秒。既定は ``"frame"``。

        Returns:
            float: 出力の種類に応じた値。度(unit)・cm・フレーム(timeUnit)、または単位の無い値。

        Raises:
            TypeError: float()で変換できない型の場合、またはunit・timeUnitが文字列・None以外の場合。
            ValueError: 有限でない値、float()で変換できない値、またはunit・timeUnitに対応していない単位名の場合。
            RuntimeError: キーの無いカーブの場合、またはMayaの評価が失敗した場合。キーの無いカーブは、入力を変換する前に例外にする。
        """
        angle_unit = self._output_angle_unit(unit)
        input_unit, output_unit = self._input_time_unit(timeUnit), self._output_time_unit(timeUnit)
        fn = self._curve_fn()
        if not fn.numKeys:
            raise RuntimeError("空のカーブは評価できません")
        result = fn.evaluate(self._api_input(_to_seconds(self._finite(input), input_unit)))
        if self.getType().endswith("T") and om2.MGlobal.apiVersion() < 20240000:
            # Maya 2022/2023のPython APIは生tick数をUI単位のMTimeとして返す。
            # APIのtick周波数で秒へ戻し、正常な2024以降の返却は補正しない。
            return _from_seconds(result.value / om2.MTime.ticksPerSecond(), output_unit)
        return _from_seconds(_from_radians(self._api_number(result), angle_unit), output_unit)

    def findClosestIndex(self, input, *, timeUnit="frame"):
        """指定した入力に最も近いキーの番号を返す(``MFnAnimCurve.findClosest``)。

        Args:
            input (float): 入力の位置。入力が時間(T)のカーブではtimeUnitの単位(既定はフレーム)、単位なし(U)のカーブでは単位の無い値。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 入力が時間のカーブでのinputの単位。``"frame"`` / ``"sec"``。既定は ``"frame"``。

        Returns:
            int: 0から始まるキーの番号。同じ距離のキーが2つある場合は、Mayaの判定に従う。

        Raises:
            TypeError: inputが数値へ変換できない型(文字列を含む)の場合、またはtimeUnitが文字列・None以外の場合。
            ValueError: inputが有限でない場合、またはtimeUnitに対応していない単位名の場合。
            RuntimeError: ノードが無効(削除済み)の場合、またはキーの無いカーブの場合。
        """
        self._require_number_input(input)
        input_unit = self._input_time_unit(timeUnit)
        fn = self._curve_fn()
        if not fn.numKeys:
            raise RuntimeError("空のカーブではキーを検索できません")
        return int(fn.findClosest(self._api_input(_to_seconds(self._finite(input), input_unit))))

    def addKey(self, input, value=None, *, inTangentType=None, outTangentType=None, unit="deg", timeUnit="frame", fast=False, check=False):
        """キーを追加する。

        同じ入力の位置にキーがあれば、その値と、指定した接線の型を書き換える。
        ``value`` を省く(None)と、カーブの形を変えずにキーを挿入する(``setKeyframe -insert``)。
        値と接線は、Mayaがその位置のカーブから決める。そのため、挿入の前と後で評価した値は変わらない。
        同じ入力の位置にすでにキーがあれば、何もしない。Undoが有効なら1回で戻せる。
        挿入では、接線の型・fast・checkは指定できず、unitは使わない。挿入したキーの番号は :meth:`findClosestIndex` で取得できる。

        :meth:`Node.setKey <mlib.nodes.node.Node.setKey>` (このカーブのノード自身のアトリビュートへキーを打つ)とは別の操作。
        キーの削除・移動・接線・ブレイクダウンは、:meth:`getKeyframes` が返すKeyframe・Keyframesで行う。

        接線の型を省略したときは、``cmds.setKeyframe`` と同じ扱いになる。すでにあるキーは接線の型を保ち、
        新しいキーはMayaの設定(Preferences > AnimationのDefault tangent、``keyTangent -q -g``)に従う。

        通常は、値をUIの単位へ換算してsetKeyframeを呼ぶ。fastの場合は次のように書き込む。

        - すでにあるキーは、値 → 入力側の接線の型 → 出力側の接線の型の順に書き換える。
        - 新しいキーは、両側の接線の型を指定して追加する。接線の型を省いた側はMayaの設定の既定の型を使うが、
          fastで使えない型(fixed・入力側のstep/stepnext)はautoにする。出力が時間のカーブでは、追加した後で値を設定する。
        - 途中で失敗しても、それまでの変更は自動では戻さない。

        Args:
            input (float): 入力の位置。入力が時間(T)のカーブではtimeUnitの単位(既定はフレーム)、単位なし(U)のカーブでは単位の無い値。
            value (float | None): キーの値。出力の種類に応じて度(unit)・cm・フレーム(timeUnit)、または単位の無い値。
                inputと同じく、有限な数値へ変換する。Noneなら、形を変えない挿入。既定はNone。
            inTangentType (str | None): Mayaの入力側の接線の型。Noneなら上に書いた既定の型。fastではstepをautoに置き換える。
            outTangentType (str | None): Mayaの出力側の接線の型。Noneなら上に書いた既定の型。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度(A)のカーブでのvalueの単位。``"deg"`` は度、``"rad"`` はラジアン。既定は ``"deg"``。
                ``"degree"`` などの別名も使える。ほかのカーブでは使わない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 入力が時間のカーブでのinputの単位と、出力が時間(TT・UT)のカーブでのvalueの単位。
                ``"frame"`` は現在のUIの時間単位のフレーム、``"sec"`` は秒。既定は ``"frame"``。``"seconds"`` などの別名も使える。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。fixedの接線の角度やウェイトを指定するときは、:meth:`getKeyframes` が返すKeyframeのsetTangentを使う。

        Raises:
            TypeError: fast・checkがbool以外の場合、unit・timeUnitが文字列・None以外の場合、数値へ変換できない型の場合、
                またはvalue=None(挿入)で接線の型・fast・checkを指定した場合。
            ValueError: 有限でない値や正しくない数値の場合、unit・timeUnitに対応していない場合、
                またはfastでfixed・global・知らない接線の型を指定した場合。
            RuntimeError: ノードが無効(削除済み)の場合。fastでも通常と同じ文言で、編集する前に例外にする。
                check=Trueで、キーを格納するアトリビュートがロック・入力の接続などで書き込めない場合。
                value=None(挿入)で、キーの無いカーブの場合、またはMayaが挿入を拒否した場合。
            NotImplementedError: fastで入力側の接線にstepnextを指定した場合。編集する前に例外にする。
        """
        _require_bool(fast, "fast")
        _require_bool(check, "check")
        if value is None:
            if inTangentType is not None or outTangentType is not None or fast or check:
                raise TypeError("valueを省いた挿入では、接線の型・fast・checkは指定できません")
            self._require_number_input(input)
            input_unit = self._input_time_unit(timeUnit)
            position = _to_seconds(self._finite(input), input_unit)
            if not self.getKeyCount():
                raise RuntimeError("空のカーブへはキーを挿入できません。valueを指定します")
            with undoChunk("mlibAnimCurveInsertKey"):
                flags = {"time" if self.isTimeInput() else "float": self._unit_value(position)}
                cmds.setKeyframe(self._full_name(), insert=True, **flags)
            return
        with _edit_context("mlibAnimCurveSetKey", fast):
            angle_unit = self._output_angle_unit(unit)
            input_unit, output_unit = self._input_time_unit(timeUnit), self._output_time_unit(timeUnit)
            input = _to_seconds(self._finite(input), input_unit)
            value = _to_seconds(_to_radians(self._finite(value), angle_unit), output_unit)
            if fast:
                fn = self._curve_fn()
                tangent_in = None if inTangentType is None else self._tangent_type(inTangentType, incoming=True, key=True)
                tangent_out = None if outTangentType is None else self._tangent_type(outTangentType, key=True)
                at = self._api_input(input)
                if check:
                    self._require_curve_writable()
                index = fn.find(at)
                if index is not None:
                    self._set_api_value(fn, index, value)
                    if tangent_in is not None:
                        fn.setInTangentType(index, tangent_in)
                    if tangent_out is not None:
                        fn.setOutTangentType(index, tangent_out)
                else:
                    default_in, default_out = _default_tangents()
                    tangent_in = default_in if tangent_in is None else tangent_in
                    tangent_out = default_out if tangent_out is None else tangent_out
                    if self.getType().endswith("T"):
                        # 旧Python APIの時間出力addKeyはMTimeの値を生tick扱いする。
                        # 0でキーを確保してtime型Plugへ秒を設定し、版差を避ける。
                        index = fn.addKey(at, om2.MTime(0, om2.MTime.kSeconds), tangent_in, tangent_out)
                        self._set_api_value(fn, index, value)
                    else:
                        fn.addKey(at, value, tangent_in, tangent_out)
                return
            if check:
                self._require_curve_writable()
            position = self._unit_value(input)
            value = self._unit_value(value, output=True)
            flags = {"time" if self.isTimeInput() else "float": position}
            if inTangentType is not None:
                flags["inTangentType"] = inTangentType
            if outTangentType is not None:
                flags["outTangentType"] = outTangentType
            cmds.setKeyframe(self._full_name(), value=value, **flags)

    def addKeys(self, keys, *, unit="deg", timeUnit="frame", replaceExisting=False, weightedTangents=None, check=False):
        """キーの値と接線情報をまとめて追加する。

        各辞書はinput・valueと、任意のinTangentType・outTangentType・inAngle・outAngle・
        inWeight・outWeight・lock・weightLockを持つ。接線の単位はKeyframe.getTangentと同じ。
        既存キーは残すが、auto等の隣接接線はMayaが再計算する。weightedTangentsはカーブ全体に影響する。
        ウェイト付きでないカーブ(weightedTangentsで変えた後の状態)では、inWeight・outWeight・weightLockを使わない(Mayaと同じく無視する)。
        keysが空でも、weightedTangentsを指定すればカーブ全体の状態だけを変える。
        全入力を検査してから書き、通常Undoの1回にまとめる。途中のMayaの失敗は自動で巻き戻さない。
        fast引数は持たない(接線ロックを含む編集をcmdsで行うため)。

        Args:
            keys (Iterable[dict[str, Any]]): 追加するキー。入力・値の単位はaddKeyと同じ。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): キーの角度値と接線角度の単位。deg(既定)またはrad。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 時間入力・時間出力の単位。frame(既定)またはsec。
            replaceExisting (bool): Trueなら同じ入力の既存キーを更新する。Falseなら同じ入力のキーがあるとValueErrorにする。既定はFalse。
            weightedTangents (bool | None): カーブ全体のウェイト付き接線。Noneは変更しない。既定はNone。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、カーブへ書き込めるか。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 辞書・数値・boolの型が不正な場合。
            ValueError: 必須項目が無い、未知の項目、入力が重複、既存キーと衝突、接線型・値・単位が不正な場合。
            RuntimeError: カーブが無効か、Mayaが更新を拒否した場合。
        """
        _require_bool(replaceExisting, "replaceExisting")
        _require_bool(check, "check")
        if weightedTangents is not None:
            _require_bool(weightedTangents, "weightedTangents")
        _angle_unit(unit)
        _time_unit(timeUnit)
        input_unit = self._input_time_unit(timeUnit)
        fn = self._curve_fn()
        allowed = {"input", "value", "inTangentType", "outTangentType", "inAngle", "outAngle", "inWeight", "outWeight", "lock", "weightLock"}
        entries = []
        positions = set()
        for record in keys:
            if not isinstance(record, dict):
                raise TypeError("keysの要素はdictで指定してください")
            if not {"input", "value"} <= set(record) or set(record) - allowed:
                raise ValueError("各キーにinput・valueと対応する接線の項目を指定してください")
            values = dict(record)
            for key in ("input", "value", "inAngle", "outAngle", "inWeight", "outWeight"):
                if key in values:
                    values[key] = self._finite(values[key])
            if any(values.get(key, 0) < 0 for key in ("inWeight", "outWeight")):
                raise ValueError("接線のウェイトは0以上で指定してください")
            for key in ("lock", "weightLock"):
                if key in values:
                    _require_bool(values[key], key)
            for key in ("inTangentType", "outTangentType"):
                if key in values:
                    self._tangent_type(values[key])
                    values[key] = values[key].lower()
            position = _to_seconds(values["input"], input_unit)
            at = self._api_input(position)
            # 時間入力はMayaのtick単位へ丸めた同じ時刻も重複として拒否する。
            identity = round(at.asUnits(om2.MTime.kSeconds) * om2.MTime.ticksPerSecond()) if self.isTimeInput() else position
            if identity in positions:
                raise ValueError(f"keysの入力が重複しています: {values['input']}")
            positions.add(identity)
            if not replaceExisting and fn.find(at) is not None:
                raise ValueError(f"同じ入力のキーがすでに存在します: {values['input']}")
            entries.append(values)
        if not entries and weightedTangents is None:
            return
        if check:
            self._require_curve_writable()
        with undoChunk("mlibAnimCurveAddKeys"):
            if weightedTangents is not None:
                cmds.keyTangent(self._full_name(), edit=True, weightedTangents=weightedTangents)
            if not entries:
                return
            # ウェイト付きでないカーブへweightLockを渡すとMayaが拒否するため、キーを足す前に状態を読む。
            weighted = self._curve_fn().isWeighted
            for values in entries:
                self.addKey(values["input"], values["value"], unit=unit, timeUnit=timeUnit)
            for entry in entries:
                values = entry if weighted else {key: value for key, value in entry.items() if key not in ("inWeight", "outWeight", "weightLock")}
                index = self.findClosestIndex(values["input"], timeUnit=timeUnit)
                old = self._get_tangent(index)
                tangents = {key: value for key, value in values.items() if key not in ("input", "value", "lock", "weightLock")}
                unlock = {"lock": False, "weightLock": False} if weighted else {"lock": False}
                if tangents:
                    self._set_tangent(index, **unlock)
                    self._set_tangent(index, unit=unit, **tangents)
                if tangents or "lock" in values or "weightLock" in values:
                    locks = {"lock": values.get("lock", old["lock"])}
                    if weighted:
                        locks["weightLock"] = values.get("weightLock", old["weightLock"])
                    self._set_tangent(index, **locks)
            cmds.dgdirty(self._full_name())

    def replaceKeys(self, keys, *, unit="deg", timeUnit="frame"):
        """カーブを残したまま、すべてのキーを指定したキーへ置き換える。

        1回のUndoで戻せる。fast引数は持たない。``keys`` には同じ型のカーブ(AnimCurve)か、キーの並びを渡す。

        カーブを渡すと、そのカーブのキーを、接線の型・角度・ウェイト・ロック・ブレイクダウンとカーブ全体の
        ウェイト付き接線まで含めて写す(``cmds.copyKey`` → ``cmds.pasteKey(option="replaceCompletely")`` と同じ結果。
        キーのクリップボードは使わず、変えない)。前後の無限(infinity)は写さない。このときunit・timeUnitは使わない。

        キーの並びの各要素は、次のどちらかの形で指定する。

        - ``(入力, 値)``
        - ``(入力, 値, 入力側の接線の型, 出力側の接線の型)``

        接線の型を省略した場合と、Noneや空文字列(:meth:`Keyframe.getTangent <mlib.common.keyframe.Keyframe.getTangent>` が登録されていない型に返す値)の場合は、
        Mayaの設定(Default tangent)に従う。同じ入力が重なった場合は、後の要素で上書きする。
        空の並びを渡すと、すべてのキーを消して、空のカーブを残す。
        すべての要素を確かめてから、カーブを書き換える。

        Args:
            keys (AnimCurve | Iterable[Sequence]): 写すキーを持つ同じ型のカーブ、または新しいキーの並び。
                並びの入力と値の単位は :meth:`addKey` と同じ。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度(A)のカーブでの値の単位。``"deg"`` / ``"rad"``。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 入力が時間(T)のカーブでの入力の単位と、出力が時間のカーブでの値の単位。``"frame"`` / ``"sec"``。既定は ``"frame"``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 要素が2つか4つの並びでない場合、数値へ変換できない型の場合、カーブの型が違う場合、
                またはunit・timeUnitが文字列・None以外の場合。
            ValueError: 有限でない値の場合、知らない接線の型かfixedの場合(角度・ウェイトは :meth:`Keyframe.setTangent <mlib.common.keyframe.Keyframe.setTangent>` で書く)、
                unit・timeUnitに対応していない単位名の場合、または自分自身のカーブを渡した場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        _angle_unit(unit)
        _time_unit(timeUnit)
        if isinstance(keys, AnimCurve):
            self._replace_keys_from_curve(keys)
            return
        entries = []
        for key in keys:
            if not isinstance(key, (list, tuple)) or len(key) not in (2, 4):
                raise TypeError("各キーは(input, value)か(input, value, inTangentType, outTangentType)で指定してください")
            # _get_tangentが未登録の型に返す空文字列は、省略(Mayaの設定)と同じに扱う。
            tangents = tuple(name or None for name in key[2:]) if len(key) == 4 else (None, None)
            for name in tangents:
                if name is not None:
                    # cmds.setKeyframeもfixedを受け付けない(角度・ウェイトは_set_tangentで書く)。
                    self._tangent_type(name, key=True)
            entries.append((self._finite(key[0]), self._finite(key[1]), *tangents))
        with undoChunk("mlibAnimCurveReplaceKeys"):
            self._require_valid("キーの設定")
            count = self.getKeyCount()
            if count:
                with self._kept_curve():
                    cmds.cutKey(self._full_name(), index=(0, count - 1), clear=True, animation="objects")
            for input, value, tangent_in, tangent_out in entries:
                self.addKey(input, value, inTangentType=tangent_in, outTangentType=tangent_out, unit=unit, timeUnit=timeUnit)
            # カーブ名へ直接キーを打つと、Mayaは出力先を再評価しないことがあるため、出力を更新し直させる。
            cmds.dgdirty(self._full_name())

    def getInfinity(self):
        """カーブの前後の外挿の方法を、名前で取得する。

        Returns:
            dict: キーが ``"pre"``・``"post"``、値が外挿の方法の名前の辞書。
        """
        names = {0: "constant", 1: "linear", 3: "cycle", 4: "cycleRelative", 5: "oscillate"}
        return {key: names[self.getPlug(f"{key}Infinity").get()] for key in ("pre", "post")}

    def setInfinity(self, *, pre=None, post=None, fast=False, check=False):
        """指定した側だけ、外挿の方法を変える。

        省略した側はそのまま。

        Args:
            pre (str | None): 最初のキーより前の外挿。constant・linear・cycle・cycleRelative・oscillateのどれか。
                Noneなら変えない。既定はNone。
            post (str | None): 最後のキーより後の外挿。preと同じ選択肢。Noneなら変えない。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: fast・checkがbool以外の場合。
            ValueError: 指定した外挿の方法が正しくない場合。両側とも、変える前に確かめる。
            RuntimeError: ノードが無効な場合、または書き込み先がロック・接続などで書き込めない場合。
        """
        _require_bool(check, "check")
        with _edit_context("mlibAnimCurveSetInfinity", fast):
            allowed = {"constant": 0, "linear": 1, "cycle": 3, "cycleRelative": 4, "oscillate": 5}
            values = {key: value for key, value in (("pre", pre), ("post", post)) if value is not None}
            if any(not isinstance(value, str) or value not in allowed for value in values.values()):
                raise ValueError("対応していないインフィニティタイプです")
            targets = [(self.getPlug(f"{key}Infinity"), allowed[value]) for key, value in values.items()]
            if check:
                # 片側を書いた後にもう片側のロック・接続で失敗しないよう先に確認する。
                for plug, _value in targets:
                    plug._require_writable()
            for plug, value in targets:
                plug.set(value, fast=fast)

    def scaleKey(self, inputScale=1, *, valueScale=1, inputPivot=0, valuePivot=0, index=None, time=None, unit="deg", timeUnit="frame"):
        """キーを、基準の値を中心に拡大・縮小する。

        indexとtimeを両方省略したときは、すべてのキーが対象になる。接線の扱いはMayaのscaleKeyに従う。
        fast引数は持たない(範囲を1回で処理するcmds.scaleKeyの方が、キーごとにOpenMayaで書くより速い)。

        Args:
            inputScale (float): 横軸の倍率(単位なし)。0はキーが重なるのでValueErrorになる。既定は1。
            valueScale (float): 縦軸の倍率(単位なし)。既定は1。
            inputPivot (float): 横軸の基準の値。入力が時間(T)のカーブではtimeUnitの単位(既定はフレーム)、単位なし(U)のカーブでは単位の無い値。
            valuePivot (float): 縦軸の基準の値。出力が角度(A)のカーブではunitの単位(既定は度)、出力が時間のカーブではtimeUnitの単位。
            index (int | Sequence[int] | None): 0から始まるキーの番号、またはその並び。既定はNone。
            time (float | Sequence[float] | None): 拡大・縮小するキーの入力の時刻、または両端を含む範囲。
                indexとは同時に指定できない。既定はNone。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度のカーブでのvaluePivotの単位。``"deg"`` / ``"rad"``。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 入力が時間のカーブでのtime・inputPivotの単位と、出力が時間のカーブでのvaluePivotの単位。
                ``"frame"`` / ``"sec"``。既定は ``"frame"``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: indexとtimeを両方指定した場合、unit・timeUnitが文字列・None以外の場合、または数値へ変換できない型の場合。
            ValueError: inputScaleが0の場合、有限でない値の場合、timeの範囲の開始が終了より大きい場合、
                またはunit・timeUnitに対応していない単位名の場合。
            IndexError: indexが範囲外の場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        if index is not None and time is not None:
            raise TypeError("indexとtimeは同時に指定できません")
        with undoChunk("mlibAnimCurveScaleKey"):
            angle_unit = self._output_angle_unit(unit)
            input_unit, output_unit = self._input_time_unit(timeUnit), self._output_time_unit(timeUnit)
            x, y, px, py = map(self._finite, (inputScale, valueScale, inputPivot, valuePivot))
            px = _to_seconds(px, input_unit)
            py = _to_seconds(_to_radians(py, angle_unit), output_unit)
            if not x:
                raise ValueError("入力のスケールに0は指定できません")
            px, py = self._unit_value(px), self._unit_value(py, output=True)
            ranges = self._key_ranges(index, time, timeUnit)
            if ranges:
                prefix = "time" if self.isTimeInput() else "float"
                # キーの移動と同じく、キーが1つだけのカーブも拡縮するようキーを番号で指定する。
                cmds.scaleKey(self._full_name(), animation="objects", index=ranges, valueScale=y, valuePivot=py, **{f"{prefix}Scale": x, f"{prefix}Pivot": px})

    def eulerFilter(self):
        """回転のカーブへEulerフィルターをかけ、360度の飛びを取り除く。

        ``cmds.filterCurve(filter="euler")`` をこのカーブ1本に実行する。
        X・Y・Zの3本をまとめて整えるときは、:meth:`Transform.eulerFilter <mlib.nodes.Transform.eulerFilter>` を使う。
        fast引数は持たない。Undoが有効なら1回で戻せる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 時間→角度のカーブ(animCurveTA)でない場合。
            RuntimeError: ノードが無効(削除済み)の場合、またはMayaがフィルターを拒否した場合。
        """
        self._require_valid("フィルター")
        if self.getType() != "animCurveTA":
            raise TypeError(f"eulerFilterにはanimCurveTA(回転)のカーブが必要です: {self.getType()}: {self.getName()}")
        with undoChunk("mlibAnimCurveEulerFilter"):
            cmds.filterCurve(self._full_name(), filter="euler")

    def reduceKeys(self, precision, *, precisionMode=0, time=None, preserveKeyTangent=(), unit="deg", timeUnit="frame"):
        """MayaのKey Reducerで、指定した許容値に従ってキーを削減する。

        出力先が接続された時間入力カーブ(TA・TL・TU)だけを扱う。
        時間出力(TT)と単位なし入力(U*)は対応しない。
        指定したカーブだけを編集し、兄弟のXYZカーブへのキー追加や、選択キーによる絞り込みは行わない。
        接線やカーブの形によってはキー数が減らず、全時刻の誤差上限も保証しない。
        fast引数は持たない(OpenMayaに同等のフィルターが無いため)。通常Undoは1回で戻せる。

        Args:
            precision (float): 0以上の許容値。絶対値では角度はunit、距離はcmで指定する。
                単位なしの出力は数値のまま。割合指定では百分率。
            precisionMode (int): 0は絶対値、1は百分率。既定は0。
            time (tuple[float, float] | None): 処理する開始・終了時刻。timeUnitに従う。Noneは全キー。既定はNone。
            preserveKeyTangent (str | Sequence[str]): 保持するキーの入/出接線型。
                fixed・linear・flat・smooth・step・clamped・plateau・stepnext・autoを指定できる。既定は指定なし。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 角度の許容値の単位。degまたはrad。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 処理範囲の時間単位。frameまたはsec。既定は ``"frame"``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 対応するカーブ型でない、または引数の型が違う場合。
            ValueError: 許容値・範囲・単位・接線型が不正な場合。
            RuntimeError: 出力先が無い、キーが編集できない、またはMayaが処理を拒否した場合。

        Note:
            Maya 2022〜2024では、角度のカーブ(TA)の形が変わる許容値で削減してUndoすると、カーブは戻るが、
            つながった先のアトリビュート(rotateXなど)が古い値のまま残ることがある(``cmds.filterCurve`` を直接呼んでも同じMayaの制限。
            2025〜2027では戻る)。時刻を変えるなどで評価し直すと正しい値になる。
        """
        if self.getType() not in ("animCurveTA", "animCurveTL", "animCurveTU"):
            raise TypeError("reduceKeysはanimCurveTA・animCurveTL・animCurveTUで実行してください")
        if isinstance(precision, bool):
            raise TypeError("precisionは数値で指定してください")
        precision = self._finite(precision)
        if precision < 0:
            raise ValueError("precisionは0以上で指定してください")
        if isinstance(precisionMode, bool) or not isinstance(precisionMode, int):
            raise TypeError("precisionModeはintで指定してください")
        if precisionMode not in (0, 1):
            raise ValueError("precisionModeは0か1で指定してください")
        angle_unit = self._output_angle_unit(unit)
        input_unit = self._input_time_unit(timeUnit)
        options = {}
        if time is not None:
            if not isinstance(time, (list, tuple)):
                raise TypeError("timeは開始と終了の組で指定してください")
            if len(time) != 2:
                raise ValueError("timeは開始と終了の2値で指定してください")
            start, end = (_to_seconds(self._finite(value), input_unit) for value in time)
            if start > end:
                raise ValueError("timeの開始は終了以下で指定してください")
            options.update(startTime=self._unit_value(start), endTime=self._unit_value(end))
        if isinstance(preserveKeyTangent, str):
            preserveKeyTangent = (preserveKeyTangent,)
        try:
            tangents = list(preserveKeyTangent)
        except TypeError:
            raise TypeError("preserveKeyTangentはstrかstrの並びで指定してください") from None
        supported = ("fixed", "linear", "flat", "smooth", "step", "clamped", "plateau", "stepnext", "auto")
        for tangent in tangents:
            if not isinstance(tangent, str):
                raise TypeError("preserveKeyTangentの要素はstrで指定してください")
            if tangent not in supported:
                raise ValueError(f"対応していない接線型です: {tangent}")
        if tangents:
            options["preserveKeyTangent"] = tangents
        if not self.getPlug("output").mplug().connectedTo(False, True):
            raise RuntimeError(f"reduceKeysには接続された出力先が必要です: {self._full_name()}")
        self._require_curve_writable()
        if precisionMode == 0:
            # keyReducerのprecisionはUI単位ではなく、カーブの内部単位(rad/cm)。
            precision = _to_radians(precision, angle_unit)
        cmds.filterCurve(self._full_name(), filter="keyReducer", precision=precision, precisionMode=precisionMode, keySync=False, selectedKeys=False, **options)

    def getDrivenPlugs(self):
        """このカーブが動かしているアトリビュートを返す。

        unitConversionなどの変換ノードは飛ばして、その先のアトリビュートを返す。

        Returns:
            Plugs: ``output`` の出力先。つながっていなければ空の集まり。

        Raises:
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        self._require_valid("アトリビュートの取得")
        return Plugs._from_plugs(list(self.getPlug("output").getConnections(output=True, skipConversionNodes=True)))

    def getKeyframes(self, indices=None, *, time=None, timeUnit="frame"):
        """キーを取得する。

        番号を1つ渡すとKeyframe、番号の並びか時刻を渡すとKeyframesを返す。
        キーの削除(``remove``)・移動(``move``)・接線(``getTangent``・``setTangent``)・
        ブレイクダウン(``isBreakdown``・``setBreakdown``)は、返したKeyframe・Keyframesで行う。

        Args:
            indices (int | Iterable[int] | None): 0から始まる、すでにあるキーの番号1つ、またはその並び。
                indicesとtimeを両方省くと、すべてのキー。既定はNone。
            time (float | Sequence[float] | None): 取るキーの入力の時刻、または両端を含む範囲 ``(start, end)``。
                入力が時間(T)のカーブではtimeUnitの単位、単位なし(U)のカーブでは単位の無い値。indicesとは同時に指定できない。既定はNone。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 入力が時間のカーブでのtimeの単位。``"frame"`` / ``"sec"``。既定は ``"frame"``。

        Returns:
            Keyframe | Keyframes: 番号1つなら、このカーブとキーの番号を覚えているオブジェクト。
                並び・時刻・Noneなら、このカーブのキーの集まり(番号の小さい順に並び、同じ番号は1つにまとめる)。
                時刻の範囲にキーが無ければ空の集まり。

        Raises:
            TypeError: indicesとtimeを両方指定した場合、timeが数値でも2つの数値の並びでもない場合、またはtimeUnitが文字列・None以外の場合。
            ValueError: timeが有限でない場合、範囲の開始が終了より大きい場合、またはtimeUnitに対応していない単位名の場合。
            IndexError: 番号がbool・int以外・負の値の場合、またはキーの数以上の場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        self._require_valid("アトリビュートの取得")
        # timeを省いたときも単位の名前を確かめる(timeを渡したときと同じ例外にする)。
        _time_unit(timeUnit)
        if time is not None:
            if indices is not None:
                raise TypeError("indicesとtimeは同時に指定できません")
            indices = [index for start, end in self._key_ranges(None, time, timeUnit) for index in range(start, end + 1)]
        elif indices is None:
            indices = range(self.getKeyCount())
        elif isinstance(indices, (str, bytes)) or not hasattr(type(indices), "__iter__"):
            # 番号1つ。int以外(bool・floatなど)は_indexがIndexErrorにする。
            self._index(indices)
            return Keyframe(self, indices)
        indices = list(indices)
        for index in indices:
            self._index(index)
        return Keyframes([Keyframe(self, index) for index in indices])

    def _remove_keys(self, *, index=None, time=None, timeUnit="frame", keepCurve=True, fast=False, check=False):
        """指定した番号のキー、または入力の範囲にあるキーを削除する。

        キーのクリップボードは変更しない。indexとtimeは、どちらか一方を指定する。
        既定(keepCurve=True)では、すべてのキーを削除してもカーブは残す
        (:meth:`Plug.removeKey <mlib.plugs.plug.Plug.removeKey>` と ``cmds.cutKey`` は、空になったカーブを削除する)。

        Args:
            index (int | Sequence[int] | None): 0から始まるキーの番号、またはその並び。
            time (float | Sequence[float] | None): 削除するキーの入力の時刻、または両端を含む範囲 ``(start, end)``。
                入力が時間(T)のカーブではtimeUnitの単位(既定はフレーム)、単位なし(U)のカーブでは単位の無い値。
                範囲の中にキーが無ければ、何もしない。
            timeUnit (str): 入力が時間のカーブでのtimeの単位。``"frame"`` / ``"sec"``。
            keepCurve (bool): Trueなら、すべてのキーを消してもカーブを残す。Falseなら、Mayaと同じく空のカーブを削除する。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、キーを格納するアトリビュートへ書き込めるか。

        Returns:
            None: 値を返さない。keepCurve=Falseでカーブを削除した場合、このオブジェクトは無効になる。

        Raises:
            TypeError: indexとtimeを両方指定した場合かどちらも指定しない場合、timeが数値でも2つの数値の並びでもない場合、
                またはkeepCurve・fastがbool以外の場合。
            ValueError: timeが有限でない場合、範囲の開始が終了より大きい場合、またはtimeUnitに対応していない単位名の場合。
            IndexError: indexが範囲外の場合。
            RuntimeError: check=Trueで、キーを格納するアトリビュートがロック・入力の接続などで書き込めない場合。
        """
        if (index is None) == (time is None):
            raise TypeError("indexかtimeのどちらか1つだけを指定してください")
        _require_bool(keepCurve, "keepCurve")
        with _edit_context("mlibAnimCurveRemoveKey", fast):
            ranges = self._key_ranges(index, time, timeUnit)
            if not ranges:
                return
            emptied = sum(end - start + 1 for start, end in ranges) == self.getKeyCount()
            if fast:
                if check:
                    self._require_curve_writable()
                fn = self._curve_fn()
                removed = 0
                for start, end in ranges:
                    for _ in range(end - start + 1):
                        # cutKeyと同じく前から1つずつ消し、消すたびに前後のキーの接線を計算し直す(消した後のキーは前へ詰まる)。
                        fn.remove(start - removed)
                        self._retangent_fast(fn, start - removed)
                    removed += end - start + 1
                if emptied and not keepCurve:
                    # 同じ呼出しの中でMDGModifierを直接使って消すと、後のkeyTangent等でMayaが異常終了するため、
                    # mlib.delete(fast=True)と同じ削除の処理に任せる。
                    del fn
                    delete_nodes([self], fast=True)
                return
            if check:
                self._require_curve_writable()
            if keepCurve and emptied:
                with self._kept_curve():
                    cmds.cutKey(self._full_name(), index=ranges, clear=True, animation="objects")
            else:
                cmds.cutKey(self._full_name(), index=ranges, clear=True, animation="objects")

    @staticmethod
    def _retangent_fast(fn, removed):
        """OpenMayaでキーを1つ消した後、その前後に残ったキーの接線を、cutKeyと同じく計算し直す。

        ``MFnAnimCurve.remove`` は残ったキーの接線(auto・spline等)を計算し直さないため、接線の型を一度別の型にしてから戻す。
        固定(fixed)の接線は変えない。キーが1つだけ残るとき、cutKeyはclampedの接線を計算し直さないので、それも変えない。
        cutKeyと同じ結果にするため、キーを前から1つ消すたびに呼ぶ。Maya 2023以前のcutKeyは、先頭のキーを消したとき
        新しく先頭になったキーの接線を計算し直さないので、それに合わせる。

        Args:
            fn (oma2.MFnAnimCurve): キーを消したカーブ。
            removed (int): 消したキーの番号(消した後は、その次のキーがこの番号になる)。

        Returns:
            None: 値を返さない。
        """
        indices = (removed - 1, removed) if removed or om2.MGlobal.apiVersion() >= 20240000 else ()
        count = fn.numKeys
        skipped = {oma2.MFnAnimCurve.kTangentFixed}
        if count == 1:
            skipped.add(oma2.MFnAnimCurve.kTangentClamped)
        for index in indices:
            if not 0 <= index < count:
                continue
            for get, put in ((fn.inTangentType, fn.setInTangentType), (fn.outTangentType, fn.setOutTangentType)):
                tangent = get(index)
                if tangent in skipped:
                    continue
                put(index, oma2.MFnAnimCurve.kTangentFlat if tangent == oma2.MFnAnimCurve.kTangentLinear else oma2.MFnAnimCurve.kTangentLinear)
                put(index, tangent)

    def _get_tangent(self, index, *, unit="deg"):
        """指定したキーの接線の情報を取得する。

        入力側・出力側の接線の型、角度、ウェイトと、ロックの状態を返す。

        - 角度は、MAngleからunitの単位(既定は度)へ変換する。
        - 接線のウェイトは、getTangentAngleWeight()の戻り値をそのまま使い、距離の単位などへは変換しない。
          ``keyTangent`` での取得と同じく、入力が時間(T)のカーブのウェイトは、現在のUIの時間単位によって変わる。
          時間の単位の引数(timeUnit)は持たない。
        - lockとweightLockはキーごとの状態、weightedTangentsはカーブ全体の状態。

        Args:
            index (int): 0から始まる、すでにあるキーの番号。
            unit (str): inAngle・outAngleの単位。``"deg"`` は度、``"rad"`` はラジアン。既定は ``"deg"``。
                ``"degree"`` などの別名も使える。

        Returns:
            dict: 次のキーを持つ新しい辞書。inTangentType・outTangentType、inAngle・outAngle、inWeight・outWeight、
                lock、weightLock、weightedTangents。型名はMayaのコマンドでの表記で、
                名前の登録の無いAPIの接線の型は空文字列になる。辞書を書き換えても、カーブには反映しない。

        Raises:
            TypeError: unitが文字列・None以外の場合。
            ValueError: unitに対応していない単位名の場合。
            IndexError: 番号がbool・int以外・負の値の場合、またはキーの数以上の場合。
        """
        angle_unit = _angle_unit(unit)
        self._index(index)
        fn = self._curve_fn()
        incoming = fn.getTangentAngleWeight(index, True)
        outgoing = fn.getTangentAngleWeight(index, False)
        return {
            "inTangentType": self._tangent_name(fn.inTangentType(index)),
            "outTangentType": self._tangent_name(fn.outTangentType(index)),
            "inAngle": _from_radians(incoming[0].asRadians(), angle_unit),
            "outAngle": _from_radians(outgoing[0].asRadians(), angle_unit),
            "inWeight": incoming[1],
            "outWeight": outgoing[1],
            "lock": fn.tangentsLocked(index),
            "weightLock": fn.weightsLocked(index),
            "weightedTangents": fn.isWeighted,
        }

    def _set_tangent(self, index, *, unit="deg", fast=False, check=False, **kwargs):
        """指定したキーの接線を変える。接線のロックの扱いはMayaの規則に従う。

        weightedTangentsを指定した場合は、カーブ全体をウェイト付きの接線にするかどうかだけを変える。
        同時に指定したキーごとのフラグは使わない。fastでも、同時に指定した値の確認は省かない。

        通常は、角度をUIの単位へ換算してkeyTangentへ渡す。fastでは、lock → weightLock → 入力側 → 出力側の順に書き込む。
        途中で失敗しても、それまでの変更は自動では戻さない。

        Args:
            index (int): 0から始まる、すでにあるキーの番号。
            unit (str): inAngle・outAngleの単位。``"deg"`` は度、``"rad"`` はラジアン。既定は ``"deg"``。
                ``"degree"`` などの別名も使える。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、キーを格納するアトリビュートへ書き込めるか。
            **kwargs: _get_tangent()の辞書と同じ9種類のフラグ(長い名前)。角度はunitの単位、接線のウェイトはAPIの値で指定する。
                fastの場合は次のように扱う。

                - 角度とウェイトはfloat()で変換して有限か確かめ、負のウェイトは例外にする。
                - 型名は大文字・小文字を区別せず、spline表記を使う。入力側のstepはautoに置き換える。
                - ロックは自動では外さない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: unitが文字列・None以外の場合。
            ValueError: フラグが空か知らない名前の場合、unitに対応していない場合、
                またはfastで正しくない値やglobal・知らない接線の型を指定した場合。
            IndexError: キーの番号が正しくない場合。
            RuntimeError: check=Trueで、キーを格納するアトリビュートがロック・入力の接続などで書き込めない場合。
            NotImplementedError: fastで入力側の接線にstepnextを指定した場合。
                ロック・ウェイトを含め、何かを書き換える前に例外にする。
        """
        with _edit_context("mlibAnimCurveSetTangent", fast):
            allowed = {"inTangentType", "outTangentType", "inAngle", "outAngle", "inWeight", "outWeight", "lock", "weightLock", "weightedTangents"}
            if not kwargs or set(kwargs) - allowed:
                raise ValueError("対応しているタンジェントのフラグを指定してください")
            angle_unit = _angle_unit(unit)
            self._index(index)
            if fast:
                values = dict(kwargs)
                for flag in ("inTangentType", "outTangentType"):
                    if flag in values:
                        values[flag] = self._tangent_type(values[flag], incoming=flag == "inTangentType")
                for flag in ("inAngle", "outAngle", "inWeight", "outWeight"):
                    if flag in values:
                        values[flag] = self._finite(values[flag])
                if any(values.get(flag, 0) < 0 for flag in ("inWeight", "outWeight")):
                    raise ValueError("タンジェントのウェイトは0以上で指定してください")
                if check:
                    self._require_curve_writable()
                fn = self._curve_fn()
                if "weightedTangents" in values:
                    # keyTangentはこの全体モード指定がある場合、同時のキー別旗を適用しない。
                    fn.setIsWeighted(bool(values["weightedTangents"]))
                    return
                if "lock" in values:
                    fn.setTangentsLocked(index, bool(values["lock"]))
                if "weightLock" in values:
                    fn.setWeightsLocked(index, bool(values["weightLock"]))
                for side, incoming, setter in (("in", True, fn.setInTangentType), ("out", False, fn.setOutTangentType)):
                    if f"{side}TangentType" in values:
                        setter(index, values[f"{side}TangentType"])
                    if f"{side}Angle" in values or f"{side}Weight" in values:
                        angle, weight = fn.getTangentAngleWeight(index, incoming)
                        if f"{side}Angle" in values:
                            angle = om2.MAngle(_to_radians(values[f"{side}Angle"], angle_unit), om2.MAngle.kRadians)
                        fn.setTangent(index, angle, values.get(f"{side}Weight", weight), incoming)
                return
            if check:
                self._require_curve_writable()
            kwargs = dict(kwargs)
            for flag in ("inAngle", "outAngle"):
                if flag in kwargs:
                    kwargs[flag] = convertAngle(kwargs[flag], fromUnit=angle_unit, toUnit=None)
            cmds.keyTangent(self._full_name(), edit=True, index=self._index(index), animation="objects", **kwargs)

    def _is_breakdown(self, index):
        """指定したキーがブレイクダウンキーか判定する(``keyframe -q -breakdown``)。

        Args:
            index (int): 0から始まる、すでにあるキーの番号。

        Returns:
            bool: ブレイクダウンキーならTrue。

        Raises:
            IndexError: 番号がbool・int以外・負の値の場合、またはキーの数以上の場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        self._index(index)
        return bool(self._curve_fn().isBreakdown(index))

    def _set_breakdown(self, index, state=True):
        """指定したキーをブレイクダウンキーにする、または通常のキーへ戻す(``keyframe -e -breakdown``)。

        ブレイクダウンキーは、前後のキーとの時間の比率を保って動く。キーの値と入力は変えない。
        fast引数は持たない(キーごとに1回書き換えるだけなので、OpenMayaで書いても速くならない)。
        Undoが有効なら1回で戻せる。

        Args:
            index (int | Sequence[int]): 0から始まるキーの番号、またはその並び。
            state (bool): Trueならブレイクダウンキー、Falseなら通常のキーにする。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: stateがbool以外、またはindexがNoneの場合。
            IndexError: indexが範囲外の場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        _require_bool(state, "state")
        if index is None:
            raise TypeError("indexはキーの番号か、キーの番号の並びで指定してください")
        self._require_valid("キーの設定")
        ranges = self._key_ranges(index, None, "frame")
        with undoChunk("mlibAnimCurveSetBreakdown"):
            if ranges:
                cmds.keyframe(self._full_name(), edit=True, animation="objects", index=ranges, breakdown=state)

    def _move_keys(self, *, index=None, time=None, timeOffset=0, valueOffset=0, unit="deg", timeUnit="frame"):
        """キーの入力(時刻)と値をずらす。indexとtimeを両方省略したときは、すべてのキーを動かす。

        Mayaの ``keyframe -edit -relative`` と同じく、入力をずらしたキーは、動かさない隣のキーを越えない
        (越える分は、隣のキーの直前で止まる)。fast引数は持たない(範囲を1回で処理するcmds.keyframeの方が、
        キーごとにOpenMayaで書くより速い)。

        Args:
            index (int | Sequence[int] | None): 0から始まるキーの番号、またはその並び。
            time (float | Sequence[float] | None): 動かすキーの入力の時刻、または両端を含む範囲 ``(start, end)``。
                入力が時間(T)のカーブではtimeUnitの単位、単位なし(U)のカーブでは単位の無い値。indexとは同時に指定できない。
            timeOffset (float): 入力をずらす量。入力が時間のカーブではtimeUnitの単位(既定はフレーム)、単位なしのカーブでは単位の無い値。
            valueOffset (float): 値をずらす量。角度はunitの単位(既定は度)、距離はcm、時間はtimeUnitの単位。
            unit (str): 出力が角度(A)のカーブでのvalueOffsetの単位。``"deg"`` / ``"rad"``。
            timeUnit (str): 入力が時間のカーブでのtime・timeOffsetの単位と、出力が時間のカーブでのvalueOffsetの単位。
                ``"frame"`` / ``"sec"``。

        Returns:
            None: 値を返さない。動かすキーが無ければ何も変えない。

        Raises:
            TypeError: indexとtimeを両方指定した場合、unit・timeUnitが文字列・None以外の場合、または数値へ変換できない型の場合。
            ValueError: 有限でない値の場合、範囲の開始が終了より大きい場合、またはunit・timeUnitに対応していない単位名の場合。
            IndexError: indexが範囲外の場合。
        """
        if index is not None and time is not None:
            raise TypeError("indexとtimeは同時に指定できません")
        with undoChunk("mlibAnimCurveMoveKey"):
            angle_unit = self._output_angle_unit(unit)
            input_unit, output_unit = self._input_time_unit(timeUnit), self._output_time_unit(timeUnit)
            timeOffset = _to_seconds(self._finite(timeOffset), input_unit)
            valueOffset = _to_seconds(_to_radians(self._finite(valueOffset), angle_unit), output_unit)
            x = self._unit_value(timeOffset)
            y = self._unit_value(valueOffset, output=True)
            ranges = self._key_ranges(index, time, timeUnit)
            if ranges:
                flag = "timeChange" if self.isTimeInput() else "floatChange"
                # 範囲を省くと、キーが1つだけのカーブをMayaが動かさないため、キーを番号で指定する。
                cmds.keyframe(self._full_name(), edit=True, relative=True, animation="objects", index=ranges, valueChange=y, **{flag: x})

    def _set_key_values(self, indices, value, *, unit="deg", timeUnit="frame", fast=False, check=False):
        """指定番号のキーの値を、接線型を保ったまま変える(:class:`~mlib.common.keyframe.Keyframe` の入口)。

        Args:
            indices (int | Sequence[int]): 0始まりのキー番号。
            value (float): 新しい値。単位は :meth:`addKey` と同じ。
            unit (str): 角度出力(A型)の値の単位。
            timeUnit (str): 時間出力の値の単位。
            fast (bool): TrueならUndoなしのOpenMaya更新。
            check (bool): Trueなら、書き込む前に、キーを格納するアトリビュートへ書き込めるかを確かめる(fastでも通常でも)。

        Returns:
            AnimCurve: 自身。

        Raises:
            RuntimeError: check=Trueで、キーを格納するアトリビュートがロック・入力の接続などで書き込めない場合。
        """
        with _edit_context("mlibAnimCurveSetKeyValue", fast):
            angle_unit = self._output_angle_unit(unit)
            output_unit = self._output_time_unit(timeUnit)
            value = _to_seconds(_to_radians(self._finite(value), angle_unit), output_unit)
            ranges = self._key_ranges(indices, None, timeUnit)
            if not ranges:
                return self
            if check:
                self._require_curve_writable()
            if fast:
                fn = self._curve_fn()
                for start, end in ranges:
                    for key in range(start, end + 1):
                        self._set_api_value(fn, key, value)
                return self
            cmds.keyframe(self._full_name(), edit=True, absolute=True, animation="objects", index=ranges, valueChange=self._unit_value(value, output=True))
            return self

    def _replace_keys_from_curve(self, source):
        """別のカーブのキーを、接線・ブレイクダウンまで含めて写す(:meth:`replaceKeys` の実体)。

        Args:
            source (AnimCurve): 写すキーを持つカーブ。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: カーブの型が違う場合。
            ValueError: 自分自身を渡した場合。
            RuntimeError: どちらかのカーブが無効な場合。
        """
        source._require_valid("キーの取得")
        self._require_valid("キーの設定")
        if source.getType() != self.getType():
            raise TypeError(f"replaceKeysには同じ型のカーブを指定してください: {source.getType()}: {source.getName()}")
        if source.sameNode(self):
            raise ValueError(f"replaceKeysに自分自身のカーブは指定できません: {self.getName()}")
        inputs = source.getKeyInputs(timeUnit="sec")
        values = source.getKeyValues(unit="rad", timeUnit="sec")
        weighted = source.isWeighted()
        # ウェイト付きでないカーブのウェイトは固定の値なので写さない(角度だけで接線が決まる)。
        tangent_keys = ("inAngle", "outAngle", "inWeight", "outWeight", "lock", "weightLock") if weighted else ("inAngle", "outAngle", "lock")
        records = []
        for index, (position, value) in enumerate(zip(inputs, values)):
            tangent = source._get_tangent(index, unit="rad")
            record = {"input": position, "value": value}
            record.update({key: tangent[key] for key in tangent_keys})
            # 名前の登録の無いAPIの接線の型(空文字列)は、写せないのでMayaの既定に任せる。
            record.update({key: tangent[key] for key in ("inTangentType", "outTangentType") if tangent[key]})
            records.append(record)
        breakdowns = [index for index in range(len(records)) if source._is_breakdown(index)]
        with undoChunk("mlibAnimCurveReplaceKeys"):
            count = self.getKeyCount()
            if count:
                with self._kept_curve():
                    cmds.cutKey(self._full_name(), index=(0, count - 1), clear=True, animation="objects")
            if records:
                # ウェイト付き接線はキーのあるカーブでしか切り替えられない(setAttrも拒否される)ため、
                # 先に入力と値だけのキーを打ってから、ウェイト付き接線と接線を書く。
                self.addKeys([{"input": record["input"], "value": record["value"]} for record in records], unit="rad", timeUnit="sec")
                cmds.keyTangent(self._full_name(), edit=True, weightedTangents=weighted)
                for index, record in enumerate(records):
                    # 角度・ウェイトを書くと接線の型がfixedになるため、角度・ウェイトの後で型を戻し、最後にロックを戻す。
                    shape = {key: record[key] for key in ("inAngle", "outAngle", "inWeight", "outWeight") if key in record}
                    types = {key: record[key] for key in ("inTangentType", "outTangentType") if record.get(key, "fixed") != "fixed"}
                    # ウェイトのロックはウェイト付きのカーブでしか変えられない。
                    unlocked = {"lock": False, "weightLock": False} if weighted else {"lock": False}
                    locked = {"lock": record["lock"], "weightLock": record["weightLock"]} if weighted else {"lock": record["lock"]}
                    self._set_tangent(index, **unlocked)
                    self._set_tangent(index, unit="rad", **shape)
                    if types:
                        self._set_tangent(index, **types)
                    self._set_tangent(index, **locked)
                cmds.dgdirty(self._full_name())
            if breakdowns:
                self._set_breakdown(breakdowns)

    @contextmanager
    def _kept_curve(self):
        """全キーの削除でMayaがカーブを消さないよう、その間だけノードをロックする。

        ``cmds.cutKey`` は空になったカーブ(つながっていないものも)を削除するが、ロックしたノードは
        削除しない。ロックの変更もUndoへ記録され、呼び出し側のチャンクにまとまる。
        """
        name = self._full_name()
        locked = cmds.lockNode(name, query=True, lock=True)[0]
        if not locked:
            cmds.lockNode(name, lock=True)
        try:
            yield
        finally:
            if not locked:
                cmds.lockNode(name, lock=False)

    def _set_api_value(self, fn, index, value):
        """キー値を直接更新し、時間出力の秒をMTimeで保持する。

        Args:
            fn (oma2.MFnAnimCurve): 更新対象カーブ。
            index (int): キー番号。
            value (float): 内部単位の値。

        Returns:
            None: 値を返さない。
        """
        if self.getType().endswith("T"):
            # MFnAnimCurve.setValueは時間出力をdoubleで正しく更新できない。
            # Maya標準のtime型keyValueへ書き、既存の接線・ロックを保持する。
            self.getPlug("ktv")[index][1].set(value, timeUnit="sec", fast=True)
        else:
            fn.setValue(index, value)

    def _output_angle_unit(self, unit):
        """角度の単位名を検証し、出力が角度(A型)のカーブだけ換算する単位を返す。

        Args:
            unit (str): 角度の単位名。

        Returns:
            str: A型のカーブでは ``"deg"`` / ``"rad"``、それ以外は換算しない ``"rad"``。

        Raises:
            TypeError: unitが文字列・None以外の場合。
            ValueError: unitが未対応の単位名の場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        angle_unit = _angle_unit(unit)
        # 削除済みのカーブでは、他のメソッドと同じ文言のRuntimeErrorにする。
        self._require_valid("アトリビュートの取得")
        return angle_unit if self.getType().endswith("A") else "rad"

    def _input_time_unit(self, time_unit):
        """時間の単位名を検証し、入力が時間(T型)のカーブだけ換算する単位を返す。

        Args:
            time_unit (str): 時間の単位名。

        Returns:
            str: T型入力のカーブでは ``"frame"`` / ``"sec"``、U型入力では換算しない ``"sec"``。

        Raises:
            TypeError: time_unitが文字列・None以外の場合。
            ValueError: time_unitが未対応の単位名の場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        time_unit = _time_unit(time_unit)
        return time_unit if self.isTimeInput() else "sec"

    def _output_time_unit(self, time_unit):
        """時間の単位名を検証し、出力が時間(TT・UT型)のカーブだけ換算する単位を返す。

        Args:
            time_unit (str): 時間の単位名。

        Returns:
            str: 時間出力のカーブでは ``"frame"`` / ``"sec"``、それ以外は換算しない ``"sec"``。

        Raises:
            TypeError: time_unitが文字列・None以外の場合。
            ValueError: time_unitが未対応の単位名の場合。
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        time_unit = _time_unit(time_unit)
        self._require_valid("アトリビュートの取得")
        return time_unit if self.getType().endswith("T") else "sec"

    def _curve_fn(self):
        """保持ノードのAPI 2.0カーブ関数セットを返す。

        削除済みのMObjectへ関数セットを作るとMayaが異常終了するため、先に有効性を検査する。

        Returns:
            oma2.MFnAnimCurve: 有効なカーブの関数セット。

        Raises:
            RuntimeError: ノードが無効(削除済み)の場合。
        """
        self._require_valid("アトリビュートの取得")
        return oma2.MFnAnimCurve(self.mnode())

    def _api_input(self, value):
        """内部単位の入力をAPIが要求する時間値または数値へ変換する。"""
        return om2.MTime(value, om2.MTime.kSeconds) if self.isTimeInput() else value

    @staticmethod
    def _api_number(value):
        """時間値を秒、その他を数値として返す。"""
        return value.asUnits(om2.MTime.kSeconds) if isinstance(value, om2.MTime) else float(value)

    @staticmethod
    def _tangent_type(name, *, incoming=False, key=False):
        """Mayaの接線名を変換し、直接更新できない組合せを更新前に拒否する。

        Args:
            name (str): Maya標準の接線型名。
            incoming (bool): 入力接線として解釈するか。
            key (bool): addKeyでキーを作成・更新するか。

        Returns:
            int: ``oma2.MFnAnimCurve`` の接線の型の定数。incomingなら、stepはautoの定数になる。

        Raises:
            ValueError: nameが文字列でない場合か知らない接線の型の場合、またはkeyでfixedを指定した場合。
            NotImplementedError: incomingでstepnextを指定した場合。
        """
        if not isinstance(name, str) or name.lower() not in _TANGENT_TYPES:
            raise ValueError(f"対応していないタンジェントタイプです: {name}")
        name = name.lower()
        if key and name == "fixed":
            raise ValueError("addKeyではfixedのタンジェントを使えません。Keyframe.setTangentを使います")
        if incoming and name == "stepnext":
            raise NotImplementedError("fastのaddKeyは入力側のstepnextのタンジェントに対応していません")
        if incoming and name == "step":
            name = "auto"
        return _TANGENT_TYPES[name]

    @staticmethod
    def _tangent_name(value):
        """API接線型をMayaのコマンド表記へ変換する。"""
        # 未登録のCustom/Shared番号はMayaのkeyTangent照会も空文字を返す。
        return _TANGENT_NAMES.get(value, "")

    def _require_curve_writable(self):
        """直接編集前に、キーを格納するアトリビュート(keyTimeValue)のロック・入力接続を検査する。

        全キーの要素を調べるとキー数に比例して遅くなる(キーを打つたびに全要素を調べる)ため、
        マルチアトリビュート自体だけを調べる。要素ごとのロックはcmds.setKeyframeでもエラーにならない。

        Raises:
            RuntimeError: ノードが無効、またはkeyTimeValueがロック・入力接続されている場合。
        """
        self._require_valid("アトリビュートの取得")
        require_writable(self._dependency_fn().findPlug("keyTimeValue", False))

    def _unit_value(self, value, output=False, to_ui=True):
        """カーブの入出力アトリビュート定義に従い、コマンド境界で単位を変換する。

        Args:
            value (float): 変換する値。
            output (bool): Trueならoutput、Falseならinputの定義を使う。
            to_ui (bool): Trueなら内部単位からUI単位、FalseならUI単位から内部単位へ変換する。

        Returns:
            float: 単位型に応じた値。無次元のアトリビュートでは値をそのまま使う。
        """
        name = "output" if output else "input"
        if self.isValid():
            # getPlug(name).mplug()と同じfindPlugの結果を、Plugラッパーを作らずに使う。
            # 解決できない場合と無効なノードは、従来どおりgetPlugの結果・例外に委ねる。
            try:
                mplug = self._dependency_fn().findPlug(name, False)
            except RuntimeError:
                mplug = None
            if mplug is not None:
                return _convert_units(mplug, value, to_ui)
        return _convert_units(self.getPlug(name).mplug(), value, to_ui)

    @staticmethod
    def _finite(value):
        """キーや接線の入力をfloatへ変換し、非有限値を拒否する。

        float()に従うため、変換可能な数値文字列やboolもここでは受理する。
        キー番号などの厳密なint検証とは別の責務とする。

        Args:
            value (object): float()へ渡す値。

        Returns:
            float: 有限な値。

        Raises:
            TypeError: float()が受理しない型の場合。
            ValueError: 変換できない文字列など、またはNaN/正負の無限大の場合。
        """
        value = float(value)
        if not math.isfinite(value):
            raise ValueError("有限な値を指定してください")
        return value

    @staticmethod
    def _require_number_input(value):
        """入力の位置に文字列が渡されていないか確かめる。

        :meth:`_finite` はfloat()に従って数値の文字列も受け付けるため、文字列を数値の型の誤りとして先に拒否する。

        Args:
            value (object): 入力の位置として渡された値。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 文字列(str・bytes)の場合。
        """
        if isinstance(value, (str, bytes)):
            raise TypeError(f"inputは数値で指定してください: {type(value).__name__}")

    def _time_span(self, time, time_unit):
        """入力の時刻・範囲を、その中にあるキーの番号の範囲へ変換する。

        Args:
            time (float | Sequence[float]): 時刻、または両端を含む範囲。
            time_unit (str): T型入力のtimeの単位。

        Returns:
            tuple[int, int] | None: 最初と最後のキー番号。範囲内にキーが無ければNone。

        Raises:
            TypeError: timeが数値・2つの数値の並び以外の場合。
            ValueError: 有限でない、開始が終了より大きい、またはtime_unitが未対応の単位名の場合。
        """
        unit = self._input_time_unit(time_unit)
        values = tuple(time) if isinstance(time, (list, tuple)) else (time, time)
        if len(values) != 2:
            raise TypeError("timeは数値か(start, end)の組で指定してください")
        start, end = (_to_seconds(self._finite(value), unit) for value in values)
        if start > end:
            raise ValueError(f"timeの範囲のstartはend以下にしてください: {values}")
        # 浮動小数の誤差でちょうど端のキーを落とさないよう、わずかに広げて比べる。
        tolerance = 1e-9 * max(1.0, abs(start), abs(end))
        inside = [key for key, value in enumerate(self.getKeyInputs(timeUnit="sec")) if start - tolerance <= value <= end + tolerance]
        return (inside[0], inside[-1]) if inside else None

    def _key_ranges(self, index, time, time_unit):
        """index・timeの指定を、``cmds.keyframe`` の ``index`` フラグに渡す番号の範囲の並びへ変換する。

        Args:
            index (int | Iterable[int] | None): キー番号、またはその並び。
            time (float | Sequence[float] | None): 入力の時刻、または両端を含む範囲。
            time_unit (str): T型入力のtimeの単位。

        Returns:
            list[tuple[int, int]]: 昇順で重ならない ``(最初, 最後)`` の並び。両方Noneは全キー、該当なしは空。
                範囲が2つ以上になるときは、番号1つずつの範囲の並び(Mayaのコマンドが幅のある範囲を混ぜた並びを受け付けないため)。

        Raises:
            IndexError: 範囲外の番号を含む場合。
        """
        if time is not None:
            span = self._time_span(time, time_unit)
            return [span] if span is not None else []
        if index is None:
            count = self.getKeyCount()
            return [(0, count - 1)] if count else []
        numbers = list(index) if isinstance(index, (list, tuple, range)) else [index]
        for number in numbers:
            self._index(number)
        ranges = []
        for number in sorted(set(numbers)):
            if ranges and ranges[-1][1] + 1 == number:
                ranges[-1] = (ranges[-1][0], number)
            else:
                ranges.append((number, number))
        if len(ranges) > 1 and any(start != end for start, end in ranges):
            # Mayaのコマンドは、幅のある範囲を含む2つ以上の範囲の並びを「Invalid argument for flag '-index'」で拒否するため、
            # 番号1つずつの範囲に分ける。
            ranges = [(number, number) for start, end in ranges for number in range(start, end + 1)]
        return ranges

    def _index(self, index):
        """0始まりの既存キー番号を検証し、cmdsの単一キー範囲へ変換する。

        Args:
            index (int): boolを除くint。負値による末尾参照は受け付けない。

        Returns:
            tuple[int, int]: 同じ番号を両端に持つ範囲。

        Raises:
            IndexError: 非int、bool、負値、または現在のキー数以上の場合。
        """
        if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < self.getKeyCount():
            raise IndexError("キーの番号が範囲外です")
        return (index, index)
