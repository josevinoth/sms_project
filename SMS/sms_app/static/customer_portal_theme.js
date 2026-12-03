(function () {
    var STORAGE_KEY = 'bvm_portal_theme';

    function getTheme() {
        try {
            return localStorage.getItem(STORAGE_KEY) || 'light';
        } catch (e) {
            return 'light';
        }
    }

    function applyTheme(theme) {
        var link = document.getElementById('portalLightTheme');
        if (link) {
            link.disabled = (theme === 'dark');
        }
        var btn = document.getElementById('portalThemeToggle');
        if (btn) {
            if (theme === 'dark') {
                btn.innerHTML = '<i class="fas fa-sun"></i>';
                btn.title = 'Switch to Light Theme';
                btn.style.color = '#fbbf24';
                btn.style.borderColor = 'rgba(251, 191, 36, 0.35)';
                btn.style.background = 'rgba(251, 191, 36, 0.12)';
            } else {
                btn.innerHTML = '<i class="fas fa-moon"></i>';
                btn.title = 'Switch to Dark Theme';
                btn.style.color = '#334155';
                btn.style.borderColor = '#cbd5e1';
                btn.style.background = '#f8fafc';
            }
        }
    }

    // Apply immediately in <head> before first paint to avoid flicker
    applyTheme(getTheme());

    document.addEventListener('DOMContentLoaded', function () {
        var nav = document.querySelector('nav');
        if (!nav || document.getElementById('portalThemeToggle')) return;

        var btn = document.createElement('button');
        btn.type = 'button';
        btn.id = 'portalThemeToggle';
        btn.style.cssText = 'display:inline-flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:10px;border:1px solid #cbd5e1;cursor:pointer;font-size:0.95rem;transition:all 0.2s ease;';
        btn.addEventListener('click', function () {
            var next = getTheme() === 'dark' ? 'light' : 'dark';
            try { localStorage.setItem(STORAGE_KEY, next); } catch (e) {}
            applyTheme(next);
        });

        var profile = nav.querySelector('.user-profile');
        if (profile) {
            profile.insertBefore(btn, profile.firstChild);
        } else {
            var lastEl = nav.lastElementChild;
            if (lastEl && lastEl.tagName === 'DIV') {
                lastEl.insertBefore(btn, lastEl.firstChild);
            } else {
                var wrap = document.createElement('div');
                wrap.style.cssText = 'display:flex;align-items:center;gap:0.75rem;';
                if (lastEl) {
                    nav.replaceChild(wrap, lastEl);
                    wrap.appendChild(btn);
                    wrap.appendChild(lastEl);
                } else {
                    wrap.appendChild(btn);
                    nav.appendChild(wrap);
                }
            }
        }

        applyTheme(getTheme());

        function syncClock() {
            var el = document.getElementById('currentTime');
            if (!el) return;
            var now = new Date();
            el.textContent = now.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
        }
        syncClock();
        setInterval(syncClock, 30000);
    });
})();
