    function wolframLookup() {
        const query = document.getElementById('wolframQuery').value.trim();
        const context = document.getElementById('wolframContext').value.trim();
        const btn = document.getElementById('wolframBtn');
        const responseEl = document.getElementById('wolframResponse');
        const errorEl = document.getElementById('wolframError');

        if (!query) return;

        const message = context ? 'In the context of ' + context + ': ' + query : query;

        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Looking up...';
        responseEl.classList.add('d-none');
        errorEl.classList.add('d-none');

        fetch(window.ENTITY_DETAIL.wolframQueryUrl, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message: message})
        })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                responseEl.innerHTML = (typeof marked !== 'undefined' && marked.parse)
                    ? marked.parse(data.content)
                    : data.content;
                responseEl.classList.remove('d-none');
            } else {
                errorEl.textContent = data.error || 'Lookup failed.';
                errorEl.classList.remove('d-none');
            }
        })
        .catch(err => {
            errorEl.textContent = 'Network error: ' + err.message;
            errorEl.classList.remove('d-none');
        })
        .finally(() => {
            btn.disabled = false;
            btn.innerHTML = 'Look up';
        });
    }

    function toggleEditMode() {
        const display = document.getElementById('displayMode');
        const edit = document.getElementById('editMode');
        const btn = document.getElementById('editToggleBtn');
        if (!edit) return;

        const isEditing = !edit.classList.contains('d-none');
        if (isEditing) {
            edit.classList.add('d-none');
            display.classList.remove('d-none');
            btn.innerHTML = '<i class="bi bi-pencil"></i> Edit';
            btn.classList.remove('btn-secondary');
            btn.classList.add('btn-outline-warning');
        } else {
            edit.classList.remove('d-none');
            display.classList.add('d-none');
            btn.innerHTML = '<i class="bi bi-x-lg"></i> Cancel';
            btn.classList.remove('btn-outline-warning');
            btn.classList.add('btn-secondary');
        }
    }

    function saveEntity() {
        const label = document.getElementById('editLabel').value.trim();
        const comment = document.getElementById('editComment').value.trim();
        const errorEl = document.getElementById('editError');
        const successEl = document.getElementById('editSuccess');

        errorEl.classList.add('d-none');
        successEl.classList.add('d-none');

        fetch(window.ENTITY_DETAIL.entityApiUrl, {
            method: 'PUT',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({label: label, comment: comment})
        })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                successEl.textContent = 'Entity updated. Content hash: ' + data.content_hash.substring(0, 12) + '...';
                successEl.classList.remove('d-none');
                setTimeout(() => location.reload(), 1200);
            } else {
                errorEl.textContent = data.error || 'Update failed.';
                errorEl.classList.remove('d-none');
            }
        })
        .catch(err => {
            errorEl.textContent = 'Network error: ' + err.message;
            errorEl.classList.remove('d-none');
        });
    }

    // main.js (the global tooltip initializer) is not loaded on the entity page,
    // so the entity page initializes Bootstrap tooltips for its info icons here.
    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(function (el) {
            new bootstrap.Tooltip(el);
        });

        // Copy the TTL block to the clipboard, with success/failure feedback.
        var ttlCopyBtn = document.getElementById('ttlCopyBtn');
        if (ttlCopyBtn) {
            ttlCopyBtn.addEventListener('click', function () {
                var icon = ttlCopyBtn.querySelector('i');
                var ttl = document.getElementById('ttlContent').textContent;
                navigator.clipboard.writeText(ttl).then(function () {
                    icon.className = 'bi bi-clipboard-check';
                    ttlCopyBtn.classList.replace('btn-outline-secondary', 'btn-success');
                    setTimeout(function () {
                        icon.className = 'bi bi-clipboard';
                        ttlCopyBtn.classList.replace('btn-success', 'btn-outline-secondary');
                    }, 1500);
                }, function () {
                    icon.className = 'bi bi-clipboard-x';
                    ttlCopyBtn.classList.replace('btn-outline-secondary', 'btn-danger');
                    setTimeout(function () {
                        icon.className = 'bi bi-clipboard';
                        ttlCopyBtn.classList.replace('btn-danger', 'btn-outline-secondary');
                    }, 1500);
                });
            });
        }
    });

// A cross-origin text file can be served inline even by the archive's download URL.
// Save the archive response under its recorded filename on an ordinary click.
for (const link of document.querySelectorAll('.evidence-download a[data-save-text]')) {
    link.addEventListener('click', async (event) => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        if (link.getAttribute('aria-busy') === 'true') return;
        link.setAttribute('aria-busy', 'true');
        try {
            const response = await fetch(link.href, {credentials: 'omit'});
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const blobUrl = URL.createObjectURL(await response.blob());
            const save = document.createElement('a');
            save.href = blobUrl;
            save.download = link.download;
            document.body.appendChild(save);
            save.click();
            save.remove();
            setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
        } catch {
            window.location.assign(link.href);
        } finally {
            link.removeAttribute('aria-busy');
        }
    });
}
