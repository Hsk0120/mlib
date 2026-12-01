# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""MayaのpaintableShadingDependNodeノードを扱う。"""

from .shadingDependNode import ShadingDependNode



class PaintableShadingDependNode(ShadingDependNode):
    """MayaのpaintableShadingDependNodeノードを扱うクラス。値の設定と接続はPlugで行う。

    Examples:
        >>> import mlib
        >>> shader = mlib.createNode("lambert", name="body_mtl")
        >>> shader.isType("paintableShadingDependNode")
        >>> shader.getPlug("color").set((0.5, 0.5, 0.5))
    """
