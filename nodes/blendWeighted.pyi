# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""ウェイト付き加算ノード。ウェイトの正規化はしない。"""

from .node import Node



class BlendWeighted(Node):
    """input[i] * weight[i]を合計する。weightの既定値は1。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("input1").set(...)``・``plug.connect(...)``・``node.getPlug("output").get()``。
    enumは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("Divide")`` で名前でも扱える)。

    Examples:
        >>> node = mlib.createNode("blendWeighted")
        >>> mlib.getPlug("driver_CTRL.translateX").connectTo(node.getPlug("input")[0])
        >>> node.getPlug("weight")[0].set(0.5)
        >>> node.getPlug("output").get()
    """
