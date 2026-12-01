# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""単精度の小数(float)のアトリビュートを扱う。値の精度はMayaの定義のとおり。"""

from .plug import Plug



class FloatPlug(Plug):
    """単精度の小数(float)のアトリビュートを扱うPlug。値の精度はMayaの定義のとおり。

    Examples:
        >>> plug = mlib.getPlug("lambert1.diffuse")
        >>> plug.set(0.5)
        >>> plug.get()
    """
