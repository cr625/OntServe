// The graph page of a collection (collection_graph.html): while a card has the
// pointer or the focus, its lines are drawn again above the others, and the
// cards at their other ends are marked.
(function () {
    'use strict';

    const graph = document.querySelector('svg.cg-graph');
    const base = graph && graph.querySelector('.cg-lines');
    if (!base) {
        return;
    }
    const lines = Array.from(base.querySelectorAll('.cg-line'));
    const cards = Array.from(graph.querySelectorAll('.cg-card'));
    const overlay = document.createElementNS('http://www.w3.org/2000/svg', 'g');
    overlay.setAttribute('class', 'cg-lines cg-on');
    base.after(overlay);

    function emphasise(key) {
        overlay.replaceChildren();
        const near = new Set();
        if (key) {
            lines.forEach((line) => {
                const source = line.dataset.source;
                const target = line.dataset.target;
                if (source !== key && target !== key) {
                    return;
                }
                near.add(source).add(target);
                const copy = line.cloneNode(true);
                copy.querySelector('polyline').setAttribute('marker-end', 'url(#cg-head-on)');
                overlay.append(copy);
            });
        }
        graph.classList.toggle('cg-focused', overlay.childElementCount > 0);
        cards.forEach((card) => {
            card.classList.toggle('cg-near', card.dataset.card !== key && near.has(card.dataset.card));
        });
    }

    cards.forEach((card) => {
        const key = card.dataset.card;
        card.addEventListener('mouseenter', () => emphasise(key));
        card.addEventListener('mouseleave', () => emphasise(null));
        card.addEventListener('focus', () => emphasise(key));
        card.addEventListener('blur', () => emphasise(null));
    });
})();
