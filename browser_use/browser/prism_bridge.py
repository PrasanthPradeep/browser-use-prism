"""
Prism JavaScript Bridge for Firefox.

This module provides a privileged JavaScript bridge that gets injected into Firefox pages
for DOM-based action execution and page perception. Replaces CDP-based vision grounding
with semantic DOM intelligence.
"""

# JavaScript code to inject into Firefox pages
PRISM_BRIDGE_JS = '''
(function() {
    // Avoid re-initialization
    if (window.__prism_initialized__) return window.prism;
    window.__prism_initialized__ = true;
    
    window.prism = {
        // =========================================================================
        // Action Execution
        // =========================================================================
        
        /**
         * Execute an action on the page
         * @param {Object} action - Action to execute
         * @returns {Object} - Result of the action
         */
        execute: async function(action) {
            try {
                switch (action.type) {
                    case 'navigate':
                        return this.navigate(action.url);
                    case 'click':
                        return this.click(action.selector || action.index);
                    case 'type':
                    case 'input':
                        return this.type(action.selector || action.index, action.text);
                    case 'search':
                        return this.search(action.query);
                    case 'scroll':
                        return this.scroll(action.direction, action.amount);
                    case 'wait':
                        return this.wait(action.seconds || 1);
                    case 'press':
                        return this.pressKey(action.key);
                    default:
                        return { success: false, error: 'Unknown action type: ' + action.type };
                }
            } catch (e) {
                return { success: false, error: e.message };
            }
        },
        
        /**
         * Navigate to a URL
         */
        navigate: function(url) {
            window.location.href = url;
            return { success: true, navigated: url };
        },
        
        /**
         * Click an element by selector or index
         */
        click: function(selectorOrIndex) {
            let element;
            
            if (typeof selectorOrIndex === 'number') {
                // Click by index - find element from our element map
                element = this._getElementByIndex(selectorOrIndex);
            } else {
                // Click by selector
                element = document.querySelector(selectorOrIndex);
            }
            
            if (!element) {
                return { success: false, error: 'Element not found: ' + selectorOrIndex };
            }
            
            // Scroll into view
            element.scrollIntoView({ behavior: 'instant', block: 'center' });
            
            // Get coordinates
            const rect = element.getBoundingClientRect();
            const x = rect.x + rect.width / 2;
            const y = rect.y + rect.height / 2;
            
            // Check if it's a link with href
            const href = element.getAttribute('href');
            if (href && element.tagName.toLowerCase() === 'a') {
                // For links, we might want to navigate directly
                if (href.startsWith('http') || href.startsWith('/')) {
                    element.click();
                    return { success: true, clicked: true, href: href, coords: { x, y } };
                }
            }
            
            // Simulate click
            element.click();
            
            return { 
                success: true, 
                clicked: true, 
                tagName: element.tagName,
                text: (element.innerText || '').substring(0, 50),
                coords: { x, y }
            };
        },
        
        /**
         * Type text into an element
         */
        type: function(selectorOrIndex, text) {
            let element;
            
            if (typeof selectorOrIndex === 'number') {
                element = this._getElementByIndex(selectorOrIndex);
            } else {
                element = document.querySelector(selectorOrIndex);
            }
            
            if (!element) {
                return { success: false, error: 'Element not found: ' + selectorOrIndex };
            }
            
            // Focus the element
            element.focus();
            
            // Clear existing content
            if (element.value !== undefined) {
                element.value = '';
            }
            
            // Set new value
            if (element.value !== undefined) {
                element.value = text;
            } else if (element.contentEditable === 'true') {
                element.innerText = text;
            }
            
            // Dispatch input events
            element.dispatchEvent(new Event('input', { bubbles: true }));
            element.dispatchEvent(new Event('change', { bubbles: true }));
            
            return { 
                success: true, 
                typed: text,
                element: element.tagName
            };
        },
        
        /**
         * Search using common search patterns
         */
        search: function(query) {
            // Try common search selectors
            const searchSelectors = [
                'input[name="q"]',
                'input[name="search"]',
                'input[name="field-keywords"]',  // Amazon
                'input[type="search"]',
                'input[aria-label*="search" i]',
                'input[placeholder*="search" i]',
                '#searchbox_input',  // DuckDuckGo
                '#search-input',
            ];
            
            let searchInput = null;
            for (const sel of searchSelectors) {
                searchInput = document.querySelector(sel);
                if (searchInput) break;
            }
            
            if (!searchInput) {
                return { success: false, error: 'Search input not found' };
            }
            
            // Type the query
            searchInput.focus();
            searchInput.value = query;
            searchInput.dispatchEvent(new Event('input', { bubbles: true }));
            
            // Try to submit
            const form = searchInput.closest('form');
            if (form) {
                form.submit();
            } else {
                // Press Enter
                searchInput.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', keyCode: 13, bubbles: true }));
                searchInput.dispatchEvent(new KeyboardEvent('keyup', { key: 'Enter', keyCode: 13, bubbles: true }));
            }
            
            return { success: true, searched: query };
        },
        
        /**
         * Scroll the page
         */
        scroll: function(direction, amount) {
            amount = amount || 500;
            let deltaY = 0, deltaX = 0;
            
            switch (direction) {
                case 'down': deltaY = amount; break;
                case 'up': deltaY = -amount; break;
                case 'right': deltaX = amount; break;
                case 'left': deltaX = -amount; break;
            }
            
            window.scrollBy(deltaX, deltaY);
            return { success: true, scrolled: { deltaX, deltaY } };
        },
        
        /**
         * Wait for specified seconds
         */
        wait: async function(seconds) {
            await new Promise(resolve => setTimeout(resolve, seconds * 1000));
            return { success: true, waited: seconds };
        },
        
        /**
         * Press a keyboard key
         */
        pressKey: function(key) {
            const activeElement = document.activeElement || document.body;
            const keyEvent = new KeyboardEvent('keydown', { 
                key: key, 
                bubbles: true,
                cancelable: true
            });
            activeElement.dispatchEvent(keyEvent);
            
            const keyUpEvent = new KeyboardEvent('keyup', { 
                key: key, 
                bubbles: true,
                cancelable: true
            });
            activeElement.dispatchEvent(keyUpEvent);
            
            return { success: true, pressed: key };
        },
        
        // =========================================================================
        // DOM Perception (replaces screenshot-based vision)
        // =========================================================================
        
        /**
         * Get comprehensive DOM summary for LLM consumption
         * This replaces screenshot-based reasoning with semantic DOM intelligence
         */
        getDOMSummary: function() {
            const summary = {
                url: window.location.href,
                title: document.title,
                visibleText: this._getVisibleText(),
                buttons: this._getButtons(),
                links: this._getLinks(),
                inputs: this._getInputs(),
                forms: this._getForms(),
                ariaLabels: this._getAriaElements(),
                headings: this._getHeadings(),
                images: this._getImages(),
                interactiveElements: this._getInteractiveElements(),
                pageState: this._getPageState()
            };
            
            return summary;
        },
        
        /**
         * Get visible text from the page (truncated)
         */
        _getVisibleText: function() {
            const text = document.body.innerText || '';
            // Return first 2000 chars to avoid overwhelming the LLM
            return text.substring(0, 2000);
        },
        
        /**
         * Get all buttons with their text and attributes
         */
        _getButtons: function() {
            const buttons = [];
            const elements = document.querySelectorAll('button, [role="button"], input[type="submit"], input[type="button"]');
            
            elements.forEach((el, idx) => {
                if (!this._isVisible(el)) return;
                
                const text = el.innerText || el.value || el.getAttribute('aria-label') || '';
                if (text.trim()) {
                    buttons.push({
                        index: idx,
                        text: text.trim().substring(0, 50),
                        id: el.id || null,
                        ariaLabel: el.getAttribute('aria-label'),
                        disabled: el.disabled || el.getAttribute('aria-disabled') === 'true'
                    });
                }
            });
            
            return buttons.slice(0, 30);  // Limit to 30 buttons
        },
        
        /**
         * Get all links with href and text
         */
        _getLinks: function() {
            const links = [];
            const elements = document.querySelectorAll('a[href]');
            
            elements.forEach((el, idx) => {
                if (!this._isVisible(el)) return;
                
                const href = el.getAttribute('href');
                const text = (el.innerText || el.getAttribute('aria-label') || '').trim();
                
                if (text && href && !href.startsWith('javascript:')) {
                    links.push({
                        index: idx,
                        text: text.substring(0, 80),
                        href: href.substring(0, 200),
                        title: el.getAttribute('title')
                    });
                }
            });
            
            return links.slice(0, 50);  // Limit to 50 links
        },
        
        /**
         * Get all input fields
         */
        _getInputs: function() {
            const inputs = [];
            const elements = document.querySelectorAll('input, textarea, select');
            
            elements.forEach((el, idx) => {
                if (!this._isVisible(el)) return;
                if (el.type === 'hidden') return;
                
                inputs.push({
                    index: idx,
                    type: el.type || el.tagName.toLowerCase(),
                    name: el.name,
                    id: el.id,
                    placeholder: el.placeholder,
                    ariaLabel: el.getAttribute('aria-label'),
                    value: el.type === 'password' ? '***' : (el.value || '').substring(0, 50),
                    required: el.required
                });
            });
            
            return inputs.slice(0, 20);
        },
        
        /**
         * Get all forms
         */
        _getForms: function() {
            const forms = [];
            document.querySelectorAll('form').forEach((form, idx) => {
                forms.push({
                    index: idx,
                    id: form.id,
                    name: form.name,
                    action: form.action,
                    method: form.method,
                    inputCount: form.querySelectorAll('input, textarea, select').length
                });
            });
            return forms.slice(0, 10);
        },
        
        /**
         * Get elements with aria-labels (accessibility)
         */
        _getAriaElements: function() {
            const elements = [];
            document.querySelectorAll('[aria-label]').forEach((el, idx) => {
                if (!this._isVisible(el)) return;
                
                elements.push({
                    index: idx,
                    label: el.getAttribute('aria-label'),
                    tagName: el.tagName.toLowerCase(),
                    role: el.getAttribute('role')
                });
            });
            return elements.slice(0, 30);
        },
        
        /**
         * Get headings for page structure
         */
        _getHeadings: function() {
            const headings = [];
            document.querySelectorAll('h1, h2, h3').forEach((el, idx) => {
                const text = el.innerText.trim();
                if (text) {
                    headings.push({
                        level: parseInt(el.tagName[1]),
                        text: text.substring(0, 100)
                    });
                }
            });
            return headings.slice(0, 20);
        },
        
        /**
         * Get images with alt text
         */
        _getImages: function() {
            const images = [];
            document.querySelectorAll('img[alt]').forEach((el, idx) => {
                if (!this._isVisible(el)) return;
                const alt = el.getAttribute('alt');
                if (alt && alt.trim()) {
                    images.push({
                        index: idx,
                        alt: alt.substring(0, 100),
                        src: el.src ? el.src.substring(0, 100) : null
                    });
                }
            });
            return images.slice(0, 20);
        },
        
        /**
         * Get all interactive elements with their index
         * This is for the element selector map
         */
        _getInteractiveElements: function() {
            const elements = [];
            let index = 1;  // Start from 1
            
            const selectors = [
                'a[href]',
                'button',
                'input:not([type="hidden"])',
                'select',
                'textarea',
                '[role="button"]',
                '[role="link"]',
                '[role="textbox"]',
                '[role="checkbox"]',
                '[role="radio"]',
                '[role="combobox"]',
                '[role="menuitem"]',
                '[onclick]',
                '[tabindex]:not([tabindex="-1"])'
            ];
            
            const allElements = document.querySelectorAll(selectors.join(','));
            const seen = new Set();
            
            allElements.forEach((el) => {
                if (seen.has(el)) return;
                seen.add(el);
                
                if (!this._isVisible(el)) return;
                
                const rect = el.getBoundingClientRect();
                const tagName = el.tagName.toLowerCase();
                const text = (el.innerText || el.value || el.getAttribute('aria-label') || el.getAttribute('alt') || '').trim().substring(0, 80);
                const href = el.getAttribute('href');
                
                elements.push({
                    index: index++,
                    tagName: tagName,
                    text: text,
                    href: href,
                    id: el.id || null,
                    name: el.name || null,
                    type: el.type || null,
                    ariaLabel: el.getAttribute('aria-label'),
                    role: el.getAttribute('role'),
                    bounds: {
                        x: rect.x + window.scrollX,
                        y: rect.y + window.scrollY,
                        width: rect.width,
                        height: rect.height
                    }
                });
            });
            
            // Store for later use by index
            window.__prism_elements__ = elements;
            
            return elements;
        },
        
        /**
         * Get current page state indicators
         */
        _getPageState: function() {
            // Helper to check if any button contains "Add to Cart"
            const hasAddToCartButton = Array.from(document.querySelectorAll('button, [role="button"]')).some(
                el => el.innerText && el.innerText.toLowerCase().includes('add to cart')
            );
            
            return {
                readyState: document.readyState,
                isLoading: document.readyState !== 'complete',
                hasAlert: !!document.querySelector('[role="alert"], .alert, .error, .warning'),
                hasModal: !!document.querySelector('[role="dialog"], .modal, [aria-modal="true"]'),
                hasCart: !!document.querySelector('[class*="cart"], #cart, [aria-label*="cart" i]'),
                cartCount: this._getCartCount(),
                isSearchResults: window.location.href.includes('search') || window.location.href.includes('?q=') || window.location.href.includes('?k='),
                hasAddToCart: !!document.querySelector('#add-to-cart-button, [aria-label*="Add to Cart" i]') || hasAddToCartButton
            };
        },
        
        /**
         * Try to detect cart count
         */
        _getCartCount: function() {
            const cartSelectors = ['#nav-cart-count', '.cart-count', '[data-cart-count]', '.shopping-cart-count'];
            for (const sel of cartSelectors) {
                const el = document.querySelector(sel);
                if (el) {
                    const count = parseInt(el.innerText || el.getAttribute('data-cart-count') || '0');
                    if (!isNaN(count)) return count;
                }
            }
            return null;
        },
        
        // =========================================================================
        // DOM Observation
        // =========================================================================
        
        /**
         * Observe DOM changes
         */
        observeDOM: function(callback) {
            const observer = new MutationObserver((mutations) => {
                const summary = {
                    addedNodes: 0,
                    removedNodes: 0,
                    textChanges: 0
                };
                
                mutations.forEach(m => {
                    summary.addedNodes += m.addedNodes.length;
                    summary.removedNodes += m.removedNodes.length;
                    if (m.type === 'characterData') summary.textChanges++;
                });
                
                if (callback) callback(summary);
            });
            
            observer.observe(document.body, {
                childList: true,
                subtree: true,
                characterData: true
            });
            
            return observer;
        },
        
        // =========================================================================
        // Validation Signals
        // =========================================================================
        
        /**
         * Check for success signals after an action
         */
        checkSuccessSignals: function() {
            const signals = {
                addedToCart: false,
                searchResultsLoaded: false,
                navigationComplete: false,
                errorPresent: false,
                confirmationPresent: false
            };
            
            const bodyText = document.body.innerText.toLowerCase();
            
            // Cart signals
            signals.addedToCart = bodyText.includes('added to cart') || 
                                  bodyText.includes('added to basket') ||
                                  bodyText.includes('item added');
            
            // Search signals
            signals.searchResultsLoaded = window.location.href.includes('search') && 
                                          document.querySelectorAll('[data-asin], .result, .search-result').length > 0;
            
            // Navigation signals
            signals.navigationComplete = document.readyState === 'complete';
            
            // Error signals
            signals.errorPresent = !!document.querySelector('.error, [role="alert"], .alert-danger') ||
                                   bodyText.includes('error') || bodyText.includes('failed');
            
            // Confirmation signals
            signals.confirmationPresent = !!document.querySelector('.success, .confirmation, [role="status"]') ||
                                          bodyText.includes('success') || bodyText.includes('confirmed');
            
            return signals;
        },
        
        // =========================================================================
        // Helper Functions
        // =========================================================================
        
        /**
         * Get element by our assigned index
         */
        _getElementByIndex: function(index) {
            // Re-scan if not cached
            if (!window.__prism_elements__) {
                this._getInteractiveElements();
            }
            
            const elemData = window.__prism_elements__.find(e => e.index === index);
            if (!elemData) return null;
            
            // Re-find the element in DOM
            const selectors = [];
            if (elemData.id) selectors.push('#' + elemData.id);
            if (elemData.ariaLabel) selectors.push(`[aria-label="${elemData.ariaLabel}"]`);
            if (elemData.href) selectors.push(`a[href="${elemData.href}"]`);
            if (elemData.name) selectors.push(`[name="${elemData.name}"]`);
            
            for (const sel of selectors) {
                try {
                    const el = document.querySelector(sel);
                    if (el) return el;
                } catch (e) {}
            }
            
            // Fallback: find by position
            if (elemData.bounds) {
                const x = elemData.bounds.x + elemData.bounds.width / 2 - window.scrollX;
                const y = elemData.bounds.y + elemData.bounds.height / 2 - window.scrollY;
                return document.elementFromPoint(x, y);
            }
            
            return null;
        },
        
        /**
         * Check if element is visible
         */
        _isVisible: function(el) {
            if (!el) return false;
            const style = window.getComputedStyle(el);
            const rect = el.getBoundingClientRect();
            
            return style.display !== 'none' && 
                   style.visibility !== 'hidden' && 
                   style.opacity !== '0' &&
                   rect.width > 0 && 
                   rect.height > 0;
        },
        
        /**
         * Highlight an element (for visual feedback)
         */
        highlight: function(selector) {
            const el = typeof selector === 'number' ? 
                       this._getElementByIndex(selector) : 
                       document.querySelector(selector);
            
            if (!el) return { success: false, error: 'Element not found' };
            
            const originalOutline = el.style.outline;
            el.style.outline = '3px solid #ff0000';
            el.scrollIntoView({ behavior: 'smooth', block: 'center' });
            
            setTimeout(() => {
                el.style.outline = originalOutline;
            }, 2000);
            
            return { success: true };
        }
    };
    
    return window.prism;
})();
'''


def get_prism_bridge_js() -> str:
    """Get the Prism JavaScript bridge code for injection."""
    return PRISM_BRIDGE_JS
