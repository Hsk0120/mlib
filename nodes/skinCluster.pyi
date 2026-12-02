# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""skinClusterのインフルエンスと、先頭の形状の頂点/CVウェイトを取得・編集する。"""

import math
from collections.abc import Mapping
from contextlib import contextmanager
from decimal import ROUND_FLOOR, Decimal, localcontext
from itertools import groupby
from typing import List
import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds
from ..core.fastWrite import require_range, require_unlocked, require_writable, set_attr
from ..core.ngSkinLayers import _layer_api, _move_layer_weights
from ..core.nodeEdit import require_editable
from ..core.object import Object
from ..decorator import _edit_context, _pick_alias, _require_bool, preservedSelection, undoChunk
from ..maths import easing
from ..util import _MIRROR_PLANES, _UNSET, _finite, _mirror_axis, _PointGrid, _require_number, _world_space
from .dagNode import DagNode
from .geometryFilter import GeometryFilter
from .joint import Joint, _unlocked_influences
from .node import Node, Nodes
from typing import Any, Callable, Iterable, Iterator, Literal, Sequence
from mlib._stubtypes import GeneratorContextManager
from mlib.common.namespace import Namespace
from mlib.components.component import Component
from mlib.components.component import Components
from mlib.components.vertex import Vertex
from mlib.components.vertex import Vertices
from mlib.json.nameMapping import NameMapping
from mlib.json.validationReport import ValidationReport
from mlib.nodes.container import Container
from mlib.nodes.dagPose import DagPose
from mlib.nodes.mesh import Mesh
from mlib.nodes.objectSet import ObjectSet
from mlib.nodes.reference import Reference
from mlib.nodes.shadingEngine import ShadingEngine
from mlib.plugs.plug import Plug
from mlib.plugs.plug import Plugs
from types import ModuleType
from typing import overload
import os
import pathlib

_move_joints_skins: set

def _set_move_joints_mode(name: str, state: bool) -> None:
    """moveJointsModeを切り替え、mlibが覚えている状態も更新する。

    Args:
        name (str): skinClusterの名前。
        state (bool): Trueならモードを開始、Falseなら終了する。

    Returns:
        None: 値を返さない。
    """
    ...

def _get_move_joints_mode(name: str) -> bool:
    """moveJointsModeが有効かを返す。

    Mayaの照会が値を返せばそれを使い、Noneなら(mayapyなど)mlibで切り替えた記録から決める。
    cmdsで直接切り替えた状態は、照会が値を返さない環境では分からないため、Falseとみなす。

    Args:
        name (str): skinClusterの名前。

    Returns:
        bool: 有効ならTrue。
    """
    ...

def _finite_number(value: object) -> bool:
    """有限の数値かを判定する。boolは数値として扱わない。

    Args:
        value (object): 判定する値。

    Returns:
        bool: int・floatの有限の値ならTrue。
    """
    ...


class SkinCluster(GeometryFilter):
    """skinClusterを扱うクラス。

    インフルエンスと、先頭に出力しているMeshの頂点、NURBSカーブ/サーフェスのCVウェイトを取得・編集する。

    このクラスのオブジェクトは、作ったときの先頭のジオメトリの名前・DAGパスと、
    自身のMFnSkinClusterを持つ。ウェイトのvertices引数は頂点/CVの参照・名前・通し番号を受ける。
    周期NURBSでは独立CVだけを対象とし、重複CVの指定は対応する先頭側へ読み替える。
    複数のジオメトリをまとめて編集することはしない。
    get/setWeights・get/setBlendWeightsとJSON保存復元がNURBSに対応する。
    smoothWeights・getInfluenceVertices・redistributeWeights・invertShapeはMesh専用。

    インフルエンスの番号は2種類あり、区別して扱う。

    - influenceObjects()が返す並びの順番(物理的な順番)。
    - weights[]へ書き込むときに使う論理番号。

    Examples:
        >>> skin = mlib.getNode("pCylinder1").getSkinClusters()[0]
        >>> skin.getInfluences()
        >>> skin.getWeights("joint1", components="pCylinder1.vtx[0:10]")
        >>> skin.pruneWeights(0.01)
    """
    def __init__(self, node: Node | str | om2.MObject | om2.MDagPath) -> None:
        """skinClusterの名前、またはMayaのオブジェクトからオブジェクトを作る。

        既存のskinClusterを取得するためだけに使う。新しくバインドするときは
        :func:`mlib.bindSkin <mlib.cmds.bindSkin.bindSkin>` を使う。
        引数は :class:`~mlib.nodes.node.Node` と同じ。ジオメトリの無いskinClusterも包める
        (ウェイトなど形状を使うメソッドを呼んだときに、ジオメトリが無ければIndexErrorになる)。
        先頭のジオメトリだけを扱う。Mesh・NURBSカーブ/サーフェスのウェイトを扱う。

        Args:
            node (Node | str | om2.MObject | om2.MDagPath): skinClusterの名前、mlibのオブジェクト、またはAPIのオブジェクト。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 入力の型が対応していない場合。
            RuntimeError: ノードを解決できない場合。
        """
        ...
    @property
    def _geometry_path(self) -> om2.MDagPath:
        """先頭のジオメトリのMDagPath。最初に使ったときに取得して覚える。

        Returns:
            om2.MDagPath: shapeまでたどったDAGパス。

        Raises:
            IndexError: ジオメトリが無い場合。
        """
        ...
    @property
    def _geometry_name(self) -> str:
        """先頭のジオメトリの名前(フルパス)。最初に使ったときに取得して覚える。

        Returns:
            str: ジオメトリの名前。

        Raises:
            IndexError: ジオメトリが無い場合。
        """
        ...
    def mfn(self) -> oma2.MFnSkinCluster:
        """このskinClusterのMFnSkinClusterを取得する。

        呼び出すたびに新しく作る。``oma2.MFnSkinCluster`` は ``om2.MFnDependencyNode`` の派生クラス。
        :meth:`Node.mfn` の決まりどおり、内部で使い回しているfunction setとは別のものを返す。

        Returns:
            oma2.MFnSkinCluster: このskinClusterのfunction set。

        Raises:
            RuntimeError: ノードが破棄されている場合(削除した後、Undoの記録からも消えた場合)。
        """
        ...
    def deforms(self, geometry: str | Node) -> bool:
        """指定した形状を、このskinClusterが変形しているかを調べる。

        探し方は :meth:`mlib.nodes.DagNode.getSkinClusters` と同じ。Shapeならそれ自身、Transformなら
        直下のShape(中間オブジェクトを除く)のヒストリを上流へたどり、出力先がその形状になっているskinClusterを探す。
        Jointは形状を持たないのでFalseになる。インフルエンスとして登録されているかは :meth:`hasInfluence` で調べる。

        Args:
            geometry (str | Node): 調べる形状、またはそのtransform。

        Returns:
            bool: このskinClusterが形状を変形していればTrue。DAGノードでないものもFalse。

        Raises:
            TypeError: geometryがノードとして扱えない型の場合。
            RuntimeError: その名前のノードが無い場合、またはMayaの検索が失敗した場合。
        """
        ...
    def copyWeightsTo(self, target: str | Node, *, surfaceAssociation: str = ..., influenceAssociation: str | Sequence[str] = ..., uvSpace: tuple[str, str] | None = ..., sampleSpace: int = ..., normalize: bool = ...) -> SkinCluster:
        """別のskinClusterへ、表面またはUVの対応に従ってウェイトを転送する。

        転送先にSkin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        転送先には、skinClusterのほか、形状(Shape)やその親のTransformも指定できる。

        - 形状を変形しているskinClusterがあれば、そこへ転送する。
        - 無ければ、自身のすべてのインフルエンスと同じmaxInfluencesで、
          :func:`mlib.bindSkin <mlib.cmds.bindSkin.bindSkin>` でバインドしてから転送する。

        バインドと転送は、1回のUndoで戻せる。Maya 2023ではロックされたweightList内の値をUndoで戻せないため、転送前に拒否する。
        OpenMayaにはバインドやコピーのAPIが無いため、fast引数は持たない。
        Maya標準のcopySkinWeightsと同じく、転送先skinCluster・Shapeやインフルエンスの
        lockInfluenceWeightsがロックされていても書き換える。Maya 2023以外ではweightListのロックも保護条件には使わない。

        Args:
            target (str | Node): 転送先のskinCluster、または形状かその親のTransform。
            surfaceAssociation (str): closestPoint・rayCast・closestComponentのいずれか。uvSpace指定時はUVで対応付ける。既定は ``"closestPoint"``。
            influenceAssociation (str | Sequence[str]): closestJoint・closestBone・label・name・oneToOneを優先順に指定する。
                既定はname、次にclosestJoint。未対応のインフルエンスがある場合の扱いはMayaに従う。
            uvSpace (tuple[str, str] | None): コピー元・先のUVセット名。両方が全フェースへUVを割り当てたMeshであることを、バインド前に検査する。
                重なったUVでの対応先は一意とは限らない。Noneなら表面で対応付ける。既定はNone。
            sampleSpace (int): Mayaの表面照合空間。0はワールド、1はモデル空間。Transformの位置の差を相殺する指定ではない。既定は0。
            normalize (bool): Trueなら転送後にウェイトを正規化する。既定はTrue。

        Returns:
            SkinCluster: ウェイトを書き込んだ転送先。新しくバインドした場合は、そのskinCluster。

        Raises:
            TypeError: 引数の型が違う、転送先がskinClusterでも形状でもない、またはUV転送の対象がMeshでない場合。
            ValueError: 対応方式・空間・UVセットの指定が不正、UVが未割り当て、転送先が自身、または形状を複数のskinClusterが変形している場合。
            RuntimeError: 転送先の名前のノードが無い、転送先にSkin Toolsのレイヤーがある、Maya 2023で転送先weightList内にロックがある、
                またはMayaがバインドや転送を拒否した場合。

        Note:
            指定を省略したときは、closestPointとname/closestJointで対応付け、転送後に正規化する。
            基準になる姿勢が違う場合の補正や、メッシュの頂点を減らすことはしない。
        """
        ...
    def mirrorWeights(self, plane: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., *, positiveToNegative: bool = ..., surfaceAssociation: Literal["closestPoint", "rayCast", "closestComponent"] = ..., influenceAssociation: Literal["closestJoint", "closestBone", "label", "name", "oneToOne"] | Sequence[Literal["closestJoint", "closestBone", "label", "name", "oneToOne"]] = ..., normalize: bool = ...) -> None:
        """自身の形状の片側のウェイトを、鏡映面の反対側へ写す。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        ``cmds.copySkinWeights(sourceSkin=自身, destinationSkin=自身, mirrorMode=plane, ...)`` を実行し、
        1回のUndoにまとめる。OpenMayaにはミラーのAPIが無いため、fast引数は持たない。

        Args:
            plane (Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int): 鏡映面の指定。次のどれかで指定する。
                既定の ``"YZ"`` (``"x"`` と同じ)は、X軸方向の左右反転になる。

                - 鏡映面: ``"YZ"``・``"XZ"``・``"XY"``。文字の順番と大文字・小文字は問わない。
                - 反転する軸: ``"x"``・``"y"``・``"z"``。xはYZ、yはXZ、zはXYと同じ。
                - 番号: 0・1・2。
            positiveToNegative (bool): Trueなら、面の正の側(YZならX>0)から負の側へ写す。
                Falseなら、負の側から正の側へ写す(``mirrorInverse=True``)。
            surfaceAssociation (Literal["closestPoint", "rayCast", "closestComponent"]): 頂点の対応の付け方。既定は ``"closestPoint"``。
            influenceAssociation (Literal["closestJoint", "closestBone", "label", "name", "oneToOne"] | Sequence[Literal["closestJoint", "closestBone", "label", "name", "oneToOne"]]): インフルエンスの対応の付け方を、
                優先する順に1〜3個指定する。
                ジョイントのラベル(side/type)を設定してあれば、``("label", "closestJoint")`` が確実。
                既定が :meth:`copyWeightsTo` (``("name", "closestJoint")``)と違うのは、ミラーでは左右のインフルエンスの名前が
                違うため、名前では対応を付けられないから。
            normalize (bool): Trueなら、写した後に各頂点を正規化する(copySkinWeightsのnormalize)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 引数の型が正しくない場合。
            ValueError: 面や対応の付け方の名前が正しくない場合、またはインフルエンスの対応の付け方が
                0個・4個以上・重複している場合。
            RuntimeError: ノードが無効な場合、skinClusterがロックされているかリファレンスの場合、
                ``weightList`` かその要素がロックされている場合(Mayaはこれらのロックを見ずに書くため、書く前に確かめる。)、
                またはMayaがミラーを拒否した場合。
        """
        ...
    def pruneWeights(self, threshold: float, *, normalize: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """先頭の形状の各頂点/CVで、しきい値より小さなウェイトを0にする。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        ``cmds.skinPercent(skin, mesh, pruneWeights=threshold)`` と同じように動く。

        - 値が ``0 < w < threshold`` のインフルエンスを0にする。しきい値と等しい値は残す。
        - ロックしていないインフルエンスがすべてしきい値より小さくなる頂点は、0にも正規化もしない。
        - lockInfluenceWeightsが有効なインフルエンスは0にせず、正規化でも値を変えない。

        値が変わった頂点・列だけを書き込む。通常はcmds.setAttrで書き込み、1回のUndoで戻せる。
        ``fast=True`` では、:meth:`setWeights` のfastと同じく、すべての対象を書き込めるかを先に調べてから、
        OpenMayaでウェイトのPlugへ直接書き込む。Undoには記録しない。

        Args:
            threshold (float): しきい値。0以上の有限な数で指定する。boolは指定できない。
            normalize (bool): Trueなら、上に書いた0にしない頂点を除くすべての頂点(0にする値が無い頂点も含む)で、
                ロックしていないインフルエンスの比率を保ったまま、合計を1(ロックした分を除いた残り)へ戻す。
                ロックしていないインフルエンスがすべて0の頂点は変えない。
                ロックが無ければ、skinPercentの結果と同じ値になる。Falseなら0にするだけで、ほかの値は変えない。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: thresholdが数値でない場合、またはnormalize・fast・checkがboolでない場合。
            ValueError: thresholdが負・有限でない場合、または正規化する頂点に、負の値・有限でない値・
                合計が1を超えるロックした値がある場合。
            RuntimeError: Skin Toolsのレイヤーがある場合、ウェイトがロックされている・入力が接続されている場合、
                またはMayaが書き込みを拒否した場合。
        """
        ...
    def limitInfluences(self, count: int, *, vertices: Component | Components | int | str | Iterable | None = ..., fast: bool = ..., check: bool = ...) -> None:
        """先頭の形状の各頂点/CVで、ウェイトを持つインフルエンスの数をcount以下にする。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。

        - ロックしたインフルエンス(lockInfluenceWeights)は0にせず、先に数に入れる(ロックだけでcountを超えても残す)。
        - 残りは値の大きい順に残し、ほかを0にする。同じ値なら :meth:`getInfluences` の順の早いものを残す。
        - 0にした頂点は、ロックしていない残りの比率を保ったまま、合計を1(ロックした分を除いた残り)へ戻す。
        - 数がcount以下の頂点と、ロックしていない値がすべて0になる頂点は変えない。

        値が変わった頂点・列だけを書き込む。書き込み方は :meth:`pruneWeights` と同じ(通常は1回のUndoで戻せる)。

        Args:
            count (int): 1頂点あたりの最大数。1以上の整数で指定する。boolは指定できない。
            vertices (Component | Components | int | str | Iterable | None): 対象の頂点。番号の規則は :meth:`getWeights` と同じ。
                Noneならすべての頂点。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: countが整数でない場合、fast・checkがboolでない場合、またはverticesが頂点でない場合。
            ValueError: countが1未満の場合、verticesが別の形状・重複の場合、または変える頂点に負の値・有限でない値・
                合計が1を超えるロックした値がある場合。
            IndexError: verticesの番号が範囲外の場合。
            RuntimeError: Skin Toolsのレイヤーがある場合、verticesの名前のノードが無い場合、
                ウェイトがロックされている・入力が接続されている場合、またはMayaが書き込みを拒否した場合。
        """
        ...
    def roundWeights(self, ndigits: int = ..., *, vertices: Component | Components | int | str | Iterable | None = ..., fast: bool = ..., check: bool = ...) -> None:
        """先頭の形状の各頂点/CVのウェイトを、小数ndigits桁に丸める。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。

        - ロックしたインフルエンス(lockInfluenceWeights)は丸めない。
        - 丸めで生じた合計のずれ(1との差)は、丸めた後で最も大きいロックしていない値に足して吸収する
          (0未満にはしない。吸収した値はndigits+3桁に丸める)。
        - ロックしていないインフルエンスが無い頂点は変えない。

        値が変わった頂点・列だけを書き込む。書き込み方は :meth:`pruneWeights` と同じ(通常は1回のUndoで戻せる)。

        Args:
            ndigits (int): 残す小数の桁数(Pythonの ``round`` の ``ndigits`` と同じ)。1以上の整数で指定する。boolは指定できない。既定は3。
            vertices (Component | Components | int | str | Iterable | None): 対象の頂点。番号の規則は :meth:`getWeights` と同じ。
                Noneならすべての頂点。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: ndigitsが整数でない場合、fast・checkがboolでない場合、またはverticesが頂点でない場合。
            ValueError: ndigitsが1未満の場合、verticesが別の形状・重複の場合、または有限でない値がある場合。
            IndexError: verticesの番号が範囲外の場合。
            RuntimeError: Skin Toolsのレイヤーがある場合、verticesの名前のノードが無い場合、
                ウェイトがロックされている・入力が接続されている場合、またはMayaが書き込みを拒否した場合。
        """
        ...
    def getInfluences(self, *, locked: bool | None = ..., unused: bool | None = ...) -> Nodes:
        """登録されているインフルエンスを取得する。

        並びはAPIのinfluenceObjects()の順(物理的な順番)になる。``locked``・``unused`` で絞れる
        (Noneは絞らない、Trueなら当てはまるものだけ、Falseなら当てはまらないものだけ)。

        Args:
            locked (bool | None): ウェイトをロック(lockInfluenceWeights)しているかで絞る。既定はNone。
            unused (bool | None): ウェイトを持たない(使っていない)かで絞る。ごく小さな値でも使っているものとして扱い、
                しきい値で切り捨てることはしない。すべてのジオメトリについてMFnSkinClusterで判定する。既定はNone。

        Returns:
            Nodes: influenceObjects()のDAGパスから作った新しいオブジェクト。すべてJointならJoints。
                登録されている型に応じて、Joint以外も返す。リストの中の位置は、weights[]の論理番号と同じとは限らない。
                ノードを複製することはない。

        Raises:
            TypeError: locked・unusedがboolでもNoneでもない場合。
            RuntimeError: unusedを指定して、skinClusterが無効な場合、または取得に失敗した場合。
        """
        ...
    def getInfluenceIndex(self, influence: str | Node) -> int:
        """インフルエンスに対応するmatrix/bindPreMatrix/weightsの論理番号を取得する。

        Args:
            influence (str | Node): 登録済みのインフルエンスを1つ指定する。

        Returns:
            int: 疎になり得る論理番号。getInfluencesの一覧の位置とは異なる。

        Raises:
            TypeError: 入力がノードとして扱えない場合。
            ValueError: 未登録、または1つでない場合。
            RuntimeError: skinClusterが無効な場合。
        """
        ...
    def setDropoffRate(self, influence: str | Node, value: float) -> None:
        """指定インフルエンスの減衰率を変え、Mayaでスキンウェイトを再計算する。

        手で調整したウェイトも変わる。単一Meshを変形する、ロック・入力接続・レイヤーのないスキンに限定する。
        通常Undoに対応する。fast引数は持たない(1回のskinClusterコマンドを使うため)。

        Args:
            influence (str | Node): 登録済みのインフルエンス。
            value (float): 0.1以上10以下の有限な減衰率。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: influenceまたはvalueの型が不正な場合。
            ValueError: 未登録のインフルエンス、またはvalueが範囲外の場合。
            RuntimeError: ロック・入力接続・レイヤーがあるか、Mayaが再計算を拒否した場合。
            NotImplementedError: 対象が単一Meshでない場合。
        """
        ...
    def smoothWeights(self, *, threshold: float = ..., iterations: int = ..., vertices: Component | Components | int | str | Iterable | None = ..., obeyMaxInfluences: bool | None = ..., geometryIndex: int | None = ...) -> None:
        """MeshのスキンウェイトをMaya標準の近傍スムーズ処理でならす。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        cmds.skinClusterのsmoothWeightsを1回実行する。対象は先頭のMesh(``geometryIndex`` を指定するとその番号の形状)の、
        verticesで指定した頂点(Noneなら全体)で、
        インフルエンスのロックは変更しない。Mayaのsmoothweightsは選んでいる頂点を対象にするため、
        実行の間だけ対象を選び、終わったら元の選択へ戻す(作業中の選択には左右されない)。
        結果はMayaのスムーズ処理に従う。fast引数は持たない(同等のOpenMaya操作が無いため)。Undoが有効なら1回で戻せる。

        Args:
            threshold (float): 周囲とのウェイト差のしきい値(``cmds.skinCluster`` の ``smoothWeights``)。0以上1以下。既定は0.5。
            iterations (int): 最大反復回数。1以上。既定は2。
            vertices (Component | Components | int | str | Iterable | None): 対象の頂点。Noneなら先頭のMesh全体。
                指定のしかたは :meth:`getWeights` と同じ。空なら何もしない。既定はNone。
            obeyMaxInfluences (bool | None): Trueなら、ならした後もインフルエンスの最大数(maxInfluences)を守る
                (``cmds.skinCluster`` の ``obeyMaxInfluences``)。NoneならMayaの既定。
            geometryIndex (int | None): 対象の形状の番号(``input``・``outputGeometry`` の論理番号。
                ``getGeometryIndices(geometry)`` で求める)。Noneなら先頭の形状。既定はNone。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: thresholdが数値でない場合、iterationsがintでない場合、obeyMaxInfluencesがbool・None以外の場合、
                頂点の入力の型が正しくない場合、またはgeometryIndexがintでない場合。
            ValueError: thresholdが範囲外、iterationsが1未満の場合、または頂点が重複している・別の形状のものである場合。
            IndexError: 頂点の番号が範囲外の場合、またはgeometryIndexの番号の形状が無い場合。
            RuntimeError: Skin Toolsのレイヤーがある場合、ノードが無効な場合、頂点の名前のノードが無い場合、
                skinClusterがロックされているかリファレンスの場合、
                ``weightList`` かその要素がロックされている場合(Mayaはこれらのロックを見ずに書くため、書く前に確かめる。)、
                またはMayaが編集を拒否した場合。
            NotImplementedError: 出力がMeshでない場合。
        """
        ...
    def addInfluences(self, joints: Joint | str | Iterable[Joint | str], *, weight: float = ..., lockWeights: bool = ...) -> None:
        """ジョイントを、インフルエンスとして登録する。

        すでにインフルエンスになっているものと、重ねて指定したものは無視する。
        ``cmds.skinCluster(edit=True, addInfluence=..., weight=0)`` で追加する。``weight`` が0より大きいときは、
        追加した後に ``cmds.skinPercent(transformValue=...)`` で、すべての点の値を ``weight`` にする
        (指定した順に1つずつ。ロックは最後に設定する)。全体を1回のUndoで戻せる。
        Skin Toolsのレイヤーがある場合は、weightが0の追加だけを受け付ける。

        Args:
            joints (Joint | str | Iterable[Joint | str]): 追加するジョイント。空なら何もしない。
            weight (float): 追加したインフルエンスの初めのウェイト。0以上1以下。既定は0(ほかのウェイトを変えない)。
                0より大きいと、skinPercentがその分をほかのインフルエンスから減らす(正規化の設定がinteractiveのとき。
                noneとpostでは、ほかのインフルエンスの値は変えない)。
            lockWeights (bool): Trueなら、追加したインフルエンスのウェイトをロックする。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: weightが数値でない場合、lockWeightsがboolでない場合、またはjointsの型が正しくない場合。
            ValueError: Joint以外を指定した場合、またはweightが0以上1以下の有限な値でない場合。編集する前に、すべての対象を確かめる。
            RuntimeError: 対象が無効な場合、jointsの名前のノードが無い場合、weightが0より大きくSkin Toolsのレイヤーがある場合、
                またはMayaが追加を拒否した場合。

        Note:
            weightが0のときは、すでにあるウェイトの配り直しや正規化はしない。すでにあるロックの設定も変えない。
            ``cmds.skinCluster(addInfluence=..., weight=...)`` に0より大きい値を渡すと、Undoで登録は戻っても、
            登録されていない番号にウェイトが残る(Mayaの動き)。そのため、追加とウェイトの設定を分けている。
        """
        ...
    def removeInfluences(self, influences: str | Node | Iterable | None = ..., *, unused: bool = ..., transferToParent: bool = ..., requireAncestor: bool = ..., repair: bool = ...) -> Nodes:
        """インフルエンスの登録を外す(1つでも複数でもよい)。

        ノードそのものは削除しない。
        ``influences`` に渡したインフルエンスを、階層の深いものから順に外す。親子のjointを一緒に渡してもよい。
        ``unused=True`` なら、ウェイトを持たない(使っていない)インフルエンスをすべて外す。
        Skin Toolsのレイヤーがある場合はunused=Trueを拒否する(無効なレイヤーで使っている可能性があるため)。

        ``transferToParent=True`` (既定)では、外す前に、同じskinClusterの中で外さずに残る最も近い祖先のインフルエンスへ
        ウェイトを足す(元のウェイトをそのまま足して、外すほうを0にする)。

        - 書き込むのは、外すインフルエンスにウェイトがある頂点の列だけ。ロックや入力の接続も、その要素についてだけ拒否する。
        - 登録の解除と残りの配り直しは、``cmds.skinCluster(edit=True, removeInfluence=...)`` に任せる。
        - ウェイトのロックは一時的に外してから外し、元の状態へ戻す。
        - ngSkinTools2のレイヤーは、レイヤーごとにウェイトを移す。ngSkinTools2を使えない場合のレイヤーは
          拒否せず、skinClusterのウェイトだけを書き換える。

        すべての対象の登録と、ウェイトの移し先を先に確かめる。すべてのインフルエンスを外すことはできない。
        Undoが有効なら1つのチャンクにまとめて記録する。fast引数は持たない。
        途中で失敗しても、それまでに終わった変更(修正・移し替え・解除)は自動では戻さない。

        Args:
            influences (str | Node | Iterable | None): 外す、登録済みのインフルエンス。1つでも複数でもよい。
                名前かNodeのどちらか一方の形で指定する。unused=Trueとは同時に指定できない。既定はNone。
            unused (bool): Trueなら、ウェイトを持たないインフルエンスをすべて外す。既定はFalse。
                このときrepairは「正しくないウェイトを直してから、使っていないものを探す」になり、正規化やロックの解除はしない。
                transferToParent・requireAncestorとは同時に指定できない。
            transferToParent (bool): Trueなら、外さずに残る最も近い祖先のインフルエンスへウェイトを足す。既定はTrue。
                Falseなら、Maya標準の配り直しに任せる。
            requireAncestor (bool): transferToParent=Trueで、ウェイトを受け取る祖先のインフルエンスが残らないものがあるときの動き。
                既定のTrueは、何も変えずにValueErrorにする。Falseなら、そのインフルエンスだけMaya標準の配り直しに任せる。
            repair (bool): Trueなら、正しくないウェイト(負の値・有限でない値・登録されていない番号)を
                :meth:`removeInvalidWeights` と同じく取り除いてから処理する。直すときに正規化はしない。既定はFalse。

        Returns:
            Nodes: 登録を外したノード(すべてJointならJoints)。influencesを渡したときは渡した順、unused=Trueではインフルエンスの順に並ぶ。
                unused=Trueで対象が無ければ空の集まり。

        Raises:
            TypeError: unused・transferToParent・requireAncestor・repairがboolでない場合、インフルエンスの入力の型が正しくない場合、
                influencesもunused=Trueも指定していない場合、またはunused=Trueとinfluences・transferToParent・requireAncestorを同時に指定した場合。
            ValueError: インフルエンスが空・未登録・重複の場合、すべてのインフルエンスを外そうとした場合
                (unused=Trueで、外すと1つも残らなくなる場合も含む)、または
                transferToParent=TrueかつrequireAncestor=Trueで、残る祖先のインフルエンスが無いものがある場合。
            RuntimeError: ウェイトの要素がロックされている・入力が接続されている場合、またはMayaの編集が失敗した場合。
                unused=Trueでは、skinClusterがロックされているかリファレンスの場合と、外すインフルエンスの
                ``matrix``・``bindPreMatrix``・``lockWeights``・``influenceColor`` の要素がロックされている場合も
                (Mayaはこれらのロックを見ずに書くため、書く前に確かめる)。

        Examples:
            >>> skin = mlib.getNode("skinCluster1")
            >>> skin.removeInfluences("joint3")  # 1つ外して、親のインフルエンスへウェイトを移す
            >>> skin.addInfluences("joint3")
            >>> skin.removeInfluences(["joint3"], transferToParent=False)  # Maya標準の配り直しで外す
            >>> skin.addInfluences("joint3")
            >>> skin.removeInfluences("joint1", requireAncestor=False)  # 祖先が無ければMaya標準の配り直しに任せる
            >>> removed = skin.removeInfluences(unused=True)  # 使っていないものをすべて外す
        """
        ...
    def getBindPose(self) -> DagPose | None:
        """bindPoseアトリビュートに接続している、保存したポーズを取得する。

        Returns:
            DagPose | None: 接続しているポーズ。接続が無ければNone。

        Raises:
            RuntimeError: skinClusterが無効な場合、または接続先がdagPoseでない場合。
        """
        ...
    def resetBindPose(self) -> None:
        """このskinClusterのインフルエンスについて、保存した姿勢を今の姿勢へ更新する。

        接続しているバインドポーズのうち、インフルエンスの分だけを ``DagPose.reset`` で更新する。
        同じポーズを使っている別のskinClusterからも、更新した結果が見える。bindPreMatrixとウェイトは変えない。
        ポーズに入っていないインフルエンスは自動で足さず、何かを変える前に例外にする。
        ``cmds.dagPose`` の保存の規則をom2で再現しないため、fast引数は持たない。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: インフルエンスが空の場合、またはポーズに入っていない場合。
            RuntimeError: ポーズが接続されていない場合、ノードが無効な場合、またはMayaが更新を拒否した場合。
        """
        ...
    def restoreBindPose(self, worldSpace: bool = ..., *, members: Node | str | Iterable[Node | str] | None = ..., unlock: bool = ..., suspend: bool = ..., ws: bool = ...) -> None:
        """接続しているポーズのメンバーを、保存した姿勢へ戻す。

        ``members`` を省くと、ポーズのすべてのメンバーを戻す。同じポーズを使っている別のskinClusterや、
        インフルエンス以外のメンバーにも影響する。``members`` を渡すと、そのメンバーだけを戻す。
        ``unlock`` ・ ``suspend`` も :meth:`DagPose.restore` と同じで、``suspend=True`` で外したものは
        ``skin.getBindPose().resume()`` で元へ戻す。

        Args:
            worldSpace (bool): Trueならワールド空間、Falseならローカル空間で戻す。既定はTrue。
            ws (bool): worldSpaceの短縮名。worldSpaceと同時には指定できない(TypeError)。
            members (Node | str | Iterable[Node | str] | None): 戻すメンバー。既定はNoneで、全メンバーを戻す。
            unlock (bool): Trueなら、書くアトリビュート・offsetParentMatrix・ikBlendのロック(リファレンスの
                ファイルでかけたロックを含む)を外してから戻し、終わったらかけ直す。既定はFalse。
            suspend (bool): Trueなら、入力の接続とIKを外して戻し、外したものをバインドポーズに記録する。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: worldSpace・unlock・suspendがboolでない場合、membersに使えない型を指定した場合、
                またはworldSpaceとwsを同時に指定した場合。
            ValueError: membersが空の場合、またはTransform以外かポーズのメンバー以外を含む場合。
            RuntimeError: ポーズが接続されていない場合、ノードが無効な場合、Mayaが戻すのを拒否した場合、
                または変える値のアトリビュートや外す接続がロック・接続などで書き込めない場合。

        Examples:
            >>> import mlib
            >>> skin = mlib.getNode("skinCluster1")
            >>> mlib.getNode("joint2").getPlug("rotateZ").set(30)
            >>> skin.restoreBindPose(members=["joint2"])
            >>> skin.restoreBindPose(unlock=True, suspend=True)
            >>> skin.getBindPose().resume()
        """
        ...
    def recacheBindMatrices(self) -> None:
        """バインド時のマトリクスを読み直させる。

        ``skinCluster -e -recacheBindMatrices`` を実行する。Mayaが内部に持っているバインド時のマトリクスを、
        ``bindPreMatrix`` から読み直させる。``bindPreMatrix`` を書き換えた後や、インフルエンスの姿勢を変えてから
        基準を取り直すときに使う。ウェイトは変えない。
        OpenMayaに同じ機能が無いため、fast引数は持たない。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: ノードが無効(削除済み)な場合、またはMayaが処理を拒否した場合。
        """
        ...
    def unbind(self, *, keepHistory: bool = ...) -> None:
        """形状からスキンを外す。

        ``skinCluster -e -unbind`` (または ``-unbindKeepHistory``)を実行する。MayaのUnbind Skinと同じく、
        形状をバインドしたときの形へ戻す。

        - ``keepHistory=False``: skinClusterを削除する。このオブジェクトは無効になる。
        - ``keepHistory=True``: skinClusterとウェイト・接続を形状のヒストリに残す。
          ``nodeState`` をHasNoEffect(1)にして、変形だけを止める。

        どちらでも、バインドポーズは削除される。
        OpenMayaに同じ機能が無いため、fast引数は持たない。Undoが有効なら1回で戻せる。

        Args:
            keepHistory (bool): Trueなら、skinClusterのノードとウェイトをヒストリに残す。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: keepHistoryがboolでない場合。
            RuntimeError: ノードが無効(削除済み)な場合、skinClusterがロックされているかリファレンスの場合、
                keepHistory=Trueで ``nodeState`` がロックされている場合(Mayaはこれらのロックを見ずに書くため、書く前に確かめる。)、
                またはMayaが処理を拒否した場合。
        """
        ...
    def removeInvalidWeights(self, *, fast: bool = ..., check: bool = ...) -> None:
        """正しくないウェイトの要素を取り除く。

        取り除くのは、負の値・有限でない値・登録されていないインフルエンス番号の要素。
        weightListにすでにある要素だけが対象になる。

        - 負でない有限の値は、1を超えていても残す。
        - 正規化・合計が0の頂点の穴埋め・インフルエンスの削除はしない。
        - 取り除いた要素が登録済みのインフルエンスのものなら、そのウェイトは既定の値の0になる。

        レイヤーと思われる接続・ロックしたインフルエンス(lockInfluenceWeights)・接続された正しくない要素は、checkに関係なく拒否する。

        Args:
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、``weightList`` とその要素のロック・入力の接続。

        Returns:
            None: 値を返さない。正しくない要素が無ければ何もしない。

        Raises:
            TypeError: fast・checkがboolでない場合。
            ValueError: インフルエンスが1つも無い場合。
            RuntimeError: レイヤーがある・インフルエンスがロックされている・正しくない要素が接続されている場合、
                check=Trueでウェイトがロックされている・接続されている場合、または編集が失敗した場合。

        Note:
            実行の途中でMayaのエラーが起きても、自動では戻さない。
        """
        ...
    def hasInfluence(self, influence: str | Node) -> bool:
        """指定したノードがインフルエンスに含まれるかを判定する。

        Args:
            influence (str | Node): 判定するノード(jointなど)の名前、またはNode。

        Returns:
            bool: インフルエンスに含まれていれば ``True``。存在しない名前・削除済みのノードは ``False``。

        Raises:
            TypeError: influenceがノードとして扱えない型(数値・Noneなど)の場合。
        """
        ...
    def getInfluenceVertices(self, influence: str | Node, *, threshold: float = ...) -> Vertices:
        """インフルエンスがウェイトを持っている、先頭のMeshの頂点を取得する。

        MayaのSelect Influence Verticesに当たる。``MFnSkinCluster.getPointsAffectedByInfluence`` の結果から、
        ウェイトが ``threshold`` より大きい頂点を、番号の小さい順に返す。シーンと選択は変えない。

        Args:
            influence (str | Node): 登録済みのインフルエンス。1つだけ指定する。
            threshold (float): しきい値。0以上の有限な数で指定する。この値より大きいウェイトを持つ頂点だけを返す。
                既定は0.0(ウェイトが0でない頂点すべて)。boolは指定できない。

        Returns:
            Vertices: 先頭のMeshの頂点。当てはまるものが無ければ空。

        Raises:
            TypeError: thresholdが数値でない場合、またはinfluenceに頂点やアトリビュートを渡した場合。
            ValueError: thresholdが負・有限でない場合、またはinfluenceが未登録・1つでない場合。
            RuntimeError: ノードが無効(削除済み)な場合。
            NotImplementedError: 出力がMeshでない場合。
        """
        ...
    def setInfluencesLocked(self, influences: str | Node | Iterable, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> None:
        """インフルエンスのウェイトのロック(lockInfluenceWeights)を設定する。

        ロックしたインフルエンスの値は、Mayaのペイントや、:meth:`setWeights` の ``normalize=True`` でも変わらない。

        Args:
            influences (str | Node | Iterable): 登録済みのインフルエンス。複数指定するときは、名前とオブジェクトを混ぜない。
            state (bool): Trueならロックし、Falseならロックを外す。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: state・fast・checkがboolでない場合、またはインフルエンスの入力の型が正しくない場合。
            ValueError: インフルエンスが空・未登録・重複の場合。
            RuntimeError: lockInfluenceWeightsがロックされている・入力が接続されている場合。
        """
        ...
    def unlockedInfluences(self, influences: str | Node | Iterable | None = ...) -> GeneratorContextManager[SkinCluster]:
        """指定したインフルエンスのウェイトのロックを一時的に外し、withを抜けるときに元へ戻す。

        withに入るときにロックしていたインフルエンスだけを外す(:meth:`setInfluencesLocked` と同じ
        lockInfluenceWeights)。抜けるとき(例外で抜けるときも)に、それらをロックした状態へ戻す。

        - 入るときにロックしていなかったインフルエンスは、withの中で変えても戻さない。
        - withの中で削除されたjointや、インフルエンスでなくなったjointは戻さない。

        fast引数は持たない。

        Undoが有効なら、ロックを外す操作・withの中の操作・ロックを戻す操作を、1つのUndoチャンクにまとめる。
        抜けた後に1回Undoすると、withに入る前の状態(ロックしたまま、ウェイトも元の値)へ戻る。

        withの中では ``cmds.undo()`` を呼ばないこと。開いているチャンクの中でUndoすると、Mayaが記録した
        最後の1項目だけが戻る。そのため、:meth:`setWeights` などの1回の操作の途中までしか戻らない。
        操作が無ければ、ロックを外したことが戻る(ロックした状態になる)。抜けるときには、その時の状態に関係なく
        元のロックを設定する。withの中の操作を取り消したいときは、抜けてからUndoする。

        Args:
            influences (str | Node | Iterable | None): 対象の、登録済みのインフルエンス。Noneならすべてのインフルエンス。
                複数指定するときは、名前とオブジェクトを混ぜない(:meth:`setInfluencesLocked` と同じ)。既定はNone。

        Yields:
            SkinCluster: 自身。

        Raises:
            TypeError: インフルエンスの入力の型が正しくない場合。
            ValueError: インフルエンスが空・未登録・重複の場合。
            RuntimeError: lockInfluenceWeightsがロックされている・入力が接続されている場合。

        Examples:
            .. code-block:: python

                with skin.unlockedInfluences():
                    skin.setWeights(["spine_JNT"], [1.0], components=[0], normalize=True)
        """
        ...
    @overload
    def getWeights(self, influences: str | Node | Iterable | None = ..., *, components: Component | Components | int | str | Iterable | None = ..., component: Component | int | str, nonzero: bool = ..., rows: Literal[False] = ..., geometryIndex: int | None = ...) -> dict[Node, float]: ...
    @overload
    def getWeights(self, influences: str | Node | Iterable | None = ..., *, components: Component | Components | int | str | Iterable | None = ..., component: None = ..., nonzero: bool = ..., rows: Literal[True], geometryIndex: int | None = ...) -> list[list[float]]: ...
    @overload
    def getWeights(self, influences: str | Node | Iterable | None = ..., *, components: Component | Components | int | str | Iterable | None = ..., component: None = ..., nonzero: bool = ..., rows: Literal[False] = ..., geometryIndex: int | None = ...) -> om2.MDoubleArray: ...
    @overload
    def getWeights(self, influences: str | Node | Iterable | None = ..., *, components: Component | Components | int | str | Iterable | None = ..., component: Component | int | str | None = ..., nonzero: bool = ..., rows: bool = ..., geometryIndex: int | None = ...) -> om2.MDoubleArray | list[list[float]] | dict[Node, float]:
        """指定したインフルエンスのウェイトを、MeshまたはNURBSから取得する。

        対象は先頭の形状で、``geometryIndex`` を指定するとその番号の形状になる。
        Mayaのskinクラスタは、変形するすべての形状で ``weightList`` を共有するため、
        同じ番号の頂点は、形状が違っても同じウェイトになる。
        点とインフルエンスは指定順に返す。NURBSでは周期方向の重複CVを先頭側へ読み替える。
        Noneで全点を取得するときは独立CVだけを通し番号順に列挙する。

        ``component=`` を渡すと、その頂点/CV1つについて、すべてのインフルエンスのウェイトを辞書で返す
        (``skin.getWeights(component=5)``)。この形では ``influences``・``components``・``rows`` は指定できない。

        Args:
            influences (str | Node | Iterable | None): 登録済みのインフルエンス。空・重複を許さず、名前かNodeに揃える。
                componentを指定しないときは必須。既定はNone。
            components (Component | Components | int | str | Iterable | None): 対象の頂点/CV。Noneなら全点。
                Meshは頂点番号、カーブはCV番号、曲面はu*numCVsInV+vの通し番号を使う。
                CV/SurfaceCVやcv[u][v]の名前も指定できる。素の(u, v)は2つの通し番号として扱う。
                別形状・重複は拒否し、空なら空の結果を返す。既定はNone。
            component (Component | int | str | None): 辞書の形で取得する、対象の形状の頂点/CV1つ。番号・周期CVの規則はcomponentsと同じ。既定はNone。
            nonzero (bool): componentを指定したときに、Trueなら値が0でないインフルエンスだけを返す。既定はFalse。
            rows (bool): Trueなら点ごとの行、Falseなら1列のMDoubleArrayで返す。既定はFalse。
            geometryIndex (int | None): 対象の形状の番号(``input``・``outputGeometry`` の論理番号。
                ``getGeometryIndices(geometry)`` で求める)。Noneなら先頭の形状。既定はNone。

        Returns:
            om2.MDoubleArray | list[list[float]] | dict[Node, float]: 点の順、各点の中はinfluencesの順の単位なしの値。
                flat[i*K+j]またはrows[i][j]が、i番目の点とj番目のインフルエンスに対応する。
                シーンから独立した値で、変更してもウェイトへ反映されない。
                componentを指定したときは、インフルエンスのオブジェクト(:meth:`getInfluences` と同じ型)からウェイトへの辞書。
                influenceObjects()の物理的な順番に並び、そのまま ``setWeights(辞書, component=..., normalize=...)`` へ渡せる。

        Raises:
            TypeError: 入力の型が不正、rows・nonzeroがboolでない、geometryIndexがintでない場合、
                influencesもcomponentも指定していない場合、componentとinfluences・components・rowsを同時に指定した場合、
                またはcomponentなしでnonzeroを指定した場合。
            ValueError: インフルエンスが空・未登録・重複、点が重複・別形状の場合、またはcomponentが1つでない場合。
            IndexError: 点の番号が範囲外の場合、またはgeometryIndexの番号の形状が無い場合。
            RuntimeError: 頂点/CVの名前のノードが無い場合。
        """
        ...
    def setWeights(self, influences: str | Node | Iterable | Mapping[str | Node, float], weights: Iterable[float] | Iterable[Iterable[float]] | None = ..., *, components: Component | Components | int | str | Iterable | None = ..., component: Component | int | str | None = ..., normalize: bool = ..., broadcast: bool = ..., rows: bool = ..., geometryIndex: int | None = ..., fast: bool = ..., check: bool = ...) -> None:
        """Meshの頂点またはNURBSのCVに、インフルエンスのウェイトを設定する。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        対象は先頭の形状で、``geometryIndex`` を指定するとその番号の形状になる
        (``weightList`` は形状どうしで共有する。:meth:`getWeights` を参照)。
        通常はcmds.setAttrで指定した点・列を書き、Undoが有効なら1チャンクにまとめる。
        fastはMeshをMFnSkinCluster、NURBSをMPlugで更新する。指定しなかった列は変更しない。
        途中の書き込み失敗では、完了した変更を自動で戻さない。

        normalize=Trueでは合計1にするため、未指定でロックされていない列を比率を保って再配分する。
        未指定のロック列は保持する。指定値が残りの合計を超える場合、または配分先が無い場合は、
        指定列を残りの合計へ比例縮小・拡大し、未指定の非ロック列を0にする。
        normalize=Falseは生値を書き、normalizeWeights・maintainMaxInfluencesによる再配分は行わない。
        lockInfluenceWeightsを理由とした指定列の拒否はしない。

        ``component=`` を渡すと、その頂点/CV1つに、インフルエンスからウェイトへの辞書で設定する
        (``skin.setWeights({"a_JNT": 0.7, "b_JNT": 0.3}, component=5, normalize=True)``。
        ``setWeights(list(辞書), list(辞書.values()), components=[component], normalize=normalize)`` と同じ)。
        この形では ``weights``・``components``・``broadcast``・``rows`` は指定できず、``normalize`` は必ず書く
        (取り違えて、黙って正規化されない・されることが無いようにするため)。

        - ``normalize=True``: 指定したインフルエンスに指定した値を書く。指定しなかったインフルエンスは
          上の正規化の規則で拡大・縮小(または0に)して、合計を1にする。
        - ``normalize=False``: 指定したインフルエンスだけに値をそのまま書き、ほかは変えない。

        Args:
            influences (str | Node | Iterable | Mapping[str | Node, float]): 登録済みのインフルエンス。空・重複を許さず、名前かNodeに揃える。
                componentを指定したときは、登録済みのインフルエンスからウェイトへの辞書(空にはできない。
                ``getWeights(component=...)`` の戻り値をそのまま渡せる)。
            weights (Iterable[float] | Iterable[Iterable[float]] | None): 点数V×列数Kの有限な値。点の順、各点内はinfluencesの順。
                rows=TrueならK列の行をV行、broadcast=Trueなら全点に共通するK個を渡す。componentを指定しないときは必須。既定はNone。
            components (Component | Components | int | str | Iterable | None): 対象の頂点/CV。番号と周期CVの規則はgetWeightsと同じ。
                Noneは全点、空は何も変更しない。weightsの行はこの指定順に対応する。既定はNone。
            component (Component | int | str | None): 辞書の形で設定する、対象の形状の頂点/CV1つ。既定はNone。
            normalize (bool): Trueなら上記の規則で合計1へ正規化する。既定はFalse。componentを指定したときは省けない。
            broadcast (bool): TrueならK個を全対象点へ書く。rowsと同時に指定できない。既定はFalse。
            rows (bool): Trueならweightsを点ごとの行で受け取る。既定はFalse。
            geometryIndex (int | None): 対象の形状の番号(``input``・``outputGeometry`` の論理番号。
                ``getGeometryIndices(geometry)`` で求める)。Noneなら先頭の形状。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、全部の要素のロック・入力の接続など(通常・fastとも)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 入力の型が不正、bool引数がboolでない、geometryIndexがintでない場合、
                componentを指定しないのにweightsが無い・influencesが辞書の場合、
                componentを指定してinfluencesが辞書でない・normalizeを省いた場合、
                またはcomponentとweights・components・broadcast・rowsを同時に指定した場合。
            ValueError: 数・指定形式・有限性が不正、インフルエンスが空・未登録・重複、
                点が重複・別形状、正規化できない場合、またはcomponentが1つでない場合。
            IndexError: 点の番号が範囲外の場合、またはgeometryIndexの番号の形状が無い場合。
            RuntimeError: Skin Toolsのレイヤーがある場合、頂点/CVの名前のノードが無い場合、Plugが編集できない場合、
                またはMayaが書き込みを拒否した場合。
        """
        ...
    def getBlendWeights(self, *, components: Component | Components | int | str | Iterable | None = ...) -> list[float]:
        """先頭形状の、頂点/CVごとのDQブレンドウェイト(``blendWeights``)を取得する。

        DQブレンドウェイトは、スキニングの方法が ``"weightBlended"`` のときに使う値で、頂点ごとに
        クラシックリニア(0)とデュアルクォータニオン(1)を混ぜる割合を表す。
        値が書かれていない頂点は、Mayaの既定と同じ0.0になる。

        Args:
            components (Component | Components | int | str | Iterable | None): 取得する頂点/CV。Noneなら全独立点。
                指定のしかたは :meth:`getWeights` と同じ。既定はNone。

        Returns:
            list[float]: 指定した順(Noneなら番号順)の値。変えてもシーンには反映されない。

        Raises:
            TypeError: 頂点の入力の型が正しくない場合。
            ValueError: 頂点が重複している・別の形状のものである場合。
            IndexError: 頂点の番号が範囲外の場合。
            RuntimeError: ノードが無効(削除済み)な場合、または頂点/CVの名前のノードが無い場合。
        """
        ...
    def setBlendWeights(self, weights: Iterable[float], *, components: Component | Components | int | str | Iterable | None = ..., fast: bool = ..., check: bool = ...) -> None:
        """先頭形状の、頂点/CVごとのDQブレンドウェイト(``blendWeights``)を設定する。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        通常は、続いている頂点番号ごとに、範囲を指定した ``cmds.setAttr`` で書き込む。Undoが有効なら1回で戻せる。
        ``fast=True`` ではMFnSkinCluster.setBlendWeightsで書き、Undoには記録しない。
        check=Trueなら全対象の編集可否を先に検査する。スキニングの方法(``setMode(..., kind="skinning")``)は変えない。

        Args:
            weights (Iterable[float]): 0以上1以下の値。対象の頂点と同じ数だけ渡し、componentsの指定の順に対応する。
            components (Component | Components | int | str | Iterable | None): 書き込む頂点/CV。Noneなら全独立点(番号順)。
                指定のしかたは :meth:`setWeights` と同じ。空なら何もしない。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: weightsが数値の並びでない場合、頂点の入力の型が正しくない場合、またはfast・checkがboolでない場合。
            ValueError: 値の数が頂点の数と違う場合、値が0〜1の有限の数でない場合、
                または頂点が重複している・別の形状のものである場合。
            IndexError: 頂点の番号が範囲外の場合。
            RuntimeError: Skin Toolsのレイヤーがある場合、ノードが無効な場合、頂点/CVの名前のノードが無い場合、
                blendWeightsがロックされている・入力が接続されている場合(check=Trueなら書く前に確かめる)、
                またはMayaが設定を拒否した場合。
        """
        ...
    def getWeightsData(self) -> dict:
        """すべての頂点のウェイトとスキニングの設定を、``mlib.skinWeights`` 形式の辞書で取得する。

        :meth:`exportWeights` が書き出すデータそのもので、:meth:`setWeightsData` へ渡せる。
        値は丸めない。シーンは変えない。NURBSの行は周期方向の重複CVを含まない。

        データの形(版1):

        - ``geometry``: 先頭のジオメトリ(Shape)の参照(:class:`mlib.json.NodeRef` の辞書)。
        - ``vertexCount``: 独立した頂点/CVの数。以下の行は独立点の通し番号順。
        - ``pointIndices``: NURBSだけが持つ各行のCV通し番号。周期曲面では番号が飛ぶ。Meshでは省略。
        - ``influences``: インフルエンスの参照のlist。influenceObjects()の物理的な順番に並ぶ。以下の「influenceの位置」や
          「インフルエンスの位置」は、このlistの中の位置を指す。
        - ``influenceLocks``: インフルエンスごとのウェイトのロック(lockInfluenceWeights)。``influences`` と同じ順。
        - ``weights``: 0でない値だけを持つ形。``{"indices": [[...], ...], "values": [[...], ...]}`` で、
          頂点ごとにインフルエンスの位置と値を並べる(i番目の頂点は ``indices[i]`` と ``values[i]``)。
        - ``blendWeights``: 頂点ごとのDQブレンドウェイト(blendWeights)。
        - ``positions``: 頂点ごとの位置 ``[x, y, z]``。skinClusterに入る前の形状の、オブジェクト空間での位置(cm)。
          ``method="position"`` での対応付けに使う。
        - ``settings``: ``skinningMethod``・``normalizeWeights`` (名前)、``maxInfluences`` (int)、
          ``maintainMaxInfluences`` (bool)。
        - ``ngSkinLayers``: ngSkinTools2のレイヤーのlist。レイヤーが無い場合と、ngSkinTools2を使えない場合はNone。
          NURBSではレイヤーを扱わずNoneとする。各レイヤーは ``name``・``enabled``・``opacity``・``parent`` (親レイヤーのlistの中の位置、またはNone)・
          ``index`` (親の中での順番)・``weights`` (``[[influenceの位置, 頂点ごとの値], ...]``)・
          ``mask``・``dq`` (頂点ごとの値、またはNone)、``lockedInfluences`` (influenceの位置のlist)、
          ``effects`` (mirrorWeights・mirrorMask・mirrorDq・mirrorDirection)を持つ。
          ペイントツールの選択状態・色・スキン全体のミラー対応設定は保存しない。

        Returns:
            dict: 上の形の辞書。数値・文字列・list・辞書だけを含み、そのままJSONへ書ける。

        Raises:
            RuntimeError: skinClusterかジオメトリが無効な場合。

        Examples:
            .. code-block:: python

                data = skin.getWeightsData()
                other.setWeightsData(data, namespaceMap={"chrA": "chrB"})
        """
        ...
    def setWeightsData(self, data: dict, *, nameMap: dict[str, str] | None = ..., replace: Iterable[tuple[str, str]] | None = ..., namespaceMap: dict[str, str] | None = ..., method: Literal["index", "position"] = ..., fast: bool = ..., check: bool = ...) -> ValidationReport:
        """:meth:`getWeightsData` の辞書から、ウェイトとスキニングの設定をこのskinClusterへ書き戻す。

        MeshとNURBSに対応する。method="index"では、NURBSのpointIndicesも対象と一致する必要がある。
        NURBSにはngSkinTools2のレイヤーを適用せず、指定された場合はskippedへ記録する。

        保存したインフルエンスは、名前の対応付け(``nameMap``・``replace``・``namespaceMap``。規則は
        :class:`mlib.json.NameMapping`)で、シーンのノードに対応させる。

        - シーンにはあるが、このskinClusterのインフルエンスではないノードは、ウェイト0で追加してから書く。
        - シーンに無いインフルエンスは、結果の報告の ``missing`` に記録して警告する。その値を除いた残りを、
          比率を保って頂点ごとの元の合計まで拡大する。残りがすべて0の頂点は書き換えず、``skipped`` に記録する。
        - 保存したデータに無いインフルエンス(このskinClusterだけにあるインフルエンス)の値は0にする。
        - DQブレンドウェイトと、スキニングの設定(方法・最大インフルエンス数・それを保つか・正規化)を書く。
          ウェイトのロックは保存した状態にする(保存したデータに無いインフルエンスのロックは変えない)。
          ロックされている・入力が接続されている設定は書かずに、``skipped`` に記録する。
        - ``ngSkinLayers`` があり、ngSkinTools2を使える場合は、すでにあるレイヤーを消して、保存したレイヤーを
          作り直す(合成した結果のウェイトはngSkinTools2が書く)。使えない場合は ``skipped`` に記録して、
          合成した結果のウェイトだけを書く。保存したデータにレイヤーが無く、このskinClusterにレイヤーがある場合は、
          変更前にRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。

        頂点の対応付けは ``method`` で選ぶ。

        - ``method="index"``: 頂点の番号で対応させる。頂点の数が違えば、何も変えずにValueErrorにする。
        - ``method="position"``: 各頂点に、保存した位置(skinClusterに入る前の形状のオブジェクト空間)がいちばん近い
          保存した頂点の値(ウェイト・DQブレンドウェイト・レイヤーの値)を使う。頂点の数が違うメッシュにも使える。

        Args:
            data (dict): :meth:`getWeightsData` の形の辞書。
            nameMap (dict[str, str] | None): 名前空間を除いた名前の対応表。既定はNone。
            replace (Iterable[tuple[str, str]] | None): 順に当てる文字列の置き換え。既定はNone。
            namespaceMap (dict[str, str] | None): 名前空間の対応。既定はNone。
            method (Literal["index", "position"]): 頂点の対応付けの方法。既定は ``"index"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。Meshでは ``MFnSkinCluster.setWeights`` を使い、NURBSではPlugへ直接書く。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、ウェイト(``weightList`` の要素)とDQブレンドウェイトへ書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            ValidationReport: 見つからなかったインフルエンス(missing)と、書かなかったもの(skipped)。

        Raises:
            TypeError: 引数の型が正しくない場合(fast・checkがboolでない場合を含む)。
            ValueError: データの形が正しくない場合、methodが正しくない場合、``method="index"`` で頂点の数が違う場合、または
                保存したインフルエンスが1つもシーンに無い場合。どの場合もシーンは変えない。
            RuntimeError: ウェイトが編集できない場合、またはMayaが設定を拒否した場合。通常の書き込みでは、元に戻す。

        Note:
            通常の書き込みは、全体を1回のUndoにまとめ(cmds.setAttr)、途中で失敗したら元に戻す。``fast=True`` はUndoに
            記録しない。ただし、インフルエンスの追加(``cmds.skinCluster``)と、ngSkinTools2のレイヤーの作成・設定変更は、
            ``fast=True`` でもMayaのコマンドで行う。
        """
        ...
    def exportWeights(self, path: str | os.PathLike) -> pathlib.Path:
        """:meth:`getWeightsData` のデータを、ヘッダー付きのJSONファイルへ書き出す。

        ファイルの形式は ``mlib.skinWeights`` の版1。

        Args:
            path (str | os.PathLike): 書き出し先。フォルダーは作らない。

        Returns:
            pathlib.Path: 書き出したファイルの絶対パス。

        Raises:
            TypeError: pathがstr・os.PathLikeでない場合。
            RuntimeError: skinClusterかジオメトリが無効な場合。
            OSError: 書き出しに失敗した場合。

        Examples:
            .. code-block:: python

                skin.exportWeights("body_weights.json")
                skin.importWeights("body_weights.json", method="position")
        """
        ...
    def importWeights(self, path: str | os.PathLike, *, nameMap: dict[str, str] | None = ..., replace: Iterable[tuple[str, str]] | None = ..., namespaceMap: dict[str, str] | None = ..., method: Literal["index", "position"] = ..., fast: bool = ..., check: bool = ...) -> ValidationReport:
        """:meth:`exportWeights` のファイルを読み込み、書き戻す。

        書き戻す規則は :meth:`setWeightsData` と同じ。

        Args:
            path (str | os.PathLike): ``mlib.skinWeights`` の版1のファイル。
            nameMap (dict[str, str] | None): 名前空間を除いた名前の対応表。既定はNone。
            replace (Iterable[tuple[str, str]] | None): 順に当てる文字列の置き換え。既定はNone。
            namespaceMap (dict[str, str] | None): 名前空間の対応。既定はNone。
            method (Literal["index", "position"]): 頂点の対応付けの方法。既定は ``"index"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。:meth:`setWeightsData` の ``check`` と同じ。

        Returns:
            ValidationReport: 見つからなかったインフルエンスと、書かなかったもの。

        Raises:
            TypeError: 引数の型が正しくない場合(pathがstr・os.PathLikeでない場合を含む)。
            ValueError: 形式の名前・版・データの形が正しくない場合、methodが正しくない場合、
                ``method="index"`` で頂点の数が違う場合、または保存したインフルエンスが1つもシーンに無い場合。
            OSError: 読み込みに失敗した場合。
            RuntimeError: ウェイトが編集できない場合、またはMayaが設定を拒否した場合。
        """
        ...
    def invertShape(self, sculpted: str | Node, *, name: str | None = ...) -> Mesh:
        """今のポーズで形を整えたメッシュから、スキンの変形を逆にかけた補正の形状を作る。

        考え方はcvShapeInverterと同じ。

        1. 各頂点で、スキンが使うマトリクス(``geomMatrix``・``bindPreMatrix``・``matrix``)をウェイトで
           重み付けして足し合わせる(classicLinearの変形)。envelopeも考えに入れる。
        2. その逆マトリクスをsculptedの頂点に掛けて、skinClusterに入る前の空間での形状を求める。

        結果は、skinClusterが変形している先頭のメッシュを同じ親の下に複製し、頂点を置き換えて作る。
        結果を、このメッシュのblendShapeのターゲットとして(skinClusterより前に)足すと、
        今のポーズでsculptedと同じ形になる。複製と頂点の書き込みは、1回のUndoで戻せる。fast引数は持たない。

        Args:
            sculpted (str | Node): 今のポーズで形を整えたメッシュ(transformか、meshのshape)。
                頂点の番号と数が、先頭のメッシュと同じであること。位置はオブジェクト空間の座標を使うので、
                横へ動かした複製でもよい。
            name (str | None): 作るメッシュのtransformの名前。Noneなら ``<sculptedの名前>_inverted``。既定はNone。

        Returns:
            Mesh: 作ったメッシュのshape。

        Raises:
            TypeError: sculptedがメッシュでない場合、またはnameが文字列でもNoneでもない場合。
            ValueError: 頂点の数が先頭のメッシュと違う場合、またはnameが空文字列の場合。
            RuntimeError: 名前からノードを特定できない場合、またはMayaが複製や書き込みを拒否した場合。
            NotImplementedError: 出力がMeshでない場合。

        Note:
            skinClusterより前に別のデフォーマーがある場合は、その出力(skinClusterの入力)と元の形状(Orig)の差を足し戻す。
            そのため、blendShapeのように位置を足すだけのデフォーマーは、今の値のまま正しく扱える。
            これは、ターゲットの形状を削除して差分だけになったblendShapeの場合で、ターゲットの形状を
            つないだままのblendShapeは入力に対する絶対的な位置として働くため、その分ずれる。
            回転・拡大を伴うデフォーマー(cluster・nonLinearなど)の効果は逆にしないため、その分ずれる。
            skinningMethodがdualQuaternion・weightBlendedの場合も、線形の変形として逆にするので、おおよその結果になる。
            スキンのマトリクスの和が特異な(ウェイトがほぼ0の)頂点は、skinClusterの入力の位置をそのまま使う。
            頂点の書き込みには ``Mesh.setPoints()`` を使うので、
            頂点の数に比例して時間がかかる。
        """
        ...
    def redistributeWeights(self, vertices: Vertex | Vertices | Iterable[int | Vertex], *, curve: str = ...) -> None:
        """先頭のMeshの頂点ウェイトを正規化し、イージングをかけてから、もう一度正規化する。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        頂点の番号はint()で変換し、重複を除いて小さい順に処理する。
        すべての頂点を読み取って計算してから書き込む。Mayaが要素の書き込みを拒否するかは先に確かめない。
        0のインフルエンスは0のまま。linearでも合計1へ正規化する。
        ロックした(lockInfluenceWeights)インフルエンスの列は書き換えない。計算でその列の値が変わる頂点がある
        (ロックした列がウェイトの移す元か移す先になる)ときは、何も書かずにRuntimeErrorにする。
        処理の大半が頂点ごとの読み取りと計算で、OpenMayaで書いても速くならないため、fast引数は持たない。

        Args:
            vertices (Vertex | Vertices | Iterable[int | Vertex]): 頂点、または番号の並び。
                Vertex・Verticesは先頭のMeshのものだけを指定できる。空なら何も変えない。
            curve (str): mlib.maths.easing.CURVESにある曲線の名前(:func:`mlib.maths.easing.ease` の ``curve`` と同じ)。既定はcubic。

        Returns:
            None: 値を返さない。途中で失敗しても、それより前の頂点・列の変更は自動では戻さない。

        Raises:
            TypeError: curveが文字列でない場合、または頂点の入力を変換できない型の場合。
            ValueError: 曲線の名前が正しくない場合、別の形状の頂点の場合、頂点の番号を変換できない場合、
                ウェイトの合計が0以下の場合、またはイージングの計算ができない場合。
            IndexError: 頂点の番号が今の範囲の外の場合。
            RuntimeError: ロックしたインフルエンスの値が変わる頂点がある場合、またはMayaが読み取りや書き込みを拒否した場合。
            NotImplementedError: 出力がMeshでない場合。
        """
        ...
    def transferWeights(self, sourceTargetPairs: Iterable[tuple[Node | str, Node | str]], *, vertices: Component | Components | int | str | Iterable | None = ..., add: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """sourceとtargetの組ごとに、sourceのウェイトをtargetへ移す。

        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        組は指定した順に処理し、sourceが影響している頂点だけを変える。

        - すべての組の参照と登録を確かめてから処理する。同じインフルエンスどうしの組は飛ばす。
        - 既定では、targetへは足し算せず、sourceの値で置き換える。そしてsourceを0にする。sourceが0の頂点は変えない。
        - 通常は、skinPercentとnormalizeWeightsの設定に従う。選択はpreservedSelectionで戻そうとする。
        - fastでは、ジオメトリが1つであることを確かめ、interactiveの正規化と同じ結果にする。

        ``vertices`` か ``add=True`` を指定したときは、先頭の形状の頂点/CVのウェイトを読んで組ごとに移し、
        値が変わった頂点・列だけを書き込む(:meth:`pruneWeights` と同じ書き込み方。正規化はしない)。
        このときは、sourceかtargetがロック(lockInfluenceWeights)されていればRuntimeErrorにする。

        途中で失敗しても、それまでに終わった変更は戻さない。

        Args:
            sourceTargetPairs (Iterable[tuple[Node | str, Node | str]]): 登録済みのインフルエンスの組。
                Maya APIのノードの参照も受け付ける。
            vertices (Component | Components | int | str | Iterable | None): 対象の頂点。番号の規則は :meth:`getWeights` と同じ。
                Noneならすべての頂点。既定はNone。
            add (bool): Trueなら、targetの値にsourceの値を足す(合計は変わらない)。Falseならsourceの値で置き換える。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、ウェイトの要素へ書き込めるか(ロック・入力の接続が無いか)。通常の経路(verticesもadd=Trueも指定しないとき)では、skinPercentがロックされた要素を黙って飛ばすため、checkに関係なく ``weightList`` のロックを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 組を順に取り出せない場合、対応していない参照の型の場合、add・fast・checkがboolでない場合、
                またはverticesが頂点でない場合。
            ValueError: 組が2つの要素でない(文字列を含む)場合、未登録のインフルエンスの場合、verticesが別の形状・重複の場合、
                またはfastの経路でウェイトに負の値・有限でない値がある場合。
            IndexError: verticesの番号が範囲外の場合。
            RuntimeError: レイヤー・ロックなどのために編集できない場合、またはMayaの処理が失敗した場合。
                ``vertices`` か ``add=True`` を指定して、sourceかtargetがロックされている場合、
                fastの経路(verticesもadd=Trueも指定しないとき)で、ロックしたインフルエンスが1つでもある場合も含む。
                通常の経路では、skinClusterがロックされているかリファレンスの場合と、``weightList`` かその要素が
                ロックされている場合は、移す前に確かめて例外にする(skinPercentはロックされた要素を黙って飛ばすため)。
            NotImplementedError: fastで、ジオメトリが1つでない場合。
        """
        ...
    def setMoveJointsMode(self, state: bool = ...) -> None:
        """スキンのジョイント移動モードを切り替える。

        有効中のジョイント移動に対する変形の扱いが変わる。Mayaは切替をUndoの記録に残すが、
        そのUndoではモードも接続も戻らない(戻すときはFalseを渡して呼ぶ)。
        Mayaの照会はモードを返さないため、切り替えた状態はmlibが覚え、:func:`~mlib.decorator.preservedSkinShape`
        が終わるときに元のモードへ戻すのに使う(``mlib.reload()`` で忘れる)。
        終了時は明示的にFalseへ戻す。Undo設定は変更しない。
        fast引数は持たない(Mayaコマンドのモード切替のため)。

        Args:
            state (bool): Trueならモードを開始、Falseなら終了する。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: stateがboolでない場合。
            RuntimeError: ノードが無効、ロック、参照、またはMayaが変更を拒否した場合。
        """
        ...
    def normalizeWeights(self, ndigits: int | None = ..., *, force: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """先頭の形状の各頂点で、登録されているすべてのインフルエンスのウェイトを合計1へ正規化する。

        すべての頂点を計算して確かめてから、setWeightsへ渡す。既定(``force=False``)では、次のどれかがあれば拒否する。

        - 負の値・有限でない値・合計が0の頂点
        - インフルエンスのlockInfluenceWeights
        - すでにあるウェイトのロックや入力の接続(``check=True`` のとき)
        - レイヤーと思われる接続

        ``force=True`` は、MayaのforceNormalizeWeightsと同じく、インフルエンスの保持の設定に関係なく正規化する。
        既定とは次の点が違う。

        - lockInfluenceWeightsを無視する。
        - 合計が0の頂点は、0のまま残す(拒否しない)。
        - ロックされた・リファレンスのskinClusterは拒否する。
        - 計算した結果を ``setWeights(normalize=False)`` で書く(MayaのコマンドのRedoの不整合を避けるため)。

        どちらも、normalizeWeightsの設定そのものと、インフルエンスの保持の設定は変えない。

        Args:
            ndigits (int | None): 小数点以下の桁数(Pythonの ``round`` の ``ndigits`` と同じ)。0〜15で指定する。
                boolは指定できない。Noneなら丸めない。
                桁数を指定したときは、最大剰余法で10進数での合計1を保つ。値が並んだときは、influenceObjects()の
                物理的な順番で前にあるものを優先する。force=Trueとは同時に指定できない。既定はNone。
            force (bool): Trueなら、上の決まりで強制的に正規化する。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、ウェイト(``weightList`` とその要素)のロック・入力の接続。

        Returns:
            None: 値を返さない。インフルエンスの登録数とnormalizeWeightsの設定は変えない。

        Raises:
            TypeError: ndigitsが整数・None以外の場合、force・fast・checkがboolでない場合、
                またはforce=Trueとndigitsを同時に指定した場合。
            ValueError: 桁数が範囲外の場合、インフルエンスが無い場合、または負の値・有限でない値・合計が0の頂点がある場合
                (force=Trueでは、合計が0の頂点は拒否しない)。
            RuntimeError: ロックしたインフルエンス・レイヤーと思われる接続がある場合、check=Trueでウェイトのロック・
                入力の接続がある場合、force=Trueでノードがロックされているかリファレンスの場合、またはMayaの編集が失敗した場合。

        Note:
            レイヤーかどうかは、接続している相手の名前や型を決まった文字列と比べて判定する。標準Skin ToolsのAPIが使える場合は、空のデータノードを除く。
            保存するときにfloatへ戻すため、2進数の浮動小数点で厳密に合計が1になることは保証しない。
            書き込みの途中で失敗しても、それまでに終わった変更は自動では戻さない。
        """
        ...
    @overload
    def getMaxInfluences(self, *, maintain: Literal[True]) -> bool: ...
    @overload
    def getMaxInfluences(self, *, maintain: Literal[False] = ...) -> int: ...
    @overload
    def getMaxInfluences(self, *, maintain: bool = ...) -> int | bool:
        """maxInfluencesの設定値を取得する。

        ``maintain=True`` なら、その数を保つ設定(maintainMaxInfluences)かを取得する。
        :meth:`setMaxInfluences` の ``count`` と ``maintain`` に対応する。

        Args:
            maintain (bool): Trueなら、ペイントなどの編集で最大インフルエンス数を保つ設定(maintainMaxInfluences)が
                有効かをboolで返す。既定はFalse。

        Returns:
            int | bool: skinClusterのmaxInfluencesの設定値。実際に0でないウェイトを持つインフルエンスの数ではない。
                maintain=Trueなら、maintainMaxInfluencesが有効かどうか。

        Raises:
            TypeError: maintainがboolでない場合。
        """
        ...
    def setMaxInfluences(self, count: int, *, maintain: bool | None = ..., prune: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """最大インフルエンス数の設定を変える。

        必要なら、先頭のMeshの0でない列の数も制限する。
        Skin Toolsのレイヤーがある場合はRuntimeErrorにする。レイヤーをベイクまたは削除してから実行する。
        maxInfluencesとmaintainMaxInfluencesはPlugで設定し、skinClusterの編集コマンドでのバインドし直しは使わない。

        - prune=False: すべてのウェイトは調べない。レイヤーの有無は常に調べる。
        - prune=True: 正規化した結果(ロックしたインフルエンス・レイヤーが無いか、合計が0の頂点が無いか)を先に確かめる。

        Args:
            count (int): 最大インフルエンス数。1〜2147483647で指定する。boolは指定できない。
                登録されているインフルエンスの数より大きい値も受け付ける。
            maintain (bool | None): maintainMaxInfluencesへ設定する値。Noneなら変えない。既定はNone。
            prune (bool): Trueなら、各頂点で値の大きいcount個の列だけを残し、ほかの列を0にして正規化する。
                値が並んだときは物理的な順番で前にあるものを優先する。インフルエンスの登録は削除しない。
                Falseなら、すでにある値は変えない。既定はFalse。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、設定のPlug(maxInfluencesと、maintainを指定したときはmaintainMaxInfluences。prune=Trueではすべてのウェイトも)へ書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。通常の書き込みは、Undoが有効なら同じチャンクに記録する。

        Raises:
            TypeError: countが整数でない場合、maintainがbool・None以外の場合、またはprune・fast・checkがboolでない場合。
            ValueError: countが範囲外の場合、またはprune=Trueでウェイトを正規化できない場合。
            RuntimeError: Skin Toolsのレイヤーがある場合、check=Trueで設定かウェイトがロックされている・入力が接続されている場合、
                pruneで編集できない(ロックしたインフルエンスがある)場合、
                またはMayaの設定が失敗した場合。

        Note:
            maxInfluences、maintainMaxInfluences(maintainを指定したとき)、pruneした値の順に設定する。
            後の書き込みに失敗しても、先に変えた設定や値を自動で戻す処理は持たない。
        """
        ...
    def getMode(self, *, kind: Literal["skinning", "normalize"] = ...) -> str:
        """スキニングの方法(skinningMethod)か、ウェイトの正規化の方法(normalizeWeights)を名前で取得する。

        Args:
            kind (Literal["skinning", "normalize"]): ``"skinning"`` はスキニングの方法、``"normalize"`` はウェイトの正規化の方法。
                既定は ``"skinning"``。

        Returns:
            str: ``kind="skinning"`` では ``"classicLinear"``・``"dualQuaternion"``・``"weightBlended"`` のどれか。
                ``kind="normalize"`` では ``"none"``・``"interactive"``・``"post"`` のどれか。

        Raises:
            TypeError: kindが文字列でない場合。
            ValueError: kindが上の名前のどれでもない場合。
        """
        ...
    def setMode(self, value: Literal["classicLinear", "dualQuaternion", "weightBlended", "none", "interactive", "post"], *, kind: Literal["skinning", "normalize"] = ...) -> None:
        """スキニングの方法(skinningMethod)か、ウェイトの正規化の方法(normalizeWeights)を設定する。

        正規化の方法を変えても、既存のウェイトは書き換えない(正規化し直すには :meth:`normalizeWeights` を使う)。
        fast引数は持たない(1つのsetAttrで、OpenMayaで書いても速くならないため)。

        Args:
            value (Literal["classicLinear", "dualQuaternion", "weightBlended", "none", "interactive", "post"]): ``kind="skinning"`` では ``"classicLinear"``・``"dualQuaternion"``・``"weightBlended"`` のどれか。
                ``kind="normalize"`` では ``"none"``・``"interactive"``・``"post"`` のどれか。
            kind (Literal["skinning", "normalize"]): ``"skinning"`` はスキニングの方法、``"normalize"`` はウェイトの正規化の方法。
                既定は ``"skinning"``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: value・kindが文字列でない場合。
            ValueError: value・kindが上の名前のどれでもない場合。
            RuntimeError: アトリビュートがロック・入力接続されている場合。
        """
        ...
    def _remove_unused_influences(self, repair: bool) -> Nodes:
        """使っていないインフルエンスの登録を外す(``removeInfluences(unused=True)`` の本体)。

        Args:
            repair (bool): Trueなら、ウェイトを直してから使っていないものを調べる。

        Returns:
            Nodes: 登録を外したノード。インフルエンスの順に並ぶ。

        Raises:
            TypeError: repairがboolでない場合。
            ValueError: すべてのインフルエンスを外すことになる場合。
            RuntimeError: ノードが無効な場合、skinClusterがロックされているかリファレンスの場合、
                外すインフルエンスの ``matrix``・``bindPreMatrix``・``lockWeights``・``influenceColor`` の要素がロックされている場合、
                repair=Trueでウェイトを直せない場合、またはMayaの編集が失敗した場合。
        """
        ...
    def _mode_table(self, kind: str) -> tuple[str, tuple[str, ...]]:
        """getMode・setModeのkindから、アトリビュート名と値の名前の並びを返す。

        Args:
            kind (str): ``"skinning"`` か ``"normalize"``。

        Returns:
            tuple[str, tuple[str, ...]]: アトリビュート名と、値の順の名前。

        Raises:
            TypeError: kindが文字列でない場合。
            ValueError: kindが対応していない名前の場合。
        """
        ...
    def _prepare_weights_data(self, data: dict, mapping: NameMapping, method: str) -> tuple[dict, list[Node | None], ValidationReport]:
        """:meth:`setWeightsData` の検査を行い、適用に使う値を返す。シーンは変更しない。

        Args:
            data (dict): :meth:`getWeightsData` の形の辞書。
            mapping (NameMapping): 名前の対応付け。
            method (str): ``"index"`` または ``"position"``。

        Returns:
            tuple[dict, list[Node | None], ValidationReport]: 検査済みのデータ、保存した
                influenceごとのシーンのノード(見つからなければNone)、missingを記録した報告。

        Raises:
            TypeError: dataが辞書でない場合。
            ValueError: データの形が不正、``method="index"`` で頂点数が違う、位置が無い、または
                保存したinfluenceが1つもシーンに無い場合。
            RuntimeError: 保存したデータにレイヤーが無く、このskinClusterにSkin Toolsのレイヤーがある場合。
        """
        ...
    def _apply_weights_data(self, saved: dict, nodes: list[Node | None], method: str, report: ValidationReport, fast: bool) -> None:
        """検査済みのデータを書き戻す(:meth:`setWeightsData` の本体)。Undoの文脈は呼出し側が持つ。

        Args:
            saved (dict): :meth:`_parse_weights_data` の戻り値。
            nodes (list[Node | None]): 保存したinfluenceごとのシーンのノード。
            method (str): ``"index"`` または ``"position"``。
            report (ValidationReport): 書かなかったものの記録先。
            fast (bool): TrueならUndoなしのOpenMaya更新。

        Returns:
            None: 値を返さない。
        """
        ...
    def _weight_sources(self, saved: dict, method: str) -> Sequence[int]:
        """現在の各頂点が値を使う、保存した頂点の番号を返す。

        Args:
            saved (dict): 検査済みのデータ。
            method (str): ``"index"`` は同じ番号、``"position"`` は最も近い保存位置の頂点。

        Returns:
            Sequence[int]: 現在の頂点番号順の、保存した頂点の番号。
        """
        ...
    def _weight_rows(self, saved: dict, columns: list[int | None], width: int, sources: Sequence[int], report: ValidationReport) -> tuple[list[int], list[float]]:
        """今の頂点ごとに、すべてのインフルエンス(物理的な順番)のウェイトの行を作る。シーンは変えない。

        見つからないインフルエンスの値は除き、残りを比率を保って元の合計まで拡大する。
        残りがすべて0の頂点は書かずに、reportへ記録する。

        Args:
            saved (dict): 確かめたデータ。
            columns (list[int | None]): 保存したインフルエンスごとの、今の物理的な番号。見つからなければNone。
            width (int): 今のインフルエンスの数。
            sources (Sequence[int]): 今の頂点ごとの、保存した頂点の番号。
            report (ValidationReport): 書かない頂点の記録先。

        Returns:
            tuple[list[int], list[float]]: 書き込む頂点の番号(小さい順)と、頂点の順・物理的な順番で1列に並べた値。
        """
        ...
    def _write_blend_weights(self, blend: list[float] | None, sources: Sequence[int], fast: bool) -> None:
        """DQブレンドウェイトを、現在の値と違う場合だけ全頂点へ書く。

        Args:
            blend (list[float] | None): 保存した頂点ごとの値。Noneは書かない。
            sources (Sequence[int]): 現在の頂点ごとの、保存した頂点の番号。
            fast (bool): TrueならMFnSkinCluster.setBlendWeights、FalseならsetBlendWeightsの通常経路。

        Returns:
            None: 値を返さない。
        """
        ...
    def _apply_weight_settings(self, settings: dict, report: ValidationReport, fast: bool) -> None:
        """スキニングの設定を、現在の値と違うものだけ書く。書けない設定はreportへ記録する。

        Args:
            settings (dict): 検査済みの ``settings``。
            report (ValidationReport): 書かなかった設定の記録先。
            fast (bool): TrueならUndoなしのOpenMaya更新。

        Returns:
            None: 値を返さない。
        """
        ...
    def _capture_ngskin_layers(self, paths: om2.MDagPathArray) -> list[dict] | None:
        """ngSkinTools2のレイヤーを、:meth:`getWeightsData` の ``ngSkinLayers`` の形で取得する。

        Args:
            paths (om2.MDagPathArray): influenceObjects()。レイヤーの論理番号を保存の位置へ変換する。

        Returns:
            list[dict] | None: レイヤーごとの辞書。形状がMeshでない、ngSkinTools2を使えない、またはレイヤーが無ければNone。
        """
        ...
    def _apply_ngskin_layers(self, saved_layers: list[dict] | None, columns: list[int | None], logical: list[int], sources: Sequence[int], report: ValidationReport, fast: bool) -> None:
        """保存したngSkinTools2のレイヤーで、このskinClusterのレイヤーを作り直す。

        Args:
            saved_layers (list[dict] | None): 検査済みの ``ngSkinLayers``。
            columns (list[int | None]): 保存したinfluenceごとの、現在の物理番号。
            logical (list[int]): 現在の物理番号ごとのweights[]の論理番号(ngSkinTools2のinfluence番号)。
            sources (Sequence[int]): 現在の頂点ごとの、保存した頂点の番号。
            report (ValidationReport): 書かなかったものの記録先。
            fast (bool): TrueならレイヤーのウェイトのUndoを記録しない。

        Returns:
            None: 値を返さない。
        """
        ...
    @staticmethod
    def _ngskin_api() -> ModuleType | None:
        """読み込み済みのngSkinTools2のAPIを返す。

        Returns:
            module | None: ``ngSkinTools2.api``。プラグイン未ロード・APIなしはNone。
        """
        ...
    def _input_points(self) -> om2.MPointArray:
        """skinClusterに入る前の独立した頂点/CVの位置(オブジェクト空間、cm)を返す。

        入力の形状を読めない場合は、出力の位置を返す。周期方向の重複CVは含めない。

        Returns:
            om2.MPointArray: _weight_point_indicesと同じ順の位置。
        """
        ...
    def _geometry_points(self, geometry: om2.MObject | om2.MDagPath) -> om2.MPointArray:
        """形状データの位置を、ウェイトを持つ点の順へ並べる。

        Args:
            geometry (om2.MObject | om2.MDagPath): 入力データまたは出力Shape。

        Returns:
            om2.MPointArray: 独立した頂点/CVのオブジェクト空間位置。
        """
        ...
    @classmethod
    def _parse_weights_data(cls, data: dict) -> dict:
        """:meth:`getWeightsData` の辞書の形を確かめ、適用に使う形へ変える。シーンは変更しない。

        Args:
            data (dict): 確かめる辞書。

        Returns:
            dict: ``vertexCount``・``pointIndices`` (無ければNone)・``influences`` (NodeRefのlist)・``influenceLocks``・
                ``weights`` (indicesとvaluesの組)・``blendWeights``・``positions``・``settings``・
                ``ngSkinLayers`` を持つ辞書。

        Raises:
            TypeError: dataが辞書でない場合。
            ValueError: 形が不正な場合。
        """
        ...
    @classmethod
    def _parse_weight_settings(cls, settings: dict | None) -> dict:
        """``settings`` の形を確かめる。

        Args:
            settings (dict | None): 保存した設定。Noneは設定を書かない。

        Returns:
            dict: 4つの設定。保存に無い設定はNone。

        Raises:
            ValueError: 形または値が不正な場合。
        """
        ...
    @staticmethod
    def _parse_ngskin_layers(layers: list[dict] | None, width: int, count: int) -> list[dict] | None:
        """``ngSkinLayers`` の形と、親の対応(循環が無いこと)を確かめる。

        Args:
            layers (list[dict] | None): 保存したレイヤー。
            width (int): 保存したinfluenceの数。
            count (int): 保存した頂点数。

        Returns:
            list[dict] | None: 確かめたレイヤー。無ければNone。

        Raises:
            ValueError: 形が不正、または親が循環する場合。
        """
        ...
    def _inverted_points(self, sculpted_points: om2.MPointArray) -> list[tuple[float, float, float]]:
        """:meth:`invertShape` の頂点の位置(Origの空間)を計算する。シーンは変更しない。

        Args:
            sculpted_points (om2.MPointArray): 現在のポーズで整えた形のオブジェクト空間の頂点。

        Returns:
            list[tuple[float, float, float]]: 頂点番号順の補正形状の位置(cm)。
        """
        ...
    @staticmethod
    def _plug_matrix(plug: om2.MPlug) -> om2.MMatrix:
        """matrix型のアトリビュートの値を読む。値の無い要素は単位マトリクスにする。

        Args:
            plug (om2.MPlug): matrix型のアトリビュートのPlug。

        Returns:
            om2.MMatrix: 値。
        """
        ...
    @staticmethod
    def _geometry_skin_uuids(node: Node) -> list[str]:
        """形状を変形しているskinClusterのUUIDを集める。

        集め方はDagNode.getSkinClusters(asInfluence=False)と同じ(インフルエンスとしての接続は見ない)。

        Args:
            node (Node): 調べるノード。DAGノードでなければ空になる。

        Returns:
            list[str]: skinClusterのUUIDの文字列。並びはgetSkinClustersと同じ。
        """
        ...
    def _uuid_or_none(self, node: str | Node) -> str | None:
        """ノードの名前からMayaのUUIDを取得する。

        Args:
            node (str | Node): UUIDを調べるノードの名前、またはNode。

        Returns:
            str | None: ノードのUUID。ノードが無ければNone。

        Raises:
            TypeError: nodeがノードとして扱えない型の場合。
        """
        ...
    @staticmethod
    def _path_uuid(path: om2.MDagPath) -> str | None:
        """インフルエンスのDAGパスから、名前を使わずにMayaのUUIDを取得する。

        ``_uuid_or_none(path.fullPathName())`` と同じ値を、名前から探し直さずに求める。

        Args:
            path (om2.MDagPath): influenceObjects()のパス。

        Returns:
            str | None: ノードのUUID。パスかノードが無効ならNone。
        """
        ...
    @staticmethod
    def _all_points_name(shape: Node) -> str:
        """形状のすべての点を表すコンポーネントの名前を返す(skinPercentへ渡すため)。

        Args:
            shape (Node): 変形される形状。

        Returns:
            str: ``vtx[*]``・``cv[*]``・``cv[*][*]``・``pt[*][*][*]`` のどれかを付けた名前。それ以外の型はShapeの名前。
        """
        ...
    def _geometry_node(self) -> om2.MObject:
        """オブジェクトを作ったときの、先頭のジオメトリのMObjectを返す。

        Returns:
            om2.MObject: _geometry_pathが指すノード。
        """
        ...
    def _geometry_dag_path(self, name: str) -> om2.MDagPath:
        """ジオメトリの名前から、shapeまでたどったMDagPathを取得する。

        Args:
            name (str): ジオメトリのノードの名前。

        Returns:
            om2.MDagPath: DAGパス。Transformの名前なら、その下のshapeまでたどったパス。
        """
        ...
    def _geometry_view(self, geometry_index: int) -> SkinCluster:
        """指定した番号の形状を対象にした、このskinClusterの写しを返す。

        ウェイトの処理は ``_geometry_path`` の形状を対象にするため、それだけを差し替えた写しで処理する。
        Mayaのskinクラスタは、変形するすべての形状で ``weightList`` を共有するので、
        差し替えるのは頂点の数・番号の確かめと、OpenMayaへ渡す形状だけでよい。

        Args:
            geometry_index (int): 対象の形状の論理番号。

        Returns:
            SkinCluster: 先頭の形状なら自身、それ以外は ``_geometry_path`` を差し替えた写し。

        Raises:
            TypeError: geometry_indexがintでない場合。
            IndexError: その番号の形状が無い場合。
            RuntimeError: ノードが無効な場合。
        """
        ...
    def _first_geometry_name(self) -> str:
        """skinClusterが変形している先頭のジオメトリの名前を取得する。

        Returns:
            str: skinClusterに登録されている先頭のジオメトリの名前(フルパス)。

        Raises:
            IndexError: ジオメトリが無い場合。
        """
        ...
    def _physical_influence_index(self, joint: str) -> int | None:
        """登録されているインフルエンスの名前・UUIDと比べて、物理的な番号を取得する。

        Args:
            joint (str): 探すインフルエンスの名前。

        Returns:
            int | None: influenceObjects()のリストの中の位置。UUIDかpartialの名前が一致する候補のうち、
                最初のものの物理的な番号を返し、weights[]の論理番号は返さない。登録されていなければNone。
        """
        ...
    def _all_points_component_and_count(self) -> tuple[om2.MObject, int]:
        """先頭の形状の独立した頂点/CVのcomponentと、点の数を作る。

        Returns:
            tuple[om2.MObject, int]: 独立した点を含むcomponentと点の数。
        """
        ...
    def _weight_point_indices(self) -> Sequence[int]:
        """ウェイトを持つ独立した点の通し番号を取得する。

        Returns:
            Sequence[int]: Meshは頂点番号、カーブは独立CV番号、曲面はu*全V方向CV数+v。周期曲面では疎になる。

        Raises:
            NotImplementedError: Mesh・NURBS以外の場合。
        """
        ...
    def _point_component(self, indices: Iterable[int]) -> om2.MObject:
        """検査済みの通し番号から形状に対応するOpenMayaコンポーネントを作る。

        Args:
            indices (Iterable[int]): 独立した点の通し番号。

        Returns:
            om2.MObject: 頂点またはCVのコンポーネント。
        """
        ...
    def _cv_indices(self, vertices: Component | Components | int | str | Iterable) -> list[int]:
        """CV参照・名前・通し番号を、独立CVのウェイト番号へ変える。

        Args:
            vertices (Component | Components | int | str | Iterable): 先頭形状のCV。周期方向の重複CVは先頭側へ写す。

        Returns:
            list[int]: 指定順の通し番号。重複なし。

        Raises:
            TypeError: CVでない入力(bool・float・別の種類のコンポーネントなど)の場合。
            ValueError: 対象の形状以外のCVの場合、または同じCVが重複している場合。
            IndexError: CVの番号が範囲外の場合。
            RuntimeError: 名前のノードが無い場合。
        """
        ...
    def _require_influences(self, influences: str | Node | Iterable) -> list[int]:
        """インフルエンスの指定を確かめ、指定した順の物理的な番号へ変える。シーンは変えない。

        Args:
            influences (str | Node | Iterable): インフルエンスの指定。この順で番号を返す。

        Returns:
            list[int]: influenceObjects()の中での物理的な番号。weights[]の論理番号ではない。

        Raises:
            TypeError: 頂点などのコンポーネントやアトリビュートを渡した場合、または入力の型が正しくない場合。
            ValueError: 空・未登録・重複の場合。
        """
        ...
    def _requested_point_indices(self, vertices: Vertex | Vertices | int | str | Iterable | None) -> list[int] | None:
        """頂点の指定を、対象の形状(既定は先頭の形状)の頂点番号のリストへ変える。シーンは変えない。

        NURBSでは :meth:`_cv_indices` でCVの通し番号へ変える。

        Args:
            vertices (Vertex | Vertices | int | str | Iterable | None): 頂点のオブジェクト・番号・名前
                (``"mesh.vtx[0:3]"`` のような範囲も指定できる)、またはそれらを順に取り出せるもの。NURBSではCVの指定。

        Returns:
            list[int] | None: 指定した順の頂点番号。Noneを渡したときはNone(すべての頂点)。

        Raises:
            TypeError: 頂点ではない入力(bool・float・エッジなど)の場合。
            ValueError: 対象の形状以外の頂点の場合、または同じ頂点が重複している場合。
            IndexError: 頂点の番号が範囲外の場合。
            RuntimeError: 名前のノードが無い場合。
        """
        ...
    @staticmethod
    def _vertex_name_indices(name: str, mesh: om2.MObject, num_vertices: int) -> list[int]:
        """``"mesh.vtx[0:3]"`` のような頂点名を、先頭Meshの頂点番号へ展開する。

        Args:
            name (str): 頂点の名前。範囲・``[*]`` を含んでよい。
            mesh (om2.MObject): 先頭MeshのShape。
            num_vertices (int): 先頭Meshの頂点数。complete指定の展開に使う。

        Returns:
            list[int]: Mayaが返す順の頂点番号。

        Raises:
            TypeError: 頂点以外のコンポーネント、またはノード名だけの場合。
            ValueError: 空文字、または先頭Mesh以外の頂点の場合。
            RuntimeError: 名前を解決できない場合。
        """
        ...
    def _single_point_index(self, vertex: Component | int | str) -> int:
        """1頂点/CVの指定を通し番号へ変換する。

        Args:
            vertex (Component | int | str): 対象の形状(既定は先頭の形状)の1頂点/CV。

        Returns:
            int: 頂点番号(NURBSではCVの通し番号)。

        Raises:
            TypeError: Noneや頂点/CV以外の型の場合。
            ValueError: 1つでない、または対象の形状以外の頂点/CVの場合。
            IndexError: 番号が範囲外の場合。
            RuntimeError: 名前のノードが無い場合。
        """
        ...
    def _read_rows(self, vertex_indices: Sequence[int], physical_indices: Iterable[int]) -> list[list[float]]:
        """指定頂点・指定influenceのウェイトを、頂点ごとの行として読み取る。

        MFnSkinCluster.getWeightsはcomponentの番号を昇順で返すため、昇順で読んでから指定順へ並べ直す。

        Args:
            vertex_indices (Sequence[int]): 検証済みの頂点番号。重複なし。
            physical_indices (Iterable[int]): influenceObjects()内の物理番号。

        Returns:
            list[list[float]]: vertex_indicesの順の行。各行はphysical_indicesの順。
        """
        ...
    @staticmethod
    def _influence_locked(path: om2.MDagPath) -> bool:
        """influenceのlockInfluenceWeightsが有効か調べる。アトリビュートが無い型はFalse。

        Args:
            path (om2.MDagPath): influenceObjects()のパス。

        Returns:
            bool: ロックされている場合True。
        """
        ...
    @staticmethod
    def _normalize_row(row: list[float], vertex: int, specified: Iterable[int], free: Iterable[int], locked: Iterable[int]) -> None:
        """1つの頂点の、すべてのインフルエンスの値を、指定した列を優先して合計1へ正規化する。

        rowをその場で書き換える。

        - ロックした列は値を保つ。
        - 空き(``1 - ロック合計``)から指定した列の合計を引いた残りに、自由な列(指定もロックもしていない列)を
          比率で合わせる。
        - 指定した列の合計が空きを超える場合と、自由な列がすべて0の場合は、指定した列を比率で空きに合わせ、
          自由な列を0にする。

        Args:
            row (list[float]): すべてのインフルエンスの値。物理的な順番に並ぶ。
            vertex (int): エラーの表示に使う頂点の番号。
            specified (Iterable[int]): 値を指定した物理的な番号。
            free (Iterable[int]): 指定もロックもしていない物理的な番号。
            locked (Iterable[int]): 値を保つ、ロックした指定していない物理的な番号。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: 負の値や有限でない値がある場合、ロックした値の合計が1を超える場合、
                または合計が0で正規化できない場合。
        """
        ...
    def _normalized_write(self, values: list[float], width: int, vertex_indices: Sequence[int], physical_indices: list[int]) -> tuple[list[float], list[int]]:
        """setWeights(normalize=True)で書き込む値を、対象の頂点の今の値から計算する。シーンは変えない。

        Args:
            values (list[float]): 確かめたV*K個の値、またはすべての頂点に共通のK個の値。
            width (int): 指定した列の数K。
            vertex_indices (Sequence[int]): 書き込む頂点の番号。
            physical_indices (list[int]): 指定したインフルエンスの物理的な番号。

        Returns:
            tuple[list[float], list[int]]: 頂点の順に1列に並べた値と、その列の物理的な番号。
                指定した列の後に、値が変わった指定していない列を、物理的な順番で続ける。
        """
        ...
    def _get_or_bind_copy_destination(self, target: str | Node, uv_set: str | None = ...) -> SkinCluster:
        """copyWeightsToの転送先のSkinClusterを決める。すでにあるものを使うか、新しくバインドする。

        Args:
            target (str | Node): skinCluster、または形状かその親のTransform。
            uv_set (str | None): 転送先で検査するUVセット名。バインドする前に検査する。

        Returns:
            SkinCluster: 転送先。形状にskinClusterが無ければ、自身のインフルエンスでバインドしたもの。

        Raises:
            TypeError: skinClusterでも形状でもない場合、またはuv_setを指定して対象がMeshでない場合。
            ValueError: 形状を複数のskinClusterが変形している場合、またはuv_setのUVセットが無い・未割り当てのフェースがある場合。
            RuntimeError: その名前のノードが無い場合、またはMayaがバインドを拒否した場合。
        """
        ...
    @staticmethod
    def _require_copy_uv_set(path: om2.MDagPath, uv_set: str):
        """UV転送に使うMeshのUVセットと全フェースへの割り当てを検査する。

        Args:
            path (om2.MDagPath): コピー元または先のShape。
            uv_set (str): UVセット名。

        Raises:
            TypeError: Meshでない場合。
            ValueError: セットが無い、またはUVが割り当てられていないフェースがある場合。
        """
        ...
    @staticmethod
    def _has_geometry(path: om2.MDagPath) -> bool:
        """DAGパスが形状、または直下に中間でない形状を持つTransformか調べる。

        Args:
            path (om2.MDagPath): 調べるパス。

        Returns:
            bool: 形状を持つ場合True。
        """
        ...
    @staticmethod
    def _require_choice(value: str, name: str, choices: Sequence[str]) -> str:
        """文字列の選択肢を検証する。

        Args:
            value (str): 検証する値。
            name (str): エラー表示用の引数名。
            choices (Sequence[str]): 受け付ける値。

        Returns:
            str: 検証済みの値。

        Raises:
            TypeError: 文字列でない場合。
            ValueError: 選択肢にない場合。
        """
        ...
    def _flatten_weight_rows(self, joints: str | Node | Iterable, weights: Iterable[Iterable[float]]) -> list[object]:
        """頂点ごとの行を、:meth:`setWeights` の平坦な値の並びへ変換する。

        Args:
            joints (str | Node | Iterable): 指定influence。行の長さの基準。
            weights (Iterable[Iterable[float]]): 頂点ごとの行。

        Returns:
            list[object]: 行を順につないだ値。値の検証は呼出し側が行う。

        Raises:
            TypeError: 行が反復できない、または文字列の場合。
            ValueError: 行の長さが指定influenceの数と合わない場合。
        """
        ...
    def _prepare_weight_values(self, joints: Iterable, weights: Iterable, vertices: object = ..., broadcast: bool = ...) -> tuple:
        """指定influence・頂点と平坦なウェイト入力を検証する。

        値の数・有限性と、対象が空でなく登録済み/重複なしであることを検証する。
        非負・合計1・レイヤー・lockInfluenceWeightsは検査しない。シーンには書き込まない。

        Args:
            joints (Iterable): 指定順のinfluence参照。
            weights (Iterable): 頂点順のV*K値、またはbroadcast時の共通K値。
            vertices (object): :meth:`_requested_point_indices` が受け付ける頂点指定。Noneは全頂点。
            broadcast (bool): TrueならK個の値を全対象頂点へ適用する。

        Returns:
            tuple: float値リスト、指定列数K、対象頂点番号の列、指定順の物理番号リスト。

        Raises:
            TypeError: weightsが文字列の場合、または数値に変換できない型の値がある場合。
            ValueError: 件数不一致、または値が有限でない場合。K個をbroadcastなしで複数頂点へ渡した場合は、broadcast=True・components=の
                指定を促す。
        """
        ...
    def _set_weight_values_fast(self, values: list[float], width: int, vertex_indices: Sequence[int], logical_indices: list[int], check: bool = ...) -> None:
        """対象のウェイトPlugを検査し、頂点・指定列の順にOpenMayaで生値を書き込む。

        check=Trueなら書き込めるかを、weightsに範囲の定義があれば範囲を、全件について確かめてから書き込む。
        Meshでは、書き込みは ``MFnSkinCluster.setWeights(normalize=False)`` の1回で行い、指定していない列は変えない。
        normalizeWeightsが1(interactive)のときは、書く間だけ0にして元へ戻す(liwは変えない)。
        normalizeWeightsが1でロック・入力の接続があって変えられないときは、MPlugへ1値ずつ書き込む。
        値が0の要素はMayaが削除する(読み取る値は0のまま)。メッシュ以外の形状・同じ頂点や列の重複・登録の無い列は、
        MPlugへ1値ずつ書き込む。
        事前検査後のAPI書込み失敗は自動で戻さず、Undo設定を変更しない。

        Args:
            values (list[float]): 検証済みのV*K値または共通K値。
            width (int): 指定列数K。
            vertex_indices (Sequence[int]): 書き込む頂点番号。valuesの行の順。
            logical_indices (list[int]): weights[]の論理番号。指定influence順。
            check (bool): Trueなら、書き込む前に、書き込めるか(ロック・入力の接続)を確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: check=Trueで書き込めない要素がある場合、範囲外の値がある場合、またはMayaが書き込みを拒否した場合。
        """
        ...
    def _require_weight_plugs_writable(self, vertex_indices: Sequence[int], logical_indices: Sequence[int]) -> None:
        """``weightList[v].weights[i]`` の全部の要素へ書き込めるかを確かめる。シーンは変えない。

        親側(``weightList[v].weights`` より上)は頂点ごとに1回だけ調べ、ロックか入力の接続がある要素でだけ
        :func:`mlib.core.fastWrite.require_writable` を呼んで、その文言の例外にする。

        Args:
            vertex_indices (Sequence[int]): 書き込む頂点番号。
            logical_indices (Sequence[int]): weights[]の論理番号。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: ロックや入力の接続などで、書き込めない要素がある場合。
        """
        ...
    @staticmethod
    def _plug_chain_blocked(plug: om2.MPlug) -> bool:
        """Plugと、その親・マルチアトリビュート側のどこかに、ロックか入力の接続があるかを調べる。

        :func:`mlib.core.fastWrite.require_writable` が要素から親へたどって行う判定を、
        同じ頂点の要素どうしで使い回すために使う。例外は出さず、書き込めないアトリビュートかどうかも判定しない。

        Args:
            plug (om2.MPlug): 調べ始めるPlug。weightList[v].weightsのようなマルチアトリビュートのPlug。

        Returns:
            bool: どこかがロックされているか、入力の接続を持っていればTrue。
        """
        ...
    def _set_weight_values_cmds(self, values: list[float], width: int, vertex_indices: Sequence[int], logical_indices: list[int], check: bool = ...) -> None:
        """頂点・指定influence列の順に、cmdsで生のウェイト値を書き込む。

        weights[]には疎な論理番号を使う。指定順で論理番号が1ずつ増える列は
        ``weights[a:b]`` の範囲指定で1回のsetAttrにまとめ、番号の穴や順序の入れ替わりで区切る。
        check=Trueなら書く前に全部の要素を確かめる。check=Falseでは事前の検査をせず、
        途中で拒否された場合も先行する書込みを自動で戻さない。Undoチャンクは呼出し側が管理する。

        範囲指定のsetAttrはロック・入力接続などで拒否されると範囲内のどの要素も更新しない。
        その場合だけ同じ範囲を要素ごとのsetAttrで書き直し、従来の要素ごとの書込みと同じく
        拒否された要素の手前まで更新して、その要素のMayaのエラーを送出する。

        Args:
            values (list[float]): 検証済みのV*K値または共通K値。
            width (int): 指定列数K。
            vertex_indices (Sequence[int]): 書き込む頂点番号。valuesの行の順。
            logical_indices (list[int]): weights[]の論理番号。指定influence順。
            check (bool): Trueなら、書き込む前に、全部の要素へ書き込めるか(ロック・入力の接続)を確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: check=Trueで、書き込めない要素がある場合。または、Mayaが書き込みを拒否した場合。
        """
        ...
    @staticmethod
    def _consecutive_runs(logical_indices: Sequence[int]) -> list[tuple[int, int, int]]:
        """指定順の論理番号を、1ずつ増える連続した区間へ分ける。

        Args:
            logical_indices (Sequence[int]): weights[]の論理番号。指定influence順。

        Returns:
            list[tuple[int, int, int]]: 区間ごとの、指定列での開始位置・先頭の論理番号・要素数。
                例えば[0, 1, 3, 2]は[(0, 0, 2), (2, 3, 1), (3, 2, 1)]。
        """
        ...
    def _physical_influence_indices(self, requested_influences: Iterable[str], available_influences: om2.MDagPathArray) -> list[int | None]:
        """インフルエンスの名前を物理的な番号へ変える。

        1回の操作の中では、UUIDと名前の検索表を作り直さずに使い回す。

        Args:
            requested_influences (Iterable[str]): インフルエンスの名前。この順で番号を返す。
            available_influences (om2.MDagPathArray): 操作を始めたときのインフルエンスの並び。

        Returns:
            list[int | None]: 入力の順の物理的な番号。登録されていなければNone。
                同じUUIDに複数のパスがある場合は、1つずつ探していた以前の方法と同じく先頭のものを選ぶ。
        """
        ...
    def _rewrite_rows(self, vertices, change: Callable, fast: bool, check: bool) -> None:
        """先頭の形状の頂点/CVの行をchangeで変え、値が変わった頂点・列だけを書き込む。

        Args:
            vertices: 対象の頂点の指定(:meth:`_requested_point_indices` と同じ)。Noneならすべての頂点。
            change (Callable): ``change(row, vertex, free, locked)`` が新しい行を返す。Noneなら変えない。
                freeはロックしていない物理番号のlist、lockedはロックした物理番号のset。
            fast (bool): TrueならUndoなしのOpenMaya更新。
            check (bool): Trueなら書き込む前に書き込めるかを確かめる。

        Returns:
            None: 値を返さない。
        """
        ...
    def _write_changed_rows(self, paths: om2.MDagPathArray, physical: list[int], edited: list[tuple[int, list[float], list[float]]], fast: bool, check: bool) -> None:
        """(頂点, 元の行, 新しい行)のうち、値が変わった頂点・列だけを書き込む。

        Args:
            paths (om2.MDagPathArray): influenceObjects()のパス。
            physical (list[int]): 行の列に当たる物理番号。
            edited (list[tuple[int, list[float], list[float]]]): 頂点と、元の行・新しい行。
            fast (bool): TrueならUndoなしのOpenMaya更新。
            check (bool): Trueなら書き込む前に書き込めるかを確かめる。

        Returns:
            None: 値を返さない。
        """
        ...
    def _transfer_rows(self, pairs: list[tuple[str, str]], vertex_indices: list[int] | None, add: bool, fast: bool, check: bool = ...) -> None:
        """頂点の行を読み、組ごとにsourceの値をtargetへ移して、変わった値だけを書き込む。

        Args:
            pairs (list[tuple[str, str]]): sourceとtargetのフルパスの組(同じものどうしは除いてある)。
            vertex_indices (list[int] | None): 対象の頂点。Noneならすべての頂点。
            add (bool): Trueならtargetへ足し、Falseならsourceの値で置き換える。
            fast (bool): TrueならUndoなしのOpenMaya更新。
            check (bool): Trueなら、書き込む前に書き込めるかを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: sourceかtargetがロックされている場合、skinClusterがロックされているかリファレンスの場合、
                check=Trueで ``weightList`` がロックされている場合、または書き込めない要素がある場合。
        """
        ...
    def _transfer_weights_fast(self, pairs: list[tuple[str, str]], check: bool) -> None:
        """インフルエンスの間でウェイトを移す(:meth:`transferWeights` のfastの経路)。

        skinPercentでウェイトを移したときと、interactiveの正規化と同じ結果にする。

        Args:
            pairs (list[tuple[str, str]]): 確かめてある(移し元, 移し先)のインフルエンス名の組。
            check (bool): Trueなら、書き込む前に ``weightList`` とその要素のロック・入力の接続を確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: ウェイトに負の値・有限でない値がある場合。
            RuntimeError: レイヤーがある・インフルエンスがロックされている場合、またはcheck=Trueでウェイトがロックされているか接続されている場合。
            NotImplementedError: ジオメトリが1つでない場合。
        """
        ...
    def _transfer_pair(self, source_joint: str, target_joint: str) -> None:
        """sourceのインフルエンスのウェイトをtargetへ移す。

        sourceが影響している頂点を選択し、skinPercentのtransformMoveWeightsを実行する。
        selectInfluenceVertsは頂点が1つも無くてもシェイプとインフルエンスを選ぶため、
        頂点のコンポーネントが選ばれたときだけskinPercentを呼ぶ。選択の状態は呼び出し側が戻す。

        Args:
            source_joint (str): 移し元のインフルエンスの名前。
            target_joint (str): 移し先のインフルエンスの名前。

        Returns:
            None: 値を返さない。
        """
        ...
    def _influence_removal_target(self, joint: Node | str, transfer_to_parent: bool = ..., *, repair: bool = ...) -> tuple[Node, str | None]:
        """削除可否と祖先移送先を変更前に確認する。

        Args:
            joint (Node | str): 処理対象のインフルエンス。
            transfer_to_parent (bool): 削除前にウェイトを親インフルエンスへ移すか。
            repair (bool): 不正ウェイトの除去を許可するか。検証中は変更しない。

        Returns:
            tuple[Node, str | None]: 対象のノードと、ウェイトの移送先のインフルエンスの名前(移さないときはNone)。

        Raises:
            TypeError: transfer_to_parent・repairがboolでない場合。
            ValueError: 対象がこのskinClusterのインフルエンスでない場合、またはインフルエンスが1つしか無い場合。
            RuntimeError: repair=Trueで、ウェイトを直せない(ロックや接続がある)場合。
        """
        ...
    def _influence_removal_plans(self, nodes: list[Node | str], transfer_to_parent: bool = ..., *, repair: bool = ...) -> tuple[list[tuple[Node, str | None]], tuple[list[int], list[float]] | None]:
        """複数のinfluenceの解除を変更前に検査し、深いものから順の解除計画を返す。シーンは変更しない。

        Args:
            nodes (list[Node | str]): 解除するinfluence。
            transfer_to_parent (bool): 祖先influenceへウェイトを移すか。
            repair (bool): 不正ウェイトの修復を許可するか。検証中は変更しない。

        Returns:
            tuple[list[tuple[Node, str | None]], tuple[list[int], list[float]] | None]: 深い順の、解除する
                influenceと移送先のinfluence名の列と、検査で読んだ列と値(未読ならNone)。

        Raises:
            TypeError: transfer_to_parent・repairがboolでない場合。
            ValueError: 未登録のinfluenceの場合、インフルエンスが1つしか無い場合、または移送する列に負の値・有限でない値がある場合。
            RuntimeError: 移送で書き込む要素がロック・入力接続されている場合、またはrepair=Trueでウェイトを直せない場合。
        """
        ...
    def _apply_influence_removals(self, plans: list[tuple[Node, str | None]], snapshot: tuple[list[int], list[float]] | None, *, repair: bool = ..., fast: bool = ..., deleting: bool = ...) -> None:
        """検査済みのinfluenceのウェイトを1回の読み書きで移送し、登録をまとめて解除する。

        親子を同時に外す場合も、途中の列を経由せず最終の移送先へ直接加算する。ngSkinTools2のレイヤーが
        使えるときはレイヤーごとに移送し、skinClusterのウェイトはレイヤーの再計算に任せる。

        Args:
            plans (list[tuple[Node, str | None]]): 深い順の、解除するinfluenceと移送先のinfluence名。
            snapshot (tuple[list[int], list[float]] | None): 検査時に読んだ列と値。Noneは読み直す。
            repair (bool): 不正ウェイトを修復してから処理する。
            fast (bool): Trueならウェイトの書込みをOpenMayaで行い、登録解除もUndoへ記録しない。
            deleting (bool): Trueなら直後にノードを削除する。0にした列の登録はMayaの削除処理が解除する。

        Returns:
            None: 値を返さない。
        """
        ...
    def _without_undo(self, enabled: bool) -> GeneratorContextManager[None]:
        """enabledのとき、処理をUndoへ記録しない。キューは消さない。

        Args:
            enabled (bool): TrueならUndoの記録を止める。Falseなら何もしない。

        Yields:
            None: 値を渡さない。
        """
        ...
    def _move_weights(self, moves: dict[int, int], logical: list[int], snapshot: tuple[list[int], list[float]] | None, *, fast: bool = ...) -> None:
        """移送元の値を移送先へ加算し、変わった要素だけを書き込む。

        保存値を明示的に加算する(skinPercentの移送は正規化設定に依存するため)。

        Args:
            moves (dict[int, int]): 移送元と最終の移送先の物理番号。
            logical (list[int]): 物理番号から論理番号への対応。
            snapshot (tuple[list[int], list[float]] | None): 読み済みの列と値。Noneは読む。
            fast (bool): TrueならUndoなしのOpenMaya更新。

        Returns:
            None: 値を返さない。
        """
        ...
    def _write_weight_entries(self, entries: list[tuple[tuple[int, int], float]], *, fast: bool = ...) -> None:
        """頂点と論理番号で指定した要素へ、生のウェイト値を書き込む。

        Args:
            entries (list[tuple[tuple[int, int], float]]): 頂点と論理番号の順に並べた((頂点, 論理番号), 値)の列。
            fast (bool): Trueなら全要素を検査してからOpenMayaで書き込み、Undoへ記録しない。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: 要素がロック・入力接続されている、またはMayaが設定を拒否した場合。
        """
        ...
    def _remove_weight_elements(self, elements: list[om2.MPlug], *, fast: bool = ...) -> None:
        """検査済みのウェイト要素を除去する。

        Args:
            elements (list[om2.MPlug]): 除去する要素。
            fast (bool): TrueならUndoなしのOpenMaya更新。

        Returns:
            None: 値を返さない。
        """
        ...
    def _require_transferable(self, pairs: list[tuple[Node, str]]) -> tuple[list[int], list[float]]:
        """祖先移送で読み書きする列を、変更前に検査する。シーンは変更しない。

        値は読み書きする列の全頂点を調べ、ロック・入力接続は移送元のいずれかにウェイトがある頂点の
        各列だけを調べる。親子を同時に外すと子のウェイトが親の列を経由するため、頂点は全移送元の和で扱う。

        Args:
            pairs (list[tuple[Node, str]]): 移送元のinfluenceと移送先のinfluence名の組。

        Returns:
            tuple[list[int], list[float]]: 読んだ列の物理番号と、頂点順の値。移送で読み直さずに使う。

        Raises:
            ValueError: 対象の列に負値・非有限値がある場合。
            RuntimeError: 書き込む要素のロック・入力接続がある場合。
        """
        ...
    def _editable_weights(self, *, check: bool = ...) -> tuple[list[str], list[float]]:
        """先頭の形状のすべてのインフルエンスの値を取得する。ロックしたインフルエンス・レイヤー・ウェイトのロックと接続(check=Trueのとき)があれば拒否する。

        Args:
            check (bool): Falseなら ``weightList`` とその要素のロック・入力の接続を確かめない。

        Returns:
            tuple[list[str], list[float]]: 物理順のインフルエンス名と、頂点の順×インフルエンスの順で1列に並べた値。

        Raises:
            ValueError: インフルエンスが無い場合、または負の値・有限でない値がある場合。
            RuntimeError: ロックしたインフルエンス・レイヤーがある場合、またはcheck=Trueでウェイトがロック・入力接続されている場合。
        """
        ...
    def _require_skin_unlocked(self, *attributes: str) -> None:
        """Mayaのコマンドを呼ぶ前に、skinClusterと書き込む先のアトリビュートのロックを確かめる。

        skinClusterのコマンドとcopySkinWeightsには、ノードやアトリビュートのロックを見ずに書くものがあるため使う。

        Args:
            *attributes (str): ロックを確かめるアトリビュートの名前。その上と、すでにある要素・子も調べる。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: skinClusterがロックされているかリファレンスの場合、またはアトリビュートがロックされている場合。
        """
        ...
    def _editable_weight_list(self, *, check_layers: bool = ..., check: bool = ...) -> tuple[list[str], om2.MPlug]:
        """正規化・整理用に全ウェイトの編集条件を検査し、名前列とweightList参照を返す。

        登録influenceが空、lockInfluenceWeightsが有効、既存weightList配下にロック/入力接続(check=Trueのとき)、
        またはレイヤー推定の接続があれば拒否する。値の有限性や符号はここでは検査しない。
        この厳密な編集条件は、setWeightsの直接書込みには適用しない。

        Args:
            check_layers (bool): Falseならレイヤー推定の接続を拒否しない。
            check (bool): Falseなら ``weightList`` とその要素のロック・入力の接続を確かめない。

        Returns:
            tuple[list[str], om2.MPlug]: 物理順のinfluence名と、シーン内weightListへの参照。
                Plugはコピーした値ではない。ロックの一時解除や設定変更は行わない。

        Raises:
            ValueError: インフルエンスが無い場合。
            RuntimeError: ロックしたインフルエンス・レイヤー(check_layers=Trueのとき)がある場合、
                またはcheck=Trueでウェイトがロック・入力接続されている場合。
        """
        ...
    def _require_unlocked_influences(self) -> list[Node]:
        """lockInfluenceWeightsが有効なinfluenceを拒否する。

        Returns:
            list[Node]: 物理順のinfluence。

        Raises:
            RuntimeError: ロックされたinfluenceがある場合。
        """
        ...
    def _weight_cleanup_plan(self, *, check_layers: bool = ..., check: bool = ...) -> tuple[list[om2.MPlug], set[int]]:
        """既存の疎な要素から不正ウェイトの除去計画を作る。シーンは変更しない。

        Args:
            check_layers (bool): Falseならレイヤー推定の接続を拒否しない。
            check (bool): Falseなら ``weightList`` とその要素のロック・入力の接続を確かめない。

        Returns:
            tuple[list[om2.MPlug], set[int]]: 除去対象と、修復後も正値を持つ
                登録済みinfluenceの論理番号。存在しない要素は作成しない。

        Raises:
            ValueError: インフルエンスが無い場合。
            RuntimeError: ウェイトが編集不可(ロックしたインフルエンス・レイヤー・ロック・入力接続)、または除去対象に接続がある場合。
        """
        ...
    def _normalized_weights(self, ndigits: int | None = ..., limit: int | None = ..., *, check: bool = ...) -> tuple[list[str], list[float]]:
        """すべての頂点ウェイトの正規化・列の削減・10進数の丸めを、メモリの上で計算する。

        - 編集できるかと、値が負でない有限の数かを確かめる。各頂点の合計が0なら拒否する。
        - limitを指定したときは、値の大きい列を残してほかの列を0にする。
        - 桁数を指定したときは、最大剰余法で配分する。値が並んだときは物理的な順番で前にあるものを優先する。

        結果はfloatへ戻す。シーンには書き込まない。

        Args:
            ndigits (int | None): 小数点以下の桁数。0〜15。Noneなら丸めない。boolは指定できない。
            limit (int | None): 残す列の数の上限。呼び出し側で確かめた値を渡す。Noneなら列を減らさない。
            check (bool): Falseなら ``weightList`` とその要素のロック・入力の接続を確かめない。

        Returns:
            tuple[list[str], list[float]]: 物理的な順番のインフルエンスの名前と、頂点の順×インフルエンスの順で1列に並べた値。

        Raises:
            TypeError: ndigitsが整数・None以外の場合。
            ValueError: ndigitsが範囲外の場合、インフルエンスが無い場合、負の値・有限でない値がある場合、または合計が0の頂点がある場合。
            RuntimeError: ロックしたインフルエンス・レイヤーがある場合、またはcheck=Trueでウェイトがロック・入力接続されている場合。
        """
        ...
    def _has_layer_plugs(self) -> bool:
        """スキニングのレイヤーに関係するノードがつながっているかを判定する。

        Returns:
            bool: つながっているノードの名前か型名に、レイヤーを見分けるための文字列が含まれていればTrue。
                標準Skin ToolsのAPIが使える場合は、レイヤーを全削除した空のデータノードを除く。
        """
        ...
    def _raise_if_layers(self) -> None:
        """スキニングのレイヤーが見つかったら、安全のために処理を止める。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: _has_layer_plugs()がTrueの場合。
        """
        ...


class SkinClusters(Nodes[SkinCluster]):
    """複数のSkinClusterをまとめて持つクラス。重複を除き、入れた順に持つ。

    Examples:
        >>> skins = mlib.ls(type="skinCluster")
        >>> skins.pruneWeights(0.01)
        >>> skins.getInfluences()
    """
    def __iter__(self) -> Iterator[SkinCluster]: ...
    @overload
    def __getitem__(self, index: int) -> SkinCluster: ...
    @overload
    def __getitem__(self, index: slice) -> SkinClusters: ...
    item_class: Any
    def mfn(self) -> list[oma2.MFnSkinCluster]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.mfn` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def deforms(self, geometry: str | Node) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.deforms` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def copyWeightsTo(self, target: str | Node, *, surfaceAssociation: str = ..., influenceAssociation: str | Sequence[str] = ..., uvSpace: tuple[str, str] | None = ..., sampleSpace: int = ..., normalize: bool = ...) -> list[SkinCluster]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.copyWeightsTo` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mirrorWeights(self, plane: Literal["x", "y", "z", "X", "Y", "Z", "YZ", "ZY", "XZ", "ZX", "XY", "YX", "yz", "zy", "xz", "zx", "xy", "yx"] | int = ..., *, positiveToNegative: bool = ..., surfaceAssociation: Literal["closestPoint", "rayCast", "closestComponent"] = ..., influenceAssociation: Literal["closestJoint", "closestBone", "label", "name", "oneToOne"] | Sequence[Literal["closestJoint", "closestBone", "label", "name", "oneToOne"]] = ..., normalize: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.mirrorWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def pruneWeights(self, threshold: float, *, normalize: bool = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.pruneWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def limitInfluences(self, count: int, *, vertices: Component | Components | int | str | Iterable | None = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.limitInfluences` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def roundWeights(self, ndigits: int = ..., *, vertices: Component | Components | int | str | Iterable | None = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.roundWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getInfluences(self, *, locked: bool | None = ..., unused: bool | None = ...) -> list[Nodes]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getInfluences` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getInfluenceIndex(self, influence: str | Node) -> list[int]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getInfluenceIndex` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setDropoffRate(self, influence: str | Node, value: float) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setDropoffRate` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def smoothWeights(self, *, threshold: float = ..., iterations: int = ..., vertices: Component | Components | int | str | Iterable | None = ..., obeyMaxInfluences: bool | None = ..., geometryIndex: int | None = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.smoothWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def addInfluences(self, joints: Joint | str | Iterable[Joint | str], *, weight: float = ..., lockWeights: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.addInfluences` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def removeInfluences(self, influences: str | Node | Iterable | None = ..., *, unused: bool = ..., transferToParent: bool = ..., requireAncestor: bool = ..., repair: bool = ...) -> list[Nodes]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.removeInfluences` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getBindPose(self) -> list[DagPose | None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getBindPose` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def resetBindPose(self) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.resetBindPose` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def restoreBindPose(self, worldSpace: bool = ..., *, members: Node | str | Iterable[Node | str] | None = ..., unlock: bool = ..., suspend: bool = ..., ws: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.restoreBindPose` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def recacheBindMatrices(self) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.recacheBindMatrices` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def unbind(self, *, keepHistory: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.unbind` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def removeInvalidWeights(self, *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.removeInvalidWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def hasInfluence(self, influence: str | Node) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.hasInfluence` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getInfluenceVertices(self, influence: str | Node, *, threshold: float = ...) -> list[Vertices]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getInfluenceVertices` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setInfluencesLocked(self, influences: str | Node | Iterable, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setInfluencesLocked` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getWeights(self, influences: str | Node | Iterable | None = ..., *, components: Component | Components | int | str | Iterable | None = ..., component: Component | int | str | None = ..., nonzero: bool = ..., rows: bool = ..., geometryIndex: int | None = ...) -> list[om2.MDoubleArray | list[list[float]] | dict[Node, float]]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setWeights(self, influences: str | Node | Iterable | Mapping[str | Node, float], weights: Iterable[float] | Iterable[Iterable[float]] | None = ..., *, components: Component | Components | int | str | Iterable | None = ..., component: Component | int | str | None = ..., normalize: bool = ..., broadcast: bool = ..., rows: bool = ..., geometryIndex: int | None = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getBlendWeights(self, *, components: Component | Components | int | str | Iterable | None = ...) -> list[list[float]]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getBlendWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setBlendWeights(self, weights: Iterable[float], *, components: Component | Components | int | str | Iterable | None = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setBlendWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getWeightsData(self) -> list[dict]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getWeightsData` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setWeightsData(self, data: dict, *, nameMap: dict[str, str] | None = ..., replace: Iterable[tuple[str, str]] | None = ..., namespaceMap: dict[str, str] | None = ..., method: Literal["index", "position"] = ..., fast: bool = ..., check: bool = ...) -> list[ValidationReport]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setWeightsData` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def exportWeights(self, path: str | os.PathLike) -> list[pathlib.Path]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.exportWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def importWeights(self, path: str | os.PathLike, *, nameMap: dict[str, str] | None = ..., replace: Iterable[tuple[str, str]] | None = ..., namespaceMap: dict[str, str] | None = ..., method: Literal["index", "position"] = ..., fast: bool = ..., check: bool = ...) -> list[ValidationReport]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.importWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def invertShape(self, sculpted: str | Node, *, name: str | None = ...) -> list[Mesh]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.invertShape` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def redistributeWeights(self, vertices: Vertex | Vertices | Iterable[int | Vertex], *, curve: str = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.redistributeWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def transferWeights(self, sourceTargetPairs: Iterable[tuple[Node | str, Node | str]], *, vertices: Component | Components | int | str | Iterable | None = ..., add: bool = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.transferWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setMoveJointsMode(self, state: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setMoveJointsMode` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def normalizeWeights(self, ndigits: int | None = ..., *, force: bool = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.normalizeWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getMaxInfluences(self, *, maintain: bool = ...) -> list[int | bool]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getMaxInfluences` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setMaxInfluences(self, count: int, *, maintain: bool | None = ..., prune: bool = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setMaxInfluences` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getMode(self, *, kind: Literal["skinning", "normalize"] = ...) -> list[str]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.getMode` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setMode(self, value: Literal["classicLinear", "dualQuaternion", "weightBlended", "none", "interactive", "post"], *, kind: Literal["skinning", "normalize"] = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.skinCluster.SkinCluster.setMode` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDeformerTools(self) -> list[Nodes]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.getDeformerTools` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getGeometry(self, *, input: bool = ..., geometryIndex: int | None = ..., all: bool = ...) -> list[Node | Nodes | None]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.getGeometry` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getGeometryIndices(self, geometry: str | Node | om2.MObject | om2.MDagPath | None = ...) -> list[list[int] | int]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.getGeometryIndices` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getGeometryComponents(self, *, geometryIndex: int | None = ...) -> list[list[Components]]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.getGeometryComponents` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDeformerSet(self) -> list[ObjectSet | None]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.getDeformerSet` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDeformerWeights(self, *, geometryIndex: int | None = ...) -> list[list[float]]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.getDeformerWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setDeformerWeights(self, weights: Iterable[float], *, vertices: Component | Components | Iterable[int] | None = ..., geometryIndex: int | None = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.setDeformerWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def dumpDeformerWeights(self, path: str | os.PathLike, *, geometryIndex: int | None = ..., all: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.dumpDeformerWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def loadDeformerWeights(self, path: str | os.PathLike, *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.loadDeformerWeights` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def copyDeformerWeightsTo(self, target: GeometryFilter | str, *, sourceGeometryIndex: int | None = ..., targetGeometryIndex: int | None = ..., fast: bool = ..., check: bool = ...) -> list[GeometryFilter]:
        """各要素の :meth:`~mlib.nodes.geometryFilter.GeometryFilter.copyDeformerWeightsTo` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getShadingEngines(self) -> list[Nodes[ShadingEngine]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getShadingEngines` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def sameNode(self, other: object) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.sameNode` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isValid(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isValid` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isAlive(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isAlive` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def mnode(self) -> list[om2.MObject]:
        """各要素の :meth:`~mlib.nodes.node.Node.mnode` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getDgTimer(self, metric: int | None = ..., *, kind: Literal["metric", "callbacks", "state"] = ..., timerType: int = ...) -> list[float | list[tuple[str, float]] | int]:
        """各要素の :meth:`~mlib.nodes.node.Node.getDgTimer` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setNodeDgTimingEnabled(self, state: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setNodeDgTimingEnabled` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def resetDgTimer(self) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.resetDgTimer` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getType(self, *, inherited: bool = ...) -> list[str | list[str]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getType` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def hasFn(self, fnType: int) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.hasFn` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getClassification(self) -> list[list[str]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getClassification` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isClassified(self, classification: str) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isClassified` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isType(self, nodeType: str) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isType` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isLocked(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isLocked` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setLocked(self, state: bool = ..., *, fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setLocked` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isFromReferencedFile(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isFromReferencedFile` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def swapConnections(self, other: Node | str) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.swapConnections` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getContainer(self) -> list[Container | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getContainer` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getReference(self) -> list[Reference | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getReference` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def hasUniqueName(self) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.hasUniqueName` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getSets(self, *, type: str | None = ...) -> list[Nodes[ObjectSet]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getSets` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def isAncestorOf(self, other: Node | str | Plug | Component | Components | om2.MObject | om2.MDagPath | om2.MPlug, *, direct: bool = ...) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.isAncestorOf` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getNamespace(self) -> list[Namespace]:
        """各要素の :meth:`~mlib.nodes.node.Node.getNamespace` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setNamespace(self, namespace: str | Namespace, *, fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setNamespace` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def delete(self, *, skipConnected: bool = ..., removeInfluence: bool = ..., transferToParent: bool = ..., repair: bool = ..., fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.delete` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def rename(self, name: str, *, ignoreShape: bool = ..., fast: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.rename` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def duplicate(self, name: str | None = ..., *, suffix: str | None = ..., **kwargs: object) -> list[Node]:
        """各要素の :meth:`~mlib.nodes.node.Node.duplicate` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getConnections(self, *, source: bool = ..., s: bool = ..., destination: bool = ..., d: bool = ..., type: str | None = ..., t: str | None = ..., exactType: bool = ..., et: bool = ..., skipConversionNodes: bool = ..., scn: bool = ..., asPair: bool = ..., asNode: bool = ..., index: int | None = ...) -> list[Plugs | Nodes | list | Plug | Node | tuple | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getConnections` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setKey(self, attributes: str | Iterable[str] | None = ..., *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ..., uiUnits: bool = ..., **kwargs) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setKey` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def removeKey(self, attributes: str | Iterable[str] | None = ..., *, time: float | Sequence[float] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.removeKey` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def moveKey(self, attributes: str | Iterable[str] | None = ..., *, time: float | Sequence[float] | None = ..., timeOffset: float = ..., valueOffset: float = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.moveKey` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setKeyTangent(self, attributes: str | Iterable[str] | None = ..., *, inTangentType: str | None = ..., outTangentType: str | None = ..., time: float | Sequence[float] | None = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setKeyTangent` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getHistory(self, *, type: str | None = ..., future: bool = ...) -> list[Nodes]:
        """各要素の :meth:`~mlib.nodes.node.Node.getHistory` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def findCycles(self) -> list[list[list[Plug]]]:
        """各要素の :meth:`~mlib.nodes.node.Node.findCycles` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def setAttrFlags(self, attributes: str | Plug | Iterable[str | Plug], *, locked: bool | None = ..., keyable: bool | None = ..., channelBox: bool | None = ..., children: bool = ..., fast: bool = ..., check: bool = ...) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.setAttrFlags` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getPlugs(self, *, userDefined: bool = ..., children: bool = ..., writable: bool = ..., animatable: bool = ..., **listAttrFlags) -> list[Plugs]:
        """各要素の :meth:`~mlib.nodes.node.Node.getPlugs` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getAttrNames(self, **listAttrFlags) -> list[list[str]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getAttrNames` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getAliases(self) -> list[list[tuple[str, Plug]]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getAliases` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def addAttr(self, longName: str = ..., *, type: str | None = ..., subType: str | None = ..., channelBox: bool = ..., cb: bool = ..., childNames: Sequence[str] | None = ..., childShortNames: Sequence[str] | None = ..., childSuffixes: Sequence[str] | None = ..., proxy: Plug | str | None = ..., pxy: Plug | str | None = ..., getPlug: bool = ..., skipExisting: bool = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ..., attributeType: str = ..., at: str = ..., binaryTag: str = ..., bt: str = ..., cachedInternally: bool = ..., ci: bool = ..., category: str | Sequence[str] = ..., ct: str | Sequence[str] = ..., dataType: str | Sequence[str] = ..., dt: str | Sequence[str] = ..., defaultValue: object = ..., dv: object = ..., disconnectBehaviour: int = ..., dcb: int = ..., edit: bool = ..., e: bool = ..., enforcingUniqueName: bool = ..., eun: bool = ..., enumName: str = ..., en: str = ..., exists: bool = ..., ex: bool = ..., fromPlugin: bool = ..., fp: bool = ..., hasMaxValue: bool = ..., hxv: bool = ..., hasMinValue: bool = ..., hnv: bool = ..., hasSoftMaxValue: bool = ..., hsx: bool = ..., hasSoftMinValue: bool = ..., hsn: bool = ..., hidden: bool = ..., h: bool = ..., indexMatters: bool = ..., im: bool = ..., internalSet: bool = ..., keyable: bool = ..., k: bool = ..., maxValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., max: float | om2.MAngle | om2.MDistance | om2.MTime = ..., minValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., min: float | om2.MAngle | om2.MDistance | om2.MTime = ..., multi: bool = ..., m: bool = ..., niceName: str = ..., nn: str = ..., numberOfChildren: int = ..., nc: int = ..., parent: str = ..., p: str = ..., query: bool = ..., q: bool = ..., readable: bool = ..., r: bool = ..., shortName: str = ..., sn: str = ..., softMaxValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., smx: float | om2.MAngle | om2.MDistance | om2.MTime = ..., softMinValue: float | om2.MAngle | om2.MDistance | om2.MTime = ..., smn: float | om2.MAngle | om2.MDistance | om2.MTime = ..., storable: bool = ..., s: bool = ..., usedAsColor: bool = ..., uac: bool = ..., usedAsFilename: bool = ..., uaf: bool = ..., usedAsProxy: bool = ..., uap: bool = ..., worldSpace: bool = ..., ws: bool = ..., writable: bool = ..., w: bool = ..., fast: bool = ..., ln: str = ..., **kwargs) -> list[Plug | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.addAttr` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def moveAttrOrder(self, name: str, offset: int) -> list[None]:
        """各要素の :meth:`~mlib.nodes.node.Node.moveAttrOrder` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getPlug(self, name: str) -> list[Plug]:
        """各要素の :meth:`~mlib.nodes.node.Node.getPlug` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def hasAttr(self, name: str) -> list[bool]:
        """各要素の :meth:`~mlib.nodes.node.Node.hasAttr` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getExternalContent(self) -> list[list[dict[str, str | list[str]]]]:
        """各要素の :meth:`~mlib.nodes.node.Node.getExternalContent` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getUuid(self) -> list[str | None]:
        """各要素の :meth:`~mlib.nodes.node.Node.getUuid` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def getName(self, *, full: bool = ..., short: bool = ..., removeNamespace: bool = ...) -> list[str]:
        """各要素の :meth:`~mlib.nodes.node.Node.getName` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
    def asString(self) -> list[str]:
        """各要素の :meth:`~mlib.core.object.Object.asString` を同じ引数で保持順に呼び、戻り値を保持順のリストで返す。"""
        ...
