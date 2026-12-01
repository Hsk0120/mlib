"""MayaのpointOnPolyConstraintを扱う。"""

from .constraint import Constraint


class PointOnPolyConstraint(Constraint):
    """ポリゴンの表面上の点へコンストレイントするpointOnPolyConstraintを扱うクラス。

    Examples:
        >>> constraint = mlib.getNode("button_GRP").addConstraint("body_GEO", type="pointOnPoly")
        >>> constraint.getTargets()
    """
