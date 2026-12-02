"""MayaのpoleVectorConstraintを扱う。"""

from .pointConstraint import PointConstraint


class PoleVectorConstraint(PointConstraint):
    """RP IKハンドルのポールベクトルをコンストレイントするクラス。

    Mayaのノード型ではpoleVectorConstraintはpointConstraintの派生型になっている。
    そのため、このクラスもPointConstraintを基底にする。

    Examples:
        >>> import mlib
        >>> handle = mlib.createIkHandle("joint1", "joint3")
        >>> constraint = handle.addConstraint("locator1", type="poleVector")
        >>> constraint.getTargets()
        >>> constraint.setWeight(0.5)
    """
