"""
Firefox-compatible type stubs for DOM operations.

These types replace the CDP-specific types that were previously imported from cdp_use.
They provide the same interface but are browser-agnostic.

NOTE: Many types are TypedDict instead of dataclass because CDP returns raw JSON dicts,
and the dom/service.py code accesses them with dict-style syntax (node['nodeId']).
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, TypedDict


# ============================================================================
# Target Types (replaces cdp_use.cdp.target.types)
# ============================================================================

# Simple string types for identifiers
SessionID = str
TargetID = str


@dataclass
class TargetInfo:
    """Information about a browser target (page, iframe, etc.)."""
    target_id: TargetID
    type: str = 'page'
    title: str = ''
    url: str = ''
    attached: bool = False
    opener_id: Optional[TargetID] = None
    can_access_opener: bool = False
    opener_frame_id: Optional[str] = None
    browser_context_id: Optional[str] = None
    subtype: Optional[str] = None


# ============================================================================
# DOM Types (replaces cdp_use.cdp.dom.types)
# ============================================================================

class ShadowRootType(str, Enum):
    """Shadow root types."""
    USER_AGENT = 'user-agent'
    OPEN = 'open'
    CLOSED = 'closed'


# ============================================================================
# Accessibility Types (replaces cdp_use.cdp.accessibility.types)
# - Using TypedDict because CDP returns raw JSON dicts
# ============================================================================

class AXPropertyName(str, Enum):
    """Accessibility property names."""
    BUSY = 'busy'
    DISABLED = 'disabled'
    EDITABLE = 'editable'
    FOCUSABLE = 'focusable'
    FOCUSED = 'focused'
    HIDDEN = 'hidden'
    HIDDEN_ROOT = 'hiddenRoot'
    INVALID = 'invalid'
    KEYSHORTCUTS = 'keyshortcuts'
    SETTABLE = 'settable'
    ROLEDESCRIPTION = 'roledescription'
    LIVE = 'live'
    ATOMIC = 'atomic'
    RELEVANT = 'relevant'
    ROOT = 'root'
    AUTOCOMPLETE = 'autocomplete'
    HAS_POPUP = 'hasPopup'
    LEVEL = 'level'
    MULTISELECTABLE = 'multiselectable'
    ORIENTATION = 'orientation'
    MULTILINE = 'multiline'
    READONLY = 'readonly'
    REQUIRED = 'required'
    VALUEMIN = 'valuemin'
    VALUEMAX = 'valuemax'
    VALUETEXT = 'valuetext'
    CHECKED = 'checked'
    EXPANDED = 'expanded'
    MODAL = 'modal'
    PRESSED = 'pressed'
    SELECTED = 'selected'
    ACTIVEDESCENDANT = 'activedescendant'
    CONTROLS = 'controls'
    DESCRIBEDBY = 'describedby'
    DETAILS = 'details'
    ERRORMESSAGE = 'errormessage'
    FLOWTO = 'flowto'
    LABELLEDBY = 'labelledby'
    OWNS = 'owns'
    URL = 'url'


class AXValue(TypedDict, total=False):
    """Accessibility value as TypedDict for dict-style access."""
    type: str
    value: Any
    relatedNodes: list
    sources: list


class AXProperty(TypedDict):
    """Accessibility property as TypedDict."""
    name: str
    value: AXValue


class AXNode(TypedDict, total=False):
    """Accessibility tree node as TypedDict for dict-style access."""
    nodeId: str
    ignored: bool
    ignoredReasons: list
    role: AXValue
    chromeRole: AXValue
    name: AXValue
    description: AXValue
    value: AXValue
    properties: list[AXProperty]
    childIds: list[str]
    backendDOMNodeId: int
    frameId: str


# ============================================================================
# Command Return Types (replaces cdp_use.cdp.*.commands return types)
# ============================================================================

class GetFullAXTreeReturns(TypedDict):
    """Return type for Accessibility.getFullAXTree."""
    nodes: list[AXNode]


class GetDocumentReturns(TypedDict, total=False):
    """Return type for DOM.getDocument."""
    root: Any  # DOM Node


class CaptureSnapshotReturns(TypedDict, total=False):
    """Return type for DOMSnapshot.captureSnapshot."""
    documents: list
    strings: list[str]


# ============================================================================
# DOM Node Type (replaces cdp_use.cdp.dom.types.Node)
# - Using TypedDict because CDP returns raw JSON dicts
# ============================================================================

class Node(TypedDict, total=False):
    """DOM Node type as TypedDict compatible with CDP Node structure."""
    nodeId: int
    parentId: int
    backendNodeId: int
    nodeType: int  # 1=ELEMENT_NODE, 3=TEXT_NODE, etc.
    nodeName: str
    localName: str
    nodeValue: str
    childNodeCount: int
    children: list['Node']
    attributes: list[str]  # Flat list: [name1, value1, name2, value2, ...]
    documentURL: str
    baseURL: str
    publicId: str
    systemId: str
    internalSubset: str
    xmlVersion: str
    name: str
    value: str
    pseudoType: str
    pseudoIdentifier: str
    shadowRootType: str
    frameId: str
    contentDocument: 'Node'
    shadowRoots: list['Node']
    templateContent: 'Node'
    pseudoElements: list['Node']
    distributedNodes: list
    isSVG: bool
    compatibilityMode: str
    assignedSlot: dict
