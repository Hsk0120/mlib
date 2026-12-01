"""Mayaに登録されているモジュール(``.mod`` で定義したもの)を扱う。"""

import maya.cmds as cmds

from .versionedItem import _VersionedItem

# Versionへ集約した旧関数参照をreload時に残さない。
for _name in ("parse_version", "is_at_least", "format_version"):
    globals().pop(_name, None)


class Module(_VersionedItem):
    """名前で指すMayaのモジュール。作るときには、存在するかを確かめない。

    Autodesk製品(Bifrost・MayaUSD・Arnoldなど)や ``maya/modules/*.mod`` は、
    プラグインとは別に「モジュール」として登録される。モジュールは版と場所を持つ。
    名前は、``.mod`` の ``+`` 行に書いたモジュール名(``"Bifrost"`` など)で指定する。

    Examples:
        >>> import mlib
        >>> module = mlib.Module("Bifrost")
        >>> if module.isRegistered():
        ...     print(module.getPath(), module.getVersion(text=True))
    """

    def __eq__(self, other):
        """モジュール名で、同じモジュールか判定する。

        Args:
            other (object): 比べる相手。

        Returns:
            bool | types.NotImplementedType: Moduleどうしなら、名前が同じときTrue。型が違えばNotImplemented。
        """
        if not isinstance(other, Module):
            return NotImplemented
        return self._name == other._name

    def __hash__(self):
        """モジュール名を使ったハッシュ値を返す。

        Returns:
            int: 保持している名前のハッシュ。
        """
        return hash(self._name)

    def __repr__(self):
        """デバッグ用に、クラス名とモジュール名を含む表示を返す。

        Returns:
            str: 型名とモジュール名を含む文字列。
        """
        return f"{type(self).__name__}({self._name!r})"

    def isRegistered(self):
        """Mayaがこのモジュールを認識しているか判定する。

        Returns:
            bool: 登録されていればTrue。登録されていない名前でも、例外にはならずFalseを返す。
        """
        return self._name in (cmds.moduleInfo(listModules=True) or [])

    def getPath(self):
        """モジュールのフォルダーを取得する。

        Returns:
            str | None: モジュールの場所。登録されていない場合はNone。
        """
        if not self.isRegistered():
            return None
        return cmds.moduleInfo(path=True, moduleName=self._name) or None

    def _version_text(self):
        """Mayaが返すモジュールの版の文字列を、そのまま取得する。

        Returns:
            str | None: 手を加えていない版の文字列。登録されていない場合と、空の場合はNone。
        """
        if not self.isRegistered():
            return None
        return cmds.moduleInfo(version=True, moduleName=self._name) or None
