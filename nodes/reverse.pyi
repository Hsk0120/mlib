# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""XYZ各成分の1-inputを計算する。"""

from .node import Node



class Reverse(Node):
    """XYZ各成分の1-inputを計算する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> reverse = mlib.createNode("reverse")
        >>> reverse.getPlug("inputX").connect("pCube1.translateX")
        >>> reverse.getPlug("outputX").connectTo("locator1.translateY")
    """
