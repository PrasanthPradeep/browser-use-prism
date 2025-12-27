"""
Browser-Agnostic Agent Session.

This module provides a session abstraction that works with any browser adapter,
enabling the agent to be browser-independent.

The AgentBrowserSession acts as a bridge between:
- The agent's decision-making logic (browser-agnostic)
- The browser adapter's execution layer (browser-specific)

This separation allows:
1. Testing agent logic without a real browser
2. Switching between browser engines
3. Running in Prism AI Browser (Firefox-based)
4. Running with Playwright (Chromium or Firefox)
"""

import asyncio
import logging
from typing import Any, Optional, TYPE_CHECKING

from pydantic import BaseModel, Field

from browser_use.browser_adapter.base_adapter import (
    BaseBrowserAdapter,
    BrowserAdapterConfig,
    ActionRequest,
    ActionResponse,
    ActionType,
    PageState,
    DOMElement,
)

if TYPE_CHECKING:
    from browser_use.agent.service import Agent

logger = logging.getLogger(__name__)


class BrowserStateForAgent(BaseModel):
    """
    Browser state representation optimized for agent reasoning.
    
    This is the browser-agnostic view of the page that the agent uses
    for decision-making. It contains everything needed for DOM-based
    reasoning without relying on screenshots.
    """
    
    url: str = Field(description="Current page URL")
    title: str = Field(description="Page title")
    
    # Interactive elements with their indices
    elements: list[dict[str, Any]] = Field(
        default_factory=list,
        description="List of interactive elements with index, selector, and description"
    )
    
    # Serialized DOM representation
    dom_summary: Optional[str] = Field(
        default=None,
        description="Text summary of the DOM structure"
    )
    
    # Form state
    form_fields: dict[str, str] = Field(
        default_factory=dict,
        description="Current form field values"
    )
    
    # Navigation state
    can_go_back: bool = Field(default=False)
    can_go_forward: bool = Field(default=False)
    is_loading: bool = Field(default=False)
    
    # Scroll state
    scroll_position: tuple[int, int] = Field(default=(0, 0))
    scroll_height: int = Field(default=0)
    viewport_height: int = Field(default=0)
    
    # Tab state
    current_tab_id: str = Field(default="")
    tab_count: int = Field(default=1)
    tabs: list[dict[str, str]] = Field(default_factory=list)
    
    # Optional screenshot for vision models
    screenshot_base64: Optional[str] = Field(default=None)
    
    # Element selector map (index -> selector)
    _selector_map: dict[int, str] = {}
    
    def get_selector_for_index(self, index: int) -> Optional[str]:
        """Get CSS selector for element index."""
        return self._selector_map.get(index)
    
    def describe_elements(self, max_elements: int = 50) -> str:
        """Generate text description of interactive elements for LLM."""
        lines = []
        for i, el in enumerate(self.elements[:max_elements]):
            desc = f"[{i}] {el.get('tag', 'element')}"
            if el.get('text'):
                desc += f": \"{el['text'][:50]}\""
            if el.get('type'):
                desc += f" (type={el['type']})"
            if el.get('placeholder'):
                desc += f" [placeholder: {el['placeholder']}]"
            if el.get('aria_label'):
                desc += f" [aria: {el['aria_label']}]"
            lines.append(desc)
        
        if len(self.elements) > max_elements:
            lines.append(f"... and {len(self.elements) - max_elements} more elements")
        
        return "\n".join(lines)


class AgentBrowserSession:
    """
    Browser-agnostic session for agent interactions.
    
    This class wraps a browser adapter and provides the interface
    that the Agent uses for browser interactions. It handles:
    
    - Converting between agent actions and adapter actions
    - Building browser state for agent reasoning
    - Managing element index to selector mapping
    - Tracking navigation history
    
    Usage:
        # With Firefox adapter
        adapter = FirefoxAdapter()
        session = AgentBrowserSession(adapter)
        
        async with session:
            state = await session.get_browser_state()
            result = await session.execute_agent_action({'click': {'index': 5}})
        
        # With mock adapter for testing
        mock = MockBrowserAdapter()
        session = AgentBrowserSession(mock)
    """
    
    def __init__(
        self,
        adapter: BaseBrowserAdapter,
        include_screenshots: bool = False,
        max_elements: int = 500,
    ):
        self.adapter = adapter
        self.include_screenshots = include_screenshots
        self.max_elements = max_elements
        
        # Element mapping (index -> selector)
        self._selector_map: dict[int, str] = {}
        self._element_cache: list[DOMElement] = []
        
        # Navigation history
        self._history: list[str] = []
        self._history_index = -1
        
        self.logger = logging.getLogger(f"{__name__}.{self.__class__.__name__}")
    
    @property
    def is_connected(self) -> bool:
        return self.adapter.is_connected
    
    async def connect(self) -> None:
        """Connect to the browser."""
        await self.adapter.connect()
        self.logger.info("Agent browser session connected")
    
    async def disconnect(self) -> None:
        """Disconnect from the browser."""
        await self.adapter.disconnect()
        self.logger.info("Agent browser session disconnected")
    
    async def __aenter__(self) -> 'AgentBrowserSession':
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.disconnect()
    
    # =========================================================================
    # Browser State
    # =========================================================================
    
    async def get_browser_state(self, include_screenshot: Optional[bool] = None) -> BrowserStateForAgent:
        """
        Get current browser state for agent reasoning.
        
        This builds a browser-agnostic representation of the page
        that the agent can use for decision-making.
        """
        # Get page state from adapter
        page_state = await self.adapter.get_page_state(
            include_screenshot=include_screenshot if include_screenshot is not None else self.include_screenshots
        )
        
        # Update element cache and selector map
        await self._refresh_element_cache()
        
        # Build element descriptions
        elements = []
        for i, el in enumerate(self._element_cache[:self.max_elements]):
            elements.append({
                'index': i,
                'selector': el.selector,
                'tag': el.tag_name,
                'text': el.text_content,
                'type': el.attributes.get('type'),
                'placeholder': el.attributes.get('placeholder'),
                'name': el.attributes.get('name'),
                'aria_label': el.aria_label,
                'role': el.role,
                'visible': el.is_visible,
                'in_viewport': el.is_in_viewport,
            })
        
        # Get tabs
        tabs = await self.adapter.get_tabs()
        
        # Build state
        state = BrowserStateForAgent(
            url=page_state.url,
            title=page_state.title,
            elements=elements,
            form_fields=page_state.form_values,
            is_loading=page_state.is_loading,
            scroll_position=(page_state.scroll_x, page_state.scroll_y),
            scroll_height=page_state.scroll_height,
            viewport_height=page_state.viewport_height,
            current_tab_id=page_state.tab_id,
            tab_count=page_state.tab_count,
            tabs=tabs,
            screenshot_base64=page_state.screenshot_base64,
            can_go_back=self._history_index > 0,
            can_go_forward=self._history_index < len(self._history) - 1,
        )
        state._selector_map = self._selector_map.copy()
        
        return state
    
    async def _refresh_element_cache(self) -> None:
        """Refresh the interactive element cache."""
        elements = await self.adapter.get_interactive_elements()
        self._element_cache = elements
        self._selector_map = {
            i: el.selector for i, el in enumerate(elements)
        }
    
    # =========================================================================
    # Action Execution
    # =========================================================================
    
    async def execute_agent_action(self, action: dict[str, Any]) -> ActionResponse:
        """
        Execute an action from the agent.
        
        The agent sends actions in the format:
        {
            "click": {"index": 5}
        }
        or
        {
            "type": {"index": 3, "text": "hello"}
        }
        
        This method converts these to adapter ActionRequests.
        """
        # Parse the action
        action_type, params = self._parse_agent_action(action)
        
        if action_type is None:
            return ActionResponse(success=False, error="Invalid action format")
        
        # Build the adapter request
        request = self._build_action_request(action_type, params)
        
        if request is None:
            return ActionResponse(success=False, error=f"Could not build request for {action_type}")
        
        # Execute via adapter
        response = await self.adapter.execute_action(request)
        
        # Update history on navigation
        if action_type == ActionType.NAVIGATE and response.success and response.new_url:
            self._add_to_history(response.new_url)
        
        return response
    
    def _parse_agent_action(self, action: dict[str, Any]) -> tuple[Optional[ActionType], dict]:
        """Parse agent action format to action type and params."""
        # Common browser-use action names
        action_mapping = {
            'click': ActionType.CLICK,
            'type': ActionType.TYPE,
            'input_text': ActionType.TYPE,
            'scroll': ActionType.SCROLL,
            'navigate': ActionType.NAVIGATE,
            'go_to_url': ActionType.NAVIGATE,
            'screenshot': ActionType.SCREENSHOT,
            'extract': ActionType.EVALUATE,  # Extract uses JS evaluation
            'go_back': ActionType.GO_BACK,
            'go_forward': ActionType.GO_FORWARD,
            'wait': ActionType.WAIT,
            'switch_tab': ActionType.SWITCH_TAB,
            'close_tab': ActionType.CLOSE_TAB,
            'new_tab': ActionType.NEW_TAB,
        }
        
        for action_name, action_type in action_mapping.items():
            if action_name in action:
                params = action[action_name]
                if isinstance(params, dict):
                    return action_type, params
                else:
                    return action_type, {'value': params}
        
        return None, {}
    
    def _build_action_request(self, action_type: ActionType, params: dict) -> Optional[ActionRequest]:
        """Build adapter ActionRequest from parsed action."""
        
        # Handle index-based element reference
        selector = None
        if 'index' in params:
            index = params['index']
            selector = self._selector_map.get(index)
            if not selector:
                self.logger.warning(f"No selector found for index {index}")
                return None
        elif 'selector' in params:
            selector = params['selector']
        
        # Build request based on action type
        if action_type == ActionType.CLICK:
            return ActionRequest(
                type=ActionType.CLICK,
                selector=selector,
                button=params.get('button', 'left')
            )
        
        elif action_type == ActionType.TYPE:
            text = params.get('text', '')
            return ActionRequest(
                type=ActionType.TYPE,
                selector=selector,
                value=text,
                clear_first=params.get('clear', True)
            )
        
        elif action_type == ActionType.SCROLL:
            direction = params.get('direction', 'down')
            amount = params.get('amount', 500)
            return ActionRequest(
                type=ActionType.SCROLL,
                value=f"{direction}:{amount}"
            )
        
        elif action_type == ActionType.NAVIGATE:
            url = params.get('url', '')
            return ActionRequest(
                type=ActionType.NAVIGATE,
                value=url
            )
        
        elif action_type == ActionType.SCREENSHOT:
            return ActionRequest(type=ActionType.SCREENSHOT)
        
        elif action_type == ActionType.EVALUATE:
            # For extract action, build extraction script
            query = params.get('query', '')
            script = f"""
            (() => {{
                // Extract content based on query: {query}
                const text = document.body.innerText;
                return text.substring(0, 5000);
            }})()
            """
            return ActionRequest(
                type=ActionType.EVALUATE,
                value=script
            )
        
        elif action_type == ActionType.GO_BACK:
            return ActionRequest(type=ActionType.GO_BACK)
        
        elif action_type == ActionType.GO_FORWARD:
            return ActionRequest(type=ActionType.GO_FORWARD)
        
        elif action_type == ActionType.WAIT:
            seconds = params.get('seconds', 1)
            return ActionRequest(
                type=ActionType.WAIT,
                value=str(seconds)
            )
        
        elif action_type == ActionType.SWITCH_TAB:
            tab_id = params.get('tab_id', '')
            return ActionRequest(
                type=ActionType.SWITCH_TAB,
                value=tab_id
            )
        
        elif action_type == ActionType.CLOSE_TAB:
            return ActionRequest(type=ActionType.CLOSE_TAB)
        
        elif action_type == ActionType.NEW_TAB:
            url = params.get('url')
            return ActionRequest(
                type=ActionType.NEW_TAB,
                value=url
            )
        
        return None
    
    # =========================================================================
    # Navigation History
    # =========================================================================
    
    def _add_to_history(self, url: str) -> None:
        """Add URL to navigation history."""
        # Truncate forward history
        if self._history_index < len(self._history) - 1:
            self._history = self._history[:self._history_index + 1]
        
        self._history.append(url)
        self._history_index = len(self._history) - 1
    
    async def go_back(self) -> ActionResponse:
        """Navigate back in history."""
        if self._history_index > 0:
            self._history_index -= 1
            url = self._history[self._history_index]
            return await self.adapter.navigate(url)
        return ActionResponse(success=False, error="No back history")
    
    async def go_forward(self) -> ActionResponse:
        """Navigate forward in history."""
        if self._history_index < len(self._history) - 1:
            self._history_index += 1
            url = self._history[self._history_index]
            return await self.adapter.navigate(url)
        return ActionResponse(success=False, error="No forward history")
    
    # =========================================================================
    # Convenience Methods
    # =========================================================================
    
    async def click(self, index: int) -> ActionResponse:
        """Click element by index."""
        return await self.execute_agent_action({'click': {'index': index}})
    
    async def type_text(self, index: int, text: str, clear: bool = True) -> ActionResponse:
        """Type text into element by index."""
        return await self.execute_agent_action({'type': {'index': index, 'text': text, 'clear': clear}})
    
    async def navigate(self, url: str) -> ActionResponse:
        """Navigate to URL."""
        return await self.execute_agent_action({'navigate': {'url': url}})
    
    async def scroll(self, direction: str = 'down', amount: int = 500) -> ActionResponse:
        """Scroll the page."""
        return await self.execute_agent_action({'scroll': {'direction': direction, 'amount': amount}})
    
    async def wait(self, seconds: float = 1) -> ActionResponse:
        """Wait for specified time."""
        return await self.execute_agent_action({'wait': {'seconds': seconds}})
    
    async def screenshot(self) -> ActionResponse:
        """Take a screenshot."""
        return await self.execute_agent_action({'screenshot': {}})
    
    async def find_element_by_text(self, text: str) -> Optional[int]:
        """Find element index by text content."""
        for i, el in enumerate(self._element_cache):
            if el.text_content and text.lower() in el.text_content.lower():
                return i
        return None
    
    async def find_elements_by_role(self, role: str) -> list[int]:
        """Find element indices by ARIA role."""
        return [
            i for i, el in enumerate(self._element_cache)
            if el.role and el.role.lower() == role.lower()
        ]


# =============================================================================
# Factory Functions
# =============================================================================

async def create_firefox_session(
    headless: bool = False,
    **config_kwargs
) -> AgentBrowserSession:
    """Create an AgentBrowserSession with Firefox adapter."""
    from browser_use.browser_adapter.firefox_adapter import FirefoxAdapter
    
    config = BrowserAdapterConfig(headless=headless, **config_kwargs)
    adapter = FirefoxAdapter(config)
    return AgentBrowserSession(adapter)


async def create_prism_session(**config_kwargs) -> AgentBrowserSession:
    """Create an AgentBrowserSession with Prism adapter."""
    from browser_use.browser_adapter.firefox_adapter import PrismBrowserAdapter
    
    config = BrowserAdapterConfig(**config_kwargs)
    adapter = PrismBrowserAdapter(config)
    return AgentBrowserSession(adapter)


def create_mock_session(**config_kwargs) -> AgentBrowserSession:
    """Create an AgentBrowserSession with mock adapter for testing."""
    from browser_use.browser_adapter.mock_adapter import MockBrowserAdapter
    
    config = BrowserAdapterConfig(**config_kwargs)
    adapter = MockBrowserAdapter(config)
    return AgentBrowserSession(adapter)
