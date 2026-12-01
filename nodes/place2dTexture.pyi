# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Mayaのplace2dTextureノードを扱う。"""

from ..decorator import _edit_context, _require_bool
from .node import Node
from .shadingDependNode import ShadingDependNode
from .texture2d import Texture2d



class Place2dTexture(ShadingDependNode):
    """Mayaのplace2dTextureノードを扱うクラス。値の設定と接続はPlugで行う。

    Examples:
        >>> import mlib
        >>> place = mlib.createNode("place2dTexture")
        >>> place.connectTexture(mlib.createNode("checker"))
        >>> place.getPlug("repeatUV").set((4.0, 4.0))
    """
    def connectTexture(self, texture: Texture2d | str, *, force: bool = ..., fast: bool = ...) -> None:
        """2Dテクスチャの配置に使う標準のアトリビュートを、テクスチャへ接続する。

        テクスチャ側に無いアトリビュートは飛ばす。すでに同じ接続があるものはそのままにする。

        Args:
            texture (Texture2d | str): 接続先の2Dテクスチャ。
            force (bool): Trueなら、テクスチャ側にすでにある入力の接続を置き換える。:meth:`Plug.connectTo <mlib.plugs.plug.Plug.connectTo>` の決まりに従う。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: force・fastがbool以外、または対象がTexture2dでない場合。
            RuntimeError: 接続できない場合。途中までにできた接続は自動では戻さない。
        """
        ...
