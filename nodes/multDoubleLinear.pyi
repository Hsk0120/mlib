# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""距離型の2入力を乗算する(Maya 2026以降の型名は ``multDL``)。"""

from .node import Node



class MultDoubleLinear(Node):
    """距離型の2入力を乗算する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> multiply = mlib.createNode("multDoubleLinear")
        >>> multiply.getPlug("input1").connect(mlib.getNode("pCube1").getPlug("translateX"))
        >>> multiply.getPlug("input2").set(2.0)
        >>> multiply.getPlug("output").get()
    """
MultDL = MultDoubleLinear
