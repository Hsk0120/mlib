"""Mayaがマトリクスのアトリビュートに保存する、xformのデータの値。"""

import maya.api.OpenMaya as om2

from ..decorator import _require_bool
from ..util import _checked_tolerance, _finite_vector
from .eulerRotate import EulerRotate
from .quaternion import Quaternion
from .scale import Scale
from .shear import Shear
from .transformation import Transformation
from .translate import Translate
from .vector import _vector_of

_MQuaternion = om2.MQuaternion
_MEuler = om2.MEulerRotation
#: 2つの値を同じとみなす、既定の許容差。
_TOLERANCE = 1e-10
#: xformのデータの値の数(36個の数値とsegmentScaleCompensate)。
_XFORM_SIZE = 37
#: 3成分の値を持つ内部の名前と、xformのデータでの位置(scale・rotate・回転順序の後の順)。
_TRIPLES = (("_translate", 7), ("_shear", 10), ("_scale_pivot", 13), ("_scale_pivot_translate", 16), ("_rotate_pivot", 19), ("_rotate_pivot_translate", 22))


def _three(value, name):
    """3つの有限な数の並びをtupleにする。

    Args:
        value (Iterable[float] | om2.MVector | om2.MPoint): 3成分の値。MPointはXYZだけを使う。
        name (str): 例外メッセージに使う名前。

    Returns:
        tuple[float, float, float]: 3つのfloat。

    Raises:
        TypeError: 数の並びでない場合。
        ValueError: 成分の数が3でない場合、またはNaN・無限大の成分がある場合。
    """
    if isinstance(value, om2.MPoint):
        value = (value.x, value.y, value.z)
    elif isinstance(value, (str, bytes)):
        raise TypeError(f"{name}は3つの数値の並びで指定してください")
    return _finite_vector(value, 3, name)


def _quaternion_values(value, name):
    """回転の指定を、クォータニオンのxyzwの4つの数にする。

    om2.MQuaternionは正規化せずにそのまま使う(Mayaが保存した長さ1でない値も往復させるため)。

    Args:
        value (om2.MQuaternion | om2.MEulerRotation | Iterable[float]): クォータニオン、オイラー回転、
            またはXYZ順のラジアンの3成分。
        name (str): 例外メッセージに使う名前。

    Returns:
        tuple[float, float, float, float]: x・y・z・w。

    Raises:
        TypeError: 回転として読めない値の場合。
        ValueError: 3成分の数が3でない場合、またはNaN・無限大の成分がある場合。
    """
    if isinstance(value, _MQuaternion):
        items = (value.x, value.y, value.z, value.w)
    else:
        rotation = value if isinstance(value, _MEuler) else _MEuler(*_three(value, name))
        quaternion = rotation.asQuaternion()
        items = (quaternion.x, quaternion.y, quaternion.z, quaternion.w)
    return _finite_vector(items, 4, name)


def _xform_numbers(values):
    """xformのデータの37個の値を確かめ、数とboolに分ける。

    Args:
        values (Iterable[float | int | bool | str]): MayaのsetAttrの ``"xform"`` の後に並ぶ37個の値。
            数値は数か数の文字列、最後はboolか ``"yes"``・``"no"``。

    Returns:
        tuple[list[float], bool]: 36個の数と、segmentScaleCompensate。

    Raises:
        TypeError: 数でない値がある場合、または最後の値がboolでも ``"yes"``・``"no"`` でもない場合。
        ValueError: 値の数が37でない場合、回転順序が0〜5の整数でない場合、または親のスケールの逆数に0がある場合。
    """
    values = list(values)
    if len(values) != _XFORM_SIZE:
        raise ValueError(f"xformのデータは{_XFORM_SIZE}個の値で指定してください: {len(values)}個")
    flag = values[-1]
    if flag in ("yes", "no"):
        flag = flag == "yes"
    _require_bool(flag, "segmentScaleCompensate")
    try:
        numbers = [float(value) for value in values[:-1]]
    except (TypeError, ValueError):
        raise TypeError("xformのデータの値は数値で指定してください") from None
    if numbers[6] not in (0.0, 1.0, 2.0, 3.0, 4.0, 5.0):
        raise ValueError(f"xformのデータの回転順序は0〜5の整数で指定してください: {numbers[6]}")
    if 0.0 in numbers[33:36]:
        raise ValueError(f"xformのデータの親のスケールの逆数に0は指定できません: {tuple(numbers[33:36])}")
    return numbers, flag


class XformMatrix:
    """Mayaがマトリクスのアトリビュートに保存する、xformのデータ(37個の値)を持つ値。

    dagPoseの ``xformMatrix`` の要素、transform(jointを含む)の ``xformMatrix``、``addAttr(dataType="matrix")``
    のアトリビュートが持てる値で、translate・rotateなどを合成する前の値をそのまま持つ。
    :class:`~mlib.plugs.xformMatrixPlug.XformMatrixPlug` の ``get()``・``MatrixPlug.get(xform=True)`` で読み、
    ``set()`` へ渡すとxformのデータのまま書ける。

    プロパティの名前はMayaのアトリビュートの名前と同じ。値の単位は、距離がcm、角度がラジアン(Mayaの単位の設定によらない)。
    :attr:`inverseScale` は、jointの ``inverseScale`` アトリビュートと同じく親のスケールそのもの
    (Mayaが保存する逆数ではない)。シーンには触れない。

    om2の型を継承しないので、OpenMayaの関数へは渡せない。合成したマトリクスは :attr:`matrix`、
    :class:`~mlib.maths.transformation.Transformation` へは :meth:`asTransformation` で変える。
    逆に、Transformation・マトリクスからは、コンストラクターの ``value`` で作る。

    プロパティで取得した値は複製なので、書き換えても自身は変わらない。書き換えるときはプロパティへ代入する。
    ハッシュはできない(dictのキーやsetの要素にできない)。``==`` は、すべての値が完全に一致するかを比べる。

    Examples:
        >>> import mlib
        >>> value = mlib.XformMatrix(translate=(0.0, 2.0, 0.0), jointOrient=(0.0, 0.0, 0.5))
        >>> value.segmentScaleCompensate = False
        >>> local = value.matrix
        >>> transformation = value.asTransformation()
    """

    __slots__ = (
        "_inverse_reciprocal",
        "_inverse_scale",
        "_joint_orient",
        "_rotate",
        "_rotate_axis",
        "_rotate_order",
        "_rotate_pivot",
        "_rotate_pivot_translate",
        "_scale",
        "_scale_pivot",
        "_scale_pivot_translate",
        "_segment_scale_compensate",
        "_shear",
        "_translate",
    )
    __hash__ = None

    def __init__(
        self,
        value=None,
        *,
        translate=None,
        rotate=None,
        rotateOrder=None,
        scale=None,
        shear=None,
        rotateAxis=None,
        jointOrient=None,
        rotatePivot=None,
        rotatePivotTranslate=None,
        scalePivot=None,
        scalePivotTranslate=None,
        inverseScale=None,
        segmentScaleCompensate=None,
    ):
        """コピー元の値、またはそれぞれの成分から値を設定する。

        valueを写したあとに、指定した成分で上書きする。

        Args:
            value (XformMatrix | om2.MTransformationMatrix | om2.MMatrix | Iterable[float] | None): コピー元。
                Transformation(om2.MTransformationMatrix)からは、jointOrient・inverseScaleも含めて写し、
                segmentScaleCompensateはTrueにする。マトリクスからは、translate・rotate・scale・shearだけを分解して入れる。
                Noneなら何も変換しない値。既定はNone。
            translate (Iterable[float] | None): XYZの平行移動(cm)。既定はNone。
            rotate (Iterable[float] | om2.MEulerRotation | om2.MQuaternion | None): 回転。
                オイラー回転は回転順序も入れる。クォータニオンと3成分(ラジアン)は、今の回転順序の値にする。既定はNone。
            rotateOrder (int | None): 回転順序。0(xyz)〜5(zyx)。rotateより先に入れる。既定はNone。
            scale (Iterable[float] | None): XYZのスケール。既定はNone。
            shear (Iterable[float] | None): XY・XZ・YZのシアー。既定はNone。
            rotateAxis (om2.MQuaternion | om2.MEulerRotation | Iterable[float] | None): rotateAxisの回転。
                3成分はXYZ順のラジアン。クォータニオンは正規化せずにそのまま持つ。既定はNone。
            jointOrient (om2.MQuaternion | om2.MEulerRotation | Iterable[float] | None): jointOrientの回転。
                3成分はXYZ順のラジアン。クォータニオンは正規化せずにそのまま持つ。既定はNone。
            rotatePivot (Iterable[float] | None): 回転ピボット(cm)。既定はNone。
            rotatePivotTranslate (Iterable[float] | None): 回転ピボットの補正の移動(cm)。既定はNone。
            scalePivot (Iterable[float] | None): スケールピボット(cm)。既定はNone。
            scalePivotTranslate (Iterable[float] | None): スケールピボットの補正の移動(cm)。既定はNone。
            inverseScale (Iterable[float] | None): 親のスケール(逆数ではない)。0の成分は指定できない。既定はNone。
            segmentScaleCompensate (bool | None): Trueなら、inverseScaleで親のスケールを打ち消す。
                Noneならvalueの値(valueがXformMatrixでなければTrue)。既定はNone。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 成分が数の並びでない場合、回転として読めない場合、rotateOrderが整数でない場合(boolを含む)、
                segmentScaleCompensateがboolでもNoneでもない場合、またはvalueが対応しない型の場合。
            ValueError: 成分の数が合わない場合、NaN・無限大の成分がある場合、マトリクスとして読めない場合、
                rotateOrderが0〜5でない場合、またはinverseScaleに0の成分がある場合。
        """
        self._set_identity()
        if isinstance(value, XformMatrix):
            self._copy_from(value)
        elif value is not None:
            self._copy_from_transformation(value if isinstance(value, Transformation) else Transformation(value))
        if rotateOrder is not None:
            self.rotateOrder = rotateOrder
        components = (
            ("translate", translate),
            ("rotate", rotate),
            ("scale", scale),
            ("shear", shear),
            ("rotateAxis", rotateAxis),
            ("jointOrient", jointOrient),
            ("rotatePivot", rotatePivot),
            ("rotatePivotTranslate", rotatePivotTranslate),
            ("scalePivot", scalePivot),
            ("scalePivotTranslate", scalePivotTranslate),
            ("inverseScale", inverseScale),
            ("segmentScaleCompensate", segmentScaleCompensate),
        )
        for name, item in components:
            if item is not None:
                setattr(self, name, item)

    def __eq__(self, other):
        """すべての値が完全に一致するかを比べる。

        Args:
            other (object): 比べる相手。

        Returns:
            bool: XformMatrixで、すべての値が一致すればTrue。違う型はNotImplemented。
        """
        if not isinstance(other, XformMatrix):
            return NotImplemented
        return self._xform_values() == other._xform_values()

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
            str: translate・rotate・scale・segmentScaleCompensateを並べた文字列。
        """
        return (
            f"{type(self).__name__}(translate={self._translate}, rotate={self.rotate!r}, scale={self._scale}, "
            f"segmentScaleCompensate={self._segment_scale_compensate})"
        )

    @property
    def translate(self):
        """Translate: 平行移動(cm)。"""
        return _vector_of(Translate, self._translate)

    @translate.setter
    def translate(self, value):
        self._translate = _three(value, "translate")

    @property
    def rotate(self):
        """EulerRotate: 回転(ラジアン)。

        回転順序も持つ。
        """
        return EulerRotate._wrap(_MEuler(*self._rotate, self._rotate_order))

    @rotate.setter
    def rotate(self, value):
        if isinstance(value, _MEuler):
            values = _finite_vector((value.x, value.y, value.z), 3, "rotate")
            self._rotate, self._rotate_order = values, value.order
        elif isinstance(value, _MQuaternion):
            rotation = _MQuaternion(*_quaternion_values(value, "rotate")).asEulerRotation().reorder(self._rotate_order)
            self._rotate = (rotation.x, rotation.y, rotation.z)
        else:
            self._rotate = _three(value, "rotate")

    @property
    def rotateOrder(self):
        """int: 回転順序。

        0(xyz)〜5(zyx)。代入すると、向きを保ったまま回転順序を変える。
        """
        return self._rotate_order

    @rotateOrder.setter
    def rotateOrder(self, value):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("rotateOrderは整数で指定してください")
        if not 0 <= value <= 5:
            raise ValueError(f"rotateOrderは0〜5で指定してください: {value}")
        rotation = _MEuler(*self._rotate, self._rotate_order).reorder(value)
        self._rotate, self._rotate_order = (rotation.x, rotation.y, rotation.z), value

    @property
    def scale(self):
        """Scale: スケール。"""
        return _vector_of(Scale, self._scale)

    @scale.setter
    def scale(self, value):
        self._scale = _three(value, "scale")

    @property
    def shear(self):
        """Shear: シアー(XY・XZ・YZ)。"""
        return _vector_of(Shear, self._shear)

    @shear.setter
    def shear(self, value):
        self._shear = _three(value, "shear")

    @property
    def rotateAxis(self):
        """Quaternion: rotateAxisの回転。

        Mayaが保存した値を正規化せずにそのまま持つ。
        """
        return Quaternion._wrap(_MQuaternion(*self._rotate_axis))

    @rotateAxis.setter
    def rotateAxis(self, value):
        self._rotate_axis = _quaternion_values(value, "rotateAxis")

    @property
    def jointOrient(self):
        """Quaternion: jointOrientの回転。

        Joint以外のxformのデータでは回転なし。Mayaが保存した値を正規化せずにそのまま持つ。
        """
        return Quaternion._wrap(_MQuaternion(*self._joint_orient))

    @jointOrient.setter
    def jointOrient(self, value):
        self._joint_orient = _quaternion_values(value, "jointOrient")

    @property
    def rotatePivot(self):
        """Translate: 回転ピボット(cm)。"""
        return _vector_of(Translate, self._rotate_pivot)

    @rotatePivot.setter
    def rotatePivot(self, value):
        self._rotate_pivot = _three(value, "rotatePivot")

    @property
    def rotatePivotTranslate(self):
        """Translate: 回転ピボットの補正の移動(cm)。"""
        return _vector_of(Translate, self._rotate_pivot_translate)

    @rotatePivotTranslate.setter
    def rotatePivotTranslate(self, value):
        self._rotate_pivot_translate = _three(value, "rotatePivotTranslate")

    @property
    def scalePivot(self):
        """Translate: スケールピボット(cm)。"""
        return _vector_of(Translate, self._scale_pivot)

    @scalePivot.setter
    def scalePivot(self, value):
        self._scale_pivot = _three(value, "scalePivot")

    @property
    def scalePivotTranslate(self):
        """Translate: スケールピボットの補正の移動(cm)。"""
        return _vector_of(Translate, self._scale_pivot_translate)

    @scalePivotTranslate.setter
    def scalePivotTranslate(self, value):
        self._scale_pivot_translate = _three(value, "scalePivotTranslate")

    @property
    def inverseScale(self):
        """Scale: 親のスケール(jointの ``inverseScale`` アトリビュートと同じ値。逆数ではない)。

        既定は1。Mayaはxformのデータに逆数で保存するので、読み書きのときに1/値へ変える。
        :attr:`segmentScaleCompensate` がTrueなら、:attr:`matrix` で1/値を掛けて打ち消す。
        0の成分は代入できない(ValueError)。
        """
        return _vector_of(Scale, self._inverse_scale)

    @inverseScale.setter
    def inverseScale(self, value):
        values = _three(value, "inverseScale")
        # 1/値を保存するため、0の成分は読むときでなく代入のときに拒否する。
        if 0.0 in values:
            raise ValueError(f"inverseScaleの成分に0は指定できません: {values}")
        self._inverse_scale = values
        self._inverse_reciprocal = tuple(1.0 / item for item in values)

    @property
    def segmentScaleCompensate(self):
        """bool: Trueなら、:attr:`inverseScale` で親のスケールを打ち消す。

        既定はTrue。Falseなら、:attr:`matrix` はinverseScaleを使わない(inverseScaleの値は残る)。
        boolでない値の代入はTypeError。
        """
        return self._segment_scale_compensate

    @segmentScaleCompensate.setter
    def segmentScaleCompensate(self, value):
        self._segment_scale_compensate = _require_bool(value, "segmentScaleCompensate")

    @property
    def matrix(self):
        """Matrix: すべての値を合成したローカルのマトリクス。

        jointOrientと、segmentScaleCompensateがTrueのときのinverseScaleも含む。
        計算は :meth:`asTransformation` の :attr:`~mlib.maths.transformation.Transformation.matrix` と同じ。
        """
        return self.asTransformation().matrix

    def asTransformation(self):
        """同じ変換を表す :class:`~mlib.maths.transformation.Transformation` を作る。

        segmentScaleCompensateがFalseなら、inverseScaleは1にして渡す(Transformationは常にinverseScaleで打ち消すため)。

        Returns:
            Transformation: 新しい値。:attr:`matrix` は自身と同じ。
        """
        return Transformation(
            rotateOrder=self._rotate_order,
            translate=self._translate,
            rotate=_MEuler(*self._rotate, self._rotate_order),
            scale=self._scale,
            shear=self._shear,
            rotateAxis=_MQuaternion(*self._rotate_axis),
            jointOrient=_MQuaternion(*self._joint_orient),
            rotatePivot=self._rotate_pivot,
            rotatePivotTranslate=self._rotate_pivot_translate,
            scalePivot=self._scale_pivot,
            scalePivotTranslate=self._scale_pivot_translate,
            inverseScale=self._inverse_scale if self._segment_scale_compensate else (1.0, 1.0, 1.0),
        )

    def copy(self):
        """同じ値を持つ、別のオブジェクトを作る。

        Returns:
            XformMatrix: 自身と同じ型の新しい値。
        """
        return type(self)(self)

    def isEquivalent(self, other, tolerance=_TOLERANCE):
        """すべての値が、許容差の中で一致するかを判定する。

        segmentScaleCompensateは完全に一致することを求める。

        Args:
            other (XformMatrix): 比べる相手。
            tolerance (float): 成分ごとの許容差。0以上。既定は ``_TOLERANCE``。

        Returns:
            bool: segmentScaleCompensateが同じで、ほかのすべての成分の差がtolerance以下ならTrue。

        Raises:
            TypeError: otherがXformMatrixでない、またはtoleranceが数値でない場合。
            ValueError: toleranceが負・有限でない場合。
        """
        tolerance = _checked_tolerance(tolerance)
        if not isinstance(other, XformMatrix):
            raise TypeError("otherはXformMatrixで指定してください")
        mine, theirs = self._xform_values(), other._xform_values()
        if mine[-1] != theirs[-1]:
            return False
        return all(abs(a - b) <= tolerance for a, b in zip(mine[:-1], theirs[:-1]))

    def _set_identity(self):
        """何も変換しない値にする。"""
        self._scale = (1.0, 1.0, 1.0)
        self._rotate = (0.0, 0.0, 0.0)
        self._rotate_order = 0
        self._translate = self._shear = (0.0, 0.0, 0.0)
        self._scale_pivot = self._scale_pivot_translate = (0.0, 0.0, 0.0)
        self._rotate_pivot = self._rotate_pivot_translate = (0.0, 0.0, 0.0)
        self._rotate_axis = self._joint_orient = (0.0, 0.0, 0.0, 1.0)
        self._inverse_scale = self._inverse_reciprocal = (1.0, 1.0, 1.0)
        self._segment_scale_compensate = True

    def _copy_from(self, source):
        """別のXformMatrixの値を写す。

        Args:
            source (XformMatrix): コピー元。
        """
        for name in self.__slots__:
            setattr(self, name, getattr(source, name))

    def _copy_from_transformation(self, source):
        """Transformationの値を写す。segmentScaleCompensateはTrueにする。

        Args:
            source (Transformation): コピー元。
        """
        rotation = source.rotate
        self.scale = source.scaleValue
        self._rotate, self._rotate_order = _finite_vector((rotation.x, rotation.y, rotation.z), 3, "rotate"), rotation.order
        self.translate = source.translate
        self.shear = source.shearValue
        self.scalePivot = source.scalePivotValue
        self.scalePivotTranslate = source.scalePivotTranslate
        self.rotatePivot = source.rotatePivotValue
        self.rotatePivotTranslate = source.rotatePivotTranslate
        self.rotateAxis = source.rotateAxis
        self.jointOrient = source.jointOrient
        self.inverseScale = source.inverseScale
        self._segment_scale_compensate = True

    @classmethod
    def _from_xform(cls, values):
        """Mayaのxformのデータの37個の値から作る。

        並びは、scale(3)・rotate(3。ラジアン)・回転順序(0〜5)・translate(3)・shear(3)・scalePivot(3)・
        scalePivotTranslate(3)・rotatePivot(3)・rotatePivotTranslate(3)・rotateAxis(クォータニオンのxyzw)・
        jointOrient(クォータニオンのxyzw)・親のスケールの逆数(3)・segmentScaleCompensate。距離はcm(内部単位)。

        Args:
            values (Iterable[float | int | bool | str]): 37個の値。最後はboolか ``"yes"``・``"no"``。

        Returns:
            XformMatrix: 新しい値。

        Raises:
            TypeError: 数でない値がある場合、または最後の値がboolでも ``"yes"``・``"no"`` でもない場合。
            ValueError: 値の数が37でない場合、回転順序が0〜5の整数でない場合、または親のスケールの逆数に0がある場合。
        """
        numbers, flag = _xform_numbers(values)
        self = cls()
        self._scale = tuple(numbers[0:3])
        self._rotate = tuple(numbers[3:6])
        self._rotate_order = int(numbers[6])
        for name, start in _TRIPLES:
            setattr(self, name, tuple(numbers[start : start + 3]))
        self._rotate_axis = tuple(numbers[25:29])
        self._joint_orient = tuple(numbers[29:33])
        # 書き戻したときに同じ値になるよう、Mayaが保存した逆数をそのまま持つ。
        self._inverse_reciprocal = tuple(numbers[33:36])
        self._inverse_scale = tuple(1.0 / item for item in self._inverse_reciprocal)
        self._segment_scale_compensate = flag
        return self

    def _xform_values(self):
        """Mayaのxformのデータの37個の値を返す。

        並びは :meth:`_from_xform` と同じ。回転順序はint、最後はbool。

        Returns:
            tuple: 36個の数と、segmentScaleCompensateのbool。
        """
        values = [*self._scale, *self._rotate, self._rotate_order]
        for name, _start in _TRIPLES:
            values += getattr(self, name)
        values += [*self._rotate_axis, *self._joint_orient, *self._inverse_reciprocal, self._segment_scale_compensate]
        return tuple(values)
