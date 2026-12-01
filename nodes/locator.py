"""Mayaのlocatorシェイプを扱う。"""

from .shape import Shape


class Locator(Shape):
    """Mayaのlocatorシェイプを扱うクラス。表示の位置(localPosition)などの値の設定や接続はPlugで行う。

    Examples:
        >>> import mlib
        >>> locator = mlib.createLocator(name="pole")
        >>> locator.getPlug("localScale").set((2.0, 2.0, 2.0))
        >>> locator.getTransform().setTranslation((0.0, 5.0, -10.0))
    """
