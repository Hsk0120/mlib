"""アトリビュートを扱うクラスを公開し、Mayaのアトリビュートの型との対応を決める。"""

# reloadはモジュール辞書を保持するため、前回の公開名を取り除く。
for _name in globals().get("__all__", ()):
    globals().pop(_name, None)

# 旧初期化状態を、読み込み済みセッションに残さない。
for _name in ("_discovered_wrappers", "_discovered_exports", "discover_node_package", "discover_plug_package", "TYPE_CHECKING"):
    globals().pop(_name, None)

from .plug import Plug, Plugs
from .multiPlug import MultiPlug
from .rampPlug import RampPlug
from .compoundPlug import CompoundPlug
from .boolPlug import BoolPlug
from .double3Plug import Double3Plug
from .doubleAnglePlug import DoubleAnglePlug
from .doubleLinearPlug import DoubleLinearPlug
from .doublePlug import DoublePlug
from .enumPlug import EnumPlug
from .floatPlug import FloatPlug
from .longPlug import LongPlug
from .matrixPlug import MatrixPlug
from .messagePlug import MessagePlug
from .nurbsCurvePlug import NurbsCurvePlug
from .shortPlug import ShortPlug
from .stringPlug import StringPlug
from .timePlug import TimePlug
from .xformMatrixPlug import XformMatrixPlug

# 公開名と型対応は別の責務として明示する。
__all__ = [
    "BoolPlug",
    "CompoundPlug",
    "Double3Plug",
    "DoubleAnglePlug",
    "DoubleLinearPlug",
    "DoublePlug",
    "EnumPlug",
    "FloatPlug",
    "LongPlug",
    "MatrixPlug",
    "MessagePlug",
    "MultiPlug",
    "NurbsCurvePlug",
    "Plug",
    "Plugs",
    "RampPlug",
    "ShortPlug",
    "StringPlug",
    "TimePlug",
    "XformMatrixPlug",
]

_WRAPPER_CLASSES = {
    "bool": BoolPlug,
    "double": DoublePlug,
    "double3": Double3Plug,
    "doubleAngle": DoubleAnglePlug,
    "doubleLinear": DoubleLinearPlug,
    "enum": EnumPlug,
    "float": FloatPlug,
    "long": LongPlug,
    "matrix": MatrixPlug,
    "message": MessagePlug,
    "nurbsCurve": NurbsCurvePlug,
    "short": ShortPlug,
    "string": StringPlug,
    "time": TimePlug,
}
