"""文章の書き方とモジュール直下の関数の並びの検査・修正(L100〜L106)を確かめる。"""

import textwrap
import unittest
from pathlib import Path

import check_mlib_layout as layout
import check_mlib_text as text_rules


def source(text, name="sample.py"):
    """試験用の字下げを除いたソースを返す。"""
    return layout.Source(Path(name), textwrap.dedent(text).lstrip("\n"))


def codes(src):
    """報告されたコードを行の順に返す。"""
    return [code for _line, code, _message in sorted(text_rules.check(src))]


def formatted(text, name="sample.py"):
    """直した後のテキストを返し、もう一度直しても変わらないことも確かめる。"""
    path = Path(name)
    fixed = layout.format_text(path, textwrap.dedent(text).lstrip("\n"))
    assert layout.format_text(path, fixed) == fixed
    return fixed


class WordingTest(unittest.TestCase):
    """docstring とコメントの書き方(L100〜L103)。"""

    def test_docstring_spaces_and_backticks(self):
        """日本語と英数字・括弧の間の空白と一重のバッククォートを報告し、直す。"""
        text = '''
            def run(node):
                """Maya のノードを `node` で受ける (必須)。

                Args:
                    node (str): 対象の ``joint`` を 2 つまで。
                """
        '''
        self.assertEqual(codes(source(text)), ["L100", "L101", "L101"])
        fixed = formatted(text)
        self.assertIn('"""Mayaのノードを ``node`` で受ける(必須)。', fixed)
        self.assertIn("node (str): 対象の ``joint`` を2つまで。", fixed)
        self.assertEqual(codes(source(fixed)), [])

    def test_markup_and_examples_are_kept(self):
        """ロール・二重のバッククォートの前後の空白、Examples: より後、>>> の行は変えない。"""
        text = '''
            def run():
                """:meth:`other` と ``value`` を使う。型 (str): 説明、 `link`_ も同じ。

                Examples:
                    >>> run()  # Maya の例
                    Maya の出力 `x`
                """
        '''
        self.assertEqual(codes(source(text)), ["L101"])
        fixed = formatted(text)
        self.assertIn(":meth:`other` と ``value`` を使う。型(str): 説明、 `link`_ も同じ。", fixed)
        self.assertIn("    >>> run()  # Maya の例\n", fixed)
        self.assertIn("    Maya の出力 `x`\n", fixed)

    def test_aligned_columns_are_kept(self):
        """2つ以上の空白(桁をそろえた表)は変えない。"""
        text = '''
            """入口。

            --check   検査だけをする。
            """
        '''
        self.assertEqual(codes(source(text)), [])

    def test_comments(self):
        """コメントの空白を直し、句点の無いコメントを報告する。指示のコメントは変えない。"""
        text = """
            # Maya の値を 2 回読む。
            # 続きの行は句点が無くてもよい
            # ここで終わる。
            VALUE = 1  # 上書きしない
            OTHER = 2  # noqa: E501 Maya の都合
        """
        self.assertEqual(codes(source(text)), ["L102", "L103"])
        fixed = formatted(text)
        self.assertIn("# Mayaの値を2回読む。\n", fixed)
        self.assertIn("# noqa: E501 Maya の都合\n", fixed)
        self.assertIn("# 上書きしない\n", fixed)


class ShortFlagTest(unittest.TestCase):
    """cmds の短縮名のフラグ(L104)。"""

    def test_short_flags(self):
        """短縮名を報告し、長い名前が分かるものを直す。予約語と重なるものは報告しない。"""
        text = """
            import maya.cmds as cmds

            cmds.getAttr("a.tx", q=True)
            cmds.joint(n="a")
            cmds.removeMultiInstance("a.b[0]", b=True)
            cmds.namespace(add="a")
            other(q=True)
        """
        self.assertEqual(codes(source(text)), ["L104", "L104"])
        fixed = formatted(text)
        self.assertIn('cmds.getAttr("a.tx", query=True)', fixed)
        self.assertIn('cmds.joint(n="a")', fixed)
        self.assertEqual(codes(source(fixed)), ["L104"])


class FunctionOrderTest(unittest.TestCase):
    """モジュール直下の関数の並び(L105・L106)。"""

    def test_helpers_move_before_the_first_class(self):
        """クラスのあるファイルでは、後ろにある非公開の関数を最初のクラスの前へ移す。"""
        text = '''
            """説明。"""

            LIMIT = 1


            class First:
                def run(self):
                    return _helper()


            # 補助の説明。
            def _helper():
                return LIMIT


            class Second:
                pass


            def public():
                return 1


            def _other():
                return 2
        '''
        self.assertEqual(codes(source(text)), ["L105", "L105"])
        fixed = formatted(text)
        names = [stmt.name for stmt in layout.Source(Path("sample.py"), fixed).tree.body if hasattr(stmt, "name")]
        self.assertEqual(names, ["_helper", "_other", "First", "Second", "public"])
        self.assertIn("# 補助の説明。\ndef _helper():", fixed)
        self.assertEqual(codes(source(fixed)), [])

    def test_helper_that_needs_a_later_name_stays(self):
        """定義のときにクラスや後ろの名前を使う関数は、動かさず報告もしない。"""
        text = """
            class First:
                pass


            def _helper(kind=First):
                return kind
        """
        self.assertEqual(codes(source(text)), [])
        self.assertEqual(formatted(text), textwrap.dedent(text).lstrip("\n"))

    def test_private_functions_move_after_public_ones(self):
        """関数だけのファイルでは、非公開の関数を公開の関数の後へ移す。"""
        text = """
            def _first():
                return 1


            def public():
                return _first()


            def _last():
                return 2
        """
        self.assertEqual(codes(source(text)), ["L106"])
        fixed = formatted(text)
        names = [stmt.name for stmt in layout.Source(Path("sample.py"), fixed).tree.body]
        self.assertEqual(names, ["public", "_first", "_last"])

    def test_private_function_used_while_loading_stays(self):
        """デコレーター・既定値・モジュール直下の文が先に使う非公開の関数は、動かさない。"""
        text = """
            def _decorate(function):
                return function


            def _default():
                return 1


            def _table():
                return {}


            @_decorate
            def public(value=_default()):
                return value


            TABLE = _table()


            def other():
                return TABLE
        """
        self.assertEqual(codes(source(text)), [])

    def test_init_files_are_skipped(self):
        """__init__.py は初期化の順が仕様なので見ない。"""
        text = """
            def _first():
                return 1


            def public():
                return _first()
        """
        self.assertEqual(codes(source(text, "__init__.py")), [])


if __name__ == "__main__":
    unittest.main()
