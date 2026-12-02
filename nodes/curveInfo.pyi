# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""カーブの長さ等を取得する。"""

from .node import Node



class CurveInfo(Node):
    """カーブの長さ・CVの位置・ノット等を出力する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> info = mlib.createNode("curveInfo")
        >>> info.getPlug("inputCurve").connect(mlib.getNode("curveShape1").getPlug("worldSpace[0]"))
        >>> info.getPlug("arcLength").get()
    """
