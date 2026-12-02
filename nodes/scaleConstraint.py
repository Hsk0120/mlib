"""MayaのscaleConstraintを扱う。"""

from .constraint import Constraint


class ScaleConstraint(Constraint):
    """スケールをコンストレイントするscaleConstraintを扱うクラス。

    Examples:
        >>> constraint = mlib.getNode("group1").addConstraint("locator1", type="scale")
        >>> constraint.getWeights()
    """
