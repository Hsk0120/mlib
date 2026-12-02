# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""MayaのorientConstraintを扱う。"""

from .interpCacheConstraint import _InterpCacheConstraint



class OrientConstraint(_InterpCacheConstraint):
    """回転をコンストレイントするorientConstraintを扱うクラス。

    補間のキャッシュ(``createCache``・``deleteCache``)を持つ。

    Examples:
        >>> constraint = mlib.getNode("group1").addConstraint(["locator1", "pCube1"], type="orient", maintainOffset=True)
        >>> constraint.createCache(1, 120)
        >>> constraint.deleteCache()
    """
