"""MayaのpointConstraintを扱う。"""

from .constraint import Constraint


class PointConstraint(Constraint):
    """位置をコンストレイントするpointConstraintを扱うクラス。

    Examples:
        >>> import mlib
        >>> constraint = mlib.getNode("pCube1").addConstraint(mlib.getNode("locator1"), type="point", maintainOffset=True)
        >>> constraint.getTargets()
        >>> constraint.setWeight(0.5)
    """
