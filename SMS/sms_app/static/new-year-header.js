/**
 * BVM Management System - New Year 2027 Header Celebration (Option 1)
 * Warm glowing string lights along the top of the header, animated clinking
 * champagne flutes in the left corner, and luminous header fireworks.
 * Auto-expires after Jan 5, 2027.
 */
(function () {
    'use strict';

    if (window.__bvmNewYearInitialized) return;
    window.__bvmNewYearInitialized = true;

    // Auto-expire after January 5, 2027 (local time)
    const EXPIRY_DATE = new Date(2027, 0, 6, 0, 0, 0);
    if (new Date() >= EXPIRY_DATE) return;

    const STORAGE_KEY = 'bvm_newyear_2027_enabled';
    const REDUCED_MOTION = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    function isEffectEnabled() {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved === null) return !REDUCED_MOTION;
        return saved === 'true';
    }

    function createHappyNewYearSvg() {
        return `
        <svg viewBox="0 0 185 44" width="168" height="40" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
            <defs>
                <linearGradient id="bvmHnyGold" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stop-color="#fef9c3"/>
                    <stop offset="45%" stop-color="#fde047"/>
                    <stop offset="100%" stop-color="#f59e0b"/>
                </linearGradient>
                <linearGradient id="bvmHnyYear" x1="0" y1="0" x2="1" y2="0">
                    <stop offset="0%" stop-color="#bae6fd"/>
                    <stop offset="50%" stop-color="#fef08a"/>
                    <stop offset="100%" stop-color="#f9a8d4"/>
                </linearGradient>
            </defs>

            <!-- Twinkling Festive Stars -->
            <g class="bvm-hny-stars">
                <path class="bvm-hny-star-1" d="M14 9 L16.2 15.2 L22.5 17.4 L16.2 19.6 L14 25.8 L11.8 19.6 L5.5 17.4 L11.8 15.2 Z" fill="url(#bvmHnyGold)"/>
                <path class="bvm-hny-star-2" d="M26 5 L27 7.8 L29.8 8.8 L27 9.8 L26 12.6 L25 9.8 L22.2 8.8 L25 7.8 Z" fill="#38bdf8"/>
                <circle cx="8" cy="30" r="1.4" fill="#f472b6"/>
                <path class="bvm-hny-star-2" d="M174 8 L175.2 11.2 L178.4 12.4 L175.2 13.6 L174 16.8 L172.8 13.6 L169.6 12.4 L172.8 11.2 Z" fill="#fef08a"/>
            </g>

            <!-- Elegant Script "Happy New Year" -->
            <text class="bvm-hny-script" x="34" y="23" font-size="16" font-weight="700" fill="url(#bvmHnyGold)" letter-spacing="0.3">Happy New Year</text>

            <!-- Subtle Golden Swash + 2027 -->
            <path d="M36 28 Q82 32 130 27" stroke="url(#bvmHnyGold)" stroke-width="1.2" stroke-linecap="round" fill="none" opacity="0.75"/>
            <text x="148" y="37" text-anchor="middle" font-family="system-ui, -apple-system, sans-serif" font-size="11.5" font-weight="800" fill="url(#bvmHnyYear)" letter-spacing="1.4">2027</text>
        </svg>`;
    }

    function initNewYearHeader() {
        const header = document.querySelector('.header_style_modern, .header_style');
        if (!header) return;

        const computedPos = window.getComputedStyle(header).position;
        if (computedPos === 'static') {
            header.style.position = 'relative';
        }
        header.style.overflow = 'hidden';

        const innerContainer = header.querySelector('.container-fluid');
        if (innerContainer) {
            innerContainer.style.position = 'relative';
            innerContainer.style.zIndex = '2';
        }

        const style = document.createElement('style');
        style.id = 'bvm-newyear-styles';
        style.textContent = `
            #bvm-header-ny-canvas {
                position: absolute;
                top: 0;
                left: 0;
                width: 100%;
                height: 100%;
                pointer-events: none;
                z-index: 1;
            }
            #bvm-header-ny-toast {
                position: absolute;
                left: 58px;
                bottom: 2px;
                z-index: 3;
                cursor: pointer;
                line-height: 0;
                filter: drop-shadow(0 2px 6px rgba(0, 0, 0, 0.5));
                transition: transform 0.2s ease, opacity 0.2s ease;
                user-select: none;
            }
            #bvm-header-ny-toast:hover {
                transform: scale(1.05);
            }
            #bvm-header-ny-toast.is-paused {
                opacity: 0.6;
            }
            html body #bvm-header-ny-toast svg text.bvm-hny-script {
                font-family: 'Segoe Script', 'Brush Script MT', 'Lucida Handwriting', cursive !important;
            }
            #bvm-header-ny-toast .bvm-hny-star-1 {
                transform-origin: 14px 17.4px;
                animation: bvmHnyTwinkle 2.4s ease-in-out infinite;
            }
            #bvm-header-ny-toast .bvm-hny-star-2 {
                transform-origin: center;
                animation: bvmHnyTwinkle 2.4s ease-in-out 0.9s infinite;
            }
            @keyframes bvmHnyTwinkle {
                0%, 100% { transform: scale(0.92) rotate(0deg); opacity: 0.8; }
                50% { transform: scale(1.18) rotate(14deg); opacity: 1; }
            }
            @media (max-width: 768px) {
                #bvm-header-ny-toast {
                    left: 50px;
                    transform: scale(0.82);
                    transform-origin: bottom left;
                }
            }
            @media print {
                #bvm-header-ny-canvas,
                #bvm-header-ny-toast {
                    display: none !important;
                }
            }
        `;
        document.head.appendChild(style);

        const isModernHeader = header.classList.contains('header_style_modern');

        const canvas = document.createElement('canvas');
        canvas.id = 'bvm-header-ny-canvas';
        canvas.setAttribute('aria-hidden', 'true');
        header.appendChild(canvas);

        const toast = document.createElement('div');
        toast.id = 'bvm-header-ny-toast';
        if (!isModernHeader) {
            toast.style.left = '14px';
        }
        toast.title = 'Happy New Year 2027! Click to toggle header lights & fireworks';
        toast.innerHTML = createHappyNewYearSvg();
        header.appendChild(toast);

        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        let enabled = isEffectEnabled();
        let width = 0;
        let height = 0;
        let dpr = 1;
        let bulbs = [];
        let sparkles = [];
        let bursts = [];
        let nextBurstTimer = 0.25;
        let rafId = null;
        let lastTime = 0;

        const LIGHT_COLORS = [
            { core: '254, 240, 138', glow: '251, 191, 36' },  // Warm Gold
            { core: '253, 224, 71',  glow: '245, 158, 11' },  // Amber
            { core: '251, 182, 206', glow: '244, 114, 182' }, // Rose
            { core: '186, 230, 253', glow: '56, 189, 248' },  // Ice Cyan
            { core: '167, 243, 208', glow: '52, 211, 153' }   // Emerald
        ];

        const FIREWORK_COLORS = [
            '253, 224, 71',  // Gold
            '251, 191, 36',  // Amber
            '244, 114, 182', // Rose
            '56, 189, 248',  // Cyan
            '52, 211, 153',  // Emerald
            '255, 255, 255'  // White
        ];

        function updateStateUI() {
            if (enabled) {
                canvas.style.display = 'block';
                toast.classList.remove('is-paused');
            } else {
                canvas.style.display = 'none';
                toast.classList.add('is-paused');
            }
        }

        function buildStringLights() {
            bulbs = [];
            const spacing = 42;
            const count = Math.ceil(width / spacing) + 1;
            for (let i = 0; i < count; i++) {
                const x = i * spacing + 14;
                // Gentle scalloped drop along the wire
                const sag = Math.sin((i % 2) * Math.PI * 0.5) * 3.5;
                bulbs.push({
                    x: x,
                    y: 6 + sag,
                    palette: LIGHT_COLORS[i % LIGHT_COLORS.length],
                    phase: i * 0.75
                });
            }
        }

        function createSparkle(randomY) {
            return {
                x: Math.random() * width,
                y: randomY ? 12 + Math.random() * Math.max(10, height - 12) : height + 6,
                radius: 1.0 + Math.random() * 1.4,
                speedY: -(8 + Math.random() * 14),
                speedX: (Math.random() - 0.5) * 10,
                phase: Math.random() * Math.PI * 2,
                baseAlpha: 0.4 + Math.random() * 0.45,
                color: FIREWORK_COLORS[Math.floor(Math.random() * FIREWORK_COLORS.length)]
            };
        }

        function spawnFireworkBurst() {
            if (width < 140 || height < 24) return;
            const cx = 80 + Math.random() * Math.max(40, width - 160);
            const cy = 16 + Math.random() * Math.max(10, height - 26);
            const primary = FIREWORK_COLORS[Math.floor(Math.random() * FIREWORK_COLORS.length)];
            const secondary = FIREWORK_COLORS[Math.floor(Math.random() * FIREWORK_COLORS.length)];
            const count = 18 + Math.floor(Math.random() * 10);

            for (let i = 0; i < count; i++) {
                const angle = (Math.PI * 2 * i) / count + (Math.random() - 0.5) * 0.18;
                const isInner = i % 2 === 1;
                const speed = (isInner ? 16 : 28) + Math.random() * 22;
                bursts.push({
                    x: cx,
                    y: cy,
                    prevX: cx,
                    prevY: cy,
                    vx: Math.cos(angle) * speed,
                    vy: Math.sin(angle) * speed,
                    life: 0,
                    maxLife: 0.9 + Math.random() * 0.4,
                    radius: isInner ? 1.2 : 1.6,
                    color: isInner ? secondary : primary
                });
            }
        }

        function resize() {
            const rect = header.getBoundingClientRect();
            dpr = Math.min(window.devicePixelRatio || 1, 2);
            width = Math.max(1, Math.floor(rect.width));
            height = Math.max(1, Math.floor(rect.height));
            canvas.width = Math.floor(width * dpr);
            canvas.height = Math.floor(height * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

            buildStringLights();

            const targetSparkles = Math.min(45, Math.max(16, Math.floor(width / 32)));
            while (sparkles.length < targetSparkles) {
                sparkles.push(createSparkle(true));
            }
            if (sparkles.length > targetSparkles) {
                sparkles.length = targetSparkles;
            }
        }

        function drawStringLights(timeSec) {
            if (bulbs.length < 2) return;

            // Delicate festoon wire along top edge
            ctx.save();
            ctx.beginPath();
            ctx.moveTo(0, 3);
            for (let i = 0; i < bulbs.length; i++) {
                const b = bulbs[i];
                const prevX = i === 0 ? 0 : bulbs[i - 1].x;
                const prevY = i === 0 ? 3 : bulbs[i - 1].y;
                const midX = (prevX + b.x) / 2;
                const midY = Math.max(prevY, b.y) + 2.5;
                ctx.quadraticCurveTo(midX, midY, b.x, b.y);
            }
            ctx.strokeStyle = 'rgba(148, 163, 184, 0.32)';
            ctx.lineWidth = 1;
            ctx.stroke();

            // Glowing mini-bulbs
            for (let i = 0; i < bulbs.length; i++) {
                const b = bulbs[i];
                const pulse = 0.62 + 0.38 * Math.sin(timeSec * 2.4 + b.phase);

                // Soft outer halo
                const grad = ctx.createRadialGradient(b.x, b.y + 2, 0.5, b.x, b.y + 2, 10);
                grad.addColorStop(0, `rgba(${b.palette.glow}, ${0.55 * pulse})`);
                grad.addColorStop(1, `rgba(${b.palette.glow}, 0)`);
                ctx.fillStyle = grad;
                ctx.beginPath();
                ctx.arc(b.x, b.y + 2, 10, 0, Math.PI * 2);
                ctx.fill();

                // Bulb cap
                ctx.fillStyle = 'rgba(15, 23, 42, 0.85)';
                ctx.fillRect(b.x - 1.5, b.y - 1.5, 3, 2);

                // Bright bulb core
                ctx.beginPath();
                ctx.arc(b.x, b.y + 2, 2.3, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(${b.palette.core}, ${0.8 + 0.2 * pulse})`;
                ctx.fill();
            }
            ctx.restore();
        }

        function tick(timestamp) {
            if (!enabled || document.hidden) {
                rafId = null;
                return;
            }

            if (!lastTime) lastTime = timestamp;
            const dt = Math.min((timestamp - lastTime) / 1000, 0.05);
            lastTime = timestamp;

            ctx.clearRect(0, 0, width, height);
            const timeSec = timestamp / 1000;

            // Floating champagne sparkles
            for (let i = 0; i < sparkles.length; i++) {
                const s = sparkles[i];
                s.y += s.speedY * dt;
                s.x += s.speedX * dt;
                if (s.y < 10) {
                    sparkles[i] = createSparkle(false);
                    continue;
                }
                const twinkle = 0.55 + 0.45 * Math.sin(timeSec * 3.0 + s.phase);
                ctx.beginPath();
                ctx.arc(s.x, s.y, s.radius, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(${s.color}, ${s.baseAlpha * twinkle})`;
                ctx.fill();
            }

            // Firework bursts
            nextBurstTimer -= dt;
            if (nextBurstTimer <= 0) {
                spawnFireworkBurst();
                nextBurstTimer = 0.9 + Math.random() * 1.1;
            }

            for (let i = bursts.length - 1; i >= 0; i--) {
                const b = bursts[i];
                b.life += dt;
                if (b.life >= b.maxLife) {
                    bursts.splice(i, 1);
                    continue;
                }
                b.prevX = b.x;
                b.prevY = b.y;
                b.x += b.vx * dt;
                b.y += b.vy * dt + 10 * dt * b.life;
                b.vx *= 0.95;
                b.vy *= 0.95;
                const alpha = 1 - b.life / b.maxLife;

                ctx.beginPath();
                ctx.moveTo(b.prevX, b.prevY);
                ctx.lineTo(b.x, b.y);
                ctx.strokeStyle = `rgba(${b.color}, ${alpha * 0.85})`;
                ctx.lineWidth = b.radius;
                ctx.lineCap = 'round';
                ctx.stroke();

                ctx.beginPath();
                ctx.arc(b.x, b.y, b.radius, 0, Math.PI * 2);
                ctx.fillStyle = `rgba(${b.color}, ${alpha})`;
                ctx.fill();
            }

            // Top string lights drawn last so they frame the header cleanly
            drawStringLights(timeSec);

            rafId = window.requestAnimationFrame(tick);
        }

        function startLoop() {
            if (enabled && !document.hidden && !rafId) {
                lastTime = 0;
                rafId = window.requestAnimationFrame(tick);
            }
        }

        function stopLoop() {
            if (rafId) {
                window.cancelAnimationFrame(rafId);
                rafId = null;
            }
        }

        toast.addEventListener('click', function () {
            enabled = !enabled;
            localStorage.setItem(STORAGE_KEY, String(enabled));
            updateStateUI();
            if (enabled) {
                startLoop();
            } else {
                stopLoop();
            }
        });

        document.addEventListener('visibilitychange', function () {
            if (document.hidden) {
                stopLoop();
            } else {
                startLoop();
            }
        });

        if (window.ResizeObserver) {
            const ro = new ResizeObserver(resize);
            ro.observe(header);
        } else {
            window.addEventListener('resize', resize, { passive: true });
        }

        resize();
        updateStateUI();
        startLoop();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initNewYearHeader);
    } else {
        initNewYearHeader();
    }
})();
