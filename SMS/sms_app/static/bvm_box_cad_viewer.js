/**
 * BVM Box CAD Viewer - Interactive 2D & 3D Industrial Packing Box Diagram
 * Supports:
 * - 3D Isometric View with OrbitControls (Zoom, Rotate, Pan)
 * - Base Runners (Skids), Bottom Deck Planks, Framing Battens, Side Walls, Top Lid
 * - Translucent Inner Cargo with Clearance Callouts
 * - Exploded View Slider (0% - 100%)
 * - 2D Orthographic Projections (Top/Runner Plan, Front Elevation, Side Elevation)
 * - Real-time sync with form input fields (Cargo, Box ID, Box OD, Clearance, Thickness)
 */

(function (window, document) {
    'use strict';

    var BvmBoxCADViewer = {
        instances: {},

        // Ensure Three.js and OrbitControls are loaded
        loadDependencies: function (callback) {
            if (window.THREE && window.THREE.OrbitControls) {
                if (callback) callback();
                return;
            }

            function loadScript(src, cb) {
                var s = document.createElement('script');
                s.src = src;
                s.onload = cb;
                s.onerror = function () {
                    console.error('Failed to load script: ' + src);
                };
                document.head.appendChild(s);
            }

            if (!window.THREE) {
                loadScript('https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js', function () {
                    loadScript('https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js', function () {
                        if (callback) callback();
                    });
                });
            } else if (!window.THREE.OrbitControls) {
                loadScript('https://cdn.jsdelivr.net/npm/three@0.128.0/examples/js/controls/OrbitControls.js', function () {
                    if (callback) callback();
                });
            }
        },

        init: function (config) {
            var self = this;
            var containerId = config.containerId;
            var container = document.getElementById(containerId);
            if (!container) {
                console.warn('BvmBoxCADViewer: Container #' + containerId + ' not found.');
                return null;
            }

            self.loadDependencies(function () {
                var instance = new BoxCADInstance(container, config);
                self.instances[containerId] = instance;
            });
        }
    };

    function BoxCADInstance(container, config) {
        this.container = container;
        this.config = config || {};
        this.inputs = this.config.inputs || {};
        this.currentViewMode = '3d'; // '3d', '2d_top', '2d_front', '2d_side'
        this.renderMode = 'wood'; // 'wood', 'xray', 'blueprint'
        this.explodedPct = 0;

        this.initUI();
        this.initThree();
        this.bindEvents();
        this.syncWithInputs();
    }

    BoxCADInstance.prototype.initUI = function () {
        var self = this;
        var html = `
        <div class="bvm-cad-wrapper" style="background: #0f172a; border-radius: 12px; overflow: hidden; border: 1px solid #1e293b; color: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">
            <!-- CAD Header Toolbar -->
            <div class="bvm-cad-header d-flex flex-wrap justify-content-between align-items-center px-3 py-2" style="background: #1e293b; border-bottom: 1px solid #334155;">
                <div class="d-flex align-items-center gap-2 mb-1 mb-md-0">
                    <span class="font-weight-bold d-flex align-items-center bvm-cad-title" style="font-size: 0.85rem; color: #38bdf8;">
                        <i class="fas fa-cube mr-2"></i> Box Engineering CAD &amp; 3D Diagram
                    </span>
                    <div class="btn-group btn-group-sm ml-2">
                        <button type="button" class="btn btn-sm btn-primary active bvm-tab-btn" data-mode="3d">
                            <i class="fas fa-cube mr-1"></i> 3D Isometric
                        </button>
                        <button type="button" class="btn btn-sm btn-outline-secondary text-light bvm-tab-btn" data-mode="2d_top">
                            <i class="fas fa-layer-group mr-1"></i> Top / Runners
                        </button>
                        <button type="button" class="btn btn-sm btn-outline-secondary text-light bvm-tab-btn" data-mode="2d_front">
                            <i class="fas fa-square mr-1"></i> Front
                        </button>
                        <button type="button" class="btn btn-sm btn-outline-secondary text-light bvm-tab-btn" data-mode="2d_side">
                            <i class="fas fa-columns mr-1"></i> Side
                        </button>
                    </div>
                </div>

                <!-- Action Tools -->
                <div class="d-flex align-items-center flex-wrap gap-2">
                    <!-- Exploded View Slider (3D only) -->
                    <div class="d-inline-flex align-items-center bvm-exploded-control mr-2" style="font-size: 0.75rem;">
                        <span class="text-muted mr-1"><i class="fas fa-expand-arrows-alt"></i> Exploded:</span>
                        <input type="range" class="custom-range bvm-exploded-slider" min="0" max="100" value="0" style="width: 80px; height: 16px; cursor: pointer;">
                        <span class="bvm-exploded-val ml-1 font-weight-bold text-info" style="min-width: 28px;">0%</span>
                    </div>

                    <!-- Render Mode Selector -->
                    <div class="btn-group btn-group-sm mr-2">
                        <button type="button" class="btn btn-sm btn-outline-info active bvm-style-btn" data-style="wood" title="Textured Timber Wood">
                            <i class="fas fa-tree"></i>
                        </button>
                        <button type="button" class="btn btn-sm btn-outline-info bvm-style-btn" data-style="xray" title="Transparent X-Ray (Cargo Visible)">
                            <i class="fas fa-eye"></i>
                        </button>
                        <button type="button" class="btn btn-sm btn-outline-info bvm-style-btn" data-style="blueprint" title="CAD Blueprint Wireframe">
                            <i class="fas fa-drafting-compass"></i>
                        </button>
                    </div>

                    <!-- Quick View Angles -->
                    <div class="btn-group btn-group-sm mr-1">
                        <button type="button" class="btn btn-sm btn-dark text-white bvm-cam-btn" data-cam="iso" title="Reset to Isometric">ISO</button>
                        <button type="button" class="btn btn-sm btn-dark text-white bvm-cam-btn" data-cam="top" title="Top Plan">TOP</button>
                        <button type="button" class="btn btn-sm btn-dark text-white bvm-cam-btn" data-cam="front" title="Front Elevation">FRT</button>
                        <button type="button" class="btn btn-sm btn-dark text-white bvm-cam-btn" data-cam="side" title="Side Elevation">SIDE</button>
                    </div>

                    <button type="button" class="btn btn-sm btn-outline-light bvm-reset-cam mr-1" title="Reset Camera">
                        <i class="fas fa-redo-alt"></i>
                    </button>

                    <!-- Viewport Height Toggle Button -->
                    <button type="button" class="btn btn-sm btn-outline-warning bvm-toggle-height mr-1" style="font-weight: 600; font-size: 0.75rem;" title="Expand Viewport Height">
                        <i class="fas fa-arrows-alt-v mr-1"></i> <span class="bvm-height-text">Expand Height (780px)</span>
                    </button>

                    <!-- Export PDF Drawing Button -->
                    <button type="button" class="btn btn-sm btn-danger bvm-export-pdf-btn" style="font-weight: 600; font-size: 0.75rem;" title="Export Box Engineering Drawing as PDF">
                        <i class="fas fa-file-pdf mr-1"></i> Export PDF Drawing
                    </button>
                </div>
            </div>

            <!-- Canvas Viewport -->
            <div class="bvm-viewport-wrapper position-relative" style="height: 580px; width: 100%; background: #090d16; cursor: grab; transition: height 0.25s ease;">
                <div class="bvm-3d-canvas-container" style="width: 100%; height: 100%;"></div>
                <div class="bvm-2d-svg-container position-absolute w-100 h-100" style="top: 0; left: 0; display: none; background: #0f172a; padding: 10px; overflow: hidden;"></div>

                <!-- 3D Controls Helper Pill -->
                <div class="position-absolute" style="bottom: 8px; left: 12px; pointer-events: none; background: rgba(15, 23, 42, 0.85); padding: 4px 8px; border-radius: 6px; font-size: 0.68rem; color: #94a3b8; border: 1px solid rgba(255,255,255,0.08);">
                    <i class="fas fa-mouse mr-1"></i> Left-drag: Rotate | Right-drag: Pan | Scroll: Zoom
                </div>

                <!-- Dimension HUD Badge (Top Right) -->
                <div class="position-absolute" style="top: 10px; right: 12px; pointer-events: none; text-align: right;">
                    <div class="bvm-hud-box-od badge badge-primary px-2 py-1 shadow-sm" style="font-size: 0.78rem; font-weight: 700; letter-spacing: 0.5px;">
                        OD: 0 × 0 × 0 cm
                    </div>
                    <div class="mt-1">
                        <span class="bvm-hud-box-id badge badge-dark border border-secondary text-light px-2 py-1" style="font-size: 0.7rem;">
                            ID: 0 × 0 × 0 cm
                        </span>
                    </div>
                    <div class="mt-1">
                        <span class="bvm-hud-bom-spec badge badge-warning text-dark font-weight-bold px-2 py-1 shadow-sm" style="font-size: 0.68rem;">
                            BOM: Auto Size × Weight
                        </span>
                    </div>
                    <div class="mt-1 bvm-hud-wrap-container" style="display: none;">
                        <span class="bvm-hud-wrap-spec badge text-light px-2 py-1 shadow-sm" style="font-size: 0.68rem; font-weight: 600; background: #0284c7;">
                            <i class="fas fa-shield-alt mr-1"></i> Protection: Tarpaulin
                        </span>
                    </div>
                </div>
            </div>

            <!-- CAD Specs Footer Bar -->
            <div class="bvm-cad-footer d-flex flex-wrap justify-content-between align-items-center px-3 py-2" style="background: #111827; border-top: 1px solid #1f2937; font-size: 0.73rem;">
                <div class="d-flex flex-wrap align-items-center gap-3">
                    <div>
                        <span class="text-muted">Dimension Type:</span>
                        <strong class="bvm-stat-dim-type text-info ml-1">Cargo OD</strong>
                    </div>
                    <div>
                        <span class="text-muted">Clearance:</span>
                        <span class="bvm-stat-clr badge badge-light font-weight-bold ml-1" style="background: #0369a1; color: #fff;">0L / 0W / 0Top</span>
                    </div>
                    <div>
                        <span class="text-muted">Thickness:</span>
                        <span class="bvm-stat-thk badge badge-light font-weight-bold ml-1" style="background: #b45309; color: #fff;">0L / 0W / 0H</span>
                    </div>
                    <div>
                        <span class="text-muted">Base Runners:</span>
                        <strong class="bvm-stat-runners text-warning ml-1">3 Nos (3.0" × 3.0")</strong>
                    </div>
                    <div>
                        <span class="text-muted">Lifting:</span>
                        <strong class="bvm-stat-lifting text-warning ml-1">2 Nos (3.0" × 1.5")</strong>
                    </div>
                    <div>
                        <span class="bvm-stat-bom badge badge-dark border border-secondary text-info ml-1" style="font-size: 0.68rem;">BOM: 0-500 kg</span>
                    </div>
                </div>
                <div class="d-flex align-items-center gap-2">
                    <span class="bvm-stat-cargo text-muted">Cargo: 0 × 0 × 0 cm</span>
                </div>
            </div>
        </div>
        `;
        this.container.innerHTML = html;
        this.canvasContainer = this.container.querySelector('.bvm-3d-canvas-container');
        this.svgContainer = this.container.querySelector('.bvm-2d-svg-container');
    };

    BoxCADInstance.prototype.initThree = function () {
        var self = this;
        var width = this.canvasContainer.clientWidth || 600;
        var height = this.canvasContainer.clientHeight || 580;

        this.scene = new THREE.Scene();
        this.scene.background = new THREE.Color(0x0b1120);

        // Subtle gradient fog for depth
        this.scene.fog = new THREE.FogExp2(0x0b1120, 0.0018);

        this.camera = new THREE.PerspectiveCamera(40, width / height, 1, 5000);
        this.camera.position.set(220, 180, 260);

        this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
        this.renderer.setSize(width, height);
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        this.renderer.shadowMap.enabled = true;
        this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

        this.canvasContainer.appendChild(this.renderer.domElement);

        // Controls
        this.controls = new THREE.OrbitControls(this.camera, this.renderer.domElement);
        this.controls.enableDamping = true;
        this.controls.dampingFactor = 0.08;
        this.controls.maxPolarAngle = Math.PI / 2 + 0.1; // prevent camera going underneath ground
        this.controls.minDistance = 30;
        this.controls.maxDistance = 3000;

        this.hasUserInteracted = false;
        this.controls.addEventListener('start', function () {
            self.hasUserInteracted = true;
        });

        // Lights
        var ambientLight = new THREE.AmbientLight(0xffffff, 0.7);
        this.scene.add(ambientLight);

        var dirLight1 = new THREE.DirectionalLight(0xfffaed, 0.9);
        dirLight1.position.set(300, 450, 250);
        this.scene.add(dirLight1);

        var dirLight2 = new THREE.DirectionalLight(0x93c5fd, 0.4);
        dirLight2.position.set(-250, 150, -200);
        this.scene.add(dirLight2);

        // Ground Blueprint Grid Plane
        var grid = new THREE.GridHelper(600, 30, 0x1e293b, 0x0f172a);
        grid.position.y = -0.5;
        this.scene.add(grid);

        // Root Group for Box Model
        this.boxGroup = new THREE.Group();
        this.scene.add(this.boxGroup);

        // Animation Loop
        var animate = function () {
            requestAnimationFrame(animate);
            self.controls.update();
            self.renderer.render(self.scene, self.camera);
        };
        animate();

        // Handle Resize
        this.onResize = function () {
            if (!self.canvasContainer) return;
            var w = self.canvasContainer.clientWidth;
            var h = self.canvasContainer.clientHeight;
            if (w && h) {
                self.camera.aspect = w / h;
                self.camera.updateProjectionMatrix();
                self.renderer.setSize(w, h);
            }
            if (self.currentViewMode !== '3d') {
                self.render2D(self.currentViewMode);
            }
        };
        window.addEventListener('resize', function () {
            self.onResize();
        });
    };

    BoxCADInstance.prototype.getModelBoundingInfo = function () {
        var dims = this.getBoxDimensions();
        var maxD = Math.max(dims.od_l, dims.od_w, dims.od_h, 50);
        var scale = 140 / maxD;

        var lH = dims.liftH * scale;
        var rH = dims.runnerH * scale;
        var deckThk = dims.deckThk_cm * scale;
        var lidThk = 2.0 * scale;

        var wallH = (dims.dimType === 'Cargo OD' && dims.id_h > 0)
            ? (dims.id_h * scale)
            : Math.max(10 * scale, (dims.od_h * scale) - lH - rH - deckThk - lidThk);

        var H = lH + rH + deckThk + wallH + lidThk;
        var exp = (this.explodedPct || 0) / 100;
        var expY_lid = exp * (H * 0.5);

        var totalTopY = (lH + rH + deckThk + wallH + lidThk + expY_lid);
        var centerY = totalTopY / 2.0;

        var expSpread = exp * 55;
        var maxSpan = Math.max(140 + expSpread, totalTopY);
        var dist = Math.max(260, maxSpan * 1.9);

        return {
            scale: scale,
            totalTopY: totalTopY,
            centerY: centerY,
            dist: dist
        };
    };

    BoxCADInstance.prototype.setCameraPreset = function (preset) {
        preset = preset || 'iso';
        this.currentPreset = preset;
        var info = this.getModelBoundingInfo();
        var centerY = info.centerY;
        var dist = info.dist;

        this.controls.target.set(0, centerY, 0);

        if (preset === 'iso') {
            this.camera.position.set(dist * 0.75, centerY + dist * 0.55, dist * 0.85);
        } else if (preset === 'top') {
            this.camera.position.set(0, centerY + dist * 1.35, 0);
        } else if (preset === 'front') {
            this.camera.position.set(0, centerY, dist * 1.25);
        } else if (preset === 'side') {
            this.camera.position.set(dist * 1.25, centerY, 0);
        }
        this.controls.update();
    };

    BoxCADInstance.prototype.getBoxDimensions = function () {
        var parseVal = function (sel, def) {
            if (!sel) return def;
            var el = document.querySelector(sel);
            if (!el) return def;
            var v = parseFloat(el.value);
            return (isNaN(v) || v <= 0) ? def : v;
        };

        var parseText = function (sel, def) {
            if (!sel) return def;
            var el = document.querySelector(sel);
            if (!el) return def;
            if (el.tagName === 'SELECT') {
                if (el.multiple) {
                    var selected = [];
                    for (var i = 0; i < el.options.length; i++) {
                        if (el.options[i].selected) {
                            var t = (el.options[i].getAttribute('data-name') || el.options[i].text).trim();
                            if (t && t.indexOf('Select') === -1 && t.indexOf('select') === -1) {
                                selected.push(t);
                            }
                        }
                    }
                    return selected.length ? selected.join(', ') : def;
                }
                var opt = el.options[el.selectedIndex];
                return (opt && (opt.getAttribute('data-name') || opt.text)) ? (opt.getAttribute('data-name') || opt.text).trim() : def;
            }
            return el.value ? el.value.trim() : def;
        };

        var parseClr = function (sel, def) {
            if (!sel) return def;
            var el = document.querySelector(sel);
            if (!el) return def;
            var v = parseFloat(el.value);
            return isNaN(v) ? def : v;
        };

        var parseThk = function (sel, def) {
            if (!sel) return def;
            var el = document.querySelector(sel);
            if (!el) return def;
            var v = parseFloat(el.value);
            return isNaN(v) ? def : v;
        };

        var getRawVal = function (sel) {
            if (!sel) return 0;
            var el = document.querySelector(sel);
            if (!el) return 0;
            var v = parseFloat(el.value);
            return isNaN(v) ? 0 : v;
        };

        var uom = parseText(this.inputs.uom, 'cm').toLowerCase();
        if (uom.indexOf('inch') !== -1 || uom === 'in' || uom === '"') uom = 'in';
        else if (uom.indexOf('foot') !== -1 || uom.indexOf('feet') !== -1 || uom === 'ft' || uom === '\'') uom = 'ft';
        else if (uom.indexOf('milli') !== -1 || uom === 'mm') uom = 'mm';
        else uom = 'cm';

        // Conversion factor to centimeters for physical 3D calculations & Master BOM
        var toCmFactor = 1.0;
        if (uom === 'mm') toCmFactor = 0.1;
        else if (uom === 'in') toCmFactor = 2.54;
        else if (uom === 'ft') toCmFactor = 30.48;

        var rawL = getRawVal(this.inputs.length);
        var rawW = getRawVal(this.inputs.width);
        var rawH = getRawVal(this.inputs.height);

        // Check if user has entered real dimensions
        var hasInputDims = (rawL > 0 && rawW > 0 && rawH > 0);

        // Converted to cm for 3D engine and BOM calculations
        var l = +(rawL * toCmFactor).toFixed(2);
        var w = +(rawW * toCmFactor).toFixed(2);
        var h = +(rawH * toCmFactor).toFixed(2);

        var dimType = parseText(this.inputs.dim_type, 'Cargo OD');

        var clr_l_raw = parseClr(this.inputs.clr_l, 0);
        var clr_w_raw = parseClr(this.inputs.clr_w, 0);
        var clr_top_raw = parseClr(this.inputs.clr_top, 0);

        var thk_l_raw = parseThk(this.inputs.thk_l, 0);
        var thk_w_raw = parseThk(this.inputs.thk_w, 0);
        var thk_h_raw = parseThk(this.inputs.thk_h, 0);

        var clr_l = +(clr_l_raw * toCmFactor).toFixed(2);
        var clr_w = +(clr_w_raw * toCmFactor).toFixed(2);
        var clr_top = +(clr_top_raw * toCmFactor).toFixed(2);

        var thk_l = +(thk_l_raw * toCmFactor).toFixed(2);
        var thk_w = +(thk_w_raw * toCmFactor).toFixed(2);
        var thk_h = +(thk_h_raw * toCmFactor).toFixed(2);

        var weight = getRawVal(this.inputs.weight) || 0;

        // Parse Requirement Type (Pallet, Skid, Wooden Crate, Bundling, Box, etc.)
        var reqTypeRaw = parseText(this.inputs.req_type || '#nad_type_of_req, select[name="cbm_type_of_req"], #id_cbm_type_of_req, #nad_type_of_req_id', '');
        var reqType = (reqTypeRaw && reqTypeRaw.indexOf('Select') === -1 && reqTypeRaw.indexOf('select') === -1) ? reqTypeRaw : '';
        var reqLower = reqType.toLowerCase();

        // Parse Consumables / Packaging Protection (Tarpaulin, PP Band, Stretch Film, etc.)
        var consumableRaw = parseText(this.inputs.consumable || '#nad_consumables', '');
        var consumable = (consumableRaw && consumableRaw.indexOf('Select') === -1 && consumableRaw.indexOf('select') === -1) ? consumableRaw : '';

        var isPallet = (reqLower.indexOf('pallet') !== -1 || reqLower.indexOf('palllet') !== -1);
        var isSkid = (reqLower.indexOf('skid') !== -1);
        var isCrate = (reqLower.indexOf('crate') !== -1);
        var isBundling = (reqLower.indexOf('bundl') !== -1);
        var isLashing = (reqLower.indexOf('lash') !== -1);
        var isDunnage = (reqLower.indexOf('dunnage') !== -1);
        var isConsumables = (reqLower.indexOf('consumable') !== -1);
        var isPlasticPallet = (reqLower.indexOf('plastic') !== -1);
        var isPlywoodPallet = (reqLower.indexOf('plywood') !== -1 && isPallet);
        var isHeavyDutyPallet = (reqLower.indexOf('heavy') !== -1 && isPallet);
        var isPlywoodBox = (reqLower.indexOf('plywood') !== -1 && !isPallet);
        var isWoodenBox = (reqLower.indexOf('wooden box') !== -1 || (reqLower.indexOf('box') !== -1 && !isPlywoodBox));

        var reqCategory = 'box';
        if (isPallet || isSkid) {
            reqCategory = 'pallet';
        } else if (isCrate) {
            reqCategory = 'crate';
        } else if (isBundling || isLashing) {
            reqCategory = 'bundling';
        } else if (isDunnage) {
            reqCategory = 'dunnage';
        } else if (isConsumables) {
            reqCategory = 'consumables';
        }

        var cargo_l = l, cargo_w = w, cargo_h = h;
        var id_l = 0, id_w = 0, id_h = 0;
        var od_l = 0, od_w = 0, od_h = 0;

        if (hasInputDims) {
            if (dimType === 'Box OD') {
                od_l = l; od_w = w; od_h = h;
                id_l = l; id_w = w; id_h = h;
                cargo_l = 0; cargo_w = 0; cargo_h = 0; // Box OD has no cargo
                clr_l = 0; clr_w = 0; clr_top = 0;
                thk_l = 0; thk_w = 0; thk_h = 0;
            } else if (dimType === 'Box ID') {
                id_l = l; id_w = w; id_h = h;
                cargo_l = 0; cargo_w = 0; cargo_h = 0; // Box ID has no cargo
                clr_l = 0; clr_w = 0; clr_top = 0;
                od_l = +(id_l + thk_l).toFixed(2);
                od_w = +(id_w + thk_w).toFixed(2);
                od_h = +(id_h + thk_h).toFixed(2);
            } else {
                // Cargo OD
                cargo_l = l; cargo_w = w; cargo_h = h;
                id_l = +(cargo_l + 2 * clr_l).toFixed(2);
                id_w = +(cargo_w + 2 * clr_w).toFixed(2);
                id_h = +(cargo_h + clr_top).toFixed(2);
                od_l = +(id_l + thk_l).toFixed(2);
                od_w = +(id_w + thk_w).toFixed(2);
                od_h = +(id_h + thk_h).toFixed(2);
            }
        }

        // For open formats (Pallet, Skid, Bundling, Lashing, Dunnage), payload cargo must always be populated
        if (hasInputDims && (isPallet || isSkid || isBundling || isLashing || isDunnage)) {
            if (cargo_l <= 0) {
                cargo_l = id_l > 0 ? id_l : (od_l > 0 ? od_l : l);
                cargo_w = id_w > 0 ? id_w : (od_w > 0 ? od_w : w);
                cargo_h = id_h > 0 ? id_h : (od_h > 0 ? od_h : h);
            }
            if (od_l <= 0) od_l = +(cargo_l + 2 * clr_l).toFixed(2);
            if (od_w <= 0) od_w = +(cargo_w + 2 * clr_w).toFixed(2);
            if (od_h <= 0) od_h = +(cargo_h + clr_top).toFixed(2);
        }

        // =====================================================================
        // MASTER BOM (SIZE x WEIGHT) SPECIFICATION LOOKUP
        // Derived from PkBomRuleMaster database matrix
        // =====================================================================
        var BOM_WEIGHT_TIERS = [
            { minKg: 0, maxKg: 500, baseW: 3.0, baseH: 3.0, pitchFt: 2.5, liftW: 3.0, liftH: 1.5, plyMm: 8.0, name: '0 - 500 kg' },
            { minKg: 501, maxKg: 1000, baseW: 3.0, baseH: 4.0, pitchFt: 2.0, liftW: 4.0, liftH: 1.5, plyMm: 10.0, name: '501 - 1,000 kg' },
            { minKg: 1001, maxKg: 3000, baseW: 4.0, baseH: 4.0, pitchFt: 1.8, liftW: 4.0, liftH: 1.5, plyMm: 12.0, name: '1,001 - 3,000 kg' },
            { minKg: 3001, maxKg: 5000, baseW: 4.0, baseH: 4.0, pitchFt: 1.5, liftW: 4.0, liftH: 2.0, plyMm: 12.0, name: '3,001 - 5,000 kg' },
            { minKg: 5001, maxKg: 10000, baseW: 4.0, baseH: 5.0, pitchFt: 1.35, liftW: 5.0, liftH: 2.0, plyMm: 15.0, name: '5,001 - 10,000 kg' },
            { minKg: 10001, maxKg: 15000, baseW: 5.0, baseH: 5.0, pitchFt: 1.25, liftW: 6.0, liftH: 2.0, plyMm: 18.0, name: '10,001 - 15,000 kg' },
            { minKg: 15001, maxKg: 999999, baseW: 6.0, baseH: 4.0, pitchFt: 1.15, liftW: 6.0, liftH: 2.5, plyMm: 18.0, name: '15,001 - 20,000+ kg' }
        ];

        var l_m = (od_l > 0 ? od_l : (l > 0 ? l : 100)) / 100.0;
        var w_m = (od_w > 0 ? od_w : (w > 0 ? w : 100)) / 100.0;
        var h_m = (od_h > 0 ? od_h : (h > 0 ? h : 100)) / 100.0;

        var sizeLabel = 'Up to 1x1x1m';
        if (l_m > 4.0 || w_m > 4.0 || h_m > 4.0) sizeLabel = 'Oversize (>4m)';
        else if (l_m > 3.0 || w_m > 3.0 || h_m > 3.0) sizeLabel = 'Up to 4x4x4m';
        else if (l_m > 2.0 || w_m > 2.0 || h_m > 2.0) sizeLabel = 'Up to 3x3x3m';
        else if (l_m > 1.0 || w_m > 1.0 || h_m > 1.0) sizeLabel = 'Up to 2x2x2m';

        // Match weight tier
        var matchedTier = BOM_WEIGHT_TIERS[0];
        for (var t = 0; t < BOM_WEIGHT_TIERS.length; t++) {
            if (weight >= BOM_WEIGHT_TIERS[t].minKg && weight <= BOM_WEIGHT_TIERS[t].maxKg) {
                matchedTier = BOM_WEIGHT_TIERS[t];
                break;
            }
        }
        if (weight > 20000) {
            matchedTier = BOM_WEIGHT_TIERS[BOM_WEIGHT_TIERS.length - 1];
        }

        var baseW_in = matchedTier.baseW;
        var baseH_in = matchedTier.baseH;
        var pitchFt = matchedTier.pitchFt;
        var liftW_in = matchedTier.liftW;
        var liftH_in = matchedTier.liftH;
        var liftNos = (l_m >= 3.0 && weight >= 5000) || (l_m >= 4.0) ? 3 : 2;
        var bomDeckPlyMm = matchedTier.plyMm;
        var bomRuleName = sizeLabel + ' | ' + matchedTier.name;

        // Metric conversions (cm)
        var runnerW = +(baseW_in * 2.54).toFixed(1); // cm
        var runnerH = +(baseH_in * 2.54).toFixed(1); // cm
        var liftW = +(liftW_in * 2.54).toFixed(1);   // cm
        var liftH = +(liftH_in * 2.54).toFixed(1);   // cm
        var deckThk_cm = +(bomDeckPlyMm / 10.0).toFixed(1); // cm

        // Base runner count from width and pitch
        var effectiveW_cm = od_w > 0 ? od_w : (id_w > 0 ? id_w : 100);
        var effectiveW_ft = effectiveW_cm / 30.48;
        var runnerCount = Math.max(2, Math.ceil(effectiveW_ft / pitchFt) + 1);

        // Realistic physical wall thicknesses
        var normThkL = thk_l > 40 ? thk_l / 10.0 : thk_l;
        var normThkW = thk_w > 40 ? thk_w / 10.0 : thk_w;
        var actualWallThkL = thk_l > 0 ? Math.min(6.0, Math.max(1.0, normThkL / 2.0)) : (bomDeckPlyMm / 10.0);
        var actualWallThkW = thk_w > 0 ? Math.min(6.0, Math.max(1.0, normThkW / 2.0)) : (bomDeckPlyMm / 10.0);

        // User UOM values for display
        var user_od_l = +(od_l / toCmFactor).toFixed(2);
        var user_od_w = +(od_w / toCmFactor).toFixed(2);
        var user_od_h = +(od_h / toCmFactor).toFixed(2);
        var user_id_l = +(id_l / toCmFactor).toFixed(2);
        var user_id_w = +(id_w / toCmFactor).toFixed(2);
        var user_id_h = +(id_h / toCmFactor).toFixed(2);

        return {
            hasInputDims: hasInputDims,
            uom: uom,
            toCmFactor: toCmFactor,
            rawL: rawL, rawW: rawW, rawH: rawH,
            clr_l_raw: clr_l_raw, clr_w_raw: clr_w_raw, clr_top_raw: clr_top_raw,
            thk_l_raw: thk_l_raw, thk_w_raw: thk_w_raw, thk_h_raw: thk_h_raw,
            user_od_l: user_od_l, user_od_w: user_od_w, user_od_h: user_od_h,
            user_id_l: user_id_l, user_id_w: user_id_w, user_id_h: user_id_h,
            cargo_l: cargo_l, cargo_w: cargo_w, cargo_h: cargo_h,
            id_l: id_l, id_w: id_w, id_h: id_h,
            od_l: od_l, od_w: od_w, od_h: od_h,
            clr_l: clr_l, clr_w: clr_w, clr_top: clr_top,
            thk_l: thk_l, thk_w: thk_w, thk_h: thk_h,
            actualWallThkL: actualWallThkL,
            actualWallThkW: actualWallThkW,
            baseW_in: baseW_in,
            baseH_in: baseH_in,
            runnerW: runnerW,
            runnerH: runnerH,
            runnerCount: runnerCount,
            pitchFt: pitchFt,
            liftW_in: liftW_in,
            liftH_in: liftH_in,
            liftW: liftW,
            liftH: liftH,
            liftNos: liftNos,
            deckThk_cm: deckThk_cm,
            bomRuleName: bomRuleName,
            dimType: dimType,
            weight: weight,
            reqType: reqType,
            reqCategory: reqCategory,
            consumable: consumable,
            isPallet: isPallet,
            isSkid: isSkid,
            isCrate: isCrate,
            isBundling: isBundling,
            isLashing: isLashing,
            isDunnage: isDunnage,
            isPlasticPallet: isPlasticPallet,
            isPlywoodPallet: isPlywoodPallet,
            isHeavyDutyPallet: isHeavyDutyPallet,
            isPlywoodBox: isPlywoodBox,
            isWoodenBox: isWoodenBox,
            isBox: (reqCategory === 'box' || reqCategory === 'consumables')
        };
    };

    BoxCADInstance.prototype.rebuild3DModel = function () {
        var self = this;
        var dims = this.getBoxDimensions();

        // Clear existing model
        while (this.boxGroup.children.length > 0) {
            var obj = this.boxGroup.children[0];
            this.boxGroup.remove(obj);
        }

        if (!dims.hasInputDims) {
            // Adaptive clean ghost/placeholder wireframe while inputs are 0
            var pMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8, wireframe: true, transparent: true, opacity: 0.35 });
            var pCargoMat = new THREE.MeshBasicMaterial({ color: 0x0284c7, wireframe: true, transparent: true, opacity: 0.2 });
            var pStrapMat = new THREE.MeshBasicMaterial({ color: 0xf97316, wireframe: true, transparent: true, opacity: 0.6 });

            if (dims.reqCategory === 'pallet') {
                // Open Pallet Ghost Wireframe (Flat Deck + 3 Runners + Fork Skids, NO walls, NO lid)
                var pDeck = new THREE.Mesh(new THREE.BoxGeometry(90, 3, 70), pMat);
                pDeck.position.set(0, 10, 0);
                this.boxGroup.add(pDeck);

                // 3 Pallet Runners underneath
                [-28, 0, 28].forEach(function (rz) {
                    var pRunner = new THREE.Mesh(new THREE.BoxGeometry(90, 8, 7), pMat);
                    pRunner.position.set(0, 4.5, rz);
                    self.boxGroup.add(pRunner);
                });

                // 2 Transverse bottom lifting skids
                [-26, 26].forEach(function (lx) {
                    var pLift = new THREE.Mesh(new THREE.BoxGeometry(8, 3, 70), pMat);
                    pLift.position.set(lx, 1.5, 0);
                    self.boxGroup.add(pLift);
                });

                // Ghost cargo payload footprint outline on top of pallet deck
                var pCargo = new THREE.Mesh(new THREE.BoxGeometry(70, 35, 54), pCargoMat);
                pCargo.position.set(0, 29, 0);
                this.boxGroup.add(pCargo);
            } else if (dims.reqCategory === 'bundling' || dims.reqCategory === 'dunnage') {
                // Bundling Ghost Wireframe (Platform + Cargo + Strapping loops)
                var pSkidDeck = new THREE.Mesh(new THREE.BoxGeometry(85, 3, 65), pMat);
                pSkidDeck.position.set(0, 8, 0);
                this.boxGroup.add(pSkidDeck);

                [-24, 0, 24].forEach(function (rz) {
                    var pR = new THREE.Mesh(new THREE.BoxGeometry(85, 6, 6), pMat);
                    pR.position.set(0, 3.5, rz);
                    self.boxGroup.add(pR);
                });

                var pBundledCargo = new THREE.Mesh(new THREE.BoxGeometry(68, 42, 50), pCargoMat);
                pBundledCargo.position.set(0, 30.5, 0);
                this.boxGroup.add(pBundledCargo);

                // Strapping bands wireframe
                [-15, 15].forEach(function (sx) {
                    var pStrap = new THREE.Mesh(new THREE.BoxGeometry(2, 44, 52), pStrapMat);
                    pStrap.position.set(sx, 30.5, 0);
                    self.boxGroup.add(pStrap);
                });
            } else if (dims.reqCategory === 'crate') {
                // Open Slatted Crate Ghost Wireframe
                var pCrate = new THREE.Mesh(new THREE.BoxGeometry(80, 56, 56), pMat);
                pCrate.position.set(0, 28, 0);
                this.boxGroup.add(pCrate);

                var pCrateCargo = new THREE.Mesh(new THREE.BoxGeometry(60, 42, 42), pCargoMat);
                pCrateCargo.position.set(0, 28, 0);
                this.boxGroup.add(pCrateCargo);
            } else {
                // Standard Enclosed Box Ghost Wireframe
                var placeholderGeom = new THREE.BoxGeometry(80, 60, 60);
                var pMesh = new THREE.Mesh(placeholderGeom, pMat);
                pMesh.position.y = 30;
                this.boxGroup.add(pMesh);
            }
            return;
        }

        // Scale factors so the box fits nicely in CAD viewport (standard reference size ~ 120cm)
        var maxD = Math.max(dims.od_l, dims.od_w, dims.od_h, 50);
        var scale = 140 / maxD;

        // Visual thickness of actual plywood/timber panels based on user's thickness inputs
        var wallThkL = Math.max(1.5, dims.actualWallThkL * scale);
        var wallThkW = Math.max(1.5, dims.actualWallThkW * scale);
        var lW = dims.liftW * scale;
        var lH = dims.liftH * scale;
        var rW = dims.runnerW * scale;
        var rH = dims.runnerH * scale;
        var deckThk = dims.deckThk_cm * scale;
        var lidThk = 2.0 * scale;

        // Wall Height: In Cargo OD mode, the internal wall cavity height matches id_h (cargo + top clearance)
        // so the cargo fits 100% inside without ever sticking out through the lid!
        var wallH = (dims.dimType === 'Cargo OD' && dims.id_h > 0)
            ? (dims.id_h * scale)
            : Math.max(10 * scale, (dims.od_h * scale) - lH - rH - deckThk - lidThk);

        var H = lH + rH + deckThk + wallH + lidThk;
        var L = Math.max(dims.od_l * scale, (dims.id_l + 2 * dims.actualWallThkL) * scale);
        var W = Math.max(dims.od_w * scale, (dims.id_w + 2 * dims.actualWallThkW) * scale);

        // Exploded view offsets
        var exp = (this.explodedPct / 100);
        var expY_lid = exp * (H * 0.5);
        var expZ_front = exp * (W * 0.6);
        var expZ_back = -exp * (W * 0.6);
        var expX_left = -exp * (L * 0.6);
        var expX_right = exp * (L * 0.6);
        var expY_cargo = exp * (H * 0.35);

        // Materials setup according to renderMode
        var timberMat, deckMat, plyMat, framingMat, cargoMat, edgeMat, plasticDeckMat, strapMat, buckleMat;

        if (this.renderMode === 'blueprint') {
            timberMat = new THREE.MeshBasicMaterial({ color: 0x0284c7, wireframe: true });
            deckMat = new THREE.MeshBasicMaterial({ color: 0x38bdf8, wireframe: true });
            plyMat = new THREE.MeshBasicMaterial({ color: 0x1e293b, transparent: true, opacity: 0.2 });
            framingMat = new THREE.MeshBasicMaterial({ color: 0x0ea5e9, wireframe: true });
            cargoMat = new THREE.MeshBasicMaterial({ color: 0xf59e0b, wireframe: true });
            plasticDeckMat = new THREE.MeshBasicMaterial({ color: 0x2563eb, wireframe: true });
            strapMat = new THREE.MeshBasicMaterial({ color: 0xf97316, wireframe: true });
            buckleMat = new THREE.MeshBasicMaterial({ color: 0x94a3b8, wireframe: true });
            edgeMat = new THREE.LineBasicMaterial({ color: 0x38bdf8 });
        } else if (this.renderMode === 'xray') {
            timberMat = new THREE.MeshLambertMaterial({ color: 0xd97706, transparent: true, opacity: 0.5 });
            deckMat = new THREE.MeshLambertMaterial({ color: 0xf59e0b, transparent: true, opacity: 0.45 });
            plyMat = new THREE.MeshLambertMaterial({ color: 0xfde68a, transparent: true, opacity: 0.25 });
            framingMat = new THREE.MeshLambertMaterial({ color: 0xb45309, transparent: true, opacity: 0.6 });
            cargoMat = new THREE.MeshLambertMaterial({ color: 0x0284c7, transparent: true, opacity: 0.75 });
            plasticDeckMat = new THREE.MeshLambertMaterial({ color: 0x1d4ed8, transparent: true, opacity: 0.5 });
            strapMat = new THREE.MeshLambertMaterial({ color: 0xf97316, transparent: true, opacity: 0.8 });
            buckleMat = new THREE.MeshLambertMaterial({ color: 0x64748b, transparent: true, opacity: 0.8 });
            edgeMat = new THREE.LineBasicMaterial({ color: 0x1e293b });
        } else {
            // Textured timber
            timberMat = new THREE.MeshLambertMaterial({ color: 0xd97706 }); // Warm oak timber
            deckMat = new THREE.MeshLambertMaterial({ color: 0xf59e0b });
            plyMat = new THREE.MeshLambertMaterial({ color: 0xfef3c7, transparent: true, opacity: 0.85 }); // Plywood
            framingMat = new THREE.MeshLambertMaterial({ color: 0xb45309 });
            cargoMat = (dims.reqCategory === 'pallet' || dims.reqCategory === 'bundling')
                ? new THREE.MeshLambertMaterial({ color: 0x0284c7, transparent: true, opacity: 0.82 })
                : new THREE.MeshLambertMaterial({ color: 0x0284c7, transparent: true, opacity: 0.45 });
            plasticDeckMat = new THREE.MeshLambertMaterial({ color: 0x1e40af }); // High-density poly blue
            strapMat = new THREE.MeshLambertMaterial({ color: 0xea580c }); // High-vis orange strap
            buckleMat = new THREE.MeshLambertMaterial({ color: 0x475569 }); // Metallic buckle
            edgeMat = new THREE.LineBasicMaterial({ color: 0x78350f });
        }

        function createMeshWithEdges(geom, mat) {
            var mesh = new THREE.Mesh(geom, mat);
            if (self.renderMode !== 'blueprint') {
                var edges = new THREE.EdgesGeometry(geom);
                var line = new THREE.LineSegments(edges, edgeMat);
                mesh.add(line);
            }
            return mesh;
        }

        // 1. Lifting Runners (Transverse across Width, resting on ground at Y = 0)
        var liftInset = Math.min(L * 0.22, Math.max(lW * 1.5, L * 0.12));
        var liftPositionsX = [];
        if (dims.liftNos === 3) {
            liftPositionsX = [-L / 2 + liftInset + lW / 2, 0, L / 2 - liftInset - lW / 2];
        } else {
            liftPositionsX = [-L / 2 + liftInset + lW / 2, L / 2 - liftInset - lW / 2];
        }
        for (var k = 0; k < liftPositionsX.length; k++) {
            var lx = liftPositionsX[k];
            var liftGeom = new THREE.BoxGeometry(lW, lH, W);
            var liftMesh = createMeshWithEdges(liftGeom, timberMat);
            liftMesh.position.set(lx, lH / 2, 0);
            this.boxGroup.add(liftMesh);
        }

        // 2. Base Runners (Longitudinal along Length, resting on top of Lifting Runners)
        var runnerSpacing = (W - rW) / (dims.runnerCount - 1);
        for (var i = 0; i < dims.runnerCount; i++) {
            var rZ = -W / 2 + rW / 2 + i * runnerSpacing;
            var rGeom = new THREE.BoxGeometry(L, rH, rW);
            var rMesh = createMeshWithEdges(rGeom, timberMat);
            rMesh.position.set(0, lH + rH / 2, rZ);
            this.boxGroup.add(rMesh);
        }

        // 3. Bottom Deck / Floor (Across Width, on top of Base Runners)
        var deckY = lH + rH + deckThk / 2;
        if (dims.isPlasticPallet) {
            var pDeckGeom = new THREE.BoxGeometry(L, deckThk, W);
            var pDeckMesh = createMeshWithEdges(pDeckGeom, plasticDeckMat);
            pDeckMesh.position.set(0, deckY, 0);
            this.boxGroup.add(pDeckMesh);
        } else if (dims.isPallet || dims.isSkid) {
            if (dims.isPlywoodPallet || dims.isSkid) {
                var plyDeckGeom = new THREE.BoxGeometry(L, deckThk, W);
                var plyDeckMesh = createMeshWithEdges(plyDeckGeom, plyMat);
                plyDeckMesh.position.set(0, deckY, 0);
                this.boxGroup.add(plyDeckMesh);
            } else {
                // Timber Spaced Deck Planks for Pallet
                var numPlanks = Math.max(5, Math.min(11, Math.round(L / (12 * scale))));
                var totalGapL = L * 0.18;
                var plankW = (L - totalGapL) / numPlanks;
                var plankGap = totalGapL / (numPlanks - 1);
                for (var p = 0; p < numPlanks; p++) {
                    var px = -L / 2 + plankW / 2 + p * (plankW + plankGap);
                    var plankGeom = new THREE.BoxGeometry(plankW, deckThk, W);
                    var plankMesh = createMeshWithEdges(plankGeom, deckMat);
                    plankMesh.position.set(px, deckY, 0);
                    this.boxGroup.add(plankMesh);
                }
            }
        } else {
            // Box, Crate, Bundling
            var deckGeom = new THREE.BoxGeometry(L, deckThk, W);
            var deckMesh = createMeshWithEdges(deckGeom, deckMat);
            deckMesh.position.set(0, deckY, 0);
            this.boxGroup.add(deckMesh);
        }

        // 4. Cargo Block
        var cL = dims.cargo_l * scale;
        var cW = dims.cargo_w * scale;
        var cH = dims.cargo_h * scale;
        if (cL > 0 && cW > 0 && cH > 0) {
            var cargoGeom = new THREE.BoxGeometry(cL, cH, cW);
            var cargoMesh = new THREE.Mesh(cargoGeom, cargoMat);
            if (self.renderMode !== 'blueprint') {
                var cargoEdges = new THREE.EdgesGeometry(cargoGeom);
                var cargoLine = new THREE.LineSegments(cargoEdges, new THREE.LineBasicMaterial({ color: 0x0369a1 }));
                cargoMesh.add(cargoLine);
            }
            cargoMesh.position.set(0, deckY + deckThk / 2 + cH / 2 + expY_cargo, 0);
            this.boxGroup.add(cargoMesh);
        }

        // 5. SUPERSTRUCTURE BASED ON REQUIREMENT TYPE
        var wallBaseY = lH + rH + deckThk;
        var wallY = wallBaseY + wallH / 2;
        var postSizeL = Math.max(wallThkL, 3.5 * scale);
        var postSizeW = Math.max(wallThkW, 3.5 * scale);

        if (dims.reqCategory === 'pallet') {
            // PALLET & SKIDS: OPEN PLATFORM, NO WALLS, NO LID
            // Cargo is secured openly on top of pallet deck.
        } else if (dims.reqCategory === 'bundling' || dims.reqCategory === 'lashing' || dims.reqCategory === 'dunnage') {
            // BUNDLING & LASHING: Skid base with high-tension strapping bands and dunnage chocks
            if (cL > 0 && cW > 0) {
                var chockL = Math.max(4 * scale, 5);
                var chockH = Math.max(3 * scale, 4);
                var chockW = Math.min(cW * 0.85, W * 0.8);
                var chockY = deckY + deckThk / 2 + chockH / 2;
                // Front and rear dunnage wedges
                var fChock = createMeshWithEdges(new THREE.BoxGeometry(chockL, chockH, chockW), framingMat);
                fChock.position.set(cL / 2 + chockL / 2 + 1, chockY, 0);
                this.boxGroup.add(fChock);

                var rChock = createMeshWithEdges(new THREE.BoxGeometry(chockL, chockH, chockW), framingMat);
                rChock.position.set(-cL / 2 - chockL / 2 - 1, chockY, 0);
                this.boxGroup.add(rChock);
            }

            // High-tension Strapping Bands wrapped over cargo down to pallet base
            if (cL > 0 && cW > 0 && cH > 0) {
                var strapW = Math.max(2.2, 2.8 * scale);
                var strapThk = 0.8;
                var strapNos = (cL > 60 * scale) ? 3 : 2;
                var strapSpacingX = (cL * 0.65) / (strapNos - 1);
                for (var st = 0; st < strapNos; st++) {
                    var stX = -cL * 0.325 + st * strapSpacingX;
                    var strapTopY = deckY + deckThk / 2 + cH + expY_cargo + strapThk / 2;
                    var strapH = cH + expY_cargo;

                    // Top strap over cargo
                    var topStrap = createMeshWithEdges(new THREE.BoxGeometry(strapW, strapThk, cW + 1.5), strapMat);
                    topStrap.position.set(stX, strapTopY, 0);
                    this.boxGroup.add(topStrap);

                    // Vertical straps on both sides down to runners
                    var leftVStrap = createMeshWithEdges(new THREE.BoxGeometry(strapW, strapH, strapThk), strapMat);
                    leftVStrap.position.set(stX, deckY + deckThk / 2 + strapH / 2, -cW / 2 - strapThk / 2);
                    this.boxGroup.add(leftVStrap);

                    var rightVStrap = createMeshWithEdges(new THREE.BoxGeometry(strapW, strapH, strapThk), strapMat);
                    rightVStrap.position.set(stX, deckY + deckThk / 2 + strapH / 2, cW / 2 + strapThk / 2);
                    this.boxGroup.add(rightVStrap);

                    // Ratchet Buckle on front side
                    var buckleMesh = createMeshWithEdges(new THREE.BoxGeometry(strapW * 1.6, strapW * 1.8, strapW * 1.2), buckleMat);
                    buckleMesh.position.set(stX, deckY + deckThk / 2 + strapH * 0.6, cW / 2 + strapW * 1.2);
                    this.boxGroup.add(buckleMesh);
                }
            }
        } else if (dims.reqCategory === 'crate') {
            // OPEN SLATTED TIMBER CRATE: Perimeter rails, vertical slats with ventilation gaps, diagonal X-braces
            // Corner Posts
            var cornerOffsets = [
                [-L / 2 + postSizeL / 2 + expX_left, -W / 2 + postSizeW / 2 + expZ_back],
                [L / 2 - postSizeL / 2 + expX_right, -W / 2 + postSizeW / 2 + expZ_back],
                [-L / 2 + postSizeL / 2 + expX_left, W / 2 - postSizeW / 2 + expZ_front],
                [L / 2 - postSizeL / 2 + expX_right, W / 2 - postSizeW / 2 + expZ_front]
            ];
            cornerOffsets.forEach(function (pt) {
                var postGeom = new THREE.BoxGeometry(postSizeL, wallH, postSizeW);
                var postMesh = createMeshWithEdges(postGeom, framingMat);
                postMesh.position.set(pt[0], wallY, pt[1]);
                self.boxGroup.add(postMesh);
            });

            var railThkH = Math.max(2.5, 3.0 * scale);

            // Front & Back Perimeter Rails (Girts)
            var fBotRail = createMeshWithEdges(new THREE.BoxGeometry(L, railThkH, wallThkW), framingMat);
            fBotRail.position.set(0, wallBaseY + railThkH / 2, W / 2 - wallThkW / 2 + expZ_front);
            this.boxGroup.add(fBotRail);

            var fTopRail = createMeshWithEdges(new THREE.BoxGeometry(L, railThkH, wallThkW), framingMat);
            fTopRail.position.set(0, wallBaseY + wallH - railThkH / 2, W / 2 - wallThkW / 2 + expZ_front);
            this.boxGroup.add(fTopRail);

            var bBotRail = createMeshWithEdges(new THREE.BoxGeometry(L, railThkH, wallThkW), framingMat);
            bBotRail.position.set(0, wallBaseY + railThkH / 2, -W / 2 + wallThkW / 2 + expZ_back);
            this.boxGroup.add(bBotRail);

            var bTopRail = createMeshWithEdges(new THREE.BoxGeometry(L, railThkH, wallThkW), framingMat);
            bTopRail.position.set(0, wallBaseY + wallH - railThkH / 2, -W / 2 + wallThkW / 2 + expZ_back);
            this.boxGroup.add(bTopRail);

            // Front & Back Vertical Slats with open air gaps
            var numWallSlatsL = Math.max(2, Math.min(6, Math.round(L / (26 * scale))));
            var slatSpacingL = (L - postSizeL * 2) / (numWallSlatsL + 1);
            var slatWidthL = Math.max(wallThkL * 1.5, 3.2 * scale);
            for (var s = 1; s <= numWallSlatsL; s++) {
                var sx = -L / 2 + postSizeL + s * slatSpacingL;
                var slatGeom = new THREE.BoxGeometry(slatWidthL, wallH - 2 * railThkH, wallThkW * 0.85);

                var fSlat = createMeshWithEdges(slatGeom, timberMat);
                fSlat.position.set(sx, wallY, W / 2 - wallThkW / 2 + expZ_front);
                this.boxGroup.add(fSlat);

                var bSlat = createMeshWithEdges(slatGeom, timberMat);
                bSlat.position.set(sx, wallY, -W / 2 + wallThkW / 2 + expZ_back);
                this.boxGroup.add(bSlat);
            }

            // Diagonal Cross-Braces (X-Bracing) on Front and Back
            var braceSpanX = L - 2 * postSizeL;
            var braceSpanY = wallH - 2 * railThkH;
            var braceLen = Math.hypot(braceSpanX, braceSpanY);
            var braceAngle = Math.atan2(braceSpanY, braceSpanX);
            var braceGeom = new THREE.BoxGeometry(braceLen, Math.max(2.0, 2.5 * scale), wallThkW * 0.75);

            var fD1 = createMeshWithEdges(braceGeom, timberMat);
            fD1.rotation.z = braceAngle;
            fD1.position.set(0, wallY, W / 2 - wallThkW / 2 + expZ_front);
            this.boxGroup.add(fD1);

            var fD2 = createMeshWithEdges(braceGeom, timberMat);
            fD2.rotation.z = -braceAngle;
            fD2.position.set(0, wallY, W / 2 - wallThkW / 2 + expZ_front);
            this.boxGroup.add(fD2);

            var bD1 = createMeshWithEdges(braceGeom, timberMat);
            bD1.rotation.z = braceAngle;
            bD1.position.set(0, wallY, -W / 2 + wallThkW / 2 + expZ_back);
            this.boxGroup.add(bD1);

            var bD2 = createMeshWithEdges(braceGeom, timberMat);
            bD2.rotation.z = -braceAngle;
            bD2.position.set(0, wallY, -W / 2 + wallThkW / 2 + expZ_back);
            this.boxGroup.add(bD2);

            // End Walls (-X, +X) Framing & Slats
            var endWallW = Math.max(5 * scale, W - 2 * wallThkW);
            var lBotRail = createMeshWithEdges(new THREE.BoxGeometry(wallThkL, railThkH, endWallW), framingMat);
            lBotRail.position.set(-L / 2 + wallThkL / 2 + expX_left, wallBaseY + railThkH / 2, 0);
            this.boxGroup.add(lBotRail);

            var lTopRail = createMeshWithEdges(new THREE.BoxGeometry(wallThkL, railThkH, endWallW), framingMat);
            lTopRail.position.set(-L / 2 + wallThkL / 2 + expX_left, wallBaseY + wallH - railThkH / 2, 0);
            this.boxGroup.add(lTopRail);

            var rBotRail = createMeshWithEdges(new THREE.BoxGeometry(wallThkL, railThkH, endWallW), framingMat);
            rBotRail.position.set(L / 2 - wallThkL / 2 + expX_right, wallBaseY + railThkH / 2, 0);
            this.boxGroup.add(rBotRail);

            var rTopRail = createMeshWithEdges(new THREE.BoxGeometry(wallThkL, railThkH, endWallW), framingMat);
            rTopRail.position.set(L / 2 - wallThkL / 2 + expX_right, wallBaseY + wallH - railThkH / 2, 0);
            this.boxGroup.add(rTopRail);

            // End wall vertical slats
            var numEndSlats = Math.max(1, Math.min(4, Math.round(W / (30 * scale))));
            var endSlatSpacing = endWallW / (numEndSlats + 1);
            for (var es = 1; es <= numEndSlats; es++) {
                var ez = -endWallW / 2 + es * endSlatSpacing;
                var endSlatGeom = new THREE.BoxGeometry(wallThkL * 0.85, wallH - 2 * railThkH, slatWidthL);

                var lSlat = createMeshWithEdges(endSlatGeom, timberMat);
                lSlat.position.set(-L / 2 + wallThkL / 2 + expX_left, wallY, ez);
                this.boxGroup.add(lSlat);

                var rSlat = createMeshWithEdges(endSlatGeom, timberMat);
                rSlat.position.set(L / 2 - wallThkL / 2 + expX_right, wallY, ez);
                this.boxGroup.add(rSlat);
            }

            // Open Slatted Top Lid
            var lidY = wallBaseY + wallH + lidThk / 2 + expY_lid;
            var numLidPlanks = Math.max(4, Math.min(9, Math.round(L / (16 * scale))));
            var lidPlankW = (L * 0.75) / numLidPlanks;
            var lidPlankGap = (L * 0.25) / (numLidPlanks - 1);
            for (var lp = 0; lp < numLidPlanks; lp++) {
                var lpx = -L / 2 + lidPlankW / 2 + lp * (lidPlankW + lidPlankGap);
                var lidPlankGeom = new THREE.BoxGeometry(lidPlankW, lidThk, W);
                var lidPlankMesh = createMeshWithEdges(lidPlankGeom, timberMat);
                lidPlankMesh.position.set(lpx, lidY, 0);
                this.boxGroup.add(lidPlankMesh);
            }
        } else {
            // STANDARD FULLY ENCLOSED BOX (Wooden Box, Plywood Box, Full Plywood Box)
            // Front Wall (+Z)
            var frontWallGeom = new THREE.BoxGeometry(L, wallH, wallThkW);
            var frontWall = createMeshWithEdges(frontWallGeom, plyMat);
            frontWall.position.set(0, wallY, W / 2 - wallThkW / 2 + expZ_front);
            this.boxGroup.add(frontWall);

            // Back Wall (-Z)
            var backWallGeom = new THREE.BoxGeometry(L, wallH, wallThkW);
            var backWall = createMeshWithEdges(backWallGeom, plyMat);
            backWall.position.set(0, wallY, -W / 2 + wallThkW / 2 + expZ_back);
            this.boxGroup.add(backWall);

            // Left End Wall (-X)
            var endWallW = Math.max(5 * scale, W - 2 * wallThkW);
            var leftWallGeom = new THREE.BoxGeometry(wallThkL, wallH, endWallW);
            var leftWall = createMeshWithEdges(leftWallGeom, plyMat);
            leftWall.position.set(-L / 2 + wallThkL / 2 + expX_left, wallY, 0);
            this.boxGroup.add(leftWall);

            // Right End Wall (+X)
            var rightWallGeom = new THREE.BoxGeometry(wallThkL, wallH, endWallW);
            var rightWall = createMeshWithEdges(rightWallGeom, plyMat);
            rightWall.position.set(L / 2 - wallThkL / 2 + expX_right, wallY, 0);
            this.boxGroup.add(rightWall);

            // Top Lid / Cover (+Y)
            var lidGeom = new THREE.BoxGeometry(L, lidThk, W);
            var lidMesh = createMeshWithEdges(lidGeom, plyMat);
            lidMesh.position.set(0, wallBaseY + wallH + lidThk / 2 + expY_lid, 0);
            this.boxGroup.add(lidMesh);

            // Corner Battens Framing (Vertical Posts)
            var cornerOffsets = [
                [-L / 2 + postSizeL / 2 + expX_left, -W / 2 + postSizeW / 2 + expZ_back],
                [L / 2 - postSizeL / 2 + expX_right, -W / 2 + postSizeW / 2 + expZ_back],
                [-L / 2 + postSizeL / 2 + expX_left, W / 2 - postSizeW / 2 + expZ_front],
                [L / 2 - postSizeL / 2 + expX_right, W / 2 - postSizeW / 2 + expZ_front]
            ];
            cornerOffsets.forEach(function (pt) {
                var postGeom = new THREE.BoxGeometry(postSizeL, wallH, postSizeW);
                var postMesh = createMeshWithEdges(postGeom, framingMat);
                postMesh.position.set(pt[0], wallY, pt[1]);
                self.boxGroup.add(postMesh);
            });
        }

        // Center Box vertically at origin
        this.boxGroup.position.y = 0;

        // Auto-frame camera if user has not manually orbited/zoomed yet
        if (!this.hasUserInteracted && dims.hasInputDims) {
            this.setCameraPreset('iso');
        }
    };

    BoxCADInstance.prototype.generate2DSVG = function (mode, dims, svgW, svgH, isPrint) {
        var bgColor = isPrint ? '#ffffff' : '#090d16';
        var gridStroke = isPrint ? '#f1f5f9' : '#1e293b';
        var titleColor = isPrint ? '#0f172a' : '#f8fafc';
        var dimColor = isPrint ? '#0284c7' : '#38bdf8';
        var leaderColor = isPrint ? '#94a3b8' : '#475569';
        var runnerFill = '#d97706';
        var runnerStroke = '#78350f';
        var wallFill = isPrint ? '#fef9c3' : '#fef3c7';
        var wallStroke = isPrint ? '#64748b' : '#e2e8f0';

        var svg = `<svg width="100%" height="100%" viewBox="0 0 ${svgW} ${svgH}" xmlns="http://www.w3.org/2000/svg" style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;">`;
        svg += `<defs>
            <marker id="arrow_${isPrint ? 'p' : 'u'}" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M 0 0 L 10 5 L 0 10 z" fill="${dimColor}"/>
            </marker>
            <pattern id="grid_${isPrint ? 'p' : 'u'}" width="20" height="20" patternUnits="userSpaceOnUse">
                <path d="M 20 0 L 0 0 0 20" fill="none" stroke="${gridStroke}" stroke-width="0.8"/>
            </pattern>
        </defs>`;
        svg += `<rect width="100%" height="100%" fill="${bgColor}"/>`;
        svg += `<rect width="100%" height="100%" fill="url(#grid_${isPrint ? 'p' : 'u'})"/>`;

        var scale = Math.min((svgW - 140) / (mode === '2d_side' ? dims.od_l : (mode === '2d_top' ? dims.od_l : dims.od_w)), (svgH - 120) / (mode === '2d_top' ? dims.od_w : dims.od_h));

        var drawDimLine = function (x1, y1, x2, y2, text, offset, isVert) {
            var lineSvg = '';
            var arrowId = `arrow_${isPrint ? 'p' : 'u'}`;
            if (isVert) {
                var lx = x1 + offset;
                lineSvg += `<line x1="${lx}" y1="${y1}" x2="${lx}" y2="${y2}" stroke="${dimColor}" stroke-width="1.5" marker-start="url(#${arrowId})" marker-end="url(#${arrowId})"/>`;
                lineSvg += `<line x1="${x1}" y1="${y1}" x2="${lx + 6}" y2="${y1}" stroke="${leaderColor}" stroke-width="0.8" stroke-dasharray="2,2"/>`;
                lineSvg += `<line x1="${x2}" y1="${y2}" x2="${lx + 6}" y2="${y2}" stroke="${leaderColor}" stroke-width="0.8" stroke-dasharray="2,2"/>`;
                lineSvg += `<text x="${lx + 8}" y="${(y1 + y2) / 2 + 4}" fill="${dimColor}" font-size="10" font-weight="bold">${text}</text>`;
            } else {
                var ly = y1 + offset;
                lineSvg += `<line x1="${x1}" y1="${ly}" x2="${x2}" y2="${ly}" stroke="${dimColor}" stroke-width="1.5" marker-start="url(#${arrowId})" marker-end="url(#${arrowId})"/>`;
                lineSvg += `<line x1="${x1}" y1="${y1}" x2="${x1}" y2="${ly + 6}" stroke="${leaderColor}" stroke-width="0.8" stroke-dasharray="2,2"/>`;
                lineSvg += `<line x1="${x2}" y1="${y2}" x2="${x2}" y2="${ly + 6}" stroke="${leaderColor}" stroke-width="0.8" stroke-dasharray="2,2"/>`;
                lineSvg += `<text x="${(x1 + x2) / 2}" y="${ly - 6}" fill="${dimColor}" font-size="10" font-weight="bold" text-anchor="middle">${text}</text>`;
            }
            return lineSvg;
        };

        if (mode === '2d_top') {
            var boxW_px = dims.od_l * scale;
            var boxH_px = dims.od_w * scale;
            var startX = (svgW - boxW_px) / 2;
            var startY = (svgH - boxH_px) / 2 + 22;

            var topTitle = dims.reqCategory === 'pallet' ? `TOP PLAN: Pallet Deck & Stringer Layout (${dims.reqType || 'Pallet'} - ${dims.bomRuleName})` :
                           (dims.reqCategory === 'crate' ? `TOP PLAN: Open Crate Lid Framing & Base Skids (${dims.reqType || 'Crate'} - ${dims.bomRuleName})` :
                           (dims.reqCategory === 'bundling' || dims.reqCategory === 'dunnage' ? `TOP PLAN: Skid Deck & Strapping Band Layout (${dims.reqType || 'Bundling'} - ${dims.bomRuleName})` :
                           `TOP PLAN: Base Runners & Transverse Lifting Slings (${dims.bomRuleName})`));

            svg += `<text x="${startX}" y="${startY - 32}" fill="${titleColor}" font-size="11" font-weight="bold">${topTitle}</text>`;
            svg += `<rect x="${startX}" y="${startY}" width="${boxW_px}" height="${boxH_px}" fill="${isPrint ? '#f8fafc' : '#0f172a'}" stroke="#64748b" stroke-width="1.5"/>`;

            // Deck planks / plate layout
            if (dims.isPlasticPallet) {
                // Plastic grid texture
                svg += `<rect x="${startX}" y="${startY}" width="${boxW_px}" height="${boxH_px}" fill="#1e40af" fill-opacity="${isPrint ? '0.2' : '0.35'}" stroke="#1d4ed8" stroke-width="1.5"/>`;
                for (var p = 1; p < 6; p++) {
                    svg += `<line x1="${startX + p * (boxW_px / 6)}" y1="${startY}" x2="${startX + p * (boxW_px / 6)}" y2="${startY + boxH_px}" stroke="#3b82f6" stroke-dasharray="3,3" stroke-width="0.8"/>`;
                }
            } else if (dims.reqCategory === 'pallet' && !dims.isPlywoodPallet && !dims.isSkid) {
                // Wooden Pallet Spaced Deck Planks
                var numPlanks2D = Math.max(5, Math.min(10, Math.round(dims.od_l / 16)));
                var gapW2D = 4;
                var plankW2D = (boxW_px - (numPlanks2D - 1) * gapW2D) / numPlanks2D;
                for (var pl = 0; pl < numPlanks2D; pl++) {
                    var plX = startX + pl * (plankW2D + gapW2D);
                    svg += `<rect x="${plX}" y="${startY}" width="${plankW2D}" height="${boxH_px}" fill="${runnerFill}" fill-opacity="${isPrint ? '0.35' : '0.25'}" stroke="${runnerStroke}" stroke-width="1"/>`;
                }
            } else if (dims.reqCategory === 'crate') {
                // Open Crate Slatted Lid
                var numLid2D = Math.max(4, Math.min(9, Math.round(dims.od_l / 20)));
                var lidStep2D = boxW_px / numLid2D;
                for (var lp = 0; lp < numLid2D; lp++) {
                    var lpx = startX + lp * lidStep2D + 2;
                    svg += `<rect x="${lpx}" y="${startY + 4}" width="${lidStep2D - 5}" height="${boxH_px - 8}" fill="${runnerFill}" fill-opacity="${isPrint ? '0.35' : '0.25'}" stroke="${runnerStroke}" stroke-width="1"/>`;
                }
            } else {
                // Deck planks texture for standard box / plywood
                var plankCount = Math.max(4, Math.round(dims.od_l / 15));
                var plankStep = boxW_px / plankCount;
                for (var p = 1; p < plankCount; p++) {
                    svg += `<line x1="${startX + p * plankStep}" y1="${startY}" x2="${startX + p * plankStep}" y2="${startY + boxH_px}" stroke="${isPrint ? '#e2e8f0' : '#1e293b'}" stroke-width="0.8"/>`;
                }
            }

            // Transverse Lifting Runners (Underneath Base Runners)
            var lW_px = Math.max(8, dims.liftW * scale);
            var liftInset_px = Math.min(boxW_px * 0.22, Math.max(lW_px * 1.5, boxW_px * 0.12));
            var liftPositionsX = [];
            if (dims.liftNos === 3) {
                liftPositionsX = [startX + liftInset_px, startX + boxW_px / 2 - lW_px / 2, startX + boxW_px - liftInset_px - lW_px];
            } else {
                liftPositionsX = [startX + liftInset_px, startX + boxW_px - liftInset_px - lW_px];
            }
            for (var k = 0; k < liftPositionsX.length; k++) {
                var lx = liftPositionsX[k];
                svg += `<rect x="${lx}" y="${startY}" width="${lW_px}" height="${boxH_px}" fill="#b45309" fill-opacity="${isPrint ? '0.22' : '0.18'}" stroke="#b45309" stroke-dasharray="4,3" stroke-width="1.5"/>`;
                svg += `<text x="${lx + lW_px / 2}" y="${startY + boxH_px / 2}" fill="#b45309" font-size="8" font-weight="bold" text-anchor="middle" transform="rotate(-90 ${lx + lW_px / 2} ${startY + boxH_px / 2})">LIFTING RUNNER (${dims.liftW_in}"×${dims.liftH_in}") [SLING] #${k + 1}</text>`;
            }

            // Longitudinal Base Runners
            var rH_px = Math.max(6, dims.runnerW * scale);
            var rSpacing_px = (boxH_px - rH_px) / (dims.runnerCount - 1);
            for (var i = 0; i < dims.runnerCount; i++) {
                var ry = startY + i * rSpacing_px;
                svg += `<rect x="${startX}" y="${ry}" width="${boxW_px}" height="${rH_px}" fill="${runnerFill}" fill-opacity="${isPrint ? '0.9' : '0.85'}" stroke="${runnerStroke}" stroke-width="1.5"/>`;
                svg += `<text x="${startX + boxW_px / 2}" y="${ry + rH_px / 2 + 3.5}" fill="#ffffff" font-size="8.5" font-weight="bold" text-anchor="middle">BASE RUNNER #${i + 1} (${dims.baseW_in}" × ${dims.baseH_in}" / ${dims.runnerW} × ${dims.runnerH} cm)</text>`;
            }

            // Cargo outline footprint for Pallet & Bundling in Top view
            if ((dims.reqCategory === 'pallet' || dims.reqCategory === 'bundling') && dims.cargo_l > 0 && dims.cargo_w > 0) {
                var cW_px2D = dims.cargo_l * scale;
                var cH_px2D = dims.cargo_w * scale;
                var cX2D = startX + (boxW_px - cW_px2D) / 2;
                var cY2D = startY + (boxH_px - cH_px2D) / 2;
                svg += `<rect x="${cX2D}" y="${cY2D}" width="${cW_px2D}" height="${cH_px2D}" fill="#0284c7" fill-opacity="0.18" stroke="#0284c7" stroke-dasharray="4,3" stroke-width="1.5"/>`;
                svg += `<text x="${cX2D + cW_px2D / 2}" y="${cY2D + cH_px2D / 2 + 3}" fill="#0284c7" font-size="9" font-weight="bold" text-anchor="middle">CARGO FOOTPRINT (${dims.cargo_l} × ${dims.cargo_w} cm)</text>`;
            }

            var lenText = dims.uom === 'cm' ? `Length OD: ${dims.od_l} cm` : `Length OD: ${dims.user_od_l} ${dims.uom} (${dims.od_l} cm)`;
            var widText = dims.uom === 'cm' ? `Width OD: ${dims.od_w} cm` : `Width OD: ${dims.user_od_w} ${dims.uom} (${dims.od_w} cm)`;
            svg += drawDimLine(startX, startY, startX + boxW_px, startY, lenText, -14, false);
            svg += drawDimLine(startX + boxW_px, startY, startX + boxW_px, startY + boxH_px, widText, 20, true);

            var pitch_cm = dims.runnerCount > 1 ? (dims.od_w / (dims.runnerCount - 1)).toFixed(1) : dims.od_w;
            var pitch_user = dims.uom === 'cm' ? `~${pitch_cm} cm` : `~${(pitch_cm / dims.toCmFactor).toFixed(1)} ${dims.uom} (${pitch_cm} cm)`;
            svg += `<text x="${startX}" y="${startY + boxH_px + 22}" fill="${isPrint ? '#b45309' : '#f59e0b'}" font-size="9" font-weight="bold">Base: ${dims.runnerCount} Nos (${dims.baseW_in}"×${dims.baseH_in}") @ ${pitch_user} Pitch | Lifting: ${dims.liftNos} Nos (${dims.liftW_in}"×${dims.liftH_in}") | Deck: ${dims.deckThk_cm} cm</text>`;
        } else if (mode === '2d_front') {
            var boxW_px = dims.od_w * scale;
            var boxH_px = dims.od_h * scale;
            var startX = (svgW - boxW_px) / 2;
            var startY = (svgH - boxH_px) / 2 + 22;

            var lH_px = Math.max(6, dims.liftH * scale);
            var rH_px = Math.max(8, dims.runnerH * scale);
            var deckThk_px = Math.max(3, dims.deckThk_cm * scale);

            var frontTitle = dims.reqCategory === 'pallet' ? `FRONT ELEVATION: Pallet Base, Fork Pockets & Cargo (${dims.reqType || 'Pallet'})` :
                             (dims.reqCategory === 'crate' ? `FRONT ELEVATION: Open Slatted Crate Framework & Diagonal Bracing` :
                             (dims.reqCategory === 'bundling' || dims.reqCategory === 'dunnage' ? `FRONT ELEVATION: Bundled Cargo, Skid Platform & Tension Strapping` :
                             `FRONT ELEVATION: Width × Height, Base Skids & Fork Entry`));

            svg += `<text x="${startX}" y="${startY - 32}" fill="${titleColor}" font-size="11" font-weight="bold">${frontTitle}</text>`;

            // 1. Transverse Lifting Runner Beam at Ground
            var liftY = startY + boxH_px - lH_px;
            svg += `<rect x="${startX}" y="${liftY}" width="${boxW_px}" height="${lH_px}" fill="#b45309" stroke="#78350f" stroke-width="1.5"/>`;
            svg += `<text x="${startX + boxW_px / 2}" y="${liftY + lH_px / 2 + 3.5}" fill="#ffffff" font-size="8.5" font-weight="bold" text-anchor="middle">TRANSVERSE LIFTING RUNNER (${dims.liftW_in}" × ${dims.liftH_in}" / ${dims.liftW} × ${dims.liftH} cm)</text>`;

            // 2. Base Runner Cross-Sections on top of Lifting Runner
            var rW_px = Math.max(6, dims.runnerW * scale);
            var rSpacing_px = (boxW_px - rW_px) / (dims.runnerCount - 1);
            var runnerY = liftY - rH_px;
            for (var i = 0; i < dims.runnerCount; i++) {
                var rx = startX + i * rSpacing_px;
                svg += `<rect x="${rx}" y="${runnerY}" width="${rW_px}" height="${rH_px}" fill="${runnerFill}" stroke="${runnerStroke}" stroke-width="1.5"/>`;
            }

            // Fork Entry Pocket Indicator between outer base runners
            if (dims.runnerCount > 1) {
                var forkPocketW = rSpacing_px - rW_px;
                if (forkPocketW > 12) {
                    svg += `<rect x="${startX + rW_px}" y="${runnerY + 2}" width="${forkPocketW}" height="${rH_px - 4}" fill="${dimColor}" fill-opacity="0.12" stroke="${dimColor}" stroke-dasharray="3,3"/>`;
                    svg += `<text x="${startX + rW_px + forkPocketW / 2}" y="${runnerY + rH_px / 2 + 3}" fill="${dimColor}" font-size="8" font-weight="bold" text-anchor="middle">FORK ENTRY</text>`;
                }
            }

            // 3. Bottom Deck Board Plate
            var deckY = runnerY - deckThk_px;
            svg += `<rect x="${startX}" y="${deckY}" width="${boxW_px}" height="${deckThk_px}" fill="#f59e0b" stroke="#b45309" stroke-width="1"/>`;

            // 4. SUPERSTRUCTURE ELEVATION BASED ON REQUIREMENT TYPE
            var wallH_px = Math.max(10, deckY - startY);

            if (dims.reqCategory === 'pallet') {
                // PALLET: CARGO SITS PROUDLY ON OPEN DECK (NO WALLS, NO LID)
                var cargoW_px = (dims.cargo_w > 0 ? dims.cargo_w : dims.od_w * 0.88) * scale;
                var cargoH_px = Math.max(15, deckY - startY);
                var cargoX = startX + (boxW_px - cargoW_px) / 2;
                var cargoY = deckY - cargoH_px;

                svg += `<rect x="${cargoX}" y="${cargoY}" width="${cargoW_px}" height="${cargoH_px}" fill="#0284c7" fill-opacity="${isPrint ? '0.22' : '0.25'}" stroke="#0284c7" stroke-width="1.8"/>`;
                svg += `<line x1="${cargoX}" y1="${cargoY}" x2="${cargoX + cargoW_px}" y2="${cargoY + cargoH_px}" stroke="#0284c7" stroke-width="0.8" stroke-dasharray="3,3"/>`;
                svg += `<line x1="${cargoX + cargoW_px}" y1="${cargoY}" x2="${cargoX}" y2="${cargoY + cargoH_px}" stroke="#0284c7" stroke-width="0.8" stroke-dasharray="3,3"/>`;
                svg += `<text x="${cargoX + cargoW_px / 2}" y="${cargoY + cargoH_px / 2 + 4}" fill="#0284c7" font-size="10" font-weight="bold" text-anchor="middle">CARGO PAYLOAD ON PALLET DECK</text>`;
                svg += `<text x="${cargoX + cargoW_px / 2}" y="${cargoY + 16}" fill="#0284c7" font-size="8.5" text-anchor="middle">OPEN PLATFORM - NO BOX ENCLOSURE</text>`;
            } else if (dims.reqCategory === 'bundling' || dims.reqCategory === 'lashing' || dims.reqCategory === 'dunnage') {
                // BUNDLING: Cargo on base with strapping bands & ratchet tensioners
                var cargoW_px = (dims.cargo_w > 0 ? dims.cargo_w : dims.od_w * 0.88) * scale;
                var cargoH_px = Math.max(15, deckY - startY);
                var cargoX = startX + (boxW_px - cargoW_px) / 2;
                var cargoY = deckY - cargoH_px;

                svg += `<rect x="${cargoX}" y="${cargoY}" width="${cargoW_px}" height="${cargoH_px}" fill="#0284c7" fill-opacity="${isPrint ? '0.22' : '0.25'}" stroke="#0284c7" stroke-width="1.8"/>`;
                svg += `<text x="${cargoX + cargoW_px / 2}" y="${cargoY + cargoH_px / 2 + 4}" fill="#0284c7" font-size="10" font-weight="bold" text-anchor="middle">BUNDLED CARGO PAYLOAD</text>`;

                // High-tension Strapping Bands across front
                var strapY = cargoY + cargoH_px * 0.45;
                svg += `<rect x="${cargoX}" y="${strapY}" width="${cargoW_px}" height="6" fill="#ea580c" stroke="#c2410c" stroke-width="1"/>`;
                svg += `<rect x="${cargoX + cargoW_px * 0.7}" y="${strapY - 4}" width="14" height="14" fill="#475569" stroke="#1e293b" stroke-width="1"/>`;
                svg += `<text x="${cargoX + cargoW_px * 0.7 + 7}" y="${strapY + 6}" fill="#ffffff" font-size="7" font-weight="bold" text-anchor="middle">R</text>`;

                // Dunnage Chocks at base
                svg += `<polygon points="${cargoX - 10},${deckY} ${cargoX},${deckY - 10} ${cargoX},${deckY}" fill="#b45309" stroke="#78350f" stroke-width="1"/>`;
                svg += `<polygon points="${cargoX + cargoW_px},${deckY - 10} ${cargoX + cargoW_px + 10},${deckY} ${cargoX + cargoW_px},${deckY}" fill="#b45309" stroke="#78350f" stroke-width="1"/>`;
            } else if (dims.reqCategory === 'crate') {
                // OPEN SLATTED TIMBER CRATE: Perimeter rails, vertical slats, diagonal X-bracing
                // Internal cargo silhouette
                var cW_px = (dims.cargo_w > 0 ? dims.cargo_w : dims.od_w * 0.85) * scale;
                var cH_px = Math.max(12, wallH_px * 0.88);
                var cX = startX + (boxW_px - cW_px) / 2;
                var cY = deckY - cH_px;
                svg += `<rect x="${cX}" y="${cY}" width="${cW_px}" height="${cH_px}" fill="#0284c7" fill-opacity="${isPrint ? '0.14' : '0.12'}" stroke="#0284c7" stroke-dasharray="3,3" stroke-width="1"/>`;
                svg += `<text x="${cX + cW_px / 2}" y="${cY + cH_px / 2 + 3}" fill="#0284c7" font-size="8.5" text-anchor="middle">INTERNAL CARGO (VISIBLE)</text>`;

                // Top & Bottom Horizontal Rails
                var railH = Math.max(6, 4 * scale);
                svg += `<rect x="${startX}" y="${startY}" width="${boxW_px}" height="${railH}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;
                svg += `<rect x="${startX}" y="${deckY - railH}" width="${boxW_px}" height="${railH}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;

                // Corner Posts
                var postW = Math.max(8, 5 * scale);
                svg += `<rect x="${startX}" y="${startY}" width="${postW}" height="${wallH_px}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;
                svg += `<rect x="${startX + boxW_px - postW}" y="${startY}" width="${postW}" height="${wallH_px}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;

                // Diagonal Timber X-Braces
                svg += `<line x1="${startX + postW}" y1="${startY + railH}" x2="${startX + boxW_px - postW}" y2="${deckY - railH}" stroke="#b45309" stroke-width="4"/>`;
                svg += `<line x1="${startX + boxW_px - postW}" y1="${startY + railH}" x2="${startX + postW}" y2="${deckY - railH}" stroke="#b45309" stroke-width="4"/>`;

                // Intermediate Vertical Slats with open air gaps
                var numS = Math.max(2, Math.min(4, Math.round(dims.od_w / 35)));
                var slatStep = (boxW_px - 2 * postW) / (numS + 1);
                for (var s = 1; s <= numS; s++) {
                    var sx = startX + postW + s * slatStep - 4;
                    svg += `<rect x="${sx}" y="${startY + railH}" width="8" height="${wallH_px - 2 * railH}" fill="${runnerFill}" fill-opacity="${isPrint ? '0.75' : '0.65'}" stroke="${runnerStroke}" stroke-width="1"/>`;
                }
            } else {
                // BOX: SOLID FRONT WALL PANEL
                svg += `<rect x="${startX}" y="${startY}" width="${boxW_px}" height="${wallH_px}" fill="${wallFill}" fill-opacity="${isPrint ? '0.4' : '0.15'}" stroke="${wallStroke}" stroke-width="1.5"/>`;
                svg += `<line x1="${startX}" y1="${startY}" x2="${startX + boxW_px}" y2="${startY + wallH_px}" stroke="${leaderColor}" stroke-width="0.8" stroke-dasharray="4,4"/>`;
                svg += `<line x1="${startX + boxW_px}" y1="${startY}" x2="${startX}" y2="${startY + wallH_px}" stroke="${leaderColor}" stroke-width="0.8" stroke-dasharray="4,4"/>`;
            }

            var widFrontText = dims.uom === 'cm' ? `Width OD: ${dims.od_w} cm` : `Width OD: ${dims.user_od_w} ${dims.uom} (${dims.od_w} cm)`;
            var hgtFrontText = dims.uom === 'cm' ? `Height OD: ${dims.od_h} cm` : `Height OD: ${dims.user_od_h} ${dims.uom} (${dims.od_h} cm)`;
            svg += drawDimLine(startX, startY, startX + boxW_px, startY, widFrontText, -14, false);
            svg += drawDimLine(startX + boxW_px, startY, startX + boxW_px, startY + boxH_px, hgtFrontText, 20, true);
            svg += drawDimLine(startX, runnerY, startX, startY + boxH_px, `Skid: ${(dims.runnerH + dims.liftH).toFixed(1)}cm`, -25, true);
        } else if (mode === '2d_side') {
            var boxW_px = dims.od_l * scale;
            var boxH_px = dims.od_h * scale;
            var startX = (svgW - boxW_px) / 2;
            var startY = (svgH - boxH_px) / 2 + 22;

            var lH_px = Math.max(6, dims.liftH * scale);
            var rH_px = Math.max(8, dims.runnerH * scale);
            var lW_px = Math.max(8, dims.liftW * scale);
            var deckThk_px = Math.max(3, dims.deckThk_cm * scale);

            var sideTitle = dims.reqCategory === 'pallet' ? `SIDE ELEVATION: Pallet Stringer Length & Cargo Profile (${dims.reqType || 'Pallet'})` :
                            (dims.reqCategory === 'crate' ? `SIDE ELEVATION: Open Slatted Crate Side Framework` :
                            (dims.reqCategory === 'bundling' || dims.reqCategory === 'dunnage' ? `SIDE ELEVATION: Bundled Cargo Side Elevation & Lashings` :
                            `SIDE ELEVATION: Length × Height, Longitudinal Skid & Lifting Points`));

            svg += `<text x="${startX}" y="${startY - 32}" fill="${titleColor}" font-size="11" font-weight="bold">${sideTitle}</text>`;

            // 1. Lifting Runner Cross-Sections Touching Ground
            var liftInset_px = Math.min(boxW_px * 0.22, Math.max(lW_px * 1.5, boxW_px * 0.12));
            var liftPositionsX = [];
            if (dims.liftNos === 3) {
                liftPositionsX = [startX + liftInset_px, startX + boxW_px / 2 - lW_px / 2, startX + boxW_px - liftInset_px - lW_px];
            } else {
                liftPositionsX = [startX + liftInset_px, startX + boxW_px - liftInset_px - lW_px];
            }
            var liftY = startY + boxH_px - lH_px;
            for (var k = 0; k < liftPositionsX.length; k++) {
                var lx = liftPositionsX[k];
                svg += `<rect x="${lx}" y="${liftY}" width="${lW_px}" height="${lH_px}" fill="#b45309" stroke="#78350f" stroke-width="1.5"/>`;
                svg += `<text x="${lx + lW_px / 2}" y="${startY + boxH_px + 14}" fill="#0284c7" font-size="8" font-weight="bold" text-anchor="middle">▲ SLING LIFT</text>`;
            }

            // 2. Solid Longitudinal Base Runner Beam Resting on Lifting Runners
            var runnerY = liftY - rH_px;
            svg += `<rect x="${startX}" y="${runnerY}" width="${boxW_px}" height="${rH_px}" fill="${runnerFill}" stroke="${runnerStroke}" stroke-width="1.5"/>`;
            svg += `<text x="${startX + boxW_px / 2}" y="${runnerY + rH_px / 2 + 3.5}" fill="#ffffff" font-size="8.5" font-weight="bold" text-anchor="middle">SOLID BASE RUNNER BEAM: ${dims.baseW_in}" × ${dims.baseH_in}" (${dims.runnerW} × ${dims.runnerH} cm) - ${dims.od_l} cm LENGTH</text>`;

            // 3. Bottom Deck Board Plate
            var deckY = runnerY - deckThk_px;
            svg += `<rect x="${startX}" y="${deckY}" width="${boxW_px}" height="${deckThk_px}" fill="#f59e0b" stroke="#b45309" stroke-width="1"/>`;

            // 4. SUPERSTRUCTURE ELEVATION BASED ON REQUIREMENT TYPE
            var wallH_px = Math.max(10, deckY - startY);

            if (dims.reqCategory === 'pallet') {
                // PALLET SIDE VIEW: Cargo payload sits on deck plate
                var cargoL_px = (dims.cargo_l > 0 ? dims.cargo_l : dims.od_l * 0.88) * scale;
                var cargoH_px = Math.max(15, deckY - startY);
                var cargoX = startX + (boxW_px - cargoL_px) / 2;
                var cargoY = deckY - cargoH_px;

                svg += `<rect x="${cargoX}" y="${cargoY}" width="${cargoL_px}" height="${cargoH_px}" fill="#0284c7" fill-opacity="${isPrint ? '0.22' : '0.25'}" stroke="#0284c7" stroke-width="1.8"/>`;
                svg += `<text x="${cargoX + cargoL_px / 2}" y="${cargoY + cargoH_px / 2 + 4}" fill="#0284c7" font-size="10" font-weight="bold" text-anchor="middle">CARGO PAYLOAD ON PALLET DECK</text>`;
            } else if (dims.reqCategory === 'bundling' || dims.reqCategory === 'dunnage') {
                // BUNDLING SIDE VIEW: Cargo profile & vertical straps
                var cargoL_px = (dims.cargo_l > 0 ? dims.cargo_l : dims.od_l * 0.88) * scale;
                var cargoH_px = Math.max(15, deckY - startY);
                var cargoX = startX + (boxW_px - cargoL_px) / 2;
                var cargoY = deckY - cargoH_px;

                svg += `<rect x="${cargoX}" y="${cargoY}" width="${cargoL_px}" height="${cargoH_px}" fill="#0284c7" fill-opacity="${isPrint ? '0.22' : '0.25'}" stroke="#0284c7" stroke-width="1.8"/>`;
                svg += `<text x="${cargoX + cargoL_px / 2}" y="${cargoY + cargoH_px / 2 + 4}" fill="#0284c7" font-size="10" font-weight="bold" text-anchor="middle">BUNDLED CARGO PAYLOAD</text>`;

                // Vertical Strapping Bands down to runner
                var strapNos2D = (cargoL_px > 60) ? 3 : 2;
                var strapStep2D = (cargoL_px * 0.7) / (strapNos2D - 1);
                for (var st = 0; st < strapNos2D; st++) {
                    var stX2D = cargoX + cargoL_px * 0.15 + st * strapStep2D;
                    svg += `<rect x="${stX2D}" y="${cargoY}" width="6" height="${cargoH_px + deckThk_px}" fill="#ea580c" stroke="#c2410c" stroke-width="1"/>`;
                }
            } else if (dims.reqCategory === 'crate') {
                // OPEN SLATTED TIMBER CRATE SIDE VIEW
                var cL_px = (dims.cargo_l > 0 ? dims.cargo_l : dims.od_l * 0.85) * scale;
                var cH_px = Math.max(12, wallH_px * 0.88);
                var cX = startX + (boxW_px - cL_px) / 2;
                var cY = deckY - cH_px;
                svg += `<rect x="${cX}" y="${cY}" width="${cL_px}" height="${cH_px}" fill="#0284c7" fill-opacity="${isPrint ? '0.14' : '0.12'}" stroke="#0284c7" stroke-dasharray="3,3" stroke-width="1"/>`;
                svg += `<text x="${cX + cL_px / 2}" y="${cY + cH_px / 2 + 3}" fill="#0284c7" font-size="8.5" text-anchor="middle">INTERNAL CARGO</text>`;

                // Top & Bottom Horizontal Rails
                var railH = Math.max(6, 4 * scale);
                svg += `<rect x="${startX}" y="${startY}" width="${boxW_px}" height="${railH}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;
                svg += `<rect x="${startX}" y="${deckY - railH}" width="${boxW_px}" height="${railH}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;

                // Corner Posts
                var postW = Math.max(8, 5 * scale);
                svg += `<rect x="${startX}" y="${startY}" width="${postW}" height="${wallH_px}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;
                svg += `<rect x="${startX + boxW_px - postW}" y="${startY}" width="${postW}" height="${wallH_px}" fill="#b45309" stroke="#78350f" stroke-width="1.2"/>`;

                // Diagonal Timber X-Braces
                svg += `<line x1="${startX + postW}" y1="${startY + railH}" x2="${startX + boxW_px - postW}" y2="${deckY - railH}" stroke="#b45309" stroke-width="4"/>`;
                svg += `<line x1="${startX + boxW_px - postW}" y1="${startY + railH}" x2="${startX + postW}" y2="${deckY - railH}" stroke="#b45309" stroke-width="4"/>`;

                // Vertical Slats
                var numS = Math.max(3, Math.min(6, Math.round(dims.od_l / 40)));
                var slatStep = (boxW_px - 2 * postW) / (numS + 1);
                for (var s = 1; s <= numS; s++) {
                    var sx = startX + postW + s * slatStep - 4;
                    svg += `<rect x="${sx}" y="${startY + railH}" width="8" height="${wallH_px - 2 * railH}" fill="${runnerFill}" fill-opacity="${isPrint ? '0.75' : '0.65'}" stroke="${runnerStroke}" stroke-width="1"/>`;
                }
            } else {
                // BOX: SIDE WALL PANEL & BATTENS
                svg += `<rect x="${startX}" y="${startY}" width="${boxW_px}" height="${wallH_px}" fill="${wallFill}" fill-opacity="${isPrint ? '0.4' : '0.15'}" stroke="${wallStroke}" stroke-width="1.5"/>`;

                var battenCount = Math.max(3, Math.round(dims.od_l / 60));
                var battenStep = boxW_px / (battenCount - 1);
                for (var b = 0; b < battenCount; b++) {
                    var bx = startX + b * battenStep - (b === 0 ? 0 : (b === battenCount - 1 ? 8 : 4));
                    svg += `<rect x="${bx}" y="${startY}" width="8" height="${wallH_px}" fill="#b45309" fill-opacity="0.85" stroke="#78350f" stroke-width="1"/>`;
                }
            }

            var lenSideText = dims.uom === 'cm' ? `Length OD: ${dims.od_l} cm` : `Length OD: ${dims.user_od_l} ${dims.uom} (${dims.od_l} cm)`;
            var hgtSideText = dims.uom === 'cm' ? `Height OD: ${dims.od_h} cm` : `Height OD: ${dims.user_od_h} ${dims.uom} (${dims.od_h} cm)`;
            svg += drawDimLine(startX, startY, startX + boxW_px, startY, lenSideText, -15, false);
            svg += drawDimLine(startX + boxW_px, startY, startX + boxW_px, startY + boxH_px, hgtSideText, 20, true);
            svg += drawDimLine(startX, runnerY, startX, startY + boxH_px, `Skid: ${(dims.runnerH + dims.liftH).toFixed(1)}cm`, -25, true);
        }

        svg += `</svg>`;
        return svg;
    };

    BoxCADInstance.prototype.render2D = function (mode) {
        var dims = this.getBoxDimensions();
        var svgW = this.svgContainer.clientWidth || 580;
        var svgH = this.svgContainer.clientHeight || 360;
        this.svgContainer.innerHTML = this.generate2DSVG(mode, dims, svgW, svgH, false);
    };

    BoxCADInstance.prototype.exportPDFDrawing = function () {
        var self = this;
        var dims = this.getBoxDimensions();

        if (!dims.hasInputDims) {
            alert('Please enter box dimensions before exporting the CAD drawing.');
            return;
        }

        // Render 3D model to capture WebGL image
        self.renderer.render(self.scene, self.camera);
        var img3D = self.renderer.domElement.toDataURL('image/png');

        // Generate vector SVGs with print theme
        var svgTop = self.generate2DSVG('2d_top', dims, 560, 240, true);
        var svgFront = self.generate2DSVG('2d_front', dims, 560, 240, true);
        var svgSide = self.generate2DSVG('2d_side', dims, 560, 240, true);

        var getTxt = function (sel) {
            if (!sel) return '-';
            var el = document.querySelector(sel);
            if (!el) return '-';
            if (el.tagName === 'SELECT') {
                return (el.options[el.selectedIndex] ? el.options[el.selectedIndex].text : '-').trim();
            }
            return el.value ? el.value.trim() : '-';
        };

        var partCode = getTxt(self.inputs.part_code || 'input[name="cbm_bvm_code"], #id_nad_item, #nad_item_id, input[name="cbm_item_code"], #id_nad_customer_part_code, #nad_customer_part_code');
        var boxName = getTxt(self.inputs.box_name || 'input[name="cbm_item_name"], #id_nad_item, #nad_item');
        var customerName = getTxt(self.inputs.customer || 'select[name="cbm_customer"], #id_na_customer_name');
        var jobWeight = dims.weight > 0 ? (dims.weight + ' KG') : '-';
        var today = new Date().toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
        var docNum = 'BVM-CAD-' + (partCode !== '-' ? partCode : Math.floor(100000 + Math.random() * 900000));

        var printWin = window.open('', '_blank');
        if (!printWin) {
            alert('Pop-up was blocked. Please allow pop-ups for this site to view and export the PDF drawing.');
            return;
        }

        var html = `<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <title>CAD Engineering Drawing - ${partCode !== '-' ? partCode : 'BVM Box'}</title>
    <style>
        @page {
            size: A4 landscape;
            margin: 6mm;
        }
        * {
            box-sizing: border-box;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
        }
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
            margin: 0;
            padding: 8px;
            background: #ffffff;
            color: #0f172a;
            font-size: 11px;
        }
        .action-bar {
            background: #f1f5f9;
            padding: 8px 14px;
            border-radius: 6px;
            margin-bottom: 8px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            border: 1px solid #cbd5e1;
        }
        .btn-print {
            background: #0284c7;
            color: #ffffff;
            border: none;
            padding: 6px 16px;
            font-size: 13px;
            font-weight: 700;
            border-radius: 4px;
            cursor: pointer;
        }
        .btn-print:hover { background: #0369a1; }
        .btn-close {
            background: #64748b;
            color: #ffffff;
            border: none;
            padding: 6px 12px;
            font-size: 12px;
            border-radius: 4px;
            cursor: pointer;
        }
        .sheet-container {
            border: 2px solid #0f172a;
            padding: 8px;
            background: #ffffff;
        }
        .header-table {
            width: 100%;
            border-collapse: collapse;
            border-bottom: 2px solid #0284c7;
            margin-bottom: 6px;
        }
        .company-name {
            font-size: 15px;
            font-weight: 800;
            color: #0369a1;
            letter-spacing: 0.5px;
        }
        .company-sub {
            font-size: 8.5px;
            color: #475569;
            line-height: 1.3;
        }
        .doc-badge {
            background: #0284c7;
            color: #ffffff;
            font-weight: 800;
            font-size: 11px;
            padding: 4px 8px;
            text-align: center;
            border-radius: 3px;
            letter-spacing: 0.5px;
        }
        .spec-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 9px;
            margin-bottom: 6px;
        }
        .spec-table th, .spec-table td {
            border: 1px solid #cbd5e1;
            padding: 3.5px 6px;
        }
        .spec-table th {
            background: #f8fafc;
            color: #475569;
            font-weight: 700;
            text-align: left;
        }
        .spec-table td {
            color: #0f172a;
        }
        .highlight-od {
            background: #eff6ff;
            color: #1d4ed8;
            font-weight: 800;
        }
        .highlight-id {
            background: #f8fafc;
            color: #0f172a;
            font-weight: 700;
        }
        .drawings-grid {
            display: grid;
            grid-template-columns: 1fr 1fr;
            grid-gap: 6px;
            margin-bottom: 6px;
        }
        .drawing-box {
            border: 1px solid #cbd5e1;
            border-radius: 4px;
            background: #ffffff;
            padding: 4px;
            overflow: hidden;
            display: flex;
            flex-direction: column;
        }
        .drawing-title {
            font-size: 9px;
            font-weight: 700;
            color: #0369a1;
            padding: 2px 4px;
            border-bottom: 1px solid #e2e8f0;
            margin-bottom: 3px;
            text-transform: uppercase;
        }
        .drawing-content {
            flex: 1;
            display: flex;
            align-items: center;
            justify-content: center;
            min-height: 190px;
            background: #f8fafc;
            border-radius: 3px;
        }
        .drawing-content img {
            max-width: 100%;
            max-height: 190px;
            object-fit: contain;
            border-radius: 3px;
        }
        .drawing-content svg {
            width: 100%;
            height: 190px;
        }
        .approval-table {
            width: 100%;
            border-collapse: collapse;
            font-size: 8.5px;
            margin-top: 4px;
            border-top: 1px solid #0f172a;
        }
        .approval-table td {
            border: 1px solid #cbd5e1;
            padding: 3px 6px;
            text-align: center;
        }
        .approval-role {
            font-weight: 700;
            color: #475569;
            background: #f8fafc;
        }
        .sig-space {
            height: 22px;
        }
        @media print {
            .action-bar { display: none !important; }
            body { padding: 0 !important; }
            .sheet-container { border: 1.5px solid #0f172a; }
        }
    </style>
</head>
<body>
    <div class="action-bar">
        <div>
            <strong>BVM Engineering CAD Drawing Sheet</strong> - Ready to Print or Save as PDF
        </div>
        <div>
            <button class="btn-print" onclick="window.print()">🖨️ Print / Save as PDF</button>
            <button class="btn-close" onclick="window.close()" style="margin-left: 6px;">Close</button>
        </div>
    </div>

    <div class="sheet-container">
        <!-- Header -->
        <table class="header-table">
            <tr>
                <td style="width: 60%; vertical-align: top; padding-bottom: 4px;">
                    <div class="company-name">BVM PACK SOLUTIONS PRIVATE LIMITED</div>
                    <div class="company-sub">
                        70/1, Adam Nagar Road, Nagalkeni, Chrompet, Chennai – 600 044, Tamil Nadu<br>
                        Industrial Heavy Machinery &amp; Export Wooden Box Packaging Specialists
                    </div>
                </td>
                <td style="width: 40%; vertical-align: top; text-align: right; padding-bottom: 4px;">
                    <div class="doc-badge">BOX ENGINEERING SPECIFICATION &amp; CAD DRAWING</div>
                    <div style="font-size: 9px; color: #475569; margin-top: 4px;">
                        <strong>DOC NO:</strong> ${docNum} &nbsp;|&nbsp; <strong>DATE:</strong> ${today}
                    </div>
                </td>
            </tr>
        </table>

        <!-- Engineering Specifications Matrix -->
        <table class="spec-table">
            <tr>
                <th style="width: 14%;">Customer Name</th>
                <td style="width: 24%; font-weight: 600;">${customerName}</td>
                <th style="width: 14%;">Item Number</th>
                <td style="width: 20%; font-weight: 700; color: #0369a1;">${partCode}</td>
                <th style="width: 14%;">Job Weight</th>
                <td style="width: 14%;">${jobWeight}</td>
            </tr>
            <tr>
                <th>Box / Machine Name</th>
                <td colspan="3" style="font-weight: 600;">${boxName}</td>
                <th>Dimension Type / UOM</th>
                <td style="font-weight: 700; color: #b45309;">${dims.dimType} (${dims.uom.toUpperCase()})</td>
            </tr>
            ${dims.consumable ? `
            <tr>
                <th>Protection / Wrap</th>
                <td colspan="5" style="font-weight: 700; color: #0284c7;">
                    <span style="background: #e0f2fe; padding: 2px 6px; border-radius: 3px; border: 1px solid #7dd3fc;">
                        🛡️ ${dims.consumable}
                    </span>
                </td>
            </tr>` : ''}
            <tr>
                <th>${dims.dimType === 'Cargo OD' ? `Cargo OD (${dims.uom})` : 'Base Input'}</th>
                <td>${dims.uom === 'cm' ? `${dims.cargo_l} (L) × ${dims.cargo_w} (W) × ${dims.cargo_h} (H) cm` : `${dims.rawL} (L) × ${dims.rawW} (W) × ${dims.rawH} (H) ${dims.uom} (${dims.cargo_l} × ${dims.cargo_w} × ${dims.cargo_h} cm)`}</td>
                <th>Directional Clearance</th>
                <td>${dims.clr_l_raw} (L) / ${dims.clr_w_raw} (W) / ${dims.clr_top_raw} (Top) ${dims.uom}</td>
                <th>Material Thickness</th>
                <td>${dims.thk_l_raw} (L) / ${dims.thk_w_raw} (W) / ${dims.thk_h_raw} (H) ${dims.uom}</td>
            </tr>
            <tr>
                <th>Box ID - Inner Cavity</th>
                <td class="highlight-id">${dims.uom === 'cm' ? `${dims.id_l} × ${dims.id_w} × ${dims.id_h} cm` : `${dims.user_id_l} × ${dims.user_id_w} × ${dims.user_id_h} ${dims.uom} (${dims.id_l} × ${dims.id_w} × ${dims.id_h} cm)`}</td>
                <th>Box OD - Shipping Outer</th>
                <td class="highlight-od">${dims.uom === 'cm' ? `${dims.od_l} × ${dims.od_w} × ${dims.od_h} cm` : `${dims.user_od_l} × ${dims.user_od_w} × ${dims.user_od_h} ${dims.uom} (${dims.od_l} × ${dims.od_w} × ${dims.od_h} cm)`}</td>
                <th>Master BOM Rule</th>
                <td style="font-weight: 700; color: #0284c7;">${dims.bomRuleName}</td>
            </tr>
            <tr>
                <th>Base Runners</th>
                <td style="font-weight: 600;">${dims.runnerCount} Nos (${dims.baseW_in}" × ${dims.baseH_in}" / ${dims.runnerW} × ${dims.runnerH} cm)</td>
                <th>Lifting Runners</th>
                <td style="font-weight: 600;">${dims.liftNos} Nos (${dims.liftW_in}" × ${dims.liftH_in}" / ${dims.liftW} × ${dims.liftH} cm)</td>
                <th>Pitch &amp; Deck Spec</th>
                <td>Pitch: ~${dims.runnerCount > 1 ? (dims.od_w / (dims.runnerCount - 1)).toFixed(1) : dims.od_w} cm (${dims.pitchFt} ft) | Deck: ${dims.deckThk_cm} cm</td>
            </tr>
        </table>

        <!-- 4-Quadrant Visual CAD Drawings -->
        <div class="drawings-grid">
            <!-- View 1: 3D Isometric View -->
            <div class="drawing-box">
                <div class="drawing-title">1. 3D Isometric CAD Rendering (Plywood &amp; Runners Assembly)</div>
                <div class="drawing-content">
                    <img src="${img3D}" alt="3D Isometric CAD View">
                </div>
            </div>

            <!-- View 2: 2D Top Plan -->
            <div class="drawing-box">
                <div class="drawing-title">2. Top Plan View: Base Runner Skids &amp; Bottom Deck Boards</div>
                <div class="drawing-content">
                    ${svgTop}
                </div>
            </div>

            <!-- View 3: 2D Front Elevation -->
            <div class="drawing-box">
                <div class="drawing-title">3. Front Elevation: Width × Height &amp; Forklift Pocket Clearance</div>
                <div class="drawing-content">
                    ${svgFront}
                </div>
            </div>

            <!-- View 4: 2D Side Elevation -->
            <div class="drawing-box">
                <div class="drawing-title">4. Side Elevation: Length × Height &amp; Solid Skid Beam</div>
                <div class="drawing-content">
                    ${svgSide}
                </div>
            </div>
        </div>

        <!-- Approval & Sign-off Block -->
        <table class="approval-table">
            <tr>
                <td class="approval-role" style="width: 25%;">Prepared By (CAD Designer)</td>
                <td class="approval-role" style="width: 25%;">Reviewed By (Packaging Engg)</td>
                <td class="approval-role" style="width: 25%;">Quality Checked (QA Inspector)</td>
                <td class="approval-role" style="width: 25%;">Customer Acceptance / Approval</td>
            </tr>
            <tr>
                <td class="sig-space">BVM CAD Team</td>
                <td class="sig-space">Operations / Production</td>
                <td class="sig-space">Quality Assurance</td>
                <td class="sig-space">Authorized Signatory &amp; Stamp</td>
            </tr>
        </table>
    </div>

    <script>
        window.onload = function () {
            setTimeout(function () {
                window.print();
            }, 500);
        };
    </script>
</body>
</html>`;

        printWin.document.open();
        printWin.document.write(html);
        printWin.document.close();
    };

    BoxCADInstance.prototype.updateStatusDisplay = function () {
        var dims = this.getBoxDimensions();

        // Update CAD Header Toolbar Title and Icon dynamically
        var elTitle = this.container.querySelector('.bvm-cad-title');
        if (elTitle) {
            if (dims.reqCategory === 'pallet') {
                elTitle.innerHTML = `<i class="fas fa-pallet mr-2"></i> ${dims.reqType || 'Pallet'} Engineering CAD`;
            } else if (dims.reqCategory === 'crate') {
                elTitle.innerHTML = `<i class="fas fa-boxes mr-2"></i> ${dims.reqType || 'Wooden Crate'} Engineering CAD`;
            } else if (dims.reqCategory === 'bundling' || dims.reqCategory === 'lashing') {
                elTitle.innerHTML = `<i class="fas fa-tape mr-2"></i> ${dims.reqType || 'Bundling / Lashing'} Engineering CAD`;
            } else if (dims.reqCategory === 'dunnage') {
                elTitle.innerHTML = `<i class="fas fa-layer-group mr-2"></i> ${dims.reqType || 'Dunnage'} Engineering CAD`;
            } else {
                elTitle.innerHTML = `<i class="fas fa-cube mr-2"></i> ${dims.reqType || 'Box'} Engineering CAD &amp; 3D Diagram`;
            }
        }

        var elOd = this.container.querySelector('.bvm-hud-box-od');
        var elId = this.container.querySelector('.bvm-hud-box-id');
        var elHudBom = this.container.querySelector('.bvm-hud-bom-spec');
        var elDimType = this.container.querySelector('.bvm-stat-dim-type');
        var elClr = this.container.querySelector('.bvm-stat-clr');
        var elThk = this.container.querySelector('.bvm-stat-thk');
        var elRunners = this.container.querySelector('.bvm-stat-runners');
        var elLifting = this.container.querySelector('.bvm-stat-lifting');
        var elBom = this.container.querySelector('.bvm-stat-bom');
        var elCargo = this.container.querySelector('.bvm-stat-cargo');

        if (elOd) {
            if (!dims.hasInputDims) {
                elOd.textContent = `OD: 0 × 0 × 0 ${dims.uom}`;
            } else if (dims.uom === 'cm') {
                elOd.textContent = `OD: ${dims.od_l} × ${dims.od_w} × ${dims.od_h} cm`;
            } else {
                elOd.textContent = `OD: ${dims.user_od_l} × ${dims.user_od_w} × ${dims.user_od_h} ${dims.uom} (${dims.od_l}×${dims.od_w}×${dims.od_h}cm)`;
            }
        }
        if (elId) {
            if (!dims.hasInputDims) {
                elId.textContent = `ID: 0 × 0 × 0 ${dims.uom}`;
            } else if (dims.uom === 'cm') {
                elId.textContent = `ID: ${dims.id_l} × ${dims.id_w} × ${dims.id_h} cm`;
            } else {
                elId.textContent = `ID: ${dims.user_id_l} × ${dims.user_id_w} × ${dims.user_id_h} ${dims.uom} (${dims.id_l}×${dims.id_w}×${dims.id_h}cm)`;
            }
        }
        if (elHudBom) {
            var prefix = dims.reqType ? `[${dims.reqType}] ` : '';
            elHudBom.textContent = dims.hasInputDims
                ? `${prefix}Base: ${dims.runnerCount}N (${dims.baseW_in}"×${dims.baseH_in}") | Lift: ${dims.liftNos}N (${dims.liftW_in}"×${dims.liftH_in}")`
                : 'BOM: Auto Size × Weight';
        }
        var elWrapContainer = this.container.querySelector('.bvm-hud-wrap-container');
        var elWrapSpec = this.container.querySelector('.bvm-hud-wrap-spec');
        if (elWrapContainer && elWrapSpec) {
            if (dims.consumable) {
                elWrapContainer.style.display = 'block';
                elWrapSpec.innerHTML = `<i class="fas fa-shield-alt mr-1"></i> Protection: ${dims.consumable}`;
            } else {
                elWrapContainer.style.display = 'none';
            }
        }
        if (elDimType) elDimType.textContent = dims.dimType + (dims.reqType ? ` (${dims.reqType})` : '');
        if (elClr) elClr.textContent = `${dims.clr_l_raw}L / ${dims.clr_w_raw}W / ${dims.clr_top_raw}Top ${dims.uom}`;
        if (elThk) elThk.textContent = `${dims.thk_l_raw}L / ${dims.thk_w_raw}W / ${dims.thk_h_raw}H ${dims.uom}`;
        if (elRunners) elRunners.textContent = `${dims.runnerCount} Nos (${dims.baseW_in}" × ${dims.baseH_in}" / ${dims.runnerW} × ${dims.runnerH} cm)`;
        if (elLifting) elLifting.textContent = `${dims.liftNos} Nos (${dims.liftW_in}" × ${dims.liftH_in}" / ${dims.liftW} × ${dims.liftH} cm)`;
        if (elBom) elBom.textContent = `BOM: ${dims.bomRuleName}`;
        if (elCargo) {
            if (dims.dimType === 'Cargo OD' && dims.hasInputDims) {
                var cargoSuffix = (dims.reqCategory === 'pallet' || dims.reqCategory === 'bundling') ? ' (Deck Mounted)' : '';
                elCargo.textContent = dims.uom === 'cm'
                    ? `Cargo: ${dims.cargo_l} × ${dims.cargo_w} × ${dims.cargo_h} cm${cargoSuffix}`
                    : `Cargo: ${dims.rawL} × ${dims.rawW} × ${dims.rawH} ${dims.uom} (${dims.cargo_l}×${dims.cargo_w}×${dims.cargo_h}cm)${cargoSuffix}`;
            } else if (dims.dimType === 'Box OD') {
                elCargo.textContent = 'Cargo: N/A (Outer Dimensions Direct)';
            } else {
                elCargo.textContent = 'Cargo: N/A (Inner Dimensions Direct)';
            }
        }
    };

    BoxCADInstance.prototype.syncWithInputs = function () {
        this.updateStatusDisplay();
        if (this.currentViewMode === '3d') {
            this.rebuild3DModel();
        } else {
            this.render2D(this.currentViewMode);
        }
    };

    BoxCADInstance.prototype.bindEvents = function () {
        var self = this;

        // View Mode Tabs (3D, Top, Front, Side)
        var tabBtns = this.container.querySelectorAll('.bvm-tab-btn');
        tabBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                tabBtns.forEach(function (b) { b.classList.remove('active', 'btn-primary'); b.classList.add('btn-outline-secondary', 'text-light'); });
                btn.classList.add('active', 'btn-primary');
                btn.classList.remove('btn-outline-secondary', 'text-light');

                var mode = btn.getAttribute('data-mode');
                self.currentViewMode = mode;

                if (mode === '3d') {
                    self.canvasContainer.style.display = 'block';
                    self.svgContainer.style.display = 'none';
                    self.rebuild3DModel();
                } else {
                    self.canvasContainer.style.display = 'none';
                    self.svgContainer.style.display = 'block';
                    self.render2D(mode);
                }
            });
        });

        // Render Style Buttons (Wood, X-Ray, Blueprint)
        var styleBtns = this.container.querySelectorAll('.bvm-style-btn');
        styleBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                styleBtns.forEach(function (b) { b.classList.remove('active'); });
                btn.classList.add('active');
                self.renderMode = btn.getAttribute('data-style');
                if (self.currentViewMode === '3d') {
                    self.rebuild3DModel();
                    self.setCameraPreset(self.currentPreset || 'iso');
                }
            });
        });

        // Exploded View Slider
        var expSlider = this.container.querySelector('.bvm-exploded-slider');
        var expVal = this.container.querySelector('.bvm-exploded-val');
        if (expSlider) {
            expSlider.addEventListener('input', function () {
                self.explodedPct = parseInt(this.value, 10) || 0;
                if (expVal) expVal.textContent = self.explodedPct + '%';
                if (self.currentViewMode === '3d') {
                    self.rebuild3DModel();
                    self.setCameraPreset(self.currentPreset || 'iso');
                }
            });
        }

        // Camera Angle Presets
        var camBtns = this.container.querySelectorAll('.bvm-cam-btn');
        camBtns.forEach(function (btn) {
            btn.addEventListener('click', function () {
                var camType = btn.getAttribute('data-cam');
                if (self.currentViewMode !== '3d') {
                    // Switch back to 3d tab first
                    var tab3d = self.container.querySelector('.bvm-tab-btn[data-mode="3d"]');
                    if (tab3d) tab3d.click();
                }
                self.setCameraPreset(camType);
            });
        });

        // Reset Camera
        var resetBtn = this.container.querySelector('.bvm-reset-cam');
        if (resetBtn) {
            resetBtn.addEventListener('click', function () {
                self.setCameraPreset('iso');
            });
        }

        // Viewport Height Toggle Button
        var toggleHeightBtn = this.container.querySelector('.bvm-toggle-height');
        var viewportWrapper = this.container.querySelector('.bvm-viewport-wrapper');
        var isHeightExpanded = false;
        if (toggleHeightBtn && viewportWrapper) {
            toggleHeightBtn.addEventListener('click', function () {
                isHeightExpanded = !isHeightExpanded;
                if (isHeightExpanded) {
                    viewportWrapper.style.height = '800px';
                    toggleHeightBtn.innerHTML = '<i class="fas fa-compress-arrows-alt mr-1"></i> <span class="bvm-height-text">Compact (580px)</span>';
                    toggleHeightBtn.classList.remove('btn-outline-warning');
                    toggleHeightBtn.classList.add('btn-warning');
                } else {
                    viewportWrapper.style.height = '580px';
                    toggleHeightBtn.innerHTML = '<i class="fas fa-arrows-alt-v mr-1"></i> <span class="bvm-height-text">Expand Height (800px)</span>';
                    toggleHeightBtn.classList.remove('btn-warning');
                    toggleHeightBtn.classList.add('btn-outline-warning');
                }
                setTimeout(function () {
                    self.onResize();
                    self.setCameraPreset('iso');
                }, 260);
            });
        }

        // Export PDF Drawing Button
        var exportPdfBtn = this.container.querySelector('.bvm-export-pdf-btn');
        if (exportPdfBtn) {
            exportPdfBtn.addEventListener('click', function () {
                self.exportPDFDrawing();
            });
        }

        // Bind form inputs to live CAD model update
        var inputSelectors = Object.values(this.inputs);
        inputSelectors.forEach(function (sel) {
            if (!sel) return;
            var els = document.querySelectorAll(sel);
            els.forEach(function (el) {
                el.addEventListener('input', function () {
                    self.syncWithInputs();
                });
                el.addEventListener('change', function () {
                    self.syncWithInputs();
                });
            });
        });

        // Ensure requirement type changes trigger live sync
        var reqSel = this.inputs.req_type || '#nad_type_of_req, select[name="cbm_type_of_req"], #id_cbm_type_of_req, #nad_type_of_req_id';
        var reqEls = document.querySelectorAll(reqSel);
        reqEls.forEach(function (rel) {
            rel.addEventListener('change', function () {
                self.syncWithInputs();
            });
        });
    };

    window.BvmBoxCADViewer = BvmBoxCADViewer;

})(window, document);
