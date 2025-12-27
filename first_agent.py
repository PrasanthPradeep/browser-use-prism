from browser_use import Agent, Browser, ChatBrowserUse
import asyncio

async def example():
    browser = Browser()
    llm = ChatBrowserUse()

    agent = Agent(
        #task="go to prismbrowser.tech and head to teams page and give me the full team members name",
        task="search for motorola 5g smart phone under the budget of rupees 15000 and add it to the amazon cart",
        llm=llm,
        browser=browser,
    )

    history = await agent.run()
    return history

if __name__ == "__main__":
    history = asyncio.run(example())
