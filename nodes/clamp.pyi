# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""RGB各成分を指定範囲に制限する。"""

from .node import Node



class Clamp(Node):
    """RGB各成分を指定範囲に制限する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> clamp = mlib.createNode("clamp")
        >>> clamp.getPlug("max").set((1.0, 1.0, 1.0))
        >>> clamp.getPlug("input").connect(mlib.getNode("pCube1").getPlug("translate"))
        >>> clamp.getPlug("outputR").get()
    """
