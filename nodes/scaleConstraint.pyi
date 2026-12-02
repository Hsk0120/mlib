# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""MayaのscaleConstraintを扱う。"""

from .constraint import Constraint



class ScaleConstraint(Constraint):
    """スケールをコンストレイントするscaleConstraintを扱うクラス。

    Examples:
        >>> constraint = mlib.getNode("group1").addConstraint("locator1", type="scale")
        >>> constraint.getWeights()
    """
