"""MayaのscaleConstraintを扱う。"""

from .constraint import Constraint


class ScaleConstraint(Constraint):
    """スケールをコンストレイントするscaleConstraintを扱うクラス。

    Examples:
        >>> constraint = mlib.getNode("prop_GRP").addConstraint("hand_CTRL", type="scale")
        >>> constraint.getWeights()
    """
