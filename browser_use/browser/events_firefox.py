"""
Event definitions for Firefox browser communication.

This module contains all browser events without CDP dependencies.
Uses standard Python types instead of cdp_use types.
"""

import inspect
import os
from typing import Any, Literal, Optional

from bubus import BaseEvent
from bubus.models import T_EventResultType
from pydantic import BaseModel, Field, field_validator

from browser_use.browser.views import BrowserStateSummary
from browser_use.dom.views import EnhancedDOMTreeNode


# Type alias to replace CDP's TargetID - just a string identifier
TargetID = str


def _get_timeout(env_var: str, default: float) -> float | None:
    """
    Safely parse environment variable timeout values with robust error handling.

    Args:
        env_var: Environment variable name (e.g. 'TIMEOUT_NavigateToUrlEvent')
        default: Default timeout value as float (e.g. 15.0)

    Returns:
        Parsed float value or the default if parsing fails
    """
    env_value = os.getenv(env_var)
    if env_value:
        try:
            parsed = float(env_value)
            if parsed < 0:
                print(f'Warning: {env_var}={env_value} is negative, using default {default}')
                return default
            return parsed
        except (ValueError, TypeError):
            print(f'Warning: {env_var}={env_value} is not a valid number, using default {default}')

    return default


# ============================================================================
# Agent/Tools -> BrowserSession Events (High-level browser actions)
# ============================================================================


class ElementSelectedEvent(BaseEvent[T_EventResultType]):
    """An element was selected."""

    node: EnhancedDOMTreeNode

    @field_validator('node', mode='before')
    @classmethod
    def serialize_node(cls, data: EnhancedDOMTreeNode | None) -> EnhancedDOMTreeNode | None:
        if data is None:
            return None
        return EnhancedDOMTreeNode(
            node_id=data.node_id,
            backend_node_id=data.backend_node_id,
            session_id=data.session_id,
            frame_id=data.frame_id,
            target_id=data.target_id,
            node_type=data.node_type,
            node_name=data.node_name,
            node_value=data.node_value,
            attributes=data.attributes,
            is_scrollable=data.is_scrollable,
            is_visible=data.is_visible,
            absolute_position=data.absolute_position,
            content_document=None,
            shadow_root_type=None,
            shadow_roots=[],
            parent_node=None,
            children_nodes=[],
            ax_node=None,
            snapshot_node=None,
        )


class NavigateToUrlEvent(BaseEvent[None]):
    """Navigate to a specific URL."""

    url: str
    wait_until: Literal['load', 'domcontentloaded', 'networkidle', 'commit'] = 'load'
    timeout_ms: int | None = None
    new_tab: bool = Field(
        default=False, 
        description='Set True to leave the current tab alone and open a new tab in the foreground for the new URL'
    )

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_NavigateToUrlEvent', 15.0))


class ClickElementEvent(ElementSelectedEvent[dict[str, Any] | None]):
    """Click an element."""

    node: 'EnhancedDOMTreeNode'
    button: Literal['left', 'right', 'middle'] = 'left'

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ClickElementEvent', 15.0))


class ClickCoordinateEvent(BaseEvent[dict]):
    """Click at specific coordinates."""

    coordinate_x: int
    coordinate_y: int
    button: Literal['left', 'right', 'middle'] = 'left'
    force: bool = False

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ClickCoordinateEvent', 15.0))


class TypeTextEvent(ElementSelectedEvent[dict | None]):
    """Type text into an element."""

    node: 'EnhancedDOMTreeNode'
    text: str
    mode: Literal['default', 'append'] = 'default'
    clear: bool = True  # Whether to clear the field before typing
    is_sensitive: bool = False  # Whether the text contains sensitive data
    sensitive_key_name: str | None = None  # Name of the sensitive key

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_TypeTextEvent', 15.0))


class SendKeysEvent(BaseEvent[dict | None]):
    """Send keyboard keys."""

    keys: str
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_SendKeysEvent', 15.0))


class ScrollEvent(BaseEvent[dict | None]):
    """Scroll the page."""

    delta_x: int = 0
    delta_y: int = 0
    direction: Literal['up', 'down', 'left', 'right'] | None = None
    amount: int | None = None
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ScrollEvent', 10.0))


class ScrollToTextEvent(BaseEvent[dict | None]):
    """Scroll to find text on page."""

    text: str
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ScrollToTextEvent', 15.0))


class ExtractContentEvent(BaseEvent[str | None]):
    """Extract content from page."""

    query: str | None = None
    selector: str | None = None
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ExtractContentEvent', 30.0))


class ScreenshotEvent(BaseEvent[str]):
    """Take a screenshot."""

    full_page: bool = False
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ScreenshotEvent', 10.0))


class EvaluateJsEvent(BaseEvent[Any]):
    """Execute JavaScript on page."""

    script: str
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_EvaluateJsEvent', 30.0))


class WaitEvent(BaseEvent[None]):
    """Wait for a specified time."""

    seconds: float
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_WaitEvent', 60.0))


# ============================================================================
# Tab Management Events
# ============================================================================


class SwitchTabEvent(BaseEvent[None]):
    """Switch to a different tab."""

    target_id: TargetID

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_SwitchTabEvent', 5.0))


class CloseTabEvent(BaseEvent[None]):
    """Close a tab."""

    target_id: TargetID | None = None  # None = close current tab

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_CloseTabEvent', 5.0))


class NewTabEvent(BaseEvent[TargetID | None]):
    """Create a new tab."""

    url: str | None = None
    focus: bool = True

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_NewTabEvent', 10.0))


class TabCreatedEvent(BaseEvent[None]):
    """Tab was created."""

    target_id: TargetID
    url: str = 'about:blank'
    focus: bool = True


class TabClosedEvent(BaseEvent[None]):
    """Tab was closed."""

    target_id: TargetID


# ============================================================================
# Browser Lifecycle Events
# ============================================================================


class BrowserStartEvent(BaseEvent[None]):
    """Request to start the browser."""

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_BrowserStartEvent', 60.0))


class BrowserStopEvent(BaseEvent[None]):
    """Request to stop the browser."""

    force: bool = False  # If True, kill immediately; if False, graceful shutdown

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_BrowserStopEvent', 30.0))


class BrowserConnectedEvent(BaseEvent[None]):
    """Browser connection established."""

    cdp_url: str | None = None  # Kept for compatibility, will be 'firefox://bidi' for Firefox


class BrowserStoppedEvent(BaseEvent[None]):
    """Browser has stopped."""

    pass


class BrowserErrorEvent(BaseEvent[None]):
    """Browser error occurred."""

    error: str
    target_id: TargetID | None = None


class BrowserLaunchEvent(BaseEvent['BrowserLaunchResult']):
    """Request to launch browser process."""

    pass


class BrowserLaunchResult(BaseModel):
    """Result of browser launch."""

    success: bool = True
    cdp_url: str | None = None
    error: str | None = None


# ============================================================================
# Navigation Events
# ============================================================================


class NavigationStartedEvent(BaseEvent[None]):
    """Navigation has started."""

    url: str
    target_id: TargetID | None = None


class NavigationCompleteEvent(BaseEvent[None]):
    """Navigation has completed."""

    url: str
    target_id: TargetID | None = None


class GoBackEvent(BaseEvent[None]):
    """Go back in browser history."""

    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_GoBackEvent', 15.0))


class GoForwardEvent(BaseEvent[None]):
    """Go forward in browser history."""

    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_GoForwardEvent', 15.0))


class RefreshPageEvent(BaseEvent[None]):
    """Refresh the current page."""

    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_RefreshPageEvent', 30.0))


# ============================================================================
# Focus & Selection Events
# ============================================================================


class AgentFocusChangedEvent(BaseEvent[None]):
    """Agent focus changed to different tab."""

    target_id: TargetID


class FocusElementEvent(ElementSelectedEvent[None]):
    """Focus an element."""

    node: 'EnhancedDOMTreeNode'

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_FocusElementEvent', 5.0))


class BlurElementEvent(BaseEvent[None]):
    """Remove focus from current element."""

    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_BlurElementEvent', 5.0))


# ============================================================================
# Form Events
# ============================================================================


class SelectOptionEvent(ElementSelectedEvent[None]):
    """Select an option from dropdown/select."""

    node: 'EnhancedDOMTreeNode'
    value: str | None = None
    label: str | None = None
    index: int | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_SelectOptionEvent', 10.0))


class UploadFileEvent(ElementSelectedEvent[None]):
    """Upload a file to file input."""

    node: 'EnhancedDOMTreeNode'
    file_paths: list[str]

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_UploadFileEvent', 30.0))


class GetDropdownOptionsEvent(ElementSelectedEvent[list[dict] | None]):
    """Get available options from a dropdown/select element."""

    node: 'EnhancedDOMTreeNode'

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_GetDropdownOptionsEvent', 10.0))


class ClearInputEvent(ElementSelectedEvent[None]):
    """Clear an input field."""

    node: 'EnhancedDOMTreeNode'

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ClearInputEvent', 5.0))


# ============================================================================
# State Events
# ============================================================================


class BrowserStateRequestEvent(BaseEvent[BrowserStateSummary | None]):
    """Request current browser state."""

    include_screenshot: bool = False
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_BrowserStateRequestEvent', 30.0))


class DOMExtractEvent(BaseEvent[dict | None]):
    """Extract DOM tree from page."""

    target_id: TargetID | None = None
    max_depth: int | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_DOMExtractEvent', 30.0))


class SaveStorageStateEvent(BaseEvent[None]):
    """Save browser storage state (cookies, localStorage)."""

    file_path: str | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_SaveStorageStateEvent', 10.0))


class RestoreStorageStateEvent(BaseEvent[None]):
    """Restore browser storage state."""

    file_path: str | None = None
    storage_state: dict | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_RestoreStorageStateEvent', 10.0))


# ============================================================================
# Download Events
# ============================================================================


class FileDownloadedEvent(BaseEvent[None]):
    """A file was downloaded."""

    file_path: str
    target_id: TargetID | None = None


class WaitForDownloadEvent(BaseEvent[str | None]):
    """Wait for a download to complete."""

    timeout_ms: int = 30000
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_WaitForDownloadEvent', 60.0))


# ============================================================================
# Dialog Events
# ============================================================================


class DialogEvent(BaseEvent[None]):
    """A dialog (alert, confirm, prompt) appeared."""

    dialog_type: Literal['alert', 'confirm', 'prompt', 'beforeunload']
    message: str
    target_id: TargetID | None = None


class HandleDialogEvent(BaseEvent[None]):
    """Handle a dialog."""

    accept: bool = True
    prompt_text: str | None = None
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_HandleDialogEvent', 5.0))


# ============================================================================
# Hover & Mouse Events
# ============================================================================


class HoverElementEvent(ElementSelectedEvent[None]):
    """Hover over an element."""

    node: 'EnhancedDOMTreeNode'

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_HoverElementEvent', 5.0))


class MouseMoveEvent(BaseEvent[None]):
    """Move mouse to coordinates."""

    x: int
    y: int
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_MouseMoveEvent', 5.0))


class DragAndDropEvent(BaseEvent[None]):
    """Drag and drop operation."""

    source_selector: str
    target_selector: str
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_DragAndDropEvent', 15.0))


# ============================================================================
# Viewport Events
# ============================================================================


class SetViewportEvent(BaseEvent[None]):
    """Set viewport size."""

    width: int
    height: int
    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_SetViewportEvent', 5.0))


class GetViewportEvent(BaseEvent[dict | None]):
    """Get current viewport size."""

    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_GetViewportEvent', 5.0))


# ============================================================================
# Network Events (simplified for Firefox)
# ============================================================================


class NetworkRequestEvent(BaseEvent[None]):
    """A network request was made."""

    url: str
    method: str
    target_id: TargetID | None = None


class NetworkResponseEvent(BaseEvent[None]):
    """A network response was received."""

    url: str
    status: int
    target_id: TargetID | None = None


class SetExtraHeadersEvent(BaseEvent[None]):
    """Set extra HTTP headers."""

    headers: dict[str, str]

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_SetExtraHeadersEvent', 5.0))


# ============================================================================
# Accessibility Events (simplified for Firefox)
# ============================================================================


class GetAccessibilityTreeEvent(BaseEvent[dict | None]):
    """Get accessibility tree."""

    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_GetAccessibilityTreeEvent', 30.0))


# ============================================================================
# Highlight/Debug Events
# ============================================================================


class HighlightElementEvent(ElementSelectedEvent[None]):
    """Highlight an element for debugging."""

    node: 'EnhancedDOMTreeNode'
    color: str = 'red'
    duration_ms: int = 2000

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_HighlightElementEvent', 5.0))


class ClearHighlightsEvent(BaseEvent[None]):
    """Clear all element highlights."""

    target_id: TargetID | None = None

    event_timeout: float | None = Field(default_factory=lambda: _get_timeout('TIMEOUT_ClearHighlightsEvent', 5.0))
