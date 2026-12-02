# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Mayaのコンポーネント(頂点・エッジ・フェース・CV・UV)と同一シェイプの要素群。"""

import functools
import operator
from typing import TYPE_CHECKING, Any, Callable, List, Optional, Tuple
import maya.api.OpenMaya as om2
import maya.cmds as cmds
from ..core.object import Object, _missing_member_message
from ..decorator import _edit_context, _require_bool
from ..util import _finite, _remove_namespaces
from ..nodes.shape import Shape
from typing import Any, Iterable, Iterator, Sequence
from typing import overload

_REPR_LIMIT: int

def _count_name(owner: type | Component) -> str:
    """要素数を返すシェイプのメソッド名(count_attribute)を取り出す。

    Args:
        owner (type | Component): count_attributeを持つ単数のクラス、またはそのインスタンス。

    Returns:
        str: シェイプのメソッド名。

    Raises:
        TypeError: 基底クラスなどで、count_attributeが文字列でない場合。getattrと同じ例外の型にしてある。
    """
    ...

def _indexed_component_fn(component: om2.MObject) -> om2.MFnSingleIndexedComponent | om2.MFnDoubleIndexedComponent | om2.MFnTripleIndexedComponent | None:
    """コンポーネントの番号の数(1〜3個)に合う、OpenMayaのfunction setを返す。

    Args:
        component (om2.MObject): コンポーネント。

    Returns:
        om2.MFnSingleIndexedComponent | om2.MFnDoubleIndexedComponent | om2.MFnTripleIndexedComponent | None:
            番号を持たない種類ならNone。
    """
    ...

def _component_of(single_class: type, collection_class: type, shape: Shape, indices: int | Iterable | None) -> Component | Components:
    """番号1つなら要素1つ、番号の並び・Noneならコレクションを作る。

    Shapeの ``getVertices(3)`` のように、同じメソッドで1つとまとまりの両方を返すために使う。

    Args:
        single_class (type): 要素1つのクラス。
        collection_class (type): コレクションのクラス。
        shape (Shape): シェイプ。
        indices (int | Iterable | None): 番号1つ(``__index__`` を持つ値)、番号の並び、またはNone。

    Returns:
        Component | Components: 番号1つなら要素1つ、ほかはコレクション。
    """
    ...

def _flat_input(cls, shape: Shape, items: list[int | Sequence[int]]) -> list[int]:
    """番号の指定を、通し番号のリストへ変換する。

    番号は、要素を一列に並べたときの通し番号か、複数の番号のtuple(``(u, v)`` など)で指定する。
    複数の番号は今の形状で通し番号へ変換し、範囲の外ならIndexErrorにする。
    通し番号の範囲は、呼び出し側が確かめる。

    Args:
        cls (type): ``index_size`` と ``_flat_indices`` を持つ、番号を複数持つ要素1つのクラス。
        shape (Shape): 型を確かめてあるシェイプ。
        items (list[int | Sequence[int]]): 番号の指定。

    Returns:
        list[int]: 通し番号。指定した順に並ぶ。

    Raises:
        TypeError: 番号が整数として扱えない場合、またはboolの場合。
        ValueError: 複数の番号の数が ``index_size`` と違う場合。
        IndexError: 複数の番号が範囲の外の場合。
    """
    ...

def _component_name(prefix: str, numbers: Sequence[int]) -> str:
    """``<シェイプ>.<種類>`` と複数の番号から、``cv[1][2]`` のようなコンポーネント名を作る。

    Args:
        prefix (str): ``<シェイプの名前>.<種類>``。
        numbers (Sequence[int]): cmds用の番号。

    Returns:
        str: コンポーネント名。
    """
    ...

def _axis_index(axis: str, names: str) -> int:
    """1成分だけを書き込むときの成分の名前を、成分の番号にする。

    Args:
        axis (str): 成分の名前。大文字でもよい。
        names (str): 使える名前を番号の順に並べた文字列(``"xyz"`` または ``"uv"``)。

    Returns:
        int: 成分の番号。

    Raises:
        TypeError: axisが文字列でない場合。
        ValueError: axisが使える名前でない場合。
    """
    ...

def _axis_numbers(value: float | Iterable[float], count: int, per_component: bool) -> list[float]:
    """1つの成分の値を確かめて、要素の数だけの値のリストにする。

    Args:
        value (float | Iterable[float]): 全要素に同じ値、またはper_component=Trueならcount個の値の並び。
        count (int): 持っている要素の数。
        per_component (bool): Trueなら、valueを要素ごとの値の並びとして使う。

    Returns:
        list[float]: count個の有限な値。

    Raises:
        TypeError: per_component=Falseで数値でない場合、またはper_component=Trueで数値の並びでない場合(文字列も含む)。
        ValueError: 有限でない場合、または値の並びの数がcountと違う場合。
    """
    ...

def _edited_row(current: Sequence[float], entered: Sequence[float] | float, column: int | None, relative: bool) -> tuple[float, ...]:
    """今の座標と入力から、書き込む座標を作る。

    Args:
        current (Sequence[float]): 今の座標。
        entered (Sequence[float] | float): 入力。columnがNoneなら全成分、そうでなければ1成分の数値。
        column (int | None): 書き込む成分の番号。Noneなら全成分。
        relative (bool): Trueなら、今の値に入力を足す。

    Returns:
        tuple[float, ...]: 書き込む座標。
    """
    ...

def _require_single_row(value: object):
    """perComponent=Falseの値が、座標の並び(要素ごとの値)でないことを確かめる。

    点の数が成分の数と同じ並びでも、成分の数の例外(ValueError)にせず、同じTypeErrorにそろえる。

    Args:
        value (object): 全要素に使う1つの座標として渡された値。

    Raises:
        TypeError: 座標の並びの場合。
    """
    ...


class Component(Object):
    """Mayaのコンポーネント1つを表すクラス。

    シェイプと、Mayaでのコンポーネントの番号を持つ。
    頂点・エッジ・フェース・UV・カーブのCVなどの共通の基底クラスで、実際にはVertexなどの具体的なクラスを使う。

    - 渡されたShapeのオブジェクトをそのまま共有する。形状や座標のコピーは持たない。
    - 番号は作るときに確かめる。ただし、トポロジーを変えた後も同じ要素を指し続けるとは限らない。
    - UVの番号の範囲は、現在のUVセットに従う。
    - 番号を複数持つ要素(``cv[u][v]``・``pt[s][t][u]``・``vtxFace[v][f]``)は、具体的なクラスが ``index_size`` を2以上にし、
      ``_element_count``・``_multi_indices``・``_flat_indices`` を定義する。持っている :attr:`index` は、要素を一列に並べたときの
      通し番号になり、``==``・ハッシュ・:attr:`Components.indices` もこの通し番号を使う。複数の番号は :meth:`getMultiIndex` で取得する。

    Examples:
        >>> import mlib
        >>> vertex = mlib.getNode("pCubeShape1").getVertices([3])[0]
        >>> vertex.index
        >>> vertex.getName(full=True)
    """
    shape_type: Optional[str] = ...
    component_type: Optional[str] = ...
    count_attribute: Optional[str] = ...
    index_size: int
    def __init__(self, shape: Shape, index: int | Sequence[int]) -> None:
        """シェイプとコンポーネントの番号を確かめて、コンポーネントを作る。

        名前やTransformからShapeを探すことはしない。渡されたShapeのオブジェクトをそのまま持つ。

        Args:
            shape (Shape): このクラスに対応するShape(MeshやNurbsCurveなど)のオブジェクト。
            index (int | Sequence[int]): Mayaでの番号。0から始まる。__index__を持つ値も使えるが、boolは受け付けない。
                負の数を、末尾から数えた位置としては扱わない。
                番号を複数持つ要素では、通し番号か、複数の番号(``(u, v)`` など)を渡す。

        Raises:
            TypeError: シェイプの型が合わない場合、またはindexがboolか、整数として扱えない場合。
            ValueError: 番号を複数持つ要素で、複数の番号の数が違う場合。
            IndexError: 番号が、今の要素数の範囲の外にある場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def __getattr__(self, name: str):
        """存在しない名前を使ったときに、案内付きのAttributeErrorを送出する。

        Args:
            name (str): 使おうとした名前。

        Raises:
            AttributeError: 常に送出する。``'Vertex'にメソッド'<name>'はありません`` の形で、
                近い名前のメソッドと、maya.cmdsやほかのライブラリの名前に当たるmlibの書き方を案内する。
        """
        ...
    def __eq__(self, other):
        """同じコンポーネントを指すか比べる。

        シェイプのインスタンス・コンポーネントの種類・番号がすべて同じなら等しい。

        Args:
            other: 比較・演算の相手。
        """
        ...
    def __hash__(self):
        """シェイプ・種類・番号からハッシュ値を作って返す。座標を変えても値は変わらない。"""
        ...
    def __repr__(self) -> str:
        """デバッグ用に、型名とコンポーネント名を表す文字列を返す。

        シェイプは、ほかと区別できる一番短い名前で表す。
        ``__str__`` (maya.cmdsへ渡す完全パスの名前)とは別の表示で、名前は毎回取得し直す。

        Returns:
            str: ``Vertex('boxShape.vtx[5]')`` のような文字列。シェイプが削除された場合、
                シェイプの種類が違う場合、番号が範囲の外の場合は ``<Vertex invalid>``。
        """
        ...
    def __str__(self) -> str:
        """コンポーネント名を返す。

        Returns:
            str: 今の完全パスを付けたコンポーネント名。
        """
        ...
    @property
    def shape(self) -> Shape:
        """Shape: このコンポーネントを持つシェイプ。

        作ったときに渡したのと同じオブジェクト。コピーは作らず、まだ有効かも調べ直さない。
        """
        ...
    @property
    def index(self) -> int:
        """int: Mayaでのコンポーネントの番号。

        0から始まる番号。今のトポロジーで範囲の中にあるかは調べ直さない。
        カーブのCVはOpenMayaの番号で、周期カーブの末尾ではcmdsで使う番号と違うことがある。
        """
        ...
    def getName(self, *, full: bool = ..., removeNamespace: bool = ...) -> str:
        """コンポーネント名を取得する。

        既定では、``cmds.ls(flatten=True)`` と同じ最短の名前を返す(:meth:`Components.getNames` の1要素と同じ)。
        シェイプの部分は、Mayaが選ぶ最短の一意な名前になる(シェイプが1つだけのTransformなら ``cube.vtx[3]``)。
        ``full=True`` なら、シェイプの部分を完全パスにした名前を返す(``|cube|cubeShape.vtx[3]``。``str(component)`` と同じ)。
        ``maya.cmds`` へ渡すときは ``full=True`` を使う。
        ``removeNamespace=True`` なら、最短の名前のシェイプの部分からネームスペースを取り除く(``ns:cube.vtx[3]`` → ``cube.vtx[3]``)。

        Args:
            full (bool): Trueなら完全パスの名前にする。removeNamespaceとは同時に指定できない。既定はFalse(最短の名前)。
            removeNamespace (bool): Trueなら、シェイプの部分のネームスペースを取り除く。既定はFalse。

        Returns:
            str: ``cube.vtx[3]`` のような名前。番号を複数持つ要素は ``plane.cv[1][2]`` のような名前。

        Raises:
            TypeError: full・removeNamespaceがboolでない場合、両方をTrueにした場合、またはシェイプの種類が合わない場合。
            IndexError: 番号が範囲外の場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def getMultiIndex(self) -> tuple[int, ...]:
        """この要素の番号を、今の形状からtupleで取得する。

        Returns:
            tuple[int, ...]: 番号を複数持つ要素では ``(u, v)``・``(s, t, u)``・``(頂点, フェース)`` のような番号。
                番号が1つの要素では ``(index,)``。

        Raises:
            TypeError: 対応していないシェイプの型の場合。
            IndexError: 番号が今の範囲の外にある場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def isValid(self) -> bool:
        """このコンポーネントが今も使えるか調べる。

        シェイプが削除されていないか、種類が合うか、番号が今の範囲の中にあるかを調べる。

        Returns:
            bool: 今のシェイプでこの番号の要素を使えればTrue。

        Note:
            トポロジーを変えた前後で、同じ要素を指すとは限らない。
            UVは、現在のUVセットの番号の範囲を使う。
        """
        ...
    def _full_name(self) -> str:
        """今のDAGパスを使って、完全パスのコンポーネント名(:meth:`getName` の ``full=True``)を取得する。

        Returns:
            str: シェイプの完全パスと、コンポーネントの種類・番号を含む名前。
                番号を複数持つ要素は ``|plane|planeShape.cv[1][2]`` のような名前
                (周期曲面で重なっているCVは、先頭側の番号で表す)。
        """
        ...
    @staticmethod
    def _from_api(path: om2.MDagPath, component: om2.MObject) -> list[Component]:
        """OpenMayaのコンポーネントを、要素1つずつのオブジェクトに分ける。

        番号を個別に指定したコンポーネントは、getElements()の順に並べる。
        全要素を指す(complete)コンポーネントは、今のShapeの全番号を使う。
        どのオブジェクトも同じShapeのオブジェクトを共有し、座標は取得しない。

        Args:
            path (MDagPath): コンポーネントを持つShapeの、インスタンスのパス。
            component (MObject): Meshの頂点/エッジ/フェース/UV/頂点フェース、NurbsCurveのCV、
                NurbsSurfaceのCV、またはLatticeの点。

        Returns:
            list[Component]: 新しく作った、要素1つずつのオブジェクトのリスト。completeの場合は番号0から順に並ぶ。

        Raises:
            TypeError: 対応していないコンポーネントの種類、またはShapeの型の場合。
            IndexError: 個別に指定した番号が、今のShapeの範囲の外にある場合。
            RuntimeError: コンポーネントを持つShapeを見つけられない、または使えない場合。
        """
        ...
    @staticmethod
    def _resolve_input(value: str | Component | tuple) -> Component:
        """コンポーネント名・Componentのオブジェクト・APIの組から、要素1つのオブジェクトを得る。

        - Componentのオブジェクトは、確かめ直さずにそのまま返す。
        - 文字列は、MSelectionListで探す。
        - APIの組は、番号が1つのコンポーネントかと、要素の数を確かめてから分ける。

        要素が1つでないと分かった入力は、分ける前に例外にする。分けた後も、1つであることを確かめる。

        Args:
            value (str | Component | tuple): コンポーネント名、Componentのオブジェクト、または
                (MDagPath, MObject)。:meth:`_from_api` が分けられる種類を扱う。

        Returns:
            Component: 具体的なクラスのオブジェクト。Componentを渡した場合以外は、新しく作ったオブジェクト。

        Raises:
            TypeError: 入力の型、またはコンポーネントの種類に対応していない場合。
            ValueError: 空文字列を指定した場合、または指す要素が1つでない場合。
            IndexError: 個別に指定した番号が、今のShapeの範囲の外にある場合。
            RuntimeError: 名前やコンポーネントを持つShapeを見つけられない場合。
        """
        ...
    def _require_valid(self) -> None:
        """今のシェイプの型と番号を確かめ直す。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 対応しないシェイプ型の場合。
            IndexError: 番号が現在の要素数の範囲外の場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    @classmethod
    def _element_count(cls, shape: Shape) -> int:
        """シェイプが今持っている、この種類の要素の数を返す。

        Args:
            shape (Shape): 型を確かめてあるシェイプ。

        Returns:
            int: 要素の数。基底では ``count_attribute`` のシェイプのメソッドを呼ぶ。
                番号を複数持つ種類は、このメソッドを上書きする。
        """
        ...
    @classmethod
    def _multi_indices(cls, shape: Shape, flat_indices: Sequence[int], for_command: bool = ...) -> list[tuple[int, ...]]:
        """通し番号を、複数の番号の並びに変える。番号を複数持つ種類(``index_size`` が2以上)が上書きする。

        Args:
            shape (Shape): 型を確かめてあるシェイプ。
            flat_indices (Sequence[int]): 通し番号。
            for_command (bool): Trueなら、cmdsの名前に使う番号にする。

        Returns:
            list[tuple[int, ...]]: 要素ごとの複数の番号。基底では、番号1つのtuple。
        """
        ...
    @classmethod
    def _flat_indices(cls, shape: Shape, multi_indices: Sequence[Sequence[int]]) -> list[int]:
        """複数の番号の並びを、通し番号に変える。番号を複数持つ種類(``index_size`` が2以上)が上書きする。

        Args:
            shape (Shape): 型を確かめてあるシェイプ。
            multi_indices (Sequence[Sequence[int]]): 要素ごとの複数の番号。

        Returns:
            list[int]: 通し番号。基底では、先頭の番号。
        """
        ...
    @staticmethod
    def _require_shape(shape: Shape, shape_type: str | None) -> None:
        """シェイプが削除されていないかと、型を確かめる。

        要素の数は、必要になったときに呼び出し側で調べる。

        Args:
            shape (Shape): 確かめるシェイプ。
            shape_type (str | None): 必要なMayaのシェイプの型。基底クラスのNoneは、どのシェイプとも一致しない。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: shapeがシェイプのオブジェクトでない場合、または型が違う場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    @staticmethod
    def _require_index_range(index: int, count: int) -> None:
        """番号が要素数の範囲の中にあるか確かめる。

        Args:
            index (int): 整数に直してあるコンポーネントの番号。
            count (int): その呼び出しの中で調べた、今の要素数。

        Returns:
            None: 値を返さない。

        Raises:
            IndexError: 番号が範囲外の場合。
        """
        ...
_COMPONENT_INIT: Any
_COMPONENT_REQUIRE_VALID: Any
_COMPONENT_INDEX: Any
_COMPONENT_SHAPE: Any
_COMPONENT_VALIDATE_SHAPE: Any
_COMPONENT_REQUIRE_INDEX_RANGE: Any


class Components:
    """同じシェイプにある、同じ種類のコンポーネントの集まりを表すクラス。

    Mayaでの番号を、初めて出てきた順に、重なりを除いたtupleで持つ。
    Verticesなどの具体的なクラスが、1つずつの取り出しとまとめての操作を受け持つ。

    - Shapeのオブジェクトを共有し、番号の並びは作ったときに決まる。
    - 形状を編集して要素が増えたり減ったりしても、自動ではついていかない。
      トポロジーを変えた後に同じ要素を指すとも限らない。
    - ``[]`` で指定するのは、この集まりの中での位置で、Mayaでの番号ではない。
    - ``+`` (同じシェイプ・同じ種類どうし)・``==``・``in``・:meth:`sort` が使える。
    - Pythonのlistと同じ名前の ``append``・``extend``・``insert``・``remove``・``pop``・``index``・``count``・``clear``・``reverse`` と、
      ``del``・``+=`` も使える。足せるのは同じシェイプ・同じ種類のコンポーネントで、すでにある要素は足さない。
      形状は変えず、この集まりが持つ番号の並びだけを変える。
      ``==`` を定義しているので、listと同じくハッシュ値を持たない(dictのキーやsetの要素にできない)。

    Examples:
        >>> import mlib
        >>> shape = mlib.getNode("pCubeShape1")
        >>> vertices = shape.getVertices([0, 1, 2])
        >>> vertices.append(shape.getVertices([5])[0])
        >>> vertices.getNames(compact=True)
    """
    def __iter__(self) -> Iterator[Component]: ...
    @overload
    def __getitem__(self, index: int) -> Component: ...
    @overload
    def __getitem__(self, index: slice) -> Components: ...
    component_class: Any
    __hash__: None
    _shape: 'Shape'
    _indices: Tuple[int, ...]
    def __init__(self, shape: Shape, indices: Iterable[int | Sequence[int]] | None = ...) -> None:
        """指定した番号を確かめて、コンポーネントの集まりを作る。

        番号は並べ替えず、初めて出てきた順のまま、重なりを除いて変更できないtupleに入れる。
        list・tuple・range以外の反復可能な入力や、独自の__index__を持つ番号は、
        要素1つのオブジェクトを1つずつ作って確かめる。拡張側の検査や途中の例外を省かないためである。

        Args:
            shape (Shape): このクラスに対応するShapeのオブジェクト。同じオブジェクトをそのまま持つ。
            indices (Iterable[int | Sequence[int]] | None): Mayaでの番号。Noneなら、作った時点の全要素を番号の小さい順に持つ。
                空の並びなら空の集まりになる。各番号は__index__を持つ値で、boolと負の数は受け付けない。
                番号を複数持つ要素では、通し番号と複数の番号を混ぜて渡せる(持つのは通し番号)。既定はNone。

        Raises:
            TypeError: シェイプの型、または番号の型が合わない場合。
            ValueError: 番号を複数持つ要素で、複数の番号の数が違う場合。
            IndexError: どれかの番号が、今の要素数の範囲の外にある場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def __len__(self) -> int:
        """持っている番号の数を返す。

        Returns:
            int: 作ったときに決まった数。今のShapeの要素数や、Shapeが削除されていないかは調べない。
        """
        ...
    def __repr__(self) -> str:
        """デバッグ用に、型名と、範囲にまとめたコンポーネント名を表す文字列を返す。

        持っている順で1ずつ続く番号は、``[start:end]`` にまとめる。
        シェイプは、ほかと区別できる一番短い名前で表す。
        まとめた名前が ``_REPR_LIMIT`` 個より多い場合は先頭だけを表示し、数を付ける。

        Returns:
            str: ``CVs('curveShape.cv[0:7]')`` や ``Vertices('boxShape.vtx[0:2]', 'boxShape.vtx[5]')`` のような文字列。
                多い場合は ``Vertices('boxShape.vtx[0]', ..., count=120)``、空なら
                ``Vertices('boxShape', count=0)``、無効なら ``<Vertices invalid>``。
        """
        ...
    def __delitem__(self, index: int | slice):
        """位置の要素を取り除く。形状は変えない。

        Args:
            index (int | slice): この集まりの中での位置。

        Raises:
            IndexError: 位置が範囲の外の場合。
        """
        ...
    def __eq__(self, other: Components | list | tuple) -> bool:
        """同じシェイプ・同じ種類で、番号の並びも同じか比べる。

        list・tupleと比べるときは、同じ位置にあるコンポーネントどうしを ``==`` で比べる。

        Args:
            other (Components | list | tuple): 比べる相手。

        Returns:
            bool: 等しければTrue。対応していない型ならNotImplemented。
        """
        ...
    def __getattr__(self, name: str) -> Callable[..., list]:
        """要素1つのコンポーネントのメソッドを、全要素に対して呼ぶ関数として取得する。

        この集まりに無い公開メソッドの名前を使うと、次のような関数を返す。

        - 持っている順に、各要素(``component_class``)の同じ名前のメソッドを同じ引数で呼ぶ。
        - 戻り値を、持っている順のリストにして返す。
        - ふだんは1回のUndoで戻せるようにまとめる。``fast=True`` はそのまま各メソッドへ渡し、Undoはまとめない。
        - 途中の要素で失敗しても、それまでの変更は自動では元に戻さない。

        Args:
            name (str): 要素1つのコンポーネントの公開メソッドの名前。

        Returns:
            Callable[..., list]: 各要素のメソッドを呼び、戻り値を持っている順のリストで返す関数。

        Raises:
            AttributeError: 名前が ``_`` で始まる場合、または ``component_class`` に無いメソッドの名前の場合。
        """
        ...
    def __add__(self, other: Components | list | tuple) -> Components:
        """同じシェイプ・同じ種類の要素を後ろへつないだ、新しい集まりを返す。

        作るときと同じく、初めて出てきた順を保ち、重なった番号は除く。

        Args:
            other (Components | list | tuple): 同じシェイプ・同じ種類の集まり、または
                要素1つのコンポーネントの並び。

        Returns:
            Components: 左辺と同じクラスの新しい集まり。自身と相手は変更しない。

        Raises:
            TypeError: シェイプまたはコンポーネントの種類が異なる要素を含む場合。
            IndexError: 番号が現在の要素数の範囲外の場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def __radd__(self, other: list | tuple) -> Components:
        """左辺がlist・tupleのときに、つないだ新しい集まりを返す。

        Args:
            other (list | tuple): 前へつなぐ、同じシェイプ・同じ種類のコンポーネントの並び。

        Returns:
            Components: 右辺(自身)と同じクラスの新しい集まり。

        Raises:
            TypeError: シェイプまたはコンポーネントの種類が異なる要素を含む場合。
            IndexError: 番号が現在の要素数の範囲外の場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def __iadd__(self, other: Components | Iterable[Component]) -> Components:
        """``+=`` で、後ろへ要素を足す(:meth:`extend` と同じ)。

        Args:
            other (Components | Iterable[Component]): 足す要素。

        Returns:
            Components: 自身。

        Raises:
            TypeError: シェイプまたはコンポーネントの種類が異なる要素を含む場合。
        """
        ...
    def __contains__(self, value: Component) -> bool:
        """コンポーネントを要素として持っているかを返す。

        Args:
            value (Component): 調べるコンポーネント。

        Returns:
            bool: 持っていればTrue。シェイプや種類の違うもの、コンポーネント以外はFalse。
        """
        ...
    @property
    def shape(self) -> Shape:
        """Shape: この集まりを持つシェイプ。

        作ったときに渡したのと同じオブジェクト。コピーは作らず、まだ有効かも調べ直さない。
        """
        ...
    @property
    def indices(self) -> tuple[int, ...]:
        """tuple[int, ...]: 持っているMayaでの番号(変更できないtuple)。

        初めて出てきた順に並び、重なりを除いた番号。持っているtupleそのものを返し、
        コピーは作らない。今の範囲の中にあるかも調べ直さない。カーブのCVはOpenMayaの番号で持つ。
        """
        ...
    def sort(self, *, key: Callable[[Component], object] | None = ..., reverse: bool = ...) -> None:
        """番号の並びをその場で並べ替える。

        ``key`` を省略したときは、Mayaでの番号の順にする。
        ``key`` を渡すと、要素1つのコンポーネント(``__iter__`` と同じく新しく作ったもの)を引数にして呼ぶ。
        並べ替えるのはこの集まりの番号の並びだけで、スライスや ``+`` で作った別の集まりの順は変わらない
        (シェイプのオブジェクトは共有している)。

        Args:
            key (Callable[[Component], object] | None): 各要素から、比べるための値を返す関数。
                NoneならMayaでの番号で比べる。既定はNone。
            reverse (bool): Trueなら大きい順にする。既定はFalse。

        Returns:
            None: 値を返さない。新しい集まりは作らない。

        Raises:
            TypeError: keyが呼び出せない、またはreverseがbool以外の場合。
            IndexError: keyを指定し、番号が現在の要素数の範囲外の場合。
            RuntimeError: keyを指定し、シェイプが無効な場合。
        """
        ...
    def append(self, value: Component) -> None:
        """後ろへコンポーネントを1つ足す。

        すでに持っている要素なら何もしない。

        Args:
            value (Component): 同じシェイプ・同じ種類のコンポーネント。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: シェイプまたはコンポーネントの種類が異なる場合。
        """
        ...
    def extend(self, values: Components | Iterable[Component]) -> None:
        """後ろへコンポーネントの並びを足す。

        すでに持っている要素は足さない。
        すべての値を確かめてから足すので、例外が起きたときは何も変わらない。

        Args:
            values (Components | Iterable[Component]): 同じシェイプ・同じ種類の集まり、またはコンポーネントの並び。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: シェイプまたはコンポーネントの種類が異なる要素を含む場合。
        """
        ...
    def insert(self, index: int, value: Component) -> None:
        """位置へコンポーネントを1つ入れる。

        すでに持っている要素なら何もしない。

        Args:
            index (int): この集まりの中での位置(Pythonのlistと同じ)。
            value (Component): 同じシェイプ・同じ種類のコンポーネント。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: シェイプまたはコンポーネントの種類が異なる場合。
        """
        ...
    def remove(self, value: Component) -> None:
        """コンポーネントを1つ取り除く。

        形状は変えない。

        Args:
            value (Component): 取り除くコンポーネント。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: その要素を持っていない場合。
        """
        ...
    def pop(self, index: int = ...) -> Component:
        """位置の要素を取り除いて返す。

        形状は変えない。

        Args:
            index (int): この集まりの中での位置。既定は最後の要素。

        Returns:
            Component: 取り除いたコンポーネント。

        Raises:
            TypeError: indexが整数でない場合、またはシェイプの型が合わない場合。
            IndexError: 要素が無い場合、位置が範囲の外の場合、またはMayaでの番号が今の範囲の外にある場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def index(self, value: Component, start: int = ..., stop: int | None = ...) -> int:
        """コンポーネントの、この集まりの中での位置を返す(Mayaでの番号ではない)。

        Args:
            value (Component): 探すコンポーネント。
            start (int): 探し始める位置。既定は0。
            stop (int | None): 探し終える位置(この位置は含まない)。Noneなら最後まで。既定はNone。

        Returns:
            int: この集まりの中での位置。

        Raises:
            TypeError: start・stopが整数でない場合(stopはNoneも可)。
            ValueError: その範囲に要素が無い場合。
        """
        ...
    def count(self, value: Component) -> int:
        """コンポーネントを持っている数を返す。

        同じ要素は1つしか持たないので、0か1になる。

        Args:
            value (Component): 数えるコンポーネント。

        Returns:
            int: 持っていれば1、無ければ0。
        """
        ...
    def clear(self) -> None:
        """要素をすべて取り除く。

        形状は変えない。

        Returns:
            None: 値を返さない。
        """
        ...
    def reverse(self) -> None:
        """要素の並びを、その場で逆にする。

        Returns:
            None: 値を返さない。
        """
        ...
    def getNames(self, *, full: bool = ..., compact: bool = ..., removeNamespace: bool = ...) -> list[str]:
        """持っている順に、コンポーネント名を取得する。

        既定では、``cmds.ls(flatten=True)`` と同じ最短の名前を、要素ごとに返す。
        シェイプの部分は、Mayaが選ぶ最短の一意な名前になる(シェイプが1つだけのTransformなら ``cube.vtx[3]``
        のようにTransformの名前)。全部の番号を、まとめて1回だけ確かめ直す。

        - ``full=True``: シェイプの部分を完全パスにする(``|cube|cubeShape.vtx[3]``)。
        - ``compact=True``: 続いている番号を範囲にまとめる。たくさんの要素を ``maya.cmds`` へ渡すときに使う
          (``mlib.select`` などは ``full=True, compact=True`` を使っている)。番号は並べ替えず、持っている順で1ずつ続く区間だけをまとめる。
          たとえば番号 ``[0, 1, 2, 5, 3]`` は ``vtx[0:2]``・``vtx[5]``・``vtx[3]`` になる。
          カーブのCVと、番号を複数持つ要素(曲面のCV・ラティスの点・頂点フェース)は範囲にまとめず、要素ごとの名前を返す。

        Args:
            full (bool): Trueなら完全パスの名前にする。removeNamespaceとは同時に指定できない。既定はFalse(最短の名前)。
            compact (bool): Trueなら、続いている番号を範囲にまとめる。既定はFalse(要素ごとの名前)。
            removeNamespace (bool): Trueなら、シェイプの部分のネームスペースを取り除く(:meth:`Component.getName` と同じ)。既定はFalse。

        Returns:
            list[str]: ``cube.vtx[3]`` のような名前。``full=True`` なら ``|cube|cubeShape.vtx[3]``、
                ``compact=True`` なら ``cube.vtx[0:2]`` のような名前。番号を複数持つ要素は ``plane.cv[1][2]`` のような名前。
                空の集まりなら空リスト。

        Raises:
            TypeError: full・compact・removeNamespaceがboolでない場合、fullとremoveNamespaceを両方Trueにした場合、
                または対応しないシェイプ型の場合。
            IndexError: いずれかの番号が範囲外の場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def isValid(self) -> bool:
        """この集まりが今も使えるか調べる。

        シェイプが削除されていないか、種類が合うか、全部の番号が今の範囲の中にあるかを調べる。

        Returns:
            bool: 全部の番号の要素を使えればTrue。空の集まりでも、シェイプが残っていて種類が合えばTrue。

        Note:
            トポロジーを変えた前後で、同じ要素を指すとは限らない。
            UVは、現在のUVセットの番号の範囲を使う。
        """
        ...
    def isComplete(self) -> bool:
        """シェイプが今持っている、この種類の要素をすべて持っているか調べる。

        並び順は問わない。``cmds.ls(..., flatten=True)`` で得られる全要素(``vtx[*]`` など)と同じ集まりかを調べる。

        Returns:
            bool: 全要素を持っていればTrue。要素が0個のシェイプで、空の集まりの場合もTrue。

        Raises:
            TypeError: 対応していないシェイプの型の場合。
            IndexError: トポロジーを変えたことで、持っている番号が範囲の外になった場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def _matching_indices(self, other: Components | list | tuple) -> tuple[int, ...]:
        """つなぐ相手が同じシェイプ・同じ種類であることを確かめて、その番号の並びを取り出す。

        Args:
            other (Components | list | tuple): つなぐ相手。

        Returns:
            tuple[int, ...]: 相手の番号を、相手が持っている順に並べたもの。

        Raises:
            TypeError: シェイプまたはコンポーネントの種類が異なる場合。
        """
        ...
    def _has_standard_component(self, component_class: type | None = ...) -> bool:
        """要素1つのクラスが、作成・確認・番号の取得を標準のまま使っているか調べる。

        Args:
            component_class (type | None): 調べる要素1つのクラス。Noneなら自身の要素のクラス。

        Returns:
            bool: 利用側の派生クラスでなく、処理も差し替えられていなければTrue。
        """
        ...
    def _has_standard_shape(self, component_class: type | None = ...) -> bool:
        """シェイプが標準のクラスのままか調べる。

        利用側がシェイプを派生させて、要素数の取得を変えている場合に、それを保つために使う。

        Args:
            component_class (type | None): 要素数を調べる、要素1つのクラス。Noneなら自身の要素のクラス。

        Returns:
            bool: MeshまたはNurbsCurveそのもので、要素数の取得も差し替えられていなければTrue。
        """
        ...
    def _uses_standard_iteration(self, component_class: type) -> bool:
        """まとめての取得を使ってよいか調べる。

        要素1つのクラスや反復が拡張されていない場合だけ、まとめての取得を使う。

        Args:
            component_class (type): その操作の標準の、要素1つのクラス。

        Returns:
            bool: 要素1つのクラス・反復・シェイプがすべて標準の実装ならTrue。
        """
        ...
    def _uses_standard_vertices(self) -> bool:
        """途中で作る頂点の集まりについても、作成と反復が標準のままか調べる。

        Returns:
            bool: 利用側がVertices/Vertexを差し替えていなければTrue。
        """
        ...
    def _mesh_vertex_indices(self, count_name: str, vertices_method: str) -> list[int]:
        """今のメッシュから、各要素につながる頂点の番号を集める。

        Args:
            count_name (str): コンポーネントの数を返す、MFnMeshのプロパティ名。
            vertices_method (str): 要素の頂点番号を返す、MFnMeshのメソッド名。

        Returns:
            list[int]: 頂点の番号。持っている順に、つながりの順を保って並ぶ。重なりは、呼び出し元のVerticesが除く。
        """
        ...
    def _full_names(self, compact: bool) -> list[str]:
        """完全パスのコンポーネント名を、持っている順に返す。全部の番号を、まとめて1回だけ確かめ直す。

        cmdsへ渡す番号が持っている番号と違う種類(カーブのCV)は、このメソッドを上書きする。

        Args:
            compact (bool): Trueなら、持っている順で1ずつ続く番号を ``[start:end]`` にまとめる。
                番号を複数持つ要素はまとめない。

        Returns:
            list[str]: ``|cube|cubeShape.vtx[3]`` や ``|cube|cubeShape.vtx[0:2]`` のような名前。

        Raises:
            TypeError: 対応しないシェイプ型の場合。
            IndexError: いずれかの番号が範囲外の場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def _name_prefix(self) -> str:
        """全部の番号をまとめて確かめ直し、``<シェイプの完全パス>.<種類>`` を返す。

        Returns:
            str: ``|cube|cubeShape.vtx`` のような接頭辞。

        Raises:
            TypeError: 対応しないシェイプ型の場合。
            IndexError: いずれかの番号が現在の要素数の範囲外の場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    def _repr_indices(self) -> Sequence[int]:
        """reprに表示する番号を、持っている順で返す。カーブのCVは、cmdsで使う番号に直す。

        Returns:
            Sequence[int]: 表示用の番号列。
        """
        ...
    def _require_valid(self):
        """シェイプと、持っている番号をまとめて確かめる。

        名前や、要素1つのオブジェクトは作らない。

        Raises:
            TypeError: シェイプの型が違う場合。
            IndexError: トポロジーを変えたことで、番号が範囲の外になった場合。
            RuntimeError: シェイプが無効な場合。
        """
        ...
    @staticmethod
    def _range_name(prefix: str, start: int, end: int) -> str:
        """範囲指定のコンポーネント名を作る。

        Args:
            prefix (str): ``<シェイプの完全パス>.<種類>``。
            start (int): 先頭の番号。
            end (int): 末尾の番号。先頭と同じなら1つだけの名前にする。

        Returns:
            str: ``prefix[start]`` または ``prefix[start:end]``。
        """
        ...
    def getName(self, *, full: bool = ..., removeNamespace: bool = ...) -> list[str]:
        """各要素の :meth:`~mlib.components.component.Component.getName` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getMultiIndex(self) -> list[tuple[int, ...]]:
        """各要素の :meth:`~mlib.components.component.Component.getMultiIndex` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def asString(self) -> list[str]:
        """各要素の :meth:`~mlib.core.object.Object.asString` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
_COMPONENTS_INIT: Any
_COMPONENTS_ITER: Any
