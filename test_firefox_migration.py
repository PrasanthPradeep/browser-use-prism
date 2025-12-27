#!/usr/bin/env python3
"""
Test script for Firefox-only browser-use implementation.

This test verifies that the browser-use library works correctly
with Firefox using Playwright (no Chromium/CDP).
"""

import asyncio
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def test_firefox_browser_import():
    """Test that Firefox browser components can be imported."""
    logger.info("Testing imports...")
    
    # Test browser imports
    from browser_use.browser import BrowserSession, BrowserProfile, ProxySettings
    from browser_use.browser.session_firefox import BrowserSession as FirefoxSession
    from browser_use.browser.events_firefox import (
        NavigateToUrlEvent,
        ClickElementEvent,
        BrowserStartEvent,
        BrowserStopEvent,
    )
    from browser_use.browser.profile import BrowserType
    
    # Verify BrowserType is Firefox-only
    assert BrowserType.FIREFOX == 'firefox', "BrowserType.FIREFOX should be 'firefox'"
    
    # Verify no CHROMIUM attribute (or it should raise error if accessed)
    try:
        _ = BrowserType.CHROMIUM
        logger.warning("BrowserType.CHROMIUM still exists - should be removed")
    except AttributeError:
        logger.info("✓ BrowserType.CHROMIUM correctly removed")
    
    logger.info("✓ All imports successful")
    return True


async def test_firefox_session_creation():
    """Test that Firefox browser session can be created."""
    logger.info("Testing Firefox session creation...")
    
    from browser_use.browser import BrowserSession
    
    # Create a browser session (should default to Firefox)
    session = BrowserSession(
        headless=True,
        viewport={'width': 1280, 'height': 720}
    )
    
    # Verify session is configured for Firefox
    assert session.browser_profile.browser_type.value == 'firefox', "Should default to Firefox"
    assert session.is_local == True, "Firefox sessions should be local"
    
    logger.info(f"✓ Created Firefox session: {session}")
    return True


async def test_firefox_browser_launch():
    """Test launching Firefox browser."""
    logger.info("Testing Firefox browser launch...")
    
    from browser_use.browser import BrowserSession
    
    session = BrowserSession(
        headless=True,
        viewport={'width': 1280, 'height': 720}
    )
    
    try:
        # Start the browser
        await session.start()
        logger.info("✓ Firefox browser started successfully")
        
        # Get current page
        page = session.get_current_page()
        if page:
            logger.info(f"✓ Got current page: {page.url}")
            
            # Navigate to a simple page
            await page.goto("https://example.com", wait_until='load')
            logger.info(f"✓ Navigated to: {page.url}")
            
            # Get page title
            title = await page.title()
            logger.info(f"✓ Page title: {title}")
            
            # Take a screenshot
            screenshot = await page.screenshot()
            logger.info(f"✓ Screenshot taken: {len(screenshot)} bytes")
        
        return True
        
    except Exception as e:
        logger.error(f"✗ Firefox browser launch failed: {e}")
        raise
    finally:
        # Stop the browser
        await session.stop()
        logger.info("✓ Firefox browser stopped")


async def test_no_cdp_imports():
    """Test that CDP imports fail (verifying clean removal)."""
    logger.info("Testing CDP import removal...")
    
    # These should fail or not exist
    try:
        from cdp_use import CDPClient
        logger.warning("✗ cdp_use still importable - should be removed from dependencies")
        return False
    except ImportError:
        logger.info("✓ cdp_use correctly not available")
    
    # Old CDP-based session should not be usable
    try:
        from browser_use.browser.session import BrowserSession as OldSession
        logger.warning("✗ Old CDP session still available at browser_use.browser.session")
    except ImportError:
        logger.info("✓ Old CDP session correctly not importable")
    
    return True


async def main():
    """Run all tests."""
    logger.info("=" * 60)
    logger.info("Firefox-Only Browser-Use Test Suite")
    logger.info("=" * 60)
    
    tests = [
        ("Import Test", test_firefox_browser_import),
        ("Session Creation Test", test_firefox_session_creation),
        ("CDP Removal Test", test_no_cdp_imports),
        ("Browser Launch Test", test_firefox_browser_launch),
    ]
    
    results = []
    for name, test_func in tests:
        logger.info(f"\n--- {name} ---")
        try:
            result = await test_func()
            results.append((name, result, None))
        except Exception as e:
            results.append((name, False, str(e)))
            logger.error(f"Test failed: {e}")
    
    # Print summary
    logger.info("\n" + "=" * 60)
    logger.info("Test Summary")
    logger.info("=" * 60)
    
    passed = 0
    failed = 0
    for name, success, error in results:
        if success:
            logger.info(f"✓ {name}: PASSED")
            passed += 1
        else:
            logger.info(f"✗ {name}: FAILED - {error}")
            failed += 1
    
    logger.info(f"\nTotal: {passed} passed, {failed} failed")
    
    return failed == 0


if __name__ == "__main__":
    success = asyncio.run(main())
    exit(0 if success else 1)
