"""Test Firefox click and navigation without LLM."""
import asyncio
from browser_use.browser.session_firefox import BrowserSession as Browser

async def test_firefox_click():
    """Test clicking and navigation in Firefox."""
    browser = Browser(headless=False)
    
    try:
        await browser.start()
        page = browser.get_current_page()
        
        # Navigate to a simple page
        print("📍 Navigating to Google...")
        await page.goto('https://google.com', wait_until='domcontentloaded')
        await asyncio.sleep(2)
        
        # Get DOM state to see elements
        print("📍 Getting browser state...")
        state = await browser.get_browser_state_summary()
        
        print(f"📊 Found {len(state.dom_state.selector_map)} interactive elements")
        
        # Print first 10 elements with their attributes
        for idx, (node_id, node) in enumerate(list(state.dom_state.selector_map.items())[:10]):
            attrs = node.attributes or {}
            text = node.node_value[:50] if node.node_value else ''
            tag = node.node_name
            href = attrs.get('href', '')[:50] if attrs.get('href') else ''
            
            print(f"  [{node_id}] <{tag}> text='{text}' href='{href}'")
        
        # Try to find search input
        print("\n📍 Looking for search input...")
        search_input = None
        for node_id, node in state.dom_state.selector_map.items():
            tag = node.node_name.lower()
            attrs = node.attributes or {}
            if tag == 'input' and (attrs.get('name') == 'q' or attrs.get('id') == 'searchbox_input'):
                search_input = node
                print(f"  Found search input at index {node_id}")
                break
        
        if search_input:
            # Type in the search box
            print("📍 Typing search query...")
            selector = f'input[name="{search_input.attributes.get("name", "")}"]' if search_input.attributes.get("name") else 'input#searchbox_input'
            await page.fill(selector, 'motorola 5g phone')
            await asyncio.sleep(1)
            
            # Press Enter to search
            print("📍 Pressing Enter...")
            await page.keyboard.press('Enter')
            await asyncio.sleep(3)
            
            print(f"📍 Current URL: {page.url}")
            
            # Get new state after search
            state = await browser.get_browser_state_summary()
            print(f"📊 Found {len(state.dom_state.selector_map)} elements after search")
            
            # Look for result links
            print("\n📍 Looking for result links...")
            result_links = []
            for node_id, node in state.dom_state.selector_map.items():
                tag = node.node_name.lower()
                attrs = node.attributes or {}
                href = attrs.get('href', '')
                if tag == 'a' and href and 'duckduckgo' not in href and href.startswith('http'):
                    text = (node.node_value or '')[:50]
                    result_links.append((node_id, text, href[:60]))
            
            print(f"  Found {len(result_links)} result links")
            for idx, (node_id, text, href) in enumerate(result_links[:5]):
                print(f"    [{node_id}] '{text}' -> {href}")
            
            # Try to click first result
            if result_links:
                first_link = result_links[0]
                print(f"\n📍 Clicking first result: {first_link[1][:30]}...")
                
                node = state.dom_state.selector_map[first_link[0]]
                if node.absolute_position:
                    pos = node.absolute_position
                    x = pos.x + pos.width / 2
                    y = pos.y + pos.height / 2
                    print(f"  Clicking at ({x:.0f}, {y:.0f})")
                    await page.mouse.click(x, y)
                    await asyncio.sleep(3)
                    
                    print(f"📍 After click URL: {page.url}")
        
        print("\n✅ Firefox click test completed!")
        
    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
    finally:
        await browser.stop()

if __name__ == "__main__":
    asyncio.run(test_firefox_click())
