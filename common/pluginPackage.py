"""モジュールとプラグインの組で入る製品(Bifrostなど)が入っているか確かめ、ロードする。"""

import maya.cmds as cmds

from .. import logger
from ..decorator import _require_bool
from .module import Module
from .plugin import Plugin
from .version import Version

# クラスメソッドへ移した旧モジュール関数をreload時に除去する。
globals().pop("_maya_year", None)

# Versionへ集約した旧関数参照をreload時に残さない。
for _name in ("parse_version", "is_at_least", "format_version"):
    globals().pop(_name, None)

SKIPPED = "skipped"
"""str: 対象外の Maya の版なので、何もしなかった。"""
LOADED = "loaded"
"""str: ロードに失敗したものが無く、版の確認も通った。"""
MISSING = "missing"
"""str: 最小の版に足りない。または、見つからなかった製品のプラグインが、すべてロードに失敗した。"""
OUTDATED = "outdated"
"""str: 入ってはいるが、すでにロードされているプラグインが古い版だった。"""
LOAD_FAILED = "load-failed"
"""str: 1個以上のプラグインのロードに失敗した。"""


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

    def __init__(self, name, *, plugins=(), module=None, versionPlugin=None, minimumVersion=None, minimumMaya=None, installHint=None):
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
        if not isinstance(name, str):
            raise TypeError("nameはstrで指定してください")
        if not name:
            raise ValueError("nameは空でない文字列で指定してください")
        self._name = name
        self._plugins = tuple(item if isinstance(item, Plugin) else Plugin(item) for item in plugins)
        self._module = module if isinstance(module, Module) or module is None else Module(module)
        if not self._plugins and self._module is None:
            raise ValueError("pluginsかmoduleを指定してください")
        if versionPlugin is None:
            self._version_plugin = self._plugins[0] if self._plugins else None
        else:
            self._version_plugin = versionPlugin if isinstance(versionPlugin, Plugin) else Plugin(versionPlugin)
        if minimumVersion is None:
            self._minimum_version = None
        else:
            self._minimum_version = Version.parse(minimumVersion)
            if self._minimum_version is None:
                raise ValueError(f"minimumVersionは'3.0.0'のようなバージョンで指定してください: {minimumVersion}")
        self._minimum_maya = None if minimumMaya is None else int(minimumMaya)
        if installHint is not None and not isinstance(installHint, str):
            raise TypeError("installHintはstrかNoneで指定してください")
        self._install_hint = installHint

    def __repr__(self):
        """デバッグ用に、製品名と最小の版を含む表示を返す。

        Returns:
            str: 型名・製品名・最小の版を含む文字列。
        """
        minimum = str(self._minimum_version) if self._minimum_version is not None else "なし"
        return f"{type(self).__name__}({self._name!r}, minimumVersion={minimum})"

    @staticmethod
    def showDialog(message, *, title="インストールが必要です"):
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
        if not isinstance(message, str):
            raise TypeError(f"messageはstrで指定してください: {type(message).__name__}")
        if not isinstance(title, str):
            raise TypeError(f"titleはstrで指定してください: {type(title).__name__}")
        if cmds.about(batch=True):
            return
        cmds.confirmDialog(title=title, message=message, button=["OK"], defaultButton="OK", icon="warning")

    @property
    def name(self):
        """str: 製品名。"""
        return self._name

    @property
    def plugins(self):
        """list[Plugin]: ロードするプラグイン。

        プラグイン。ロードする順に並ぶ。
        """
        return list(self._plugins)

    @property
    def module(self):
        """Module | None: 版を取得するモジュール。

        指定していない場合はNone。
        """
        return self._module

    @property
    def minimumVersion(self):
        """Version | None: 必要な最小の版。

        最小の版。指定していない場合はNone。
        """
        return self._minimum_version

    @property
    def minimumMaya(self):
        """int | None: 対象とする最小のMayaの年。

        年。指定していない場合はNone。
        """
        return self._minimum_maya

    def isMayaSupported(self):
        """現在のMayaが対象の版か判定する。

        Returns:
            bool: ``minimumMaya`` を指定していない場合と、現在のMayaの年がそれ以上の場合はTrue。
        """
        return self._minimum_maya is None or self._maya_year() >= self._minimum_maya

    def getVersion(self, *, loaded=False):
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
        _require_bool(loaded, "loaded")
        if loaded:
            plugin = self._version_plugin
            if plugin is None or not plugin.isLoaded():
                return None
            return plugin.getVersion()
        version = self._module.getVersion() if self._module is not None else None
        if version is None and self._version_plugin is not None:
            version = self._version_plugin.getVersion()
        return version

    def isInstalled(self):
        """必要な版が入っているか判定する。

        ロードする前のプラグインは、Mayaに登録されていないことがある。そのため ``minimumVersion`` を
        指定していない製品では、この判定がFalseでも :meth:`tryLoad` がロードを試す。

        Returns:
            bool: ``minimumVersion`` 以上が入っていればTrue。``minimumVersion`` を指定していない
            場合は、版が取れるか、モジュールかプラグインが1つでも登録されていればTrue。
        """
        version = self.getVersion()
        if self._minimum_version is not None:
            return version is not None and version >= self._minimum_version
        if version is not None:
            return True
        if self._module is not None and self._module.isRegistered():
            return True
        return any(plugin.isRegistered() for plugin in self._plugins)

    def getMessage(self, foundVersion=None):
        """製品を入れる必要があるときの、警告の文を作る。

        Args:
            foundVersion (Version | None): 見つかった版。既定はNoneで、今入っているものから求める。

        Returns:
            str: 日本語と英語の警告の文。
        """
        if foundVersion is None:
            foundVersion = self.getVersion()
        wanted = f"{self._name} {self._minimum_version}" if self._minimum_version else self._name
        year = self._maya_year()
        hint = self._install_hint or f"Autodesk アカウントなどから Maya {year} 用の {wanted} 以降を入手してインストールしてください。"
        found_text = str(foundVersion) if foundVersion is not None else "なし"
        return (
            f"{wanted} 以降が見つかりません(検出した版: {found_text})。\n\n{hint}\n"
            "インストール後に Maya を再起動すると、自動でロードされます。\n\n"
            f"{wanted} or later was not found for Maya {year}. Please install it."
        )

    def loadPlugins(self):
        """すべてのプラグインをロードする。

        ロードできないものがあっても続ける。

        Returns:
            list[Plugin]: ロードに失敗したプラグイン。失敗するたびに警告を出す。

        Note:
            ``cmds.loadPlugin`` と同じく、Undoに記録されない(Undoで取り消せない)。
        """
        failed = []
        for plugin in self._plugins:
            try:
                plugin.load(quiet=True)
            except Exception as error:  # noqa: BLE001 1つ読み込めなくても、残りのプラグインを読み込む
                failed.append(plugin)
                logger.warning("[mlib] プラグイン%sを読み込めません(%s用): %s", plugin.name, self._name, error)
        return failed

    def tryLoad(self, *, dialog=True, warn=True):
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
        if not (dialog is None or type(dialog) is bool or callable(dialog)):
            raise TypeError(f"dialogはbool・None・呼び出せるもので指定してください: {type(dialog).__name__}")
        _require_bool(warn, "warn")
        if not self.isMayaSupported():
            return SKIPPED
        title = f"{self._name} のインストールが必要です"
        show = (lambda text: self.showDialog(text, title=title)) if dialog is True else (dialog or None)
        installed = self.isInstalled()
        if not installed and self._minimum_version is not None:
            self._report(show, warn, self.getMessage(self.getVersion()))
            return MISSING
        failed = self.loadPlugins()
        if not installed and self._plugins and len(failed) == len(self._plugins):
            # 版を指定しない製品は、ロードできるかどうかで導入の有無を判断する。
            self._report(show, warn, self.getMessage())
            return MISSING
        running = self.getVersion(loaded=True)
        if self._minimum_version is not None and running is not None and running < self._minimum_version:
            self._report(show, warn, self.getMessage(running))
            return OUTDATED
        return LOAD_FAILED if failed else LOADED

    @staticmethod
    def _maya_year():
        """現在のMayaの年の版を調べる。

        Returns:
            int: 2025などの年の版。
        """
        return int(str(cmds.about(version=True)).split(".")[0])

    def _report(self, show, warn, message):
        """指定した通知先へメッセージを送る。

        Args:
            show (callable | None): メッセージ全体を渡して表示するコールバック。
            warn (bool): Trueなら、最初の行をwarningにも渡す。
            message (str): 知らせる内容。コールバックで起きた例外は、そのまま外へ伝わる。

        Returns:
            None: 値を返さない。
        """
        if warn:
            logger.warning("[mlib] %s", message.split("\n")[0])
        if show is not None:
            show(message)
