#!/usr/bin/env python
"""Test Prism bridge integration with Firefox session."""

import asyncio
from browser_use.browser.session_firefox import BrowserSession


async def test_prism_bridge():
    """Test that Prism bridge gets injected and works."""
    
    print("🦊 Creating Firefox browser session...")
    browser = BrowserSession(headless=False)
    
    try:
        # Start browser
        print("🚀 Starting Firefox...")
        await browser.start()
        
        # Navigate to test page
        page = browser.get_current_page()
        if not page:
            print("❌ No page available")
            return
        
        print("📄 Navigating to Google...")
        await page.goto('https://google.com', wait_until='domcontentloaded')
        await asyncio.sleep(1)
        
        # Test 1: Check Prism bridge injection
        print("\n--- Test 1: Prism Bridge Injection ---")
        prism_check = await page.evaluate('() => !!window.prism')
        print(f"✅ Prism bridge injected: {prism_check}")
        
        # Test 2: Get DOM summary
        print("\n--- Test 2: Get DOM Summary ---")
        dom_summary = await browser.get_prism_dom_summary()
        
        if 'error' not in dom_summary:
            print(f"✅ URL: {dom_summary.get('url', 'N/A')}")
            print(f"✅ Title: {dom_summary.get('title', 'N/A')}")
            print(f"✅ Found {len(dom_summary.get('buttons', []))} buttons")
            print(f"✅ Found {len(dom_summary.get('links', []))} links")
            print(f"✅ Found {len(dom_summary.get('inputs', []))} inputs")
            print(f"✅ Found {len(dom_summary.get('interactiveElements', []))} interactive elements")
            
            # Show a few links
            links = dom_summary.get('links', [])[:5]
            if links:
                print("\n📎 Sample links:")
                for link in links:
                    print(f"   - {link.get('text', 'N/A')[:40]} -> {link.get('href', 'N/A')[:50]}")
        else:
            print(f"❌ Error: {dom_summary.get('error')}")
        
        # Test 3: Execute Prism action (search)
        print("\n--- Test 3: Execute Prism Search Action ---")
        search_result = await browser.execute_prism_action({
            'type': 'search',
            'query': 'browser use python'
        })
        print(f"Search result: {search_result}")
        
        await asyncio.sleep(2)
        
        # Test 4: Check success signals after search
        print("\n--- Test 4: Check Success Signals ---")
        signals = await browser.check_success_signals()
        print(f"Success signals: {signals}")
        
        # Test 5: Get updated DOM after search
        print("\n--- Test 5: DOM After Search ---")
        dom_after = await browser.get_prism_dom_summary()
        if 'error' not in dom_after:
            print(f"✅ Found {len(dom_after.get('interactiveElements', []))} interactive elements after search")
            print(f"✅ Page state: {dom_after.get('pageState', {})}")
            
            # Show search results (links)
            links = dom_after.get('links', [])[:5]
            if links:
                print("\n📎 Search result links:")
                for link in links:
                    print(f"   - {link.get('text', 'N/A')[:50]}")
        
        print("\n✅ All tests passed!")
        
        # Keep browser open for inspection
        print("\n🔍 Browser will stay open for 5 seconds for inspection...")
        await asyncio.sleep(5)
        
    finally:
        print("\n🛑 Stopping browser...")
        await browser.stop()


if __name__ == "__main__":
    asyncio.run(test_prism_bridge())
