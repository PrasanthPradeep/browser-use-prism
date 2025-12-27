"""
Firefox/Prism Browser Adapter - Firefox-native action execution.

This module implements the browser adapter for Firefox-based browsers,
specifically designed for the Prism AI Browser.

KEY DESIGN DECISIONS:

1. NO CDP (Chrome DevTools Protocol)
   - Firefox does not support CDP
   - We use direct JavaScript injection instead

2. DOM-Based Reasoning
   - No reliance on screenshot analysis for element detection
   - Uses document.querySelector, MutationObserver, etc.

3. Prism Bridge API
   - The Prism AI Browser exposes window.prism API
   - This adapter communicates through that privileged interface

4. Action Execution Model
   - All actions are JavaScript functions injected into the page
   - Element interactions use synthetic events
   - Page state is read via DOM APIs

FIREFOX LIMITATIONS (compared to Chromium/CDP):
- No native CDP support
- WebDriver BiDi is the standard Firefox remote protocol
- Some CDP-specific features (e.g., certain network interception) unavailable
- Extension APIs differ from Chrome

TODO: Firefox Internal APIs
- about:config access for privileged operations
- nsIWebNavigation for navigation control
- Services.obs for observer notifications
"""

import asyncio
import json
import logging
from typing import Any, Callable, Optional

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


# =============================================================================
# JavaScript Injection Scripts
# =============================================================================

# These scripts are injected into the page to perform actions.
# They work in any browser's JavaScript context.

JS_GET_PAGE_STATE = """
(() => {
    const state = {
        url: window.location.href,
        title: document.title,
        scrollX: window.scrollX,
        scrollY: window.scrollY,
        scrollHeight: document.documentElement.scrollHeight,
        viewportHeight: window.innerHeight,
        isLoading: document.readyState !== 'complete'
    };
    return JSON.stringify(state);
})()
"""

JS_GET_INTERACTIVE_ELEMENTS = """
(() => {
    const interactive = [];
    const selectors = [
        'a[href]',
        'button',
        'input',
        'select',
        'textarea',
        '[onclick]',
        '[role="button"]',
        '[role="link"]',
        '[role="checkbox"]',
        '[role="radio"]',
        '[role="tab"]',
        '[role="menuitem"]',
        '[tabindex]:not([tabindex="-1"])',
        '[contenteditable="true"]'
    ];
    
    const seen = new Set();
    
    selectors.forEach(selector => {
        document.querySelectorAll(selector).forEach((el, idx) => {
            // Skip if already processed
            if (seen.has(el)) return;
            seen.add(el);
            
            // Skip invisible elements
            const rect = el.getBoundingClientRect();
            const style = window.getComputedStyle(el);
            if (rect.width === 0 || rect.height === 0) return;
            if (style.display === 'none' || style.visibility === 'hidden') return;
            if (parseFloat(style.opacity) === 0) return;
            
            // Generate unique selector
            let uniqueSelector = '';
            if (el.id) {
                uniqueSelector = '#' + CSS.escape(el.id);
            } else {
                // Build path-based selector
                const path = [];
                let current = el;
                while (current && current !== document.body) {
                    let selector = current.tagName.toLowerCase();
                    if (current.id) {
                        selector = '#' + CSS.escape(current.id);
                        path.unshift(selector);
                        break;
                    }
                    const siblings = Array.from(current.parentElement?.children || [])
                        .filter(s => s.tagName === current.tagName);
                    if (siblings.length > 1) {
                        const index = siblings.indexOf(current) + 1;
                        selector += ':nth-of-type(' + index + ')';
                    }
                    path.unshift(selector);
                    current = current.parentElement;
                }
                uniqueSelector = path.join(' > ');
            }
            
            // Get text content (truncated)
            let textContent = (el.textContent || '').trim().slice(0, 100);
            
            // Get relevant attributes
            const attrs = {};
            ['type', 'name', 'placeholder', 'aria-label', 'title', 'alt', 'value', 'href'].forEach(attr => {
                if (el.hasAttribute(attr)) {
                    attrs[attr] = el.getAttribute(attr);
                }
            });
            
            interactive.push({
                selector: uniqueSelector,
                tagName: el.tagName.toLowerCase(),
                textContent: textContent,
                attributes: attrs,
                isVisible: true,
                isInteractive: true,
                isInViewport: (
                    rect.top < window.innerHeight &&
                    rect.bottom > 0 &&
                    rect.left < window.innerWidth &&
                    rect.right > 0
                ),
                boundingBox: {
                    x: rect.x,
                    y: rect.y,
                    width: rect.width,
                    height: rect.height
                },
                role: el.getAttribute('role'),
                ariaLabel: el.getAttribute('aria-label'),
                elementIndex: interactive.length
            });
        });
    });
    
    return JSON.stringify(interactive);
})()
"""

JS_CLICK_ELEMENT = """
((selector) => {
    const el = document.querySelector(selector);
    if (!el) {
        return JSON.stringify({success: false, error: 'Element not found: ' + selector});
    }
    
    // Scroll element into view
    el.scrollIntoView({behavior: 'instant', block: 'center'});
    
    // Focus the element
    if (typeof el.focus === 'function') {
        el.focus();
    }
    
    // Create and dispatch events
    const rect = el.getBoundingClientRect();
    const centerX = rect.left + rect.width / 2;
    const centerY = rect.top + rect.height / 2;
    
    const mousedownEvent = new MouseEvent('mousedown', {
        bubbles: true,
        cancelable: true,
        view: window,
        clientX: centerX,
        clientY: centerY
    });
    
    const mouseupEvent = new MouseEvent('mouseup', {
        bubbles: true,
        cancelable: true,
        view: window,
        clientX: centerX,
        clientY: centerY
    });
    
    const clickEvent = new MouseEvent('click', {
        bubbles: true,
        cancelable: true,
        view: window,
        clientX: centerX,
        clientY: centerY
    });
    
    el.dispatchEvent(mousedownEvent);
    el.dispatchEvent(mouseupEvent);
    el.dispatchEvent(clickEvent);
    
    // Also try native click for links and buttons
    if (typeof el.click === 'function') {
        el.click();
    }
    
    return JSON.stringify({success: true, error: null});
})
"""

JS_TYPE_TEXT = """
((selector, text, clearFirst) => {
    const el = document.querySelector(selector);
    if (!el) {
        return JSON.stringify({success: false, error: 'Element not found: ' + selector});
    }
    
    // Focus and scroll into view
    el.scrollIntoView({behavior: 'instant', block: 'center'});
    el.focus();
    
    // Clear existing content if requested
    if (clearFirst) {
        if ('value' in el) {
            el.value = '';
        } else if (el.isContentEditable) {
            el.textContent = '';
        }
        el.dispatchEvent(new Event('input', {bubbles: true}));
    }
    
    // Type text character by character with events
    for (const char of text) {
        // KeyboardEvent for keydown/keypress/keyup
        const keydownEvent = new KeyboardEvent('keydown', {
            key: char,
            code: 'Key' + char.toUpperCase(),
            bubbles: true,
            cancelable: true
        });
        const keypressEvent = new KeyboardEvent('keypress', {
            key: char,
            code: 'Key' + char.toUpperCase(),
            bubbles: true,
            cancelable: true
        });
        const keyupEvent = new KeyboardEvent('keyup', {
            key: char,
            code: 'Key' + char.toUpperCase(),
            bubbles: true,
            cancelable: true
        });
        
        el.dispatchEvent(keydownEvent);
        el.dispatchEvent(keypressEvent);
        
        // Update value
        if ('value' in el) {
            el.value += char;
        } else if (el.isContentEditable) {
            el.textContent += char;
        }
        
        el.dispatchEvent(new Event('input', {bubbles: true}));
        el.dispatchEvent(keyupEvent);
    }
    
    // Trigger change event
    el.dispatchEvent(new Event('change', {bubbles: true}));
    
    return JSON.stringify({success: true, error: null});
})
"""

JS_SCROLL = """
((direction, amount) => {
    const scrollOptions = {behavior: 'smooth'};
    
    switch (direction) {
        case 'up':
            window.scrollBy(0, -amount);
            break;
        case 'down':
            window.scrollBy(0, amount);
            break;
        case 'left':
            window.scrollBy(-amount, 0);
            break;
        case 'right':
            window.scrollBy(amount, 0);
            break;
    }
    
    return JSON.stringify({
        success: true,
        scrollX: window.scrollX,
        scrollY: window.scrollY
    });
})
"""

JS_HIGHLIGHT_ELEMENT = """
((selector, color) => {
    const el = document.querySelector(selector);
    if (!el) return JSON.stringify({success: false, error: 'Element not found'});
    
    // Store original style
    const originalOutline = el.style.outline;
    el.dataset.prismOriginalOutline = originalOutline;
    
    // Apply highlight
    el.style.outline = '3px solid ' + color;
    
    return JSON.stringify({success: true});
})
"""

JS_CLEAR_HIGHLIGHTS = """
(() => {
    document.querySelectorAll('[data-prism-original-outline]').forEach(el => {
        el.style.outline = el.dataset.prismOriginalOutline || '';
        delete el.dataset.prismOriginalOutline;
    });
    return JSON.stringify({success: true});
})()
"""

JS_OBSERVE_DOM = """
((callbackId) => {
    // Create mutation observer
    const observer = new MutationObserver((mutations) => {
        const changes = mutations.map(m => ({
            type: m.type,
            target: m.target.tagName,
            addedNodes: m.addedNodes.length,
            removedNodes: m.removedNodes.length
        }));
        
        // Call back to Prism API if available
        if (window.prism && window.prism.onDOMChanged) {
            window.prism.onDOMChanged(callbackId, changes);
        }
    });
    
    observer.observe(document.body, {
        childList: true,
        subtree: true,
        attributes: true,
        characterData: true
    });
    
    // Store observer reference for cleanup
    window.__prismDOMObserver = observer;
    
    return JSON.stringify({success: true});
})
"""

JS_FIND_ELEMENT = """
((selector) => {
    const el = document.querySelector(selector);
    if (!el) return JSON.stringify(null);
    
    const rect = el.getBoundingClientRect();
    const style = window.getComputedStyle(el);
    
    return JSON.stringify({
        selector: selector,
        tagName: el.tagName.toLowerCase(),
        textContent: (el.textContent || '').trim().slice(0, 100),
        attributes: Object.fromEntries(
            Array.from(el.attributes).map(a => [a.name, a.value])
        ),
        isVisible: style.display !== 'none' && style.visibility !== 'hidden',
        isInteractive: el.matches('a,button,input,select,textarea,[onclick],[tabindex]'),
        isInViewport: rect.top < window.innerHeight && rect.bottom > 0,
        boundingBox: {x: rect.x, y: rect.y, width: rect.width, height: rect.height},
        role: el.getAttribute('role'),
        ariaLabel: el.getAttribute('aria-label')
    });
})
"""


# =============================================================================
# Firefox Browser Adapter
# =============================================================================

class FirefoxAdapter(BaseBrowserAdapter):
    """
    Firefox browser adapter using JavaScript injection.
    
    This adapter works with any Firefox-based browser by injecting JavaScript
    directly into the page context. It does NOT use CDP.
    
    For standard Firefox automation, this can work with:
    - Playwright Firefox (WebDriver BiDi)
    - Selenium with GeckoDriver
    - Direct WebSocket connection to Firefox Remote Protocol
    
    For Prism AI Browser, the preferred method is the PrismBrowserAdapter
    which uses the privileged window.prism API.
    """
    
    def __init__(self, config: Optional[BrowserAdapterConfig] = None):
        super().__init__(config)
        self._playwright: Any = None
        self._browser: Any = None
        self._page: Any = None
        self._dom_observer_callback: Optional[Callable] = None
    
    async def connect(self) -> None:
        """Connect to Firefox via Playwright."""
        try:
            from playwright.async_api import async_playwright
            
            self._playwright = await async_playwright().start()
            
            # Build Firefox-specific launch options
            firefox_prefs: dict[str, str | float | bool] | None = None
            if self.config.user_data_dir:
                # Firefox uses profile directories differently
                firefox_prefs = {
                    'browser.cache.disk.enable': False,
                }
            
            self._browser = await self._playwright.firefox.launch(
                headless=self.config.headless,
                firefox_user_prefs=firefox_prefs
            )
            self._page = await self._browser.new_page()
            self._connected = True
            
            self.logger.info("🦊 Connected to Firefox browser via Playwright")
            
        except ImportError:
            raise ImportError(
                "Playwright is required for FirefoxAdapter. "
                "Install with: pip install playwright && playwright install firefox"
            )
        except Exception as e:
            self.logger.error(f"Failed to connect to Firefox: {e}")
            raise
    
    async def disconnect(self) -> None:
        """Disconnect from Firefox."""
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        self._connected = False
        self.logger.info("🦊 Disconnected from Firefox browser")
    
    async def execute_action(self, action: ActionRequest) -> ActionResponse:
        """Execute a browser action via JavaScript injection."""
        if not self._page:
            return ActionResponse(success=False, error="Not connected to browser")
        
        try:
            if action.type == ActionType.CLICK:
                return await self._execute_click(action)
            elif action.type == ActionType.TYPE:
                return await self._execute_type(action)
            elif action.type == ActionType.SCROLL:
                return await self._execute_scroll(action)
            elif action.type == ActionType.NAVIGATE:
                return await self._execute_navigate(action)
            elif action.type == ActionType.SCREENSHOT:
                return await self._execute_screenshot(action)
            elif action.type == ActionType.EVALUATE:
                return await self._execute_evaluate(action)
            elif action.type == ActionType.WAIT:
                return await self._execute_wait(action)
            elif action.type == ActionType.GO_BACK:
                await self._page.go_back()
                return ActionResponse(success=True)
            elif action.type == ActionType.GO_FORWARD:
                await self._page.go_forward()
                return ActionResponse(success=True)
            elif action.type == ActionType.RELOAD:
                await self._page.reload()
                return ActionResponse(success=True)
            elif action.type == ActionType.HIGHLIGHT:
                return await self._execute_highlight(action)
            else:
                return ActionResponse(
                    success=False, 
                    error=f"Unsupported action type: {action.type}"
                )
        except Exception as e:
            self.logger.error(f"Action execution failed: {e}")
            return ActionResponse(success=False, error=str(e))
    
    async def _execute_click(self, action: ActionRequest) -> ActionResponse:
        """Execute click action."""
        if action.coordinates:
            # Coordinate-based click
            x, y = action.coordinates
            button_literal = action.button if action.button in ('left', 'middle', 'right') else 'left'
            await self._page.mouse.click(x, y, button=button_literal)  # type: ignore
            return ActionResponse(success=True)
        elif action.selector:
            # Selector-based click via JS injection
            result = await self._page.evaluate(f"{JS_CLICK_ELEMENT}({json.dumps(action.selector)})")
            data = json.loads(result)
            return ActionResponse(success=data['success'], error=data.get('error'))
        else:
            return ActionResponse(success=False, error="Click requires selector or coordinates")
    
    async def _execute_type(self, action: ActionRequest) -> ActionResponse:
        """Execute type action."""
        if not action.selector or not action.value:
            return ActionResponse(success=False, error="Type requires selector and value")
        
        result = await self._page.evaluate(
            f"{JS_TYPE_TEXT}({json.dumps(action.selector)}, {json.dumps(action.value)}, {json.dumps(action.clear_first)})"
        )
        data = json.loads(result)
        return ActionResponse(success=data['success'], error=data.get('error'))
    
    async def _execute_scroll(self, action: ActionRequest) -> ActionResponse:
        """Execute scroll action."""
        if action.value:
            parts = action.value.split(':')
            direction = parts[0]
            amount = int(parts[1]) if len(parts) > 1 else 500
        else:
            direction = 'down'
            amount = 500
        
        result = await self._page.evaluate(f"{JS_SCROLL}({json.dumps(direction)}, {amount})")
        data = json.loads(result)
        return ActionResponse(success=data['success'])
    
    async def _execute_navigate(self, action: ActionRequest) -> ActionResponse:
        """Execute navigation action."""
        if not action.value:
            return ActionResponse(success=False, error="Navigate requires URL")
        
        try:
            await self._page.goto(action.value, wait_until='domcontentloaded')
            return ActionResponse(
                success=True, 
                new_url=self._page.url,
                extracted_content=f"Navigated to {action.value}"
            )
        except Exception as e:
            return ActionResponse(success=False, error=str(e))
    
    async def _execute_screenshot(self, action: ActionRequest) -> ActionResponse:
        """Execute screenshot action."""
        import base64
        screenshot_bytes = await self._page.screenshot()
        screenshot_b64 = base64.b64encode(screenshot_bytes).decode('utf-8')
        return ActionResponse(success=True, screenshot_base64=screenshot_b64)
    
    async def _execute_evaluate(self, action: ActionRequest) -> ActionResponse:
        """Execute arbitrary JavaScript."""
        if not action.value:
            return ActionResponse(success=False, error="Evaluate requires JavaScript code")
        
        try:
            result = await self._page.evaluate(action.value)
            return ActionResponse(
                success=True, 
                extracted_content=json.dumps(result) if result else None
            )
        except Exception as e:
            return ActionResponse(success=False, error=str(e))
    
    async def _execute_wait(self, action: ActionRequest) -> ActionResponse:
        """Execute wait action."""
        wait_time = float(action.value) if action.value else 1.0
        await asyncio.sleep(wait_time)
        return ActionResponse(success=True)
    
    async def _execute_highlight(self, action: ActionRequest) -> ActionResponse:
        """Highlight an element."""
        if not action.selector:
            return ActionResponse(success=False, error="Highlight requires selector")
        
        color = action.value or "red"
        result = await self._page.evaluate(
            f"{JS_HIGHLIGHT_ELEMENT}({json.dumps(action.selector)}, {json.dumps(color)})"
        )
        data = json.loads(result)
        return ActionResponse(success=data['success'], error=data.get('error'))
    
    async def get_page_state(self, include_screenshot: bool = False) -> PageState:
        """Get current page state."""
        if not self._page:
            raise RuntimeError("Not connected to browser")
        
        # Get basic page state
        state_json = await self._page.evaluate(JS_GET_PAGE_STATE)
        state_data = json.loads(state_json)
        
        # Get interactive elements
        elements = await self.get_interactive_elements()
        
        # Build page state
        page_state = PageState(
            url=state_data['url'],
            title=state_data['title'],
            interactive_elements=elements,
            scroll_x=state_data['scrollX'],
            scroll_y=state_data['scrollY'],
            scroll_height=state_data['scrollHeight'],
            viewport_height=state_data['viewportHeight'],
            is_loading=state_data['isLoading'],
            tab_id="firefox_tab_0",  # Simplified for single-tab
            tab_count=1
        )
        
        if include_screenshot:
            response = await self._execute_screenshot(ActionRequest(type=ActionType.SCREENSHOT))
            page_state.screenshot_base64 = response.screenshot_base64
        
        return page_state
    
    async def get_interactive_elements(self) -> list[DOMElement]:
        """Get interactive elements via DOM inspection."""
        if not self._page:
            return []
        
        elements_json = await self._page.evaluate(JS_GET_INTERACTIVE_ELEMENTS)
        elements_data = json.loads(elements_json)
        
        return [
            DOMElement(
                selector=el['selector'],
                tag_name=el['tagName'],
                text_content=el.get('textContent'),
                attributes=el.get('attributes', {}),
                is_visible=el.get('isVisible', True),
                is_interactive=el.get('isInteractive', True),
                is_in_viewport=el.get('isInViewport', True),
                bounding_box=el.get('boundingBox'),
                role=el.get('role'),
                aria_label=el.get('ariaLabel'),
                element_index=el.get('elementIndex')
            )
            for el in elements_data
        ]
    
    async def find_element(self, selector: str) -> Optional[DOMElement]:
        """Find element by selector."""
        if not self._page:
            return None
        
        result = await self._page.evaluate(f"{JS_FIND_ELEMENT}({json.dumps(selector)})")
        data = json.loads(result) if result else None
        
        if not data:
            return None
        
        return DOMElement(**data)
    
    async def find_elements(self, selector: str) -> list[DOMElement]:
        """Find all elements matching selector."""
        if not self._page:
            return []
        
        # Use JavaScript to find all matching elements
        js = f"""
        (() => {{
            const elements = document.querySelectorAll({json.dumps(selector)});
            return JSON.stringify(Array.from(elements).map((el, idx) => ({{
                selector: {json.dumps(selector)} + ':nth-of-type(' + (idx + 1) + ')',
                tagName: el.tagName.toLowerCase(),
                textContent: (el.textContent || '').trim().slice(0, 100),
                isVisible: true,
                isInteractive: true
            }})));
        }})()
        """
        result = await self._page.evaluate(js)
        elements_data = json.loads(result)
        
        return [DOMElement(**el) for el in elements_data]
    
    async def get_tabs(self) -> list[dict[str, str]]:
        """Get open tabs."""
        if not self._browser:
            return []
        
        contexts = self._browser.contexts
        tabs = []
        for ctx in contexts:
            for page in ctx.pages:
                tabs.append({
                    'id': str(id(page)),
                    'url': page.url,
                    'title': await page.title()
                })
        return tabs
    
    async def switch_tab(self, tab_id: str) -> ActionResponse:
        """Switch to tab by ID."""
        # Simplified single-tab implementation
        return ActionResponse(success=True)
    
    async def new_tab(self, url: Optional[str] = None) -> ActionResponse:
        """Open new tab."""
        if not self._browser:
            return ActionResponse(success=False, error="Not connected")
        
        context = self._browser.contexts[0] if self._browser.contexts else await self._browser.new_context()
        page = await context.new_page()
        
        if url:
            await page.goto(url)
        
        self._page = page  # Switch to new tab
        return ActionResponse(success=True, new_tab_id=str(id(page)))
    
    async def close_tab(self, tab_id: Optional[str] = None) -> ActionResponse:
        """Close tab."""
        if self._page:
            await self._page.close()
            # Switch to another tab if available
            if self._browser and self._browser.contexts:
                pages = self._browser.contexts[0].pages
                self._page = pages[0] if pages else None
        return ActionResponse(success=True)
    
    async def start_dom_observation(self, callback: Callable) -> None:
        """Start DOM mutation observation."""
        self._dom_observer_callback = callback
        if self._page:
            await self._page.evaluate(f"{JS_OBSERVE_DOM}('main')")
    
    async def stop_dom_observation(self) -> None:
        """Stop DOM observation."""
        if self._page:
            await self._page.evaluate("""
            (() => {
                if (window.__prismDOMObserver) {
                    window.__prismDOMObserver.disconnect();
                    delete window.__prismDOMObserver;
                }
            })()
            """)
        self._dom_observer_callback = None
    
    async def wait_for_selector(
        self, 
        selector: str, 
        timeout_ms: Optional[int] = None,
        state: str = "visible"
    ) -> bool:
        """Wait for element to appear."""
        if not self._page:
            return False
        
        try:
            await self._page.wait_for_selector(
                selector, 
                timeout=timeout_ms or self.config.default_timeout_ms,
                state=state  # type: ignore
            )
            return True
        except Exception:
            return False
    
    async def wait_for_navigation(self, timeout_ms: Optional[int] = None) -> bool:
        """Wait for navigation."""
        if not self._page:
            return False
        
        try:
            await self._page.wait_for_load_state(
                'domcontentloaded',
                timeout=timeout_ms or self.config.navigation_timeout_ms
            )
            return True
        except Exception:
            return False
    
    async def highlight_element(self, selector: str, color: str = "red") -> None:
        """Highlight element."""
        if self._page:
            await self._page.evaluate(
                f"{JS_HIGHLIGHT_ELEMENT}({json.dumps(selector)}, {json.dumps(color)})"
            )
    
    async def clear_highlights(self) -> None:
        """Clear highlights."""
        if self._page:
            await self._page.evaluate(JS_CLEAR_HIGHLIGHTS)


# =============================================================================
# Prism AI Browser Adapter
# =============================================================================

class PrismBrowserAdapter(BaseBrowserAdapter):
    """
    Prism AI Browser adapter using privileged window.prism API.
    
    This adapter is designed for the Prism AI Browser which provides
    a privileged JavaScript API at window.prism for browser automation.
    
    The window.prism API provides:
    - executeAction(action): Execute browser actions
    - getPageState(): Get current page state
    - highlight(selector): Highlight elements
    - observeDOM(callback): Start DOM observation
    - navigate(url): Navigate to URL
    - evaluate(script): Execute privileged JavaScript
    
    This is the PREFERRED adapter for Prism AI Browser as it:
    - Uses native Firefox APIs through privileged JS
    - Has access to internal browser state
    - Can bypass certain security restrictions for automation
    - Has better performance than WebDriver/BiDi
    """
    
    def __init__(self, config: Optional[BrowserAdapterConfig] = None):
        if config:
            config.prism_api_available = True
        else:
            config = BrowserAdapterConfig(prism_api_available=True)
        super().__init__(config)
        
        # WebSocket connection to Prism's internal communication channel
        self._ws = None
        self._message_id = 0
        self._pending_responses: dict[int, asyncio.Future] = {}
    
    async def connect(self) -> None:
        """
        Connect to Prism AI Browser.
        
        In the embedded scenario, this initializes the bridge to window.prism.
        In the remote scenario, this connects via WebSocket to Prism's API.
        """
        # TODO: Implement actual Prism connection
        # This would connect to Prism's internal WebSocket or message channel
        self._connected = True
        self.logger.info("🔮 Connected to Prism AI Browser")
    
    async def disconnect(self) -> None:
        """Disconnect from Prism AI Browser."""
        if self._ws:
            self._ws.close()  # Close without await
        self._connected = False
        self.logger.info("🔮 Disconnected from Prism AI Browser")
    
    async def _send_to_prism(self, method: str, params: Optional[dict] = None) -> Any:
        """
        Send a message to the Prism bridge and wait for response.
        
        TODO: This is a placeholder implementation.
        The actual implementation would use:
        - WebSocket for remote Prism connection
        - Message passing for embedded Prism
        - window.prism API calls for in-page execution
        """
        self._message_id += 1
        message = {
            'id': self._message_id,
            'method': method,
            'params': params or {}
        }
        
        # Create future for response
        future = asyncio.get_event_loop().create_future()
        self._pending_responses[self._message_id] = future
        
        # TODO: Actually send the message
        # For now, simulate response for development
        self.logger.debug(f"Prism API call: {method}({params})")
        
        # Simulate async response
        await asyncio.sleep(0.01)
        
        # Return mock response based on method
        if method == 'getPageState':
            return {
                'url': 'about:blank',
                'title': 'Prism AI Browser',
                'scrollX': 0,
                'scrollY': 0
            }
        elif method == 'executeAction':
            return {'success': True}
        else:
            return {}
    
    async def execute_action(self, action: ActionRequest) -> ActionResponse:
        """Execute action via Prism API."""
        try:
            result = await self._send_to_prism('executeAction', {
                'type': action.type,
                'selector': action.selector,
                'value': action.value,
                'coordinates': action.coordinates,
                'button': action.button,
                'clearFirst': action.clear_first
            })
            
            return ActionResponse(
                success=result.get('success', False),
                error=result.get('error'),
                extracted_content=result.get('extractedContent'),
                dom_changed=result.get('domChanged', False),
                new_url=result.get('newUrl')
            )
        except Exception as e:
            return ActionResponse(success=False, error=str(e))
    
    async def get_page_state(self, include_screenshot: bool = False) -> PageState:
        """Get page state via Prism API."""
        result = await self._send_to_prism('getPageState', {
            'includeScreenshot': include_screenshot
        })
        
        return PageState(
            url=result.get('url', 'about:blank'),
            title=result.get('title', ''),
            scroll_x=result.get('scrollX', 0),
            scroll_y=result.get('scrollY', 0),
            scroll_height=result.get('scrollHeight', 0),
            viewport_height=result.get('viewportHeight', 0),
            is_loading=result.get('isLoading', False),
            tab_id=result.get('tabId', 'prism_0'),
            tab_count=result.get('tabCount', 1),
            screenshot_base64=result.get('screenshot') if include_screenshot else None
        )
    
    async def get_interactive_elements(self) -> list[DOMElement]:
        """Get interactive elements via Prism API."""
        result = await self._send_to_prism('getInteractiveElements')
        return [DOMElement(**el) for el in result.get('elements', [])]
    
    async def find_element(self, selector: str) -> Optional[DOMElement]:
        """Find element via Prism API."""
        result = await self._send_to_prism('findElement', {'selector': selector})
        if result and result.get('found'):
            return DOMElement(**result['element'])
        return None
    
    async def find_elements(self, selector: str) -> list[DOMElement]:
        """Find elements via Prism API."""
        result = await self._send_to_prism('findElements', {'selector': selector})
        return [DOMElement(**el) for el in result.get('elements', [])]
    
    async def get_tabs(self) -> list[dict[str, str]]:
        """Get tabs via Prism API."""
        result = await self._send_to_prism('getTabs')
        return result.get('tabs', [])
    
    async def switch_tab(self, tab_id: str) -> ActionResponse:
        """Switch tab via Prism API."""
        result = await self._send_to_prism('switchTab', {'tabId': tab_id})
        return ActionResponse(success=result.get('success', False))
    
    async def new_tab(self, url: Optional[str] = None) -> ActionResponse:
        """Open new tab via Prism API."""
        result = await self._send_to_prism('newTab', {'url': url})
        return ActionResponse(
            success=result.get('success', False),
            new_tab_id=result.get('tabId')
        )
    
    async def close_tab(self, tab_id: Optional[str] = None) -> ActionResponse:
        """Close tab via Prism API."""
        result = await self._send_to_prism('closeTab', {'tabId': tab_id})
        return ActionResponse(success=result.get('success', False))
    
    async def start_dom_observation(self, callback: Callable) -> None:
        """Start DOM observation via Prism API."""
        await self._send_to_prism('observeDOM', {'enabled': True})
        # TODO: Set up callback handling
    
    async def stop_dom_observation(self) -> None:
        """Stop DOM observation via Prism API."""
        await self._send_to_prism('observeDOM', {'enabled': False})
    
    async def wait_for_selector(
        self, 
        selector: str, 
        timeout_ms: Optional[int] = None,
        state: str = "visible"
    ) -> bool:
        """Wait for selector via Prism API."""
        result = await self._send_to_prism('waitForSelector', {
            'selector': selector,
            'timeout': timeout_ms,
            'state': state
        })
        return result.get('found', False)
    
    async def wait_for_navigation(self, timeout_ms: Optional[int] = None) -> bool:
        """Wait for navigation via Prism API."""
        result = await self._send_to_prism('waitForNavigation', {
            'timeout': timeout_ms
        })
        return result.get('success', False)
    
    async def highlight_element(self, selector: str, color: str = "red") -> None:
        """Highlight element via Prism API."""
        await self._send_to_prism('highlight', {
            'selector': selector,
            'color': color
        })
    
    async def clear_highlights(self) -> None:
        """Clear highlights via Prism API."""
        await self._send_to_prism('clearHighlights')
