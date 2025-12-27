/**
 * Prism AI Browser - JavaScript Bridge API
 * 
 * This file implements the window.prism API that the Python agent
 * communicates with. It should be loaded as a privileged script
 * in the Prism AI Browser.
 * 
 * SECURITY NOTE: This script has elevated privileges and can access
 * internal browser APIs. Only load it in trusted contexts.
 * 
 * USAGE:
 * The Python agent sends JSON messages via WebSocket or IPC.
 * This script processes those messages and executes browser actions.
 * 
 * API Methods:
 * - executeAction(action): Execute a browser action
 * - getPageState(): Get current page state
 * - getInteractiveElements(): Get list of interactive elements
 * - navigate(url): Navigate to URL
 * - evaluate(script): Execute JavaScript
 * - highlight(selector, color): Highlight element
 * - observeDOM(callback): Start DOM observation
 */

(function() {
    'use strict';

    // =========================================================================
    // Configuration
    // =========================================================================
    
    const CONFIG = {
        maxElements: 1000,
        highlightColor: '#FF6B6B',
        scrollAmount: 500,
        defaultTimeout: 30000,
        debug: false
    };

    // =========================================================================
    // Utility Functions
    // =========================================================================

    function log(...args) {
        if (CONFIG.debug) {
            console.log('[Prism]', ...args);
        }
    }

    function generateSelector(element) {
        if (!element) return null;
        
        // Try ID first
        if (element.id) {
            return '#' + CSS.escape(element.id);
        }
        
        // Build path-based selector
        const path = [];
        let current = element;
        
        while (current && current !== document.body && current !== document.documentElement) {
            let selector = current.tagName.toLowerCase();
            
            if (current.id) {
                path.unshift('#' + CSS.escape(current.id));
                break;
            }
            
            // Add nth-of-type if there are siblings with same tag
            const parent = current.parentElement;
            if (parent) {
                const siblings = Array.from(parent.children).filter(
                    child => child.tagName === current.tagName
                );
                if (siblings.length > 1) {
                    const index = siblings.indexOf(current) + 1;
                    selector += `:nth-of-type(${index})`;
                }
            }
            
            path.unshift(selector);
            current = parent;
        }
        
        return path.join(' > ');
    }

    function isElementVisible(element) {
        if (!element) return false;
        
        const rect = element.getBoundingClientRect();
        const style = window.getComputedStyle(element);
        
        return (
            rect.width > 0 &&
            rect.height > 0 &&
            style.display !== 'none' &&
            style.visibility !== 'hidden' &&
            parseFloat(style.opacity) > 0
        );
    }

    function isElementInteractive(element) {
        const interactiveTags = ['A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA'];
        const interactiveRoles = ['button', 'link', 'checkbox', 'radio', 'tab', 'menuitem'];
        
        return (
            interactiveTags.includes(element.tagName) ||
            element.hasAttribute('onclick') ||
            element.hasAttribute('tabindex') ||
            interactiveRoles.includes(element.getAttribute('role'))
        );
    }

    function isElementInViewport(element) {
        const rect = element.getBoundingClientRect();
        return (
            rect.top < window.innerHeight &&
            rect.bottom > 0 &&
            rect.left < window.innerWidth &&
            rect.right > 0
        );
    }

    // =========================================================================
    // Element Collection
    // =========================================================================

    function getInteractiveElements() {
        const selectors = [
            'a[href]',
            'button',
            'input',
            'select',
            'textarea',
            '[onclick]',
            '[role="button"]',
            '[role="link"]',
            '[role="checkbox"]',
            '[role="radio"]',
            '[role="tab"]',
            '[role="menuitem"]',
            '[tabindex]:not([tabindex="-1"])',
            '[contenteditable="true"]'
        ];
        
        const elements = [];
        const seen = new Set();
        
        selectors.forEach(selector => {
            try {
                document.querySelectorAll(selector).forEach(el => {
                    if (seen.has(el)) return;
                    seen.add(el);
                    
                    if (!isElementVisible(el)) return;
                    
                    const rect = el.getBoundingClientRect();
                    const selector = generateSelector(el);
                    
                    elements.push({
                        selector: selector,
                        tagName: el.tagName.toLowerCase(),
                        textContent: (el.textContent || '').trim().slice(0, 100),
                        attributes: {
                            type: el.getAttribute('type'),
                            name: el.getAttribute('name'),
                            placeholder: el.getAttribute('placeholder'),
                            href: el.getAttribute('href'),
                            value: el.value || el.getAttribute('value'),
                            'aria-label': el.getAttribute('aria-label'),
                            title: el.getAttribute('title'),
                            alt: el.getAttribute('alt')
                        },
                        isVisible: true,
                        isInteractive: true,
                        isInViewport: isElementInViewport(el),
                        boundingBox: {
                            x: rect.x,
                            y: rect.y,
                            width: rect.width,
                            height: rect.height
                        },
                        role: el.getAttribute('role'),
                        ariaLabel: el.getAttribute('aria-label'),
                        elementIndex: elements.length
                    });
                });
            } catch (e) {
                log('Error collecting elements with selector:', selector, e);
            }
        });
        
        return elements.slice(0, CONFIG.maxElements);
    }

    // =========================================================================
    // Action Execution
    // =========================================================================

    function executeClick(selector, button = 'left') {
        const element = document.querySelector(selector);
        if (!element) {
            return { success: false, error: `Element not found: ${selector}` };
        }
        
        // Scroll into view
        element.scrollIntoView({ behavior: 'instant', block: 'center' });
        
        // Focus
        if (typeof element.focus === 'function') {
            element.focus();
        }
        
        // Get center coordinates
        const rect = element.getBoundingClientRect();
        const centerX = rect.left + rect.width / 2;
        const centerY = rect.top + rect.height / 2;
        
        // Dispatch mouse events
        const eventOptions = {
            bubbles: true,
            cancelable: true,
            view: window,
            clientX: centerX,
            clientY: centerY,
            button: button === 'right' ? 2 : button === 'middle' ? 1 : 0
        };
        
        element.dispatchEvent(new MouseEvent('mousedown', eventOptions));
        element.dispatchEvent(new MouseEvent('mouseup', eventOptions));
        element.dispatchEvent(new MouseEvent('click', eventOptions));
        
        // Also try native click
        if (typeof element.click === 'function') {
            element.click();
        }
        
        return { success: true, domChanged: true };
    }

    function executeType(selector, text, clearFirst = true) {
        const element = document.querySelector(selector);
        if (!element) {
            return { success: false, error: `Element not found: ${selector}` };
        }
        
        // Focus and scroll
        element.scrollIntoView({ behavior: 'instant', block: 'center' });
        element.focus();
        
        // Clear if requested
        if (clearFirst) {
            if ('value' in element) {
                element.value = '';
            } else if (element.isContentEditable) {
                element.textContent = '';
            }
            element.dispatchEvent(new Event('input', { bubbles: true }));
        }
        
        // Type character by character
        for (const char of text) {
            const keyEventOptions = {
                key: char,
                code: 'Key' + char.toUpperCase(),
                bubbles: true,
                cancelable: true
            };
            
            element.dispatchEvent(new KeyboardEvent('keydown', keyEventOptions));
            element.dispatchEvent(new KeyboardEvent('keypress', keyEventOptions));
            
            // Update value
            if ('value' in element) {
                element.value += char;
            } else if (element.isContentEditable) {
                element.textContent += char;
            }
            
            element.dispatchEvent(new Event('input', { bubbles: true }));
            element.dispatchEvent(new KeyboardEvent('keyup', keyEventOptions));
        }
        
        // Trigger change event
        element.dispatchEvent(new Event('change', { bubbles: true }));
        
        return { success: true, domChanged: true };
    }

    function executeScroll(direction, amount = CONFIG.scrollAmount) {
        switch (direction) {
            case 'up':
                window.scrollBy(0, -amount);
                break;
            case 'down':
                window.scrollBy(0, amount);
                break;
            case 'left':
                window.scrollBy(-amount, 0);
                break;
            case 'right':
                window.scrollBy(amount, 0);
                break;
        }
        
        return {
            success: true,
            scrollX: window.scrollX,
            scrollY: window.scrollY
        };
    }

    function executeNavigate(url) {
        return new Promise((resolve) => {
            // Listen for load completion
            const onLoad = () => {
                window.removeEventListener('load', onLoad);
                resolve({
                    success: true,
                    newUrl: window.location.href
                });
            };
            
            window.addEventListener('load', onLoad);
            window.location.href = url;
            
            // Timeout fallback
            setTimeout(() => {
                window.removeEventListener('load', onLoad);
                resolve({
                    success: true,
                    newUrl: window.location.href
                });
            }, CONFIG.defaultTimeout);
        });
    }

    // =========================================================================
    // Page State
    // =========================================================================

    function getPageState(includeScreenshot = false) {
        const state = {
            url: window.location.href,
            title: document.title,
            scrollX: window.scrollX,
            scrollY: window.scrollY,
            scrollHeight: document.documentElement.scrollHeight,
            viewportHeight: window.innerHeight,
            viewportWidth: window.innerWidth,
            isLoading: document.readyState !== 'complete',
            tabId: 'prism_tab_0',  // Would be populated by browser
            tabCount: 1  // Would be populated by browser
        };
        
        if (includeScreenshot) {
            // Screenshot would be handled by browser internals
            state.screenshot = null;
        }
        
        return state;
    }

    // =========================================================================
    // Highlighting
    // =========================================================================

    function highlight(selector, color = CONFIG.highlightColor) {
        const element = document.querySelector(selector);
        if (!element) {
            return { success: false, error: 'Element not found' };
        }
        
        // Store original style
        element.dataset.prismOriginalOutline = element.style.outline;
        element.dataset.prismOriginalOutlineOffset = element.style.outlineOffset;
        
        // Apply highlight
        element.style.outline = `3px solid ${color}`;
        element.style.outlineOffset = '2px';
        
        return { success: true };
    }

    function clearHighlights() {
        document.querySelectorAll('[data-prism-original-outline]').forEach(el => {
            el.style.outline = el.dataset.prismOriginalOutline || '';
            el.style.outlineOffset = el.dataset.prismOriginalOutlineOffset || '';
            delete el.dataset.prismOriginalOutline;
            delete el.dataset.prismOriginalOutlineOffset;
        });
        
        return { success: true };
    }

    // =========================================================================
    // DOM Observation
    // =========================================================================

    let domObserver = null;
    let domObserverCallback = null;

    function observeDOM(callback) {
        if (domObserver) {
            domObserver.disconnect();
        }
        
        domObserverCallback = callback;
        
        domObserver = new MutationObserver((mutations) => {
            const changes = mutations.map(m => ({
                type: m.type,
                target: m.target.tagName,
                addedNodes: m.addedNodes.length,
                removedNodes: m.removedNodes.length
            }));
            
            if (domObserverCallback) {
                domObserverCallback(changes);
            }
        });
        
        domObserver.observe(document.body, {
            childList: true,
            subtree: true,
            attributes: true,
            characterData: true
        });
        
        return { success: true };
    }

    function stopObserveDOM() {
        if (domObserver) {
            domObserver.disconnect();
            domObserver = null;
        }
        domObserverCallback = null;
        
        return { success: true };
    }

    // =========================================================================
    // Main API
    // =========================================================================

    async function executeAction(action) {
        log('Executing action:', action);
        
        try {
            switch (action.type) {
                case 'click':
                    return executeClick(action.selector, action.button);
                
                case 'type':
                    return executeType(action.selector, action.value, action.clearFirst !== false);
                
                case 'scroll':
                    const [direction, amount] = (action.value || 'down:500').split(':');
                    return executeScroll(direction, parseInt(amount) || CONFIG.scrollAmount);
                
                case 'navigate':
                    return await executeNavigate(action.value);
                
                case 'screenshot':
                    // Would be handled by browser internals
                    return { success: true, data: null };
                
                case 'evaluate':
                    const result = eval(action.value);
                    return { success: true, value: result };
                
                case 'wait':
                    await new Promise(resolve => 
                        setTimeout(resolve, (parseFloat(action.value) || 1) * 1000)
                    );
                    return { success: true };
                
                case 'go_back':
                    window.history.back();
                    return { success: true };
                
                case 'go_forward':
                    window.history.forward();
                    return { success: true };
                
                case 'reload':
                    window.location.reload();
                    return { success: true };
                
                case 'highlight':
                    return highlight(action.selector, action.value);
                
                default:
                    return { success: false, error: `Unknown action type: ${action.type}` };
            }
        } catch (error) {
            log('Action error:', error);
            return { success: false, error: error.message };
        }
    }

    // =========================================================================
    // Public API (window.prism)
    // =========================================================================

    window.prism = {
        // Version
        version: '1.0.0',
        
        // Action execution
        executeAction: executeAction,
        
        // Page state
        getPageState: getPageState,
        getInteractiveElements: getInteractiveElements,
        
        // Element operations
        findElement: (selector) => {
            const el = document.querySelector(selector);
            if (!el) return { found: false };
            
            const rect = el.getBoundingClientRect();
            return {
                found: true,
                element: {
                    selector: selector,
                    tagName: el.tagName.toLowerCase(),
                    textContent: (el.textContent || '').trim().slice(0, 100),
                    isVisible: isElementVisible(el),
                    boundingBox: { x: rect.x, y: rect.y, width: rect.width, height: rect.height }
                }
            };
        },
        
        findElements: (selector) => {
            const elements = Array.from(document.querySelectorAll(selector));
            return {
                elements: elements.map((el, idx) => ({
                    selector: `${selector}:nth-of-type(${idx + 1})`,
                    tagName: el.tagName.toLowerCase(),
                    textContent: (el.textContent || '').trim().slice(0, 100)
                }))
            };
        },
        
        // Highlighting
        highlight: highlight,
        clearHighlights: clearHighlights,
        
        // Navigation
        navigate: executeNavigate,
        goBack: () => { window.history.back(); return { success: true }; },
        goForward: () => { window.history.forward(); return { success: true }; },
        reload: () => { window.location.reload(); return { success: true }; },
        
        // DOM observation
        observeDOM: observeDOM,
        stopObserveDOM: stopObserveDOM,
        onDOMChanged: null,  // Callback set by observer
        
        // Utility
        evaluate: (script) => {
            try {
                const result = eval(script);
                return { success: true, value: result };
            } catch (e) {
                return { success: false, error: e.message };
            }
        },
        
        waitForSelector: (selector, timeout = CONFIG.defaultTimeout) => {
            return new Promise((resolve) => {
                const startTime = Date.now();
                
                const check = () => {
                    const element = document.querySelector(selector);
                    if (element && isElementVisible(element)) {
                        resolve({ found: true });
                        return;
                    }
                    
                    if (Date.now() - startTime > timeout) {
                        resolve({ found: false });
                        return;
                    }
                    
                    requestAnimationFrame(check);
                };
                
                check();
            });
        },
        
        // Configuration
        setConfig: (key, value) => {
            if (key in CONFIG) {
                CONFIG[key] = value;
            }
        },
        
        getConfig: () => ({ ...CONFIG })
    };

    // Signal that Prism API is ready
    window.dispatchEvent(new CustomEvent('prism-ready', { detail: window.prism }));
    
    log('Prism API initialized');
})();
