import json
import os
from textwrap import dedent
from pathlib import Path

import pytest

from meshroom.core import desc, cacheFolderName
from meshroom.core.graph import Graph, loadGraph
from meshroom.core.node import CompatibilityIssue, CompatibilityNode

from .utils import registeredNodeTypes, overrideNodeTypeVersion


class SimpleNode(desc.Node):
    inputs = [
        desc.File(name="input", label="Input", description="", value=""),
    ]
    outputs = [
        desc.File(name="output", label="Output", description="", value=""),
    ]


class NodeWithListAttributes(desc.Node):
    inputs = [
        desc.ListAttribute(
            name="listInput",
            label="List Input",
            description="",
            elementDesc=desc.File(name="file", label="File", description="", value=""),
            exposed=True,
        ),
        desc.GroupAttribute(
            name="group",
            label="Group",
            description="",
            items=[
                desc.ListAttribute(
                    name="listInput",
                    label="List Input",
                    description="",
                    elementDesc=desc.File(name="file", label="File", description="", value=""),
                    exposed=True,
                ),
            ],
        ),
    ]


def assertPathsAreEqual(pathA, pathB):
    return Path(pathA).resolve().as_posix() == Path(pathB).resolve().as_posix()


def compareGraphsContent(graphA: Graph, graphB: Graph) -> bool:
    """Returns whether the content (node and deges) of two graphs are considered identical.

    Similar nodes: nodes with the same name, type and compatibility status.
    Similar edges: edges with the same source and destination attribute names.
    """

    def _buildNodesSet(graph: Graph):
        return set([(node.name, node.nodeType, node.isCompatibilityNode) for node in graph.nodes])

    def _buildEdgesSet(graph: Graph):
        return set([(edge.src.rootName, edge.dst.rootName) for edge in graph.edges])

    nodesSetA, edgesSetA = _buildNodesSet(graphA), _buildEdgesSet(graphA)
    nodesSetB, edgesSetB = _buildNodesSet(graphB), _buildEdgesSet(graphB)

    return nodesSetA == nodesSetB and edgesSetA == edgesSetB


class TestImportGraphContent:
    def test_importEmptyGraph(self):
        graph = Graph("")

        otherGraph = Graph("")
        nodes = otherGraph.importGraphContent(graph)

        assert len(nodes) == 0
        assert len(graph.nodes) == 0

    def test_importGraphWithSingleNode(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            graph.addNewNode(SimpleNode.__name__)

            otherGraph = Graph("")
            otherGraph.importGraphContent(graph)

            assert compareGraphsContent(graph, otherGraph)

    def test_importGraphWithSeveralNodes(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            graph.addNewNode(SimpleNode.__name__)
            graph.addNewNode(SimpleNode.__name__)

            otherGraph = Graph("")
            otherGraph.importGraphContent(graph)

            assert compareGraphsContent(graph, otherGraph)

    def test_importingGraphWithNodesAndEdges(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA_1 = graph.addNewNode(SimpleNode.__name__)
            nodeA_2 = graph.addNewNode(SimpleNode.__name__)

            nodeA_1.output.connectTo(nodeA_2.input)

            otherGraph = Graph("")
            otherGraph.importGraphContent(graph)
            assert compareGraphsContent(graph, otherGraph)

    def test_edgeRemappingOnImportingGraphSeveralTimes(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA_1 = graph.addNewNode(SimpleNode.__name__)
            nodeA_2 = graph.addNewNode(SimpleNode.__name__)

            nodeA_1.output.connectTo(nodeA_2.input)

            otherGraph = Graph("")
            otherGraph.importGraphContent(graph)
            otherGraph.importGraphContent(graph)

    def test_edgeRemappingOnImportingGraphWithUnkownNodeTypesSeveralTimes(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA_1 = graph.addNewNode(SimpleNode.__name__)
            nodeA_2 = graph.addNewNode(SimpleNode.__name__)

            nodeA_1.output.connectTo(nodeA_2.input)

        otherGraph = Graph("")
        otherGraph.importGraphContent(graph)
        otherGraph.importGraphContent(graph)

        assert len(otherGraph.nodes) == 4
        assert len(otherGraph.compatibilityNodes) == 4
        assert len(otherGraph.edges) == 2

    def test_importGraphWithUnknownNodeTypesCreatesCompatibilityNodes(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            graph.addNewNode(SimpleNode.__name__)

        otherGraph = Graph("")
        importedNode = otherGraph.importGraphContent(graph)

        assert len(importedNode) == 1
        assert importedNode[0].isCompatibilityNode

    def test_importGraphContentInPlace(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA_1 = graph.addNewNode(SimpleNode.__name__)
            nodeA_2 = graph.addNewNode(SimpleNode.__name__)

            nodeA_1.output.connectTo(nodeA_2.input)

            graph.importGraphContent(graph)

            assert len(graph.nodes) == 4

    def test_importGraphContentFromFile(self, graphSavedOnDisk):
        graph: Graph = graphSavedOnDisk

        with registeredNodeTypes([SimpleNode]):
            nodeA_1 = graph.addNewNode(SimpleNode.__name__)
            nodeA_2 = graph.addNewNode(SimpleNode.__name__)

            nodeA_1.output.connectTo(nodeA_2.input)
            graph.save()

            otherGraph = Graph("")
            nodes = otherGraph.importGraphContentFromFile(graph.filepath)

            assert len(nodes) == 2

            assert compareGraphsContent(graph, otherGraph)

    def test_importGraphContentFromFileWithCompatibilityNodes(self, graphSavedOnDisk):
        graph: Graph = graphSavedOnDisk

        with registeredNodeTypes([SimpleNode]):
            nodeA_1 = graph.addNewNode(SimpleNode.__name__)
            nodeA_2 = graph.addNewNode(SimpleNode.__name__)

            nodeA_1.output.connectTo(nodeA_2.input)
            graph.save()

        otherGraph = Graph("")
        nodes = otherGraph.importGraphContentFromFile(graph.filepath)

        assert len(nodes) == 2
        assert len(otherGraph.compatibilityNodes) == 2
        assert not compareGraphsContent(graph, otherGraph)

    def test_importingDifferentNodeVersionCreatesCompatibilityNodes(self, graphSavedOnDisk):
        graph: Graph = graphSavedOnDisk

        with registeredNodeTypes([SimpleNode]):
            with overrideNodeTypeVersion(SimpleNode, "1.0"):
                node = graph.addNewNode(SimpleNode.__name__)
                graph.save()

            with overrideNodeTypeVersion(SimpleNode, "2.0"):
                otherGraph = Graph("")
                nodes = otherGraph.importGraphContentFromFile(graph.filepath)

        assert len(nodes) == 1
        assert len(otherGraph.compatibilityNodes) == 1
        assert otherGraph.node(node.name).issue is CompatibilityIssue.VersionConflict


class TestGraphSave:
    @staticmethod
    def _saveSceneThenModify(tmp_path):
        """
        Save a scene with a single node, then add a second node without saving it.

        Returns:
            tuple: the graph, the scene path, the saved file content and the saved node name.
        """
        graph = Graph("")
        nodeA = graph.addNewNode(SimpleNode.__name__)
        scenePath = os.path.join(tmp_path, "scene.mg")
        graph.save(scenePath)
        graph.addNewNode(SimpleNode.__name__)
        return graph, scenePath, Path(scenePath).read_text(), nodeA.name

    @staticmethod
    def _assertSceneIsIntact(graph, scenePath, originalContent, nodeName):
        assert Path(scenePath).read_text() == originalContent
        assertPathsAreEqual(graph.filepath, scenePath)
        assert not graph._saving
        loadedGraph = loadGraph(scenePath)
        assert [node.name for node in loadedGraph.nodes] == [nodeName]

    def test_generateNextPath(self, graphSavedOnDisk):
        graph: Graph = graphSavedOnDisk
        root = os.path.dirname(graph._filepath)
        # Files with no version number (e.g., "scene.mg" -> "scene1.mg")
        graph._filepath = os.path.join(root, "scene.mg")
        assertPathsAreEqual(graph._generateNextPath(), os.path.join(root, "scene1.mg"))
        # Files with existing version numbers (e.g., "scene1.mg" -> "scene2.mg")
        graph._filepath = os.path.join(root, "scene_1.mg")
        assertPathsAreEqual(graph._generateNextPath(), os.path.join(root, "scene_2.mg"))
        # Edge cases like filenames that are purely numeric (e.g., "123.mg")
        # Also test that the padding is kept ("001" -> "002" and not "2")
        graph._filepath = os.path.join(root, "0123.mg")
        assertPathsAreEqual(graph._generateNextPath(), os.path.join(root, "0124.mg"))
        graph._filepath = os.path.join(root, "scene_001.mg")
        assertPathsAreEqual(graph._generateNextPath(), os.path.join(root, "scene_002.mg"))
        # Files where the next version already exists (e.g., "scene1.mg" when "scene2.mg" exists -> "scene3.mg")
        graph._filepath = os.path.join(root, "scene1.mg")
        open(os.path.join(root, "scene2.mg"), 'a').close()
        assertPathsAreEqual(graph._generateNextPath(), os.path.join(root, "scene3.mg"))

    def test_saveAsNewVersion(self, tmp_path):
        graph = Graph("")
        with registeredNodeTypes([SimpleNode]):
            # Create scene
            nodeA = graph.addNewNode(SimpleNode.__name__)
            scenePath = os.path.join(tmp_path, "scene.mg")
            graph._filepath = scenePath
            graph.save()
            assert os.path.exists(scenePath)
            # Modify scene
            nodeB = graph.addNewNode(SimpleNode.__name__)
            nodeA.output.connectTo(nodeB.input)
            graph.saveAsNewVersion()
            newScenePath = os.path.join(tmp_path, "scene1.mg")
            assert os.path.exists(newScenePath)

    def test_saveFailureDuringWriteKeepsExistingFile(self, tmp_path, monkeypatch):
        with registeredNodeTypes([SimpleNode]):
            graph, scenePath, originalContent, nodeName = self._saveSceneThenModify(tmp_path)

            # Simulate an interruption after part of the data has been written
            def failingDump(data, jsonFile, **kwargs):
                jsonFile.write('{"header": ')
                raise OSError("Simulated write failure")

            monkeypatch.setattr("meshroom.core.graph.json.dump", failingDump)
            with pytest.raises(OSError, match="Simulated write failure"):
                graph.save()
            monkeypatch.undo()

            self._assertSceneIsIntact(graph, scenePath, originalContent, nodeName)

    def test_saveFailureDuringReplaceKeepsExistingFile(self, tmp_path, monkeypatch):
        with registeredNodeTypes([SimpleNode]):
            graph, scenePath, originalContent, nodeName = self._saveSceneThenModify(tmp_path)

            def failingReplace(src, dst):
                raise OSError("Simulated replace failure")

            monkeypatch.setattr("meshroom.core.graph.os.replace", failingReplace)
            with pytest.raises(OSError, match="Simulated replace failure"):
                graph.save()
            monkeypatch.undo()

            self._assertSceneIsIntact(graph, scenePath, originalContent, nodeName)

    def test_cacheDir(self, graphSavedOnDisk, tmp_path):
        """ Check features related to the cacheDir
        - default/explicit location
        - serialization of explicit location
        """
        graph: Graph = graphSavedOnDisk
        root = Path(graph._filepath).parent
        assertPathsAreEqual(graph.cacheDir, os.path.join(root, cacheFolderName))
        # Change cacheDir
        newCacheDir = root / "MeshroomNewCache"
        graph.setExplicitCacheDir(str(newCacheDir))
        assertPathsAreEqual(graph.cacheDir, newCacheDir)
        # Save
        graph.save()
        # Open in a different graph
        # Check the cache dir is the explicit location
        otherGraph = Graph("")
        otherGraph.load(graph.filepath)
        assertPathsAreEqual(otherGraph.cacheDir, newCacheDir)
        # Remove explicit cache dir
        # Then save and reopen
        # Check the cache dir is the default location
        otherGraph.setDefaultCacheDir()
        otherGraphFilepath = os.path.join(tmp_path, "otherGraph.mg")
        otherGraph.save(filepath=otherGraphFilepath)
        otherGraph = Graph("")
        otherGraph.load(otherGraphFilepath)
        assertPathsAreEqual(otherGraph.cacheDir, os.path.join(tmp_path, cacheFolderName))

    def test_cacheDirBeforeSave(self, tmp_path):
        """ A cache directory set before the graph is saved is kept when it is saved, and can be reset. """
        graph = Graph("")
        with pytest.raises(RuntimeError):
            graph.setExplicitCacheDir("relative")
        newCacheDir = tmp_path / "cache"
        graph.setExplicitCacheDir(str(newCacheDir))
        assert graph.hasExplicitCacheDir
        assertPathsAreEqual(graph.cacheDir, newCacheDir)

        (tmp_path / "project").mkdir()
        graph.save(str(tmp_path / "project" / "graph.mg"))
        assertPathsAreEqual(graph.cacheDir, newCacheDir)
        otherGraph = Graph("")
        otherGraph.load(graph.filepath)
        assert otherGraph.hasExplicitCacheDir
        assertPathsAreEqual(otherGraph.cacheDir, newCacheDir)
        # Kept when the loaded graph is saved again, or saved in another folder
        otherGraph.save()
        (tmp_path / "other").mkdir()
        otherGraph.save(str(tmp_path / "other" / "graph.mg"))
        for path in (graph.filepath, otherGraph.filepath):
            loaded = Graph("")
            loaded.load(path)
            assert loaded.hasExplicitCacheDir
            assertPathsAreEqual(loaded.cacheDir, newCacheDir)
            assert loaded._relativeCacheDir == os.path.relpath(newCacheDir, os.path.dirname(path))

        unsaved = Graph("")
        unsaved.setExplicitCacheDir(str(newCacheDir))
        unsaved.setDefaultCacheDir()
        assert not unsaved.hasExplicitCacheDir
        assert unsaved.cacheDir == ""


class TestGraphPartialSerialization:
    def test_emptyGraph(self):
        graph = Graph("")
        serializedGraph = graph.serializePartial([])

        otherGraph = Graph("")
        otherGraph._deserialize(serializedGraph)
        assert compareGraphsContent(graph, otherGraph)

    def test_serializeAllNodesIsSimilarToStandardSerialization(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA = graph.addNewNode(SimpleNode.__name__)
            nodeB = graph.addNewNode(SimpleNode.__name__)

            nodeA.output.connectTo(nodeB.input)

            partialSerializedGraph = graph.serializePartial([nodeA, nodeB])
            standardSerializedGraph = graph.serialize()

            graphA = Graph("")
            graphA._deserialize(partialSerializedGraph)

            graphB = Graph("")
            graphB._deserialize(standardSerializedGraph)

            assert compareGraphsContent(graph, graphA)
            assert compareGraphsContent(graphA, graphB)

    def test_listAttributeToListAttributeConnectionIsSerialized(self):
        graph = Graph("")

        with registeredNodeTypes([NodeWithListAttributes]):
            nodeA = graph.addNewNode(NodeWithListAttributes.__name__)
            nodeB = graph.addNewNode(NodeWithListAttributes.__name__)

            nodeA.listInput.connectTo(nodeB.listInput)

            otherGraph = Graph("")
            otherGraph._deserialize(graph.serializePartial([nodeA, nodeB]))

            assert otherGraph.node(nodeB.name).listInput.inputLink == \
                otherGraph.node(nodeA.name).listInput

    def test_singleNodeWithInputConnectionFromNonSerializedNodeRemovesEdge(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA = graph.addNewNode(SimpleNode.__name__)
            nodeB = graph.addNewNode(SimpleNode.__name__)

            nodeA.output.connectTo(nodeB.input)

            serializedGraph = graph.serializePartial([nodeB])

            otherGraph = Graph("")
            otherGraph._deserialize(serializedGraph)

            assert len(otherGraph.compatibilityNodes) == 0
            assert len(otherGraph.nodes) == 1
            assert len(otherGraph.edges) == 0

    def test_serializeSingleNodeWithInputConnectionToListAttributeRemovesListEntry(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode, NodeWithListAttributes]):
            nodeA = graph.addNewNode(SimpleNode.__name__)
            nodeB = graph.addNewNode(NodeWithListAttributes.__name__)

            nodeB.listInput.append("")
            nodeA.output.connectTo(nodeB.listInput.at(0))

            otherGraph = Graph("")
            otherGraph._deserialize(graph.serializePartial([nodeB]))

            assert len(otherGraph.node(nodeB.name).listInput) == 0

    def test_serializeSingleNodeWithInputConnectionToNestedListAttributeRemovesListEntry(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode, NodeWithListAttributes]):
            nodeA = graph.addNewNode(SimpleNode.__name__)
            nodeB = graph.addNewNode(NodeWithListAttributes.__name__)

            nodeB.group.listInput.append("")
            nodeA.output.connectTo(nodeB.group.listInput.at(0))

            otherGraph = Graph("")
            otherGraph._deserialize(graph.serializePartial([nodeB]))

            assert len(otherGraph.node(nodeB.name).group.listInput) == 0


class TestGraphCopy:
    def test_graphCopyIsIdenticalToOriginalGraph(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA = graph.addNewNode(SimpleNode.__name__)
            nodeB = graph.addNewNode(SimpleNode.__name__)

            nodeA.output.connectTo(nodeB.input)

            graphCopy = graph.copy()
            assert compareGraphsContent(graph, graphCopy)

    def test_graphCopyWithUnknownNodeTypesDiffersFromOriginalGraph(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            nodeA = graph.addNewNode(SimpleNode.__name__)
            nodeB = graph.addNewNode(SimpleNode.__name__)

            nodeA.output.connectTo(nodeB.input)

        graphCopy = graph.copy()
        assert not compareGraphsContent(graph, graphCopy)


class TestImportGraphContentFromMinimalGraphData:
    def test_nodeWithoutVersionInfoIsUpgraded(self):
        graph = Graph("")

        with (
            registeredNodeTypes([SimpleNode]),
            overrideNodeTypeVersion(SimpleNode, "2.0"),
        ):
            sampleGraphContent = dedent("""
            {
                "SimpleNode_1": { "nodeType": "SimpleNode" }
            }
            """)
            graph._deserialize(json.loads(sampleGraphContent))

            assert len(graph.nodes) == 1
            assert len(graph.compatibilityNodes) == 0

    def test_connectionsToMissingNodesAreDiscarded(self):
        graph = Graph("")

        with registeredNodeTypes([SimpleNode]):
            sampleGraphContent = dedent("""
            {
                "SimpleNode_1": {
                    "nodeType": "SimpleNode", "inputs": { "input": "{NotSerializedNode.output}" }
                }
            }
            """)
            graph._deserialize(json.loads(sampleGraphContent))


class TestTemplateSerialization:

    def test_templateSerializationStripsOutputsUidAndParallelization(self):
        """Test that template serialization removes outputs, uid, and parallelization."""
        with registeredNodeTypes([SimpleNode]):
            graph = Graph("")
            graph.addNewNode("SimpleNode")

            data = graph.serialize(asTemplate=True)
            nodeData = data["graph"]["SimpleNode_1"]

            assert "outputs" not in nodeData
            assert "uid" not in nodeData
            assert "parallelization" not in nodeData

    def test_templateSerializationStripsDefaultInputs(self):
        """Test that default-valued inputs are stripped from template serialization."""
        with registeredNodeTypes([SimpleNode]):
            graph = Graph("")
            graph.addNewNode("SimpleNode")

            data = graph.serialize(asTemplate=True)
            nodeData = data["graph"]["SimpleNode_1"]

            # All inputs are at default, so inputs should be empty or absent
            assert nodeData.get("inputs", {}) == {}

    def test_templateSerializationPreservesNonDefaultInputs(self):
        """Test that non-default attribute values are preserved in template serialization."""
        with registeredNodeTypes([SimpleNode]):
            graph = Graph("")
            node = graph.addNewNode("SimpleNode")
            node.attribute("input").value = "/some/path"

            data = graph.serialize(asTemplate=True)
            nodeData = data["graph"]["SimpleNode_1"]

            assert nodeData["inputs"]["input"] == "/some/path"


class TestLoadGraphWithCompatibilityNodes:
    """ Tests for loading graphs that contain CompatibilityNodes. """

    def test_loadGraphWithUnknownNodeType(self, graphSavedOnDisk):
        """
        Test that loading a graph whose node type is unknown (producing a CompatibilityNode
        with nodeDesc=None) succeeds even when the cache directory already exists on disk.

        For CompatibilityNodes whose type is entirely unknown, nodeDesc=None, so
        there may be some forbidden property accesses that raise an AttributeError, preventing
        the graph from being loaded.
        """
        graph: Graph = graphSavedOnDisk
        nodeName = ""

        with registeredNodeTypes([SimpleNode]):
            node = graph.addNewNode(SimpleNode.__name__)
            nodeName = node.name
            graph.save()
            # Create the node's internal folder to ensure that Graph.update() will call
            # updateStatusFromCache() on reload, thus checking that no "AttributeError: 'NoneType' object
            # has no attribute 'xxx'" is raised.
            os.makedirs(node.internalFolder)

        # SimpleNode is no longer registered: reloading will produce a CompatibilityNode
        # with nodeDesc=None.
        loadedGraph = loadGraph(graph.filepath)

        assert len(loadedGraph.nodes) == 1
        assert len(loadedGraph.compatibilityNodes) == 1
        assert isinstance(loadedGraph.node(nodeName), CompatibilityNode)
