# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""2値の比較により出力を切り替える。"""

from .node import Node



class Condition(Node):
    """2つの値を比べ、その結果で出力を切り替える。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> condition = mlib.createNode("condition")
        >>> condition.getPlug("firstTerm").connect("locator1.translateY")
        >>> condition.getPlug("operation").set("Greater Than")
        >>> condition.getPlug("outColorR").connectTo("pCube1.visibility")
    """
