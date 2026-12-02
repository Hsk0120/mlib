# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""MayaのnormalConstraintを扱う。"""

from .constraint import Constraint



class NormalConstraint(Constraint):
    """ターゲットの表面の法線の方向へ向けるnormalConstraintを扱うクラス。

    Examples:
        >>> import mlib
        >>> constraint = mlib.getNode("locator1").addConstraint("pSphere1", type="normal", aimVector=(0, 1, 0))
        >>> constraint.getTargets()
        >>> constraint.setWeight(0.5, "pSphere1")
    """
