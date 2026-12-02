# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""2点の距離を計算する。"""

from .node import Node



class DistanceBetween(Node):
    """2点(それぞれのマトリクスで変換した点)の距離を計算する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> distance = mlib.createNode("distanceBetween")
        >>> mlib.getNode("locator1").getPlug("worldMatrix[0]").connectTo(distance.getPlug("inMatrix1"))
        >>> mlib.getNode("joint2").getPlug("worldMatrix[0]").connectTo(distance.getPlug("inMatrix2"))
        >>> distance.getPlug("distance").get()
    """
