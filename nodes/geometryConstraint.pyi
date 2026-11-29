# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""MayaのgeometryConstraintを扱う。"""

from .constraint import Constraint



class GeometryConstraint(Constraint):
    """ターゲットの表面上の位置へコンストレイントするクラス。"""
