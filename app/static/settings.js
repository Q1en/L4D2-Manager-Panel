(() => {
    /**
     * 模块化设置中心脚本
     * 架构分为两部分：
     * 1. PANEL_MODULES: 各设置分组对应的右侧表单渲染器模块
     * 2. SETTINGS_TABS: 左侧分组 Tab 配置数组（新增分类只需注册模块并追加数组项）
     */

    const TAB_ICONS = {
        layout: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line><line x1="9" y1="21" x2="9" y2="9"></line></svg>',
        server: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect><rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect><line x1="6" y1="6" x2="6.01" y2="6"></line><line x1="6" y1="18" x2="6.01" y2="18"></line></svg>',
        shield: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>',
        clock: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>'
    };

    const t = (key, params) => (window.L4D2I18n ? window.L4D2I18n.t(key, params) : key);
    let liveBadgeTimer = null;

    function flashLiveSavedBadge(container) {
        const badgeEl = container.querySelector('#settingsLiveBadge');
        if (!badgeEl) return;
        badgeEl.classList.add('is-visible');
        clearTimeout(liveBadgeTimer);
        liveBadgeTimer = setTimeout(() => {
            badgeEl.classList.remove('is-visible');
        }, 1800);
    }

    // ==================== 1. 右侧面板内容渲染模块 ====================
    const PANEL_MODULES = {
        /**
         * 「界面与导航」设置模块（包含全局导航模式可视化单选卡片 + 界面多语言选择）
         */
        appearance(container) {
            const currentMode = window.L4D2NavMode ? window.L4D2NavMode.getMode() : 'dashboard';
            const currentLang = window.L4D2I18n ? window.L4D2I18n.getLang() : 'zh-CN';

            container.innerHTML = `
                <div class="setting-group-block">
                    <div class="setting-group-head">
                        <h3 class="setting-group-label" data-i18n="set.nav.group_title">${t('set.nav.group_title')}</h3>
                        <span id="settingsLiveBadge" class="setting-live-status" aria-live="polite">
                            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                                <polyline points="20 6 9 17 4 12"></polyline>
                            </svg>
                            <span data-i18n="set.saved_live">${t('set.saved_live')}</span>
                        </span>
                    </div>

                    <div class="nav-mode-radio-grid" role="radiogroup" aria-label="全局导航模式选择">
                        <!-- 选项一：顶部全局导航栏模式 -->
                        <button
                            type="button"
                            class="nav-mode-radio-card ${currentMode === 'navbar' ? 'is-selected' : ''}"
                            data-mode-option="navbar"
                            role="radio"
                            aria-checked="${currentMode === 'navbar' ? 'true' : 'false'}"
                        >
                            <div class="mode-wireframe" aria-hidden="true">
                                <div class="wf-topbar">
                                    <span class="wf-brand">
                                        <span class="wf-brand-box"></span>
                                        <span class="wf-brand-line"></span>
                                    </span>
                                    <span class="wf-nav-links">
                                        <span class="wf-nav-pill wf-nav-pill--active"></span>
                                        <span class="wf-nav-pill"></span>
                                        <span class="wf-nav-pill"></span>
                                        <span class="wf-nav-pill"></span>
                                    </span>
                                    <span class="wf-nav-actions">
                                        <span class="wf-gear-dot"></span>
                                        <span class="wf-logout-pill"></span>
                                    </span>
                                </div>
                                <div class="wf-navbar-canvas">
                                    <div class="wf-main-surface"></div>
                                    <div class="wf-sub-row">
                                        <div class="wf-sub-card"></div>
                                        <div class="wf-sub-card"></div>
                                    </div>
                                </div>
                            </div>

                            <div class="mode-card-meta">
                                <div class="mode-card-title-row">
                                    <div class="mode-card-title-group">
                                        <span class="mode-card-title" data-i18n="set.nav.navbar_title">${t('set.nav.navbar_title')}</span>
                                    </div>
                                    <span class="mode-check-indicator" aria-hidden="true">
                                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                                            <polyline points="20 6 9 17 4 12"></polyline>
                                        </svg>
                                    </span>
                                </div>
                                <p class="mode-card-desc" data-i18n="set.nav.navbar_desc">${t('set.nav.navbar_desc')}</p>
                            </div>
                        </button>

                        <!-- 选项二：Dashboard 卡片模式（默认） -->
                        <button
                            type="button"
                            class="nav-mode-radio-card ${currentMode === 'dashboard' ? 'is-selected' : ''}"
                            data-mode-option="dashboard"
                            role="radio"
                            aria-checked="${currentMode === 'dashboard' ? 'true' : 'false'}"
                        >
                            <div class="mode-wireframe" aria-hidden="true">
                                <div class="wf-dashboard-canvas">
                                    <div class="wf-classic-head">
                                        <span class="wf-classic-title"></span>
                                        <span class="wf-nav-actions">
                                            <span class="wf-gear-dot"></span>
                                            <span class="wf-logout-pill"></span>
                                        </span>
                                    </div>
                                    <div class="wf-kpi-mini-grid">
                                        <span class="wf-kpi-tile"></span>
                                        <span class="wf-kpi-tile"></span>
                                        <span class="wf-kpi-tile"></span>
                                        <span class="wf-kpi-tile"></span>
                                    </div>
                                    <div class="wf-inst-mini-grid">
                                        <span class="wf-inst-tile">
                                            <span class="wf-inst-tag-strip">
                                                <span class="wf-mini-tag-green"></span>
                                                <span class="wf-mini-tag-blue"></span>
                                            </span>
                                            <span class="wf-inst-lines"></span>
                                        </span>
                                        <span class="wf-inst-tile">
                                            <span class="wf-inst-tag-strip">
                                                <span class="wf-mini-tag-blue"></span>
                                            </span>
                                            <span class="wf-inst-lines"></span>
                                        </span>
                                    </div>
                                    <div class="wf-feat-mini-grid">
                                        <span class="wf-feat-tile"></span>
                                        <span class="wf-feat-tile"></span>
                                        <span class="wf-feat-tile"></span>
                                        <span class="wf-feat-tile"></span>
                                    </div>
                                </div>
                            </div>

                            <div class="mode-card-meta">
                                <div class="mode-card-title-row">
                                    <div class="mode-card-title-group">
                                        <span class="mode-card-title" data-i18n="set.nav.dash_title">${t('set.nav.dash_title')}</span>
                                        <span class="mode-default-tag" data-i18n="set.default_tag">${t('set.default_tag')}</span>
                                    </div>
                                    <span class="mode-check-indicator" aria-hidden="true">
                                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                                            <polyline points="20 6 9 17 4 12"></polyline>
                                        </svg>
                                    </span>
                                </div>
                                <p class="mode-card-desc" data-i18n="set.nav.dash_desc">${t('set.nav.dash_desc')}</p>
                            </div>
                        </button>
                    </div>
                </div>

                <hr class="setting-group-divider">

                <div class="setting-group-block">
                    <div class="setting-group-head">
                        <h3 class="setting-group-label" data-i18n="set.lang.group_title">${t('set.lang.group_title')}</h3>
                    </div>

                    <div class="lang-radio-grid" role="radiogroup" aria-label="界面语言选择">
                        <button
                            type="button"
                            class="lang-radio-card ${currentLang === 'zh-CN' ? 'is-selected' : ''}"
                            data-lang-option="zh-CN"
                            role="radio"
                            aria-checked="${currentLang === 'zh-CN' ? 'true' : 'false'}"
                        >
                            <span class="lang-glyph-box" aria-hidden="true">文</span>
                            <div class="lang-card-body">
                                <div class="mode-card-title-row">
                                    <div class="mode-card-title-group">
                                        <span class="mode-card-title">${t('set.lang.zh_title')}</span>
                                        <span class="mode-default-tag" data-i18n="set.default_tag">${t('set.default_tag')}</span>
                                    </div>
                                    <span class="mode-check-indicator" aria-hidden="true">
                                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                                            <polyline points="20 6 9 17 4 12"></polyline>
                                        </svg>
                                    </span>
                                </div>
                                <p class="mode-card-desc">${t('set.lang.zh_desc')}</p>
                            </div>
                        </button>

                        <button
                            type="button"
                            class="lang-radio-card ${currentLang === 'en' ? 'is-selected' : ''}"
                            data-lang-option="en"
                            role="radio"
                            aria-checked="${currentLang === 'en' ? 'true' : 'false'}"
                        >
                            <span class="lang-glyph-box" aria-hidden="true">EN</span>
                            <div class="lang-card-body">
                                <div class="mode-card-title-row">
                                    <div class="mode-card-title-group">
                                        <span class="mode-card-title">${t('set.lang.en_title')}</span>
                                    </div>
                                    <span class="mode-check-indicator" aria-hidden="true">
                                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                                            <polyline points="20 6 9 17 4 12"></polyline>
                                        </svg>
                                    </span>
                                </div>
                                <p class="mode-card-desc">${t('set.lang.en_desc')}</p>
                            </div>
                        </button>
                    </div>
                </div>
            `;

            const modeCards = Array.from(container.querySelectorAll('[data-mode-option]'));
            const langCards = Array.from(container.querySelectorAll('[data-lang-option]'));

            function syncModeCards(mode) {
                modeCards.forEach(card => {
                    const selected = card.getAttribute('data-mode-option') === mode;
                    card.classList.toggle('is-selected', selected);
                    card.setAttribute('aria-checked', selected ? 'true' : 'false');
                });
            }

            function syncLangCards(lang) {
                langCards.forEach(card => {
                    const selected = card.getAttribute('data-lang-option') === lang;
                    card.classList.toggle('is-selected', selected);
                    card.setAttribute('aria-checked', selected ? 'true' : 'false');
                });
            }

            modeCards.forEach(card => {
                card.addEventListener('click', () => {
                    const targetMode = card.getAttribute('data-mode-option');
                    const appliedMode = window.L4D2NavMode
                        ? window.L4D2NavMode.setMode(targetMode, true)
                        : targetMode;
                    syncModeCards(appliedMode);
                    flashLiveSavedBadge(container);
                });
            });

            langCards.forEach(card => {
                card.addEventListener('click', () => {
                    const targetLang = card.getAttribute('data-lang-option');
                    const appliedLang = window.L4D2I18n
                        ? window.L4D2I18n.setLang(targetLang, true)
                        : targetLang;
                    syncLangCards(appliedLang);
                    flashLiveSavedBadge(container);
                });
            });
        }
    };

    // ==================== 2. 左侧分组 Tab 配置数组 ====================
    /**
     * 后续扩展示例：只需追加对象并在 PANEL_MODULES 中添加对应渲染函数即可：
     * { id: 'server', titleKey: 'set.tab.server', title: '服务端配置', descKey: '...', icon: 'server', render: PANEL_MODULES.server },
     * { id: 'security', titleKey: 'set.tab.security', title: '安全与账户', descKey: '...', icon: 'shield', render: PANEL_MODULES.security },
     * { id: 'backup', titleKey: 'set.tab.backup', title: '定时备份', descKey: '...', icon: 'clock', render: PANEL_MODULES.backup }
     */
    const SETTINGS_TABS = [
        {
            id: 'appearance',
            titleKey: 'set.tab.appearance',
            title: '界面与导航',
            descKey: 'set.tab.appearance_desc',
            description: '自定义管理面板的全局导航结构与界面显示语言，切换后立即在全站生效。',
            icon: 'layout',
            render: PANEL_MODULES.appearance
        }
    ];

    // ==================== 3. 分组 Tab 控制器 ====================
    function initSettingsPage() {
        if (window.feather) feather.replace();

        const tabNavEl = document.getElementById('settingsTabNav');
        const panelTitleEl = document.getElementById('settingsPanelTitle');
        const panelDescEl = document.getElementById('settingsPanelDesc');
        const panelBodyEl = document.getElementById('settingsPanelBody');

        if (!tabNavEl || !panelBodyEl) return;

        const params = new URLSearchParams(window.location.search);
        const requestedTab = params.get('tab');
        let activeTabId = SETTINGS_TABS.some(tab => tab.id === requestedTab)
            ? requestedTab
            : SETTINGS_TABS[0].id;

        function syncTabLabels() {
            SETTINGS_TABS.forEach(tab => {
                const btnLabel = tabNavEl.querySelector(`[data-settings-tab="${tab.id}"] [data-tab-label]`);
                if (btnLabel) {
                    btnLabel.textContent = tab.titleKey ? t(tab.titleKey) : tab.title;
                }
            });
            const activeTab = SETTINGS_TABS.find(tab => tab.id === activeTabId) || SETTINGS_TABS[0];
            if (activeTab) {
                panelTitleEl.textContent = activeTab.titleKey ? t(activeTab.titleKey) : activeTab.title;
                panelDescEl.textContent = activeTab.descKey ? t(activeTab.descKey) : (activeTab.description || '');
            }
        }

        function activateTab(tabId, updateUrl = true) {
            const tabConfig = SETTINGS_TABS.find(tab => tab.id === tabId) || SETTINGS_TABS[0];
            if (!tabConfig) return;
            activeTabId = tabConfig.id;

            tabNavEl.querySelectorAll('[data-settings-tab]').forEach(btn => {
                const isActive = btn.getAttribute('data-settings-tab') === activeTabId;
                btn.classList.toggle('is-active', isActive);
                btn.setAttribute('aria-selected', isActive ? 'true' : 'false');
            });

            panelTitleEl.textContent = tabConfig.titleKey ? t(tabConfig.titleKey) : tabConfig.title;
            panelDescEl.textContent = tabConfig.descKey ? t(tabConfig.descKey) : (tabConfig.description || '');
            panelBodyEl.innerHTML = '';

            if (typeof tabConfig.render === 'function') {
                tabConfig.render(panelBodyEl);
            }

            if (updateUrl && window.history && window.history.replaceState) {
                const url = new URL(window.location.href);
                if (activeTabId === SETTINGS_TABS[0].id) {
                    url.searchParams.delete('tab');
                } else {
                    url.searchParams.set('tab', activeTabId);
                }
                window.history.replaceState(null, '', url.pathname + url.search);
            }
        }

        // 渲染左侧分组 Tab 列表
        tabNavEl.innerHTML = '';
        SETTINGS_TABS.forEach(tab => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'settings-tab-btn';
            btn.setAttribute('role', 'tab');
            btn.setAttribute('data-settings-tab', tab.id);
            btn.setAttribute('aria-selected', tab.id === activeTabId ? 'true' : 'false');
            btn.innerHTML = `
                <span class="settings-tab-icon" aria-hidden="true">
                    ${TAB_ICONS[tab.icon] || TAB_ICONS.layout}
                </span>
                <span data-tab-label>${tab.titleKey ? t(tab.titleKey) : tab.title}</span>
            `;
            btn.addEventListener('click', () => activateTab(tab.id, true));
            tabNavEl.appendChild(btn);
        });

        window.addEventListener('l4d2:navmodechange', (e) => {
            if (activeTabId !== 'appearance') return;
            const mode = e.detail?.mode || (window.L4D2NavMode ? window.L4D2NavMode.getMode() : 'dashboard');
            panelBodyEl.querySelectorAll('[data-mode-option]').forEach(card => {
                const selected = card.getAttribute('data-mode-option') === mode;
                card.classList.toggle('is-selected', selected);
                card.setAttribute('aria-checked', selected ? 'true' : 'false');
            });
        });

        window.addEventListener('l4d2:langchange', (e) => {
            syncTabLabels();
            if (activeTabId === 'appearance') {
                const lang = e.detail?.lang || (window.L4D2I18n ? window.L4D2I18n.getLang() : 'zh-CN');
                panelBodyEl.querySelectorAll('[data-lang-option]').forEach(card => {
                    const selected = card.getAttribute('data-lang-option') === lang;
                    card.classList.toggle('is-selected', selected);
                    card.setAttribute('aria-checked', selected ? 'true' : 'false');
                });
            }
        });

        activateTab(activeTabId, false);
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initSettingsPage);
    } else {
        initSettingsPage();
    }
})();
