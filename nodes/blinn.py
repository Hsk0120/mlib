"""Mayaのblinnノードを扱う。"""

from .reflect import Reflect


class Blinn(Reflect):
    """Mayaのblinnノードを表すクラス。値の設定や接続はPlugで行う。

    Examples:
        >>> import mlib
        >>> blinn = mlib.createNode("blinn", name="metal_mtl")
        >>> blinn.getPlug("color").set((0.8, 0.8, 0.8))
        >>> blinn.getPlug("eccentricity").set(0.2)
    """
