"""デフォーマー(delta mush・clusterなど)による変形を、スキンのウェイトへ焼き込む(``cmds.bakeDeformer`` 相当)。"""

import maya.cmds as cmds

from ..core.object import Object
from ..decorator import _pick_alias, undoChunk
from ..util import _UNSET

#: ``**kwargs`` では受け付けないフラグ。形状・スケルトンの指定は名前の違う専用引数(source・skeleton・
#: destination・destinationSkeleton)で受け、query・editは作成専用のため受け付けない。
_REJECTED_FLAGS = frozenset(("srcMeshName", "sm", "srcSkeletonName", "ss", "dstMeshName", "dm", "dstSkeletonName", "ds", "query", "q", "edit", "e"))


def bakeDeformer(sourceMesh, sourceSkeleton, *, destinationMesh=None, destinationSkeleton=None, maxInfluences=_UNSET, mi=_UNSET, **kwargs):
    """元の形状の変形を、変形先の形状のskinClusterのウェイトへ焼き込む。

    MayaのBake Deformers to Skin Weightsと同じく ``cmds.bakeDeformer`` を使い、ジョイントを動かしたときの変形を
    元の形状で測って、変形先の形状のskinClusterのウェイトにする。
    選択状態は使わない。変形先がすでにバインドされていれば、そのskinClusterのウェイトを書き換える。
    変形先にskinClusterが無ければ、Mayaが新しく作ってバインドする(そのため、skinClusterが無いことは例外にならない)。
    fast引数は無い(OpenMayaに同じ機能が無いため)。Undoが有効なら1回で戻せる。

    Args:
        sourceMesh (Node | str): 変形を測る元の形状(またはそのtransform)。デフォーマーで変形していること。
        sourceSkeleton (Joint | str): 元の形状を動かすスケルトンの、ルートのjoint。
        destinationMesh (Node | str | None): ウェイトを焼き込む形状。NoneならsourceMeshそのものに焼き込む。
            このとき元のデフォーマーを取り除き、skinClusterだけで変形する形にする。既定はNone。
        destinationSkeleton (Joint | str | None): 変形先のスケルトンのルート。NoneならsourceSkeletonと同じ。既定はNone。
        maxInfluences (int): 1つの頂点に影響するインフルエンスの最大数。正の整数。既定は4。
        mi (int): maxInfluencesの短縮名。maxInfluencesと同時には指定できない。
        **kwargs (object): ``cmds.bakeDeformer`` のそのほかのフラグ。長い名前・短い名前のどちらでもよい。
            使えるのは ``influences``・``pruneWeights``・``smoothWeights``・``hierarchy``・
            ``customRangeOfMotion``・``bakeRangeOfMotion``・``colorizeSkeleton``。
            ``srcMeshName``・``srcSkeletonName``・``dstMeshName``・``dstSkeletonName`` (と短縮名)は
            専用の引数で指定するため受け付けない。query・editも受け付けない。

    Returns:
        SkinCluster: 変形先の形状のskinCluster。

    Raises:
        TypeError: maxInfluencesと短縮名 ``mi`` を同時に指定した場合、または ``**kwargs`` で受け付けない
            フラグを渡した場合。
        ValueError: maxInfluencesが正の整数でない場合。
        RuntimeError: 名前からノードが見つからない場合、またはMayaが焼き込みを拒否した場合。

    Examples:
        >>> import mlib
        >>> target = cmds.duplicate("pCylinder1", name="pCylinder1_bake")[0]
        >>> mush = cmds.deltaMush("pCylinder1")
        >>> skin = mlib.bakeDeformer("pCylinder1", "joint1", destinationMesh=target, maxInfluences=4)
    """
    # nodesはcmdsを参照するため、循環importを避けて関数内で読み込む。
    from ..nodes.node import Node
    from ..nodes.skinCluster import SkinCluster

    maxInfluences = _pick_alias(maxInfluences, mi, "maxInfluences", "mi", default=4)
    rejected = sorted(_REJECTED_FLAGS.intersection(kwargs))
    if rejected:
        raise TypeError(f"bakeDeformerは次の引数を受け付けません: {', '.join(rejected)}")
    if isinstance(maxInfluences, bool) or not isinstance(maxInfluences, int) or maxInfluences < 1:
        raise ValueError("maxInfluencesは正のintで指定してください")
    source_node = Node(Object._input_name(sourceMesh))
    target = source_node if destinationMesh is None else Node(Object._input_name(destinationMesh))
    root = Node(Object._input_name(sourceSkeleton))
    target_root = root if destinationSkeleton is None else Node(Object._input_name(destinationSkeleton))
    with undoChunk("mlibBakeDeformer"):
        cmds.bakeDeformer(
            srcMeshName=source_node._full_name(),
            srcSkeletonName=root._full_name(),
            dstMeshName=target._full_name(),
            dstSkeletonName=target_root._full_name(),
            maxInfluences=maxInfluences,
            **kwargs,
        )
    # 結果の照会はUndoのまとまりの外で行う(中で行うとRedoでウェイトが焼き込み前の値になる)。
    skins = cmds.ls(cmds.listHistory(target._full_name()) or [], type="skinCluster")
    if not skins:
        raise RuntimeError(f"bakeDeformerがskinClusterを作成できませんでした: {target._full_name()}")
    return SkinCluster(skins[0])
