# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""nurbs curveのデータ(カーブの形)のアトリビュートを読み書きする。"""

import shlex
import maya.api.OpenMaya as om2
from ..core.attributeType import _plain_angle_unit, _plain_time_unit, _set_attr_commands, typed_data
from ..core.fastWrite import set_attr
from ..decorator import _require_bool
from ..maths import NurbsCurveData
from .plug import Plug
from typing import Literal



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
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ...) -> NurbsCurveData | None:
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
        ...
    def _set_value(self, value: NurbsCurveData, *, uiUnits: bool = ..., fast: bool = ..., check: bool = ...) -> None:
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
        ...
