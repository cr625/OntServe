// Existing map links identify the selected case in the fragment.
const bookmark = new URL(location.href);
const legacyCase = new URLSearchParams(bookmark.hash.slice(1)).get("case");
if (legacyCase && !bookmark.searchParams.has("subject")) {
  bookmark.searchParams.set("subject", legacyCase);
  bookmark.hash = "";
  location.replace(bookmark);
}
