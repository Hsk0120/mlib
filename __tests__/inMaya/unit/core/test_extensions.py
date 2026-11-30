"""任意拡張の自動検出・依存不在・衝突・再読み込みを検証する。

あわせて次も確かめる。

- mlib.core の Object・NodeRegistry・extensions・reload_package の約束を固定する仕様テスト(担当D)。
"""

import importlib
import os
import sys
import tempfile
import unittest
from pathlib import Path

import mlib

mlib.reload()

from mlib.core import extensions


def mayapy_executable():
    """子プロセス用の mayapy を返す。

    Maya GUI 内では ``sys.executable`` が maya.exe になり、``-c`` を渡すと新しい GUI が起動してしまうため、
    同じフォルダーの mayapy を使う。見つからなければテストを skip する。

    Returns:
        str: mayapy のパス。
    """
    executable = Path(sys.executable)
    if executable.stem.lower() == "mayapy":
        return str(executable)
    candidate = executable.with_name("mayapy.exe" if os.name == "nt" else "mayapy")
    if not candidate.is_file():
        raise unittest.SkipTest(f"mayapy が見つからない: {candidate}")
    return str(candidate)


class ExtensionsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="mlib_extensions_")
        self.path = Path(self.temp.name)
        sys.path.insert(0, self.temp.name)

    def tearDown(self):
        sys.path.remove(self.temp.name)
        for name in list(sys.modules):
            if name.startswith("mlib_fixture_"):
                del sys.modules[name]
        mlib.reload()
        self.temp.cleanup()

    def package(self, name, body):
        path = self.path / name
        path.mkdir()
        (path / "__init__.py").write_text(body, encoding="utf-8")
        importlib.invalidate_caches()
        return path

    def wrappers(self, path, suffix, body, *, type_name, class_name):
        """実装と、公開名・型対応を明示するパッケージ入口を作成する。"""
        folder = path / suffix
        folder.mkdir()
        (folder / "__init__.py").write_text(
            f"from .sample import {class_name}\n__all__ = [{class_name!r}]\n_WRAPPER_CLASSES = {{{type_name!r}: {class_name}}}\n", encoding="utf-8"
        )
        (folder / "sample.py").write_text(body, encoding="utf-8")

    def test_discovery_reload_and_removal(self):
        """拡張のnodes・plugsはmlib.reloadで登録されて再読み込みでクラスが作り直され、対応表から外すと登録も消える。"""
        path = self.package("mlib_fixture_valid", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        self.wrappers(path, "nodes", "from mlib.nodes import Node\nclass Sample(Node): pass\n", type_name="fixtureNode", class_name="Sample")
        self.wrappers(path, "plugs", "from mlib.plugs import Plug\nclass SamplePlug(Plug): pass\n", type_name="fixtureData", class_name="SamplePlug")
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()["mlib_fixture_valid"]["state"], "loaded")
        old = mlib.Node._registry.lookup("fixtureNode")
        self.assertTrue(issubclass(old, mlib.Node))
        self.assertIsNotNone(mlib.Plug._registry.lookup("fixtureData"))
        mlib.reload()
        new = mlib.Node._registry.lookup("fixtureNode")
        self.assertIsNot(old, new)
        self.assertTrue(issubclass(new, mlib.Node))
        (path / "nodes" / "sample.py").unlink()
        (path / "nodes" / "__init__.py").write_text("__all__ = []\n_WRAPPER_CLASSES = {}\n", encoding="utf-8")
        mlib.reload()
        self.assertIsNone(mlib.Node._registry.lookup("fixtureNode"))

    def test_unavailable_and_unmarked(self):
        """is_availableがFalseの拡張はunavailable、MLIB_EXTENSION_APIの無いパッケージはskippedになる。"""
        self.package("mlib_fixture_unavailable", "MLIB_EXTENSION_API = 1\ndef is_available(): return False\n")
        self.package("mlib_fixture_unmarked", "")
        mlib.reload()
        states = mlib.core.extensions.status()
        self.assertEqual(states["mlib_fixture_unavailable"]["state"], "unavailable")
        self.assertEqual(states["mlib_fixture_unmarked"]["state"], "skipped")

    def test_cross_extension_dependency_is_rejected_before_wrapper_import(self):
        """他拡張の継承・関数内importは登録前に拒否する。"""
        base = self.package("mlib_fixture_zbase", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        self.wrappers(base, "nodes", "from mlib.nodes import Node\nclass Base(Node): pass\n", type_name="fixtureBase", class_name="Base")
        child = self.package("mlib_fixture_achild", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        self.wrappers(
            child, "nodes", "from mlib_fixture_zbase.nodes.sample import Base\nclass Child(Base): pass\n", type_name="fixtureChild", class_name="Child"
        )
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()["mlib_fixture_achild"]["state"], "error")
        self.assertNotIn("mlib_fixture_achild.nodes", sys.modules)
        self.assertIsNone(mlib.Node._registry.lookup("fixtureChild"))
        self.assertEqual(mlib.core.extensions.status()["mlib_fixture_zbase"]["state"], "loaded")

    def test_failed_import_recovers_on_first_reload(self):
        """親のimport失敗で孤立した子も更新し、探索パスから外した場合も解除する。"""
        name = "mlib_fixture_recovery"
        path = self.package(name, 'from . import config\nraise RuntimeError("broken initialization")\n')
        (path / "config.py").write_text("VALUE = 1\n", encoding="utf-8")
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()[name]["state"], "error")
        self.assertNotIn(name, sys.modules)
        self.assertIn(name + ".config", sys.modules)
        (path / "config.py").write_text("VALUE = 22222\n", encoding="utf-8")
        (path / "__init__.py").write_text("from . import config\nMLIB_EXTENSION_API = 1\ndef is_available(): return config.VALUE == 22222\n", encoding="utf-8")
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()[name]["state"], "loaded")
        self.assertEqual(sys.modules[name + ".config"].VALUE, 22222)
        # 再び失敗させ、親がない状態で探索パスからも削除する。
        (path / "__init__.py").write_text('from . import config\nraise RuntimeError("again")\n', encoding="utf-8")
        mlib.reload()
        sys.path.remove(self.temp.name)
        try:
            mlib.reload()
            self.assertNotIn(name + ".config", sys.modules)
        finally:
            sys.path.insert(0, self.temp.name)

    def test_unavailable_extension_does_not_parse_implementation(self):
        """利用不可なら現Pythonで読めない実装を解析せず、利用可能時は検証する。"""
        name = "mlib_fixture_optional"
        path = self.package(name, "MLIB_EXTENSION_API = 1\ndef is_available(): return False\n")
        # バージョンに依存せず、解析されると必ず失敗する構文で検証する。
        (path / "implementation.py").write_text("def invalid(\n", encoding="utf-8")
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()[name]["state"], "unavailable")
        self.assertNotIn(name + ".implementation", sys.modules)
        (path / "__init__.py").write_text("MLIB_EXTENSION_API = 1\ndef is_available(): return True\n", encoding="utf-8")
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()[name]["state"], "error")

    def test_reload_removes_all_extensions_before_reimport(self):
        """名前順で後の拡張も最初の再import前に解除し、SDKは保持する。"""
        import types

        self.package("mlib_fixture_zlast", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        first = self.package("mlib_fixture_afirst", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        mlib.reload()
        sdk = types.ModuleType("fixture_external_sdk")
        sys.modules[sdk.__name__] = sdk
        try:
            (first / "__init__.py").write_text(
                'import sys\nassert "mlib_fixture_zlast" not in sys.modules\nMLIB_EXTENSION_API = 1\ndef is_available(): return True\n', encoding="utf-8"
            )
            mlib.reload()
            self.assertEqual(mlib.core.extensions.status()["mlib_fixture_afirst"]["state"], "loaded")
            self.assertIs(sys.modules[sdk.__name__], sdk)
        finally:
            sys.modules.pop(sdk.__name__, None)

    def test_reentrant_reload_preserves_modules(self):
        """初期化中のreload要求は、一部だけ解除せず拒否する。"""
        from unittest import mock

        self.package("mlib_fixture_reentry", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        mlib.reload()
        module = sys.modules["mlib_fixture_reentry"]
        with mock.patch.object(mlib.core.extensions, "_loading", True):
            with self.assertRaises(RuntimeError):
                mlib.reload()
        self.assertIs(sys.modules["mlib_fixture_reentry"], module)

    def test_collision_is_atomic_and_errors_visible(self):
        """登録済みの型名と重なる拡張はerrorになって一部だけの登録を残さず、is_availableの例外はreasonに出る。"""
        path = self.package("mlib_fixture_conflict", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        self.wrappers(path, "nodes", "from mlib.nodes import Node\nclass Sample(Node): pass\n", type_name="fixturePartial", class_name="Sample")
        self.wrappers(path, "plugs", "from mlib.plugs import Plug\nclass Sample(Plug): pass\n", type_name="double3", class_name="Sample")
        self.package("mlib_fixture_broken", 'MLIB_EXTENSION_API = 1\ndef is_available(): raise RuntimeError("SDK broken")\n')
        mlib.reload()
        states = mlib.core.extensions.status()
        self.assertEqual(states["mlib_fixture_conflict"]["state"], "error")
        self.assertIsNone(mlib.Node._registry.lookup("fixturePartial"))
        self.assertEqual(states["mlib_fixture_broken"]["reason"], "SDK broken")
        self.assertIsNotNone(mlib.Node._registry.lookup("transform"))

    def test_registration_failure_restores_both_registries(self):
        """登録途中の障害で先に登録したnodesの型対応も戻す。"""
        from unittest import mock

        path = self.package("mlib_fixture_atomic", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        self.wrappers(path, "nodes", "from mlib.nodes import Node\nclass AtomicNode(Node): pass\n", type_name="fixtureAtomicNode", class_name="AtomicNode")
        self.wrappers(path, "plugs", "from mlib.plugs import Plug\nclass AtomicPlug(Plug): pass\n", type_name="fixtureAtomicPlug", class_name="AtomicPlug")
        registry = mlib.Plug._registry
        original = registry.register

        def reject(key, cls):
            """指定型の登録直後に障害を発生させる。"""
            original(key, cls)
            if key == "fixtureAtomicPlug":
                raise RuntimeError("registration interrupted")

        with mock.patch.object(registry, "register", side_effect=reject):
            mlib.core.extensions._initialize()
        self.assertIsNone(mlib.Node._registry.lookup("fixtureAtomicNode"))
        self.assertIsNone(registry.lookup("fixtureAtomicPlug"))
        # 明示importでの公開は型登録と独立し、登録失敗で名前を書き換えない。
        self.assertTrue(hasattr(sys.modules["mlib_fixture_atomic.nodes"], "AtomicNode"))
        self.assertEqual(mlib.core.extensions.status()["mlib_fixture_atomic"]["state"], "error")
        self.assertIsNotNone(mlib.Node._registry.lookup("transform"))

    def test_unlisted_wrapper_is_not_imported_or_registered(self):
        """実装ファイルを置くだけでは公開・型登録されない。"""
        name = "mlib_fixture_explicit"
        path = self.package(name, "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        folder = path / "nodes"
        folder.mkdir()
        (folder / "__init__.py").write_text("__all__ = []\n_WRAPPER_CLASSES = {}\n", encoding="utf-8")
        (folder / "sample.py").write_text("from mlib.nodes import Node\nclass Sample(Node): pass\n", encoding="utf-8")
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()[name]["state"], "loaded")
        self.assertNotIn(name + ".nodes.sample", sys.modules)
        self.assertFalse(hasattr(sys.modules[name + ".nodes"], "Sample"))

    def test_invalid_declaration_does_not_register_other_kinds(self):
        """型対応の不正な値は登録前に検出する。"""
        name = "mlib_fixture_invalidmap"
        path = self.package(name, "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        self.wrappers(path, "nodes", "from mlib.nodes import Node\nclass Sample(Node): pass\n", type_name="fixtureInvalidMapNode", class_name="Sample")
        folder = path / "plugs"
        folder.mkdir()
        (folder / "__init__.py").write_text('_WRAPPER_CLASSES = {"invalid": object()}\n', encoding="utf-8")
        mlib.reload()
        self.assertEqual(mlib.core.extensions.status()[name]["state"], "error")
        self.assertIsNone(mlib.Node._registry.lookup("fixtureInvalidMapNode"))

    def assertExtensionError(self, name, pattern):
        """拡張の状態がerrorで、理由が指定の文言を含むことを確かめる。"""
        state = mlib.core.extensions.status()[name]
        self.assertEqual(state["state"], "error")
        self.assertRegex(state["reason"], pattern)

    def test_invalid_declarations_are_reported(self):
        """is_availableが呼べない・型対応がマッピングでない・型名がstrでないか空の拡張はerrorにして登録しない。"""
        self.package("mlib_fixture_notcallable", "MLIB_EXTENSION_API = 1\nis_available = True\n")
        sample = "from mlib.nodes import Node\nclass Sample(Node): pass\n"
        cases = {
            "mlib_fixture_notmapping": ("_WRAPPER_CLASSES = [1]\n", "マッピング"),
            "mlib_fixture_intkey": (sample + "_WRAPPER_CLASSES = {1: Sample}\n", "strで指定"),
            "mlib_fixture_emptykey": (sample + "_WRAPPER_CLASSES = {'': Sample}\n", "空でない文字列"),
        }
        for name, (body, _) in cases.items():
            path = self.package(name, "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
            (path / "nodes").mkdir()
            (path / "nodes" / "__init__.py").write_text(body, encoding="utf-8")
        mlib.reload()
        self.assertExtensionError("mlib_fixture_notcallable", "呼び出せる")
        for name, (_, pattern) in cases.items():
            with self.subTest(name=name):
                self.assertExtensionError(name, pattern)
        self.assertIsNotNone(mlib.Node._registry.lookup("transform"))

    def test_dynamic_import_of_other_extension_class_is_rejected(self):
        """静的な検査をすり抜けて、ほかの拡張のクラスを継承したラッパーもerrorにする。"""
        base = self.package("mlib_fixture_dynbase", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        self.wrappers(base, "nodes", "from mlib.nodes import Node\nclass Base(Node): pass\n", type_name="fixtureDynBase", class_name="Base")
        child = self.package("mlib_fixture_dynchild", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        body = "import importlib\nBase = importlib.import_module('mlib_fixture_' + 'dynbase.nodes.sample').Base\nclass Child(Base): pass\n"
        self.wrappers(child, "nodes", body, type_name="fixtureDynChild", class_name="Child")
        mlib.reload()
        self.assertExtensionError("mlib_fixture_dynchild", "ほかの拡張のクラス")
        self.assertIsNone(mlib.Node._registry.lookup("fixtureDynChild"))
        self.assertIsNotNone(mlib.Node._registry.lookup("fixtureDynBase"))

    def test_duplicate_locations_are_reported(self):
        """同じ名前の拡張が2つの探索パスにあればerrorにする。"""
        self.package("mlib_fixture_twice", "MLIB_EXTENSION_API = 1\ndef is_available(): return True\n")
        other = tempfile.TemporaryDirectory(prefix="mlib_extensions_other_")
        self.addCleanup(other.cleanup)
        (Path(other.name) / "mlib_fixture_twice").mkdir()
        (Path(other.name) / "mlib_fixture_twice" / "__init__.py").write_text("MLIB_EXTENSION_API = 1\n", encoding="utf-8")
        sys.path.insert(0, other.name)
        self.addCleanup(sys.path.remove, other.name)
        importlib.invalidate_caches()
        mlib.reload()
        self.assertExtensionError("mlib_fixture_twice", "重複")

    def test_internal_guards(self):
        """探索パスが読めない場合・拡張の初期化中・読み込み中の再入を、例外か何もしない扱いにする。"""
        from unittest import mock

        with mock.patch.object(Path, "iterdir", side_effect=PermissionError("denied")):
            self.assertFalse(extensions._may_contain_candidate(self.temp.name))
        fake = mock.Mock()
        fake.path = None
        with mock.patch.object(extensions.pkgutil, "get_importer", return_value=fake), mock.patch.object(
            extensions.importlib.machinery, "FileFinder", type(fake)
        ):
            self.assertFalse(extensions._may_contain_candidate(self.temp.name))
        module = mock.Mock()
        module.__spec__ = mock.Mock(_initializing=True)
        with mock.patch.dict(sys.modules, {"mlib_fixture_initializing": module}), self.assertRaisesRegex(RuntimeError, "importしないでください"):
            extensions._load_candidate("mlib_fixture_initializing", {self.temp.name})
        before = extensions.status()
        with mock.patch.object(extensions, "_loading", True), mock.patch.object(extensions, "_find_candidates") as find:
            extensions._initialize()
        find.assert_not_called()
        self.assertEqual(extensions.status(), before)


class ExtensionsSpecTest(unittest.TestCase):
    """extensionsの照会が記録を変更しないことを固定する。"""

    def test_status_is_a_copy(self):
        """status()は初期化記録のコピーを返し、変更しても記録は変わらない。"""
        first = extensions.status()
        self.assertIsInstance(first, dict)
        first["mlib_spec_d_fake"] = {"state": "loaded"}
        for record in first.values():
            record["state"] = "changed"
        self.assertNotIn("mlib_spec_d_fake", extensions.status())
        self.assertNotIn("changed", [record.get("state") for record in extensions.status().values()])

    def test_diagnostics_shape_and_no_side_effects(self):
        """getDiagnostics()は拡張名ごとにinitialization・available・reasonを返し、記録を変えない。"""
        before = extensions.status()
        diagnostics = extensions.getDiagnostics()
        self.assertIsInstance(diagnostics, dict)
        for name, record in diagnostics.items():
            self.assertTrue(name.startswith("mlib_"))
            self.assertEqual(set(record), {"initialization", "available", "reason"})
            self.assertIn(record["available"], (True, False, None))
        self.assertEqual(extensions.status(), before)
        self.assertEqual(sorted(extensions.__all__), ["getDiagnostics", "status"])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
