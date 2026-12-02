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

#: mlibでmoveJointsModeをTrueにしたskinClusterのUUID。Mayaの ``skinCluster -query -moveJointsMode`` は
#: 値を返さない(Noneになる)ため、:meth:`SkinCluster.setMoveJointsMode` と ``preservedSkinShape`` で覚える。
_move_joints_skins = set()


def _set_move_joints_mode(name, state):
    """moveJointsModeを切り替え、mlibが覚えている状態も更新する。

    Args:
        name (str): skinClusterの名前。
        state (bool): Trueならモードを開始、Falseなら終了する。

    Returns:
        None: 値を返さない。
    """
    cmds.skinCluster(name, edit=True, moveJointsMode=state)
    for uuid in cmds.ls(name, uuid=True) or []:
        if state:
            _move_joints_skins.add(uuid)
        else:
            _move_joints_skins.discard(uuid)


def _get_move_joints_mode(name):
    """moveJointsModeが有効かを返す。

    Mayaの照会が値を返せばそれを使い、Noneなら(mayapyなど)mlibで切り替えた記録から決める。
    cmdsで直接切り替えた状態は、照会が値を返さない環境では分からないため、Falseとみなす。

    Args:
        name (str): skinClusterの名前。

    Returns:
        bool: 有効ならTrue。
    """
    queried = cmds.skinCluster(name, query=True, moveJointsMode=True)
    if queried is not None:
        return bool(queried)
    return any(uuid in _move_joints_skins for uuid in cmds.ls(name, uuid=True) or [])


def _finite_number(value):
    """有限の数値かを判定する。boolは数値として扱わない。

    Args:
        value (object): 判定する値。

    Returns:
        bool: int・floatの有限の値ならTrue。
    """
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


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

    _LAYER_TOKENS = ("ngskin", "ngst", "ngskintools", "skinlayer", "skinninglayer", "layerdata")
    _SURFACE_ASSOCIATIONS = ("closestPoint", "rayCast", "closestComponent")
    _INFLUENCE_ASSOCIATIONS = ("closestJoint", "closestBone", "label", "name", "oneToOne")
    _SKINNING_METHODS = ("classicLinear", "dualQuaternion", "weightBlended")  #: skinningMethodの値の順の名前。
    _NORMALIZE_MODES = ("none", "interactive", "post")  #: normalizeWeightsの値の順の名前。
    _WEIGHTS_FORMAT = "mlib.skinWeights"  #: exportWeightsのファイルの形式名。
    _WEIGHTS_VERSION = 1  #: exportWeightsのファイルの形式の版。
    _mesh_name = None  #: 最初に使ったときの先頭geometryの名前。形状を使うまで取得しない。
    _mesh_dag = None  #: 最初に使ったときの先頭geometryのMDagPath。

    def __init__(self, node):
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
        super().__init__(node)
        # 内部の照会で使い回す。公開の取得口は毎回新しく作るmfn()。
        self._skin_fn = oma2.MFnSkinCluster(self.mnode())

    @property
    def _geometry_path(self):
        """先頭のジオメトリのMDagPath。最初に使ったときに取得して覚える。

        Returns:
            om2.MDagPath: shapeまでたどったDAGパス。

        Raises:
            IndexError: ジオメトリが無い場合。
        """
        if self._mesh_dag is None:
            name = self._first_geometry_name()
            self._mesh_dag = self._geometry_dag_path(name)
            self._mesh_name = name
        return self._mesh_dag

    @property
    def _geometry_name(self):
        """先頭のジオメトリの名前(フルパス)。最初に使ったときに取得して覚える。

        Returns:
            str: ジオメトリの名前。

        Raises:
            IndexError: ジオメトリが無い場合。
        """
        if self._mesh_name is None:
            _ = self._geometry_path  # 名前とパスを一緒に取得して覚える。
        return self._mesh_name

    def mfn(self):
        """このskinClusterのMFnSkinClusterを取得する。

        呼び出すたびに新しく作る。``oma2.MFnSkinCluster`` は ``om2.MFnDependencyNode`` の派生クラス。
        :meth:`Node.mfn` の決まりどおり、内部で使い回しているfunction setとは別のものを返す。

        Returns:
            oma2.MFnSkinCluster: このskinClusterのfunction set。

        Raises:
            RuntimeError: ノードが破棄されている場合(削除した後、Undoの記録からも消えた場合)。
        """
        # 破棄済みノードへfunction setを作るとMayaが異常終了するため、先に確かめる。
        self._alive_fn()
        return oma2.MFnSkinCluster(self.mnode())

    def deforms(self, geometry):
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
        return self.getUuid() in self._geometry_skin_uuids(Node(geometry))

    @undoChunk("mlibSkinClusterCopyWeightsTo")
    def copyWeightsTo(
        self, target, *, surfaceAssociation="closestPoint", influenceAssociation=("name", "closestJoint"), uvSpace=None, sampleSpace=0, normalize=True
    ):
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
        surface_association = self._require_choice(surfaceAssociation, "surfaceAssociation", self._SURFACE_ASSOCIATIONS)
        if isinstance(influenceAssociation, str):
            influenceAssociation = (influenceAssociation,)
        try:
            influence_association = list(influenceAssociation)
        except TypeError:
            raise TypeError("influenceAssociationはstrかstrの並びで指定してください") from None
        for method in influence_association:
            self._require_choice(method, "influenceAssociation", self._INFLUENCE_ASSOCIATIONS)
        if not influence_association or len(set(influence_association)) != len(influence_association):
            raise ValueError("influenceAssociationは重複しない対応方式を1個以上指定してください")
        if isinstance(sampleSpace, bool) or not isinstance(sampleSpace, int):
            raise TypeError("sampleSpaceはintで指定してください")
        if sampleSpace not in (0, 1):
            raise ValueError("sampleSpaceは0か1で指定してください")
        _require_bool(normalize, "normalize")
        uv_sets = None
        if uvSpace is not None:
            if not isinstance(uvSpace, (list, tuple)):
                raise TypeError("uvSpaceはコピー元と先のUVセット名の組で指定してください")
            if len(uvSpace) != 2:
                raise ValueError("uvSpaceは2つのUVセット名で指定してください")
            uv_sets = tuple(uvSpace)
            for uv_set in uv_sets:
                if not isinstance(uv_set, str):
                    raise TypeError("UVセット名はstrで指定してください")
                if not uv_set:
                    raise ValueError("UVセット名は空でない文字列で指定してください")
            self._require_copy_uv_set(self._geometry_path, uv_sets[0])
        destination = self._get_or_bind_copy_destination(target, uv_set=None if uv_sets is None else uv_sets[1])
        destination._raise_if_layers()
        if destination.getUuid() == self.getUuid():
            raise ValueError("コピー元とコピー先は別のskinClusterで指定してください")
        if 20230000 <= om2.MGlobal.apiVersion() < 20240000:
            weight_list = destination.getPlug("weightList").mplug()
            # 2023のcopySkinWeightsはロックを無視して書くが、Undoでは値を戻せない。
            # 本体のロックはlistAttr(multi=True)に出ないため、別に調べる。
            if weight_list.isLocked or cmds.listAttr(weight_list.name(), locked=True, multi=True):
                raise RuntimeError(f"Maya 2023ではweightList内のロックを解除してから転送してください(Undoで戻せません): {destination._full_name()}")
        options = {} if uv_sets is None else {"uvSpace": uv_sets}
        cmds.copySkinWeights(
            sourceSkin=self._full_name(),
            destinationSkin=destination._full_name(),
            noMirror=True,
            surfaceAssociation=surface_association,
            influenceAssociation=influence_association,
            sampleSpace=sampleSpace,
            normalize=normalize,
            **options,
        )
        return destination

    @undoChunk("mlibSkinClusterMirrorWeights")
    def mirrorWeights(self, plane="YZ", *, positiveToNegative=True, surfaceAssociation="closestPoint", influenceAssociation=("closestJoint",), normalize=True):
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
        self._raise_if_layers()
        plane = _MIRROR_PLANES[_mirror_axis(plane)]
        _require_bool(positiveToNegative, "positiveToNegative")
        surfaceAssociation = self._require_choice(surfaceAssociation, "surfaceAssociation", self._SURFACE_ASSOCIATIONS)
        if isinstance(influenceAssociation, str):
            influenceAssociation = (influenceAssociation,)
        try:
            influence_association = list(influenceAssociation)
        except TypeError:
            raise TypeError("influenceAssociationはstrかstrの並びで指定してください") from None
        if not 1 <= len(influence_association) <= 3 or len(set(influence_association)) != len(influence_association):
            raise ValueError("influenceAssociationには、別々の対応付けの方法を1〜3個指定してください")
        for method in influence_association:
            self._require_choice(method, "influenceAssociation", self._INFLUENCE_ASSOCIATIONS)
        _require_bool(normalize, "normalize")
        self._require_valid("ウェイトのミラー")
        self._require_skin_unlocked("weightList")
        name = self._full_name()
        cmds.copySkinWeights(
            sourceSkin=name,
            destinationSkin=name,
            mirrorMode=plane,
            mirrorInverse=not positiveToNegative,
            surfaceAssociation=surfaceAssociation,
            influenceAssociation=influence_association,
            normalize=normalize,
        )

    def pruneWeights(self, threshold, *, normalize=True, fast=False, check=False):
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
        self._raise_if_layers()
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterPruneWeights", fast):
            threshold = float(_require_number(threshold, "threshold"))
            if not math.isfinite(threshold) or threshold < 0.0:
                raise ValueError(f"thresholdは0以上の有限な数値で指定してください: {threshold}")
            _require_bool(normalize, "normalize")
            paths = self._skin_fn.influenceObjects()
            locked = {i for i, path in enumerate(paths) if self._influence_locked(path)}
            free = [i for i in range(len(paths)) if i not in locked]
            vertex_indices = self._weight_point_indices()
            rows = self._read_rows(vertex_indices, range(len(paths)))
            edited_vertices, edited_rows, changed = [], [], set()
            for vertex, row in zip(vertex_indices, rows):
                pruned = [i for i in free if 0.0 < row[i] < threshold]
                if pruned and all(row[i] == 0.0 or i in pruned for i in free):
                    # skinPercentと同じく、全てを刈り込む頂点は刈り込みも正規化もしない。
                    continue
                new = list(row)
                for i in pruned:
                    new[i] = 0.0
                if normalize and any(new[i] > 0.0 for i in free):
                    # skinPercentと同じく、刈り込みの無い頂点も正規化する。ロック以外が全て0の頂点は変更しない。
                    self._normalize_row(new, vertex, (), free, locked)
                # 既に正規化済みの頂点を丸め誤差だけで書き直さない。
                columns = [i for i in range(len(paths)) if abs(new[i] - row[i]) > 1e-12]
                if columns:
                    changed.update(columns)
                    edited_vertices.append(vertex)
                    edited_rows.append(new)
            if edited_vertices:
                columns = sorted(changed)
                values = [row[i] for row in edited_rows for i in columns]
                logical = [self._skin_fn.indexForInfluenceObject(paths[i]) for i in columns]
                if fast:
                    self._set_weight_values_fast(values, len(columns), edited_vertices, logical, check)
                else:
                    self._set_weight_values_cmds(values, len(columns), edited_vertices, logical, check)

    def limitInfluences(self, count, *, vertices=None, fast=False, check=False):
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
        self._raise_if_layers()
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterLimitInfluences", fast):
            if isinstance(count, bool) or not isinstance(count, int):
                raise TypeError(f"countは整数で指定してください: {type(count).__name__}")
            if count < 1:
                raise ValueError(f"countは1以上で指定してください: {count}")

            def limit(row, vertex, free, locked):
                """countを超える頂点だけ、小さい値から0にして正規化した行を返す。"""
                if sum(1 for value in row if value != 0.0) <= count:
                    return None
                order = sorted(range(len(row)), key=lambda i: (i not in locked, -row[i], i))
                kept = set(order[:count]) | locked
                new = [value if i in kept else 0.0 for i, value in enumerate(row)]
                if not any(new[i] > 0.0 for i in free):
                    return None
                self._normalize_row(new, vertex, (), free, locked)
                return new

            self._rewrite_rows(vertices, limit, fast, check)

    def roundWeights(self, ndigits=3, *, vertices=None, fast=False, check=False):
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
        self._raise_if_layers()
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterRoundWeights", fast):
            if isinstance(ndigits, bool) or not isinstance(ndigits, int):
                raise TypeError(f"ndigitsは整数で指定してください: {type(ndigits).__name__}")
            if ndigits < 1:
                raise ValueError(f"ndigitsは1以上で指定してください: {ndigits}")

            def round_row(row, vertex, free, locked):  # noqa: ARG001 引数は_rewrite_rowsが決める
                """ロックしていない値を丸め、合計のずれを最も大きい値で吸収した行を返す。"""
                if not free:
                    return None
                if not all(math.isfinite(value) for value in row):
                    raise ValueError(f"頂点{vertex}のウェイトに有限でない値があるため、丸められません")
                new = [round(value, ndigits) if i in free else value for i, value in enumerate(row)]
                largest = max(free, key=lambda i: new[i])
                new[largest] = round(max(0.0, new[largest] + 1.0 - sum(new)), ndigits + 3)
                return new

            self._rewrite_rows(vertices, round_row, fast, check)

    def getInfluences(self, *, locked=None, unused=None):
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
        if locked is None and unused is None:
            # influenceObjects()が返したばかりの有効なパスなので、入力の再解決を省いてラッパーにする。
            return Nodes._wrap([Node._wrap_dag_path(path) for path in self._skin_fn.influenceObjects()])
        if locked is not None:
            _require_bool(locked, "locked")
        if unused is not None:
            _require_bool(unused, "unused")
            self._require_valid("値の取得")
        result = []
        for path in self._skin_fn.influenceObjects():
            if unused is not None and (not self._skin_fn.getPointsAffectedByInfluence(path)[0].length()) is not unused:
                continue
            node = Node._wrap_dag_path(path)
            if locked is not None and bool(node.hasAttr("lockInfluenceWeights") and node.getPlug("lockInfluenceWeights").get()) is not locked:
                continue
            result.append(node)
        return Nodes._wrap(result)

    def getInfluenceIndex(self, influence):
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
        self._require_valid("インフルエンス番号の取得")
        indices = self._require_influences(influence)
        if len(indices) != 1:
            raise ValueError("influenceを1つ指定してください")
        return self._skin_fn.indexForInfluenceObject(self._skin_fn.influenceObjects()[indices[0]])

    def setDropoffRate(self, influence, value):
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
        value = _finite(value, "value")
        if not 0.1 <= value <= 10.0:
            raise ValueError("valueは0.1以上10以下で指定してください")
        node = Node._resolve_input(influence)
        index = self.getInfluenceIndex(node)
        geometry = self.getGeometry(all=True)
        if len(geometry) != 1 or not geometry[0].isType("mesh"):
            raise NotImplementedError("減衰率の再計算は単一Meshのスキンに限ります")
        self._editable_weight_list()
        require_writable(self.getPlug("dropoff")[index].mplug())
        cmds.skinCluster(self._full_name(), edit=True, influence=node._full_name(), dropoffRate=value)

    def smoothWeights(self, *, threshold=0.5, iterations=2, vertices=None, obeyMaxInfluences=None, geometryIndex=None):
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
        self._raise_if_layers()
        _require_number(threshold, "threshold")
        if not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
            raise ValueError("thresholdは0以上1以下の有限な数値で指定してください")
        if isinstance(iterations, bool) or not isinstance(iterations, int):
            raise TypeError("iterationsはintで指定してください")
        if iterations < 1:
            raise ValueError("iterationsは1以上で指定してください")
        if obeyMaxInfluences is not None:
            _require_bool(obeyMaxInfluences, "obeyMaxInfluences")
        if geometryIndex is not None:
            self._geometry_view(geometryIndex).smoothWeights(threshold=threshold, iterations=iterations, vertices=vertices, obeyMaxInfluences=obeyMaxInfluences)
            return
        self._require_valid("ウェイトのスムーズ")
        if not self._geometry_path.hasFn(om2.MFn.kMesh):
            raise NotImplementedError("smoothWeightsはMeshだけに対応しています")
        vertex_indices = self._requested_point_indices(vertices)
        if vertex_indices is not None and not vertex_indices:
            return
        self._require_skin_unlocked("weightList")
        flags = {"smoothWeights": threshold, "smoothWeightsMaxIterations": iterations}
        if obeyMaxInfluences is not None:
            flags["obeyMaxInfluences"] = obeyMaxInfluences
        # 循環参照の回避: componentsはnodesを参照するため、使う時点で読み込む。
        from ..components.vertex import Vertices

        with undoChunk("mlibSkinClusterSmoothWeights"), preservedSelection():
            if vertex_indices is None:
                # 何も選んでいないときは、Mayaがメッシュ全体をならす。
                cmds.select(clear=True)
            else:
                cmds.select(Vertices(Node._wrap_dag_path(self._geometry_path), vertex_indices).getNames(full=True, compact=True), replace=True)
            cmds.skinCluster(self._full_name(), edit=True, **flags)

    @undoChunk("mlibSkinClusterAddInfluences")
    def addInfluences(self, joints, *, weight=0.0, lockWeights=False):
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
        _require_number(weight, "weight")
        if not (math.isfinite(weight) and 0.0 <= weight <= 1.0):
            raise ValueError(f"weightは0以上1以下の有限な値で指定してください: {weight}")
        _require_bool(lockWeights, "lockWeights")
        self._require_valid("インフルエンスの追加")
        if weight:
            self._raise_if_layers()
        existing = {om2.MFnDependencyNode(path.node()).uuid().asString() for path in self._skin_fn.influenceObjects()}
        names = []
        for name in Object._input_names(joints):
            node = Node(name)
            if not node.isType("joint"):
                raise ValueError(f"ジョイントを指定してください: {name}")
            if node.getUuid() not in existing:
                existing.add(node.getUuid())
                names.append(node._full_name())
        if not names:
            return
        skin = self._full_name()
        cmds.skinCluster(skin, edit=True, addInfluence=names, weight=0.0, lockWeights=lockWeights and not weight)
        if not weight:
            return
        points = [self._all_points_name(shape) for shape in self.getGeometry(all=True)]
        for name in names:
            cmds.skinPercent(skin, *points, transformValue=[(name, float(weight))])
        if lockWeights:
            for name in names:
                cmds.setAttr(f"{name}.lockInfluenceWeights", True)

    def removeInfluences(self, influences=None, *, unused=False, transferToParent=_UNSET, requireAncestor=_UNSET, repair=False):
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
        _require_bool(unused, "unused")
        if unused:
            self._raise_if_layers()
            if influences is not None or transferToParent is not _UNSET or requireAncestor is not _UNSET:
                raise TypeError("unused=Trueは、influences・transferToParent・requireAncestorと同時に指定できません")
            return self._remove_unused_influences(repair)
        if influences is None:
            raise TypeError("influencesか、unused=Trueを指定してください")
        transferToParent = True if transferToParent is _UNSET else transferToParent
        requireAncestor = True if requireAncestor is _UNSET else requireAncestor
        with undoChunk("mlibSkinClusterRemoveInfluences"):
            _require_bool(transferToParent, "transferToParent")
            _require_bool(requireAncestor, "requireAncestor")
            _require_bool(repair, "repair")
            paths = self._skin_fn.influenceObjects()
            targets = [Node._wrap_dag_path(paths[index]) for index in self._require_influences(influences)]
            if len(targets) >= len(paths):
                raise ValueError("すべてのインフルエンスを削除することはできません")
            removing = {node.getUuid() for node in targets}
            if transferToParent and requireAncestor:
                for node in targets:
                    ancestor = node.getParent() if isinstance(node, Joint) else None
                    while isinstance(ancestor, Joint) and (ancestor.getUuid() in removing or not self.hasInfluence(ancestor._full_name())):
                        ancestor = ancestor.getParent()
                    if not isinstance(ancestor, Joint):
                        raise ValueError(f"ウェイトを受け取る祖先のインフルエンスが残っていません: {node._full_name()}")
            with _unlocked_influences([self]):
                plans, snapshot = self._influence_removal_plans(targets, transferToParent, repair=repair)
                self._apply_influence_removals(plans, snapshot, repair=repair)
            return Nodes._wrap(targets)

    def getBindPose(self):
        """bindPoseアトリビュートに接続している、保存したポーズを取得する。

        Returns:
            DagPose | None: 接続しているポーズ。接続が無ければNone。

        Raises:
            RuntimeError: skinClusterが無効な場合、または接続先がdagPoseでない場合。
        """
        # nodesの初期化順に依存しないよう、使う時点で読み込む。
        from .dagPose import DagPose

        return DagPose.fromSkinCluster(self)

    def resetBindPose(self):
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
        with undoChunk("mlibSkinClusterResetBindPose"):
            pose = self.getBindPose()
            if pose is None:
                raise RuntimeError(f"{self._full_name()}にバインドポーズが接続されていません")
            pose.reset(self.getInfluences())

    def restoreBindPose(self, worldSpace=_UNSET, *, members=None, unlock=False, suspend=False, ws=_UNSET):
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
        worldSpace = _pick_alias(worldSpace, ws, "worldSpace", "ws", default=True)
        ws = _world_space(worldSpace)
        pose = self.getBindPose()
        if pose is None:
            raise RuntimeError(f"{self._full_name()}にバインドポーズが接続されていません")
        # DagPose.restoreが1回のUndoにまとめるので、ここではチャンクを開かない。
        pose.restore(worldSpace=ws, members=members, unlock=unlock, suspend=suspend)

    def recacheBindMatrices(self):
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
        self._require_valid("バインドマトリクスの再キャッシュ")
        with undoChunk("mlibSkinClusterRecacheBindMatrices"):
            cmds.skinCluster(self._full_name(), edit=True, recacheBindMatrices=True)

    def unbind(self, *, keepHistory=False):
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
        _require_bool(keepHistory, "keepHistory")
        self._require_valid("バインドの解除")
        self._require_skin_unlocked(*(("nodeState",) if keepHistory else ()))
        flag = "unbindKeepHistory" if keepHistory else "unbind"
        with undoChunk("mlibSkinClusterUnbind"):
            cmds.skinCluster(self._full_name(), edit=True, **{flag: True})

    def removeInvalidWeights(self, *, fast=False, check=False):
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
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterRemoveInvalidWeights", fast):
            self._remove_weight_elements(self._weight_cleanup_plan(check=check)[0], fast=fast)

    def hasInfluence(self, influence):
        """指定したノードがインフルエンスに含まれるかを判定する。

        Args:
            influence (str | Node): 判定するノード(jointなど)の名前、またはNode。

        Returns:
            bool: インフルエンスに含まれていれば ``True``。存在しない名前・削除済みのノードは ``False``。

        Raises:
            TypeError: influenceがノードとして扱えない型(数値・Noneなど)の場合。
        """
        uuid = self._uuid_or_none(influence)
        if not uuid:
            return False
        return any(self._path_uuid(path) == uuid for path in self._skin_fn.influenceObjects())

    def getInfluenceVertices(self, influence, *, threshold=0.0):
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
        # componentsはnodesを読み込むため、循環importを避けて使う時点で読み込む。
        from ..components.vertex import Vertices

        self._require_valid("値の取得")
        if not self._geometry_path.hasFn(om2.MFn.kMesh):
            raise NotImplementedError("getInfluenceVerticesはMeshだけに対応しています")
        threshold = float(_require_number(threshold, "threshold"))
        if not math.isfinite(threshold) or threshold < 0.0:
            raise ValueError(f"thresholdは0以上の有限な数値で指定してください: {threshold}")
        physical = self._require_influences(influence)
        if len(physical) != 1:
            raise ValueError(f"インフルエンスを1つ指定してください: {len(physical)}個")
        path = self._skin_fn.influenceObjects()[physical[0]]
        selection, weights = self._skin_fn.getPointsAffectedByInfluence(path)
        mesh = self._geometry_node()
        indices = set()
        position = 0
        for item in range(selection.length()):
            dag_path, component = selection.getComponent(item)
            elements = om2.MFnSingleIndexedComponent(component).getElements() if not component.isNull() else []
            for element in elements:
                # 重みの配列は全形状の要素を選択リストの順に並べたものなので、先頭Mesh以外も位置を進める。
                if dag_path.node() == mesh and weights[position] > threshold:
                    indices.add(element)
                position += 1
        return Vertices(Node._wrap_dag_path(self._geometry_path), sorted(indices))

    def setInfluencesLocked(self, influences, state=True, *, fast=False, check=False):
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
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterSetInfluencesLocked", fast):
            _require_bool(state, "state")
            paths = self._skin_fn.influenceObjects()
            plugs = [Node._wrap_dag_path(paths[index]).getPlug("lockInfluenceWeights") for index in self._require_influences(influences)]
            if check:
                # 一部のインフルエンスだけ書き換わるのを避けるため、すべて書き込めるか先に確かめる。
                for plug in plugs:
                    plug._require_writable()
            for plug in plugs:
                plug.set(state, fast=fast)

    @contextmanager
    def unlockedInfluences(self, influences=None):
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
        if influences is None:
            targets = self.getInfluences()
        else:
            paths = self._skin_fn.influenceObjects()
            targets = [Node._wrap_dag_path(paths[index]) for index in self._require_influences(influences)]
        locked = [node for node in targets if node.hasAttr("lockInfluenceWeights") and node.getPlug("lockInfluenceWeights").get()]
        with undoChunk("mlibSkinClusterUnlockedInfluences"):
            for node in locked:
                node.getPlug("lockInfluenceWeights").set(False)
            try:
                yield self
            finally:
                for node in locked:
                    if node.isValid() and node.hasAttr("lockInfluenceWeights"):
                        node.getPlug("lockInfluenceWeights").set(True)

    def getWeights(self, influences=None, *, components=None, component=None, nonzero=False, rows=False, geometryIndex=None):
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
        if component is not None:
            if influences is not None or components is not None or rows is not False:
                raise TypeError("componentは、influences・components・rowsと同時に指定できません")
            if geometryIndex is not None:
                return self._geometry_view(geometryIndex).getWeights(component=component, nonzero=nonzero)
            _require_bool(nonzero, "nonzero")
            index = self._single_point_index(component)
            paths = self._skin_fn.influenceObjects()
            row = self._read_rows([index], range(len(paths)))[0]
            return {Node._wrap_dag_path(path): value for path, value in zip(paths, row) if not nonzero or value != 0.0}
        if nonzero is not False:
            raise TypeError("nonzeroは、componentを指定したときだけ使えます")
        if influences is None:
            raise TypeError("influencesを指定してください(頂点1つの辞書の形は、component=を指定します)")
        if geometryIndex is not None:
            return self._geometry_view(geometryIndex).getWeights(influences, components=components, rows=rows)
        _require_bool(rows, "rows")
        physical_indices = self._require_influences(influences)
        vertex_indices = self._requested_point_indices(components)
        if vertex_indices is None:
            all_components, _ = self._all_points_component_and_count()
            flat = self._skin_fn.getWeights(self._geometry_path, all_components, om2.MIntArray(physical_indices))
            if not rows:
                return flat
            width = len(physical_indices)
            return [list(flat[start : start + width]) for start in range(0, len(flat), width)]
        values = self._read_rows(vertex_indices, physical_indices)
        if rows:
            return [list(row) for row in values]
        return om2.MDoubleArray([value for row in values for value in row])

    def setWeights(
        self,
        influences,
        weights=None,
        *,
        components=None,
        component=None,
        normalize=_UNSET,
        broadcast=False,
        rows=False,
        geometryIndex=None,
        fast=False,
        check=False,
    ):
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
        self._raise_if_layers()
        _require_bool(check, "check")
        if component is not None:
            if weights is not None or components is not None or broadcast is not False or rows is not False:
                raise TypeError("componentは、weights・components・broadcast・rowsと同時に指定できません")
            if normalize is _UNSET:
                raise TypeError("componentを指定する形では、normalizeをTrueかFalseで指定してください")
            if geometryIndex is not None:
                self._geometry_view(geometryIndex).setWeights(influences, component=component, normalize=normalize, fast=fast, check=check)
                return
            with _edit_context("mlibSkinClusterSetVertexWeights", fast):
                if not isinstance(influences, Mapping):
                    raise TypeError(f"componentを指定する形では、インフルエンスからウェイトへのマッピングを渡してください: {type(influences).__name__}")
                if not influences:
                    raise ValueError("インフルエンスを1つ以上指定してください")
                index = self._single_point_index(component)
                self.setWeights(list(influences.keys()), list(influences.values()), components=[index], normalize=normalize, fast=fast, check=check)
            return
        if isinstance(influences, Mapping):
            raise TypeError("インフルエンスからウェイトへのマッピングは、component=で頂点を1つ指定して渡してください")
        if weights is None:
            raise TypeError("weightsを指定してください")
        if normalize is _UNSET:
            normalize = False
        if geometryIndex is not None:
            self._geometry_view(geometryIndex).setWeights(
                influences, weights, components=components, normalize=normalize, broadcast=broadcast, rows=rows, fast=fast, check=check
            )
            return
        with _edit_context("mlibSkinClusterSetWeights", fast):
            _require_bool(normalize, "normalize")
            _require_bool(broadcast, "broadcast")
            _require_bool(rows, "rows")
            if rows:
                if broadcast:
                    raise ValueError("rowsとbroadcastは同時に指定できません")
                weights = self._flatten_weight_rows(influences, weights)
            values, width, vertex_indices, physical_indices = self._prepare_weight_values(influences, weights, components, broadcast)
            if normalize:
                values, physical_indices = self._normalized_write(values, width, vertex_indices, physical_indices)
                width = len(physical_indices)
            influence_paths = self._skin_fn.influenceObjects()
            # 削除済みinfluenceによるマルチアトリビュートの穴を考慮し、物理番号をアトリビュートの論理番号へ変換する。
            logical_indices = [self._skin_fn.indexForInfluenceObject(influence_paths[i]) for i in physical_indices]
            if fast:
                self._set_weight_values_fast(values, width, vertex_indices, logical_indices, check)
            else:
                self._set_weight_values_cmds(values, width, vertex_indices, logical_indices, check)

    def getBlendWeights(self, *, components=None):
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
        self._require_valid("値の取得")
        vertex_indices = self._requested_point_indices(components)
        if vertex_indices is None:
            vertex_indices = list(self._weight_point_indices())
        if not vertex_indices:
            return []
        # 照会は番号の昇順の成分で行い、指定順へ並べ直す。
        ordered = sorted(vertex_indices)
        component = self._point_component(ordered)
        values = dict(zip(ordered, self._skin_fn.getBlendWeights(self._geometry_path, component)))
        return [values[index] for index in vertex_indices]

    def setBlendWeights(self, weights, *, components=None, fast=False, check=False):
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
        self._raise_if_layers()
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterSetBlendWeights", fast):
            self._require_valid("ブレンドウェイトの設定")
            vertex_indices = self._requested_point_indices(components)
            if vertex_indices is None:
                vertex_indices = list(self._weight_point_indices())
            if isinstance(weights, (str, bytes)):
                raise TypeError("weightsは数値の並びで指定してください(文字列は指定できません)")
            try:
                values = list(weights)
            except TypeError:
                raise TypeError(f"weightsは数値の並びで指定してください: {type(weights).__name__}") from None
            if len(values) != len(vertex_indices):
                raise ValueError(f"ブレンドウェイトを{len(vertex_indices)}個指定してください: {len(values)}個")
            for value in values:
                _require_number(value, "ブレンドウェイト")
                if not (math.isfinite(value) and 0.0 <= value <= 1.0):
                    raise ValueError(f"ブレンドウェイトは0〜1の有限な値で指定してください: {value}")
            if not vertex_indices:
                return
            if check:
                array = self._dependency_fn().findPlug("blendWeights", False)
                require_writable(array)
                for index in vertex_indices:
                    require_writable(array.elementByLogicalIndex(index))
            if fast:
                pairs = sorted(zip(vertex_indices, values))
                component = self._point_component([index for index, _ in pairs])
                self._skin_fn.setBlendWeights(self._geometry_path, component, om2.MDoubleArray([float(value) for _, value in pairs]))
                return
            name = self._full_name()
            for start, first, count in self._consecutive_runs(vertex_indices):
                set_attr(f"{name}.blendWeights[{first}:{first + count - 1}]", *(float(value) for value in values[start : start + count]))

    def getWeightsData(self):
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
        # 循環参照の回避: mlib.jsonはnodesを読み込むため、使う時点で読み込む。
        from ..json.nodeRef import NodeRef

        self._require_valid("値の取得")
        component, count = self._all_points_component_and_count()
        paths = self._skin_fn.influenceObjects()
        width = len(paths)
        # Maya 2022の周期サーフェスでは列指定なしの取得が末尾の行を欠くため、物理番号を明示する。
        flat = list(self._skin_fn.getWeights(self._geometry_path, component, om2.MIntArray(range(width)))) if count else []
        indices, values = [], []
        for start in range(0, count * width, width):
            row = flat[start : start + width]
            used = [index for index, value in enumerate(row) if value != 0.0]
            indices.append(used)
            values.append([row[index] for index in used])
        blend = list(self._skin_fn.getBlendWeights(self._geometry_path, component)) if count else []
        data = {
            "geometry": NodeRef.capture(self._geometry_path)._to_data(),
            "vertexCount": count,
            "influences": [NodeRef.capture(path)._to_data() for path in paths],
            "influenceLocks": [self._influence_locked(path) for path in paths],
            "weights": {"indices": indices, "values": values},
            "blendWeights": blend,
            "positions": [[point.x, point.y, point.z] for point in self._input_points()],
            "settings": {
                "skinningMethod": self.getMode(kind="skinning"),
                "maxInfluences": int(self.getMaxInfluences()),
                "maintainMaxInfluences": self.getMaxInfluences(maintain=True),
                "normalizeWeights": self.getMode(kind="normalize"),
            },
            "ngSkinLayers": self._capture_ngskin_layers(paths),
        }
        if not self._geometry_path.hasFn(om2.MFn.kMesh):
            # 周期サーフェスではweightList番号が飛ぶため、行位置とは分けて保存する。
            data["pointIndices"] = self._weight_point_indices()
        return data

    def setWeightsData(self, data, *, nameMap=None, replace=None, namespaceMap=None, method="index", fast=False, check=False):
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
        # 循環参照の回避: mlib.jsonはnodesを読み込むため、使う時点で読み込む。
        from ..json.nameMapping import NameMapping

        _require_bool(fast, "fast")
        _require_bool(check, "check")
        self._require_choice(method, "method", ("index", "position"))
        saved, nodes, report = self._prepare_weights_data(data, NameMapping(nameMap, replacements=replace, namespaceMap=namespaceMap), method)
        if check:
            # インフルエンスの追加より前に、全部の頂点の要素を確かめる(何も変えずに止めるため)。
            logical = [self._skin_fn.indexForInfluenceObject(path) for path in self._skin_fn.influenceObjects()]
            self._require_weight_plugs_writable(self._weight_point_indices(), logical)
            require_writable(self._dependency_fn().findPlug("blendWeights", False))
        with _edit_context("mlibSkinClusterSetWeightsData", fast, transaction=True):
            self._apply_weights_data(saved, nodes, method, report, fast)
        report.warn(f"SkinCluster {self.getName()}")
        return report

    def exportWeights(self, path):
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
        # 循環参照の回避: mlib.jsonはnodesを読み込むため、使う時点で読み込む。
        from ..json import file

        file._require_path(path)
        return file._dump(self.getWeightsData(), path, self._WEIGHTS_FORMAT, self._WEIGHTS_VERSION)

    def importWeights(self, path, *, nameMap=None, replace=None, namespaceMap=None, method="index", fast=False, check=False):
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
        # 循環参照の回避: mlib.jsonはnodesを読み込むため、使う時点で読み込む。
        from ..json import file
        from ..json.nameMapping import _replace_pairs

        _require_bool(fast, "fast")
        _require_bool(check, "check")
        # ファイルを読む前に確かめて、組のタプルにする(並びを2回読むため)。
        replace = _replace_pairs(replace)
        _, data = file._load(path, self._WEIGHTS_FORMAT, self._WEIGHTS_VERSION)
        return self.setWeightsData(data, nameMap=nameMap, replace=replace, namespaceMap=namespaceMap, method=method, fast=fast, check=check)

    def invertShape(self, sculpted, *, name=None):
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
        # nodesの初期化順に依存しないよう、使う時点で読み込む。
        from .mesh import Mesh

        self._require_valid("補正形状の作成")
        if not self._geometry_path.hasFn(om2.MFn.kMesh):
            raise NotImplementedError("invertShapeはMeshだけに対応しています")
        if name is not None and not isinstance(name, str):
            raise TypeError("nameは文字列かNoneで指定してください")
        if name == "":
            raise ValueError("nameは空でない文字列かNoneで指定してください")
        target = Node(Object._input_name(sculpted))
        if isinstance(target, DagNode):
            target = target.getShape()
        if not isinstance(target, Mesh):
            raise TypeError(f"sculptedはメッシュで指定してください: {Object._input_name(sculpted)}")
        sculpted_points = om2.MFnMesh(target.mpath()).getPoints(om2.MSpace.kObject)
        count = om2.MFnMesh(self._geometry_path).numVertices
        if len(sculpted_points) != count:
            raise ValueError(f"sculptedの頂点数は{len(sculpted_points)}です。{count}が必要です")
        points = self._inverted_points(sculpted_points)
        if name is None:
            name = f"{target.getParent().getName().split('|')[-1]}_inverted"
        with undoChunk("mlibSkinClusterInvertShape"):
            transform = om2.MFnDagNode(self._geometry_path.transform()).fullPathName()
            # 名前空間の付いた名前で複製すると、Redoで今の名前空間に作り直されるため、複製してから名前を変える。
            duplicate = cmds.duplicate(transform, returnRootsOnly=True)[0]
            duplicate = cmds.rename(cmds.ls(duplicate, long=True)[0], name)
            duplicate_path = cmds.ls(duplicate, long=True)[0]
            shapes = cmds.listRelatives(duplicate_path, shapes=True, fullPath=True) or []
            intermediate = [shape for shape in shapes if cmds.getAttr(f"{shape}.intermediateObject")]
            if intermediate:
                cmds.delete(intermediate)
            children = [child for child in cmds.listRelatives(duplicate_path, children=True, fullPath=True) or [] if child not in shapes]
            if children:
                cmds.delete(children)
            shape = Node(cmds.listRelatives(duplicate_path, shapes=True, fullPath=True)[0])
            shape.setPoints(points)
            return shape

    def redistributeWeights(self, vertices, *, curve="cubic"):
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
        self._raise_if_layers()
        self._require_valid("ウェイトの再配分")
        if not self._geometry_path.hasFn(om2.MFn.kMesh):
            raise NotImplementedError("redistributeWeightsはMeshだけに対応しています")
        with undoChunk("mlibSkinClusterRedistributeWeights"):
            if not isinstance(curve, str):
                raise TypeError(f"curveはstrで指定してください: {type(curve).__name__}")
            if curve not in easing.CURVES:
                raise ValueError(f"対応していないイージングの曲線です: {curve}")
            num_vertices = om2.MFnMesh(self._geometry_path).numVertices
            # 循環参照の回避: componentsはnodesを参照するため、使う時点で読み込む。
            from ..components.vertex import Vertex, Vertices

            if isinstance(vertices, Vertices):
                if vertices.shape.mnode() != self._geometry_node():
                    raise ValueError("頂点はこのskinClusterの最初のメッシュのものを指定してください")
                vertices = vertices.indices
            elif isinstance(vertices, Vertex):
                vertices = [vertices]
            vertex_indices = set()
            for item in vertices:
                vertex = item
                if isinstance(item, Vertex):
                    if item.shape.mnode() != self._geometry_node():
                        raise ValueError("頂点はこのskinClusterの最初のメッシュのものを指定してください")
                    vertex = item.index
                # 既存番号入力のint変換を維持し、新しい頂点参照だけを所有者検証する。
                vertex_indices.add(int(vertex))
            vertex_indices = sorted(vertex_indices)
            for vertex in vertex_indices:
                if not (0 <= vertex < num_vertices):
                    raise IndexError(f"頂点番号が範囲外です: {vertex}")
            if not vertex_indices:
                return
            influence_paths = self._skin_fn.influenceObjects()
            all_indices = om2.MIntArray(range(len(influence_paths)))
            logical_indices = [self._skin_fn.indexForInfluenceObject(path) for path in influence_paths]
            locked = [self._influence_locked(path) for path in influence_paths]
            name = self._full_name()
            # すべての頂点を計算して確かめてから書く(ロックの拒否で途中まで書き換えないため)。
            planned = []
            for vertex in vertex_indices:
                component_fn = om2.MFnSingleIndexedComponent()
                component = component_fn.create(om2.MFn.kMeshVertComponent)
                component_fn.addElement(vertex)
                row = list(self._skin_fn.getWeights(self._geometry_path, component, all_indices))
                total = sum(row)
                if total <= 0.0:
                    raise ValueError(f"頂点{vertex}に再配分するウェイトがありません")
                normalized = [value / total for value in row]
                eased = [easing.ease(value, curve=curve) for value in normalized]
                eased_total = sum(eased)
                if eased_total <= 0.0:
                    raise ValueError(f"頂点{vertex}でウェイトの合計が0になりました")
                final = [value / eased_total for value in eased]
                for path, is_locked, before, after in zip(influence_paths, locked, row, final):
                    # 値が変わるロックした列は、ウェイトの移す元か移す先になる。保存の誤差ほどの差は変わらないとみなす。
                    if is_locked and not math.isclose(before, after, rel_tol=0.0, abs_tol=1e-9):
                        raise RuntimeError(f"ロックしたインフルエンスのウェイトは移せません: {path.fullPathName()}")
                planned.append((vertex, final))
            for vertex, final in planned:
                for logical_index, is_locked, value in zip(logical_indices, locked, final):
                    if not is_locked:
                        set_attr(f"{name}.weightList[{vertex}].weights[{logical_index}]", value)

    def transferWeights(self, sourceTargetPairs, *, vertices=None, add=False, fast=False, check=False):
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
        self._raise_if_layers()
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterTransferWeights", fast):
            _require_bool(add, "add")
            vertex_indices = self._requested_point_indices(vertices)

            pairs = []
            for item in sourceTargetPairs:
                if isinstance(item, (str, bytes)):
                    raise ValueError("コピー元とコピー先の組を指定してください(文字列は指定できません)")
                pair = tuple(item)
                if len(pair) != 2:
                    raise ValueError("1組あたりインフルエンスをちょうど2つ指定してください")
                source, target = (Node._resolve_input(value) for value in pair)
                if any(not node.isValid() or not self.hasInfluence(node._full_name()) for node in (source, target)):
                    raise ValueError("両方のノードをこのskinClusterのインフルエンスにしてください")
                if source.getUuid() != target.getUuid():
                    pairs.append((source._full_name(), target._full_name()))
            if vertex_indices is not None or add:
                self._transfer_rows(pairs, vertex_indices, add, fast, check)
            elif fast:
                self._transfer_weights_fast(pairs, check)
            else:
                if pairs:
                    self._require_skin_unlocked("weightList")
                with preservedSelection():
                    for source_joint, target_joint in pairs:
                        self._transfer_pair(source_joint, target_joint)

    def setMoveJointsMode(self, state=True):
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
        _require_bool(state, "state")
        self._require_valid("ジョイント移動モードの変更")
        dependency = self._dependency_fn()
        if dependency.isLocked or dependency.isFromReferencedFile:
            raise RuntimeError("ロック・参照スキンのジョイント移動モードは変更できません")
        _set_move_joints_mode(self._full_name(), state)

    def normalizeWeights(self, ndigits=None, *, force=False, fast=False, check=False):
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
        _require_bool(force, "force")
        _require_bool(check, "check")
        if not force:
            with _edit_context("mlibSkinClusterNormalizeWeights", fast):
                names, values = self._normalized_weights(ndigits, check=check)
                self.setWeights(names, values, fast=fast, check=check)
            return
        if ndigits is not None:
            raise TypeError("forceとndigitsは同時に指定できません")
        with _edit_context("mlibSkinClusterForceNormalizeWeights", fast):
            dependency = self._dependency_fn()
            if dependency.isLocked or dependency.isFromReferencedFile:
                raise RuntimeError("ロック・参照スキンの強制正規化には対応していません")
            self._raise_if_layers()
            if check:
                require_unlocked(self.getPlug("weightList").mplug(), connected=True)
            influences = self.getInfluences()
            if not influences:
                raise ValueError("インフルエンスがありません")
            rows = self.getWeights(influences, rows=True)
            normalized = []
            for row in rows:
                if any(not math.isfinite(value) or value < 0 for value in row):
                    raise ValueError("ウェイトは非負の有限値である必要があります")
                # 大きい値でも合計がオーバーフローしないよう最大値で割ってから正規化する。
                largest = max(row)
                scaled = [value / largest for value in row] if largest else list(row)
                total = math.fsum(scaled)
                normalized.append([value / total for value in scaled] if total else scaled)
            self.setWeights(influences, normalized, normalize=False, rows=True, fast=fast, check=check)

    def getMaxInfluences(self, *, maintain=False):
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
        _require_bool(maintain, "maintain")
        if maintain:
            return bool(self.getPlug("maintainMaxInfluences").get())
        return self.getPlug("maxInfluences").get()

    def setMaxInfluences(self, count, *, maintain=None, prune=False, fast=False, check=False):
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
        self._raise_if_layers()
        _require_bool(check, "check")
        with _edit_context("mlibSkinClusterSetMaxInfluences", fast):
            if type(count) is not int:
                raise TypeError(f"countは整数で指定してください: {type(count).__name__}")
            if not 1 <= count <= 2147483647:
                raise ValueError(f"countは1〜2147483647で指定してください: {count}")
            if maintain is not None:
                _require_bool(maintain, "maintain")
            _require_bool(prune, "prune")
            names = ("maxInfluences",) if maintain is None else ("maxInfluences", "maintainMaxInfluences")
            settings = [self.getPlug(attr) for attr in names]
            if check:
                for plug in settings:
                    if plug.mplug().isFreeToChange() != om2.MPlug.kFreeToChange:
                        attr = plug.getAttributeName()
                        raise RuntimeError(f"設定がロックされているか、接続されています: {attr}")
            computed = self._normalized_weights(limit=count, check=check) if prune else None
            settings[0].set(count, fast=fast)
            if maintain is not None:
                settings[1].set(maintain, fast=fast)
            if computed is not None:
                self.setWeights(*computed, fast=fast, check=check)

    def getMode(self, *, kind="skinning"):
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
        attribute, names = self._mode_table(kind)
        return names[int(self.getPlug(attribute).get())]

    def setMode(self, value, *, kind="skinning"):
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
        attribute, names = self._mode_table(kind)
        with undoChunk("mlibSkinClusterSetSkinningMethod" if kind == "skinning" else "mlibSkinClusterSetNormalizeMode"):
            self._require_choice(value, "value", names)
            self.getPlug(attribute).set(names.index(value))

    def _remove_unused_influences(self, repair):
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
        with undoChunk("mlibSkinClusterRemoveUnusedInfluences"):
            _require_bool(repair, "repair")
            self._require_valid("インフルエンスの削除")
            self._require_skin_unlocked()
            if repair:
                _, used = self._weight_cleanup_plan()
                if not used:
                    raise ValueError("skinClusterからすべてのインフルエンスを削除することはできません")
                self.removeInvalidWeights()
            unused = self.getInfluences(unused=True)
            if unused and len(unused) == len(self.getInfluences()):
                raise ValueError("skinClusterからすべてのインフルエンスを削除することはできません")
            dependency = self._dependency_fn()
            for node in unused:
                index = self._skin_fn.indexForInfluenceObject(node.mpath())
                for attribute in ("matrix", "bindPreMatrix", "lockWeights", "influenceColor"):
                    require_unlocked(dependency.findPlug(attribute, False).elementByLogicalIndex(index))
            for node in unused:
                with _unlocked_influences([self]):
                    plans, snapshot = self._influence_removal_plans([node._full_name()], transfer_to_parent=False)
                    self._apply_influence_removals(plans, snapshot)
            return Nodes._wrap(unused)

    def _mode_table(self, kind):
        """getMode・setModeのkindから、アトリビュート名と値の名前の並びを返す。

        Args:
            kind (str): ``"skinning"`` か ``"normalize"``。

        Returns:
            tuple[str, tuple[str, ...]]: アトリビュート名と、値の順の名前。

        Raises:
            TypeError: kindが文字列でない場合。
            ValueError: kindが対応していない名前の場合。
        """
        self._require_choice(kind, "kind", ("skinning", "normalize"))
        if kind == "skinning":
            return "skinningMethod", self._SKINNING_METHODS
        return "normalizeWeights", self._NORMALIZE_MODES

    def _prepare_weights_data(self, data, mapping, method):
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
        # 循環参照の回避: mlib.jsonはnodesを読み込むため、使う時点で読み込む。
        from ..json.validationReport import ValidationReport

        saved = self._parse_weights_data(data)
        if not saved["ngSkinLayers"]:
            self._raise_if_layers()
        report = ValidationReport()
        count = len(self._weight_point_indices())
        if method == "index" and saved["vertexCount"] != count:
            report._add_error(f"保存された頂点数({saved['vertexCount']})が{self._geometry_name}の頂点数({count})と合っていません。method='position'を使います")
        if method == "index" and saved["pointIndices"] is not None and saved["pointIndices"] != self._weight_point_indices():
            report._add_error("保存したCV番号の並びが対象形状と違います。method='position'を使います")
        if method == "position" and not saved["positions"]:
            report._add_error("データに頂点の位置がありません")
        if not report.valid:
            raise ValueError(f"スキンウェイトを適用できません: {'; '.join(report.errors)}")
        nodes = [ref.resolve(mapping) for ref in saved["influences"]]
        for ref, node in zip(saved["influences"], nodes):
            if node is None:
                report._add_missing(ref._mapped_name(mapping))
        if all(node is None for node in nodes):
            raise ValueError(f"保存されたインフルエンスがシーンに1つもありません: {', '.join(report.missing)}")
        return saved, nodes, report

    def _apply_weights_data(self, saved, nodes, method, report, fast):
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
        registered = {self._path_uuid(path) for path in self._skin_fn.influenceObjects()}
        adding = []
        for node in nodes:
            if node is not None and node.getUuid() not in registered:
                registered.add(node.getUuid())
                adding.append(node._full_name())
        if adding:
            cmds.skinCluster(self._full_name(), edit=True, addInfluence=adding, weight=0.0)
        paths = self._skin_fn.influenceObjects()
        physical = {self._path_uuid(path): index for index, path in enumerate(paths)}
        columns = [None if node is None else physical[node.getUuid()] for node in nodes]
        logical = [self._skin_fn.indexForInfluenceObject(path) for path in paths]
        sources = self._weight_sources(saved, method)
        vertices, values = self._weight_rows(saved, columns, len(paths), sources, report)
        original_locks = [self._influence_locked(path) for path in paths]
        locks = list(original_locks)
        for column, state in zip(columns, saved["influenceLocks"]):
            if column is not None:
                locks[column] = state
        # 書込み中はロックを外し、最後に保存したロックへ揃える。
        for path, locked in zip(paths, original_locks):
            if locked:
                Node._wrap_dag_path(path).getPlug("lockInfluenceWeights").set(False, fast=fast)
        if vertices:
            if fast:
                # NURBSはsetWeightsと同じ経路で、生値をweightListの論理番号へ直接書く。
                if self._geometry_path.hasFn(om2.MFn.kMesh):
                    component = self._point_component(vertices)
                    self._skin_fn.setWeights(self._geometry_path, component, om2.MIntArray(range(len(paths))), om2.MDoubleArray(values), False)
                else:
                    self._set_weight_values_fast(values, len(paths), vertices, logical)
            else:
                self._set_weight_values_cmds(values, len(paths), vertices, logical)
        self._write_blend_weights(saved["blendWeights"], sources, fast)
        self._apply_weight_settings(saved["settings"], report, fast)
        self._apply_ngskin_layers(saved["ngSkinLayers"], columns, logical, sources, report, fast)
        for path, state in zip(paths, locks):
            node = Node._wrap_dag_path(path)
            if state and node.hasAttr("lockInfluenceWeights"):
                node.getPlug("lockInfluenceWeights").set(True, fast=fast)

    def _weight_sources(self, saved, method):
        """現在の各頂点が値を使う、保存した頂点の番号を返す。

        Args:
            saved (dict): 検査済みのデータ。
            method (str): ``"index"`` は同じ番号、``"position"`` は最も近い保存位置の頂点。

        Returns:
            Sequence[int]: 現在の頂点番号順の、保存した頂点の番号。
        """
        if method == "index":
            return range(saved["vertexCount"])
        grid = _PointGrid(saved["positions"])
        return [grid.nearest((point.x, point.y, point.z))[0] for point in self._input_points()]

    def _weight_rows(self, saved, columns, width, sources, report):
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
        indices, weights = saved["weights"]
        rows = {}
        vertices, values = [], []
        for vertex, source in zip(self._weight_point_indices(), sources):
            if source not in rows:
                row = [0.0] * width
                dropped = 0.0
                for index, value in zip(indices[source], weights[source]):
                    column = columns[index]
                    if column is None:
                        dropped += value
                    else:
                        row[column] += value
                if dropped:
                    kept = sum(row)
                    row = [value * (kept + dropped) / kept for value in row] if kept > 0.0 else None
                rows[source] = row
            row = rows[source]
            if row is None:
                if self._geometry_path.hasFn(om2.MFn.kMesh):
                    point_name = f"{self._geometry_name}.vtx[{vertex}]"
                elif self._geometry_path.hasFn(om2.MFn.kNurbsCurve):
                    point_name = f"{self._geometry_name}.cv[{vertex}]"
                else:
                    u, v = divmod(vertex, om2.MFnNurbsSurface(self._geometry_path).numCVsInV)
                    point_name = f"{self._geometry_name}.cv[{u}][{v}]"
                report._add_skipped(point_name, "存在しないインフルエンスだけにウェイトがあります")
                continue
            vertices.append(vertex)
            values.extend(row)
        return vertices, values

    def _write_blend_weights(self, blend, sources, fast):
        """DQブレンドウェイトを、現在の値と違う場合だけ全頂点へ書く。

        Args:
            blend (list[float] | None): 保存した頂点ごとの値。Noneは書かない。
            sources (Sequence[int]): 現在の頂点ごとの、保存した頂点の番号。
            fast (bool): TrueならMFnSkinCluster.setBlendWeights、FalseならsetBlendWeightsの通常経路。

        Returns:
            None: 値を返さない。
        """
        if blend is None or not len(sources):
            return
        values = [blend[source] for source in sources]
        component, _ = self._all_points_component_and_count()
        if list(self._skin_fn.getBlendWeights(self._geometry_path, component)) == values:
            return
        if fast:
            self._skin_fn.setBlendWeights(self._geometry_path, component, om2.MDoubleArray(values))
        else:
            self.setBlendWeights(values)

    def _apply_weight_settings(self, settings, report, fast):
        """スキニングの設定を、現在の値と違うものだけ書く。書けない設定はreportへ記録する。

        Args:
            settings (dict): 検査済みの ``settings``。
            report (ValidationReport): 書かなかった設定の記録先。
            fast (bool): TrueならUndoなしのOpenMaya更新。

        Returns:
            None: 値を返さない。
        """
        method, normalize = settings.get("skinningMethod"), settings.get("normalizeWeights")
        # 保存に無い設定(None)は書かない。
        values = {
            "skinningMethod": None if method is None else self._SKINNING_METHODS.index(method),
            "maxInfluences": settings.get("maxInfluences"),
            "maintainMaxInfluences": settings.get("maintainMaxInfluences"),
            "normalizeWeights": None if normalize is None else self._NORMALIZE_MODES.index(normalize),
        }
        for attr, value in values.items():
            if value is None:
                continue
            plug = self.getPlug(attr)
            if int(plug.get()) == int(value):
                continue
            if plug.mplug().isFreeToChange() != om2.MPlug.kFreeToChange:
                report._add_skipped(f"{self.getName()}.{attr}", "ロックされているか、接続されています")
                continue
            plug.set(value, fast=fast)

    def _capture_ngskin_layers(self, paths):
        """ngSkinTools2のレイヤーを、:meth:`getWeightsData` の ``ngSkinLayers`` の形で取得する。

        Args:
            paths (om2.MDagPathArray): influenceObjects()。レイヤーの論理番号を保存の位置へ変換する。

        Returns:
            list[dict] | None: レイヤーごとの辞書。形状がMeshでない、ngSkinTools2を使えない、またはレイヤーが無ければNone。
        """
        if not self._geometry_path.hasFn(om2.MFn.kMesh):
            return None
        found = _layer_api(self._full_name())
        if found is None:
            return None
        layers = found[1].list()
        if not layers:
            return None
        positions = {self._skin_fn.indexForInfluenceObject(path): index for index, path in enumerate(paths)}
        ids = [layer.id for layer in layers]
        result = []
        for layer in layers:
            weights = [[positions[index], [float(value) for value in layer.get_weights(index)]] for index in layer.get_used_influences() if index in positions]
            entry = {
                "name": layer.name,
                "enabled": bool(layer.enabled),
                "opacity": float(layer.opacity),
                "parent": ids.index(layer.parent_id) if layer.parent_id in ids else None,
                "index": int(layer.index or 0),
                "weights": weights,
                "lockedInfluences": [positions[index] for index in layer.locked_influences if index in positions],
                "effects": {
                    "mirrorWeights": bool(layer.effects.mirror_weights),
                    "mirrorMask": bool(layer.effects.mirror_mask),
                    "mirrorDq": bool(layer.effects.mirror_dq),
                    "mirrorDirection": int(layer.effects.mirror_direction),
                },
            }
            for target in ("mask", "dq"):
                values = layer.get_weights(target)
                entry[target] = [float(value) for value in values] if values else None
            result.append(entry)
        return result

    def _apply_ngskin_layers(self, saved_layers, columns, logical, sources, report, fast):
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
        name = self._full_name()
        if not self._geometry_path.hasFn(om2.MFn.kMesh):
            if saved_layers:
                report._add_skipped(f"{self.getName()}のngSkinToolsのレイヤー", "NURBSにはレイヤーを書き込みません")
            return
        if not saved_layers:
            if _layer_api(name) is not None:
                report._add_skipped(f"{self.getName()}のngSkinToolsのレイヤー", "既存のレイヤーを残しました。書き込んだウェイトを上書きする可能性があります")
            return
        api = self._ngskin_api()
        if api is None:
            report._add_skipped(f"{self.getName()}のngSkinToolsのレイヤー", "ngSkinTools2が利用できません")
            return
        layers = api.init_layers(name)
        undo = not fast
        with api.suspend_updates(layers.data_node):
            layers.clear()
            created = {}
            # 親を先に作る。_parse_weights_dataで親の循環は拒否済み。
            while len(created) < len(saved_layers):
                for position, entry in enumerate(saved_layers):
                    parent = entry["parent"]
                    if position in created or (parent is not None and parent not in created):
                        continue
                    layer = layers.add(entry["name"], force_empty=True, parent=None if parent is None else created[parent])
                    layer.enabled = entry["enabled"]
                    layer.opacity = entry["opacity"]
                    merged = {}
                    for index, weights in entry["weights"]:
                        if columns[index] is None:
                            continue
                        values = [weights[source] for source in sources]
                        key = logical[columns[index]]
                        merged[key] = [a + b for a, b in zip(merged[key], values)] if key in merged else values
                    for key, values in merged.items():
                        layer.set_weights(key, values, undo_enabled=undo)
                    for target in ("mask", "dq"):
                        if entry[target] is not None:
                            layer.set_weights(target, [entry[target][source] for source in sources], undo_enabled=undo)
                    created[position] = layer
            # 全レイヤーの値を書いてから、合成結果を変える効果と編集ロックを戻す。
            for position, layer in created.items():
                entry = saved_layers[position]
                layer.locked_influences = sorted({logical[columns[index]] for index in entry.get("lockedInfluences", []) if columns[index] is not None})
                effects = entry.get("effects")
                if effects is not None:
                    layer.effects.configure_mirror(
                        mirror_weights=effects["mirrorWeights"],
                        mirror_mask=effects["mirrorMask"],
                        mirror_dq=effects["mirrorDq"],
                        mirror_direction=effects["mirrorDirection"],
                    )
            for position in sorted(created, key=lambda item: saved_layers[item]["index"]):
                created[position].index = saved_layers[position]["index"]

    @staticmethod
    def _ngskin_api():
        """読み込み済みのngSkinTools2のAPIを返す。

        Returns:
            module | None: ``ngSkinTools2.api``。プラグイン未ロード・APIなしはNone。
        """
        if not cmds.pluginInfo("ngSkinTools2", query=True, loaded=True):
            return None
        try:
            # Skin ToolsはMayaの版とプラグインのロード状態に依存するため、使うときにだけimportする。
            from ngSkinTools2 import api
        except ImportError:
            return None
        return api

    def _input_points(self):
        """skinClusterに入る前の独立した頂点/CVの位置(オブジェクト空間、cm)を返す。

        入力の形状を読めない場合は、出力の位置を返す。周期方向の重複CVは含めない。

        Returns:
            om2.MPointArray: _weight_point_indicesと同じ順の位置。
        """
        try:
            index = self._skin_fn.indexForOutputShape(self._geometry_path.node())
            fn = self._dependency_fn()
            element = fn.findPlug("input", False).elementByLogicalIndex(index)
            data = element.child(fn.attribute("inputGeometry")).asMObject()
            if not data.isNull():
                return self._geometry_points(data)
        except RuntimeError:
            pass
        return self._geometry_points(self._geometry_path)

    def _geometry_points(self, geometry):
        """形状データの位置を、ウェイトを持つ点の順へ並べる。

        Args:
            geometry (om2.MObject | om2.MDagPath): 入力データまたは出力Shape。

        Returns:
            om2.MPointArray: 独立した頂点/CVのオブジェクト空間位置。
        """
        if self._geometry_path.hasFn(om2.MFn.kMesh):
            points = om2.MFnMesh(geometry).getPoints(om2.MSpace.kObject)
        elif self._geometry_path.hasFn(om2.MFn.kNurbsCurve):
            points = om2.MFnNurbsCurve(geometry).cvPositions(om2.MSpace.kObject)
        else:
            points = om2.MFnNurbsSurface(geometry).cvPositions(om2.MSpace.kObject)
        return om2.MPointArray([points[index] for index in self._weight_point_indices()])

    @classmethod
    def _parse_weights_data(cls, data):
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
        # 循環参照の回避: mlib.jsonはnodesを読み込むため、使う時点で読み込む。
        from ..json.nodeRef import NodeRef

        if not isinstance(data, dict):
            raise TypeError(f"dataはdictで指定してください: {type(data).__name__}")
        for key in ("vertexCount", "influences", "weights"):
            if key not in data:
                raise ValueError(f"スキンウェイトのデータに'{key}'がありません")
        count = data["vertexCount"]
        if type(count) is not int or count < 0:
            raise ValueError(f"vertexCountは0以上のintで指定してください: {count}")
        point_indices = data.get("pointIndices")
        if point_indices is not None and (
            not isinstance(point_indices, list)
            or len(point_indices) != count
            or any(type(index) is not int or index < 0 for index in point_indices)
            or point_indices != sorted(set(point_indices))
        ):
            raise ValueError(f"pointIndicesは{count}個の重複しない非負整数を番号順に指定してください")
        if not isinstance(data["influences"], list) or not data["influences"]:
            raise ValueError("influencesは空でないリストで指定してください")
        influences = [NodeRef._from_data(item) for item in data["influences"]]
        width = len(influences)
        locks = data.get("influenceLocks")
        locks = [False] * width if locks is None else locks
        if not isinstance(locks, list) or len(locks) != width or not all(isinstance(lock, bool) for lock in locks):
            raise ValueError(f"influenceLocksは{width}個のboolのリストで指定してください")
        weights = data["weights"]
        if not isinstance(weights, dict) or set(weights) != {"indices", "values"}:
            raise ValueError("weightsは'indices'と'values'を持つdictで指定してください")
        indices, values = weights["indices"], weights["values"]
        if not isinstance(indices, list) or not isinstance(values, list) or len(indices) != count or len(values) != count:
            raise ValueError(f"weightsのindicesとvaluesは{count}行のリストで指定してください")
        for vertex, (row_indices, row_values) in enumerate(zip(indices, values)):
            if not isinstance(row_indices, list) or not isinstance(row_values, list) or len(row_indices) != len(row_values):
                raise ValueError(f"頂点{vertex}のウェイトの行が不正です")
            for index, value in zip(row_indices, row_values):
                if type(index) is not int or not 0 <= index < width:
                    raise ValueError(f"頂点{vertex}のインフルエンスの番号{index!r}が不正です")
                if not _finite_number(value):
                    raise ValueError(f"頂点{vertex}のウェイト{value!r}が不正です")
        blend = data.get("blendWeights")
        if blend is not None and (not isinstance(blend, list) or len(blend) != count or not all(_finite_number(value) for value in blend)):
            raise ValueError(f"blendWeightsは{count}個の数値のリストで指定してください")
        positions = data.get("positions") or None
        if positions is not None and (
            not isinstance(positions, list)
            or len(positions) != count
            or not all(isinstance(point, list) and len(point) == 3 and all(_finite_number(value) for value in point) for point in positions)
        ):
            raise ValueError(f"positionsは{count}個の[x, y, z]の点のリストで指定してください")
        return {
            "vertexCount": count,
            "pointIndices": point_indices,
            "influences": influences,
            "influenceLocks": locks,
            "weights": (indices, values),
            "blendWeights": blend,
            "positions": positions,
            "settings": cls._parse_weight_settings(data.get("settings")),
            "ngSkinLayers": cls._parse_ngskin_layers(data.get("ngSkinLayers"), width, count),
        }

    @classmethod
    def _parse_weight_settings(cls, settings):
        """``settings`` の形を確かめる。

        Args:
            settings (dict | None): 保存した設定。Noneは設定を書かない。

        Returns:
            dict: 4つの設定。保存に無い設定はNone。

        Raises:
            ValueError: 形または値が不正な場合。
        """
        settings = {} if settings is None else settings
        if not isinstance(settings, dict):
            raise ValueError("settingsはdictで指定してください")
        result = {key: settings.get(key) for key in ("skinningMethod", "maxInfluences", "maintainMaxInfluences", "normalizeWeights")}
        checks = (
            ("skinningMethod", lambda value: value in cls._SKINNING_METHODS),
            ("normalizeWeights", lambda value: value in cls._NORMALIZE_MODES),
            ("maxInfluences", lambda value: type(value) is int and value >= 1),
            ("maintainMaxInfluences", lambda value: isinstance(value, bool)),
        )
        for key, check in checks:
            if result[key] is not None and not check(result[key]):
                raise ValueError(f"settingsの{key}が不正です: {result[key]}")
        return result

    @staticmethod
    def _parse_ngskin_layers(layers, width, count):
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
        if not layers:
            return None
        if not isinstance(layers, list):
            raise ValueError("ngSkinLayersはリストで指定してください")

        def column(values):
            """頂点ごとの値の列か確かめる。"""
            return isinstance(values, list) and len(values) == count and all(_finite_number(v) for v in values)

        for position, entry in enumerate(layers):
            if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
                raise ValueError(f"位置{position}のngSkinToolsのレイヤーが不正です")
            parent = entry.get("parent")
            if parent is not None and (type(parent) is not int or not 0 <= parent < len(layers) or parent == position):
                raise ValueError(f"ngSkinToolsのレイヤー{entry['name']!r}の親が不正です: {parent}")
            if not isinstance(entry.get("enabled"), bool) or not _finite_number(entry.get("opacity")) or type(entry.get("index")) is not int:
                raise ValueError(f"ngSkinToolsのレイヤー{entry['name']!r}の設定が不正です")
            locked = entry.get("lockedInfluences", [])
            if not isinstance(locked, list) or any(type(index) is not int or not 0 <= index < width for index in locked):
                raise ValueError("レイヤーのlockedInfluencesはインフルエンスの位置のリストで指定してください")
            effects = entry.get("effects")
            if effects is not None and (
                not isinstance(effects, dict)
                or any(type(effects.get(key)) is not bool for key in ("mirrorWeights", "mirrorMask", "mirrorDq"))
                or type(effects.get("mirrorDirection")) is not int
                or effects["mirrorDirection"] not in (0, 1, 3)
            ):
                raise ValueError("レイヤーのeffectsのミラー設定が不正です")
            weights = entry.get("weights")
            if not isinstance(weights, list) or not all(
                isinstance(item, list) and len(item) == 2 and type(item[0]) is int and 0 <= item[0] < width and column(item[1]) for item in weights
            ):
                raise ValueError(f"ngSkinToolsのレイヤー{entry['name']!r}のウェイトが不正です")
            for target in ("mask", "dq"):
                if entry.get(target) is not None and not column(entry[target]):
                    raise ValueError(f"ngSkinToolsのレイヤー{entry['name']!r}の{target}が不正です")
        for position, entry in enumerate(layers):
            seen = {position}
            parent = entry.get("parent")
            while parent is not None:
                if parent in seen:
                    raise ValueError(f"ngSkinToolsのレイヤーの親が{entry['name']!r}で循環しています")
                seen.add(parent)
                parent = layers[parent].get("parent")
        return [dict(entry, mask=entry.get("mask"), dq=entry.get("dq")) for entry in layers]

    def _inverted_points(self, sculpted_points):
        """:meth:`invertShape` の頂点の位置(Origの空間)を計算する。シーンは変更しない。

        Args:
            sculpted_points (om2.MPointArray): 現在のポーズで整えた形のオブジェクト空間の頂点。

        Returns:
            list[tuple[float, float, float]]: 頂点番号順の補正形状の位置(cm)。
        """
        dependency = self._dependency_fn()
        geometry_index = oma2.MFnGeometryFilter(self.mnode()).indexForOutputShape(self._geometry_path.node())
        input_plug = dependency.findPlug("input", False).elementByLogicalIndex(geometry_index)
        input_plug = input_plug.child(dependency.attribute("inputGeometry"))
        input_points = om2.MFnMesh(input_plug.asMObject()).getPoints()
        original = cmds.deformableShape(self._geometry_path.fullPathName(), originalGeometry=True) or []
        original = original[0].split(".")[0] if original and original[0] else ""
        if original:
            selection = om2.MSelectionList()
            selection.add(original)
            original_points = om2.MFnMesh(selection.getDagPath(0)).getPoints(om2.MSpace.kObject)
        else:
            original_points = input_points
        geometry = self._plug_matrix(dependency.findPlug("geomMatrix", False))
        geometry_inverse = geometry.inverse()
        envelope = dependency.findPlug("envelope", False).asFloat()
        matrices = dependency.findPlug("matrix", False)
        bind_pre = dependency.findPlug("bindPreMatrix", False)
        logical = [self._skin_fn.indexForInfluenceObject(path) for path in self._skin_fn.influenceObjects()]
        skin_matrices = [
            self._plug_matrix(bind_pre.elementByLogicalIndex(index)) * self._plug_matrix(matrices.elementByLogicalIndex(index)) for index in logical
        ]
        components, count = self._all_points_component_and_count()
        weights, width = self._skin_fn.getWeights(self._geometry_path, components)
        weights = list(weights)
        identity = om2.MMatrix()
        result = []
        for vertex in range(count):
            row = weights[vertex * width : (vertex + 1) * width]
            total = om2.MMatrix([0.0] * 16)
            for weight, matrix in zip(row, skin_matrices):
                if weight:
                    total += matrix * weight
            # skinClusterはgeomMatrixの空間で変形し、出力を元の空間へ戻す。
            deform = geometry * total * geometry_inverse
            deform = identity * (1.0 - envelope) + deform * envelope
            source = input_points[vertex]
            if abs(deform.det4x4()) > 1e-12:
                source = om2.MPoint(sculpted_points[vertex]) * deform.inverse()
            point = original_points[vertex] + (source - input_points[vertex])
            result.append((point.x, point.y, point.z))
        return result

    @staticmethod
    def _plug_matrix(plug):
        """matrix型のアトリビュートの値を読む。値の無い要素は単位マトリクスにする。

        Args:
            plug (om2.MPlug): matrix型のアトリビュートのPlug。

        Returns:
            om2.MMatrix: 値。
        """
        try:
            return om2.MFnMatrixData(plug.asMObject()).matrix()
        except RuntimeError:
            return om2.MMatrix()

    @staticmethod
    def _geometry_skin_uuids(node):
        """形状を変形しているskinClusterのUUIDを集める。

        集め方はDagNode.getSkinClusters(asInfluence=False)と同じ(インフルエンスとしての接続は見ない)。

        Args:
            node (Node): 調べるノード。DAGノードでなければ空になる。

        Returns:
            list[str]: skinClusterのUUIDの文字列。並びはgetSkinClustersと同じ。
        """
        if not isinstance(node, DagNode):
            return []
        return [skin.getUuid() for skin in DagNode.getSkinClusters(node)]

    def _uuid_or_none(self, node):
        """ノードの名前からMayaのUUIDを取得する。

        Args:
            node (str | Node): UUIDを調べるノードの名前、またはNode。

        Returns:
            str | None: ノードのUUID。ノードが無ければNone。

        Raises:
            TypeError: nodeがノードとして扱えない型の場合。
        """
        # 存在しない名前でNode()がエラー通知を出さないよう、先に存在だけを確かめる。
        if isinstance(node, str) and not cmds.objExists(node):
            return None
        try:
            return Node(node).getUuid()
        except RuntimeError:
            return None

    @staticmethod
    def _path_uuid(path):
        """インフルエンスのDAGパスから、名前を使わずにMayaのUUIDを取得する。

        ``_uuid_or_none(path.fullPathName())`` と同じ値を、名前から探し直さずに求める。

        Args:
            path (om2.MDagPath): influenceObjects()のパス。

        Returns:
            str | None: ノードのUUID。パスかノードが無効ならNone。
        """
        if not path.isValid():
            return None
        node = path.node()
        if not om2.MObjectHandle(node).isValid():
            return None
        return om2.MFnDependencyNode(node).uuid().asString()

    @staticmethod
    def _all_points_name(shape):
        """形状のすべての点を表すコンポーネントの名前を返す(skinPercentへ渡すため)。

        Args:
            shape (Node): 変形される形状。

        Returns:
            str: ``vtx[*]``・``cv[*]``・``cv[*][*]``・``pt[*][*][*]`` のどれかを付けた名前。それ以外の型はShapeの名前。
        """
        name = shape._full_name()
        node = shape.mnode()
        if node.hasFn(om2.MFn.kMesh):
            return f"{name}.vtx[*]"
        if node.hasFn(om2.MFn.kNurbsCurve):
            return f"{name}.cv[*]"
        if node.hasFn(om2.MFn.kNurbsSurface):
            return f"{name}.cv[*][*]"
        if node.hasFn(om2.MFn.kLattice):
            return f"{name}.pt[*][*][*]"
        return name

    def _geometry_node(self):
        """オブジェクトを作ったときの、先頭のジオメトリのMObjectを返す。

        Returns:
            om2.MObject: _geometry_pathが指すノード。
        """
        path = self._geometry_path
        return path.node()

    def _geometry_dag_path(self, name):
        """ジオメトリの名前から、shapeまでたどったMDagPathを取得する。

        Args:
            name (str): ジオメトリのノードの名前。

        Returns:
            om2.MDagPath: DAGパス。Transformの名前なら、その下のshapeまでたどったパス。
        """
        # 名前とインスタンスパスの解決は既存Node/DagNodeの経路を共有する。
        path = Node(name).mpath()
        if path.node().hasFn(om2.MFn.kTransform):
            path.extendToShape()
        return path

    def _geometry_view(self, geometry_index):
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
        self._require_valid("形状の指定")
        fn = oma2.MFnGeometryFilter(self.mnode())
        self._require_geometry_index(fn, geometry_index)
        path = fn.getPathAtIndex(geometry_index)
        if path.node() == self._geometry_path.node():
            return self
        # Node.__new__は名前から型を選び直すため通さず、同じ状態を持つ写しを作る。
        view = object.__new__(type(self))
        view.__dict__.update(self.__dict__)
        view._mesh_name = path.fullPathName()
        view._mesh_dag = path
        return view

    def _first_geometry_name(self):
        """skinClusterが変形している先頭のジオメトリの名前を取得する。

        Returns:
            str: skinClusterに登録されている先頭のジオメトリの名前(フルパス)。

        Raises:
            IndexError: ジオメトリが無い場合。
        """
        geometries = oma2.MFnGeometryFilter(self.mnode()).getOutputGeometry()
        if not geometries:
            raise IndexError("このskinClusterに出力ジオメトリがありません")
        return om2.MFnDagNode(geometries[0]).fullPathName()

    def _physical_influence_index(self, joint):
        """登録されているインフルエンスの名前・UUIDと比べて、物理的な番号を取得する。

        Args:
            joint (str): 探すインフルエンスの名前。

        Returns:
            int | None: influenceObjects()のリストの中の位置。UUIDかpartialの名前が一致する候補のうち、
                最初のものの物理的な番号を返し、weights[]の論理番号は返さない。登録されていなければNone。
        """
        return self._physical_influence_indices((joint,), self._skin_fn.influenceObjects())[0]

    def _all_points_component_and_count(self):
        """先頭の形状の独立した頂点/CVのcomponentと、点の数を作る。

        Returns:
            tuple[om2.MObject, int]: 独立した点を含むcomponentと点の数。
        """
        indices = self._weight_point_indices()
        return self._point_component(indices), len(indices)

    def _weight_point_indices(self):
        """ウェイトを持つ独立した点の通し番号を取得する。

        Returns:
            Sequence[int]: Meshは頂点番号、カーブは独立CV番号、曲面はu*全V方向CV数+v。周期曲面では疎になる。

        Raises:
            NotImplementedError: Mesh・NURBS以外の場合。
        """
        path = self._geometry_path
        if path.hasFn(om2.MFn.kMesh):
            return list(range(om2.MFnMesh(path).numVertices))
        if path.hasFn(om2.MFn.kNurbsCurve):
            fn = om2.MFnNurbsCurve(path)
            count = fn.numCVs - fn.degree if fn.form == om2.MFnNurbsCurve.kPeriodic else fn.numCVs
            return list(range(count))
        if path.hasFn(om2.MFn.kNurbsSurface):
            fn = om2.MFnNurbsSurface(path)
            count_u = fn.numCVsInU - fn.degreeInU if fn.formInU == om2.MFnNurbsSurface.kPeriodic else fn.numCVsInU
            count_v = fn.numCVsInV - fn.degreeInV if fn.formInV == om2.MFnNurbsSurface.kPeriodic else fn.numCVsInV
            return [u * fn.numCVsInV + v for u in range(count_u) for v in range(count_v)]
        raise NotImplementedError("スキンウェイトはMeshとNURBSカーブ/サーフェスだけに対応しています")

    def _point_component(self, indices):
        """検査済みの通し番号から形状に対応するOpenMayaコンポーネントを作る。

        Args:
            indices (Iterable[int]): 独立した点の通し番号。

        Returns:
            om2.MObject: 頂点またはCVのコンポーネント。
        """
        if self._geometry_path.hasFn(om2.MFn.kNurbsSurface):
            count_v = om2.MFnNurbsSurface(self._geometry_path).numCVsInV
            fn = om2.MFnDoubleIndexedComponent()
            component = fn.create(om2.MFn.kSurfaceCVComponent)
            fn.addElements([divmod(index, count_v) for index in indices])
            return component
        kind = om2.MFn.kMeshVertComponent if self._geometry_path.hasFn(om2.MFn.kMesh) else om2.MFn.kCurveCVComponent
        fn = om2.MFnSingleIndexedComponent()
        component = fn.create(kind)
        fn.addElements(list(indices))
        return component

    def _cv_indices(self, vertices):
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
        # componentsはnodesを読み込むため、循環importを避けて使用時に読み込む。
        from ..components.component import Component, Components
        from ..components.cv import CV, CVs
        from ..components.surfaceCV import SurfaceCV, SurfaceCVs

        surface = self._geometry_path.hasFn(om2.MFn.kNurbsSurface)
        if surface:
            fn = om2.MFnNurbsSurface(self._geometry_path)
            count_u, count_v = fn.numCVsInU, fn.numCVsInV
            independent_u = count_u - fn.degreeInU if fn.formInU == om2.MFnNurbsSurface.kPeriodic else count_u
            independent_v = count_v - fn.degreeInV if fn.formInV == om2.MFnNurbsSurface.kPeriodic else count_v
            expected = (SurfaceCV, SurfaceCVs)
        else:
            fn = om2.MFnNurbsCurve(self._geometry_path)
            count_u, count_v = fn.numCVs, 1
            independent_u = count_u - fn.degree if fn.form == om2.MFnNurbsCurve.kPeriodic else count_u
            independent_v = 1
            expected = (CV, CVs)
        result = []

        def collect(value):
            """指定順にCV番号をresultへ集める。"""
            if isinstance(value, expected):
                if value.shape.mnode() != self._geometry_path.node():
                    raise ValueError("CVはこのskinClusterの対象の形状(既定は先頭の形状)から指定してください")
                result.extend(value.indices if isinstance(value, Components) else [value.index])
            elif isinstance(value, (Component, Components)):
                raise TypeError("対象形状と同じ種類のCVを指定してください")
            elif isinstance(value, (bool, float)):
                raise TypeError("CVはintの通し番号かCVの参照で指定してください")
            elif isinstance(value, int):
                result.append(value)
            elif isinstance(value, str):
                selection = om2.MSelectionList()
                selection.add(value)
                for item in range(selection.length()):
                    path, component = selection.getComponent(item)
                    expected_type = om2.MFn.kSurfaceCVComponent if surface else om2.MFn.kCurveCVComponent
                    if component.isNull() or component.apiType() != expected_type:
                        raise TypeError("対象形状のCV名を指定してください")
                    if path.node().hasFn(om2.MFn.kTransform):
                        path.extendToShape()
                    if path.node() != self._geometry_path.node():
                        raise ValueError("CVはこのskinClusterの対象の形状(既定は先頭の形状)から指定してください")
                    component_fn = om2.MFnDoubleIndexedComponent(component) if surface else om2.MFnSingleIndexedComponent(component)
                    if component_fn.isComplete:
                        result.extend(self._weight_point_indices())
                    elif surface:
                        result.extend(u * count_v + v for u, v in component_fn.getElements())
                    else:
                        result.extend(component_fn.getElements())
            else:
                try:
                    items = iter(value)
                except TypeError:
                    raise TypeError("CVは番号・参照・名前の並びで指定してください") from None
                for item in items:
                    collect(item)

        collect(vertices)
        resolved, seen = [], set()
        for index in result:
            if not 0 <= index < count_u * count_v:
                raise IndexError(f"CV番号が範囲外です: {index}")
            u, v = divmod(index, count_v)
            # 周期の重複CVの番号は、対応する独立CVの番号へ写す。
            folded = (u % independent_u) * count_v + v % independent_v
            if folded in seen:
                raise ValueError(f"CVが複数回指定されています: {folded}")
            seen.add(folded)
            resolved.append(folded)
        return resolved

    def _require_influences(self, influences):
        """インフルエンスの指定を確かめ、指定した順の物理的な番号へ変える。シーンは変えない。

        Args:
            influences (str | Node | Iterable): インフルエンスの指定。この順で番号を返す。

        Returns:
            list[int]: influenceObjects()の中での物理的な番号。weights[]の論理番号ではない。

        Raises:
            TypeError: 頂点などのコンポーネントやアトリビュートを渡した場合、または入力の型が正しくない場合。
            ValueError: 空・未登録・重複の場合。
        """
        # componentsはnodesを読み込むため、循環importを避けて使う時点で読み込む。
        from ..components.component import Component, Components

        hint = "頂点はcomponents=で渡すか、頂点1つの辞書の形ならcomponent=で渡します"
        items = influences if isinstance(influences, (list, tuple, set)) else (influences,)
        for item in items:
            if isinstance(item, (Component, Components)):
                raise TypeError(f"インフルエンスを指定してください: コンポーネント({type(item).__name__})が渡されました。{hint}")
        names = Object._input_names(influences)
        if not names:
            raise ValueError("インフルエンスを1つ以上指定してください")
        for name in names:
            if "." in name:
                raise TypeError(f"インフルエンスを指定してください: コンポーネントかアトリビュートの名前'{name}'が渡されました。{hint}")
        physical_indices: List[int] = []
        seen = set()
        for name, index in zip(names, self._physical_influence_indices(names, self._skin_fn.influenceObjects())):
            if index is None:
                raise ValueError(f"'{name}'は{self.getName()}のインフルエンスではありません")
            if index in seen:
                raise ValueError(f"インフルエンスが複数回指定されています: '{name}'")
            seen.add(index)
            physical_indices.append(index)
        return physical_indices

    def _requested_point_indices(self, vertices):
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
        if vertices is None:
            return None
        if self._geometry_path.hasFn(om2.MFn.kNurbsCurve) or self._geometry_path.hasFn(om2.MFn.kNurbsSurface):
            return self._cv_indices(vertices)
        # componentsはnodesを読み込むため、循環importを避けて使う時点で読み込む。
        from ..components.component import Component, Components
        from ..components.vertex import Vertex, Vertices

        mesh = self._geometry_node()
        num_vertices = om2.MFnMesh(self._geometry_path).numVertices
        result = []

        def collect(value):
            """単数・範囲・入れ子の頂点指定を番号へ展開してresultへ追加する。"""
            if isinstance(value, Vertices):
                if value.shape.mnode() != mesh:
                    raise ValueError("頂点はこのskinClusterの対象の形状(既定は先頭の形状)のものを指定してください")
                result.extend(value.indices)
            elif isinstance(value, Vertex):
                if value.shape.mnode() != mesh:
                    raise ValueError("頂点はこのskinClusterの対象の形状(既定は先頭の形状)のものを指定してください")
                result.append(value.index)
            elif isinstance(value, (Component, Components)):
                raise TypeError(f"メッシュの頂点を指定してください: {type(value).__name__}")
            elif isinstance(value, (bool, float)):
                raise TypeError(f"頂点番号を指定してください: {type(value).__name__}")
            elif isinstance(value, int):
                result.append(value)
            elif isinstance(value, str):
                result.extend(self._vertex_name_indices(value, mesh, num_vertices))
            else:
                try:
                    iterator = iter(value)
                except TypeError:
                    raise TypeError(f"頂点を指定してください: {type(value).__name__}") from None
                for item in iterator:
                    collect(item)

        collect(vertices)
        seen = set()
        for index in result:
            if not 0 <= index < num_vertices:
                raise IndexError(f"頂点番号が範囲外です: {index}")
            if index in seen:
                raise ValueError(f"頂点が複数回指定されています: {index}")
            seen.add(index)
        return result

    @staticmethod
    def _vertex_name_indices(name, mesh, num_vertices):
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
        if not name:
            raise ValueError("頂点名は空でない文字列で指定してください")
        selection = om2.MSelectionList()
        selection.add(name)
        indices = []
        for item in range(selection.length()):
            path, component = selection.getComponent(item)
            if component.isNull() or component.apiType() != om2.MFn.kMeshVertComponent:
                raise TypeError(f"'mesh.vtx[0]'のようなメッシュの頂点名を指定してください: '{name}'")
            if path.node().hasFn(om2.MFn.kTransform):
                path.extendToShape()
            if path.node() != mesh:
                raise ValueError(f"頂点はこのskinClusterの対象の形状(既定は先頭の形状)のものを指定してください: '{name}'")
            component_fn = om2.MFnSingleIndexedComponent(component)
            indices.extend(range(num_vertices) if component_fn.isComplete else component_fn.getElements())
        return indices

    def _single_point_index(self, vertex):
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
        if vertex is None:
            raise TypeError("頂点を指定してください(Noneは指定できません)")
        indices = self._requested_point_indices(vertex)
        # vertexがNoneでなければ頂点番号のlistが返る。
        assert indices is not None
        if len(indices) != 1:
            raise ValueError(f"頂点を1つだけ指定してください: {len(indices)}個")
        return indices[0]

    def _read_rows(self, vertex_indices, physical_indices):
        """指定頂点・指定influenceのウェイトを、頂点ごとの行として読み取る。

        MFnSkinCluster.getWeightsはcomponentの番号を昇順で返すため、昇順で読んでから指定順へ並べ直す。

        Args:
            vertex_indices (Sequence[int]): 検証済みの頂点番号。重複なし。
            physical_indices (Iterable[int]): influenceObjects()内の物理番号。

        Returns:
            list[list[float]]: vertex_indicesの順の行。各行はphysical_indicesの順。
        """
        physical_indices = list(physical_indices)
        if not vertex_indices or not physical_indices:
            return [[] for _ in vertex_indices]
        ordered = sorted(vertex_indices)
        component = self._point_component(ordered)
        flat = list(self._skin_fn.getWeights(self._geometry_path, component, om2.MIntArray(physical_indices)))
        width = len(physical_indices)
        position = {vertex: i for i, vertex in enumerate(ordered)}
        return [flat[position[vertex] * width : (position[vertex] + 1) * width] for vertex in vertex_indices]

    @staticmethod
    def _influence_locked(path):
        """influenceのlockInfluenceWeightsが有効か調べる。アトリビュートが無い型はFalse。

        Args:
            path (om2.MDagPath): influenceObjects()のパス。

        Returns:
            bool: ロックされている場合True。
        """
        fn = om2.MFnDependencyNode(path.node())
        if not fn.hasAttribute("lockInfluenceWeights"):
            return False
        return fn.findPlug("lockInfluenceWeights", False).asBool()

    @staticmethod
    def _normalize_row(row, vertex, specified, free, locked):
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
        if not all(math.isfinite(value) and value >= 0.0 for value in row):
            raise ValueError(f"頂点{vertex}のウェイトに負の値か有限でない値があるため、正規化できません")
        specified, free = list(specified), list(free)
        budget = 1.0 - sum(row[i] for i in locked)
        if budget < -1e-9:
            raise ValueError(f"頂点{vertex}で、ロックされたインフルエンスのウェイトが1.0を超えています")
        budget = max(budget, 0.0)
        specified_total = sum(row[i] for i in specified)
        free_total = sum(row[i] for i in free)
        if free_total > 0.0 and specified_total <= budget:
            scale = (budget - specified_total) / free_total
            for i in free:
                row[i] *= scale
        elif specified_total > 0.0:
            scale = budget / specified_total
            for i in specified:
                row[i] *= scale
            for i in free:
                row[i] = 0.0
        elif budget > 1e-9:
            raise ValueError(f"頂点{vertex}のウェイトの合計が0のため、正規化できません")

    def _normalized_write(self, values, width, vertex_indices, physical_indices):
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
        paths = self._skin_fn.influenceObjects()
        specified = set(physical_indices)
        others = [i for i in range(len(paths)) if i not in specified]
        locked = [i for i in others if self._influence_locked(paths[i])]
        free = [i for i in others if i not in set(locked)]
        rows = self._read_rows(vertex_indices, range(len(paths)))
        shared = len(values) == width
        results, changed = [], set()
        for position, (vertex, row) in enumerate(zip(vertex_indices, rows)):
            offset = 0 if shared else position * width
            new = list(row)
            for column, index in enumerate(physical_indices):
                new[index] = values[offset + column]
            self._normalize_row(new, vertex, physical_indices, free, locked)
            changed.update(i for i in others if new[i] != row[i])
            results.append(new)
        columns = list(physical_indices) + [i for i in others if i in changed]
        return [row[i] for row in results for i in columns], columns

    def _get_or_bind_copy_destination(self, target, uv_set=None):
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
        node = target if isinstance(target, Node) else Node(target)
        if isinstance(node, SkinCluster):
            if uv_set is not None:
                self._require_copy_uv_set(node._geometry_path, uv_set)
            return node
        description = f"{node.getType()} '{node.getName()}'"
        if not isinstance(node, DagNode) or node.isType("joint"):
            raise TypeError(f"copyWeightsToにはskinClusterかジオメトリを指定してください: {description}")
        skins = DagNode.getSkinClusters(node)
        if len(skins) > 1:
            raise ValueError(f"ジオメトリが複数のskinClusterで変形されています: {description}")
        if skins:
            if uv_set is not None:
                self._require_copy_uv_set(skins[0]._geometry_path, uv_set)
            return skins[0]
        if not self._has_geometry(node.mpath()):
            raise TypeError(f"copyWeightsToにはskinClusterかジオメトリを指定してください: シェイプのない{description}")
        if uv_set is not None:
            path = node.mpath()
            if path.node().hasFn(om2.MFn.kTransform):
                shapes = node.getShape(all=True)
                if len(shapes) != 1:
                    raise ValueError("UV転送先は中間でないShapeが1つのTransformで指定してください")
                path = shapes[0].mpath()
            self._require_copy_uv_set(path, uv_set)
        # cmdsはnodesを参照するため、循環importを避けて関数内で読み込む。
        from ..cmds.bindSkin import bindSkin

        return bindSkin(self.getInfluences(), node, maximumInfluences=self.getMaxInfluences())

    @staticmethod
    def _require_copy_uv_set(path, uv_set):
        """UV転送に使うMeshのUVセットと全フェースへの割り当てを検査する。

        Args:
            path (om2.MDagPath): コピー元または先のShape。
            uv_set (str): UVセット名。

        Raises:
            TypeError: Meshでない場合。
            ValueError: セットが無い、またはUVが割り当てられていないフェースがある場合。
        """
        if not path.node().hasFn(om2.MFn.kMesh):
            raise TypeError("uvSpaceはMesh同士の転送で指定してください")
        mesh_fn = om2.MFnMesh(path)
        if uv_set not in mesh_fn.getUVSetNames():
            raise ValueError(f"UVセットがありません: {path.fullPathName()}.{uv_set}")
        uv_counts, _ = mesh_fn.getAssignedUVs(uv_set)
        vertex_counts, _ = mesh_fn.getVertices()
        if not uv_counts or list(uv_counts) != list(vertex_counts):
            raise ValueError(f"UV転送には全フェースへUVを割り当ててください: {path.fullPathName()}.{uv_set}")

    @staticmethod
    def _has_geometry(path):
        """DAGパスが形状、または直下に中間でない形状を持つTransformか調べる。

        Args:
            path (om2.MDagPath): 調べるパス。

        Returns:
            bool: 形状を持つ場合True。
        """
        if path.node().hasFn(om2.MFn.kShape):
            return True
        for index in range(path.childCount()):
            child = path.child(index)
            if child.hasFn(om2.MFn.kShape) and not om2.MFnDagNode(child).isIntermediateObject:
                return True
        return False

    @staticmethod
    def _require_choice(value, name, choices):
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
        if not isinstance(value, str):
            raise TypeError(f"{name}はstrで指定してください: {type(value).__name__}")
        if value not in choices:
            raise ValueError(f"{name}は{', '.join(choices)}のどれかで指定してください: '{value}'")
        return value

    def _flatten_weight_rows(self, joints, weights):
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
        width = len(self._require_influences(joints))
        flat = []
        for item in weights:
            if isinstance(item, (str, bytes)) or not hasattr(item, "__iter__"):
                raise TypeError(f"各行はウェイトの並びで指定してください: {type(item).__name__}")
            row = list(item)
            if len(row) != width:
                raise ValueError(f"1行あたりウェイトを{width}個指定してください: {len(row)}個")
            flat.extend(row)
        return flat

    def _prepare_weight_values(self, joints, weights, vertices=None, broadcast=False):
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
        physical_indices = self._require_influences(joints)
        if isinstance(weights, (str, bytes)):
            raise TypeError("weightsは数値の並びで指定してください(文字列は指定できません)")
        values = [float(value) for value in weights]
        vertex_indices = self._requested_point_indices(vertices)
        if vertex_indices is None:
            vertex_indices = self._weight_point_indices()
        count, width = len(vertex_indices), len(physical_indices)
        if broadcast:
            if len(values) != width:
                raise ValueError(f"broadcast=Trueにはウェイトをちょうど{width}個(インフルエンスごとに1つ)指定してください: {len(values)}個")
        elif len(values) != count * width:
            if len(values) == width:
                raise ValueError(
                    f"{count}個の頂点 × {width}個のインフルエンスに対して、ウェイトが{width}個渡されました。すべての頂点へ適用するにはbroadcast=True、頂点を選ぶにはcomponents=を指定してください"
                )
            raise ValueError(f"ウェイトの数は「頂点数 × インフルエンス数」({count} x {width} = {count * width})で指定してください: {len(values)}個")
        if not all(math.isfinite(value) for value in values):
            raise ValueError("ウェイトは有限な数値で指定してください")
        return values, width, vertex_indices, physical_indices

    def _set_weight_values_fast(self, values, width, vertex_indices, logical_indices, check=False):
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
        weights_plug = self._dependency_fn().findPlug("weightList", False)
        # 全要素が同じweightsアトリビュートなので、書込み可否と範囲の定義を読むfunction setは
        # 1つを共有する。ロック・入力接続は要素ごと、親側(weightList[v].weightsより上)は
        # 頂点ごとに毎回調べる。拒否する要素ではrequire_writable()を呼び、従来と同じ例外を送出する。
        attribute_fn = range_fn = None
        attribute_writable = has_limits = True
        shared = len(values) == width
        # 確かめる指定が無く、範囲の定義も無ければ、要素ごとの確認を通さない(頂点数×インフルエンス数のPlugを作らずに済む)。
        weights_attribute = self._dependency_fn().attribute("weights")
        limited = weights_attribute.hasFn(om2.MFn.kNumericAttribute)
        if limited:
            limits_fn = om2.MFnNumericAttribute(weights_attribute)
            limited = limits_fn.hasMin() or limits_fn.hasMax()
        for position, vertex in enumerate(vertex_indices) if check or limited else ():
            row = weights_plug.elementByLogicalIndex(vertex).child(0)
            row_blocked = check and self._plug_chain_blocked(row)
            offset = 0 if shared else position * width
            for column, index in enumerate(logical_indices):
                plug = row.elementByLogicalIndex(index)
                if attribute_fn is None:
                    attribute = plug.attribute()
                    attribute_fn = om2.MFnAttribute(attribute)
                    attribute_writable = attribute_fn.writable
                    if attribute.hasFn(om2.MFn.kNumericAttribute):
                        range_fn = om2.MFnNumericAttribute(attribute)
                        has_limits = range_fn.hasMin() or range_fn.hasMax()
                if check and (row_blocked or plug.isLocked or plug.isDestination or not attribute_writable):
                    require_writable(plug, attribute_fn)
                if has_limits:
                    require_range(plug, values[offset + column], range_fn)
        count = len(vertex_indices)
        if not count or not width:
            return
        skin_fn = self._skin_fn
        physical = {skin_fn.indexForInfluenceObject(path): index for index, path in enumerate(skin_fn.influenceObjects())}
        mesh_path = self._geometry_path
        if (
            mesh_path is not None
            and mesh_path.hasFn(om2.MFn.kMesh)
            and all(index in physical for index in logical_indices)
            and len(set(logical_indices)) == width
            and len(set(vertex_indices)) == count
        ):
            # normalize=Falseなら指定した列の生値だけを書き、ほかの列を再配分しない。
            component_fn = om2.MFnSingleIndexedComponent()
            component = component_fn.create(om2.MFn.kMeshVertComponent)
            component_fn.addElements(om2.MIntArray(list(vertex_indices)))
            # コンポーネントは番号の昇順に並ぶため、値も頂点番号の昇順に並べ替える。
            order = sorted(range(count), key=vertex_indices.__getitem__)
            if shared:
                flat = values * count
            elif order == list(range(count)):
                flat = values
            else:
                flat = [value for position in order for value in values[position * width : (position + 1) * width]]
            # normalizeWeightsが1(interactive)だと、normalize=Falseでも合計が1になるよう書き換えられる。
            # 書く間だけ0(none)にして、生の値のまま書く。変えられないときは1値ずつ書く。
            mode_plug = self._dependency_fn().findPlug("normalizeWeights", False)
            mode = mode_plug.asInt()
            if mode != 1 or not (mode_plug.isLocked or mode_plug.isDestination):
                if mode == 1:
                    mode_plug.setInt(0)
                try:
                    skin_fn.setWeights(mesh_path, component, om2.MIntArray([physical[index] for index in logical_indices]), om2.MDoubleArray(flat), False)
                finally:
                    if mode == 1:
                        mode_plug.setInt(mode)
                return
        for position, vertex in enumerate(vertex_indices):
            row = weights_plug.elementByLogicalIndex(vertex).child(0)
            offset = 0 if shared else position * width
            for column, index in enumerate(logical_indices):
                row.elementByLogicalIndex(index).setDouble(values[offset + column])

    def _require_weight_plugs_writable(self, vertex_indices, logical_indices):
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
        weights_plug = self._dependency_fn().findPlug("weightList", False)
        for vertex in vertex_indices:
            row = weights_plug.elementByLogicalIndex(vertex).child(0)
            row_blocked = self._plug_chain_blocked(row)
            for index in logical_indices:
                plug = row.elementByLogicalIndex(index)
                if row_blocked or plug.isLocked or plug.isDestination:
                    require_writable(plug)

    @staticmethod
    def _plug_chain_blocked(plug):
        """Plugと、その親・マルチアトリビュート側のどこかに、ロックか入力の接続があるかを調べる。

        :func:`mlib.core.fastWrite.require_writable` が要素から親へたどって行う判定を、
        同じ頂点の要素どうしで使い回すために使う。例外は出さず、書き込めないアトリビュートかどうかも判定しない。

        Args:
            plug (om2.MPlug): 調べ始めるPlug。weightList[v].weightsのようなマルチアトリビュートのPlug。

        Returns:
            bool: どこかがロックされているか、入力の接続を持っていればTrue。
        """
        current = plug
        while True:
            if current.isLocked or current.isDestination:
                return True
            if current.isChild:
                current = current.parent()
            elif current.isElement:
                current = current.array()
            else:
                return False

    def _set_weight_values_cmds(self, values, width, vertex_indices, logical_indices, check=False):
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
        if check:
            self._require_weight_plugs_writable(vertex_indices, logical_indices)
        name = self._full_name()
        runs = self._consecutive_runs(logical_indices)
        shared = len(values) == width
        for position, vertex in enumerate(vertex_indices):
            offset = 0 if shared else position * width
            prefix = f"{name}.weightList[{vertex}].weights"
            for column, first, count in runs:
                start = offset + column
                if count == 1:
                    set_attr(f"{prefix}[{first}]", values[start])
                    continue
                row = values[start : start + count]
                try:
                    set_attr(f"{prefix}[{first}:{first + count - 1}]", *row)
                except RuntimeError:
                    # 範囲指定は失敗時に何も書かないため、要素ごとに書き直して
                    # 拒否された要素までの部分更新とエラーを従来と揃える。
                    for element, value in enumerate(row):
                        set_attr(f"{prefix}[{first + element}]", value)

    @staticmethod
    def _consecutive_runs(logical_indices):
        """指定順の論理番号を、1ずつ増える連続した区間へ分ける。

        Args:
            logical_indices (Sequence[int]): weights[]の論理番号。指定influence順。

        Returns:
            list[tuple[int, int, int]]: 区間ごとの、指定列での開始位置・先頭の論理番号・要素数。
                例えば[0, 1, 3, 2]は[(0, 0, 2), (2, 3, 1), (3, 2, 1)]。
        """
        runs = []
        for column, index in enumerate(logical_indices):
            if runs:
                start, first, count = runs[-1]
                if index == first + count:
                    runs[-1] = (start, first, count + 1)
                    continue
            runs.append((column, index, 1))
        return runs

    def _physical_influence_indices(self, requested_influences, available_influences):
        """インフルエンスの名前を物理的な番号へ変える。

        1回の操作の中では、UUIDと名前の検索表を作り直さずに使い回す。

        Args:
            requested_influences (Iterable[str]): インフルエンスの名前。この順で番号を返す。
            available_influences (om2.MDagPathArray): 操作を始めたときのインフルエンスの並び。

        Returns:
            list[int | None]: 入力の順の物理的な番号。登録されていなければNone。
                同じUUIDに複数のパスがある場合は、1つずつ探していた以前の方法と同じく先頭のものを選ぶ。
        """
        requested_influences = list(requested_influences)
        if not requested_influences:
            return []
        if len(requested_influences) == 1:
            # 単数指定では検索表全体を構築せず、一致した時点で終了する。
            joint = requested_influences[0]
            uuid = self._uuid_or_none(joint)
            for index, path in enumerate(available_influences):
                if (uuid and self._path_uuid(path) == uuid) or path.partialPathName() == joint:
                    return [index]
            return [None]
        by_uuid, by_name = {}, {}
        for index, path in enumerate(available_influences):
            uuid = self._path_uuid(path)
            if uuid:
                by_uuid.setdefault(uuid, index)
            by_name.setdefault(path.partialPathName(), index)
        result = []
        for joint in requested_influences:
            candidates = (by_uuid.get(self._uuid_or_none(joint)), by_name.get(joint))
            result.append(min((i for i in candidates if i is not None), default=None))
        return result

    def _rewrite_rows(self, vertices, change, fast, check):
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
        vertex_indices = self._requested_point_indices(vertices)
        if vertex_indices is None:
            vertex_indices = self._weight_point_indices()
        paths = self._skin_fn.influenceObjects()
        locked = {i for i, path in enumerate(paths) if self._influence_locked(path)}
        free = [i for i in range(len(paths)) if i not in locked]
        rows = self._read_rows(vertex_indices, range(len(paths)))
        edited = []
        for vertex, row in zip(vertex_indices, rows):
            new = change(list(row), vertex, free, locked)
            if new is not None:
                edited.append((vertex, row, new))
        self._write_changed_rows(paths, list(range(len(paths))), edited, fast, check)

    def _write_changed_rows(self, paths, physical, edited, fast, check):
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
        changed = set()
        vertices, rows = [], []
        for vertex, row, new in edited:
            columns = [c for c in range(len(physical)) if abs(new[c] - row[c]) > 1e-12]
            if columns:
                changed.update(columns)
                vertices.append(vertex)
                rows.append(new)
        if not vertices:
            return
        columns = sorted(changed)
        values = [row[c] for row in rows for c in columns]
        logical = [self._skin_fn.indexForInfluenceObject(paths[physical[c]]) for c in columns]
        if fast:
            self._set_weight_values_fast(values, len(columns), vertices, logical, check)
        else:
            self._set_weight_values_cmds(values, len(columns), vertices, logical, check)

    def _transfer_rows(self, pairs, vertex_indices, add, fast, check=False):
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
        if not pairs:
            return
        paths = self._skin_fn.influenceObjects()
        index_of = {paths[i].fullPathName(): i for i in range(len(paths))}
        for name in sorted({name for pair in pairs for name in pair}):
            if self._influence_locked(paths[index_of[name]]):
                raise RuntimeError(f"ロックしたインフルエンスのウェイトは移せません: {name}")
        physical = sorted({index_of[name] for pair in pairs for name in pair})
        column_of = {index: c for c, index in enumerate(physical)}
        if vertex_indices is None:
            vertex_indices = self._weight_point_indices()
        if check:
            self._require_skin_unlocked("weightList")
        else:
            require_editable(self.mnode())
        edited = []
        for vertex, row in zip(vertex_indices, self._read_rows(vertex_indices, physical)):
            new = list(row)
            for source, target in pairs:
                s, d = column_of[index_of[source]], column_of[index_of[target]]
                if new[s] == 0.0:
                    continue
                new[d] = new[d] + new[s] if add else new[s]
                new[s] = 0.0
            edited.append((vertex, row, new))
        self._write_changed_rows(paths, physical, edited, fast, check)

    def _transfer_weights_fast(self, pairs, check):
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
        if len(self._skin_fn.getOutputGeometry()) != 1:
            raise NotImplementedError("fastのウェイト転送は、ジオメトリが1つの場合だけに対応しています")
        names, values = self._editable_weights(check=check)
        ids = [node.getUuid() for node in self.getInfluences()]
        width = len(names)
        indices = [(ids.index(Node(source).getUuid()), ids.index(Node(target).getUuid())) for source, target in pairs]
        normalize = self.getPlug("normalizeWeights").get() == 1
        for source, target in indices:
            for offset in range(0, len(values), width):
                if values[offset + source] <= 0:
                    continue
                # MayaのtransformMoveWeightsは、移し先の今の値へ足さず、
                # 移し元の値で置き換えてから正規化する。通常の経路と同じ結果にする。
                values[offset + target] = values[offset + source]
                values[offset + source] = 0.0
                if normalize:
                    total = sum(values[offset : offset + width])
                    if total > 0:
                        values[offset : offset + width] = [v / total for v in values[offset : offset + width]]
        self.setWeights(names, values, fast=True, check=check)

    def _transfer_pair(self, source_joint, target_joint):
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
        cmds.skinCluster(self.getName(), edit=True, selectInfluenceVerts=source_joint)
        selection = om2.MGlobal.getActiveSelectionList()
        has_vertices = False
        for index in range(selection.length()):
            try:
                _dag_path, component = selection.getComponent(index)
            except RuntimeError:
                # DAGでない要素(インフルエンスでないノードなど)はコンポーネントを持たない。
                continue
            if not component.isNull():
                has_vertices = True
                break
        if has_vertices:
            cmds.skinPercent(self.getName(), transformMoveWeights=[source_joint, target_joint])

    def _influence_removal_target(self, joint, transfer_to_parent=True, *, repair=False):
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
        _require_bool(transfer_to_parent, "transferToParent")
        _require_bool(repair, "repair")
        source = joint if isinstance(joint, Node) else Node(joint)
        if not source.isValid() or not self.hasInfluence(source._full_name()):
            raise ValueError("ジョイントはこのskinClusterのインフルエンスではありません")
        if len(self.getInfluences()) <= 1:
            raise ValueError("最後のインフルエンスは削除できません")
        target = source.getTransferTarget(self) if transfer_to_parent and isinstance(source, Joint) else None
        target = target.getName() if target is not None else None
        if repair:
            if target is not None:
                # 既存の祖先移送は先頭mesh専用。未対応形状の拒否を修復より前に行う。
                om2.MFnMesh(self._geometry_path)
            self._weight_cleanup_plan(check_layers=False)
        return source, target

    def _influence_removal_plans(self, nodes, transfer_to_parent=True, *, repair=False):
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
        plans = [self._influence_removal_target(node, transfer_to_parent, repair=repair) for node in nodes]
        pairs = [plan for plan in plans if plan[1] is not None]
        snapshot = self._require_transferable(pairs) if pairs and not repair else None
        depth = {plan[0].getUuid(): plan[0].getDepth() if isinstance(plan[0], Joint) else 0 for plan in plans}
        return sorted(plans, key=lambda plan: depth[plan[0].getUuid()], reverse=True), snapshot

    def _apply_influence_removals(self, plans, snapshot, *, repair=False, fast=False, deleting=False):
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
        if repair:
            self._remove_weight_elements(self._weight_cleanup_plan(check_layers=False)[0], fast=fast)
            snapshot = None
        paths = self._skin_fn.influenceObjects()
        physical = {self._path_uuid(path): index for index, path in enumerate(paths)}
        logical = [self._skin_fn.indexForInfluenceObject(path) for path in paths]
        follow = {physical[source.getUuid()]: None if target is None else physical[self._uuid_or_none(target)] for source, target in plans}
        moves = {}
        for source, direct_target in follow.items():
            target = direct_target
            while follow.get(target) is not None:
                target = follow[target]
            if target is not None:
                moves[source] = target
        with self._without_undo(fast):
            layered = _move_layer_weights(
                self.getName(),
                {logical[source]: logical[target] for source, target in moves.items()},
                [logical[source] for source, target in follow.items() if target is None],
                [logical[index] for index in range(len(paths)) if index not in follow],
                self._all_points_component_and_count()[1],
                fast=fast,
            )
            if moves and not layered:
                self._move_weights(moves, logical, snapshot, fast=fast)
            # 値が残る列を一括で外すと再配分の結果が変わるため、0にした列だけをまとめる。
            emptied = [source._full_name() for source, target in plans if target is not None]
            if emptied and not deleting:
                cmds.skinCluster(self.getName(), edit=True, removeInfluence=emptied)
            for source, target in plans:
                if target is None:
                    cmds.skinCluster(self.getName(), edit=True, removeInfluence=source._full_name())

    @contextmanager
    def _without_undo(self, enabled):
        """enabledのとき、処理をUndoへ記録しない。キューは消さない。

        Args:
            enabled (bool): TrueならUndoの記録を止める。Falseなら何もしない。

        Yields:
            None: 値を渡さない。
        """
        if not enabled:
            yield
            return
        state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(stateWithoutFlush=False)
        try:
            yield
        finally:
            cmds.undoInfo(stateWithoutFlush=state)

    def _move_weights(self, moves, logical, snapshot, *, fast=False):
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
        if snapshot is None:
            columns = sorted(set(moves).union(moves.values()))
            values = list(self._skin_fn.getWeights(self._geometry_path, self._all_points_component_and_count()[0], om2.MIntArray(columns)))
        else:
            columns, values = snapshot
        width = len(columns)
        position = {index: offset for offset, index in enumerate(columns)}
        entries = {}
        for source, target in moves.items():
            offset = position[target]
            for vertex, value in enumerate(values[position[source] :: width]):
                if value != 0.0:
                    entries[(vertex, logical[source])] = 0.0
                    values[vertex * width + offset] += value
                    entries[(vertex, logical[target])] = values[vertex * width + offset]
        self._write_weight_entries(sorted(entries.items()), fast=fast)

    def _write_weight_entries(self, entries, *, fast=False):
        """頂点と論理番号で指定した要素へ、生のウェイト値を書き込む。

        Args:
            entries (list[tuple[tuple[int, int], float]]): 頂点と論理番号の順に並べた((頂点, 論理番号), 値)の列。
            fast (bool): Trueなら全要素を検査してからOpenMayaで書き込み、Undoへ記録しない。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: 要素がロック・入力接続されている、またはMayaが設定を拒否した場合。
        """
        if not fast:
            for vertex, group in groupby(entries, key=lambda entry: entry[0][0]):
                items = list(group)
                self._set_weight_values_cmds([value for _, value in items], len(items), [vertex], [key[1] for key, _ in items])
            return
        weight_list = self._dependency_fn().findPlug("weightList", False)
        attribute_fn = None
        edits = []
        for vertex, items in groupby(entries, key=lambda entry: entry[0][0]):
            row = weight_list.elementByLogicalIndex(vertex).child(0)
            row_blocked = self._plug_chain_blocked(row)
            for (_, index), value in items:
                plug = row.elementByLogicalIndex(index)
                if attribute_fn is None:
                    attribute_fn = om2.MFnAttribute(plug.attribute())
                if row_blocked or plug.isLocked or plug.isDestination:
                    require_writable(plug, attribute_fn)
                edits.append((plug, value))
        for plug, value in edits:
            plug.setDouble(value)

    def _remove_weight_elements(self, elements, *, fast=False):
        """検査済みのウェイト要素を除去する。

        Args:
            elements (list[om2.MPlug]): 除去する要素。
            fast (bool): TrueならUndoなしのOpenMaya更新。

        Returns:
            None: 値を返さない。
        """
        if fast:
            modifier = om2.MDGModifier()
            for plug in elements:
                modifier.removeMultiInstance(plug, False)
            if elements:
                modifier.doIt()
            return
        names = [plug.name() for plug in elements]
        for name in names:
            cmds.removeMultiInstance(name, b=False)

    def _require_transferable(self, pairs):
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
        sources = {self._require_influences(source._full_name())[0] for source, _ in pairs}
        columns = sorted(sources.union(self._require_influences(target)[0] for _, target in pairs))
        component, _count = self._all_points_component_and_count()
        values = list(self._skin_fn.getWeights(self._geometry_path, component, om2.MIntArray(columns)))
        # 非有限値は総和へ伝わるため、全要素を個別に調べず総和と最小値で判定する。
        if not math.isfinite(sum(values)) or (values and min(values) < 0):
            raise ValueError("ウェイトは0以上の有限な数値で指定してください")
        weight_list = self.getPlug("weightList").mplug()
        if weight_list.isLocked or weight_list.isDestination:
            raise RuntimeError("ウェイトがロックされているか、接続されています")
        influences = self._skin_fn.influenceObjects()
        logical = [self._skin_fn.indexForInfluenceObject(influences[index]) for index in columns]
        width = len(columns)
        touched = set()
        for position, index in enumerate(columns):
            if index in sources:
                touched.update(vertex for vertex, value in enumerate(values[position::width]) if value != 0.0)
        for vertex in touched:
            element = weight_list.elementByLogicalIndex(vertex)
            row = element.child(0)
            existing = set(row.getExistingArrayAttributeIndices())
            for plug in [element, row] + [row.elementByLogicalIndex(index) for index in logical if index in existing]:
                if plug.isLocked or plug.isDestination:
                    raise RuntimeError(f"ウェイトのマルチアトリビュートの要素がロックされているか、接続されています: {plug.name()}")
        return columns, values

    def _editable_weights(self, *, check=True):
        """先頭の形状のすべてのインフルエンスの値を取得する。ロックしたインフルエンス・レイヤー・ウェイトのロックと接続(check=Trueのとき)があれば拒否する。

        Args:
            check (bool): Falseなら ``weightList`` とその要素のロック・入力の接続を確かめない。

        Returns:
            tuple[list[str], list[float]]: 物理順のインフルエンス名と、頂点の順×インフルエンスの順で1列に並べた値。

        Raises:
            ValueError: インフルエンスが無い場合、または負の値・有限でない値がある場合。
            RuntimeError: ロックしたインフルエンス・レイヤーがある場合、またはcheck=Trueでウェイトがロック・入力接続されている場合。
        """
        names, _ = self._editable_weight_list(check=check)
        weights = list(self.getWeights(names))
        if any(not math.isfinite(v) or v < 0 for v in weights):
            raise ValueError("ウェイトは0以上の有限な数値で指定してください")
        return names, weights

    def _require_skin_unlocked(self, *attributes):
        """Mayaのコマンドを呼ぶ前に、skinClusterと書き込む先のアトリビュートのロックを確かめる。

        skinClusterのコマンドとcopySkinWeightsには、ノードやアトリビュートのロックを見ずに書くものがあるため使う。

        Args:
            *attributes (str): ロックを確かめるアトリビュートの名前。その上と、すでにある要素・子も調べる。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: skinClusterがロックされているかリファレンスの場合、またはアトリビュートがロックされている場合。
        """
        require_editable(self.mnode())
        dependency = self._dependency_fn()
        for attribute in attributes:
            require_unlocked(dependency.findPlug(attribute, False))

    def _editable_weight_list(self, *, check_layers=True, check=True):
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
        if check_layers:
            self._raise_if_layers()
        names = [node.getName() for node in self._require_unlocked_influences()]
        if not names:
            raise ValueError("インフルエンスがありません")
        weight_list = self.getPlug("weightList").mplug()
        if check:
            if weight_list.isLocked or weight_list.isDestination:
                raise RuntimeError("ウェイトがロックされているか、接続されています")
            require_unlocked(weight_list, connected=True)
        return names, weight_list

    def _require_unlocked_influences(self):
        """lockInfluenceWeightsが有効なinfluenceを拒否する。

        Returns:
            list[Node]: 物理順のinfluence。

        Raises:
            RuntimeError: ロックされたinfluenceがある場合。
        """
        influences = self.getInfluences()
        for node in influences:
            if node.hasAttr("lockInfluenceWeights") and node.getPlug("lockInfluenceWeights").get():
                raise RuntimeError(f"インフルエンスがロックされています: {node.getName()}")
        return influences

    def _weight_cleanup_plan(self, *, check_layers=True, check=True):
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
        _, weight_list = self._editable_weight_list(check_layers=check_layers, check=check)
        registered = {self._skin_fn.indexForInfluenceObject(path) for path in self._skin_fn.influenceObjects()}
        elements, used = [], set()
        for vertex in weight_list.getExistingArrayAttributeIndices():
            row = weight_list.elementByLogicalIndex(vertex).child(0)
            for index in row.getExistingArrayAttributeIndices():
                plug = row.elementByLogicalIndex(index)
                value = plug.asDouble()
                if index not in registered or not math.isfinite(value) or value < 0:
                    if plug.isConnected:
                        raise RuntimeError(f"不正なウェイトが接続されています: {plug.name()}")
                    elements.append(plug)
                elif value > 0:
                    used.add(index)
        return elements, used

    def _normalized_weights(self, ndigits=None, limit=None, *, check=True):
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
        if ndigits is not None:
            if type(ndigits) is not int:
                raise TypeError(f"ndigitsは整数かNoneで指定してください: {type(ndigits).__name__}")
            if not 0 <= ndigits <= 15:
                raise ValueError(f"ndigitsは0〜15で指定してください: {ndigits}")
        names, weights = self._editable_weights(check=check)
        width, result = len(names), []
        with localcontext() as context:
            context.prec = 64
            for start in range(0, len(weights), width):
                row = [Decimal(str(v)) for v in weights[start : start + width]]
                if limit is not None:
                    keep = set(sorted(range(width), key=lambda i: (-row[i], i))[:limit])
                    row = [v if i in keep else Decimal(0) for i, v in enumerate(row)]
                total = sum(row)
                if not total:
                    raise ValueError(f"頂点{start // width}のウェイトの合計が0のため、正規化できません")
                row = [v / total for v in row]
                if ndigits is not None:
                    scale = 10**ndigits
                    scaled = [v * scale for v in row]
                    ticks = [int(v.to_integral_value(rounding=ROUND_FLOOR)) for v in scaled]
                    remaining = scale - sum(ticks)
                    order = sorted(range(width), key=lambda i: (-(scaled[i] - ticks[i]), i))
                    for i in order[:remaining]:
                        ticks[i] += 1
                    row = [Decimal(v) / scale for v in ticks]
                result.extend(float(v) for v in row)
        return names, result

    def _has_layer_plugs(self):
        """スキニングのレイヤーに関係するノードがつながっているかを判定する。

        Returns:
            bool: つながっているノードの名前か型名に、レイヤーを見分けるための文字列が含まれていればTrue。
                標準Skin ToolsのAPIが使える場合は、レイヤーを全削除した空のデータノードを除く。
        """
        # ノード名・型だけが必要。genericアトリビュートを含む接続のPlug生成は避ける。
        fn = self._dependency_fn()
        connected = {om2.MObjectHandle(other.node()).hashCode(): other.node() for plug in fn.getConnections() for other in plug.connectedTo(True, True)}
        for obj in connected.values():
            other_fn = om2.MFnDependencyNode(obj)
            node_name = other_fn.name().lower()
            node_type = other_fn.typeName.lower()
            if node_type == "ngst2skinlayerdata":
                api = self._ngskin_api()
                if api is not None and not api.Layers(self._full_name()).list():
                    continue
            if any(token in node_name or token in node_type for token in self._LAYER_TOKENS):
                return True
        return False

    def _raise_if_layers(self):
        """スキニングのレイヤーが見つかったら、安全のために処理を止める。

        Returns:
            None: 値を返さない。

        Raises:
            RuntimeError: _has_layer_plugs()がTrueの場合。
        """
        if self._has_layer_plugs():
            raise RuntimeError("スキニングのレイヤーがある間は実行できません")


class SkinClusters(Nodes):
    """複数のSkinClusterをまとめて持つクラス。重複を除き、入れた順に持つ。

    Examples:
        >>> skins = mlib.ls(type="skinCluster")
        >>> skins.pruneWeights(0.01)
        >>> skins.getInfluences()
    """

    item_class = SkinCluster
