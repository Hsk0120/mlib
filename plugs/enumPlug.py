"""列挙型(enum)のアトリビュートを扱う。値は整数で、フィールド名でも書き込める。"""

from .plug import Plug


class EnumPlug(Plug):
    """列挙型(enum)のアトリビュートを扱うPlug。

    - getは整数の値を返す。
    - setには整数の値か、フィールド名を渡せる。
    - getEnumNamesの ``value``・``name`` で、名前と値を相互に変換できる。

    ``set("head")`` のようにフィールド名を渡すと、``getEnumNames(name=...)`` で値へ変換してから書き込む。
    名前は大文字・小文字を区別して、完全に一致するものを探す。通常・fast・safeのどれでも同じ。
    一致しない名前を渡すと、有効な名前を並べたValueErrorになる(``safe=True`` では失敗数1)。

    Examples:
        >>> import mlib
        >>> plug = mlib.getNode("pCube1").getPlug("rotateOrder")
        >>> plug.set("zxy")
        >>> plug.get()
        >>> plug.getEnumNames(current=True)
    """

    def _set_value(self, value, *, uiUnits=False, fast=False, check=False):
        """フィールド名を整数の値へ変換してから、基底クラスの書き込みへ渡す。

        Args:
            value (int | str): enumの値、またはフィールド名。
            uiUnits (bool): 基底クラスの書き込みへそのまま渡す単位の指定。
            fast (bool): TrueならOpenMayaで直接更新する。
            check (bool): Trueなら、書き込む前に、書き込めるかを確かめる。

        Returns:
            None: 値を返さない。

        Raises:
            ValueError: フィールド名に一致するフィールドが無い場合。
            RuntimeError: ノードかアトリビュートが削除されている場合。
        """
        if isinstance(value, str):
            value = self.getEnumNames(name=value)
        super()._set_value(value, uiUnits=uiUnits, fast=fast, check=check)
