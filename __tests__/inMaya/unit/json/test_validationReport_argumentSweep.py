"""ValidationReport の公開メソッドの引数を、表から網羅して確かめる(段1〜3)。

表の書き方と段の意味は ``support/argumentSweep.py`` と ``__tests__/README.md`` を参照する。
"""

import inspect
import sys
import unittest

import mlib

mlib.reload()

from support.argumentSweep import ArgumentSweepCase
from support.argumentTable import Method

from mlib.json import ValidationReport


def _constructor(owner):
    """クラスを、``__init__`` の引数・docstring を持つ関数にする(表は関数の docstring から Args・Raises を読むため)。"""
    signature = inspect.signature(owner.__init__)

    def construct(*args, **kwargs):
        return owner(*args, **kwargs)

    construct.__signature__ = signature.replace(parameters=list(signature.parameters.values())[1:])
    construct.__doc__ = owner.__init__.__doc__
    construct.__name__ = owner.__name__
    return construct


def _report(case):
    report = ValidationReport()
    report._add_missing(case.name("missing"))
    report._add_skipped(case.name("root.translateX"), "locked")
    return report


def _expect_report(case, call):
    """作ったばかりの報告は空で、valid。"""
    case.assertIs(type(call.result), ValidationReport)
    case.assertEqual((call.result.missing, call.result.skipped, call.result.errors), ([], [], []))
    case.assertTrue(call.result.valid)


def _expect_warn(case, call):
    case.assertIsNone(call.result)


METHODS = (
    Method("__init__", _report, function=_constructor(ValidationReport), expect=_expect_report, writes=False, variant="report"),
    Method(
        "warn",
        _report,
        args=("importWeights",),
        values={"label": ("importWeights", "", "日本語")},
        invalid={"label": (None, 1.5)},
        expect=_expect_warn,
        writes=False,
    ),
)


class ValidationReportArgumentSweepTest(ArgumentSweepCase):
    """ValidationReport の公開メソッドの引数を網羅する。"""

    METHODS = METHODS


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
