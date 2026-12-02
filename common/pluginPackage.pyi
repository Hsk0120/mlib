# _tools/generate_mlib_stubs.py が mlib の docstring から生成した型スタブ。直接編集しない。
"""モジュールとプラグインの組で入る製品(Bifrostなど)が入っているか確かめ、ロードする。"""

import maya.cmds as cmds
from .. import logger
from ..decorator import _require_bool
from .module import Module
from .plugin import Plugin
from .version import Version
from typing import Any, Callable, Iterable

SKIPPED: str
LOADED: str
MISSING: str
OUTDATED: str
LOAD_FAILED: str


class PluginPackage:
    """製品が入っているかを確かめ、ロードする。

    モジュール・プラグインと、必要な版を持つ。作るときはMayaへの問い合わせもロードもしない。
    tryLoadで、対象のMayaの版・入っている版・ロードの結果を順に判定する。
    ロードしたプラグインを自動でアンロードすることはしない。

    Examples:
        >>> import mlib
        >>> package = mlib.PluginPackage("Bifrost", plugins=["bifrostGraph"], module="Bifrost", minimumVersion="2.7")
        >>> if package.tryLoad(dialog=False) == mlib.common.LOADED:
        ...     print(package.getVersion(loaded=True))
    """
    def __init__(self, name: str, *, plugins: Iterable[str | Plugin] = ..., module: str | Module | None = ..., versionPlugin: str | Plugin | None = ..., minimumVersion: Version | str | int | tuple[int, ...] | None = ..., minimumMaya: int | None = ..., installHint: str | None = ...) -> None:
        """製品名・ロードするもの・必要な版を持つ。

        Mayaへは問い合わせない。

        Args:
            name (str): 通知に表示する製品名。
            plugins (Iterable[str | Plugin]): ロードするプラグイン。ロードする順に並べる。既定は ``()``。
            module (str | Module | None): 版を取得するモジュール。版が取れなければversionPluginの版を使う。既定はNone。
            versionPlugin (str | Plugin | None): 版を調べるプラグイン。既定はpluginsの先頭。
            minimumVersion (Version | str | int | tuple[int, ...] | None): 最小の版。Noneなら版を問わない。既定はNone。
            minimumMaya (int | None): 対象とするMayaの、最小の年の版。それより前の版では、tryLoadで何もしない。既定はNone。
            installHint (str | None): 製品が足りないときの通知に加える説明。既定はNone。

        Raises:
            TypeError: 名前やプラグイン名が文字列でない場合、pluginsを順に取り出せない場合、
                minimumMayaを整数に変換できない型の場合、またはinstallHintが文字列でもNoneでもない場合。
            ValueError: 名前やプラグイン名が空文字列の場合、最小の版が正しくない場合、
                minimumMayaが整数として読めない文字列の場合、またはpluginsもmoduleも指定していない場合。
        """
        ...
    def __repr__(self) -> str:
        """デバッグ用に、製品名と最小の版を含む表示を返す。

        Returns:
            str: 型名・製品名・最小の版を含む文字列。
        """
        ...
    @staticmethod
    def showDialog(message: str, *, title: str = ...) -> None:
        """警告のダイアログを表示する。

        GUIの無いバッチ・スタンドアロンでは何もしない。

        Args:
            message (str): 表示する文章。
            title (str): ダイアログのタイトル。既定は ``"インストールが必要です"``。

        Returns:
            None: 値を返さない。

        Raises:
            TypeError: message・titleが文字列でない場合。
        """
        ...
    @property
    def name(self) -> str:
        """str: 製品名。"""
        ...
    @property
    def plugins(self) -> list[Plugin]:
        """list[Plugin]: ロードするプラグイン。

        プラグイン。ロードする順に並ぶ。
        """
        ...
    @property
    def module(self) -> Module | None:
        """Module | None: 版を取得するモジュール。

        指定していない場合はNone。
        """
        ...
    @property
    def minimumVersion(self) -> Version | None:
        """Version | None: 必要な最小の版。

        最小の版。指定していない場合はNone。
        """
        ...
    @property
    def minimumMaya(self) -> int | None:
        """int | None: 対象とする最小のMayaの年。

        年。指定していない場合はNone。
        """
        ...
    def isMayaSupported(self) -> bool:
        """現在のMayaが対象の版か判定する。

        Returns:
            bool: ``minimumMaya`` を指定していない場合と、現在のMayaの年がそれ以上の場合はTrue。
        """
        ...
    def getVersion(self, *, loaded: bool = ...) -> Version | None:
        """製品の版を取得する。

        既定では、Mayaに登録されている製品の版を返す。モジュールが登録されていればその版、
        無ければ版を調べるプラグインの版を使う。

        Args:
            loaded (bool): Trueなら、版を調べるプラグインの、ロードされている版を返す。既定はFalse。

        Returns:
            Version | None: 版。製品が入っていない場合と、版が取れない場合はNone。
                ``loaded=True`` では、版を調べるプラグインがロードされていない場合もNone。

        Raises:
            TypeError: loadedがboolでない場合。
        """
        ...
    def isInstalled(self) -> bool:
        """必要な版が入っているか判定する。

        ロードする前のプラグインは、Mayaに登録されていないことがある。そのため ``minimumVersion`` を
        指定していない製品では、この判定がFalseでも :meth:`tryLoad` がロードを試す。

        Returns:
            bool: ``minimumVersion`` 以上が入っていればTrue。``minimumVersion`` を指定していない
            場合は、版が取れるか、モジュールかプラグインが1つでも登録されていればTrue。
        """
        ...
    def getMessage(self, foundVersion: Version | None = ...) -> str:
        """製品を入れる必要があるときの、警告の文を作る。

        Args:
            foundVersion (Version | None): 見つかった版。既定はNoneで、今入っているものから求める。

        Returns:
            str: 日本語と英語の警告の文。
        """
        ...
    def loadPlugins(self) -> list[Plugin]:
        """すべてのプラグインをロードする。

        ロードできないものがあっても続ける。

        Returns:
            list[Plugin]: ロードに失敗したプラグイン。失敗するたびに警告を出す。

        Note:
            ``cmds.loadPlugin`` と同じく、Undoに記録されない(Undoで取り消せない)。
        """
        ...
    def tryLoad(self, *, dialog: bool | Callable[[str], None] = ..., warn: bool = ...) -> str:
        """対象のMayaと必要な版を確かめてからロードし、結果の定数を返す。

        - minimumMayaより前の版のMayaでは、何もしない。
        - 最小の版を指定した場合、製品が入っていないか版が足りなければ、ロードしない。
        - 最小の版を指定していない場合、製品が見つからなくてもロードを試す。
          すべてのプラグインが失敗すればMISSINGにする。

        失敗しても、ロードできたプラグインを自動ではアンロードしない。

        Args:
            dialog (bool | Callable[[str], None]): TrueならshowDialogで表示し、False/Noneなら表示しない。
                呼び出せるものを渡すと、足りないときの通知の文を渡して呼ぶ。既定はTrue。
            warn (bool): Trueなら、製品が入っていないことや版が足りないことをlogger.warningで知らせる。
                プラグインごとのロード失敗の警告は、このフラグでは止めない。既定はTrue。

        Returns:
            str: SKIPPED(対象外)、LOADED(成功)、MISSING(入っていない・版が足りない)、
                OUTDATED(ロードされている版が古い)、LOAD_FAILED(ロードに失敗したものがある)。

        Raises:
            TypeError: dialogがbool・None・呼び出せるもの以外の場合、またはwarnがboolでない場合。
        """
        ...
    @staticmethod
    def _maya_year() -> int:
        """現在のMayaの年の版を調べる。

        Returns:
            int: 2025などの年の版。
        """
        ...
    def _report(self, show: Callable[..., Any] | None, warn: bool, message: str) -> None:
        """指定した通知先へメッセージを送る。

        Args:
            show (callable | None): メッセージ全体を渡して表示するコールバック。
            warn (bool): Trueなら、最初の行をwarningにも渡す。
            message (str): 知らせる内容。コールバックで起きた例外は、そのまま外へ伝わる。

        Returns:
            None: 値を返さない。
        """
        ...
