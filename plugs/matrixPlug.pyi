# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""マトリクスのアトリビュートの値を読み書きする。ノードの移動・回転などはTransformで扱う。"""

import maya.api.OpenMaya as om2
from ..core.attributeType import _plain_angle_unit, _plain_time_unit, typed_data
from ..core.fastWrite import set_attr, set_plug
from ..decorator import _require_bool
from ..maths import Matrix
from .plug import Plug
from typing import Any, Literal, Sequence



class MatrixPlug(Plug):
    """matrix型のアトリビュートを扱うPlug。そのアトリビュートの値だけを扱う。

    Examples:
        >>> import mlib
        >>> plug = mlib.getPlug("pCube1.offsetParentMatrix")
        >>> plug.set(mlib.Matrix())
        >>> plug.get()
    """
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ...) -> Matrix | None:
        """アトリビュートのマトリクスの値を取得する。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): Plug共通の角度の単位の指定。正しい指定か確かめるだけで、マトリクスの成分は換算しない。既定はNone。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): Plug共通の時間の単位の指定。正しい指定か確かめるだけ。既定はNone。
            uiUnits (bool): Plug共通の単位の指定。マトリクスの成分の単位は変換しない。既定はFalse。
            time (float | om2.MTime | None): 評価する時刻。数値はUI時間単位のフレーム。Noneは現在の評価コンテキスト。
                現在フレームは動かさない。timeUnitは返す値の換算用で、評価時刻には適用しない。
                シミュレーションの順次再生と同じ結果は保証しない。既定はNone。

        Returns:
            Matrix | None: アトリビュートのマトリクスのコピー。uiUnitsにかかわらず、内部単位のまま返す。
                値を一度も設定していない ``dataType="matrix"`` (型付きデータ)はNone。
                ``attributeType="matrix"`` は、未設定でも既定の単位マトリクスを返す。

        Raises:
            TypeError: uiUnitsがboolでない場合、またはunit・timeUnitが文字列でもNoneでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合、または値を読み取れない場合。
            NotImplementedError: 指定時刻の取得に対応しない型(cmdsで読むgeneric・messageなど)の場合。
        """
        ...
    def _set_value(self, value: Matrix | om2.MMatrix | om2.MTransformationMatrix | Sequence[Any], *, uiUnits: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """マトリクスのアトリビュートへ値を直接設定する。

        Transformの移動・回転・スケールは操作しない。全体の流れは :meth:`Plug.set` が受け持つ。

        - worldMatrixは計算で求まる出力なので、設定を拒否する。
        - ロックの解除や入力の接続の切断はしない。
        - safe=Trueで失敗したときは、成分ごとに再試行せず1を返す。

        Args:
            value (Matrix | om2.MMatrix | om2.MTransformationMatrix | sequence): マトリクスの値。Matrix(value)で変換する。
                MTransformationMatrix(``Transformation`` を含む)は ``asMatrix()`` のマトリクスにする(genericの型と同じ)。
            uiUnits (bool): Plug共通のフラグとして受け付けるが、マトリクスの成分は換算しない。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、書き込む前に、書き込めるかを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: worldMatrixに設定しようとした場合、またはuiUnitsや値の型が不正な場合。
            ValueError: 値をマトリクスへ変換できない場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが書き込みを拒否した場合。
        """
        ...
