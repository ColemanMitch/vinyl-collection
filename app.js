"use strict";

// Sleeve colour pairs [background, foreground] used when a record has no cover image.
const PALETTES = [
  ["#c8553d", "#f4ede1"], ["#1f3a5f", "#f2c14e"], ["#2d6a4f", "#f4ede1"],
  ["#f2c14e", "#171310"], ["#171310", "#e07a5f"], ["#7b2d26", "#f6d8ae"],
  ["#3d405b", "#81b29a"], ["#e9dfcd", "#c8553d"], ["#5e548e", "#f4ede1"],
  ["#264653", "#e9c46a"], ["#f4a261", "#264653"], ["#0b3954", "#bfd7ea"],
];

const state = { records: [], q: "", genre: "All", sort: "artist" };

const $ = (id) => document.getElementById(id);

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[c]);
}

function hash(str) {
  let h = 2166136261;
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
}

// Sort key that ignores a leading "The ".
const sortName = (s) => String(s || "").replace(/^the\s+/i, "").toLowerCase();

function sleeveHTML(r) {
  const h = hash(`${r.artist}|${r.title}`);
  const [bg, fg] = PALETTES[h % PALETTES.length];
  const label = PALETTES[(h >>> 8) % PALETTES.length][0];
  // The drawn sleeve always renders; a cover image sits on top and removes itself if it fails to load.
  const art = `<div class="art p${(h >>> 4) % 5}" style="--bg:${bg};--fg:${fg}">
         <span class="art-title">${esc(r.title)}</span>
         <span class="art-artist">${esc(r.artist)}</span>
       </div>`;
  const img = r.cover
    ? `<img src="${esc(r.cover)}" alt="Cover of ${esc(r.title)}" loading="lazy" onerror="this.remove()">`
    : "";
  const inner = art + img;
  return `<div class="sleeve-wrap" style="--label:${label}">
            <div class="disc"></div>
            <div class="sleeve">${inner}</div>
          </div>`;
}

function filtered() {
  const q = state.q.trim().toLowerCase();
  let list = state.records.filter((r) => {
    if (state.genre !== "All" && r.genre !== state.genre) return false;
    if (!q) return true;
    return [r.artist, r.title, r.label, r.genre, r.notes, r.year]
      .some((v) => String(v ?? "").toLowerCase().includes(q));
  });
  const by = {
    artist: (a, b) => sortName(a.artist).localeCompare(sortName(b.artist)) || (a.year || 0) - (b.year || 0),
    title: (a, b) => sortName(a.title).localeCompare(sortName(b.title)),
    "year-asc": (a, b) => (a.year || 9999) - (b.year || 9999),
    "year-desc": (a, b) => (b.year || 0) - (a.year || 0),
    added: (a, b) => String(b.added || "").localeCompare(String(a.added || "")),
  }[state.sort];
  return list.slice().sort(by);
}

function renderStats() {
  const rs = state.records;
  const artists = new Set(rs.map((r) => r.artist)).size;
  const genres = new Set(rs.map((r) => r.genre).filter(Boolean)).size;
  const years = rs.map((r) => r.year).filter(Number.isFinite);
  const span = years.length ? `${Math.min(...years)}&ndash;${Math.max(...years)}` : "&mdash;";
  $("stats").innerHTML = [
    ["Records", rs.length], ["Artists", artists], ["Genres", genres], ["Years", span],
  ].map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("");
}

function renderGenres() {
  const counts = {};
  state.records.forEach((r) => { if (r.genre) counts[r.genre] = (counts[r.genre] || 0) + 1; });
  const names = ["All", ...Object.keys(counts).sort()];
  $("genres").innerHTML = names.map((g) =>
    `<button class="chip" type="button" data-genre="${esc(g)}" aria-pressed="${g === state.genre}">
       ${esc(g)}${g === "All" ? "" : ` <span aria-hidden="true">${counts[g]}</span>`}
     </button>`).join("");
}

function renderCrate() {
  const list = filtered();
  $("result-count").textContent =
    `Showing ${list.length} of ${state.records.length} record${state.records.length === 1 ? "" : "s"}`;
  $("empty").hidden = list.length > 0;
  $("crate").innerHTML = list.map((r) => {
    const i = state.records.indexOf(r);
    return `<li>
      <button class="sleeve-btn" type="button" data-i="${i}" aria-label="${esc(r.title)} by ${esc(r.artist)}">
        ${sleeveHTML(r)}
        <p class="meta-title">${esc(r.title)}</p>
        <p class="meta-sub">${esc(r.artist)} <span class="meta-year">${esc(r.year ?? "")}</span></p>
      </button>
    </li>`;
  }).join("");
}

function openDetail(r) {
  const facts = [
    ["Year", r.year], ["Genre", r.genre], ["Label", r.label], ["Format", r.format],
    ["Vinyl", r.vinyl], ["Condition", r.condition], ["Added", r.added],
  ].filter(([, v]) => v !== undefined && v !== null && v !== "");
  const link = r.discogs
    ? `<p><a href="${esc(r.discogs)}" target="_blank" rel="noopener">View on Discogs &rarr;</a></p>` : "";
  $("detail-body").innerHTML = `
    ${sleeveHTML(r)}
    <div>
      <h2 id="detail-title">${esc(r.title)}</h2>
      <p class="by">${esc(r.artist)}</p>
      <dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      ${r.notes ? `<p class="notes">${esc(r.notes)}</p>` : ""}
      ${link}
    </div>`;
  $("detail").showModal();
}

function render() { renderStats(); renderGenres(); renderCrate(); }

async function init() {
  try {
    const res = await fetch("records.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.records = await res.json();
  } catch (err) {
    $("empty").hidden = false;
    $("empty").textContent = `Could not load records.json (${err.message}). Check that the file is valid JSON.`;
    return;
  }
  render();

  $("search").addEventListener("input", (e) => { state.q = e.target.value; renderCrate(); });
  $("sort").addEventListener("change", (e) => { state.sort = e.target.value; renderCrate(); });
  $("genres").addEventListener("click", (e) => {
    const b = e.target.closest("[data-genre]");
    if (!b) return;
    state.genre = b.dataset.genre;
    renderGenres();
    renderCrate();
  });
  $("crate").addEventListener("click", (e) => {
    const b = e.target.closest("[data-i]");
    if (b) openDetail(state.records[Number(b.dataset.i)]);
  });
  // Close the dialog when the backdrop is clicked.
  $("detail").addEventListener("click", (e) => { if (e.target === $("detail")) $("detail").close(); });
}

init();
