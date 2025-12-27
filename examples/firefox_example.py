#!/usr/bin/env python3
"""
Firefox-Only Browser-Use Example.

This example demonstrates how to use browser-use with Firefox only.
All Chromium/CDP dependencies have been removed.
"""

import asyncio
import logging
import os

# Disable telemetry for this example
os.environ['ANONYMIZED_TELEMETRY'] = 'false'

logging.basicConfig(level=logging.INFO)


async def main():
    """Run a simple Firefox browser automation."""
    from browser_use import BrowserSession
    
    # Create Firefox browser session (Firefox is the default and only option)
    browser = BrowserSession(
        headless=False,  # Set to True for headless mode
        viewport={'width': 1280, 'height': 720}
    )
    
    try:
        # Start the browser
        await browser.start()
        
        # Get the current page
        page = browser.get_current_page()
        
        if page:
            # Navigate to a website
            await page.goto('https://example.com')
            print(f"Navigated to: {page.url}")
            
            # Get page title
            title = await page.title()
            print(f"Page title: {title}")
            
            # Take a screenshot
            screenshot = await page.screenshot()
            print(f"Screenshot taken: {len(screenshot)} bytes")
            
            # Get page content
            content = await page.content()
            print(f"Page content length: {len(content)} characters")
            
            # Execute JavaScript
            result = await page.evaluate('document.body.innerText')
            print(f"Body text: {result[:100]}...")
            
            # Wait a bit to see the browser
            await asyncio.sleep(3)
            
    finally:
        # Stop the browser
        await browser.stop()
        print("Browser stopped")


if __name__ == "__main__":
    asyncio.run(main())
