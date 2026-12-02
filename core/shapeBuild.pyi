# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""形状を作る関数(``mlib.createCurve`` など)が共通で使う処理。名前・親・シェイプ名を整える。"""

import contextlib
import maya.api.OpenMaya as om2
import maya.cmds as cmds
from ..decorator import _pick_alias, _require_bool, nativeUnits, preservedSelection, undoTransaction
from ..util import _finite
from typing import Any, Callable, Iterable, Iterator, Sequence
from mlib._stubtypes import GeneratorContextManager
from mlib.nodes.mesh import Mesh
from mlib.nodes.node import Node


def require_name(name: str | None) -> str | None:
    """作るノードの名前を確かめる。

    Args:
        name (str | None): 作るノードの名前。NoneならMayaの既定の名前。

    Returns:
        str | None: 確かめた名前。

    Raises:
        TypeError: nameが文字列でもNoneでもない場合。
        ValueError: nameが空文字列の場合、またはDAGパスの区切り ``|`` を含む場合。
    """
    ...

def require_existing(names: Iterable[str]) -> None:
    """名前で指定された対象がシーンにあるかを確かめる。

    Mayaのコマンドへ渡す前に確かめ、見つからない名前でMayaのValueErrorがそのまま出ないようにする。

    Args:
        names (Iterable[str]): ノード・コンポーネントの名前。

    Returns:
        None: 値を返さない。

    Raises:
        RuntimeError: シーンに無い名前がある場合。文言は ``ノードが見つかりません: <名前>``。
    """
    ...

def require_shape_type(names: Iterable[str], kind: str, label: str) -> None:
    """対象が、指定した型(継承先を含む)の形状か、その形状を持つtransformかを確かめる。

    コンポーネントの名前は、持ち主のノードで確かめる。中間オブジェクトの形状は数えない。

    Args:
        names (Iterable[str]): シーンにあることを確かめた、ノード・コンポーネントの名前。
        kind (str): 求める形状のMayaの型名(``"deformableShape"``・``"nurbsCurve"`` など)。
        label (str): 例外メッセージに使う、対象の呼び名(``"ターゲット"`` など)。

    Returns:
        None: 値を返さない。

    Raises:
        ValueError: 求める型の形状を持たない対象がある場合。
    """
    ...

def removing_created_nodes() -> GeneratorContextManager[None]:
    """中で例外が起きたら、中で作られて残ったノードを消してから例外を出し直す。

    Mayaのコマンドが途中で失敗したときに、作りかけのノードがシーンに残らないようにする。
    作られたノードは ``MDGMessage.addNodeAddedCallback`` で集め、成功したときは何もしない。

    Yields:
        None: 値を渡さない。

    Raises:
        Exception: 中で起きた例外をそのまま出し直す。
    """
    ...

def resolve_parent(parent: Node | str | None) -> Node | None:
    """親として指定されたものから、Transformのオブジェクトを取得する。

    Args:
        parent (Node | str | None): 親。Noneならワールド直下。

    Returns:
        Node | None: 親のオブジェクト。

    Raises:
        TypeError: 親が対応していない型の場合、またはTransformでない場合。
        RuntimeError: 親の名前に一致するノードが無い(または複数ある)場合、または親が無効な場合。
    """
    ...

def finish_shape(transform: str, kind: str, name: str | None, parent: Node | None) -> Node:
    """作った形状を仕上げて、シェイプのオブジェクトを返す。

    Transformを親の下へ移し、シェイプの名前をTransformに合わせる。

    Args:
        transform (str): Mayaのコマンドが返したTransformの名前。
        kind (str): 返すシェイプの型(``"nurbsCurve"`` など)。
        name (str | None): 作るノードの名前。指定したときは、シェイプの名前を ``<Transform名>Shape`` にする。
        parent (Node | None): 親のオブジェクト。Noneならワールド直下のまま。

    Returns:
        Node: 作ったシェイプのオブジェクト。
    """
    ...

def positive_size(value: float, name: str) -> float:
    """大きさが正の有限な値かを確かめる。

    Args:
        value (float): 大きさ。boolは受け付けない。
        name (str): 例外メッセージに使う引数名。

    Returns:
        float: 確かめた値。

    Raises:
        TypeError: 実数でない場合。
        ValueError: 0以下・無限大・NaNの場合。
    """
    ...

def subdivision_counts(value: Sequence[int], size: int, name: str = ...) -> tuple[int, ...]:
    """分割数の並びを確かめる。

    Args:
        value (Sequence[int]): 分割数。各要素は1以上のint(boolは除く)。
        size (int): 要素の数。
        name (str): 例外メッセージに使う引数名。

    Returns:
        tuple[int, ...]: 確かめた分割数。

    Raises:
        TypeError: 順に取り出せない場合、またはint以外を含む場合。
        ValueError: 要素の数が違う場合、または1より小さい値を含む場合。
    """
    ...

def poly_history_flags(constructionHistory: object, ch: object, createUVs: object, cuv: object) -> dict[str, Any]:
    """ポリゴンのプリミティブの、コンストラクションヒストリとUVの指定を確かめる。

    Args:
        constructionHistory (object): コンストラクションヒストリを残すか。省略は ``_UNSET``。
        ch (object): constructionHistoryの短縮名。省略は ``_UNSET``。
        createUVs (object): UVの作り方(Mayaの ``createUVs`` の番号)。省略は ``_UNSET``。
        cuv (object): createUVsの短縮名。省略は ``_UNSET``。

    Returns:
        dict[str, Any]: コマンドへ渡すフラグ。createUVsを省略したときは含めない(Mayaの既定)。

    Raises:
        TypeError: 長い名前と短縮名を同時に指定した場合、constructionHistoryがboolでない場合、
            またはcreateUVsがintでない場合。
        ValueError: createUVsが負の場合。
    """
    ...

def create_poly(command: Callable[..., Any], flags: dict, name: str | None, parent: Node | None) -> Mesh:
    """ポリゴンのプリミティブを作り、シェイプを返す。

    flagsに ``constructionHistory`` が無ければ、コンストラクションヒストリは作らない。

    Args:
        command (callable): ``cmds.polyCube`` など。
        flags (dict): コマンドへ渡すフラグ(距離はcm)。
        name (str | None): 確かめてある、作るノードの名前。
        parent (Node | None): 親のオブジェクト。

    Returns:
        Mesh: 作成したシェイプ。
    """
    ...
