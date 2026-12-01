# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Mayaのtexture2dノードを扱う。"""

from .shadingDependNode import ShadingDependNode



class Texture2d(ShadingDependNode):
    """Mayaの継承型に対応するTexture2d。値と接続はPlugで操作する。

    Examples:
        >>> import mlib
        >>> checker = mlib.createNode("checker")
        >>> checker.getPlug("color1").set((1.0, 1.0, 1.0))
        >>> checker.getPlug("outColor").get()
    """
