# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""形状にblendShapeを作成し、ターゲットを登録する(``cmds.blendShape`` 相当)。"""

from typing import Any, Dict
import maya.cmds as cmds
from ..core.object import Object
from ..core.shapeBuild import require_name
from ..decorator import _pick_alias, _require_bool, undoChunk
from ..util import _UNSET
from typing import Iterable, Literal
from mlib.nodes.blendShape import BlendShape
from mlib.nodes.node import Node


def createBlendShape(base: str | Node, targets: str | Node | Iterable[str | Node] = ..., *, name: str | None = ..., n: str | None = ..., frontOfChain: bool = ..., foc: bool = ..., origin: Literal["local", "world"] | None = ..., o: Literal["local", "world"] | None = ...) -> BlendShape:
    """形状にblendShapeを作成し、ターゲットを登録する(``cmds.blendShape`` 相当)。

    ターゲットは指定した順に、論理番号0から登録する。
    ターゲット名はMayaの規則どおり、ターゲットのtransform名(名前空間を除いた名前)になる。
    ターゲットの形状との接続は、Mayaの既定どおり残す。Undoが有効なら1回で戻せる。
    名前は作ったあとに付ける(``cmds.blendShape`` のnameフラグは、Redoで名前空間を失うため)。
    name・frontOfChain・originは ``cmds.blendShape`` と同じ短縮名 ``n``・``foc``・``o`` でも指定できる
    (長い名前と短縮名は同時に指定できない)。

    Args:
        base (str | Node): 変形する形状(メッシュなど)、またはそのtransform。
        targets (str | Node | Iterable[str | Node]): ターゲットの形状、またはそのtransform。
            省略したときは、ターゲットの無いblendShapeを作る(あとから :meth:`~mlib.nodes.BlendShape.addTarget` で追加する)。
        name (str | None): 付ける名前。NoneならMayaが自動で名前を付ける。既定はNone。
        n (str | None): nameの短縮名。nameと同時には指定できない。
        frontOfChain (bool): Trueなら、既存のデフォーマー(skinClusterなど)より前、つまり変形の最初に置く。
            リグでよく使う「ブレンドシェイプ → スキン」の順になる。Falseなら最後に置く。既定はTrue。
        foc (bool): frontOfChainの短縮名。frontOfChainと同時には指定できない。
        origin (Literal["local", "world"] | None): ターゲットとの差を測る空間。``"local"`` はオブジェクト空間(Transformの移動・回転・スケールを無視する)、
            ``"world"`` はワールド空間(Transformの違いも差に含める)。既定はMayaに任せる(``"local"``)。
        o (Literal["local", "world"] | None): originの短縮名。originと同時には指定できない。

    Returns:
        BlendShape: 作ったblendShape。

    Raises:
        TypeError: 長い名前と短縮名を同時に指定した場合、frontOfChainがboolでない場合、
            nameが文字列でもNoneでもない場合、または対象が対応していない型の場合。
        ValueError: nameが空文字列か ``|`` を含む場合、originがlocal・world以外の場合、または対象が空か無効な場合。
        RuntimeError: 名前からノードが見つからない場合、またはMayaが作成を拒否した場合。

    Examples:
        >>> import mlib
        >>> smile = cmds.duplicate("pSphere1", name="smile")[0]
        >>> frown = cmds.duplicate("pSphere1", name="frown")[0]
        >>> blend = mlib.createBlendShape("pSphere1", [smile, frown], name="face_blendShape")
    """
    ...
