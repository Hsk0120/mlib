# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""保存したときのノード名を、読み込み先のシーンの名前へ変換する規則。"""

from collections.abc import Iterable


def _replace_pairs(replacements: Iterable[tuple[str, str]] | None) -> tuple[tuple[str, str], ...] | None:
    """名前の置き換え(``replacements``)を確かめて、``(旧, 新)`` の組のタプルにする。

    Args:
        replacements (Iterable[tuple[str, str]] | None): 順に当てる文字列の置き換え。

    Returns:
        tuple[tuple[str, str], ...] | None: 置き換えの組。NoneならNone。

    Raises:
        TypeError: Noneでも文字列でない並びでもない場合、組が並びでない場合、または組の要素が文字列でない場合。
        ValueError: 組が2つの要素でない場合、または置き換え前の文字列が空の場合。
    """
    ...

def _strip(namespace: str) -> str:
    """名前空間の先頭と末尾の ``":"`` を除く。

    Args:
        namespace (str): 名前空間。

    Returns:
        str: ``":"`` を除いた名前空間。
    """
    ...

def _string_dict(value: dict[str, str] | None, name: str) -> dict[str, str]:
    """キーと値が文字列の辞書かを確かめ、コピーを返す。

    Args:
        value (dict[str, str] | None): 確かめる辞書。
        name (str): エラーメッセージに使う引数名。

    Returns:
        dict[str, str]: 新しい辞書。Noneなら空の辞書。

    Raises:
        TypeError: 辞書でない場合、またはキー・値が文字列でない場合。
    """
    ...


class NameMapping:
    """名前の対応表・文字列の置き換え・名前空間の入れ替えをまとめ、ノード名を変換する。

    3つを同時に指定した場合は次の順に当てはめる。

    1. ``nameMap``: 名前空間を除いた名前で引く。見つかれば置き換えた名前を使い、``replacements`` は当てない。
    2. ``replacements``: ``(旧, 新)`` の組を順に当てて、文字列を置き換える。
    3. ``namespaceMap``: 名前空間を入れ替える。キー ``""`` は名前空間の無いノードを表す。

    ``NameMapping()`` は名前を変えない。

    Examples:
        >>> from mlib.json import NameMapping
        >>> mapping = NameMapping(replacements=[("_L_", "_R_")], namespaceMap={"chrA": "chrB"})
        >>> mapping.convert("chrA:arm_L_jnt")
        'chrB:arm_R_jnt'
    """
    def __init__(self, nameMap: dict[str, str] | None = ..., *, replacements: Iterable[tuple[str, str]] | None = ..., namespaceMap: dict[str, str] | None = ...) -> None:
        """対応づけの規則を持たせる。

        Args:
            nameMap (dict[str, str] | None): 名前空間を除いた名前の対応表(``{"arm_L_jnt": "leftArm_jnt"}``)。既定はNone。
            replacements (Iterable[tuple[str, str]] | None): 順に当てる文字列の置き換え(``[("_L_", "_R_")]``)。既定はNone。
            namespaceMap (dict[str, str] | None): 名前空間の対応(``{"chrA": "chrB"}``)。
                キーと値の先頭と末尾の ``":"`` は無視する。入れ子の名前空間では、一致する最も長い親を入れ替える。既定はNone。

        Raises:
            TypeError: どれかの引数の型が正しくない場合(replacementsが組の並びでない場合を含む)。
            ValueError: 置き換えの組が2つの要素でない場合、または置き換え前の文字列が空の場合。
        """
        ...
    def __repr__(self) -> str:
        """指定した規則を含む表記を返す。

        Returns:
            str: ``NameMapping(nameMap=..., replacements=..., namespaceMap=...)`` の形式。
        """
        ...
    def convert(self, name: str) -> str:
        """ノード名(DAGパスの1要素)を変換する。

        Args:
            name (str): ``"chrA:arm_L_jnt"`` のような名前空間付きの名前。``"|"`` を含めない。

        Returns:
            str: 変換後の名前。

        Raises:
            TypeError: nameが文字列でない場合。
        """
        ...
    def _apply_path(self, path: str) -> str:
        """DAGパスのそれぞれの要素を :meth:`convert` で変換する。

        Args:
            path (str): ``"|chrA:root|chrA:arm_L_jnt"`` のようなパス。DGノード名もそのまま渡せる。

        Returns:
            str: 変換後のパス。先頭の ``"|"`` は保つ。

        Raises:
            TypeError: pathが文字列でない場合。
        """
        ...
    def _map_namespace(self, namespace: str) -> str:
        """名前空間を ``namespaceMap`` で入れ替える。

        Args:
            namespace (str): 先頭の ``":"`` を除いた名前空間。ルートは空文字列。

        Returns:
            str: 入れ替えた名前空間。対応が無ければそのまま。
        """
        ...
