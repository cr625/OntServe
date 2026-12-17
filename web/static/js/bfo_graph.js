(() => {
    'use strict';
    const graph = document.getElementById('bfo-graph');
    if (!graph) return;

    const root = graph.dataset.root;
    const templates = graph.querySelector('template').content;
    const reset = graph.querySelector('#bfg-reset');
    const scroll = graph.querySelector('.bfg-scroll');
    const canvas = graph.querySelector('.bfg-canvas');
    const layer = graph.querySelector('.bfg-nodes');
    const lines = graph.querySelector('.bfg-edges g');
    const cards = new Map();
    for (const element of templates.children) {
        cards.set(element.dataset.key, {
            element, children: JSON.parse(element.dataset.children),
            parents: [], depth: Number(element.dataset.depth), shown: new Set()
        });
    }
    for (const [id, card] of cards) {
        for (const child of card.children) cards.get(child).parents.push(id);
    }

    const mounted = new Map();
    function drawEdges() {
        const bounds = canvas.getBoundingClientRect();
        const positions = new Map([...mounted].map(([id, el]) => [id, el.getBoundingClientRect()]));
        const edges = document.createDocumentFragment();
        for (const [id, child] of positions) {
            for (const parentId of cards.get(id).parents) {
                const parent = positions.get(parentId);
                if (!parent) continue;
                const x = child.left + child.width / 2 - bounds.left;
                const y = child.top - bounds.top;
                const px = parent.left + parent.width / 2 - bounds.left;
                const py = parent.bottom - bounds.top;
                const mid = py + Math.min(12, (y - py) / 2);
                const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
                path.dataset.parent = parentId;
                path.dataset.child = id;
                path.setAttribute('d', 'M' + x + ' ' + y + ' V' + mid + ' H' + px + ' V' + (py + 1));
                edges.append(path);
            }
        }
        lines.replaceChildren(edges);
        highlight(focusedCard());
    }

    function focusedCard() {
        return graph.querySelector('.bfg-card:focus-within') || graph.querySelector('.bfg-card:hover');
    }

    function highlight(element) {
        const ancestors = new Set();
        function trace(id) {
            if (ancestors.has(id) || !mounted.has(id)) return;
            ancestors.add(id);
            cards.get(id).parents.forEach(trace);
        }
        if (element) trace(element.dataset.key);
        for (const [id, el] of mounted) el.classList.toggle('bfg-traced', ancestors.has(id));
        for (const edge of lines.children) {
            edge.classList.toggle('bfg-traced', ancestors.has(edge.dataset.child) && ancestors.has(edge.dataset.parent));
        }
    }

    function addControl(card, action, text, label) {
        const button = document.createElement('button');
        button.type = 'button';
        button.dataset.action = action;
        button.textContent = text;
        button.setAttribute('aria-label', label + ' of ' + card.dataset.label);
        button.title = button.getAttribute('aria-label');
        card.querySelector('.bfg-actions').append(button);
    }

    function render() {
        const visible = new Set();
        function visit(id) {
            if (visible.has(id)) return;
            visible.add(id);
            cards.get(id).shown.forEach(visit);
        }
        visit(root);
        mounted.clear();
        // Keep one card per IRI. The deepest visible parent positions it;
        // every asserted edge between visible cards is drawn in the SVG.
        const branches = new Map();
        layer.replaceChildren();
        const ordered = [...visible].sort((a, b) => cards.get(a).depth - cards.get(b).depth);
        for (const id of ordered) {
            const node = cards.get(id);
            const el = node.element.cloneNode(true);
            mounted.set(id, el);
            const branch = document.createElement('div');
            branch.className = 'bfg-branch';
            branch.append(el);
            const parent = node.parents.filter(key => branches.has(key))
                .sort((a, b) => cards.get(b).depth - cards.get(a).depth)[0];
            if (parent) {
                const owner = branches.get(parent);
                let children = owner.querySelector(':scope > .bfg-children');
                if (!children) {
                    children = document.createElement('div');
                    children.className = 'bfg-children';
                    owner.append(children);
                }
                children.append(branch);
            } else {
                layer.append(branch);
            }
            branches.set(id, branch);
            const hidden = node.children.length - node.shown.size;
            if (hidden) addControl(el, 'expand', '+ ' + hidden, 'Show ' + hidden + (hidden === 1 ? ' subclass' : ' subclasses'));
            if (node.shown.size) addControl(el, 'collapse', '−', 'Collapse subclasses');
        }
        graph.querySelector('#bfg-status').textContent = visible.size + ' classes in the graph.';
        drawEdges();
    }

    function showPaths(classIri = '') {
        for (const card of cards.values()) card.shown.clear();
        const seen = new Set();
        function addAncestors(id) {
            if (seen.has(id)) return;
            seen.add(id);
            for (const parent of cards.get(id).parents) {
                cards.get(parent).shown.add(id);
                addAncestors(parent);
            }
        }
        const targets = classIri ? [classIri] : JSON.parse(graph.dataset.examples);
        if (targets.length) targets.forEach(addAncestors);
        else cards.get(root).shown = new Set(cards.get(root).children);
        reset.disabled = !classIri;
        render();
        scroll.scrollLeft = Math.max(0, (scroll.scrollWidth - scroll.clientWidth) / 2);
    }

    layer.addEventListener('click', event => {
        const button = event.target.closest('button[data-action]');
        if (!button) return;
        const el = button.closest('.bfg-card');
        const left = el.getBoundingClientRect().left;
        const id = el.dataset.key;
        const node = cards.get(id);
        node.shown = new Set(button.dataset.action === 'expand' ? node.children : []);
        reset.disabled = false;
        render();
        const updated = mounted.get(id);
        scroll.scrollLeft += updated.getBoundingClientRect().left - left;
        updated.querySelector('button').focus({preventScroll: true});
    });
    for (const type of ['pointerover', 'focusin']) {
        layer.addEventListener(type, event => highlight(event.target.closest('.bfg-card')));
    }
    for (const type of ['pointerout', 'focusout']) {
        layer.addEventListener(type, event => highlight(event.relatedTarget?.closest?.('.bfg-card')));
    }
    const picker = graph.querySelector('.bfg-picker');
    const input = picker.querySelector('input');
    const toggle = picker.querySelector('.bfg-toggle');
    const popup = picker.querySelector('.bfg-popup');
    const list = picker.querySelector('[role="listbox"]');
    const empty = picker.querySelector('.bfg-empty');
    const options = Array.from(list.children);
    const normalize = text => text.trim().toLowerCase().replace(/\s+/g, ' ');
    const labels = new Map(options.map(option => [option, normalize(option.textContent)]));
    let selected = options[0];
    let active = null;

    function setActive(option) {
        if (active) active.setAttribute('aria-selected', 'false');
        active = option;
        if (!option) {
            input.removeAttribute('aria-activedescendant');
            return;
        }
        option.setAttribute('aria-selected', 'true');
        input.setAttribute('aria-activedescendant', option.id);
        const top = option.offsetTop;
        if (top < list.scrollTop) list.scrollTop = top;
        else if (top + option.offsetHeight > list.scrollTop + list.clientHeight) {
            list.scrollTop = top + option.offsetHeight - list.clientHeight;
        }
    }

    function openList(query = '') {
        const term = normalize(query);
        const words = term.split(' ').filter(Boolean);
        const matches = term ? options.slice(1).filter(option =>
            words.every(word => labels.get(option).includes(word))) : options;
        if (term) {
            // Prefer a class named by the query over a match in its module name.
            const rank = option => {
                const name = normalize(option.dataset.label);
                if (name === term) return 0;
                return name.startsWith(term) ? 1 : 2;
            };
            matches.sort((a, b) => rank(a) - rank(b));
        }
        list.replaceChildren(...matches);
        popup.hidden = false;
        empty.hidden = matches.length > 0;
        input.setAttribute('aria-expanded', 'true');
        toggle.setAttribute('aria-label', 'Toggle class list');
        list.scrollTop = 0;
        setActive(words.length ? matches[0] : selected);
    }

    function closeList() {
        popup.hidden = true;
        input.setAttribute('aria-expanded', 'false');
        toggle.setAttribute('aria-label', 'Show all classes');
        input.value = selected.textContent.trim();
        setActive(null);
    }

    function choose(option) {
        selected = option;
        closeList();
        showPaths(option.dataset.key);
        input.focus();
        input.select();
    }

    input.addEventListener('focus', () => input.select());
    input.addEventListener('click', () => {
        if (input.value === selected.textContent.trim()) input.value = '';
        if (popup.hidden) openList(input.value);
    });
    input.addEventListener('input', () => openList(input.value));
    input.addEventListener('keydown', event => {
        if (event.isComposing) return;
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault();
            if (popup.hidden) { openList(); return; }
            if (!active) return;
            const next = event.key === 'ArrowDown' ? active.nextElementSibling : active.previousElementSibling;
            if (next) setActive(next);
        } else if (event.key === 'Enter' && !popup.hidden) {
            event.preventDefault();
            if (active) choose(active);
        } else if (event.key === 'Escape' && !popup.hidden) {
            event.preventDefault();
            closeList();
            input.select();
        }
    });
    // Preserve input focus while choosing with a mouse. Touch scrolling stays native.
    picker.addEventListener('mousedown', event => {
        if (event.target !== input) event.preventDefault();
    });
    toggle.addEventListener('click', () => {
        input.focus();
        if (popup.hidden || (input.value && input.value !== selected.textContent.trim())) {
            input.value = selected.textContent.trim();
            openList();
        } else closeList();
        input.select();
    });
    list.addEventListener('click', event => {
        const option = event.target.closest('[role="option"]');
        if (option) choose(option);
    });
    input.addEventListener('blur', closeList);
    document.addEventListener('pointerdown', event => {
        if (!popup.hidden && !picker.contains(event.target)) closeList();
    });
    reset.addEventListener('click', () => choose(options[0]));
    showPaths();
    new ResizeObserver(drawEdges).observe(canvas);
})();
