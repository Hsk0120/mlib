# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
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
