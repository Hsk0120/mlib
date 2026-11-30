# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""既存のMayaノードを指す新しいオブジェクトを、ノードの型に合ったクラスで返す。"""

from mlib.components.component import Component
from mlib.components.component import Components
from mlib.nodes.node import Node
from mlib.plugs.plug import Plug
import maya.api.OpenMaya as om2


def getNode(target: str | Node | Plug | Component | Components | om2.MObject | om2.MDagPath | om2.MPlug) -> Node:
    """既存のMayaノードを指す新しいオブジェクトを取得する。

    Nodeを渡しても、同じMayaノードを指す新しいオブジェクトを作る。シーンのノードを作ったり複製したりはしない。
    複数のノードを探すときは ``mlib.ls()`` を使う。
    クラスは次の順に選ぶ。

    - nodeTypeに登録されたクラス。
    - 登録が無ければ、Mayaの継承に沿って作ったクラス(基底は最も近い登録クラス)。
    - Mayaが知らない型名の場合だけNode。

    Args:
        target (str | Node | Plug | Component | Components | om2.MObject | om2.MDagPath | om2.MPlug):
            ノード名、mlibのオブジェクト、またはMaya API 2.0のオブジェクト。Plug・MPlugは
            持ち主のノード、Component・Componentsは持ち主のシェイプとして扱う。

    Returns:
        Node: 実際のノード型に合ったオブジェクト。

    Raises:
        TypeError: 対応していない型を渡した場合、または依存ノード以外(アトリビュートなど)を指すMObjectの場合。
        ValueError: 持ち主のノードは有効だが、アトリビュートが ``deleteAttr`` で削除済みのPlug・MPlugの場合
            (``mlib.plugs.plug.DeletedAttributeError``)。
        RuntimeError: ノードが1つに決まらない場合(存在しない場合や、``"bulk*"`` のようなパターンを
            含めて複数の対象に一致する場合)、または空か削除済みのオブジェクトやom2のオブジェクトを
            渡した場合。

    Examples:
        >>> import mlib
        >>> node = mlib.getNode("pCube1")  # シーンに存在するノード
    """
    ...
