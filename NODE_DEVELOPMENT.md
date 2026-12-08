# Meshroom Node Development


## Node Creation

This guide shows how to implement five common Meshroom node types: Python-based `Node`, external-executable `CommandLineNode`, non-computational `InitNode`, `OutputNode` for pipeline exports, and lightweight `InlineNode`.

### 1. Node (Pure Python)

Use `desc.Node` when your logic runs in Python.
Implement `process(self, node)` to produce outputs.

#### Example: Generate a file

```python
from meshroom.core import desc

class GenerateFile(desc.Node):
    category = "Custom"
    inputs = [
        desc.File(name="input", label="Input", description="", value=""),
        desc.IntParam(name="count", label="Count", description="", value=1),
    ]
    outputs = [
        desc.File(name="output", label="Output", description="", value="{nodeCacheFolder}/out.txt"),
    ]

    def process(self, node):
        # Implement your computation logic here
        with open(node.output.value, "w") as f:
            f.write(f"Processed {node.input.value} ({node.count.value})\n")
```
In this example, the path of the output file is an expression that will always be up-to-date in Meshroom and the corresponding file will be created by the node's computation.

#### Example: Compute values

```python
class AddInt(desc.Node):
    category = "Custom"
    inputs = [
        desc.IntParam(name="a", label="Count", description="", value=1),
        desc.IntParam(name="b", label="Count", description="", value=2),
    ]
    outputs = [
        # Dynamic output value
        desc.IntParam(name="outputInt", label="Count", description="", value=None),
    ]

    def process(self, node):
        # Implement your logic here; set output attributes.
        node.outputInt.value = node.a.value + node.b.value
```
In this example, the output param value will ve valid in Meshroom only at the end of the node computation.


### 2. CommandLineNode (external executable)

Use `desc.CommandLineNode` to wrap an external binary. Define a `commandLine` template with `{variable}` placeholders. Meshroom expands it via `buildCommandLine(chunk)` and executes the result.

#### Example

```python
from meshroom.core import desc

class MyCmdNode(desc.CommandLineNode):
    commandLine = "mytool --input {inputValue} --output {outputValue}"

    inputs = [
        desc.File(name="input", label="Input", description="", value=""),
    ]
    outputs = [
        desc.File(name="output", label="Output", description="", value="{nodeCacheFolder}/out.txt"),
    ]
```

### 3. InitNode (non-computational placeholder)

Use `desc.InitNode` for nodes that only hold data and do not run computation.

#### Example: Init Node

```python
from meshroom.core import desc

class MyInitNode(desc.InitNode):
    category = "Custom"
    inputs = [
        desc.File(name="file", label="File", description="", value=""),
    ]
```

#### Example: Init Node with input Initialization

The InitNodes could be combined with `desc.InputNode` to implement `initialize` for command line batching or initialization from drag&drop.

```python
from meshroom.core import desc

class MyInitNode(desc.InitNode, desc.InputNode):
    category = "Custom"
    inputs = [
        desc.File(name="file", label="File", description="", value=""),
    ]

    def initialize(self, node, inputs, recursiveInputs):
        # Populate attributes from command-line inputs.
        if inputs:
            node.file.value = inputs[0]
```

### 4. OutputNode (pipeline export)

Use the `desc.OutputNode` mixin on a node that represents a pipeline result or export destination. It makes the node discoverable as an output node when a pipeline template is initialized with output nodes enabled.

Declare `outputAttributes` to explicitly expose the inputs that users and command-line tools may configure. Exposed `desc.File` attributes are treated as output folders; other exposed input types can carry export options such as a label or an enable flag.

```python
from meshroom.core import desc


class ExportResults(desc.Node, desc.OutputNode):
    outputAttributes = ["outputFolder", "exportLabel", "enabled"]

    inputs = [
        desc.File(name="outputFolder", label="Output Folder", description="", value=""),
        desc.StringParam(name="exportLabel", label="Export Label", description="", value="results"),
        desc.BoolParam(name="enabled", label="Enabled", description="", value=True),
    ]
```

For compatibility with existing nodes, omit `outputAttributes` to expose the input named by `outputAttribute`, which defaults to `"output"`.

`meshroom_batch --output` accepts the following output-node configuration formats:

- `/path/to/results` configures the output folder of all output nodes.
- `ExportResults_1=/path/to/results` configures one output node.
- `ExportResults_1.exportLabel=final` configures one exposed attribute on one output node.
- `ExportResults:exportLabel=final` configures an exposed attribute on every output node of that type.

Only attributes declared in `outputAttributes` can be set through these targeted forms.

### 5. InlineNode (lightweight evaluation)

Use `desc.InlineNode` for cheap, side-effect-free Python logic, such as string or path manipulation. An inline node is not scheduled: it has no chunks, status, logs or cache folder, and no job on the farm. Its `process` method runs in the process of each downstream node, right before that node computes.

Its dynamic output values are not persisted, so they are only available to the downstream nodes during their computation, and to the exposed outputs of `ComputeMeshroomScene` when the `GraphOutput` of the computed scene reads them. In the UI, an inline node is also evaluated as soon as the nodes it reads are computed, so that its outputs can be displayed, even with no downstream node, and its outputs are cleared when these nodes are no longer computed. An inline node is evaluated once until its inputs change, even if it is read by several chunks or through several paths. Its `process` method must only rely on the current environment, and it must not produce files.

```python
import os
from meshroom.core import desc


class GetBaseName(desc.InlineNode):
    inputs = [
        desc.File(name="path", label="Path", description="", value=""),
    ]

    outputs = [
        desc.StringParam(name="baseName", label="Base Name", description="", value=None),
    ]

    def process(self, node):
        node.baseName.value = os.path.basename(node.path.value)
```


## Attribute Types Available in Meshroom Nodes

Meshroom provides several attribute types you can use in a node’s `inputs` and `outputs`. They are defined in `meshroom.core.desc` and organized into basic parameters, compound containers, geometry helpers, and shape annotations.

### Basic Parameters

| Type | Description | Common Options |
|------|-------------|----------------|
| `BoolParam` | Boolean toggle. | `value` (bool) |
| `IntParam` | Integer with optional range. | `range=(min, max, step)` |
| `FloatParam` | Floating-point with optional range. | `range=(min, max, step)` |
| `StringParam` | Free-form string. | `value` (str) |
| `File` | File or directory path. | `value` (str) |
| `ChoiceParam` | Single or multiple selection from a list. | `values=[...]`, `exclusive` |
| `ColorParam` | RGBA color. | `value` (list/tuple) |
| `PushButtonParam` | Action button in UI; no stored value. | N/A |

### Compound Containers

| Type | Description | Key Args |
|------|-------------|----------|
| `ListAttribute` | Homogeneous list of elements defined by `elementDesc`. | `elementDesc`, `joinChar` |
| `GroupAttribute` | Fixed collection of heterogeneous child attributes (`items`). | `items`, `joinChar` |
| `AnySet` | Flexible, container for any mixed set of child attributes. | N/A (Uses `GroupAttribute`) |

Both inherit from `Attribute` and support nesting (lists of groups, groups with lists).

#### Example: Parameter Types

```python
from meshroom.core import desc

class ParameterTypesSample(desc.Node):
    category = "Custom"
    inputs = [
        desc.BoolParam(name="boolParam", label="Boolean", description="", value=False),
        desc.IntParam(name="intParam", label="Integer", description="", value=10, range=(0, 100, 1)),
        desc.FloatParam(name="floatParam", label="Float", description="", value=3.14, range=(0.0, 10.0, 0.1)),
        desc.StringParam(name="stringParam", label="String", description="", value="default"),
        desc.File(name="fileParam", label="File", description="", value=""),
        desc.ChoiceParam(name="choiceParam", label="Choice", description="", value="opt1", values=["opt1", "opt2", "opt3"], exclusive=True),
        desc.ColorParam(name="colorParam", label="Color", description="", value=[1.0, 0.0, 0.0, 1.0]),
        desc.PushButtonParam(name="buttonParam", label="Button", description=""),
        desc.ListAttribute(
            name="fileList",
            label="File List",
            description="",
            elementDesc=desc.File(name="file", label="File", description="", value=""),
            joinChar=" "
        ),
        desc.GroupAttribute(
            name="inputGroup",
            label="Input Group",
            description="Group with bool, int, string and file",
            items=[
                desc.BoolParam(name="groupBool", label="Boolean", description="", value=True),
                desc.IntParam(name="groupInt", label="Integer", description="", value=42, range=(0, 100, 1)),
                desc.StringParam(name="groupString", label="String", description="", value="groupValue"),
                desc.File(name="groupFile", label="File", description="", value="")
            ]
        )
    ]
    outputs = [
        desc.File(name="outputFile", label="Output File", description="", value="{nodeCacheFolder}/output.txt")
    ]

    def process(self, node):
        with open(node.outputFile.value, "w") as f:
            f.write(f"{node.boolParam.value},{node.intParam.value},{node.floatParam.value},{node.stringParam.value},{node.fileParam.value},{node.choiceParam.value},{node.colorParam.value},{len(node.fileList.value)},{node.inputGroup.groupBool.value},{node.inputGroup.groupInt.value},{node.inputGroup.groupString.value},{node.inputGroup.groupFile.value}\n")
```

### Geometry Helpers

Convenient groups for 2D geometry, built from `GroupAttribute` and `FloatParam`:

| Type | Fields | Example |
|------|--------|---------|
| `Size2d` | `width`, `height` (float) | `Size2d(name="sz", ..., width=1920, height=1080)` |
| `Vec2d` | `x`, `y` (float) | `Vec2d(name="vec", ..., x=0.0, y=1.0)` |


### Attribute Properties

- **Name**: Used to access attributes from script.
- **Label**: Label used for the display in the Node Editor.
- **Description**: Tooltip used in the Node Editor.
- **Range constraints**: `IntParam` and `FloatParam` accept `range=(min, max, step)` to bound values.
- **Enabled**: Parameters can be enabled or disabled dynamically (using a lamda).
- **Advanced**: Parameters can be declared as advanced parameters, so they are hidden by default but could be activated in the UI for experts or developpers.
- **Exposed** in the GraphEditor: Files are exposed in the nodal view by default, other type are hidden by default, but it can be customized per attribute.
- **Dynamic outputs**: Set `value=None` in an output attribute to mark it as dynamically computed.
- **Keyable attributes**: Enable per-key values (e.g., per-view) with `keyable=True` and `keyType`. Supported on basic params and shapes.
- **JoinChar**: Controls string serialization for `ListAttribute` and `GroupAttribute` when used in command lines.


### Advanced: Shape Parameters

Used for UI overlays/annotations; they support `keyable` per-view values:

| Type | Description | Example |
|------|-------------|---------|
| `Point2d` | 2D point (`x`, `y`). | `Point2d(name="pt", ...)` |
| `Line2d` | 2D line defined by two points. | `Line2d(name="ln", ...)` |
| `Rectangle` | Axis-aligned rectangle. | `Rectangle(name="rect", ...)` |
| `Circle` | Circle with center and radius. | `Circle(name="c", ...)` |
| `ShapeList` | List of a single shape type (`shape`). | `ShapeList(name="pts", shape=Point2d(...))` |


## Node Descriptor Properties

| Property | Type | Description | Default |
|----------|------|-------------|---------|
| Class documentation | str | Detailed description of the node's purpose | "" |
| `category` | str | Organizational category in the node library. Use `/` to create sub-categories (e.g. `"Custom/Sub Category"`) | "Other" |
| `cpu` | Level or callable | CPU resource requirement level | Level.NORMAL |
| `ram` | Level or callable | Memory resource requirement level | Level.NORMAL |
| `gpu` | Level or callable | GPU resource requirement level | Level.NONE |
| `size` | Size object | Parallelization size configuration | StaticNodeSize(1) |
| `parallelization` | Parallelization | Chunk division settings | None |

### Example: Basic Node with Properties

```python
class SampleNode(desc.Node):
    """This is the Node documentation that will be available in the Node Editor."""

    category = "Custom Node Category"  # Used in the UI to group nodes in the menu ("/" creates sub-menus, e.g. "Custom/Sub Category")
    size = desc.DynamicNodeSize("inputFiles")  # Size used to define the number of chunks for parallelization

    # Resource levels (`cpu`, `gpu`, `ram`) are used for farm scheduling on suitable hardware
    cpu = Level.NORMAL  # Need standard amount of CPU
    ram = Level.HIGH  # Requires large amount of RAM
    gpu = Level.NONE  # Do not need GPU
```

Resource levels can also be set as callables receiving a node instance, allowing them to be
determined dynamically based on the node's input parameters:

```python
class SampleNode(desc.Node):
    # Dynamically require a GPU based on an input parameter
    gpu = lambda node: desc.Level.INTENSIVE if node.attribute("useGpu").value else desc.Level.NONE
```

The resolved value for a node instance is accessible via the `cpu`, `gpu`, and `ram` properties
on the node object (e.g. `node.cpu`, `node.gpu`, `node.ram`).

### Submission Settings

When a node is submitted to a render farm, the submitter reads its `desc.SubmissionSettings` 
which hold one `desc.StageSettings` per stage: `preprocess`, `process` and `postprocess`.
Each `StageSettings` can contain settings that will be used to setup the submitted job.
By default, the `process` stage is initialized with the node's `cpu`, `ram`, `gpu`, 
while the `preprocess` and `postprocess` stages use the default levels.

Override `getSubmissionSettings` to customize them:

```python
class SampleNode(desc.Node):
    cpu = desc.Level.INTENSIVE

    def getSubmissionSettings(self, node):
        settings = super().getSubmissionSettings(node)
        settings.preprocess.ram = desc.Level.EXTREME
        return settings
```

Submitters retrieve the settings of a stage with `settings.getStageSettings("preprocess")`.


## Parallelizing a Node

Meshroom enables node parallelization by splitting work into independent chunks that can be distributed on multiple workstations on compute farm. Configure parallelization by setting `size` and `parallelization` properties on your node descriptor.

### Configuration

#### Size Strategies
- **StaticNodeSize**: Fixed number of tasks
- **DynamicNodeSize**: Size based on an input attribute (list length or linked node size)
- **MultiDynamicNodeSize**: Sum of sizes from multiple input attributes
- **callable**: A callable (e.g. a lambda) receiving the node instance: `lambda node: node.sizeInput.value`

#### Parallelization Settings
Set `parallelization` to control chunk division:
- `blockSize`: Items per chunk
- `staticNbBlocks`: Fixed number of chunks (alternative to blockSize)

### Implementation Examples

#### CommandLineNode with Static Parallelization
```python
class MyParallelCmd(desc.CommandLineNode):
    commandLine = "mytool --input {inputValue} --output {outputValue}"
    commandLineRange = "--range {rangeStart} {rangeEnd}"  # Specific way to precise the range to compute on the command line
    
    size = desc.StaticNodeSize(100)  # 100 items total
    parallelization = desc.Parallelization(blockSize=10)  # 10 chunks of 10 items
```

#### Node with Dynamic Size
```python
class MyParallelNode(desc.Node):
    size = desc.DynamicNodeSize("inputList")  # Size matches list length
    parallelization = desc.Parallelization(blockSize=3)  # Create a chunk every 3 elements in the list
    
    def processChunk(self, chunk):
        # Process chunk.range.iteration
        pass
```

### Range and Chunk Behavior

Each chunk receives a `Range` object with:
- `iteration`: Chunk index
- `start`/`end`: Item indices for this chunk
- `blockSize`: Items per chunk
- `nbBlocks`: Total chunks

For `CommandLineNode`, range placeholders are automatically injected into `commandLineRange` when `node.isParallelized` and `node.size > 1`.


## Data shown in the Data Browser

A node descriptor can provide tabular data to the Data Browser panel by overriding `getBrowsableData(self, node)`: it is called when the node is double-clicked in the Graph Editor, and again when its status or its folder changes. It returns `None` (the default), a `desc.BrowsableData`, or a loader.

```python
def getBrowsableData(self, node):
    fields = [desc.Field("id", "Id", desc.FieldType.INT), desc.Field("path", "Image", desc.FieldType.IMAGE)]
    return desc.BrowsableData(fields, [{"id": 1, "path": "/a.jpg"}, {"id": 2}], key="id")
```

- `desc.Field(name, label, type)`: a column; `desc.FieldType` is one of `STR`, `INT`, `FLOAT`, `BOOL`, `FILE`, `IMAGE`.
- `desc.BrowsableData(fields, records, key=None)`: records are dicts keyed by field name and may omit fields; `key` optionally names the field identifying a record. `imageField` is the name of the first `IMAGE` field.
- Invalid data (duplicate field names, unknown `key`, record not a dict or with an unknown field) is logged as an error and ignored (`desc.checkBrowsableData`).
- The hook is called on the main thread: it may only read attribute values and must return quickly. To read files, return a loader, a callable without argument returning a `BrowsableData` (or `None`), that captures plain values only (no node or attribute): it runs in a worker thread.


## Installation

See [INSTALL_PLUGINS.md](./INSTALL_PLUGINS.md)
