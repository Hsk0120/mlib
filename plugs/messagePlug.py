"""messageアトリビュートを扱う。値は持たず、接続の端として使う。"""

from .plug import Plug


class MessagePlug(Plug):
    """messageアトリビュートを扱うPlug。値は持たず、接続の端として使う。

    Examples:
        >>> plug = mlib.getPlug("group1.message")
        >>> plug.connectTo(mlib.getNode("locator1").addAttr("rigRoot", type="message"))
        >>> plug.getConnections(output=True)
    """
