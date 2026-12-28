// Tests of the browser extension's video button on YouTube (run with: node tests/extension_test.js).
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const assert = require("assert");

const ext = path.join(__dirname, "..", "extension");

// ---------------------------------------------------------------- ytpage.js: reads the player of the page
const page = fs.readFileSync(path.join(ext, "ytpage.js"), "utf8");

function runPage(href, players, initial, firefox) {
  const pageWorld = {document: {getElementById: id => players[id] || null}, ytInitialPlayerResponse: initial, JSON};
  const sandbox = {window: firefox ? {wrappedJSObject: pageWorld} : pageWorld, location: {href}, URL, JSON};
  return vm.runInNewContext(page, sandbox);
}

const resp = id => ({videoDetails: {videoId: id, title: "t"}, playabilityStatus: {status: "OK"},
                     streamingData: {adaptiveFormats: [{itag: 137, height: 1080, mimeType: "video/mp4"}]}});
const player = r => ({getPlayerResponse: () => r});

let got = JSON.parse(runPage("https://www.youtube.com/watch?v=I09Fhw8CrR0&t=21s", {movie_player: player(resp("I09Fhw8CrR0"))}));
assert.strictEqual(got.id, "I09Fhw8CrR0");
assert.strictEqual(got.s.adaptiveFormats[0].itag, 137);
got = JSON.parse(runPage("https://www.youtube.com/watch?v=AAAAAAAAAAA", {movie_player: player(resp("BBBBBBBBBBB"))}, resp("AAAAAAAAAAA")));
assert.strictEqual(got.id, "AAAAAAAAAAA", "a player still on the last video is passed over");
assert.strictEqual(runPage("https://www.youtube.com/watch?v=AAAAAAAAAAA", {movie_player: player(resp("BBBBBBBBBBB"))}), null);
got = JSON.parse(runPage("https://www.youtube.com/shorts/CCCCCCCCCCC", {"shorts-player": player(resp("CCCCCCCCCCC"))}));
assert.strictEqual(got.id, "CCCCCCCCCCC");
got = JSON.parse(runPage("https://www.youtube.com/watch?v=I09Fhw8CrR0", {movie_player: player(resp("I09Fhw8CrR0"))}, null, true));
assert.strictEqual(got.id, "I09Fhw8CrR0", "Firefox: through wrappedJSObject");
assert.strictEqual(runPage("https://www.youtube.com/watch?v=I09Fhw8CrR0", {movie_player: {getPlayerResponse: () => { throw new Error("x"); }}}), null);

// ---------------------------------------------------------------- content.js: the list of qualities
const content = fs.readFileSync(path.join(ext, "content.js"), "utf8");
const from = content.indexOf("  function codecOf(");
const to = content.indexOf("  function showQuick(");
assert.ok(from > 0 && to > from, "quickFormats is in content.js");
const ctx = {document: {title: "Page"}};
vm.runInNewContext(content.slice(from, to) + "\nthis.quickFormats = quickFormats;", ctx);
const quickFormats = ctx.quickFormats;

const fmt = (itag, mime, w, h, fps, size, label) => ({itag, mimeType: mime, width: w, height: h, fps, contentLength: String(size),
                                                     qualityLabel: label, bitrate: size / 70, approxDurationMs: "563000"});
const text = r => JSON.stringify({id: r.videoDetails.videoId, d: r.videoDetails, s: r.streamingData, p: r.playabilityStatus});
const video = {
  videoDetails: {videoId: "I09Fhw8CrR0", title: "ازاي تتعلم انجليزي", lengthSeconds: "563"},
  playabilityStatus: {status: "OK"},
  streamingData: {
    formats: [fmt(18, 'video/mp4; codecs="avc1.42001E, mp4a.40.2"', 640, 360, 30, 30000000, "360p")],
    adaptiveFormats: [
      fmt(137, 'video/mp4; codecs="avc1.640028"', 1920, 1080, 30, 150000000, "1080p"),
      fmt(248, 'video/webm; codecs="vp9"', 1920, 1080, 30, 120000000, "1080p"),
      fmt(399, 'video/mp4; codecs="av01.0.08M.08"', 1920, 1080, 30, 90000000, "1080p"),
      fmt(136, 'video/mp4; codecs="avc1.4d401f"', 1280, 720, 30, 80000000, "720p"),
      fmt(247, 'video/webm; codecs="vp9"', 1280, 720, 30, 60000000, "720p"),
      {itag: 140, mimeType: 'audio/mp4; codecs="mp4a.40.2"', bitrate: 130000, contentLength: "9100000"},
      {itag: 140, mimeType: 'audio/mp4; codecs="mp4a.40.2"', bitrate: 131000, contentLength: "9200000", isDrc: true},
      {itag: 251, mimeType: 'audio/webm; codecs="opus"', bitrate: 140000, contentLength: "9500000"},
    ],
  },
};
const q = quickFormats(text(video));
assert.strictEqual(q.title, "ازاي تتعلم انجليزي");
assert.deepStrictEqual(Array.from(q.rows, r => r.height), [1080, 720, 360]);
assert.strictEqual(q.rows[0].label, "1080p Full HD");
assert.strictEqual(q.rows[0].codec, "AV1", "like yt-dlp: MP4 first, then AV1");
assert.strictEqual(q.rows[0].size, 90000000 + 9100000, "picture + the M4A sound");
assert.strictEqual(q.rows[2].size, 30000000, "a format with its own sound gets no sound added");
assert.strictEqual(q.audioSize, 9100000, "the normal M4A sound, not the DRC one");

const vertical = {videoDetails: {videoId: "abcdefghijk", title: "short", lengthSeconds: "30"}, playabilityStatus: {status: "OK"},
                  streamingData: {adaptiveFormats: [fmt(137, 'video/mp4; codecs="avc1.640028"', 1080, 1920, 30, 9000000, "1080p")]}};
const v = quickFormats(text(vertical));
assert.strictEqual(v.rows[0].height, 1920, "the height yt-dlp filters on");
assert.strictEqual(v.rows[0].label, "1080p Full HD");

const none = [
  '{"d":{"isLive":true},"s":{"adaptiveFormats":[{"mimeType":"video/mp4","height":720}]}}',
  '{"d":{},"s":null}',
  "not json",
  '{"d":{"lengthSeconds":"5"},"s":{"adaptiveFormats":[{"mimeType":"video/mp4","height":720,"drmFamilies":["WIDEVINE"]}]},"p":{"status":"OK"}}',
  '{"d":{"lengthSeconds":"5"},"s":{"adaptiveFormats":[{"mimeType":"video/mp4","height":720}]},"p":{"status":"LOGIN_REQUIRED"}}',
];
none.forEach(t => assert.strictEqual(quickFormats(t), null, t));

// ---------------------------------------------------------------- every script of the extension can be read
for (const f of ["background.js", "content.js", "popup.js", "options.js", "ytpage.js"]) {
  new vm.Script(fs.readFileSync(path.join(ext, f), "utf8"), {filename: f});
}
console.log("EXTENSION TESTS PASSED");
