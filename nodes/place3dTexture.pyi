# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Mayaのplace3dTextureノードを扱う。"""

from .transform import Transform



class Place3dTexture(Transform):
    """Mayaのplace3dTextureノードを扱うクラス。値の設定と接続はPlugで行う。

    Examples:
        >>> import mlib
        >>> placement = mlib.createNode("place3dTexture")
        >>> placement.setTranslation((0.0, 2.0, 0.0))
        >>> placement.getPlug("worldInverseMatrix[0]").get()
    """
