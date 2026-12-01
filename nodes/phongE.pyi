# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""MayaのphongEノードを扱う。"""

from .reflect import Reflect



class PhongE(Reflect):
    """MayaのphongEノードを扱うクラス。値の設定と接続はPlugで行う。

    Examples:
        >>> import mlib
        >>> shader = mlib.createNode("phongE", name="metal_phongE")
        >>> shader.getPlug("roughness").set(0.3)
        >>> shader.getPlug("color").set((0.8, 0.8, 0.8))
        >>> mlib.createShadingEngine(shader).assign("body_geo")
    """
