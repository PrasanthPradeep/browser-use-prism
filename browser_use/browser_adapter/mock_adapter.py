"""
Mock Browser Adapter - For testing without a real browser.

This adapter simulates browser behavior for:
- Unit testing agent logic
- Integration testing without browser dependency
- Development and debugging

It maintains internal state to simulate page navigation,
element interactions, and DOM changes.
"""

import asyncio
import json
import logging
from typing import Any, Callable, Optional
from uuid import uuid4

from .base_adapter import (
    BaseBrowserAdapter,
    BrowserAdapterConfig,
    PageState,
    DOMElement,
    ActionRequest,
    ActionResponse,
    ActionType,
)

logger = logging.getLogger(__name__)


class MockBrowserAdapter(BaseBrowserAdapter):
    """
    Mock browser adapter for testing.
    
    This adapter doesn't connect to any real browser. Instead, it:
    - Maintains simulated page state
    - Records all actions for verification
    - Returns configurable responses
    
    Usage:
        adapter = MockBrowserAdapter()
        adapter.set_page_content(html_content)
        adapter.add_mock_element('#button', {'tagName': 'button', 'textContent': 'Click Me'})
        
        async with adapter:
            response = await adapter.click('#button')
            assert response.success
            
        # Verify actions
        assert adapter.action_history[-1].type == 'click'
    """
    
    def __init__(self, config: Optional[BrowserAdapterConfig] = None):
        super().__init__(config)
        
        # Simulated state
        self._current_url = "about:blank"
        self._page_title = "Mock Page"
        self._scroll_x = 0
        self._scroll_y = 0
        self._scroll_height = 2000
        self._viewport_height = 800
        
        # Mock elements
        self._elements: dict[str, DOMElement] = {}
        self._form_values: dict[str, str] = {}
        
        # Tabs simulation
        self._tabs: list[dict[str, str]] = []
        self._active_tab_id = "tab_0"
        self._tabs.append({
            'id': self._active_tab_id,
            'url': self._current_url,
            'title': self._page_title
        })
        
        # Action recording
        self.action_history: list[ActionRequest] = []
        self.response_overrides: dict[ActionType, ActionResponse] = {}
        
        # Callbacks
        self._dom_observer_callback: Optional[Callable] = None
        self._on_action_callback: Optional[Callable[[ActionRequest], None]] = None
    
    async def connect(self) -> None:
        """Simulate connection."""
        self._connected = True
        self.logger.info("🎭 Mock browser adapter connected")
    
    async def disconnect(self) -> None:
        """Simulate disconnection."""
        self._connected = False
        self.logger.info("🎭 Mock browser adapter disconnected")
    
    # =========================================================================
    # Mock Configuration Methods
    # =========================================================================
    
    def set_page_url(self, url: str) -> None:
        """Set the current page URL."""
        self._current_url = url
        self._tabs[0]['url'] = url
    
    def set_page_title(self, title: str) -> None:
        """Set the current page title."""
        self._page_title = title
        self._tabs[0]['title'] = title
    
    def add_mock_element(
        self,
        selector: str,
        tag_name: str = "div",
        text_content: Optional[str] = None,
        attributes: Optional[dict[str, str]] = None,
        is_visible: bool = True,
        is_interactive: bool = True,
        bounding_box: Optional[dict[str, float]] = None
    ) -> DOMElement:
        """
        Add a mock element to the page.
        
        Args:
            selector: CSS selector for the element
            tag_name: HTML tag name
            text_content: Text content
            attributes: Element attributes
            is_visible: Whether element is visible
            is_interactive: Whether element is interactive
            bounding_box: Element position and size
            
        Returns:
            The created DOMElement
        """
        element = DOMElement(
            selector=selector,
            tag_name=tag_name,
            text_content=text_content,
            attributes=attributes or {},
            is_visible=is_visible,
            is_interactive=is_interactive,
            is_in_viewport=True,
            bounding_box=bounding_box or {"x": 100, "y": 100, "width": 100, "height": 30},
            element_index=len(self._elements)
        )
        self._elements[selector] = element
        return element
    
    def remove_mock_element(self, selector: str) -> None:
        """Remove a mock element."""
        self._elements.pop(selector, None)
    
    def clear_mock_elements(self) -> None:
        """Remove all mock elements."""
        self._elements.clear()
    
    def set_response_override(self, action_type: ActionType, response: ActionResponse) -> None:
        """
        Override response for a specific action type.
        
        Useful for testing error handling and specific scenarios.
        """
        self.response_overrides[action_type] = response
    
    def clear_response_overrides(self) -> None:
        """Clear all response overrides."""
        self.response_overrides.clear()
    
    def set_on_action_callback(self, callback: Callable[[ActionRequest], None]) -> None:
        """Set callback to be called on each action."""
        self._on_action_callback = callback
    
    def get_action_count(self, action_type: Optional[ActionType] = None) -> int:
        """Get count of actions, optionally filtered by type."""
        if action_type is None:
            return len(self.action_history)
        return sum(1 for a in self.action_history if a.type == action_type)
    
    def get_last_action(self) -> Optional[ActionRequest]:
        """Get the most recent action."""
        return self.action_history[-1] if self.action_history else None
    
    def reset_history(self) -> None:
        """Clear action history."""
        self.action_history.clear()
    
    # =========================================================================
    # Action Execution
    # =========================================================================
    
    async def execute_action(self, action: ActionRequest) -> ActionResponse:
        """Execute action and record it."""
        # Record the action
        self.action_history.append(action)
        
        # Call callback if set
        if self._on_action_callback:
            self._on_action_callback(action)
        
        # Check for override
        if action.type in self.response_overrides:
            return self.response_overrides[action.type]
        
        # Simulate action execution
        try:
            if action.type == ActionType.CLICK:
                return await self._mock_click(action)
            elif action.type == ActionType.TYPE:
                return await self._mock_type(action)
            elif action.type == ActionType.SCROLL:
                return await self._mock_scroll(action)
            elif action.type == ActionType.NAVIGATE:
                return await self._mock_navigate(action)
            elif action.type == ActionType.SCREENSHOT:
                return await self._mock_screenshot(action)
            elif action.type == ActionType.EVALUATE:
                return ActionResponse(success=True, extracted_content="mock_result")
            elif action.type == ActionType.WAIT:
                wait_time = float(action.value) if action.value else 0.1
                await asyncio.sleep(min(wait_time, 0.1))  # Cap wait time for tests
                return ActionResponse(success=True)
            elif action.type == ActionType.GO_BACK:
                return ActionResponse(success=True, new_url=self._current_url)
            elif action.type == ActionType.GO_FORWARD:
                return ActionResponse(success=True, new_url=self._current_url)
            elif action.type == ActionType.RELOAD:
                return ActionResponse(success=True)
            else:
                return ActionResponse(success=True)
        except Exception as e:
            return ActionResponse(success=False, error=str(e))
    
    async def _mock_click(self, action: ActionRequest) -> ActionResponse:
        """Simulate click."""
        if action.selector:
            element = self._elements.get(action.selector)
            if not element:
                return ActionResponse(success=False, error=f"Element not found: {action.selector}")
            if not element.is_visible:
                return ActionResponse(success=False, error=f"Element not visible: {action.selector}")
        
        # Simulate DOM change after click
        if self._dom_observer_callback:
            await self._emit_event('dom_changed', {'type': 'click', 'selector': action.selector})
        
        return ActionResponse(success=True, dom_changed=True)
    
    async def _mock_type(self, action: ActionRequest) -> ActionResponse:
        """Simulate typing."""
        if not action.selector:
            return ActionResponse(success=False, error="Type requires selector")
        
        element = self._elements.get(action.selector)
        if not element:
            return ActionResponse(success=False, error=f"Element not found: {action.selector}")
        
        # Store form value
        self._form_values[action.selector] = action.value or ""
        
        return ActionResponse(success=True, dom_changed=True)
    
    async def _mock_scroll(self, action: ActionRequest) -> ActionResponse:
        """Simulate scrolling."""
        if action.value:
            parts = action.value.split(':')
            direction = parts[0]
            amount = int(parts[1]) if len(parts) > 1 else 500
        else:
            direction = 'down'
            amount = 500
        
        if direction == 'down':
            self._scroll_y = min(self._scroll_y + amount, self._scroll_height - self._viewport_height)
        elif direction == 'up':
            self._scroll_y = max(self._scroll_y - amount, 0)
        
        return ActionResponse(success=True)
    
    async def _mock_navigate(self, action: ActionRequest) -> ActionResponse:
        """Simulate navigation."""
        if not action.value:
            return ActionResponse(success=False, error="Navigate requires URL")
        
        self._current_url = action.value
        self._tabs[0]['url'] = action.value
        
        # Reset scroll position on navigation
        self._scroll_x = 0
        self._scroll_y = 0
        
        return ActionResponse(
            success=True,
            new_url=action.value,
            extracted_content=f"Navigated to {action.value}"
        )
    
    async def _mock_screenshot(self, action: ActionRequest) -> ActionResponse:
        """Simulate screenshot - returns a tiny valid PNG."""
        # Minimal valid 1x1 transparent PNG
        tiny_png_b64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        return ActionResponse(success=True, screenshot_base64=tiny_png_b64)
    
    # =========================================================================
    # Page State
    # =========================================================================
    
    async def get_page_state(self, include_screenshot: bool = False) -> PageState:
        """Get simulated page state."""
        elements = list(self._elements.values())
        
        page_state = PageState(
            url=self._current_url,
            title=self._page_title,
            interactive_elements=elements,
            form_values=self._form_values.copy(),
            scroll_x=self._scroll_x,
            scroll_y=self._scroll_y,
            scroll_height=self._scroll_height,
            viewport_height=self._viewport_height,
            tab_id=self._active_tab_id,
            tab_count=len(self._tabs),
            is_loading=False
        )
        
        if include_screenshot:
            response = await self._mock_screenshot(ActionRequest(type=ActionType.SCREENSHOT))
            page_state.screenshot_base64 = response.screenshot_base64
        
        return page_state
    
    async def get_interactive_elements(self) -> list[DOMElement]:
        """Get mock interactive elements."""
        return [el for el in self._elements.values() if el.is_interactive]
    
    async def find_element(self, selector: str) -> Optional[DOMElement]:
        """Find element by selector."""
        return self._elements.get(selector)
    
    async def find_elements(self, selector: str) -> list[DOMElement]:
        """Find all elements matching selector (simplified)."""
        # In mock, we just look for exact match or prefix match
        matching = []
        for sel, el in self._elements.items():
            if sel == selector or sel.startswith(selector):
                matching.append(el)
        return matching
    
    # =========================================================================
    # Tab Management
    # =========================================================================
    
    async def get_tabs(self) -> list[dict[str, str]]:
        """Get simulated tabs."""
        return self._tabs.copy()
    
    async def switch_tab(self, tab_id: str) -> ActionResponse:
        """Switch to tab."""
        for tab in self._tabs:
            if tab['id'] == tab_id:
                self._active_tab_id = tab_id
                self._current_url = tab['url']
                self._page_title = tab['title']
                return ActionResponse(success=True)
        return ActionResponse(success=False, error=f"Tab not found: {tab_id}")
    
    async def new_tab(self, url: Optional[str] = None) -> ActionResponse:
        """Create new tab."""
        new_tab_id = f"tab_{len(self._tabs)}"
        new_tab = {
            'id': new_tab_id,
            'url': url or 'about:blank',
            'title': 'New Tab'
        }
        self._tabs.append(new_tab)
        self._active_tab_id = new_tab_id
        
        if url:
            self._current_url = url
        
        return ActionResponse(success=True, new_tab_id=new_tab_id)
    
    async def close_tab(self, tab_id: Optional[str] = None) -> ActionResponse:
        """Close tab."""
        target_id = tab_id or self._active_tab_id
        
        # Find and remove tab
        self._tabs = [t for t in self._tabs if t['id'] != target_id]
        
        # Switch to another tab if we closed the active one
        if target_id == self._active_tab_id and self._tabs:
            self._active_tab_id = self._tabs[0]['id']
            self._current_url = self._tabs[0]['url']
        
        return ActionResponse(success=True)
    
    # =========================================================================
    # Event Handling
    # =========================================================================
    
    async def start_dom_observation(self, callback: Callable) -> None:
        """Start mock DOM observation."""
        self._dom_observer_callback = callback
    
    async def stop_dom_observation(self) -> None:
        """Stop mock DOM observation."""
        self._dom_observer_callback = None
    
    async def wait_for_selector(
        self, 
        selector: str, 
        timeout_ms: Optional[int] = None,
        state: str = "visible"
    ) -> bool:
        """Simulate wait for selector."""
        element = self._elements.get(selector)
        if state == "visible":
            return element is not None and element.is_visible
        elif state == "hidden":
            return element is None or not element.is_visible
        elif state == "attached":
            return element is not None
        elif state == "detached":
            return element is None
        return True
    
    async def wait_for_navigation(self, timeout_ms: Optional[int] = None) -> bool:
        """Simulate wait for navigation."""
        return True
    
    async def highlight_element(self, selector: str, color: str = "red") -> None:
        """Record highlight (no-op in mock)."""
        pass
    
    async def clear_highlights(self) -> None:
        """Clear highlights (no-op in mock)."""
        pass
