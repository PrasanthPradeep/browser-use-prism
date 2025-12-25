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
        # Import the Firefox session classes
        from browser_use.browser.firefox_session import FirefoxSession, FirefoxSessionManager
        from browser_use.browser.profile import BrowserProfile, BrowserType

        print("✅ Imports successful")

        # Create a browser profile for Firefox
        profile = BrowserProfile(browser_type=BrowserType.FIREFOX, headless=True)
        print("✅ Browser profile created")

        # Create Firefox session manager
        session_manager = FirefoxSessionManager(None)  # Pass None for browser_session for now
        print("✅ Firefox session manager created")

        # Try to create a Firefox session
        firefox_session = FirefoxSession(None)  # Pass None for browser_session for now
        print("✅ Firefox session created")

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