# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""デフォーマー(delta mush・clusterなど)による変形を、スキンのウェイトへ焼き込む(``cmds.bakeDeformer`` 相当)。"""

import maya.cmds as cmds
from ..core.object import Object
from ..decorator import _pick_alias, undoChunk
from ..util import _UNSET
from mlib.nodes.joint import Joint
from mlib.nodes.node import Node
from mlib.nodes.skinCluster import SkinCluster

_REJECTED_FLAGS: frozenset

def bakeDeformer(sourceMesh: Node | str, sourceSkeleton: Joint | str, *, destinationMesh: Node | str | None = ..., destinationSkeleton: Joint | str | None = ..., maxInfluences: int = ..., mi: int = ..., **kwargs: object) -> SkinCluster:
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
    ...
