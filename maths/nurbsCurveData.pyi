# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""Mayaがnurbs curveのデータのアトリビュートに保存する、カーブの形の値。"""

from collections.abc import Mapping
import maya.api.OpenMaya as om2
from ..util import _checked_tolerance, _finite, _finite_vector
from .vector import Vector, _vector_of
from typing import Iterable, Literal

_TOLERANCE: float
_FORMS: tuple

def _degree_of(value: int) -> int:
    """次数を確かめる。

    Args:
        value (int): 次数。

    Returns:
        int: 1以上の整数。

    Raises:
        TypeError: 整数でない場合(boolを含む)。
        ValueError: 1より小さい場合。
    """
    ...

def _form_of(value: str) -> str:
    """カーブの形の名前を確かめる。

    Args:
        value (str): ``"open"``・``"closed"``・``"periodic"``。大文字も受け付ける。

    Returns:
        str: 小文字の名前。

    Raises:
        TypeError: 文字列でない場合。
        ValueError: 対応していない名前の場合。
    """
    ...

def _dimension_of(value: int) -> int:
    """次元を確かめる。

    Args:
        value (int): 2か3。

    Returns:
        int: 次元。

    Raises:
        TypeError: 整数でない場合(boolを含む)。
        ValueError: 2・3でない場合。
    """
    ...

def _numbers(values: Iterable[float], name: str) -> tuple[float, ...]:
    """有限な数の並びをfloatのtupleにする。

    Args:
        values (Iterable[float]): 数の並び。
        name (str): 例外メッセージに使う名前。

    Returns:
        tuple[float, ...]: floatのtuple。

    Raises:
        TypeError: 数の並びでない場合(文字列を含む)。
        ValueError: NaN・無限大の値がある場合。
    """
    ...

def _points(values: Iterable[Iterable[float] | om2.MVector | om2.MPoint]) -> tuple[tuple[float, float, float], ...]:
    """CVの並びを、3成分のtupleの並びにする。

    Args:
        values (Iterable[Iterable[float] | om2.MVector | om2.MPoint]): CVの位置。2成分ならzを0にする。MPointはxyzだけを使う。

    Returns:
        tuple[tuple[float, float, float], ...]: CVの位置。

    Raises:
        TypeError: 数の並びの並びでない場合。
        ValueError: 成分の数が2・3でない場合、またはNaN・無限大の成分がある場合。
    """
    ...

def _default_knots(degree: int, form: str, count: int) -> tuple[float, ...]:
    """Mayaが作るカーブと同じ、一様なノットを作る。

    openとclosedは両端に次数の数だけ同じ値を並べる(0〜スパン数)。periodicは ``-(degree-1)`` から1ずつ増やす
    (``cmds.circle`` が作るカーブと同じ)。

    Args:
        degree (int): 次数。
        form (str): カーブの形。
        count (int): CVの数。

    Returns:
        tuple[float, ...]: CVの数+次数-1個のノット。CVが次数以下なら空。
    """
    ...

def _tags(value: Mapping[str, Iterable[str]]) -> tuple[tuple[str, tuple[str, ...]], ...]:
    """コンポーネントタグの指定を、名前とコンポーネントのtupleの並びにする。

    Args:
        value (Mapping[str, Iterable[str]]): タグの名前からコンポーネントの並びへの辞書。

    Returns:
        tuple[tuple[str, tuple[str, ...]], ...]: 辞書の順の(名前, コンポーネント)。

    Raises:
        TypeError: 辞書でない場合、名前が文字列でない場合、またはコンポーネントが文字列の並びでない場合。
    """
    ...


class NurbsCurveData:
    """Mayaがnurbs curveのデータのアトリビュートに保存する、カーブの形(次数・形・ノット・CV)の値。

    nurbsCurveの ``cached``・``create``・``local``・``worldSpace``、curveInfoの ``inputCurve`` などが持つ値で、
    :class:`~mlib.plugs.nurbsCurvePlug.NurbsCurvePlug` の ``get()`` で読み、``set()`` へ渡すと
    ``cmds.setAttr(type="nurbsCurve")`` の1回で書ける(Undoできる)。コントロールの形を別のカーブへ写すときなどに使う。

    値はMayaがファイルへ書く値のまま持つ(距離はcm。有理のカーブのCVの位置とウェイトも、Mayaが書く値のまま)。
    シーンには触れない。``closed`` の形で書いたときは、CVの位置によってMayaが ``open``・``periodic`` に直すことがある。

    プロパティで取得した値は複製なので、書き換えても自身は変わらない。書き換えるときはプロパティへ代入する。
    CVの数とノットの数がそろっているかは、:class:`NurbsCurvePlug` へ書くときに確かめる。
    ハッシュはできない(dictのキーやsetの要素にできない)。``==`` は、すべての値が完全に一致するかを比べる。

    Examples:
        >>> import mlib
        >>> data = mlib.NurbsCurveData(degree=1, cvs=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (1.0, 1.0, 0.0)])
        >>> data.knots
        [0.0, 1.0, 2.0]
        >>> shape = mlib.createCurve([(0.0, 0.0, 0.0), (0.0, 1.0, 0.0)], degree=1)
        >>> shape.getPlug("cached").set(data)
        >>> other = mlib.createCurve([(0.0, 0.0, 0.0), (0.0, 0.0, 1.0)], degree=1)
        >>> other.getPlug("cached").set(shape.getPlug("local").get())
    """
    __slots__: tuple
    __hash__: None
    def __init__(self, value: NurbsCurveData | None = ..., *, degree: int | None = ..., form: Literal["open", "closed", "periodic", "OPEN", "CLOSED", "PERIODIC"] | None = ..., cvs: Iterable[Iterable[float]] | None = ..., knots: Iterable[float] | None = ..., weights: Iterable[float] | None = ..., dimension: int | None = ..., componentTags: Mapping[str, Iterable[str]] | None = ...) -> None:
        """コピー元の値、またはそれぞれの成分から値を設定する。

        valueを写したあとに、指定した成分で上書きする。knotsを省き、ほかの成分(degree・form・cvs)を指定したときは、
        一様なノットを作り直す(openとclosedは両端に次数の数だけ同じ値を並べ、periodicは ``-(degree-1)`` から1ずつ増やす)。

        Args:
            value (NurbsCurveData | None): コピー元。Noneなら、CVの無い次数3のopenのカーブ。既定はNone。
            degree (int | None): 次数。1以上。既定はNone。
            form (Literal["open", "closed", "periodic", "OPEN", "CLOSED", "PERIODIC"] | None): カーブの形。既定はNone。
            cvs (Iterable[Iterable[float]] | None): CVの位置(cm)。2成分ならzを0にする。既定はNone。
            knots (Iterable[float] | None): ノット。CVの数+次数-1個。既定はNone。
            weights (Iterable[float] | None): 有理のカーブのCVのウェイト。既定はNoneで、valueの値(valueが無ければ有理でない)。
                有理でないカーブにするときは、作ってから :attr:`weights` へNoneを代入する。
            dimension (int | None): 次元。2か3。既定はNone(valueが無ければ3)。
            componentTags (Mapping[str, Iterable[str]] | None): コンポーネントタグ(名前と ``cv[0]`` などのコンポーネント)。
                既定はNoneで、valueの値(valueが無ければ空)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 成分の型が違う場合(degree・dimensionがboolを含む整数でない、formが文字列でない、
                cvs・knots・weightsが数の並びでない場合、componentTagsが文字列の辞書でない場合)、
                またはvalueがNurbsCurveDataでもNoneでもない場合。
            ValueError: degreeが1より小さい場合、formが対応していない名前の場合、dimensionが2・3でない場合、
                CVの成分の数が2・3でない場合、またはNaN・無限大の値がある場合。
        """
        ...
    def __eq__(self, other: object) -> bool:
        """すべての値が完全に一致するかを比べる。

        Args:
            other (object): 比べる相手。

        Returns:
            bool: NurbsCurveDataで、すべての値が一致すればTrue。違う型はNotImplemented。
        """
        ...
    def __ne__(self, other: object) -> bool:
        """:meth:`__eq__` の逆を返す。

        Args:
            other (object): 比べる相手。

        Returns:
            bool: 値が1つでも違えばTrue。違う型はNotImplemented。
        """
        ...
    def __repr__(self) -> str:
        """主な値を、読める形の文字列にする。

        Returns:
            str: 次数・形・CVの数・有理か・次元を並べた文字列。
        """
        ...
    @property
    def degree(self) -> int:
        """int: 次数。

        1以上。boolを含む整数でない値の代入はTypeError、1より小さい値はValueError。
        """
        ...
    @degree.setter
    def degree(self, value): ...
    @property
    def form(self) -> str:
        """str: カーブの形。

        ``"open"``・``"closed"``・``"periodic"`` のどれか。
        大文字の名前も代入でき、小文字にして持つ。文字列でない値はTypeError、対応していない名前はValueError。
        """
        ...
    @form.setter
    def form(self, value): ...
    @property
    def cvs(self) -> list[Vector]:
        """list[Vector]: CVの位置(cm)の複製。

        2成分の位置を代入するとzを0にする。数の並びの並びでない値はTypeError、成分の数が2・3でないか
        NaN・無限大を含む値はValueError。
        """
        ...
    @cvs.setter
    def cvs(self, value): ...
    @property
    def knots(self) -> list[float]:
        """list[float]: ノットの複製。

        CVの数+次数-1個。
        数の並びでない値の代入はTypeError、NaN・無限大を含む値はValueError。
        """
        ...
    @knots.setter
    def knots(self, value): ...
    @property
    def weights(self) -> list[float] | None:
        """list[float] | None: 有理のカーブのCVのウェイトの複製。

        有理でなければNone。
        Noneを代入すると有理でないカーブにする。数の並びでない値の代入はTypeError、NaN・無限大を含む値はValueError。
        """
        ...
    @weights.setter
    def weights(self, value): ...
    @property
    def dimension(self) -> int:
        """int: 次元。

        2か3(2ならMayaはCVのzを持たない)。
        boolを含む整数でない値の代入はTypeError、2・3でない値はValueError。
        """
        ...
    @dimension.setter
    def dimension(self, value): ...
    @property
    def componentTags(self) -> dict[str, list[str]]:
        """dict[str, list[str]]: コンポーネントタグの複製。

        タグの名前から、``cv[0]``・``cv[2:4]`` のようなコンポーネントの並びへの辞書。Mayaが書く順に並ぶ。
        Maya 2022以降のカーブは、デフォーマーの対象を選ぶタグを形のデータの中に持つ。
        文字列から文字列の並びへの辞書でない値の代入はTypeError。
        """
        ...
    @componentTags.setter
    def componentTags(self, value): ...
    @property
    def spans(self) -> int:
        """int: スパンの数(CVの数-次数)。

        CVが次数以下なら0以下。
        """
        ...
    def copy(self) -> NurbsCurveData:
        """同じ値を持つ、別のオブジェクトを作る。

        Returns:
            NurbsCurveData: 自身と同じ型の新しい値。
        """
        ...
    def isEquivalent(self, other: NurbsCurveData, tolerance: float = ...) -> bool:
        """すべての値が、許容差の中で一致するかを判定する。

        次数・形・次元・コンポーネントタグ・CVとノットとウェイトの数は、完全に一致することを求める。

        Args:
            other (NurbsCurveData): 比べる相手。
            tolerance (float): CV・ノット・ウェイトの成分ごとの許容差。0以上。既定は ``_TOLERANCE``。

        Returns:
            bool: 数が同じで、すべての成分の差がtolerance以下ならTrue。

        Raises:
            TypeError: otherがNurbsCurveDataでない、またはtoleranceが数値でない場合。
            ValueError: toleranceが負・有限でない場合。
        """
        ...
    def _key(self) -> tuple:
        """比べるための値の組を返す。

        Returns:
            tuple: 次数・形・次元・CV・ノット・ウェイト・コンポーネントタグ。
        """
        ...
    def _copy_from(self, source: NurbsCurveData):
        """別のNurbsCurveDataの値を写す。

        Args:
            source (NurbsCurveData): コピー元。
        """
        ...
    def _validate(self, name: str):
        """書き込む前に、成分の数がそろっているかを確かめる。

        Args:
            name (str): 例外メッセージに使う、書き込む先の名前。

        Raises:
            ValueError: CVが次数以下の場合、ノットの数がCVの数+次数-1でない場合、ノットが減っている場合、
                ウェイトの数がCVの数と違う場合、またはウェイトに0以下の値がある場合。
        """
        ...
    @classmethod
    def _from_tokens(cls, tokens: list[str]) -> NurbsCurveData:
        """Mayaがファイルへ書くnurbsCurveのデータの文字列(``-type "nurbsCurve"`` の後)から作る。

        並びは、次数・スパン数・形(0 open・1 closed・2 periodic)・有理か(yes/no)・次元、ノットの数とノット、
        CVの数と、CVごとの成分(次元の数。有理ならウェイトを足す)。そのあとに、コンポーネントタグがあれば
        ``"gtag"``・タグの数と、タグごとの名前・コンポーネントの数・コンポーネントが続く(引用符は外してあること)。

        Args:
            tokens (list[str]): 空白で区切った文字列。

        Returns:
            NurbsCurveData: 新しい値。

        Raises:
            ValueError: 数が足りない場合、または読めない値がある場合。
        """
        ...
    def _set_attr_arguments(self) -> list:
        """``cmds.setAttr(type="nurbsCurve")`` へ渡す引数を返す。

        Returns:
            list: 次数・スパン数・形の番号・有理か・次元・ノットのtuple・ノットの数・CVの数と、CVごとのtuple
                (次元の数の成分。有理ならウェイトを足す)。コンポーネントタグがあれば、``"gtag"``・タグの数と、
                タグごとの名前・コンポーネントの数・コンポーネントを足す。
        """
        ...
    def _tag_arguments(self) -> list:
        """コンポーネントタグを、``cmds.setAttr(type="nurbsCurve")`` の後ろに足す引数にする。

        Returns:
            list: タグが無ければ空。
        """
        ...
