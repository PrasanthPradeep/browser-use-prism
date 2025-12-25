#!/usr/bin/env python3
"""
Test script for Firefox support in browser-use
"""

import asyncio
import sys
import os

# Add the current directory to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from browser_use import Agent, Browser
from browser_use.browser.profile import BrowserProfile, BrowserType

async def test_firefox_support():
    """Test Firefox browser support."""
    print("🧪 Testing Firefox support in browser-use...")

    try:
        # Create Firefox browser profile
        browser_profile = BrowserProfile(
            browser_type=BrowserType.FIREFOX,
            headless=False  # Open actual Firefox browser window
        )
        browser = Browser(browser_profile=browser_profile)

        print("✅ Browser profile created with Firefox type")

        # Create agent
        agent = Agent(
            task="go to prismbrowser.tech and head to teams page and give me the full team members name",
            browser=browser
        )

        print("✅ Agent created")

        # Run the agent
        print("🚀 Running agent...")
        result = await agent.run()

        print("✅ Agent completed successfully!")
        print(f"📄 Final result: {result.final_result()}")

        return True

    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

    finally:
        # Clean up
        try:
            if 'browser' in locals():
                await browser.close()
        except:
            pass

if __name__ == "__main__":
    success = asyncio.run(test_firefox_support())
    sys.exit(0 if success else 1)