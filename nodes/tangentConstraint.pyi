# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""MayaのtangentConstraintを扱う。"""

from .constraint import Constraint



class TangentConstraint(Constraint):
    """NURBSカーブの接線の方向へ向けるtangentConstraintを扱うクラス。

    Examples:
        >>> import mlib
        >>> constraint = mlib.getNode("locator1").addConstraint("curve1", type="tangent", aimVector=(1, 0, 0))
        >>> constraint.getTargets()
        >>> constraint.getWeights()
    """
