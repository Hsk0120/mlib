# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""複数のマトリクスを順に掛け合わせる。"""

from .node import Node



class MultMatrix(Node):
    """複数のマトリクスを掛け合わせるmultMatrixを扱うクラス。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> node = mlib.createNode("multMatrix", name="offset_MM")
        >>> node.getPlug("matrixIn[0]").connect(mlib.getPlug("pCube1.worldMatrix[0]"))
        >>> node.getPlug("matrixIn[1]").connect(mlib.getPlug("group1.worldInverseMatrix[0]"))
        >>> node.getPlug("matrixSum").get()
    """
