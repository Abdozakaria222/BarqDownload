/* Barq Download – runs for a moment inside a YouTube page: the qualities that the page's own player already knows,
   so the video button can list them at once (the program then downloads with yt-dlp as usual).
   The answer is text (JSON) or null; the last line is the value the browser gives back. */
(() => {
  // Firefox runs this beside the page: wrappedJSObject is the page itself. Chrome and Edge run it in the page.
  const W = (typeof window.wrappedJSObject !== "undefined" && window.wrappedJSObject) || window;
  let want = null;
  try {
    const u = new URL(location.href);
    if (u.pathname === "/watch") want = u.searchParams.get("v");
    const m = u.pathname.match(/^\/(?:shorts|embed|live)\/([\w-]{11})/);
    if (m) want = m[1];
  } catch (e) { /* no address */ }
  const fits = r => r && r.videoDetails && (!want || r.videoDetails.videoId === want) ? r : null;
  let resp = null;
  try {
    for (const id of ["movie_player", "shorts-player"]) {
      const el = W.document.getElementById(id);
      if (el && typeof el.getPlayerResponse === "function") {
        resp = fits(el.getPlayerResponse());
        if (resp) break;
      }
    }
    if (!resp) resp = fits(W.ytInitialPlayerResponse);
  } catch (e) { resp = null; }
  if (!resp) return null;
  // Each part is written by the page's own JSON (in Firefox an object made here cannot be handed to the page).
  const js = x => (x === undefined || x === null) ? "null" : W.JSON.stringify(x);
  try {
    return '{"id":' + JSON.stringify(String(resp.videoDetails.videoId)) + ',"d":' + js(resp.videoDetails) +
           ',"s":' + js(resp.streamingData) + ',"p":' + js(resp.playabilityStatus) + "}";
  } catch (e) {
    return null;
  }
})();
