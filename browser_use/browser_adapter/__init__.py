"""
Browser Adapter Abstraction Layer.

This module provides a browser-agnostic interface for browser automation,
enabling browser-use to work with different browser engines (Chromium, Firefox, etc.)

The architecture separates:
- Agent Brain: Planning, reasoning, decision-making (browser-agnostic)
- Browser Hands: Action execution, DOM interaction (browser-specific via adapters)

For Prism AI Browser (Firefox-based):
- Uses DOM-based reasoning instead of screenshot/vision grounding
- Executes actions via privileged JavaScript injection
- Communicates through the window.prism bridge API
"""

from .base_adapter import (
    BaseBrowserAdapter,
    BrowserAdapterConfig,
    PageState,
    DOMElement,
    ActionRequest,
    ActionResponse,
    ActionType,
)
from .firefox_adapter import FirefoxAdapter, PrismBrowserAdapter
from .mock_adapter import MockBrowserAdapter
from .agent_session import (
    AgentBrowserSession,
    BrowserStateForAgent,
    create_firefox_session,
    create_prism_session,
    create_mock_session,
)
from .prism_bridge import (
    PrismBridge,
    PrismMethod,
    PrismEvent,
    PrismRequest,
    PrismResponse,
    WebSocketTransport,
    EmbeddedTransport,
)

__all__ = [
    # Base classes
    'BaseBrowserAdapter',
    'BrowserAdapterConfig',
    'PageState',
    'DOMElement',
    'ActionRequest',
    'ActionResponse',
    'ActionType',
    # Implementations
    'FirefoxAdapter',
    'PrismBrowserAdapter',
    'MockBrowserAdapter',
    # Agent session
    'AgentBrowserSession',
    'BrowserStateForAgent',
    'create_firefox_session',
    'create_prism_session',
    'create_mock_session',
    # Prism bridge
    'PrismBridge',
    'PrismMethod',
    'PrismEvent',
    'PrismRequest',
    'PrismResponse',
    'WebSocketTransport',
    'EmbeddedTransport',
]
