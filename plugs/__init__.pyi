# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""アトリビュートを扱うクラスを公開し、Mayaのアトリビュートの型との対応を決める。"""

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

__all__ = ['BoolPlug', 'CompoundPlug', 'Double3Plug', 'DoubleAnglePlug', 'DoubleLinearPlug', 'DoublePlug', 'EnumPlug', 'FloatPlug', 'LongPlug', 'MatrixPlug', 'MessagePlug', 'MultiPlug', 'NurbsCurvePlug', 'Plug', 'Plugs', 'RampPlug', 'ShortPlug', 'StringPlug', 'TimePlug', 'XformMatrixPlug']
_WRAPPER_CLASSES: dict
