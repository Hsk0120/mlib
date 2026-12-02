# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""XYZ各成分を旧範囲から新範囲へ線形変換する。"""

from .node import Node



class SetRange(Node):
    """XYZ各成分を旧範囲から新範囲へ線形変換する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> setRange = mlib.createNode("setRange")
        >>> setRange.getPlug("oldMaxX").set(10.0)
        >>> setRange.getPlug("maxX").set(1.0)
        >>> mlib.getNode("locator1").getPlug("translateX").connectTo(setRange.getPlug("valueX"))
    """
