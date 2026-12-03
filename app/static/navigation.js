(() => {
    const STORAGE_KEY = 'l4d2_nav_mode';
    const MODE_LABELS = {
        dashboard: 'Dashboard 卡片模式',
        navbar: '顶部全局导航栏模式'
    };

    function normalizeMode(raw) {
        return raw === 'navbar' ? 'navbar' : 'dashboard';
    }

    function getMode() {
        try {
            return normalizeMode(localStorage.getItem(STORAGE_KEY));
        } catch (_) {
            return 'dashboard';
        }
    }

    function setMode(rawMode, persist = true) {
        const mode = normalizeMode(rawMode);
        document.documentElement.setAttribute('data-nav-mode', mode);
        if (persist) {
            try {
                localStorage.setItem(STORAGE_KEY, mode);
            } catch (_) {
                // 忽略无痕/受限环境写入异常
            }
        }
        window.dispatchEvent(new CustomEvent('l4d2:navmodechange', {
            detail: {
                mode,
                label: MODE_LABELS[mode]
            }
        }));
        return mode;
    }

    // 暴露全局导航模式状态 Store，供设置页与仪表盘复用
    window.L4D2NavMode = {
        STORAGE_KEY,
        MODE_LABELS,
        normalizeMode,
        getMode,
        setMode
    };

    function initNavModeStore() {
        setMode(getMode(), false);

        window.addEventListener('storage', (e) => {
            if (e.key === STORAGE_KEY) {
                setMode(e.newValue, false);
            }
        });
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initNavModeStore);
    } else {
        initNavModeStore();
    }
})();
