"""
Firefox-native browser session using Playwright.

This is a complete rewrite of the browser session for Firefox-only support.
All CDP dependencies have been removed. Uses Playwright's Firefox implementation
with WebDriver BiDi protocol.
"""

import asyncio
import base64
import logging
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Optional, Self, Union
from uuid import UUID

from bubus import EventBus
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr
from uuid_extensions import uuid7str

from browser_use.browser.events_firefox import (
    AgentFocusChangedEvent,
    BrowserConnectedEvent,
    BrowserErrorEvent,
    BrowserLaunchEvent,
    BrowserLaunchResult,
    BrowserStartEvent,
    BrowserStateRequestEvent,
    BrowserStopEvent,
    BrowserStoppedEvent,
    CloseTabEvent,
    FileDownloadedEvent,
    NavigateToUrlEvent,
    NavigationCompleteEvent,
    NavigationStartedEvent,
    SwitchTabEvent,
    TabClosedEvent,
    TabCreatedEvent,
    TargetID,
)
from browser_use.browser.prism_bridge import get_prism_bridge_js
from browser_use.browser.profile import BrowserProfile, BrowserType, ProxySettings
from browser_use.browser.views import BrowserStateSummary, TabInfo
from browser_use.dom.views import DOMRect, EnhancedDOMTreeNode, TargetInfo
from browser_use.utils import create_task_with_error_handling, is_new_tab_page

if TYPE_CHECKING:
    from playwright.async_api import Browser as PlaywrightBrowser
    from playwright.async_api import BrowserContext, Page, Playwright
    from browser_use.actor.page import Page as ActorPage
    from browser_use.browser.demo_mode import DemoMode

logger = logging.getLogger(__name__)

DEFAULT_BROWSER_PROFILE = BrowserProfile()

_LOGGED_UNIQUE_SESSION_IDS = set()
red = '\033[91m'
reset = '\033[0m'


class FirefoxTarget(BaseModel):
    """Browser target (page) for Firefox - replaces CDP Target."""

    model_config = ConfigDict(arbitrary_types_allowed=True, revalidate_instances='never')

    target_id: str  # Unique identifier for the page/tab
    target_type: str = 'page'  # 'page', 'background_page', etc.
    url: str = 'about:blank'
    title: str = 'Unknown title'


class FirefoxPage(BaseModel):
    """Wrapper around Playwright page for Firefox - replaces CDPSession."""

    model_config = ConfigDict(arbitrary_types_allowed=True, revalidate_instances='never')

    page: Any  # Playwright Page object
    target_id: str
    context: Any = None  # BrowserContext

    # Lifecycle monitoring
    _lifecycle_events: list[dict] = PrivateAttr(default_factory=list)
    _lifecycle_lock: asyncio.Lock = PrivateAttr(default_factory=asyncio.Lock)


class BrowserSession(BaseModel):
    """
    Firefox-native browser session using Playwright.

    This is a complete rewrite without any CDP dependencies.
    Uses Playwright's Firefox implementation with WebDriver BiDi.
    """

    model_config = ConfigDict(
        arbitrary_types_allowed=True,
        validate_assignment=True,
        extra='forbid',
        revalidate_instances='never',
    )

    def __init__(
        self,
        # Core configuration
        id: str | None = None,
        browser_profile: BrowserProfile | None = None,
        # Firefox-specific settings
        headless: bool | None = None,
        user_data_dir: str | Path | None = None,
        executable_path: str | Path | None = None,
        args: list[str] | None = None,
        downloads_path: str | Path | None = None,
        # Common settings
        headers: dict[str, str] | None = None,
        allowed_domains: list[str] | None = None,
        prohibited_domains: list[str] | None = None,
        keep_alive: bool | None = None,
        minimum_wait_page_load_time: float | None = None,
        wait_for_network_idle_page_load_time: float | None = None,
        wait_between_actions: float | None = None,
        auto_download_pdfs: bool | None = None,
        # Context settings
        viewport: dict | None = None,
        window_size: dict | None = None,
        user_agent: str | None = None,
        proxy: ProxySettings | None = None,
        # DOM settings
        highlight_elements: bool | None = None,
        paint_order_filtering: bool | None = None,
        cross_origin_iframes: bool | None = None,
        max_iframes: int | None = None,
        max_iframe_depth: int | None = None,
        # Recording
        record_video_dir: str | Path | None = None,
        record_video_framerate: int | None = None,
        record_video_size: dict | None = None,
        # Permissions
        permissions: list[str] | None = None,
        **kwargs  # Accept but ignore CDP-specific params
    ):
        # Build profile kwargs from non-None values
        profile_kwargs = {}
        local_vars = locals()
        
        for key in [
            'headless', 'user_data_dir', 'executable_path', 'args', 'downloads_path',
            'headers', 'allowed_domains', 'prohibited_domains', 'keep_alive',
            'minimum_wait_page_load_time', 'wait_for_network_idle_page_load_time',
            'wait_between_actions', 'auto_download_pdfs', 'viewport', 'window_size',
            'user_agent', 'proxy', 'highlight_elements', 'paint_order_filtering',
            'cross_origin_iframes', 'max_iframes', 'max_iframe_depth',
            'record_video_dir', 'record_video_framerate', 'record_video_size', 'permissions'
        ]:
            if local_vars.get(key) is not None:
                profile_kwargs[key] = local_vars[key]

        # Force Firefox-only settings
        profile_kwargs['is_local'] = True
        profile_kwargs['browser_type'] = BrowserType.FIREFOX

        # Create browser profile
        if browser_profile is not None:
            merged_kwargs = {**browser_profile.model_dump(exclude_unset=True), **profile_kwargs}
            resolved_browser_profile = BrowserProfile(**merged_kwargs)
        else:
            resolved_browser_profile = BrowserProfile(**profile_kwargs)

        # Initialize the Pydantic model
        super().__init__(
            id=id or str(uuid7str()),
            browser_profile=resolved_browser_profile,
        )

    # Session configuration
    id: str = Field(default_factory=lambda: str(uuid7str()), description='Unique identifier for this browser session')
    browser_profile: BrowserProfile = Field(
        default_factory=lambda: DEFAULT_BROWSER_PROFILE,
        description='BrowserProfile options for Firefox'
    )

    # LLM screenshot resizing configuration
    llm_screenshot_size: tuple[int, int] | None = Field(default=None)
    _original_viewport_size: tuple[int, int] | None = PrivateAttr(default=None)

    # Main shared event bus
    event_bus: EventBus = Field(default_factory=EventBus)

    # Agent focus
    agent_focus_target_id: str | None = None

    # Playwright state (replaces CDP state)
    _playwright: Any = PrivateAttr(default=None)  # Playwright instance
    _browser: Any = PrivateAttr(default=None)  # Browser instance
    _context: Any = PrivateAttr(default=None)  # BrowserContext
    _pages: dict[str, Any] = PrivateAttr(default_factory=dict)  # target_id -> Page mapping
    _targets: dict[str, FirefoxTarget] = PrivateAttr(default_factory=dict)
    _connection_lock: Any = PrivateAttr(default=None)

    # Cached state
    _cached_browser_state_summary: Any = PrivateAttr(default=None)
    _cached_selector_map: dict[int, EnhancedDOMTreeNode] = PrivateAttr(default_factory=dict)
    _downloaded_files: list[str] = PrivateAttr(default_factory=list)
    _closed_popup_messages: list[str] = PrivateAttr(default_factory=list)

    # Demo mode
    _demo_mode: 'DemoMode | None' = PrivateAttr(default=None)
    _logger: Any = PrivateAttr(default=None)

    @property
    def logger(self) -> Any:
        """Get instance-specific logger."""
        return logging.getLogger(f'browser_use.{self}')

    @cached_property
    def _id_for_logs(self) -> str:
        """Get human-friendly identifier for logs."""
        return self.id[-4:]

    @property
    def _tab_id_for_logs(self) -> str:
        return self.agent_focus_target_id[-2:] if self.agent_focus_target_id else f'{red}--{reset}'

    def __repr__(self) -> str:
        return f'BrowserSession🦊 {self._id_for_logs} 🅣 {self._tab_id_for_logs}'

    def __str__(self) -> str:
        return f'BrowserSession🦊 {self._id_for_logs} 🅣 {self._tab_id_for_logs}'

    @property
    def is_local(self) -> bool:
        """Firefox sessions are always local."""
        return True

    @property
    def cdp_url(self) -> str | None:
        """CDP URL - not used for Firefox. Returns None for compatibility."""
        return None

    @property
    def demo_mode(self) -> 'DemoMode | None':
        """Lazy init demo mode helper when enabled."""
        if not self.browser_profile.demo_mode:
            return None
        if self._demo_mode is None:
            from browser_use.browser.demo_mode import DemoMode
            self._demo_mode = DemoMode(self)  # type: ignore[arg-type]
        return self._demo_mode

    async def reset(self) -> None:
        """Clear all cached state and close browser."""
        self.logger.debug('🔄 Resetting Firefox browser session')

        # Close all pages
        for target_id, page in list(self._pages.items()):
            try:
                await page.close()
            except Exception as e:
                self.logger.debug(f'Error closing page {target_id}: {e}')

        self._pages.clear()
        self._targets.clear()

        # Close context and browser
        if self._context:
            try:
                await self._context.close()
            except Exception as e:
                self.logger.debug(f'Error closing context: {e}')
            self._context = None

        if self._browser:
            try:
                await self._browser.close()
            except Exception as e:
                self.logger.debug(f'Error closing browser: {e}')
            self._browser = None

        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception as e:
                self.logger.debug(f'Error stopping playwright: {e}')
            self._playwright = None

        # Reset cached state
        self._cached_browser_state_summary = None
        self._cached_selector_map.clear()
        self._downloaded_files.clear()
        self.agent_focus_target_id = None

        if self._demo_mode:
            self._demo_mode.reset()
            self._demo_mode = None

        self.logger.info('✅ Firefox browser session reset complete')

    def model_post_init(self, __context) -> None:
        """Register event handlers after model initialization."""
        self._connection_lock = asyncio.Lock()

        # Register event handlers
        from browser_use.browser.watchdog_base import BaseWatchdog

        BaseWatchdog.attach_handler_to_session(self, BrowserStartEvent, self.on_BrowserStartEvent)
        BaseWatchdog.attach_handler_to_session(self, BrowserStopEvent, self.on_BrowserStopEvent)
        BaseWatchdog.attach_handler_to_session(self, NavigateToUrlEvent, self.on_NavigateToUrlEvent)
        BaseWatchdog.attach_handler_to_session(self, SwitchTabEvent, self.on_SwitchTabEvent)
        BaseWatchdog.attach_handler_to_session(self, TabCreatedEvent, self.on_TabCreatedEvent)
        BaseWatchdog.attach_handler_to_session(self, TabClosedEvent, self.on_TabClosedEvent)
        BaseWatchdog.attach_handler_to_session(self, AgentFocusChangedEvent, self.on_AgentFocusChangedEvent)
        BaseWatchdog.attach_handler_to_session(self, FileDownloadedEvent, self.on_FileDownloadedEvent)
        BaseWatchdog.attach_handler_to_session(self, CloseTabEvent, self.on_CloseTabEvent)
        
        # Set up Firefox action watchdog for click, type, scroll, etc.
        from browser_use.browser.watchdogs.firefox_action_watchdog import FirefoxActionWatchdog
        self._action_watchdog = FirefoxActionWatchdog(event_bus=self.event_bus, browser_session=self)
        self._action_watchdog.attach_to_session()

    # =========================================================================
    # Browser Lifecycle
    # =========================================================================

    async def start(self) -> None:
        """Start the Firefox browser session."""
        start_event = self.event_bus.dispatch(BrowserStartEvent())
        await start_event
        await start_event.event_result(raise_if_any=True, raise_if_none=False)

    async def stop(self) -> None:
        """Stop the browser session gracefully."""
        self.logger.debug('⏸️  stop() called - stopping Firefox browser gracefully')
        await self.event_bus.dispatch(BrowserStopEvent(force=False))
        await self.event_bus.stop(clear=True, timeout=5)
        await self.reset()
        self.event_bus = EventBus()

    async def kill(self) -> None:
        """Kill the browser session and reset all state."""
        self.logger.debug('🛑 kill() called - stopping Firefox browser with force=True')
        await self.event_bus.dispatch(BrowserStopEvent(force=True))
        await self.event_bus.stop(clear=True, timeout=5)
        await self.reset()
        self.event_bus = EventBus()

    # =========================================================================
    # Event Handlers
    # =========================================================================

    async def on_BrowserStartEvent(self, event: BrowserStartEvent) -> None:
        """Handle browser start event - launch Firefox."""
        async with self._connection_lock:
            if self._browser is not None:
                self.logger.info('🦊 Firefox already connected')
                return

            self.logger.info('🦊 Starting Firefox browser via Playwright')

            try:
                from playwright.async_api import async_playwright

                self._playwright = await async_playwright().start()

                # Build launch options
                launch_opts: dict[str, Any] = {
                    'headless': self.browser_profile.headless if self.browser_profile.headless is not None else False,
                }

                if self.browser_profile.executable_path:
                    launch_opts['executable_path'] = str(self.browser_profile.executable_path)

                if self.browser_profile.args:
                    launch_opts['args'] = list(self.browser_profile.args)

                # Launch Firefox
                self._browser = await self._playwright.firefox.launch(**launch_opts)

                # Create browser context
                context_opts: dict[str, Any] = {}
                
                # Convert ViewportSize to dict if needed
                if self.browser_profile.viewport:
                    viewport = self.browser_profile.viewport
                    if hasattr(viewport, 'model_dump'):
                        context_opts['viewport'] = viewport.model_dump()
                    elif hasattr(viewport, 'width') and hasattr(viewport, 'height'):
                        context_opts['viewport'] = {'width': viewport.width, 'height': viewport.height}
                    else:
                        context_opts['viewport'] = dict(viewport) if isinstance(viewport, dict) else viewport
                elif self.browser_profile.window_size:
                    window_size = self.browser_profile.window_size
                    if hasattr(window_size, 'model_dump'):
                        context_opts['viewport'] = window_size.model_dump()
                    elif hasattr(window_size, 'width') and hasattr(window_size, 'height'):
                        context_opts['viewport'] = {'width': window_size.width, 'height': window_size.height}
                    else:
                        context_opts['viewport'] = dict(window_size) if isinstance(window_size, dict) else window_size

                if self.browser_profile.user_agent:
                    context_opts['user_agent'] = self.browser_profile.user_agent

                if self.browser_profile.downloads_path:
                    context_opts['accept_downloads'] = True

                if self.browser_profile.record_video_dir:
                    context_opts['record_video_dir'] = str(self.browser_profile.record_video_dir)
                    if self.browser_profile.record_video_size:
                        video_size = self.browser_profile.record_video_size
                        if hasattr(video_size, 'model_dump'):
                            context_opts['record_video_size'] = video_size.model_dump()
                        else:
                            context_opts['record_video_size'] = dict(video_size) if isinstance(video_size, dict) else video_size

                if self.browser_profile.proxy:
                    proxy_dict: dict[str, Any] = {
                        'server': self.browser_profile.proxy.server,
                    }
                    if self.browser_profile.proxy.username:
                        proxy_dict['username'] = self.browser_profile.proxy.username
                    if self.browser_profile.proxy.password:
                        proxy_dict['password'] = self.browser_profile.proxy.password
                    if self.browser_profile.proxy.bypass:
                        proxy_dict['bypass'] = self.browser_profile.proxy.bypass
                    context_opts['proxy'] = proxy_dict

                self._context = await self._browser.new_context(**context_opts)

                # Create initial page
                page = await self._context.new_page()
                target_id = f'firefox_page_{len(self._pages)}'
                
                self._pages[target_id] = page
                self._targets[target_id] = FirefoxTarget(
                    target_id=target_id,
                    target_type='page',
                    url=page.url,
                    title='New Tab'
                )

                self.agent_focus_target_id = target_id

                # Set up page event handlers
                self._setup_page_handlers(page, target_id)

                self.logger.info(f'🦊 Firefox browser started (target: {target_id})')

                # Dispatch connected event
                self.event_bus.dispatch(BrowserConnectedEvent(cdp_url='firefox://bidi'))

            except Exception as e:
                self.logger.error(f'Failed to start Firefox: {e}')
                self.event_bus.dispatch(BrowserErrorEvent(error=str(e)))
                raise

    def _setup_page_handlers(self, page: Any, target_id: str) -> None:
        """Set up event handlers for a page."""
        
        async def on_load():
            # Check if page is still valid and target exists
            if target_id not in self._targets:
                return
            try:
                if page.is_closed():
                    return
                self._targets[target_id].url = page.url
                self._targets[target_id].title = await page.title() or 'Unknown'
                
                # Inject Prism bridge on every page load
                await self._inject_prism_bridge(page)
            except Exception:
                pass  # Page might be closed during title fetch

        async def on_close():
            if target_id in self._pages:
                del self._pages[target_id]
            if target_id in self._targets:
                del self._targets[target_id]
            self.event_bus.dispatch(TabClosedEvent(target_id=target_id))

        page.on('load', lambda: asyncio.create_task(on_load()))
        page.on('close', lambda: asyncio.create_task(on_close()))

        # Handle downloads
        downloads_path = self.browser_profile.downloads_path
        if downloads_path:
            async def on_download(download):
                suggested_filename = download.suggested_filename
                download_dir = Path(str(downloads_path))
                download_path_file = download_dir / suggested_filename
                await download.save_as(download_path_file)
                self._downloaded_files.append(str(download_path_file))
                self.event_bus.dispatch(FileDownloadedEvent(file_path=str(download_path_file)))

            page.on('download', lambda d: asyncio.create_task(on_download(d)))

    async def _inject_prism_bridge(self, page: Any) -> None:
        """Inject the Prism JavaScript bridge into a page."""
        try:
            await page.evaluate(get_prism_bridge_js())
            self.logger.debug('🔮 Prism bridge injected')
        except Exception as e:
            self.logger.debug(f'Failed to inject Prism bridge: {e}')

    async def on_BrowserStopEvent(self, event: BrowserStopEvent) -> None:
        """Handle browser stop event."""
        self.logger.debug(f'Received BrowserStopEvent (force={event.force})')
        
        if event.force:
            await self.reset()
        else:
            # Just disconnect, don't close browser if keep_alive
            if not self.browser_profile.keep_alive:
                await self.reset()

        self.event_bus.dispatch(BrowserStoppedEvent())

    async def on_NavigateToUrlEvent(self, event: NavigateToUrlEvent) -> None:
        """Handle navigation event."""
        page = self.get_current_page()
        if not page:
            self.logger.error('No page available for navigation')
            return

        self.event_bus.dispatch(NavigationStartedEvent(url=event.url))

        try:
            # Navigate using Playwright
            wait_until = event.wait_until or 'load'
            timeout = event.timeout_ms or 30000

            await page.goto(
                event.url,
                wait_until=wait_until,
                timeout=timeout
            )

            # Update target info
            if self.agent_focus_target_id and self.agent_focus_target_id in self._targets:
                self._targets[self.agent_focus_target_id].url = page.url
                self._targets[self.agent_focus_target_id].title = await page.title() or 'Unknown'

            self.event_bus.dispatch(NavigationCompleteEvent(
                url=page.url,
                target_id=self.agent_focus_target_id
            ))

        except Exception as e:
            self.logger.error(f'Navigation failed: {e}')
            raise

    async def on_SwitchTabEvent(self, event: SwitchTabEvent) -> None:
        """Handle tab switch event."""
        target_id = event.target_id
        if target_id not in self._pages:
            self.logger.error(f'Tab {target_id} not found')
            return

        self.agent_focus_target_id = target_id
        self.event_bus.dispatch(AgentFocusChangedEvent(target_id=target_id))

    async def on_TabCreatedEvent(self, event: TabCreatedEvent) -> None:
        """Handle new tab creation."""
        if not self._context:
            self.logger.error('No browser context available')
            return

        page = await self._context.new_page()
        target_id = f'firefox_page_{len(self._pages)}'
        
        self._pages[target_id] = page
        self._targets[target_id] = FirefoxTarget(
            target_id=target_id,
            target_type='page',
            url=page.url,
            title='New Tab'
        )

        self._setup_page_handlers(page, target_id)

        if event.focus:
            self.agent_focus_target_id = target_id
            self.event_bus.dispatch(AgentFocusChangedEvent(target_id=target_id))

    async def on_TabClosedEvent(self, event: TabClosedEvent) -> None:
        """Handle tab closed event."""
        target_id = event.target_id
        if target_id in self._pages:
            try:
                await self._pages[target_id].close()
            except Exception:
                pass
            del self._pages[target_id]
        
        if target_id in self._targets:
            del self._targets[target_id]

        # Switch focus if necessary
        if self.agent_focus_target_id == target_id:
            remaining_targets = list(self._pages.keys())
            if remaining_targets:
                self.agent_focus_target_id = remaining_targets[0]
                self.event_bus.dispatch(AgentFocusChangedEvent(target_id=self.agent_focus_target_id))
            else:
                self.agent_focus_target_id = None

    async def on_AgentFocusChangedEvent(self, event: AgentFocusChangedEvent) -> None:
        """Handle agent focus change."""
        self.agent_focus_target_id = event.target_id

    async def on_FileDownloadedEvent(self, event: FileDownloadedEvent) -> None:
        """Handle file downloaded event."""
        self._downloaded_files.append(event.file_path)

    async def on_CloseTabEvent(self, event: CloseTabEvent) -> None:
        """Handle close tab event."""
        target_id = event.target_id or self.agent_focus_target_id
        if target_id and target_id in self._pages:
            await self.on_TabClosedEvent(TabClosedEvent(target_id=target_id))

    # =========================================================================
    # Page Access
    # =========================================================================

    def get_current_page(self) -> Optional[Any]:
        """Get the currently focused Playwright page."""
        if self.agent_focus_target_id and self.agent_focus_target_id in self._pages:
            return self._pages[self.agent_focus_target_id]
        if self._pages:
            return list(self._pages.values())[0]
        return None

    def get_page(self, target_id: str) -> Optional[Any]:
        """Get a specific page by target ID."""
        return self._pages.get(target_id)

    def get_all_targets(self) -> list[FirefoxTarget]:
        """Get all browser targets."""
        return list(self._targets.values())

    def get_target_info(self, target_id: str) -> Optional[FirefoxTarget]:
        """Get info for a specific target."""
        return self._targets.get(target_id)

    # =========================================================================
    # Browser Actions (using Playwright)
    # =========================================================================

    async def evaluate_js(self, script: str, target_id: str | None = None) -> Any:
        """Execute JavaScript on a page."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        return await page.evaluate(script)

    async def screenshot(self, target_id: str | None = None, full_page: bool = False) -> bytes:
        """Take a screenshot of a page."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        return await page.screenshot(full_page=full_page)

    async def screenshot_base64(self, target_id: str | None = None, full_page: bool = False) -> str:
        """Take a screenshot and return as base64."""
        screenshot_bytes = await self.screenshot(target_id, full_page)
        return base64.b64encode(screenshot_bytes).decode('utf-8')

    async def click(self, selector: str, target_id: str | None = None) -> None:
        """Click an element."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        await page.click(selector)

    async def type_text(self, selector: str, text: str, target_id: str | None = None) -> None:
        """Type text into an element."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        await page.fill(selector, text)

    async def press_key(self, key: str, target_id: str | None = None) -> None:
        """Press a keyboard key."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        await page.keyboard.press(key)

    async def scroll(self, delta_x: int = 0, delta_y: int = 0, target_id: str | None = None) -> None:
        """Scroll the page."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        await page.evaluate(f'window.scrollBy({delta_x}, {delta_y})')

    async def wait_for_selector(self, selector: str, timeout_ms: int = 30000, target_id: str | None = None) -> Any:
        """Wait for an element to appear."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        return await page.wait_for_selector(selector, timeout=timeout_ms)

    async def wait_for_navigation(self, timeout_ms: int = 30000, target_id: str | None = None) -> None:
        """Wait for navigation to complete."""
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            raise ValueError('No page available')
        await page.wait_for_load_state('load', timeout=timeout_ms)

    async def get_prism_dom_summary(self, target_id: str | None = None) -> dict:
        """Get comprehensive DOM summary via Prism bridge.
        
        Returns a dict with:
        - url: Current page URL
        - title: Page title
        - buttons: List of visible buttons
        - links: List of visible links with href
        - inputs: List of input fields
        - forms: List of forms
        - ariaLabels: Elements with aria-label
        - headings: Page headings (h1, h2, h3)
        - images: Images with alt text
        - interactiveElements: All interactive elements with indices
        - pageState: Page state indicators (loading, alerts, cart, etc.)
        """
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            return {'error': 'No page available'}
        
        try:
            # Ensure Prism bridge is injected
            await self._inject_prism_bridge(page)
            
            # Get DOM summary
            return await page.evaluate('''() => {
                if (window.prism && window.prism.getDOMSummary) {
                    return window.prism.getDOMSummary();
                }
                return { error: 'Prism bridge not available' };
            }''')
        except Exception as e:
            return {'error': str(e)}

    async def execute_prism_action(self, action: dict, target_id: str | None = None) -> dict:
        """Execute an action via Prism bridge.
        
        Args:
            action: Dict with 'type' and action-specific params
                - type: 'click', 'type', 'search', 'scroll', 'navigate', 'press', 'wait'
                - For click: selector or index
                - For type: selector/index and text
                - For search: query
                - For scroll: direction, amount
                - For navigate: url
                - For press: key
                - For wait: seconds
        
        Returns:
            Dict with success status and action result
        """
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            return {'success': False, 'error': 'No page available'}
        
        try:
            # Ensure Prism bridge is injected
            await self._inject_prism_bridge(page)
            
            # Execute action via Prism
            import json
            action_json = json.dumps(action)
            return await page.evaluate(f'''async () => {{
                if (window.prism && window.prism.execute) {{
                    return await window.prism.execute({action_json});
                }}
                return {{ success: false, error: 'Prism bridge not available' }};
            }}''')
        except Exception as e:
            return {'success': False, 'error': str(e)}

    async def check_success_signals(self, target_id: str | None = None) -> dict:
        """Check for success/error signals on the page via Prism.
        
        Returns:
            Dict with boolean flags:
            - addedToCart: Item was added to cart
            - searchResultsLoaded: Search results are displayed
            - navigationComplete: Page finished loading
            - errorPresent: Error message visible
            - confirmationPresent: Success/confirmation message visible
        """
        page = self.get_page(target_id) if target_id else self.get_current_page()
        if not page:
            return {'error': 'No page available'}
        
        try:
            await self._inject_prism_bridge(page)
            return await page.evaluate('''() => {
                if (window.prism && window.prism.checkSuccessSignals) {
                    return window.prism.checkSuccessSignals();
                }
                return { error: 'Prism bridge not available' };
            }''')
        except Exception as e:
            return {'error': str(e)}

    # =========================================================================
    # Browser State
    # =========================================================================

    async def get_browser_state_summary(
        self,
        include_screenshot: bool = True,
        cached: bool = False,
        include_recent_events: bool = False,
    ) -> BrowserStateSummary:
        """Get current browser state summary - Firefox implementation."""
        from browser_use.dom.views import SerializedDOMState
        from browser_use.dom.service import DomService
        
        # Check cached state first
        if cached and self._cached_browser_state_summary is not None and self._cached_browser_state_summary.dom_state:
            selector_map = self._cached_browser_state_summary.dom_state.selector_map
            if include_screenshot and not self._cached_browser_state_summary.screenshot:
                pass  # Fall through to fetch fresh
            elif selector_map and len(selector_map) > 0:
                self.logger.debug('🔄 Using pre-cached browser state summary')
                return self._cached_browser_state_summary
        
        page = self.get_current_page()
        
        if not page:
            empty_dom_state = SerializedDOMState(_root=None, selector_map={})
            return BrowserStateSummary(
                dom_state=empty_dom_state,
                url='about:blank',
                title='No page',
                tabs=[],
            )
        
        # Get screenshot if requested
        screenshot = None
        if include_screenshot:
            try:
                screenshot = await self.screenshot_base64()
            except Exception as e:
                self.logger.debug(f'Failed to take screenshot: {e}')
        
        # Try to get DOM state using DomService
        try:
            dom_service = DomService(
                browser_session=self,
                logger=self.logger,
                cross_origin_iframes=self.browser_profile.cross_origin_iframes or False,
                paint_order_filtering=self.browser_profile.paint_order_filtering if self.browser_profile.paint_order_filtering is not None else True,
                max_iframes=self.browser_profile.max_iframes or 100,
                max_iframe_depth=self.browser_profile.max_iframe_depth or 5,
            )
            # Note: DomService.get_serialized_dom_state() uses CDP internally
            # For now, create a minimal DOM state from Playwright
            dom_state = await self._get_firefox_dom_state(page)
        except Exception as e:
            self.logger.debug(f'Failed to get DOM state: {e}')
            dom_state = SerializedDOMState(_root=None, selector_map={})
        
        # Update selector map cache
        if dom_state and dom_state.selector_map:
            self._cached_selector_map = dom_state.selector_map

        # Get tab info
        tabs = []
        for target_id, target in self._targets.items():
            tabs.append(TabInfo(
                target_id=target_id,
                url=target.url,
                title=target.title,
            ))
        
        result = BrowserStateSummary(
            dom_state=dom_state,
            url=page.url,
            title=await page.title() or 'Unknown',
            tabs=tabs,
            screenshot=screenshot,
        )
        
        # Cache the result
        self._cached_browser_state_summary = result
        return result

    async def _get_firefox_dom_state(self, page: Any) -> 'SerializedDOMState':
        """Get DOM state using Prism bridge for enhanced element detection."""
        from browser_use.dom.views import (
            SerializedDOMState, EnhancedDOMTreeNode, SimplifiedNode,
            NodeType, DOMRect, EnhancedAXNode, EnhancedSnapshotNode
        )
        
        selector_map: dict[int, EnhancedDOMTreeNode] = {}
        
        try:
            # Ensure Prism bridge is injected
            await self._inject_prism_bridge(page)
            
            # Use Prism bridge to get interactive elements (indices start from 1)
            elements_data = await page.evaluate('''() => {
                if (window.prism && window.prism._getInteractiveElements) {
                    return window.prism._getInteractiveElements();
                }
                return [];
            }''')
            
            if elements_data:
                self.logger.debug(f'� Prism DOM: Found {len(elements_data)} interactive elements')
                
                # Convert to EnhancedDOMTreeNode format
                for elem in elements_data:
                    node_id = elem['index']  # Already starts from 1
                    bounds = elem.get('bounds', {})
                    
                    position = DOMRect(
                        x=bounds.get('x', 0),
                        y=bounds.get('y', 0),
                        width=bounds.get('width', 0),
                        height=bounds.get('height', 0),
                    )
                    
                    # Build attributes dict
                    attrs = {}
                    if elem.get('role'): attrs['role'] = elem['role']
                    if elem.get('type'): attrs['type'] = elem['type']
                    if elem.get('name'): attrs['name'] = elem['name']
                    if elem.get('id'): attrs['id'] = elem['id']
                    if elem.get('href'): attrs['href'] = elem['href']
                    if elem.get('ariaLabel'): attrs['aria-label'] = elem['ariaLabel']
                    
                    # Create AX node with text
                    ax = EnhancedAXNode(
                        ax_node_id=str(node_id),
                        ignored=False,
                        role=elem.get('role') or elem.get('tagName', 'generic'),
                        name=elem.get('text', ''),
                        description=None,
                        properties=None,
                        child_ids=None,
                    )
                    
                    node = EnhancedDOMTreeNode(
                        node_id=node_id,
                        backend_node_id=node_id,
                        node_type=NodeType.ELEMENT_NODE,
                        node_name=elem.get('tagName', 'div').upper(),
                        node_value=elem.get('text', ''),
                        attributes=attrs,
                        is_scrollable=None,
                        is_visible=True,
                        absolute_position=position,
                        target_id=self.agent_focus_target_id or '',
                        frame_id=None,
                        session_id=None,
                        content_document=None,
                        shadow_root_type=None,
                        shadow_roots=None,
                        parent_node=None,
                        children_nodes=None,
                        ax_node=ax,
                        snapshot_node=None,
                    )
                    
                    selector_map[node_id] = node
                
                # Create root node
                if selector_map:
                    root_node = EnhancedDOMTreeNode(
                        node_id=-1,
                        backend_node_id=-1,
                        node_type=NodeType.DOCUMENT_NODE,
                        node_name='#document',
                        node_value='',
                        attributes={},
                        is_scrollable=None,
                        is_visible=True,
                        absolute_position=None,
                        target_id=self.agent_focus_target_id or '',
                        frame_id=None,
                        session_id=None,
                        content_document=None,
                        shadow_root_type=None,
                        shadow_roots=None,
                        parent_node=None,
                        children_nodes=list(selector_map.values()),
                        ax_node=None,
                        snapshot_node=None,
                    )
                    
                    root_simplified = SimplifiedNode(
                        original_node=root_node,
                        children=[SimplifiedNode(original_node=n, children=[], is_interactive=True) for n in selector_map.values()],
                        should_display=True,
                        is_interactive=False,
                    )
                    
                    return SerializedDOMState(_root=root_simplified, selector_map=selector_map)
            
        except Exception as e:
            self.logger.warning(f'Failed to get DOM elements via Prism: {e}')
        
        # Fallback to accessibility tree if Prism extraction fails
        try:
            ax_tree = await page.accessibility.snapshot(interesting_only=False)
            if ax_tree:
                return await self._process_ax_tree_fallback(ax_tree)
        except Exception as e:
            self.logger.debug(f'Accessibility tree fallback also failed: {e}')
        
        return SerializedDOMState(_root=None, selector_map={})

    async def _process_ax_tree_fallback(self, ax_tree: dict) -> 'SerializedDOMState':
        """Fallback method using accessibility tree."""
        from browser_use.dom.views import (
            SerializedDOMState, EnhancedDOMTreeNode, SimplifiedNode,
            NodeType, DOMRect, EnhancedAXNode
        )
        
        selector_map: dict[int, EnhancedDOMTreeNode] = {}
        index = [0]
        
        def process_ax_node(ax_node: dict, parent=None):
            if not ax_node:
                return None, None
            
            role = ax_node.get('role', 'generic')
            name = ax_node.get('name', '')
            
            is_interactive = role in [
                'button', 'link', 'textbox', 'checkbox', 'radio',
                'combobox', 'menuitem', 'tab', 'slider', 'spinbutton',
                'searchbox', 'switch', 'listitem', 'treeitem', 'option'
            ]
            
            node_id = index[0]
            
            ax = EnhancedAXNode(
                ax_node_id=str(node_id),
                ignored=False,
                role=role,
                name=name,
                description=None,
                properties=None,
                child_ids=None,
            )
            
            node = EnhancedDOMTreeNode(
                node_id=node_id,
                backend_node_id=node_id,
                node_type=NodeType.ELEMENT_NODE,
                node_name=role.upper() if role else 'DIV',
                node_value=name,
                attributes={'role': role, 'name': name} if role or name else {},
                is_scrollable=None,
                is_visible=True,
                absolute_position=None,
                target_id=self.agent_focus_target_id or '',
                frame_id=None,
                session_id=None,
                content_document=None,
                shadow_root_type=None,
                shadow_roots=None,
                parent_node=parent,
                children_nodes=None,
                ax_node=ax,
                snapshot_node=None,
            )
            
            if is_interactive or name:
                selector_map[node_id] = node
            
            index[0] += 1
            
            children_data = ax_node.get('children', [])
            simplified_children = []
            if children_data:
                children = []
                for child_data in children_data:
                    child, simplified_child = process_ax_node(child_data, node)
                    if child:
                        children.append(child)
                    if simplified_child:
                        simplified_children.append(simplified_child)
                node.children_nodes = children if children else None
            
            simplified = SimplifiedNode(
                original_node=node,
                children=simplified_children,
                should_display=True,
                is_interactive=is_interactive,
            )
            
            return node, simplified
        
        root_node, root_simplified = process_ax_node(ax_tree)
        return SerializedDOMState(_root=root_simplified, selector_map=selector_map)

    async def get_browser_state(self) -> BrowserStateSummary:
        """Get current browser state summary."""
        from browser_use.dom.views import SerializedDOMState
        
        page = self.get_current_page()
        
        # Create empty DOM state for now (will be populated by DOM service)
        empty_dom_state = SerializedDOMState(
            _root=None,
            selector_map={}
        )
        
        if not page:
            return BrowserStateSummary(
                dom_state=empty_dom_state,
                url='about:blank',
                title='No page',
                tabs=[],
            )

        # Get tab info
        tabs = []
        for target_id, target in self._targets.items():
            tabs.append(TabInfo(
                target_id=target_id,
                url=target.url,
                title=target.title,
            ))

        return BrowserStateSummary(
            dom_state=empty_dom_state,
            url=page.url,
            title=await page.title() or 'Unknown',
            tabs=tabs,
        )

    @property
    def downloaded_files(self) -> list[str]:
        """Get list of downloaded files."""
        return self._downloaded_files.copy()

    @property
    def closed_popup_messages(self) -> list[str]:
        """Get messages from auto-closed popups."""
        return self._closed_popup_messages.copy()

    # =========================================================================
    # Methods required by tools/service.py
    # =========================================================================

    async def get_selector_map(self) -> dict[int, EnhancedDOMTreeNode]:
        """Get the selector map from cached browser state."""
        return self._cached_selector_map.copy()

    def update_selector_map(self, selector_map: dict[int, EnhancedDOMTreeNode]) -> None:
        """Update the cached selector map."""
        self._cached_selector_map = selector_map

    async def get_element_by_index(self, index: int) -> EnhancedDOMTreeNode | None:
        """Get an element from the selector map by index."""
        return self._cached_selector_map.get(index)

    def is_file_input(self, node: EnhancedDOMTreeNode) -> bool:
        """Check if a node is a file input element."""
        if not node:
            return False
        tag_name = getattr(node, 'tag_name', '') or ''
        input_type = ''
        if hasattr(node, 'attributes') and node.attributes:
            input_type = node.attributes.get('type', '')
        return tag_name.lower() == 'input' and input_type.lower() == 'file'

    async def highlight_interaction_element(self, node: EnhancedDOMTreeNode | None) -> None:
        """Highlight an element during demo mode."""
        if not node or not self.demo_mode:
            return
        
        page = self.get_current_page()
        if not page:
            return

        try:
            # Get element coordinates from node's absolute_position
            if node.absolute_position:
                pos = node.absolute_position
                center_x = pos.x + pos.width / 2 if pos.width else pos.x
                center_y = pos.y + pos.height / 2 if pos.height else pos.y
                
                # For Firefox demo mode, we'd need to inject JS overlay
                # For now, just log the action
                self.logger.debug(f'Would highlight element at ({center_x}, {center_y})')
        except Exception as e:
            self.logger.debug(f'Failed to highlight element: {e}')

    async def highlight_coordinate_click(self, x: float, y: float) -> None:
        """Highlight a coordinate click during demo mode."""
        if not self.demo_mode:
            return
        
        try:
            # For Firefox demo mode, we'd need to inject JS overlay
            # For now, just log the action
            self.logger.debug(f'Would highlight click at ({x}, {y})')
        except Exception as e:
            self.logger.debug(f'Failed to highlight coordinate click: {e}')

    async def get_locate_element(self, selector: str, timeout_ms: int = 5000) -> Any:
        """Locate an element by selector."""
        page = self.get_current_page()
        if not page:
            return None
        
        try:
            element = await page.wait_for_selector(selector, timeout=timeout_ms)
            return element
        except Exception:
            return None

    async def get_element_bounding_box(self, node: EnhancedDOMTreeNode) -> dict | None:
        """Get bounding box for an element."""
        if not node:
            return None
        
        # Try to get from absolute_position
        if node.absolute_position:
            pos = node.absolute_position
            return {
                'x': pos.x,
                'y': pos.y,
                'width': pos.width or 0,
                'height': pos.height or 0,
                'center_x': pos.x + (pos.width or 0) / 2,
                'center_y': pos.y + (pos.height or 0) / 2,
            }
        
        # Try to get by xpath if available
        page = self.get_current_page()
        if not page:
            return None

        xpath = getattr(node, 'xpath', None)
        if xpath:
            try:
                element = await page.query_selector(f'xpath={xpath}')
                if element:
                    box = await element.bounding_box()
                    if box:
                        return {
                            'x': box['x'],
                            'y': box['y'],
                            'width': box['width'],
                            'height': box['height'],
                            'center_x': box['x'] + box['width'] / 2,
                            'center_y': box['y'] + box['height'] / 2,
                        }
            except Exception:
                pass

        return None

    async def set_file_input_files(self, selector: str, file_paths: list[str]) -> None:
        """Set files on a file input element."""
        page = self.get_current_page()
        if not page:
            raise ValueError('No page available')
        
        await page.set_input_files(selector, file_paths)

    async def get_scroll_position(self) -> tuple[int, int]:
        """Get current scroll position."""
        page = self.get_current_page()
        if not page:
            return (0, 0)
        
        result = await page.evaluate('() => ({ x: window.scrollX, y: window.scrollY })')
        return (result.get('x', 0), result.get('y', 0))

    async def get_viewport_size(self) -> dict[str, int]:
        """Get viewport size."""
        page = self.get_current_page()
        if not page:
            return {'width': 1280, 'height': 720}
        
        viewport = page.viewport_size
        if viewport:
            return {'width': viewport['width'], 'height': viewport['height']}
        return {'width': 1280, 'height': 720}

    async def get_page_size(self) -> dict[str, int]:
        """Get full page size."""
        page = self.get_current_page()
        if not page:
            return {'width': 1280, 'height': 720}
        
        result = await page.evaluate('''() => ({
            width: Math.max(document.body.scrollWidth, document.documentElement.scrollWidth),
            height: Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)
        })''')
        return result

    async def scroll_to_position(self, x: int, y: int) -> None:
        """Scroll to a specific position."""
        page = self.get_current_page()
        if not page:
            return
        
        await page.evaluate(f'window.scrollTo({x}, {y})')

    async def scroll_into_view(self, selector: str) -> None:
        """Scroll an element into view."""
        page = self.get_current_page()
        if not page:
            return
        
        try:
            element = await page.query_selector(selector)
            if element:
                await element.scroll_into_view_if_needed()
        except Exception as e:
            self.logger.debug(f'Failed to scroll into view: {e}')

    def get_dom_element_node(self, index: int) -> EnhancedDOMTreeNode | None:
        """Get DOM element node by index (sync version of get_element_by_index)."""
        return self._cached_selector_map.get(index)

    async def get_current_page_url(self) -> str | None:
        """Get the URL of the currently focused page."""
        page = self.get_current_page()
        if page:
            return page.url
        return None

    @property 
    def session_manager(self) -> Any:
        """Session manager property - not used for Firefox but needed for compatibility."""
        # Return a mock that provides basic target info
        class MockSessionManager:
            def __init__(self, browser_session):
                self._browser_session = browser_session
            
            def get_target(self, target_id: str):
                return self._browser_session._targets.get(target_id)
        
        return MockSessionManager(self)


# Alias for backwards compatibility
Browser = BrowserSession
