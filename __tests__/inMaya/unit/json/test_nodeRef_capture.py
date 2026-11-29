"""``mlib.json`` の参照(NodeRef・PlugRef)の ``capture`` が入力を拒否する場合のテスト。

- 対応しない型は TypeError。
"""

import sys
import unittest

import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.json import NodeRef, PlugRef


class CaptureRejectTest(NamespaceCase):
    """captureの入力の拒否。"""

    PREFIX = "mlibJsonRefCapture_"

    def setUp(self):
        super().setUp()
        cube = cmds.polyCube(name=self.name("cube"), constructionHistory=False)[0]
        self.mesh = mlib.getNode(cmds.listRelatives(cube, shapes=True, fullPath=True)[0])

    def test_unsupported_types_raise_type_error(self):
        """数値・None・listは、どの参照でもTypeError。"""
        for cls in (NodeRef, PlugRef):
            for value in (1, None, [self.mesh]):
                with self.subTest(cls=cls.__name__, value=value):
                    with self.assertRaises(TypeError):
                        cls.capture(value)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
