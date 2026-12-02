# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""アニメーションカーブのキーを、「カーブ + キーの番号」で指すオブジェクトとして扱う。

:class:`Keyframe` は1つのキー、:class:`Keyframes` は複数のキー(複数のカーブにまたがってよい)を表す。

- 頂点(:class:`~mlib.components.vertex.Vertex`)と同じく、作ったときの番号を持ち続ける。
  キーを追加・削除したり、入力の順が入れ替わったりしたあとも同じキーを指すことは保証しない。
- ドリブンキーのカーブ(入力が時間でないanimCurveU*)のキーも同じクラスで扱う。
  その場合の「時刻」は、カーブの入力の値を指す。
- 値と時刻の単位は :class:`~mlib.nodes.animCurve.AnimCurve` と同じ(角度は度、距離はcm、時間はフレーム)。

.. code-block:: python

    import mlib
    from mlib.common import Selection

    for curve, keys in Selection.getKeyframes().iterCurves():
        print(curve, [key.getValue() for key in keys])
    mlib.getNode("pCube1_translateX").getKeyframes(0).setValue(5)
"""

import maya.cmds as cmds
from ..decorator import _require_bool, undoChunk
from ..util import _UNSET, _finite
from typing import Iterator, Literal, Sequence
from mlib.nodes.animCurve import AnimCurve
from mlib.nodes.node import Nodes


def _keyframe(curve, index):
    """確認を省いて :class:`Keyframe` を作る(番号を確認済みの集まりから取り出すときに使う)。"""
    ...

def _require_weighted(curve: AnimCurve, flags: dict):
    """ウェイト付きの接線でないカーブへ、接線のウェイトを書こうとしていないか確かめる。

    Mayaは、ウェイト付きでないカーブへのウェイトの指定を例外にするが、同じ呼び出しの先のフラグは書き換えたまま残す。
    そのため、何かを書き換える前に確かめる。

    Args:
        curve (AnimCurve): 書き込むカーブ。
        flags (dict): setTangentのフラグ。

    Raises:
        ValueError: ウェイト付きでないカーブに、weightedTangentsなしでinWeight・outWeightを指定した場合。
    """
    ...

def _require_movable(curve: AnimCurve, indices: Sequence[int], time_offset: float, value_offset: float, time_unit: str):
    """キーを動かす前に、量の型と、動かさない隣のキーと同じか越える位置にならないかを確かめる。

    Args:
        curve (AnimCurve): キーを持つカーブ。
        indices (Sequence[int]): 一緒に動かすキーの番号。
        time_offset (float): 入力をずらす量。
        value_offset (float): 値をずらす量。
        time_unit (str): 入力が時間のカーブでの単位。

    Raises:
        TypeError: 量が数値でない(boolを含む)、またはtime_unitが文字列でない場合。
        ValueError: 量が有限でない、time_unitに対応していない、または隣のキーと同じか越える位置になる場合。
        IndexError: 番号がキーの数の範囲から外れた場合。
        RuntimeError: カーブが無効(削除済み)の場合。
    """
    ...


class Keyframe:
    """アニメーションカーブの1つのキーを指すオブジェクト。

    Args:
        curve (AnimCurve): キーを持つカーブ。
        index (int): 0始まりのキー番号。

    Raises:
        TypeError: curveがAnimCurveでない場合。
        IndexError: indexがキーの数の範囲にない場合(boolとint以外を含む)。
        RuntimeError: curveが無効(削除済み)の場合。

    Examples:
        >>> cmds.setKeyframe("pCube1", attribute="translateY", time=1, value=0)
        >>> cmds.setKeyframe("pCube1", attribute="translateY", time=10, value=2)
        >>> curve = mlib.getNode("pCube1_translateY")
        >>> key = curve.getKeyframes(0)
        >>> key.getValue(readInput=True)
        >>> key.setValue(5.0)
    """
    __slots__: tuple
    def __init__(self, curve, index) -> None: ...
    def __eq__(self, other):
        """同じカーブの同じ番号を指すか比較する。

        Args:
            other: 比較の相手。
        """
        ...
    def __hash__(self):
        """カーブと番号のハッシュを返す。"""
        ...
    def __repr__(self):
        """``Keyframe('pCube1_translateX', 3)`` の形で表示する。"""
        ...
    def getCurve(self) -> AnimCurve:
        """キーを持つカーブを返す。

        Returns:
            AnimCurve: 保持しているカーブ。
        """
        ...
    def getIndex(self) -> int:
        """キーの番号を返す。

        Returns:
            int: 作成時の0始まりのキー番号。
        """
        ...
    def isValid(self) -> bool:
        """カーブが有効で、番号がキーの数の範囲内にあるか調べる。

        Returns:
            bool: 有効ならTrue。番号が同じキーを指し続けているかまでは確かめない。
        """
        ...
    def getValue(self, *, readInput: bool = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> float:
        """キーの値を返す。

        ``readInput=True`` なら、キーの入力(時刻、またはドリブンキーの入力の値)を返す。

        Args:
            readInput (bool): Trueなら、値でなく入力を返す。既定はFalse。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度(A型)のときの値の単位。``"deg"`` / ``"rad"``。既定は ``"deg"``。``readInput=True`` では指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 値では出力が時間のとき、入力では入力が時間(T型)のときの単位。``"frame"`` / ``"sec"``。既定は ``"frame"``。

        Returns:
            float: 値、または入力の値。

        Raises:
            TypeError: readInputがboolでない場合、readInput=Trueとunitを同時に指定した場合、またはunit・timeUnitが文字列・None以外の場合。
            ValueError: unit・timeUnitに対応していない単位名の場合。
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def setValue(self, value: float, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ..., fast: bool = ..., check: bool = ...) -> None:
        """キーの値を、接線の型を保ったまま変える。

        Args:
            value (float): 新しい値(:meth:`getValue` と同じ単位)。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度(A型)のときの単位。``"deg"`` / ``"rad"``。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 出力が時間のときの単位。``"frame"`` / ``"sec"``。既定は ``"frame"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 数値に変換できない型の場合、またはfast・checkがboolでない場合。
            ValueError: 値が有限でない場合、または単位名に対応していない場合。
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。check=Trueで、キーを格納するアトリビュートが書き込めない場合。
        """
        ...
    def getTangent(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ...) -> dict:
        """接線の型・角度・ウェイト・ロックを返す。

        角度はunitの単位(既定は度)。接線のウェイトはAPIの値のまま返す(入力が時間のカーブでは、今のUIの時間単位で変わる)。
        lockとweightLockはキーごとの状態、weightedTangentsはカーブ全体の状態。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 角度の単位。``"deg"`` / ``"rad"``。既定は ``"deg"``。

        Returns:
            dict: inTangentType・outTangentType・inAngle・outAngle・inWeight・outWeight・lock・weightLock・weightedTangentsを
                キーにした新しい辞書。型名はMayaのコマンドでの表記で、名前の登録の無い接線の型は空文字列。

        Raises:
            TypeError: unitが文字列・None以外の場合。
            ValueError: unitに対応していない単位名の場合。
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def setTangent(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ..., **kwargs) -> None:
        """接線を変える。

        接線のロックの扱いはMayaの規則に従う。
        weightedTangentsを指定した場合は、カーブ全体をウェイト付きの接線にするかどうかだけを変える。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 角度の単位。``"deg"`` / ``"rad"``。既定は ``"deg"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            **kwargs: :meth:`getTangent` の辞書と同じ9種類のフラグ(長い名前)。角度はunitの単位、接線のウェイトはAPIの値。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: unitが文字列・None以外の場合、またはfast・checkがboolでない場合。
            ValueError: フラグが空か知らない名前の場合、unitに対応していない場合、
                ウェイト付きの接線でないカーブにinWeight・outWeightを指定した場合(weightedTangentsと一緒に指定した場合を除く)、
                またはfastで正しくない値やglobal・知らない接線の型を指定した場合。
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。check=Trueで、キーを格納するアトリビュートがロック・入力の接続などで書き込めない場合。
            NotImplementedError: fastで入力側の接線にstepnextを指定した場合。
        """
        ...
    def isBreakdown(self) -> bool:
        """ブレイクダウンキーか調べる。

        Returns:
            bool: ブレイクダウンキーならTrue。

        Raises:
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def setBreakdown(self, state: bool = ...) -> None:
        """ブレイクダウンキーにする、または通常のキーへ戻す。

        Args:
            state (bool): Trueならブレイクダウンキー、Falseなら通常のキーにする。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: stateがboolでない場合。
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def move(self, *, timeOffset: float = ..., valueOffset: float = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> None:
        """キーの入力と値をずらす。

        入力が隣のキーと同じか、越える位置になる場合は、何も変えずに例外にする。番号は変わらない。

        Args:
            timeOffset (float): 入力をずらす量。既定は0。
            valueOffset (float): 値をずらす量。既定は0。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度のときの単位。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 時間の単位。既定は ``"frame"``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: timeOffset・valueOffsetが数値でない(boolを含む)、またはunit・timeUnitが文字列・None以外の場合。
            ValueError: timeOffset・valueOffsetが有限でない場合、unit・timeUnitに対応していない単位名の場合、
                または入力が隣のキーと同じか越える位置になる場合。
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def delete(self, *, keepCurve: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """キーを削除する。

        削除したあとは、同じカーブでこれより後ろの番号を持つオブジェクトが、別のキーを指すようになる。

        Args:
            keepCurve (bool): Trueなら、最後のキーを消してもカーブを残す。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: keepCurve・fast・checkがboolでない場合。
            IndexError: 番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。check=Trueで、キーを格納するアトリビュートが書き込めない場合。
        """
        ...
    def select(self, *, add: bool = ...) -> None:
        """Graph Editor・Dope Sheetでこのキーを選択する。

        Args:
            add (bool): Trueなら今のキーの選択に加える。Falseなら置き換える。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: addがboolでない場合。
            IndexError: キーの番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def _require_valid(self):
        """カーブが有効で、番号が範囲内であることを確かめる。"""
        ...


class Keyframes:
    """キーの集まり。

    複数のカーブにまたがってよい。カーブは最初に出てきた順に、カーブの中のキーは番号の小さい順に並べて持つ。

    Args:
        keyframes (Iterable[Keyframe]): キーのオブジェクト。同じキーは1つにまとめる。

    Raises:
        TypeError: Keyframeでないものを含む場合。

    Examples:
        >>> cmds.setKeyframe("pCube1", attribute="translateY", time=1, value=0)
        >>> cmds.setKeyframe("pCube1", attribute="translateY", time=10, value=2)
        >>> curve = mlib.getNode("pCube1_translateY")
        >>> keys = curve.getKeyframes(time=(1, 24))
        >>> keys.getValues()
        >>> keys.move(timeOffset=10)
    """
    __hash__: None
    def __init__(self, keyframes=...) -> None: ...
    def __len__(self):
        """キーの数を返す。"""
        ...
    def __iter__(self):
        """カーブごとに、番号の小さい順で :class:`Keyframe` を返す。"""
        ...
    def __getitem__(self, index: int) -> Keyframe:
        """位置で :class:`Keyframe` を返す。

        Args:
            index (int): 並びの位置。負の値なら末尾から数える。

        Returns:
            Keyframe: その位置のキー。

        Raises:
            IndexError: 位置が範囲外の場合。
        """
        ...
    def __contains__(self, item):
        """同じカーブの同じ番号を含むか返す。"""
        ...
    def __eq__(self, other):
        """同じカーブと番号の組を、同じ順で持つか比べる。"""
        ...
    def __repr__(self):
        """``Keyframes(count=4, curves=2)`` の形で表示する。"""
        ...
    def getCurves(self) -> Nodes[AnimCurve]:
        """キーを持つカーブを返す。

        Returns:
            Nodes[AnimCurve]: カーブ(最初に出てきた順。同じものは1回だけ)。
        """
        ...
    def iterCurves(self) -> Iterator[tuple[AnimCurve, Keyframes]]:
        """カーブごとに、そのカーブのキーの集まりを返す。

        Yields:
            tuple[AnimCurve, Keyframes]: カーブと、そのカーブのキー(番号の小さい順)。
        """
        ...
    def getIndices(self, curve: AnimCurve) -> list[int]:
        """指定したカーブのキーの番号を返す。

        Args:
            curve (AnimCurve): カーブ。

        Returns:
            list[int]: 番号(小さい順)。このカーブのキーが無ければ空。

        Raises:
            TypeError: curveがAnimCurveでない場合。
        """
        ...
    def getValues(self, *, readInput: bool = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> list[float]:
        """各キーの値を返す(並びはforで取り出す順と同じ)。

        ``readInput=True`` なら、各キーの入力を返す。

        Args:
            readInput (bool): Trueなら、値でなく入力(時刻、またはドリブンキーの入力の値)を返す。既定はFalse。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度のときの値の単位。既定は ``"deg"``。``readInput=True`` では指定できない。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 値では出力が時間のとき、入力では入力が時間(T型)のときの単位。既定は ``"frame"``。

        Returns:
            list[float]: 値、または入力の値。

        Raises:
            TypeError: readInputがboolでない場合、readInput=Trueとunitを同時に指定した場合、またはunit・timeUnitが文字列・None以外の場合。
            ValueError: unit・timeUnitに対応していない単位名の場合。
            IndexError: キーの番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def setValue(self, value: float, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ..., fast: bool = ..., check: bool = ...) -> None:
        """すべてのキーに同じ値を書き込む(1回のUndoで戻せる)。

        Args:
            value (float): 新しい値。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度のときの単位。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 出力が時間のときの単位。既定は ``"frame"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、すべてのカーブが書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: 数値に変換できない型の場合、またはfast・checkがboolでない場合。
            ValueError: 値が有限でない場合、または単位名に対応していない場合。
            IndexError: キーの番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。check=Trueで、キーを格納するアトリビュートが書き込めない場合。
        """
        ...
    def setTangent(self, *, unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., fast: bool = ..., check: bool = ..., **kwargs) -> None:
        """すべてのキーの接線を変える(1回のUndoで戻せる)。

        引数は :meth:`Keyframe.setTangent` と同じ。
        fast=Trueでも全体を1つのUndoチャンクの中で呼ぶ。ただし、OpenMayaでの更新はUndoに記録されない。

        Args:
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 角度の単位。``"deg"`` / ``"rad"``。既定は ``"deg"``。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、書き込めるか(ロック・入力の接続が無いか)。
            **kwargs: :meth:`Keyframe.setTangent` と同じフラグ。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: unitが文字列でもNoneでもない場合、またはfast・checkがboolでない場合。
            ValueError: フラグが空か知らないものの場合、unitに対応していない場合、
                ウェイト付きの接線でないカーブにinWeight・outWeightを指定した場合(weightedTangentsと一緒に指定した場合を除く)、
                またはfastで正しくない値や、global・知らない接線の型を指定した場合。
            IndexError: キーの番号が正しくない場合。
            RuntimeError: カーブが無効(削除済み)の場合。check=Trueで、キーを格納するアトリビュートが
                ロック・入力の接続などで書き込めない場合。
            NotImplementedError: fastで、入力側の接線にstepnextを指定した場合。
        """
        ...
    def setBreakdown(self, state: bool = ...) -> None:
        """すべてのキーをブレイクダウンキーにする、または通常のキーへ戻す(1回のUndoで戻せる)。

        :meth:`Keyframe.setBreakdown` と同じ。カーブごとに1回で書き換える。

        Args:
            state (bool): Trueならブレイクダウンキー、Falseなら通常のキーにする。既定はTrue。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: stateがboolでない場合。
            IndexError: キーの番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def move(self, *, timeOffset: float = ..., valueOffset: float = ..., unit: Literal["deg", "degree", "degrees", "rad", "radian", "radians"] = ..., timeUnit: Literal["frame", "frames", "sec", "second", "seconds"] = ...) -> None:
        """すべてのキーの入力と値をずらす。

        カーブごとに1回で動かし、全体を1回のUndoで戻せる。
        同じカーブの対象のキーどうしは一緒に動くため、互いを越えられない制限は受けない。
        動かさない隣のキーと同じか越える位置になる場合は、何も変えずに例外にする。

        Args:
            timeOffset (float): 入力をずらす量。既定は0。
            valueOffset (float): 値をずらす量。既定は0。
            unit (Literal["deg", "degree", "degrees", "rad", "radian", "radians"]): 出力が角度のときの単位。既定は ``"deg"``。
            timeUnit (Literal["frame", "frames", "sec", "second", "seconds"]): 時間の単位。既定は ``"frame"``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: timeOffset・valueOffsetが数値でない(boolを含む)、またはunit・timeUnitが文字列・None以外の場合。
            ValueError: timeOffset・valueOffsetが有限でない場合、unit・timeUnitに対応していない単位名の場合、
                または入力が動かさない隣のキーと同じか越える位置になる場合(何も変えない)。
            IndexError: キーの番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
    def delete(self, *, keepCurve: bool = ..., fast: bool = ..., check: bool = ...) -> None:
        """すべてのキーを削除する(1回のUndoで戻せる)。

        削除したあとは、この集まりのオブジェクトが別のキーを指すことがある。

        Args:
            keepCurve (bool): Trueなら、すべてのキーを消してもカーブを残す。既定はTrue。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): Trueなら、この操作の追加の事前検査を行う。既定はFalse。確かめるのは、すべてのカーブが書き込めるか(ロック・入力の接続が無いか)。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: keepCurve・fast・checkがboolでない場合。
            IndexError: キーの番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。check=Trueで、キーを格納するアトリビュートが書き込めない場合。
        """
        ...
    def select(self, *, add: bool = ...) -> None:
        """Graph Editor・Dope Sheetでこれらのキーを選択する。

        空の集まりでadd=Falseなら、キーの選択を外す。

        Args:
            add (bool): Trueなら今のキーの選択に加える。Falseなら置き換える。既定はFalse。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: addがboolでない場合。
            IndexError: キーの番号がキーの数の範囲から外れた場合。
            RuntimeError: カーブが無効(削除済み)の場合。
        """
        ...
