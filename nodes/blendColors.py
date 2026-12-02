"""2つのRGBの入力を、blenderの割合で補間する。"""

from .node import Node


class BlendColors(Node):
    """color1 * blender + color2 * (1 - blender)を評価するノード。

    専用のメソッドは持たない。入力・出力・割合は、アトリビュート(Plug)で読み書きする
    (``node.getPlug("color1").set(...)``・``plug.connect(...)``・``node.getPlug("output").get()``)。

    Examples:
        >>> import mlib
        >>> node = mlib.createNode("blendColors")
        >>> node.getPlug("color1").set((1.0, 0.0, 0.0))
        >>> node.getPlug("blender").set(0.25)
        >>> node.getPlug("output").get()
    """
