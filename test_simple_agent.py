#!/usr/bin/env python
"""Simple test of Firefox-based Agent with Prism bridge."""

import asyncio
from browser_use.agent.service import Agent
from browser_use.browser.session_firefox import BrowserSession
from browser_use.llm.models import ChatBrowserUse

async def main():
    # Use Firefox-based browser session
    browser = BrowserSession(headless=False)
    
    # Simpler task - just search and find information
    task = "Go to DuckDuckGo and search for 'browser use python library'. Tell me the title of the first result."
    
    # Create agent with ChatBrowserUse
    llm = ChatBrowserUse()
    agent = Agent(
        task=task,
        llm=llm,
        browser=browser,
    )
    
    # Run with limited steps
    history = await agent.run(max_steps=10)
    
    print("\n" + "=" * 60)
    print("RESULT")
    print("=" * 60)
    print(f"Task completed: {history.is_done()}")
    print(f"Success: {history.is_successful()}")
    print(f"Final result: {history.final_result()}")
    print(f"Steps taken: {history.number_of_steps()}")
    print("=" * 60)

if __name__ == "__main__":
    asyncio.run(main())
