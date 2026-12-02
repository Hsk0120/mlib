# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""transformとdagPoseの ``xformMatrix`` (xformのデータを持つマトリクスのアトリビュート)を読み書きする。"""

from .matrixPlug import MatrixPlug
from typing import Literal
from mlib.maths.matrix import Matrix
from mlib.maths.xformMatrix import XformMatrix
from typing import overload
import maya.api.OpenMaya as om2



class XformMatrixPlug(MatrixPlug):
    """transform(jointを含む派生)の ``xformMatrix`` と、dagPoseの ``xformMatrix`` の要素を扱うPlug。

    Mayaがこれらのアトリビュートに保存する値は、translate・rotate・ピボット・jointOrientなどを合成する前の
    xformのデータなので、:meth:`get` は既定では :class:`~mlib.maths.xformMatrix.XformMatrix` を返す。
    ``set`` へXformMatrixを渡すと、xformのデータのまま書く(:class:`~mlib.plugs.matrixPlug.MatrixPlug` と同じ)。
    アトリビュートの型は、Mayaと同じく ``"matrix"`` (``getType()``)。

    Examples:
        >>> import mlib
        >>> import maya.cmds as cmds
        >>> pose = cmds.dagPose("joint1", "joint2", save=True, name="examplePose")
        >>> plug = mlib.getPlug(f"{pose}.xformMatrix[1]")
        >>> value = plug.get()
        >>> value.jointOrient = (0.0, 0.0, 0.5)
        >>> plug.set(value)
        >>> mlib.getPlug("joint2.xformMatrix").get().segmentScaleCompensate
        True
    """
    @overload
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ..., xform: Literal[True] = ...) -> XformMatrix | None: ...
    @overload
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ..., xform: Literal[False]) -> Matrix | None: ...
    @overload
    def get(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] | None = ..., uiUnits: bool = ..., time: float | om2.MTime | None = ..., xform: bool = ...) -> XformMatrix | Matrix | None:
        """アトリビュートの値を、xformのデータとして取得する。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): Plug共通の角度の単位の指定。正しい指定か確かめるだけで、マトリクスの成分は換算しない。既定はNone。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"] | None): Plug共通の時間の単位の指定。正しい指定か確かめるだけ。既定はNone。
            uiUnits (bool): Plug共通の単位の指定。マトリクスの成分の単位は変換しない。既定はFalse。
            time (float | om2.MTime | None): 評価する時刻。数値はUI時間単位のフレーム。Noneは現在の評価コンテキスト。
                現在フレームは動かさない。timeUnitは返す値の換算用で、評価時刻には適用しない。
                シミュレーションの順次再生と同じ結果は保証しない。既定はNone。
            xform (bool): TrueならXformMatrixで返す。値がxformのデータなら37個の値をすべて入れ、
                ふつうのマトリクスならtranslate・rotate・scale・shearに分解する。Falseなら合成したMatrixで返す。既定はTrue。

        Returns:
            XformMatrix | Matrix | None: アトリビュートの値のコピー(xform=FalseならMatrix)。内部単位(cm・ラジアン)のまま返す。
                dagPoseの値が入っていない要素はNone。

        Raises:
            TypeError: uiUnits・xformがboolでない場合、またはunit・timeUnitが文字列でもNoneでもない場合。
            ValueError: unit・timeUnitが対応していない単位名の場合、またはuiUnits=Trueと同時に指定した場合。
            RuntimeError: ノードまたはアトリビュートが無効な場合、または値を読み取れない場合。

        Examples:
            >>> import mlib
            >>> value = mlib.getPlug("joint2.xformMatrix").get()
            >>> value.translate
        """
        ...
