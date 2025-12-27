# Firefox/Prism AI Browser Architecture

This document describes the Firefox-compatible architecture for browser-use, designed specifically for the Prism AI Browser.

## Overview

The refactored architecture separates:
- **Agent Brain**: Planning, reasoning, decision-making (browser-agnostic)
- **Browser Adapter**: Action execution, DOM interaction (browser-specific)

This enables browser-use to work with Firefox-based browsers without requiring CDP (Chrome DevTools Protocol).

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────┐
│                        AGENT LAYER                              │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │                      Agent Brain                         │   │
│  │  - Task Planning                                         │   │
│  │  - Action Decision                                       │   │
│  │  - State Reasoning                                       │   │
│  │  - Error Recovery                                        │   │
│  └─────────────────────────────────────────────────────────┘   │
│                              │                                  │
│                              ▼                                  │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │               AgentBrowserSession                        │   │
│  │  - Converts agent actions to adapter format              │   │
│  │  - Builds browser state for reasoning                    │   │
│  │  - Manages element index → selector mapping              │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      ADAPTER LAYER                              │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │              BaseBrowserAdapter (Interface)              │   │
│  │  - connect() / disconnect()                              │   │
│  │  - execute_action(ActionRequest) → ActionResponse        │   │
│  │  - get_page_state() → PageState                          │   │
│  │  - get_interactive_elements() → [DOMElement]             │   │
│  └─────────────────────────────────────────────────────────┘   │
│                              │                                  │
│              ┌───────────────┼───────────────┐                 │
│              ▼               ▼               ▼                 │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐         │
│  │  Firefox     │  │    Prism     │  │    Mock      │         │
│  │  Adapter     │  │   Adapter    │  │   Adapter    │         │
│  │ (Playwright) │  │ (JS Bridge)  │  │  (Testing)   │         │
│  └──────────────┘  └──────────────┘  └──────────────┘         │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│                      BROWSER LAYER                              │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │                    Firefox Browser                       │   │
│  │  ┌───────────────────────────────────────────────────┐  │   │
│  │  │              window.prism API                      │  │   │
│  │  │  - executeAction(action)                           │  │   │
│  │  │  - getPageState()                                  │  │   │
│  │  │  - getInteractiveElements()                        │  │   │
│  │  │  - observeDOM(callback)                            │  │   │
│  │  └───────────────────────────────────────────────────┘  │   │
│  └─────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────┘
```

## Key Components

### 1. Browser Adapter (`browser_adapter/`)

The adapter layer provides a browser-agnostic interface:

```python
from browser_use.browser_adapter import (
    FirefoxAdapter,        # For standard Firefox via Playwright
    PrismBrowserAdapter,   # For Prism AI Browser
    MockBrowserAdapter,    # For testing
    AgentBrowserSession,   # High-level session wrapper
)
```

### 2. Standard Action Format

All actions follow this JSON format:

```json
{
    "type": "click | type | scroll | navigate | extract",
    "selector": "CSS selector",
    "value": "optional value"
}
```

Example actions:
```python
# Click action
{"type": "click", "selector": "#submit-button"}

# Type action  
{"type": "type", "selector": "#search-input", "value": "search query"}

# Scroll action
{"type": "scroll", "value": "down:500"}

# Navigate action
{"type": "navigate", "value": "https://example.com"}
```

### 3. Prism Bridge API

The Prism AI Browser exposes `window.prism`:

```javascript
window.prism = {
    executeAction(action),        // Execute browser actions
    getPageState(),              // Get current page state
    getInteractiveElements(),    // Get interactive elements
    highlight(selector, color),  // Visual debugging
    observeDOM(callback),        // Watch DOM mutations
    navigate(url),               // Navigate to URL
    evaluate(script)             // Execute privileged JS
}
```

## Firefox vs Chromium Differences

| Feature | Chromium (CDP) | Firefox (Prism) |
|---------|---------------|-----------------|
| Protocol | Chrome DevTools Protocol | Direct JS Injection |
| Element Detection | Screenshot + Vision | DOM Inspection |
| Action Execution | CDP Commands | Synthetic Events |
| Page State | CDP Domains | DOM APIs |
| Network Interception | CDP Network | Limited |
| Extensions | Chrome Extension API | WebExtensions |

## DOM-Based Reasoning

Instead of screenshot analysis, the Firefox architecture uses:

1. **Interactive Element Detection**: 
   - `document.querySelectorAll()` for interactive elements
   - Visibility checks via computed styles
   - Bounding box calculation for viewport checks

2. **Element State Inspection**:
   - ARIA roles and labels
   - Form field values
   - Scroll positions

3. **DOM Mutation Observation**:
   - `MutationObserver` for tracking changes
   - Event-driven state updates

## Usage Examples

### Basic Firefox Usage

```python
from browser_use.browser_adapter import (
    FirefoxAdapter, 
    AgentBrowserSession,
    BrowserAdapterConfig
)

config = BrowserAdapterConfig(headless=False)
adapter = FirefoxAdapter(config)
session = AgentBrowserSession(adapter)

async with session:
    await session.navigate("https://example.com")
    state = await session.get_browser_state()
    
    # Find element by text
    index = await session.find_element_by_text("Click Me")
    if index is not None:
        await session.click(index)
```

### Prism AI Browser Usage

```python
from browser_use.browser_adapter import (
    PrismBrowserAdapter,
    AgentBrowserSession
)

adapter = PrismBrowserAdapter()
session = AgentBrowserSession(adapter)

async with session:
    # The adapter communicates with window.prism API
    state = await session.get_browser_state()
    await session.execute_agent_action({
        'click': {'index': 5}
    })
```

### Testing with Mock

```python
from browser_use.browser_adapter import create_mock_session

session = create_mock_session()
session.adapter.add_mock_element("#button", "button", "Submit")

async with session:
    result = await session.click(0)
    assert result.success
    assert session.adapter.get_action_count() == 1
```

## Firefox Limitations

⚠️ **Known Firefox Limitations**:

1. **No CDP**: Firefox does not support Chrome DevTools Protocol
2. **WebDriver BiDi**: Firefox uses BiDi protocol (evolving standard)
3. **Network Interception**: Limited compared to CDP
4. **Extension APIs**: WebExtensions differ from Chrome Extensions
5. **about: pages**: Some internal pages have restrictions

## File Structure

```
browser_use/
├── browser_adapter/
│   ├── __init__.py              # Module exports
│   ├── base_adapter.py          # Abstract interface
│   ├── firefox_adapter.py       # Firefox/Prism implementation
│   ├── mock_adapter.py          # Testing mock
│   ├── agent_session.py         # High-level session
│   ├── prism_bridge.py          # Prism communication
│   └── prism_bridge.js          # JavaScript API
├── browser/                     # Original browser code (Chromium)
├── agent/                       # Agent logic (browser-agnostic)
└── ...
```

## Migration Guide

To migrate from Chromium to Firefox:

1. Replace `BrowserSession` with `AgentBrowserSession`
2. Use `FirefoxAdapter` or `PrismBrowserAdapter`
3. Update action formats if using raw CDP calls
4. Remove screenshot-dependent logic
5. Test with `MockBrowserAdapter` first

## Future Work

- [ ] Full WebDriver BiDi implementation
- [ ] Firefox Extension API integration
- [ ] about:config access for privileged operations
- [ ] WebSocket transport for remote Prism instances
- [ ] Improved network interception via proxy
