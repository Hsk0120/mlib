# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""マトリクスの逆マトリクスを計算する。"""

from .node import Node



class InverseMatrix(Node):
    """入力マトリクスの逆マトリクスを出力する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> inverse = mlib.createNode("inverseMatrix")
        >>> inverse.getPlug("inputMatrix").connect("pCube1.worldMatrix[0]")
        >>> inverse.getPlug("outputMatrix").get()
    """
