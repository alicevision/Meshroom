import pytest

from meshroom.core import desc, pluginManager
from meshroom.core.plugins.base import NodeDescProviderStatus

from .utils import registeredNodeTypes, registerNodeDesc, unregisterNodeDesc


class RoundFloat(desc.ConversionNode):
    inputs = [
        desc.FloatParam(name="input", label="Input", description="", value=0.0),
        desc.ChoiceParam(name="mode", label="Mode", description="", values=["round", "floor"], value="round"),
    ]
    outputs = [
        desc.IntParam(name="output", label="Output", description="", value=None),
    ]

    def convert(self, node, value):
        return int(value // 1) if node.mode.value == "floor" else int(round(value))


class ConversionWithoutDynamicOutput(desc.ConversionNode):
    inputs = [
        desc.FloatParam(name="input", label="Input", description="", value=0.0),
    ]
    outputs = [
        desc.IntParam(name="output", label="Output", description="", value=0),
    ]


class ConversionWithoutInput(desc.ConversionNode):
    inputs = [
        desc.FloatParam(name="value", label="Value", description="", value=0.0),
    ]
    outputs = [
        desc.IntParam(name="output", label="Output", description="", value=None),
    ]


class TestConversionNodeDescription:
    @pytest.mark.parametrize("nodeDesc", [ConversionWithoutDynamicOutput, ConversionWithoutInput])
    def test_invalidConversionNodeDescriptionIsRejected(self, nodeDesc):
        registerNodeDesc(nodeDesc)
        try:
            provider = pluginManager.getNodeDescProvider(nodeDesc.__name__)
            assert provider.status == NodeDescProviderStatus.DESC_ERROR
        finally:
            unregisterNodeDesc(nodeDesc)

    def test_validConversionNodeDescription(self):
        with registeredNodeTypes([RoundFloat]):
            provider = pluginManager.getNodeDescProvider(RoundFloat.__name__)
            assert provider.status == NodeDescProviderStatus.VALID
