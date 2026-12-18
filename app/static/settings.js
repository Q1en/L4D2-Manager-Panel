(() => {
    /**
     * 模块化设置中心脚本
     * 架构分为两部分：
     * 1. PANEL_MODULES: 各设置分组对应的右侧表单渲染器模块
     * 2. SETTINGS_TABS: 左侧分组 Tab 配置数组（新增分类只需注册模块并追加数组项）
     */

    const TAB_ICONS = {
        layout: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"></rect><line x1="3" y1="9" x2="21" y2="9"></line><line x1="9" y1="21" x2="9" y2="9"></line></svg>',
        download: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>',
        server: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="8" rx="2" ry="2"></rect><rect x="2" y="14" width="20" height="8" rx="2" ry="2"></rect><line x1="6" y1="6" x2="6.01" y2="6"></line><line x1="6" y1="18" x2="6.01" y2="18"></line></svg>',
        shield: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"></path></svg>',
        clock: '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>'
    };

    const t = (key, params) => (window.L4D2I18n ? window.L4D2I18n.t(key, params) : key);

    function escapeHtml(str) {
        return String(str ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function ensureToastStack() {
        let stack = document.getElementById('settingsToastStack');
        if (!stack) {
            stack = document.createElement('div');
            stack.id = 'settingsToastStack';
            stack.className = 'toast-stack';
            stack.setAttribute('aria-live', 'polite');
            document.body.appendChild(stack);
        }
        return stack;
    }

    function showSettingsToast(message) {
        const text = String(message || '').trim();
        if (!text) return;
        const stack = ensureToastStack();
        while (stack.children.length >= 3) {
            stack.firstElementChild.remove();
        }
        const toast = document.createElement('div');
        toast.className = 'toast-item';
        toast.innerHTML = `
            <span class="toast-check" aria-hidden="true">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">
                    <polyline points="20 6 9 17 4 12"></polyline>
                </svg>
            </span>
            <span>${escapeHtml(text)}</span>
        `;
        stack.appendChild(toast);
        setTimeout(() => {
            toast.classList.add('is-leaving');
            setTimeout(() => toast.remove(), 220);
        }, 2000);
    }

    const BUILTIN_SOURCE_LABEL_KEYS = {
        cn: 'set.deploy.src_cn',
        official: 'set.deploy.src_official',
        proxy: 'set.deploy.src_proxy'
    };

    function getSourceDisplayName(src) {
        if (src && src.builtin && BUILTIN_SOURCE_LABEL_KEYS[src.id]) {
            return t(BUILTIN_SOURCE_LABEL_KEYS[src.id]);
        }
        return (src && src.name ? String(src.name).trim() : '') || t('set.deploy.custom_tag');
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
                    showSettingsToast(t('set.saved_live'));
                });
            });

            langCards.forEach(card => {
                card.addEventListener('click', () => {
                    const targetLang = card.getAttribute('data-lang-option');
                    const appliedLang = window.L4D2I18n
                        ? window.L4D2I18n.setLang(targetLang, true)
                        : targetLang;
                    syncLangCards(appliedLang);
                    showSettingsToast(t('set.saved_live'));
                });
            });
        },

        /**
         * 「部署与下载」设置模块（服务器下载方式切换 + Steam 账户配置 + SteamCMD 多源回退顺序配置）
         */
        deploy(container) {
            const renderToken = Symbol('deploy-render');
            container._deployRenderToken = renderToken;

            let currentMode = 'hybrid_4step';
            let savedSources = [];
            let draftSources = [];
            let envInfo = {
                steam_account_configured: false,
                steam_user: '',
                source: 'none',
                env_steam_configured: false,
                env_steam_user: ''
            };
            let savedAccount = { username: '', has_password: false, configured: false };
            let draftAccountUser = '';
            let draftAccountPass = '';
            let showAccountPass = false;
            let accountDirty = false;
            let isSavingAccount = false;

            let sourcesDirty = false;
            let isSavingSources = false;
            let isSavingMode = false;

            const isStillActive = () => container._deployRenderToken === renderToken && container.isConnected;

            function serializeSourcesForCompare(sources) {
                return JSON.stringify(
                    (sources || []).map(item => ({
                        id: String(item.id || '').trim(),
                        name: String(item.name || '').trim(),
                        url: String(item.url || '').trim(),
                        enabled: Boolean(item.enabled),
                        builtin: Boolean(item.builtin)
                    }))
                );
            }

            function recomputeSourcesDirty() {
                sourcesDirty = serializeSourcesForCompare(draftSources) !== serializeSourcesForCompare(savedSources);
                return sourcesDirty;
            }

            function recomputeAccountDirty() {
                const trimmedUser = String(draftAccountUser || '').trim();
                const savedUser = String(savedAccount.username || '').trim();
                const hasNewPass = String(draftAccountPass || '').length > 0;
                accountDirty = (trimmedUser !== savedUser) || hasNewPass;
                return accountDirty;
            }

            function renderLoading() {
                container.innerHTML = `
                    <div class="deploy-state-box">
                        <span>${escapeHtml(t('set.deploy.loading'))}</span>
                    </div>
                `;
            }

            function renderLoadError(msg) {
                container.innerHTML = `
                    <div class="deploy-state-box">
                        <span>${escapeHtml(msg || t('set.deploy.load_failed'))}</span>
                        <button type="button" class="sources-btn" id="deployRetryLoadBtn">${escapeHtml(t('set.deploy.retry'))}</button>
                    </div>
                `;
                const retryBtn = container.querySelector('#deployRetryLoadBtn');
                if (retryBtn) retryBtn.addEventListener('click', fetchAndRender);
            }

            function setSourcesError(msg) {
                const banner = container.querySelector('#sourcesErrorBanner');
                if (!banner) return;
                if (msg) {
                    banner.textContent = msg;
                    banner.classList.add('is-visible');
                } else {
                    banner.textContent = '';
                    banner.classList.remove('is-visible');
                }
            }

            function setAccountError(msg) {
                const banner = container.querySelector('#steamAccountErrorBanner');
                if (!banner) return;
                if (msg) {
                    banner.textContent = msg;
                    banner.classList.add('is-visible');
                } else {
                    banner.textContent = '';
                    banner.classList.remove('is-visible');
                }
            }

            function syncEnvPill() {
                const pillEl = container.querySelector('#deployEnvPill');
                if (!pillEl) return;
                const configured = Boolean(envInfo && envInfo.steam_account_configured);
                pillEl.classList.toggle('has-account', configured);
                const textEl = pillEl.querySelector('[data-env-pill-text]');
                if (textEl) {
                    textEl.textContent = configured
                        ? t('set.deploy.env_account', { user: envInfo.steam_user })
                        : t('set.deploy.env_anonymous');
                }
            }

            function syncAccountUI() {
                recomputeAccountDirty();

                const sourceBadge = container.querySelector('#steamAccountSourceBadge');
                if (sourceBadge) {
                    const src = (envInfo && envInfo.source) || 'none';
                    sourceBadge.classList.remove('is-panel', 'is-env');
                    if (src === 'panel') {
                        sourceBadge.classList.add('is-panel');
                        sourceBadge.textContent = t('set.deploy.account_source_panel');
                    } else if (src === 'env') {
                        sourceBadge.classList.add('is-env');
                        sourceBadge.textContent = t('set.deploy.account_source_env');
                    } else {
                        sourceBadge.textContent = t('set.deploy.account_source_none');
                    }
                }

                const noteEl = container.querySelector('#steamAccountEnvNote');
                if (noteEl) {
                    if (envInfo && envInfo.env_steam_configured) {
                        const noteText = envInfo.source === 'panel'
                            ? t('set.deploy.account_env_override_note', { user: envInfo.env_steam_user })
                            : t('set.deploy.account_env_active_note', { user: envInfo.env_steam_user });
                        noteEl.textContent = noteText;
                        noteEl.classList.add('is-visible');
                    } else {
                        noteEl.textContent = '';
                        noteEl.classList.remove('is-visible');
                    }
                }

                const passInput = container.querySelector('#steamAccountPass');
                if (passInput) {
                    passInput.type = showAccountPass ? 'text' : 'password';
                    passInput.placeholder = savedAccount.configured
                        ? t('set.deploy.account_pass_saved_ph')
                        : t('set.deploy.account_pass_ph');
                }

                const toggleBtn = container.querySelector('#btnToggleSteamPass');
                if (toggleBtn) {
                    toggleBtn.setAttribute('aria-pressed', showAccountPass ? 'true' : 'false');
                    toggleBtn.innerHTML = showAccountPass
                        ? '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94"></path><path d="M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19"></path><line x1="1" y1="1" x2="23" y2="23"></line></svg>'
                        : '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"></path><circle cx="12" cy="12" r="3"></circle></svg>';
                }

                const dirtyEl = container.querySelector('#steamAccountDirtyHint');
                if (dirtyEl) dirtyEl.classList.toggle('is-visible', accountDirty);

                const saveBtn = container.querySelector('#btnSaveSteamAccount');
                if (saveBtn) {
                    saveBtn.disabled = isSavingAccount || !accountDirty;
                    const labelEl = saveBtn.querySelector('[data-btn-label]');
                    if (labelEl) {
                        labelEl.textContent = isSavingAccount
                            ? t('set.deploy.saving')
                            : t('set.deploy.account_save');
                    }
                }

                const clearBtn = container.querySelector('#btnClearSteamAccount');
                if (clearBtn) {
                    clearBtn.disabled = isSavingAccount || !savedAccount.configured;
                }

                syncEnvPill();
            }

            function syncDirtyIndicator() {
                recomputeSourcesDirty();
                const dirtyEl = container.querySelector('#sourcesDirtyHint');
                const saveBtn = container.querySelector('#btnSaveSources');
                if (dirtyEl) dirtyEl.classList.toggle('is-visible', sourcesDirty);
                if (saveBtn) {
                    saveBtn.disabled = isSavingSources || !sourcesDirty;
                    const labelEl = saveBtn.querySelector('[data-btn-label]');
                    if (labelEl) {
                        labelEl.textContent = isSavingSources
                            ? t('set.deploy.saving')
                            : t('set.deploy.save_sources');
                    }
                }
            }

            function renderFallbackChain() {
                const chainEl = container.querySelector('#sourcesFallbackChain');
                if (!chainEl) return;
                const enabled = draftSources.filter(item => item.enabled);
                if (!enabled.length) {
                    chainEl.innerHTML = `<span class="sources-chain-empty">${escapeHtml(t('set.deploy.chain_empty'))}</span>`;
                    return;
                }
                chainEl.innerHTML = enabled.map((item, idx) => {
                    const pill = `<span class="sources-chain-pill"><span class="sources-chain-index">${idx + 1}.</span><span>${escapeHtml(getSourceDisplayName(item))}</span></span>`;
                    return idx > 0
                        ? `<span class="sources-chain-arrow" aria-hidden="true">→</span>${pill}`
                        : pill;
                }).join('');
            }

            function renderSourceList(focusCustomIndex = -1) {
                const listEl = container.querySelector('#steamcmdSourceList');
                if (!listEl) return;

                let enabledCounter = 0;
                listEl.innerHTML = draftSources.map((src, idx) => {
                    const enabledNum = src.enabled ? ++enabledCounter : null;
                    const isFirst = idx === 0;
                    const isLast = idx === draftSources.length - 1;
                    const displayName = getSourceDisplayName(src);

                    const nameControl = src.builtin
                        ? `<span class="source-name-text">${escapeHtml(displayName)}</span>
                           <span class="source-tag">${escapeHtml(t('set.deploy.builtin_tag'))}</span>`
                        : `<input
                               type="text"
                               class="source-name-input"
                               data-source-field="name"
                               data-source-idx="${idx}"
                               value="${escapeHtml(src.name || '')}"
                               placeholder="${escapeHtml(t('set.deploy.name_ph'))}"
                               maxlength="60"
                           />
                           <span class="source-tag source-tag--custom">${escapeHtml(t('set.deploy.custom_tag'))}</span>`;

                    const disabledTag = !src.enabled
                        ? `<span class="source-tag source-tag--disabled">${escapeHtml(t('set.deploy.disabled_tag'))}</span>`
                        : '';

                    const deleteBtn = !src.builtin
                        ? `<button
                               type="button"
                               class="source-icon-btn source-icon-btn--danger"
                               data-source-act="delete"
                               data-source-idx="${idx}"
                               title="${escapeHtml(t('set.deploy.delete_source'))}"
                               aria-label="${escapeHtml(t('set.deploy.delete_source'))}"
                           >
                               <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                                   <polyline points="3 6 5 6 21 6"></polyline>
                                   <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path>
                                   <path d="M10 11v6"></path>
                                   <path d="M14 11v6"></path>
                               </svg>
                           </button>`
                        : '';

                    return `
                        <div class="source-item-row ${src.enabled ? '' : 'is-disabled'}" data-source-row="${idx}">
                            <span class="source-order-badge" aria-label="Priority">${enabledNum ? `#${enabledNum}` : '—'}</span>

                            <label class="source-switch" title="${escapeHtml(t('set.deploy.toggle_source'))}">
                                <input
                                    type="checkbox"
                                    data-source-field="enabled"
                                    data-source-idx="${idx}"
                                    ${src.enabled ? 'checked' : ''}
                                    aria-label="${escapeHtml(t('set.deploy.toggle_source'))}"
                                />
                                <span class="source-switch-track"></span>
                            </label>

                            <div class="source-item-fields">
                                <div class="source-name-row">
                                    ${nameControl}
                                    ${disabledTag}
                                </div>
                                <input
                                    type="url"
                                    class="source-url-input"
                                    data-source-field="url"
                                    data-source-idx="${idx}"
                                    value="${escapeHtml(src.url || '')}"
                                    placeholder="${escapeHtml(t('set.deploy.url_ph'))}"
                                    maxlength="512"
                                    spellcheck="false"
                                />
                            </div>

                            <div class="source-item-actions">
                                <button
                                    type="button"
                                    class="source-icon-btn"
                                    data-source-act="up"
                                    data-source-idx="${idx}"
                                    ${isFirst ? 'disabled' : ''}
                                    title="${escapeHtml(t('set.deploy.move_up'))}"
                                    aria-label="${escapeHtml(t('set.deploy.move_up'))}"
                                >
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                                        <polyline points="18 15 12 9 6 15"></polyline>
                                    </svg>
                                </button>
                                <button
                                    type="button"
                                    class="source-icon-btn"
                                    data-source-act="down"
                                    data-source-idx="${idx}"
                                    ${isLast ? 'disabled' : ''}
                                    title="${escapeHtml(t('set.deploy.move_down'))}"
                                    aria-label="${escapeHtml(t('set.deploy.move_down'))}"
                                >
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                                        <polyline points="6 9 12 15 18 9"></polyline>
                                    </svg>
                                </button>
                                ${deleteBtn}
                            </div>
                        </div>
                    `;
                }).join('');

                listEl.querySelectorAll('[data-source-field="enabled"]').forEach(chk => {
                    chk.addEventListener('change', () => {
                        const idx = Number(chk.getAttribute('data-source-idx'));
                        if (!draftSources[idx]) return;
                        draftSources[idx].enabled = chk.checked;
                        setSourcesError('');
                        renderSourceList();
                        renderFallbackChain();
                        syncDirtyIndicator();
                    });
                });

                listEl.querySelectorAll('[data-source-field="name"]').forEach(input => {
                    input.addEventListener('input', () => {
                        const idx = Number(input.getAttribute('data-source-idx'));
                        if (!draftSources[idx]) return;
                        draftSources[idx].name = input.value;
                        setSourcesError('');
                        renderFallbackChain();
                        syncDirtyIndicator();
                    });
                });

                listEl.querySelectorAll('[data-source-field="url"]').forEach(input => {
                    input.addEventListener('input', () => {
                        const idx = Number(input.getAttribute('data-source-idx'));
                        if (!draftSources[idx]) return;
                        draftSources[idx].url = input.value;
                        setSourcesError('');
                        syncDirtyIndicator();
                    });
                });

                listEl.querySelectorAll('[data-source-act]').forEach(btn => {
                    btn.addEventListener('click', () => {
                        const idx = Number(btn.getAttribute('data-source-idx'));
                        const act = btn.getAttribute('data-source-act');
                        if (act === 'up' && idx > 0) {
                            const tmp = draftSources[idx - 1];
                            draftSources[idx - 1] = draftSources[idx];
                            draftSources[idx] = tmp;
                        } else if (act === 'down' && idx < draftSources.length - 1) {
                            const tmp = draftSources[idx + 1];
                            draftSources[idx + 1] = draftSources[idx];
                            draftSources[idx] = tmp;
                        } else if (act === 'delete' && draftSources[idx] && !draftSources[idx].builtin) {
                            draftSources.splice(idx, 1);
                        } else {
                            return;
                        }
                        setSourcesError('');
                        renderSourceList();
                        renderFallbackChain();
                        syncDirtyIndicator();
                    });
                });

                const addBtn = container.querySelector('#btnAddCustomSource');
                if (addBtn) {
                    addBtn.disabled = draftSources.length >= 10;
                }

                if (focusCustomIndex >= 0) {
                    const targetInput = listEl.querySelector(`[data-source-field="name"][data-source-idx="${focusCustomIndex}"]`);
                    if (targetInput) targetInput.focus();
                }
            }

            function syncModeDependentVisibility(mode = currentMode) {
                const isStandardMode = mode === 'default';
                const pillEl = container.querySelector('#deployEnvPill');
                const dividerEl = container.querySelector('#steamAccountDivider');
                const sectionEl = container.querySelector('#steamAccountSection');
                if (pillEl) pillEl.hidden = !isStandardMode;
                if (dividerEl) dividerEl.hidden = !isStandardMode;
                if (sectionEl) sectionEl.hidden = !isStandardMode;
            }

            function syncModeCards(mode) {
                container.querySelectorAll('[data-deploy-mode]').forEach(card => {
                    const selected = card.getAttribute('data-deploy-mode') === mode;
                    card.classList.toggle('is-selected', selected);
                    card.setAttribute('aria-checked', selected ? 'true' : 'false');
                });
                syncModeDependentVisibility(mode);
            }

            async function saveDeployMode(targetMode) {
                if (isSavingMode || targetMode === currentMode) return;
                const previousMode = currentMode;
                isSavingMode = true;
                currentMode = targetMode;
                syncModeCards(currentMode);

                try {
                    const res = await fetch('/api/settings/deploy', {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ deploy_mode: targetMode })
                    });
                    const data = await res.json();
                    if (!isStillActive()) return;
                    if (!res.ok || !data.success) {
                        throw new Error(data.error || t('set.deploy.err_save_failed'));
                    }
                    currentMode = data.deploy_mode || targetMode;
                    syncModeCards(currentMode);
                    showSettingsToast(t('set.saved_live'));
                } catch (err) {
                    if (!isStillActive()) return;
                    currentMode = previousMode;
                    syncModeCards(currentMode);
                    setSourcesError(err.message || t('set.deploy.err_save_failed'));
                } finally {
                    isSavingMode = false;
                }
            }

            async function saveSteamAccount() {
                if (isSavingAccount) return;
                const trimmedUser = String(draftAccountUser || '').trim();
                const rawPass = String(draftAccountPass || '');

                if (!trimmedUser && !rawPass) {
                    if (savedAccount.configured) {
                        await clearSteamAccount();
                    } else {
                        setAccountError(t('set.deploy.account_err_user'));
                    }
                    return;
                }
                if (!trimmedUser) {
                    setAccountError(t('set.deploy.account_err_user'));
                    return;
                }
                const canKeepExistingPass = savedAccount.configured && savedAccount.username === trimmedUser;
                if (!rawPass && !canKeepExistingPass) {
                    setAccountError(t('set.deploy.account_err_pass'));
                    return;
                }

                isSavingAccount = true;
                setAccountError('');
                syncAccountUI();

                try {
                    const res = await fetch('/api/settings/deploy', {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            steam_account: {
                                username: trimmedUser,
                                password: rawPass
                            }
                        })
                    });
                    const data = await res.json();
                    if (!isStillActive()) return;
                    if (!res.ok || !data.success) {
                        throw new Error(data.error || t('set.deploy.err_save_failed'));
                    }
                    savedAccount = data.steam_account || { username: '', has_password: false, configured: false };
                    envInfo = data.env_info || envInfo;
                    draftAccountUser = savedAccount.username || '';
                    draftAccountPass = '';
                    showAccountPass = false;

                    const userInput = container.querySelector('#steamAccountUser');
                    const passInput = container.querySelector('#steamAccountPass');
                    if (userInput) userInput.value = draftAccountUser;
                    if (passInput) passInput.value = '';

                    showSettingsToast(t('set.deploy.account_saved_ok'));
                } catch (err) {
                    if (!isStillActive()) return;
                    setAccountError(err.message || t('set.deploy.err_save_failed'));
                } finally {
                    isSavingAccount = false;
                    if (isStillActive()) syncAccountUI();
                }
            }

            async function clearSteamAccount() {
                if (isSavingAccount || !savedAccount.configured) return;
                isSavingAccount = true;
                setAccountError('');
                syncAccountUI();

                try {
                    const res = await fetch('/api/settings/deploy', {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({
                            steam_account: { clear: true }
                        })
                    });
                    const data = await res.json();
                    if (!isStillActive()) return;
                    if (!res.ok || !data.success) {
                        throw new Error(data.error || t('set.deploy.err_save_failed'));
                    }
                    savedAccount = data.steam_account || { username: '', has_password: false, configured: false };
                    envInfo = data.env_info || envInfo;
                    draftAccountUser = '';
                    draftAccountPass = '';
                    showAccountPass = false;

                    const userInput = container.querySelector('#steamAccountUser');
                    const passInput = container.querySelector('#steamAccountPass');
                    if (userInput) userInput.value = '';
                    if (passInput) passInput.value = '';

                    showSettingsToast(t('set.deploy.account_cleared_ok'));
                } catch (err) {
                    if (!isStillActive()) return;
                    setAccountError(err.message || t('set.deploy.err_save_failed'));
                } finally {
                    isSavingAccount = false;
                    if (isStillActive()) syncAccountUI();
                }
            }

            async function saveSources() {
                if (isSavingSources) return;
                if (!draftSources.some(item => item.enabled)) {
                    setSourcesError(t('set.deploy.err_min_enabled'));
                    return;
                }

                isSavingSources = true;
                setSourcesError('');
                syncDirtyIndicator();

                try {
                    const res = await fetch('/api/settings/deploy', {
                        method: 'PUT',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ steamcmd_sources: draftSources })
                    });
                    const data = await res.json();
                    if (!isStillActive()) return;
                    if (!res.ok || !data.success) {
                        throw new Error(data.error || t('set.deploy.err_save_failed'));
                    }
                    savedSources = (data.steamcmd_sources || []).map(item => ({ ...item }));
                    draftSources = savedSources.map(item => ({ ...item }));
                    recomputeSourcesDirty();
                    renderSourceList();
                    renderFallbackChain();
                    showSettingsToast(t('set.deploy.saved_ok'));
                } catch (err) {
                    if (!isStillActive()) return;
                    setSourcesError(err.message || t('set.deploy.err_save_failed'));
                } finally {
                    isSavingSources = false;
                    if (isStillActive()) syncDirtyIndicator();
                }
            }

            async function resetSourcesToDefault() {
                if (isSavingSources) return;
                isSavingSources = true;
                setSourcesError('');
                syncDirtyIndicator();

                try {
                    const res = await fetch('/api/settings/deploy/reset', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ scope: 'sources' })
                    });
                    const data = await res.json();
                    if (!isStillActive()) return;
                    if (!res.ok || !data.success) {
                        throw new Error(data.error || t('set.deploy.err_save_failed'));
                    }
                    savedSources = (data.steamcmd_sources || []).map(item => ({ ...item }));
                    draftSources = savedSources.map(item => ({ ...item }));
                    recomputeSourcesDirty();
                    renderSourceList();
                    renderFallbackChain();
                    showSettingsToast(t('set.deploy.reset_ok'));
                } catch (err) {
                    if (!isStillActive()) return;
                    setSourcesError(err.message || t('set.deploy.err_save_failed'));
                } finally {
                    isSavingSources = false;
                    if (isStillActive()) syncDirtyIndicator();
                }
            }

            function renderContent() {
                const envBadgeText = envInfo.steam_account_configured
                    ? t('set.deploy.env_account', { user: envInfo.steam_user })
                    : t('set.deploy.env_anonymous');
                const isStandardMode = currentMode === 'default';

                container.innerHTML = `
                    <div class="setting-group-block">
                        <div class="setting-group-head">
                            <h3 class="setting-group-label">${escapeHtml(t('set.deploy.mode_group'))}</h3>
                            <span id="deployEnvPill" class="deploy-env-pill ${envInfo.steam_account_configured ? 'has-account' : ''}" ${isStandardMode ? '' : 'hidden'}>
                                <span class="deploy-env-dot" aria-hidden="true"></span>
                                <span data-env-pill-text>${escapeHtml(envBadgeText)}</span>
                            </span>
                        </div>

                        <div class="deploy-mode-grid" role="radiogroup" aria-label="${escapeHtml(t('set.deploy.mode_group'))}">
                            <button
                                type="button"
                                class="deploy-mode-card ${currentMode === 'hybrid_4step' ? 'is-selected' : ''}"
                                data-deploy-mode="hybrid_4step"
                                role="radio"
                                aria-checked="${currentMode === 'hybrid_4step' ? 'true' : 'false'}"
                            >
                                <div class="mode-card-title-row">
                                    <div class="mode-card-title-group">
                                        <span class="mode-card-title">${escapeHtml(t('set.deploy.mode_hybrid_title'))}</span>
                                        <span class="mode-default-tag">${escapeHtml(t('set.default_tag'))}</span>
                                        <span class="mode-recommend-tag">${escapeHtml(t('set.deploy.mode_hybrid_tag'))}</span>
                                    </div>
                                    <span class="mode-check-indicator" aria-hidden="true">
                                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                                            <polyline points="20 6 9 17 4 12"></polyline>
                                        </svg>
                                    </span>
                                </div>
                                <p class="mode-card-desc">${escapeHtml(t('set.deploy.mode_hybrid_desc'))}</p>
                                <div class="deploy-step-flow" aria-hidden="true">
                                    <span class="deploy-step-chip">${escapeHtml(t('set.deploy.step1'))}</span>
                                    <span class="deploy-step-chip">${escapeHtml(t('set.deploy.step2'))}</span>
                                    <span class="deploy-step-chip">${escapeHtml(t('set.deploy.step3'))}</span>
                                    <span class="deploy-step-chip">${escapeHtml(t('set.deploy.step4'))}</span>
                                </div>
                            </button>

                            <button
                                type="button"
                                class="deploy-mode-card ${currentMode === 'default' ? 'is-selected' : ''}"
                                data-deploy-mode="default"
                                role="radio"
                                aria-checked="${currentMode === 'default' ? 'true' : 'false'}"
                            >
                                <div class="mode-card-title-row">
                                    <div class="mode-card-title-group">
                                        <span class="mode-card-title">${escapeHtml(t('set.deploy.mode_default_title'))}</span>
                                    </div>
                                    <span class="mode-check-indicator" aria-hidden="true">
                                        <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round">
                                            <polyline points="20 6 9 17 4 12"></polyline>
                                        </svg>
                                    </span>
                                </div>
                                <p class="mode-card-desc">${escapeHtml(t('set.deploy.mode_default_desc'))}</p>
                                <div class="deploy-step-flow" aria-hidden="true">
                                    <span class="deploy-step-chip">app_update 222860 validate</span>
                                </div>
                            </button>
                        </div>
                    </div>

                    <hr id="steamAccountDivider" class="setting-group-divider" ${isStandardMode ? '' : 'hidden'}>

                    <div id="steamAccountSection" class="setting-group-block" ${isStandardMode ? '' : 'hidden'}>
                        <div class="setting-group-head">
                            <h3 class="setting-group-label">${escapeHtml(t('set.deploy.account_group'))}</h3>
                            <span id="steamAccountSourceBadge" class="steam-source-badge"></span>
                        </div>

                        <p class="setting-group-subdesc">${escapeHtml(t('set.deploy.account_hint'))}</p>

                        <div class="steam-account-card">
                            <div class="steam-account-grid">
                                <div class="steam-field">
                                    <label class="steam-field-label" for="steamAccountUser">${escapeHtml(t('set.deploy.account_user_label'))}</label>
                                    <input
                                        type="text"
                                        id="steamAccountUser"
                                        class="steam-field-input"
                                        value="${escapeHtml(draftAccountUser)}"
                                        placeholder="${escapeHtml(t('set.deploy.account_user_ph'))}"
                                        maxlength="64"
                                        autocomplete="off"
                                        spellcheck="false"
                                    />
                                </div>
                                <div class="steam-field">
                                    <label class="steam-field-label" for="steamAccountPass">${escapeHtml(t('set.deploy.account_pass_label'))}</label>
                                    <div class="steam-password-wrap">
                                        <input
                                            type="password"
                                            id="steamAccountPass"
                                            class="steam-field-input"
                                            value="${escapeHtml(draftAccountPass)}"
                                            placeholder="${escapeHtml(savedAccount.configured ? t('set.deploy.account_pass_saved_ph') : t('set.deploy.account_pass_ph'))}"
                                            maxlength="128"
                                            autocomplete="new-password"
                                            spellcheck="false"
                                        />
                                        <button
                                            type="button"
                                            id="btnToggleSteamPass"
                                            class="steam-pass-toggle"
                                            title="${escapeHtml(t('set.deploy.account_toggle_pass'))}"
                                            aria-label="${escapeHtml(t('set.deploy.account_toggle_pass'))}"
                                            aria-pressed="false"
                                        ></button>
                                    </div>
                                </div>
                            </div>

                            <div id="steamAccountEnvNote" class="steam-account-note"></div>
                            <div id="steamAccountErrorBanner" class="sources-error-banner" role="alert"></div>

                            <div class="sources-footer-bar">
                                <div class="sources-footer-left">
                                    <button type="button" class="sources-btn sources-btn--danger" id="btnClearSteamAccount" disabled>
                                        <span>${escapeHtml(t('set.deploy.account_clear'))}</span>
                                    </button>
                                </div>
                                <div class="sources-footer-right">
                                    <span id="steamAccountDirtyHint" class="sources-dirty-hint">${escapeHtml(t('set.deploy.unsaved'))}</span>
                                    <button type="button" class="sources-btn sources-btn--primary" id="btnSaveSteamAccount" disabled>
                                        <span data-btn-label>${escapeHtml(t('set.deploy.account_save'))}</span>
                                    </button>
                                </div>
                            </div>
                        </div>
                    </div>

                    <hr class="setting-group-divider">

                    <div class="setting-group-block">
                        <div class="setting-group-head">
                            <h3 class="setting-group-label">${escapeHtml(t('set.deploy.sources_group'))}</h3>
                        </div>

                        <p class="setting-group-subdesc">${escapeHtml(t('set.deploy.sources_hint'))}</p>

                        <div class="sources-fallback-bar">
                            <span class="sources-fallback-label">${escapeHtml(t('set.deploy.chain_label'))}</span>
                            <div id="sourcesFallbackChain" class="sources-fallback-chain"></div>
                        </div>

                        <div id="steamcmdSourceList" class="source-item-list"></div>

                        <div id="sourcesErrorBanner" class="sources-error-banner" role="alert"></div>

                        <div class="sources-footer-bar">
                            <div class="sources-footer-left">
                                <button type="button" class="sources-btn" id="btnAddCustomSource">
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                                        <line x1="12" y1="5" x2="12" y2="19"></line>
                                        <line x1="5" y1="12" x2="19" y2="12"></line>
                                    </svg>
                                    <span>${escapeHtml(t('set.deploy.add_source'))}</span>
                                </button>
                                <button type="button" class="sources-btn" id="btnResetSources">
                                    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                                        <polyline points="1 4 1 10 7 10"></polyline>
                                        <path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"></path>
                                    </svg>
                                    <span>${escapeHtml(t('set.deploy.reset_sources'))}</span>
                                </button>
                            </div>
                            <div class="sources-footer-right">
                                <span id="sourcesDirtyHint" class="sources-dirty-hint">${escapeHtml(t('set.deploy.unsaved'))}</span>
                                <button type="button" class="sources-btn sources-btn--primary" id="btnSaveSources" disabled>
                                    <span data-btn-label>${escapeHtml(t('set.deploy.save_sources'))}</span>
                                </button>
                            </div>
                        </div>
                    </div>
                `;

                container.querySelectorAll('[data-deploy-mode]').forEach(card => {
                    card.addEventListener('click', () => {
                        const targetMode = card.getAttribute('data-deploy-mode');
                        saveDeployMode(targetMode);
                    });
                });

                const userInput = container.querySelector('#steamAccountUser');
                const passInput = container.querySelector('#steamAccountPass');
                const togglePassBtn = container.querySelector('#btnToggleSteamPass');
                const saveAccountBtn = container.querySelector('#btnSaveSteamAccount');
                const clearAccountBtn = container.querySelector('#btnClearSteamAccount');

                if (userInput) {
                    userInput.addEventListener('input', () => {
                        draftAccountUser = userInput.value;
                        setAccountError('');
                        syncAccountUI();
                    });
                    userInput.addEventListener('keydown', (e) => {
                        if (e.key === 'Enter' && accountDirty && !isSavingAccount) {
                            e.preventDefault();
                            saveSteamAccount();
                        }
                    });
                }

                if (passInput) {
                    passInput.addEventListener('input', () => {
                        draftAccountPass = passInput.value;
                        setAccountError('');
                        syncAccountUI();
                    });
                    passInput.addEventListener('keydown', (e) => {
                        if (e.key === 'Enter' && accountDirty && !isSavingAccount) {
                            e.preventDefault();
                            saveSteamAccount();
                        }
                    });
                }

                if (togglePassBtn) {
                    togglePassBtn.addEventListener('click', () => {
                        showAccountPass = !showAccountPass;
                        syncAccountUI();
                    });
                }

                if (saveAccountBtn) {
                    saveAccountBtn.addEventListener('click', saveSteamAccount);
                }

                if (clearAccountBtn) {
                    clearAccountBtn.addEventListener('click', clearSteamAccount);
                }

                const addBtn = container.querySelector('#btnAddCustomSource');
                if (addBtn) {
                    addBtn.addEventListener('click', () => {
                        if (draftSources.length >= 10) {
                            setSourcesError(t('set.deploy.err_max_sources'));
                            return;
                        }
                        draftSources.push({
                            id: `custom_${Date.now().toString(36)}`,
                            name: '',
                            url: '',
                            enabled: true,
                            builtin: false
                        });
                        setSourcesError('');
                        renderSourceList(draftSources.length - 1);
                        renderFallbackChain();
                        syncDirtyIndicator();
                    });
                }

                const resetBtn = container.querySelector('#btnResetSources');
                if (resetBtn) {
                    resetBtn.addEventListener('click', resetSourcesToDefault);
                }

                const saveBtn = container.querySelector('#btnSaveSources');
                if (saveBtn) {
                    saveBtn.addEventListener('click', saveSources);
                }

                syncModeDependentVisibility();
                syncAccountUI();
                renderSourceList();
                renderFallbackChain();
                syncDirtyIndicator();
            }

            async function fetchAndRender() {
                renderLoading();
                try {
                    const res = await fetch('/api/settings/deploy');
                    const data = await res.json();
                    if (!isStillActive()) return;
                    if (!res.ok || !data.success) {
                        throw new Error(data.error || t('set.deploy.load_failed'));
                    }
                    currentMode = data.deploy_mode || 'hybrid_4step';
                    savedSources = (data.steamcmd_sources || []).map(item => ({ ...item }));
                    draftSources = savedSources.map(item => ({ ...item }));
                    envInfo = data.env_info || {
                        steam_account_configured: false,
                        steam_user: '',
                        source: 'none',
                        env_steam_configured: false,
                        env_steam_user: ''
                    };
                    savedAccount = data.steam_account || { username: '', has_password: false, configured: false };
                    draftAccountUser = savedAccount.username || '';
                    draftAccountPass = '';
                    showAccountPass = false;
                    recomputeSourcesDirty();
                    recomputeAccountDirty();
                    renderContent();
                } catch (err) {
                    if (!isStillActive()) return;
                    renderLoadError(err.message || t('set.deploy.load_failed'));
                }
            }

            fetchAndRender();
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
        },
        {
            id: 'deploy',
            titleKey: 'set.tab.deploy',
            title: '部署与下载',
            descKey: 'set.tab.deploy_desc',
            description: '配置 L4D2 服务器下载方式、Steam 账户与 SteamCMD 多源回退顺序，部署或更新服务器时生效。',
            icon: 'download',
            render: PANEL_MODULES.deploy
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
            } else {
                activateTab(activeTabId, false);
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
