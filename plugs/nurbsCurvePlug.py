"""nurbs curveのデータ(カーブの形)のアトリビュートを読み書きする。"""

import shlex

import maya.api.OpenMaya as om2

from ..core.attributeType import _plain_angle_unit, _plain_time_unit, _set_attr_commands, typed_data
from ..core.fastWrite import set_attr
from ..decorator import _require_bool
from ..maths import NurbsCurveData
from .plug import Plug


class NurbsCurvePlug(Plug):
    """nurbs curveのデータを持つアトリビュートを扱うPlug。

    nurbsCurveの ``cached``・``create``・``local``・``worldSpace``、curveInfoの ``inputCurve``、ikHandleの ``inCurve`` などが対象。
    :meth:`get` は :class:`~mlib.maths.nurbsCurveData.NurbsCurveData` を返し、``set`` へNurbsCurveDataを渡すと
    ``cmds.setAttr(type="nurbsCurve")`` の1回で書く(Undoできる)。アトリビュートの型は、Mayaと同じく ``"nurbsCurve"`` (``getType()``)。

    ``local``・``worldSpace`` は計算される出力なので読むだけ。カーブの形を変えるときは ``cached`` (ヒストリーが無いとき)か
    ``create`` (入力が接続されていないとき)へ書く。

    Examples:
        >>> import mlib
        >>> source = mlib.getNode("curveShape1")
        >>> target = mlib.createCurve([(0.0, 0.0, 0.0), (0.0, 1.0, 0.0)], degree=1)
        >>> data = source.getPlug("local").get()
        >>> target.getPlug("cached").set(data)
    """

    def get(self, *, unit=None, timeUnit=None, uiUnits=False, time=None):
        """アトリビュートのカーブの形を取得する。

        Mayaがファイルへ書く文字列から読むので、次数・形・ノット・CV・ウェイト・次元をそのまま返す。
        リファレンスのノードや計算される出力の値も読める(値を一時的なcurveInfoへ写して読む)。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): Plug共通の角度の単位の指定。正しい指定か確かめるだけで、値は換算しない。既定はNone。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): Plug共通の時間の単位の指定。正しい指定か確かめるだけ。既定はNone。
            uiUnits (bool): Plug共通の単位の指定。CVの位置の単位は変換しない(cmのまま)。既定はFalse。
            time (float | om2.MTime | None): 評価する時刻。数値はUI時間単位のフレーム。Noneは現在の評価コンテキスト。
                現在フレームは動かさない。timeUnitは返す値の換算用で、評価時刻には適用しない。
                シミュレーションの順次再生と同じ結果は保証しない。既定はNone。

        Returns:
            NurbsCurveData | None: カーブの形のコピー。値が入っていない(初期化されていない)ときはNone。

        Raises:
            TypeError: uiUnitsがboolでない場合、またはunit・timeUnitが文字列でもNoneでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合、または値を読み取れない場合。

        Examples:
            >>> import mlib
            >>> data = mlib.getPlug("curveShape1.local").get()
            >>> data.degree, data.form, len(data.cvs)
        """
        if time is not None:
            return self._get_at_time(time, unit, timeUnit, uiUnits)
        _require_bool(uiUnits, "uiUnits")
        _plain_angle_unit(unit, uiUnits)
        _plain_time_unit(timeUnit, uiUnits)
        self._require_valid()
        if typed_data(self._mplug).isNull():
            return None
        text = " ".join(line.strip() for line in _set_attr_commands(self._mplug))
        if '"nurbsCurve"' not in text:
            raise RuntimeError(f"nurbsCurveのデータを読み取れません: {self._full_name()}")
        # コンポーネントタグの名前とコンポーネントは引用符で囲まれているので、shlexで区切る。
        tokens = shlex.split(text.split('"nurbsCurve"', 1)[1].replace(";", " "))
        try:
            return NurbsCurveData._from_tokens(tokens)
        except ValueError:
            raise RuntimeError(f"nurbsCurveのデータを読み取れません: {self._full_name()}") from None

    def _set_value(self, value, *, uiUnits=False, fast=False, check=False):
        """アトリビュートへカーブの形を書き込む。

        全体の流れは :meth:`Plug.set` が受け持つ。``cmds.setAttr(type="nurbsCurve")`` の1回で書く
        (Undoのチャンクは開かない)。ロックの解除や入力の接続の切断はしない。

        Args:
            value (NurbsCurveData): カーブの形。
            uiUnits (bool): Plug共通のフラグとして受け付けるが、CVの位置の単位は換算しない(cmのまま)。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。NurbsCurveDataには使えない。
            check (bool): Trueなら、書き込む前に書き込めるかを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 値がNurbsCurveDataでない場合、uiUnitsがboolでない場合、または計算される出力
                (``local``・``worldSpace`` など書き込めないアトリビュート)の場合。
            ValueError: CVの数・ノットの数・ウェイトの数がそろっていない場合、またはノットが減っている場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが書き込みを拒否した場合。
            NotImplementedError: fast=Trueの場合。
        """
        if fast:
            raise NotImplementedError("nurbsCurveのデータの書き込みはfastに対応していません: cmds.setAttrで書きます")
        _require_bool(uiUnits, "uiUnits")
        if not isinstance(value, NurbsCurveData):
            raise TypeError(f"nurbsCurveのデータはNurbsCurveDataで指定してください: {type(value).__name__}")
        self._require_valid()
        if not om2.MFnAttribute(self._mplug.attribute()).writable:
            raise TypeError(f"計算される出力のアトリビュートなので設定できません: {self._full_name()}")
        value._validate(self._full_name())
        if check:
            self._require_writable()
        # 1回のsetAttrなので、Undoのチャンクは開かない。
        set_attr(self._full_name(), *value._set_attr_arguments(), type="nurbsCurve", fast=False)
