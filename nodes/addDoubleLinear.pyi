# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""距離型の2入力を加算する(Maya 2026以降の型名は ``addDL``)。"""

from .node import Node



class AddDoubleLinear(Node):
    """距離型の2入力を加算する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> node = mlib.createNode("addDoubleLinear", name="offset_ADL")
        >>> node.getPlug("input2").set(5.0)
        >>> node.getPlug("input1").connect(mlib.getPlug("pCube1.translateY"))
        >>> node.getPlug("output").get()
    """
AddDL = AddDoubleLinear
