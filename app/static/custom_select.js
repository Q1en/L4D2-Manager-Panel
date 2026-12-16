(() => {
    /**
     * L4D2Select — 全站统一自定义 Select / Dropdown 组件
     * - 零原生 <select> 依赖，保持标准 .value 读写与 change 事件兼容
     * - 浮动菜单挂载至 body（或所属 .swal2-container），彻底避免模态框 overflow 截断
     * - 自动上下翻转定位、平滑展开动画、键盘方向键/Enter/Esc 完整支持
     */

    const CARET_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"></polyline></svg>';
    const CHECK_SVG = '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>';

    const instances = new Set();
    let activeInstance = null;

    function escapeHtml(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function cleanupDetached() {
        instances.forEach(inst => {
            if (!inst.el.isConnected) {
                inst.destroy();
            }
        });
    }

    function closeAll(exceptInst = null) {
        cleanupDetached();
        instances.forEach(inst => {
            if (inst !== exceptInst && inst.isOpen) {
                inst.close();
            }
        });
    }

    class CustomSelectInstance {
        constructor(el) {
            this.el = el;
            this.options = [];
            this._value = '';
            this.isOpen = false;
            this.focusedIndex = -1;
            this._disabled = el.hasAttribute('data-disabled');

            this._parseInitialMarkup();
            this._buildTrigger();
            this._buildMenu();
            this._defineDomApi();
            this._bindEvents();

            instances.add(this);
            this._syncDisplay();
        }

        _parseInitialMarkup() {
            const optionContainer = this.el.querySelector('.l4d2-select-options');
            const parsed = [];
            let initialValue = null;

            if (optionContainer) {
                optionContainer.querySelectorAll('[data-value]').forEach(node => {
                    const val = node.getAttribute('data-value') ?? '';
                    const label = (node.textContent || '').trim();
                    const selected = node.hasAttribute('data-selected');
                    parsed.push({ value: val, label: label || val });
                    if (selected && initialValue === null) {
                        initialValue = val;
                    }
                });
            }

            if (this.el.hasAttribute('data-value')) {
                initialValue = this.el.getAttribute('data-value');
            }

            this.options = parsed;
            if (initialValue !== null && parsed.some(o => o.value === initialValue)) {
                this._value = initialValue;
            } else if (parsed.length) {
                this._value = parsed[0].value;
            } else {
                this._value = '';
            }
        }

        _buildTrigger() {
            let trigger = this.el.querySelector(':scope > .l4d2-select-trigger');
            if (!trigger) {
                trigger = document.createElement('button');
                trigger.type = 'button';
                trigger.className = 'l4d2-select-trigger';
                trigger.innerHTML = `
                    <span class="l4d2-select-value"></span>
                    <span class="l4d2-select-caret" aria-hidden="true">${CARET_SVG}</span>
                `;
                this.el.insertBefore(trigger, this.el.firstChild);
            } else {
                const caret = trigger.querySelector('.l4d2-select-caret');
                if (caret && !caret.querySelector('svg')) {
                    caret.innerHTML = CARET_SVG;
                }
            }

            trigger.setAttribute('aria-haspopup', 'listbox');
            trigger.setAttribute('aria-expanded', 'false');
            if (this.el.getAttribute('aria-label')) {
                trigger.setAttribute('aria-label', this.el.getAttribute('aria-label'));
            }
            if (this._disabled) {
                trigger.disabled = true;
                this.el.classList.add('is-disabled');
            }

            this.triggerEl = trigger;
            this.valueEl = trigger.querySelector('.l4d2-select-value');
        }

        _buildMenu() {
            const menu = document.createElement('div');
            menu.className = 'l4d2-select-menu';
            menu.setAttribute('role', 'listbox');
            if (this.el.id) {
                menu.setAttribute('data-select-for', this.el.id);
            }
            this.menuEl = menu;
            this._renderMenuOptions();
        }

        _ensureMenuMounted() {
            const host = this.el.closest('.swal2-container') || document.body;
            if (this.menuEl.parentNode !== host) {
                host.appendChild(this.menuEl);
            }
        }

        _renderMenuOptions() {
            this.menuEl.innerHTML = '';
            this.options.forEach((opt, idx) => {
                const isSelected = opt.value === this._value;
                const btn = document.createElement('button');
                btn.type = 'button';
                btn.className = `l4d2-select-option${isSelected ? ' is-selected' : ''}`;
                btn.setAttribute('role', 'option');
                btn.setAttribute('data-value', opt.value);
                btn.setAttribute('data-index', String(idx));
                btn.setAttribute('aria-selected', isSelected ? 'true' : 'false');
                btn.innerHTML = `
                    <span class="l4d2-select-option-label" title="${escapeHtml(opt.label)}">${escapeHtml(opt.label)}</span>
                    <span class="l4d2-select-option-check" aria-hidden="true">${CHECK_SVG}</span>
                `;
                btn.addEventListener('mouseenter', () => this._setFocusedIndex(idx));
                btn.addEventListener('click', (e) => {
                    e.preventDefault();
                    e.stopPropagation();
                    this._selectValue(opt.value, true);
                    this.close();
                    this.triggerEl.focus();
                });
                this.menuEl.appendChild(btn);
            });
        }

        _syncDisplay() {
            const match = this.options.find(o => o.value === this._value) || this.options[0];
            if (match) {
                this._value = match.value;
                this.valueEl.textContent = match.label;
                this.valueEl.title = match.label;
            } else {
                this.valueEl.textContent = '';
                this.valueEl.title = '';
            }
            this.el.setAttribute('data-value', this._value);

            const btns = this.menuEl.querySelectorAll('.l4d2-select-option');
            btns.forEach(btn => {
                const selected = btn.getAttribute('data-value') === this._value;
                btn.classList.toggle('is-selected', selected);
                btn.setAttribute('aria-selected', selected ? 'true' : 'false');
            });
        }

        _setFocusedIndex(idx) {
            const btns = Array.from(this.menuEl.querySelectorAll('.l4d2-select-option'));
            if (!btns.length) {
                this.focusedIndex = -1;
                return;
            }
            const bounded = ((idx % btns.length) + btns.length) % btns.length;
            this.focusedIndex = bounded;
            btns.forEach((b, i) => b.classList.toggle('is-focused', i === bounded));
            btns[bounded]?.scrollIntoView({ block: 'nearest' });
        }

        _selectValue(val, emitChange = false) {
            const nextVal = String(val ?? '');
            const exists = this.options.some(o => o.value === nextVal);
            if (!exists && this.options.length) return;
            const changed = this._value !== nextVal;
            this._value = nextVal;
            this._syncDisplay();
            if (emitChange && changed) {
                this.el.dispatchEvent(new Event('change', { bubbles: true }));
            }
        }

        _positionMenu() {
            if (!this.el.isConnected) {
                this.destroy();
                return;
            }
            const rect = this.triggerEl.getBoundingClientRect();
            const vw = window.innerWidth;
            const vh = window.innerHeight;
            const gap = 6;
            const maxMenuHeight = 268;

            const minW = Math.max(rect.width, 140);
            const maxW = Math.min(Math.max(rect.width, 360), vw - 24);
            this.menuEl.style.minWidth = `${Math.round(minW)}px`;
            this.menuEl.style.maxWidth = `${Math.round(maxW)}px`;

            const spaceBelow = vh - rect.bottom - gap - 10;
            const spaceAbove = rect.top - gap - 10;
            const estimatedHeight = Math.min(this.menuEl.scrollHeight || (this.options.length * 40 + 16), maxMenuHeight);
            const openUp = spaceBelow < Math.min(estimatedHeight, 180) && spaceAbove > spaceBelow;

            this.menuEl.classList.toggle('is-dropup', openUp);

            if (openUp) {
                const avail = Math.max(110, Math.min(maxMenuHeight, spaceAbove));
                this.menuEl.style.maxHeight = `${Math.round(avail)}px`;
                this.menuEl.style.top = 'auto';
                this.menuEl.style.bottom = `${Math.round(vh - rect.top + gap)}px`;
            } else {
                const avail = Math.max(110, Math.min(maxMenuHeight, spaceBelow));
                this.menuEl.style.maxHeight = `${Math.round(avail)}px`;
                this.menuEl.style.bottom = 'auto';
                this.menuEl.style.top = `${Math.round(rect.bottom + gap)}px`;
            }

            const menuWidth = Math.max(minW, Math.min(this.menuEl.offsetWidth || minW, maxW));
            let left = rect.left;
            if (left + menuWidth > vw - 12) {
                left = Math.max(12, vw - 12 - menuWidth);
            }
            this.menuEl.style.left = `${Math.round(left)}px`;
        }

        open() {
            if (this._disabled || this.isOpen) return;
            closeAll(this);
            this._ensureMenuMounted();
            this._positionMenu();

            this.isOpen = true;
            activeInstance = this;
            this.el.classList.add('is-open');
            this.triggerEl.setAttribute('aria-expanded', 'true');

            // 强制回流后添加 is-open，确保展开过渡动画稳定触发
            void this.menuEl.offsetHeight;
            this.menuEl.classList.add('is-open');

            const selIdx = this.options.findIndex(o => o.value === this._value);
            this._setFocusedIndex(selIdx >= 0 ? selIdx : 0);
        }

        close() {
            if (!this.isOpen) return;
            this.isOpen = false;
            if (activeInstance === this) {
                activeInstance = null;
            }
            this.el.classList.remove('is-open');
            this.triggerEl.setAttribute('aria-expanded', 'false');
            this.menuEl.classList.remove('is-open');
            this.focusedIndex = -1;
            this.menuEl.querySelectorAll('.l4d2-select-option.is-focused').forEach(b => b.classList.remove('is-focused'));
        }

        toggle() {
            if (this.isOpen) this.close();
            else this.open();
        }

        setOptions(newOptions, nextValue) {
            this.options = (newOptions || []).map(item => (
                typeof item === 'string'
                    ? { value: item, label: item }
                    : { value: String(item.value ?? ''), label: String(item.label ?? item.value ?? '') }
            ));
            if (nextValue !== undefined) {
                this._value = String(nextValue);
            } else if (!this.options.some(o => o.value === this._value)) {
                this._value = this.options[0]?.value ?? '';
            }
            this._renderMenuOptions();
            this._syncDisplay();
        }

        updateOptionLabel(val, newLabel) {
            const target = this.options.find(o => o.value === String(val ?? ''));
            if (!target) return;
            target.label = String(newLabel ?? '');
            this._renderMenuOptions();
            this._syncDisplay();
        }

        setDisabled(disabled) {
            this._disabled = Boolean(disabled);
            this.triggerEl.disabled = this._disabled;
            this.el.classList.toggle('is-disabled', this._disabled);
            if (this._disabled) this.close();
        }

        destroy() {
            this.close();
            if (this.menuEl && this.menuEl.parentNode) {
                this.menuEl.parentNode.removeChild(this.menuEl);
            }
            instances.delete(this);
        }

        _defineDomApi() {
            const self = this;
            Object.defineProperty(this.el, 'value', {
                configurable: true,
                get() {
                    return self._value;
                },
                set(v) {
                    self._selectValue(v, false);
                }
            });
            Object.defineProperty(this.el, 'disabled', {
                configurable: true,
                get() {
                    return self._disabled;
                },
                set(v) {
                    self.setDisabled(v);
                }
            });
            this.el.setOptions = (opts, val) => self.setOptions(opts, val);
            this.el.updateOptionLabel = (val, label) => self.updateOptionLabel(val, label);
            this.el.open = () => self.open();
            this.el.close = () => self.close();
            this.el._l4d2Select = self;
        }

        _bindEvents() {
            this.triggerEl.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                this.toggle();
            });

            this.triggerEl.addEventListener('keydown', (e) => {
                if (this._disabled) return;
                if (e.key === 'ArrowDown') {
                    e.preventDefault();
                    if (!this.isOpen) this.open();
                    else this._setFocusedIndex(this.focusedIndex + 1);
                } else if (e.key === 'ArrowUp') {
                    e.preventDefault();
                    if (!this.isOpen) this.open();
                    else this._setFocusedIndex(this.focusedIndex - 1);
                } else if (e.key === 'Enter' || e.key === ' ') {
                    if (this.isOpen) {
                        e.preventDefault();
                        const opt = this.options[this.focusedIndex];
                        if (opt) this._selectValue(opt.value, true);
                        this.close();
                    } else if (e.key === ' ') {
                        e.preventDefault();
                        this.open();
                    }
                } else if (e.key === 'Escape' && this.isOpen) {
                    e.preventDefault();
                    e.stopPropagation();
                    this.close();
                } else if (e.key === 'Tab' && this.isOpen) {
                    this.close();
                }
            });
        }
    }

    function initElement(el) {
        if (!el || el._l4d2Select) return el?._l4d2Select || null;
        return new CustomSelectInstance(el);
    }

    function initAll(root = document) {
        cleanupDetached();
        if (!root) return;
        const nodes = root.matches && root.matches('[data-l4d2-select]')
            ? [root]
            : Array.from(root.querySelectorAll('[data-l4d2-select]'));
        nodes.forEach(initElement);
    }

    function renderHtml({ id = '', options = [], value = undefined, className = '', style = '', ariaLabel = '' } = {}) {
        const normalized = options.map(opt => (
            typeof opt === 'string'
                ? { value: opt, label: opt }
                : { value: String(opt.value ?? ''), label: String(opt.label ?? opt.value ?? '') }
        ));
        const activeVal = value !== undefined && normalized.some(o => o.value === String(value))
            ? String(value)
            : (normalized[0]?.value ?? '');
        const activeOpt = normalized.find(o => o.value === activeVal) || { value: '', label: '' };

        const idAttr = id ? ` id="${escapeHtml(id)}"` : '';
        const cls = ['l4d2-select', className].filter(Boolean).join(' ');
        const styleAttr = style ? ` style="${escapeHtml(style)}"` : '';
        const ariaAttr = ariaLabel ? ` aria-label="${escapeHtml(ariaLabel)}"` : '';

        return `
            <div class="${escapeHtml(cls)}"${idAttr} data-l4d2-select data-value="${escapeHtml(activeVal)}"${styleAttr}${ariaAttr}>
                <button type="button" class="l4d2-select-trigger" aria-haspopup="listbox" aria-expanded="false">
                    <span class="l4d2-select-value" title="${escapeHtml(activeOpt.label)}">${escapeHtml(activeOpt.label)}</span>
                    <span class="l4d2-select-caret" aria-hidden="true">${CARET_SVG}</span>
                </button>
                <div class="l4d2-select-options" hidden>
                    ${normalized.map(o => `<span data-value="${escapeHtml(o.value)}"${o.value === activeVal ? ' data-selected' : ''}>${escapeHtml(o.label)}</span>`).join('')}
                </div>
            </div>
        `.trim();
    }

    // 全局外部点击、label 联动、Esc、窗口尺寸变化与滚动重定位
    document.addEventListener('click', (e) => {
        const label = e.target.closest('label[for]');
        if (label) {
            const targetId = label.getAttribute('for');
            const targetEl = targetId ? document.getElementById(targetId) : null;
            if (targetEl && targetEl._l4d2Select) {
                e.preventDefault();
                targetEl._l4d2Select.triggerEl.focus();
                targetEl._l4d2Select.toggle();
                return;
            }
        }
        if (!activeInstance) return;
        if (activeInstance.el.contains(e.target) || activeInstance.menuEl.contains(e.target)) {
            return;
        }
        closeAll();
    });

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && activeInstance) {
            e.preventDefault();
            e.stopPropagation();
            const cur = activeInstance;
            cur.close();
            cur.triggerEl.focus();
        }
    }, true);

    window.addEventListener('resize', () => {
        if (activeInstance) activeInstance._positionMenu();
    });

    window.addEventListener('scroll', (e) => {
        if (!activeInstance) return;
        if (activeInstance.menuEl.contains(e.target)) return;
        activeInstance._positionMenu();
    }, true);

    function renderNumberHtml({ id = '', value = '', min = '', max = '', step = '1', placeholder = '', className = '', wrapperId = '', wrapperStyle = '' } = {}) {
        const attrs = [
            id ? `id="${escapeHtml(id)}"` : '',
            'type="number"',
            'class="l4d2-number-input"',
            min !== '' && min !== undefined && min !== null ? `min="${escapeHtml(min)}"` : '',
            max !== '' && max !== undefined && max !== null ? `max="${escapeHtml(max)}"` : '',
            step !== '' && step !== undefined && step !== null ? `step="${escapeHtml(step)}"` : '',
            value !== '' && value !== undefined && value !== null ? `value="${escapeHtml(value)}"` : '',
            placeholder ? `placeholder="${escapeHtml(placeholder)}"` : ''
        ].filter(Boolean).join(' ');
        const wrapIdAttr = wrapperId ? ` id="${escapeHtml(wrapperId)}"` : '';
        const wrapCls = ['l4d2-number-field', className].filter(Boolean).join(' ');
        const wrapStyleAttr = wrapperStyle ? ` style="${escapeHtml(wrapperStyle)}"` : '';
        return `
            <div${wrapIdAttr} class="${escapeHtml(wrapCls)}"${wrapStyleAttr}>
                <input ${attrs}>
                <div class="l4d2-number-steppers" aria-hidden="true">
                    <button type="button" class="l4d2-number-step" data-step="up" tabindex="-1">
                        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="18 15 12 9 6 15"></polyline></svg>
                    </button>
                    <button type="button" class="l4d2-number-step" data-step="down" tabindex="-1">
                        <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"></polyline></svg>
                    </button>
                </div>
            </div>
        `.trim();
    }

    document.addEventListener('click', (e) => {
        const stepBtn = e.target.closest('.l4d2-number-field .l4d2-number-step');
        if (!stepBtn || stepBtn.disabled) return;
        const field = stepBtn.closest('.l4d2-number-field');
        const input = field ? field.querySelector('input[type="number"]') : null;
        if (!input || input.disabled) return;

        const step = input.step && input.step !== 'any' ? Number(input.step) : 1;
        const safeStep = Number.isFinite(step) && step > 0 ? step : 1;
        const hasMin = input.min !== '';
        const hasMax = input.max !== '';
        const min = hasMin ? Number(input.min) : -Infinity;
        const max = hasMax ? Number(input.max) : Infinity;

        const parsed = parseFloat(input.value);
        const dir = stepBtn.dataset.step === 'up' ? 1 : -1;
        let next;
        if (!Number.isFinite(parsed)) {
            next = dir > 0 ? (hasMin ? min : safeStep) : (hasMin ? min : 0);
        } else {
            next = parsed + dir * safeStep;
        }
        if (hasMin && next < min) next = min;
        if (hasMax && next > max) next = max;

        const nextStr = String(next);
        if (input.value !== nextStr) {
            input.value = nextStr;
            input.dispatchEvent(new Event('input', { bubbles: true }));
            input.dispatchEvent(new Event('change', { bubbles: true }));
        }
        input.focus();
    });

    window.L4D2Number = {
        renderHtml: renderNumberHtml
    };

    window.L4D2Select = {
        initElement,
        initAll,
        renderHtml,
        closeAll
    };

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', () => initAll(document));
    } else {
        initAll(document);
    }
})();
