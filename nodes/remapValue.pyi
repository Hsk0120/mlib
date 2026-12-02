# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""ランプで値を再マッピングする。色ランプも操作できる。"""

from .node import Node



class RemapValue(Node):
    """ランプで値を再マッピングする。色ランプも操作できる。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> node = mlib.createNode("remapValue")
        >>> node.getPlug("inputMax").set(10.0)
        >>> mlib.getNode("pCube1").getPlug("translateY").connectTo(node.getPlug("inputValue"))
        >>> node.getPlug("outValue").get()
    """
