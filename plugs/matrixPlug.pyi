# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""マトリクスのアトリビュートの値を読み書きする。ノードの移動・回転などはTransformで扱う。"""

import math
import maya.api.OpenMaya as om2
from ..core.attributeType import _plain_angle_unit, _plain_time_unit, typed_data
from ..core.fastWrite import set_attr, set_plug
from ..decorator import _require_bool
from ..maths import Matrix, XformMatrix
from .plug import Plug
from typing import Any, Literal, Sequence
from typing import overload

_SOURCE_LIMIT: int

def _xform_tokens(mplug: om2.MPlug) -> list[str]:
    """xformのデータの37個の値を、``getSetAttrCmds`` の文字列から読む。

    OpenMayaにはjointOrient以降を読む方法が無いため、Mayaがファイルへ書く文字列を使う。
    入力の接続がある要素は ``getSetAttrCmds`` が何も返さないので、接続元をたどって読む。
    文字列の数値は内部単位(cm・ラジアン)で、Mayaの単位の設定に左右されない。

    Args:
        mplug (om2.MPlug): 値がxformのデータのマトリクスのアトリビュート。

    Returns:
        list[str]: ``"xform"`` の後に並ぶ37個の文字列(最後は ``"yes"`` か ``"no"``)。

    Raises:
        RuntimeError: xformのデータの文字列を読み取れない場合。
    """
    ...

def _set_attr_commands(plug: om2.MPlug, long_names: bool) -> list[str]:
    """Plugの値を、Mayaがファイルへ書くsetAttrの文字列で取得する。

    リファレンスのノードの値は ``getSetAttrCmds`` が何も返さない(値はリファレンスのファイルにある)ので、
    そのときは値を一時的なdagPoseのxformMatrixへ写して読む。一時的なノードはom2で作って消すので、
    シーンにもUndoにも残らない。

    Args:
        plug (om2.MPlug): 読むPlug。
        long_names (bool): Trueならアトリビュートをロング名で書く。

    Returns:
        list[str]: setAttrの文字列。入力の接続がある要素など、値を書かないときは空。
    """
    ...

def _xform_arguments(value: XformMatrix) -> list:
    """XformMatrixを、``cmds.setAttr`` の ``type="matrix"`` へ渡すxformのデータの引数にする。

    Args:
        value (XformMatrix): 書き込む値。

    Returns:
        list: ``"xform"`` と、成分ごとにまとめた値(scale・rotate・回転順序・translate・shear・ピボット4種・
            rotateAxis・jointOrient・親のスケールの逆数・segmentScaleCompensate)。
    """
    ...


class MatrixPlug(Plug):
    """matrix型のアトリビュートを扱うPlug。そのアトリビュートの値だけを扱う。

    ``addAttr(dataType="matrix")`` で足したアトリビュートは、xformのデータ(:class:`~mlib.maths.xformMatrix.XformMatrix`)
    も持てる。``get(xform=True)`` で読み、``set`` へXformMatrixを渡すとxformのデータのまま書く。
    transformとdagPoseの ``xformMatrix`` は :class:`~mlib.plugs.xformMatrixPlug.XformMatrixPlug` になる。

    Examples:
        >>> import mlib
        >>> plug = mlib.getPlug("pCube1.offsetParentMatrix")
        >>> plug.set(mlib.Matrix())
        >>> plug.get()
        >>> import maya.cmds as cmds
        >>> cmds.addAttr("group1", longName="savedXform", dataType="matrix")
        >>> saved = mlib.getPlug("group1.savedXform")
        >>> saved.set(mlib.XformMatrix(translate=(0.0, 2.0, 0.0), jointOrient=(0.0, 0.0, 0.5)))
        >>> saved.get(xform=True).jointOrient
    """
    @overload
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ..., xform: Literal[True]) -> XformMatrix | None: ...
    @overload
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ..., xform: Literal[False] = ...) -> Matrix | None: ...
    @overload
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ..., xform: bool = ...) -> Matrix | XformMatrix | None:
        """アトリビュートのマトリクスの値を取得する。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): Plug共通の角度の単位の指定。正しい指定か確かめるだけで、マトリクスの成分は換算しない。既定はNone。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): Plug共通の時間の単位の指定。正しい指定か確かめるだけ。既定はNone。
            uiUnits (bool): Plug共通の単位の指定。マトリクスの成分の単位は変換しない。既定はFalse。
            time (float | om2.MTime | None): 評価する時刻。数値はUI時間単位のフレーム。Noneは現在の評価コンテキスト。
                現在フレームは動かさない。timeUnitは返す値の換算用で、評価時刻には適用しない。
                シミュレーションの順次再生と同じ結果は保証しない。既定はNone。
            xform (bool): TrueならXformMatrixで返す。値がxformのデータなら37個の値をすべて入れ、
                ふつうのマトリクスならtranslate・rotate・scale・shearに分解する(ピボット・rotateAxis・jointOrientは0、
                inverseScaleは1、segmentScaleCompensateはTrue)。既定はFalse。

        Returns:
            Matrix | XformMatrix | None: アトリビュートのマトリクスのコピー(xform=TrueならXformMatrix)。
                uiUnitsにかかわらず、内部単位(cm・ラジアン)のまま返す。
                値を一度も設定していない ``dataType="matrix"`` (型付きデータ)はNone。
                ``attributeType="matrix"`` は、未設定でも既定の単位マトリクスを返す。

        Raises:
            TypeError: uiUnits・xformがboolでない場合、またはunit・timeUnitが文字列でもNoneでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合、または値を読み取れない場合。
            NotImplementedError: 指定時刻の取得に対応しない型(cmdsで読むgeneric・messageなど)の場合。

        Examples:
            >>> import mlib
            >>> plug = mlib.getPlug("pCube1.offsetParentMatrix")
            >>> value = plug.get(xform=True)
            >>> value.segmentScaleCompensate
            True
        """
        ...
    def _set_value(self, value: Matrix | om2.MMatrix | om2.MTransformationMatrix | XformMatrix | Sequence[Any], *, uiUnits: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """マトリクスのアトリビュートへ値を直接設定する。

        Transformの移動・回転・スケールは操作しない。全体の流れは :meth:`Plug.set` が受け持つ。

        - worldMatrixは計算で求まる出力なので、設定を拒否する。
        - ロックの解除や入力の接続の切断はしない。
        - safe=Trueで失敗したときは、成分ごとに再試行せず1を返す。
        - XformMatrixはxformのデータとして ``cmds.setAttr`` の1回で書く(Undoのチャンクは開かない)。
          xformのデータを持てない ``attributeType="matrix"`` のアトリビュートでは、Mayaが合成したふつうのマトリクスになる。

        Args:
            value (Matrix | om2.MMatrix | om2.MTransformationMatrix | XformMatrix | sequence): マトリクスの値。
                XformMatrix以外はMatrix(value)で変換する。MTransformationMatrix(``Transformation`` を含む)は
                ``asMatrix()`` のマトリクスにする(genericの型と同じ)。
            uiUnits (bool): Plug共通のフラグとして受け付けるが、マトリクスの成分は換算しない。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。XformMatrixには使えない。
            check (bool): Trueなら、書き込む前に、書き込めるかと、XformMatrixの値が有限かを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: worldMatrixに設定しようとした場合、またはuiUnitsや値の型が不正な場合。
            ValueError: 値をマトリクスへ変換できない場合、またはcheck=TrueでXformMatrixに有限でない値がある場合。
            RuntimeError: アトリビュートが無効な場合、またはMayaが書き込みを拒否した場合。
            NotImplementedError: fast=TrueでXformMatrixを渡した場合。
        """
        ...
