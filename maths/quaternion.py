"""om2.MQuaternionを継承したクォータニオンと、回転の補間・分解。"""

import math
from typing import Any, Sequence

import maya.api.OpenMaya as om2

from ..util import _angle_unit, _checked_index, _copy_state, _finite, _foreign_comparison, _from_radians, _rethrow_init_error, _to_radians
from .vector import Vector, _axis_name, _reduce_value, _resolve_mvector, _zero

_MQuaternion = om2.MQuaternion
_MVector = om2.MVector
_NEW = _MQuaternion.__new__
_INIT = _MQuaternion.__init__
_GET = _MQuaternion.__getitem__
_SET = _MQuaternion.__setitem__
_NUMBER = (int, float)


def _quaternion_keywords(x=0.0, y=0.0, z=0.0, w=1.0):
    """キーワード引数付きのQuaternionの生成引数を(x, y, z, w)へまとめる。

    Args:
        x (float): X成分。
        y (float): Y成分。
        z (float): Z成分。
        w (float): W成分。

    Returns:
        tuple: (x, y, z, w)。
    """
    return x, y, z, w


def _unit_copy(value):
    """MQuaternion系を正規化した新しいQuaternionを返す。

    Args:
        value (om2.MQuaternion): 正規化元。mlibのQuaternion以外のMQuaternionも受け付ける。

    Returns:
        Quaternion: 長さ1の新しいクォータニオン。

    Raises:
        ValueError: ゼロクォータニオンの場合。
    """
    x, y, z, w = value.x, value.y, value.z, value.w
    if x * x + y * y + z * z + w * w == 0.0:
        raise ValueError("0のクォータニオンは正規化できません")
    result = _NEW(Quaternion)
    _INIT(result)
    result.setValue(value)
    result.normalizeIt()
    return result


def _require_quaternion(value, name):
    """相手の回転がom2.MQuaternion系かを確かめる。

    Args:
        value (om2.MQuaternion): 確かめる値。
        name (str): 例外メッセージに使う引数名。

    Returns:
        om2.MQuaternion: 確かめた値。

    Raises:
        TypeError: om2.MQuaternion系でない場合。
    """
    if not isinstance(value, _MQuaternion):
        raise TypeError(f"{name}はQuaternion(om2.MQuaternion)で指定してください: {type(value).__name__}")
    return value


def _roll_bend_axes(aim_axis, up_axis):
    """ロール・曲げの分解に使う、向ける軸・アップ軸・横の軸(``aim × up``)を返す。

    Args:
        aim_axis (str): ボーンの向きの軸。``"x"``・``"-y"`` 等。
        up_axis (str): アップ軸。aim_axisと別の軸。

    Returns:
        tuple[om2.MVector, om2.MVector, om2.MVector]: (aim, up, side)。どれも長さ1。

    Raises:
        TypeError: aim_axis・up_axisが文字列でない場合。
        ValueError: 軸の名前が不正、またはaim_axisとup_axisが同じ軸(符号違いを含む)の場合。
    """
    aim_index, aim_sign = _axis_name(aim_axis, "aimAxis")
    up_index, up_sign = _axis_name(up_axis, "upAxis")
    if aim_index == up_index:
        raise ValueError("aim_axisとup_axisは別の軸で指定してください")
    aim = _MVector()
    aim[aim_index] = aim_sign
    up = _MVector()
    up[up_index] = up_sign
    return aim, up, aim ^ up


class Quaternion(om2.MQuaternion):
    """om2.MQuaternionを継承した、XYZWのクォータニオン。

    値は後から書き換えられ、ハッシュはできない(dictのキーやsetの要素にできない)。
    OpenMayaのAPIへそのまま渡せる。作り方は ``__init__`` を参照する。渡した値はコピーして使う。
    軸と角度で作るときの角度はラジアン。作るときも積を計算するときも、正規化はしない。

    演算子の意味は次のとおり。

    - ``q1 * q2`` は、q1、q2の順に適用する回転。マトリクスの積と同じ順序になる(Hamilton積では ``q2 ⊗ q1``)。
    - 足し算・引き算・単項の ``-`` は、成分ごとの演算。
    - ``数値 * q`` は4成分それぞれのスカラー倍。``q * 数値`` と割り算はできない。
    - 結果はQuaternionになる。左辺が ``om2.MQuaternion`` でも同じ。
      ただし ``om2.MEulerRotation * q`` はOpenMayaの型を、``EulerRotate * q`` はEulerRotateを返す。
    - ``*=`` / ``+=`` / ``-=`` は自身を書き換える。OpenMayaに無い ``+=`` / ``-=`` も同じオブジェクトを書き換える。

    継承したメソッドのうち数学値を返すものも、対応するmlibの型を返す。
    名前にItが付かない操作は新しい値を返し、Itが付く操作は自身を書き換える。

    成分へ代入できる。lenは4で、番号は-4〜3。範囲外はIndexErrorになる。
    スライスでは成分のtupleを返し、反復はXYZWの順になる。
    ``==`` は成分の完全一致を比べる。同じ回転を表していても、qと-qは等しくない。
    違う型との比較は :class:`~mlib.maths.vector.Vector` と同じ扱いになる。

    Examples:
        >>> rotation = mlib.Quaternion.fromAxisAngle((0.0, 1.0, 0.0), 90.0, unit="deg")
        >>> halfway = mlib.Quaternion().slerp(rotation, 0.5)
        >>> roll, bendH, bendV = rotation.asRollBend(unit="deg")
    """

    __slots__ = ()
    __hash__ = None

    def __new__(cls, *args, **kwargs):
        """基底初期化でC++実体を確保し、clsの単位クォータニオンを作る。

        ``__init__`` を省略しても実体へアクセスできるよう、先に確保する。
        詳細は :meth:`mlib.maths.vector.Vector.__new__` を参照。

        Args:
            *args: ここでは使わない生成引数。
            **kwargs: ここでは使わないキーワード引数。

        Returns:
            Quaternion: clsの単位クォータニオン。
        """
        self = _NEW(cls)
        _INIT(self)
        return self

    def __init__(self, *args, **kwargs):
        """成分を設定する。

        Args:
            *args: om2のMQuaternionのコンストラクタが受け付ける引数。
                ``()``、``(x, y, z, w)``、``(values)``、``(MQuaternion)``、``(angle, axis)``、``(a, b[, factor])`` など。
                このほか、次の形も受け付ける。

                - ``(EulerRotate | om2.MEulerRotation)``: ``asQuaternion()`` と同じ回転。
                - ``(Matrix | om2.MMatrix)``: ``om2.MTransformationMatrix`` で分解した回転の成分
                  (スケール・シアー・平行移動は除く)。
            **kwargs: ``x``、``y``、``z``、``w``。位置引数と組み合わせて使える。
                省略した成分は(0, 0, 0, 1)の値になる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 未知のキーワード引数、または同じ成分を二重に指定した場合。
            ValueError: om2のコンストラクタが受け付けない引数の場合。
        """
        if kwargs:
            try:
                args = _quaternion_keywords(*args, **kwargs)
            except TypeError as error:
                _rethrow_init_error(type(self), error)
        count = len(args)
        # 成分の形はom2のコンストラクタと同じく実行時に判定するため、任意の値として扱う。
        values: Sequence[Any] = args
        if count == 1:
            source: Any = args[0]
            if isinstance(source, _MQuaternion):
                self.setValue(source)
                return
            if isinstance(source, om2.MEulerRotation):
                self.setValue(source.asQuaternion())
                return
            if isinstance(source, om2.MMatrix):
                # スケール・シアーを除いた回転成分を、MTransformationMatrixの分解の規約で取り出す。
                self.setValue(om2.MTransformationMatrix(source).rotation(asQuaternion=True))
                return
            if type(source) in (tuple, list) and len(source) == 4:
                values = source
        elif count == 0:
            self.x = 0.0
            self.y = 0.0
            self.z = 0.0
            self.w = 1.0
            return
        if len(values) == 4:
            x, y, z, w = values
            if isinstance(x, _NUMBER) and isinstance(y, _NUMBER) and isinstance(z, _NUMBER) and isinstance(w, _NUMBER):
                self.x = x
                self.y = y
                self.z = z
                self.w = w
                return
        # 軸角などの形はom2の多重定義の解決に任せる(不正な引数もom2と同じValueError)。
        self.setValue(_MQuaternion(*args))

    def __getitem__(self, index):
        """成分を取得する。

        Args:
            index (int | slice): -4〜3の番号(X、Y、Z、Wの順)、またはスライス。

        Returns:
            float | tuple[float, ...]: 指定成分。スライスでは成分のtuple。

        Raises:
            TypeError: 番号が整数・スライス以外の場合。
            IndexError: 番号が範囲外の場合。
        """
        if index.__class__ is int and -4 <= index < 4:
            return _GET(self, index)
        if isinstance(index, slice):
            return (self.x, self.y, self.z, self.w)[index]
        return _GET(self, _checked_index(index, 4, "Quaternion"))

    def __setitem__(self, index, value):
        """成分を設定する。

        Args:
            index (int): -4〜3の番号。
            value (float): 設定する値。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 番号が整数以外の場合。
            IndexError: 番号が範囲外の場合。
        """
        if index.__class__ is not int or not -4 <= index < 4:
            index = _checked_index(index, 4, "Quaternion")
        _SET(self, index, value)

    def __iter__(self):
        """X、Y、Z、Wの順に成分を反復する。

        Returns:
            Iterator[float]: 4成分のイテレータ。
        """
        return iter((self.x, self.y, self.z, self.w))

    def __reduce__(self):
        """copy / pickle用に、コンストラクタを通さずに再構築する情報を返す。

        Returns:
            tuple: ``(_rebuild, (type(self), (x, y, z, w))[, state])``。
            利用者の派生クラスの ``__init__`` は呼ばず、``__dict__`` と ``__slots__`` の
            アトリビュートは再構築時に復元する。
        """
        return _reduce_value(self, (self.x, self.y, self.z, self.w))

    def __reduce_ex__(self, protocol):
        """pickleのプロトコルにかかわらず__reduce__と同じ情報を返す。

        Args:
            protocol (int): pickleのプロトコル番号。使用しない。

        Returns:
            tuple: ``__reduce__()`` の結果。
        """
        return self.__reduce__()

    def __copy__(self):
        """同じ型・同じ成分の複製を返す。

        利用者の派生クラスが ``__dict__`` / ``__slots__`` に持つアトリビュートも浅く写す。

        Returns:
            Quaternion: 自身と同じクラスの新しいインスタンス。
        """
        return _copy_state(self, type(self)._wrap(self))

    def __deepcopy__(self, memo):
        """同じ型・同じ成分の複製を返す。

        利用者の派生クラスが ``__dict__`` / ``__slots__`` に持つアトリビュートは深く複製する。

        Args:
            memo (dict): copy.deepcopyのmemo。

        Returns:
            Quaternion: 自身と同じクラスの新しいインスタンス。
        """
        return _copy_state(self, type(self)._wrap(self), memo)

    def __repr__(self):
        """クラス名と4成分を含むデバッグ表現を返す。

        Returns:
            str: ``Quaternion(x, y, z, w)`` の形式の文字列。
        """
        return f"{type(self).__name__}({self.x!r}, {self.y!r}, {self.z!r}, {self.w!r})"

    __str__ = __repr__

    def __eq__(self, other):
        """MQuaternion系との成分の完全一致を判定する。

        Args:
            other (object): 比較対象。

        Returns:
            bool | types.NotImplementedType: MQuaternion系ならom2と同じ比較の結果。
            Noneとその他のom2の型はFalse。それ以外の型はNotImplemented(相手の比較に委ね、
            どちらも判断しなければFalseになる)。
        """
        if isinstance(other, _MQuaternion):
            return _MQuaternion.__eq__(self, other)
        return _foreign_comparison(other, result=False)

    def __ne__(self, other):
        """``__eq__`` の否定を返す。

        Args:
            other (object): 比較対象。

        Returns:
            bool | types.NotImplementedType: MQuaternion系ならom2と同じ比較の結果。
            Noneとその他のom2の型はTrue。それ以外の型はNotImplemented。
        """
        if isinstance(other, _MQuaternion):
            return _MQuaternion.__ne__(self, other)
        return _foreign_comparison(other, result=True)

    def __mul__(self, other):
        """om2の順序でクォータニオンの積を返す(自身を先に適用する回転)。

        Args:
            other (object): 右側のMQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 積。正規化しない。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        result = Quaternion._wrap(self)
        _MQuaternion.__imul__(result, other)
        return result

    def __rmul__(self, other):
        """左辺のMQuaternion系との積をom2の順序で返す。数値なら成分をスケールする。

        ``数値 * q`` はom2と同じく4成分それぞれのスカラー倍(正規化しない)。
        ``q * 数値`` はom2と同じく対応しない。

        Args:
            other (object): 左側のMQuaternion系、またはint / float。

        Returns:
            Quaternion | types.NotImplementedType: 積。対応しない型はNotImplemented。
        """
        if isinstance(other, _NUMBER):
            return Quaternion._wrap(_MQuaternion.__rmul__(self, other))
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        result = Quaternion._wrap(other)
        _MQuaternion.__imul__(result, self)
        return result

    def __imul__(self, other):
        """自身へ右からMQuaternion系を掛ける(``self = self * other``)。

        Args:
            other (object): 右側のMQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 自身。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        return _MQuaternion.__imul__(self, other)

    def __add__(self, other):
        """成分ごとの和を返す(om2の ``+``)。

        Args:
            other (object): MQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 和。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        return Quaternion._wrap(_MQuaternion.__add__(self, other))

    def __radd__(self, other):
        """左辺のMQuaternion系との成分ごとの和を返す。

        Args:
            other (object): MQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 和。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        return Quaternion._wrap(_MQuaternion.__add__(other, self))

    def __iadd__(self, other):
        """MQuaternion系を成分ごとに自身へ加算する(om2のMQuaternionには無いin-place版)。

        Args:
            other (object): MQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 自身。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        self.setValue(_MQuaternion.__add__(self, other))
        return self

    def __sub__(self, other):
        """成分ごとの差を返す(om2の ``-``)。

        Args:
            other (object): MQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 差。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        return Quaternion._wrap(_MQuaternion.__sub__(self, other))

    def __rsub__(self, other):
        """左辺のMQuaternion系から自身を引いた成分ごとの差を返す。

        Args:
            other (object): MQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 差。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        return Quaternion._wrap(_MQuaternion.__sub__(other, self))

    def __isub__(self, other):
        """MQuaternion系を成分ごとに自身から減算する(om2のMQuaternionには無いin-place版)。

        Args:
            other (object): MQuaternion系。

        Returns:
            Quaternion | types.NotImplementedType: 自身。対応しない型はNotImplemented。
        """
        if not isinstance(other, _MQuaternion):
            return NotImplemented
        self.setValue(_MQuaternion.__sub__(self, other))
        return self

    def __neg__(self):
        """全成分の符号を反転したクォータニオンを返す(同じ回転を表す)。

        Returns:
            Quaternion: 新しいクォータニオン。
        """
        return Quaternion._wrap(_MQuaternion.__neg__(self))

    @classmethod
    def fromAxisAngle(cls, axis, angle, *, unit="rad"):
        """軸と角度から、回転のクォータニオンを作る。

        Args:
            axis (om2.MVector | Iterable[float]): 回転軸。中で正規化してから使う。
            angle (float): 回転の角度。単位はunitで決まる。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): angleの単位。``"rad"`` はラジアン(om2と同じ)、``"deg"`` は度。既定は ``"rad"``。
                ``"degree"`` / ``"radians"`` などの別名も使える。Noneは既定と同じ ``"rad"``。

        Returns:
            Quaternion: axisを中心にangleだけ回転する単位クォータニオン。

        Raises:
            TypeError: axisが3個の数値の並びでない場合、angleが数値でない場合、またはunitが文字列・None以外の場合。
            ValueError: axisの成分の数が3でない、またはaxisが0のベクトルの場合(om2はこの場合に単位クォータニオンを返す)、
                angleが有限でない場合、またはunitに対応していない場合。
        """
        angle = _to_radians(_finite(angle, "angle"), _angle_unit(unit, "rad"))
        axis = _resolve_mvector(axis, "axis")
        length = axis.length()
        if length == 0.0:
            raise ValueError("0のベクトルは正規化できません")
        half = angle / 2.0
        sine = math.sin(half)
        result = _NEW(cls)
        _INIT(result)
        result.x = axis.x / length * sine
        result.y = axis.y / length * sine
        result.z = axis.z / length * sine
        result.w = math.cos(half)
        return result

    @classmethod
    def fromRollBend(cls, roll, horizontalBend, verticalBend, *, aimAxis="x", upAxis="y", unit="rad"):
        """ロール(捻り)と、横・縦の曲げの角度から、回転のクォータニオンを作る。

        :meth:`asRollBend` の逆の計算になる。aimAxis周りにrollだけ捻ってから、aimAxisを曲げる回転を作る
        (om2の積の順序で ``捻り * 曲げ``)。
        曲げは、upAxis周りのhorizontalBendと、横の軸(``aimAxis × upAxis``)周りのverticalBendの組で表す。
        片方が0なら、もう片方の軸周りの回転そのものになる。

        Args:
            roll (float): aimAxis周りの捻りの角度。
            horizontalBend (float): upAxis周りの曲げの角度。aimAxisを横の軸の負の側へ倒す向きが正。
            verticalBend (float): 横の軸周りの曲げの角度。aimAxisをupAxisの側へ倒す向きが正。
            aimAxis (Literal["x", "y", "z", "+x", "+y", "+z", "-x", "-y", "-z", "X", "Y", "Z", "+X", "+Y", "+Z", "-X", "-Y", "-Z"]): ボーンの向きの軸。
                ``"-x"`` などは逆向き、``"+x"`` は ``"x"`` と同じ。大文字でもよい。既定は ``"x"``。
            upAxis (Literal["x", "y", "z", "+x", "+y", "+z", "-x", "-y", "-z", "X", "Y", "Z", "+X", "+Y", "+Z", "-X", "-Y", "-Z"]): アップ軸。
                aimAxisと違う軸にする。書き方はaimAxisと同じ。既定は ``"y"``。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 角度の単位。``"rad"`` はラジアン、``"deg"`` は度。既定は ``"rad"`` (数学型の生成の決まり)。
                Noneは既定と同じ ``"rad"``。

        Returns:
            Quaternion: 呼び出したクラスの新しい単位クォータニオン。

        Raises:
            TypeError: 角度が数値でない場合、aimAxis・upAxisが文字列でない場合、またはunitが文字列・None以外の場合。
            ValueError: 角度が有限でない場合、軸の名前が正しくない場合、aimAxisとupAxisが同じ軸の場合、
                またはunitに対応していない場合。
        """
        unit = _angle_unit(unit, "rad")
        roll = _to_radians(_finite(roll, "roll"), unit)
        horizontal = math.tan(_to_radians(_finite(horizontalBend, "horizontalBend"), unit) / 2.0)
        vertical = math.tan(_to_radians(_finite(verticalBend, "verticalBend"), unit) / 2.0)
        aim, up, side = _roll_bend_axes(aimAxis, upAxis)
        # 曲げの角度は半角の正接で表す(asRollBendの逆変換)。曲げた後のaimの向きを求める。
        denominator = 1.0 + horizontal * horizontal + vertical * vertical
        bent = aim * (2.0 / denominator - 1.0) + up * (2.0 * vertical / denominator) - side * (2.0 * horizontal / denominator)
        result = _MQuaternion(roll, aim) * _MQuaternion(aim, bent)
        return cls._wrap(result)

    @staticmethod
    def squad(*args):
        """クォータニオンの空間での三次曲線(squad)で補間したQuaternionを返す。

        計算はOpenMayaのMQuaternion.squadで行う。入力値は変更しない。引数と0の値の扱いはOpenMayaに従う。

        Args:
            *args: p, a, b, q, tの順に指定する。pとqは両端、aとbは中間の制御点、tは補間の割合。
                省略できるspinは、何周余分に回るか。

        Returns:
            Quaternion: 計算結果の新しいQuaternion。
        """
        return Quaternion._wrap(_MQuaternion.squad(*args))

    @staticmethod
    def squadPt(*args):
        """squadの曲線を滑らかにつなぐための、中間の制御点の回転を計算する。

        計算はOpenMayaのMQuaternion.squadPtで行う。入力値は変更しない。引数と0の値の扱いはOpenMayaに従う。

        Args:
            *args: 隣り合う3つのクォータニオンq0, q1, q2を指定する。

        Returns:
            Quaternion: 計算結果の新しいQuaternion。
        """
        return Quaternion._wrap(_MQuaternion.squadPt(*args))

    def dot(self, other):
        """4成分の内積を返す。

        Args:
            other (om2.MQuaternion): 内積の相手。

        Returns:
            float: 内積。

        Raises:
            TypeError: otherがom2.MQuaternion系でない場合。
        """
        _require_quaternion(other, "other")
        return self.x * other.x + self.y * other.y + self.z * other.z + self.w * other.w

    def length(self):
        """クォータニオンの長さ(ノルム)を返す。

        Returns:
            float: 長さ。
        """
        return math.sqrt(self.x * self.x + self.y * self.y + self.z * self.z + self.w * self.w)

    def lengthSq(self):
        """クォータニオンの長さの2乗(自身との内積)を返す。

        Returns:
            float: 長さの2乗。
        """
        return self.x * self.x + self.y * self.y + self.z * self.z + self.w * self.w

    def unit(self):
        """正規化した新しいクォータニオンを返す。

        om2の ``normal()`` は、0のクォータニオンに対して単位クォータニオンを返す。
        このメソッドは、0のクォータニオンを例外にする。

        Returns:
            Quaternion: 長さ1のクォータニオン。

        Raises:
            ValueError: 0のクォータニオンの場合。
        """
        return _unit_copy(self)

    def conjugate(self):
        """共役クォータニオンを返す。

        om2の同名メソッドを上書きして、mlibの型で返す。

        Returns:
            Quaternion: XYZ成分の符号を反転した新しいクォータニオン。
        """
        result = Quaternion._wrap(self)
        result.conjugateIt()
        return result

    def inverse(self):
        """逆クォータニオンを返す。

        逆クォータニオンは、共役を長さの2乗で割った値。単位クォータニオンならconjugate()と同じになる。
        om2の同名メソッドを上書きして、mlibの型で返す。
        om2は0のクォータニオンに対してNaNを返すが、このメソッドは例外にする。

        Returns:
            Quaternion: 逆クォータニオン。

        Raises:
            ValueError: 0のクォータニオンの場合。
        """
        if self.x * self.x + self.y * self.y + self.z * self.z + self.w * self.w == 0.0:
            raise ValueError("0のクォータニオンは逆を求められません")
        result = Quaternion._wrap(self)
        result.invertIt()
        return result

    def rotateVector(self, vector):
        """XYZのベクトルを、このクォータニオンで回転する。

        自身のコピーを正規化してから使う。自身と入力のベクトルは変更しない。
        長さが1でないQuaternionをMVector.rotateBy()へ直接渡すと、その長さでベクトルの大きさも変わる。
        このメソッドは正規化してから回すので、大きさは変わらない。平行移動も含まない。

        Args:
            vector (om2.MVector | Iterable[float]): 回転するXYZ。MPointを渡した場合、wは無視する。

        Returns:
            Vector: 回転した新しいベクトル。入力の型が派生クラスでも引き継がず、派生クラスで足したPythonの状態も引き継がない。

        Raises:
            TypeError: vectorが3個の数値の並びでない場合。
            ValueError: vectorの成分の数が3でない場合、または自身が0のクォータニオンの場合。
        """
        result = _zero(Vector)
        _MVector.__iadd__(result, _resolve_mvector(vector, "vector").rotateBy(_unit_copy(self)))
        return result

    def angleTo(self, other):
        """別のクォータニオンが表す回転との角度の差を、ラジアンで返す。

        両方を正規化してから比べる。qと-qは同じ回転を表すので、その場合の差は0になる。
        acosを使わず ``4 * atan2(|p - q|, |p + q|)`` で計算するので、差が0やpiに近くても精度が落ちない。

        Args:
            other (om2.MQuaternion): 角度の差を測る相手の回転。

        Returns:
            float: 0からpiまでのラジアンの角度。

        Raises:
            TypeError: otherがom2.MQuaternion系でない場合。
            ValueError: 自身またはotherが0のクォータニオンの場合。
        """
        p = _unit_copy(self)
        q = _unit_copy(_require_quaternion(other, "other"))
        if p.x * q.x + p.y * q.y + p.z * q.z + p.w * q.w < 0.0:
            q.negateIt()
        dx, dy, dz, dw = p.x - q.x, p.y - q.y, p.z - q.z, p.w - q.w
        sx, sy, sz, sw = p.x + q.x, p.y + q.y, p.z + q.z, p.w + q.w
        return 4.0 * math.atan2(math.sqrt(dx * dx + dy * dy + dz * dz + dw * dw), math.sqrt(sx * sx + sy * sy + sz * sz + sw * sw))

    def slerp(self, other, t, *, spin=0):
        """別のクォータニオンとの球面線形補間を返す。

        om2の静的メソッド ``MQuaternion.slerp(p, q, t, spin=0)`` を上書きする。
        ``p.slerp(q, t)`` のようにインスタンスから呼べるほか、``Quaternion.slerp(p, q, t)`` の形でも使える。
        入力を正規化してから、om2のslerpへ渡す。spinが0なら最短経路で補間する。

        Args:
            other (om2.MQuaternion): 補間先の回転。
            t (float): 補間の割合。0で自身、1でotherになる。
            spin (int): om2のslerpへ渡す、余分に回る回数。既定は0。

        Returns:
            Quaternion: 補間した結果。

        Raises:
            TypeError: otherがom2.MQuaternion系でない場合、tが数値でない場合、またはspinが整数でない場合(boolを含む)。
            ValueError: tが有限でない場合、または自身・otherが0のクォータニオンの場合。
        """
        weight = _finite(t, "t")
        if isinstance(spin, bool) or not isinstance(spin, int):
            raise TypeError("spinはintで指定してください")
        return Quaternion._wrap(_MQuaternion.slerp(_unit_copy(self), _unit_copy(_require_quaternion(other, "other")), weight, spin))

    def asCanonicalAxisAngle(self):
        """軸と角度の組へ分解する。

        om2の ``asAxisAngle`` とは次の点が違う。

        - wが負なら符号を反転して、角度を0からpiの範囲に収める。
        - 回転が無い場合の軸は(1, 0, 0)にする。
        - 角度を ``2 * atan2(|xyz|, w)`` で求めるので、ごく小さい回転でも精度が落ちない。

        Returns:
            tuple[Vector, float]: 正規化した回転軸と、ラジアンの回転の角度(0からpi)。

        Raises:
            ValueError: 自身が0のクォータニオンの場合。
        """
        rotation = _unit_copy(self)
        if rotation.w < 0.0:
            rotation.negateIt()
        sine = math.sqrt(rotation.x * rotation.x + rotation.y * rotation.y + rotation.z * rotation.z)
        angle = 2.0 * math.atan2(sine, rotation.w)
        result = _zero(Vector)
        if sine == 0.0:
            result.x = 1.0
            return result, angle
        result.x = rotation.x / sine
        result.y = rotation.y / sine
        result.z = rotation.z / sine
        return result, angle

    def asSwingTwist(self, axis=(1.0, 0.0, 0.0)):
        """指定した軸周りの捻り(twist)と、それ以外の曲げ(swing)へ分解する。

        ``twist`` はaxis周りだけの回転、``swing`` はaxisの向きを変える残りの回転。
        om2の積の順序で ``twist * swing`` が自身と同じ回転になる(twistを先に、swingを後に適用する)。

        Args:
            axis (om2.MVector | Iterable[float]): 捻りの軸。中で正規化してから使う。既定は ``(1.0, 0.0, 0.0)``。

        Returns:
            tuple[Quaternion, Quaternion]: (swing, twist)。どちらも正規化してある。

        Raises:
            TypeError: axisが3個の数値の並びでない場合。
            ValueError: axisの成分の数が3でない、axisが0のベクトルの場合、または自身が0のクォータニオンの場合。
        """
        axis = _resolve_mvector(axis, "axis")
        length = axis.length()
        if length == 0.0:
            raise ValueError("0のベクトルは正規化できません")
        ax, ay, az = axis.x / length, axis.y / length, axis.z / length
        rotation = _unit_copy(self)
        dot = rotation.x * ax + rotation.y * ay + rotation.z * az
        twist = _NEW(Quaternion)
        _INIT(twist)
        twist.x = dot * ax
        twist.y = dot * ay
        twist.z = dot * az
        twist.w = rotation.w
        twist_length = twist.length()
        if twist_length < 1e-10:
            # 捻り軸に直交する180度回転など、axis成分が無い姿勢は捻りなしとみなす。
            twist = _NEW(Quaternion)
            _INIT(twist)
        else:
            twist.x /= twist_length
            twist.y /= twist_length
            twist.z /= twist_length
            twist.w /= twist_length
        swing = twist.conjugate() * rotation
        return swing, twist

    def asRollBend(self, *, aimAxis="x", upAxis="y", unit="rad"):
        """ボーンの回転を、ロール(aimAxis周りの捻り)と、横・縦の曲げの角度へ分解する。

        自身を正規化して、``捻り * 曲げ`` に分ける。捻りを先に適用し、続けてaimAxisを最短経路で倒すのが曲げ。
        曲げは、upAxis周りのbendHと、横の軸(``aimAxis × upAxis``)周りのbendVで表す。

        曲げの2つの角度は、半角の正接で組み合わせる(``tan(全体の曲げ/2)² = tan(bendH/2)² + tan(bendV/2)²``)。
        そのため、片方が0なら、もう片方はその軸周りの回転角そのものになる。オイラー角と違い、回転順序の影響も受けない。
        ツイストの取り出しや、ポーズに応じたドライバーの値に使う。:meth:`fromRollBend` で元の回転へ戻せる。

        Args:
            aimAxis (Literal["x", "y", "z", "+x", "+y", "+z", "-x", "-y", "-z", "X", "Y", "Z", "+X", "+Y", "+Z", "-X", "-Y", "-Z"]): ボーンの向きの軸。
                ``"-x"`` などは逆向き、``"+x"`` は ``"x"`` と同じ。大文字でもよい。既定は ``"x"``。
            upAxis (Literal["x", "y", "z", "+x", "+y", "+z", "-x", "-y", "-z", "X", "Y", "Z", "+X", "+Y", "+Z", "-X", "-Y", "-Z"]): アップ軸。
                aimAxisと違う軸にする。書き方はaimAxisと同じ。既定は ``"y"``。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None): 戻り値の角度の単位。``"rad"`` はラジアン、``"deg"`` は度。既定は ``"rad"`` (:meth:`fromRollBend` と同じ)。
                Noneは既定と同じ ``"rad"``。

        Returns:
            tuple[float, float, float]: (roll, bendH, bendV)。rollも曲げも-π〜π(``unit="deg"`` なら-180〜180度)。
                aimAxisが真後ろへ向く180度の曲げでは、曲げの向きが決まらない。

        Raises:
            TypeError: aimAxis・upAxisが文字列でない場合、またはunitが文字列・None以外の場合。
            ValueError: 軸の名前が正しくない場合、aimAxisとupAxisが同じ軸(符号だけ違う場合を含む)の場合、
                unitに対応していない場合、または自身が0のクォータニオンの場合。
        """
        unit = _angle_unit(unit, "rad")
        aim, up, side = _roll_bend_axes(aimAxis, upAxis)
        rotation = _unit_copy(self)
        bent = aim.rotateBy(rotation)
        # 捻りは、回転から最短経路の曲げを取り除いた残り(aimを動かさない回転)。
        twist = rotation * _MQuaternion(aim, bent).conjugate()
        twist_sine = twist.x * aim.x + twist.y * aim.y + twist.z * aim.z
        if twist.w < 0.0:
            twist_sine, twist_cosine = -twist_sine, -twist.w
        else:
            twist_cosine = twist.w
        roll = 2.0 * math.atan2(twist_sine, twist_cosine)
        base = 1.0 + bent * aim
        bend_h = 2.0 * math.atan2(-(bent * side), base)
        bend_v = 2.0 * math.atan2(bent * up, base)
        return _from_radians(roll, unit), _from_radians(bend_h, unit), _from_radians(bend_v, unit)

    def asDecomposedEulerRotate(self, order="xyz"):
        """EulerRotateへ変換する。

        正規化した回転マトリクスを ``om2.MEulerRotation.decompose`` で分解する。
        そのため、``Matrix.rotate`` と同じ規約の角度になる。
        同じ向きを表す別の解として、中間の軸が90度を超える角度を返すことがある。

        Args:
            order (Literal["xyz", "yzx", "zxy", "xzy", "yxz", "zyx", "XYZ", "YZX", "ZXY", "XZY", "YXZ", "ZYX"] | int): 回転順序。
                名前(大文字・小文字は問わない)、またはom2の番号0〜5。既定は ``"xyz"``。

        Returns:
            EulerRotate: ラジアンのEulerの回転値。

        Raises:
            ValueError: orderに対応していない場合、または0のクォータニオンの場合。
        """
        # 循環参照の回避: 同じパッケージ内で相互に参照するため、使う時点で読み込む。
        from .eulerRotate import EulerRotate, orderIndex

        index = orderIndex(order)
        return EulerRotate._wrap(om2.MEulerRotation.decompose(_unit_copy(self).asMatrix(), index))

    def mirror(self, axis="x"):
        """向きを「ビヘイビア」でミラーした、新しいクォータニオンを返す。

        ミラーの規約は :meth:`Matrix.mirror <mlib.maths.matrix.Matrix.mirror>` と同じ。

        Args:
            axis (Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int): 反転する軸。``"x"``・``"y"``・``"z"``、ミラー面の ``"YZ"``・``"XZ"``・``"XY"``、
                または0/1/2で指定する。x⇔YZ、y⇔XZ、z⇔XYが同じ意味になる。文字の順序と大文字・小文字は問わない。既定は ``"x"``。

        Returns:
            Quaternion: 自身と同じ型の新しい回転。

        Raises:
            TypeError: axisが文字列・int以外の場合。
            ValueError: axisが不正な場合、または自身が0のクォータニオンの場合。
        """
        matrix = self.asUnitMatrix().mirror(axis)
        return type(self)._wrap(matrix.quaternion)

    def asUnitMatrix(self):
        """自身のコピーを正規化して、回転のマトリクスを作る。

        正規化するのはコピーで、自身は変更しない。
        OpenMayaの計算をそのまま使うasMatrix()と違い、正規化してから変換し、0のクォータニオンは例外にする。

        Returns:
            Matrix: 回転だけを持つ新しい4行4列のマトリクス。派生クラスで足したPythonの状態は引き継がない。

        Raises:
            ValueError: 自身が0のクォータニオンの場合。
        """
        # 循環参照の回避: 同じパッケージ内で相互に参照するため、使う時点で読み込む。
        from .matrix import Matrix

        return Matrix._wrap(_MQuaternion.asMatrix(_unit_copy(self)))

    def normal(self, *args):
        """OpenMayaの規則で正規化した、新しいQuaternionを返す。

        自身と入力値は変更しない。引数と0の値の扱いはOpenMayaに従う。

        Args:
            *args: OpenMayaの同名メソッドへ渡す位置引数。通常は指定しない。

        Returns:
            Quaternion: 計算結果の新しい値。
        """
        return Quaternion._wrap(_MQuaternion.normal(self, *args))

    def exp(self, *args):
        """クォータニオンの指数を、新しいQuaternionとして返す。

        自身と入力値は変更しない。引数と0の値の扱いはOpenMayaに従う。

        Args:
            *args: OpenMayaの同名メソッドへ渡す位置引数。通常は指定しない。

        Returns:
            Quaternion: 計算結果の新しい値。
        """
        return Quaternion._wrap(_MQuaternion.exp(self, *args))

    def log(self, *args):
        """クォータニオンの自然対数を、新しいQuaternionとして返す。

        自身と入力値は変更しない。引数と0の値の扱いはOpenMayaに従う。

        Args:
            *args: OpenMayaの同名メソッドへ渡す位置引数。通常は指定しない。

        Returns:
            Quaternion: 計算結果の新しい値。
        """
        return Quaternion._wrap(_MQuaternion.log(self, *args))

    def safeLog(self):
        """自然対数を、新しいQuaternionとして返す。

        wが負なら、先に符号を反転する。
        符号を反転しても、表す回転は同じ。単位クォータニオンでは、結果の虚部の長さ(回転角の半分)がpi/2以下になる。
        qと-qは同じ回転を表すので、:meth:`log` の結果をそのまま足し合わせて回転を平均・補間すると、遠回りすることがある。
        このメソッドはそれを避けるために使う。

        Returns:
            Quaternion: 対数。自身は変更しない。
        """
        value = Quaternion._wrap(self)
        if value.w < 0.0:
            value.negateIt()
        return Quaternion._wrap(_MQuaternion.log(value))

    def asMatrix(self, *args):
        """この回転を、同じ回転を表すマトリクスへ変換する。

        自身と入力値は変更しない。引数と0の値の扱いはOpenMayaに従う。

        Args:
            *args: OpenMayaの同名メソッドへ渡す位置引数。通常は指定しない。

        Returns:
            Matrix: 計算結果の新しい値。
        """
        # 循環参照の回避: 同じパッケージ内で相互に参照するため、使う時点で読み込む。
        from .matrix import Matrix

        return Matrix._wrap(_MQuaternion.asMatrix(self, *args))

    def asEulerRotation(self, *args):
        """この回転を、同じ回転を表すEulerRotateへ変換する。

        自身と入力値は変更しない。引数と0の値の扱いはOpenMayaに従う。

        Args:
            *args: OpenMayaの同名メソッドへ渡す位置引数。通常は指定しない。

        Returns:
            EulerRotate: 計算結果の新しい値。
        """
        # 循環参照の回避: 同じパッケージ内で相互に参照するため、使う時点で読み込む。
        from .eulerRotate import EulerRotate

        return EulerRotate._wrap(_MQuaternion.asEulerRotation(self, *args))

    def asAxisAngle(self):
        """軸と角度の組へ分解する。

        軸はmlibのVectorで返す。
        計算はOpenMayaのMQuaternion.asAxisAngleで行う。

        Returns:
            tuple[Vector, float]: 軸と、ラジアンの角度。角度の範囲はOpenMayaに従う。
        """
        axis, angle = _MQuaternion.asAxisAngle(self)
        return Vector(axis), angle

    @classmethod
    def _wrap(cls, value):
        """om2の値を複製したclsのインスタンスを返す。

        Pythonの ``__new__`` / ``__init__`` を通さない(利用者の派生クラスの
        ``__init__`` も呼ばない)。

        Args:
            value (om2.MQuaternion | om2.MEulerRotation | om2.MMatrix): 複製元。
                ``setValue`` が受け付ける値。

        Returns:
            Quaternion: clsの新しいインスタンス。
        """
        result = _NEW(cls)
        _INIT(result)
        result.setValue(value)
        return result
