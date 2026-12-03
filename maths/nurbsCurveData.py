"""Mayaがnurbs curveのデータのアトリビュートに保存する、カーブの形の値。"""

from collections.abc import Mapping

import maya.api.OpenMaya as om2

from ..util import _checked_tolerance, _finite, _finite_vector
from .vector import Vector, _vector_of

#: 2つの値を同じとみなす、既定の許容差。
_TOLERANCE = 1e-10
#: カーブの形の名前と、Mayaがファイルへ書く番号。
_FORMS = ("open", "closed", "periodic")


def _degree_of(value):
    """次数を確かめる。

    Args:
        value (int): 次数。

    Returns:
        int: 1以上の整数。

    Raises:
        TypeError: 整数でない場合(boolを含む)。
        ValueError: 1より小さい場合。
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"degreeは整数で指定してください: {value}")
    if value < 1:
        raise ValueError(f"degreeは1以上で指定してください: {value}")
    return value


def _form_of(value):
    """カーブの形の名前を確かめる。

    Args:
        value (str): ``"open"``・``"closed"``・``"periodic"``。大文字も受け付ける。

    Returns:
        str: 小文字の名前。

    Raises:
        TypeError: 文字列でない場合。
        ValueError: 対応していない名前の場合。
    """
    if not isinstance(value, str):
        raise TypeError(f"formは文字列で指定してください: {value}")
    name = value.lower()
    if name not in _FORMS:
        raise ValueError(f"formは'open'・'closed'・'periodic'で指定してください: {value}")
    return name


def _dimension_of(value):
    """次元を確かめる。

    Args:
        value (int): 2か3。

    Returns:
        int: 次元。

    Raises:
        TypeError: 整数でない場合(boolを含む)。
        ValueError: 2・3でない場合。
    """
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"dimensionは整数で指定してください: {value}")
    if value not in (2, 3):
        raise ValueError(f"dimensionは2か3で指定してください: {value}")
    return value


def _numbers(values, name):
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
    if isinstance(values, (str, bytes)):
        raise TypeError(f"{name}は数値の並びで指定してください")
    try:
        items = list(values)
    except TypeError:
        raise TypeError(f"{name}は数値の並びで指定してください") from None
    return tuple(_finite(item, name) for item in items)


def _points(values):
    """CVの並びを、3成分のtupleの並びにする。

    Args:
        values (Iterable[Iterable[float] | om2.MVector | om2.MPoint]): CVの位置。2成分ならzを0にする。MPointはxyzだけを使う。

    Returns:
        tuple[tuple[float, float, float], ...]: CVの位置。

    Raises:
        TypeError: 数の並びの並びでない場合。
        ValueError: 成分の数が2・3でない場合、またはNaN・無限大の成分がある場合。
    """
    if isinstance(values, (str, bytes)):
        raise TypeError("cvsは位置の並びで指定してください")
    try:
        items = list(values)
    except TypeError:
        raise TypeError("cvsは位置の並びで指定してください") from None
    points = []
    for item in items:
        if isinstance(item, (str, bytes)):
            raise TypeError("cvsの要素は数値の並びで指定してください")
        if isinstance(item, om2.MPoint):
            numbers = [item.x, item.y, item.z]
        else:
            try:
                numbers = list(item)
            except TypeError:
                raise TypeError("cvsの要素は数値の並びで指定してください") from None
        if len(numbers) == 2:
            numbers.append(0.0)
        points.append(_finite_vector(numbers, 3, "cvs"))
    return tuple(points)


def _default_knots(degree, form, count):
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
    spans = count - degree
    if spans < 1:
        return ()
    if form == "periodic":
        return tuple(float(value) for value in range(1 - degree, 1 - degree + count + degree - 1))
    return tuple([0.0] * (degree - 1) + [float(value) for value in range(spans + 1)] + [float(spans)] * (degree - 1))


def _tags(value):
    """コンポーネントタグの指定を、名前とコンポーネントのtupleの並びにする。

    Args:
        value (Mapping[str, Iterable[str]]): タグの名前からコンポーネントの並びへの辞書。

    Returns:
        tuple[tuple[str, tuple[str, ...]], ...]: 辞書の順の(名前, コンポーネント)。

    Raises:
        TypeError: 辞書でない場合、名前が文字列でない場合、またはコンポーネントが文字列の並びでない場合。
    """
    if not isinstance(value, Mapping):
        raise TypeError("componentTagsはタグの名前からコンポーネントの並びへの辞書で指定してください")
    tags = []
    for name, components in value.items():
        if not isinstance(name, str) or isinstance(components, str):
            raise TypeError(f"componentTagsは文字列から文字列の並びへの辞書で指定してください: {name}")
        items = tuple(components)
        if not all(isinstance(item, str) for item in items):
            raise TypeError(f"componentTagsのコンポーネントは文字列で指定してください: {name}")
        tags.append((name, items))
    return tuple(tags)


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

    __slots__ = ("_component_tags", "_cvs", "_degree", "_dimension", "_form", "_knots", "_weights")
    __hash__ = None

    def __init__(self, value=None, *, degree=None, form=None, cvs=None, knots=None, weights=None, dimension=None, componentTags=None):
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
        self._degree = 3
        self._form = "open"
        self._cvs = ()
        self._knots = ()
        self._weights = None
        self._dimension = 3
        self._component_tags = ()
        if isinstance(value, NurbsCurveData):
            self._copy_from(value)
        elif value is not None:
            raise TypeError(f"valueはNurbsCurveDataで指定してください: {type(value).__name__}")
        if degree is not None:
            self.degree = degree
        if form is not None:
            self.form = form
        if cvs is not None:
            self.cvs = cvs
        if weights is not None:
            self.weights = weights
        if dimension is not None:
            self.dimension = dimension
        if componentTags is not None:
            self.componentTags = componentTags
        if knots is not None:
            self.knots = knots
        elif degree is not None or form is not None or cvs is not None:
            self._knots = _default_knots(self._degree, self._form, len(self._cvs))

    def __eq__(self, other):
        """すべての値が完全に一致するかを比べる。

        Args:
            other (object): 比べる相手。

        Returns:
            bool: NurbsCurveDataで、すべての値が一致すればTrue。違う型はNotImplemented。
        """
        if not isinstance(other, NurbsCurveData):
            return NotImplemented
        return self._key() == other._key()

    def __ne__(self, other):
        """:meth:`__eq__` の逆を返す。

        Args:
            other (object): 比べる相手。

        Returns:
            bool: 値が1つでも違えばTrue。違う型はNotImplemented。
        """
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    def __repr__(self):
        """主な値を、読める形の文字列にする。

        Returns:
            str: 次数・形・CVの数・有理か・次元を並べた文字列。
        """
        return (
            f"{type(self).__name__}(degree={self._degree}, form={self._form!r}, cvs={len(self._cvs)}, "
            f"rational={self._weights is not None}, dimension={self._dimension})"
        )

    @property
    def degree(self):
        """int: 次数。

        1以上。boolを含む整数でない値の代入はTypeError、1より小さい値はValueError。
        """
        return self._degree

    @degree.setter
    def degree(self, value):
        self._degree = _degree_of(value)

    @property
    def form(self):
        """str: カーブの形。

        ``"open"``・``"closed"``・``"periodic"`` のどれか。
        大文字の名前も代入でき、小文字にして持つ。文字列でない値はTypeError、対応していない名前はValueError。
        """
        return self._form

    @form.setter
    def form(self, value):
        self._form = _form_of(value)

    @property
    def cvs(self):
        """list[Vector]: CVの位置(cm)の複製。

        2成分の位置を代入するとzを0にする。数の並びの並びでない値はTypeError、成分の数が2・3でないか
        NaN・無限大を含む値はValueError。
        """
        return [_vector_of(Vector, point) for point in self._cvs]

    @cvs.setter
    def cvs(self, value):
        self._cvs = _points(value)

    @property
    def knots(self):
        """list[float]: ノットの複製。

        CVの数+次数-1個。
        数の並びでない値の代入はTypeError、NaN・無限大を含む値はValueError。
        """
        return list(self._knots)

    @knots.setter
    def knots(self, value):
        self._knots = _numbers(value, "knots")

    @property
    def weights(self):
        """list[float] | None: 有理のカーブのCVのウェイトの複製。

        有理でなければNone。
        Noneを代入すると有理でないカーブにする。数の並びでない値の代入はTypeError、NaN・無限大を含む値はValueError。
        """
        return None if self._weights is None else list(self._weights)

    @weights.setter
    def weights(self, value):
        self._weights = None if value is None else _numbers(value, "weights")

    @property
    def dimension(self):
        """int: 次元。

        2か3(2ならMayaはCVのzを持たない)。
        boolを含む整数でない値の代入はTypeError、2・3でない値はValueError。
        """
        return self._dimension

    @dimension.setter
    def dimension(self, value):
        self._dimension = _dimension_of(value)

    @property
    def componentTags(self):
        """dict[str, list[str]]: コンポーネントタグの複製。

        タグの名前から、``cv[0]``・``cv[2:4]`` のようなコンポーネントの並びへの辞書。Mayaが書く順に並ぶ。
        Maya 2022以降のカーブは、デフォーマーの対象を選ぶタグを形のデータの中に持つ。
        文字列から文字列の並びへの辞書でない値の代入はTypeError。
        """
        return {name: list(components) for name, components in self._component_tags}

    @componentTags.setter
    def componentTags(self, value):
        self._component_tags = _tags(value)

    @property
    def spans(self):
        """int: スパンの数(CVの数-次数)。

        CVが次数以下なら0以下。
        """
        return len(self._cvs) - self._degree

    def copy(self):
        """同じ値を持つ、別のオブジェクトを作る。

        Returns:
            NurbsCurveData: 自身と同じ型の新しい値。
        """
        return type(self)(self)

    def isEquivalent(self, other, tolerance=_TOLERANCE):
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
        tolerance = _checked_tolerance(tolerance)
        if not isinstance(other, NurbsCurveData):
            raise TypeError("otherはNurbsCurveDataで指定してください")
        if (self._degree, self._form, self._dimension, self._component_tags) != (other._degree, other._form, other._dimension, other._component_tags):
            return False
        if len(self._cvs) != len(other._cvs) or len(self._knots) != len(other._knots):
            return False
        if (self._weights is None) != (other._weights is None):
            return False
        pairs = [(a, b) for left, right in zip(self._cvs, other._cvs) for a, b in zip(left, right)]
        pairs += list(zip(self._knots, other._knots))
        if self._weights is not None:
            if len(self._weights) != len(other._weights):
                return False
            pairs += list(zip(self._weights, other._weights))
        return all(abs(a - b) <= tolerance for a, b in pairs)

    def _key(self):
        """比べるための値の組を返す。

        Returns:
            tuple: 次数・形・次元・CV・ノット・ウェイト・コンポーネントタグ。
        """
        return (self._degree, self._form, self._dimension, self._cvs, self._knots, self._weights, self._component_tags)

    def _copy_from(self, source):
        """別のNurbsCurveDataの値を写す。

        Args:
            source (NurbsCurveData): コピー元。
        """
        for name in self.__slots__:
            setattr(self, name, getattr(source, name))

    def _validate(self, name):
        """書き込む前に、成分の数がそろっているかを確かめる。

        Args:
            name (str): 例外メッセージに使う、書き込む先の名前。

        Raises:
            ValueError: CVが次数以下の場合、ノットの数がCVの数+次数-1でない場合、ノットが減っている場合、
                ウェイトの数がCVの数と違う場合、またはウェイトに0以下の値がある場合。
        """
        count = len(self._cvs)
        if count <= self._degree:
            raise ValueError(f"CVは次数より多く指定してください(次数{self._degree}、CV{count}個): {name}")
        expected = count + self._degree - 1
        if len(self._knots) != expected:
            raise ValueError(f"ノットはCVの数+次数-1個({expected}個)で指定してください({len(self._knots)}個): {name}")
        if any(later < earlier for earlier, later in zip(self._knots, self._knots[1:])):
            raise ValueError(f"ノットは小さい順に並べてください: {name}")
        if self._weights is not None:
            if len(self._weights) != count:
                raise ValueError(f"weightsはCVと同じ数({count}個)で指定してください({len(self._weights)}個): {name}")
            if any(weight <= 0.0 for weight in self._weights):
                raise ValueError(f"weightsは0より大きい値で指定してください: {name}")

    @classmethod
    def _from_tokens(cls, tokens):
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
        try:
            degree, _spans, form = int(tokens[0]), int(tokens[1]), int(tokens[2])
            rational = tokens[3] == "yes"
            dimension = int(tokens[4])
            knot_count = int(tokens[5])
            knots = [float(token) for token in tokens[6 : 6 + knot_count]]
            index = 6 + knot_count
            count = int(tokens[index])
            index += 1
            size = dimension + (1 if rational else 0)
            numbers = [float(token) for token in tokens[index : index + count * size]]
            index += count * size
            tags = []
            if index < len(tokens) and tokens[index] == "gtag":
                index += 1
                for _ in range(int(tokens[index])):
                    name, length = tokens[index + 1], int(tokens[index + 2])
                    tags.append((name, tuple(tokens[index + 3 : index + 3 + length])))
                    index += 2 + length
        except (IndexError, ValueError):
            raise ValueError("nurbsCurveのデータを読み取れません") from None
        if len(knots) != knot_count or len(numbers) != count * size or form not in (0, 1, 2):
            raise ValueError("nurbsCurveのデータを読み取れません")
        self = cls()
        self._degree = degree
        self._form = _FORMS[form]
        self._dimension = dimension
        self._knots = tuple(knots)
        rows = [numbers[i : i + size] for i in range(0, len(numbers), size)]
        self._cvs = tuple(tuple(row[:dimension]) + (0.0,) * (3 - dimension) for row in rows)
        self._weights = tuple(row[dimension] for row in rows) if rational else None
        self._component_tags = tuple(tags)
        return self

    def _set_attr_arguments(self):
        """``cmds.setAttr(type="nurbsCurve")`` へ渡す引数を返す。

        Returns:
            list: 次数・スパン数・形の番号・有理か・次元・ノットのtuple・ノットの数・CVの数と、CVごとのtuple
                (次元の数の成分。有理ならウェイトを足す)。コンポーネントタグがあれば、``"gtag"``・タグの数と、
                タグごとの名前・コンポーネントの数・コンポーネントを足す。
        """
        rows = []
        for index, point in enumerate(self._cvs):
            row = tuple(point[: self._dimension])
            if self._weights is not None:
                row += (self._weights[index],)
            rows.append(row)
        return [
            self._degree,
            self.spans,
            _FORMS.index(self._form),
            self._weights is not None,
            self._dimension,
            self._knots,
            len(self._knots),
            len(self._cvs),
            *rows,
            *self._tag_arguments(),
        ]

    def _tag_arguments(self):
        """コンポーネントタグを、``cmds.setAttr(type="nurbsCurve")`` の後ろに足す引数にする。

        Returns:
            list: タグが無ければ空。
        """
        if not self._component_tags:
            return []
        arguments = ["gtag", len(self._component_tags)]
        for name, components in self._component_tags:
            arguments += [name, len(components), *components]
        return arguments
