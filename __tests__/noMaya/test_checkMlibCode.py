"""コードの書き方の検査と自動修正(L120〜L126)を確かめる。"""

import ast
import collections
import re
import textwrap
import unittest
from pathlib import Path

import check_mlib_code as code_rules
import check_mlib_docstrings as docstring_rules
import check_mlib_layout as layout


def source(text, name="nodes/sample.py"):
    """試験用の字下げを除いたソースを返す。"""
    return layout.Source(Path(name), textwrap.dedent(text).lstrip("\n"))


def index_for(text, extra=""):
    """1つのファイルだけを mlib 全体として、名前の索引を作る(extra は名前を数えるだけのほかの文)。"""
    src = source(text)
    index = docstring_rules.PackageIndex([src], [])
    index.words = collections.Counter(re.findall(r"\w+", "\n".join(src.lines) + "\n" + extra))
    return index


def codes(text, extra=""):
    """報告されたコードを行の順に返す。"""
    return [code for _line, code, _message in sorted(code_rules.check(source(text), index_for(text, extra)))]


def fixed(text):
    """直した後のテキストを返す(入れ子の呼び出しのために2回まで当てる)。"""
    result = textwrap.dedent(text).lstrip("\n")
    for _ in range(2):
        again = code_rules.fix(layout.Source(Path("nodes/sample.py"), result), index_for(result))
        if again is None:
            break
        ast.parse(again)
        result = again
    return result


class CodeTest(unittest.TestCase):
    """__repr__・True/False の位置渡し・キーワードの順・isinstance の並び。"""

    def test_repr_uses_the_type_name(self):
        """__repr__ の f-string の先頭の直書きのクラス名を type(self).__name__ にする。"""
        text = """
            class Example:
                def __repr__(self):
                    return f"Example({self.name!r})"


            class Other:
                def __repr__(self):
                    return f"<Other {self.name}>"
        """
        self.assertEqual(codes(text), ["L120", "L120"])
        result = fixed(text)
        self.assertIn('return f"{type(self).__name__}({self.name!r})"', result)
        self.assertIn('return f"<{type(self).__name__} {self.name}>"', result)

    def test_bools_are_passed_by_keyword(self):
        """mlib の関数へ位置で渡す True・False を、名前つきにする。後ろの位置引数も名前つきにし、worldSpace は残す。"""
        text = """
            def _edit(name, fast, *, single=False):
                return name


            def _move(value, worldSpace=False):
                return value


            class Example:
                def _apply(self, value, relative, scale):
                    return value

                def run(self, value):
                    _edit("x", False, single=True)
                    _move(value, True)
                    self._apply(value, True, 2.0)
                    other.method(value, True)
        """
        self.assertEqual(codes(text), ["L121", "L121"])
        result = fixed(text)
        self.assertIn('_edit("x", fast=False, single=True)', result)
        self.assertIn("_move(value, True)", result)
        self.assertIn("self._apply(value, relative=True, scale=2.0)", result)
        self.assertIn("other.method(value, True)", result)

    def test_keywords_follow_the_signature(self):
        """キーワード引数を署名の順に並べる。値が式のものは報告だけにする。"""
        text = """
            def _write(value, *, unit="deg", fast=False, check=False):
                return value


            def run(value, fast, check):
                _write(value, check=check, fast=fast, unit="rad")
                _write(value, fast=fast(), unit="rad")
        """
        self.assertEqual(codes(text), ["L122", "L122"])
        result = fixed(text)
        self.assertIn('_write(value, unit="rad", fast=fast, check=check)', result)
        self.assertIn('_write(value, fast=fast(), unit="rad")', result)

    def test_isinstance_order(self):
        """isinstance の組み込みの型を決まった順に並べ、ほかの型は後ろに元の順で置く。"""
        text = """
            def run(value):
                return isinstance(value, (tuple, list)) or isinstance(value, (Node, float, int))
        """
        self.assertEqual(codes(text), ["L123", "L123"])
        self.assertIn("isinstance(value, (list, tuple)) or isinstance(value, (int, float, Node))", fixed(text))


class ReportTest(unittest.TestCase):
    """入力の検査・使われていない名前・残したコメント。"""

    def test_inline_input_checks(self):
        """その場で書いた数値・bool の型の検査を報告する。補助関数の中は報告しない。"""
        text = """
            import numbers


            def run(value, flag):
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise TypeError("valueは数値で指定してください")
                if not isinstance(flag, bool):
                    raise TypeError("flagはboolで指定してください")


            def _require_number(value, name):
                if isinstance(value, bool) or not isinstance(value, numbers.Real):
                    raise TypeError(f"{name}は数値で指定してください")
                return value
        """
        self.assertEqual(codes(text, extra="_require_number"), ["L124", "L124"])

    def test_unused_names_and_comments(self):
        """どこからも使われていない非公開の名前と、TODO・FIXME のコメントを報告する。"""
        text = """
            _USED = 1
            _UNUSED = 2


            def _helper():
                return _USED


            def run():
                # TODO あとで直す。
                return _helper()
        """
        self.assertEqual(codes(text), ["L125", "L126"])
        self.assertEqual(codes(text, extra="_UNUSED"), ["L126"])


if __name__ == "__main__":
    unittest.main()
