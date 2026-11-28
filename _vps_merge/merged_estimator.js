(function (global) {
  const INCLUDES = [
    ['include_substructure', '🪵 Substructure (joists/posts)', true],
    ['include_decking', '🪵 Decking / subfloor', true],
    ['include_walls', '🧱 Wall / rail framing', true],
    ['include_hardware', '🔩 Structural hardware', true],
    ['include_concrete', '🪨 Concrete & footings', true],
    ['include_drywall', '🧱 Drywall', true],
    ['include_insulation', '🧥 Insulation', true],
    ['include_flooring', '🪵 Flooring', true],
    ['include_doors_windows', '🚪 Doors & windows', true],
    ['include_siding', '🏠 Exterior siding', true],
    ['include_roof', '🔺 Roof framing', false],
    ['include_roofing', '🏠 Roofing materials', false],
    ['include_trim', '🖼️ Interior trim', false],
    ['include_finish', '🎨 Finish & paint', false],
    ['include_electrical', '⚡ Electrical rough-in', false],
    ['include_plumbing', '🚿 Plumbing rough-in', false],
    ['include_hvac', '❄️ HVAC rough-in', false],
  ];

  const TRADE_ICON = {
    'Substructure': '🪵',
    'Decking / Subfloor': '🪵',
    'Wall / Rail Framing': '🧱',
    'Concrete & Footings': '🪨',
    'Structural Hardware': '🔩',
    'Roof Framing': '🔺',
    'Roofing Materials': '🏠',
    'Finish & Paint': '🎨',
    'Electrical (Rough)': '⚡',
    'Drywall & Finishing': '🧱',
    'Insulation': '🧥',
    'Flooring': '🪵',
    'Doors & Windows': '🚪',
    'Exterior Finish': '🏠',
    'Interior Trim': '🖼️',
    'Plumbing (Rough)': '🚿',
    'HVAC (Rough)': '❄️',
    'Pole Barn – Columns': '🪵',
    'Pole Barn – Girts & Framing': '🧱',
    'Pole Barn – Cladding': '🏠',
    'Pole Barn – Foundation & Floor': '🪨',
  };

  function el(html) {
    const t = document.createElement('template');
    t.innerHTML = html.trim();
    return t.content.firstElementChild;
  }

  function esc(value) {
    return String(value == null ? '' : value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function mount(root) {
    function row(label, control) {
      return el('<div class="row"><label>' + label + '</label>' + control + '</div>');
    }
    root.innerHTML = '';
    const drawBar = el(
      '<div class="est-draw-bar">' +
        '<button type="button" class="primary est-from-draw" id="est_calc" data-est="drawing">📐  Calculate from drawing</button>' +
        '<p class="est-hint" style="margin:6px 0 0">Uses rooms, walls, and joists on the board. This is the takeoff button.</p>' +
      '</div>'
    );
    root.appendChild(drawBar);
    root.appendChild(el('<div class="sec">── 🏠  Building ──</div>'));
    root.appendChild(row('🏠 Type', '<select id="est_bldg">' +
      '<option value="building">Building / House</option>' +
      '<option value="garage">Garage</option>' +
      '<option value="deck">Deck</option>' +
      '<option value="shed">Shed</option>' +
      '<option value="pole_barn">Pole Barn</option>' +
      '<option value="pergola">Pergola</option>' +
      '<option value="carport">Carport</option>' +
      '<option value="gazebo">Gazebo</option>' +
      '<option value="porch">Covered Porch</option>' +
      '<option value="lean_to">Lean-To</option></select>'));
    root.appendChild(row('Section W (ft)', '<input id="est_w" type="number" value="20" min="4" step="1">'));
    root.appendChild(row('Section L (ft)', '<input id="est_l" type="number" value="30" min="4" step="1">'));
    root.appendChild(row('🚪 Doors', '<input id="est_doors" type="number" value="2" min="0">'));
    root.appendChild(row('🪟 Windows', '<input id="est_wins" type="number" value="4" min="0">'));

    root.appendChild(el('<div class="sec">── 🏗️  Substructure ──</div>'));
    root.appendChild(row('Foundation', '<select id="est_fdn"><option value="posts">Posts (4x4)</option><option value="posts6" data-post="6x6">Posts (6x6)</option><option value="footer_block">Footer & CMU</option><option value="slab">Concrete slab</option><option value="concrete_wall">Poured wall</option></select>'));
    root.appendChild(row('↔️ Post X (ft)', '<input id="est_psx" type="number" value="8" step="0.5">'));
    root.appendChild(row('↕️ Post Y (ft)', '<input id="est_psy" type="number" value="8" step="0.5">'));
    root.appendChild(row('📏 Post height (ft)', '<input id="est_pht" type="number" value="3" step="0.5">'));
    root.appendChild(row('🪵 Joist size', '<select id="est_jsz"><option>2x6</option><option>2x8</option><option selected>2x10</option><option>2x12</option></select>'));
    root.appendChild(row('Surface', '<select id="est_deck"><option value="deck_board">Deck boards</option><option value="plywood">Plywood / OSB</option></select>'));
    root.appendChild(row('Board width (in)', '<input id="est_bw" type="number" value="5.5" step="0.25">'));

    root.appendChild(el('<div class="sec">── 🧱  Walls ──</div>'));
    root.appendChild(el('<p class="est-hint">Leave wall lengths blank and click Calculate from drawing — room perimeters and drawn walls become the takeoff. Typed lengths override the board. Stud length is stock to order, not wall height.</p>'));
    root.appendChild(row('Mode', '<select id="est_mode"><option value="walls">Walls</option><option value="rails">Rails</option></select>'));
    const wallRuns = el('<div id="est_wall_runs" class="wall-runs"></div>');
    root.appendChild(wallRuns);

    function relabelWalls() {
      wallRuns.querySelectorAll('.wall-run').forEach(function (node, idx) {
        const lab = node.querySelector('label');
        if (lab) lab.textContent = 'Wall ' + (idx + 1);
        const del = node.querySelector('.wall-del');
        if (del) del.disabled = wallRuns.querySelectorAll('.wall-run').length <= 1;
      });
    }

    function addWallRow(ft) {
      const row = el(
        '<div class="wall-run">' +
          '<label>Wall</label>' +
          '<input type="number" class="est-wall-ft" min="0" step="0.5" inputmode="decimal" placeholder="ft">' +
          '<button type="button" class="wall-del" title="Remove this wall">−</button>' +
          '<button type="button" class="wall-add" title="Add another wall">+</button>' +
        '</div>'
      );
      const input = row.querySelector('.est-wall-ft');
      if (ft) input.value = ft;
      row.querySelector('.wall-add').addEventListener('click', function () {
        const next = addWallRow('');
        next.querySelector('.est-wall-ft').focus();
      });
      row.querySelector('.wall-del').addEventListener('click', function () {
        if (wallRuns.querySelectorAll('.wall-run').length <= 1) {
          input.value = '';
          return;
        }
        row.remove();
        relabelWalls();
      });
      wallRuns.appendChild(row);
      relabelWalls();
      return row;
    }

    addWallRow('');
    root.appendChild(el('<button type="button" id="est_wall_add" class="wall-add-btn" title="Add another wall length">+ Add wall</button>'));
    document.getElementById('est_wall_add').addEventListener('click', function () {
      addWallRow('').querySelector('.est-wall-ft').focus();
    });

    function collectWallLengths() {
      return Array.prototype.map.call(document.querySelectorAll('.est-wall-ft'), function (input) {
        return parseFloat(input.value);
      }).filter(function (n) { return n > 0; });
    }
    root.appendChild(row('Corners (0=auto)', '<input id="est_ncorn" type="number" value="0" min="0" step="1" title="Inside + outside corners. Adds 2 extra studs per 3-stud corner.">'));
    root.appendChild(row('T-joints', '<input id="est_nt" type="number" value="0" min="0" step="1" title="Where a partition hits another wall. Adds 2 extra studs each.">'));
    root.appendChild(row('Studs', '<select id="est_studsp"><option value="16">16" o.c.</option><option value="24">24" o.c.</option></select>'));
    root.appendChild(row('Stud size', '<select id="est_studsz"><option>2x4</option><option>2x6</option></select>'));
    root.appendChild(row('Stud length (ft)', '<input id="est_ceil" type="number" value="8" step="0.5" title="Stock length to order (typically 8). Not a per-wall height takeoff.">'));
    root.appendChild(row('Top plates', '<select id="est_plates"><option value="1">Single</option><option value="2" selected>Double</option></select>'));

    root.appendChild(el('<div class="sec">── 🪨  Footings ──</div>'));
    root.appendChild(row('Footing dia', '<select id="est_fdia"><option>8</option><option>10</option><option selected>12</option><option>16</option></select>'));
    root.appendChild(row('Depth (in)', '<input id="est_fdep" type="number" value="42" step="6">'));

    root.appendChild(el('<div class="sec">── 🏠  Roof ──</div>'));
    root.appendChild(row('Pitch', '<select id="est_pitch"><option>3</option><option selected>4</option><option>5</option><option>6</option><option>8</option><option>12</option></select>'));
    root.appendChild(row('Overhang (in)', '<input id="est_ov" type="number" value="24" min="12" max="96">'));
    root.appendChild(row('Rafter o.c.', '<select id="est_rsp"><option>12</option><option selected>16</option><option>19.2</option><option>24</option></select>'));
    root.appendChild(row('Roof system', '<select id="est_roofsys"><option value="stick">Stick (rafters)</option><option value="truss">Trusses</option></select>'));
    root.appendChild(row('Truss type', '<select id="est_trusstype"><option value="fink">Fink (common)</option><option value="king_post">King Post</option><option value="queen">Queen Post</option><option value="howe">Howe</option><option value="double_fink">Double Fink</option><option value="scissor">Scissor</option><option value="attic">Attic</option><option value="mono">Mono</option><option value="gambrel">Gambrel</option><option value="hip">Hip</option></select>'));
    root.appendChild(row('Truss o.c.', '<select id="est_trusssp"><option value="16">16"</option><option value="24" selected>24"</option></select>'));

    root.appendChild(el('<div class="sec">── ⚙️  General ──</div>'));
    root.appendChild(row('♻️ Waste %', '<input id="est_waste" type="number" value="10" min="0" max="50">'));
    root.appendChild(row('Flooring', '<select id="est_floor"><option value="lvp">LVP</option><option value="tile">Tile</option><option value="carpet">Carpet</option><option value="hardwood">Hardwood</option></select>'));
    root.appendChild(row('Siding', '<select id="est_siding"><option value="vinyl">Vinyl</option><option value="hardie">Hardie</option><option value="wood">Wood</option></select>'));
    root.appendChild(row('Roofing', '<select id="est_roofing"><option value="shingles">Shingles</option><option value="metal">Metal</option></select>'));

    root.appendChild(el('<div class="sec">── ✅  Include ──</div>'));
    const box = el('<div class="checks"></div>');
    INCLUDES.forEach(function (rowd) {
      const id = 'chk_' + rowd[0];
      box.appendChild(el(
        '<label><input type="checkbox" id="' + id + '"' + (rowd[2] ? ' checked' : '') + '> ' + rowd[1] + '</label>'
      ));
    });
    root.appendChild(box);

    root.appendChild(el('<p id="est_source" class="est-source">Draw rooms (or walls and joists), then tap <strong>From drawing</strong> on the board, the top bar, or here.</p>'));
    root.appendChild(el('<button type="button" class="primary est-from-draw" data-est="drawing">📐  Calculate from drawing</button>'));
    root.appendChild(el('<button type="button" id="est_calc_form" class="est-from-form">Calculate from form sizes only</button>'));
    root.appendChild(el('<button class="primary" id="est_code">📘  Run Code Check</button>'));
    root.appendChild(row('Show trade', '<select id="est_cat"><option>All</option></select>'));
    root.appendChild(el('<div style="display:flex;gap:6px;margin:8px 0"><button id="est_csv">📤 CSV</button><button id="est_copy">📋 Copy</button></div>'));
    root.appendChild(el('<div id="est_results" class="est-results"><p class="est-empty">Results list materials by trade after you calculate.</p></div>'));
    root.appendChild(el('<div class="sec">── ✅  Code Compliance ──</div>'));
    root.appendChild(el('<div id="code_results" class="code-results"><p class="est-empty">Run a code check to see pass / warn / fail by element.</p></div>'));

    function roundHalf(n) {
      return Math.round(n * 2) / 2;
    }

    function measureDrawing(items) {
      const list = items || [];
      const rooms = list.filter(function (i) { return i.type === 'room' && (i.w || 0) > 1 && (i.h || 0) > 1; });
      const walls = list.filter(function (i) { return i.type === 'wall' || i.type === 'line'; });
      const joists = list.filter(function (i) { return i.type === 'joist_fill' && (i.w || 0) > 1 && (i.h || 0) > 1; });
      const doors = list.filter(function (i) { return i.type === 'door'; });
      const windows = list.filter(function (i) { return i.type === 'window'; });
      const posts = list.filter(function (i) { return i.type === 'post'; });
      let floor = 0, wallLf = 0, maxW = 0, maxL = 0;
      const wallLens = [];
      rooms.forEach(function (r) {
        const w = (r.w || 0) / 12, h = (r.h || 0) / 12;
        floor += w * h;
        maxW = Math.max(maxW, w);
        maxL = Math.max(maxL, h);
      });
      if (walls.length) {
        walls.forEach(function (w) {
          const lf = Math.hypot((w.x2 || 0) - (w.x1 || 0), (w.y2 || 0) - (w.y1 || 0)) / 12;
          if (lf > 0.05) {
            wallLf += lf;
            wallLens.push(roundHalf(lf));
          }
        });
      } else {
        rooms.forEach(function (r) {
          const w = roundHalf((r.w || 0) / 12), h = roundHalf((r.h || 0) / 12);
          wallLens.push(w, h, w, h);
          wallLf += 2 * (w + h);
        });
      }
      return {
        rooms: rooms, walls: walls, joists: joists, doors: doors, windows: windows, posts: posts,
        floor: floor, wallLf: wallLf, maxW: maxW, maxL: maxL, wallLens: wallLens,
      };
    }

    function applyDrawingToForm(m) {
      if (m.maxW) document.getElementById('est_w').value = String(roundHalf(m.maxW));
      if (m.maxL) document.getElementById('est_l').value = String(roundHalf(m.maxL));
      if (m.doors.length) document.getElementById('est_doors').value = String(m.doors.length);
      if (m.windows.length) document.getElementById('est_wins').value = String(m.windows.length);
      wallRuns.innerHTML = '';
      const lens = m.wallLens.length ? m.wallLens : [''];
      lens.forEach(function (ft) { addWallRow(ft); });
    }

    function showSource(meta, fallbackMsg) {
      const el = document.getElementById('est_source');
      if (!el) return;
      if (meta && meta.error) {
        el.className = 'est-source err';
        el.textContent = meta.error;
        return;
      }
      if (meta && meta.from_drawing) {
        el.className = 'est-source ok';
        const bits = [
          (meta.floor_sqft || 0) + ' sqft floor',
          (meta.wall_lf || 0) + ' lf walls',
          (meta.rooms || 0) + ' room(s)',
          (meta.walls || 0) + ' wall(s)',
          (meta.corners || 0) + ' corner(s)',
          (meta.t_joints || 0) + ' T-joint(s)',
          (meta.joist_bays || 0) + ' joist bay(s)',
          (meta.doors || 0) + ' door(s)',
          (meta.windows || 0) + ' window(s)',
        ];
        let msg = 'From drawing: ' + bits.join(' · ');
        if (meta.notes && meta.notes.length) msg += ' — ' + meta.notes.join(' ');
        el.textContent = msg;
        return;
      }
      el.className = 'est-source';
      el.textContent = fallbackMsg || 'Using form width × length (nothing drawn).';
    }

    function collect(source) {
      const fdn = document.getElementById('est_fdn').value;
      const fromDrawing = source === 'drawing';
      const wallLens = fromDrawing ? [] : collectWallLengths();
      const settings = {
        geometry_source: source || 'auto',
        building_type: document.getElementById('est_bldg').value,
        building_width_ft: +document.getElementById('est_w').value,
        building_length_ft: +document.getElementById('est_l').value,
        building_sections: [{
          label: 'Main',
          width_ft: +document.getElementById('est_w').value,
          length_ft: +document.getElementById('est_l').value,
        }],
        door_count: +document.getElementById('est_doors').value,
        window_count: +document.getElementById('est_wins').value,
        foundation_type: fdn === 'posts6' ? 'posts' : fdn,
        post_size: fdn === 'posts6' ? '6x6' : '4x4',
        post_spacing_x_ft: +document.getElementById('est_psx').value,
        post_spacing_y_ft: +document.getElementById('est_psy').value,
        post_height_ft: +document.getElementById('est_pht').value,
        joist_size: document.getElementById('est_jsz').value,
        decking_type: document.getElementById('est_deck').value,
        deck_board_width: +document.getElementById('est_bw').value,
        surface_mode: document.getElementById('est_mode').value,
        stud_spacing: +document.getElementById('est_studsp').value,
        stud_size: document.getElementById('est_studsz').value,
        ceiling_ht_ft: +document.getElementById('est_ceil').value,
        wall_lengths_ft: wallLens,
        wall_count: wallLens.length,
        corner_count: +document.getElementById('est_ncorn').value,
        t_count: +document.getElementById('est_nt').value,
        plate_count: +document.getElementById('est_plates').value,
        footing_dia_in: +document.getElementById('est_fdia').value,
        footing_depth_in: +document.getElementById('est_fdep').value,
        roof_pitch: +document.getElementById('est_pitch').value,
        roof_framing: (document.getElementById('est_roofsys') || {}).value || 'stick',
        truss_type: (document.getElementById('est_trusstype') || {}).value || 'fink',
        truss_spacing_in: +(((document.getElementById('est_trusssp') || {}).value) || 24),
        rafter_overhang_ft: +document.getElementById('est_ov').value / 12,
        rafter_spacing: parseInt(document.getElementById('est_rsp').value, 10),
        waste_pct: +document.getElementById('est_waste').value,
        flooring_type: document.getElementById('est_floor').value,
        siding_type: document.getElementById('est_siding').value,
        roofing_type: document.getElementById('est_roofing').value,
      };
      INCLUDES.forEach(function (rowd) {
        settings[rowd[0]] = document.getElementById('chk_' + rowd[0]).checked;
      });
      return settings;
    }

    let lastLines = [];
    function renderTable(lines, cat) {
      const box = document.getElementById('est_results');
      box.innerHTML = '';
      const order = [];
      const groups = {};
      lines.forEach(function (ln) {
        if (cat && cat !== 'All' && ln.category !== cat) return;
        if (!groups[ln.category]) {
          groups[ln.category] = [];
          order.push(ln.category);
        }
        groups[ln.category].push(ln);
      });
      if (!order.length) {
        box.appendChild(el('<p class="est-empty">No materials for this trade. Check the Include boxes and calculate again.</p>'));
        return;
      }
      order.forEach(function (name) {
        const items = groups[name];
        const sec = el('<section class="trade"></section>');
        sec.appendChild(el(
          '<div class="trade-head">' +
            '<span class="trade-icon">' + (TRADE_ICON[name] || '📦') + '</span>' +
            '<span class="trade-name">' + esc(name) + '</span>' +
            '<span class="trade-count">' + items.length + (items.length === 1 ? ' item' : ' items') + '</span>' +
          '</div>'
        ));
        const ul = el('<ul class="trade-lines"></ul>');
        items.forEach(function (ln) {
          ul.appendChild(el(
            '<li class="trade-line">' +
              '<span class="trade-desc">' + esc(ln.description) + '</span>' +
              '<span class="trade-qty">' + esc(ln.qty) + ' <small>' + esc(ln.unit) + '</small></span>' +
            '</li>'
          ));
          if (ln.notes) {
            ul.appendChild(el('<li class="trade-note">' + esc(ln.notes) + '</li>'));
          }
        });
        sec.appendChild(ul);
        box.appendChild(sec);
      });
    }

    async function runEstimate(source) {
      const cad = global.archCad;
      const items = cad && cad.items ? cad.items() : [];
      if (source === 'drawing') {
        const measured = measureDrawing(items);
        if (!measured.rooms.length && !measured.walls.length && !measured.joists.length) {
          showSource({ error: 'No rooms, walls, or joist bays on the drawing yet. Draw a room first, then calculate.' });
          document.getElementById('est_results').innerHTML = '<p class="est-empty">Nothing to take off from the board. Use the Room tool (or Wall / Joists), then tap From drawing.</p>';
          lastLines = [];
          if (global.archStatus) global.archStatus('No drawing geometry to estimate');
          showEstimatorResults();
          return;
        }
        applyDrawingToForm(measured);
      }
      const payloadItems = source === 'form' ? [] : items;
      let data;
      try {
        const res = await fetch('/archcad/api/estimate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ items: payloadItems, settings: collect(source) }),
        });
        data = await res.json();
        if (!res.ok) throw new Error((data && data.error) || ('Estimate failed (' + res.status + ')'));
      } catch (err) {
        showSource({ error: String(err.message || err) });
        document.getElementById('est_results').innerHTML = '<p class="est-empty">Could not calculate materials. ' + esc(err.message || err) + '</p>';
        if (global.archStatus) global.archStatus('Estimate failed');
        showEstimatorResults();
        return;
      }
      lastLines = data.lines || [];
      showSource(data.source, source === 'form' ? 'Using form width × length only.' : '');
      const sel = document.getElementById('est_cat');
      const prev = sel.value;
      sel.innerHTML = '<option>All</option>' + (data.categories || []).map(function (c) {
        return '<option>' + esc(c) + '</option>';
      }).join('');
      if ([].slice.call(sel.options).some(function (o) { return o.value === prev; })) sel.value = prev;
      if (data.source && data.source.error) {
        document.getElementById('est_results').innerHTML = '<p class="est-empty">' + esc(data.source.error) + '</p>';
      } else {
        renderTable(lastLines, sel.value);
      }
      showEstimatorResults();
      if (global.archStatus) {
        global.archStatus('Estimate: ' + lastLines.length + ' line items' + (source === 'drawing' ? ' from drawing' : ' from form'));
      }
    }

    function showEstimatorResults() {
      const panel = document.getElementById('estimator');
      const body = panel && panel.querySelector('.body');
      const results = document.getElementById('est_results');
      if (panel) panel.style.display = 'flex';
      // Never use Element.scrollIntoView here — it scrolls the CAD workspace
      // and clips the canvas off-screen. Scroll only the estimator pane.
      if (body && results) {
        const top = results.offsetTop - 12;
        body.scrollTop = Math.max(0, top);
      }
      const workspace = document.getElementById('archcad-workspace');
      if (workspace) workspace.scrollTop = 0;
      if (window.matchMedia('(max-width: 860px)').matches && panel) {
        const y = panel.getBoundingClientRect().top + window.scrollY - 8;
        window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
      } else if (document.scrollingElement) {
        document.scrollingElement.scrollTop = 0;
      }
      if (global.archCad && typeof global.archCad.resize === 'function') {
        requestAnimationFrame(function () { global.archCad.resize(); });
      }
    }

    function syncDrawing() {
      const cad = global.archCad;
      const items = cad && cad.items ? cad.items() : [];
      const m = measureDrawing(items);
      const live = document.getElementById('est-draw-live');
      if (live) {
        if (!m.rooms.length && !m.walls.length && !m.joists.length) {
          live.textContent = 'Draw a room, then From drawing';
        } else {
          live.textContent = roundHalf(m.floor) + ' sqft · ' + roundHalf(m.wallLf) + ' lf walls · ' +
            m.rooms.length + ' room(s)';
        }
      }
      return m;
    }

    document.querySelectorAll('[data-est="drawing"]').forEach(function (btn) {
      btn.addEventListener('click', function (ev) {
        ev.preventDefault();
        runEstimate('drawing');
      });
    });
    document.getElementById('est_calc_form').onclick = function () { runEstimate('form'); };
    document.getElementById('est_cat').onchange = function () {
      renderTable(lastLines, this.value);
    };
    function paidExport(action, fn) {
      if (global.ArchCadPaid && global.ArchCadPaid.require) {
        global.ArchCadPaid.require(action, fn);
      } else {
        fn();
      }
    }
    document.getElementById('est_csv').onclick = function () {
      if (!lastLines.length) return;
      paidExport('csv', function () {
        const rows = [['Category', 'Description', 'Qty', 'Unit', 'Notes']].concat(
          lastLines.map(function (l) { return [l.category, l.description, l.qty, l.unit, l.notes]; })
        );
        const csv = rows.map(function (r) { return r.map(function (c) { return '"' + String(c).replace(/"/g, '""') + '"'; }).join(','); }).join('\n');
        const blob = new Blob([csv], { type: 'text/csv' });
        const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'archcad-estimate.csv'; a.click();
      });
    };
    document.getElementById('est_copy').onclick = function () {
      if (!lastLines.length) return;
      paidExport('copy', async function () {
        const text = lastLines.map(function (l) { return l.category + '\t' + l.description + '\t' + l.qty + ' ' + l.unit; }).join('\n');
        await navigator.clipboard.writeText(text);
        global.archStatus('Copied material list');
      });
    };
    document.getElementById('est_code').onclick = async function () {
      const items = global.archCad.items();
      const res = await fetch('/archcad/api/code-check', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ items: items, settings: collect() }),
      });
      const data = await res.json();
      const box = document.getElementById('code_results');
      box.innerHTML = '';
      const issues = data.issues || [];
      if (!issues.length) {
        box.appendChild(el('<p class="est-empty">No code issues returned.</p>'));
      } else {
        issues.forEach(function (issue) {
          box.appendChild(el(
            '<div class="code-row status-' + esc(issue.severity) + '">' +
              '<div class="code-top">' +
                '<strong>' + esc(issue.element) + '</strong>' +
                '<span class="code-badge">' + esc(issue.severity) + '</span>' +
              '</div>' +
              '<div class="code-loc">' + esc(issue.location || '') + '</div>' +
              '<div class="code-req">' + esc(issue.required || '') + '</div>' +
            '</div>'
          ));
        });
      }
      global.archStatus('Code check: ' + data.errors + ' error(s), ' + data.warnings + ' warning(s)');
    };

    document.getElementById('est_bldg').onchange = function () {
      const t = this.value;
      const openStruct = ['pergola', 'carport', 'gazebo', 'porch', 'lean_to'].indexOf(t) >= 0;
      const noInterior = (t === 'deck' || t === 'pole_barn' || openStruct);
      const interior = ['include_drywall', 'include_insulation', 'include_plumbing', 'include_hvac',
                        'include_electrical', 'include_flooring', 'include_siding', 'include_trim'];
      interior.forEach(function (k) {
        const c = document.getElementById('chk_' + k);
        if (!c) return;
        if (noInterior) { c.checked = false; c.disabled = (t === 'deck' || openStruct); }
        else { c.disabled = false; }
      });
      if (t === 'deck') document.getElementById('est_mode').value = 'rails';
      else document.getElementById('est_mode').value = 'walls';
    };

    const api = {
      collect: collect,
      runFromDrawing: function () { return runEstimate('drawing'); },
      runFromForm: function () { return runEstimate('form'); },
      syncDrawing: syncDrawing,
    };
    global.ArchEstimator.runFromDrawing = api.runFromDrawing;
    global.ArchEstimator.runFromForm = api.runFromForm;
    global.ArchEstimator.syncDrawing = api.syncDrawing;
    syncDrawing();
    return api;
  }

  global.ArchEstimator = { mount: mount };
})(window);
