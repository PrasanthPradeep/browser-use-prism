#!/usr/bin/env python3
"""
Simple test for Firefox session creation
"""

import asyncio
import sys
import os

# Add the current directory to Python path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

async def test_firefox_session():
    """Test Firefox session creation directly."""
    print("🧪 Testing Firefox session creation...")

    try:
        # Import the Firefox session class from the new session_firefox module
        from browser_use.browser.session_firefox import BrowserSession, Browser
        from browser_use.browser.profile import BrowserProfile, BrowserType

        print("✅ Imports successful")

        # Create a browser profile for Firefox
        profile = BrowserProfile(browser_type=BrowserType.FIREFOX, headless=True)
        print("✅ Browser profile created")

        # Create Browser session (which is Firefox-native)
        browser = Browser(headless=True)
        print("✅ Firefox browser session created")

        # Test that the profile is correctly set to Firefox
        assert browser.browser_profile.browser_type == BrowserType.FIREFOX, "Browser type should be Firefox"
        print("✅ Browser type is Firefox")

        print("🎉 Basic Firefox session creation test passed!")
        return True

    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    success = asyncio.run(test_firefox_session())
    sys.exit(0 if success else 1)