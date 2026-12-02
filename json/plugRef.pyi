# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Plugを、持ち主のノードの参照とアトリビュートのパスで記録する。"""

import maya.api.OpenMaya as om2
from .nameMapping import NameMapping
from .nodeRef import NodeRef
from mlib.plugs.plug import Plug



class PlugRef:
    """Plugの参照。

    持ち主のノードの :class:`NodeRef` と、アトリビュートのパスで記録する。
    アトリビュートのパスはロング名で書く。マルチアトリビュートの要素は ``weight[3]``、
    コンパウンドアトリビュートの子は ``translateX`` のように子の名前で書く(:meth:`capture` は
    ``MPlug.partialName`` を使うため、親の名前を含めない。親がマルチアトリビュートの要素なら、その要素は含む)。
    エイリアスは使わない。名前の対応づけは、ノードの部分にだけ当てる。

    Examples:
        >>> from mlib.json import NameMapping, PlugRef
        >>> ref = PlugRef.capture("joint2.rotateX")
        >>> attribute = ref.attribute
        >>> plug = ref.resolve(NameMapping(nameMap={"joint2": "joint3"}))
    """
    __hash__: None
    def __init__(self, node: NodeRef, attribute: str) -> None:
        """記録する値を持たせる。

        Args:
            node (NodeRef): 持ち主のノードの参照。
            attribute (str): アトリビュートのパス(ノード名は含めない)。

        Raises:
            TypeError: nodeがNodeRefでない場合、またはattributeが文字列でない場合。
            ValueError: attributeが空の場合。
        """
        ...
    def __repr__(self) -> str:
        """ノード名とアトリビュートを含む表記を返す。

        Returns:
            str: ``PlugRef('chrA:arm_L_jnt.translateX')`` の形式。
        """
        ...
    def __eq__(self, other: object) -> bool:
        """ノードの参照とアトリビュートのパスが同じかを返す。

        Args:
            other (object): 比較する値。

        Returns:
            bool: 同じ記録ならTrue。PlugRef以外はNotImplemented。
        """
        ...
    @classmethod
    def capture(cls, plug: Plug | str | om2.MPlug) -> PlugRef:
        """シーンのPlugから参照を作る。

        Args:
            plug (Plug | str | om2.MPlug): 記録するPlug。

        Returns:
            PlugRef: 持ち主のノードとアトリビュートのパスを記録した参照。

        Raises:
            TypeError: plugが対応しない型の場合。
            MissingAttributeError: ノードかアトリビュートが無い場合(``AttributeError`` の派生)。
            RuntimeError: Plugが無効な場合。
        """
        ...
    @property
    def node(self) -> NodeRef:
        """NodeRef: 持ち主のノードの参照。

        持っている参照。
        """
        ...
    @property
    def attribute(self) -> str:
        """str: アトリビュートのパス。

        ``"translateX"``・``"weight[3]"`` など。
        """
        ...
    def resolve(self, mapping: NameMapping | None = ...) -> Plug | None:
        """シーンのPlugを返す。

        名前の対応づけを当てたノードから、記録したアトリビュートのPlugを取得する。

        Args:
            mapping (NameMapping | None): 名前の対応づけ。既定はNone。

        Returns:
            Plug | None: 見つかったPlug。ノードかアトリビュートが無ければNone。

        Raises:
            TypeError: mappingがNameMappingでもNoneでもない場合。
        """
        ...
    @classmethod
    def _from_data(cls, data: dict) -> PlugRef:
        """``_to_data`` の辞書から作る。

        Args:
            data (dict): ``node``・``attr`` を持つ辞書。

        Returns:
            PlugRef: 新しい参照。

        Raises:
            ValueError: 辞書の形が正しくない場合。
        """
        ...
    def _to_data(self) -> dict:
        """JSONに書く辞書を返す。

        Returns:
            dict: ``{"node": {...}, "attr": ...}``。
        """
        ...
    def _mapped_name(self, mapping: NameMapping | None = ...) -> str:
        """名前の対応づけを当てたPlug名を返す。

        Args:
            mapping (NameMapping | None): 名前の対応づけ。

        Returns:
            str: ``<ノード名>.<アトリビュート>``。警告や報告の表示に使う。
        """
        ...
