import os
import re

pattern = r"(?P<FILESTEM_PREFIX>.*?)(?P<FRAMEID_STR>[-._]\d+)?(?P<EXTENSION>\.\w{3,4})"
compiled_pattern = re.compile(pattern)
compiled_frameId = re.compile(r"(\D+)?(?P<FRAMEID>\d+$)")

def getFileElements(inputFilePath: str):

    filename = os.path.basename(inputFilePath)
    match = compiled_pattern.fullmatch(filename)
    frameId_str = None

    fileElements = {}
    if match:
        frameId_str = match.group("FRAMEID_STR")
        fileElements = {
            "<PATH>": inputFilePath,
            "<FILENAME>": filename,
            "<FILESTEM>": match.group("FILESTEM_PREFIX"),
            "<FILESTEM_PREFIX>": match.group("FILESTEM_PREFIX"),
            "<EXTENSION>": match.group("EXTENSION"),
        }

    if frameId_str is not None:
        fileElements["<FRAMEID_STR>"] = frameId_str
        fileElements["<FILESTEM>"] += frameId_str
        match_frameId = compiled_frameId.search(frameId_str)
        fileElements["<FRAMEID>"] = match_frameId.group("FRAMEID")

    return fileElements


def getViewElements(vp):

    vpPath = vp.childAttribute("path").value

    viewElements = getFileElements(vpPath)

    viewElements["<VIEW_ID>"] = str(vp.childAttribute("viewId").value)
    viewElements["<INTRINSIC_ID>"] = str(vp.childAttribute("intrinsicId").value)
    viewElements["<POSE_ID>"] = str(vp.childAttribute("poseId").value)

    return viewElements


def replacePatterns(input, pattern, replacements):
    # Use all substrings of "input" matching the regex "pattern" as a key to substitute themselves by their value in the dictionary "replacements".
    # If "replacements" does not contain the key, the key is removed from "input" to build the resolved string.
    def replaceMatch(match):
        key = match.group()
        return replacements.get(key, "")
    return pattern.sub(replaceMatch, input)


compiled_element = re.compile(r"<\w*>")
compiled_camelBoundary = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def toUpperSnake(name: str) -> str:
    """ Return the tag name of a field name: "intrinsicId" -> "INTRINSIC_ID". """
    return compiled_camelBoundary.sub("_", name).upper()


def resolveRecordPath(template: str, record: dict, imageField=None) -> str:
    """
    Resolve the tags of a path template with the values of a record (e.g. a Data Browser record).

    Each field "fooBar" of the record gives the tag <FOO_BAR>; the value of the image field also gives the path tags
    (<PATH>, <FILENAME>, <FILESTEM>, <FRAMEID>, ...), which take precedence. Unknown tags are removed.

    Args:
        template: the path template, e.g. "{cache}/<VIEW_ID>.exr".
        record: the record, as a dict of field name -> value.
        imageField: the name of the field holding the image path, if any.

    Returns:
        The resolved path.
    """
    replacements = {f"<{toUpperSnake(name)}>": str(value) for name, value in record.items() if value is not None}
    imagePath = record.get(imageField) if imageField else None
    if imagePath:
        replacements.update(getFileElements(str(imagePath)))
    return replacePatterns(template, compiled_element, replacements)

def resolvePath(input, outputTemplate: str) -> str:

    if isinstance(input, str):
        replacements = getFileElements(input)
    else:
        replacements = getViewElements(input)

    resolved = replacePatterns(outputTemplate, compiled_element, replacements)

    return resolved
