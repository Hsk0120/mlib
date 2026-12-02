"""ヘッダー付きのJSONファイルを書き出し・読み込みする。読み込むときは形式名と版を確かめる。

ファイルは ``{"header": {...}, "data": {...}}`` の形で、UTF-8・整形(字下げ2)で書く。
ヘッダーには、形式名・版・書き出したmlibとMayaの版・単位を書く。単位は、長さがcm、角度が度、
時間が保存したときのUIの時間の単位でのフレーム(とそのfps)。データの数学型は :mod:`mlib.json.codec` で変換する。
"""

import json
import os
import tempfile
from pathlib import Path

import maya.api.OpenMaya as om2
import maya.cmds as cmds

from ..util import _require_number
from .codec import _decode, _encode

#: ヘッダーに書く単位。長さ・角度・時間の種類は決まっていて、fpsだけ保存したときのシーンの値を書く。
_LINEAR_UNIT = "cm"
_ANGLE_UNIT = "deg"
_TIME_UNIT = "frame"


def _current_fps():
    """今のシーンのUIの時間の単位でのfpsを返す。

    Returns:
        float: 1秒あたりのフレーム数。
    """
    return 1.0 / om2.MTime(1, om2.MTime.uiUnit()).asUnits(om2.MTime.kSeconds)


def _require_path(path):
    """パスがstrかos.PathLikeかを確かめる。

    Args:
        path (str | os.PathLike): 確かめるパス。

    Returns:
        pathlib.Path: パス。

    Raises:
        TypeError: strでもos.PathLikeでもない場合。
    """
    if not isinstance(path, (str, os.PathLike)):
        raise TypeError(f"pathはstrかos.PathLikeで指定してください: {type(path).__name__}")
    return Path(os.fspath(path))


def _dump(data, path, format, version):
    """データにヘッダーを付けて、JSONファイルへ書き出す。

    データは ``codec._encode`` で変換してから書く。同じフォルダーの一時ファイルへ
    書いてから置き換えるので、途中で失敗しても元のファイルは壊れない。フォルダーは作らない。

    Args:
        data (dict): 書き出すデータ。数学型を含んでよい。
        path (str | os.PathLike): 書き出し先。
        format (str): 形式名(``"mlib.pose"`` など)。
        version (int): 形式の版。

    Returns:
        pathlib.Path: 書き出したファイルの絶対パス。

    Raises:
        TypeError: dataが辞書でない場合、pathがstr・os.PathLikeでない場合、formatが文字列でない・versionがintでない場合、
            またはJSONで書けない値を含む場合。
        ValueError: 形式名が空・版が1より小さい場合、またはNaN・無限大を含む場合。
        OSError: 書き出しに失敗した場合。
    """
    if not isinstance(data, dict):
        raise TypeError("dataはdictで指定してください")
    destination = _require_path(path).resolve()
    # 循環参照の回避: mlib.__version__はパッケージの初期化の最後に設定される。
    from .. import __version__

    header = Header(format, version, mlib=__version__, maya=cmds.about(version=True))
    payload = {"header": header._to_data(), "data": _encode(data)}
    text = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
    descriptor, temporary = tempfile.mkstemp(prefix=".mlib-", suffix=".json", dir=str(destination.parent))
    leftover = Path(temporary)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(f"{text}\n")
        leftover.replace(destination)
    finally:
        # Path.unlink(missing_ok=True)はPython 3.8以降のため、存在を確かめてから消す。
        if leftover.exists():
            leftover.unlink()
    return destination


def _load(path, format, version):
    """JSONファイルを読み込み、ヘッダーとデータを返す。

    形式名と版が期待どおりかを確かめる。データは ``codec._decode`` で数学型へ戻す。
    古い版のデータを新しい版へ変換することはしない。

    Args:
        path (str | os.PathLike): 読み込むファイル。
        format (str): 期待する形式名。
        version (int): 期待する版。

    Returns:
        tuple[Header, dict]: ヘッダーとデータ。

    Raises:
        TypeError: pathがstr・os.PathLikeでない場合。
        ValueError: JSONとして読めない場合、ファイルの形が違う場合、形式名・版が期待と違う場合、
            または単位に対応していない場合。
        OSError: 読み込みに失敗した場合。
    """
    with _require_path(path).open(encoding="utf-8") as stream:
        try:
            payload = json.load(stream)
        except json.JSONDecodeError as error:
            raise ValueError(f"{os.fspath(path)}をJSONとして読み込めません: {error}") from error
    if not isinstance(payload, dict) or set(payload) != {"header", "data"} or not isinstance(payload["data"], dict):
        raise ValueError(f"{os.fspath(path)}はmlibのJSONファイルではありません('header'と'data'が必要です)")
    header = Header._from_data(payload["header"])
    if header.format != format:
        raise ValueError(f"{os.fspath(path)}の形式は{header.format!r}です。{format!r}が必要です")
    if header.version != version:
        raise ValueError(f"{os.fspath(path)}は{format}のバージョン{header.version}です。バージョン{version}が必要です")
    return header, _decode(payload["data"])


class Header:
    """JSONファイルのヘッダー(形式名・版・書き出した環境・単位)を持つ。

    ``_load`` が返す。書き出すときは ``_dump`` が
    今のシーンから作るので、自分で作る必要はない。

    Examples:
        >>> from mlib.json import Header
        >>> header = Header("mlib.skinWeights", 1, fps=24.0)
        >>> header.format
        'mlib.skinWeights'
    """

    def __init__(self, format, version, *, mlib=None, maya=None, fps=None):
        """ヘッダーの値を持たせる。

        Args:
            format (str): 形式名(``"mlib.pose"`` など)。
            version (int): 形式の版。
            mlib (str | None): 書き出したmlibの版。既定はNone。
            maya (str | None): 書き出したMayaの版。既定はNone。
            fps (float | None): 書き出したシーンのfps。Noneなら今のシーンのfps。既定はNone。

        Raises:
            TypeError: formatが文字列でない場合、versionがintでない場合(boolも不可)、
                fpsが数値でもNoneでもない場合、またはmlib・mayaが文字列でもNoneでもない場合。
            ValueError: formatが空の場合、versionが1より小さい場合、またはfpsが正の有限な値でない場合。
        """
        if not isinstance(format, str):
            raise TypeError("formatは文字列で指定してください")
        if not format:
            raise ValueError("formatは空にできません")
        if isinstance(version, bool) or not isinstance(version, int):
            raise TypeError("versionはintで指定してください")
        if version < 1:
            raise ValueError("versionは1以上で指定してください")
        if fps is None:
            fps = _current_fps()
        _require_number(fps, "fps")
        if not 0 < fps < float("inf"):
            raise ValueError("fpsは正の有限な値で指定してください")
        for label, value in (("mlib", mlib), ("maya", maya)):
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{label}はstrかNoneで指定してください")
        self._format = format
        self._version = version
        self._mlib = mlib
        self._maya = maya
        self._fps = float(fps)

    def __repr__(self):
        """形式名・版・fpsを含む表記を返す。

        Returns:
            str: ``Header('mlib.pose', 1, fps=30.0)`` の形式。
        """
        return f"{type(self).__name__}({self._format!r}, {self._version}, fps={self._fps})"

    @property
    def format(self):
        """str: 形式名。

        ``"mlib.pose"`` など。
        """
        return self._format

    @property
    def version(self):
        """int: 形式の版。"""
        return self._version

    @property
    def mlib(self):
        """str | None: 書き出したmlibの版。

        版。不明ならNone。
        """
        return self._mlib

    @property
    def maya(self):
        """str | None: 書き出したMayaの版。

        版。不明ならNone。
        """
        return self._maya

    @property
    def fps(self):
        """float: 書き出したシーンのfps。

        1秒あたりのフレーム数。
        """
        return self._fps

    @classmethod
    def _from_data(cls, data):
        """ファイルのヘッダーの辞書から作る。

        ``units`` に ``fps`` が無ければ、今のシーンのfpsを使う。

        Args:
            data (dict): ``_to_data`` の形の辞書。

        Returns:
            Header: 新しいヘッダー。

        Raises:
            ValueError: 必要なキーが無い場合、値の型・値が正しくない場合、または単位に対応していない場合。
        """
        if not isinstance(data, dict) or not isinstance(data.get("units"), dict):
            raise ValueError("JSONのヘッダーは'units'を持つオブジェクトにしてください")
        units = data["units"]
        expected = {"linear": _LINEAR_UNIT, "angle": _ANGLE_UNIT, "time": _TIME_UNIT}
        for key, unit in expected.items():
            if units.get(key) != unit:
                raise ValueError(f"JSONのヘッダーの{key}の単位に対応していません: {units.get(key)!r}({unit!r}が必要です)")
        try:
            return cls(data["format"], data["version"], mlib=data.get("mlib"), maya=data.get("maya"), fps=units.get("fps"))
        except (KeyError, TypeError) as error:
            raise ValueError(f"JSONのヘッダーが不正です: {error}") from error

    def _to_data(self):
        """ファイルに書くヘッダーの辞書を返す。

        Returns:
            dict: ``format``・``version``・``mlib``・``maya``・``units`` を持つ新しい辞書。
        """
        return {
            "format": self._format,
            "version": self._version,
            "mlib": self._mlib,
            "maya": self._maya,
            "units": {"linear": _LINEAR_UNIT, "angle": _ANGLE_UNIT, "time": _TIME_UNIT, "fps": self._fps},
        }
