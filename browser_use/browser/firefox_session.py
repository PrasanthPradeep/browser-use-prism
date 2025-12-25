"""Firefox browser session using Playwright and WebDriver BiDi."""

import asyncio
import logging
from typing import TYPE_CHECKING, Any, Self

from browser_use.browser.events import BrowserConnectedEvent
from browser_use.browser.session import BrowserSession
from browser_use.utils import create_task_with_error_handling

if TYPE_CHECKING:
    from playwright.async_api import Browser, Page

logger = logging.getLogger(__name__)


class FirefoxSession:
    """Firefox browser session using Playwright.

    This provides Firefox support by using Playwright's Firefox implementation,
    which uses WebDriver BiDi under the hood.
    """

    def __init__(self, browser_session: BrowserSession):
        self.browser_session = browser_session
        self._playwright_browser: Browser | None = None
        self._playwright_page: Page | None = None
        self._playwright = None

    async def connect(self, cdp_url: str | None = None) -> Self:
        """Connect to Firefox browser via Playwright."""
        try:
            from playwright.async_api import async_playwright

            self._playwright = await async_playwright().start()

            # Launch Firefox with BiDi
            self._playwright_browser = await self._playwright.firefox.launch(
                headless=self.browser_session.browser_profile.headless,
                args=self._get_launch_args(),
            )

            # Create a new page
            self._playwright_page = await self._playwright_browser.new_page()

            # For compatibility, we'll simulate a CDP URL (though Firefox doesn't use CDP)
            fake_cdp_url = "firefox://bidi"
            self.browser_session.browser_profile.cdp_url = fake_cdp_url

            logger.info(f"🌐 Connected to Firefox browser via Playwright BiDi")

            # Notify that browser is connected
            self.browser_session.event_bus.dispatch(BrowserConnectedEvent(cdp_url=fake_cdp_url))

            return self

        except Exception as e:
            logger.error(f"Failed to connect to Firefox: {e}")
            raise

    def _get_launch_args(self) -> list[str]:
        """Get Firefox launch arguments from browser profile."""
        args = []

        # Don't add --profile here - use user_data_dir parameter instead for Firefox
        # if self.browser_session.browser_profile.user_data_dir:
        #     args.extend(['-profile', str(self.browser_session.browser_profile.user_data_dir)])

        # Add any extra args from profile
        if self.browser_session.browser_profile.args:
            args.extend(self.browser_session.browser_profile.args)

        return args

    async def disconnect(self) -> None:
        """Disconnect from Firefox browser."""
        if self._playwright_browser:
            await self._playwright_browser.close()
        if self._playwright:
            await self._playwright.stop()

    # Compatibility methods to mimic CDP interface
    async def send_command(self, command: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Send a command (compatibility layer - limited implementation)."""
        # This is a simplified compatibility layer
        # In a full implementation, we'd need to map CDP commands to BiDi commands
        logger.warning(f"Firefox session received CDP command (not fully implemented): {command}")
        return {}

    def on_event(self, event_name: str, callback) -> None:
        """Register event handler (compatibility layer)."""
        # Simplified event handling
        logger.debug(f"Firefox event registration: {event_name}")


class FirefoxSessionManager:
    """Session manager for Firefox using BiDi."""

    def __init__(self, browser_session: BrowserSession):
        self.browser_session = browser_session
        self.firefox_session = FirefoxSession(browser_session)
        self.logger = browser_session.logger

    async def start_monitoring(self) -> None:
        """Start monitoring Firefox session."""
        # For now, this is a simplified implementation
        # In a full implementation, we'd need to handle BiDi events
        self.logger.debug("Firefox session monitoring started")

    async def clear(self) -> None:
        """Clear Firefox session."""
        await self.firefox_session.disconnect()

    def get_all_page_targets(self) -> list:
        """Get all page targets (simplified for Firefox)."""
        if not self.firefox_session._playwright_page:
            return []

        # Return simplified target objects for the single page
        targets = []
        page = self.firefox_session._playwright_page
        targets.append(
            type('FirefoxTarget', (), {
                'target_id': 'firefox_page_0',  # Simplified single page
                'url': page.url if page else 'about:blank',
                'title': "Firefox Page",
                'target_type': 'page',
            })()
        )
        return targets

    def get_target(self, target_id: str):
        """Get target by ID."""
        for target in self.get_all_page_targets():
            if target.target_id == target_id:
                return target
        raise ValueError(f"Target {target_id} not found")

    def get_focused_target(self):
        """Get the currently focused target (simplified for Firefox)."""
        targets = self.get_all_page_targets()
        if targets:
            return targets[0]  # Return the first (and likely only) page
        return None

    async def get_or_create_session(self, target_id: str, focus: bool = False):
        """Get or create a session for the given target ID (Firefox compatibility)."""
        # For Firefox, we only have one page for now
        if target_id != 'firefox_page_0':
            raise ValueError(f"Page {target_id} not found")

        page = self.firefox_session._playwright_page
        if not page:
            raise ValueError(f"Firefox page not available")

        if focus:
            # Set as active page (simplified focus handling)
            self.browser_session.agent_focus_target_id = target_id

        # Return a wrapper that mimics CDPSession interface
        return FirefoxCDPSessionWrapper(page, target_id, self)


class FirefoxCDPSessionWrapper:
    """Wrapper to mimic CDPSession interface for Firefox Playwright pages."""

    def __init__(self, page, target_id: str, session_manager=None):
        self.page = page
        self.target_id = target_id
        self.session_id = f"session_{target_id}"  # Mock session ID
        self.session_manager = session_manager

        # Initialize lifecycle monitoring (required by browser-use)
        self._lifecycle_events = []
        self._lifecycle_lock = asyncio.Lock()

    # Mock CDP client interface - very basic implementation
    class MockCDPClient:
        def __init__(self, page, session_manager, session_wrapper):
            self.page = page
            self.session_manager = session_manager
            self.session_wrapper = session_wrapper
            self.send = FirefoxMockCDPSend(FirefoxMockCDPClient(None, session_manager, session_wrapper))

    cdp_client = property(lambda self: FirefoxCDPSessionWrapper.MockCDPClient(self.page, self.session_manager, self))


class FirefoxMockCDPClient:
    """Mock CDP client for Firefox to provide compatibility with CDP-based code."""

    def __init__(self, browser_session: BrowserSession | None, session_manager=None, session_wrapper=None):
        self.browser_session = browser_session
        self.session_manager = session_manager
        self.session_wrapper = session_wrapper
        if browser_session:
            self._firefox_session = browser_session.session_manager.firefox_session
        elif session_manager:
            self._firefox_session = session_manager.firefox_session
        else:
            self._firefox_session = None
        self.send = FirefoxMockCDPSend(self)

    def on_event(self, event_name: str, callback) -> None:
        """Register event handler (mock implementation)."""
        logger.debug(f"Firefox mock CDP event registration: {event_name}")
        # In a full implementation, we'd need to map BiDi events to CDP events


class FirefoxMockCDPSend:
    """Mock CDP send object that provides domain methods."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client
        self.Page = FirefoxMockPageDomain(self.cdp_client)
        self.Runtime = FirefoxMockRuntimeDomain(self.cdp_client)
        self.DOM = FirefoxMockDOMDomain(self.cdp_client)
        self.DOMSnapshot = FirefoxMockDOMSnapshotDomain(self.cdp_client)
        self.Network = FirefoxMockNetworkDomain(self.cdp_client)
        self.Target = FirefoxMockTargetDomain(self.cdp_client)
        self.Browser = FirefoxMockBrowserDomain(self.cdp_client)
        self.Emulation = FirefoxMockEmulationDomain(self.cdp_client)
        self.Accessibility = FirefoxMockAccessibilityDomain(self.cdp_client)


class FirefoxMockPageDomain:
    """Mock Page domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def navigate(self, params: dict[str, Any], session_id: str) -> dict[str, Any]:
        """Navigate to URL using Playwright page."""
        try:
            url = params.get('url', '')
            if self.cdp_client._firefox_session and self.cdp_client._firefox_session._playwright_page:
                page = self.cdp_client._firefox_session._playwright_page
                await page.goto(url)

                # Simulate lifecycle events for browser-use compatibility
                if self.cdp_client.session_wrapper and hasattr(self.cdp_client.session_wrapper, '_lifecycle_events'):
                    loader_id = "firefox_loader_1"
                    async with self.cdp_client.session_wrapper._lifecycle_lock:
                        self.cdp_client.session_wrapper._lifecycle_events.append({
                            'name': 'load',
                            'loaderId': loader_id,
                            'timestamp': asyncio.get_event_loop().time()
                        })
                        self.cdp_client.session_wrapper._lifecycle_events.append({
                            'name': 'networkIdle',
                            'loaderId': loader_id,
                            'timestamp': asyncio.get_event_loop().time()
                        })

                return {"frameId": "main_frame", "loaderId": "firefox_loader_1"}
            else:
                # Fallback - can't navigate without page
                raise ValueError("Firefox page not available")
        except Exception as e:
            logger.error(f"Firefox navigation failed: {e}")
            raise

    async def enable(self) -> dict[str, Any]:
        return {}

    async def getNavigationHistory(self, session_id: str) -> dict[str, Any]:
        return {"currentIndex": 0, "entries": []}

    async def getFrameTree(self, session_id: str) -> dict[str, Any]:
        """Get frame tree (simplified mock implementation)."""
        return {
            "frameTree": {
                "frame": {
                    "id": "main_frame",
                    "parentId": None,
                    "loaderId": "firefox_loader_1",
                    "name": None,
                    "url": "",
                    "securityOrigin": "",
                    "mimeType": "text/html",
                    "unreachableUrl": None
                },
                "childFrames": None
            }
        }

    async def captureScreenshot(self, **kwargs) -> dict[str, Any]:
        """Capture screenshot using Playwright page."""
        try:
            if self.cdp_client._firefox_session and self.cdp_client._firefox_session._playwright_page:
                page = self.cdp_client._firefox_session._playwright_page
                screenshot_bytes = await page.screenshot()
                import base64
                screenshot_b64 = base64.b64encode(screenshot_bytes).decode('utf-8')
                return {"data": screenshot_b64, "metadata": {}}
            else:
                raise ValueError("Firefox page not available")
        except Exception as e:
            logger.error(f"Firefox screenshot failed: {e}")
            raise


class FirefoxMockRuntimeDomain:
    """Mock Runtime domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def enable(self) -> dict[str, Any]:
        return {}

    async def evaluate(self, params: dict[str, Any], session_id: str) -> dict[str, Any]:
        """Evaluate JavaScript using Playwright page."""
        try:
            expression = params.get('expression', '')
            if self.cdp_client._firefox_session and self.cdp_client._firefox_session._playwright_page:
                page = self.cdp_client._firefox_session._playwright_page
                result = await page.evaluate(expression)
                return {"result": {"value": result, "type": "string"}}
            else:
                raise ValueError("Firefox page not available")
        except Exception as e:
            logger.error(f"Firefox evaluate failed: {e}")
            raise


class FirefoxMockDOMDomain:
    """Mock DOM domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def enable(self) -> dict[str, Any]:
        return {}

    async def getDocument(self, **kwargs) -> dict[str, Any]:
        return {"root": {"nodeId": 1, "nodeType": 9, "nodeName": "#document"}}


class FirefoxMockNetworkDomain:
    """Mock Network domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def enable(self) -> dict[str, Any]:
        return {}


class FirefoxMockTargetDomain:
    """Mock Target domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def getTargets(self) -> dict[str, Any]:
        return {"targetInfos": []}


class FirefoxMockBrowserDomain:
    """Mock Browser domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def grantPermissions(self, **kwargs) -> dict[str, Any]:
        return {}


class FirefoxMockEmulationDomain:
    """Mock Emulation domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def setDeviceMetricsOverride(self, **kwargs) -> dict[str, Any]:
        """Set viewport size using Playwright page."""
        try:
            width = kwargs.get('width')
            height = kwargs.get('height')
            if width is not None and height is not None and self.cdp_client._firefox_session and self.cdp_client._firefox_session._playwright_page:
                page = self.cdp_client._firefox_session._playwright_page
                await page.set_viewport_size({"width": width, "height": height})
                return {}
            else:
                # If no dimensions provided or page not available, just return success
                return {}
        except Exception as e:
            logger.error(f"Firefox set viewport failed: {e}")
            raise


class FirefoxMockAccessibilityDomain:
    """Mock Accessibility domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def getFullAXTree(self, **kwargs) -> dict[str, Any]:
        """Get full accessibility tree (simplified mock implementation)."""
        return {"nodes": []}


class FirefoxMockDOMSnapshotDomain:
    """Mock DOMSnapshot domain for Firefox CDP compatibility."""

    def __init__(self, cdp_client):
        self.cdp_client = cdp_client

    async def captureSnapshot(self, **kwargs) -> dict[str, Any]:
        """Capture DOM snapshot (simplified mock implementation)."""
        try:
            # Return a minimal snapshot structure that browser-use expects
            # In a full implementation, this would capture the actual DOM tree
            return {
                "documents": [{
                    "nodes": {
                        "nodeType": [9],  # Document node
                        "nodeName": ["#document"],
                        "nodeValue": [None],
                        "textValue": [None],
                        "inputValue": [None],
                        "inputChecked": [False],
                        "optionSelected": [False],
                        "backendNodeId": [1],
                        "childNodeIndexes": [[]],
                        "attributes": [[]],
                        "pseudoType": [None],
                        "shadowRootType": [None],
                        "isClickable": [False],
                        "eventListeners": [[]],
                        "currentSourceURL": [""],
                        "originURL": [""],
                        "scrollOffsetX": [0],
                        "scrollOffsetY": [0],
                        "boundingBox": [None],
                        "paintOrder": [0],
                        "isStackingContext": [False],
                        "layoutFlags": [0],
                        "textFragments": [[]],
                        "elementURL": [None],
                        "baseURL": [""],
                        "contentDocumentIndex": [None],
                        "pseudoElementIndexes": [[]],
                        "layoutObjectIndex": [None],
                        "documentURL": [""],
                        "frameId": [""],
                        "contentWindowId": [None],
                        "ownerFrameId": [None],
                        "nodeNameIndex": [0],
                        "nodeValueIndex": [0],
                        "nodeTypeIndex": [0],
                        "pseudoTypeIndex": [0],
                        "shadowRootTypeIndex": [0],
                        "nodeName": ["#document"],
                        "nodeValue": [None],
                        "nodeType": [9],
                        "pseudoType": [None],
                        "shadowRootType": [None],
                        "layoutText": [None],
                        "styleIndex": [None],
                        "color": [None],
                        "outline": [None],
                        "scrollbarThumb": [None],
                        "scrollbarTrack": [None],
                        "scrollbarTrackPiece": [None],
                        "scrollbarTrackBorder": [None],
                        "scrollbarTrackBorderCorner": [None],
                        "scrollbarSlider": [None],
                        "scrollbarSliderBorder": [None],
                        "scrollbarSliderBorderCorner": [None],
                        "scrollbarSliderTrack": [None],
                        "scrollbarSliderTrackBorder": [None],
                        "scrollbarSliderTrackBorderCorner": [None],
                        "scrollbarSliderThumb": [None],
                        "scrollbarSliderThumbBorder": [None],
                        "scrollbarSliderThumbBorderCorner": [None],
                        "scrollbarSliderThumbTrack": [None],
                        "scrollbarSliderThumbTrackBorder": [None],
                        "scrollbarSliderThumbTrackBorderCorner": [None],
                        "scrollbarSliderThumbTrackPiece": [None],
                        "scrollbarSliderThumbTrackPieceBorder": [None],
                        "scrollbarSliderThumbTrackPieceBorderCorner": [None],
                        "elementReference": [None],
                        "elementNetworkImageSource": [None],
                        "shapeOutside": [None],
                        "clipPath": [None],
                        "rdmNodeId": [None]
                    },
                    "layout": {
                        "nodeIndex": [],
                        "styles": [],
                        "bounds": [],
                        "text": [],
                        "stackingContexts": {
                            "isolationModeType": [],
                            "isolationModeBlendMode": [],
                            "opacity": [],
                            "transform": [],
                            "perspective": [],
                            "transformStyle": [],
                            "backfaceVisibility": [],
                            "mixBlendMode": [],
                            "isolationMode": [],
                            "position": [],
                            "zIndex": [],
                            "hasWillChangeDescendant": [],
                            "isInert": [],
                            "isStackingContext": []
                        }
                    },
                    "textBoxes": {
                        "layoutIndex": [],
                        "bounds": [],
                        "start": [],
                        "length": []
                    },
                    "scrollOffsetX": 0,
                    "scrollOffsetY": 0,
                    "contentWidth": 0,
                    "contentHeight": 0
                }],
                "strings": ["#document"]
            }
        except Exception as e:
            logger.error(f"Firefox DOM snapshot failed: {e}")
            raise