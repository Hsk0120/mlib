"""``mlib.plugs.nurbsCurvePlug`` のテスト。

nurbs curve のデータのアトリビュートが NurbsCurvePlug に選ばれ、``get()`` が次数・形・ノット・CV・ウェイト・次元を
そのまま読み、``set()`` が ``cmds.setAttr(type="nurbsCurve")`` の1回で書くことを確かめる。
"""

import os
import shutil
import sys
import tempfile
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds

import mlib

mlib.reload()

from support.namespaceCase import NamespaceCase

from mlib.maths import NurbsCurveData


def value_lines(name):
    """getSetAttrCmds の文字列を返す(往復で変わらないかを比べる)。"""
    return om2.MSelectionList().add(name).getPlug(0).getSetAttrCmds(om2.MPlug.kAll, False)


class NurbsCurvePlugTest(NamespaceCase):
    """クラスの選ばれ方と、get・set。"""

    PREFIX = "mlibNurbsCurvePlug_"

    def shape(self, transform):
        return cmds.listRelatives(transform, shapes=True, fullPath=True)[0]

    def curves(self):
        """open・periodic・有理・2次元のカーブのシェイプを返す。"""
        open_curve = self.shape(cmds.curve(point=[(0, 0, 0), (1, 1, 0), (2, 0, 0), (3, 1, 0)], name=self.name("open")))
        circle = self.shape(cmds.circle(name=self.name("circle"), constructionHistory=False)[0])
        rational = self.shape(cmds.curve(point=[(0, 0, 0), (1, 1, 0), (2, 0, 0)], degree=2, name=self.name("rational")))
        cmds.setAttr(rational + ".cc", 2, 1, 0, True, 3, (0, 0, 1, 1), 4, 3, (0, 0, 0, 1), (1, 1, 0, 0.5), (2, 0, 0, 1), type="nurbsCurve")
        flat = self.shape(cmds.curve(point=[(0, 0, 0), (1, 1, 0), (2, 0, 0)], degree=1, name=self.name("flat")))
        cmds.setAttr(flat + ".cc", 1, 2, 0, False, 2, (0, 1, 2), 3, 3, (0, 0), (9, 0), (9, 9), type="nurbsCurve")
        return open_curve, circle, rational, flat

    def test_class_selection(self):
        """nurbsCurveのcached・create・local・worldSpace、curveInfoのinputCurve、ikHandleのinCurveはNurbsCurvePlugで、getTypeはnurbsCurve。"""
        open_curve = self.curves()[0]
        info = cmds.createNode("curveInfo", name=self.name("info"))
        handle = cmds.createNode("ikHandle", name=self.name("ik"))
        for name in (
            f"{open_curve}.cached",
            f"{open_curve}.create",
            f"{open_curve}.local",
            f"{open_curve}.worldSpace[0]",
            f"{info}.inputCurve",
            f"{handle}.inCurve",
        ):
            with self.subTest(name=name):
                plug = mlib.getPlug(name)
                self.assertIs(type(plug), mlib.NurbsCurvePlug)
                self.assertEqual(plug.getType(), "nurbsCurve")

    def test_get_reads_all_forms(self):
        """open・periodic・有理・2次元のカーブを読み、cached・local・worldSpaceが同じ形を返す。"""
        open_curve, circle, rational, flat = self.curves()
        expected = {
            open_curve: (3, "open", 3, None, 4),
            circle: (3, "periodic", 3, None, 11),
            rational: (2, "open", 3, [1.0, 0.5, 1.0], 3),
            flat: (1, "open", 2, None, 3),
        }
        for shape, (degree, form, dimension, weights, count) in expected.items():
            with self.subTest(shape=shape):
                data = mlib.getPlug(shape + ".cached").get()
                self.assertIsInstance(data, NurbsCurveData)
                self.assertEqual((data.degree, data.form, data.dimension, data.weights, len(data.cvs)), (degree, form, dimension, weights, count))
                self.assertEqual(mlib.getPlug(shape + ".local").get(), data)
                self.assertEqual(mlib.getPlug(shape + ".worldSpace[0]").get(), data)
        self.assertEqual(mlib.getPlug(flat + ".cached").get().cvs[2], mlib.Vector(9, 9, 0))

    def test_uninitialized_is_none(self):
        """値が入っていないアトリビュート(作ったばかりのcurveInfo.inputCurve・ヒストリーの無いcreate)はNone。"""
        info = cmds.createNode("curveInfo", name=self.name("info"))
        self.assertIsNone(mlib.getPlug(info + ".inputCurve").get())
        self.assertIsNone(mlib.getPlug(self.curves()[0] + ".create").get())

    def test_component_tags(self):
        """形のデータの中のコンポーネントタグも読めて、書き戻しても消えない。"""
        shape = self.shape(cmds.curve(point=[(0, 0, 0), (1, 1, 0)], degree=1, name=self.name("tagged")))
        cmds.setAttr(shape + ".cc", 1, 1, 0, False, 3, (0, 1), 2, 2, (0, 0, 0), (3, 0, 0), "gtag", 2, "end", 1, "cv[1]", "start", 1, "cv[0]", type="nurbsCurve")
        plug = mlib.getPlug(shape + ".cached")
        value = plug.get()
        self.assertEqual(value.componentTags, {"end": ["cv[1]"], "start": ["cv[0]"]})
        before = value_lines(shape + ".cached")
        plug.set(value)
        self.assertEqual(value_lines(shape + ".cached"), before)
        value.componentTags = {"all": ["cv[0:1]"]}
        plug.set(value)
        self.assertEqual(plug.get().componentTags, {"all": ["cv[0:1]"]})
        with self.assertRaises(TypeError):
            value.componentTags = {"bad": "cv[0]"}

    def test_round_trip_copy_and_undo(self):
        """set(get())は値を変えず、別のカーブの形を写すとCVが変わり、Undo1回で戻る。"""
        open_curve, circle, rational, flat = self.curves()
        for shape in (open_curve, circle, rational, flat):
            with self.subTest(shape=shape):
                plug = mlib.getPlug(shape + ".cached")
                before = value_lines(shape + ".cached")
                plug.set(plug.get())
                self.assertEqual(value_lines(shape + ".cached"), before)
        before = value_lines(open_curve + ".cached")
        mlib.getPlug(open_curve + ".cached").set(mlib.getPlug(circle + ".local").get())
        self.assertEqual(om2.MFnNurbsCurve(om2.MSelectionList().add(open_curve).getDagPath(0)).numCVs, 11)
        cmds.undo()
        self.assertEqual(value_lines(open_curve + ".cached"), before)

    def test_write_errors(self):
        """local・worldSpaceはTypeError、fastはNotImplementedError、NurbsCurveData以外はTypeError、数がそろわない値はValueErrorで、何も変えない。"""
        open_curve = self.curves()[0]
        data = mlib.getPlug(open_curve + ".local").get()
        for name in (open_curve + ".local", open_curve + ".worldSpace[0]"):
            with self.subTest(name=name), self.assertRaises(TypeError):
                mlib.getPlug(name).set(data)
        plug = mlib.getPlug(open_curve + ".cached")
        before = value_lines(open_curve + ".cached")
        with self.assertRaises(NotImplementedError):
            plug.set(data, fast=True)
        with self.assertRaises(TypeError):
            plug.set([1, 2, 3])
        with self.assertRaises(ValueError):
            plug.set(NurbsCurveData(data, knots=[0, 1]))
        self.assertEqual(plug.set(NurbsCurveData(data, knots=[0, 1]), safe=True), 1)
        cmds.setAttr(open_curve + ".cached", lock=True)
        with self.assertRaises(RuntimeError):
            plug.set(data, check=True)
        cmds.setAttr(open_curve + ".cached", lock=False)
        self.assertEqual(value_lines(open_curve + ".cached"), before)


class NurbsCurvePlugReferenceTest(unittest.TestCase):
    """リファレンスのノードのカーブの形も読める。"""

    def setUp(self):
        self.directory = tempfile.mkdtemp()
        path = os.path.join(self.directory, "mlibNurbsCurveReference.ma")
        cmds.file(new=True, force=True)
        cmds.circle(name="ctl", constructionHistory=False)
        cmds.file(rename=path)
        cmds.file(save=True, type="mayaAscii")
        cmds.file(new=True, force=True)
        cmds.file(path, reference=True, namespace="ref")

    def tearDown(self):
        cmds.file(new=True, force=True)
        shutil.rmtree(self.directory, ignore_errors=True)

    def test_reference(self):
        """リファレンスのcachedも読め、ほかのカーブへ写せる。"""
        data = mlib.getPlug("ref:ctlShape.cached").get()
        self.assertEqual((data.degree, data.form, len(data.cvs)), (3, "periodic", 11))
        target = cmds.listRelatives(cmds.curve(point=[(0, 0, 0), (1, 0, 0)], degree=1), shapes=True, fullPath=True)[0]
        mlib.getPlug(target + ".cached").set(data)
        self.assertEqual(mlib.getPlug(target + ".cached").get(), data)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
