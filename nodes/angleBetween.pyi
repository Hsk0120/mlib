# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""2つのベクトルのなす角を計算する。"""

from .node import Node



class AngleBetween(Node):
    """2つのベクトルのなす角・回転軸・オイラー角を計算する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> node = mlib.createNode("angleBetween")
        >>> mlib.getPlug("joint2.translate").connectTo(node.getPlug("vector1"))
        >>> node.getPlug("angle").get()
    """
