"""MayaのgeometryConstraintを扱う。"""

from .constraint import Constraint


class GeometryConstraint(Constraint):
    """ターゲットの表面上の位置へコンストレイントするクラス。

    Examples:
        >>> import mlib
        >>> constraint = mlib.getNode("locator1").addConstraint(mlib.getNode("nurbsPlane1"), type="geometry")
        >>> constraint.getTargets()
    """
