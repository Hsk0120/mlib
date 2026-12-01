# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""XY・XZ・YZのシアーを表す3成分のベクトル値。"""

from .vector import Vector



class Shear(Vector):
    """XY・XZ・YZのシアーを表す、3成分のベクトル(om2.MVectorの派生)。

    型で用途を区別するだけで、ほかの型との演算を止める検査はしない。
    値・演算・比較は、すべて :class:`~mlib.maths.vector.Vector` と同じ。

    Examples:
        >>> shear = mlib.Shear(0.5, 0.0, 0.0)
        >>> matrix = mlib.Matrix.compose((0.0, 0.0, 0.0), shear=shear)
    """
    __slots__: tuple
