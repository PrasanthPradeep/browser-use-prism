"""
Example: Using browser-use with Firefox/Prism AI Browser.

This example demonstrates the Firefox-compatible architecture that:
1. Does NOT use CDP (Chrome DevTools Protocol)
2. Uses DOM-based reasoning instead of screenshot grounding
3. Works with the Prism AI Browser's window.prism API

The architecture separates:
- Agent Brain: Decides WHAT to do (browser-agnostic)
- Browser Adapter: Handles HOW to do it (Firefox-native)
"""

import asyncio
from dotenv import load_dotenv

load_dotenv()

# Import the new Firefox-compatible components
from browser_use.browser_adapter import (
    FirefoxAdapter,
    PrismBrowserAdapter,
    MockBrowserAdapter,
    AgentBrowserSession,
    BrowserAdapterConfig,
    create_firefox_session,
    create_mock_session,
)


async def example_with_firefox_adapter():
    """
    Example using the Firefox adapter with Playwright.
    
    This uses Playwright's Firefox implementation (WebDriver BiDi)
    instead of Chromium CDP.
    """
    print("\n=== Firefox Adapter Example ===\n")
    
    # Create Firefox adapter with configuration
    config = BrowserAdapterConfig(
        headless=False,
        highlight_elements=True,
        default_timeout_ms=30000,
    )
    adapter = FirefoxAdapter(config)
    
    # Create agent session
    session = AgentBrowserSession(adapter, include_screenshots=False)
    
    async with session:
        # Navigate to a page
        print("Navigating to example.com...")
        result = await session.navigate("https://example.com")
        print(f"Navigation result: {result.success}")
        
        # Get browser state (DOM-based, no screenshots needed)
        state = await session.get_browser_state()
        print(f"\nPage URL: {state.url}")
        print(f"Page Title: {state.title}")
        print(f"Interactive elements: {len(state.elements)}")
        
        # Show element descriptions (what the agent sees)
        print("\n--- Interactive Elements ---")
        print(state.describe_elements(max_elements=10))
        
        # Find and click an element by text
        link_index = await session.find_element_by_text("More information")
        if link_index is not None:
            print(f"\nFound 'More information' link at index {link_index}")
            result = await session.click(link_index)
            print(f"Click result: {result.success}")


async def example_with_mock_adapter():
    """
    Example using the mock adapter for testing.
    
    This allows testing agent logic without a real browser.
    """
    print("\n=== Mock Adapter Example (for Testing) ===\n")
    
    # Create mock session
    session = create_mock_session()
    
    # Add some mock elements
    session.adapter.add_mock_element(
        selector="#search-input",
        tag_name="input",
        text_content="",
        attributes={"type": "text", "placeholder": "Search..."}
    )
    session.adapter.add_mock_element(
        selector="#search-button",
        tag_name="button",
        text_content="Search"
    )
    session.adapter.add_mock_element(
        selector="a.nav-link",
        tag_name="a",
        text_content="Home",
        attributes={"href": "/"}
    )
    
    # Set page state
    session.adapter.set_page_url("https://example.com")
    session.adapter.set_page_title("Example Website")
    
    async with session:
        # Get browser state
        state = await session.get_browser_state()
        print(f"Page URL: {state.url}")
        print(f"Elements: {len(state.elements)}")
        
        # Show elements
        print("\n--- Mock Elements ---")
        print(state.describe_elements())
        
        # Execute actions
        print("\n--- Executing Actions ---")
        
        # Type in search box
        result = await session.type_text(index=0, text="browser automation")
        print(f"Type result: {result.success}")
        
        # Click search button
        result = await session.click(index=1)
        print(f"Click result: {result.success}")
        
        # Check action history
        print(f"\nTotal actions executed: {session.adapter.get_action_count()}")
        print(f"Click actions: {session.adapter.get_action_count(action_type='click')}")


async def example_agent_action_format():
    """
    Example showing the standard action format.
    
    All actions follow this JSON format:
    {
        "type": "click | type | scroll | navigate | extract",
        "selector": "CSS selector",
        "value": "optional"
    }
    """
    print("\n=== Standard Action Format ===\n")
    
    session = create_mock_session()
    session.adapter.add_mock_element("#button", "button", "Click Me")
    session.adapter.add_mock_element("#input", "input", "")
    
    async with session:
        # Actions can be sent in the agent format
        actions = [
            {'navigate': {'url': 'https://example.com'}},
            {'click': {'index': 0}},
            {'type': {'index': 1, 'text': 'Hello World'}},
            {'scroll': {'direction': 'down', 'amount': 500}},
            {'wait': {'seconds': 1}},
        ]
        
        for action in actions:
            print(f"Executing: {action}")
            result = await session.execute_agent_action(action)
            print(f"  Result: success={result.success}")


async def example_prism_adapter_concept():
    """
    Conceptual example for Prism AI Browser integration.
    
    NOTE: This requires the Prism AI Browser to be running
    with the window.prism API available.
    """
    print("\n=== Prism AI Browser Concept ===\n")
    
    print("""
    The Prism AI Browser exposes a privileged JavaScript API:
    
    window.prism = {
        executeAction(action),    // Execute browser actions
        getPageState(),           // Get current page state
        getInteractiveElements(), // Get clickable elements
        highlight(selector),      // Visual debugging
        observeDOM(callback),     // Watch for DOM changes
        navigate(url),            // Navigate to URL
        evaluate(script)          // Run privileged JS
    }
    
    The Python agent communicates with this API via:
    - WebSocket (for remote Prism instances)
    - IPC/Message passing (for embedded scenarios)
    
    Benefits over CDP:
    - Native Firefox support (no CDP translation layer)
    - Access to Firefox internals (about:config, etc.)
    - Better performance (direct JS execution)
    - Can bypass certain security restrictions
    """)
    
    # Example of what Prism adapter usage would look like
    # (Currently uses mock implementation)
    config = BrowserAdapterConfig(prism_api_available=True)
    adapter = PrismBrowserAdapter(config)
    session = AgentBrowserSession(adapter)
    
    print("PrismBrowserAdapter created (mock mode)")
    print("In production, this would connect to Prism's window.prism API")


async def main():
    """Run all examples."""
    print("=" * 60)
    print("browser-use Firefox/Prism Compatible Architecture Examples")
    print("=" * 60)
    
    # Run mock example (always works)
    await example_with_mock_adapter()
    
    # Show action format
    await example_agent_action_format()
    
    # Show Prism concept
    await example_prism_adapter_concept()
    
    # Optionally run Firefox example (requires playwright firefox)
    try:
        await example_with_firefox_adapter()
    except ImportError as e:
        print(f"\n[Skipping Firefox example - Playwright not installed: {e}]")
    except Exception as e:
        print(f"\n[Firefox example failed: {e}]")


if __name__ == "__main__":
    asyncio.run(main())
