# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""マトリクスを移動・回転・スケール・せん断へ分解する。"""

from .node import Node



class DecomposeMatrix(Node):
    """マトリクスを移動・回転・スケール・せん断・クォータニオンへ分解する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("input1").set(...)``・``plug.connect(...)``・``node.getPlug("output").get()``。
    enumは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("Divide")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> decompose = mlib.createNode("decomposeMatrix")
        >>> decompose.getPlug("inputMatrix").connect("arm_ctrl.worldMatrix[0]")
        >>> decompose.getPlug("outputTranslate").connectTo("arm_loc.translate")
        >>> decompose.getPlug("outputRotate").get()
    """
