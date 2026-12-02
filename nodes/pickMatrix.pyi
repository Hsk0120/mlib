# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""マトリクスから移動・回転・スケール・せん断の一部だけを取り出す。"""

from .node import Node



class PickMatrix(Node):
    """マトリクスの成分の一部だけを取り出すpickMatrixを扱うクラス。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> node = mlib.createNode("pickMatrix")
        >>> mlib.getPlug("pCube1.worldMatrix[0]").connectTo(node.getPlug("inputMatrix"))
        >>> node.getPlug("useScale").set(False)
        >>> node.getPlug("outputMatrix").get()
    """
