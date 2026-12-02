"""mlib の docstring の使用例(``Examples:`` の ``>>>``)を、決まったシーンで実行して動くかを確かめる。

使用例は、次の「使用例のシーン」を前提にしてよい(:func:`build_example_scene` が作る)。
これ以外のノードが要る使用例は、例の中で作る。

- ポリゴン: ``pCube1``・``pSphere1``・``pCylinder1``(シェイプは ``pCubeShape1`` など。``pCylinder1`` は ``joint1``〜``joint3`` に ``skinCluster1`` でバインド済み)
- ジョイント: ``joint1``(0, 0, 0)→ ``joint2``(0, 2, 0)→ ``joint3``(0, 4, 0)
- NURBS: カーブ ``curve1``(次数3・CV 4つ。シェイプは ``curveShape1``)、円 ``nurbsCircle1``、曲面 ``nurbsPlane1``(``nurbsPlaneShape1``)
- ``locator1``、空のグループ ``group1``、``multiplyDivide1``・``plusMinusAverage1``
- 既定のカメラ ``persp`` など、新しいシーンにあるもの

使用例の行は ``>>>`` と ``...`` だけを実行し、結果の行(``>>>`` の無い行)は比べない。
ファイル・GUI・入っていないプラグインが要るなど、ここで動かせない使用例は、最初の ``>>>`` の行の末尾に
``# doctest: +SKIP`` を書くと実行しない。
"""

import ast
import sys
import unittest
from pathlib import Path

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

MLIB_ROOT = Path(mlib.__file__).resolve().parent
SKIP_MARK = "doctest: +SKIP"
EXCLUDED = {"__tests__", "_tools", "_docs", ".venv", ".mayapy-site"}


def build_example_scene():
    """使用例が前提にするシーンを、新しいシーンに作る。"""
    cmds.file(new=True, force=True)
    # 名前を指定せずに作り、Mayaの既定の名前(pCube1・pCubeShape1 など)にする。
    cmds.polyCube()
    cmds.polySphere()
    cmds.polyCylinder(height=4, subdivisionsHeight=4)
    cmds.move(0, 2, 0, "pCylinder1")
    cmds.select(clear=True)
    for name, height in (("joint1", 0), ("joint2", 2), ("joint3", 4)):
        cmds.joint(name=name, position=(0, height, 0))
    cmds.skinCluster("joint1", "joint2", "joint3", "pCylinder1", name="skinCluster1", toSelectedBones=True)
    cmds.select(clear=True)
    cmds.curve(degree=3, point=[(0, 0, 0), (1, 1, 0), (2, -1, 0), (3, 0, 0)])
    cmds.circle()
    cmds.nurbsPlane()
    cmds.spaceLocator()
    cmds.group(empty=True, name="group1")
    cmds.createNode("multiplyDivide")
    cmds.createNode("plusMinusAverage")
    cmds.select(clear=True)


def collect_examples():
    """mlib の docstring の使用例を ``(場所, コード)`` の並びで返す。

    Returns:
        list[tuple[str, str | None]]: 場所(``nodes/joint.py:Joint.orient``)と、実行するコード。
        ``+SKIP`` を書いた使用例はコードがNone。
    """
    examples = []
    for path in sorted(MLIB_ROOT.rglob("*.py")):
        relative = path.relative_to(MLIB_ROOT)
        if EXCLUDED & set(relative.parts):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        stack = [(tree, "")]
        while stack:
            node, prefix = stack.pop()
            for child in ast.iter_child_nodes(node):
                if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                    name = f"{prefix}{child.name}"
                    doc = ast.get_docstring(child) or ""
                    lines = [line.strip() for line in doc.splitlines()]
                    code = [line[4:] for line in lines if line.startswith((">>> ", "... ")) or line in (">>>", "...")]
                    if code:
                        skipped = any(SKIP_MARK in line for line in lines)
                        examples.append((f"{relative.as_posix()}:{name}", None if skipped else "\n".join(code)))
                    stack.append((child, f"{name}."))
    return examples


class DocExamplesTest(unittest.TestCase):
    """docstring の使用例が、使用例のシーンでエラーにならずに動く。"""

    def test_examples_run(self):
        """すべての使用例を、使用例のシーンを作り直してから実行し、例外にならないことを確かめる。"""
        examples = collect_examples()
        self.assertTrue(examples)
        failures = []
        for where, code in examples:
            if code is None:
                continue
            build_example_scene()
            namespace = {"mlib": mlib, "cmds": cmds, "om2": om2}
            try:
                exec(compile(code, where, "exec"), namespace)
            except Exception as error:
                failures.append(f"{where}: {type(error).__name__}: {error}")
        cmds.file(new=True, force=True)
        for failure in failures:
            print(failure)
        print(f"使用例 {len(examples)} 個のうち {len(failures)} 個が失敗")
        self.assertEqual(failures, [])


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
