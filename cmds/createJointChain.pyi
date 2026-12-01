# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""点を順につないだjointのチェーンを作り、jointのlistを返す。"""

import maya.api.OpenMaya as om2
import maya.cmds as cmds
from ..core.object import Object
from ..decorator import undoChunk
from ..maths.matrix import Matrix
from ..util import _finite_vector
from typing import Iterable, Literal, Sequence
from mlib.nodes.joint import Joints
from mlib.nodes.node import Node

_AXES: dict

def createJointChain(points: Iterable[Sequence[float]], *, aimAxis: Literal["x", "y", "z", "-x", "-y", "-z", "X", "Y", "Z", "-X", "-Y", "-Z"] = ..., upAxis: Literal["x", "y", "z", "-x", "-y", "-z", "X", "Y", "Z", "-X", "-Y", "-Z"] = ..., upVector: Sequence[float] = ..., names: Sequence[str] | None = ..., parent: Node | str | None = ...) -> Joints:
    """点を順につないだjointのチェーンを作る。

    1つ目のjointはparentの子に、2つ目からは1つ前のjointの子に作る。

    - 各jointのaimAxisを、次の点へ向ける。
    - upAxisは、upVectorをaimに垂直にした向きへ向ける。
    - 最後のjointは、1つ前のjointと同じ向きにする。

    向きはjointOrientに入れ、rotate・rotateAxisは0のままにする。
    親がjointなら、inverseScaleを親のscaleへ接続する。
    ``cmds.joint`` で1つずつ作って ``orientJoint`` で向きを揃える手順を、1回で行う。
    選択は変えない。fast引数は無い。Undoが有効なら1回で戻せる。

    Args:
        points (Iterable[Sequence[float]]): ワールド空間の位置(cm)の並び。2点以上で、隣り合う点は別の位置にする。
        aimAxis (Literal["x", "y", "z", "-x", "-y", "-z", "X", "Y", "Z", "-X", "-Y", "-Z"]): 次の点へ向ける軸。``"-x"`` などは逆向き。大文字でもよい。既定は ``"x"``。
        upAxis (Literal["x", "y", "z", "-x", "-y", "-z", "X", "Y", "Z", "-X", "-Y", "-Z"]): upVectorの向きへ向ける軸。aimAxisと別の軸にする。大文字でもよい。既定は ``"y"``。
        upVector (Sequence[float]): ワールド空間で、上の向きの目安。既定は ``(0, 1, 0)``。
        names (Sequence[str] | None): jointの名前。pointsと同じ数だけ指定する。
            Noneなら ``joint#`` (Mayaの連番)。既定はNone。
        parent (Node | str | None): 1つ目のjointの親のtransform。Noneならワールド。既定はNone。

    Returns:
        Joints: 作ったjoint。pointsの順に並ぶ。

    Raises:
        TypeError: points・upVectorの成分が数値でない場合、aimAxis・upAxisが文字列でない場合、
            namesが文字列の並びでもNoneでもない場合、またはparentがtransformでない場合。
        ValueError: 点が2つ未満の場合、隣り合う点が同じ位置の場合、軸の名前が正しくないか同じ軸の場合、
            namesの数がpointsと違うか空の名前を含む場合、upVectorが0の場合、
            またはupVectorが向ける方向とほぼ平行な場合。
        RuntimeError: parentの名前のノードが無い場合、またはMayaが作成を拒否した場合。

    Note:
        parentのスケールが1でない場合も、位置と向きはparentのワールドのマトリクスで換算する。
        ただし、segmentScaleCompensateによる補正は考えに入れない。

    Examples:
        >>> import mlib
        >>> joints = mlib.createJointChain([(0, 10, 0), (5, 10, -1), (10, 10, 0)], aimAxis="x", upAxis="y",
        ...                                upVector=(0, 0, -1), names=["arm_JNT", "elbow_JNT", "wrist_JNT"])
    """
    ...

def _axis(value: str, label: str) -> tuple[int, float]:
    """軸の名前を確かめ、(軸の番号, 符号)を返す。

    Args:
        value (str): ``"x"``・``"y"``・``"z"``・``"-x"``・``"-y"``・``"-z"``。
        label (str): 例外メッセージに使う引数名。

    Returns:
        tuple[int, float]: 軸の番号(0〜2)と符号。

    Raises:
        TypeError: 文字列でない場合。
        ValueError: 対応しない名前の場合。
    """
    ...
