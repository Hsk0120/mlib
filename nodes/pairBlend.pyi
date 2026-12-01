# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""2組の移動・回転をweightで補間する。"""

from .node import Node



class PairBlend(Node):
    """2組の移動・回転をweightで補間するpairBlendを扱うクラス。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("input1").set(...)``・``plug.connect(...)``・``node.getPlug("output").get()``。
    enumは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("Divide")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> blend = mlib.createNode("pairBlend")
        >>> blend.getPlug("inTranslate2").set((0.0, 5.0, 0.0))
        >>> blend.getPlug("weight").set(0.5)
        >>> blend.getPlug("outTranslate").get()
    """
