# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""単位なしから距離のアニメーションカーブ。"""

from .animCurve import AnimCurve



class AnimCurveUL(AnimCurve):
    """単位なしから距離へ変換する。共通操作はAnimCurveを参照。

    Examples:
        >>> import mlib
        >>> curve = mlib.createNode("animCurveUL")
        >>> curve.addKey(0.0, 0.0)
        >>> curve.addKey(1.0, 10.0)
        >>> curve.evaluate(0.5)
    """
