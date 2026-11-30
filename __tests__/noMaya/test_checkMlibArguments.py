"""Mayaを起動せず、引数の表との突き合わせ(``_tools/check_mlib_arguments.py``。A001〜A015)と整形を確かめる。"""

import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

import check_mlib_arguments as tool

Argument = tool.Argument

#: キーワード専用と決めた名前を、既定値つきの位置引数で受ける(A001)。
KEYWORD_AS_POSITIONAL = """
    class Item:
        def get(self, kind="a"):
            \"\"\"取得する。

            Args:
                kind (str): 種類。既定は ``"a"``。
            \"\"\"
"""
#: 同じ名前の引数の既定値が2通りある(表にあれば A002、無ければ A004)。
TWO_DEFAULTS = """
    class Item:
        def first(self, *, depth=1):
            \"\"\"1つ目。

            Args:
                depth (int): 深さ。既定は1。
            \"\"\"

        def second(self, *, depth=2):
            \"\"\"2つ目。

            Args:
                depth (int): 深さ。既定は2。
            \"\"\"
"""
#: bool の既定値を持つ位置引数(A003)。
BOOL_POSITIONAL = """
    class Item:
        def run(self, value, quiet=False):
            \"\"\"実行する。

            Args:
                value (int): 値。
                quiet (bool): Trueなら表示しない。既定はFalse。
            \"\"\"
"""
#: 同じ名前を、位置とキーワード専用の両方で受ける(A004)。
TWO_KINDS = """
    class Item:
        def first(self, depth=1):
            \"\"\"1つ目。

            Args:
                depth (int): 深さ。既定は1。
            \"\"\"

        def second(self, *, depth=1):
            \"\"\"2つ目。

            Args:
                depth (int): 深さ。既定は1。
            \"\"\"
"""
#: docstring が直せる形で崩れている(A010 の None・A011・A012・A014・A015)。
FIXABLE = """
    def write(value, worldSpace=False, *, fast=False, ws=False, name=None, check=False):
        \"\"\"書き込む。

        Args:
            value (float): 値。
            name (str): 名前。Noneなら付けない
            ws (bool): worldSpaceの別名。
            check (bool): 古い文。
            worldSpace (bool): Trueならワールド空間。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
        \"\"\"
"""
FIXED = """
    def write(value, worldSpace=False, *, name=None, fast=False, check=False, ws=False):
        \"\"\"書き込む。

        Args:
            value (float): 値。
            worldSpace (bool): Trueならワールド空間。既定はFalse。
            ws (bool): worldSpaceの短縮名。
            name (str | None): 名前。Noneなら付けない。既定はNone。
            fast (bool): TrueならUndoなしのOpenMaya更新。既定はFalse。
            check (bool): 新しい文。既定はFalse。
        \"\"\"
"""
#: 最初の引数でない、既定値つきの位置引数(A008)。scale は必須、worldSpace はどこでも位置でよい。
OPTIONAL_POSITIONAL = """
    class Item:
        def scale(self, scale, worldSpace=False, pivot=(0, 0, 0), count=1):
            \"\"\"拡大する。

            Args:
                scale (float): 倍率。
                worldSpace (bool): Trueならワールド空間。既定はFalse。
                pivot (tuple): 中心。既定は ``(0, 0, 0)``。
                count (int): 回数。既定は1。
            \"\"\"

        def first(self, axis="x"):
            \"\"\"最初の引数は位置でよい。

            Args:
                axis (str): 軸。既定は ``"x"``。
            \"\"\"
"""
#: 同じ名前の引数で、型の並びだけが違う(A016)。
UNION_ORDER = """
    def one(node=None):
        \"\"\"1つ目。

        Args:
            node (Node | str | None): 対象。既定はNone。
        \"\"\"


    def two(node=None):
        \"\"\"2つ目。

        Args:
            node (Node | str | None): 対象。既定はNone。
        \"\"\"


    def three(node=None):
        \"\"\"3つ目。

        Args:
            node (str | Node | None): 対象。既定はNone。
        \"\"\"
"""
#: ``--fix`` の確認に使う表。
FIX_TABLE = {
    "fast": Argument("fast", kind="keyword", default="False", text="TrueならUndoなしのOpenMaya更新。既定はFalse。"),
    "check": Argument("check", kind="keyword", default="False", text="新しい文。既定はFalse。", variants={"古い文。": "新しい文。既定はFalse。"}),
    "ws": Argument("ws", kind="keyword", text="worldSpaceの短縮名。", whole=True),
    "worldSpace": Argument("worldSpace", kind="positional", default="False"),
}


class ArgumentCheckTest(unittest.TestCase):
    """小さなパッケージを作り、検査の項目と表の効き方を確かめる。"""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name) / "package"
        self.root.mkdir()
        self.patch("PACKAGE_ROOT", self.root)
        self.patch("RST_PATH", self.root / "_docs" / "source" / "arguments.rst")
        self.patch("ARGUMENTS", {})
        self.patch("BOOL_POSITIONAL_ALLOWED", {})
        self.patch("POSITIONAL_ALLOWED", {})

    def patch(self, name, value):
        patcher = mock.patch.object(tool, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, source, name="module.py"):
        path = self.root / name
        path.write_text(textwrap.dedent(source).lstrip("\n"), encoding="utf-8", newline="\n")
        return path

    def codes(self, source=None):
        if source is not None:
            self.write(source)
        return [violation.code for violation in tool.check(tool.collect(self.root))]

    def test_keyword_name_received_by_position_is_reported(self):
        """表でキーワード専用と決めた名前を既定値つきの位置引数で受けると、A001を報告する。"""
        tool.ARGUMENTS["kind"] = Argument("種類", kind="keyword", default=tool.VARIES, reason="種類ごと")
        self.assertEqual(self.codes(KEYWORD_AS_POSITIONAL), ["A001"])

    def test_kind_allowance_removes_the_report(self):
        """kindAllowedに書いたメソッドでは、A001を報告しない。"""
        tool.ARGUMENTS["kind"] = Argument("種類", kind="keyword", kindAllowed={"Item.get": "主な値"})
        self.assertEqual(self.codes(KEYWORD_AS_POSITIONAL), [])

    def test_required_argument_may_be_positional(self):
        """既定値の無い必須の引数は、キーワード専用と決めた名前でも位置で受けてよい。"""
        tool.ARGUMENTS["kind"] = Argument("種類", kind="keyword")
        self.assertEqual(self.codes(KEYWORD_AS_POSITIONAL.replace('kind="a"', "kind").replace(' 既定は ``"a"``。', "")), [])

    def test_default_that_differs_from_the_table_is_reported(self):
        """既定値が表と違う引数は、A002を報告する。"""
        tool.ARGUMENTS["depth"] = Argument("深さ", kind="keyword", default="1")
        self.assertEqual(self.codes(TWO_DEFAULTS), ["A002"])

    def test_default_allowance_and_varies_remove_the_report(self):
        """defaultAllowedに書いたメソッドと、既定値がVARIESの名前では、A002を報告しない。"""
        tool.ARGUMENTS["depth"] = Argument("深さ", kind="keyword", default="1", defaultAllowed={"Item.second": "理由"})
        self.assertEqual(self.codes(TWO_DEFAULTS), [])
        tool.ARGUMENTS["depth"] = Argument("深さ", kind="keyword", default=tool.VARIES, reason="理由")
        self.assertEqual(self.codes(), [])

    def test_bool_positional_argument_is_reported(self):
        """boolの既定値を持つ位置引数は、A003を報告する。"""
        self.assertEqual(self.codes(BOOL_POSITIONAL), ["A003"])

    def test_bool_positional_is_allowed_by_the_tables(self):
        """BOOL_POSITIONAL_ALLOWEDに書くか、表で位置引数と決めた名前なら、A003を報告しない。"""
        tool.BOOL_POSITIONAL_ALLOWED["Item.run"] = {"quiet": "理由"}
        self.assertEqual(self.codes(BOOL_POSITIONAL), [])
        tool.BOOL_POSITIONAL_ALLOWED.clear()
        tool.ARGUMENTS["quiet"] = Argument("表示しない", kind="positional", default="False")
        self.assertEqual(self.codes(), [])

    def test_optional_positional_after_the_first_is_reported(self):
        """既定値つきの位置引数は、最初の引数と worldSpace・state だけ(A008)。必須の引数は位置でよい。"""
        tool.ARGUMENTS["worldSpace"] = Argument("空間", kind="positional", default="False")
        self.assertEqual(self.codes(OPTIONAL_POSITIONAL), ["A008", "A008"])
        tool.POSITIONAL_ALLOWED["Item.scale"] = {"pivot": "理由"}
        self.assertEqual(self.codes(), ["A008"])
        tool.POSITIONAL_ALLOWED["Item.scale"]["count"] = "理由"
        self.assertEqual(self.codes(), [])
        tool.POSITIONAL_ALLOWED["Item.scale"]["gone"] = "もう無い"
        self.assertEqual(self.codes(), ["A005"])

    def test_union_order_that_differs_is_reported_and_fixed(self):
        """同じ名前の引数で、型の並びだけが違うものは、多い方へ揃える(A016)。"""
        path = self.write(UNION_ORDER)
        self.assertEqual(self.codes(), ["A016"])
        self.assertEqual(tool.fix(tool.collect(self.root)), 1)
        self.assertEqual(path.read_text(encoding="utf-8").count("node (Node | str | None)"), 3)
        self.assertEqual(self.codes(), [])

    def test_untabled_name_with_two_kinds_or_defaults_is_reported(self):
        """表に無い名前を、2通りの受け方か2通りの既定値で使うと、A004を報告する。"""
        self.assertEqual(self.codes(TWO_KINDS), ["A004"])
        self.assertEqual(self.codes(TWO_DEFAULTS), ["A004"])

    def test_stale_table_entries_are_reported(self):
        """どこでも使っていない表の名前と、もう無いメソッドへの許可は、A005を報告する。"""
        tool.ARGUMENTS["missing"] = Argument("無い名前")
        tool.ARGUMENTS["kind"] = Argument("種類", kind="keyword", kindAllowed={"Item.get": "主な値", "Other.get": "もう無い"})
        tool.BOOL_POSITIONAL_ALLOWED["Item.run"] = {"quiet": "もう無い"}
        self.assertEqual(self.codes(KEYWORD_AS_POSITIONAL), ["A005", "A005", "A005"])

    def test_docstring_problems_are_reported(self):
        """崩れたdocstring(型のNone・既定値の記述・決まり文句・並び)は、A010・A011・A012・A014・A015を報告する。"""
        self.patch("ARGUMENTS", dict(FIX_TABLE))
        self.assertEqual(sorted(set(self.codes(FIXABLE))), ["A010", "A011", "A012", "A014", "A015"])

    def test_documented_default_that_differs_is_reported(self):
        """docstringに書いた既定値が署名と違うと、A011を報告する。"""
        source = BOOL_POSITIONAL.replace("既定はFalse。", "既定はTrue。").replace("value, quiet=False", "value, *, quiet=False")
        self.assertEqual(self.codes(source), ["A011"])

    def test_documented_type_that_differs_from_the_table_is_reported(self):
        """docstringの型が表の型と違うと、A013を報告する。"""
        tool.ARGUMENTS["value"] = Argument("値", type="float")
        self.assertEqual(self.codes(BOOL_POSITIONAL.replace("value, quiet=False", "value, *, quiet=False")), ["A013"])

    def test_sentinel_default_is_read_from_pick_alias(self):
        """番兵が既定値の引数は_pick_aliasのdefaultから既定値を読み、短縮名と番兵のままの引数には既定値の記述を求めない。"""
        source = """
            def create(name=_UNSET, *, flag=_UNSET, n=_UNSET):
                \"\"\"作る。

                Args:
                    name (str | None): 名前。
                    n (str | None): nameの短縮名。
                    flag (bool): Mayaのフラグ。
                \"\"\"
                name = _pick_alias(name, n, "name", "n", default=None)
        """
        self.write(source)
        function = tool.collect(self.root)[0]
        self.assertEqual({param.name: param.default for param in function.params}, {"name": "None", "n": "_UNSET", "flag": "_UNSET"})
        self.assertEqual(function.aliases(), {"n": "name"})
        # 番兵のままの引数(Maya のフラグ)と短縮名は、既定値の記述を求めない。
        self.assertEqual(self.codes(), ["A011"])

    def test_private_and_core_definitions_are_not_checked(self):
        """名前が_で始まる関数と、coreフォルダーの定義は検査しない。"""
        self.write(BOOL_POSITIONAL.replace("def run", "def _run"))
        (self.root / "core").mkdir()
        self.write(BOOL_POSITIONAL, "core/module.py")
        self.write(BOOL_POSITIONAL.replace("class Item:", "class _Item:"), "hidden.py")
        self.assertEqual(self.codes(), [])

    def test_approved_parameter_rename(self):
        """採用したメソッドの署名と参照だけを直し、別メソッドと転送先のキーワードを保つ。"""
        self.patch("PARAMETER_RENAMES", {("root", "Item.run"): {"to": "endJoint"}})
        path = self.write("class Item:\n    def run(self, to):\n        return self.other(to=to)\n    def other(self, to):\n        return to\n")
        self.assertEqual(self.codes(), ["A017"])
        self.assertEqual(tool.fix(tool.collect(self.root)), 1)
        fixed = path.read_text(encoding="utf-8")
        self.assertIn("run(self, endJoint)", fixed)
        self.assertIn("other(to=endJoint)", fixed)
        self.assertIn("other(self, to)", fixed)
        self.assertEqual(tool.fix(tool.collect(self.root)), 0)
        self.assertEqual(self.codes(), [])

    def test_multiple_names_on_same_line(self):
        """同じ行の2引数をまとめて改名し、転送先のキーワードと位置順を保つ。"""
        self.patch("PARAMETER_RENAMES", {("root", "run"): {"yes": "ifTrue", "no": "ifFalse"}})
        path = self.write("def run(yes, no):\n    return other(yes=yes, no=no)\n")
        self.assertEqual(tool.fix(tool.collect(self.root)), 1)
        self.assertEqual(path.read_text(encoding="utf-8"), "def run(ifTrue, ifFalse):\n    return other(yes=ifTrue, no=ifFalse)\n")
        self.assertEqual(tool.fix(tool.collect(self.root)), 0)

    def test_approved_rename_rejects_collision(self):
        """新名がすでに使われているときは元のファイルを保ち、A017を残す。"""
        self.patch("PARAMETER_RENAMES", {("root", "run"): {"to": "endJoint"}})
        self.write("def run(to, endJoint):\n    return to, endJoint\n")
        self.assertEqual(tool.fix(tool.collect(self.root)), 0)
        self.assertEqual(self.codes(), ["A017"])

    def test_fix_rewrites_docstring_and_keyword_order(self):
        """fixはdocstringの型・既定値・決まり文句・並びとキーワード専用の引数の順を直し、2回目は何も変えない。"""
        self.patch("ARGUMENTS", dict(FIX_TABLE))
        path = self.write(FIXABLE)
        self.assertEqual(tool.fix(tool.collect(self.root)), 1)
        self.assertEqual(path.read_text(encoding="utf-8"), textwrap.dedent(FIXED).lstrip("\n"))
        self.assertEqual(self.codes(), [])
        # もう一度かけても変わらない。
        self.assertEqual(tool.fix(tool.collect(self.root)), 0)

    def test_fix_keeps_line_endings(self):
        """fixは改行がCRLFのファイルを、CRLFのまま書き直す。"""
        self.patch("ARGUMENTS", dict(FIX_TABLE))
        path = self.root / "module.py"
        path.write_bytes(textwrap.dedent(FIXABLE).lstrip("\n").replace("\n", "\r\n").encode("utf-8"))
        tool.fix(tool.collect(self.root))
        self.assertEqual(path.read_bytes(), textwrap.dedent(FIXED).lstrip("\n").replace("\n", "\r\n").encode("utf-8"))

    def test_fix_does_not_change_what_callers_see(self):
        """位置引数の順・名前・既定値は ``--fix`` で変わらない(キーワード専用の並びだけが変わる)。"""
        self.patch("ARGUMENTS", dict(FIX_TABLE))
        self.write(FIXABLE)
        before = tool.collect(self.root)[0]
        tool.fix(tool.collect(self.root))
        after = tool.collect(self.root)[0]

        def shape(function):
            positional = [(p.name, p.default) for p in function.params if p.kind == "positional"]
            return positional, sorted((p.name, p.default) for p in function.params if p.kind == "keyword")

        self.assertEqual(shape(before), shape(after))

    def test_rst_page_is_written_and_checked(self):
        """write_rstが引数の一覧のページを書き、is_rst_currentは書く前がFalse、書いた後がTrueになる。"""
        self.patch("ARGUMENTS", dict(FIX_TABLE))
        self.write(FIXED)
        tool.RST_PATH.parent.mkdir(parents=True)
        self.assertEqual(self.codes(), [])
        self.assertFalse(tool.is_rst_current(tool.collect(self.root)))
        tool.write_rst(tool.collect(self.root), tool.RST_PATH)
        self.assertTrue(tool.is_rst_current(tool.collect(self.root)))
        text = tool.RST_PATH.read_text(encoding="utf-8")
        self.assertIn(".. _argument-fast:", text)
        self.assertIn(":func:`write <package.module.write>`", text)


class HelperTest(unittest.TestCase):
    """署名と docstring を読む補助。"""

    def test_split_head(self):
        """split_headはArgsの行を(前置き・名前・型・説明)に分け、引数の行でなければNoneを返す。"""
        self.assertEqual(tool.split_head("name (str | None): 名前。"), ("", "name", "str | None", "名前。"))
        self.assertEqual(tool.split_head("**kwargs: フラグ。"), ("**", "kwargs", None, "フラグ。"))
        self.assertEqual(tool.split_head("call (Callable[[int], (str)]): 関数。"), ("", "call", "Callable[[int], (str)]", "関数。"))
        self.assertIsNone(tool.split_head("ただの文。"))

    def test_type_problem(self):
        """type_problemは既定値がdocstringの型に合わないときにその値の種類を返し、合えばNoneを返す。"""
        self.assertEqual(tool.type_problem("str", "None"), "None")
        self.assertIsNone(tool.type_problem("str | None", "None"))
        self.assertIsNone(tool.type_problem("object", "None"))
        self.assertEqual(tool.type_problem("int", "True"), "bool")
        self.assertEqual(tool.type_problem("str", "3"), "数")
        self.assertEqual(tool.type_problem("int", "'a'"), "str")
        self.assertIsNone(tool.type_problem("dict[str, int | None]", "{}"))

    def test_noted_default(self):
        """noted_defaultは説明に書いた既定値を取り出し、same_defaultは引用符や1と1.0の違いを同じとみなす。"""
        self.assertEqual(tool.noted_default("説明。既定False。"), "False")
        self.assertEqual(tool.noted_default('単位。既定は ``"deg"``。'), '"deg"')
        self.assertEqual(tool.noted_default("既定値は3。"), "3")
        self.assertIsNone(tool.noted_default("既定はcm。"))
        self.assertIsNone(tool.noted_default("説明だけ。"))
        self.assertTrue(tool.same_default('"deg"', "'deg'"))
        self.assertTrue(tool.same_default("1", "1.0"))
        self.assertFalse(tool.same_default("True", "False"))
        self.assertEqual(tool.noted_default("既定は ``(0, 1, 0)``。"), "(0, 1, 0)")
        self.assertTrue(tool.same_default("(0, 1, 0)", "(0, 1, 0)"))
        self.assertTrue(tool.same_default("(0, 1, 0)", "(0.0, 1.0, 0.0)"))
        self.assertFalse(tool.same_default("()", "None"))
        self.assertIsNone(tool.noted_default("既定は ``cmds.curve`` と同じ。"))

    def test_format_default(self):
        """format_defaultはNoneと数をそのまま、文字列とタプルを二重のバッククォートで囲んで返す。"""
        self.assertEqual(tool.format_default("None"), "None")
        self.assertEqual(tool.format_default("1e-10"), "1e-10")
        self.assertEqual(tool.format_default("'deg'"), ' ``"deg"``')
        self.assertEqual(tool.format_default("(0, 1, 0)"), " ``(0, 1, 0)``")


if __name__ == "__main__":
    unittest.main()
