"""
Base Browser Adapter - Abstract interface for browser control.

This module defines the contract that all browser adapters must implement,
enabling browser-use to work with different browser engines.

DESIGN PHILOSOPHY:
- Agent Brain: Decides WHAT to do (browser-agnostic)
- Browser Adapter: Handles HOW to do it (browser-specific)

The adapter pattern allows:
1. Easy switching between browser engines
2. Testing with mock adapters
3. Future support for additional browsers
4. Clean separation of concerns
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional, TypeVar, Generic
import asyncio
import logging

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# =============================================================================
# Action Types - Browser-agnostic action definitions
# =============================================================================

class ActionType(str, Enum):
    """Standard action types supported by all browser adapters."""
    CLICK = "click"
    TYPE = "type"
    SCROLL = "scroll"
    NAVIGATE = "navigate"
    EXTRACT = "extract"
    SCREENSHOT = "screenshot"
    EVALUATE = "evaluate"  # Execute arbitrary JavaScript
    WAIT = "wait"
    GO_BACK = "go_back"
    GO_FORWARD = "go_forward"
    RELOAD = "reload"
    CLOSE_TAB = "close_tab"
    SWITCH_TAB = "switch_tab"
    NEW_TAB = "new_tab"
    HIGHLIGHT = "highlight"  # Visual debugging
    OBSERVE_DOM = "observe_dom"  # Start DOM mutation observer


class ActionRequest(BaseModel):
    """
    Standard action request format used by all browser adapters.
    
    This is the canonical format for browser actions. The agent emits these,
    and the browser adapter executes them according to its implementation.
    
    Example:
        {
            "type": "click",
            "selector": "#submit-button",
            "value": null
        }
    """
    type: ActionType
    selector: Optional[str] = Field(default=None, description="CSS selector for element-based actions")
    value: Optional[str] = Field(default=None, description="Value for type, navigate, scroll, etc.")
    
    # Additional action parameters
    coordinates: Optional[tuple[int, int]] = Field(default=None, description="X,Y coordinates for coordinate-based actions")
    button: str = Field(default="left", description="Mouse button: left, right, middle")
    clear_first: bool = Field(default=True, description="Clear field before typing")
    timeout_ms: Optional[int] = Field(default=None, description="Action-specific timeout override")
    
    # Metadata
    element_index: Optional[int] = Field(default=None, description="Element index from DOM tree (legacy compatibility)")
    frame_id: Optional[str] = Field(default=None, description="Target frame ID for iframe operations")
    
    class Config:
        use_enum_values = True


class ActionResponse(BaseModel):
    """
    Standard response from browser adapter after executing an action.
    """
    success: bool = Field(description="Whether the action completed successfully")
    error: Optional[str] = Field(default=None, description="Error message if action failed")
    extracted_content: Optional[str] = Field(default=None, description="Content extracted by the action")
    long_term_memory: Optional[str] = Field(default=None, description="Information to remember for future steps")
    is_done: bool = Field(default=False, description="Whether this action completes the task")
    
    # Action-specific response data
    screenshot_base64: Optional[str] = Field(default=None, description="Screenshot data if requested")
    dom_changed: bool = Field(default=False, description="Whether the DOM changed after action")
    new_url: Optional[str] = Field(default=None, description="URL after navigation")
    new_tab_id: Optional[str] = Field(default=None, description="ID of newly created tab")


# =============================================================================
# Page State - Browser-agnostic representation of page state
# =============================================================================

class DOMElement(BaseModel):
    """
    Simplified DOM element representation for browser-agnostic reasoning.
    
    This replaces screenshot-based element detection with DOM-based reasoning.
    """
    selector: str = Field(description="CSS selector to uniquely identify this element")
    tag_name: str = Field(description="HTML tag name (div, button, input, etc.)")
    text_content: Optional[str] = Field(default=None, description="Text content of the element")
    attributes: dict[str, str] = Field(default_factory=dict, description="Element attributes")
    
    # Computed state
    is_visible: bool = Field(default=True, description="Whether element is visible")
    is_interactive: bool = Field(default=False, description="Whether element can be interacted with")
    is_in_viewport: bool = Field(default=True, description="Whether element is in current viewport")
    
    # Position (for coordinate-based actions if needed)
    bounding_box: Optional[dict[str, float]] = Field(default=None, description="Element position: {x, y, width, height}")
    
    # Hierarchy info
    parent_selector: Optional[str] = Field(default=None, description="Selector for parent element")
    children_count: int = Field(default=0, description="Number of child elements")
    
    # Accessibility info
    role: Optional[str] = Field(default=None, description="ARIA role")
    aria_label: Optional[str] = Field(default=None, description="ARIA label")
    
    # Element index for legacy compatibility with browser-use
    element_index: Optional[int] = Field(default=None, description="Index in flattened DOM tree")


class PageState(BaseModel):
    """
    Complete representation of current page state.
    
    This is what the agent uses for reasoning. It contains all information
    needed to make decisions without relying on screenshots.
    """
    url: str = Field(description="Current page URL")
    title: str = Field(description="Page title")
    
    # DOM structure
    dom_tree: Optional[str] = Field(default=None, description="Serialized DOM tree representation")
    interactive_elements: list[DOMElement] = Field(default_factory=list, description="List of interactive elements")
    
    # Form state
    form_values: dict[str, str] = Field(default_factory=dict, description="Current form field values")
    
    # Scroll position
    scroll_x: int = Field(default=0, description="Horizontal scroll position")
    scroll_y: int = Field(default=0, description="Vertical scroll position")
    scroll_height: int = Field(default=0, description="Total scrollable height")
    viewport_height: int = Field(default=0, description="Viewport height")
    
    # Tab info
    tab_id: str = Field(description="Current tab identifier")
    tab_count: int = Field(default=1, description="Number of open tabs")
    
    # Loading state
    is_loading: bool = Field(default=False, description="Whether page is still loading")
    
    # Screenshot (optional, for vision-capable models)
    screenshot_base64: Optional[str] = Field(default=None, description="Base64 encoded screenshot")
    
    # Recent events (for context)
    recent_events: list[str] = Field(default_factory=list, description="Recent page events")
    
    # Error state
    page_error: Optional[str] = Field(default=None, description="Any page-level error")


# =============================================================================
# Browser Adapter Configuration
# =============================================================================

class BrowserAdapterConfig(BaseModel):
    """Configuration options for browser adapters."""
    
    # Connection settings
    headless: bool = Field(default=False, description="Run browser in headless mode")
    user_data_dir: Optional[str] = Field(default=None, description="Path to browser profile directory")
    
    # Timeout settings (in milliseconds)
    default_timeout_ms: int = Field(default=30000, description="Default action timeout")
    navigation_timeout_ms: int = Field(default=60000, description="Navigation timeout")
    
    # DOM extraction settings
    highlight_elements: bool = Field(default=True, description="Highlight interactive elements")
    max_elements: int = Field(default=1000, description="Maximum elements to extract")
    
    # Screenshot settings
    include_screenshots: bool = Field(default=False, description="Include screenshots in page state")
    screenshot_quality: int = Field(default=80, description="JPEG quality for screenshots")
    
    # Prism-specific settings
    prism_api_available: bool = Field(default=False, description="Whether window.prism API is available")
    
    # Security
    allowed_domains: Optional[list[str]] = Field(default=None, description="Restrict navigation to these domains")
    prohibited_domains: Optional[list[str]] = Field(default=None, description="Block navigation to these domains")


# =============================================================================
# Base Browser Adapter - Abstract Interface
# =============================================================================

T = TypeVar('T')


class BaseBrowserAdapter(ABC):
    """
    Abstract base class for browser adapters.
    
    All browser-specific implementations must inherit from this class and
    implement the abstract methods.
    
    The adapter handles:
    - Browser lifecycle (connect, disconnect)
    - Action execution (click, type, navigate, etc.)
    - Page state extraction (DOM tree, element info)
    - Event observation (DOM mutations, navigation)
    
    IMPORTANT: This adapter does NOT use CDP (Chrome DevTools Protocol).
    Firefox-based browsers use different protocols (BiDi, Marionette).
    The Prism AI Browser uses direct JavaScript injection.
    """
    
    def __init__(self, config: Optional[BrowserAdapterConfig] = None):
        self.config = config or BrowserAdapterConfig()
        self._connected = False
        self._event_handlers: dict[str, list[Callable]] = {}
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
    
    @property
    def is_connected(self) -> bool:
        """Check if browser adapter is connected."""
        return self._connected
    
    # =========================================================================
    # Lifecycle Methods
    # =========================================================================
    
    @abstractmethod
    async def connect(self) -> None:
        """
        Establish connection to the browser.
        
        For Prism AI Browser: This initializes the bridge to window.prism API.
        For Firefox: This connects via WebDriver BiDi or Playwright.
        For Chromium: This connects via CDP (not recommended for this project).
        """
        pass
    
    @abstractmethod
    async def disconnect(self) -> None:
        """
        Disconnect from the browser and cleanup resources.
        """
        pass
    
    async def __aenter__(self) -> 'BaseBrowserAdapter':
        """Async context manager entry."""
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Async context manager exit."""
        await self.disconnect()
    
    # =========================================================================
    # Action Execution
    # =========================================================================
    
    @abstractmethod
    async def execute_action(self, action: ActionRequest) -> ActionResponse:
        """
        Execute a browser action.
        
        This is the main entry point for all browser interactions.
        The adapter translates the ActionRequest into browser-specific calls.
        
        Args:
            action: Standard action request
            
        Returns:
            ActionResponse with result or error
        """
        pass
    
    async def click(self, selector: str, button: str = "left") -> ActionResponse:
        """Convenience method: Click an element by selector."""
        return await self.execute_action(ActionRequest(
            type=ActionType.CLICK,
            selector=selector,
            button=button
        ))
    
    async def type_text(self, selector: str, text: str, clear_first: bool = True) -> ActionResponse:
        """Convenience method: Type text into an element."""
        return await self.execute_action(ActionRequest(
            type=ActionType.TYPE,
            selector=selector,
            value=text,
            clear_first=clear_first
        ))
    
    async def navigate(self, url: str) -> ActionResponse:
        """Convenience method: Navigate to a URL."""
        return await self.execute_action(ActionRequest(
            type=ActionType.NAVIGATE,
            value=url
        ))
    
    async def scroll(self, direction: str, amount: int = 500) -> ActionResponse:
        """Convenience method: Scroll the page."""
        return await self.execute_action(ActionRequest(
            type=ActionType.SCROLL,
            value=f"{direction}:{amount}"
        ))
    
    async def screenshot(self) -> ActionResponse:
        """Convenience method: Take a screenshot."""
        return await self.execute_action(ActionRequest(
            type=ActionType.SCREENSHOT
        ))
    
    async def evaluate_js(self, script: str) -> ActionResponse:
        """Convenience method: Execute JavaScript."""
        return await self.execute_action(ActionRequest(
            type=ActionType.EVALUATE,
            value=script
        ))
    
    # =========================================================================
    # Page State
    # =========================================================================
    
    @abstractmethod
    async def get_page_state(self, include_screenshot: bool = False) -> PageState:
        """
        Get current page state for agent reasoning.
        
        This extracts all information the agent needs to make decisions,
        using DOM-based inspection rather than screenshot analysis.
        
        Args:
            include_screenshot: Whether to include base64 screenshot
            
        Returns:
            PageState with DOM tree, interactive elements, etc.
        """
        pass
    
    @abstractmethod
    async def get_interactive_elements(self) -> list[DOMElement]:
        """
        Get list of interactive elements on the page.
        
        This replaces screenshot-based element detection with DOM inspection.
        Returns elements that can be clicked, typed into, etc.
        """
        pass
    
    @abstractmethod
    async def find_element(self, selector: str) -> Optional[DOMElement]:
        """
        Find a single element by CSS selector.
        
        Args:
            selector: CSS selector string
            
        Returns:
            DOMElement if found, None otherwise
        """
        pass
    
    @abstractmethod
    async def find_elements(self, selector: str) -> list[DOMElement]:
        """
        Find all elements matching a CSS selector.
        
        Args:
            selector: CSS selector string
            
        Returns:
            List of matching DOMElements
        """
        pass
    
    # =========================================================================
    # Tab Management
    # =========================================================================
    
    @abstractmethod
    async def get_tabs(self) -> list[dict[str, str]]:
        """
        Get list of open tabs.
        
        Returns:
            List of dicts with 'id', 'url', 'title' for each tab
        """
        pass
    
    @abstractmethod
    async def switch_tab(self, tab_id: str) -> ActionResponse:
        """
        Switch to a specific tab.
        
        Args:
            tab_id: Tab identifier
        """
        pass
    
    @abstractmethod
    async def new_tab(self, url: Optional[str] = None) -> ActionResponse:
        """
        Open a new tab.
        
        Args:
            url: Optional URL to navigate to in new tab
        """
        pass
    
    @abstractmethod
    async def close_tab(self, tab_id: Optional[str] = None) -> ActionResponse:
        """
        Close a tab.
        
        Args:
            tab_id: Tab to close (current tab if None)
        """
        pass
    
    # =========================================================================
    # Event Handling
    # =========================================================================
    
    def on_event(self, event_name: str, callback: Callable) -> None:
        """
        Register an event handler.
        
        Events include:
        - 'dom_changed': DOM mutation detected
        - 'navigation': Page navigation occurred
        - 'error': Error occurred
        - 'download': File download started
        """
        if event_name not in self._event_handlers:
            self._event_handlers[event_name] = []
        self._event_handlers[event_name].append(callback)
    
    def remove_event_handler(self, event_name: str, callback: Callable) -> None:
        """Remove an event handler."""
        if event_name in self._event_handlers:
            self._event_handlers[event_name] = [
                h for h in self._event_handlers[event_name] if h != callback
            ]
    
    async def _emit_event(self, event_name: str, data: Any = None) -> None:
        """Emit an event to all registered handlers."""
        handlers = self._event_handlers.get(event_name, [])
        for handler in handlers:
            try:
                if asyncio.iscoroutinefunction(handler):
                    await handler(data)
                else:
                    handler(data)
            except Exception as e:
                self.logger.error(f"Error in event handler for {event_name}: {e}")
    
    @abstractmethod
    async def start_dom_observation(self, callback: Callable) -> None:
        """
        Start observing DOM mutations.
        
        This uses MutationObserver to track DOM changes,
        enabling reactive agent behavior.
        
        Args:
            callback: Function to call when DOM changes
        """
        pass
    
    @abstractmethod
    async def stop_dom_observation(self) -> None:
        """Stop observing DOM mutations."""
        pass
    
    # =========================================================================
    # Utility Methods
    # =========================================================================
    
    @abstractmethod
    async def wait_for_selector(
        self, 
        selector: str, 
        timeout_ms: Optional[int] = None,
        state: str = "visible"
    ) -> bool:
        """
        Wait for an element to appear/become visible.
        
        Args:
            selector: CSS selector
            timeout_ms: Max time to wait
            state: 'visible', 'hidden', 'attached', 'detached'
            
        Returns:
            True if condition met, False if timeout
        """
        pass
    
    @abstractmethod
    async def wait_for_navigation(self, timeout_ms: Optional[int] = None) -> bool:
        """
        Wait for page navigation to complete.
        
        Args:
            timeout_ms: Max time to wait
            
        Returns:
            True if navigation completed, False if timeout
        """
        pass
    
    async def wait_for_idle(self, timeout_ms: int = 5000) -> bool:
        """
        Wait for page to become idle (no pending requests/animations).
        
        Default implementation waits a fixed time, adapters can override
        with more sophisticated idle detection.
        """
        await asyncio.sleep(timeout_ms / 1000)
        return True
    
    # =========================================================================
    # Debug Methods
    # =========================================================================
    
    @abstractmethod
    async def highlight_element(self, selector: str, color: str = "red") -> None:
        """
        Highlight an element for debugging.
        
        Args:
            selector: CSS selector
            color: Highlight color
        """
        pass
    
    @abstractmethod
    async def clear_highlights(self) -> None:
        """Remove all element highlights."""
        pass
