"""MayaのnormalConstraintを扱う。"""

from .constraint import Constraint


class NormalConstraint(Constraint):
    """ターゲットの表面の法線の方向へ向けるnormalConstraintを扱うクラス。

    Examples:
        >>> import mlib
        >>> constraint = mlib.getNode("button_grp").addConstraint("body_geo", type="normal", aimVector=(0, 1, 0))
        >>> constraint.getTargets()
        >>> constraint.setWeight(0.5, "body_geo")
    """
