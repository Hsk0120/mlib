# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""単位変換のノード(unitConversion)を扱う。"""

from .node import Node



class UnitConversion(Node):
    """単位変換のノード(unitConversion)を扱うクラス。入力に係数を掛けて出力する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> mlib.getPlug("pCube1.rotateY").connectTo(mlib.getPlug("multiplyDivide1.input1X"))
        >>> node = mlib.ls(type="unitConversion")[0]
        >>> node.getPlug("conversionFactor").get()
        >>> node.getPlug("input").getConnections(input=True)
    """
