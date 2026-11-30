"""アニメーションのAPI読取とfast編集を通常のMaya編集と比較する。

あわせて次も確かめる。

- 約束の変更・不具合の修正(担当C)を実Mayaで検証する。
"""

import math
import unittest
from contextlib import ExitStack
from unittest.mock import patch

import maya.api.OpenMaya as om2
import maya.api.OpenMayaAnim as oma2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.nodes import AnimCurve


class ConsolidatedAnimationTest(unittest.TestCase):
    """全8型・単位・接線・キー順・Undoの境界を検証する。"""

    def setUp(self):
        """独立シーンとUI単位を初期化する。"""
        cmds.file(new=True, force=True)
        cmds.currentUnit(linear="cm", angle="deg", time="film")
        cmds.undoInfo(state=True)

    def tearDown(self):
        """基準の表示単位へ戻す。"""
        cmds.currentUnit(linear="cm", angle="deg", time="film")

    def create(self, suffix, fast=False):
        """同じ3キーを持つ検証カーブを作る。"""
        curve = mlib.createNode("animCurve" + suffix)
        for x, y in ((-1, 1), (0.25, 4), (2, 2)):
            curve.addKey(x, y, fast=fast)
        return curve

    def assert_curves(self, normal, fast):
        """入力・値・評価・全キーの接線状態が一致することを確認する。"""
        self.assertEqual(normal.getKeyCount(), fast.getKeyCount())
        for actual, expected in zip(fast.getKeyInputs(), normal.getKeyInputs()):
            self.assertAlmostEqual(actual, expected, delta=1e-6)
        for actual, expected in zip(fast.getKeyValues(), normal.getKeyValues()):
            self.assertAlmostEqual(actual, expected, delta=1e-6)
        for x in (-2, -0.5, 0, 0.5, 1, 2.5, 4):
            self.assertAlmostEqual(fast.evaluate(x), normal.evaluate(x), delta=2e-5)
        for i in range(normal.getKeyCount()):
            left, right = normal.getKeyframes(i).getTangent(), fast.getKeyframes(i).getTangent()
            for key in left:
                if isinstance(left[key], float):
                    self.assertAlmostEqual(left[key], right[key], delta=2e-5, msg=key)
                else:
                    self.assertEqual(left[key], right[key], key)

    def test_all_types_read_update_remove_and_fast_undo(self):
        """時間出力も秒で保持し、キー更新・削除は通常と一致する。"""
        for suffix in ("TA", "TL", "TT", "TU", "UA", "UL", "UT", "UU"):
            with self.subTest(suffix=suffix):
                normal, fast = self.create(suffix), self.create(suffix, fast=True)
                self.assert_curves(normal, fast)
                normal.addKey(0.25, 7)
                before = cmds.undoInfo(q=True, undoName=True)
                with patch.object(cmds, "setKeyframe", side_effect=AssertionError("cmds key")), patch.object(
                    cmds, "setAttr", side_effect=AssertionError("cmds set")
                ), patch.object(cmds, "cutKey", side_effect=AssertionError("cmds cut")), patch.object(
                    cmds, "undoInfo", side_effect=AssertionError("cmds undo")
                ):
                    fast.addKey(0.25, 7, fast=True)
                self.assertEqual(cmds.undoInfo(q=True, undoName=True), before)
                self.assert_curves(normal, fast)
                normal.getKeyframes(2).delete()
                fast.getKeyframes(2).delete(fast=True)
                self.assert_curves(normal, fast)

    def test_readers_are_api_only_and_match_maya_tangent_units(self):
        """UI単位を変えても読取はコマンド照会を使わず、Maya接線値と一致する。"""
        for linear, angle, time in (("cm", "deg", "film"), ("m", "rad", "ntsc")):
            cmds.currentUnit(linear=linear, angle=angle, time=time)
            curve = self.create("TA")
            expected = {}
            for name in ("inTangentType", "outTangentType", "inAngle", "outAngle", "inWeight", "outWeight", "lock", "weightLock", "weightedTangents"):
                value = cmds.keyTangent(str(curve), q=True, index=(1, 1), **{name: True})[0]
                if name.endswith("Angle"):
                    value = om2.MAngle(value, om2.MAngle.uiUnit()).asRadians()
                expected[name] = value
            with ExitStack() as stack:
                for command in ("keyframe", "keyTangent", "getAttr"):
                    stack.enter_context(patch.object(cmds, command, side_effect=AssertionError(command)))
                self.assertEqual(curve.getKeyCount(), 3)
                self.assertEqual(curve.getKeyInputs(), [-1, 0.25, 2])
                # addKeyの角度出力の既定は度。
                self.assertEqual([round(v, 9) for v in curve.getKeyValues()], [1, 4, 2])
                self.assertTrue(math.isfinite(curve.evaluate(0)))
                actual = curve.getKeyframes(1).getTangent(unit="rad")
                in_degrees = curve.getKeyframes(1).getTangent()
            for key, value in expected.items():
                if isinstance(value, float):
                    self.assertAlmostEqual(actual[key], value, places=6)
                else:
                    self.assertEqual(actual[key], value)
            # 接線の角度の既定は度。
            self.assertAlmostEqual(in_degrees["inAngle"], math.degrees(expected["inAngle"]), places=6)

    def test_tangent_lock_weight_and_mode_flags_match_commands(self):
        """角度・ウェイト・ロックと全体モード旗の優先順位を維持する。"""
        options = (
            {"outTangentType": "flat"},
            {"lock": False, "inAngle": 0.2, "outAngle": 0.5},
            {"weightedTangents": True, "inAngle": 0.3, "outWeight": 0.7},
            {"lock": False, "weightLock": False, "inAngle": 0.3, "outAngle": -0.5, "inWeight": 1.2, "outWeight": 0.7},
            {"lock": True, "inAngle": 0.6},
            {"weightLock": True, "outWeight": 2},
        )
        for suffix in ("TA", "TL", "TT", "TU", "UA", "UL", "UT", "UU"):
            normal, fast = self.create(suffix), self.create(suffix)
            for kwargs in options:
                with self.subTest(suffix=suffix, flags=kwargs):
                    normal.getKeyframes(1).setTangent(**kwargs)
                    with patch.object(cmds, "keyTangent", side_effect=AssertionError("cmds tangent")):
                        fast.getKeyframes(1).setTangent(fast=True, **kwargs)
                    self.assert_curves(normal, fast)

    def test_tangent_type_names_match_maya_commands(self):
        """splineや自動接線の標準名で作成・編集・照会できる。"""
        names = (
            ("fixed", "Fixed"),
            ("linear", "Linear"),
            ("flat", "Flat"),
            ("spline", "Smooth"),
            ("step", "Step"),
            ("slow", "Slow"),
            ("fast", "Fast"),
            ("clamped", "Clamped"),
            ("plateau", "Plateau"),
            ("stepnext", "StepNext"),
            ("auto", "Auto"),
            ("autocustom", "AutoCustom"),
            ("autoease", "AutoEase"),
            ("automix", "AutoMix"),
        )
        for name, suffix in names:
            if not hasattr(oma2.MFnAnimCurve, "kTangent" + suffix):
                continue
            with self.subTest(tangent=name):
                normal, fast = self.create("UU"), self.create("UU")
                # step系はMayaが出力接線として扱う。固定接線は既存キーだけで編集する。
                incoming = "auto" if name in ("step", "stepnext") else name
                normal.getKeyframes(1).setTangent(inTangentType=incoming, outTangentType=name)
                with patch.object(cmds, "keyTangent", side_effect=AssertionError("cmds tangent")):
                    fast.getKeyframes(1).setTangent(inTangentType=incoming, outTangentType=name, fast=True)
                for flag in ("inTangentType", "outTangentType"):
                    expected = cmds.keyTangent(str(normal), q=True, index=(1, 1), **{flag: True})[0]
                    self.assertEqual(fast.getKeyframes(1).getTangent()[flag], expected)
                    self.assertEqual(normal.getKeyframes(1).getTangent()[flag], expected)
                self.assert_curves(normal, fast)
                if name == "fixed":
                    continue
                normal.addKey(4, 5, inTangentType=incoming, outTangentType=name)
                with patch.object(cmds, "setKeyframe", side_effect=AssertionError("cmds key")):
                    fast.addKey(4, 5, inTangentType=incoming, outTangentType=name, fast=True)
                self.assert_curves(normal, fast)

    def test_fast_tangent_restrictions_are_checked_before_updates(self):
        """不正型・未対応の入力stepnextは値・接線・ロックを変更しない。"""
        for name in ("fixed", "global", "smooth"):
            for side in ("in", "out"):
                with self.subTest(tangent=name, side=side):
                    curve = self.create("UU")
                    before = (curve.getKeyInputs(), curve.getKeyValues(), curve.getKeyframes(1).getTangent())
                    flags = {side + "TangentType": name}
                    for position in (0.25, 4):
                        with self.assertRaises(RuntimeError):
                            curve.addKey(position, 99, **flags)
                        with self.assertRaises(ValueError):
                            curve.addKey(position, 99, fast=True, **flags)
                    if name != "fixed":
                        with self.assertRaises(RuntimeError):
                            curve.getKeyframes(1).setTangent(**flags)
                        with self.assertRaises(ValueError):
                            curve.getKeyframes(1).setTangent(fast=True, lock=False, **flags)
                    self.assertEqual((curve.getKeyInputs(), curve.getKeyValues(), curve.getKeyframes(1).getTangent()), before)

        def add_key(curve, **flags):
            curve.addKey(4, 99, **flags)

        def set_tangent(curve, **flags):
            curve.getKeyframes(1).setTangent(**flags)

        for method, flags in ((add_key, {}), (set_tangent, {"lock": False, "weightedTangents": True})):
            curve = self.create("UU")
            before = (curve.getKeyInputs(), curve.getKeyValues(), curve.getKeyframes(1).getTangent())
            with self.assertRaises(NotImplementedError):
                method(curve, inTangentType="stepnext", fast=True, **flags)
            self.assertEqual((curve.getKeyInputs(), curve.getKeyValues(), curve.getKeyframes(1).getTangent()), before)
        for method in (add_key, set_tangent):
            normal, fast = self.create("UU"), self.create("UU")
            method(normal, inTangentType="step")
            method(fast, inTangentType="step", fast=True)
            self.assert_curves(normal, fast)

    def test_unsupported_or_locked_fast_edit_has_no_partial_change(self):
        """不正値・ロックはキーを変更する前に拒否する。"""
        curve = self.create("TT")
        before = (curve.getKeyInputs(), curve.getKeyValues())
        for call in (
            lambda: curve.scaleKey(0),
            lambda: curve.getKeyframes().move(timeOffset=float("inf")),
            lambda: curve.getKeyframes(1).setTangent(inWeight=-1, fast=True),
        ):
            with self.assertRaises((NotImplementedError, ValueError)):
                call()
            self.assertEqual((curve.getKeyInputs(), curve.getKeyValues()), before)
        curve.getPlug("ktv").setLocked(True)
        with self.assertRaises(RuntimeError):
            curve.addKey(0.25, 10, fast=True)
        self.assertEqual((curve.getKeyInputs(), curve.getKeyValues()), before)


class _ContractCase(NamespaceCase):
    """このテストファイルの名前空間の先頭と、共通基底からの差分。"""

    PREFIX = "mlibContractC_"
    ENABLE_UNDO = False


class DeletedAnimCurveTest(_ContractCase):
    """削除済みの animCurve に触れても異常終了せず、通常経路と同じ RuntimeError になることを確かめる。"""

    def test_fast_methods_raise_like_normal(self):
        """削除済みのanimCurveでは、fastのaddKey・setInfinityと読み取りのメソッドが通常のaddKeyと同じRuntimeErrorになる。"""
        locator = cmds.spaceLocator(name=self.name("loc"))[0]
        cmds.setKeyframe(locator, attribute="tx", time=1, value=1)
        cmds.setKeyframe(locator, attribute="tx", time=5, value=3)
        curve = mlib.getNode(cmds.listConnections(locator + ".tx")[0])
        self.assertIsInstance(curve, AnimCurve)
        state = cmds.undoInfo(query=True, state=True)
        cmds.undoInfo(stateWithoutFlush=False)
        try:
            cmds.delete(str(curve))
        finally:
            cmds.undoInfo(stateWithoutFlush=state)
        # 再現手順と同じく、Undo の記録から削除済みノードを破棄する。
        cmds.flushUndo()
        self.assertFalse(curve.isValid())
        with self.assertRaises(RuntimeError) as normal:
            curve.addKey(2, 2.0)
        calls = {
            "addKey fast": lambda: curve.addKey(2, 2.0, fast=True),
            "setInfinity fast": lambda: curve.setInfinity(pre="linear", fast=True),
            "isTimeInput": curve.isTimeInput,
            "getKeyCount": curve.getKeyCount,
            "getKeyInputs": curve.getKeyInputs,
            "getKeyValues": curve.getKeyValues,
            "evaluate": lambda: curve.evaluate(1.0),
        }
        for label, call in calls.items():
            with self.subTest(label):
                with self.assertRaises(RuntimeError) as caught:
                    call()
                self.assertEqual(str(caught.exception), str(normal.exception))


if __name__ == "__main__":
    unittest.main()
