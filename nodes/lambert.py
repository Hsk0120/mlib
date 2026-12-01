"""Mayaのlambertノードを扱う。"""

from typing import TYPE_CHECKING

from ..core.registry import _inherited_node_types
from .paintableShadingDependNode import PaintableShadingDependNode
from .shadingDependNode import ShadingDependNode

# Maya 2022にはpaintableShadingDependNodeがないため、実際の継承列に合わせる。
_SurfaceBase = PaintableShadingDependNode if "paintableShadingDependNode" in _inherited_node_types("lambert") else ShadingDependNode


# 型検査では両方の候補に共通する基底として扱う。
class Lambert(ShadingDependNode if TYPE_CHECKING else _SurfaceBase):
    """Mayaのlambertノードを表すクラス。値の設定や接続はPlugで行う。

    Examples:
        >>> shader = mlib.createNode("lambert", name="body_MAT")
        >>> shader.getPlug("color").set((0.8, 0.6, 0.5))
        >>> shader.getPlug("transparency").get()
    """
