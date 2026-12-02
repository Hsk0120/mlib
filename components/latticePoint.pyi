# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""ラティスの点と、点の集まり。"""

import maya.api.OpenMaya as om2
from .pointComponent import PointComponent, PointComponents
from typing import Any, Iterable, Iterator
from mlib.nodes.node import Node
from typing import overload


def _lattice_divisions(shape: Node) -> tuple[int, int, int]:
    """ラティスのS・T・U方向の分割数(点の数)を取得する。

    Args:
        shape (Node): 型を確かめてあるラティスのシェイプ。

    Returns:
        tuple[int, int, int]: (sDivisions, tDivisions, uDivisions)。
    """
    ...


class LatticePoint(PointComponent):
    """ラティスの点1つを表すクラス。

    ラティスのShapeと点の番号(``pt[s][t][u]``)を持ち、今のXYZ座標を取得・編集する。

    - 持っている :attr:`index` は、``s + t * S + u * S * T`` の通し番号(S・Tは ``sDivisions``・``tDivisions``)。
      ``om2.MItGeometry`` の並びと同じになる。``(s, t, u)`` は :meth:`getMultiIndex` で取得する。
    - 座標の単位はcm。ラティスのシェイプのオブジェクト空間(既定のラティスは1辺1の立方体)か、ワールド空間で扱う。
    - 分割数を変えると、同じ番号が別の点を指すようになる。
    - 座標の取得・書き込み・反転は :class:`~mlib.components.pointComponent.PointComponent` と同じ。
      fastでは ``MItGeometry.setAllPositions`` を使う。

    Examples:
        >>> import mlib
        >>> ffd, lattice, base = cmds.lattice("pCube1", divisions=(2, 2, 2))
        >>> point = mlib.LatticePoint(mlib.getNode(lattice).getShape(), 0)
        >>> point.getMultiIndex()
        >>> point.setPosition((0.0, 0.5, 0.0), worldSpace=False, relative=True)
    """
    shape_type: str
    component_type: str
    index_size: int
    @classmethod
    def _element_count(cls, shape: Node) -> int:
        """ラティスの点の数(``S * T * U``)を返す。

        Args:
            shape (Node): 型を確かめてあるラティスのシェイプ。

        Returns:
            int: 点の数。
        """
        ...
    @classmethod
    def _multi_indices(cls, shape: Node, flat_indices: Iterable[int], for_command: bool = ...) -> list[tuple[int, int, int]]:
        """通し番号を ``(s, t, u)`` へ変換する。

        Args:
            shape (Node): 型を確かめてあるラティスのシェイプ。
            flat_indices (Iterable[int]): 範囲を確かめてある通し番号。
            for_command (bool): Trueならcmdsで使う番号にする。ラティスではどちらも同じ番号になる。

        Returns:
            list[tuple[int, int, int]]: ``(s, t, u)``。指定した順に並ぶ。
        """
        ...
    @classmethod
    def _flat_indices(cls, shape: Node, multi_indices: Iterable[tuple[int, int, int]]) -> list[int]:
        """``(s, t, u)`` を通し番号へ変換する。

        Args:
            shape (Node): 型を確かめてあるラティスのシェイプ。
            multi_indices (Iterable[tuple[int, int, int]]): 0以上の ``(s, t, u)``。

        Returns:
            list[int]: 通し番号。指定した順に並ぶ。

        Raises:
            IndexError: 番号が分割数の範囲の外にある場合。
        """
        ...


class LatticePoints(PointComponents):
    """同じラティスにある点の集まりを表すクラス。

    点を1つずつ取り出したり、座標をまとめて扱ったりする。
    ``LatticePoints(shape)`` で全部の点を取得できる。
    番号の指定には、通し番号と ``(s, t, u)`` を混ぜて使える。名前は範囲にまとめない。

    Examples:
        >>> import mlib
        >>> ffd, lattice, base = cmds.lattice("pCube1", divisions=(2, 2, 2))
        >>> points = mlib.LatticePoints(mlib.getNode(lattice).getShape(), [0, (1, 1, 1)])
        >>> positions = points.getPosition(worldSpace=True)
        >>> points.setPosition((0.0, 0.5, 0.0), worldSpace=True, relative=True)
    """
    def __iter__(self) -> Iterator[LatticePoint]: ...
    @overload
    def __getitem__(self, index: int) -> LatticePoint: ...
    @overload
    def __getitem__(self, index: slice) -> LatticePoints: ...
    component_class: Any
    def getName(self, *, full: bool = ..., removeNamespace: bool = ...) -> list[str]:
        """各要素の :meth:`~mlib.components.component.Component.getName` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getMultiIndex(self) -> list[tuple[int, ...]]:
        """各要素の :meth:`~mlib.components.component.Component.getMultiIndex` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def asString(self) -> list[str]:
        """各要素の :meth:`~mlib.core.object.Object.asString` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
