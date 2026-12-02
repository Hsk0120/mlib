# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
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
from typing import Any, Iterable
from mlib.maths.matrix import Matrix

_MQuaternion: Any
_MEuler: Any
_TOLERANCE: float
_XFORM_SIZE: int
_TRIPLES: tuple

def _three(value: Iterable[float] | om2.MVector | om2.MPoint, name: str) -> tuple[float, float, float]:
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
    ...

def _quaternion_values(value: om2.MQuaternion | om2.MEulerRotation | Iterable[float], name: str) -> tuple[float, float, float, float]:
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
    ...

def _xform_numbers(values: Iterable[float | int | bool | str]) -> tuple[list[float], bool]:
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
    ...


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
    __slots__: tuple
    __hash__: None
    def __init__(self, value: XformMatrix | om2.MTransformationMatrix | om2.MMatrix | Iterable[float] | None = ..., *, translate: Iterable[float] | None = ..., rotate: Iterable[float] | om2.MEulerRotation | om2.MQuaternion | None = ..., rotateOrder: int | None = ..., scale: Iterable[float] | None = ..., shear: Iterable[float] | None = ..., rotateAxis: om2.MQuaternion | om2.MEulerRotation | Iterable[float] | None = ..., jointOrient: om2.MQuaternion | om2.MEulerRotation | Iterable[float] | None = ..., rotatePivot: Iterable[float] | None = ..., rotatePivotTranslate: Iterable[float] | None = ..., scalePivot: Iterable[float] | None = ..., scalePivotTranslate: Iterable[float] | None = ..., inverseScale: Iterable[float] | None = ..., segmentScaleCompensate: bool | None = ...) -> None:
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
        ...
    def __eq__(self, other: object) -> bool:
        """すべての値が完全に一致するかを比べる。

        Args:
            other (object): 比べる相手。

        Returns:
            bool: XformMatrixで、すべての値が一致すればTrue。違う型はNotImplemented。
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
            str: translate・rotate・scale・segmentScaleCompensateを並べた文字列。
        """
        ...
    @property
    def translate(self) -> Translate:
        """Translate: 平行移動(cm)。"""
        ...
    @translate.setter
    def translate(self, value): ...
    @property
    def rotate(self) -> EulerRotate:
        """EulerRotate: 回転(ラジアン)。

        回転順序も持つ。
        """
        ...
    @rotate.setter
    def rotate(self, value): ...
    @property
    def rotateOrder(self) -> int:
        """int: 回転順序。

        0(xyz)〜5(zyx)。代入すると、向きを保ったまま回転順序を変える。
        """
        ...
    @rotateOrder.setter
    def rotateOrder(self, value): ...
    @property
    def scale(self) -> Scale:
        """Scale: スケール。"""
        ...
    @scale.setter
    def scale(self, value): ...
    @property
    def shear(self) -> Shear:
        """Shear: シアー(XY・XZ・YZ)。"""
        ...
    @shear.setter
    def shear(self, value): ...
    @property
    def rotateAxis(self) -> Quaternion:
        """Quaternion: rotateAxisの回転。

        Mayaが保存した値を正規化せずにそのまま持つ。
        """
        ...
    @rotateAxis.setter
    def rotateAxis(self, value): ...
    @property
    def jointOrient(self) -> Quaternion:
        """Quaternion: jointOrientの回転。

        Joint以外のxformのデータでは回転なし。Mayaが保存した値を正規化せずにそのまま持つ。
        """
        ...
    @jointOrient.setter
    def jointOrient(self, value): ...
    @property
    def rotatePivot(self) -> Translate:
        """Translate: 回転ピボット(cm)。"""
        ...
    @rotatePivot.setter
    def rotatePivot(self, value): ...
    @property
    def rotatePivotTranslate(self) -> Translate:
        """Translate: 回転ピボットの補正の移動(cm)。"""
        ...
    @rotatePivotTranslate.setter
    def rotatePivotTranslate(self, value): ...
    @property
    def scalePivot(self) -> Translate:
        """Translate: スケールピボット(cm)。"""
        ...
    @scalePivot.setter
    def scalePivot(self, value): ...
    @property
    def scalePivotTranslate(self) -> Translate:
        """Translate: スケールピボットの補正の移動(cm)。"""
        ...
    @scalePivotTranslate.setter
    def scalePivotTranslate(self, value): ...
    @property
    def inverseScale(self) -> Scale:
        """Scale: 親のスケール(jointの ``inverseScale`` アトリビュートと同じ値。逆数ではない)。

        既定は1。Mayaはxformのデータに逆数で保存するので、読み書きのときに1/値へ変える。
        :attr:`segmentScaleCompensate` がTrueなら、:attr:`matrix` で1/値を掛けて打ち消す。
        0の成分は代入できない(ValueError)。
        """
        ...
    @inverseScale.setter
    def inverseScale(self, value): ...
    @property
    def segmentScaleCompensate(self) -> bool:
        """bool: Trueなら、:attr:`inverseScale` で親のスケールを打ち消す。

        既定はTrue。Falseなら、:attr:`matrix` はinverseScaleを使わない(inverseScaleの値は残る)。
        boolでない値の代入はTypeError。
        """
        ...
    @segmentScaleCompensate.setter
    def segmentScaleCompensate(self, value): ...
    @property
    def matrix(self) -> Matrix:
        """Matrix: すべての値を合成したローカルのマトリクス。

        jointOrientと、segmentScaleCompensateがTrueのときのinverseScaleも含む。
        計算は :meth:`asTransformation` の :attr:`~mlib.maths.transformation.Transformation.matrix` と同じ。
        """
        ...
    def asTransformation(self) -> Transformation:
        """同じ変換を表す :class:`~mlib.maths.transformation.Transformation` を作る。

        segmentScaleCompensateがFalseなら、inverseScaleは1にして渡す(Transformationは常にinverseScaleで打ち消すため)。

        Returns:
            Transformation: 新しい値。:attr:`matrix` は自身と同じ。
        """
        ...
    def copy(self) -> XformMatrix:
        """同じ値を持つ、別のオブジェクトを作る。

        Returns:
            XformMatrix: 自身と同じ型の新しい値。
        """
        ...
    def isEquivalent(self, other: XformMatrix, tolerance: float = ...) -> bool:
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
        ...
    def _set_identity(self):
        """何も変換しない値にする。"""
        ...
    def _copy_from(self, source: XformMatrix):
        """別のXformMatrixの値を写す。

        Args:
            source (XformMatrix): コピー元。
        """
        ...
    def _copy_from_transformation(self, source: Transformation):
        """Transformationの値を写す。segmentScaleCompensateはTrueにする。

        Args:
            source (Transformation): コピー元。
        """
        ...
    @classmethod
    def _from_xform(cls, values: Iterable[float | int | bool | str]) -> XformMatrix:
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
        ...
    def _xform_values(self) -> tuple:
        """Mayaのxformのデータの37個の値を返す。

        並びは :meth:`_from_xform` と同じ。回転順序はint、最後はbool。

        Returns:
            tuple: 36個の数と、segmentScaleCompensateのbool。
        """
        ...
