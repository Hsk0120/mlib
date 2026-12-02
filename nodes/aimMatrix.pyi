# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""指定した軸をターゲットへ向けるマトリクスを作る。"""

from .node import Node



class AimMatrix(Node):
    """入力マトリクスの主軸・副軸を、ターゲットのマトリクスまたはベクトルへ向けたマトリクスを出力する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> aim = mlib.createNode("aimMatrix", name="arm_aimMatrix")
        >>> aim.getPlug("inputMatrix").connect("joint1.worldMatrix[0]")
        >>> aim.getPlug("primaryTargetMatrix").connect("locator1.worldMatrix[0]")
        >>> aim.getPlug("outputMatrix").connectTo("group1.offsetParentMatrix")
    """
