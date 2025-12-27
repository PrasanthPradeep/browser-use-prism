from browser_use import Agent, Browser
from browser_use.browser.profile import BrowserType

# Create Firefox browser profile
browser = Browser(
    browser_profile={
        'browser_type': BrowserType.FIREFOX,
        'headless': False  # Set to True for headless mode
    }
)

agent = Agent(
    task="Go to example.com and tell me the title",
    browser=browser
)
agent.run_sync()