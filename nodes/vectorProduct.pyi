# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""ベクトルの内積・外積・マトリクスとの積を計算する。"""

from .node import Node



class VectorProduct(Node):
    """ベクトルの内積・外積・マトリクスとの積を計算するノード(vectorProduct)を扱うクラス。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("input1").set(...)``・``plug.connect(...)``・``node.getPlug("output").get()``。
    enumは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("Cross Product")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> node = mlib.createNode("vectorProduct")
        >>> node.getPlug("operation").set(2)
        >>> node.getPlug("input1").set((1.0, 0.0, 0.0))
        >>> node.getPlug("input2").set((0.0, 1.0, 0.0))
    """
