// The case map of a collection (collection_map.html). The script reads the
// cases, the relations and the aspects of the map from the element
// #case-map-data (web/collection_map.map_data), draws them as a network with
// the D3 library, and shows the controls, the legend and the details. Without
// D3 it leaves the two tables of the page in place and says so.
//
// A case is a disc with the colours of its values in the facet of the colours.
// A relation is a set of arrows, each from the case that states it to the case
// that it names. An aspect draws the values that cases have in common, as a
// band between two cases or as a node of the value with a line to each case.
// Where both cases of a pair have a class and a class above it, the class
// above is not counted. The settings of the drawing are in the fragment of the
// address, so an address names a drawing.
(function () {
    'use strict';

    const host = document.getElementById('case-map');
    const source = document.getElementById('case-map-data');
    if (!host || !source) {
        return;
    }
    const D = JSON.parse(source.textContent);
    const $ = (id) => document.getElementById(id);
    const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const SLOTS = 5;        // the colours cm-fill-1 to cm-fill-5 of the style sheet
    const DASHES = 5;       // the line patterns cm-dash-0 to cm-dash-4 of the style sheet
    const LAYOUTS = ['force', 'columns', 'circle'];
    const BANDS = 600;      // the most pairs of cases that are drawn as bands

    const CASES = D.cases.map((c, number) => ({ ...c, number, id: 'c' + number }));
    const caseById = new Map(CASES.map((c) => [c.id, c]));
    const ASPECTS = D.aspects.map((a) => {
        const aspect = { ...a };
        aspect.values = a.values.map((v, index) => ({
            ...v, index, aspect, id: 'v:' + a.key + ':' + index, set: new Set(v.cases), own: new Set(v.specific),
        }));
        return aspect;
    });
    const aspectByKey = new Map(ASPECTS.map((a) => [a.key, a]));
    const counters = { section: 0, property: 0 };
    const RELATIONS = D.relations.map((r, index) => {
        const place = counters[r.kind];
        counters[r.kind] += 1;
        return { ...r, index, dash: place < DASHES ? place : 0 };
    });
    const relationByKey = new Map(RELATIONS.map((r) => [r.key, r]));

    const state = {
        view: 'network', rel: new Set(RELATIONS.map((r) => r.key)), aspects: new Set(), nodes: false, min: 1,
        layout: 'force', by: D.defaults.columns, colour: D.defaults.colour, lone: false, sharedOnly: true, sel: null,
    };
    const net = { pos: new Map(), sim: null, nodes: [], links: [], columns: [], W: 0, H: 0, ready: false, dragging: false };

    const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
    function esc(text) {
        return String(text == null ? '' : text).replace(/[&<>"']/g, (ch) => ESCAPES[ch]);
    }
    function link(url, text) {
        return url ? '<a href="' + esc(url) + '">' + esc(text) + '</a>' : esc(text);
    }
    function plural(number, one, many) {
        return number + ' ' + (number === 1 ? one : many);
    }

    // --- The fragment of the address ---

    function readHash() {
        const params = new URLSearchParams(window.location.hash.replace(/^#/, ''));
        state.view = params.get('view') === 'tables' ? 'tables' : 'network';
        state.rel = new Set(params.has('rel') ? params.getAll('rel').filter((k) => relationByKey.has(k))
            : RELATIONS.map((r) => r.key));
        state.aspects = new Set(params.getAll('aspect').filter((k) => aspectByKey.has(k)));
        state.nodes = params.get('mode') === 'nodes';
        state.min = Math.max(1, parseInt(params.get('min'), 10) || 1);
        state.layout = LAYOUTS.includes(params.get('layout')) ? params.get('layout') : 'force';
        state.by = aspectByKey.has(params.get('by')) ? params.get('by') : D.defaults.columns;
        state.colour = aspectByKey.has(params.get('colour')) ? params.get('colour') : D.defaults.colour;
        state.lone = params.get('lone') === '1';
        state.sharedOnly = params.get('values') !== 'all';
        const named = params.get('case');
        const found = named ? CASES.find((c) => c.key === named) : null;
        state.sel = found ? { type: 'case', id: found.id } : null;
    }

    function writeHash() {
        const params = new URLSearchParams();
        if (state.view !== 'network') { params.set('view', state.view); }
        if (state.rel.size !== RELATIONS.length) {
            if (!state.rel.size) { params.append('rel', '-'); }
            RELATIONS.forEach((r) => { if (state.rel.has(r.key)) { params.append('rel', r.key); } });
        }
        ASPECTS.forEach((a) => { if (state.aspects.has(a.key)) { params.append('aspect', a.key); } });
        if (state.nodes) { params.set('mode', 'nodes'); }
        if (state.min > 1) { params.set('min', String(state.min)); }
        if (state.layout !== 'force') { params.set('layout', state.layout); }
        if (state.by !== D.defaults.columns) { params.set('by', state.by); }
        if (state.colour !== D.defaults.colour) { params.set('colour', state.colour); }
        if (state.lone) { params.set('lone', '1'); }
        if (!state.sharedOnly) { params.set('values', 'all'); }
        if (state.sel && state.sel.type === 'case') { params.set('case', caseById.get(state.sel.id).key); }
        const text = params.toString();
        window.history.replaceState(null, '', window.location.pathname + window.location.search + (text ? '#' + text : ''));
    }

    // --- Values in common ---

    function activeAspects() {
        return ASPECTS.filter((a) => state.aspects.has(a.key));
    }

    // The values of an aspect that both cases have, without a value above another of them
    function commonValues(aspect, a, b) {
        const both = aspect.values.filter((v) => v.set.has(a) && v.set.has(b));
        const above = new Set();
        both.forEach((v) => {
            for (let p = v.parent; p != null; p = aspect.values[p].parent) { above.add(p); }
        });
        return both.filter((v) => !above.has(v.index));
    }

    const shared = { key: null, pairs: new Map(), max: 1 };
    function sharedPairs() {
        const active = activeAspects();
        const key = active.map((a) => a.key).join('|');
        if (shared.key === key) {
            return shared;
        }
        const pairs = new Map();
        active.forEach((aspect) => {
            const seen = new Set();
            aspect.values.forEach((v) => {
                for (let i = 0; i < v.cases.length; i += 1) {
                    for (let j = i + 1; j < v.cases.length; j += 1) {
                        const pair = v.cases[i] + '|' + v.cases[j];
                        if (!seen.has(pair)) {
                            seen.add(pair);
                            const found = commonValues(aspect, v.cases[i], v.cases[j]);
                            if (!pairs.has(pair)) { pairs.set(pair, []); }
                            found.forEach((value) => pairs.get(pair).push(value));
                        }
                    }
                }
            });
        });
        let max = 1;
        pairs.forEach((values) => { max = Math.max(max, values.length); });
        shared.key = key;
        shared.pairs = pairs;
        shared.max = max;
        return shared;
    }

    function bandCount() {
        let count = 0;
        sharedPairs().pairs.forEach((values) => { if (values.length >= Math.max(1, state.min)) { count += 1; } });
        return count;
    }

    // The values are drawn as nodes where the reader chose so and where the pairs are too many for bands
    function tooManyBands() {
        return !state.nodes && state.aspects.size > 0 && bandCount() > BANDS;
    }
    function asNodes() {
        return state.nodes || tooManyBands();
    }

    // --- The nodes and the lines of the network ---

    function buildGraph() {
        let nodes = CASES.map((c) => ({ id: c.id, type: 'case', c }));
        const links = [];
        RELATIONS.forEach((r) => {
            if (!state.rel.has(r.key)) {
                return;
            }
            r.links.forEach(([from, to]) => {
                links.push({
                    id: 'r:' + r.index + ':' + from + ':' + to, source: 'c' + from, target: 'c' + to,
                    kind: r.kind === 'section' ? 'listed' : 'stated', relation: r,
                });
            });
        });
        if (!asNodes()) {
            sharedPairs().pairs.forEach((values, pair) => {
                if (values.length >= Math.max(1, state.min)) {
                    const [a, b] = pair.split('|');
                    links.push({ id: 'p:' + pair, source: 'c' + a, target: 'c' + b, kind: 'shared', shared: values });
                }
            });
        } else {
            activeAspects().forEach((aspect) => {
                // A value has a node where two cases or more have it
                const shown = new Set(aspect.values.filter((v) => v.cases.length > 1).map((v) => v.index));
                const nearest = (index) => {
                    let p = index;
                    while (p != null && !shown.has(p)) { p = aspect.values[p].parent; }
                    return p;
                };
                shown.forEach((index) => {
                    const v = aspect.values[index];
                    nodes.push({ id: v.id, type: 'value', v });
                    const up = v.parent == null ? null : nearest(v.parent);
                    if (up != null) {
                        links.push({ id: 'a:' + v.id, source: v.id, target: aspect.values[up].id, kind: 'above', v, parent: aspect.values[up] });
                    }
                });
                CASES.forEach((c) => {
                    const targets = new Set();
                    aspect.values.forEach((v) => {
                        if (v.own.has(c.number)) {
                            const target = nearest(v.index);
                            if (target != null) { targets.add(target); }
                        }
                    });
                    const above = new Set();
                    targets.forEach((index) => {
                        for (let p = aspect.values[index].parent; p != null; p = aspect.values[p].parent) { above.add(p); }
                    });
                    targets.forEach((index) => {
                        if (!above.has(index)) {
                            const v = aspect.values[index];
                            links.push({ id: 'h:' + c.number + ':' + v.id, source: c.id, target: v.id, kind: 'has', v });
                        }
                    });
                });
            });
        }
        // Two arrows between one pair of cases are drawn as two curves
        const groups = new Map();
        links.forEach((l) => {
            if (l.kind === 'stated' || l.kind === 'listed') {
                const pair = l.source < l.target ? l.source + '|' + l.target : l.target + '|' + l.source;
                if (!groups.has(pair)) { groups.set(pair, []); }
                groups.get(pair).push(l);
            }
        });
        groups.forEach((list) => {
            if (list.length > 1) {
                list.forEach((l, i) => {
                    const bend = (i - (list.length - 1) / 2) * 36;
                    l.bend = l.source < l.target ? bend : -bend;
                });
            }
        });
        if (state.lone) {
            const used = new Set();
            links.forEach((l) => { used.add(l.source); used.add(l.target); });
            nodes = nodes.filter((n) => n.type !== 'case' || used.has(n.id));
            links.splice(0, links.length, ...links.filter((l) => nodes.some((n) => n.id === l.source) && nodes.some((n) => n.id === l.target)));
        }
        const order = { shared: 0, has: 1, above: 2, listed: 3, stated: 4 };
        links.sort((a, b) => order[a.kind] - order[b.kind]);
        net.nodes = nodes;
        net.links = links;
    }

    function radius(n) {
        if (n.type !== 'case') {
            return 17;
        }
        return n.c.below ? 27 : 22;
    }

    // --- Layouts ---

    // One column for each set of most specific values that a case has in the facet of the columns,
    // in the order of the values, and a last column for the cases without a value
    function placeColumns(cases, W) {
        const aspect = aspectByKey.get(state.by);
        const groups = new Map();
        cases.forEach((n) => {
            const held = aspect ? aspect.values.filter((v) => v.own.has(n.c.number)) : [];
            const key = held.map((v) => v.index).join('-');
            if (!groups.has(key)) { groups.set(key, { key, held, list: [] }); }
            groups.get(key).list.push(n);
        });
        const columns = Array.from(groups.values()).sort((a, b) => {
            if (!a.held.length || !b.held.length) {
                return (a.held.length ? 0 : 1) - (b.held.length ? 0 : 1);
            }
            for (let i = 0; i < Math.min(a.held.length, b.held.length); i += 1) {
                if (a.held[i].index !== b.held[i].index) { return a.held[i].index - b.held[i].index; }
            }
            return a.held.length - b.held.length;
        });
        const step = Math.max(160, W / Math.max(1, columns.length));
        net.step = step;
        net.span = step * Math.max(1, columns.length);
        net.columns = columns.map((column, i) => {
            const label = column.held.length ? column.held.map((v) => v.label).join(', ') : 'none stated';
            return { id: 'col:' + state.by + ':' + column.key, x: step * (i + 0.5), label, title: (aspect ? aspect.label + ': ' : '') + label };
        });
        columns.forEach((column, i) => {
            column.list.forEach((n, row) => {
                n.fx = step * (i + 0.5);
                n.fy = 112 + row * 98;
            });
        });
    }

    function placeCircle(cases, W, H) {
        const cx = W / 2;
        const cy = H / 2 - 8;
        const R = Math.max(90, Math.min(W, H) / 2 - 84, cases.length * 17);
        const stretch = W > H ? Math.min(1.5, W / H) : 1;
        cases.forEach((n, i) => {
            const angle = -Math.PI / 2 + (i * 2 * Math.PI) / cases.length;
            n.fx = cx + R * stretch * Math.cos(angle);
            n.fy = cy + R * Math.sin(angle);
        });
    }

    function savePositions() {
        net.nodes.forEach((n) => { net.pos.set(n.id, { x: n.x, y: n.y }); });
    }

    function layoutGraph() {
        const W = net.W;
        const H = net.H;
        const nodes = net.nodes;
        const narrow = W < 520;
        const cases = nodes.filter((n) => n.type === 'case');
        nodes.forEach((n, i) => {
            const p = net.pos.get(n.id);
            n.fx = null;
            n.fy = null;
            n.vx = 0;
            n.vy = 0;
            if (p) {
                n.x = p.x;
                n.y = p.y;
            } else if (n.type === 'value') {
                const around = n.v.cases.map((number) => net.pos.get('c' + number)).filter(Boolean);
                if (around.length) {
                    n.x = d3.mean(around, (q) => q.x) + ((i % 5) - 2) * 9;
                    n.y = d3.mean(around, (q) => q.y) + ((i % 3) - 1) * 9;
                }
            }
        });
        net.columns = [];
        if (state.layout === 'columns') {
            placeColumns(cases, W);
        } else if (state.layout === 'circle') {
            placeCircle(cases, W, H);
        } else if (cases.every((n) => n.x == null)) {
            cases.forEach((n, i) => {
                const angle = -Math.PI / 2 + (i * 2 * Math.PI) / cases.length;
                n.x = W / 2 + Math.min(W, H) * 0.3 * Math.cos(angle);
                n.y = H / 2 + Math.min(W, H) * 0.3 * Math.sin(angle);
            });
        }
        const s = narrow ? 0.6 : 1;
        const lengths = { stated: 185, listed: 160, shared: 195, has: 86, above: 100 };
        if (net.sim) {
            net.sim.stop();
        }
        net.sim = d3.forceSimulation(nodes)
            .force('link', d3.forceLink(net.links).id((d) => d.id)
                .distance((l) => lengths[l.kind] * s)
                .strength((l) => {
                    if (l.kind === 'stated') { return 0.45; }
                    if (l.kind === 'listed') { return 0.3; }
                    if (l.kind === 'shared') { return Math.min(0.5, 0.12 + 0.06 * l.shared.length); }
                    return l.kind === 'has' ? 0.4 : 0.15;
                }))
            .force('charge', d3.forceManyBody().strength((d) => (d.type === 'case' ? -900 : -220) * s))
            .force('collide', d3.forceCollide().radius((d) => {
                if (d.type === 'case') { return narrow ? 50 : 64; }
                return narrow ? 34 : 46;
            }))
            .force('x', d3.forceX(W / 2).strength(narrow ? 0.16 : 0.045))
            .force('y', d3.forceY(H / 2).strength(narrow ? 0.045 : 0.085))
            .stop();
        net.sim.tick(320);
        savePositions();
        labelSides();
        detours();
        net.sim.on('tick', () => { detours(); positionAll(); savePositions(); });
    }

    // A line that would pass through the disc of a third node is bent around that node
    function detours() {
        net.links.forEach((l) => {
            const s = l.source;
            const t = l.target;
            const dx = t.x - s.x;
            const dy = t.y - s.y;
            const length2 = dx * dx + dy * dy;
            l.detour = 0;
            if (length2 < 1) {
                return;
            }
            const length = Math.sqrt(length2);
            let need = 0;
            net.nodes.forEach((n) => {
                if (n === s || n === t) {
                    return;
                }
                // The disc and the name of the node are one round obstacle
                const name = (n.type === 'case' ? 11 : 9) + (n.lines || 1) * 12.5;
                const size = (n.type === 'case' ? radius(n) : 14) + name / 2;
                const ox = n.x;
                const oy = n.y + (n.above ? -name / 2 : name / 2);
                const along = ((ox - s.x) * dx + (oy - s.y) * dy) / length2;
                if (along < 0.12 || along > 0.88) {
                    return;
                }
                const reach = 2 * along * (1 - along);
                // The distance of the obstacle from the line, positive on the side of a positive bend
                const gap = ((oy - s.y) * dx - (ox - s.x) * dy) / length - (l.bend || 0) * reach;
                const clear = size + (l.kind === 'shared' ? 12 : 7);
                if (Math.abs(gap) < clear) {
                    const push = (clear - Math.abs(gap)) / reach;
                    if (push > Math.abs(need)) { need = gap >= 0 ? -push : push; }
                }
            });
            l.detour = Math.max(-150, Math.min(150, need));
        });
    }

    // The name of a node is below it, or above it where most of its lines leave downward.
    // In the columns the names stay below, since a column has a case above each case.
    function labelSides() {
        const down = new Map(net.nodes.map((n) => [n.id, 0]));
        net.links.forEach((l) => {
            const dx = l.target.x - l.source.x;
            const dy = l.target.y - l.source.y;
            const length = Math.sqrt(dx * dx + dy * dy) || 1;
            down.set(l.source.id, down.get(l.source.id) + dy / length);
            down.set(l.target.id, down.get(l.target.id) - dy / length);
        });
        net.nodes.forEach((n) => { n.above = state.layout !== 'columns' && down.get(n.id) > 0.25; });
    }

    function placeNames(sel) {
        sel.each(function (d) {
            const g = d3.select(this);
            const isCase = d.type === 'case';
            const r = isCase ? radius(d) : 11;
            const lines = g.select('text.cm-name').selectAll('tspan');
            const count = lines.size();
            lines.attr('y', (line, i) => (d.above ? -(r + 7) - (count - 1 - i) * 12.5 : r + (isCase ? 15 : 13) + i * 12.5));
            g.select('g.cm-badge').attr('transform', 'translate(' + r * 0.74 + ',' + (d.above ? r * 0.74 : -r * 0.74) + ')');
        });
    }

    // --- Drawing ---

    function wrapText(sel, text, maxChars, y0, maxLines) {
        const words = String(text).split(/\s+/);
        const lines = [];
        let current = '';
        words.forEach((word) => {
            const next = current ? current + ' ' + word : word;
            if (next.length > maxChars && current) {
                lines.push(current);
                current = word;
            } else {
                current = next;
            }
        });
        if (current) {
            lines.push(current);
        }
        if (lines.length > maxLines) {
            lines.length = maxLines;
            lines[maxLines - 1] = lines[maxLines - 1].replace(/.{0,2}$/, '') + '…';
        }
        sel.text(null);
        lines.forEach((line, i) => { sel.append('tspan').attr('x', 0).attr('y', y0 + i * 12.5).text(line); });
        return lines.length;
    }

    function linkGeo(l) {
        const s = l.source;
        const t = l.target;
        const dx = t.x - s.x;
        const dy = t.y - s.y;
        const length = Math.sqrt(dx * dx + dy * dy) || 1;
        const ux = dx / length;
        const uy = dy / length;
        const arrow = l.kind === 'stated' || l.kind === 'listed' || l.kind === 'above';
        const rs = radius(s) + 1;
        const rt = radius(t) + (arrow ? 2 : 1);
        const back = arrow ? 7 : 0;
        const curve = (l.bend || 0) + (l.detour || 0);
        if (!curve) {
            const x2 = t.x - ux * rt;
            const y2 = t.y - uy * rt;
            return {
                d: 'M' + (s.x + ux * rs) + ',' + (s.y + uy * rs) + 'L' + (x2 - ux * back) + ',' + (y2 - uy * back),
                ex: x2, ey: y2, angle: (Math.atan2(uy, ux) * 180) / Math.PI, mx: (s.x + t.x) / 2, my: (s.y + t.y) / 2,
            };
        }
        const cx = (s.x + t.x) / 2 - uy * curve;
        const cy = (s.y + t.y) / 2 + ux * curve;
        const a1 = Math.atan2(cy - s.y, cx - s.x);
        const a2 = Math.atan2(t.y - cy, t.x - cx);
        const ex = t.x - Math.cos(a2) * rt;
        const ey = t.y - Math.sin(a2) * rt;
        return {
            d: 'M' + (s.x + Math.cos(a1) * rs) + ',' + (s.y + Math.sin(a1) * rs) + 'Q' + cx + ',' + cy + ' '
                + (ex - Math.cos(a2) * back) + ',' + (ey - Math.sin(a2) * back),
            ex, ey, angle: (a2 * 180) / Math.PI, mx: (s.x + 2 * cx + t.x) / 4, my: (s.y + 2 * cy + t.y) / 4,
        };
    }

    function positionAll() {
        net.gLinks.selectAll('g.cm-link').each(function (d) {
            const geo = linkGeo(d);
            const g = d3.select(this);
            d.geo = geo;
            g.selectAll('path.cm-under, path.cm-vis, path.cm-hit').attr('d', geo.d);
            g.select('path.cm-head').attr('transform', 'translate(' + geo.ex + ',' + geo.ey + ') rotate(' + geo.angle + ')');
        });
        net.gCounts.selectAll('g.cm-count').attr('transform', (d) => 'translate(' + d.geo.mx + ',' + d.geo.my + ')');
        net.gNodes.selectAll('g.cm-node').attr('transform', (d) => 'translate(' + d.x + ',' + d.y + ')');
    }

    // The values of the facet of the colours that are a most specific value of a case, each with
    // the class of its colour. The colour follows the place of the value in the collection
    // (slot), so a selection of cases does not change it. The values after the colours of the
    // style sheet are grey.
    function colourValues() {
        const aspect = aspectByKey.get(state.colour);
        const values = aspect ? aspect.values.filter((v) => v.specific.length) : [];
        const fills = new Map(values.map((v) => [v.index, v.slot != null && v.slot < SLOTS ? 'cm-fill-' + (v.slot + 1) : 'cm-fill-other']));
        return { aspect, values, fills };
    }

    function paintCases(sel) {
        const { values, fills } = colourValues();
        const arc = d3.arc().innerRadius(0);
        sel.each(function (d) {
            const r = radius(d) - 1;
            const held = values.filter((v) => v.own.has(d.c.number)).map((v) => fills.get(v.index));
            const classes = held.length ? held : ['cm-fill-none'];
            const paths = d3.select(this).select('g.cm-slices').selectAll('path').data(classes);
            paths.exit().remove();
            paths.enter().append('path').merge(paths)
                .attr('class', (name) => 'cm-slice ' + name)
                .attr('d', (name, i) => arc({
                    outerRadius: r, startAngle: (i * 2 * Math.PI) / classes.length,
                    endAngle: ((i + 1) * 2 * Math.PI) / classes.length,
                }));
        });
    }

    function lineTitle(d) {
        if (d.kind === 'stated') {
            return d.source.c.label + ' ' + d.relation.label + ' ' + d.target.c.label;
        }
        if (d.kind === 'listed') {
            return d.source.c.label + ' lists ' + d.target.c.label + ' under ' + d.relation.label;
        }
        if (d.kind === 'shared') {
            return d.shared.map((v) => v.aspect.label + ': ' + v.label).join('\n');
        }
        if (d.kind === 'has') {
            return d.v.aspect.label + ': ' + d.v.label;
        }
        return d.v.label + ' is below ' + d.parent.label;
    }

    function selOfNode(d) {
        return d.type === 'case' ? { type: 'case', id: d.id } : { type: 'value', aspect: d.v.aspect.key, index: d.v.index };
    }

    function selOfLink(d) {
        if (d.kind === 'has' || d.kind === 'above') {
            return { type: 'value', aspect: d.v.aspect.key, index: d.v.index };
        }
        return { type: 'pair', a: d.source.id, b: d.target.id, linkId: d.id };
    }

    function drawGraph() {
        const heads = net.gHead.selectAll('g.cm-colhead').data(net.columns, (d) => d.id);
        heads.exit().remove();
        const headsNew = heads.enter().append('g').attr('class', 'cm-colhead');
        headsNew.append('text').each(function (d) { wrapText(d3.select(this), d.label, 17, 0, 3); });
        headsNew.append('title').text((d) => d.title);
        headsNew.merge(heads).attr('transform', (d) => 'translate(' + d.x + ',24)');
        const bottom = net.nodes.reduce((y, n) => Math.max(y, (n.fy || 0) + 80), net.H - 14);
        const seps = net.gHead.selectAll('line.cm-colsep').data(net.columns.slice(1), (d) => d.id);
        seps.exit().remove();
        seps.enter().append('line').attr('class', 'cm-colsep').merge(seps)
            .attr('x1', (d) => d.x - net.step / 2).attr('x2', (d) => d.x - net.step / 2)
            .attr('y1', 8).attr('y2', bottom);

        const arrowKind = (d) => d.kind === 'stated' || d.kind === 'listed';
        const L = net.gLinks.selectAll('g.cm-link').data(net.links, (d) => d.id);
        L.exit().remove();
        const Le = L.enter().append('g').attr('class', (d) => 'cm-link cm-' + d.kind + (d.relation ? ' cm-dash-' + d.relation.dash : ''));
        // An arrow has an edge of the colour of the canvas, which sets it off from a band below it
        Le.filter(arrowKind).append('path').attr('class', 'cm-under');
        Le.append('path').attr('class', 'cm-vis');
        Le.filter((d) => arrowKind(d) || d.kind === 'above').append('path').attr('class', 'cm-head').attr('d', 'M0,0L-9,-4.2L-9,4.2Z');
        Le.append('path').attr('class', 'cm-hit');
        Le.append('title');
        const Lall = Le.merge(L).order();
        Lall.select('path.cm-vis').style('stroke-width', (d) => (d.kind === 'shared' ? Math.min(14, 5 + 3 * (d.shared.length - 1)) + 'px' : null));
        Lall.select('title').text(lineTitle);
        Lall.on('click', (event, d) => { event.stopPropagation(); select(selOfLink(d)); });

        // The number of the values of a band of two values or more
        const C = net.gCounts.selectAll('g.cm-count').data(net.links.filter((d) => d.kind === 'shared' && d.shared.length > 1), (d) => d.id);
        C.exit().remove();
        const Ce = C.enter().append('g').attr('class', 'cm-count');
        Ce.append('circle').attr('r', 8.5);
        Ce.append('text').attr('dy', '0.35em');
        Ce.merge(C).select('text').text((d) => d.shared.length);

        const N = net.gNodes.selectAll('g.cm-node').data(net.nodes, (d) => d.id);
        N.exit().remove();
        const Ne = N.enter().append('g').attr('class', (d) => 'cm-node cm-' + d.type).attr('tabindex', 0).attr('role', 'button')
            .attr('aria-label', (d) => (d.type === 'case' ? d.c.label : d.v.aspect.label + ': ' + d.v.label));
        const caseNew = Ne.filter((d) => d.type === 'case');
        caseNew.append('g').attr('class', 'cm-slices');
        caseNew.append('circle').attr('class', 'cm-ring').attr('r', (d) => radius(d));
        const badge = caseNew.filter((d) => d.c.below > 0).append('g').attr('class', 'cm-badge');
        badge.append('circle').attr('r', 9);
        badge.append('text').attr('dy', '0.35em').text((d) => d.c.below);
        caseNew.append('text').attr('class', 'cm-name')
            .each(function (d) { d.lines = wrapText(d3.select(this), d.c.label, 18, radius(d) + 15, 3); });
        const valueNew = Ne.filter((d) => d.type === 'value');
        valueNew.append('rect').attr('x', -15).attr('y', -11).attr('width', 30).attr('height', 22).attr('rx', 4);
        valueNew.append('text').attr('class', 'cm-inner').attr('dy', '0.35em').text((d) => d.v.aspect.code);
        valueNew.append('text').attr('class', 'cm-name')
            .each(function (d) { d.lines = wrapText(d3.select(this), d.v.label, 20, 24, 2); });
        Ne.append('title').text((d) => (d.type === 'case' ? d.c.label : d.v.aspect.label + ': ' + d.v.label));
        const Nall = Ne.merge(N);
        Nall.each(function (d) {
            if (d.lines == null) { d.lines = d3.select(this).selectAll('text.cm-name tspan').size(); }
        });
        paintCases(Nall.filter((d) => d.type === 'case'));
        placeNames(Nall);
        Nall.on('click', (event, d) => { event.stopPropagation(); select(selOfNode(d)); })
            .on('keydown', (event, d) => {
                if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault();
                    select(selOfNode(d));
                }
            })
            .on('mouseenter', (event, d) => { if (!net.dragging) { focusOn(d.id); } })
            .on('mouseleave', () => { if (!net.dragging) { focusOn(); } })
            .call(net.drag);
        positionAll();
        focusOn();
    }

    function focusOn(hoverId) {
        if (!net.ready) {
            return;
        }
        const nodesSel = net.gNodes.selectAll('g.cm-node');
        const linksSel = net.gLinks.selectAll('g.cm-link');
        const sel = state.sel;
        let near = null;
        let centre = null;
        let hot = null;
        let valueId = null;
        if (sel && sel.type === 'value') {
            valueId = aspectByKey.get(sel.aspect).values[sel.index].id;
        }
        if (hoverId) {
            centre = hoverId;
        } else if (sel && sel.type === 'case') {
            centre = sel.id;
        } else if (sel && sel.type === 'value') {
            near = new Set(aspectByKey.get(sel.aspect).values[sel.index].cases.map((number) => 'c' + number));
            near.add(valueId);
        } else if (sel && sel.type === 'pair') {
            near = new Set([sel.a, sel.b]);
            hot = sel.linkId;
        }
        if (centre && !net.nodes.some((n) => n.id === centre)) {
            centre = null;
        }
        if (centre) {
            near = new Set([centre]);
            net.links.forEach((l) => {
                if (l.source.id === centre) { near.add(l.target.id); }
                if (l.target.id === centre) { near.add(l.source.id); }
            });
        }
        const countsSel = net.gCounts.selectAll('g.cm-count');
        nodesSel.classed('cm-sel', (d) => !!sel && ((sel.type === 'case' && d.id === sel.id) || (sel.type === 'value' && d.id === valueId)));
        if (!near) {
            nodesSel.classed('cm-dim', false);
            linksSel.classed('cm-dim', false).classed('cm-hot', false);
            countsSel.classed('cm-dim', false);
            return;
        }
        const dimmed = (l) => (centre ? l.source.id !== centre && l.target.id !== centre : !(near.has(l.source.id) && near.has(l.target.id)));
        nodesSel.classed('cm-dim', (d) => !near.has(d.id));
        linksSel.classed('cm-dim', dimmed).classed('cm-hot', (l) => hot != null && l.id === hot);
        countsSel.classed('cm-dim', dimmed);
    }

    function fit() {
        const nodes = net.nodes;
        if (!nodes.length || !net.W) {
            return;
        }
        let x0 = Infinity;
        let y0 = Infinity;
        let x1 = -Infinity;
        let y1 = -Infinity;
        nodes.forEach((n) => {
            const isCase = n.type === 'case';
            const half = isCase ? 60 : 62;
            const r = isCase ? radius(n) : 11;
            const name = (isCase ? 18 : 16) + (n.lines || 1) * 12.5;
            const up = r + (n.above ? name : 11);
            const down = r + (n.above ? 11 : name);
            x0 = Math.min(x0, n.x - half);
            x1 = Math.max(x1, n.x + half);
            y0 = Math.min(y0, n.y - up);
            y1 = Math.max(y1, n.y + down);
        });
        if (net.columns.length) {
            y0 = Math.min(y0, 6);
            x0 = Math.min(x0, 0);
            x1 = Math.max(x1, net.span);
        }
        // The band at the bottom is left to the zoom buttons
        const pad = { side: 6, top: 6, bottom: 46 };
        const wide = net.W - 2 * pad.side;
        const high = net.H - pad.top - pad.bottom;
        const k = Math.max(0.3, Math.min(1.1, wide / (x1 - x0), high / (y1 - y0)));
        const transform = d3.zoomIdentity
            .translate(pad.side + (wide - k * (x0 + x1)) / 2, pad.top + (high - k * (y0 + y1)) / 2).scale(k);
        net.svg.call(net.zoom.transform, transform);
    }

    function updateCount() {
        const note = $('map-note');
        note.hidden = true;
        if (state.view !== 'network') {
            $('map-count').textContent = '';
            return;
        }
        const arrows = net.links.filter((l) => l.kind === 'stated' || l.kind === 'listed').length;
        let text = plural(net.nodes.filter((n) => n.type === 'case').length, 'case', 'cases') + ', '
            + plural(arrows, 'arrow', 'arrows');
        if (state.aspects.size && asNodes()) {
            text += ', ' + plural(net.nodes.filter((n) => n.type === 'value').length, 'value', 'values') + ' of two cases or more';
        } else if (state.aspects.size) {
            text += ', ' + plural(net.links.filter((l) => l.kind === 'shared').length, 'pair', 'pairs') + ' with values in common';
        }
        $('map-count').textContent = text;
        if (tooManyBands()) {
            note.hidden = false;
            note.textContent = bandCount() + ' pairs of cases have values in common in the chosen facets. Bands are drawn for up to '
                + BANDS + ' pairs, so the values are drawn as nodes.';
        }
    }

    function updateLegend() {
        const item = (html, text) => '<span class="cm-legend-item">' + html + '<span>' + esc(text) + '</span></span>';
        const line = (classes, plain, width) => '<svg width="34" height="12" viewBox="0 0 34 12" aria-hidden="true"><g class="cm-link ' + classes
            + '"><path class="cm-vis" d="M1,6L' + (plain ? 33 : 25) + ',6"' + (width ? ' style="stroke-width:' + width + 'px"' : '') + '></path>'
            + (plain ? '' : '<path class="cm-head" d="M33,6L24,1.8L24,10.2Z"></path>') + '</g></svg>';
        const { aspect, values, fills } = colourValues();
        let html = '';
        if (aspect) {
            html += '<span class="cm-legend-item"><span>' + esc(aspect.label) + '</span></span>';
            const grey = values.filter((v) => fills.get(v.index) === 'cm-fill-other');
            values.forEach((v) => {
                if (!grey.includes(v)) { html += item('<span class="cm-dot ' + fills.get(v.index) + '"></span>', v.label); }
            });
            if (grey.length) {
                html += item('<span class="cm-dot cm-fill-other"></span>', grey.length === 1 ? grey[0].label : plural(grey.length, 'further value', 'further values'));
            }
            if (aspect.none.length) {
                html += item('<span class="cm-dot cm-fill-none"></span>', 'none stated');
            }
        }
        RELATIONS.forEach((r) => {
            if (state.rel.has(r.key)) {
                html += item(line((r.kind === 'section' ? 'cm-listed' : 'cm-stated') + ' cm-dash-' + r.dash),
                    r.kind === 'section' ? 'lists under ' + r.label : r.label);
            }
        });
        if (state.aspects.size && asNodes()) {
            html += item('<span class="cm-code">' + esc(activeAspects()[0].code) + '</span>', 'value of two cases or more, with the code of its facet')
                + item(line('cm-has', true, 1.6), 'case has the value')
                + item(line('cm-above'), 'value is below a value');
        } else if (state.aspects.size) {
            html += item(line('cm-shared', true, 6), 'values in common, wider with more');
        }
        if (CASES.some((c) => c.below > 0)) {
            html += '<span class="cm-legend-item">The number at a case counts the cases below it.</span>';
        }
        $('map-legend').innerHTML = html;
    }

    // --- Details ---

    function pick(type, key, text) {
        return '<button type="button" class="cm-pick" data-pick="' + esc(type + '|' + key) + '">' + esc(text) + '</button>';
    }
    function pickCase(c) {
        return pick('case', c.id, c.label);
    }
    function pickValue(v) {
        return pick('value', v.aspect.key + '|' + v.index, v.label);
    }
    function marksOf(v, number) {
        const marks = v.marks[String(number)];
        return marks ? '<span class="cm-mark">' + esc(v.aspect.qualifier) + ': ' + esc(marks.join(', ')) + '</span>' : '';
    }

    function arrowsOf(test) {
        const found = [];
        RELATIONS.forEach((r) => {
            r.links.forEach(([from, to]) => { if (test(from, to)) { found.push({ r, from: CASES[from], to: CASES[to] }); } });
        });
        return found;
    }
    function arrowText(arrow, from, to) {
        return arrow.r.kind === 'section' ? from + ' lists ' + to + ' under ' + esc(arrow.r.label)
            : from + ' ' + link(arrow.r.url, arrow.r.label) + ' ' + to;
    }

    function detailsCase(c) {
        let html = '<h3>' + esc(c.label) + '</h3>';
        const facts = [];
        if (c.within != null) { facts.push('listed by ' + pickCase(CASES[c.within]) + ' under ' + esc(c.section)); }
        if (c.below) { facts.push(plural(c.below, 'case', 'cases') + ' below it'); }
        if (facts.length) { html += '<p class="cm-sub">' + facts.join(' · ') + '</p>'; }
        if (c.summary) { html += '<p>' + esc(c.summary) + '</p>'; }
        html += '<dl>' + ASPECTS.map((aspect) => {
            const own = aspect.values.filter((v) => v.own.has(c.number));
            // The values of a facet with a qualifier are one below the other, each with its stated values
            const listed = aspect.qualifier ? own.map((v) => '<div>' + pickValue(v) + marksOf(v, c.number) + '</div>').join('')
                : own.map(pickValue).join(', ');
            return own.length ? '<dt>' + esc(aspect.label) + '</dt><dd>' + listed + '</dd>' : '';
        }).join('') + '</dl>';
        const out = arrowsOf((from) => from === c.number);
        const into = arrowsOf((from, to) => to === c.number);
        if (out.length || into.length) {
            html += '<h4>Relations</h4><ul>'
                + out.map((a) => '<li>' + arrowText(a, 'This case', pickCase(a.to)) + '</li>').join('')
                + into.map((a) => '<li>' + arrowText(a, pickCase(a.from), 'this case') + '</li>').join('') + '</ul>';
        }
        html += '<p>' + link(c.url, 'Case page') + '</p>';
        return html;
    }

    function detailsPair(aId, bId) {
        const A = caseById.get(aId);
        const B = caseById.get(bId);
        let html = '<h3>' + esc(A.label) + ' and ' + esc(B.label) + '</h3>';
        const arrows = arrowsOf((from, to) => (from === A.number && to === B.number) || (from === B.number && to === A.number));
        html += '<h4>Relations</h4>';
        html += arrows.length ? '<ul>' + arrows.map((a) => '<li>' + arrowText(a, pickCase(a.from), pickCase(a.to)) + '</li>').join('') + '</ul>'
            : '<p class="cm-sub">None stated between the two cases.</p>';
        const rows = ASPECTS.map((aspect) => ({ aspect, values: commonValues(aspect, A.number, B.number) })).filter((row) => row.values.length);
        html += '<h4>Values in common</h4>';
        html += rows.length ? '<dl>' + rows.map((row) => '<dt>' + esc(row.aspect.label) + '</dt><dd>' + row.values.map(pickValue).join(', ') + '</dd>').join('') + '</dl>'
            : '<p class="cm-sub">None.</p>';
        return html;
    }

    function detailsValue(aspect, v) {
        let html = '<h3><span class="cm-code">' + esc(aspect.code) + '</span><span>' + esc(v.label) + '</span></h3>';
        html += '<p class="cm-sub">' + esc(aspect.label) + ' of ' + plural(v.cases.length, 'case', 'cases') + ' of the map'
            + (v.parent != null ? ' · below ' + pickValue(aspect.values[v.parent]) : '') + '</p>';
        html += '<h4>Cases</h4><ul>' + v.cases.map((number) => '<li>' + pickCase(CASES[number]) + marksOf(v, number) + '</li>').join('') + '</ul>';
        const below = aspect.values.filter((other) => other.parent === v.index);
        if (below.length) {
            html += '<h4>Values below it</h4><ul>' + below.map((other) => '<li>' + pickValue(other) + '</li>').join('') + '</ul>';
        }
        html += '<p>' + (v.url ? link(v.url, 'Page of the value') + ' · ' : '') + link(v.map_url, 'Map of its cases') + ' · '
            + link(v.index_url, 'Case index with this value') + '</p>';
        return html;
    }

    function renderDetails() {
        const sel = state.sel;
        let html;
        if (!sel) {
            html = '<h3>Details</h3><p class="cm-sub">Select a case, a line or a value.</p><ul>'
                + CASES.map((c) => '<li>' + pickCase(c) + '</li>').join('') + '</ul>';
        } else if (sel.type === 'case') {
            html = detailsCase(caseById.get(sel.id));
        } else if (sel.type === 'pair') {
            html = detailsPair(sel.a, sel.b);
        } else {
            const aspect = aspectByKey.get(sel.aspect);
            html = detailsValue(aspect, aspect.values[sel.index]);
        }
        $('map-details').innerHTML = html;
        $('map-details').scrollTop = 0;
    }

    function select(sel) {
        state.sel = sel;
        renderDetails();
        focusOn();
        writeHash();
    }

    // --- Controls ---

    function press(groupId, attribute, test) {
        $(groupId).querySelectorAll('button').forEach((button) => {
            button.setAttribute('aria-pressed', test(button.getAttribute(attribute)) ? 'true' : 'false');
        });
    }

    // The cells of a row of the matrix are in the order of the value headings, so a column is
    // shown or hidden by its position. Where no value has two cases, every column stays.
    function syncMatrix() {
        const table = $('map-matrix');
        if (!table) {
            return;
        }
        const heads = Array.from(table.querySelectorAll('th.cm-value'));
        const some = heads.some((head) => head.dataset.count !== '1');
        $('map-shared-only').disabled = !some;
        const shown = heads.map((head) => !(state.sharedOnly && some) || head.dataset.count !== '1');
        const first = new Map();
        const counts = new Map();
        heads.forEach((head, i) => {
            if (shown[i]) {
                const key = head.dataset.aspect;
                if (!first.has(key)) { first.set(key, i); }
                counts.set(key, (counts.get(key) || 0) + 1);
            }
        });
        table.querySelectorAll('th.cm-aspect').forEach((head) => {
            const count = counts.get(head.dataset.aspect) || 0;
            head.hidden = count === 0;
            head.colSpan = Math.max(1, count);
        });
        const apply = (cell, i) => {
            cell.hidden = !shown[i];
            cell.classList.toggle('cm-first', first.get(heads[i].dataset.aspect) === i);
        };
        heads.forEach(apply);
        table.querySelectorAll('tbody tr').forEach((row) => {
            Array.from(row.cells).slice(1).forEach(apply);
        });
    }

    function syncControls() {
        const network = state.view === 'network';
        press('map-view', 'data-view', (v) => v === state.view);
        press('map-relations', 'data-relation', (v) => state.rel.has(v));
        press('map-aspects', 'data-aspect', (v) => state.aspects.has(v));
        const nodes = asNodes();
        press('map-mode', 'data-mode', (v) => v === (nodes ? 'nodes' : 'bands'));
        press('map-layout', 'data-layout', (v) => v === state.layout);
        if (state.by) { $('map-by').value = state.by; }
        if (state.colour) { $('map-colour').value = state.colour; }
        $('map-by').disabled = state.layout !== 'columns';
        $('map-lone').checked = state.lone;
        $('map-shared-only').checked = state.sharedOnly;
        const max = sharedPairs().max;
        $('map-min-value').textContent = String(state.min);
        $('map-min-less').disabled = nodes || state.min <= 1;
        $('map-min-more').disabled = nodes || state.min >= max;
        $('map-min').hidden = nodes || !state.aspects.size;
        $('map-network-controls').hidden = !network;
        $('map-table-controls').hidden = network;
        $('map-network').hidden = !network;
        $('map-details').hidden = !network;
        $('map-legend').hidden = !network;
        $('map-tables').hidden = network;
        $('map-views').classList.toggle('cm-with-details', network);
        syncMatrix();
        updateLegend();
    }

    function measure() {
        const box = $('map-canvas');
        net.W = box.clientWidth;
        net.H = box.clientHeight;
        return net.W > 0 && net.H > 0;
    }

    function refresh() {
        const max = sharedPairs().max;
        if (state.min > max) {
            state.min = max;
        }
        syncControls();
        renderDetails();
        writeHash();
        if (state.view !== 'network' || !measure()) {
            updateCount();
            return;
        }
        buildGraph();
        layoutGraph();
        drawGraph();
        fit();
        updateCount();
    }

    function onGroup(groupId, attribute, handler) {
        $(groupId).addEventListener('click', (event) => {
            const button = event.target.closest('button');
            if (button && button.hasAttribute(attribute)) {
                handler(button.getAttribute(attribute));
                refresh();
            }
        });
    }

    function initControls() {
        onGroup('map-view', 'data-view', (v) => { state.view = v; });
        onGroup('map-relations', 'data-relation', (v) => {
            if (state.rel.has(v)) { state.rel.delete(v); } else { state.rel.add(v); }
        });
        onGroup('map-aspects', 'data-aspect', (v) => {
            if (state.aspects.has(v)) { state.aspects.delete(v); } else { state.aspects.add(v); }
        });
        onGroup('map-mode', 'data-mode', (v) => { state.nodes = v === 'nodes'; });
        onGroup('map-layout', 'data-layout', (v) => { state.layout = v; });
        $('map-by').addEventListener('change', (event) => { state.by = event.target.value; refresh(); });
        $('map-colour').addEventListener('change', (event) => { state.colour = event.target.value; refresh(); });
        $('map-min-less').addEventListener('click', () => { state.min = Math.max(1, state.min - 1); refresh(); });
        $('map-min-more').addEventListener('click', () => { state.min = Math.min(sharedPairs().max, state.min + 1); refresh(); });
        $('map-lone').addEventListener('change', (event) => { state.lone = event.target.checked; refresh(); });
        $('map-shared-only').addEventListener('change', (event) => { state.sharedOnly = event.target.checked; refresh(); });
        $('map-details').addEventListener('click', (event) => {
            const button = event.target.closest('[data-pick]');
            if (!button) {
                return;
            }
            const parts = button.getAttribute('data-pick').split('|');
            select(parts[0] === 'case' ? { type: 'case', id: parts[1] } : { type: 'value', aspect: parts[1], index: Number(parts[2]) });
        });
        let timer = null;
        let lastWidth = window.innerWidth;
        window.addEventListener('resize', () => {
            window.clearTimeout(timer);
            timer = window.setTimeout(() => {
                if (window.innerWidth !== lastWidth) {
                    lastWidth = window.innerWidth;
                    refresh();
                }
            }, 160);
        });
        window.addEventListener('hashchange', () => { readHash(); refresh(); });
    }

    function initNetwork() {
        net.svg = d3.select('#map-svg');
        net.root = net.svg.append('g');
        net.gHead = net.root.append('g');
        net.gLinks = net.root.append('g');
        net.gCounts = net.root.append('g');
        net.gNodes = net.root.append('g');
        net.zoom = d3.zoom().scaleExtent([0.2, 3])
            // The wheel zooms with Ctrl alone and one finger does not move the drawing, so that
            // both scroll the page. Two fingers move and zoom the drawing.
            .filter((event) => {
                if (event.type === 'wheel') { return event.ctrlKey || event.metaKey; }
                if (event.type.indexOf('touch') === 0) { return event.touches.length > 1; }
                return !event.button;
            })
            .on('zoom', (event) => { net.root.attr('transform', event.transform); });
        net.svg.call(net.zoom).on('dblclick.zoom', null);
        net.svg.on('click', () => { select(null); });
        net.drag = d3.drag()
            .on('drag', (event, d) => {
                if (!net.dragging) {
                    net.dragging = true;
                    net.sim.alphaTarget(0.2).restart();
                }
                d.fx = event.x;
                d.fy = event.y;
            })
            .on('end', () => {
                if (net.dragging) {
                    net.dragging = false;
                    net.sim.alphaTarget(0);
                    labelSides();
                    placeNames(net.gNodes.selectAll('g.cm-node'));
                    positionAll();
                }
            });
        const zoomBy = (factor) => {
            const target = reduceMotion ? net.svg : net.svg.transition().duration(180);
            target.call(net.zoom.scaleBy, factor);
        };
        $('map-zoom-in').addEventListener('click', () => zoomBy(1.3));
        $('map-zoom-out').addEventListener('click', () => zoomBy(1 / 1.3));
        $('map-zoom-fit').addEventListener('click', fit);
        net.ready = true;
    }

    if (typeof d3 === 'undefined') {
        const message = $('map-message');
        message.hidden = false;
        message.textContent = 'The network needs the D3 library, which did not load. The two tables have the relations and the values of the cases.';
        return;
    }
    initControls();
    initNetwork();
    readHash();
    $('map-controls').hidden = false;
    refresh();
})();
