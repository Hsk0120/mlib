"""``mlib.common.pluginPackage`` のテスト。

- mlib.common の版比較・Module・PluginPackage を検証するMaya内テスト。
- mlib.common の公開APIの約束を固定する仕様テスト(担当D)。
"""

import logging
import sys
import unittest
from unittest import mock

import maya.cmds as cmds

import mlib

mlib.reload()

import mlib.common.pluginPackage as package_module
from mlib.common import LOAD_FAILED, LOADED, MISSING, OUTDATED, SKIPPED, Module, Plugin, PluginPackage, Version


def _versions(installed, loadedVersion=None):
    """PluginPackage.getVersion の代わりを作る(loaded で登録されている版とロードされている版を分ける)。

    Args:
        installed (Sequence[int] | None): ``getVersion()`` が返す版の数字。Noneなら版なし。
        loadedVersion (Sequence[int] | None): ``getVersion(loaded=True)`` が返す版の数字。Noneなら版なし。

    Returns:
        Callable: ``getVersion`` と同じ引数を受ける関数。
    """

    def getVersion(self, *, loaded=False):
        return Version.parse(loadedVersion if loaded else installed)

    return getVersion


class FakeCmds:
    """cmds のうち PluginPackage が使う関数だけを持つ代役。"""

    def __init__(self, year="2027", batch=False):
        self.year = year
        self.batch = batch
        self.warnings = []
        self.dialogs = []

    def about(self, version=False, batch=False):
        return self.year if version else self.batch

    def warning(self, message, *args, **kwargs):
        """標準logging形式の警告を、展開後の文字列として記録する。

        Args:
            message (object): 警告本文または書式文字列。
            *args (object): 書式文字列へ渡す引数。
            **kwargs (object): loggingの追加設定。この代役では本文だけを記録する。

        Returns:
            None: 値を返さない。
        """
        record = logging.LogRecord("mlib", logging.WARNING, "", 0, message, args, None)
        self.warnings.append(record.getMessage())

    def confirmDialog(self, **kwargs):
        self.dialogs.append(kwargs)


class PluginPackageFlowTest(unittest.TestCase):
    """導入状況ごとの動作(Maya のバージョンやインストール状況に依存しない)。"""

    def setUp(self):
        self.fake = FakeCmds("2027")
        self.shown = []
        patcher = mock.patch.object(package_module, "cmds", self.fake)
        patcher.start()
        self.addCleanup(patcher.stop)
        warning_patcher = mock.patch.object(package_module.logger, "warning", self.fake.warning)
        warning_patcher.start()
        self.addCleanup(warning_patcher.stop)

    def make(self, **kwargs):
        options = dict(plugins=("pluginA", "pluginB"), module="ModuleX", versionPlugin="pluginA", minimumVersion="3.0.0", minimumMaya=2025)
        options.update(kwargs)
        return PluginPackage("ProductX", **options)

    def run_flow(self, package, installed, loadedVersion=None, failed=()):
        with mock.patch.object(PluginPackage, "getVersion", _versions(installed, loadedVersion)), mock.patch.object(
            PluginPackage, "loadPlugins", return_value=list(failed)
        ) as loader:
            result = package.tryLoad(dialog=self.shown.append)
        return result, loader

    def test_constructor_validation(self):
        """PluginPackageは空の名前・pluginsなし・不正なminimumVersionでValueError、名前がNoneでTypeError、Pluginは文字列以外でTypeError。"""
        with self.assertRaises(ValueError):
            PluginPackage("", plugins=("a",))
        with self.assertRaises(TypeError):
            PluginPackage(None, plugins=("a",))
        with self.assertRaises(ValueError):
            PluginPackage("x")
        with self.assertRaises(ValueError):
            PluginPackage("x", plugins=("a",), minimumVersion="bad")
        with self.assertRaises(TypeError):
            Plugin(3)

    def test_accessors_and_defaults(self):
        """name・plugins・module・minimumVersion・minimumMayaは渡した値を返し、省いたものはNone。"""
        package = self.make()
        self.assertEqual(package.name, "ProductX")
        self.assertEqual([p.name for p in package.plugins], ["pluginA", "pluginB"])
        self.assertEqual(str(package.module), "ModuleX")
        self.assertEqual(package.minimumVersion, Version((3, 0, 0)))
        self.assertEqual(package.minimumMaya, 2025)
        self.assertIn("ProductX", repr(package))
        default = PluginPackage("y", plugins=("first", "second"))
        self.assertIsNone(default.module)
        self.assertIsNone(default.minimumVersion)
        self.assertIsNone(default.minimumMaya)

    def test_old_maya_is_skipped(self):
        """MayaがminimumMayaより古いとtryLoadはSKIPPEDを返し、ロードもダイアログの表示も行わない。"""
        self.fake.year = "2024"
        result, loader = self.run_flow(self.make(), (3, 0, 0, 0))
        self.assertEqual(result, SKIPPED)
        loader.assert_not_called()
        self.assertEqual(self.shown, [])

    def test_supported_version_loads_without_dialog(self):
        """必要な版が入っていればtryLoadはLOADEDを返し、ダイアログも警告も出さない。"""
        result, loader = self.run_flow(self.make(), (3, 0, 0, 0), loadedVersion=(3, 0, 0, 0))
        self.assertEqual(result, LOADED)
        loader.assert_called_once_with()
        self.assertEqual(self.shown, [])
        self.assertEqual(self.fake.warnings, [])

    def test_silent_initialization_failure_is_not_loaded(self):
        """Mayaが初期化失敗を例外にしない場合もLOAD_FAILEDを返す。"""
        with mock.patch.object(PluginPackage, "getVersion", _versions((3, 0, 0))), mock.patch.object(cmds, "loadPlugin", return_value=None), mock.patch.object(
            Plugin, "isLoaded", return_value=False
        ):
            result = self.make().tryLoad(dialog=self.shown.append)
        self.assertEqual(result, LOAD_FAILED)
        self.assertEqual(len(self.fake.warnings), 2)
        self.assertIn("pluginA", self.fake.warnings[0])
        self.assertIn("pluginB", self.fake.warnings[1])
        self.assertEqual(self.shown, [])

    def test_newer_version_is_accepted(self):
        """必要な版より新しい版でもtryLoadはLOADEDを返す。"""
        result, _ = self.run_flow(self.make(), (3, 1, 0, 8), loadedVersion=(3, 1, 0, 8))
        self.assertEqual(result, LOADED)

    def test_missing_shows_dialog_and_does_not_load(self):
        """入っていなければtryLoadはMISSINGを返し、ロードせずに案内のダイアログと警告を1回ずつ出す。"""
        result, loader = self.run_flow(self.make(), None)
        self.assertEqual(result, MISSING)
        loader.assert_not_called()
        self.assertEqual(len(self.shown), 1)
        for text in ("ProductX 3.0.0", "インストール", "2027", "なし"):
            self.assertIn(text, self.shown[0])
        self.assertEqual(len(self.fake.warnings), 1)

    def test_old_version_is_missing(self):
        """入っている版が古いとtryLoadはMISSINGを返してロードせず、ダイアログに今の版を表示する。"""
        result, loader = self.run_flow(self.make(), (2, 15, 0, 0))
        self.assertEqual(result, MISSING)
        loader.assert_not_called()
        self.assertIn("2.15.0.0", self.shown[0])

    def test_already_loaded_old_plugin_is_reported(self):
        """ロード済みのプラグインの版が古いとtryLoadはOUTDATEDを返し、ダイアログを1回出す。"""
        result, _ = self.run_flow(self.make(), (3, 0, 0, 0), loadedVersion=(2, 15, 0, 0))
        self.assertEqual(result, OUTDATED)
        self.assertEqual(len(self.shown), 1)

    def test_load_failure_is_reported_without_dialog(self):
        """プラグインのロードに失敗するとtryLoadはLOAD_FAILEDを返し、ダイアログは出さない。"""
        result, _ = self.run_flow(self.make(), (3, 0, 0, 0), failed=["pluginB"])
        self.assertEqual(result, LOAD_FAILED)
        self.assertEqual(self.shown, [])

    def test_no_minimum_version_only_needs_installation(self):
        """minimumVersionがNoneなら、版に関係なく入っていればロードしてLOADEDを返す。"""
        package = self.make(minimumVersion=None)
        result, loader = self.run_flow(package, (1, 0))
        self.assertEqual(result, LOADED)
        loader.assert_called_once_with()

    def test_is_installed_without_minimum_version(self):
        """minimumVersionが無ければ、版が取れるか、モジュール・プラグインのどれかが登録されていれば入っているとする。"""
        package = self.make(minimumVersion=None)
        registered = {"module": False, "plugins": []}
        with mock.patch.object(PluginPackage, "getVersion", _versions((1, 0))):
            self.assertTrue(package.isInstalled())
        with mock.patch.object(PluginPackage, "getVersion", _versions(None)), mock.patch.object(
            Module, "isRegistered", lambda module: registered["module"]
        ), mock.patch.object(Plugin, "isRegistered", lambda plugin: plugin.name in registered["plugins"]):
            self.assertFalse(package.isInstalled())
            registered["plugins"] = ["pluginB"]
            self.assertTrue(package.isInstalled())
            registered["plugins"] = []
            registered["module"] = True
            self.assertTrue(package.isInstalled())

    def test_is_installed_with_minimum_version(self):
        """minimumVersionがあれば、取れた版がそれ以上のときだけ入っているとする。"""
        package = self.make(minimumVersion="3.0.0")
        for installed, expected in (((3, 0, 0), True), ((3, 1), True), ((2, 9, 9), False), (None, False)):
            with self.subTest(installed=installed), mock.patch.object(PluginPackage, "getVersion", _versions(installed)):
                self.assertIs(package.isInstalled(), expected)

    def test_dialog_options(self):
        """dialog=False・warn=Falseならダイアログも警告も出さず、既定では警告アイコンのダイアログを1回出す。"""
        package = self.make()
        with mock.patch.object(PluginPackage, "getVersion", _versions(None)):
            self.assertEqual(package.tryLoad(dialog=False, warn=False), MISSING)
            self.assertEqual(self.fake.dialogs, [])
            self.assertEqual(self.fake.warnings, [])
            self.assertEqual(package.tryLoad(), MISSING)
        self.assertEqual(len(self.fake.dialogs), 1)
        self.assertIn("ProductX", self.fake.dialogs[0]["title"])
        self.assertEqual(self.fake.dialogs[0]["icon"], "warning")

    def test_dialog_is_skipped_in_batch(self):
        """バッチモードではtryLoadがMISSINGを返してもダイアログを出さない。"""
        self.fake.batch = True
        package = self.make()
        with mock.patch.object(PluginPackage, "getVersion", _versions(None)):
            self.assertEqual(package.tryLoad(), MISSING)
        self.assertEqual(self.fake.dialogs, [])

    def test_custom_install_hint(self):
        """installHintに渡した文がgetMessageの文に入る。"""
        package = self.make(installHint="社内サーバーから入手してください。")
        self.assertIn("社内サーバー", package.getMessage())


class PluginPackageRealTest(unittest.TestCase):
    """実際の Maya に対する確認。"""

    def test_unknown_package_is_not_installed(self):
        """存在しないパッケージはgetVersionがNone、isInstalledがFalseで、tryLoadはMISSINGを返してdialogを1回呼ぶ。"""
        package = PluginPackage("Unknown", plugins=("mlibDoesNotExistPlugin123",), module="mlibDoesNotExistModule123", minimumVersion="1.0")
        self.assertIsNone(package.getVersion())
        self.assertIsNone(package.getVersion(loaded=True))
        self.assertFalse(package.isInstalled())
        shown = []
        self.assertEqual(package.tryLoad(dialog=shown.append), MISSING)
        self.assertEqual(len(shown), 1)

    def test_standard_plugin_package_loads(self):
        """標準のmatrixNodesのパッケージはtryLoadでLOADEDになり、loaded=TrueのgetVersionはPluginの版と同じ。"""
        name = "matrixNodes"
        was_loaded = cmds.pluginInfo(name, query=True, loaded=True)
        try:
            package = PluginPackage("Matrix nodes", plugins=(name,))
            self.assertEqual(package.tryLoad(dialog=False), LOADED)
            self.assertTrue(package.isInstalled())
            self.assertTrue(cmds.pluginInfo(name, query=True, loaded=True))
            self.assertEqual(package.getVersion(loaded=True), Plugin(name).getVersion())
        finally:
            if not was_loaded and cmds.pluginInfo(name, query=True, loaded=True):
                cmds.unloadPlugin(name)

    def test_unknown_package_without_minimum_version_is_missing_after_load_fails(self):
        """minimumVersionの無い存在しないパッケージは、tryLoadがMISSINGを返してdialogを1回呼ぶ。"""
        package = PluginPackage("Unknown", plugins=("mlibDoesNotExistPlugin123",))
        shown = []
        self.assertEqual(package.tryLoad(dialog=shown.append), MISSING)
        self.assertEqual(len(shown), 1)

    def test_load_plugins_and_queries_match_cmds(self):
        """loadPlugins は読めないものを返して残りを読み込み(Undoに記録しない)、版・Mayaの年・文は cmds の照会と一致する。"""
        name = "quatNodes"
        was_loaded = cmds.pluginInfo(name, query=True, loaded=True)
        year = int(cmds.about(majorVersion=True))
        try:
            if was_loaded:
                cmds.flushUndo()
                cmds.unloadPlugin(name)
            package = PluginPackage("Quat nodes", plugins=(name, "mlibDoesNotExistPlugin123"), minimumMaya=year)
            cmds.flushUndo()
            with mock.patch.object(package_module.logger, "warning") as warning:
                failed = package.loadPlugins()
            self.assertEqual([plugin.name for plugin in failed], ["mlibDoesNotExistPlugin123"])
            warning.assert_called_once()
            self.assertTrue(cmds.pluginInfo(name, query=True, loaded=True))
            self.assertTrue(cmds.undoInfo(query=True, undoQueueEmpty=True))
            self.assertEqual(Plugin(name).getVersion(text=True), cmds.pluginInfo(name, query=True, version=True) or None)
            self.assertEqual(package.getVersion(loaded=True), Version.parse(cmds.pluginInfo(name, query=True, version=True)))
            self.assertTrue(package.isMayaSupported())
            self.assertFalse(PluginPackage("Quat nodes", plugins=(name,), minimumMaya=year + 1).isMayaSupported())
            message = package.getMessage(foundVersion=Version("1.2"))
            self.assertIn(f"Maya {year}", message)
            self.assertIn("1.2", message)
        finally:
            loaded = cmds.pluginInfo(name, query=True, loaded=True)
            if was_loaded and not loaded:
                cmds.loadPlugin(name, quiet=True)
            elif not was_loaded and loaded:
                cmds.flushUndo()
                cmds.unloadPlugin(name)

    def test_installed_version_falls_back_to_plugin_version(self):
        """モジュールが無ければgetVersionはプラグインの版を返し、loadedがbool以外ならTypeError。"""
        package = PluginPackage("Matrix nodes", plugins=("matrixNodes",), module="mlibDoesNotExistModule123")
        self.assertEqual(package.getVersion(), Plugin("matrixNodes").getVersion())
        self.assertEqual(package.getVersion(loaded=False), package.getVersion())
        for value in (1, "yes", None):
            with self.subTest(loaded=value), self.assertRaises(TypeError):
                package.getVersion(loaded=value)


class BifrostTest(unittest.TestCase):
    """実際に導入されている Bifrost での確認(Maya 2025以降で 3.0.0 以降が導入済みの場合)。"""

    def setUp(self):
        year = int(str(cmds.about(version=True)).split(".")[0])
        self.package = PluginPackage(
            "Bifrost",
            plugins=("mayaVnnPlugin", "bifrostGraph", "flowWedging"),
            module="Bifrost",
            versionPlugin="bifrostGraph",
            minimumVersion="3.0.0",
            minimumMaya=2025,
        )
        if year < 2025 or not self.package.isInstalled():
            self.skipTest("Maya 2025以降でBifrost 3.0.0以降が導入された環境でのみ実行する")

    def test_try_load(self):
        """BifrostのパッケージはtryLoadでLOADEDになり、全プラグインがロードされて版は3.0.0以上。"""
        shown = []
        self.assertEqual(self.package.tryLoad(dialog=shown.append), LOADED)
        self.assertEqual(shown, [])
        for plugin in self.package.plugins:
            self.assertTrue(plugin.isLoaded(), plugin.name)
        self.assertTrue(self.package.getVersion(loaded=True).isAtLeast("3.0.0"))

    def test_too_new_version_is_reported_missing(self):
        """minimumVersionが入っている版より新しいとtryLoadはMISSINGを返し、ダイアログに必要な版を表示する。"""
        package = PluginPackage("Bifrost", plugins=("bifrostGraph",), module="Bifrost", minimumVersion="99.0")
        shown = []
        self.assertEqual(package.tryLoad(dialog=shown.append), MISSING)
        self.assertIn("99.0", shown[0])


def _maya_year():
    """現在のMayaの年版を cmds から独立に求める。

    Returns:
        int: 2027などの年版。
    """
    return int(str(cmds.about(version=True)).split(".")[0])


class PluginPackageSpecTest(unittest.TestCase):
    """PluginPackageのMaya版判定・生成時検証・ロードしない経路を固定する。"""

    missing_plugin = "mlibSpecDMissingPlugin"

    def test_is_maya_supported_compares_year(self):
        """minimumMayaが未指定または現在の年以下ならTrue、より新しい年ならFalse。"""
        year = _maya_year()
        self.assertTrue(PluginPackage("Product", plugins=[self.missing_plugin]).isMayaSupported())
        self.assertTrue(PluginPackage("Product", plugins=[self.missing_plugin], minimumMaya=year).isMayaSupported())
        self.assertTrue(PluginPackage("Product", plugins=[self.missing_plugin], minimumMaya=year - 1).isMayaSupported())
        self.assertFalse(PluginPackage("Product", plugins=[self.missing_plugin], minimumMaya=year + 1).isMayaSupported())
        # minimumMayaはint()で正規化して保持する。
        package = PluginPackage("Product", plugins=[self.missing_plugin], minimumMaya=str(year + 1))
        self.assertEqual(package.minimumMaya, year + 1)
        self.assertFalse(package.isMayaSupported())

    def test_unsupported_maya_skips_without_loading_or_notifying(self):
        """対象外のMayaではプラグインを照会・ロードせずSKIPPEDを返し、通知もしない。"""
        notified = []
        package = PluginPackage("Product", plugins=[self.missing_plugin], minimumMaya=_maya_year() + 1)
        with mock.patch.object(PluginPackage, "loadPlugins", side_effect=AssertionError("loaded")):
            self.assertEqual(package.tryLoad(dialog=notified.append, warn=False), SKIPPED)
        self.assertEqual(notified, [])

    def test_constructor_validation(self):
        """名前・プラグイン・最小版・最小Mayaの不正はValueError/TypeError。"""
        with self.assertRaises(ValueError):
            PluginPackage("", plugins=[self.missing_plugin])
        with self.assertRaises(TypeError):
            PluginPackage(None, plugins=[self.missing_plugin])
        with self.assertRaises(ValueError):
            PluginPackage("Product")
        with self.assertRaises(ValueError):
            PluginPackage("Product", plugins=[""])
        with self.assertRaises(TypeError):
            PluginPackage("Product", plugins=[5])
        with self.assertRaises(TypeError):
            PluginPackage("Product", plugins=5)
        with self.assertRaises(ValueError):
            PluginPackage("Product", plugins=[self.missing_plugin], minimumVersion="beta")
        with self.assertRaises(TypeError):
            PluginPackage("Product", plugins=[self.missing_plugin], minimumMaya=[2025])

    def test_properties_do_not_query_maya_and_are_copies(self):
        """プロパティは保持値を返し、pluginsは独立したlist。"""
        package = PluginPackage("Product", plugins=["a", "b"], minimumVersion="3.1", minimumMaya=2024)
        self.assertEqual(package.name, "Product")
        plugins = package.plugins
        self.assertEqual([plugin.name for plugin in plugins], ["a", "b"])
        plugins.append("c")
        self.assertEqual(len(package.plugins), 2)
        self.assertIsNone(package.module)
        self.assertEqual(package.minimumVersion, Version("3.1"))
        self.assertEqual(package.minimumMaya, 2024)
        self.assertIn("Product", repr(package))

    def test_missing_plugin_without_minimum_version_is_missing(self):
        """最小版なしで全プラグインのロードに失敗すればMISSINGとし、通知文を一度渡す。"""
        notified = []
        package = PluginPackage("Product", plugins=[self.missing_plugin])
        self.assertEqual([plugin.name for plugin in package.loadPlugins()], [self.missing_plugin])
        self.assertEqual(package.tryLoad(dialog=notified.append, warn=False), MISSING)
        self.assertEqual(len(notified), 1)
        self.assertIn("Product", notified[0])
        self.assertIn(f"Maya {_maya_year()}", notified[0])

    def test_missing_minimum_version_skips_loading(self):
        """最小版を満たさない場合はロードせずMISSING。dialog=Falseは通知しない。"""
        package = PluginPackage("Product", plugins=[self.missing_plugin], minimumVersion="1.0")
        self.assertFalse(package.isInstalled())
        self.assertIsNone(package.getVersion())
        self.assertIsNone(package.getVersion(loaded=True))
        with mock.patch.object(PluginPackage, "loadPlugins", side_effect=AssertionError("loaded")):
            self.assertEqual(package.tryLoad(dialog=False, warn=False), MISSING)

    def test_show_dialog_does_nothing_in_batch(self):
        """バッチ・スタンドアロンではshowDialogはダイアログを出さずNoneを返す。"""
        if not cmds.about(batch=True):
            self.skipTest("UIを開くため、GUIでは確認しない")
        with mock.patch.object(cmds, "confirmDialog", side_effect=AssertionError("dialog")):
            self.assertIsNone(PluginPackage.showDialog("message"))

    def test_load_real_plugin_reports_loaded(self):
        """標準同梱プラグインはLOADEDとなり、版は取得できる。"""
        name = "matrixNodes"
        was_loaded = cmds.pluginInfo(name, query=True, loaded=True)
        try:
            package = PluginPackage("Matrix", plugins=[name])
            # 未ロードのプラグインは登録されていない場合があるため、ロード前のisInstalledは問わない。
            self.assertEqual(package.tryLoad(dialog=False, warn=False), LOADED)
            self.assertTrue(cmds.pluginInfo(name, query=True, loaded=True))
            self.assertIsNotNone(package.getVersion(loaded=True))
            self.assertTrue(package.isInstalled())
        finally:
            if not was_loaded and cmds.pluginInfo(name, query=True, loaded=True):
                cmds.unloadPlugin(name)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
