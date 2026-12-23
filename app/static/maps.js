(() => {
    const CHUNK_SIZE = 5 * 1024 * 1024; // 5 MiB 分片
    const UPLOAD_CONCURRENCY = 3;       // 3 路分片并发上传
    const CHUNK_MAX_RETRIES = 3;
    const ALLOWED_EXTS = ['.vpk', '.zip', '.rar', '.7z'];

    const t = (key, params) => (window.L4D2I18n ? window.L4D2I18n.t(key, params) : key);

    const ICONS = {
        detail: '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>',
        rename: '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9"></path><path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path></svg>',
        trash: '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 6 5 6 21 6"></polyline><path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6"></path><path d="M10 11v6"></path><path d="M14 11v6"></path></svg>',
        copy: '<svg width="12.5" height="12.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"></rect><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"></path></svg>',
        extLink: '<svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>',
        extLinkMenu: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>',
        moreVertical: '<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><circle cx="12" cy="5" r="1.75"></circle><circle cx="12" cy="12" r="1.75"></circle><circle cx="12" cy="19" r="1.75"></circle></svg>',
        plus: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19"></line><line x1="5" y1="12" x2="19" y2="12"></line></svg>',
        retry: '<svg width="12.5" height="12.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="23 4 23 10 17 10"></polyline><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"></path></svg>',
        pause: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="6" y="4" width="4" height="16"></rect><rect x="14" y="4" width="4" height="16"></rect></svg>',
        play: '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="5 3 19 12 5 21 5 3"></polygon></svg>',
        close: '<svg width="12.5" height="12.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="18" y1="6" x2="6" y2="18"></line><line x1="6" y1="6" x2="18" y2="18"></line></svg>',
        check: '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="20 6 9 17 4 12"></polyline></svg>',
        arrowUp: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="12" y1="19" x2="12" y2="5"></line><polyline points="5 12 12 5 19 12"></polyline></svg>',
        arrowDown: '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="12" y1="5" x2="12" y2="19"></line><polyline points="19 12 12 19 5 12"></polyline></svg>',
        mapEmpty: '<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="1 6 1 22 8 18 16 22 23 18 23 2 16 6 8 2 1 6"></polygon><line x1="8" y1="2" x2="8" y2="18"></line><line x1="16" y1="6" x2="16" y2="22"></line></svg>',
        actUpload: '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="17 8 12 3 7 8"></polyline><line x1="12" y1="3" x2="12" y2="15"></line></svg>',
        actDownload: '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>',
        actReload: '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="23 4 23 10 17 10"></polyline><polyline points="1 20 1 14 7 14"></polyline><path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15"></path></svg>',
        actFail: '<svg width="13.5" height="13.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="8" x2="12" y2="12"></line><line x1="12" y1="16" x2="12.01" y2="16"></line></svg>'
    };

    const QUEUE_EMPTY_ILLUSTRATION = `
        <svg class="maps-drawer-empty-art" width="116" height="92" viewBox="0 0 116 92" fill="none" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
            <rect x="16" y="18" width="84" height="58" rx="12" fill="#F8FAFC" stroke="#E2E8F0" stroke-width="1.5"/>
            <rect x="26" y="30" width="64" height="10" rx="5" fill="#EFF6FF"/>
            <rect x="26" y="46" width="42" height="7" rx="3.5" fill="#E2E8F0"/>
            <rect x="26" y="58" width="54" height="7" rx="3.5" fill="#F1F5F9"/>
            <circle cx="84" cy="60" r="15" fill="#FFFFFF" stroke="#BFDBFE" stroke-width="1.5"/>
            <path d="M84 53V65M84 65L79.5 60.5M84 65L88.5 60.5" stroke="#2563EB" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>
        </svg>
    `;

    function renderCopyMorphIcon() {
        return `
            <span class="maps-copy-morph" aria-hidden="true">
                <span class="maps-copy-morph-icon maps-copy-morph-icon--copy">${ICONS.copy}</span>
                <span class="maps-copy-morph-icon maps-copy-morph-icon--check">${ICONS.check}</span>
            </span>
        `;
    }

    function escapeHtml(raw) {
        return String(raw ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function formatBytes(bytes) {
        let val = Math.max(0, Number(bytes) || 0);
        const units = ['B', 'KB', 'MB', 'GB', 'TB'];
        for (let i = 0; i < units.length; i++) {
            if (val < 1024 || i === units.length - 1) {
                if (i === 0) return `${Math.round(val)} B`;
                return `${val >= 10 ? val.toFixed(1) : val.toFixed(2)} ${units[i]}`;
            }
            val /= 1024;
        }
        return `${val.toFixed(2)} TB`;
    }

    function normalizeSizeUnits(raw) {
        return String(raw ?? '')
            .replace(/\bKiB\b/g, 'KB')
            .replace(/\bMiB\b/g, 'MB')
            .replace(/\bGiB\b/g, 'GB')
            .replace(/\bTiB\b/g, 'TB');
    }

    function showToast(message, isError = false) {
        const stack = document.getElementById('mapsToastStack');
        if (!stack) return;
        const el = document.createElement('div');
        el.className = `toast-item${isError ? ' is-error' : ''}`;
        const iconHtml = isError
            ? '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#FCA5A5" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg>'
            : '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#4ADE80" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"></polyline></svg>';
        el.innerHTML = `${iconHtml}<span>${escapeHtml(message)}</span>`;
        stack.appendChild(el);
        setTimeout(() => {
            el.classList.add('is-leaving');
            setTimeout(() => el.remove(), 220);
        }, 2600);
    }

    async function apiJson(url, options = {}) {
        const opts = { ...options };
        opts.headers = { ...(options.headers || {}) };
        if (opts.body && typeof opts.body === 'object' && !(opts.body instanceof FormData) && !(opts.body instanceof Blob)) {
            opts.headers['Content-Type'] = 'application/json';
            opts.body = JSON.stringify(opts.body);
        }
        const resp = await fetch(url, opts);
        const data = await resp.json().catch(() => ({}));
        if (!resp.ok || data.success === false) {
            throw new Error(data.error || data.message || `HTTP ${resp.status}`);
        }
        return data;
    }

    /**
     * 纯 JS 极速文件指纹（首尾各 64 KiB 采样 + 文件元信息），局域网 HTTP 环境下无需 crypto.subtle 即可断点续传
     */
    async function computeFileFingerprint(file) {
        const sampleSize = 64 * 1024;
        const headBuf = await file.slice(0, Math.min(sampleSize, file.size)).arrayBuffer();
        const tailStart = Math.max(0, file.size - sampleSize);
        const tailBuf = tailStart > 0 ? await file.slice(tailStart, file.size).arrayBuffer() : new ArrayBuffer(0);

        let h1 = 0x811c9dc5;
        let h2 = 0x9e3779b9;
        const feedBytes = (u8) => {
            for (let i = 0; i < u8.length; i++) {
                h1 ^= u8[i];
                h1 = Math.imul(h1, 0x01000193) >>> 0;
                h2 ^= u8[i];
                h2 = Math.imul(h2, 0x85ebca6b) >>> 0;
            }
        };
        const metaBytes = new TextEncoder().encode(`${file.name}|${file.size}|${file.lastModified || 0}`);
        feedBytes(metaBytes);
        feedBytes(new Uint8Array(headBuf));
        feedBytes(new Uint8Array(tailBuf));
        return `fp_${h1.toString(16).padStart(8, '0')}${h2.toString(16).padStart(8, '0')}_${file.size}`;
    }

    // ==================== 全局页面状态 ====================
    let allLocalMaps = [];
    let localMapsSummary = {
        total_count: 0,
        campaign_count: 0,
        addon_count: 0,
        total_chapters: 0,
        total_size: 0,
        total_size_human: '0 B',
        disk_total: 0,
        disk_used: 0,
        disk_free: 0,
        disk_total_human: '',
        disk_free_human: '',
        disk_used_percent: 0,
        map_disk_percent: 0
    };
    // 单一数据源（Single Source of Truth）：仅保留 selectedIds 与 isDetailOpen 两个核心选择/详情状态
    let selectedIds = [];
    let isDetailOpen = false;
    let lastSelectionAnchorId = '';
    let lastDetailViewKey = '';
    let recentActivities = [];

    let activeKindFilter = 'all';
    let activeSortField = 'mtime'; // 'mtime' | 'size' | 'name'
    let activeSortDir = 'desc';    // 'asc' | 'desc'
    let isFilterSortOpen = false;
    let searchKeyword = '';

    // 弹窗 / 任务抽屉 / 悬浮窗状态
    let activeAddModalTab = 'upload';
    let isQueueDrawerOpen = false;
    let isFloatingCollapsed = false;

    // 本地分片上传会话
    const uploadJobs = [];
    let uploadJobSeq = 1;

    // 后台下载任务与轮询
    let downloadTasks = [];
    let latestServerTaskCounts = { active: 0, queued: 0, completed: 0, failed: 0 };
    let taskPollTimer = null;
    let prevTerminalTaskStates = null;

    // 解析预览缓存
    let latestParsedEntries = [];

    // 章节 +N 悬浮预览状态
    let popoverCloseTimer = null;
    let popoverAnchorEl = null;

    // 表格操作列响应式折叠与行级「更多操作」浮层菜单状态
    const COMPACT_ACTIONS_SPLIT_THRESHOLD = 1040;
    let isActionsCompact = false;
    let activeRowMenuRel = '';
    let activeRowMenuTrigger = null;

    // 全屏拖拽计数器
    let globalDragDepth = 0;

    document.addEventListener('DOMContentLoaded', () => {
        if (window.feather) feather.replace();
        if (window.L4D2Select) window.L4D2Select.initAll(document);

        bindTopbarAndShortcuts();
        bindLocalMapsEvents();
        bindRowActionMenuEvents();
        initResponsiveActionsObserver();
        bindContextualToolbarEvents();
        bindInspectorEvents();
        bindAddMapModalEvents();
        bindUploadEvents();
        bindDownloadAndQueueEvents();
        bindModalAndDrawerEvents();
        bindChapterPopoverEvents();
        bindGlobalDragDropEvents();

        window.addEventListener('l4d2:langchange', () => {
            syncTooltipsI18n();
            syncFilterSortPopoverUI();
            updateKpiAndTaskIndicators();
            renderUploadJobs();
            renderTaskQueueDrawer();
            renderFloatingTaskWidget();
            renderLocalMapsTable();
            updateContextualToolbar();
            if (isDetailOpen) renderDetailPane();
        });

        syncTooltipsI18n();
        syncFilterSortPopoverUI();
        syncActionsCompactMode();
        loadLocalMaps(false);
        loadDownloadTasks(true);
    });

    function syncTooltipsI18n() {
        const filterBtn = document.getElementById('btnFilterSortMenu');
        if (filterBtn) {
            const label = t('maps.filter.tooltip');
            filterBtn.setAttribute('data-tooltip', label);
            filterBtn.setAttribute('aria-label', label);
        }
        const reloadBtn = document.getElementById('btnReloadLocalMaps');
        if (reloadBtn) {
            const label = t('maps.local.reload');
            reloadBtn.setAttribute('data-tooltip', label);
            reloadBtn.setAttribute('aria-label', label);
        }
        const refreshTasksBtn = document.getElementById('btnRefreshTasks');
        if (refreshTasksBtn) {
            const label = t('maps.common.refresh');
            refreshTasksBtn.setAttribute('data-tooltip', label);
            refreshTasksBtn.setAttribute('aria-label', label);
        }
        const rowMenu = document.getElementById('rowActionMenu');
        if (rowMenu) {
            rowMenu.setAttribute('aria-label', t('maps.row_menu.trigger'));
        }
        updateFloatingCollapseBtnMeta();
    }

    // ==================== 1. 全局入口操作与快捷键（/ 聚焦搜索） ====================

    function bindTopbarAndShortcuts() {
        document.getElementById('btnOpenAddMapModal').addEventListener('click', () => {
            closeFilterSortPopover();
            closeRowActionMenu();
            openAddMapModal('upload');
        });

        document.getElementById('kpiQueueCard').addEventListener('click', () => {
            closeFilterSortPopover();
            closeRowActionMenu();
            openQueueDrawer();
        });

        document.getElementById('btnReloadLocalMaps').addEventListener('click', () => {
            closeFilterSortPopover();
            closeRowActionMenu();
            loadLocalMaps(true);
        });

        // 全局快捷键 `/` 聚焦搜索框
        document.addEventListener('keydown', (e) => {
            if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
            const target = e.target;
            const isTyping = target && (
                target.tagName === 'INPUT' ||
                target.tagName === 'TEXTAREA' ||
                target.tagName === 'SELECT' ||
                target.isContentEditable
            );
            if (isTyping) return;
            if (isAnyOverlayOpen() || selectedIds.length > 0) return;

            const searchInput = document.getElementById('localMapSearchInput');
            if (searchInput) {
                e.preventDefault();
                closeFilterSortPopover();
                closeRowActionMenu();
                searchInput.focus();
                searchInput.select();
            }
        });
    }

    function isAnyOverlayOpen() {
        if (isQueueDrawerOpen) return true;
        if (document.querySelector('.maps-modal-backdrop:not([hidden])')) return true;
        if (document.querySelector('.swal2-container')) return true;
        return false;
    }

    // ==================== 2. 本地地图库（单行工具栏、筛选、排序、表格与批量操作） ====================

    function bindLocalMapsEvents() {
        const searchInput = document.getElementById('localMapSearchInput');
        const clearBtn = document.getElementById('btnClearMapSearch');
        const kbdHint = document.getElementById('searchKbdHint');

        const syncSearchIcons = () => {
            const hasText = Boolean(searchKeyword);
            clearBtn.hidden = !hasText;
            if (kbdHint) kbdHint.hidden = hasText;
        };

        searchInput.addEventListener('input', () => {
            searchKeyword = searchInput.value.trim();
            syncSearchIcons();
            renderLocalMapsTable();
        });

        searchInput.addEventListener('keydown', (e) => {
            if (e.key === 'Escape') {
                if (searchInput.value) {
                    searchInput.value = '';
                    searchKeyword = '';
                    syncSearchIcons();
                    renderLocalMapsTable();
                } else {
                    searchInput.blur();
                }
            }
        });

        clearBtn.addEventListener('click', () => {
            searchInput.value = '';
            searchKeyword = '';
            syncSearchIcons();
            renderLocalMapsTable();
            searchInput.focus();
        });

        // 筛选与排序分组下拉浮层交互
        const fsTrigger = document.getElementById('btnFilterSortMenu');
        const fsPopover = document.getElementById('filterSortPopover');
        if (fsTrigger && fsPopover) {
            fsTrigger.addEventListener('click', (e) => {
                e.stopPropagation();
                if (isFilterSortOpen) closeFilterSortPopover();
                else openFilterSortPopover();
            });

            fsPopover.addEventListener('click', (e) => {
                const kindBtn = e.target.closest('[data-fs-kind]');
                if (kindBtn) {
                    activeKindFilter = kindBtn.dataset.fsKind || 'all';
                    syncFilterSortPopoverUI();
                    renderLocalMapsTable();
                    return;
                }
                const sortBtn = e.target.closest('[data-fs-sort]');
                if (sortBtn) {
                    const field = sortBtn.dataset.fsSort || 'mtime';
                    if (field === activeSortField) {
                        activeSortDir = activeSortDir === 'desc' ? 'asc' : 'desc';
                    } else {
                        activeSortField = field;
                        activeSortDir = field === 'name' ? 'asc' : 'desc';
                    }
                    syncFilterSortPopoverUI();
                    renderLocalMapsTable();
                }
            });

            document.addEventListener('click', (e) => {
                if (!isFilterSortOpen) return;
                if (fsPopover.contains(e.target) || fsTrigger.contains(e.target)) return;
                closeFilterSortPopover();
            });

            window.addEventListener('resize', () => {
                if (isFilterSortOpen) positionFilterSortPopover();
            });

            window.addEventListener('scroll', (e) => {
                if (!isFilterSortOpen) return;
                if (fsPopover.contains(e.target)) return;
                positionFilterSortPopover();
            }, true);
        }

        // 移动端全选复选框
        const mobileSelectAll = document.getElementById('mobileSelectAllCheckbox');
        if (mobileSelectAll) {
            mobileSelectAll.addEventListener('change', (e) => {
                toggleSelectAllVisible(e.target.checked);
            });
        }

        // 表格内点击事件委托
        const tableContainer = document.getElementById('localMapsTableContainer');
        tableContainer.addEventListener('click', (e) => {
            const rowMenuTrigger = e.target.closest('[data-row-menu-trigger]');
            if (rowMenuTrigger) {
                e.stopPropagation();
                const rel = rowMenuTrigger.dataset.rowMenuTrigger;
                if (!rel) return;
                if (activeRowMenuRel === rel && activeRowMenuTrigger === rowMenuTrigger) {
                    closeRowActionMenu();
                } else {
                    openRowActionMenu(rowMenuTrigger, rel, e.detail === 0);
                }
                return;
            }
            const openAddBtn = e.target.closest('[data-empty-add-map]');
            if (openAddBtn) {
                closeRowActionMenu();
                openAddMapModal('upload');
                return;
            }
            const resetBtn = e.target.closest('[data-reset-filters]');
            if (resetBtn) {
                closeRowActionMenu();
                resetLibraryFilters();
                return;
            }
            const copyWsBtn = e.target.closest('[data-copy-ws]');
            if (copyWsBtn) {
                e.stopPropagation();
                closeRowActionMenu();
                copyText(copyWsBtn.dataset.copyWs);
                return;
            }
            const copyChip = e.target.closest('[data-copy-bsp]');
            if (copyChip) {
                e.stopPropagation();
                closeRowActionMenu();
                copyText(copyChip.dataset.copyBsp);
                return;
            }
            const detailBtn = e.target.closest('[data-map-detail]');
            if (detailBtn) {
                e.stopPropagation();
                closeRowActionMenu();
                hideChapterPopoverImmediate();
                const rel = detailBtn.dataset.mapDetail;
                if (rel) {
                    selectedIds = [rel];
                    lastSelectionAnchorId = rel;
                    setDetailOpen(true);
                }
                return;
            }
            const renameBtn = e.target.closest('[data-map-rename]');
            if (renameBtn) {
                e.stopPropagation();
                closeRowActionMenu();
                promptRenameMap(renameBtn.dataset.mapRename);
                return;
            }
            const delBtn = e.target.closest('[data-map-delete]');
            if (delBtn) {
                e.stopPropagation();
                closeRowActionMenu();
                confirmAndDeleteMaps([delBtn.dataset.mapDelete]);
                return;
            }

            // 点击左侧复选框单元格空白热区：等价于切换该行复选框（标准多选）
            if (e.target.closest('td.maps-col-check') && !e.target.closest('input')) {
                closeRowActionMenu();
                const row = e.target.closest('tr[data-row-rel]');
                if (row && row.dataset.rowRel) {
                    toggleSelectedId(row.dataset.rowRel);
                }
                return;
            }

            // 点击行空白区域（排除按钮、链接、复选框等可点击元素）：
            // 普通点击 -> 单选 [当前行ID]；Ctrl/Cmd+点击 -> 切换多选；Shift+点击 -> 区间连选
            if (!e.target.closest('input, button, a, label')) {
                closeRowActionMenu();
                const row = e.target.closest('tr[data-row-rel]');
                if (row && row.dataset.rowRel) {
                    const rel = row.dataset.rowRel;
                    if (e.shiftKey) {
                        window.getSelection()?.removeAllRanges();
                        selectRangeToId(rel, e.ctrlKey || e.metaKey);
                    } else if (e.ctrlKey || e.metaKey) {
                        toggleSelectedId(rel);
                    } else {
                        selectSingleId(rel);
                    }
                }
            }
        });

        // 表格内勾选事件委托
        tableContainer.addEventListener('change', (e) => {
            closeRowActionMenu();
            if (e.target.id === 'selectAllVisibleMaps') {
                toggleSelectAllVisible(e.target.checked);
                return;
            }
            if (e.target.classList.contains('map-row-checkbox')) {
                const rel = e.target.dataset.relPath;
                if (!rel) return;
                if (e.target.checked) {
                    if (!selectedIds.includes(rel)) {
                        selectedIds = [...selectedIds, rel];
                    }
                } else {
                    selectedIds = selectedIds.filter(id => id !== rel);
                }
                lastSelectionAnchorId = rel;
                syncSelectionUI();
            }
        });
    }

    function bindContextualToolbarEvents() {
        document.getElementById('btnToggleInspector').addEventListener('click', () => {
            closeFilterSortPopover();
            toggleDetailPane();
        });

        document.getElementById('btnCtxClearSelection').addEventListener('click', () => {
            clearTableSelection();
        });

        document.getElementById('btnCtxInspector').addEventListener('click', () => {
            toggleDetailPane();
        });

        document.getElementById('btnCtxCopyWs').addEventListener('click', () => {
            const item = getSingleSelectedItem();
            if (item && item.workshop_id) {
                copyText(item.workshop_id);
            }
        });

        document.getElementById('btnCtxBatchCopyWs').addEventListener('click', () => {
            const ids = collectSelectedWorkshopIds();
            if (!ids.length) return;
            copyText(ids.join('\n'), t('maps.cmd.copied_ws_batch', { count: ids.length }));
        });

        document.getElementById('btnCtxOpenWs').addEventListener('click', () => {
            const item = getSingleSelectedItem();
            if (item && item.workshop_id) {
                window.open(
                    `https://steamcommunity.com/sharedfiles/filedetails/?id=${encodeURIComponent(item.workshop_id)}`,
                    '_blank',
                    'noopener,noreferrer'
                );
            }
        });

        document.getElementById('btnCtxRename').addEventListener('click', () => {
            const singlePath = getSingleSelectedPath();
            if (singlePath) promptRenameMap(singlePath);
        });

        document.getElementById('btnCtxDelete').addEventListener('click', () => {
            confirmAndDeleteMaps([...selectedIds]);
        });
    }

    function setSelectedIds(nextIds) {
        const unique = [];
        const seen = new Set();
        (nextIds || []).forEach(id => {
            if (id && !seen.has(id)) {
                seen.add(id);
                unique.push(id);
            }
        });
        selectedIds = unique;
        syncSelectionUI();
    }

    function selectSingleId(id) {
        if (!id) return;
        selectedIds = [id];
        lastSelectionAnchorId = id;
        syncSelectionUI();
    }

    function toggleSelectedId(id) {
        if (!id) return;
        if (selectedIds.includes(id)) {
            selectedIds = selectedIds.filter(x => x !== id);
        } else {
            selectedIds = [...selectedIds, id];
        }
        lastSelectionAnchorId = id;
        syncSelectionUI();
    }

    function selectRangeToId(targetId, keepExisting = false) {
        if (!targetId) return;
        const visibleIds = getFilteredSortedMaps().map(m => m.rel_path);
        const targetIdx = visibleIds.indexOf(targetId);
        const anchorCandidate = lastSelectionAnchorId || (selectedIds.length ? selectedIds[selectedIds.length - 1] : '');
        const anchorIdx = anchorCandidate ? visibleIds.indexOf(anchorCandidate) : -1;

        if (targetIdx === -1 || anchorIdx === -1) {
            selectSingleId(targetId);
            return;
        }

        const step = anchorIdx <= targetIdx ? 1 : -1;
        const rangeIds = [];
        for (let i = anchorIdx; step > 0 ? i <= targetIdx : i >= targetIdx; i += step) {
            rangeIds.push(visibleIds[i]);
        }

        if (keepExisting) {
            setSelectedIds([...selectedIds, ...rangeIds]);
        } else {
            setSelectedIds(rangeIds);
        }
    }

    function syncSelectionUI() {
        const selectedSet = new Set(selectedIds);
        document.querySelectorAll('#localMapsTableContainer tbody tr[data-row-rel]').forEach(tr => {
            const rel = tr.dataset.rowRel || '';
            const checked = selectedSet.has(rel);
            tr.classList.toggle('is-selected', checked);
            const cb = tr.querySelector('.map-row-checkbox');
            if (cb) cb.checked = checked;
        });
        syncSelectAllCheckboxes();
        updateContextualToolbar();
        if (isDetailOpen) {
            renderDetailPane();
        }
    }

    function getSingleSelectedPath() {
        return selectedIds.length === 1 ? selectedIds[0] : '';
    }

    function getSingleSelectedItem() {
        const rel = getSingleSelectedPath();
        return rel ? allLocalMaps.find(m => m.rel_path === rel) || null : null;
    }

    function collectSelectedWorkshopIds() {
        const ids = [];
        const seen = new Set();
        const mapByPath = new Map(allLocalMaps.map(m => [m.rel_path, m]));
        selectedIds.forEach(rel => {
            const m = mapByPath.get(rel);
            if (m && m.workshop_id && !seen.has(m.workshop_id)) {
                seen.add(m.workshop_id);
                ids.push(m.workshop_id);
            }
        });
        return ids;
    }

    function clearTableSelection() {
        if (!selectedIds.length) return;
        selectedIds = [];
        lastSelectionAnchorId = '';
        syncSelectionUI();
    }

    function positionFilterSortPopover() {
        const trigger = document.getElementById('btnFilterSortMenu');
        const popover = document.getElementById('filterSortPopover');
        if (!trigger || !popover) return;
        const rect = trigger.getBoundingClientRect();
        const popW = popover.offsetWidth || 224;
        const popH = popover.offsetHeight || 260;
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const gap = 8;

        let top = rect.bottom + gap;
        if (top + popH > vh - 12 && rect.top - gap - popH > 12) {
            top = rect.top - gap - popH;
        }
        let left = rect.right - popW;
        if (left < 12) left = 12;
        if (left + popW > vw - 12) left = Math.max(12, vw - 12 - popW);

        popover.style.top = `${Math.round(top)}px`;
        popover.style.left = `${Math.round(left)}px`;
    }

    function openFilterSortPopover() {
        const trigger = document.getElementById('btnFilterSortMenu');
        const popover = document.getElementById('filterSortPopover');
        if (!trigger || !popover) return;
        closeRowActionMenu();
        hideChapterPopoverImmediate();
        syncFilterSortPopoverUI();
        popover.hidden = false;
        isFilterSortOpen = true;
        trigger.classList.add('is-open');
        trigger.setAttribute('aria-expanded', 'true');
        positionFilterSortPopover();
    }

    function closeFilterSortPopover() {
        if (!isFilterSortOpen) return;
        const trigger = document.getElementById('btnFilterSortMenu');
        const popover = document.getElementById('filterSortPopover');
        isFilterSortOpen = false;
        if (popover) popover.hidden = true;
        if (trigger) {
            trigger.classList.remove('is-open');
            trigger.setAttribute('aria-expanded', 'false');
        }
    }

    function syncFilterSortPopoverUI() {
        const popover = document.getElementById('filterSortPopover');
        if (popover) {
            popover.querySelectorAll('[data-fs-kind]').forEach(btn => {
                const isAct = btn.dataset.fsKind === activeKindFilter;
                btn.classList.toggle('is-active', isAct);
                btn.setAttribute('aria-checked', isAct ? 'true' : 'false');
            });

            const dirLabel = activeSortDir === 'asc' ? t('maps.filter.dir_asc') : t('maps.filter.dir_desc');
            popover.querySelectorAll('[data-fs-sort]').forEach(btn => {
                const isAct = btn.dataset.fsSort === activeSortField;
                btn.classList.toggle('is-active', isAct);
                btn.setAttribute('aria-checked', isAct ? 'true' : 'false');
                const arrowSlot = btn.querySelector('.maps-fs-sort-arrow');
                if (arrowSlot) {
                    arrowSlot.innerHTML = isAct
                        ? (activeSortDir === 'asc' ? ICONS.arrowUp : ICONS.arrowDown)
                        : '';
                }
                if (isAct) {
                    btn.setAttribute('title', dirLabel);
                } else {
                    btn.removeAttribute('title');
                }
            });
        }

        const activeDot = document.getElementById('filterSortActiveDot');
        if (activeDot) {
            activeDot.hidden = activeKindFilter === 'all';
        }
    }

    function resetLibraryFilters() {
        const searchInput = document.getElementById('localMapSearchInput');
        if (searchInput) searchInput.value = '';
        searchKeyword = '';
        const clearBtn = document.getElementById('btnClearMapSearch');
        const kbdHint = document.getElementById('searchKbdHint');
        if (clearBtn) clearBtn.hidden = true;
        if (kbdHint) kbdHint.hidden = false;

        activeKindFilter = 'all';
        syncFilterSortPopoverUI();
        renderLocalMapsTable();
    }

    function toggleSelectAllVisible(checked) {
        const visibleIds = getFilteredSortedMaps().map(m => m.rel_path);
        if (checked) {
            setSelectedIds([...selectedIds, ...visibleIds]);
        } else {
            const removeSet = new Set(visibleIds);
            setSelectedIds(selectedIds.filter(id => !removeSet.has(id)));
        }
    }

    async function loadLocalMaps(forceRefresh = false) {
        const reloadBtn = document.getElementById('btnReloadLocalMaps');
        if (reloadBtn && forceRefresh) {
            reloadBtn.classList.add('is-spinning');
            reloadBtn.disabled = true;
        }
        try {
            const url = forceRefresh ? '/api/maps?refresh=1' : '/api/maps';
            const data = await apiJson(url);
            allLocalMaps = Array.isArray(data.maps) ? data.maps : [];
            localMapsSummary = { ...localMapsSummary, ...(data.summary || {}) };
            if (data.task_counts) {
                latestServerTaskCounts = data.task_counts;
            }
            if (Array.isArray(data.activities)) {
                recentActivities = data.activities;
            }

            const existingSet = new Set(allLocalMaps.map(m => m.rel_path));
            selectedIds = selectedIds.filter(id => existingSet.has(id));
            if (lastSelectionAnchorId && !existingSet.has(lastSelectionAnchorId)) {
                lastSelectionAnchorId = selectedIds.length ? selectedIds[selectedIds.length - 1] : '';
            }

            const noticeEl = document.getElementById('mapsDeployNotice');
            if (noticeEl) {
                noticeEl.hidden = Boolean(data.server_deployed);
            }

            updateKpiAndTaskIndicators();
            renderLocalMapsTable();
            if (isDetailOpen) {
                renderDetailPane();
            }
            if (forceRefresh) {
                showToast(t('maps.toast.refreshed'));
            }
        } catch (err) {
            const container = document.getElementById('localMapsTableContainer');
            container.innerHTML = `<div class="maps-empty-state" style="color:#DC2626;">${escapeHtml(err.message)}</div>`;
        } finally {
            if (reloadBtn) {
                reloadBtn.classList.remove('is-spinning');
                reloadBtn.disabled = false;
            }
        }
    }

    // ==================== 3. KPI 指标条、顶栏徽标与悬浮状态同步 ====================

    function getUploadTaskStats() {
        let active = 0;
        let completed = 0;
        let failed = 0;
        uploadJobs.forEach(job => {
            if (job.status === 'initializing' || job.status === 'uploading' || job.status === 'merging') {
                active++;
            } else if (job.status === 'completed') {
                completed++;
            } else if (job.status === 'failed') {
                failed++;
            }
        });
        return { active, completed, failed };
    }

    function updateKpiAndTaskIndicators() {
        // 1) 本地三方地图包
        const countEl = document.getElementById('kpiMapCount');
        if (countEl) countEl.textContent = String(localMapsSummary.total_count ?? 0);

        // 2) 识别战役 / 章节
        const campEl = document.getElementById('kpiCampaignCount');
        if (campEl) {
            const c = localMapsSummary.campaign_count ?? 0;
            const ch = localMapsSummary.total_chapters ?? 0;
            campEl.innerHTML = `${escapeHtml(String(c))}<span class="maps-stat-sep">/</span>${escapeHtml(String(ch))}`;
        }

        // 3) 地图占用空间 + 极细磁盘占用进度条
        const storageEl = document.getElementById('kpiMapStorage');
        const mapTotalHuman = normalizeSizeUnits(localMapsSummary.total_size_human || '0 B');
        if (storageEl) storageEl.textContent = mapTotalHuman;

        const storageCard = document.getElementById('kpiStorageCard');
        const barWrap = document.getElementById('kpiDiskBarWrap');
        const usedFill = document.getElementById('kpiDiskUsedFill');
        const mapsFill = document.getElementById('kpiDiskMapsFill');
        const freeMeta = document.getElementById('kpiDiskFreeMeta');

        const diskTotal = Number(localMapsSummary.disk_total) || 0;
        const diskUsedPct = Math.min(100, Math.max(0, Number(localMapsSummary.disk_used_percent) || 0));
        const mapDiskPct = Math.min(100, Math.max(0, Number(localMapsSummary.map_disk_percent) || 0));

        if (diskTotal > 0 && barWrap && usedFill && mapsFill) {
            barWrap.hidden = false;
            barWrap.classList.toggle('is-warn', diskUsedPct >= 80 && diskUsedPct < 92);
            barWrap.classList.toggle('is-danger', diskUsedPct >= 92);
            usedFill.style.width = `${diskUsedPct.toFixed(1)}%`;
            const mapVisualPct = (localMapsSummary.total_size || 0) > 0 ? Math.max(2.5, mapDiskPct) : 0;
            mapsFill.style.width = `${Math.min(100, mapVisualPct).toFixed(2)}%`;

            if (freeMeta && localMapsSummary.disk_free_human) {
                freeMeta.hidden = false;
                freeMeta.textContent = `${diskUsedPct.toFixed(0)}%`;
            }
            if (storageCard) {
                storageCard.title = t('maps.kpi.disk_tooltip', {
                    maps: mapTotalHuman,
                    pct: diskUsedPct.toFixed(1),
                    free: normalizeSizeUnits(localMapsSummary.disk_free_human || '-'),
                    total: normalizeSizeUnits(localMapsSummary.disk_total_human || '-')
                });
            }
        } else if (barWrap) {
            barWrap.hidden = true;
            if (freeMeta) freeMeta.hidden = true;
        }

        // 4) 后台任务状态（聚合下载任务 + 本地上传任务）
        const upStats = getUploadTaskStats();
        const srvActive = (latestServerTaskCounts.active || 0) + (latestServerTaskCounts.queued || 0);
        const totalActive = srvActive + upStats.active;
        const totalCompleted = (latestServerTaskCounts.completed || 0) + upStats.completed;
        const totalFailed = (latestServerTaskCounts.failed || 0) + upStats.failed;

        const kpiQ = document.getElementById('kpiQueueSummary');
        const kpiCard = document.getElementById('kpiQueueCard');
        const kpiIcon = document.getElementById('kpiQueueIcon');
        if (kpiQ) {
            if (totalActive > 0) {
                kpiQ.textContent = t('maps.kpi.queue_running', { count: totalActive });
            } else if (totalFailed > 0) {
                kpiQ.textContent = t('maps.kpi.queue_failed', { count: totalFailed });
            } else if (totalCompleted > 0) {
                kpiQ.textContent = t('maps.kpi.queue_done', { count: totalCompleted });
            } else {
                kpiQ.textContent = t('maps.kpi.queue_idle');
            }
        }
        if (kpiCard) kpiCard.classList.toggle('is-running', totalActive > 0);
        if (kpiIcon) kpiIcon.classList.toggle('is-running', totalActive > 0);

        // 添加地图 Modal 的本地上传 Tab 活跃徽标
        const uploadTabBadge = document.getElementById('uploadTabActiveBadge');
        if (uploadTabBadge) {
            uploadTabBadge.hidden = upStats.active === 0;
            uploadTabBadge.textContent = String(upStats.active);
        }
    }

    // ==================== 4. 本地地图表格渲染与交互 ====================

    function getMapDisplayTitle(mapItem) {
        const lang = window.L4D2I18n ? window.L4D2I18n.getLang() : 'zh-CN';
        return lang === 'en'
            ? (mapItem.title_en || mapItem.title_zh || mapItem.filename)
            : (mapItem.title_zh || mapItem.title_en || mapItem.filename);
    }

    function getFilteredSortedMaps() {
        const q = searchKeyword.toLowerCase();
        const filtered = allLocalMaps.filter(it => {
            if (activeKindFilter === 'campaign' && it.kind !== 'campaign') return false;
            if (activeKindFilter === 'addon' && it.kind === 'campaign') return false;
            if (!q) return true;
            const hay = [
                it.filename,
                it.rel_path,
                it.title_zh,
                it.title_en,
                it.author,
                it.workshop_id,
                it.workshop_title,
                ...(it.mission_ids || []),
                ...(it.bsp_maps || []),
                ...(it.chapters || []).map(c => `${c.code} ${c.title_zh} ${c.title_en}`)
            ].join(' ').toLowerCase();
            return hay.includes(q);
        });

        const dirFactor = activeSortDir === 'asc' ? 1 : -1;
        filtered.sort((a, b) => {
            let cmp = 0;
            if (activeSortField === 'name') {
                cmp = getMapDisplayTitle(a).localeCompare(getMapDisplayTitle(b), 'zh-CN', { numeric: true });
            } else if (activeSortField === 'size') {
                cmp = (a.size || 0) - (b.size || 0);
            } else {
                cmp = (a.mtime_ts || 0) - (b.mtime_ts || 0);
            }
            return cmp * dirFactor;
        });
        return filtered;
    }

    function updateContextualToolbar() {
        const toolbar = document.getElementById('mapsLibraryToolbar');
        const defaultLayer = document.getElementById('toolbarDefaultMode');
        const contextLayer = document.getElementById('toolbarContextMode');
        if (!toolbar || !defaultLayer || !contextLayer) return;

        const count = selectedIds.length;
        const isContext = count > 0;

        toolbar.classList.toggle('is-context', isContext);
        defaultLayer.hidden = isContext;
        contextLayer.hidden = !isContext;

        if (!isContext) {
            syncDetailToggleButtons();
            return;
        }

        closeFilterSortPopover();

        const isSingle = count === 1;
        document.getElementById('ctxSelectedText').textContent = t('maps.cmd.selected_pill', { count });

        // 单选 vs 多选按钮动态收敛
        contextLayer.querySelectorAll('[data-ctx-single]').forEach(el => {
            el.hidden = !isSingle;
        });
        contextLayer.querySelectorAll('[data-ctx-multi]').forEach(el => {
            el.hidden = isSingle;
        });

        const noWsTip = t('maps.cmd.no_ws_id');
        if (isSingle) {
            const item = getSingleSelectedItem();
            const hasWs = Boolean(item && item.workshop_id);
            const copyWsBtn = document.getElementById('btnCtxCopyWs');
            const openWsBtn = document.getElementById('btnCtxOpenWs');
            if (copyWsBtn) {
                copyWsBtn.disabled = !hasWs;
                copyWsBtn.title = hasWs ? `#${item.workshop_id}` : noWsTip;
            }
            if (openWsBtn) {
                openWsBtn.disabled = !hasWs;
                openWsBtn.title = hasWs ? t('maps.local.open_ws_page') : noWsTip;
            }
        } else {
            const batchWsIds = collectSelectedWorkshopIds();
            const batchCopyBtn = document.getElementById('btnCtxBatchCopyWs');
            if (batchCopyBtn) {
                batchCopyBtn.disabled = batchWsIds.length === 0;
                batchCopyBtn.title = batchWsIds.length > 0
                    ? `${batchWsIds.length} ID`
                    : noWsTip;
            }
        }

        syncDetailToggleButtons();
    }

    function syncSelectAllCheckboxes() {
        const visible = getFilteredSortedMaps();
        const selectedSet = new Set(selectedIds);
        const hitCount = visible.filter(m => selectedSet.has(m.rel_path)).length;
        const allChecked = visible.length > 0 && hitCount === visible.length;
        const partial = hitCount > 0 && hitCount < visible.length;

        ['selectAllVisibleMaps', 'mobileSelectAllCheckbox'].forEach(id => {
            const cb = document.getElementById(id);
            if (!cb) return;
            cb.checked = allChecked;
            cb.indeterminate = partial;
        });
    }

    function renderLocalMapsTable() {
        const container = document.getElementById('localMapsTableContainer');
        const footerEl = document.getElementById('localMapsFooter');
        const subSummary = document.getElementById('localMapsSubSummary');
        const mobileBar = document.getElementById('mobileSelectAllBar');
        const mobileCountText = document.getElementById('mobileMapsCountText');
        const visible = getFilteredSortedMaps();

        const summaryStr = t('maps.local.count_summary', {
            shown: visible.length,
            total: allLocalMaps.length
        });
        if (subSummary) subSummary.textContent = summaryStr;
        if (mobileCountText) mobileCountText.textContent = summaryStr;

        hideChapterPopoverImmediate();
        closeRowActionMenu();
        updateContextualToolbar();

        if (!allLocalMaps.length) {
            if (footerEl) footerEl.hidden = true;
            if (mobileBar) mobileBar.hidden = true;
            container.innerHTML = `
                <div class="maps-empty-state">
                    <div class="maps-empty-icon">${ICONS.mapEmpty}</div>
                    <div class="maps-empty-title">${escapeHtml(t('maps.local.empty_all'))}</div>
                    <div class="maps-empty-desc">${escapeHtml(t('maps.local.empty_all_desc'))}</div>
                    <button type="button" class="maps-btn maps-btn--primary maps-btn--sm" data-empty-add-map>
                        ${ICONS.plus}
                        <span>${escapeHtml(t('maps.header.add_map'))}</span>
                    </button>
                </div>
            `;
            return;
        }

        if (!visible.length) {
            if (footerEl) footerEl.hidden = true;
            if (mobileBar) mobileBar.hidden = true;
            container.innerHTML = `
                <div class="maps-empty-state">
                    <div class="maps-empty-title">${escapeHtml(t('maps.local.empty_filter'))}</div>
                    <button type="button" class="maps-btn maps-btn--outline maps-btn--sm" data-reset-filters>
                        ${escapeHtml(t('maps.local.reset_filter'))}
                    </button>
                </div>
            `;
            return;
        }

        if (footerEl) footerEl.hidden = false;
        if (mobileBar) mobileBar.hidden = false;

        const copyTipText = t('maps.local.click_copy_short');
        const copyWsTip = t('maps.local.copy_ws_id');
        const openWsTip = t('maps.local.open_ws_page');
        const detailTip = t('maps.local.btn_detail');
        const renameTip = t('maps.local.btn_rename');
        const deleteTip = t('maps.local.btn_delete');
        const moreActTip = t('maps.row_menu.trigger');

        const selectedSet = new Set(selectedIds);
        const rowsHtml = visible.map(item => {
            const isChecked = selectedSet.has(item.rel_path);
            const primaryTitle = getMapDisplayTitle(item);
            const displaySize = normalizeSizeUnits(item.size_human || formatBytes(item.size));

            let kindBadge = '';
            if (item.kind === 'campaign') {
                kindBadge = `<span class="maps-pill maps-pill--blue">${escapeHtml(t('maps.local.badge_campaign', { count: item.chapter_count || 0 }))}</span>`;
            } else if (item.kind === 'invalid') {
                kindBadge = `<span class="maps-pill maps-pill--red">${escapeHtml(t('maps.local.badge_invalid'))}</span>`;
            } else {
                kindBadge = `<span class="maps-pill maps-pill--gray">${escapeHtml(t('maps.local.badge_addon'))}</span>`;
            }

            const wsChip = item.workshop_id
                ? `<span class="maps-ws-chip">
                       <button type="button" class="maps-ws-copy" data-copy-ws="${escapeHtml(item.workshop_id)}" title="${escapeHtml(copyWsTip)}">#${escapeHtml(item.workshop_id)}</button>
                       <a class="maps-ws-link" href="https://steamcommunity.com/sharedfiles/filedetails/?id=${encodeURIComponent(item.workshop_id)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(openWsTip)}" aria-label="${escapeHtml(openWsTip)}">${ICONS.extLink}</a>
                   </span>`
                : '';

            const multiVolBadge = item.is_multi_volume
                ? `<span class="maps-pill maps-pill--amber">${escapeHtml(t('maps.local.badge_multivol', { count: (item.volume_files || []).length }))}</span>`
                : '';

            const chapters = item.chapters || [];
            let chaptersHtml = '<span class="maps-chapters-empty">—</span>';
            if (chapters.length) {
                const preview = chapters.slice(0, 2).map(ch =>
                    `<button type="button" class="maps-bsp-chip" data-copy-bsp="${escapeHtml(ch.code)}" data-copy-tip="${escapeHtml(copyTipText)}">${escapeHtml(ch.code)}</button>`
                ).join('');
                const moreBtn = chapters.length > 2
                    ? `<button type="button" class="maps-more-chapters-btn" data-chapters-preview="${escapeHtml(item.rel_path)}" data-map-detail="${escapeHtml(item.rel_path)}" aria-label="${escapeHtml(t('maps.local.all_chapters_title', { count: chapters.length }))}">+${chapters.length - 2}</button>`
                    : '';
                chaptersHtml = `<div class="maps-chapters-cell">${preview}${moreBtn}</div>`;
            }

            const authorPart = item.author
                ? `<span class="maps-file-sep">·</span><span class="maps-file-author">${escapeHtml(item.author)}</span>`
                : '';

            return `
                <tr data-row-rel="${escapeHtml(item.rel_path)}" class="${isChecked ? 'is-selected' : ''}">
                    <td class="maps-col-check">
                        <input type="checkbox" class="map-row-checkbox maps-checkbox" data-rel-path="${escapeHtml(item.rel_path)}" ${isChecked ? 'checked' : ''} aria-label="${escapeHtml(primaryTitle)}">
                    </td>
                    <td class="maps-col-info">
                        <div class="maps-info-cell">
                            <div class="maps-title-line">
                                <span class="maps-primary-title">${escapeHtml(primaryTitle)}</span>
                                ${kindBadge}
                                ${wsChip}
                                ${multiVolBadge}
                            </div>
                            <div class="maps-file-line">
                                <span class="maps-file-name">${escapeHtml(item.rel_path)}</span>
                                ${authorPart}
                            </div>
                        </div>
                    </td>
                    <td class="maps-col-chapters ${chapters.length ? '' : 'is-empty'}">${chaptersHtml}</td>
                    <td class="maps-col-size maps-mono-num">${escapeHtml(displaySize)}</td>
                    <td class="maps-col-mtime maps-mono-num">${escapeHtml((item.mtime || '').slice(0, 16))}</td>
                    <td class="maps-col-actions">
                        <div class="maps-actions-cell">
                            <div class="maps-row-actions">
                                <button
                                    type="button"
                                    class="maps-row-act"
                                    data-map-detail="${escapeHtml(item.rel_path)}"
                                    aria-label="${escapeHtml(detailTip)}"
                                    title="${escapeHtml(detailTip)}"
                                >${ICONS.detail}</button>
                                <button
                                    type="button"
                                    class="maps-row-act"
                                    data-map-rename="${escapeHtml(item.rel_path)}"
                                    aria-label="${escapeHtml(renameTip)}"
                                    title="${escapeHtml(renameTip)}"
                                >${ICONS.rename}</button>
                                <button
                                    type="button"
                                    class="maps-row-act maps-row-act--danger"
                                    data-map-delete="${escapeHtml(item.rel_path)}"
                                    aria-label="${escapeHtml(deleteTip)}"
                                    title="${escapeHtml(deleteTip)}"
                                >${ICONS.trash}</button>
                            </div>
                            <button
                                type="button"
                                class="maps-row-more-btn"
                                data-row-menu-trigger="${escapeHtml(item.rel_path)}"
                                aria-haspopup="menu"
                                aria-expanded="false"
                                aria-controls="rowActionMenu"
                                aria-label="${escapeHtml(moreActTip)}"
                                title="${escapeHtml(moreActTip)}"
                            >${ICONS.moreVertical}</button>
                        </div>
                    </td>
                </tr>
            `;
        }).join('');

        container.innerHTML = `
            <table class="maps-table">
                <thead>
                    <tr>
                        <th class="maps-col-check">
                            <input type="checkbox" id="selectAllVisibleMaps" class="maps-checkbox" aria-label="全选当前列表">
                        </th>
                        <th>${escapeHtml(t('maps.local.col_info'))}</th>
                        <th>${escapeHtml(t('maps.local.col_chapters'))}</th>
                        <th>${escapeHtml(t('maps.local.col_size'))}</th>
                        <th>${escapeHtml(t('maps.local.col_mtime'))}</th>
                        <th class="maps-col-actions">${escapeHtml(t('maps.local.col_actions'))}</th>
                    </tr>
                </thead>
                <tbody>${rowsHtml}</tbody>
            </table>
        `;
        syncSelectAllCheckboxes();
    }

    // ==================== 4.5 响应式操作列折叠与行级「更多操作」浮层菜单 ====================

    function initResponsiveActionsObserver() {
        const split = document.getElementById('mapsWorkspaceSplit');
        if (split && typeof ResizeObserver !== 'undefined') {
            const ro = new ResizeObserver(() => {
                syncActionsCompactMode();
            });
            ro.observe(split);
        }
        window.addEventListener('resize', () => {
            syncActionsCompactMode();
        });
    }

    function syncActionsCompactMode() {
        const split = document.getElementById('mapsWorkspaceSplit');
        if (!split) return;
        const splitWidth = split.clientWidth || 0;
        const isNarrow = splitWidth > 0
            ? splitWidth < COMPACT_ACTIONS_SPLIT_THRESHOLD
            : window.innerWidth < 1100;
        const nextCompact = Boolean(isDetailOpen || isNarrow);
        if (isActionsCompact !== nextCompact) {
            closeRowActionMenu();
        }
        isActionsCompact = nextCompact;
        split.classList.toggle('is-actions-compact', nextCompact);
    }

    function bindRowActionMenuEvents() {
        const menu = document.getElementById('rowActionMenu');
        if (!menu) return;

        // 严格阻止菜单内所有点击事件冒泡（含选项、禁用项、分割线与留白）
        menu.addEventListener('click', (e) => {
            e.stopPropagation();
            const actBtn = e.target.closest('[data-row-menu-act]');
            if (!actBtn || actBtn.disabled) return;

            const act = actBtn.dataset.rowMenuAct;
            const rel = activeRowMenuRel;
            const item = rel ? allLocalMaps.find(m => m.rel_path === rel) || null : null;
            closeRowActionMenu();
            if (!rel || !item) return;

            if (act === 'detail') {
                hideChapterPopoverImmediate();
                selectedIds = [rel];
                lastSelectionAnchorId = rel;
                setDetailOpen(true);
            } else if (act === 'copy_ws') {
                if (item.workshop_id) {
                    copyText(item.workshop_id);
                }
            } else if (act === 'open_ws') {
                if (item.workshop_id) {
                    window.open(
                        `https://steamcommunity.com/sharedfiles/filedetails/?id=${encodeURIComponent(item.workshop_id)}`,
                        '_blank',
                        'noopener,noreferrer'
                    );
                }
            } else if (act === 'rename') {
                promptRenameMap(rel);
            } else if (act === 'delete') {
                confirmAndDeleteMaps([rel]);
            }
        });

        // 菜单内键盘方向键导航与 Tab 关闭
        menu.addEventListener('keydown', (e) => {
            if (!activeRowMenuRel) return;
            const items = Array.from(menu.querySelectorAll('[role="menuitem"]:not(:disabled)'));
            if (!items.length) return;
            const idx = items.indexOf(document.activeElement);

            if (e.key === 'ArrowDown') {
                e.preventDefault();
                items[(idx + 1 + items.length) % items.length].focus();
            } else if (e.key === 'ArrowUp') {
                e.preventDefault();
                items[(idx - 1 + items.length) % items.length].focus();
            } else if (e.key === 'Home') {
                e.preventDefault();
                items[0].focus();
            } else if (e.key === 'End') {
                e.preventDefault();
                items[items.length - 1].focus();
            } else if (e.key === 'Tab') {
                closeRowActionMenu();
            }
        });

        // 点击页面空白处自动关闭
        document.addEventListener('click', (e) => {
            if (!activeRowMenuRel) return;
            if (menu.contains(e.target)) return;
            if (activeRowMenuTrigger && activeRowMenuTrigger.contains(e.target)) return;
            closeRowActionMenu();
        });

        // 表格或页面任意滚动时自动关闭（忽略菜单自身内部滚动）
        window.addEventListener('scroll', (e) => {
            if (!activeRowMenuRel) return;
            if (menu.contains(e.target)) return;
            closeRowActionMenu();
        }, true);

        // 窗口尺寸变化时自动关闭，避免锚点错位
        window.addEventListener('resize', () => {
            if (activeRowMenuRel) closeRowActionMenu();
        });
    }

    function openRowActionMenu(triggerEl, relPath, focusFirst = false) {
        const menu = document.getElementById('rowActionMenu');
        const item = allLocalMaps.find(m => m.rel_path === relPath);
        if (!menu || !triggerEl || !item) return;

        closeRowActionMenu();
        closeFilterSortPopover();
        hideChapterPopoverImmediate();

        const hasWs = Boolean(item.workshop_id);
        const noWsTip = t('maps.cmd.no_ws_id');
        const copyWsTitle = hasWs ? `#${item.workshop_id}` : noWsTip;
        const openWsTitle = hasWs ? t('maps.local.open_ws_page') : noWsTip;

        menu.setAttribute('aria-label', t('maps.row_menu.trigger'));
        menu.innerHTML = `
            <button type="button" class="maps-row-menu-item" role="menuitem" data-row-menu-act="detail">
                <span class="maps-row-menu-icon">${ICONS.detail}</span>
                <span class="maps-row-menu-label">${escapeHtml(t('maps.row_menu.view_detail'))}</span>
            </button>
            <button type="button" class="maps-row-menu-item" role="menuitem" data-row-menu-act="copy_ws" ${hasWs ? '' : 'disabled aria-disabled="true"'} title="${escapeHtml(copyWsTitle)}">
                <span class="maps-row-menu-icon">${ICONS.copy}</span>
                <span class="maps-row-menu-label">${escapeHtml(t('maps.cmd.copy_ws_id'))}</span>
            </button>
            <button type="button" class="maps-row-menu-item" role="menuitem" data-row-menu-act="open_ws" ${hasWs ? '' : 'disabled aria-disabled="true"'} title="${escapeHtml(openWsTitle)}">
                <span class="maps-row-menu-icon">${ICONS.extLinkMenu}</span>
                <span class="maps-row-menu-label">${escapeHtml(t('maps.cmd.open_ws'))}</span>
            </button>
            <button type="button" class="maps-row-menu-item" role="menuitem" data-row-menu-act="rename">
                <span class="maps-row-menu-icon">${ICONS.rename}</span>
                <span class="maps-row-menu-label">${escapeHtml(t('maps.local.btn_rename'))}</span>
            </button>
            <div class="maps-row-menu-divider" role="separator"></div>
            <button type="button" class="maps-row-menu-item maps-row-menu-item--danger" role="menuitem" data-row-menu-act="delete">
                <span class="maps-row-menu-icon">${ICONS.trash}</span>
                <span class="maps-row-menu-label">${escapeHtml(t('maps.local.btn_delete'))}</span>
            </button>
        `;

        activeRowMenuRel = relPath;
        activeRowMenuTrigger = triggerEl;
        triggerEl.classList.add('is-open');
        triggerEl.setAttribute('aria-expanded', 'true');
        const hostRow = triggerEl.closest('tr[data-row-rel]');
        if (hostRow) hostRow.classList.add('is-menu-open');

        menu.classList.remove('is-open');
        menu.hidden = false;
        positionRowActionMenu(triggerEl, menu);
        void menu.offsetWidth;
        menu.classList.add('is-open');

        if (focusFirst) {
            const firstEnabled = menu.querySelector('[role="menuitem"]:not(:disabled)');
            if (firstEnabled) firstEnabled.focus();
        }
    }

    function positionRowActionMenu(triggerEl, menuEl) {
        if (!triggerEl || !menuEl) return;
        const rect = triggerEl.getBoundingClientRect();
        const menuW = menuEl.offsetWidth || 184;
        const menuH = menuEl.offsetHeight || 208;
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const gap = 6;
        const margin = 10;

        // 水平方向：右边缘对齐触发按钮右边缘，向左下方展开
        let left = rect.right - menuW;
        if (left < margin) left = margin;
        if (left + menuW > vw - margin) {
            left = Math.max(margin, vw - margin - menuW);
        }

        // 垂直方向：默认向下弹出；靠近视口底部空间不足时自动翻转为向上弹出
        const spaceBelow = vh - rect.bottom - margin;
        const spaceAbove = rect.top - margin;
        let top = rect.bottom + gap;
        let placement = 'bottom';

        if (rect.bottom + gap + menuH > vh - margin) {
            if (rect.top - gap - menuH >= margin || spaceAbove > spaceBelow) {
                top = Math.max(margin, rect.top - gap - menuH);
                placement = 'top';
            } else {
                top = Math.max(margin, vh - margin - menuH);
                placement = 'bottom';
            }
        }

        menuEl.dataset.placement = placement;
        menuEl.style.top = `${Math.round(top)}px`;
        menuEl.style.left = `${Math.round(left)}px`;
    }

    function closeRowActionMenu() {
        const menu = document.getElementById('rowActionMenu');
        if (activeRowMenuTrigger) {
            activeRowMenuTrigger.classList.remove('is-open');
            activeRowMenuTrigger.setAttribute('aria-expanded', 'false');
            const hostRow = activeRowMenuTrigger.closest('tr[data-row-rel]');
            if (hostRow) hostRow.classList.remove('is-menu-open');
        }
        activeRowMenuRel = '';
        activeRowMenuTrigger = null;
        if (menu) {
            menu.classList.remove('is-open');
            menu.hidden = true;
            menu.removeAttribute('data-placement');
        }
    }

    // ==================== 5. 章节代码 +N 悬浮预览气泡 ====================

    function bindChapterPopoverEvents() {
        const container = document.getElementById('localMapsTableContainer');
        const popover = document.getElementById('chaptersHoverPopover');
        if (!container || !popover) return;

        container.addEventListener('mouseover', (e) => {
            if (activeRowMenuRel || isFilterSortOpen) return;
            const trigger = e.target.closest('[data-chapters-preview]');
            if (!trigger) return;
            if (popoverCloseTimer) {
                clearTimeout(popoverCloseTimer);
                popoverCloseTimer = null;
            }
            if (popoverAnchorEl !== trigger || popover.hidden) {
                showChapterPopover(trigger, trigger.dataset.chaptersPreview);
            }
        });

        container.addEventListener('mouseout', (e) => {
            const trigger = e.target.closest('[data-chapters-preview]');
            if (!trigger) return;
            const related = e.relatedTarget;
            if (related && (trigger.contains(related) || popover.contains(related))) return;
            scheduleHideChapterPopover();
        });

        container.addEventListener('focusin', (e) => {
            const trigger = e.target.closest('[data-chapters-preview]');
            if (!trigger) return;
            if (popoverCloseTimer) {
                clearTimeout(popoverCloseTimer);
                popoverCloseTimer = null;
            }
            showChapterPopover(trigger, trigger.dataset.chaptersPreview);
        });

        container.addEventListener('focusout', (e) => {
            const trigger = e.target.closest('[data-chapters-preview]');
            if (!trigger) return;
            const related = e.relatedTarget;
            if (related && popover.contains(related)) return;
            scheduleHideChapterPopover();
        });

        popover.addEventListener('mouseenter', () => {
            if (popoverCloseTimer) {
                clearTimeout(popoverCloseTimer);
                popoverCloseTimer = null;
            }
        });

        popover.addEventListener('mouseleave', () => {
            scheduleHideChapterPopover();
        });

        popover.addEventListener('click', (e) => {
            const itemBtn = e.target.closest('[data-popover-copy]');
            if (!itemBtn) return;
            copyText(itemBtn.dataset.popoverCopy);
            triggerChapterCopyCheckmark(itemBtn);
        });

        window.addEventListener('scroll', (e) => {
            if (popover.contains(e.target)) return;
            hideChapterPopoverImmediate();
        }, true);
        window.addEventListener('resize', hideChapterPopoverImmediate);
    }

    function showChapterPopover(anchorEl, relPath) {
        const popover = document.getElementById('chaptersHoverPopover');
        const item = allLocalMaps.find(m => m.rel_path === relPath);
        if (!popover || !item || !item.chapters || !item.chapters.length) return;

        const lang = window.L4D2I18n ? window.L4D2I18n.getLang() : 'zh-CN';
        const chapters = item.chapters;

        popover.innerHTML = `
            <div class="maps-popover-head">
                <span>${escapeHtml(t('maps.local.all_chapters_title', { count: chapters.length }))}</span>
                <span>${escapeHtml(t('maps.local.click_copy_short'))}</span>
            </div>
            <div class="maps-popover-list">
                ${chapters.map((ch, idx) => {
                    const chTitle = lang === 'en' ? (ch.title_en || ch.title_zh) : (ch.title_zh || ch.title_en);
                    const numStr = String(ch.index || idx + 1).padStart(2, '0');
                    return `
                        <button type="button" class="maps-popover-item" data-popover-copy="${escapeHtml(ch.code)}">
                            <span class="maps-popover-item-left">
                                <span class="maps-popover-idx">${numStr}</span>
                                <span class="maps-popover-code">${escapeHtml(ch.code)}</span>
                            </span>
                            <span class="maps-popover-title" title="${escapeHtml(chTitle)}">${escapeHtml(chTitle)}</span>
                            <span class="maps-popover-copy-icon">${renderCopyMorphIcon()}</span>
                        </button>
                    `;
                }).join('')}
            </div>
        `;

        popover.hidden = false;
        popoverAnchorEl = anchorEl;

        // 智能定位：避免溢出视口上下左右边界
        const rect = anchorEl.getBoundingClientRect();
        const popW = popover.offsetWidth || 280;
        const popH = popover.offsetHeight || 180;
        const vw = window.innerWidth;
        const vh = window.innerHeight;
        const gap = 8;

        let top = rect.bottom + gap;
        if (top + popH > vh - 12 && rect.top - gap - popH > 12) {
            top = rect.top - gap - popH;
        } else {
            top = Math.min(top, Math.max(12, vh - popH - 12));
        }

        let left = rect.left;
        if (left + popW > vw - 12) {
            left = Math.max(12, vw - 12 - popW);
        }

        popover.style.top = `${Math.round(top)}px`;
        popover.style.left = `${Math.round(left)}px`;
    }

    function scheduleHideChapterPopover() {
        if (popoverCloseTimer) clearTimeout(popoverCloseTimer);
        popoverCloseTimer = setTimeout(hideChapterPopoverImmediate, 150);
    }

    function hideChapterPopoverImmediate() {
        if (popoverCloseTimer) {
            clearTimeout(popoverCloseTimer);
            popoverCloseTimer = null;
        }
        const popover = document.getElementById('chaptersHoverPopover');
        if (popover) popover.hidden = true;
        popoverAnchorEl = null;
    }

    // ==================== 6. 复制、非模态右侧详情面板（单选详情 / 多选汇总 / 未选活动记录）、重命名与删除 ====================

    function bindInspectorEvents() {
        const closeBtn = document.getElementById('btnCloseInspector');
        if (closeBtn) {
            closeBtn.addEventListener('click', () => setDetailOpen(false));
        }
        const backdrop = document.getElementById('inspectorBackdrop');
        if (backdrop) {
            backdrop.addEventListener('click', () => setDetailOpen(false));
        }

        const body = document.getElementById('inspectorBody');
        if (body) {
            body.addEventListener('scroll', syncInspectorHeaderScroll, { passive: true });
            body.addEventListener('click', (e) => {
                const copyChBtn = e.target.closest('[data-ins-copy-chapter]');
                if (copyChBtn) {
                    const code = copyChBtn.dataset.insCopyChapter;
                    copyText(code);
                    triggerChapterCopyCheckmark(copyChBtn);
                    return;
                }
                const copyWsBtn = e.target.closest('[data-ins-copy]');
                if (copyWsBtn) {
                    copyText(copyWsBtn.dataset.insCopy);
                    return;
                }
                const actMapBtn = e.target.closest('[data-act-select-map]');
                if (actMapBtn) {
                    focusAndSelectMapFromPane(actMapBtn.dataset.actSelectMap);
                    return;
                }
                const multiFocusBtn = e.target.closest('[data-multi-focus]');
                if (multiFocusBtn) {
                    focusAndSelectMapFromPane(multiFocusBtn.dataset.multiFocus);
                    return;
                }
                const multiRemoveBtn = e.target.closest('[data-multi-remove]');
                if (multiRemoveBtn) {
                    const rel = multiRemoveBtn.dataset.multiRemove;
                    if (rel) {
                        setSelectedIds(selectedIds.filter(id => id !== rel));
                    }
                }
            });
        }
    }

    function focusAndSelectMapFromPane(relPath) {
        if (!relPath || !allLocalMaps.some(m => m.rel_path === relPath)) return;
        const isVisible = getFilteredSortedMaps().some(m => m.rel_path === relPath);
        if (!isVisible && (searchKeyword || activeKindFilter !== 'all')) {
            resetLibraryFilters();
        }
        selectSingleId(relPath);
        requestAnimationFrame(() => {
            const rows = document.querySelectorAll('#localMapsTableContainer tbody tr[data-row-rel]');
            for (const tr of rows) {
                if (tr.dataset.rowRel === relPath) {
                    tr.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                    break;
                }
            }
        });
    }

    function triggerChapterCopyCheckmark(el) {
        if (!el) return;
        if (el._copyTimer) clearTimeout(el._copyTimer);
        el.classList.add('is-copied');
        el._copyTimer = setTimeout(() => {
            el.classList.remove('is-copied');
            el._copyTimer = null;
        }, 1400);
    }

    function syncDetailToggleButtons() {
        ['btnToggleInspector', 'btnCtxInspector'].forEach(id => {
            const btn = document.getElementById(id);
            if (!btn) return;
            btn.classList.toggle('is-active', isDetailOpen);
            btn.setAttribute('aria-expanded', isDetailOpen ? 'true' : 'false');
        });
    }

    function setDetailOpen(open) {
        isDetailOpen = Boolean(open);
        closeRowActionMenu();
        const pane = document.getElementById('mapInspectorPane');
        const split = document.getElementById('mapsWorkspaceSplit');
        const backdrop = document.getElementById('inspectorBackdrop');
        if (pane) {
            pane.classList.toggle('is-open', isDetailOpen);
            pane.setAttribute('aria-hidden', isDetailOpen ? 'false' : 'true');
        }
        if (split) {
            split.classList.toggle('is-inspector-open', isDetailOpen);
        }
        if (backdrop) {
            backdrop.hidden = !isDetailOpen;
        }
        syncActionsCompactMode();
        syncSelectionUI();
    }

    function toggleDetailPane() {
        setDetailOpen(!isDetailOpen);
    }

    function syncInspectorHeaderScroll() {
        const header = document.querySelector('#mapInspectorPane .maps-inspector-header');
        const body = document.getElementById('inspectorBody');
        if (!header || !body) return;
        header.classList.toggle('is-scrolled', body.scrollTop > 2);
    }

    function renderDetailPane() {
        const titleEl = document.getElementById('inspectorTitle');
        const badgeEl = document.getElementById('inspectorBadge');
        const body = document.getElementById('inspectorBody');
        if (!titleEl || !badgeEl || !body) return;

        const viewKey = selectedIds.join('\n');
        const viewChanged = viewKey !== lastDetailViewKey;
        lastDetailViewKey = viewKey;

        if (selectedIds.length === 0) {
            renderActivityTimeline(titleEl, badgeEl, body);
        } else if (selectedIds.length === 1) {
            const item = allLocalMaps.find(m => m.rel_path === selectedIds[0]) || null;
            if (!item) {
                renderActivityTimeline(titleEl, badgeEl, body);
            } else {
                renderSingleMapDetail(titleEl, badgeEl, body, item);
            }
        } else {
            renderMultiSelectSummary(titleEl, badgeEl, body);
        }

        if (viewChanged) {
            body.scrollTop = 0;
        }
        syncInspectorHeaderScroll();
    }

    function renderSingleMapDetail(titleEl, badgeEl, body, item) {
        const lang = window.L4D2I18n ? window.L4D2I18n.getLang() : 'zh-CN';
        const displayTitle = getMapDisplayTitle(item);
        titleEl.textContent = displayTitle;
        titleEl.title = displayTitle;

        if (item.kind === 'campaign') {
            badgeEl.innerHTML = `<span class="maps-pill maps-pill--blue">${escapeHtml(t('maps.local.badge_campaign', { count: item.chapter_count || 0 }))}</span>`;
        } else if (item.kind === 'invalid') {
            badgeEl.innerHTML = `<span class="maps-pill maps-pill--red">${escapeHtml(t('maps.local.badge_invalid'))}</span>`;
        } else {
            badgeEl.innerHTML = `<span class="maps-pill maps-pill--gray">${escapeHtml(t('maps.local.badge_addon'))}</span>`;
        }

        const sizeHuman = normalizeSizeUnits(item.size_human || formatBytes(item.size));

        const modesHtml = (item.modes && item.modes.length)
            ? item.modes.map(m => `<span class="maps-ext-chip">${escapeHtml(m)}</span>`).join('')
            : '<span class="maps-kv-muted">-</span>';

        const wsHtml = item.workshop_id
            ? `<span class="maps-ws-chip">
                   <button type="button" class="maps-ws-copy" data-ins-copy="${escapeHtml(item.workshop_id)}" title="${escapeHtml(t('maps.local.copy_ws_id'))}">#${escapeHtml(item.workshop_id)}</button>
                   <a class="maps-ws-link" href="https://steamcommunity.com/sharedfiles/filedetails/?id=${encodeURIComponent(item.workshop_id)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(t('maps.detail.open_workshop'))}">${ICONS.extLink}</a>
               </span>`
            : '<span class="maps-kv-muted">-</span>';

        const extraItems = [];
        if (item.workshop_title && item.workshop_title !== displayTitle) {
            extraItems.push(`
                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.detail.workshop_title'))}</span>
                    <div class="maps-kv-value">${escapeHtml(item.workshop_title)}</div>
                </div>
            `);
        }
        extraItems.push(`
            <div class="maps-kv-item">
                <span class="maps-kv-label">${escapeHtml(t('maps.detail.version'))}</span>
                <div class="maps-kv-value">${item.version ? escapeHtml(item.version) : '<span class="maps-kv-muted">-</span>'}</div>
            </div>
        `);
        extraItems.push(`
            <div class="maps-kv-item">
                <span class="maps-kv-label">${escapeHtml(t('maps.detail.tagline'))}</span>
                <div class="maps-kv-value">${item.tagline ? escapeHtml(item.tagline) : '<span class="maps-kv-muted">-</span>'}</div>
            </div>
        `);
        if (item.is_multi_volume && Array.isArray(item.volume_files) && item.volume_files.length > 1) {
            extraItems.push(`
                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.detail.volumes'))}</span>
                    <div class="maps-kv-value">${item.volume_files.map(vf => `<span class="maps-ext-chip">${escapeHtml(vf)}</span>`).join('')}</div>
                </div>
            `);
        }

        const chapters = item.chapters || [];
        const chaptersListHtml = chapters.length
            ? `<div class="maps-ins-chapter-list">
                ${chapters.map((ch, idx) => {
                    const chTitle = lang === 'en' ? (ch.title_en || ch.title_zh) : (ch.title_zh || ch.title_en);
                    const numStr = String(ch.index || idx + 1).padStart(2, '0');
                    return `
                        <div class="maps-ins-chapter-row">
                            <div class="maps-ins-chapter-left">
                                <span class="maps-chapter-index-badge">${numStr}</span>
                                <div class="maps-chapter-detail-text">
                                    <span class="maps-chapter-detail-name" title="${escapeHtml(chTitle)}">${escapeHtml(chTitle)}</span>
                                    <span class="maps-chapter-detail-code" title="${escapeHtml(ch.code)}">${escapeHtml(ch.code)}</span>
                                </div>
                            </div>
                            <button
                                type="button"
                                class="maps-ins-copy-btn"
                                data-ins-copy-chapter="${escapeHtml(ch.code)}"
                                title="${escapeHtml(t('maps.local.click_copy_code'))}"
                                aria-label="${escapeHtml(t('maps.local.click_copy_code'))}"
                            >${renderCopyMorphIcon()}</button>
                        </div>
                    `;
                }).join('')}
               </div>`
            : `<div class="maps-ins-no-chapters">${escapeHtml(t('maps.detail.no_chapters'))}</div>`;

        body.innerHTML = `
            <div class="maps-inspector-kv-list">
                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.detail.file'))}</span>
                    <div class="maps-kv-value">${escapeHtml(item.filename || item.rel_path)}</div>
                </div>

                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.detail.size'))}</span>
                    <div class="maps-kv-value">${escapeHtml(sizeHuman)} <span class="maps-kv-muted">(${escapeHtml(String(item.size))} B)</span></div>
                </div>

                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.detail.mtime'))}</span>
                    <div class="maps-kv-value">${escapeHtml(item.mtime || '-')}</div>
                </div>

                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.detail.author'))}</span>
                    <div class="maps-kv-value">${item.author ? escapeHtml(item.author) : '<span class="maps-kv-muted">-</span>'}</div>
                </div>

                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.detail.modes'))}</span>
                    <div class="maps-kv-value">${modesHtml}</div>
                </div>

                <div class="maps-kv-item">
                    <span class="maps-kv-label">Workshop ID</span>
                    <div class="maps-kv-value">${wsHtml}</div>
                </div>

                ${extraItems.join('')}
            </div>

            <div class="maps-inspector-chapters">
                <div class="maps-inspector-section-head">
                    <span class="maps-inspector-section-title">${escapeHtml(t('maps.local.col_chapters'))} (${chapters.length})</span>
                </div>
                ${chaptersListHtml}
            </div>
        `;
    }

    function renderMultiSelectSummary(titleEl, badgeEl, body) {
        const mapByPath = new Map(allLocalMaps.map(m => [m.rel_path, m]));
        const selectedItems = selectedIds.map(id => mapByPath.get(id)).filter(Boolean);
        const count = selectedItems.length;
        const headerText = t('maps.multi.title', { count });
        titleEl.textContent = headerText;
        titleEl.title = headerText;
        badgeEl.innerHTML = '';

        let totalBytes = 0;
        let campaignCount = 0;
        let totalChapters = 0;
        let addonCount = 0;
        let wsLinkedCount = 0;

        selectedItems.forEach(item => {
            totalBytes += Number(item.size) || 0;
            if (item.kind === 'campaign') {
                campaignCount++;
                totalChapters += Number(item.chapter_count) || 0;
            } else {
                addonCount++;
            }
            if (item.workshop_id) {
                wsLinkedCount++;
            }
        });

        const removeTip = t('maps.multi.remove_one');
        const rowsHtml = selectedItems.map(item => {
            const name = getMapDisplayTitle(item);
            const sizeStr = normalizeSizeUnits(item.size_human || formatBytes(item.size));
            return `
                <div class="maps-multi-row">
                    <button type="button" class="maps-multi-row-main" data-multi-focus="${escapeHtml(item.rel_path)}">
                        <span class="maps-multi-row-title" title="${escapeHtml(name)}">${escapeHtml(name)}</span>
                        <span class="maps-multi-row-sub">${escapeHtml(item.filename || item.rel_path)} · ${escapeHtml(sizeStr)}</span>
                    </button>
                    <button
                        type="button"
                        class="maps-multi-remove-btn"
                        data-multi-remove="${escapeHtml(item.rel_path)}"
                        title="${escapeHtml(removeTip)}"
                        aria-label="${escapeHtml(removeTip)}"
                    >${ICONS.close}</button>
                </div>
            `;
        }).join('');

        body.innerHTML = `
            <div class="maps-inspector-kv-list">
                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.multi.total_size'))}</span>
                    <div class="maps-kv-value">${escapeHtml(formatBytes(totalBytes))} <span class="maps-kv-muted">(${escapeHtml(String(totalBytes))} B)</span></div>
                </div>

                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.multi.breakdown'))}</span>
                    <div class="maps-kv-value">${escapeHtml(t('maps.multi.breakdown_val', {
                        campaigns: campaignCount,
                        chapters: totalChapters,
                        addons: addonCount
                    }))}</div>
                </div>

                <div class="maps-kv-item">
                    <span class="maps-kv-label">${escapeHtml(t('maps.multi.ws_count'))}</span>
                    <div class="maps-kv-value">${escapeHtml(t('maps.multi.ws_count_val', { count: wsLinkedCount }))}</div>
                </div>
            </div>

            <div class="maps-multi-section">
                <div class="maps-inspector-section-head">
                    <span class="maps-inspector-section-title">${escapeHtml(t('maps.multi.list_title', { count }))}</span>
                </div>
                <div class="maps-multi-list">${rowsHtml}</div>
            </div>
        `;
    }

    function getActivityEpochMs(act) {
        const tsNum = Number(act && act.ts);
        if (tsNum > 0) return tsNum * 1000;
        if (act && act.timestamp) {
            const parsed = Date.parse(String(act.timestamp).replace(' ', 'T'));
            if (!Number.isNaN(parsed)) return parsed;
        }
        return 0;
    }

    function formatActivityTime(epochMs, rawTimestamp, todayStartMs) {
        if (!epochMs) return String(rawTimestamp || '').slice(0, 16) || '-';
        const nowMs = Date.now();
        const diffSec = Math.floor((nowMs - epochMs) / 1000);
        if (diffSec >= 0 && diffSec < 60) {
            return t('maps.act.just_now');
        }
        if (diffSec >= 60 && diffSec < 3600) {
            return t('maps.act.mins_ago', { n: Math.floor(diffSec / 60) });
        }
        if (diffSec >= 3600 && diffSec < 86400 && epochMs >= todayStartMs) {
            return t('maps.act.hours_ago', { n: Math.floor(diffSec / 3600) });
        }
        const d = new Date(epochMs);
        const nowYear = new Date(nowMs).getFullYear();
        const pad = (n) => String(n).padStart(2, '0');
        const mdhm = `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
        return d.getFullYear() === nowYear ? mdhm : `${d.getFullYear()}-${mdhm}`;
    }

    function getActivityVisualMeta(act) {
        const kind = act.kind || 'info';
        const isFailed = act.status === 'failed';
        if (kind === 'upload') {
            return isFailed
                ? { tone: 'danger', icon: ICONS.actFail }
                : { tone: 'success', icon: ICONS.actUpload };
        }
        if (kind === 'workshop' || kind === 'download') {
            return isFailed
                ? { tone: 'danger', icon: ICONS.actFail }
                : { tone: 'success', icon: ICONS.actDownload };
        }
        if (kind === 'delete') {
            return { tone: 'danger', icon: ICONS.trash };
        }
        if (kind === 'rename') {
            return { tone: 'info', icon: ICONS.rename };
        }
        if (kind === 'reload') {
            return { tone: 'info', icon: ICONS.actReload };
        }
        return { tone: 'info', icon: ICONS.detail };
    }

    function renderActivityTimeline(titleEl, badgeEl, body) {
        const actTitle = t('maps.act.title');
        titleEl.textContent = actTitle;
        titleEl.title = actTitle;
        badgeEl.innerHTML = '';

        if (!recentActivities.length) {
            body.innerHTML = `
                <div class="maps-activity-empty">
                    <div class="maps-activity-empty-title">${escapeHtml(t('maps.act.empty_title'))}</div>
                    <div class="maps-activity-empty-desc">${escapeHtml(t('maps.act.empty_desc'))}</div>
                </div>
            `;
            return;
        }

        const mapByPath = new Map(allLocalMaps.map(m => [m.rel_path, m]));
        const now = new Date();
        const todayStartMs = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
        const yesterdayStartMs = todayStartMs - 86400 * 1000;

        const sorted = [...recentActivities].sort((a, b) => getActivityEpochMs(b) - getActivityEpochMs(a));
        const groups = [
            { key: 'today', label: t('maps.act.group_today'), items: [] },
            { key: 'yesterday', label: t('maps.act.group_yesterday'), items: [] },
            { key: 'earlier', label: t('maps.act.group_earlier'), items: [] }
        ];

        sorted.forEach(act => {
            const ms = getActivityEpochMs(act);
            if (ms >= todayStartMs) {
                groups[0].items.push({ act, ms });
            } else if (ms >= yesterdayStartMs) {
                groups[1].items.push({ act, ms });
            } else {
                groups[2].items.push({ act, ms });
            }
        });

        const buildActivityDescHtml = (act) => {
            const kind = act.kind || 'info';
            const isFailed = act.status === 'failed';
            const extra = act.extra || {};
            const targetPath = String(act.target_path || '').trim();
            const liveMap = targetPath ? (mapByPath.get(targetPath) || null) : null;
            const rawLabel = liveMap
                ? getMapDisplayTitle(liveMap)
                : (act.target_name || targetPath || '');
            const mapRefHtml = rawLabel
                ? (liveMap
                    ? `<button type="button" class="maps-act-map-link" data-act-select-map="${escapeHtml(liveMap.rel_path)}">${escapeHtml(rawLabel)}</button>`
                    : `<span class="maps-act-map-name">${escapeHtml(rawLabel)}</span>`)
                : '';

            if (kind === 'upload') {
                if (isFailed) {
                    return `${escapeHtml(t('maps.act.upload_fail'))}${mapRefHtml ? ` · ${mapRefHtml}` : ''}`;
                }
                const moreCnt = Math.max(0, (Number(extra.count) || 1) - 1);
                const moreTag = moreCnt > 0 ? ` <span class="maps-kv-muted">(+${moreCnt})</span>` : '';
                return `${escapeHtml(t('maps.act.upload_ok'))}${mapRefHtml ? ` ${mapRefHtml}` : ''}${moreTag}`;
            }

            if (kind === 'workshop') {
                const label = isFailed ? t('maps.act.ws_fail') : t('maps.act.ws_ok');
                return `${escapeHtml(label)}${mapRefHtml ? ` · ${mapRefHtml}` : ''}`;
            }

            if (kind === 'download') {
                const label = isFailed ? t('maps.act.dl_fail') : t('maps.act.dl_ok');
                return `${escapeHtml(label)}${mapRefHtml ? ` · ${mapRefHtml}` : ''}`;
            }

            if (kind === 'rename') {
                const oldName = extra.old_name || '-';
                return `${escapeHtml(t('maps.act.rename_ok', { old: oldName }))}${mapRefHtml ? ` ${mapRefHtml}` : ''}`;
            }

            if (kind === 'delete') {
                const delCnt = Number(extra.count) || 1;
                if (delCnt > 1) {
                    const names = Array.isArray(extra.names) && extra.names.length
                        ? ` (${extra.names.join(', ')}${delCnt > extra.names.length ? '…' : ''})`
                        : '';
                    return `${escapeHtml(t('maps.act.delete_batch', { count: delCnt }))}<span class="maps-kv-muted">${escapeHtml(names)}</span>`;
                }
                return `${escapeHtml(t('maps.act.delete_single'))}${mapRefHtml ? ` ${mapRefHtml}` : ''}`;
            }

            if (kind === 'reload') {
                return escapeHtml(t('maps.act.reload_ok', { count: Number(extra.count) || 0 }));
            }

            return mapRefHtml || escapeHtml(rawLabel || '-');
        };

        const groupsHtml = groups
            .filter(g => g.items.length > 0)
            .map(g => {
                const itemsHtml = g.items.map(({ act, ms }) => {
                    const { tone, icon } = getActivityVisualMeta(act);
                    const descHtml = buildActivityDescHtml(act);
                    const timeStr = formatActivityTime(ms, act.timestamp, todayStartMs);
                    const errText = act.status === 'failed' && act.extra && act.extra.error
                        ? `<div class="maps-act-error">${escapeHtml(act.extra.error)}</div>`
                        : '';
                    return `
                        <div class="maps-activity-item">
                            <span class="maps-act-icon maps-act-icon--${tone}">${icon}</span>
                            <div class="maps-act-body">
                                <div class="maps-act-desc">${descHtml}</div>
                                ${errText}
                                <span class="maps-act-time" title="${escapeHtml(act.timestamp || '')}">${escapeHtml(timeStr)}</span>
                            </div>
                        </div>
                    `;
                }).join('');

                return `
                    <div class="maps-activity-group">
                        <div class="maps-activity-group-title">${escapeHtml(g.label)}</div>
                        <div class="maps-activity-list">${itemsHtml}</div>
                    </div>
                `;
            }).join('');

        body.innerHTML = `<div class="maps-activity-feed">${groupsHtml}</div>`;
    }

    async function copyText(text, customToast) {
        const str = String(text ?? '');
        try {
            await navigator.clipboard.writeText(str);
            showToast(customToast || `${t('con.copied')}: ${str}`);
        } catch (_) {
            const ta = document.createElement('textarea');
            ta.value = str;
            ta.style.position = 'fixed';
            ta.style.opacity = '0';
            document.body.appendChild(ta);
            ta.select();
            document.execCommand('copy');
            ta.remove();
            showToast(customToast || `${t('con.copied')}: ${str}`);
        }
    }

    async function promptRenameMap(relPath) {
        const item = allLocalMaps.find(m => m.rel_path === relPath);
        if (!item) return;

        const { value: newName } = await Swal.fire({
            title: t('maps.rename.title'),
            input: 'text',
            inputValue: item.filename,
            inputLabel: `${t('maps.rename.current')}: ${item.filename}`,
            showCancelButton: true,
            confirmButtonColor: '#111827',
            confirmButtonText: t('maps.local.btn_rename'),
            cancelButtonText: t('con.common.cancel'),
            inputValidator: (val) => {
                const s = (val || '').trim();
                if (!s) return t('maps.rename.err_empty');
                if (s === '.' || s === '..' || /[\\/]/.test(s) || s.startsWith('.')) {
                    return t('maps.rename.err_invalid');
                }
                return null;
            }
        });

        if (!newName || newName.trim() === item.filename) return;

        try {
            const res = await apiJson('/api/maps/rename', {
                method: 'POST',
                body: { path: item.rel_path, new_name: newName.trim() }
            });
            if (res.new_path) {
                selectedIds = selectedIds.map(id => (id === item.rel_path ? res.new_path : id));
                if (lastSelectionAnchorId === item.rel_path) {
                    lastSelectionAnchorId = res.new_path;
                }
            }
            showToast(res.message || t('maps.toast.renamed'));
            await loadLocalMaps(false);
        } catch (err) {
            showToast(err.message, true);
        }
    }

    async function confirmAndDeleteMaps(paths) {
        const cleanPaths = (paths || []).filter(Boolean);
        if (!cleanPaths.length) return;

        let totalBytes = 0;
        cleanPaths.forEach(p => {
            const hit = allLocalMaps.find(m => m.rel_path === p);
            if (hit) totalBytes += (hit.size || 0);
        });

        const isSingle = cleanPaths.length === 1;
        const titleText = isSingle
            ? t('maps.delete.single_title')
            : t('maps.delete.batch_title', { count: cleanPaths.length });
        const bodyHtml = isSingle
            ? `${escapeHtml(t('maps.delete.single_desc'))}<br><code style="display:inline-block;margin-top:6px;">${escapeHtml(cleanPaths[0])}</code> (${escapeHtml(formatBytes(totalBytes))})`
            : `${escapeHtml(t('maps.delete.batch_desc', { count: cleanPaths.length, size: formatBytes(totalBytes) }))}`;

        const result = await Swal.fire({
            title: titleText,
            html: bodyHtml,
            icon: 'warning',
            showCancelButton: true,
            confirmButtonColor: '#DC2626',
            confirmButtonText: t('maps.local.btn_delete'),
            cancelButtonText: t('con.common.cancel')
        });
        if (!result.isConfirmed) return;

        try {
            const res = await apiJson('/api/maps/delete', {
                method: 'POST',
                body: { paths: cleanPaths }
            });
            const removedSet = new Set(cleanPaths);
            selectedIds = selectedIds.filter(id => !removedSet.has(id));
            if (removedSet.has(lastSelectionAnchorId)) {
                lastSelectionAnchorId = selectedIds.length ? selectedIds[selectedIds.length - 1] : '';
            }
            showToast(res.message || t('maps.toast.deleted'));
            await loadLocalMaps(false);
        } catch (err) {
            showToast(err.message, true);
        }
    }

    // ==================== 7. 「添加地图」Modal 与全屏拖拽蒙层 ====================

    function bindAddMapModalEvents() {
        document.getElementById('addMapTabs').addEventListener('click', (e) => {
            const tab = e.target.closest('[data-add-tab]');
            if (!tab) return;
            switchAddMapTab(tab.dataset.addTab);
        });
    }

    function openAddMapModal(tab = 'upload') {
        closeRowActionMenu();
        switchAddMapTab(tab);
        document.getElementById('addMapModal').hidden = false;
        if (tab === 'download') {
            setTimeout(() => document.getElementById('mapDownloadInput')?.focus(), 40);
        }
    }

    function switchAddMapTab(tab) {
        activeAddModalTab = tab === 'download' ? 'download' : 'upload';
        document.querySelectorAll('#addMapTabs [data-add-tab]').forEach(btn => {
            const isAct = btn.dataset.addTab === activeAddModalTab;
            btn.classList.toggle('is-active', isAct);
            btn.setAttribute('aria-selected', isAct ? 'true' : 'false');
        });
        document.getElementById('addMapTabUpload').hidden = activeAddModalTab !== 'upload';
        document.getElementById('addMapTabDownload').hidden = activeAddModalTab !== 'download';
        document.getElementById('addModalUploadActions').hidden = activeAddModalTab !== 'upload';
        document.getElementById('addModalDownloadActions').hidden = activeAddModalTab !== 'download';
    }

    function isOverwriteChecked() {
        const el = document.getElementById('addMapOverwriteCheck');
        return el ? Boolean(el.checked) : true;
    }

    function bindGlobalDragDropEvents() {
        const overlay = document.getElementById('globalDropOverlay');
        if (!overlay) return;

        const hasFiles = (dt) => {
            if (!dt || !dt.types) return false;
            return Array.from(dt.types).includes('Files');
        };

        const hideOverlay = () => {
            globalDragDepth = 0;
            overlay.hidden = true;
            overlay.setAttribute('aria-hidden', 'true');
        };

        window.addEventListener('dragenter', (e) => {
            if (!hasFiles(e.dataTransfer)) return;
            const addModal = document.getElementById('addMapModal');
            // 若「添加地图 -> 本地分片上传」已打开，则由弹窗内拖拽区直接响应，避免双重遮罩
            if (addModal && !addModal.hidden && activeAddModalTab === 'upload') return;

            e.preventDefault();
            globalDragDepth++;
            overlay.hidden = false;
            overlay.setAttribute('aria-hidden', 'false');
        });

        window.addEventListener('dragover', (e) => {
            if (!hasFiles(e.dataTransfer)) return;
            const addModal = document.getElementById('addMapModal');
            if (addModal && !addModal.hidden && activeAddModalTab === 'upload') return;
            e.preventDefault();
            if (e.dataTransfer) e.dataTransfer.dropEffect = 'copy';
        });

        window.addEventListener('dragleave', (e) => {
            if (overlay.hidden) return;
            e.preventDefault();
            globalDragDepth = Math.max(0, globalDragDepth - 1);
            if (globalDragDepth === 0) {
                hideOverlay();
            }
        });

        window.addEventListener('drop', (e) => {
            if (overlay.hidden) return;
            e.preventDefault();
            const files = Array.from(e.dataTransfer?.files || []);
            hideOverlay();
            if (files.length) {
                closeQueueDrawer();
                openAddMapModal('upload');
                handleSelectedUploadFiles(files);
            }
        });

        window.addEventListener('blur', hideOverlay);
        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && !overlay.hidden) hideOverlay();
        });
    }

    // ==================== 8. 本地分片并发续传 ====================

    function bindUploadEvents() {
        const dropzone = document.getElementById('mapUploadDropzone');
        const fileInput = document.getElementById('mapUploadInput');

        dropzone.addEventListener('click', () => fileInput.click());
        dropzone.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                fileInput.click();
            }
        });

        ['dragenter', 'dragover'].forEach(evt => {
            dropzone.addEventListener(evt, (e) => {
                e.preventDefault();
                e.stopPropagation();
                dropzone.classList.add('is-dragover');
            });
        });

        ['dragleave', 'drop'].forEach(evt => {
            dropzone.addEventListener(evt, (e) => {
                e.preventDefault();
                e.stopPropagation();
                dropzone.classList.remove('is-dragover');
            });
        });

        dropzone.addEventListener('drop', (e) => {
            const files = Array.from(e.dataTransfer?.files || []);
            handleSelectedUploadFiles(files);
        });

        fileInput.addEventListener('change', () => {
            const files = Array.from(fileInput.files || []);
            fileInput.value = '';
            handleSelectedUploadFiles(files);
        });

        document.getElementById('uploadSessionContainer').addEventListener('click', handleUploadActionClick);
    }

    function handleUploadActionClick(e) {
        const actBtn = e.target.closest('[data-upload-act]');
        if (!actBtn) return;
        const jobId = Number(actBtn.dataset.jobId);
        const act = actBtn.dataset.uploadAct;
        const job = uploadJobs.find(j => j.id === jobId);
        if (!job) return;

        if (act === 'pause') {
            pauseUploadJob(job);
        } else if (act === 'resume') {
            startOrResumeUploadJob(job);
        } else if (act === 'cancel') {
            cancelUploadJob(job);
        } else if (act === 'dismiss') {
            const idx = uploadJobs.indexOf(job);
            if (idx >= 0) uploadJobs.splice(idx, 1);
            syncAllUploadViews();
        }
    }

    function handleSelectedUploadFiles(files) {
        if (!files.length) return;
        const overwrite = isOverwriteChecked();

        for (const file of files) {
            const lower = file.name.toLowerCase();
            const matchedExt = ALLOWED_EXTS.find(ext => lower.endsWith(ext));
            if (!matchedExt) {
                showToast(t('maps.upload.err_format', { name: file.name }), true);
                continue;
            }
            if (file.size <= 0) {
                showToast(t('maps.upload.err_empty', { name: file.name }), true);
                continue;
            }

            const existingJob = uploadJobs.find(j =>
                j.file.name === file.name &&
                j.file.size === file.size &&
                (j.status === 'paused' || j.status === 'failed')
            );
            if (existingJob) {
                existingJob.file = file;
                existingJob.overwrite = overwrite;
                startOrResumeUploadJob(existingJob);
                continue;
            }

            const job = {
                id: uploadJobSeq++,
                file,
                filename: file.name,
                fileSize: file.size,
                overwrite,
                fingerprint: '',
                uploadId: '',
                chunkSize: CHUNK_SIZE,
                totalChunks: Math.max(1, Math.ceil(file.size / CHUNK_SIZE)),
                completedChunks: new Set(),
                inFlightBytes: new Map(),
                resumed: false,
                status: 'initializing', // initializing | uploading | paused | merging | completed | failed
                speedBps: 0,
                error: '',
                installedCount: 0,
                activeXhrs: new Set(),
                abortedByUser: false
            };
            uploadJobs.unshift(job);
            syncAllUploadViews();
            startOrResumeUploadJob(job);
        }
    }

    function pauseUploadJob(job) {
        if (job.status !== 'uploading' && job.status !== 'initializing') return;
        job.abortedByUser = true;
        job.status = 'paused';
        job.speedBps = 0;
        job.activeXhrs.forEach(xhr => {
            try { xhr.abort(); } catch (_) {}
        });
        job.activeXhrs.clear();
        job.inFlightBytes.clear();
        syncAllUploadViews();
    }

    async function cancelUploadJob(job) {
        job.abortedByUser = true;
        job.activeXhrs.forEach(xhr => {
            try { xhr.abort(); } catch (_) {}
        });
        job.activeXhrs.clear();
        job.inFlightBytes.clear();
        const uid = job.uploadId;
        const idx = uploadJobs.indexOf(job);
        if (idx >= 0) uploadJobs.splice(idx, 1);
        syncAllUploadViews();
        if (uid) {
            try {
                await apiJson(`/api/maps/upload/${encodeURIComponent(uid)}`, { method: 'DELETE' });
            } catch (_) {}
        }
    }

    function uploadSingleChunkXhr(job, chunkIndex) {
        return new Promise((resolve, reject) => {
            const start = chunkIndex * job.chunkSize;
            const end = Math.min(job.fileSize, start + job.chunkSize);
            const blob = job.file.slice(start, end);

            const xhr = new XMLHttpRequest();
            job.activeXhrs.add(xhr);
            xhr.open(
                'POST',
                `/api/maps/upload/chunk?upload_id=${encodeURIComponent(job.uploadId)}&chunk_index=${chunkIndex}`,
                true
            );
            xhr.setRequestHeader('Content-Type', 'application/octet-stream');

            xhr.upload.onprogress = (e) => {
                if (e.lengthComputable && !job.abortedByUser) {
                    job.inFlightBytes.set(chunkIndex, e.loaded);
                    scheduleUploadViewsRender();
                }
            };

            const cleanup = () => {
                job.activeXhrs.delete(xhr);
                job.inFlightBytes.delete(chunkIndex);
            };

            xhr.onload = () => {
                cleanup();
                if (xhr.status >= 200 && xhr.status < 300) {
                    try {
                        const res = JSON.parse(xhr.responseText || '{}');
                        if (res.success) {
                            resolve(res);
                            return;
                        }
                        reject(new Error(res.error || `Chunk #${chunkIndex} failed`));
                    } catch (err) {
                        reject(err);
                    }
                } else {
                    let msg = `HTTP ${xhr.status}`;
                    try {
                        const res = JSON.parse(xhr.responseText || '{}');
                        if (res.error) msg = res.error;
                    } catch (_) {}
                    reject(new Error(msg));
                }
            };

            xhr.onerror = () => {
                cleanup();
                reject(new Error('Network error'));
            };

            xhr.onabort = () => {
                cleanup();
                reject(new Error('__ABORTED__'));
            };

            xhr.send(blob);
        });
    }

    async function uploadChunkWithRetry(job, chunkIndex) {
        let attempt = 0;
        while (attempt < CHUNK_MAX_RETRIES) {
            if (job.abortedByUser) throw new Error('__ABORTED__');
            try {
                await uploadSingleChunkXhr(job, chunkIndex);
                job.completedChunks.add(chunkIndex);
                return;
            } catch (err) {
                if (job.abortedByUser || err.message === '__ABORTED__') {
                    throw new Error('__ABORTED__');
                }
                attempt++;
                if (attempt >= CHUNK_MAX_RETRIES) throw err;
                await new Promise(r => setTimeout(r, 500 * attempt));
            }
        }
    }

    async function startOrResumeUploadJob(job) {
        job.abortedByUser = false;
        job.error = '';
        job.status = 'initializing';
        syncAllUploadViews();

        try {
            if (!job.fingerprint) {
                job.fingerprint = await computeFileFingerprint(job.file);
            }
            if (job.abortedByUser) return;

            const initData = await apiJson('/api/maps/upload/init', {
                method: 'POST',
                body: {
                    filename: job.filename,
                    file_size: job.fileSize,
                    chunk_size: CHUNK_SIZE,
                    fingerprint: job.fingerprint,
                    overwrite: job.overwrite
                }
            });
            if (job.abortedByUser) return;

            job.uploadId = initData.upload_id;
            job.chunkSize = initData.chunk_size || CHUNK_SIZE;
            job.totalChunks = initData.total_chunks;
            job.resumed = Boolean(initData.resumed);
            job.completedChunks = new Set(initData.uploaded_chunks || []);
            job.status = 'uploading';
            syncAllUploadViews();

            const pendingQueue = [];
            for (let i = 0; i < job.totalChunks; i++) {
                if (!job.completedChunks.has(i)) pendingQueue.push(i);
            }

            let lastBytesSnap = calcUploadedBytes(job);
            let lastTimeSnap = performance.now();
            const speedTimer = setInterval(() => {
                if (job.status !== 'uploading') return;
                const now = performance.now();
                const dt = (now - lastTimeSnap) / 1000;
                if (dt >= 0.4) {
                    const curBytes = calcUploadedBytes(job);
                    const inst = Math.max(0, (curBytes - lastBytesSnap) / dt);
                    job.speedBps = job.speedBps > 0 ? (0.6 * inst + 0.4 * job.speedBps) : inst;
                    lastBytesSnap = curBytes;
                    lastTimeSnap = now;
                    scheduleUploadViewsRender();
                }
            }, 450);

            try {
                let cursor = 0;
                const workerCount = Math.min(UPLOAD_CONCURRENCY, Math.max(1, pendingQueue.length));
                const workers = Array.from({ length: workerCount }, async () => {
                    while (cursor < pendingQueue.length && !job.abortedByUser) {
                        const idx = pendingQueue[cursor++];
                        await uploadChunkWithRetry(job, idx);
                        scheduleUploadViewsRender();
                    }
                });
                await Promise.all(workers);
            } finally {
                clearInterval(speedTimer);
            }

            if (job.abortedByUser) return;

            job.status = 'merging';
            job.speedBps = 0;
            syncAllUploadViews();

            const compRes = await apiJson('/api/maps/upload/complete', {
                method: 'POST',
                body: {
                    upload_id: job.uploadId,
                    overwrite: job.overwrite
                }
            });

            job.status = 'completed';
            job.installedCount = (compRes.installed_files || []).length;
            syncAllUploadViews();
            showToast(compRes.message || t('maps.upload.done_toast', { name: job.filename }));
            await loadLocalMaps(false);
        } catch (err) {
            if (job.abortedByUser || err.message === '__ABORTED__') {
                job.status = 'paused';
                job.speedBps = 0;
                syncAllUploadViews();
                return;
            }
            job.status = 'failed';
            job.speedBps = 0;
            job.error = err.message;
            recentActivities.unshift({
                id: `local_up_fail_${Date.now()}`,
                kind: 'upload',
                status: 'failed',
                timestamp: '',
                ts: Date.now() / 1000,
                target_path: '',
                target_name: job.filename,
                extra: { error: String(err.message || '').slice(0, 120) }
            });
            syncAllUploadViews();
            if (isDetailOpen && selectedIds.length === 0) {
                renderDetailPane();
            }
            showToast(`${job.filename}: ${err.message}`, true);
        }
    }

    function calcUploadedBytes(job) {
        if (job.status === 'completed' || job.status === 'merging') return job.fileSize;
        let sum = 0;
        job.completedChunks.forEach(idx => {
            if (idx < job.totalChunks - 1) {
                sum += job.chunkSize;
            } else {
                sum += job.fileSize - (job.totalChunks - 1) * job.chunkSize;
            }
        });
        job.inFlightBytes.forEach(loaded => {
            sum += loaded;
        });
        return Math.min(job.fileSize, sum);
    }

    let uploadRenderPending = false;
    function scheduleUploadViewsRender() {
        if (uploadRenderPending) return;
        uploadRenderPending = true;
        requestAnimationFrame(() => {
            uploadRenderPending = false;
            syncAllUploadViews();
        });
    }

    function syncAllUploadViews() {
        renderUploadJobs();
        updateKpiAndTaskIndicators();
        renderTaskQueueDrawer();
        renderFloatingTaskWidget();
    }

    function buildUploadCardHtml(job, inDrawer = false) {
        const uploadedBytes = calcUploadedBytes(job);
        const pct = job.fileSize > 0 ? Math.min(100, (uploadedBytes / job.fileSize) * 100) : 0;

        let statusPill = '';
        let barClass = '';
        let controlsHtml = '';

        if (job.status === 'initializing' || job.status === 'uploading') {
            const label = job.resumed ? t('maps.upload.st_resuming') : t('maps.upload.st_uploading');
            statusPill = `<span class="maps-pill maps-pill--blue">${escapeHtml(label)}</span>`;
            controlsHtml = `
                <button type="button" class="maps-btn maps-btn--ghost maps-btn--xs" data-upload-act="pause" data-job-id="${job.id}">${ICONS.pause}<span>${escapeHtml(t('maps.upload.btn_pause'))}</span></button>
                <button type="button" class="maps-btn maps-btn--danger-ghost maps-btn--xs" data-upload-act="cancel" data-job-id="${job.id}">${ICONS.close}</button>
            `;
        } else if (job.status === 'paused') {
            statusPill = `<span class="maps-pill maps-pill--amber">${escapeHtml(t('maps.upload.st_paused'))}</span>`;
            barClass = 'is-paused';
            controlsHtml = `
                <button type="button" class="maps-btn maps-btn--outline maps-btn--xs" data-upload-act="resume" data-job-id="${job.id}">${ICONS.play}<span>${escapeHtml(t('maps.upload.btn_resume'))}</span></button>
                <button type="button" class="maps-btn maps-btn--danger-ghost maps-btn--xs" data-upload-act="cancel" data-job-id="${job.id}">${ICONS.close}</button>
            `;
        } else if (job.status === 'merging') {
            statusPill = `<span class="maps-pill maps-pill--purple">${escapeHtml(t('maps.upload.st_merging'))}</span>`;
        } else if (job.status === 'completed') {
            statusPill = `<span class="maps-pill maps-pill--green">${escapeHtml(t('maps.upload.st_done'))}</span>`;
            barClass = 'is-done';
            controlsHtml = `<button type="button" class="maps-btn maps-btn--ghost maps-btn--xs" data-upload-act="dismiss" data-job-id="${job.id}" aria-label="移除">${ICONS.close}</button>`;
        } else {
            statusPill = `<span class="maps-pill maps-pill--red">${escapeHtml(t('maps.upload.st_failed'))}</span>`;
            barClass = 'is-error';
            controlsHtml = `
                <button type="button" class="maps-btn maps-btn--outline maps-btn--xs" data-upload-act="resume" data-job-id="${job.id}">${ICONS.retry}<span>${escapeHtml(t('maps.queue.btn_retry'))}</span></button>
                <button type="button" class="maps-btn maps-btn--danger-ghost maps-btn--xs" data-upload-act="cancel" data-job-id="${job.id}">${ICONS.close}</button>
            `;
        }

        const speedStr = (job.status === 'uploading' && job.speedBps > 0)
            ? ` · ${formatBytes(job.speedBps)}/s`
            : '';
        const isActive = job.status === 'initializing' || job.status === 'uploading' || job.status === 'merging';

        if (inDrawer) {
            return `
                <div class="maps-task-card ${isActive ? 'is-active' : ''}">
                    <div class="maps-task-head">
                        <div class="maps-task-title-group">
                            <div class="maps-task-title-row">
                                <span class="maps-pill maps-pill--gray">${escapeHtml(t('maps.upload.tag_local'))}</span>
                                <span class="maps-task-title" title="${escapeHtml(job.filename)}">${escapeHtml(job.filename)}</span>
                                ${statusPill}
                            </div>
                        </div>
                        <div class="maps-task-actions">${controlsHtml}</div>
                    </div>
                    <div class="maps-progress-track">
                        <div class="maps-progress-bar ${barClass}" style="width:${pct.toFixed(1)}%;"></div>
                    </div>
                    <div class="maps-task-stats">
                        <span>${escapeHtml(formatBytes(uploadedBytes))} / ${escapeHtml(formatBytes(job.fileSize))}${escapeHtml(speedStr)}</span>
                        <span>${pct.toFixed(1)}%</span>
                    </div>
                    ${job.error ? `<div class="maps-task-error">${escapeHtml(job.error)}</div>` : ''}
                </div>
            `;
        }

        return `
            <div class="maps-upload-item">
                <div class="maps-upload-top">
                    <div class="maps-upload-name-wrap">
                        <span class="maps-upload-name" title="${escapeHtml(job.filename)}">${escapeHtml(job.filename)}</span>
                        ${statusPill}
                    </div>
                    <div class="maps-task-actions">${controlsHtml}</div>
                </div>
                <div class="maps-progress-track">
                    <div class="maps-progress-bar ${barClass}" style="width:${pct.toFixed(1)}%;"></div>
                </div>
                <div class="maps-upload-meta">
                    <span>${escapeHtml(formatBytes(uploadedBytes))} / ${escapeHtml(formatBytes(job.fileSize))}${escapeHtml(speedStr)}</span>
                    <span>${job.completedChunks.size} / ${job.totalChunks} ${escapeHtml(t('maps.upload.chunks_unit'))} (${pct.toFixed(1)}%)</span>
                </div>
                ${job.error ? `<div class="maps-task-error">${escapeHtml(job.error)}</div>` : ''}
            </div>
        `;
    }

    function renderUploadJobs() {
        const container = document.getElementById('uploadSessionContainer');
        if (!container) return;
        if (!uploadJobs.length) {
            container.hidden = true;
            container.innerHTML = '';
            return;
        }
        container.hidden = false;
        container.innerHTML = uploadJobs.map(job => buildUploadCardHtml(job, false)).join('');
    }

    // ==================== 9. 链接解析下载、任务抽屉与右下角悬浮窗 ====================

    function bindDownloadAndQueueEvents() {
        document.getElementById('btnEnqueueSources').addEventListener('click', handleDirectEnqueue);
        document.getElementById('btnParseSources').addEventListener('click', handleParsePreview);
        document.getElementById('btnConfirmParsedDownload').addEventListener('click', handleConfirmParsedEnqueue);

        document.getElementById('btnRefreshTasks').addEventListener('click', () => loadDownloadTasks(false, true));
        document.getElementById('btnClearFinishedTasks').addEventListener('click', async () => {
            try {
                // 同时清理本地已结束上传记录
                for (let i = uploadJobs.length - 1; i >= 0; i--) {
                    if (uploadJobs[i].status === 'completed' || uploadJobs[i].status === 'failed') {
                        uploadJobs.splice(i, 1);
                    }
                }
                const hasSrvFinished = (latestServerTaskCounts.completed || 0) + (latestServerTaskCounts.failed || 0) > 0;
                if (hasSrvFinished) {
                    const res = await apiJson('/api/maps/tasks/clear', {
                        method: 'POST',
                        body: { scope: 'finished' }
                    });
                    showToast(res.message || t('maps.queue.cleared_toast'));
                } else {
                    showToast(t('maps.queue.cleared_toast'));
                }
                renderUploadJobs();
                await loadDownloadTasks(false);
            } catch (err) {
                showToast(err.message, true);
            }
        });

        // 抽屉内点击委托（空状态快捷按钮 / 本地上传控制 / 后台下载控制）
        document.getElementById('downloadTasksContainer').addEventListener('click', async (e) => {
            if (e.target.closest('[data-queue-go-add]')) {
                closeQueueDrawer();
                openAddMapModal('upload');
                return;
            }
            if (e.target.closest('[data-upload-act]')) {
                handleUploadActionClick(e);
                return;
            }
            const btn = e.target.closest('[data-task-act]');
            if (!btn) return;
            const taskId = btn.dataset.taskId;
            const act = btn.dataset.taskAct;
            if (!taskId) return;

            try {
                if (act === 'cancel') {
                    await apiJson(`/api/maps/tasks/${encodeURIComponent(taskId)}/cancel`, { method: 'POST' });
                    showToast(t('maps.queue.cancelled_toast'));
                } else if (act === 'retry') {
                    await apiJson(`/api/maps/tasks/${encodeURIComponent(taskId)}/retry`, { method: 'POST' });
                    showToast(t('maps.queue.retried_toast'));
                } else if (act === 'delete') {
                    await apiJson(`/api/maps/tasks/${encodeURIComponent(taskId)}`, { method: 'DELETE' });
                }
                await loadDownloadTasks(false);
            } catch (err) {
                showToast(err.message, true);
            }
        });

        // 右下角迷你悬浮窗交互
        document.getElementById('btnFloatOpenDrawer').addEventListener('click', () => openQueueDrawer());
        document.getElementById('btnFloatFooterOpen').addEventListener('click', () => openQueueDrawer());
        document.getElementById('btnFloatToggleCollapse').addEventListener('click', () => {
            isFloatingCollapsed = !isFloatingCollapsed;
            const widget = document.getElementById('floatingTaskWidget');
            if (widget) widget.classList.toggle('is-collapsed', isFloatingCollapsed);
            updateFloatingCollapseBtnMeta();
        });
    }

    function updateFloatingCollapseBtnMeta() {
        const btn = document.getElementById('btnFloatToggleCollapse');
        if (!btn) return;
        const label = isFloatingCollapsed ? t('maps.queue.float_expand') : t('maps.queue.float_collapse');
        btn.setAttribute('aria-expanded', isFloatingCollapsed ? 'false' : 'true');
        btn.setAttribute('aria-label', label);
        btn.setAttribute('title', label);
    }

    async function handleDirectEnqueue() {
        const inputEl = document.getElementById('mapDownloadInput');
        const raw = inputEl.value.trim();
        if (!raw) {
            showToast(t('maps.dl.err_empty'), true);
            inputEl.focus();
            return;
        }
        const btn = document.getElementById('btnEnqueueSources');
        const overwrite = isOverwriteChecked();
        btn.disabled = true;
        try {
            const res = await apiJson('/api/maps/tasks', {
                method: 'POST',
                body: { input: raw, overwrite }
            });
            inputEl.value = '';
            document.getElementById('addMapModal').hidden = true;
            showToast(res.message || t('maps.dl.enqueued_toast'));
            if (Array.isArray(res.errors) && res.errors.length) {
                showToast(`${res.errors[0].input}: ${res.errors[0].error}`, true);
            }
            await loadDownloadTasks(false);
        } catch (err) {
            showToast(err.message, true);
        } finally {
            btn.disabled = false;
        }
    }

    async function handleParsePreview() {
        const inputEl = document.getElementById('mapDownloadInput');
        const raw = inputEl.value.trim();
        if (!raw) {
            showToast(t('maps.dl.err_empty'), true);
            inputEl.focus();
            return;
        }
        const btn = document.getElementById('btnParseSources');
        btn.disabled = true;
        try {
            const res = await apiJson('/api/maps/parse', {
                method: 'POST',
                body: { input: raw }
            });
            latestParsedEntries = res.entries || [];
            openParsePreviewModal(latestParsedEntries, res.errors || []);
        } catch (err) {
            showToast(err.message, true);
        } finally {
            btn.disabled = false;
        }
    }

    function openParsePreviewModal(entries, parseErrors) {
        const body = document.getElementById('parsePreviewModalBody');
        const groupsHtml = [];

        if (parseErrors.length) {
            groupsHtml.push(`
                <div class="maps-task-error">
                    ${parseErrors.map(e => `<div>${escapeHtml(e.input)}: ${escapeHtml(e.error)}</div>`).join('')}
                </div>
            `);
        }

        entries.forEach((entry, gIdx) => {
            if (entry.kind === 'collection') {
                const items = entry.items || [];
                const itemsHtml = items.map((it, iIdx) => `
                    <div class="maps-parse-item-row">
                        <label class="maps-parse-check-label">
                            <input
                                type="checkbox"
                                class="parsed-item-checkbox"
                                data-group-idx="${gIdx}"
                                data-item-idx="${iIdx}"
                                ${it.valid ? 'checked' : 'disabled'}
                            >
                            <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
                                <strong>${escapeHtml(it.title)}</strong>
                                <span style="color:#64748B;font-size:12px;"> (#${escapeHtml(it.workshop_id)})</span>
                            </span>
                        </label>
                        <span class="maps-mono-num">${it.valid ? escapeHtml(normalizeSizeUnits(it.size_human)) : `<span style="color:#DC2626;">${escapeHtml(it.error)}</span>`}</span>
                    </div>
                `).join('');

                groupsHtml.push(`
                    <div class="maps-parse-group">
                        <div class="maps-parse-group-head">
                            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                                <span class="maps-pill maps-pill--purple">${escapeHtml(t('maps.dl.tag_collection'))}</span>
                                <strong style="font-size:13.5px;color:#0F172A;">${escapeHtml(entry.title)}</strong>
                                <span style="font-size:12px;color:#64748B;">(${items.length} · ${escapeHtml(normalizeSizeUnits(entry.total_size_human || ''))})</span>
                            </div>
                        </div>
                        ${entry.error && !items.length ? `<div class="maps-task-error" style="margin:10px;">${escapeHtml(entry.error)}</div>` : `<div class="maps-parse-item-list">${itemsHtml}</div>`}
                    </div>
                `);
            } else if (entry.kind === 'workshop_item') {
                const it = (entry.items && entry.items[0]) || entry;
                groupsHtml.push(`
                    <div class="maps-parse-group">
                        <div class="maps-parse-item-row">
                            <label class="maps-parse-check-label">
                                <input
                                    type="checkbox"
                                    class="parsed-item-checkbox"
                                    data-group-idx="${gIdx}"
                                    data-item-idx="0"
                                    ${it.valid ? 'checked' : 'disabled'}
                                >
                                <span class="maps-pill maps-pill--blue">${escapeHtml(t('maps.dl.tag_workshop'))}</span>
                                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">
                                    <strong>${escapeHtml(it.title)}</strong>
                                    <span style="color:#64748B;font-size:12px;"> (#${escapeHtml(it.workshop_id)})</span>
                                </span>
                            </label>
                            <span class="maps-mono-num">${it.valid ? escapeHtml(normalizeSizeUnits(it.size_human)) : `<span style="color:#DC2626;">${escapeHtml(it.error)}</span>`}</span>
                        </div>
                    </div>
                `);
            } else {
                groupsHtml.push(`
                    <div class="maps-parse-group">
                        <div class="maps-parse-item-row">
                            <label class="maps-parse-check-label">
                                <input
                                    type="checkbox"
                                    class="parsed-item-checkbox"
                                    data-group-idx="${gIdx}"
                                    data-item-idx="-1"
                                    ${entry.valid ? 'checked' : 'disabled'}
                                >
                                <span class="maps-pill maps-pill--gray">${escapeHtml(t('maps.dl.tag_direct'))}</span>
                                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;" title="${escapeHtml(entry.url)}">
                                    <strong>${escapeHtml(entry.title)}</strong>
                                </span>
                            </label>
                            <span class="maps-mono-num">${escapeHtml(normalizeSizeUnits(entry.size_human || ''))}</span>
                        </div>
                    </div>
                `);
            }
        });

        body.innerHTML = groupsHtml.join('') || `<div class="maps-empty-compact">${escapeHtml(t('maps.parse_modal.empty'))}</div>`;
        updateParsedModalSummary();
        body.onchange = updateParsedModalSummary;
        document.getElementById('parsePreviewModal').hidden = false;
    }

    function collectCheckedParsedItems() {
        const picked = [];
        document.querySelectorAll('#parsePreviewModalBody .parsed-item-checkbox:checked').forEach(cb => {
            const gIdx = Number(cb.dataset.groupIdx);
            const iIdx = Number(cb.dataset.itemIdx);
            const entry = latestParsedEntries[gIdx];
            if (!entry) return;
            if (iIdx === -1) {
                picked.push({
                    url: entry.url,
                    title: entry.title,
                    filename: entry.filename,
                    file_size: entry.file_size || 0
                });
            } else if (entry.items && entry.items[iIdx]) {
                const sub = entry.items[iIdx];
                picked.push({
                    workshop_id: sub.workshop_id,
                    file_url: sub.file_url,
                    title: sub.title,
                    filename: sub.filename,
                    file_size: sub.file_size || 0
                });
            }
        });
        return picked;
    }

    function updateParsedModalSummary() {
        const picked = collectCheckedParsedItems();
        const sumBytes = picked.reduce((acc, x) => acc + (Number(x.file_size) || 0), 0);
        document.getElementById('parsePreviewSummaryText').textContent = t('maps.parse_modal.selected', {
            count: picked.length,
            size: sumBytes > 0 ? formatBytes(sumBytes) : '-'
        });
        document.getElementById('btnConfirmParsedDownload').disabled = picked.length === 0;
    }

    async function handleConfirmParsedEnqueue() {
        const picked = collectCheckedParsedItems();
        if (!picked.length) return;
        const overwrite = isOverwriteChecked();
        const btn = document.getElementById('btnConfirmParsedDownload');
        btn.disabled = true;
        try {
            const res = await apiJson('/api/maps/tasks', {
                method: 'POST',
                body: { items: picked, overwrite }
            });
            document.getElementById('parsePreviewModal').hidden = true;
            document.getElementById('addMapModal').hidden = true;
            document.getElementById('mapDownloadInput').value = '';
            showToast(res.message || t('maps.dl.enqueued_toast'));
            await loadDownloadTasks(false);
        } catch (err) {
            showToast(err.message, true);
        } finally {
            btn.disabled = false;
        }
    }

    async function loadDownloadTasks(isInitial = false, withSpinner = false) {
        const refreshBtn = document.getElementById('btnRefreshTasks');
        if (withSpinner && refreshBtn) {
            refreshBtn.classList.add('is-spinning');
        }
        try {
            const data = await apiJson('/api/maps/tasks');
            downloadTasks = Array.isArray(data.tasks) ? data.tasks : [];
            latestServerTaskCounts = data.counts || { active: 0, queued: 0, completed: 0, failed: 0 };

            const curTerminal = new Map();
            downloadTasks.forEach(x => {
                if (x.status === 'completed' || x.status === 'failed') {
                    curTerminal.set(x.id, x.status);
                }
            });
            if (!isInitial && prevTerminalTaskStates) {
                let hasNewlyTerminal = false;
                curTerminal.forEach((st, id) => {
                    if (prevTerminalTaskStates.get(id) !== st) hasNewlyTerminal = true;
                });
                if (hasNewlyTerminal) {
                    loadLocalMaps(false);
                }
            }
            prevTerminalTaskStates = curTerminal;

            updateKpiAndTaskIndicators();
            renderTaskQueueDrawer();
            renderFloatingTaskWidget();

            const hasActive = (latestServerTaskCounts.active || 0) + (latestServerTaskCounts.queued || 0) > 0;
            if (hasActive && !taskPollTimer) {
                taskPollTimer = setInterval(() => loadDownloadTasks(false), 1400);
            } else if (!hasActive && taskPollTimer) {
                clearInterval(taskPollTimer);
                taskPollTimer = null;
            }
        } catch (_) {
            // 静默忽略后台轮询偶发失败
        } finally {
            if (refreshBtn) {
                refreshBtn.classList.remove('is-spinning');
            }
        }
    }

    function renderTaskQueueDrawer() {
        const pillsEl = document.getElementById('queueCountPills');
        const clearBtn = document.getElementById('btnClearFinishedTasks');
        const listEl = document.getElementById('downloadTasksContainer');
        if (!pillsEl || !clearBtn || !listEl) return;

        const upStats = getUploadTaskStats();
        const activeCnt = (latestServerTaskCounts.active || 0) + upStats.active;
        const queuedCnt = latestServerTaskCounts.queued || 0;
        const doneCnt = (latestServerTaskCounts.completed || 0) + upStats.completed;
        const failCnt = (latestServerTaskCounts.failed || 0) + upStats.failed;

        const pills = [];
        if (activeCnt > 0) pills.push(`<span class="maps-pill maps-pill--blue">${escapeHtml(t('maps.queue.pill_active', { count: activeCnt }))}</span>`);
        if (queuedCnt > 0) pills.push(`<span class="maps-pill maps-pill--amber">${escapeHtml(t('maps.queue.pill_queued', { count: queuedCnt }))}</span>`);
        if (doneCnt > 0) pills.push(`<span class="maps-pill maps-pill--green">${escapeHtml(t('maps.queue.pill_done', { count: doneCnt }))}</span>`);
        if (failCnt > 0) pills.push(`<span class="maps-pill maps-pill--red">${escapeHtml(t('maps.queue.pill_failed', { count: failCnt }))}</span>`);
        pillsEl.innerHTML = pills.join('');

        clearBtn.hidden = (doneCnt + failCnt) === 0;

        if (!uploadJobs.length && !downloadTasks.length) {
            listEl.innerHTML = `
                <div class="maps-drawer-empty">
                    ${QUEUE_EMPTY_ILLUSTRATION}
                    <div class="maps-drawer-empty-title">${escapeHtml(t('maps.queue.empty_title'))}</div>
                    <div class="maps-drawer-empty-desc">${escapeHtml(t('maps.queue.empty_desc'))}</div>
                    <button type="button" class="maps-btn maps-btn--primary maps-btn--sm" data-queue-go-add>
                        ${ICONS.plus}
                        <span>${escapeHtml(t('maps.queue.go_add'))}</span>
                    </button>
                </div>
            `;
            return;
        }

        const uploadCardsHtml = uploadJobs.map(job => buildUploadCardHtml(job, true)).join('');

        const downloadCardsHtml = downloadTasks.map(task => {
            const st = task.status;
            const isActive = st === 'parsing' || st === 'downloading' || st === 'extracting';
            const isQueued = st === 'queued';

            let srcPill = '';
            if (task.source_kind === 'collection') {
                srcPill = `<span class="maps-pill maps-pill--purple">${escapeHtml(t('maps.dl.tag_collection'))}</span>`;
            } else if (task.source_type === 'workshop_id') {
                srcPill = `<span class="maps-pill maps-pill--purple">${escapeHtml(t('maps.dl.tag_id'))}</span>`;
            } else if (task.source_type === 'workshop_url') {
                srcPill = `<span class="maps-pill maps-pill--blue">${escapeHtml(t('maps.dl.tag_workshop'))}</span>`;
            } else {
                srcPill = `<span class="maps-pill maps-pill--gray">${escapeHtml(t('maps.dl.tag_direct'))}</span>`;
            }

            const statusMap = {
                queued: ['maps-pill--amber', t('maps.queue.st_queued')],
                parsing: ['maps-pill--purple', t('maps.queue.st_parsing')],
                downloading: ['maps-pill--blue', t('maps.queue.st_downloading')],
                extracting: ['maps-pill--purple', t('maps.queue.st_extracting')],
                completed: ['maps-pill--green', t('maps.queue.st_completed')],
                failed: ['maps-pill--red', t('maps.queue.st_failed')],
                cancelled: ['maps-pill--gray', t('maps.queue.st_cancelled')]
            };
            const [stCls, stLabel] = statusMap[st] || ['maps-pill--gray', st];
            const stPill = `<span class="maps-pill ${stCls}">${escapeHtml(stLabel)}</span>`;

            let actionBtns = '';
            if (isActive || isQueued) {
                actionBtns = `<button type="button" class="maps-btn maps-btn--danger-ghost maps-btn--xs" data-task-act="cancel" data-task-id="${escapeHtml(task.id)}">${ICONS.close}<span>${escapeHtml(t('con.common.cancel'))}</span></button>`;
            } else if (st === 'failed' || st === 'cancelled') {
                actionBtns = `
                    <button type="button" class="maps-btn maps-btn--outline maps-btn--xs" data-task-act="retry" data-task-id="${escapeHtml(task.id)}">${ICONS.retry}<span>${escapeHtml(t('maps.queue.btn_retry'))}</span></button>
                    <button type="button" class="maps-btn maps-btn--ghost maps-btn--xs" data-task-act="delete" data-task-id="${escapeHtml(task.id)}" aria-label="移除">${ICONS.close}</button>
                `;
            } else {
                actionBtns = `<button type="button" class="maps-btn maps-btn--ghost maps-btn--xs" data-task-act="delete" data-task-id="${escapeHtml(task.id)}" aria-label="移除">${ICONS.close}</button>`;
            }

            const pct = Math.min(100, Math.max(0, Number(task.progress) || 0));
            const barCls = st === 'completed' ? 'is-done' : (st === 'failed' ? 'is-error' : (st === 'cancelled' ? 'is-paused' : ''));

            const installedHtml = (task.installed_files && task.installed_files.length)
                ? `<div class="maps-task-installed">
                    ${task.installed_files.map(f => `<span class="maps-vpk-chip">${escapeHtml(f.filename)} (${escapeHtml(normalizeSizeUnits(f.size_human || ''))})</span>`).join('')}
                   </div>`
                : '';

            const subItems = Array.isArray(task.items) && task.items.length > 1 ? task.items : [];
            const subItemsHtml = subItems.length
                ? `<div class="maps-task-subitems">
                    ${subItems.map(sub => {
                        const subIcon = sub.status === 'completed' ? '✓' : (sub.status === 'failed' ? '✗' : (sub.status === 'downloading' ? '↓' : '•'));
                        return `
                            <div class="maps-task-subrow">
                                <span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${subIcon} ${escapeHtml(sub.title)}</span>
                                <span style="color:#64748B;flex-shrink:0;">#${escapeHtml(sub.workshop_id || '-')}</span>
                            </div>
                        `;
                    }).join('')}
                   </div>`
                : '';

            const speedPart = task.speed_human ? ` · ${normalizeSizeUnits(task.speed_human)}` : '';
            const bytesPart = (task.downloaded_bytes > 0 || task.total_bytes > 0)
                ? `${normalizeSizeUnits(task.downloaded_human)} / ${normalizeSizeUnits(task.total_human)}${speedPart}`
                : (task.current_item || task.created_at || '');

            return `
                <div class="maps-task-card ${isActive ? 'is-active' : ''}">
                    <div class="maps-task-head">
                        <div class="maps-task-title-group">
                            <div class="maps-task-title-row">
                                ${srcPill}
                                <span class="maps-task-title">${escapeHtml(task.title)}</span>
                                ${stPill}
                            </div>
                            <div class="maps-task-source" title="${escapeHtml(task.raw_input || task.url)}">${escapeHtml(task.raw_input || task.url)}</div>
                        </div>
                        <div class="maps-task-actions">${actionBtns}</div>
                    </div>

                    <div class="maps-progress-track">
                        <div class="maps-progress-bar ${barCls}" style="width:${pct.toFixed(1)}%;"></div>
                    </div>

                    <div class="maps-task-stats">
                        <span>${escapeHtml(bytesPart)}</span>
                        <span>${task.total_items > 1 ? `${task.completed_items}/${task.total_items} · ` : ''}${pct.toFixed(1)}%</span>
                    </div>

                    ${installedHtml}
                    ${task.error && st !== 'completed' ? `<div class="maps-task-error">${escapeHtml(task.error)}</div>` : ''}
                    ${subItemsHtml}
                </div>
            `;
        }).join('');

        listEl.innerHTML = uploadCardsHtml + downloadCardsHtml;
    }

    function renderFloatingTaskWidget() {
        const widget = document.getElementById('floatingTaskWidget');
        if (!widget) return;

        // 聚合所有正在运行或排队中的本地上传 + 后台下载任务
        const runningItems = [];
        uploadJobs.forEach(job => {
            if (job.status === 'initializing' || job.status === 'uploading' || job.status === 'merging') {
                const uploadedBytes = calcUploadedBytes(job);
                const pct = job.fileSize > 0 ? Math.min(100, (uploadedBytes / job.fileSize) * 100) : 0;
                const speed = job.speedBps > 0 ? `${formatBytes(job.speedBps)}/s` : '';
                runningItems.push({
                    title: job.filename,
                    pct,
                    meta: speed ? `${speed} · ${pct.toFixed(0)}%` : `${pct.toFixed(0)}%`
                });
            }
        });
        downloadTasks.forEach(task => {
            if (task.status === 'queued' || task.status === 'parsing' || task.status === 'downloading' || task.status === 'extracting') {
                const pct = Math.min(100, Math.max(0, Number(task.progress) || 0));
                const meta = task.speed_human ? `${normalizeSizeUnits(task.speed_human)} · ${pct.toFixed(0)}%` : `${pct.toFixed(0)}%`;
                runningItems.push({
                    title: task.title || task.raw_input || 'Download',
                    pct,
                    meta
                });
            }
        });

        if (isQueueDrawerOpen || runningItems.length === 0) {
            widget.hidden = true;
            return;
        }

        widget.hidden = false;
        widget.classList.toggle('is-collapsed', isFloatingCollapsed);

        const avgPct = runningItems.reduce((acc, x) => acc + x.pct, 0) / runningItems.length;
        document.getElementById('floatingTaskSummary').textContent = t('maps.queue.float_running', {
            count: runningItems.length
        });
        document.getElementById('floatingTaskPct').textContent = `${avgPct.toFixed(0)}%`;

        const listEl = document.getElementById('floatingTaskList');
        const preview = runningItems.slice(0, 3);
        const moreCount = runningItems.length - preview.length;

        listEl.innerHTML = preview.map(item => `
            <div class="maps-float-item">
                <div class="maps-float-item-top">
                    <span class="maps-float-item-name" title="${escapeHtml(item.title)}">${escapeHtml(item.title)}</span>
                    <span class="maps-float-item-meta">${escapeHtml(item.meta)}</span>
                </div>
                <div class="maps-progress-track maps-progress-track--thin">
                    <div class="maps-progress-bar" style="width:${item.pct.toFixed(1)}%;"></div>
                </div>
            </div>
        `).join('') + (moreCount > 0 ? `<div class="maps-float-more">${escapeHtml(t('maps.queue.float_more', { count: moreCount }))}</div>` : '');
    }

    // ==================== 10. 弹窗与右侧抽屉开关控制 ====================

    function openQueueDrawer() {
        closeRowActionMenu();
        isQueueDrawerOpen = true;
        const backdrop = document.getElementById('taskQueueDrawerBackdrop');
        if (backdrop) backdrop.hidden = false;
        renderTaskQueueDrawer();
        renderFloatingTaskWidget();
        loadDownloadTasks(false);
    }

    function closeQueueDrawer() {
        isQueueDrawerOpen = false;
        const backdrop = document.getElementById('taskQueueDrawerBackdrop');
        if (backdrop) backdrop.hidden = true;
        renderFloatingTaskWidget();
    }

    function bindModalAndDrawerEvents() {
        document.querySelectorAll('[data-close-modal]').forEach(btn => {
            btn.addEventListener('click', () => {
                const target = document.getElementById(btn.dataset.closeModal);
                if (target) target.hidden = true;
            });
        });

        document.querySelectorAll('.maps-modal-backdrop').forEach(backdrop => {
            backdrop.addEventListener('click', (e) => {
                if (e.target === backdrop) backdrop.hidden = true;
            });
        });

        const drawerBackdrop = document.getElementById('taskQueueDrawerBackdrop');
        if (drawerBackdrop) {
            drawerBackdrop.addEventListener('click', (e) => {
                if (e.target === drawerBackdrop) closeQueueDrawer();
            });
        }

        const closeDrawerBtn = document.getElementById('btnCloseQueueDrawer');
        if (closeDrawerBtn) {
            closeDrawerBtn.addEventListener('click', closeQueueDrawer);
        }

        document.addEventListener('keydown', (e) => {
            if (e.key !== 'Escape') return;
            hideChapterPopoverImmediate();

            if (activeRowMenuRel) {
                const triggerToFocus = activeRowMenuTrigger;
                closeRowActionMenu();
                if (triggerToFocus && triggerToFocus.isConnected && isActionsCompact) {
                    triggerToFocus.focus();
                }
                return;
            }

            if (isFilterSortOpen) {
                closeFilterSortPopover();
                return;
            }

            // 优先关闭最顶层的解析预览弹窗，其次其他 Modal，最后抽屉
            const topModal = document.getElementById('parsePreviewModal');
            if (topModal && !topModal.hidden) {
                topModal.hidden = true;
                return;
            }
            const openModals = document.querySelectorAll('.maps-modal-backdrop:not([hidden])');
            if (openModals.length) {
                openModals.forEach(el => { el.hidden = true; });
                return;
            }
            if (isQueueDrawerOpen) {
                closeQueueDrawer();
                return;
            }
            if (isDetailOpen && window.innerWidth < 1024) {
                setDetailOpen(false);
                return;
            }
            if (selectedIds.length > 0) {
                clearTableSelection();
                return;
            }
            if (isDetailOpen) {
                setDetailOpen(false);
            }
        });
    }
})();
