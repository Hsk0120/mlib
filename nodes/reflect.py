"""Mayaのreflectノードを扱う。"""

from .lambert import Lambert


class Reflect(Lambert):
    """Mayaの継承型に対応するReflect。値と接続はPlugで操作する。

    Examples:
        >>> material = mlib.getNode("phong1")
        >>> material.getPlug("reflectivity").set(0.3)
        >>> material.getPlug("color").get()
    """
