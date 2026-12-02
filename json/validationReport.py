"""JSONのデータをシーンへ適用する前の検査の結果と、適用した結果。"""

from .. import logger


def _summary(items, limit=5):
    """長い一覧を先頭だけの文字列にする。

    Args:
        items (list[str]): 一覧。
        limit (int): 表示する件数。

    Returns:
        str: カンマで区切った文字列。表示する件数を超えた分は ``"..."`` にする。
    """
    text = ", ".join(items[:limit])
    return text + (", ..." if len(items) > limit else "")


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

    def __init__(self):
        """空の報告を作る。"""
        self._missing = []
        self._skipped = []
        self._errors = []

    def __repr__(self):
        """それぞれの項目の件数を含む表記を返す。

        Returns:
            str: ``ValidationReport(missing=1, skipped=0, errors=0)`` の形式。
        """
        return f"{type(self).__name__}(missing={len(self._missing)}, skipped={len(self._skipped)}, errors={len(self._errors)})"

    @property
    def missing(self):
        """list[str]: 見つからなかったノードなどの名前。

        名前の対応づけを当てた後の名前。新しいlist。
        """
        return list(self._missing)

    @property
    def skipped(self):
        """list[str]: 書けずに飛ばしたものの説明。

        ``"<名前>: <理由>"`` の形の説明。新しいlist。
        """
        return list(self._skipped)

    @property
    def errors(self):
        """list[str]: 適用できない問題の説明。

        説明。新しいlist。
        """
        return list(self._errors)

    @property
    def valid(self):
        """bool: 適用できるか(``errors`` が無いか)。

        errorsが空ならTrue。missing・skippedがあってもTrue。
        """
        return not self._errors

    def warn(self, label):
        """missing・skippedがあれば、まとめて警告を1回出す。

        Args:
            label (str): 警告の先頭に付ける名前(``"SkinCluster.importWeights"`` など)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: labelが文字列でない場合。
        """
        if not isinstance(label, str):
            raise TypeError(f"labelはstrで指定してください: {type(label).__name__}")
        parts = []
        if self._missing:
            parts.append(f"{len(self._missing)}件が見つかりません({_summary(self._missing)})")
        if self._skipped:
            parts.append(f"{len(self._skipped)}件を飛ばしました({_summary(self._skipped)})")
        if parts:
            logger.warning("%s: %s", label, "; ".join(parts))

    def _add_missing(self, name):
        """見つからなかったものを記録する。同じ名前は1回だけ記録する。

        Args:
            name (str): 名前の対応づけを当てた後の名前。
        """
        if name not in self._missing:
            self._missing.append(name)

    def _add_skipped(self, name, reason):
        """書けずに飛ばしたものを記録する。

        Args:
            name (str): 飛ばしたものの名前。
            reason (str): 理由(``"locked"`` など)。
        """
        self._skipped.append(f"{name}: {reason}")

    def _add_error(self, message):
        """適用できない問題を記録する。

        Args:
            message (str): 問題の説明。
        """
        self._errors.append(message)
