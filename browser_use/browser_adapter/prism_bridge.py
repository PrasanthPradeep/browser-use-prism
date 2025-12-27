"""
Prism Bridge API - Communication interface between Python agent and Firefox browser.

This module defines the bridge between the Python agent and the Prism AI Browser.
The Prism browser exposes a privileged JavaScript API (window.prism) that the
agent communicates with.

ARCHITECTURE:
                                                                    
    ┌──────────────────┐         ┌──────────────────┐              
    │   Python Agent   │         │  Prism Browser   │              
    │  (Agent Brain)   │ ──────▶ │ (Browser Hands)  │              
    └──────────────────┘         └──────────────────┘              
            │                            │                          
            │  WebSocket/IPC             │                          
            │                            │                          
            ▼                            ▼                          
    ┌──────────────────┐         ┌──────────────────┐              
    │  PrismBridge.py  │ ◀─────▶ │   window.prism   │              
    │ (Python Client)  │         │   (JS Bridge)    │              
    └──────────────────┘         └──────────────────┘              


COMMUNICATION PROTOCOL:

Messages from Python to JavaScript:
{
    "id": 1,
    "method": "executeAction",
    "params": {
        "type": "click",
        "selector": "#button"
    }
}

Responses from JavaScript to Python:
{
    "id": 1,
    "result": {
        "success": true,
        "domChanged": true
    }
}

Events from JavaScript to Python:
{
    "event": "domChanged",
    "data": {
        "mutations": [...]
    }
}
"""

import asyncio
import json
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional, Dict
from uuid import uuid4

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


# =============================================================================
# Prism Bridge Protocol Messages
# =============================================================================

class PrismMethod(str, Enum):
    """Methods exposed by the window.prism API."""
    
    # Action execution
    EXECUTE_ACTION = "executeAction"
    
    # Page state
    GET_PAGE_STATE = "getPageState"
    GET_INTERACTIVE_ELEMENTS = "getInteractiveElements"
    GET_DOM_TREE = "getDOMTree"
    
    # Element operations
    FIND_ELEMENT = "findElement"
    FIND_ELEMENTS = "findElements"
    HIGHLIGHT = "highlight"
    CLEAR_HIGHLIGHTS = "clearHighlights"
    
    # Navigation
    NAVIGATE = "navigate"
    GO_BACK = "goBack"
    GO_FORWARD = "goForward"
    RELOAD = "reload"
    
    # Tab management
    GET_TABS = "getTabs"
    SWITCH_TAB = "switchTab"
    NEW_TAB = "newTab"
    CLOSE_TAB = "closeTab"
    
    # DOM observation
    OBSERVE_DOM = "observeDOM"
    STOP_OBSERVE_DOM = "stopObserveDOM"
    
    # Utility
    EVALUATE = "evaluate"
    WAIT_FOR_SELECTOR = "waitForSelector"
    WAIT_FOR_NAVIGATION = "waitForNavigation"
    SCREENSHOT = "screenshot"


class PrismEvent(str, Enum):
    """Events emitted by the window.prism API."""
    
    DOM_CHANGED = "domChanged"
    NAVIGATION_STARTED = "navigationStarted"
    NAVIGATION_COMPLETE = "navigationComplete"
    DOWNLOAD_STARTED = "downloadStarted"
    DOWNLOAD_COMPLETE = "downloadComplete"
    ERROR = "error"
    PAGE_LOADED = "pageLoaded"
    TAB_CREATED = "tabCreated"
    TAB_CLOSED = "tabClosed"


class PrismRequest(BaseModel):
    """Request message sent to Prism browser."""
    id: int = Field(description="Unique request ID for matching responses")
    method: PrismMethod = Field(description="API method to call")
    params: Dict[str, Any] = Field(default_factory=dict, description="Method parameters")


class PrismResponse(BaseModel):
    """Response message from Prism browser."""
    id: int = Field(description="Request ID this response is for")
    result: Optional[Dict[str, Any]] = Field(default=None, description="Success result")
    error: Optional[str] = Field(default=None, description="Error message if failed")


class PrismEventMessage(BaseModel):
    """Event message from Prism browser."""
    event: PrismEvent = Field(description="Event type")
    data: Dict[str, Any] = Field(default_factory=dict, description="Event data")


# =============================================================================
# Prism Bridge Client
# =============================================================================

class PrismBridgeTransport(ABC):
    """
    Abstract transport layer for Prism communication.
    
    Implementations can use:
    - WebSocket for remote connection
    - Named pipes/Unix sockets for local IPC
    - Direct function calls for embedded execution
    """
    
    @abstractmethod
    async def connect(self) -> None:
        """Establish connection."""
        pass
    
    @abstractmethod
    async def disconnect(self) -> None:
        """Close connection."""
        pass
    
    @abstractmethod
    async def send(self, message: PrismRequest) -> PrismResponse:
        """Send request and wait for response."""
        pass
    
    @abstractmethod
    def on_event(self, callback: Callable[[PrismEventMessage], None]) -> None:
        """Register event handler."""
        pass


class WebSocketTransport(PrismBridgeTransport):
    """
    WebSocket transport for Prism communication.
    
    Used when connecting to a Prism browser running as a separate process.
    """
    
    def __init__(self, url: str = "ws://localhost:9333/prism"):
        self.url = url
        self._ws = None
        self._pending: Dict[int, asyncio.Future] = {}
        self._event_callback: Optional[Callable[[PrismEventMessage], None]] = None
        self._receive_task: Optional[asyncio.Task] = None
    
    async def connect(self) -> None:
        """Connect to Prism via WebSocket."""
        try:
            import websockets
            self._ws = await websockets.connect(self.url)
            self._receive_task = asyncio.create_task(self._receive_loop())
            logger.info(f"Connected to Prism at {self.url}")
        except ImportError:
            raise ImportError("websockets package required for WebSocket transport")
        except Exception as e:
            logger.error(f"Failed to connect to Prism: {e}")
            raise
    
    async def disconnect(self) -> None:
        """Disconnect from Prism."""
        if self._receive_task:
            self._receive_task.cancel()
            try:
                await self._receive_task
            except asyncio.CancelledError:
                pass
        if self._ws:
            await self._ws.close()
    
    async def send(self, message: PrismRequest) -> PrismResponse:
        """Send request and wait for response."""
        if not self._ws:
            raise RuntimeError("Not connected to Prism")
        
        # Create future for response
        future: asyncio.Future = asyncio.get_event_loop().create_future()
        self._pending[message.id] = future
        
        # Send message
        await self._ws.send(message.model_dump_json())
        
        # Wait for response with timeout
        try:
            response_data = await asyncio.wait_for(future, timeout=30.0)
            return PrismResponse(**response_data)
        except asyncio.TimeoutError:
            del self._pending[message.id]
            raise TimeoutError(f"Prism request {message.id} timed out")
    
    async def _receive_loop(self) -> None:
        """Process incoming messages."""
        try:
            async for raw_message in self._ws:
                try:
                    data = json.loads(raw_message)
                    
                    if 'id' in data:
                        # Response to a request
                        request_id = data['id']
                        if request_id in self._pending:
                            self._pending[request_id].set_result(data)
                            del self._pending[request_id]
                    elif 'event' in data:
                        # Event notification
                        if self._event_callback:
                            event = PrismEventMessage(**data)
                            self._event_callback(event)
                except json.JSONDecodeError:
                    logger.error(f"Invalid JSON from Prism: {raw_message}")
                except Exception as e:
                    logger.error(f"Error processing Prism message: {e}")
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Prism receive loop error: {e}")
    
    def on_event(self, callback: Callable[[PrismEventMessage], None]) -> None:
        """Register event handler."""
        self._event_callback = callback


class EmbeddedTransport(PrismBridgeTransport):
    """
    Embedded transport for Prism communication.
    
    Used when the Python agent is embedded directly in the Prism browser.
    Calls the window.prism API directly via a Python-JS bridge.
    """
    
    def __init__(self, js_bridge: Any = None):
        """
        Initialize embedded transport.
        
        Args:
            js_bridge: The Python-JavaScript bridge object (e.g., from PyXPCOM)
        """
        self._js_bridge = js_bridge
        self._event_callback: Optional[Callable[[PrismEventMessage], None]] = None
    
    async def connect(self) -> None:
        """Initialize the embedded bridge."""
        # In embedded mode, we're already connected
        if not self._js_bridge:
            logger.warning("No JS bridge provided - using mock mode")
    
    async def disconnect(self) -> None:
        """Cleanup embedded bridge."""
        pass
    
    async def send(self, message: PrismRequest) -> PrismResponse:
        """Send request via embedded bridge."""
        if not self._js_bridge:
            # Mock response for development
            return PrismResponse(id=message.id, result={'success': True})
        
        # TODO: Implement actual call to window.prism via js_bridge
        # This would depend on the specific Python-JS bridge being used
        # (e.g., PyXPCOM, ctypes, or custom bridge)
        
        try:
            result = await asyncio.to_thread(
                self._js_bridge.call,
                'window.prism.' + message.method,
                message.params
            )
            return PrismResponse(id=message.id, result=result)
        except Exception as e:
            return PrismResponse(id=message.id, error=str(e))
    
    def on_event(self, callback: Callable[[PrismEventMessage], None]) -> None:
        """Register event handler."""
        self._event_callback = callback
        
        # TODO: Register callback with JS bridge for events
        if self._js_bridge:
            pass  # self._js_bridge.register_callback('prism_event', self._handle_event)


class PrismBridge:
    """
    High-level Prism bridge client.
    
    Provides a clean Python API for interacting with the Prism browser.
    Handles connection management, request/response matching, and events.
    
    Usage:
        # Remote connection
        bridge = PrismBridge(transport=WebSocketTransport("ws://localhost:9333"))
        
        # Embedded connection
        bridge = PrismBridge(transport=EmbeddedTransport(js_bridge))
        
        async with bridge:
            state = await bridge.get_page_state()
            await bridge.execute_action({"type": "click", "selector": "#button"})
    """
    
    def __init__(self, transport: Optional[PrismBridgeTransport] = None):
        self.transport = transport or WebSocketTransport()
        self._request_id = 0
        self._connected = False
        self._event_handlers: Dict[PrismEvent, list[Callable]] = {}
    
    @property
    def is_connected(self) -> bool:
        return self._connected
    
    async def connect(self) -> None:
        """Connect to Prism browser."""
        await self.transport.connect()
        self.transport.on_event(self._handle_event)
        self._connected = True
    
    async def disconnect(self) -> None:
        """Disconnect from Prism browser."""
        await self.transport.disconnect()
        self._connected = False
    
    async def __aenter__(self) -> 'PrismBridge':
        await self.connect()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        await self.disconnect()
    
    def _next_id(self) -> int:
        """Generate next request ID."""
        self._request_id += 1
        return self._request_id
    
    async def _call(self, method: PrismMethod, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Make a Prism API call."""
        request = PrismRequest(id=self._next_id(), method=method, params=params or {})
        response = await self.transport.send(request)
        
        if response.error:
            raise RuntimeError(f"Prism API error: {response.error}")
        
        return response.result or {}
    
    def _handle_event(self, event: PrismEventMessage) -> None:
        """Handle incoming event."""
        handlers = self._event_handlers.get(event.event, [])
        for handler in handlers:
            try:
                handler(event.data)
            except Exception as e:
                logger.error(f"Error in event handler: {e}")
    
    def on(self, event: PrismEvent, callback: Callable) -> None:
        """Register event handler."""
        if event not in self._event_handlers:
            self._event_handlers[event] = []
        self._event_handlers[event].append(callback)
    
    def off(self, event: PrismEvent, callback: Callable) -> None:
        """Remove event handler."""
        if event in self._event_handlers:
            self._event_handlers[event] = [h for h in self._event_handlers[event] if h != callback]
    
    # =========================================================================
    # High-Level API Methods
    # =========================================================================
    
    async def execute_action(self, action: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a browser action."""
        return await self._call(PrismMethod.EXECUTE_ACTION, action)
    
    async def get_page_state(self, include_screenshot: bool = False) -> Dict[str, Any]:
        """Get current page state."""
        return await self._call(PrismMethod.GET_PAGE_STATE, {'includeScreenshot': include_screenshot})
    
    async def get_interactive_elements(self) -> list[Dict[str, Any]]:
        """Get interactive elements."""
        result = await self._call(PrismMethod.GET_INTERACTIVE_ELEMENTS)
        return result.get('elements', [])
    
    async def find_element(self, selector: str) -> Optional[Dict[str, Any]]:
        """Find element by selector."""
        result = await self._call(PrismMethod.FIND_ELEMENT, {'selector': selector})
        return result.get('element') if result.get('found') else None
    
    async def navigate(self, url: str) -> Dict[str, Any]:
        """Navigate to URL."""
        return await self._call(PrismMethod.NAVIGATE, {'url': url})
    
    async def evaluate(self, script: str) -> Any:
        """Evaluate JavaScript."""
        result = await self._call(PrismMethod.EVALUATE, {'script': script})
        return result.get('value')
    
    async def screenshot(self) -> str:
        """Take screenshot."""
        result = await self._call(PrismMethod.SCREENSHOT)
        return result.get('data', '')
    
    async def highlight(self, selector: str, color: str = "red") -> None:
        """Highlight element."""
        await self._call(PrismMethod.HIGHLIGHT, {'selector': selector, 'color': color})
    
    async def get_tabs(self) -> list[Dict[str, str]]:
        """Get open tabs."""
        result = await self._call(PrismMethod.GET_TABS)
        return result.get('tabs', [])
    
    async def switch_tab(self, tab_id: str) -> None:
        """Switch to tab."""
        await self._call(PrismMethod.SWITCH_TAB, {'tabId': tab_id})
    
    async def new_tab(self, url: Optional[str] = None) -> str:
        """Open new tab."""
        result = await self._call(PrismMethod.NEW_TAB, {'url': url})
        return result.get('tabId', '')
    
    async def close_tab(self, tab_id: Optional[str] = None) -> None:
        """Close tab."""
        await self._call(PrismMethod.CLOSE_TAB, {'tabId': tab_id})
    
    async def start_dom_observation(self) -> None:
        """Start observing DOM mutations."""
        await self._call(PrismMethod.OBSERVE_DOM, {'enabled': True})
    
    async def stop_dom_observation(self) -> None:
        """Stop observing DOM mutations."""
        await self._call(PrismMethod.STOP_OBSERVE_DOM)
    
    async def wait_for_selector(self, selector: str, timeout_ms: int = 30000) -> bool:
        """Wait for element."""
        result = await self._call(PrismMethod.WAIT_FOR_SELECTOR, {
            'selector': selector,
            'timeout': timeout_ms
        })
        return result.get('found', False)
    
    async def wait_for_navigation(self, timeout_ms: int = 30000) -> bool:
        """Wait for navigation."""
        result = await self._call(PrismMethod.WAIT_FOR_NAVIGATION, {'timeout': timeout_ms})
        return result.get('success', False)
