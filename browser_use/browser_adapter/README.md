# Browser Adapter Module

This module provides a **browser-agnostic interface** for browser automation, enabling browser-use to work with different browser engines.

## Key Design Principles

1. **No CDP Dependency**: Firefox does not support Chrome DevTools Protocol
2. **DOM-Based Reasoning**: Uses DOM inspection instead of screenshot analysis
3. **Adapter Pattern**: Clean separation between agent logic and browser control
4. **Prism AI Browser Support**: Native support for Firefox-based Prism browser

## Quick Start

```python
from browser_use.browser_adapter import (
    FirefoxAdapter,
    AgentBrowserSession,
    create_firefox_session,
    create_mock_session,
)

# Option 1: Using factory function
session = await create_firefox_session(headless=False)

# Option 2: Manual setup
adapter = FirefoxAdapter()
session = AgentBrowserSession(adapter)

async with session:
    await session.navigate("https://example.com")
    state = await session.get_browser_state()
    await session.click(index=0)
```

## Available Adapters

| Adapter | Use Case | Browser |
|---------|----------|---------|
| `FirefoxAdapter` | Standard Firefox automation | Firefox via Playwright |
| `PrismBrowserAdapter` | Prism AI Browser | Firefox (privileged) |
| `MockBrowserAdapter` | Testing | None (simulated) |

## Action Format

All actions use a standard JSON format:

```json
{
    "type": "click | type | scroll | navigate | extract",
    "selector": "CSS selector",
    "value": "optional"
}
```

## Module Structure

```
browser_adapter/
├── __init__.py         # Public exports
├── base_adapter.py     # Abstract interface
├── firefox_adapter.py  # Firefox implementation
├── mock_adapter.py     # Testing mock
├── agent_session.py    # High-level session
├── prism_bridge.py     # Prism communication
└── prism_bridge.js     # JavaScript bridge API
```

## See Also

- [Firefox Architecture Documentation](../../docs/firefox_architecture.md)
- [Example Usage](../../examples/firefox_prism_example.py)
