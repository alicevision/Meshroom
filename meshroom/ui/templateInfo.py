""" Pipeline templates for the UI: the registered templates with their metadata (header "templateInfo"), category
colors, icons and labels.
"""
import colorsys
import json
import logging
import os
import re
import zlib
from typing import Dict, Iterable, List, Optional

from PySide6.QtCore import QObject, Signal, Slot, Property

import meshroom.core
from meshroom.core.graphIO import getTemplateInfo
from meshroom.env import meshroomFolder
from meshroom.ui.components.materialIcons import readMaterialIcons

# Names of all the MaterialIcons, read from the icon font
MATERIAL_ICONS = list(readMaterialIcons())
# Built-in category colors ({category name: "#RRGGBB"}), matched case-insensitively
CATEGORY_COLORS_FILE = os.path.join(meshroomFolder, "ui", "config", "templateCategoryColors.json")

UNCATEGORIZED_COLOR = "#6A6C71"
# Icons listed while nothing is searched, relevant to pipelines (those missing from MaterialIcons are skipped)
DEFAULT_ICONS = (
    "photo_camera", "camera", "videocam", "movie", "view_in_ar", "_3d_rotation", "_360",
    "panorama", "panorama_photosphere", "panorama_fish_eye", "hdr_on", "filter_hdr", "light_mode", "flash_on",
    "lens", "grid_on", "straighten", "palette", "raw_on", "texture", "image",
)
# Fields edited by the Save As Template dialog; any other key of an existing templateInfo is kept
EDITABLE_FIELDS = ("label", "category", "icon", "description")

# Saturation and lightness of the hashed category colors
HASH_SATURATION = 0.65
HASH_LIGHTNESS = 0.62


def loadCategoryColors(path: str = CATEGORY_COLORS_FILE) -> Dict[str, str]:
    """ Return the built-in category colors {category name: color} read from the JSON file at `path`. """
    try:
        with open(path) as file:
            colors = json.load(file)
    except (OSError, ValueError) as e:
        logging.warning(f"Could not read the template category colors ({path}): {e}")
        return {}
    if not isinstance(colors, dict):
        logging.warning(f"Invalid template category colors ({path}): expected a JSON object.")
        return {}
    return {str(name): str(color) for name, color in colors.items()}


def hashedCategoryColor(name: str) -> str:
    """ Return a color computed from the lower-case `name`: the same name gets the same color on every machine.

    The hue is crc32 of the UTF-8 lower-case name modulo 360, with a fixed saturation and lightness.
    """
    hue = zlib.crc32(name.strip().lower().encode("utf-8")) % 360
    r, g, b = colorsys.hls_to_rgb(hue / 360.0, HASH_LIGHTNESS, HASH_SATURATION)
    return "#{:02X}{:02X}{:02X}".format(round(r * 255), round(g * 255), round(b * 255))


def categoryColor(name: Optional[str], colors: Optional[Dict[str, str]] = None) -> str:
    """ Return the color of the category `name`.

    Args:
        name: the category name; empty or None for an uncategorised template.
        colors: the built-in colors {category name: color}, looked up case-insensitively first.

    Returns:
        str: the color from `colors` if listed, otherwise the color hashed from the lower-case name.
    """
    name = (name or "").strip()
    if not name:
        return UNCATEGORIZED_COLOR
    lowerName = name.lower()
    for key, color in (colors or {}).items():
        if key.strip().lower() == lowerName:
            return color
    return hashedCategoryColor(name)


def mergeCategories(*categoryLists: Iterable[str]) -> List[str]:
    """ Merge category names, ignoring empty names and case-insensitive duplicates (the first spelling is kept). """
    merged = {}
    for categories in categoryLists:
        for category in categories:
            category = category.strip() if isinstance(category, str) else ""
            if category and category.lower() not in merged:
                merged[category.lower()] = category
    return list(merged.values())


def defaultTemplateLabel(key: str) -> str:
    """ Return the label derived from the template key, split on capital letters (e.g. "panoramaHdr" -> "Panorama Hdr"). """
    if not key:
        return ""
    key = key[0].upper() + key[1:]
    return " ".join(re.findall("[A-Z][^A-Z]*", key)) or key


def updatedTemplateInfo(currentInfo: Optional[dict], editedInfo: Optional[dict]) -> dict:
    """ Return the templateInfo to save: `currentInfo` updated with the editable fields of `editedInfo`.

    Text values are stripped and empty fields are dropped, so a template without any info stores none.
    Keys that are not edited by the dialog are kept from `currentInfo`.
    """
    info = {k: v for k, v in (currentInfo or {}).items() if k not in EDITABLE_FIELDS}
    for field in EDITABLE_FIELDS:
        value = (editedInfo or {}).get(field)
        value = value.strip() if isinstance(value, str) else value
        if value:
            info[field] = value
    return info


def searchIcons(query: str, names: Iterable[str] = MATERIAL_ICONS,
                defaults: Iterable[str] = DEFAULT_ICONS) -> List[str]:
    """ Return the icon `names` matching all the words of `query` (case-insensitive, "_" and spaces are equivalent).

    `names` defaults to all the MaterialIcons. Names starting with the query come first. An empty query returns the `defaults` that are in `names`.
    """
    query = (query or "").strip().lower().replace("_", " ")
    words = query.split()
    if not words:
        available = set(names)
        return [name for name in defaults if name in available]
    matches = [name for name in names if all(word in name.lower().replace("_", " ") for word in words)]
    return sorted(matches, key=lambda name: not name.lower().replace("_", " ").lstrip(" ").startswith(query))


class PipelineTemplates(QObject):
    """ The registered pipeline templates with their metadata, exposed to QML.

    The template files are read on first access only, then again on `reload`.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._templates = None
        self._names = []
        self._byKey = {}

    def _readTemplates(self):
        """ Read the metadata of the registered templates, sorted by key. """
        templates = []
        for key in sorted(meshroom.core.pipelineTemplates.keys()):
            # A broken template file must not prevent the application from starting
            try:
                info = getTemplateInfo(key)
            except Exception as e:
                logging.warning(f"Could not read the metadata of the template '{key}': {e}")
                info = {}

            def text(field):
                # Template headers can be edited by hand: ignore values that are not text
                value = info.get(field)
                return value.strip() if isinstance(value, str) else ""

            # e.g: the template "panoramaHdr" is named "Panorama Hdr"
            name = defaultTemplateLabel(key)
            templates.append({
                "name": name,
                "key": key,
                "path": meshroom.core.pipelineTemplates[key],
                "label": text("label") or name,
                "category": text("category"),
                "icon": text("icon"),
                "description": text("description"),
            })
        self._templates = templates
        self._names = [t["name"] for t in templates]
        self._byKey = {t["key"]: t for t in templates}

    def _getTemplates(self) -> List[dict]:
        """ Return the templates as {"name", "key", "path", "label", "category", "icon", "description"}, sorted by key.

        The name is derived from the key, so it is unique; the label is the one of the template metadata, the name
        when it has none.
        """
        if self._templates is None:
            self._readTemplates()
        return self._templates

    def _getNames(self) -> List[str]:
        self._getTemplates()
        return self._names

    def template(self, key: str) -> Optional[dict]:
        """ Return the template registered as `key`, None if there is none. """
        self._getTemplates()
        return self._byKey.get(key)

    def usedCategories(self) -> List[str]:
        """ Return the sorted categories of the templates, without the empty ones. """
        return sorted({t["category"] for t in self._getTemplates() if t["category"]})

    @Slot()
    def reload(self):
        """ Register the templates again and read their metadata on next access. """
        meshroom.core.initPipelines()
        self._templates = None
        self.templatesChanged.emit()

    templatesChanged = Signal()
    templates = Property("QVariantList", _getTemplates, notify=templatesChanged)
    names = Property("QVariantList", _getNames, notify=templatesChanged)
