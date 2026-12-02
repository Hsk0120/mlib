# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""入力マトリクスへ、ターゲットのマトリクスをウェイトで順に混ぜる。"""

from .node import Node



class BlendMatrix(Node):
    """``inputMatrix`` へ ``target[i].targetMatrix`` を ``weight`` で順に混ぜたマトリクスを出力する。

    専用のメソッドは持たない。入力・出力・ウェイトなどは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("envelope").set(...)``・``plug.connect(...)``・``node.getPlug("outputMatrix").get()``)。

    Examples:
        >>> import mlib
        >>> blend = mlib.createNode("blendMatrix", name="arm_ikFk_blendMatrix")
        >>> blend.getPlug("inputMatrix").connect("joint2.worldMatrix[0]")
        >>> blend.getPlug("target[0].targetMatrix").connect("locator1.worldMatrix[0]")
        >>> blend.getPlug("target[0].weight").set(0.5)
        >>> blend.getPlug("outputMatrix").get()
    """
