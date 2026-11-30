"""ノード・Plug・形状の詳細照会をMaya標準と比較する。"""

import sys
import unittest

import maya.api.OpenMaya as om2
import maya.cmds as cmds
from support.namespaceCase import NamespaceCase

import mlib


class DetailQueryTest(NamespaceCase):
    def test_plug_and_dag(self):
        """getNumConnectedChildrenは接続した子の数、isExactlyEqualは同じPlugだけTrue(NoneはTypeError)、isInModelはMFnDagNodeと同じ値を返す。"""
        node = mlib.getNode(cmds.createNode("transform", name=self.ns + ":node"))
        other = mlib.getNode(cmds.createNode("transform", name=self.ns + ":other"))
        node.getPlug("tx").connect(other.getPlug("tx"))
        plug = other.getPlug("translate")
        self.assertEqual(plug.getNumConnectedChildren(), 1)
        if hasattr(om2.MPlug, "isExactlyEqual"):
            self.assertTrue(plug.isExactlyEqual(plug))
            self.assertFalse(plug.isExactlyEqual(node.getPlug("translate")))
        else:
            with self.assertRaises(NotImplementedError):
                plug.isExactlyEqual(plug)
        with self.assertRaises(TypeError):
            plug.isExactlyEqual(None)
        self.assertEqual(node.isInModel(), node.mfn().inModel)
        self.assertFalse(node.isInUnderworld())

    def test_uncreated_element_is_not_existing(self):
        """まだ作られていないマルチアトリビュートの要素はisValid(elements=True)がFalseで、値を書くとTrueになる。"""
        node = mlib.getNode(cmds.createNode("plusMinusAverage", name=self.ns + ":sum"))
        element = node.getPlug("input3D")[13]
        self.assertTrue(element.isValid())
        self.assertFalse(element.isValid(checkElementExists=True))
        self.assertFalse(element.getChildren()[0].isValid(checkElementExists=True))
        self.assertEqual(node.getPlug("input3D").getIndices(), [])
        element.set((1, 2, 3))
        self.assertTrue(element.isValid(checkElementExists=True))
        self.assertTrue(element.getChildren()[0].isValid(checkElementExists=True))

    def test_container_connections(self):
        """getContainerはメンバーだけコンテナを返し、getExternalConnectionsは外のノードとつながるPlugを返す。"""
        node = mlib.getNode(cmds.createNode("transform", name=self.ns + ":member"))
        external = mlib.getNode(cmds.createNode("transform", name=self.ns + ":external"))
        box = mlib.getNode(cmds.container(name=self.ns + ":box", addNode=[node.getName(full=True)]))
        node.getPlug("tx").connect(external.getPlug("tx"))
        self.assertEqual(node.getContainer(), box)
        self.assertIsNone(external.getContainer())
        self.assertEqual(list(box.getExternalConnections()), [external.getPlug("tx")])

    def test_camera(self):
        """Camera.getAspectRatioとgetPoint(kind="centerOfInterest")がMFnCameraの値と合う。"""
        camera = mlib.getNode(cmds.camera(name=self.ns + ":camera")[1])
        fn = camera.mfn()
        self.assertAlmostEqual(camera.getAspectRatio(), fn.aspectRatio())
        self.assertEqual(tuple(camera.getPoint(ws=False, kind="centerOfInterest")), tuple(fn.centerOfInterestPoint(om2.MSpace.kObject))[:3])

    def test_surface_point(self):
        """isPointOnSurfaceは面の上の点だけTrueを返し、wsでワールド空間を選べ、負のtoleranceはValueErrorになる。"""
        transform = mlib.getNode(cmds.nurbsPlane(name=self.ns + ":surface", constructionHistory=False)[0])
        surface = transform.getShape()
        self.assertTrue(surface.isPointOnSurface((0, 0, 0)))
        self.assertFalse(surface.isPointOnSurface((0, 0, 5)))
        cmds.setAttr(transform.getName(full=True) + ".translateZ", 10)
        self.assertTrue(surface.isPointOnSurface((0, 0, 10), ws=True))
        self.assertFalse(surface.isPointOnSurface((0, 0, 10)))
        with self.assertRaises(ValueError):
            surface.isPointOnSurface((0, 0, 0), tolerance=-1)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
