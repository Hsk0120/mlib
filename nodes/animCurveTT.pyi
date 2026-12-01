# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""時間から時間のアニメーションカーブ。"""

from .animCurve import AnimCurve



class AnimCurveTT(AnimCurve):
    """時間から時間へ変換する。共通操作はAnimCurveを参照。

    Examples:
        >>> import mlib
        >>> curve = mlib.createNode("animCurveTT")
        >>> curve.addKey(1.0, 1.0)
        >>> curve.addKey(24.0, 48.0)
        >>> curve.evaluate(12.0)
    """
