"""docstring の検査と自動修正(L076〜L079・L082・L111〜L119)を確かめる。"""

import ast
import textwrap
import unittest
from pathlib import Path

import check_mlib_docstrings as docstring_rules
import check_mlib_layout as layout


def source(text, name="nodes/sample.py"):
    """試験用の字下げを除いたソースを返す(公開のモジュールとして扱う場所)。"""
    return layout.Source(Path(name), textwrap.dedent(text).lstrip("\n"))


def codes(text, name="nodes/sample.py", context=None):
    """報告されたコードを行の順に返す。"""
    src = source(text, name)
    return [code for _line, code, _message in sorted(docstring_rules.check(src, *(context or (None, None))))]


def fixed(text, name="nodes/sample.py", context=None):
    """直した後のテキストを返し、もう一度直しても変わらないことも確かめる。"""
    result = docstring_rules.fix(source(text, name), *(context or (None, None)))
    if result is None:
        return textwrap.dedent(text).lstrip("\n")
    ast.parse(result)
    again = docstring_rules.fix(layout.Source(Path(name), result), *(context or (None, None)))
    assert again is None, again
    return result


def context_for(text, name="nodes/sample.py"):
    """1つのファイルだけを mlib 全体として、名前と親子の索引を作る。"""
    src = source(text, name)
    classes = [layout.ClassInfo("nodes.sample", stmt, Path(name)) for stmt in src.tree.body if isinstance(stmt, ast.ClassDef)]
    by_name = {cls.name: cls for cls in classes}
    for cls in classes:
        cls.bases = [by_name[base.id] for base in cls.node.bases if isinstance(base, ast.Name) and base.id in by_name]
    index = docstring_rules.PackageIndex([src], classes)
    return index, docstring_rules.Inheritance(classes)


class ArgumentsTest(unittest.TestCase):
    """Args: の補い(L076)。"""

    def test_missing_section_is_created(self):
        """公開の def で Args: が無ければ、見出しから作る。既定値の型と既定値を書いた TODO にする。"""
        text = '''
            def run(value, scale=1.0, *, fast=False, name=None):
                """値を書く。

                Returns:
                    None: 値を返さない。
                """
        '''
        self.assertIn("L076", codes(text))
        result = fixed(text)
        self.assertIn("    Args:\n        value: TODO説明を書く。\n        scale (float): TODO説明を書く。既定は1.0。\n", result)
        self.assertIn(docstring_rules.FIXED_FAST_TEXT, result)
        self.assertIn("        name: TODO説明を書く。既定はNone。\n", result)
        self.assertLess(result.index("Args:"), result.index("Returns:"))
        self.assertIn("L077", codes(result))

    def test_private_function_without_args_is_left(self):
        """非公開の def と、core の中の def は Args: を求めない。"""
        text = 'def _run(value):\n    """値を書く。"""\n'
        self.assertEqual(codes(text), [])
        self.assertEqual(codes(text.replace("_run", "run"), name="core/sample.py"), [])

    def test_missing_line_is_inserted_in_signature_order(self):
        """足りない引数の行を、署名の順の位置へ足す。"""
        text = '''
            def run(first, second, third):
                """値を書く。

                Args:
                    first (int): 1つ目。
                    third (int): 3つ目。

                Returns:
                    None: 値を返さない。
                """
        '''
        result = fixed(text)
        self.assertIn("first (int): 1つ目。\n        second: TODO説明を書く。\n        third (int): 3つ目。", result)

    def test_renamed_argument_keeps_the_description(self):
        """名前を変えた引数(同じ位置で1つずつ食い違う)は、行の名前だけを直す。"""
        text = '''
            def run(value, target):
                """値を書く。

                Args:
                    value (int): 値。
                    goal (Node): 書き込む先のノード。

                Returns:
                    None: 値を返さない。
                """
        '''
        self.assertIn("        target (Node): 書き込む先のノード。\n", fixed(text))

    def test_override_copies_the_base_entry(self):
        """上書きのメソッドの足りない行は、上書き元の同じ引数の行を写す。docstring が無ければ上書き元を写す。"""
        text = '''
            class Base:
                """基底。

                Examples:
                    >>> Base()
                """

                def run(self, value, *, scale=1.0):
                    """値を書く。

                    Args:
                        value (int): 書く値。
                        scale (float): 掛ける倍率。既定は1.0。

                    Returns:
                        None: 値を返さない。
                    """


            class Child(Base):
                """派生。

                Examples:
                    >>> Child()
                """

                def run(self, value, *, scale=1.0):
                    """値を2回書く。

                    Args:
                        value (int): 書く値。

                    Returns:
                        None: 値を返さない。
                    """

                def other(self):
                    pass


            class Grandchild(Child):
                """孫。

                Examples:
                    >>> Grandchild()
                """

                def run(self, value, *, scale=1.0):
                    pass
        '''
        result = fixed(text, context=context_for(text))
        self.assertEqual(result.count("            scale (float): 掛ける倍率。既定は1.0。\n"), 3)
        self.assertIn('    def run(self, value, *, scale=1.0):\n        """値を2回書く。', result)
        grandchild = result[result.index("class Grandchild") :]
        self.assertIn('"""値を2回書く。', grandchild)
        self.assertIn(docstring_rules.TEMPLATE_SUMMARY, result[result.index("def other") :])


class ReturnsAndRaisesTest(unittest.TestCase):
    """Returns:・Yields:・Raises: の補い(L078・L079・L112・L116)。"""

    def test_returns_and_yields_are_added(self):
        """値を返さない def には固定文、値を返す def と yield する def には TODO を足す。"""
        text = '''
            import contextlib


            def write(value):
                """値を書く。

                Args:
                    value (int): 値。
                """
                print(value)


            def read():
                """値を読む。"""
                return 1


            @contextlib.contextmanager
            def block():
                """ブロックを作る。"""
                yield


            def fail():
                """必ず失敗する。

                Raises:
                    RuntimeError: 常に。呼んだ場合。
                """
                raise RuntimeError("失敗します")
        '''
        result = fixed(text)
        self.assertIn("    Returns:\n        None: 値を返さない。\n", result)
        self.assertIn("    Returns:\n        TODO戻り値の型と説明を書く。\n", result)
        self.assertIn("    Yields:\n        None: 値を渡さない。\n", result)
        self.assertNotIn("Returns:", result[result.index("def fail") :])

    def test_raises_are_added_in_order(self):
        """本文で raise する型が Raises: に無ければ、決まった順の位置へ足す。呼んだ先と動的な raise は見ない。"""
        text = '''
            def run(value):
                """値を書く。

                Args:
                    value (int): 値。

                Returns:
                    None: 値を返さない。

                Raises:
                    RuntimeError: 書けない場合。
                """
                if not isinstance(value, int):
                    raise TypeError("valueはintで指定してください")
                if value < 0:
                    raise ValueError("valueは0以上で指定してください")
                error = RuntimeError("x")
                raise error
        '''
        self.assertIn("L079", codes(text))
        result = fixed(text)
        self.assertIn("    Raises:\n        TypeError: TODO条件を書く。\n        ValueError: TODO条件を書く。\n        RuntimeError: 書けない場合。\n", result)

    def test_raises_wording_and_none_return(self):
        """Raises: の説明が条件でないものと、None を返す道があるのに型に None が無いものを報告する。"""
        text = '''
            def run(value):
                """値を読む。

                Args:
                    value (int): 値。

                Returns:
                    int: 読んだ値。

                Raises:
                    ValueError: 値が不正。
                """
                if value:
                    return None
                if value < 0:
                    raise ValueError("valueは0以上で指定してください")
                return value
        '''
        self.assertEqual(sorted(set(codes(text))), ["L112", "L116"])


class SummaryAndPropertyTest(unittest.TestCase):
    """1行目(L111)と property(L082)。"""

    def test_summary_is_split(self):
        """1行目の2文目以降を次の段落へ移す。括弧と二重のバッククォートの中の句点では分けない。"""
        text = '''
            def run():
                """値を書く。書けないときは何もしない。

                次の段落。

                Returns:
                    None: 値を返さない。
                """


            def other():
                """値を書く(すでにあれば。新しく作らない)。

                Returns:
                    None: 値を返さない。
                """
        '''
        result = fixed(text)
        self.assertIn('"""値を書く。\n\n    書けないときは何もしない。\n    次の段落。\n', result)
        # 次が箇条書きなら、移した文を別の段落にする(RST は箇条書きの前に空行が要る)。
        listed = text.replace("                次の段落。\n", "                - 1つ目。\n                  続き。\n")
        self.assertIn('"""値を書く。\n\n    書けないときは何もしない。\n\n    - 1つ目。\n', fixed(listed))
        self.assertIn('"""値を書く(すでにあれば。新しく作らない)。\n', result)

    def test_property_is_rewritten(self):
        """「〜を返す。」と Returns: の property を「型: 説明。」へ直し、言い直しだけの説明は消す。"""
        text = '''
            class Example:
                """例。

                Examples:
                    >>> Example()
                """

                @property
                def shape(self):
                    """持っているシェイプを返す。

                    Returns:
                        Shape: 作ったときに渡したもの。
                    """
                    return self._shape

                @property
                def version(self):
                    """形式の版を取得する。

                    Returns:
                        int: 版。
                    """
                    return 1

                @property
                def other(self):
                    """名前とシェイプの両方を作る。

                    Returns:
                        str: 名前。
                    """
                    return ""
        '''
        result = fixed(text)
        self.assertIn('"""Shape: 持っているシェイプ。\n\n        作ったときに渡したもの。\n        """', result)
        self.assertIn('"""int: 形式の版。"""', result)
        self.assertIn("L082", codes(result))


class ReferenceTest(unittest.TestCase):
    """型・参照・例の後追い(L113〜L115・L117〜L119)。"""

    def test_type_message_and_literal(self):
        """TypeError の文言と型、選べる値の Literal、本体の選択肢との食い違いを報告する。"""
        text = '''
            _MODES = ("a", "b", "c")


            def run(value, mode="a", *, kind="x"):
                """値を書く。

                Args:
                    value (str): 値。
                    mode (Literal["a", "b"]): 書き方。既定は ``"a"``。
                    kind (str): ``"x"``・``"y"`` のどれか。既定は ``"x"``。

                Returns:
                    None: 値を返さない。

                Raises:
                    TypeError: valueがintでない場合。
                    ValueError: modeが選べる値でない場合。
                """
                if not isinstance(value, int):
                    raise TypeError("valueはintで指定してください")
                if mode not in _MODES:
                    raise ValueError("modeは選べる値で指定してください")
        '''
        self.assertEqual(sorted(set(codes(text))), ["L113", "L117", "L118"])
        self.assertEqual(docstring_rules.literal_values('Literal["a", "b"] | None'), ["a", "b"])

    def test_references_and_examples(self):
        """参照先と Examples のメソッド・キーワードが mlib に無いものを報告する。"""
        text = '''
            class Node:
                """ノード。

                :meth:`Node.getName` と :meth:`Node.missing` を使う。

                Examples:
                    >>> node = Node()
                    >>> node.getName(full=True)
                    >>> node.getName(long=True)
                    >>> node.getMissing()
                """

                def getName(self, *, full=False):
                    """名前を返す。

                    Args:
                        full (bool): Trueなら完全な名前。既定はFalse。

                    Returns:
                        str: 名前。
                    """
                    return ""


            class Other:
                """使用例の無いクラス。"""


            class MissingError(ValueError):
                """例外クラスは使用例を求めない。"""
        '''
        found = codes(text, context=context_for(text))
        self.assertEqual(found.count("L115"), 1)
        self.assertEqual(found.count("L114"), 2)
        self.assertEqual(found.count("L119"), 1)


if __name__ == "__main__":
    unittest.main()
