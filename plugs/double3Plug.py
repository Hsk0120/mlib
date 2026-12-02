"""double3のアトリビュートを、意味に合った3成分の値(移動・回転など)として読み書きする。"""

import math

import maya.api.OpenMaya as om2

from ..core.attributeType import _convert_angles, _convert_units, _plain_angle_unit, _plain_time_unit
from ..core.fastWrite import set_plug
from ..decorator import _require_bool
from ..maths import EulerRotate, Scale, Shear, Translate, Vector
from .compoundPlug import CompoundPlug

#: アトリビュートの名前から、get()が返す値の型を決める対応表。ここに無い名前はVector。
_VALUE_TYPES = {"translate": Translate, "t": Translate, "rotate": EulerRotate, "r": EulerRotate, "scale": Scale, "s": Scale, "shear": Shear, "sh": Shear}


class Double3Plug(CompoundPlug):
    """3成分のアトリビュートを扱うPlug。チャンネルの値を読み書きし、マトリクスでの変換はしない。

    Examples:
        >>> import mlib
        >>> translate = mlib.getNode("pCube1").getPlug("translate")
        >>> translate.set((0.0, 1.0, 0.0))
        >>> translate.get()
        >>> mlib.getNode("pCube1").getPlug("rotate").get(unit="rad")
    """

    _value_type_cache = None  #: _value_type()が初回にアトリビュートの名前から決める、値の型。

    def get(self, *, unit=None, timeUnit=None, uiUnits=False, time=None):
        """3成分のチャンネルの値を取得する。

        このアトリビュートの値だけを返し、jointOrientなどほかのアトリビュートとは合成しない。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 角度の子の数値の単位。None(既定)は度(rotateはEulerRotateで返す)。
                rotateでunitを指定すると、EulerRotateではなく、指定した単位の数値のtupleを返す。
                ``"deg"`` / ``"rad"`` と、``"degree"`` などの別名を受け付ける。uiUnits=Trueとは同時に指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): Plug共通の時間の単位の指定。3成分の子は時間を持たないので、正しい指定か確かめるだけ。既定はNone。
            uiUnits (bool): Trueなら、現在のUIの単位の数値のtupleを返す。既定はFalseで、数学の値の型で返す。
            time (float | om2.MTime | None): 評価する時刻。数値はUI時間単位のフレーム。Noneは現在の評価コンテキスト。
                現在フレームは動かさない。timeUnitは返す値の換算用で、評価時刻には適用しない。
                シミュレーションの順次再生と同じ結果は保証しない。既定はNone。

        Returns:
            Vector | Translate | EulerRotate | Scale | Shear | tuple[float, float, float]:
                アトリビュートごとに次の型で返す。

                - translateはTranslate。距離はcm。
                - rotateはEulerRotate。回転順序はノードのrotateOrder、中身はrad。
                - scaleはScale、shearはShear。
                - それ以外はVector。jointOrient・rotateAxisなどの角度の子は度(unit="rad"ならrad)。

                どれも、ほかとは独立した値になる。

                uiUnits=Trueの場合と、rotateでunitを指定した場合は、数値のtupleを返す。

        Raises:
            TypeError: uiUnitsがboolでない場合、unit・timeUnitが文字列でもNoneでもない場合、
                またはtimeが数値(boolを除く)でもom2.MTimeでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、uiUnits=Trueと同時に指定した場合、
                またはtimeが有限でない場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合。
            NotImplementedError: 指定時刻の取得に対応しない型(cmdsで読むgeneric・messageなど)の場合。

        """
        if time is not None:
            return self._get_at_time(time, unit, timeUnit, uiUnits)
        _require_bool(uiUnits, "uiUnits")
        angle_unit = _plain_angle_unit(unit, uiUnits)
        _plain_time_unit(timeUnit, uiUnits)
        self._require_valid()
        if uiUnits:
            return tuple(self._child_at(i).get(uiUnits=True) for i in range(3))
        value_type = self._value_type()
        if value_type is EulerRotate:
            # UIの角度単位に依存せず、値型はラジアンで構築する。
            values = [self._mplug.child(index).asMAngle().asRadians() for index in range(3)]
            if unit is not None:
                return tuple(math.degrees(v) if angle_unit == "deg" else v for v in values)
            order = int(self.getNode().getPlug("ro").get())
            return EulerRotate(*values, order=order)
        # 子Plugラッパーを作らず、子のget()と同じ読取関数で3成分を読む。
        values = tuple(self._child_values()[:3])
        if "angle" not in self._unit_kinds():
            return value_type(*values)  # 角度の子が無ければ換算は要らない。
        return value_type(*_convert_angles(self._mplug, values, angle_unit, to_internal=False))

    def set(self, value, *, unit=None, timeUnit=None, uiUnits=False, fast=False, check=False, safe=False):
        """このアトリビュートの3成分だけを書き込む。

        マトリクスを通して姿勢を変えることはしない。3成分の値を確かめてから書き込む。書き込めるかどうかは、
        check=Trueなら書き込む前に確かめ、それ以外は通常の書き込みをMayaが拒否したときに確かめる。
        safeで子ごとに再試行したときは、成功した子の変更は残る。
        通常はUndoが有効なら記録し、fastでは記録しない。

        Args:
            value (Iterable[float] | EulerRotate | Quaternion): 3成分の値。
                rotateでは、OpenMayaの基底の型の回転も受け付け、ノードのrotateOrderへ揃える。
                数値の並びは、ノードのrotateOrderの回転として読む。角度の子の数値は、既定では度。
                EulerRotate・Quaternionは自分の単位(rad)を持つので、unitにかかわらず換算しない。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 角度の子(rotate・jointOrient・rotateAxisなど)の数値の単位。
                None(既定)は度、``"rad"`` はラジアン(``"degree"`` などの別名も使える)。角度以外の子では使わない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): Plug共通の時間の単位の指定。3成分の子は時間を持たないので、正しい指定か確かめるだけ。既定はNone。
            uiUnits (bool): Trueなら、UIの単位の数値の並びを指定する。数学の値の型やunitとは同時に指定できない。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、値が有限か(NaN・無限大でないか)と、書き込めるか(ロック・入力の接続・書き込めない定義が無いか)。
            safe (bool): Trueなら、失敗しても例外にしない。既定はFalse。書き込みの失敗を数えて返す(数える失敗の種類はRaisesを参照)。

        Returns:
            int | None: safe=Falseなら値を返さない。safe=Trueなら、成功は0、失敗は子の失敗数、
                値の変換に失敗した場合は1。CompoundPlug.setの再試行の決まりに従い、
                途中まで変えた値は自動では戻さない。

        Raises:
            TypeError: safe・fast・checkがboolでない場合、またはマルチアトリビュート全体に設定しようとした場合。
                safe=Trueでも例外にする。safe=Falseなら、値の型が不正な場合、uiUnitsがboolでない場合、
                unit・timeUnitが文字列でもNoneでもない場合にも送出する。
            ValueError: unit・timeUnitが対応していない場合、またはuiUnits=Trueと同時に指定した場合
                (safe=Trueでは1を返す)。safe=Falseなら、成分の数が違う場合や有限でない値の場合にも送出する。
            RuntimeError: safe=Falseで、アトリビュートが無効な場合、ロックや入力の接続がある場合、
                またはMayaでの編集に失敗した場合。
            NotImplementedError: fastで、対応していない型の場合。safe=Trueでも例外にする。
        """
        return self._set_template(value, safe, fast=fast, check=check, unit=unit, timeUnit=timeUnit, uiUnits=uiUnits)

    def _value_type(self):
        """このアトリビュートの値を表す数学の型を返す。有効なことは確かめ済みとする。

        アトリビュートの名前で決まる。静的アトリビュートは改名できないので、Plugごとに一度だけ調べる
        (動的アトリビュートは改名できるので、毎回調べる)。

        Returns:
            type: translateはTranslate、rotateはEulerRotate、scaleはScale、shearはShear。それ以外はVector。
        """
        value_type = self._value_type_cache
        if value_type is None:
            value_type = _VALUE_TYPES.get(om2.MFnAttribute(self._attribute).name, Vector)
            if self._static_attribute:
                self._value_type_cache = value_type
        return value_type

    def _set_value(self, value, *, uiUnits=False, fast=False, check=False):
        """3成分の値を確かめてから書き込む。

        書き込めるかどうかは、check=Trueなら書き込む前に、それ以外は通常の書き込みをMayaが拒否したときに確かめる。
        全体の流れは :meth:`Plug.set` が受け持つ。

        Args:
            value (Iterable[float] | EulerRotate | Quaternion): 3成分の値。角度の数値は
                :meth:`Plug._set_template` でradへ換算済み。
            uiUnits (bool): Trueなら、UIの単位の数値の並び。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、書き込む前に、書き込めるかを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 値の型が不正な場合。
            ValueError: 成分の数が違う場合、または有限でない値の場合。
            RuntimeError: アトリビュートが無効な場合、ロックや入力の接続がある場合、
                またはMayaでの編集に失敗した場合。
        """
        self._require_valid()
        _require_bool(uiUnits, "uiUnits")
        if uiUnits:
            value = self._ui_components(value)
        values = self._prepare_components(value)
        if check:
            # 確かめる指定のときは、どの子も書く前に、すべての子へ書き込めるかを確かめる。
            self._require_writable()
        if not fast:
            if self._set_at_once(values, check=check):
                # 通常の書き込みは親への1回のsetAttrで済ませる。Mayaが拒否したときだけ、下で理由を確かめる。
                return
            if not check:
                self._require_writable()
        if fast and super()._set_value.__func__ is CompoundPlug._set_value:
            # CompoundPlug._set_value(fast)と同じ子数の検査と直接更新。書き込めるかは、確かめる指定なら
            # 上で確かめ済みで、それ以外はMayaの拒否に任せる。set_plugでは型・範囲だけを検査する。
            if len(values) != self._mplug.numChildren():
                raise ValueError("コンパウンドアトリビュートの値の数が子の数と合っていません")
            set_plug(self._mplug, values, _skip_writable_check=True)
        elif fast:
            super()._set_value(values, fast=fast, check=check)
        else:
            # 親へまとめて書けなかった値は、子ごとに書いて従来の例外と更新順にする。
            self._set_child_values(values)

    def _set_children_safely(self, value, *, uiUnits=False, fast=False):
        """回転順序と単位を揃えてから、子ごとにsafeで設定を試す。

        uiUnits=Trueで数学の値の型を渡した場合のように、成分への変換そのものが失敗したときは、子を変更しない。

        Args:
            value (object): 最初の設定へ渡した値(角度の数値はradへ換算済み)。
            uiUnits (bool): Trueなら、UIの単位の数値を一度、内部単位へ変換する。
            fast (bool): 子のsetへ渡す、更新の方法。

        Returns:
            int: 子の失敗数。値の変換に失敗した場合は1。
        """
        if not self.isValid() or not self.mplug().isCompound:
            return 1
        try:
            _require_bool(uiUnits, "uiUnits")
            if uiUnits:
                value = self._ui_components(value)
            values = self._prepare_components(value)
        except NotImplementedError:
            raise
        except (RuntimeError, TypeError, ValueError):
            return 1
        return super()._set_children_safely(values, uiUnits=False, fast=fast)

    def _ui_components(self, value):
        """UIの単位の数値の並びを、内部単位へ変換する。

        数学の値の型は、もともと内部単位を持つので受け付けない。

        Args:
            value (Iterable[float]): UI単位の数値3成分。

        Returns:
            tuple: 内部単位の数値3成分。

        Raises:
            TypeError: OpenMayaの数学値をUI数値として指定した場合、または数値でない成分を含む場合。
        """
        if isinstance(value, (om2.MEulerRotation, om2.MQuaternion, om2.MVector)):
            raise TypeError("uiUnits=Trueには、数学の値型ではなく数値の成分を指定してください")
        return _convert_units(self._mplug, value, to_ui=False)

    def _prepare_components(self, value):
        """3成分の値を確かめる。rotateでは回転順序をノードに揃える。

        シーンへは書き込まない。角度の数値は、呼び出し元でradへ換算済みのものを受け取る。

        Args:
            value (Iterable[float] | om2.MEulerRotation | om2.MQuaternion): 値。

        Returns:
            tuple[float, float, float]: rotateなら、ノードのrotateOrderに合わせたラジアンの成分。
                それ以外は渡された3成分。

        Raises:
            TypeError: 値を数値の並びへ変換できない場合。
            ValueError: 成分の数が違う場合、または有限でない値の場合。
        """
        if self._value_type() is EulerRotate:
            order = int(self.getNode().getPlug("ro").get())
            if isinstance(value, (om2.MEulerRotation, om2.MQuaternion)):
                rotation = value.asEulerRotation() if isinstance(value, om2.MQuaternion) else om2.MEulerRotation(value)
                values = tuple(rotation.reorder(order))
            else:
                values = tuple(value)
            if len(values) != 3 or not all(math.isfinite(v) for v in values):
                raise ValueError("回転は3つの有限な成分で指定してください")
        else:
            values = tuple(value)
            if len(values) != 3 or not all(math.isfinite(v) for v in values):
                raise ValueError("3つの有限な成分を指定してください")
        return values
