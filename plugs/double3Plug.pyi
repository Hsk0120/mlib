# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""double3のアトリビュートを、意味に合った3成分の値(移動・回転など)として読み書きする。"""

import math
import maya.api.OpenMaya as om2
from ..core.attributeType import _convert_angles, _convert_units, _plain_angle_unit, _plain_time_unit
from ..core.fastWrite import set_plug
from ..decorator import _require_bool
from ..maths import EulerRotate, Scale, Shear, Translate, Vector
from .compoundPlug import CompoundPlug
from typing import Iterable, Literal
from mlib.maths.quaternion import Quaternion

_VALUE_TYPES: dict


class Double3Plug(CompoundPlug):
    """3成分のアトリビュートを扱うPlug。チャンネルの値を読み書きし、マトリクスでの変換はしない。

    Examples:
        >>> import mlib
        >>> translate = mlib.getNode("pCube1").getPlug("translate")
        >>> translate.set((0.0, 1.0, 0.0))
        >>> translate.get()
        >>> mlib.getNode("pCube1").getPlug("rotate").get(unit="rad")
    """
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ...) -> Vector | Translate | EulerRotate | Scale | Shear | tuple[float, float, float]:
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
        ...
    def set(self, value: Iterable[float] | EulerRotate | Quaternion, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., fast: bool = ..., check: bool = ..., safe: bool = ...) -> int | None:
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
        ...
    def _value_type(self) -> type:
        """このアトリビュートの値を表す数学の型を返す。有効なことは確かめ済みとする。

        アトリビュートの名前で決まる。静的アトリビュートは改名できないので、Plugごとに一度だけ調べる
        (動的アトリビュートは改名できるので、毎回調べる)。

        Returns:
            type: translateはTranslate、rotateはEulerRotate、scaleはScale、shearはShear。それ以外はVector。
        """
        ...
    def _set_value(self, value: Iterable[float] | EulerRotate | Quaternion, *, uiUnits: bool = ..., fast: bool = ..., check: bool = ...) -> None:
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
        ...
    def _set_children_safely(self, value: object, *, uiUnits: bool = ..., fast: bool = ...) -> int:
        """回転順序と単位を揃えてから、子ごとにsafeで設定を試す。

        uiUnits=Trueで数学の値の型を渡した場合のように、成分への変換そのものが失敗したときは、子を変更しない。

        Args:
            value (object): 最初の設定へ渡した値(角度の数値はradへ換算済み)。
            uiUnits (bool): Trueなら、UIの単位の数値を一度、内部単位へ変換する。
            fast (bool): 子のsetへ渡す、更新の方法。

        Returns:
            int: 子の失敗数。値の変換に失敗した場合は1。
        """
        ...
    def _ui_components(self, value: Iterable[float]) -> tuple:
        """UIの単位の数値の並びを、内部単位へ変換する。

        数学の値の型は、もともと内部単位を持つので受け付けない。

        Args:
            value (Iterable[float]): UI単位の数値3成分。

        Returns:
            tuple: 内部単位の数値3成分。

        Raises:
            TypeError: OpenMayaの数学値をUI数値として指定した場合、または数値でない成分を含む場合。
        """
        ...
    def _prepare_components(self, value: Iterable[float] | om2.MEulerRotation | om2.MQuaternion) -> tuple[float, float, float]:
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
        ...
