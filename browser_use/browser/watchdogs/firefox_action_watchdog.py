"""Firefox browser action handlers using Playwright."""

import asyncio
import inspect
from typing import TYPE_CHECKING, Any

from browser_use.browser.events_firefox import (
    ClickCoordinateEvent,
    ClickElementEvent,
    GoBackEvent,
    GoForwardEvent,
    RefreshPageEvent,
    ScrollEvent,
    ScrollToTextEvent,
    SendKeysEvent,
    TypeTextEvent,
    UploadFileEvent,
    WaitEvent,
    NavigateToUrlEvent,
)
from browser_use.browser.views import BrowserError
from browser_use.browser.watchdog_base import BaseWatchdog
from browser_use.dom.views import EnhancedDOMTreeNode
from browser_use.observability import observe_debug
from bubus import BaseEvent

if TYPE_CHECKING:
    from browser_use.browser.session_firefox import BrowserSession as FirefoxBrowserSession


class FirefoxActionWatchdog(BaseWatchdog):
    """Handles browser actions for Firefox using Playwright (no CDP)."""

    # Use Any type to avoid circular import issues
    browser_session: Any  # Actually FirefoxBrowserSession
    
    def attach_to_session(self) -> None:
        """Attach watchdog to its browser session - Firefox version.
        
        Overrides parent to use events_firefox instead of events module.
        """
        assert self.browser_session is not None, 'Browser session not initialized'
        
        # Import Firefox events
        from browser_use.browser import events_firefox as events
        
        # Build event classes map from Firefox events
        event_classes = {}
        for name in dir(events):
            obj = getattr(events, name)
            if inspect.isclass(obj) and issubclass(obj, BaseEvent) and obj is not BaseEvent:
                event_classes[name] = obj
        
        # Find and register all handler methods
        for method_name in dir(self):
            if method_name.startswith('on_') and callable(getattr(self, method_name)):
                event_name = method_name[3:]  # Remove 'on_' prefix
                
                if event_name in event_classes:
                    event_class = event_classes[event_name]
                    handler = getattr(self, method_name)
                    self.attach_handler_to_session(self.browser_session, event_class, handler)
                    self.logger.debug(f'Registered Firefox handler: {method_name} -> {event_name}')

    @observe_debug(ignore_input=True, ignore_output=True, name='click_element_event')
    async def on_ClickElementEvent(self, event: ClickElementEvent) -> dict | None:
        """Handle click request using Playwright."""
        try:
            element_node = event.node
            index = element_node.backend_node_id or element_node.node_id
            
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available for clicking')
            
            # Get element attributes for building selector
            attrs = element_node.attributes or {}
            tag_name = element_node.tag_name.lower() if hasattr(element_node, 'tag_name') else element_node.node_name.lower()
            
            # Check for file input or select (should not be clicked directly)
            element_type = attrs.get('type', '').lower()
            if tag_name == 'select':
                msg = f'Cannot click on <select> elements. Use dropdown_options(index={index}) action instead.'
                return {'validation_error': msg}
            
            if tag_name == 'input' and element_type == 'file':
                msg = f'Cannot click on file input element (index={index}). Use upload_file action instead.'
                return {'validation_error': msg}
            
            # Try multiple strategies to click the element
            clicked = False
            click_coords = None
            
            # Strategy 1: Click by coordinates if we have position
            if element_node.absolute_position:
                pos = element_node.absolute_position
                x = pos.x + pos.width / 2
                y = pos.y + pos.height / 2
                
                try:
                    # Scroll element into view first
                    await page.evaluate(f'window.scrollTo(0, {max(0, y - 300)})')
                    await asyncio.sleep(0.1)
                    
                    # Click at coordinates
                    await page.mouse.click(x, y)
                    clicked = True
                    click_coords = {'x': x, 'y': y}
                    self.logger.debug(f'Clicked at coordinates ({x}, {y})')
                except Exception as e:
                    self.logger.debug(f'Coordinate click failed: {e}')
            
            # Strategy 2: Click by selector
            if not clicked:
                selector = self._build_selector(element_node)
                if selector:
                    try:
                        # Wait briefly for element and click
                        element = await page.wait_for_selector(selector, timeout=3000, state='visible')
                        if element:
                            await element.click(timeout=5000)
                            clicked = True
                            self.logger.debug(f'Clicked via selector: {selector}')
                    except Exception as e:
                        self.logger.debug(f'Selector click failed for {selector}: {e}')
            
            # Strategy 3: Click by href for links
            if not clicked and tag_name == 'a' and attrs.get('href'):
                href = attrs['href']
                try:
                    # Navigate directly to the href
                    if href.startswith('http') or href.startswith('/'):
                        if href.startswith('/'):
                            # Relative URL - combine with current URL
                            current_url = page.url
                            base_url = '/'.join(current_url.split('/')[:3])
                            href = base_url + href
                        await page.goto(href, wait_until='domcontentloaded', timeout=15000)
                        clicked = True
                        self.logger.info(f'Navigated directly to href: {href}')
                except Exception as e:
                    self.logger.debug(f'Direct href navigation failed: {e}')
            
            # Strategy 4: Prism bridge click (uses injected JavaScript)
            if not clicked:
                try:
                    result = await page.evaluate(f'''() => {{
                        if (window.prism && window.prism.click) {{
                            return window.prism.click({index});
                        }}
                        return {{ success: false, error: 'Prism not available' }};
                    }}''')
                    if result and result.get('success'):
                        clicked = True
                        click_coords = result.get('coords')
                        self.logger.debug(f'Clicked via Prism bridge (index={index})')
                except Exception as e:
                    self.logger.debug(f'Prism click failed: {e}')
            
            # Strategy 5: JavaScript click fallback
            if not clicked:
                try:
                    # Use JavaScript to find and click element by various attributes
                    js_code = self._build_js_click_code(element_node)
                    result = await page.evaluate(js_code)
                    if result and result.get('clicked'):
                        clicked = True
                        click_coords = result.get('coords')
                        self.logger.debug('Clicked via JavaScript fallback')
                except Exception as e:
                    self.logger.debug(f'JavaScript click failed: {e}')
            
            if not clicked:
                raise BrowserError(f'Failed to click element at index {index}')
            
            # Wait for any navigation or page updates
            await asyncio.sleep(0.3)
            
            return click_coords
            
        except Exception as e:
            self.logger.error(f'Click failed: {e}')
            raise

    def _build_selector(self, element_node: EnhancedDOMTreeNode) -> str | None:
        """Build a CSS selector for the element."""
        attrs = element_node.attributes or {}
        tag_name = element_node.tag_name.lower() if hasattr(element_node, 'tag_name') else element_node.node_name.lower()
        
        # Try id first (most reliable)
        if attrs.get('id'):
            return f'#{attrs["id"]}'
        
        # Try aria-label
        if attrs.get('aria-label'):
            label = attrs['aria-label'].replace('"', '\\"')
            return f'{tag_name}[aria-label="{label}"]'
        
        # Try name attribute
        if attrs.get('name'):
            return f'{tag_name}[name="{attrs["name"]}"]'
        
        # Try role + text for buttons
        if attrs.get('role'):
            role = attrs['role']
            text = element_node.node_value or ''
            if text:
                text = text[:50].replace('"', '\\"')
                return f'[role="{role}"]:has-text("{text}")'
            return f'[role="{role}"]'
        
        # Try href for links
        if tag_name == 'a' and attrs.get('href'):
            href = attrs['href'].replace('"', '\\"')
            if len(href) < 100:
                return f'a[href="{href}"]'
        
        # Try type for inputs
        if tag_name == 'input' and attrs.get('type'):
            input_type = attrs['type']
            if attrs.get('placeholder'):
                placeholder = attrs['placeholder'].replace('"', '\\"')
                return f'input[type="{input_type}"][placeholder="{placeholder}"]'
            return f'input[type="{input_type}"]'
        
        return None

    def _build_js_click_code(self, element_node: EnhancedDOMTreeNode) -> str:
        """Build JavaScript code to find and click an element."""
        attrs = element_node.attributes or {}
        tag_name = element_node.tag_name.lower() if hasattr(element_node, 'tag_name') else element_node.node_name.lower()
        text = (element_node.node_value or '')[:100]
        
        # Build search criteria
        criteria = []
        if attrs.get('id'):
            criteria.append(f"el.id === '{attrs['id']}'")
        if attrs.get('href'):
            href = attrs['href'].replace("'", "\\'")
            criteria.append(f"el.getAttribute('href') === '{href}'")
        if attrs.get('aria-label'):
            label = attrs['aria-label'].replace("'", "\\'")
            criteria.append(f"el.getAttribute('aria-label') === '{label}'")
        if attrs.get('name'):
            criteria.append(f"el.name === '{attrs['name']}'")
        if text and len(text) > 3:
            text_escaped = text.replace("'", "\\'").replace('\n', ' ')[:50]
            criteria.append(f"(el.innerText || '').trim().startsWith('{text_escaped}')")
        
        if not criteria:
            # Fallback to position-based search
            if element_node.absolute_position:
                pos = element_node.absolute_position
                return f'''(() => {{
                    const x = {pos.x + pos.width / 2};
                    const y = {pos.y + pos.height / 2};
                    const el = document.elementFromPoint(x - window.scrollX, y - window.scrollY);
                    if (el) {{
                        el.click();
                        return {{ clicked: true, coords: {{ x: x, y: y }} }};
                    }}
                    return {{ clicked: false }};
                }})()'''
        
        criteria_str = ' || '.join(criteria)
        
        return f'''(() => {{
            const elements = document.querySelectorAll('{tag_name}');
            for (const el of elements) {{
                if ({criteria_str}) {{
                    el.scrollIntoView({{ behavior: 'instant', block: 'center' }});
                    el.click();
                    const rect = el.getBoundingClientRect();
                    return {{ 
                        clicked: true, 
                        coords: {{ 
                            x: rect.x + rect.width / 2 + window.scrollX, 
                            y: rect.y + rect.height / 2 + window.scrollY 
                        }} 
                    }};
                }}
            }}
            return {{ clicked: false }};
        }})()'''

    async def on_ClickCoordinateEvent(self, event: ClickCoordinateEvent) -> dict | None:
        """Handle click at coordinates using Playwright."""
        try:
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available for clicking')
            
            x, y = event.coordinate_x, event.coordinate_y
            
            # Click at coordinates
            await page.mouse.click(x, y)
            self.logger.debug(f'Clicked at coordinates ({x}, {y})')
            
            await asyncio.sleep(0.2)
            return {'x': x, 'y': y}
            
        except Exception as e:
            self.logger.error(f'Coordinate click failed: {e}')
            raise

    async def on_TypeTextEvent(self, event: TypeTextEvent) -> dict | None:
        """Handle text input using Playwright."""
        try:
            element_node = event.node
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available for typing')
            
            # Build selector and type text
            selector = self._build_selector(element_node)
            
            if selector:
                try:
                    if event.clear:
                        await page.fill(selector, event.text, timeout=5000)
                    else:
                        element = await page.wait_for_selector(selector, timeout=3000)
                        if element:
                            await element.type(event.text)
                    
                    if event.is_sensitive:
                        self.logger.info(f'⌨️ Typed <sensitive> into element')
                    else:
                        self.logger.info(f'⌨️ Typed "{event.text}" into element')
                    return None
                except Exception as e:
                    self.logger.debug(f'Selector-based typing failed: {e}')
            
            # Fallback: click on position and type
            if element_node.absolute_position:
                pos = element_node.absolute_position
                x = pos.x + pos.width / 2
                y = pos.y + pos.height / 2
                
                await page.mouse.click(x, y)
                await asyncio.sleep(0.1)
                
                if event.clear:
                    await page.keyboard.press('Control+a')
                    await page.keyboard.press('Delete')
                
                await page.keyboard.type(event.text)
                
                if event.is_sensitive:
                    self.logger.info(f'⌨️ Typed <sensitive> via coordinates')
                else:
                    self.logger.info(f'⌨️ Typed "{event.text}" via coordinates')
                return None
            
            # Last resort: type to focused element
            await page.keyboard.type(event.text)
            return None
            
        except Exception as e:
            self.logger.error(f'Type text failed: {e}')
            raise

    async def on_ScrollEvent(self, event: ScrollEvent) -> None:
        """Handle scroll using Playwright."""
        try:
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available for scrolling')
            
            # Calculate scroll amount
            delta_y = event.delta_y
            if event.direction == 'down':
                delta_y = event.amount or 500
            elif event.direction == 'up':
                delta_y = -(event.amount or 500)
            
            delta_x = event.delta_x
            if event.direction == 'right':
                delta_x = event.amount or 500
            elif event.direction == 'left':
                delta_x = -(event.amount or 500)
            
            await page.evaluate(f'window.scrollBy({delta_x}, {delta_y})')
            self.logger.debug(f'Scrolled by ({delta_x}, {delta_y})')
            
        except Exception as e:
            self.logger.error(f'Scroll failed: {e}')
            raise

    async def on_GoBackEvent(self, event: GoBackEvent) -> None:
        """Handle go back using Playwright."""
        page = self.browser_session.get_current_page()
        if not page:
            raise BrowserError('No page available')
        await page.go_back(timeout=15000)
        self.logger.debug('Navigated back')

    async def on_GoForwardEvent(self, event: GoForwardEvent) -> None:
        """Handle go forward using Playwright."""
        page = self.browser_session.get_current_page()
        if not page:
            raise BrowserError('No page available')
        await page.go_forward(timeout=15000)
        self.logger.debug('Navigated forward')

    async def on_RefreshPageEvent(self, event: RefreshPageEvent) -> None:
        """Handle refresh using Playwright."""
        page = self.browser_session.get_current_page()
        if not page:
            raise BrowserError('No page available')
        await page.reload(timeout=15000)
        self.logger.debug('Refreshed page')

    async def on_WaitEvent(self, event: WaitEvent) -> None:
        """Handle wait."""
        await asyncio.sleep(event.seconds)
        self.logger.debug(f'Waited {event.seconds} seconds')

    async def on_SendKeysEvent(self, event: SendKeysEvent) -> dict | None:
        """Handle send keys using Playwright."""
        try:
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available')
            
            keys = event.keys.split(' ')
            for key in keys:
                # Map common key names to Playwright key names
                key_map = {
                    'enter': 'Enter',
                    'tab': 'Tab',
                    'escape': 'Escape',
                    'esc': 'Escape',
                    'backspace': 'Backspace',
                    'delete': 'Delete',
                    'arrowup': 'ArrowUp',
                    'arrowdown': 'ArrowDown',
                    'arrowleft': 'ArrowLeft',
                    'arrowright': 'ArrowRight',
                    'home': 'Home',
                    'end': 'End',
                    'pageup': 'PageUp',
                    'pagedown': 'PageDown',
                    'space': 'Space',
                }
                mapped_key = key_map.get(key.lower(), key)
                await page.keyboard.press(mapped_key)
            
            self.logger.debug(f'Sent keys: {event.keys}')
            return None
            
        except Exception as e:
            self.logger.error(f'Send keys failed: {e}')
            raise

    async def on_UploadFileEvent(self, event: UploadFileEvent) -> dict | None:
        """Handle file upload using Playwright."""
        try:
            element_node = event.node
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available')
            
            selector = self._build_selector(element_node)
            if selector:
                file_input = await page.wait_for_selector(selector, timeout=3000)
                if file_input:
                    await file_input.set_input_files(event.file_paths)
                    self.logger.info(f'Uploaded files: {event.file_paths}')
                    return None
            
            raise BrowserError(f'Could not find file input element')
            
        except Exception as e:
            self.logger.error(f'File upload failed: {e}')
            raise

    async def on_ScrollToTextEvent(self, event: ScrollToTextEvent) -> dict | None:
        """Handle scroll to text using Playwright."""
        try:
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available')
            
            text = event.text
            
            # Use JavaScript to find and scroll to text
            result = await page.evaluate(f'''(() => {{
                const walker = document.createTreeWalker(
                    document.body,
                    NodeFilter.SHOW_TEXT,
                    null,
                    false
                );
                
                let node;
                while (node = walker.nextNode()) {{
                    if (node.textContent.includes("{text.replace('"', '\\"')}")) {{
                        const range = document.createRange();
                        range.selectNodeContents(node);
                        const rect = range.getBoundingClientRect();
                        window.scrollTo(0, rect.top + window.scrollY - 200);
                        return {{ found: true, y: rect.top + window.scrollY }};
                    }}
                }}
                return {{ found: false }};
            }})()''')
            
            if result.get('found'):
                self.logger.debug(f'Scrolled to text: {text}')
                return {'y': result.get('y')}
            else:
                self.logger.warning(f'Text not found: {text}')
                return None
                
        except Exception as e:
            self.logger.error(f'Scroll to text failed: {e}')
            raise

    async def on_NavigateToUrlEvent(self, event: NavigateToUrlEvent) -> dict | None:
        """Handle navigation using Playwright."""
        try:
            page = self.browser_session.get_current_page()
            if not page:
                raise BrowserError('No page available')
            
            url = event.url
            
            # Navigate to URL
            await page.goto(url, wait_until='domcontentloaded', timeout=30000)
            self.logger.info(f'Navigated to: {url}')
            
            return {'url': url}
            
        except Exception as e:
            self.logger.error(f'Navigation failed: {e}')
            raise
