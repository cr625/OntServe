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
