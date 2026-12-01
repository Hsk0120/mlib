"""入力マトリクスへ、ターゲットのマトリクスをウェイトで順に混ぜる。"""

from .node import Node


class BlendMatrix(Node):
    """``inputMatrix`` へ ``target[i].targetMatrix`` を ``weight`` で順に混ぜたマトリクスを出力する。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("input1").set(...)``・``plug.connect(...)``・``node.getPlug("output").get()``。
    enumは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("Divide")`` で名前でも扱える)。

    Examples:
        >>> import mlib
        >>> blend = mlib.createNode("blendMatrix", name="arm_ikFk_blendMatrix")
        >>> blend.getPlug("inputMatrix").connect("arm_fk_jnt.worldMatrix[0]")
        >>> blend.getPlug("target[0].targetMatrix").connect("arm_ik_jnt.worldMatrix[0]")
        >>> blend.getPlug("target[0].weight").connect("settings_ctrl.ikBlend")
    """
