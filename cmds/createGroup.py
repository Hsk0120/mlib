"""子を入れたグループ(空のtransform)を作り、Transformを返す(``cmds.group`` 相当)。"""

import maya.cmds as cmds

from ..core.shapeBuild import require_name, resolve_parent
from ..decorator import _pick_alias, _require_bool, preservedSelection, undoTransaction
from ..util import _UNSET


def createGroup(nodes=None, *, name=_UNSET, n=_UNSET, parent=None, world=_UNSET, w=_UNSET):
    """子を入れたグループを作り、グループのTransformを返す。

    - nodesを省略したときは、ワールド(またはparent)の直下に空のグループを作る(``cmds.group(empty=True)``)。
    - nodesを渡し、parentもworldも指定しなければ、Mayaと同じく子に共通する親の下に作る。

    子はワールドでの姿勢を保ったまま移し、グループのピボットはMayaと同じく、子のバウンディングボックスの中心に置く。
    現在の選択は変えない。fast引数は無い(OpenMayaで作っても効果がほぼ無いため)。Undoが有効なら1回で戻せる。
    name・worldは ``cmds.group`` と同じ短縮名 ``n``・``w`` でも指定できる(長い名前と短縮名は同時に指定できない)。
    parentの短縮名は無い。

    Args:
        nodes (Iterable[Node | str] | Node | str | None): グループに入れるtransform。1つならそのまま渡せる。Noneと空の並びは空のグループ。既定はNone。
        name (str | None): グループに付けたい名前。NoneならMayaの既定の名前(``group1`` など)。既定はNone。
        n (str | None): nameの短縮名。nameと同時には指定できない。
        parent (Node | str | None): グループの親のtransform。Noneなら指定しない。既定はNone。
        world (bool): Trueならワールド直下に作る。parentとは同時に指定できない。既定はFalse。
        w (bool): worldの短縮名。worldと同時には指定できない。

    Returns:
        Transform: 作ったグループ。

    Raises:
        TypeError: 長い名前と短縮名を同時に指定した場合、nameが文字列でもNoneでもない場合、
            worldがboolでない場合、nodesの要素やparentがtransformでない場合、または対応していない型の場合。
        ValueError: nameが空文字列か ``|`` を含む場合、parentとworld=Trueを同時に指定した場合、
            または同じ子を2回渡した場合。
        RuntimeError: 子や親が名前から見つからないか無効な場合や、親が子の子孫の場合など、
            Mayaが作成を拒否した場合。

    Examples:
        >>> import mlib
        >>> offset = mlib.createGroup(["locator1"], name="locator1_offset")
        >>> empty = mlib.createGroup(name="rig_GRP")
        >>> # cmds.group と同じ短縮名でも指定できる。
        >>> world_group = mlib.createGroup(["pSphere1"], n="sphere_GRP", w=True)

        >>> ctrl = mlib.getNode("pCube1")
        >>> offset = mlib.createGroup(ctrl, name=ctrl.getName() + "_offset")
        >>> offset.getChildren()[0] == ctrl
        True
    """
    # nodesはcmdsを参照するため、循環importを避けて関数内で読み込む。
    from ..nodes.node import Node
    from ..nodes.transform import Transform

    name = require_name(_pick_alias(name, n, "name", "n", default=None))
    world = _pick_alias(world, w, "world", "w", default=False)
    _require_bool(world, "world")
    if world and parent is not None:
        raise ValueError("parentとworld=Trueは同時に指定できません")
    if nodes is None:
        nodes = ()
    if isinstance(nodes, (str, Node)):
        nodes = [nodes]
    members = []
    for item in nodes:
        node = Node._resolve_input(item)
        if not node.isValid():
            raise RuntimeError("nodesの要素が有効なノードではありません")
        if not isinstance(node, Transform):
            raise TypeError(f"nodesの要素はtransformで指定してください: {node._full_name()}")
        members.append(node)
    paths = [node._full_name() for node in members]
    if len(set(paths)) != len(paths):
        raise ValueError("nodesに同じノードを2回指定できません")
    parent_node = resolve_parent(parent)
    flags = {}
    if name:
        flags["name"] = name
    if parent_node is not None:
        flags["parent"] = parent_node._full_name()
    elif world:
        flags["world"] = True
    with undoTransaction("mlibCreateGroup"), preservedSelection():
        group = cmds.group(paths, **flags) if paths else cmds.group(empty=True, **flags)
        # cmds.groupは短い名前を返すため、選択(作成直後のグループ)から一意な名前を得る。
        selected = cmds.ls(selection=True, long=True)
        return Node(selected[0] if selected else group)
