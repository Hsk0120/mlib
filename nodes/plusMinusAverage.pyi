# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""マルチアトリビュートの入力の加算・減算・平均を計算する。"""

from .shadingDependNode import ShadingDependNode



class PlusMinusAverage(ShadingDependNode):
    """マルチアトリビュートの入力の加算・減算・平均を計算するplusMinusAverageを扱うクラス。

    専用のメソッドは持たない。入力・出力・演算の種類などは、アトリビュート(Plug)で読み書きする
    (``node.getPlug("<アトリビュート名>").set(...)``・``plug.connect(...)``・``node.getPlug("<アトリビュート名>").get()``。
    enumのアトリビュートは ``Plug.getEnumNames(current=True)`` と、Mayaのフィールド名を渡す ``Plug.set("<フィールド名>")`` で名前でも扱える)。

    Examples:
        >>> node = mlib.createNode("plusMinusAverage", name="sum_PMA")
        >>> node.getPlug("operation").set("Average")
        >>> node.getPlug("input1D[0]").connect(mlib.getPlug("pCube1.translateY"))
        >>> node.getPlug("output1D").get()
    """
