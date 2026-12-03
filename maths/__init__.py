"""mlibの数学型と、変換の計算。

Vector系・Quaternion・EulerRotate・Matrix・Transformationは、OpenMaya API 2.0
(``maya.api.OpenMaya``)のMVector / MQuaternion / MEulerRotation / MMatrix / MTransformationMatrixを
継承した、値を書き換えられる型。そのままom2の関数へ渡せる。計算の意味はom2と同じ。
XformMatrixは、Mayaがマトリクスのアトリビュートに保存するxformのデータの値で、om2の型を継承しない。
NurbsCurveDataは、Mayaがnurbs curveのデータのアトリビュートに保存するカーブの形(次数・形・ノット・CV)の値で、om2の型を継承しない。

easingだけは、標準ライブラリのmathだけを使う関数の集まり(シーンには触れない)。
``MSpace`` は ``maya.api.OpenMaya.MSpace`` (空間の指定)を、そのままここからも使えるようにしたもの。
"""

from maya.api.OpenMaya import MSpace

from . import easing
from .eulerRotate import EulerRotate
from .matrix import Matrix
from .nurbsCurveData import NurbsCurveData
from .quaternion import Quaternion
from .scale import Scale
from .shear import Shear
from .transformation import Transformation
from .translate import Translate
from .vector import Vector
from .xformMatrix import XformMatrix

# importlib.reloadしてもモジュールの辞書は残るので、廃止した公開名をはっきり取り除く。
for _obsolete in ("Translation", "EulerRotation", "Rotate"):
    globals().pop(_obsolete, None)

__all__ = [
    "EulerRotate",
    "MSpace",
    "Matrix",
    "NurbsCurveData",
    "Quaternion",
    "Scale",
    "Shear",
    "Transformation",
    "Translate",
    "Vector",
    "XformMatrix",
    "easing",
]
