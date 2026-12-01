# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""整数(long)のアトリビュートを扱う。get・set・resetはPlug共通の処理を使う。"""

from .plug import Plug



class LongPlug(Plug):
    """整数(long)のアトリビュートを扱うPlug。get・set・resetはPlug共通の処理を使う。

    Examples:
        >>> import mlib
        >>> plug = mlib.getNode("polyCube1").getPlug("subdivisionsWidth")
        >>> plug.set(4)
        >>> plug.getRange()
    """
