# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""JSONのデータをシーンへ適用する前の検査の結果と、適用した結果。"""

from .. import logger


def _summary(items: list[str], limit: int = ...) -> str:
    """長い一覧を先頭だけの文字列にする。

    Args:
        items (list[str]): 一覧。
        limit (int): 表示する件数。

    Returns:
        str: カンマで区切った文字列。表示する件数を超えた分は ``"..."`` にする。
    """
    ...


class ValidationReport:
    """適用する前の検査の結果と、適用した結果を持つ。

    - ``missing``: 対応するノードが見つからなかったもの。
    - ``skipped``: ロックや接続などで書けず、飛ばしたもの。
    - ``errors``: 適用できない問題(頂点数の違いなど)。

    ``errors`` があるときは、適用する側が何も変えずに例外にする。

    Examples:
        >>> skin = mlib.getNode("skinCluster1")  # doctest: +SKIP
        >>> report = skin.importWeights("body_weights.json", method="position")
        >>> report.missing
        >>> report.warn("SkinCluster.importWeights")
    """
    def __init__(self) -> None:
        """空の報告を作る。"""
        ...
    def __repr__(self) -> str:
        """それぞれの項目の件数を含む表記を返す。

        Returns:
            str: ``ValidationReport(missing=1, skipped=0, errors=0)`` の形式。
        """
        ...
    @property
    def missing(self) -> list[str]:
        """list[str]: 見つからなかったノードなどの名前。

        名前の対応づけを当てた後の名前。新しいlist。
        """
        ...
    @property
    def skipped(self) -> list[str]:
        """list[str]: 書けずに飛ばしたものの説明。

        ``"<名前>: <理由>"`` の形の説明。新しいlist。
        """
        ...
    @property
    def errors(self) -> list[str]:
        """list[str]: 適用できない問題の説明。

        説明。新しいlist。
        """
        ...
    @property
    def valid(self) -> bool:
        """bool: 適用できるか(``errors`` が無いか)。

        errorsが空ならTrue。missing・skippedがあってもTrue。
        """
        ...
    def warn(self, label: str) -> None:
        """missing・skippedがあれば、まとめて警告を1回出す。

        Args:
            label (str): 警告の先頭に付ける名前(``"SkinCluster.importWeights"`` など)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: labelが文字列でない場合。
        """
        ...
    def _add_missing(self, name: str):
        """見つからなかったものを記録する。同じ名前は1回だけ記録する。

        Args:
            name (str): 名前の対応づけを当てた後の名前。
        """
        ...
    def _add_skipped(self, name: str, reason: str):
        """書けずに飛ばしたものを記録する。

        Args:
            name (str): 飛ばしたものの名前。
            reason (str): 理由(``"locked"`` など)。
        """
        ...
    def _add_error(self, message: str):
        """適用できない問題を記録する。

        Args:
            message (str): 問題の説明。
        """
        ...
