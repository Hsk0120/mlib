# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""カーブ上の点の位置・法線・接線を取得する。"""

from .node import Node



class PointOnCurveInfo(Node):
    """カーブ上の点の情報を出力するpointOnCurveInfoを扱うクラス。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> info = mlib.createNode("pointOnCurveInfo")
        >>> info.getPlug("inputCurve").connect("curveShape1.worldSpace[0]")
        >>> info.getPlug("turnOnPercentage").set(True)
        >>> info.getPlug("parameter").set(0.5)
        >>> info.getPlug("position").get()
    """
