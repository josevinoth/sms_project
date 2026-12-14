/**
 * BVM Management System - Christmas Header Effect
 * Confines festive snowfall to the top header bar and adds an animated
 * Santa Claus illustration in the left corner of the header.
 */
(function () {
    'use strict';

    if (window.__bvmSnowInitialized) return;
    window.__bvmSnowInitialized = true;

    const STORAGE_KEY = 'bvm_snow_enabled';
    const REDUCED_MOTION = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    function isSnowEnabled() {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved === null) return !REDUCED_MOTION;
        return saved === 'true';
    }

    function createSantaSvg() {
        return `
        <svg viewBox="0 0 64 56" width="44" height="39" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
            <defs>
                <linearGradient id="bvmSantaHat" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stop-color="#ef4444"/>
                    <stop offset="100%" stop-color="#b91c1c"/>
                </linearGradient>
                <linearGradient id="bvmSantaSuit" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stop-color="#dc2626"/>
                    <stop offset="100%" stop-color="#991b1b"/>
                </linearGradient>
            </defs>
            <!-- Body / Coat -->
            <path d="M14 56 C14 42, 50 42, 50 56 Z" fill="url(#bvmSantaSuit)"/>
            <rect x="29" y="44" width="6" height="12" fill="#f8fafc" opacity="0.9"/>
            <!-- Waving Arm -->
            <g class="bvm-santa-arm">
                <path d="M46 47 Q55 38 56 30" stroke="#dc2626" stroke-width="6" stroke-linecap="round" fill="none"/>
                <circle cx="56" cy="29" r="3.6" fill="#fde68a"/>
                <circle cx="53.5" cy="34" r="3.2" fill="#f8fafc"/>
            </g>
            <!-- Face -->
            <circle cx="32" cy="28" r="11.5" fill="#fed7aa"/>
            <!-- Rosy Cheeks -->
            <circle cx="25.5" cy="29.5" r="2.2" fill="#fb7185" opacity="0.55"/>
            <circle cx="38.5" cy="29.5" r="2.2" fill="#fb7185" opacity="0.55"/>
            <!-- Eyes -->
            <circle cx="28" cy="25.5" r="1.4" fill="#1e293b"/>
            <circle cx="36" cy="25.5" r="1.4" fill="#1e293b"/>
            <!-- Nose -->
            <circle cx="32" cy="28.2" r="2.1" fill="#f87171"/>
            <!-- Fluffy Beard & Mustache -->
            <path d="M20 30 Q20 46 32 47 Q44 46 44 30 Q38 35 32 33 Q26 35 20 30 Z" fill="#ffffff"/>
            <path d="M24 31 Q28 28.5 32 31 Q36 28.5 40 31 Q36 33.5 32 31.8 Q28 33.5 24 31 Z" fill="#f1f5f9"/>
            <!-- Santa Hat -->
            <path d="M20 21 Q27 4 44 10 Q48 12 49 18 L43 20 Q32 16 20 21 Z" fill="url(#bvmSantaHat)"/>
            <!-- Hat Pom-Pom -->
            <circle cx="49" cy="18" r="3.8" fill="#ffffff"/>
            <!-- Hat Trim -->
            <rect x="18.5" y="18.5" width="27" height="5.5" rx="2.75" fill="#ffffff"/>
        </svg>`;
    }

    function initHeaderSnow() {
        const header = document.querySelector('.header_style_modern, .header_style');
        if (!header) return;

        // Ensure header acts as a positioned container for snow & Santa
        const computedPos = window.getComputedStyle(header).position;
        if (computedPos === 'static') {
            header.style.position = 'relative';
        }
        header.style.overflow = 'hidden';

        // Keep header content above the snow canvas
        const innerContainer = header.querySelector('.container-fluid');
        if (innerContainer) {
            innerContainer.style.position = 'relative';
            innerContainer.style.zIndex = '2';
        }

        // Inject styles
        const style = document.createElement('style');
        style.id = 'bvm-snow-styles';
        style.textContent = `
            #bvm-header-snow-canvas {
                position: absolute;
                top: 0;
                left: 0;
                width: 100%;
                height: 100%;
                pointer-events: none;
                z-index: 1;
            }
            #bvm-header-santa {
                position: absolute;
                left: 62px;
                bottom: -2px;
                z-index: 3;
                cursor: pointer;
                line-height: 0;
                filter: drop-shadow(0 2px 4px rgba(0, 0, 0, 0.35));
                transition: transform 0.2s ease, opacity 0.2s ease;
                animation: bvmSantaBob 3.2s ease-in-out infinite;
                user-select: none;
            }
            #bvm-header-santa:hover {
                transform: scale(1.08);
            }
            #bvm-header-santa.is-paused {
                opacity: 0.72;
            }
            #bvm-header-santa .bvm-santa-arm {
                transform-origin: 46px 47px;
                animation: bvmSantaWave 2.2s ease-in-out infinite;
            }
            @keyframes bvmSantaBob {
                0%, 100% { transform: translateY(0); }
                50% { transform: translateY(-2px); }
            }
            @keyframes bvmSantaWave {
                0%, 100% { transform: rotate(0deg); }
                50% { transform: rotate(10deg); }
            }
            @media (max-width: 576px) {
                #bvm-header-santa {
                    left: 52px;
                    transform: scale(0.82);
                    transform-origin: bottom left;
                }
            }
            @media print {
                #bvm-header-snow-canvas,
                #bvm-header-santa {
                    display: none !important;
                }
            }
        `;
        document.head.appendChild(style);

        // Adjust Santa left offset if home button is centered (legacy base.html / base_1.html)
        const isModernHeader = header.classList.contains('header_style_modern');

        const canvas = document.createElement('canvas');
        canvas.id = 'bvm-header-snow-canvas';
        canvas.setAttribute('aria-hidden', 'true');
        header.appendChild(canvas);

        const santa = document.createElement('div');
        santa.id = 'bvm-header-santa';
        if (!isModernHeader) {
            santa.style.left = '16px';
        }
        santa.title = 'Merry Christmas! Click to toggle header snow';
        santa.innerHTML = createSantaSvg();
        header.appendChild(santa);

        const ctx = canvas.getContext('2d');
        if (!ctx) return;

        let enabled = isSnowEnabled();
        let width = 0;
        let height = 0;
        let dpr = 1;
        let flakes = [];
        let rafId = null;
        let lastTime = 0;

        function updateStateUI() {
            if (enabled) {
                canvas.style.display = 'block';
                santa.classList.remove('is-paused');
            } else {
                canvas.style.display = 'none';
                santa.classList.add('is-paused');
            }
        }

        function createFlake(startAtTop) {
            const isCrystal = Math.random() < 0.22;
            const radius = isCrystal ? (2.6 + Math.random() * 2.0) : (1.0 + Math.random() * 1.8);
            return {
                x: Math.random() * width,
                y: startAtTop ? -6 - Math.random() * 12 : Math.random() * height,
                radius: radius,
                speedY: 14 + Math.random() * 18, // gentle speed for ~55px header height
                speedX: (Math.random() - 0.5) * 12,
                swayAmp: 6 + Math.random() * 12,
                swayFreq: 0.8 + Math.random() * 1.2,
                phase: Math.random() * Math.PI * 2,
                opacity: 0.5 + Math.random() * 0.45,
                isCrystal: isCrystal,
                rotation: Math.random() * Math.PI * 2,
                rotSpeed: (Math.random() - 0.5) * 1.1
            };
        }

        function resize() {
            const rect = header.getBoundingClientRect();
            dpr = Math.min(window.devicePixelRatio || 1, 2);
            width = Math.max(1, Math.floor(rect.width));
            height = Math.max(1, Math.floor(rect.height));
            canvas.width = Math.floor(width * dpr);
            canvas.height = Math.floor(height * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

            const targetCount = Math.min(65, Math.max(22, Math.floor(width / 22)));
            while (flakes.length < targetCount) {
                flakes.push(createFlake(false));
            }
            if (flakes.length > targetCount) {
                flakes.length = targetCount;
            }
        }

        function drawCrystal(x, y, radius, rotation, alpha) {
            ctx.save();
            ctx.translate(x, y);
            ctx.rotate(rotation);
            ctx.strokeStyle = 'rgba(224, 242, 254, 0.95)';
            ctx.globalAlpha = alpha;
            ctx.lineWidth = 1;
            ctx.lineCap = 'round';

            for (let i = 0; i < 3; i++) {
                ctx.rotate(Math.PI / 3);
                ctx.beginPath();
                ctx.moveTo(-radius, 0);
                ctx.lineTo(radius, 0);
                ctx.stroke();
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

            for (let i = 0; i < flakes.length; i++) {
                const f = flakes[i];
                f.y += f.speedY * dt;
                f.x += f.speedX * dt + Math.sin(timeSec * f.swayFreq + f.phase) * f.swayAmp * dt;
                f.rotation += f.rotSpeed * dt;

                if (f.y > height + 8) {
                    flakes[i] = createFlake(true);
                    continue;
                }
                if (f.x > width + 8) f.x = -6;
                if (f.x < -8) f.x = width + 6;

                if (f.isCrystal) {
                    drawCrystal(f.x, f.y, f.radius, f.rotation, f.opacity);
                } else {
                    ctx.beginPath();
                    ctx.arc(f.x, f.y, f.radius, 0, Math.PI * 2);
                    ctx.fillStyle = `rgba(255, 255, 255, ${f.opacity})`;
                    ctx.fill();
                }
            }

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

        santa.addEventListener('click', function () {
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
        document.addEventListener('DOMContentLoaded', initHeaderSnow);
    } else {
        initHeaderSnow();
    }
})();
