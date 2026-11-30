"""``mlib.json.nameMapping`` のテスト。

- mlib.json の基盤(codec・file・名前の対応付け・参照)を確かめる。
"""

import sys
import unittest

import mlib

mlib.reload()


from mlib.json import NameMapping


class NameMappingTest(unittest.TestCase):
    """名前の変換の順序。"""

    def test_order_and_priority(self):
        """convertはnameMapをreplaceより優先し、namespaceMapと組み合わせてパスの各階層にも適用する。"""
        mapping = NameMapping(nameMap={"arm_L_jnt": "leftArm"}, replacements=[("_L_", "_R_")], namespaceMap={"chrA": "chrB"})
        self.assertEqual(mapping.convert("chrA:arm_L_jnt"), "chrB:leftArm")
        self.assertEqual(mapping.convert("chrA:leg_L_jnt"), "chrB:leg_R_jnt")
        self.assertEqual(mapping.convert("leg_L_jnt"), "leg_R_jnt")
        self.assertEqual(mapping._apply_path("|chrA:root|chrA:arm_L_jnt"), "|chrB:root|chrB:leftArm")

    def test_namespaces(self):
        """namespaceMapは名前空間の追加・除去・入れ子への置き換えができ、指定なしのNameMappingは名前を変えない。"""
        mapping = NameMapping(namespaceMap={"": "chrB", ":chrA:": "", "chrC": "x:y"})
        self.assertEqual(mapping.convert("root"), "chrB:root")
        self.assertEqual(mapping.convert("chrA:root"), "root")
        self.assertEqual(mapping.convert("chrC:sub:root"), "x:y:sub:root")
        self.assertFalse(hasattr(NameMapping, "isIdentity"))
        self.assertEqual(NameMapping().convert("a:b"), "a:b")

    def test_invalid(self):
        """NameMappingは型の違う対応表でTypeError、要素数の足りない・空文字列のreplaceでValueError、文字列以外のconvertはTypeError。"""
        for kwargs, error in (
            ({"nameMap": []}, TypeError),
            ({"replacements": "ab"}, TypeError),
            ({"replacements": [("a",)]}, ValueError),
            ({"replacements": [("", "b")]}, ValueError),
            ({"namespaceMap": {"a": 1}}, TypeError),
            ({"replacements": [("a", 1)]}, TypeError),
            ({"replacements": [(1, "a")]}, TypeError),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(error):
                NameMapping(**kwargs)
        with self.assertRaises(TypeError):
            NameMapping().convert(1)
        with self.assertRaises(TypeError):
            NameMapping()._apply_path(None)

    def test_repr(self):
        """表記に指定した規則がすべて入ることを確かめる。"""
        text = repr(NameMapping(nameMap={"a": "b"}, replacements=[("_L", "_R")], namespaceMap={"chrA": "chrB"}))
        self.assertEqual(text, "NameMapping(nameMap={'a': 'b'}, replacements=[('_L', '_R')], namespaceMap={'chrA': 'chrB'})")


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
