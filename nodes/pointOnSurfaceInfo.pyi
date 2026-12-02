# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""サーフェス上の点の位置・法線・接線を取得する。"""

from .node import Node



class PointOnSurfaceInfo(Node):
    """サーフェス上の点の情報を出力するpointOnSurfaceInfoを扱うクラス。

    専用のメソッドは持たない。入力・出力は、アトリビュート(Plug)で読み書きする
    (``node.getPlug("parameterU").set(...)``・``plug.connect(...)``・``node.getPlug("position").get()``)。

    Examples:
        >>> import mlib
        >>> info = mlib.createNode("pointOnSurfaceInfo")
        >>> mlib.getNode("nurbsPlaneShape1").getPlug("worldSpace[0]").connectTo(info.getPlug("inputSurface"))
        >>> info.getPlug("parameterU").set(0.5)
        >>> info.getPlug("position").get()
    """
