# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""単位なしから角度のアニメーションカーブ。"""

from .animCurve import AnimCurve



class AnimCurveUA(AnimCurve):
    """単位なしから角度へ変換する。共通操作はAnimCurveを参照。

    Examples:
        >>> curve = mlib.createNode("animCurveUA")
        >>> curve.addKey(0.0, 0.0)
        >>> curve.addKey(1.0, 90.0)
        >>> curve.evaluate(0.5)
    """
