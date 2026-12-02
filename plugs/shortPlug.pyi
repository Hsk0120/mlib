# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""小さい整数(short)のアトリビュートを扱う。値の範囲はMayaの定義のとおり。"""

from .plug import Plug



class ShortPlug(Plug):
    """小さい整数(short)のアトリビュートを扱うPlug。値の範囲はMayaの定義のとおり。

    Examples:
        >>> import mlib
        >>> plug = mlib.getNode("pCube1").addAttr("level", type="short", getPlug=True)
        >>> plug.set(3)
        >>> plug.get()
    """
