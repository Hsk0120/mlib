"""messageアトリビュートを扱う。値は持たず、接続の端として使う。"""

from .plug import Plug


class MessagePlug(Plug):
    """messageアトリビュートを扱うPlug。値は持たず、接続の端として使う。

    Examples:
        >>> plug = mlib.getPlug("rig_grp.message")
        >>> plug.connectTo(mlib.getPlug("arm_ctrl.rigRoot"))
        >>> plug.getConnections(output=True)
    """
