# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""時間から角度のアニメーションカーブ。"""

from .animCurve import AnimCurve



class AnimCurveTA(AnimCurve):
    """時間から角度へ変換する。共通操作はAnimCurveを参照。

    Examples:
        >>> import mlib
        >>> curve = mlib.createNode("animCurveTA")
        >>> curve.addKey(1, 0.0)
        >>> curve.addKey(24, 90.0)
        >>> mlib.getNode("pCube1").getPlug("rotateY").connect(curve.getPlug("output"))
    """
