# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Mayaのlambertノードを扱う。"""

from typing import TYPE_CHECKING
from ..core.registry import _inherited_node_types
from .paintableShadingDependNode import PaintableShadingDependNode
from .shadingDependNode import ShadingDependNode
from typing import Any

_SurfaceBase: Any


class Lambert(ShadingDependNode if TYPE_CHECKING else _SurfaceBase):
    """Mayaのlambertノードを表すクラス。値の設定や接続はPlugで行う。

    Examples:
        >>> shader = mlib.createNode("lambert", name="body_MAT")
        >>> shader.getPlug("color").set((0.8, 0.6, 0.5))
        >>> shader.getPlug("transparency").get()
    """
