# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""移動・回転・スケール・せん断からマトリクスを作る。"""

from .node import Node



class ComposeMatrix(Node):
    """移動・回転(オイラー角またはクォータニオン)・スケール・せん断からマトリクスを作る。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> node = mlib.createNode("composeMatrix")
        >>> node.getPlug("inputTranslate").set((0.0, 5.0, 0.0))
        >>> node.getPlug("outputMatrix").connectTo(mlib.getNode("pCube1").getPlug("offsetParentMatrix"))
    """
