// Dielify desktop screens. Plain JS, no build step.
// Safety: text from YouTube (titles, names) is only ever set with textContent via h(),
// never as HTML, because this window holds the PC-only key.
"use strict";

// --- key + API ---------------------------------------------------------------------
// "#t=<key>&go=album:12" opens that screen at start (used for screenshots of each screen)
const GO = (location.hash.match(/[#&]go=([\w:-]+)/) || [])[1] || null;
const PLAYING = /[#&]playing(&|$)/.test(location.hash);  // screenshots: something in the player bar
const KEY = (() => {
  const m = location.hash.match(/t=([\w-]+)/);
  if (m) {
    sessionStorage.setItem("dielify-key", m[1]);
    history.replaceState(null, "", location.pathname);  // keep the key out of the address
  }
  return sessionStorage.getItem("dielify-key");
})();

async function api(path, opts = {}) {
  const r = await fetch(path, {
    ...opts,
    headers: { "Authorization": `Bearer ${KEY}`, "Content-Type": "application/json", ...(opts.headers || {}) },
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (r.status === 204) return null;
  if (r.status === 401) throw new Error("This window lost its connection to Dielify. Quit Dielify from the tray icon and open it again.");
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : `Something went wrong on the PC (error ${r.status}). Try again.`);
  return data;
}
const media = (url, size) => url && `${url}${url.includes("?") ? "&" : "?"}token=${encodeURIComponent(KEY)}${size ? `&size=${size}` : ""}`;
const desktopApp = () => window.pywebview && window.pywebview.api;

// --- tiny DOM helpers ----------------------------------------------------------------
function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}
const $ = (id) => document.getElementById(id);

// --- icons (Material Symbols paths, drawn inline: no fonts or files to load) ------------------
const ICONS = {
  merge: "M17 20.41L18.41 19 15 15.59 13.59 17 17 20.41zM7.5 8H11v5.59L5.59 19 7 20.41l6-6V8h3.5L12 3.5 7.5 8z",
  split: "M14 4l2.29 2.29-2.88 2.88 1.42 1.42 2.88-2.88L20 10V4zm-4 0H4v6l2.29-2.29 4.71 4.7V20h2v-8.41l-5.29-5.3z",
  home: "M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z",
  explore: "M12 10.9c-.61 0-1.1.49-1.1 1.1s.49 1.1 1.1 1.1c.61 0 1.1-.49 1.1-1.1s-.49-1.1-1.1-1.1zM12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm2.19 12.19L6 18l3.81-8.19L18 6l-3.81 8.19z",
  library: "M4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6zm16-4H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-1 9h-4v4h-2v-4H9V9h4V5h2v4h4v2z",
  groups: "M12 12.75c1.63 0 3.07.39 4.24.9 1.08.48 1.76 1.56 1.76 2.73V18H6v-1.61c0-1.18.68-2.26 1.76-2.73 1.17-.52 2.61-.91 4.24-.91zM4 13c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm1.13 1.1c-.37-.06-.74-.1-1.13-.1-.99 0-1.93.21-2.78.58C.48 14.9 0 15.62 0 16.43V18h4.5v-1.61c0-.83.23-1.61.63-2.29zM20 13c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm4 3.43c0-.81-.48-1.53-1.22-1.85-.85-.37-1.79-.58-2.78-.58-.39 0-.76.04-1.13.1.4.68.63 1.46.63 2.29V18H24v-1.57zM12 6c1.66 0 3 1.34 3 3s-1.34 3-3 3-3-1.34-3-3 1.34-3 3-3z",
  insights: "M21 8c-1.45 0-2.26 1.44-1.93 2.51l-3.55 3.56c-.3-.09-.74-.09-1.04 0l-2.55-2.55C12.27 10.45 11.46 9 10 9c-1.45 0-2.27 1.44-1.93 2.52l-4.56 4.55C2.44 15.74 1 16.55 1 18c0 1.1.9 2 2 2 1.45 0 2.26-1.44 1.93-2.51l4.55-4.56c.3.09.74.09 1.04 0l2.55 2.55C12.73 16.55 13.54 18 15 18c1.45 0 2.27-1.44 1.93-2.52l3.56-3.55c1.07.33 2.51-.48 2.51-1.93 0-1.1-.9-2-2-2z",
  notifications: "M12 22c1.1 0 2-.9 2-2h-4c0 1.1.89 2 2 2zm6-6v-5c0-3.07-1.64-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.63 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z",
  help: "M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 17h-2v-2h2v2zm2.07-7.75l-.9.92C13.45 12.9 13 13.5 13 15h-2v-.5c0-1.1.45-2.1 1.17-2.83l1.24-1.26c.37-.36.59-.86.59-1.41 0-1.1-.9-2-2-2s-2 .9-2 2H8c0-2.21 1.79-4 4-4s4 1.79 4 4c0 .88-.36 1.68-.93 2.25z",
  settings: "M19.14 12.94c.04-.3.06-.61.06-.94 0-.32-.02-.64-.07-.94l2.03-1.58a.49.49 0 0 0 .12-.61l-1.92-3.32a.488.488 0 0 0-.59-.22l-2.39.96c-.5-.38-1.03-.7-1.62-.94l-.36-2.54a.484.484 0 0 0-.48-.41h-3.84c-.24 0-.43.17-.47.41l-.36 2.54c-.59.24-1.13.57-1.62.94l-2.39-.96c-.22-.08-.47 0-.59.22L2.74 8.87c-.12.21-.08.47.12.61l2.03 1.58c-.05.3-.09.63-.09.94s.02.64.07.94l-2.03 1.58a.49.49 0 0 0-.12.61l1.92 3.32c.12.22.37.29.59.22l2.39-.96c.5.38 1.03.7 1.62.94l.36 2.54c.05.24.24.41.48.41h3.84c.24 0 .44-.17.47-.41l.36-2.54c.59-.24 1.13-.56 1.62-.94l2.39.96c.22.08.47 0 .59-.22l1.92-3.32c.12-.22.07-.47-.12-.61l-2.01-1.58zM12 15.6c-1.98 0-3.6-1.62-3.6-3.6s1.62-3.6 3.6-3.6 3.6 1.62 3.6 3.6-1.62 3.6-3.6 3.6z",
  search: "M15.5 14h-.79l-.28-.27A6.471 6.471 0 0 0 16 9.5 6.5 6.5 0 1 0 9.5 16c1.61 0 3.09-.59 4.23-1.57l.27.28v.79l5 4.99L20.49 19l-4.99-5zm-6 0C7.01 14 5 11.99 5 9.5S7.01 5 9.5 5 14 7.01 14 9.5 11.99 14 9.5 14z",
  volume: "M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z",
  more: "M6 10c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm12 0c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm-6 0c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z",
  equalizer: "M10 20h4V4h-4v16zm-6 0h4v-8H4v8zM16 9v11h4V9h-4z",
  expand: "M7.41 15.41L12 10.83l4.59 4.58L18 14l-6-6-6 6z",
  collapse: "M16.59 8.59L12 13.17 7.41 8.59 6 10l6 6 6-6z",
  noTaste: "M12 7c2.76 0 5 2.24 5 5 0 .65-.13 1.26-.36 1.83l2.92 2.92c1.51-1.26 2.7-2.89 3.43-4.75-1.73-4.39-6-7.5-11-7.5-1.4 0-2.74.25-3.98.7l2.16 2.16C10.74 7.13 11.35 7 12 7zM2 4.27l2.28 2.28.46.46C3.08 8.3 1.78 10.02 1 12c1.73 4.39 6 7.5 11 7.5 1.55 0 3.03-.3 4.38-.84l.42.42L19.73 22 21 20.73 3.27 3 2 4.27zM7.53 9.8l1.55 1.55c-.05.21-.08.43-.08.65 0 1.66 1.34 3 3 3 .22 0 .44-.03.65-.08l1.55 1.55c-.67.33-1.41.53-2.2.53-2.76 0-5-2.24-5-5 0-.79.2-1.53.53-2.2zm4.31-.78l3.15 3.15.02-.16c0-1.66-1.34-3-3-3l-.17.01z",
  personAdd: "M15 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm-9-2V7H4v3H1v2h3v3h2v-3h3v-2H6zm9 4c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z",
  play: "M8 5v14l11-7z",
  add: "M19 13h-6v6h-2v-6H5v-2h6V5h2v6h6v2z",
  link: "M3.9 12c0-1.71 1.39-3.1 3.1-3.1h4V7H7c-2.76 0-5 2.24-5 5s2.24 5 5 5h4v-1.9H7c-1.71 0-3.1-1.39-3.1-3.1zM8 13h8v-2H8v2zm9-6h-4v1.9h4c1.71 0 3.1 1.39 3.1 3.1s-1.39 3.1-3.1 3.1h-4V17h4c2.76 0 5-2.24 5-5s-2.24-5-5-5z",
  tv: "M21 3H3c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h5v2h8v-2h5c1.1 0 1.99-.9 1.99-2L23 5c0-1.1-.9-2-2-2zm0 14H3V5h18v12z",
  heart: "M12 21.35l-1.45-1.32C5.4 15.36 2 12.28 2 8.5 2 5.42 4.42 3 7.5 3c1.74 0 3.41.81 4.5 2.09C13.09 3.81 14.76 3 16.5 3 19.58 3 22 5.42 22 8.5c0 3.78-3.4 6.86-8.55 11.54L12 21.35z",
  heartOutline: "M16.5 3c-1.74 0-3.41.81-4.5 2.09C10.91 3.81 9.24 3 7.5 3 4.42 3 2 5.42 2 8.5c0 3.78 3.4 6.86 8.55 11.54L12 21.35l1.45-1.32C18.6 15.36 22 12.28 22 8.5 22 5.42 19.58 3 16.5 3zm-4.4 15.55l-.1.1-.1-.1C7.14 14.24 4 11.39 4 8.5 4 6.5 5.5 5 7.5 5c1.54 0 3.04.99 3.57 2.36h1.87C13.46 5.99 14.96 5 16.5 5c2 0 3.5 1.5 3.5 3.5 0 2.89-3.14 5.74-7.9 10.05z",
  video: "M21 3H3c-1.11 0-2 .89-2 2v12c0 1.1.89 2 2 2h5v2h8v-2h5c1.1 0 1.99-.9 1.99-2L23 5c0-1.11-.9-2-2-2zm0 14H3V5h18v12zm-5-6l-7 4V7z",
  radio: "M3.24 6.15C2.51 6.43 2 7.17 2 8v12c0 1.1.89 2 2 2h16c1.11 0 2-.9 2-2V8c0-1.11-.89-2-2-2H8.3l8.26-3.34L15.88 1 3.24 6.15zM7 20c-1.66 0-3-1.34-3-3s1.34-3 3-3 3 1.34 3 3-1.34 3-3 3zm13-8h-2v-2h-2v2H4V8h16v4z",
  album: "M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm0 14.5c-2.49 0-4.5-2.01-4.5-4.5S9.51 7.5 12 7.5s4.5 2.01 4.5 4.5-2.01 4.5-4.5 4.5zm0-5.5c-.55 0-1 .45-1 1s.45 1 1 1 1-.45 1-1-.45-1-1-1z",
  person: "M12 12c2.21 0 4-1.79 4-4s-1.79-4-4-4-4 1.79-4 4 1.79 4 4 4zm0 2c-2.67 0-8 1.34-8 4v2h16v-2c0-2.66-5.33-4-8-4z",
  pause: "M6 19h4V5H6v14zm8-14v14h4V5h-4z",
  next: "M6 18l8.5-6L6 6v12zM16 6v12h2V6h-2z",
  prev: "M6 6h2v12H6zm3.5 6l8.5 6V6z",
  playlistAdd: "M14 10H3v2h11v-2zm0-4H3v2h11V6zm4 8v-4h-2v4h-4v2h4v4h2v-4h4v-2h-4zM3 16h7v-2H3v2z",
  download: "M19 9h-4V3H9v6H5l7 7 7-7zM5 18v2h14v-2H5z",
  check: "M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z",
  close: "M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z",
  up: "M4 12l1.41 1.41L11 7.83V20h2V7.83l5.58 5.59L20 12l-8-8-8 8z",
  down: "M20 12l-1.41-1.41L13 16.17V4h-2v12.17l-5.58-5.59L4 12l8 8 8-8z",
  remove: "M6 19c0 1.1.9 2 2 2h8c1.1 0 2-.9 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z",
  repeat: "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4z",
  repeatOne: "M7 7h10v3l4-4-4-4v3H5v6h2V7zm10 10H7v-3l-4 4 4 4v-3h12v-6h-2v4zm-4-2V9h-1l-2 1v1h1.5v4H13z",
  podcasts: "M14 12c0 .74-.4 1.38-1 1.72V22h-2v-8.28c-.6-.35-1-.98-1-1.72 0-1.1.9-2 2-2s2 .9 2 2zm-2-6c-3.31 0-6 2.69-6 6 0 1.74.75 3.31 1.94 4.4l1.42-1.42C8.53 14.25 8 13.19 8 12c0-2.21 1.79-4 4-4s4 1.79 4 4c0 1.19-.53 2.25-1.36 2.98l1.42 1.42C17.25 15.31 18 13.74 18 12c0-3.31-2.69-6-6-6zm0-4C6.48 2 2 6.48 2 12c0 2.85 1.2 5.41 3.11 7.24l1.42-1.42C4.98 16.36 4 14.29 4 12c0-4.41 3.59-8 8-8s8 3.59 8 8c0 2.29-.98 4.36-2.53 5.82l1.42 1.42C20.8 17.41 22 14.85 22 12c0-5.52-4.48-10-10-10z",
  replay: "M12 5V1L7 6l5 5V7c3.31 0 6 2.69 6 6s-2.69 6-6 6-6-2.69-6-6H4c0 4.42 3.58 8 8 8s8-3.58 8-8-3.58-8-8-8z",
  forward: "M12 5V1l5 5-5 5V7c-3.31 0-6 2.69-6 6s2.69 6 6 6 6-2.69 6-6h2c0 4.42-3.58 8-8 8s-8-3.58-8-8 3.58-8 8-8z",
  shuffle: "M10.59 9.17L5.41 4 4 5.41l5.17 5.17 1.42-1.41zM14.5 4l2.04 2.04L4 18.59 5.41 20 17.96 7.46 20 9.5V4h-5.5zm.33 9.41l-1.41 1.41 3.13 3.13L14.5 20H20v-5.5l-2.04 2.04-3.13-3.13z",
  devices: "M4 6h18V4H4c-1.1 0-2 .9-2 2v11H0v3h14v-3H4V6zm19 2h-6c-.55 0-1 .45-1 1v10c0 .55.45 1 1 1h6c.55 0 1-.45 1-1V9c0-.55-.45-1-1-1zm-1 9h-4v-7h4v7z",
  sync: "M12 4V1L8 5l4 4V6c3.31 0 6 2.69 6 6 0 1.01-.25 1.97-.7 2.8l1.46 1.46C19.54 15.03 20 13.57 20 12c0-4.42-3.58-8-8-8zm0 14c-3.31 0-6-2.69-6-6 0-1.01.25-1.97.7-2.8L5.24 7.74C4.46 8.97 4 10.43 4 12c0 4.42 3.58 8 8 8v3l4-4-4-4v3z",
  bookmark: "M17 3H7c-1.1 0-1.99.9-1.99 2L5 21l7-3 7 3V5c0-1.1-.9-2-2-2z",
  edit: "M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04c.39-.39.39-1.02 0-1.41l-2.34-2.34c-.39-.39-1.02-.39-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z",
  book: "M21 5c-1.11-.35-2.33-.5-3.5-.5-1.95 0-4.05.4-5.5 1.5-1.45-1.1-3.55-1.5-5.5-1.5S2.45 4.9 1 6v14.65c0 .25.25.5.5.5.1 0 .15-.05.25-.05C3.1 20.45 5.05 20 6.5 20c1.95 0 4.05.4 5.5 1.5 1.35-.85 3.8-1.5 5.5-1.5 1.65 0 3.35.3 4.75 1.05.1.05.15.05.25.05.25 0 .5-.25.5-.5V6c-.6-.45-1.25-.75-2-1zm0 13.5c-1.1-.35-2.3-.5-3.5-.5-1.7 0-4.15.65-5.5 1.5V8c1.35-.85 3.8-1.5 5.5-1.5 1.2 0 2.4.15 3.5.5v11.5z",
  upload: "M9 16h6v-6h4l-7-7-7 7h4zm-4 2h14v2H5z",
  folder: "M10 4H4c-1.1 0-1.99.9-1.99 2L2 18c0 1.1.9 2 2 2h16c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2h-8l-2-2z",
  undo: "M12.5 8c-2.65 0-5.05.99-6.9 2.6L2 7v9h9l-3.62-3.62c1.39-1.16 3.16-1.88 5.12-1.88 3.54 0 6.55 2.31 7.6 5.5l2.37-.78C21.08 11.03 17.15 8 12.5 8z",
  back: "M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z",
  bedtime: "M12.34 2.02C6.59 1.82 2 6.42 2 12c0 5.52 4.48 10 10 10 3.71 0 6.93-2.02 8.66-5.02-7.51-.25-12.09-8.43-8.32-14.96z",
  mic: "M12 14c1.66 0 2.99-1.34 2.99-3L15 5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3zm5.3-3c0 3-2.54 5.1-5.3 5.1S6.7 14 6.7 11H5c0 3.41 2.72 6.23 6 6.72V21h2v-3.28c3.28-.48 6-3.3 6-6.72h-1.7z",
  queueMusic: "M15 6H3v2h12V6zm0 4H3v2h12v-2zM3 16h8v-2H3v2zM17 6v8.18c-.31-.11-.65-.18-1-.18-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3V8h3V6h-5z",
  queueAdd: "M4 6H2v14c0 1.1.9 2 2 2h14v-2H4V6zm16-4H8c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V4c0-1.1-.9-2-2-2zm-1 9h-4v4h-2v-4H9V9h4V5h2v4h4v2z",
  playNext: "M3 10h11v2H3zm0-4h11v2H3zm0 8h7v2H3zm13-1v8l6-4z",
  drag: "M11 18c0 1.1-.9 2-2 2s-2-.9-2-2 .9-2 2-2 2 .9 2 2zm-2-8c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0-6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm6 4c1.1 0 2-.9 2-2s-.9-2-2-2-2 .9-2 2 .9 2 2 2zm0 2c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2zm0 6c-1.1 0-2 .9-2 2s.9 2 2 2 2-.9 2-2-.9-2-2-2z",
  thumbUp: "M1 21h4V9H1v12zm22-11c0-1.1-.9-2-2-2h-6.31l.95-4.57.03-.32c0-.41-.17-.79-.44-1.06L14.17 1 7.59 7.59C7.22 7.95 7 8.45 7 9v10c0 1.1.9 2 2 2h9c.83 0 1.54-.5 1.84-1.22l3.02-7.05c.09-.23.14-.47.14-.73v-2z",
  thumbDown: "M15 3H6c-.83 0-1.54.5-1.84 1.22l-3.02 7.05c-.09.23-.14.47-.14.73v2c0 1.1.9 2 2 2h6.31l-.95 4.57-.03.32c0 .41.17.79.44 1.06L9.83 23l6.59-6.59c.36-.36.58-.86.58-1.41V5c0-1.1-.9-2-2-2zm4 0v12h4V3h-4z",
};
function icon(name, cls = "ico") {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("class", cls);
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", ICONS[name]);
  svg.append(path);
  return svg;
}
// A round icon-only button; `title` is its tooltip and its name for screen readers.
const ib = (name, title, onclick, attrs = {}) =>
  h("button", { class: "ib", title, "aria-label": title, onclick: (e) => { e.stopPropagation(); onclick(e); }, ...attrs }, icon(name));
// A normal button with an icon in front of its words.
const ibtn = (name, label, attrs) => h("button", attrs, icon(name, "ico lead"), label);
const main = $("main");
let shownKey = null;
function show(...nodes) {
  // the fade-in only when it's a different page (pages that refresh themselves don't flicker)
  const key = here ? here.key : null;
  const same = key !== null && key === shownKey;
  main.classList.toggle("still", same);
  shownKey = key;
  const keep = main.scrollTop;
  main.replaceChildren(...nodes.flat(Infinity).filter((n) => n !== null && n !== undefined && n !== false));
  main.scrollTop = same ? keep : 0;  // a page refreshing itself keeps where you were
  main.querySelectorAll("input[type=range]").forEach(fill);  // sliders show where they are
}
document.addEventListener("input", (e) => { if (e.target.matches && e.target.matches("input[type=range]")) fill(e.target); });
// A ⋯ button that opens a small menu: [[icon, label, action], ...] (rarely used page actions)
function moreButton(items) {
  return ib("more", "More", (e) => {
    closeMenu();
    const r = e.currentTarget.getBoundingClientRect();
    const m = h("div", { class: "menu", style: `left:${r.left}px;top:${r.bottom + 6}px` },
      items.filter(Boolean).map(([ic, label, act]) => h("button", { onclick: () => { closeMenu(); act(); } }, icon(ic, "ico lead"), label)));
    document.body.append(m);
    menuOpen = m;
    setTimeout(() => document.addEventListener("mousedown", menuOutside, true));
  }, { class: "ib", style: "background:rgba(255,255,255,.08)" });
}
function toast(msg, ms = 3500) {
  const t = $("toast");
  t.textContent = msg; t.hidden = false;
  clearTimeout(toast.timer); toast.timer = setTimeout(() => (t.hidden = true), ms);
}
const dur = (s) => (s ? `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}` : "");
function art(src, ph = "♪", cls = "art") {
  return src ? h("img", { class: cls, src, alt: "", loading: "lazy" }) : h("div", { class: `${cls} ph` }, ph);
}
// Grey shapes while a page loads (instead of "Loading…").
function skeleton(kind = "grid") {
  const cards = Array.from({ length: 8 }, () => h("div", {}, h("div", { class: "skel skel-card" }), h("div", { class: "skel skel-line" })));
  if (kind === "list") return h("div", { class: "skel-page" }, h("div", { class: "skel skel-title" }),
    ...Array.from({ length: 8 }, () => h("div", { class: "skel skel-row" })));
  return h("div", { class: "skel-page" }, h("div", { class: "skel skel-title" }), h("div", { class: "skel-grid" }, cards));
}
// The cover's colours behind a page header: style for an element (--tint dark, --hue lively).
const tintStyle = (c) => (c ? `--tint:${c.bg};--hue:${c.accent}` : "");
function failed(e) { show(h("p", { class: "pad warn" }, e.message || String(e))); }

// Back history. Each page calls enter() with how to show it again; a detail page (album,
// artist, playlist) first remembers the page you were on, with its scroll position, so its
// Back button returns there exactly (a search keeps its words, tab and results).
let here = null;            // { key, label, render }
const backStack = [];
let restoring = false;
let backAction = null;      // what this page's Back button does (also the mouse's Back button)
function enter(key, label, render, detail = false) {
  backAction = null;
  if (detail && !restoring && here && here.key !== key) {
    backStack.push({ ...here, scroll: main.scrollTop });
    if (backStack.length > 30) backStack.shift();
  }
  here = { key, label, render };
}
function backButton(fallbackLabel, fallback) {
  const prev = backStack[backStack.length - 1];
  backAction = async () => {
    if (!prev) return fallback();
    backStack.pop();
    restoring = true;
    try { await prev.render(); } finally { restoring = false; }
    requestAnimationFrame(() => { main.scrollTop = prev.scroll; });
  };
  return h("button", { onclick: backAction }, icon("back", "ico lead"), prev ? prev.label : fallbackLabel);
}
window.addEventListener("mouseup", (e) => {  // the mouse's own Back button
  if (e.button === 3 && backAction) { e.preventDefault(); backAction(); }
});

// --- the side bar: icons, and your playlists ------------------------------------------------
document.querySelectorAll(".nav-ico[data-icon]").forEach((el) => el.replaceChildren(icon(el.dataset.icon)));
document.querySelector(".search-ico").replaceChildren(icon("search"));
async function paintSide() {
  try {
    const { playlists } = await api("/api/playlists");
    const order = { user: 0, smart: 1, blend: 2, mix: 3 };
    playlists.sort((a, b) => (order[a.kind] ?? 9) - (order[b.kind] ?? 9));
    $("side-playlists").replaceChildren(...playlists.map((p) => h("button", { class: "side-item", "data-pl": p.id, onclick: () => {
      document.querySelectorAll(".side button[data-view]").forEach((b) => b.classList.remove("active"));
      view = "library"; viewPlaylist(p.id);
    } }, h("img", { src: media(p.cover_url, 80), alt: "", loading: "lazy" }),
    h("div", {}, h("div", { class: "t" }, p.name), h("div", { class: "s" },
      p.kind === "mix" ? "Dielify mix" : p.kind === "blend" ? "Blend" : p.kind === "smart" ? "Smart playlist"
        : p.shared ? (p.mine ? "Shared" : `From ${p.owner}`) : `${p.count} songs`)))));
  } catch { /* the server is busy: next time */ }
}
setInterval(paintSide, 120000);

// --- state ---------------------------------------------------------------------------
let status = null;          // /api/desktop/status
let view = "discover";  // the app opens on Home
let libTab = "albums";

async function refreshStatus() {
  status = await api("/api/desktop/status");
  $("me-name").textContent = status.active_profile || "You";
  $("offline-pill").hidden = !status.offline;
  return status;
}

// --- navigation ------------------------------------------------------------------------
document.querySelectorAll(".side button[data-view]").forEach((b) => b.addEventListener("click", () => { $("me-menu").hidden = true; go(b.dataset.view); }));
function go(v, ...args) {
  view = v;
  backStack.length = 0;  // a new section: nothing to go back to
  document.querySelectorAll(".side button[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === v));
  $("btn-bell").classList.toggle("active", v === "notices");
  ({ podcasts: viewPodcasts, books: viewBooks, library: viewLibrary, discover: viewDiscover, downloads: viewDownloads, stats: viewStats, settings: viewSettings, jam: viewJam, help: viewHelp, notices: viewNotices, search: viewSearch })[v](...args);
}
// One box finds everything: your music, YouTube Music, podcasts and your books (Josh, 1 Dec)
$("search").addEventListener("submit", (e) => {
  e.preventDefault();
  const q = $("search-input").value.trim();
  if (!q) return;
  if (view !== "search") go("search", q); else viewSearch(q);
});
$("btn-bell").addEventListener("click", () => go("notices"));
$("btn-jam").addEventListener("click", () => go("jam"));
$("me-btn").addEventListener("click", (e) => { e.stopPropagation(); $("me-menu").hidden = !$("me-menu").hidden; });
document.addEventListener("mousedown", (e) => { if (!$("me-menu").contains(e.target) && !$("me-btn").contains(e.target)) $("me-menu").hidden = true; });

// --- podcasts (1.1; PC screens rebuilt 30 Nov after Josh: "podcasts still looks shit on pc") ------------------------
// Like the phone and the big podcast apps: carry on listening first, your shows as covers with new-episode badges,
// episode cards (show · how old, title, notes, a play button with the length or time left, Up next, keep on the PC,
// played), a show page with sorting and Hide played, and an episode page with the show notes (links and times work).
const POD_TOPICS = ["Comedy", "News", "True crime", "Science", "History", "Sport", "Business", "Health", "Technology", "Society & culture", "Kids & family", "Music"];
const plainNotes = (s) => (s || "").replace(/<br\s*\/?>|<\/p>/gi, "\n").replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&quot;/g, '"')
  .replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&nbsp;/g, " ").replace(/\n{3,}/g, "\n\n").trim();
const togglePlay = () => $("btn-play").click();
const nowEpisode = (e) => player.current && player.current.kind === "episode" && player.current.video_id === e.id && !elsewhere();
const epLeft = (e) => e.duration_s ? Math.max(60, e.duration_s - (e.position_s || 0)) : null;
const epStarted = (e) => !e.played && (e.position_s || 0) > 5;
const epLabel = (e) => e.played ? "Played" : epStarted(e) && e.duration_s ? `${minutesLong(epLeft(e))} left` : e.duration_s ? minutesLong(e.duration_s) : "Play";
function epProgress(e, cls = "ep-bar") {
  if (!epStarted(e) || !e.duration_s) return null;
  return h("span", { class: cls }, h("span", { style: `width:${Math.min(100, Math.round(100 * e.position_s / e.duration_s))}%` }));
}
// the play button: the length / time left, "Paused", or moving bars while it plays
function epPill(e, sh, onPlay) {
  const b = h("button", { class: "ep-pill", onclick: (ev) => { ev.stopPropagation(); nowEpisode(e) ? togglePlay() : onPlay(); } });
  b.dataset.ep = e.id;
  b.dataset.label = epLabel(e);
  paintEpPill(b);
  return b;
}
// The play buttons follow the player: playing (moving bars), paused, or just the length / time left.
function paintEpPill(b) {
  const here = player.current && player.current.kind === "episode" && player.current.video_id === b.dataset.ep && !elsewhere();
  const playing = here && !audio.paused;
  const state = `${here}:${playing}`;
  if (b.dataset.state === state) return;
  b.dataset.state = state;
  b.classList.toggle("on", !!here);
  b.replaceChildren(playing ? h("span", { class: "eq-bars" }, h("i"), h("i"), h("i")) : icon("play", "ico"),
    here && !playing ? `Paused · ${b.dataset.label}` : b.dataset.label);
}
function paintEpPills() { document.querySelectorAll(".ep-pill[data-ep]").forEach(paintEpPill); }
async function markEpisode(e, played, after) {
  try {
    await api(`/api/podcasts/episodes/${e.id}/progress`, { method: "PUT", body: { position_s: 0, played } });
    toast(played ? "Marked as played" : "Marked as not played"); after();
  } catch (err) { toast(err.message, 6000); }
}
async function keepEpisodeOnPc(e, sh) {
  try {
    await api(`/api/podcasts/episodes/${e.id}/download`, { method: "POST", body: { show_id: sh.id } });
    toast("Downloading the episode to the PC… (see Downloads)"); pollDownloads();
  } catch (err) { toast(err.message, 6000); }
}
// One episode as a card: (show ·) how old · length, title, the start of its notes; play / Up next / keep / played.
// Episodes for later (1 Dec): the same list as YouTube Music's for parents
let laterIds = new Set(), laterLoaded = false;
async function refreshLater() {
  try { const l = await api("/api/podcasts/later"); laterIds = new Set(l.map((x) => x.episode.id)); laterLoaded = true; return l; } catch { return []; }
}
function laterBtn(e, after) {
  const on = laterIds.has(e.id);
  return ib("bookmark", on ? "Saved for later (click: take it off)" : "Save for later", async (ev) => {
    ev.stopPropagation();
    const b = ev.currentTarget;
    try {
      await api(`/api/podcasts/episodes/${e.id}/later`, { method: "PUT", body: { later: !on } });
      if (on) laterIds.delete(e.id); else laterIds.add(e.id);
      toast(on ? "Taken off Episodes for later" : "Saved for later");
      if (after) after(); else b.classList.toggle("lit", !on);
    } catch (x) { toast(x.message, 6000); }
  }, { class: on ? "ib lit" : "ib" });
}
function episodeCard(e, sh, { withShow = false, onPlay, after }) {
  const meta = [withShow ? null : null, episodeAge(e), e.downloaded ? "On the PC" : null].filter(Boolean).join(" · ");
  return h("div", { class: `ep-card${e.played ? " played" : ""}`, onclick: () => viewEpisode(e.id, sh.id) },
    art(e.thumbnail || sh.thumbnail, "🎙", "ep-art"),
    h("div", { class: "ep-main" },
      h("div", { class: "ep-kicker" }, withShow ? [h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); ev.stopPropagation(); viewShow(sh.id); } }, sh.title), meta ? ` · ${meta}` : ""] : meta),
      h("div", { class: "ep-title" }, e.title),
      plainNotes(e.description) ? h("div", { class: "ep-desc" }, plainNotes(e.description).replace(/\s+/g, " ")) : null,
      h("div", { class: "ep-actions" },
        epPill(e, sh, onPlay), epProgress(e),
        h("span", { class: "grow" }),
        ib("queueAdd", "Play next / add to Up next", (ev) => { ev.stopPropagation(); queueMenu(ev.currentTarget, [episodeTrack(e, sh)]); }),
        laterBtn(e),
        e.downloaded ? h("span", { class: "ok small", title: "Downloaded to the PC" }, "✓ On the PC")
          : ib("download", "Keep on the PC", (ev) => { ev.stopPropagation(); keepEpisodeOnPc(e, sh); }),
        ib("check", e.played ? "Played (click: not played)" : "Mark as played", (ev) => { ev.stopPropagation(); markEpisode(e, !e.played, after); },
          { class: e.played ? "ib lit" : "ib" }))));
}
const showTile = (sh) => h("div", { class: "card show-tile", onclick: () => viewShow(sh.id) },
  h("div", { class: "tile-art" }, art(sh.thumbnail, "🎙"), sh.new_count ? h("span", { class: "new-badge" }, sh.new_count > 99 ? "99+" : String(sh.new_count)) : null,
    sh.subscribed && sh.new_count === undefined ? h("span", { class: "new-badge ok" }, "✓") : null),
  h("div", { class: "t" }, sh.title),
  h("div", { class: "s" }, sh.author || ""));
// a started episode: cover, show, title, how far, play
function continueCard(x) {
  const e = x.episode, sh = x.show;
  return h("div", { class: "cont-card", onclick: () => viewEpisode(e.id, sh.id) },
    art(e.thumbnail || sh.thumbnail, "🎙", "cont-art"),
    h("div", { class: "cont-body" },
      h("div", { class: "muted small one" }, sh.title),
      h("div", { class: "cont-title" }, e.title),
      h("div", { class: "cont-left" }, epProgress(e, "ep-bar wide"), h("span", { class: "muted small" }, epLabel(e)))),
    h("button", { class: "round-play", title: "Resume", onclick: (ev) => { ev.stopPropagation(); nowEpisode(e) ? togglePlay() : playList([episodeTrack(e, sh)], 0); } },
      icon(nowEpisode(e) && !audio.paused ? "pause" : "play")));
}
function podSearchBar(q) {
  const box = h("input", { type: "search", placeholder: "Search podcasts", value: q || "", class: "pod-search" });
  const link = h("input", { type: "url", placeholder: "Paste the podcast's RSS feed link", class: "pod-search" });
  const addRss = h("form", { class: "row rss-form", style: "display:none", onsubmit: async (e) => {
    e.preventDefault();
    if (!link.value.trim()) return;
    const go = addRss.querySelector("button");
    go.disabled = true;
    try {
      const sh = await api("/api/podcasts/rss", { method: "POST", body: { url: link.value.trim() } });
      toast(`Following ${sh.title}`); viewShow(sh.id);
    } catch (ex) { toast(ex.message, 6000); go.disabled = false; }
  } }, link, h("button", { class: "primary" }, "Follow"));
  // searching is the search box at the top of the window (it searches podcasts on this page)
  void box;
  const find = h("div", { class: "row pod-find" },
    h("button", { type: "button", title: "For shows that aren't on YouTube Music: follow them by their RSS feed link",
      onclick: () => { const open = addRss.style.display === "none"; addRss.style.display = open ? "" : "none"; if (open) link.focus(); } },
      icon("link", "ico lead"), "Follow by RSS link"));
  return [find, addRss];
}
async function viewPodcasts(q = null) {
  enter(q ? `podcasts:${q}` : "podcasts", q ? `“${q}”` : "Podcasts", () => viewPodcasts(q), !!q);
  show(skeleton());
  try {
    if (q) {
      const { shows } = await api(`/api/podcasts/search?q=${encodeURIComponent(q)}`);
      return show(backButton("Podcasts", () => viewPodcasts()), h("h1", {}, `Podcasts for “${q}”`), podSearchBar(q),
        shows.length ? h("div", { class: "grid" }, shows.map(showTile)) : h("p", { class: "muted" }, "Nothing found. Try other words, or add the show by its RSS link."));
    }
    const [home, saved] = await Promise.all([api("/api/podcasts/home"), refreshLater()]);
    podBadge(home.new.length);
    const redraw = () => viewPodcasts();
    if (!home.shows.length && !home.continue_listening.length && !saved.length) {
      return show(h("h1", {}, "Podcasts"), podSearchBar(),
        h("div", { class: "pod-empty" }, h("div", { class: "pod-empty-ico" }, icon("podcasts", "ico")),
          h("h2", {}, "Find your next favourite show"),
          h("p", { class: "muted" }, "Follow shows and their new episodes wait here for you, on every device. Shows you follow on YouTube Music appear by themselves."),
          h("div", { class: "chips" }, POD_TOPICS.map((t) => h("button", { class: "chip", onclick: () => viewPodcasts(t) }, t)))));
    }
    const list = home.new.map((x) => episodeTrack(x.episode, x.show));
    show(h("h1", {}, "Podcasts"), podSearchBar(),
      home.continue_listening.length ? [h("h2", {}, "Continue listening"), h("div", { class: "cont-row" }, home.continue_listening.map(continueCard))] : null,
      saved.length ? [h("h2", {}, "Saved for later"), h("div", { class: "ep-cards" }, saved.slice(0, 10).map((x, i) =>
        episodeCard(x.episode, x.show, { withShow: true, onPlay: () => playList(saved.map((y) => episodeTrack(y.episode, y.show)), i), after: redraw })))] : null,
      home.shows.length ? [h("h2", {}, "Your shows"), h("div", { class: "grid shows" }, home.shows.map(showTile))] : null,
      h("div", { class: "row section-head" }, h("h2", {}, "New episodes"),
        home.new.length > 1 ? h("button", { onclick: () => playList(list, 0) }, icon("play", "ico lead"), "Play all") : null),
      home.new.length ? h("div", { class: "ep-cards" }, home.new.slice(0, 30).map((x, i) =>
        episodeCard(x.episode, x.show, { withShow: true, onPlay: () => playList(list, i), after: redraw })))
        : h("p", { class: "muted" }, "You're all caught up. New episodes of your shows show up here (the newest 3 of each also download to the PC by themselves)."));
  } catch (e) { failed(e); }
}
// The side bar's count of new episodes (yours, unplayed, last two weeks).
function podBadge(n) { const b = $("pod-badge"); b.hidden = !n; b.textContent = n > 99 ? "99+" : String(n); }
async function refreshPodBadge() { try { podBadge((await api("/api/podcasts/new")).count); } catch { /* fine */ } }
setTimeout(refreshPodBadge, 3000);
setInterval(refreshPodBadge, 5 * 60 * 1000);
// Episode lengths in words ("25 min", "1 hr 5 min").
const minutesLong = (s) => { const m = Math.round(s / 60); return m >= 60 ? `${Math.floor(m / 60)} hr${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`; };
// --- listening that suits podcasts (step 2): your place in every episode, speed, skip 15 / 30 -------------
const SPEEDS = [0.75, 1, 1.25, 1.5, 1.75, 2];
function podSpeed() {
  try { const v = Number(localStorage.getItem("podSpeed")); return SPEEDS.includes(v) ? v : 1; } catch { return 1; }
}
// "Spoken": podcast episodes and audiobooks (skip 15 / 30, speed). Books also save their own place (saveBook).
const isEpisode = () => !elsewhere() && player.current && ["episode", "book"].includes(player.current.kind);
// Every 10 s while it plays, and when it pauses / changes / ends: the same place on every device.
function saveEpisode(force, ended = false) {
  const t = player.current;
  if (!t || t.kind !== "episode" || elsewhere() || !audio.duration) return;
  const now = Date.now();
  if (!force && now - (saveEpisode.last || 0) < 10000) return;
  saveEpisode.last = now;
  const pos = ended ? audio.duration : audio.currentTime;
  t.position_s = pos;
  api(`/api/podcasts/episodes/${t.video_id}/progress`, { method: "PUT",
    body: { position_s: Math.round(pos), duration_s: Math.round(audio.duration), ...(ended ? { played: true } : {}) } }).catch(() => {});
}
// Skip 15 / 30 show for an episode playing here or on the active device; speed is this PC's own.
function paintEpisodeControls() {
  const ep = isEpisode();
  const anywhere = !!(nowSong() || {}).episode;
  ["btn-back15", "btn-fwd30"].forEach((id) => { $(id).hidden = !anywhere; });
  $("btn-speed").hidden = !ep;
  if (ep) $("btn-speed").textContent = `${podSpeed()}×`;
}
$("btn-back15").replaceChildren(icon("replay"), h("span", { class: "skip-n" }, "15"));
$("btn-fwd30").replaceChildren(icon("forward"), h("span", { class: "skip-n" }, "30"));
$("btn-back15").addEventListener("click", () => seekTo(positionNow() - 15));
$("btn-fwd30").addEventListener("click", () => seekTo(positionNow() + 30));
$("btn-speed").addEventListener("click", () => {
  const next = SPEEDS[(SPEEDS.indexOf(podSpeed()) + 1) % SPEEDS.length];
  try { localStorage.setItem("podSpeed", String(next)); } catch { /* fine */ }
  if (isEpisode()) audio.playbackRate = next;
  paintEpisodeControls();
  toast(`Podcast speed: ${next}×`);
});
// How old an episode is (Josh, 30 Nov: "no idea how old they are"): Today, Yesterday, 3 days ago, Nov 9, Nov 9, 2024.
function episodeAge(e) {
  if (!e.published_at) return e.date && !/view/i.test(e.date) ? e.date : null;
  const then = new Date(e.published_at * 1000), now = new Date();
  const day = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
  const days = Math.round((day(now) - day(then)) / 86400000);
  if (days <= 0) return "Today";
  if (days === 1) return "Yesterday";
  if (days < 7) return `${days} days ago`;
  return then.toLocaleDateString(undefined, { month: "short", day: "numeric", ...(then.getFullYear() === now.getFullYear() ? {} : { year: "numeric" }) });
}
// An episode as something the player can play (it never counts in music stats or history).
const episodeTrack = (e, sh) => ({ id: null, video_id: e.id, title: e.title, artist: sh.title, album: sh.author || "",
  stream_url: e.stream_url, cover_url: null, thumb: e.thumbnail || sh.thumbnail, kind: "episode", duration_s: e.duration_s,
  position_s: e.played ? 0 : e.position_s || 0, show_id: sh.id });
let showSort = "newest", hidePlayed = false;
async function viewShow(id) {
  enter(`show:${id}`, "Podcast", () => viewShow(id), true);
  show(skeleton("list"));
  try {
    const { show: sh, episodes } = await api(`/api/podcasts/${encodeURIComponent(id)}`);
    const follow = h("button", { class: `pill-btn${sh.subscribed ? "" : " white"}`, onclick: async (ev) => {
      ev.currentTarget.disabled = true;
      try {
        await api(`/api/podcasts/${encodeURIComponent(id)}/subscription`, { method: "PUT", body: { subscribed: !sh.subscribed } });
        toast(sh.subscribed ? `Not following ${sh.title} any more` : (id.startsWith("rss-") ? "Following: new episodes show up on the Podcasts page" : "Following (also on YouTube Music): new episodes show up on the Podcasts page"));
        viewShow(id);
      } catch (e) { toast(e.message, 6000); }
    } }, sh.subscribed ? [icon("check", "ico lead"), "Following"] : "Follow");
    const ordered = showSort === "newest" ? episodes : [...episodes].reverse();
    const shown = hidePlayed ? ordered.filter((e) => !e.played) : ordered;
    const start = ordered.find((e) => !e.played);
    const unplayed = episodes.filter((e) => !e.played).length;
    const playFrom = (e) => { const list = shown.filter((x) => !x.played || x === e); playList(list.map((x) => episodeTrack(x, sh)), Math.max(0, list.indexOf(e))); };
    const about = plainNotes(sh.description);
    const aboutBox = about ? h("p", { class: "muted pod-about clamp", onclick: (ev) => ev.currentTarget.classList.toggle("clamp") }, about) : null;
    const chip = (label, on, click) => h("button", { class: `chip${on ? " on" : ""}`, onclick: click }, on ? [icon("check", "ico lead"), label] : label);
    show(backButton("Podcasts", () => viewPodcasts()),
      h("div", { class: "hero" }, art(sh.thumbnail, "🎙", "art"),
        h("div", {},
          h("div", { class: "muted small" }, "PODCAST"), h("h1", {}, sh.title),
          h("div", { class: "muted" }, [sh.author, `${episodes.length} episodes`, unplayed && unplayed < episodes.length ? `${unplayed} not played` : null].filter(Boolean).join(" · ")),
          h("div", { class: "row hero-actions" },
            start ? h("button", { class: "round-play big", title: epStarted(start) ? "Resume" : "Play", onclick: () => playFrom(start) }, icon("play")) : null,
            follow,
            moreButton([
              unplayed ? ["check", "Mark every episode as played", async () => {
                for (const e of episodes.filter((x) => !x.played)) {
                  await api(`/api/podcasts/episodes/${e.id}/progress`, { method: "PUT", body: { position_s: 0, played: true } }).catch(() => {});
                }
                toast("Marked every episode as played"); viewShow(id);
              }] : null,
            ])))),
      aboutBox,
      h("div", { class: "row section-head" }, h("h2", {}, "Episodes"),
        h("div", { class: "chips" },
          chip("Newest", showSort === "newest", () => { showSort = "newest"; viewShow(id); }),
          chip("Oldest", showSort === "oldest", () => { showSort = "oldest"; viewShow(id); }),
          chip("Hide played", hidePlayed, () => { hidePlayed = !hidePlayed; viewShow(id); }))),
      shown.length ? h("div", { class: "ep-cards" }, shown.map((e) => episodeCard(e, sh, { onPlay: () => playFrom(e), after: () => viewShow(id) })))
        : h("p", { class: "muted" }, hidePlayed ? "You've heard every episode." : "No episodes yet."));
  } catch (e) { failed(e); }
}

// One episode: big cover, its show, how old / long / left, Play or Resume, Up next, keep on the PC, played, and the
// show notes (web links open in your browser; times like 04:10 jump there).
async function viewEpisode(id, showId) {
  enter(`episode:${id}`, "Episode", () => viewEpisode(id, showId), true);
  show(skeleton("list"));
  try {
    const { show: sh, episodes } = await api(`/api/podcasts/${encodeURIComponent(showId)}`);
    if (!laterLoaded) await refreshLater();
    const e = episodes.find((x) => x.id === id);
    if (!e) return show(backButton("Podcast", () => viewShow(showId)), h("p", { class: "muted" }, "This episode isn't listed by the show any more."));
    const here = nowEpisode(e);
    const play = (from = null) => {
      const t = episodeTrack(e, sh);
      if (from !== null) { t.position_s = from; t.played = false; }
      playList([t], 0);
    };
    const notes = plainNotes(e.description);
    const noteParts = [];
    let at = 0;
    for (const m of notes.matchAll(/https?:\/\/[^\s)\]>"]+|\b(?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)\b/g)) {
      noteParts.push(notes.slice(at, m.index));
      if (m[0].startsWith("http")) {
        const url = m[0].replace(/[.,]+$/, "");
        noteParts.push(h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); if (app && app.open_url) app.open_url(url); else window.open(url, "_blank", "noopener"); } }, m[0]));
      } else {
        const secs = (Number(m[1] || 0) * 3600) + Number(m[2]) * 60 + Number(m[3]);
        noteParts.push(h("a", { href: "#", class: "ts", title: "Play from here", onclick: (ev) => { ev.preventDefault(); here ? seekTo(secs) : play(secs); } }, m[0]));
      }
      at = m.index + m[0].length;
    }
    noteParts.push(notes.slice(at));
    show(backButton(sh.title, () => viewShow(showId)),
      h("div", { class: "hero" }, art(e.thumbnail || sh.thumbnail, "🎙", "art"),
        h("div", {},
          h("div", { class: "muted small" }, h("a", { href: "#", onclick: (ev) => { ev.preventDefault(); viewShow(showId); } }, sh.title)),
          h("h1", { class: "ep-h1" }, e.title),
          h("div", { class: "muted" }, [episodeAge(e), e.duration_s ? minutesLong(e.duration_s) : null,
            e.played ? "Played" : epStarted(e) ? `${minutesLong(epLeft(e))} left` : null].filter(Boolean).join(" · ")),
          epProgress(e, "ep-bar wide hero-bar"),
          h("div", { class: "row hero-actions" },
            h("button", { class: "primary big-pill", onclick: () => (here ? togglePlay() : play()) },
              icon(here && !audio.paused ? "pause" : "play", "ico lead"),
              here && !audio.paused ? "Pause" : here ? "Carry on" : e.played ? "Play again" : epStarted(e) ? "Resume" : "Play"),
            ib("queueAdd", "Play next / add to Up next", (ev) => queueMenu(ev.currentTarget, [episodeTrack(e, sh)])),
            laterBtn(e),
            e.downloaded ? h("span", { class: "ok small" }, "✓ On the PC") : ib("download", "Keep on the PC", () => keepEpisodeOnPc(e, sh)),
            ib("check", e.played ? "Played (click: not played)" : "Mark as played", () => markEpisode(e, !e.played, () => viewEpisode(id, showId)), { class: e.played ? "ib lit" : "ib" })))),
      h("h2", {}, "Episode notes"),
      notes ? h("div", { class: "ep-notes" }, ...noteParts) : h("p", { class: "muted" }, "This episode has no notes."));
  } catch (err) { failed(err); }
}


// --- audiobooks (1.2, Josh 30 Nov): your own files; matched to the right book; who it's for; series ------------------
const hrsMin = (s) => { const m = Math.round((s || 0) / 60); if (!m && s) return "under a minute"; return m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`; };
const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); const h_ = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), x = s % 60;
  return h_ ? `${h_}:${String(m).padStart(2, "0")}:${String(x).padStart(2, "0")}` : `${m}:${String(x).padStart(2, "0")}`; };
const bookCover = (b) => art(b.cover_url ? media(b.cover_url) : null, "📖");
function bookBar(b) {
  if (b.finished) return h("span", { class: "ep-played" }, "✓ Finished");
  if (b.position_s > 5 && b.duration_s) {
    return h("span", { class: "ep-left" }, h("span", { class: "ep-bar" }, h("span", { style: `width:${Math.min(100, Math.round(100 * b.position_s / b.duration_s))}%` })),
      `${hrsMin(Math.max(60, b.duration_s - b.position_s))} left`);
  }
  return null;
}
const bookCard = (b) => h("div", { class: "card", onclick: () => viewBook(b.id) }, bookCover(b),
  h("div", { class: "t" }, b.title),
  h("div", { class: "s" }, b.authors.join(", ") || "Unknown author",
    b.series.length ? ` · ${b.series[0].name}${b.series[0].seq ? ` #${b.series[0].seq}` : ""}` : ""),
  b.match_state === "needs" ? h("div", { class: "s warn" }, "Needs a match")
    : b.match_state === "nomatch" ? h("div", { class: "s warn" }, "Couldn't find it") : h("div", { class: "s" }, bookBar(b)));

// Books tabs (step 2): Home / All books (sort + filters) / Authors / Narrators / Genres / Collections / Stats
let bookTab = "home";
const bookFilter = { sort: "author", status: "all", genre: "", narrator: "" };
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const authorLink = (name) => h("a", { href: "#", onclick: (e) => { e.preventDefault(); e.stopPropagation(); viewAuthor(name); } }, name);
const narratorLink = (name) => h("a", { href: "#", onclick: (e) => { e.preventDefault(); e.stopPropagation();
  Object.assign(bookFilter, { status: "all", genre: "", narrator: name }); viewBooks(null, "all"); } }, name);
// An author's photo, or the placeholder when there's none (yet)
const photoArt = (src, ph) => { const ph_ = h("div", { class: "art round ph" }, ph);
  const img = h("img", { class: "art round", src, alt: "", loading: "lazy", onerror: () => img.replaceWith(ph_) }); return img; };
const linkList = (names, fn) => names.flatMap((n, i) => (i ? [", ", fn(n)] : [fn(n)]));
const seriesCard = (x) => h("div", { class: "card", onclick: () => viewSeries(x.name) },
  art(x.cover_url ? media(x.cover_url) : null, "📚"), h("div", { class: "t" }, x.name),
  h("div", { class: "s" }, `${x.authors.join(", ")} · ${plural(x.books, "book")}`));
const collectionCard = (x) => h("div", { class: "card", onclick: () => viewBookCollection(x.id) },
  art(x.cover_url ? media(x.cover_url) : null, "🗂"), h("div", { class: "t" }, x.name),
  h("div", { class: "s" }, plural(x.books, "book")));
// a list of names (authors / narrators / genres) with how many of your books each has
function nameCounts(list, pick) {
  const m = new Map();
  for (const b of list) for (const n of pick(b)) { const k = n.toLowerCase(); const e = m.get(k) || { name: n, books: [] }; e.books.push(b); m.set(k, e); }
  return [...m.values()].sort((a, b) => a.name.localeCompare(b.name));
}
function sortBooks(list, how) {
  const by = {
    author: (a, b) => (a.authors[0] || "~").localeCompare(b.authors[0] || "~") || (a.series[0] ? a.series[0].name : a.title).localeCompare(b.series[0] ? b.series[0].name : b.title)
      || (parseFloat(a.series[0] && a.series[0].seq) || 0) - (parseFloat(b.series[0] && b.series[0].seq) || 0) || a.title.localeCompare(b.title),
    title: (a, b) => a.title.replace(/^(the|a|an) /i, "").localeCompare(b.title.replace(/^(the|a|an) /i, "")),
    added: (a, b) => b.added_at - a.added_at,
    listened: (a, b) => (b.listened_at || 0) - (a.listened_at || 0),
    length: (a, b) => b.duration_s - a.duration_s,
    year: (a, b) => (b.year || "0").localeCompare(a.year || "0"),
  }[how] || (() => 0);
  return [...list].sort(by);
}
function filteredBooks(all) {
  const f = bookFilter;
  let list = all.filter((b) => f.status === "all" || (f.status === "finished" ? b.finished : f.status === "started" ? !b.finished && b.position_s > 5 : !b.finished && b.position_s <= 5));
  if (f.genre) list = list.filter((b) => b.genres.some((g) => g.toLowerCase() === f.genre.toLowerCase()));
  if (f.narrator) list = list.filter((b) => b.narrators.some((g) => g.toLowerCase() === f.narrator.toLowerCase()));
  return sortBooks(list, f.sort);
}
function bookFilters(all, redraw) {
  const sel = (key, options) => {
    const s = h("select", { onchange: () => { bookFilter[key] = s.value; redraw(); } }, options.map(([v, label]) => h("option", { value: v, ...(bookFilter[key] === v ? { selected: true } : {}) }, label)));
    return s;
  };
  const genres = nameCounts(all, (b) => b.genres), narrators = nameCounts(all, (b) => b.narrators);
  return h("div", { class: "row book-filters" },
    h("label", { class: "small muted" }, "Sort ", sel("sort", [["author", "Author"], ["title", "Title"], ["added", "Recently added"], ["listened", "Recently listened"], ["length", "Longest first"], ["year", "Newest first"]])),
    h("label", { class: "small muted" }, "Show ", sel("status", [["all", "All"], ["new", "Not started"], ["started", "Started"], ["finished", "Finished"]])),
    genres.length ? h("label", { class: "small muted" }, "Genre ", sel("genre", [["", "Any"], ...genres.map((g) => [g.name, g.name])])) : null,
    narrators.length ? h("label", { class: "small muted" }, "Narrator ", sel("narrator", [["", "Any"], ...narrators.map((g) => [g.name, g.name])])) : null,
    bookFilter.status !== "all" || bookFilter.genre || bookFilter.narrator
      ? h("button", { class: "link", onclick: () => { Object.assign(bookFilter, { status: "all", genre: "", narrator: "" }); redraw(); } }, "Clear filters") : null);
}

async function whoBanner() {
  try {
    const d = await api("/api/books/sharing");
    if (!d.waiting || d.people.length < 2) return null;
    return h("div", { class: "panel notice-strip" }, icon("person", "ico lead"),
      h("span", { style: "flex:1" }, `${d.waiting} new book${d.waiting === 1 ? "" : "s"}: who ${d.waiting === 1 ? "is it" : "are they"} for?`),
      h("button", { class: "primary", onclick: () => sharingDialog(true) }, "Choose"));
  } catch { return null; }   // a kid, or no books
}
async function viewBooks(q = null, tab = q ? "all" : bookTab) {
  if (!q) bookTab = tab;
  enter(q ? `books:${q}` : `books:tab:${tab}`, q ? `“${q}”` : "Books", () => viewBooks(q, tab), !!q);
  show(skeleton());
  try {
    const [s, house] = await Promise.all([api(`/api/books${q ? `?q=${encodeURIComponent(q)}` : ""}`),
      api("/api/books/household").catch(() => [])]);
    bookBadge(s.needs_match);
    const actions = h("div", { class: "row" },
      ibtn("upload", "Add a book", { class: "primary", onclick: () => pickBookFiles(false) }),
      ibtn("folder", "Add a folder", { onclick: () => pickBookFiles(true) }),
      ibtn("sync", "Rescan", { onclick: async () => {
        try { const r = await api("/api/books/scan", { method: "POST" }); toast(`Scanned: ${r.added} added, ${r.updated} changed, ${r.removed} removed`); viewBooks(q, tab); }
        catch (e) { toast(e.message, 6000); }
      } }));
    const TABS = [["home", "Home"], ["all", "All books"], ["authors", "Authors"], ["narrators", "Narrators"], ["genres", "Genres"], ["collections", "Collections"],
      ...(house.length ? [["household", `Household (${house.length})`]] : []), ["stats", "Stats"]];
    if (tab === "household" && !house.length) tab = bookTab = "home";
    const tabs = q ? null : h("div", { class: "tabs" }, TABS.map(([t, label]) => h("button", { class: t === tab ? "active" : "", onclick: () => viewBooks(null, t) }, label)));
    const head = [h("h1", {}, q ? `Books: “${q}”` : "Books"), q ? null : await whoBanner(), actions, tabs];
    const empty = h("p", { class: "muted" }, q ? "No books found." : "No audiobooks yet. Add a book, or drop its files on this page.");
    if (tab === "all") {
      const box = h("div", {});
      const redraw = () => { const list = filteredBooks(s.books); box.replaceChildren(bookFilters(s.books, redraw),
        h("div", { class: "row" }, h("p", { class: "muted small" }, plural(list.length, "book")), h("span", { class: "grow" }),
          list.length > 1 ? h("button", { onclick: () => editManyDialog(list) }, icon("edit", "ico lead"), "Edit several") : null),
        list.length ? h("div", { class: "grid" }, list.map(bookCard)) : empty); };
      redraw();
      return show(...head, box);
    }
    if (tab === "authors" || tab === "narrators" || tab === "genres") {
      const list = nameCounts(s.books, (b) => (tab === "authors" ? b.authors : tab === "narrators" ? b.narrators : b.genres));
      const open = (n) => (tab === "authors" ? viewAuthor(n.name) : (Object.assign(bookFilter, { status: "all", genre: tab === "genres" ? n.name : "", narrator: tab === "narrators" ? n.name : "" }), viewBooks(null, "all")));
      return show(...head, list.length ? h("div", { class: "grid" }, list.map((n) => h("div", { class: "card", onclick: () => open(n) },
        tab === "authors" ? photoArt(media(`/api/books/author/photo?name=${encodeURIComponent(n.name)}`), "✍") : art(n.books[0].cover_url ? media(n.books[0].cover_url) : null, "📖"),
        h("div", { class: "t" }, n.name), h("div", { class: "s" }, plural(n.books.length, "book")))))
        : h("p", { class: "muted" }, `No ${tab} yet.`));
    }
    if (tab === "collections") {
      return show(...head, h("p", { class: "muted small" }, "Your own groups of books, in your order: a road trip, bedtime stories, a reading list. Play a collection to hear its books one after another."),
        h("div", { class: "row" }, ibtn("add", "New collection", { class: "primary", onclick: () => newCollection([]) })),
        s.collections.length ? h("div", { class: "grid" }, s.collections.map(collectionCard)) : h("p", { class: "muted" }, "No collections yet. Make one here, or use “Add to a collection” on a book."));
    }
    if (tab === "stats") return show(...head, await bookStatsBody());
    if (tab === "household") {
      // step 4: every book in the household that isn't in your books (a kid's import, one shared with someone else)
      return show(...head, h("p", { class: "muted small" }, "Books in your household's audiobooks folder that aren't in your books: your kids' imports and books you shared with someone else. Add one to your books, or open it to change who it's for."),
        h("div", { class: "grid" }, house.map((x) => {
          const card = bookCard(x.book);
          card.querySelector(".s").textContent = x.people.length ? `${x.people.join(", ")}'s` : "Nobody's";
          card.append(h("button", { class: "small", onclick: async (e) => {
            e.stopPropagation();
            try { await api(`/api/books/${x.book.id}/mine`, { method: "PUT" }); toast(`Added “${x.book.title}” to your books`); viewBooks(null, "household"); }
            catch (err) { toast(err.message, 6000); }
          } }, "Add to my books"));
          return card;
        })));
    }
    const needs = s.books.filter((b) => b.match_state === "needs" || b.match_state === "nomatch");
    show(...head,
      h("p", { class: "muted small" }, "Drop audiobook files or folders anywhere on this page to add them. Dielify looks up the right book and you pick when it isn't sure."),
      needs.length ? [h("div", { class: "row" }, h("h2", { style: "flex:1" }, "Needs a match"),
          h("button", { class: "primary", onclick: () => reviewMatches() }, "Go through them")),
        h("p", { class: "muted small" }, "Dielify couldn't tell which book these are, or couldn't find them. Pick the right one, or give another title / "
          + "the Audible link and it looks again. Keep your files' own details only if no shop has it."),
        h("div", { class: "grid" }, needs.map(bookCard))] : null,
      s.continue_listening.length ? [h("h2", {}, "Continue listening"), h("div", { class: "grid" }, s.continue_listening.map(bookCard))] : null,
      s.continue_series.length ? [h("h2", {}, "Continue series"), h("div", { class: "grid" }, s.continue_series.map((x) => {
        const c = bookCard(x.book);
        c.querySelector(".s").textContent = `Next in ${x.series.name}${x.book.series[0] && x.book.series[0].seq ? ` (#${x.book.series[0].seq})` : ""}`;
        return c;
      }))] : null,
      s.series.length ? [h("h2", {}, "Series"), h("div", { class: "grid" }, s.series.map(seriesCard))] : null,
      s.collections.length ? [h("h2", {}, "Your collections"), h("div", { class: "grid" }, s.collections.map(collectionCard))] : null,
      !q && s.recently_added.length ? [h("h2", {}, "Recently added"), h("div", { class: "grid" }, s.recently_added.slice(0, 12).map(bookCard))] : null,
      s.finished.length ? [h("div", { class: "row" }, h("h2", { style: "flex:1" }, "Finished"),
        s.finished.length > 12 ? h("button", { class: "link", onclick: () => { Object.assign(bookFilter, { status: "finished", sort: "listened" }); viewBooks(null, "all"); } }, `See all ${s.finished.length}`) : null),
      h("div", { class: "grid" }, s.finished.slice(0, 12).map(bookCard))] : null,
      q ? [h("h2", {}, "Found"), s.books.length ? h("div", { class: "grid" }, s.books.map(bookCard)) : empty]
        : !s.books.length ? empty : null);
  } catch (e) { failed(e); }
}

// --- an author: photo + bio (Audible, looked up by name), their series and books ---
async function viewAuthor(name) {
  enter(`author:${name}`, name, () => viewAuthor(name), true);
  show(skeleton("list"));
  try {
    const a = await api(`/api/books/author?name=${encodeURIComponent(name)}`);
    const inSeries = new Set(a.series.flatMap((x) => a.books.filter((b) => b.series.some((y) => y.name === x.name)).map((b) => b.id)));
    const alone = a.books.filter((b) => !inSeries.has(b.id));
    const left = a.books.filter((b) => !b.finished).reduce((n, b) => n + Math.max(0, b.duration_s - b.position_s), 0);
    show(backButton("Books", () => go("books")),
      h("div", { class: "hero round" }, art(a.photo_url ? media(a.photo_url) : null, "✍"),
        h("div", {}, h("div", { class: "muted small" }, "AUTHOR"), h("h1", {}, a.name),
          h("div", { class: "muted" }, `${plural(a.books.length, "book")} on your shelf${left ? ` · ${hrsMin(left)} left to hear` : ""}`))),
      a.description ? h("p", { class: "muted pod-about" }, a.description)
        : h("p", { class: "muted small" }, a.looked_up ? "Dielify couldn't find a bio for this author." : "Looking up a bio and photo… (open this page again in a minute)"),
      a.series.length ? [h("h2", {}, "Series"), h("div", { class: "grid" }, a.series.map(seriesCard))] : null,
      alone.length ? [h("h2", {}, a.series.length ? "Other books" : "Books"), h("div", { class: "grid" }, alone.map(bookCard))] : null);
  } catch (e) { failed(e); }
}

// --- collections ---
async function newCollection(bookIds) {
  const name = prompt("Name the collection:", "");
  if (!name || !name.trim()) return null;
  try {
    const c = await api("/api/books/collections", { method: "POST", body: { name: name.trim(), books: bookIds } });
    toast(`Made “${c.name}”`);
    return c;
  } catch (e) { toast(e.message, 6000); return null; }
}
async function addToCollection(p) {
  const cols = await api("/api/books/collections");
  return new Promise((resolve) => {
    const close = () => { box.remove(); resolve(); };
    const add = async (c) => {
      try { await api(`/api/books/collections/${c.id}/books`, { method: "POST", body: { books: [p.book.id] } }); toast(`Added to “${c.name}”`); close(); viewBook(p.book.id); }
      catch (e) { toast(e.message, 6000); }
    };
    const box = h("div", { class: "modal", onclick: (e) => { if (e.target === box) close(); } },
      h("div", { class: "panel" }, h("h2", {}, "Add to a collection"),
        h("div", { class: "pick" }, cols.map((c) => h("button", { class: "pick-row", disabled: p.collections.includes(c.id), onclick: () => add(c) },
          c.name, h("span", { class: "muted small" }, p.collections.includes(c.id) ? " · already in it" : ` · ${plural(c.books, "book")}`)))),
        h("div", { class: "row", style: "margin-top:10px" },
          h("button", { class: "primary", onclick: async () => { const c = await newCollection([p.book.id]); if (c) { close(); viewBook(p.book.id); } } }, "New collection"),
          h("button", { onclick: close }, "Cancel"))));
    document.body.append(box);
  });
}
async function viewBookCollection(id) {
  enter(`collection:${id}`, "Collection", () => viewBookCollection(id), true);
  show(skeleton("list"));
  try {
    const c = await api(`/api/books/collections/${id}`);
    const move = async (i, d) => {
      const order = c.books.map((b) => b.id);
      [order[i], order[i + d]] = [order[i + d], order[i]];
      try { await api(`/api/books/collections/${id}`, { method: "PUT", body: { order } }); viewBookCollection(id); } catch (e) { toast(e.message, 6000); }
    };
    const total = c.books.reduce((n, b) => n + b.duration_s, 0);
    show(backButton("Collections", () => viewBooks(null, "collections")),
      h("div", { class: "hero" }, art(c.books[0] && c.books[0].cover_url ? media(c.books[0].cover_url) : null, "🗂"),
        h("div", {}, h("div", { class: "muted small" }, "COLLECTION"), h("h1", {}, c.name),
          c.description ? h("div", { class: "muted" }, c.description) : null,
          h("div", { class: "muted small" }, `${plural(c.books.length, "book")}${total ? ` · ${hrsMin(total)}` : ""}`),
          h("div", { class: "row", style: "margin-top:12px" },
            c.books.length ? ibtn("play", "Play collection", { class: "primary", onclick: () => playBooks(c.books, c.name) }) : null,
            moreButton([
              ["edit", "Rename", async () => {
                const name = prompt("New name:", c.name);
                if (!name || !name.trim()) return;
                try { await api(`/api/books/collections/${id}`, { method: "PUT", body: { name: name.trim() } }); viewBookCollection(id); } catch (e) { toast(e.message, 6000); }
              }],
              ["edit", "Change the description", async () => {
                const description = prompt("Description:", c.description || "");
                if (description === null) return;
                try { await api(`/api/books/collections/${id}`, { method: "PUT", body: { description } }); viewBookCollection(id); } catch (e) { toast(e.message, 6000); }
              }],
              ["remove", "Delete collection", async () => {
                if (!confirm(`Delete the collection “${c.name}”? Its books stay.`)) return;
                try { await api(`/api/books/collections/${id}`, { method: "DELETE" }); toast("Deleted"); viewBooks(null, "collections"); } catch (e) { toast(e.message, 6000); }
              }],
            ])))),
      c.books.length ? h("div", { class: "episodes" }, c.books.map((b, i) => h("div", { class: `episode${b.finished ? " played" : ""}`, onclick: () => viewBook(b.id) },
        ib("play", b.position_s > 5 && !b.finished ? "Resume" : "Play", async () => playBook(await api(`/api/books/${b.id}`))),
        art(b.cover_url ? media(b.cover_url) : null, "📖", "ep-art"),
        h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, b.title),
          h("div", { class: "muted small ep-meta" }, b.authors.join(", "), " · ", hrsMin(b.duration_s), " ", bookBar(b) || "")),
        i > 0 ? ib("up", "Move up", () => move(i, -1)) : h("span", { class: "ib-space" }),
        i < c.books.length - 1 ? ib("up", "Move down", () => move(i, 1), { class: "ib flip" }) : h("span", { class: "ib-space" }),
        ib("remove", "Take out of the collection", async () => {
          try { await api(`/api/books/collections/${id}/books/${b.id}`, { method: "DELETE" }); viewBookCollection(id); } catch (e) { toast(e.message, 6000); }
        }))))
        : h("p", { class: "muted" }, "No books in it yet. Use “Add to a collection” on a book's page."));
  } catch (e) { failed(e); }
}
// Play several books one after another (a collection), from the first one you haven't finished, at your place.
async function playBooks(list, label) {
  let start = list.findIndex((b) => !b.finished);
  if (start < 0) start = 0;
  const pages = [];
  for (const b of list.slice(start)) {
    try { pages.push(await api(`/api/books/${b.id}`)); } catch { /* gone */ }
  }
  if (!pages.length) return;
  const items = pages.flatMap((p) => bookParts(p));
  items.forEach((x) => { if (x.book_id !== pages[0].book.id) delete x.start_at; });
  playList(items, Math.max(0, items.findIndex((x) => "start_at" in x)));
  toast(`Playing ${label}`);
}

// --- bookmarks ---
async function addBookmark(bookId, pos) {
  const note = prompt(`Bookmark at ${clock(pos)}. A note (optional):`, "");
  if (note === null) return false;
  try { await api(`/api/books/${bookId}/bookmarks`, { method: "POST", body: { position_s: Math.round(pos * 10) / 10, note } }); toast("Bookmarked"); return true; }
  catch (e) { toast(e.message, 6000); return false; }
}
function bookmarkRows(p) {
  const id = p.book.id;
  return h("div", { class: "episodes" }, p.bookmarks.map((m) => {
    const ch = chapterAt({ chapters: p.chapters, book_duration: p.book.duration_s }, m.position_s).ch;
    return h("div", { class: "episode chapter-row" },
      ib("play", "Play from here", () => (isBook() && player.current.book_id === id ? seekBook(m.position_s) : playBook(p, m.position_s))),
      h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, m.note || "Bookmark"),
        h("div", { class: "muted small" }, `${clock(m.position_s)}${ch && ch.title ? ` · ${ch.title}` : ""} · ${new Date(m.created_at * 1000).toLocaleDateString()}`)),
      ib("edit", "Change the note", async () => {
        const note = prompt("Note:", m.note);
        if (note === null) return;
        try { await api(`/api/books/${id}/bookmarks/${m.id}`, { method: "PUT", body: { note } }); viewBook(id); } catch (e) { toast(e.message, 6000); }
      }),
      ib("remove", "Delete the bookmark", async () => {
        try { await api(`/api/books/${id}/bookmarks/${m.id}`, { method: "DELETE" }); viewBook(id); } catch (e) { toast(e.message, 6000); }
      }));
  }));
}

// --- listening stats (kept apart from music stats) ---
async function bookStatsBody() {
  const st = await api("/api/books/stats");
  if (!st.sessions_count) return h("p", { class: "muted" }, "No listening yet. Your time with audiobooks shows here (it's kept apart from your music stats).");
  const tile = (label, value) => h("div", { class: "stat-tile" }, h("div", { class: "muted small" }, label), h("div", { class: "stat-big" }, value));
  const bars = (vals, labels, title) => {
    const max = Math.max(1, ...vals);
    return h("div", { class: "book-bars", role: "img", "aria-label": title },
      vals.map((v, i) => h("div", { class: "book-bar", title: `${labels[i]}: ${hrsMin(v)}` },
        h("span", { style: `height:${Math.round(100 * v / max)}%` }), h("small", {}, labels[i].length > 3 ? "" : labels[i]))));
  };
  const days = st.days.map((d) => d.seconds), dayNames = st.days.map((d) => new Date(`${d.day}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" }));
  const wk = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  return [
    h("div", { class: "stat-tiles" }, tile("Today", hrsMin(st.today_s)), tile("Last 7 days", hrsMin(st.week_s)), tile("All time", hrsMin(st.total_s)),
      tile(st.finished_this_year ? `Finished (${st.finished_this_year} this year)` : "Finished", String(st.finished_count)),
      tile("Days in a row", String(st.streak_days))),
    h("h2", {}, "The last 30 days"), bars(days, dayNames, "Listening each day"),
    h("h2", {}, "By day of the week"), bars(st.weekdays, wk, "Listening by weekday"),
    st.books.length ? [h("h2", {}, "Most listened"), h("div", { class: "episodes" }, st.books.map((x) => h("div", { class: "episode", onclick: () => viewBook(x.book.id) },
      art(x.book.cover_url ? media(x.book.cover_url) : null, "📖", "ep-art"),
      h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, x.book.title), h("div", { class: "muted small" }, x.book.authors.join(", "))),
      h("span", { class: "muted small" }, hrsMin(x.seconds)))))] : null,
    h("h2", {}, "Recent sessions"),
    h("div", { class: "episodes" }, st.sessions.map((x) => h("div", { class: "episode", ...(x.book ? { onclick: () => viewBook(x.book.id) } : {}) },
      h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, x.book ? x.book.title : "A book that's gone"),
        h("div", { class: "muted small" }, `${new Date(x.started_at * 1000).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}${x.device ? ` · ${x.device}` : ""} · ${clock(x.start_pos)} → ${clock(x.end_pos)}`)),
      h("span", { class: "muted small" }, hrsMin(x.listened_s))))),
  ];
}

async function podcastStatsBody() {
  const st = await api("/api/podcasts/stats");
  if (!st.total_s) return h("p", { class: "muted" }, "No podcast listening yet. Your time with podcasts shows here (it's kept apart from your music stats).");
  const tile = (label, value) => h("div", { class: "stat-tile" }, h("div", { class: "muted small" }, label), h("div", { class: "stat-big" }, value));
  const max = Math.max(1, ...st.days.map((d) => d.seconds));
  return [
    h("div", { class: "stat-tiles" }, tile("Last 7 days", hrsMin(st.week_s)), tile("Last 30 days", hrsMin(st.month_s)),
      tile("All time", hrsMin(st.total_s)), tile("Episodes finished", String(st.finished))),
    h("h2", {}, "The last 30 days"),
    h("div", { class: "book-bars", role: "img", "aria-label": "Podcast listening each day" }, st.days.map((d) => h("div", { class: "book-bar",
      title: `${new Date(`${d.day}T12:00`).toLocaleDateString(undefined, { day: "numeric", month: "short" })}: ${hrsMin(d.seconds)}` },
    h("span", { style: `height:${Math.round(100 * d.seconds / max)}%` }), h("small", {}, "")))),
    st.shows.length ? [h("h2", {}, "Your most listened shows"), h("div", { class: "episodes" }, st.shows.map((x) => h("div", { class: "episode", onclick: () => viewShow(x.id) },
      art(x.thumbnail, "🎙", "ep-art"), h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, x.title)),
      h("span", { class: "muted small" }, hrsMin(x.seconds)))))] : null,
  ];
}

function bookBadge(n) { const b = $("book-badge"); if (!b) return; b.hidden = !n; b.textContent = n > 99 ? "99+" : String(n); }
async function refreshBookBadge() { try { bookBadge((await api("/api/books")).needs_match); } catch { /* fine */ } }
setTimeout(refreshBookBadge, 3500);

// Delete a book's files: while it's in someone else's books, say whose and ask again (step 4: files only go once
// nobody has the book, unless a parent deletes it for everyone).
async function deleteBook(p) {
  const b = p.book;
  const others = p.others || [];
  const ask = others.length
    ? `“${b.title}” is also in ${others.join(" and ")}'s books. Delete its files from this PC for everyone? This can't be undone.`
    : `Delete “${b.title}” and its files from this PC? This can't be undone.`;
  if (!confirm(ask)) return;
  try {
    await api(`/api/books/${b.id}${others.length ? "?everyone=true" : ""}`, { method: "DELETE" });
    toast("Deleted"); go("books");
  } catch (e) { toast(e.message, 6000); }
}

// --- one book ---
async function viewBook(id, note = null) {
  enter(`book:${id}`, "Book", () => viewBook(id), true);
  show(skeleton("list"));
  try {
    const p = await api(`/api/books/${id}`);
    const b = p.book;
    const parent = true;
    const seriesLinks = b.series.map((x) => h("a", { href: "#", onclick: (e) => { e.preventDefault(); viewSeries(x.name); } },
      x.seq ? `Book ${x.seq} of ${x.name}` : x.name));
    const resume = b.position_s > 5 && !b.finished;
    const mark = async (finished) => {
      try { await api(`/api/books/${id}/progress`, { method: "PUT", body: { position_s: 0, finished } }); toast(finished ? "Marked finished" : "Marked not finished"); viewBook(id); }
      catch (e) { toast(e.message, 6000); }
    };
    const facts = [p.year, p.publisher, p.language, p.abridged === true ? "Abridged" : p.abridged === false ? "Unabridged" : null,
      p.genres.length ? p.genres.join(", ") : null, p.asin ? `ASIN ${p.asin}` : null, p.isbn ? `ISBN ${p.isbn}` : null].filter(Boolean);
    show(backButton("Books", () => go("books")),
      h("div", { class: "hero" }, bookCover(b),
        h("div", {},
          h("div", { class: "muted small" }, "AUDIOBOOK"), h("h1", {}, b.title),
          b.subtitle ? h("div", { class: "muted" }, b.subtitle) : null,
          h("div", {}, b.authors.length ? linkList(b.authors, authorLink) : "Unknown author"),
          b.narrators.length ? h("div", { class: "muted small" }, "Narrated by ", ...linkList(b.narrators, narratorLink)) : null,
          seriesLinks.length ? h("div", { class: "small" }, ...seriesLinks.flatMap((a, i) => (i ? [" · ", a] : [a]))) : null,
          h("div", { class: "muted small" }, `${hrsMin(b.duration_s)} · ${p.chapters.length} chapter${p.chapters.length === 1 ? "" : "s"}`, " ", bookBar(b)),
          h("div", { class: "row", style: "margin-top:12px" },
            ibtn("play", resume ? "Resume" : "Play", { class: "primary", onclick: () => playBook(p) }),
            b.finished ? ibtn("check", "Mark not finished", { onclick: () => mark(false) }) : ibtn("check", "Mark finished", { onclick: () => mark(true) }),
            p.can_edit && parent && p.shared_with.length > 1 ? ibtn("person", "Who is this for?", { onclick: () => whoForDialog(p) }) : null,
            p.can_edit ? ibtn("search", ["needs", "nomatch"].includes(b.match_state) ? "Pick the right book" : "Match", { class: ["needs", "nomatch"].includes(b.match_state) ? "attention" : "", onclick: () => matchDialog(id) }) : null,
            moreButton([
              ["add", "Add to a collection", () => addToCollection(p)],
              p.can_edit ? ["edit", "Edit details", () => editBook(p)] : null,
              p.can_edit ? ["bookmark", "Edit chapters", () => chaptersDialog(p)] : null,
              p.can_edit ? ["queueMusic", "The book's files", () => bookFilesDialog(p)] : null,
              p.can_edit ? ["upload", "Write the details into the files", () => writeBookFiles(p)] : null,
              p.can_edit && p.files.length > 1 ? ["book", "Merge into one .m4b", () => mergeBook(p)] : null,
              p.matched_from && p.can_edit ? ["undo", "Use my file's details again", async () => {
                try { await api(`/api/books/${id}/match`, { method: "DELETE" }); toast("Back to your file's details"); viewBook(id); } catch (e) { toast(e.message, 6000); }
              }] : null,
              resume ? ["remove", "Remove from Continue listening", async () => {
                try { await api(`/api/books/${id}/progress`, { method: "DELETE" }); viewBook(id); } catch (e) { toast(e.message, 6000); }
              }] : null,
              p.on_my_shelf ? ["remove", "Remove from my books", async () => {
                try { await api(`/api/books/${id}/mine`, { method: "DELETE" }); toast("Removed from your books (the files stay)"); go("books"); } catch (e) { toast(e.message, 6000); }
              }] : null,
              p.can_edit ? ["remove", "Delete from this PC", () => deleteBook(p)] : null,
            ])))),
      !p.on_my_shelf ? h("p", { class: "row" }, h("span", { class: "muted small" }, `Not in your books${p.others.length ? ` (it's in ${p.others.join(" and ")}'s)` : ""}. `),
        ibtn("add", "Add to my books", { onclick: async () => {
          try { await api(`/api/books/${id}/mine`, { method: "PUT" }); toast("Added to your books"); viewBook(id); } catch (e) { toast(e.message, 6000); }
        } })) : null,
      note || p.note ? h("p", { class: "warn small" }, note || p.note) : null,
      b.match_state === "needs" && p.can_edit ? h("p", { class: "warn small" }, "Dielify found more than one possible book: pick the right one so it gets the right cover, series and chapters.") : null,
      b.match_state === "nomatch" && p.can_edit ? h("p", { class: "warn small" }, "Dielify couldn't find this book. Tell it another title or author, or paste its Audible link, and it looks again.") : null,
      p.matched_from ? h("p", { class: "muted small" }, `Details from ${p.matched_from}. Your audio files are unchanged.`) : null,
      p.description ? h("p", { class: "muted pod-about" }, p.description) : null,
      facts.length ? h("p", { class: "muted small" }, facts.join(" · ")) : null,
      h("div", { class: "row" }, h("h2", { style: "flex:1" }, "Bookmarks"),
        isBook() && player.current.book_id === id
          ? ibtn("bookmark", "Bookmark this place", { onclick: async () => { if (await addBookmark(id, bookPos())) viewBook(id); } }) : null),
      p.bookmarks.length ? bookmarkRows(p)
        : h("p", { class: "muted small" }, "No bookmarks yet. While the book plays, use “Bookmark this place” here or in the player's More menu."),
      h("h2", {}, "Chapters"),
      h("div", { class: "episodes" }, p.chapters.map((c, i) => h("div", { class: "episode chapter-row" },
        ib("play", "Play from here", () => playBook(p, c.start_s)),
        h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, c.title || `Chapter ${i + 1}`)),
        h("span", { class: "muted small" }, clock(c.start_s))))));
  } catch (e) { failed(e); }
}

// --- audiobook tools (Josh, 1 Dec): files, chapters, write into the files, merge, edit many ------------------------
const parseClock = (t) => { const n = String(t).trim().split(":").map(Number); return n.some(isNaN) ? null : n.reduce((a, x) => a * 60 + x, 0); };
function modal(title, ...body) {
  const box = h("div", { class: "modal", onclick: (e) => { if (e.target === box) box.remove(); } }, h("div", { class: "panel wide-panel" }, h("h2", {}, title), ...body));
  document.body.append(box);
  return box;
}
async function bookFilesDialog(p) {
  let files;
  try { files = await api(`/api/books/${p.book.id}/files`); } catch (e) { return toast(e.message, 6000); }
  const list = h("div", { class: "file-list" });
  const paint = () => list.replaceChildren(...files.map((f, i) => h("div", { class: `file-row${f.on ? "" : " off"}` },
    h("input", { type: "checkbox", checked: f.on, title: "Plays", onchange: (e) => { f.on = e.target.checked; paint(); } }),
    h("span", { class: "grow" }, f.name), h("span", { class: "muted small" }, clock(f.duration_s)),
    ib("up", "Earlier", () => { if (i) { [files[i - 1], files[i]] = [files[i], files[i - 1]]; paint(); } }),
    ib("down", "Later", () => { if (i < files.length - 1) { [files[i + 1], files[i]] = [files[i], files[i + 1]]; paint(); } }))));
  paint();
  const box = modal("The book's files",
    h("p", { class: "muted small" }, "The order they play in, and which ones play. Your files aren't touched."), list,
    h("div", { class: "row", style: "margin-top:10px" },
      h("button", { class: "primary", onclick: async () => {
        try {
          await api(`/api/books/${p.book.id}/files`, { method: "PUT", body: { order: files.map((f) => f.relpath), off: files.filter((f) => !f.on).map((f) => f.relpath) } });
          box.remove(); toast("Saved"); viewBook(p.book.id);
        } catch (e) { toast(e.message, 6000); }
      } }, "Save"),
      h("button", { onclick: async () => {
        try { await api(`/api/books/${p.book.id}/files`, { method: "PUT", body: { order: [], off: [] } }); box.remove(); toast("Back to the files' own order"); viewBook(p.book.id); } catch (e) { toast(e.message, 6000); }
      } }, "Back to the files' own order"),
      h("button", { onclick: () => box.remove() }, "Cancel")));
}
function chaptersDialog(p) {
  const rows = p.chapters.map((c) => ({ title: c.title, start: clock(c.start_s) }));
  const list = h("div", { class: "file-list" });
  const paint = () => list.replaceChildren(...rows.map((c, i) => h("div", { class: "file-row" },
    h("input", { type: "text", value: c.start, class: "time-in", title: "Starts at (h:mm:ss)", oninput: (e) => { c.start = e.target.value; } }),
    h("input", { type: "text", value: c.title, class: "grow", oninput: (e) => { c.title = e.target.value; } }),
    ib("remove", "Remove this chapter", () => { rows.splice(i, 1); paint(); }))));
  paint();
  const box = modal("Chapters",
    h("p", { class: "muted small" }, "Change names and start times (h:mm:ss). Saved in Dielify; to put them into the file too, use “Write the details into the files”."),
    list,
    h("div", { class: "row", style: "margin-top:10px" },
      h("button", { onclick: () => { rows.push({ title: `Chapter ${rows.length + 1}`, start: player.current && player.current.book_id === p.book.id ? clock(bookPos()) : "0:00" }); paint(); } }, icon("add", "ico lead"), "Add a chapter"),
      h("span", { class: "grow" }),
      h("button", { class: "primary", onclick: async () => {
        const chapters = rows.map((c) => ({ title: c.title, start_s: parseClock(c.start) }));
        if (chapters.some((c) => c.start_s === null)) return toast("A start time isn't a time (use h:mm:ss)", 5000);
        try { await api(`/api/books/${p.book.id}/chapters`, { method: "PUT", body: { chapters } }); box.remove(); toast("Chapters saved"); viewBook(p.book.id); } catch (e) { toast(e.message, 6000); }
      } }, "Save"),
      h("button", { onclick: async () => {
        try { await api(`/api/books/${p.book.id}/chapters`, { method: "PUT", body: { chapters: null } }); box.remove(); toast("Back to the file's chapters"); viewBook(p.book.id); } catch (e) { toast(e.message, 6000); }
      } }, "Use the file's chapters"),
      h("button", { onclick: () => box.remove() }, "Cancel")));
}
async function writeBookFiles(p) {
  if (!confirm(`Write Dielify's details for “${p.book.title}” into its files?\n\nTitle, authors, narrators, series and the cover go into the audio files themselves${p.files.length === 1 ? ", and the chapters into the .m4b" : ""}. Other apps (and this book's own app, e.g. Libation) then see them too. The audio isn't changed.`)) return;
  toast("Writing…");
  try {
    const r = await api(`/api/books/${p.book.id}/write-files`, { method: "POST" });
    toast(`Written into ${r.files} file${r.files === 1 ? "" : "s"}${r.chapters ? ", with the chapters" : ""}`); viewBook(p.book.id);
  } catch (e) { toast(e.message, 8000); }
}
async function mergeBook(p) {
  let st;
  try { st = await api(`/api/books/${p.book.id}/merge`); } catch (e) { return toast(e.message, 6000); }
  if (!st.can) return toast(st.why_not, 6000);
  if (!confirm(`Merge the ${p.files.length} files of “${p.book.title}” into one .m4b with chapters?\n\nOnce the new file checks out, the separate files are deleted. Your place, bookmarks and the book stay the same. MP3 files are turned into AAC (128 kbps); this can take a few minutes.`)) return;
  try { await api(`/api/books/${p.book.id}/merge`, { method: "POST" }); } catch (e) { return toast(e.message, 6000); }
  toast("Merging… (you can carry on meanwhile)", 5000);
  const poll = async () => {
    const s = await api(`/api/books/${p.book.id}/merge`).catch(() => null);
    if (!s || s.state === "running") return setTimeout(poll, 3000);
    toast(s.message, s.state === "failed" ? 9000 : 4000);
    if (view === "books") viewBook(p.book.id);
  };
  setTimeout(poll, 3000);
}
function editManyDialog(list) {
  const picked = new Set();
  const field = (label, key) => { const i = h("input", { type: "text", placeholder: "Leave empty: not changed" }); i.dataset.key = key; return h("label", { class: "edit-row" }, h("span", {}, label), i); };
  const fields = [field("Authors (comma between)", "authors"), field("Narrators", "narrators"), field("Series", "series"), field("Genres", "genres")];
  const count = h("span", { class: "muted small" }, "None picked");
  const rows = h("div", { class: "file-list tall" }, list.map((b) => h("label", { class: "file-row" },
    h("input", { type: "checkbox", onchange: (e) => { e.target.checked ? picked.add(b.id) : picked.delete(b.id); count.textContent = `${picked.size} picked`; } }),
    h("span", { class: "grow" }, b.title), h("span", { class: "muted small" }, b.authors.join(", ")))));
  const box = modal("Edit several books", h("p", { class: "muted small" }, "Tick the books, fill in what should be the same for all of them."),
    rows, ...fields,
    h("div", { class: "row", style: "margin-top:10px" }, count, h("span", { class: "grow" }),
      h("button", { class: "primary", onclick: async () => {
        const v = Object.fromEntries(fields.map((r) => { const i = r.querySelector("input"); return [i.dataset.key, i.value.trim()]; }));
        const split = (x) => x.split(",").map((s) => s.trim()).filter(Boolean);
        const changes = {};
        if (v.authors) changes.authors = split(v.authors);
        if (v.narrators) changes.narrators = split(v.narrators);
        if (v.genres) changes.genres = split(v.genres);
        if (v.series) changes.series = [{ name: v.series }];
        if (!picked.size || !Object.keys(changes).length) return toast("Tick some books and fill in at least one thing", 5000);
        try {
          const r = await api("/api/books/edit-many", { method: "POST", body: { ids: [...picked], changes } });
          box.remove(); toast(`Changed ${r.changed} book${r.changed === 1 ? "" : "s"}${r.skipped ? ` (${r.skipped} you can't change)` : ""}`); viewBooks(null, "all");
        } catch (e) { toast(e.message, 6000); }
      } }, "Change them"), h("button", { onclick: () => box.remove() }, "Cancel")));
  void box;
}

async function editBook(p) {
  const b = p.book;
  const field = (label, value, key) => { const i = h("input", { type: "text", value: value || "" }); i.dataset.key = key; return h("label", { class: "edit-row" }, h("span", {}, label), i); };
  const close = () => box.remove();
  const rows = [field("Title", b.title, "title"), field("Subtitle", b.subtitle, "subtitle"),
    field("Authors (comma between)", b.authors.join(", "), "authors"), field("Narrators", b.narrators.join(", "), "narrators"),
    field("Series", b.series[0] ? b.series[0].name : "", "series"), field("Number in the series", b.series[0] ? b.series[0].seq : "", "seq"),
    field("Year", p.year, "year"), field("Genres", p.genres.join(", "), "genres")];
  const box = h("div", { class: "modal", onclick: (e) => { if (e.target === box) close(); } },
    h("div", { class: "panel" }, h("h2", {}, "Edit details"), ...rows,
      h("div", { class: "row", style: "margin-top:10px" },
        h("button", { class: "primary", onclick: async () => {
          const v = Object.fromEntries(rows.map((r) => { const i = r.querySelector("input"); return [i.dataset.key, i.value.trim()]; }));
          const list = (x) => x.split(",").map((s) => s.trim()).filter(Boolean);
          const body = { title: v.title || b.title, subtitle: v.subtitle, authors: list(v.authors), narrators: list(v.narrators),
            year: v.year, genres: list(v.genres), series: v.series ? [{ name: v.series, seq: v.seq || null }] : [] };
          try { await api(`/api/books/${b.id}`, { method: "PUT", body }); close(); toast("Saved"); viewBook(b.id); } catch (e) { toast(e.message, 6000); }
        } }, "Save"), h("button", { onclick: close }, "Cancel"))));
  document.body.append(box);
}

// --- a series: every book in order, Play each or Play series ---
const seqNum = (q) => { const n = parseFloat(q); return Number.isFinite(n) ? n : 1e6; };
function openLink(url) {
  const app = desktopApp();
  if (app && app.open_url) app.open_url(url); else window.open(url, "_blank", "noopener");
}
async function viewSeries(name) {
  enter(`series:${name}`, name, () => viewSeries(name), true);
  show(skeleton("list"));
  try {
    const s = await api(`/api/books/series?name=${encodeURIComponent(name)}`);
    const first = s.books[0];
    const startAt = s.books.find((b) => b.id === s.start_book);
    const allDone = s.books.every((b) => b.finished);
    show(backButton("Books", () => go("books")),
      h("div", { class: "hero" }, bookCover(first),
        h("div", {}, h("div", { class: "muted small" }, "SERIES"), h("h1", {}, s.name),
          h("div", { class: "muted" }, `${first.authors.join(", ")} · ${(s.missing || []).length ? `${s.books.length} of ${s.books.length + s.missing.length} books` : `${s.books.length} book${s.books.length === 1 ? "" : "s"}`}`),
          h("div", { class: "muted small" }, allDone ? "You've finished every book" : startAt ? `Play series starts at “${startAt.title}”${startAt.position_s > 5 ? `, where you stopped` : ""}` : ""),
          (s.merged || []).length ? h("div", { class: "muted small" }, `Also listed as ${s.merged.join(", ")}`) : null,
          h("div", { class: "row", style: "margin-top:12px" },
            ibtn("play", "Play series", { class: "primary", onclick: () => playSeries(s) }),
            s.can_merge ? moreButton([
              ["merge", "Merge with another series…", () => mergeSeriesDialog(s)],
              (s.merged || []).length ? ["split", "Unmerge", async () => {
                try { await api(`/api/books/series/merge?name=${encodeURIComponent(s.name)}`, { method: "DELETE" }); toast("Unmerged"); viewSeries(s.name); }
                catch (e) { toast(e.message, 6000); }
              }] : null]) : null))),
      h("div", { class: "episodes" }, [
        ...s.books.map((b) => ({ seq: (b.series.find((x) => seriesKey(x.name) === seriesKey(s.name)) || {}).seq, b })),
        ...(s.missing || []).map((m) => ({ seq: m.seq, m })),
      ].sort((x, y) => seqNum(x.seq) - seqNum(y.seq)).map(({ seq, b, m }) => b
        ? h("div", { class: `episode${b.finished ? " played" : ""}`, onclick: () => viewBook(b.id) },
          ib("play", b.position_s > 5 && !b.finished ? "Resume" : "Play", async () => playBook(await api(`/api/books/${b.id}`))),
          h("span", { class: "series-seq" }, seq ? `#${seq}` : "–"),
          art(b.cover_url ? media(b.cover_url) : null, "📖", "ep-art"),
          h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, b.title),
            h("div", { class: "muted small ep-meta" }, hrsMin(b.duration_s), " ", bookBar(b) || "")))
        // a book of the series you don't have (Josh, 2 Dec 2026): shown in its place, greyed, with a link to Audible
        : h("div", { class: "episode missing", title: "Not in your library" },
          h("span", { class: "missing-icon", title: "Not in your library" }, "+"),
          h("span", { class: "series-seq" }, seq ? `#${seq}` : "–"),
          art(m.cover_url, "📖", "ep-art"),
          h("div", { class: "ep-body" }, h("div", { class: "ep-title" }, m.title, h("span", { class: "tag missing-tag" }, "Not in your library")),
            h("div", { class: "muted small ep-meta" }, [m.released ? `Out ${m.released.slice(0, 4)}` : "", m.authors.join(", ")].filter(Boolean).join(" · "),
              m.link ? [" · ", h("button", { class: "link small", onclick: (e) => { e.stopPropagation(); openLink(m.link); } }, "On Audible")] : null))))));
  } catch (e) { failed(e); }
}

// Two spellings of one series are one (books.series_key): "Old Man's War" / "Old Man’s War", "The X" / "X Series"
function seriesKey(name) {
  let k = (name || "").replace(/\s*[([][^)\]]*[)\]]\s*/g, " ").toLowerCase().replace(/&/g, " and ").replace(/['’]/g, "");
  k = k.replace(/[^a-z0-9]+/g, " ").trim().replace(/^the\s+/, "").replace(/\s+(?:series|saga|books|novels|collection|sequence|cycle)$/, "");
  return k || (name || "").toLowerCase();
}
// Merge (Josh, 2 Dec 2026: Audible re-releases books under other series names): pick the series that are really this one
async function mergeSeriesDialog(s) {
  let all = [];
  try { all = (await api("/api/books")).series; } catch (e) { return toast(e.message, 6000); }
  const mine = new Set((s.books[0] || {}).authors || []);
  const others = all.filter((x) => seriesKey(x.name) !== seriesKey(s.name))
    .map((x) => ({ ...x, near: (x.authors || []).some((a) => mine.has(a)) }))
    .sort((a, b) => (b.near - a.near) || a.name.localeCompare(b.name));
  const picked = new Set();
  const find = h("input", { type: "search", placeholder: "Find a series" });
  const list = h("div", { class: "merge-list" });
  const paint = () => {
    const q = find.value.trim().toLowerCase();
    list.replaceChildren(...others.filter((x) => !q || x.name.toLowerCase().includes(q) || (x.authors || []).join(" ").toLowerCase().includes(q))
      .slice(0, 200).map((x) => h("label", { class: "merge-row" },
        h("input", { type: "checkbox", checked: picked.has(x.name), onchange: (e) => { if (e.target.checked) picked.add(x.name); else picked.delete(x.name); } }),
        h("span", {}, x.name), h("span", { class: "muted small" }, ` · ${(x.authors || []).join(", ")} · ${x.books} book${x.books === 1 ? "" : "s"}`))));
  };
  find.oninput = paint;
  const box = modal(`Merge into “${s.name}”`,
    h("p", { class: "muted small" }, "Tick the series that are really this one (a re-release under another name, a second name for it). "
      + "Their books join this series in their own number's place. Your files aren't changed; Unmerge splits them again."),
    find, list,
    h("div", { class: "row" }, h("span", { style: "flex:1" }),
      h("button", { onclick: () => box.remove() }, "Cancel"),
      h("button", { class: "primary", onclick: async () => {
        if (!picked.size) return toast("Tick at least one series");
        try { await api("/api/books/series/merge", { method: "POST", body: { names: [...picked], into: s.name } }); box.remove(); toast("Merged"); viewSeries(s.name); }
        catch (e) { toast(e.message, 6000); }
      } }, "Merge")));
  paint();
  setTimeout(() => find.focus(), 0);
}

// --- playing books: each file of a book is one item; positions are seconds into the whole book ---
function bookParts(p, from = null) {
  const b = p.book;
  const resume = b.finished ? 0 : (b.position_s || 0);
  const at = from !== null ? from : resume;
  return p.files.map((f) => ({
    kind: "book", id: null, video_id: null, book_id: b.id, part: f.idx, offset_s: f.start_s, book_duration: b.duration_s,
    chapters: p.chapters, book_title: b.title, authors: b.authors.join(", "), title: b.title, artist: b.authors.join(", "),
    album: b.narrators.length ? `Read by ${b.narrators.join(", ")}` : "", stream_url: f.stream_url,
    thumb: b.cover_url ? media(b.cover_url) : null, duration_s: f.duration_s, resume_s: resume,
    ...(at >= f.start_s && at < f.start_s + f.duration_s ? { start_at: at - f.start_s } : {}),
  }));
}
function playBook(p, from = null) {
  const parts = bookParts(p, from);
  const i = Math.max(0, parts.findIndex((x) => "start_at" in x));
  playList(parts, i);
}
async function playSeries(s) {
  // from the first book you haven't finished, at your place; then on through the rest (playAt jumps to your place in
  // a later book you'd already started)
  const start = Math.max(0, s.books.findIndex((b) => b.id === s.start_book));
  const pages = [];
  for (const b of s.books.slice(start)) {
    try { pages.push(await api(`/api/books/${b.id}`)); } catch { /* a book that went away */ }
  }
  if (!pages.length) return;
  const items = pages.flatMap((p) => bookParts(p));
  items.forEach((x) => { if (x.book_id !== pages[0].book.id) delete x.start_at; });
  const first = Math.max(0, items.findIndex((x) => "start_at" in x));
  playList(items, first);
  toast(`Playing the ${s.name} series`);
}
const isBook = () => !elsewhere() && player.current && player.current.kind === "book";
const bookPos = () => (player.current ? player.current.offset_s + audio.currentTime : 0);
function chapterAt(t, g) {
  const ch = t.chapters || [];
  let i = 0;
  while (i + 1 < ch.length && ch[i + 1].start_s <= g + 0.25) i++;
  return { i, ch: ch[i], end: i + 1 < ch.length ? ch[i + 1].start_s : t.book_duration };
}
function seekBook(g) {
  const t = player.current;
  const j = player.list.findIndex((x) => x.kind === "book" && x.book_id === t.book_id && g >= x.offset_s && g < x.offset_s + x.duration_s);
  if (j < 0) return;
  if (j === player.index) { audio.currentTime = g - t.offset_s; return; }
  player.list[j].start_at = g - player.list[j].offset_s;
  playAt(j);
}
function nextChapter() {
  const t = player.current, g = bookPos();
  const nxt = (t.chapters || []).find((c) => c.start_s > g + 0.5);
  if (nxt) return seekBook(nxt.start_s);
  const j = player.list.findIndex((x, n) => n > player.index && x.book_id !== t.book_id);
  if (j >= 0) playAt(j);
}
function prevChapter() {
  const t = player.current, g = bookPos();
  const { i, ch } = chapterAt(t, g);
  if (ch && g - ch.start_s > 3) return seekBook(ch.start_s);
  const prev = (t.chapters || [])[i - 1];
  seekBook(prev ? prev.start_s : 0);
}
// Your place: every 10 s while it plays, and when it pauses / changes / ends (the same place on every device).
function saveBook(force, ended = false) {
  const t = player.current;
  if (!t || t.kind !== "book" || elsewhere() || !audio.duration) return;
  const now = Date.now();
  if (!force && now - (saveBook.last || 0) < 10000) return;
  saveBook.last = now;
  const lastPart = ended && !player.list.some((x, n) => n > player.index && x.book_id === t.book_id);
  const pos = t.offset_s + (ended ? audio.duration : audio.currentTime);
  player.list.forEach((x) => { if (x.book_id === t.book_id) x.resume_s = lastPart ? 0 : pos; });
  const listened = Math.min(600, Math.round(bookHeard.s));
  bookHeard.s = 0;
  const device = (remote.devices.find((d) => d.device === remote.you) || {}).name || "This PC";
  api(`/api/books/${t.book_id}/progress`, { method: "PUT", body: { position_s: Math.round(pos), listened_s: listened, device,
    ...(lastPart ? { finished: true } : {}) } }).catch(() => {});
}
let shownChapter = null;
// Listening stats: wall time the book really plays (not seeks), sent with the next saved place.
const bookHeard = { s: 0, at: 0 };
function bookTick() {
  const t = player.current;
  if (!t || t.kind !== "book") { bookHeard.at = 0; return; }
  const now = Date.now();
  if (!audio.paused && !elsewhere() && bookHeard.at) bookHeard.s += Math.min(2, (now - bookHeard.at) / 1000);
  bookHeard.at = audio.paused ? 0 : now;
  const { ch, end } = chapterAt(t, bookPos());
  const label = ch ? ch.title : "";
  if (label !== shownChapter) {
    shownChapter = label;
    t.title = label && label !== t.book_title ? `${label} · ${t.book_title}` : t.book_title;
    paintBar();
  }
  if (sleep.songEnd && !elsewhere() && end && bookPos() >= end - 0.3) {  // sleep timer: the end of this chapter
    clearSleep(); audio.pause(); toast("Sleep timer: stopped at the end of the chapter. Good night 🌙");
  }
}

// --- import: drag and drop, or pick files / a folder ---
function pickBookFiles(folder) {
  const input = h("input", { type: "file", multiple: true, accept: "audio/*,.m4b,.opf,.txt,image/*", style: "display:none" });
  if (folder) input.setAttribute("webkitdirectory", "");
  input.addEventListener("change", () => {
    const files = [...input.files].map((f) => ({ file: f, path: f.webkitRelativePath || f.name }));
    input.remove();
    if (files.length) importBooks(files);
  });
  document.body.append(input);
  input.click();
}
async function droppedFiles(dt) {
  const out = [];
  const walk = async (entry, prefix) => {
    if (entry.isFile) {
      const file = await new Promise((ok, no) => entry.file(ok, no));
      out.push({ file, path: prefix + entry.name });
    } else if (entry.isDirectory) {
      const reader = entry.createReader();
      for (;;) {
        const batch = await new Promise((ok, no) => reader.readEntries(ok, no));
        if (!batch.length) break;
        for (const e of batch) await walk(e, `${prefix}${entry.name}/`);
      }
    }
  };
  const entries = [...dt.items].map((i) => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
  if (!entries.length) return [...dt.files].map((f) => ({ file: f, path: f.name }));
  for (const e of entries) await walk(e, "");
  return out;
}
document.addEventListener("dragover", (e) => { if (view === "books" && e.dataTransfer && [...e.dataTransfer.types].includes("Files")) { e.preventDefault(); main.classList.add("dropping"); } });
document.addEventListener("dragleave", (e) => { if (!e.relatedTarget) main.classList.remove("dropping"); });
document.addEventListener("drop", async (e) => {
  main.classList.remove("dropping");
  if (view !== "books" || !e.dataTransfer || !e.dataTransfer.files.length) return;
  e.preventDefault();
  const files = await droppedFiles(e.dataTransfer);
  if (files.length) importBooks(files);
});
// What belongs to an audiobook: audio, covers, and the small files that describe a book (books.part_of_a_book).
const BOOK_FILES = /\.(m4b|m4a|mp3|opus|ogg|oga|flac|aac|mp4|jpe?g|png|webp|opf|txt|nfo|cue|json)$/i;
async function importBooks(files) {
  // anything else in a folder (a PDF, a program, desktop.ini) is left out instead of stopping the import (Josh, 2 Dec)
  const skipped = files.filter((f) => !BOOK_FILES.test(f.path)).map((f) => f.path.split(/[\/]/).pop());
  files = files.filter((f) => BOOK_FILES.test(f.path));
  if (!files.some((f) => /\.(m4b|m4a|mp3|opus|ogg|oga|flac|aac|mp4)$/i.test(f.path)))
    return toast(skipped.length ? `No audio files in there (only ${skipped.slice(0, 3).join(", ")}${skipped.length > 3 ? "…" : ""})` : "No audio files in there", 8000);
  const total = files.reduce((n, f) => n + f.file.size, 0);
  const bar = h("span", { style: "width:0%" });
  const line = h("div", { class: "muted small" }, "Starting…");
  const box = h("div", { class: "modal" }, h("div", { class: "panel" }, h("h2", {}, "Adding audiobooks"),
    h("div", { class: "ep-bar import-bar" }, bar), line));
  document.body.append(box);
  let sent = 0;
  try {
    const { id } = await api("/api/books/imports", { method: "POST" });
    for (const f of files) {
      line.textContent = `${f.path} (${Math.round(sent / 1048576)} of ${Math.round(total / 1048576)} MB)`;
      const r = await fetch(`/api/books/imports/${id}/files?path=${encodeURIComponent(f.path)}`,
        { method: "PUT", headers: { Authorization: `Bearer ${KEY}` }, body: f.file });
      if (!r.ok) {
        const d = await r.json().catch(() => ({}));
        throw new Error(typeof d.detail === "string" ? d.detail : `The PC couldn't take ${f.path} (error ${r.status})`);
      }
      sent += f.file.size;
      bar.style.width = `${Math.round(100 * sent / Math.max(1, total))}%`;
    }
    line.textContent = "Looking up the books…";
    const done = await api(`/api/books/imports/${id}/finish`, { method: "POST" });
    box.remove();
    const out = [...skipped, ...(done.left_out || [])];
    if (out.length) toast(`Left out ${out.length} file${out.length === 1 ? "" : "s"} that ${out.length === 1 ? "isn't" : "aren't"} part of an audiobook: `
      + `${out.slice(0, 3).join(", ")}${out.length > 3 ? "…" : ""}`, 8000);
    for (const p of done.books) await afterImport(p);
    if (view === "books") viewBooks();
  } catch (e) { box.remove(); toast(e.message, 8000); }
}
// After an import: pick the right book if Dielify isn't sure; then (parents) who it's for.
async function afterImport(p) {
  if (["needs", "nomatch"].includes(p.book.match_state) && p.can_edit) p = (await matchDialog(p.book.id, true)) || p;
  else toast(p.book.match_state === "auto" ? `Added “${p.book.title}” (details from ${p.matched_from})` : `Added “${p.book.title}”`);
  if (p.shared_with.length > 1) await whoForDialog(p, true);
}

// --- picking the right book (Josh's requirement) ---
function matchDialog(id, importing = false) { return matchReview([id], { importing }); }

// --- which book is it? (2 Dec 2026: Josh, "make matching more user friendly and accurate") ------------------------
// One book at a time: what your files say on the left, the results on the right with each part compared (title,
// author, length, narrators, series). Goes through a list (Settings > Audiobooks > Matching, the Books page).
const CHECK_NAMES = { title: "Title", author: "Author", length: "Length", narrators: "Narrator", series: "Series no." };
const CHECK_MARK = { ok: "✓", near: "≈", off: "✗" };
function matchReview(queue, opts = {}) {
  return new Promise((resolve) => {
    let i = 0, result = null, data = null;
    const NAMES = { cover: "Cover", title: "Title", subtitle: "Subtitle", authors: "Authors", narrators: "Narrators", series: "Series",
      description: "Description", genres: "Genres", publisher: "Publisher", year: "Year", language: "Language", isbn: "ISBN", asin: "ASIN",
      explicit: "Explicit mark", abridged: "Abridged / unabridged", chapters: "Chapters (from Audible)" };
    const head = h("div", { class: "row review-head" });
    const yours = h("div", { class: "review-yours" });
    const results = h("div", { class: "review-results" });
    const title = h("input", { type: "text", placeholder: "Title" });
    const author = h("input", { type: "text", placeholder: "Author" });
    const ident = h("input", { type: "text", placeholder: "or paste an Audible link / ASIN / ISBN" });
    const finish = () => { box.remove(); refreshBookBadge(); if (!opts.importing && view === "books") viewBooks(); resolve(result); };
    const next = () => { i += 1; if (i >= queue.length) finish(); else load(); };
    const act = async (fn, msg) => {
      try { result = await fn(); if (msg) toast(msg); next(); } catch (e) { toast(e.message, 6000); }
    };
    const lenWords = (c) => {
      if (!c.duration_s) return "its length isn't known";
      const d = Math.round((c.duration_s - data.duration_s) / 60);
      return `${hrsMin(c.duration_s)} · ${Math.abs(d) <= 1 ? "same length as yours" : `${Math.abs(d)} min ${d > 0 ? "longer" : "shorter"} than yours`}`;
    };
    const card = (c) => {
      const fields = h("div", { class: "match-fields" },
        ...Object.keys(NAMES).filter((k) => (k === "cover" ? c.cover_url : k === "chapters" ? c.asin && c.duration_s
          : c[k] !== null && c[k] !== undefined && !(Array.isArray(c[k]) && !c[k].length)))
          .map((k) => h("label", { class: "chk" }, h("input", { type: "checkbox", value: k, ...(c.fields.includes(k) ? { checked: true } : {}) }), NAMES[k])));
      fields.hidden = true;   // "Choose what to take" opens it
      const voices = c.narrators.length > 3 ? `${c.narrators.slice(0, 3).join(", ")} +${c.narrators.length - 3} more` : c.narrators.join(", ");
      const chips = Object.entries(c.checks || {}).filter(([, v]) => v !== "?").map(([k, v]) =>
        h("span", { class: `chip-check ${v}` }, `${CHECK_MARK[v] || ""} ${CHECK_NAMES[k] || k}`));
      const current = data.matched_key === c.key;
      return h("div", { class: "review-card" + (current ? " current" : "") },
        art(c.cover_url, "📖", "rc-art"),
        h("div", { class: "rc-body" },
          h("div", { class: "rc-title" }, c.title || "?", c.subtitle ? h("span", { class: "muted" }, ` · ${c.subtitle}`) : null,
            current ? h("span", { class: "tag" }, "what it has now") : null),
          h("div", { class: "small" }, c.authors.join(", ") || "Author not known", voices ? h("span", { class: "muted" }, ` · read by ${voices}`) : null),
          h("div", { class: "muted small" }, [lenWords(c),
            c.series.length ? `${c.series[0].name}${c.series[0].seq ? ` #${c.series[0].seq}` : ""}` : null, c.year,
            c.abridged === true ? "Abridged" : null, c.language && c.language !== "English" ? c.language : null, c.source].filter(Boolean).join(" · ")),
          h("div", { class: "rc-checks" }, ...chips),
          c.book_only ? h("div", { class: "small", style: "margin-top:6px" }, h("b", {}, "Same book, another recording. "),
            "Takes the book's title, author, series and description; your recording's narrators, length and chapters stay.")
            : null,
          fields),
        h("div", { class: "rc-actions" },
          c.book_only ? h("span", { class: "score", title: "The same book; your recording isn't sold there" }, "Book")
            : h("span", { class: `score${c.score >= 0.9 ? " good" : ""}`, title: "How sure Dielify is" }, `${Math.round(c.score * 100)}%`),
          h("button", { class: "primary", onclick: () => act(async () => api(`/api/books/${queue[i]}/match`, { method: "POST",
            body: { key: c.key, fields: fields.hidden ? null : [...fields.querySelectorAll("input:checked")].map((x) => x.value) } }),
          `Using “${c.title}”`) }, current ? "Use it again" : "Use this"),
          h("button", { class: "link small", onclick: () => { fields.hidden = !fields.hidden; } }, "Choose what to take")));
    };
    const paint = () => {
      const y = data.yours || {};
      head.replaceChildren(...[h("h2", { style: "flex:1;margin:0" }, "Which book is it?"),
        queue.length > 1 ? h("span", { class: "muted" }, `${i + 1} of ${queue.length}`) : null,
        queue.length > 1 ? h("button", { onclick: next }, "Skip") : null,
        h("button", { onclick: finish }, "Close")].filter(Boolean));
      yours.replaceChildren(...[h("div", { class: "muted small" }, "YOUR FILES"),
        h("div", { class: "rc-title" }, y.title || "?"),
        h("div", { class: "small" }, (y.authors || []).join(", ") || "Author not known"),
        (y.narrators || []).length ? h("div", { class: "small muted" }, `read by ${y.narrators.join(", ")}`) : null,
        h("div", { class: "small" }, hrsMin(y.duration_s)),
        (y.series || []).length ? h("div", { class: "small muted" }, `${y.series[0].name}${y.series[0].seq ? ` #${y.series[0].seq}` : ""}`) : null,
        y.asin ? h("div", { class: "small muted" }, `Audible id ${y.asin}`) : null,
        h("div", { class: "small muted rc-path" }, `${y.relpath} (${y.files} file${y.files === 1 ? "" : "s"})`),
        data.doubts.length ? h("div", { class: "review-doubts" }, h("b", {}, "Why it's worth a look"),
          ...data.doubts.map((d) => h("div", { class: "small" }, d))) : null,
        h("div", { class: "review-own" },
          ["auto", "picked"].includes(data.state) && data.doubts.length
            ? h("button", { class: "primary", onclick: () => act(() => api(`/api/books/${queue[i]}/match/confirm`, { method: "POST" }), "Kept as it is") }, "It's right")
            : null,
          h("button", { onclick: () => act(() => api(`/api/books/${queue[i]}/match`, { method: "DELETE" }), "Using your files' own details") },
            "Keep my files' details"))].filter(Boolean));
      if (!title.value && !author.value && !ident.value) { title.value = y.title || ""; author.value = (y.authors || [])[0] || ""; }
      const lost = data.state === "nomatch" || !data.candidates.some((c) => ["ok", "near"].includes((c.checks || {}).title));
      results.replaceChildren(...[
        lost ? h("div", { class: "review-lost" }, h("b", {}, "Dielify couldn't find this book"),
          h("p", { class: "small" }, "Change the title or author below (as the shop would write it), or paste the book's Audible link "
            + "or ASIN, then Search: Dielify looks again. If no shop sells your recording (a radio drama), search for the book itself: "
            + "Dielify takes the book's details and keeps your recording's own.")) : null,
        ...data.candidates.map(card)].filter(Boolean));
      if (lost) setTimeout(() => title.focus(), 0);
    };
    const load = async (body = null) => {
      results.replaceChildren(h("p", { class: "muted" }, "Looking it up…"));
      if (!body) { title.value = ""; author.value = ""; ident.value = ""; }   // the next book starts with its own names
      try {
        data = body ? await api(`/api/books/${queue[i]}/match/search`, { method: "POST", body }) : await api(`/api/books/${queue[i]}/match`);
        if (!body) { title.value = (data.yours && data.yours.title) || ""; author.value = (data.yours && data.yours.authors[0]) || ""; ident.value = ""; }
        paint();
      } catch (e) { results.replaceChildren(h("p", { class: "warn" }, e.message)); }
    };
    const box = h("div", { class: "modal" },
      h("div", { class: "panel review-panel" }, head,
        h("p", { class: "muted small" }, "Your files are never changed: only the details Dielify shows. ✓ agrees with your files, ≈ nearly, ✗ doesn't."),
        h("div", { class: "review-grid" }, yours,
          h("div", {}, results,
            h("form", { class: "row review-search", onsubmit: (e) => {
              e.preventDefault();
              load(ident.value.trim() ? { ident: ident.value.trim() } : { title: title.value.trim() || null, author: author.value.trim() || null });
            } }, title, author, ident, h("button", {}, "Search"))))));
    document.body.append(box);
    load();
  });
}
async function reviewMatches() {
  try {
    const r = await api("/api/books/matching");
    const ids = [...r.needs, ...r.check].map((x) => x.id);
    if (!ids.length) return toast("Every book has its details: nothing to look at");
    await matchReview(ids);
    if (view === "settings") viewSettings();
  } catch (e) { toast(e.message, 6000); }
}

// --- Rebuild: every book read again and matched again (2 Dec 2026) --------------------------------------------------
function rebuildBooks() {
  const keep = h("input", { type: "checkbox", checked: true });
  const box = modal("Rebuild the audiobooks?",
    h("p", {}, "Dielify forgets what it worked out about every book (titles from the files, matches, covers) and works it out again: "
      + "it reads each book's files and looks each one up again. That takes a while; the books stay playable."),
    h("p", { class: "muted small" }, "Kept: who each book is for, listening places, bookmarks, listening time, collections. Your files are never changed."),
    h("label", { class: "chk" }, keep, "Keep the books I picked or kept by hand"),
    h("div", { class: "row", style: "margin-top:12px" },
      h("button", { class: "primary", onclick: async () => {
        try { await api("/api/books/rebuild", { method: "POST", body: { keep_picks: keep.checked } }); box.remove(); toast("Rebuilding the audiobooks…"); watchRebuild(); }
        catch (e) { toast(e.message, 6000); }
      } }, "Rebuild"),
      h("button", { onclick: () => box.remove() }, "Cancel")));
}
function watchRebuild() {
  const tick = async () => {
    let r;
    try { r = await api("/api/books/rebuild"); } catch { return; }
    if (view === "settings" && settingsTab === "Audiobooks") viewSettings();
    if (r.running) setTimeout(tick, 3000);
    else { toast(`Audiobooks rebuilt: ${r.message}`); refreshBookBadge(); }
  };
  setTimeout(tick, 2000);
}

// --- books on the drive twice (Josh, 2 Dec 2026): keep one copy, the other goes to the Recycle Bin ------------------
const gb = (bytes) => bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.max(1, Math.round(bytes / 1e6))} MB`;
async function dupesDialog() {
  let d;
  try { d = await api("/api/books/duplicates"); } catch (e) { return toast(e.message, 6000); }
  const keepOf = new Map(d.groups.map((g, i) => [i, g.keep]));
  const body = h("div", { class: "dupe-list" });
  const remove = async (items) => {   // items: [{keep, remove: [ids], size}]
    const files = items.reduce((n, x) => n + x.remove.length, 0), size = items.reduce((n, x) => n + x.size, 0);
    if (!confirm(`Move ${files} cop${files === 1 ? "y" : "ies"} (${gb(size)}) to the Recycle Bin?\n\n`
      + "Anyone's place, bookmarks and listening time move to the copy you keep. You can get the files back from the Recycle Bin.")) return;
    let freed = 0;
    for (const x of items) {
      try { freed += (await api("/api/books/duplicates/remove", { method: "POST", body: { keep: x.keep, remove: x.remove } })).freed; }
      catch (e) { toast(e.message, 8000); break; }
    }
    toast(`Moved to the Recycle Bin: ${gb(freed)} freed`);
    box.remove(); dupesDialog(); if (view === "settings") viewSettings();
  };
  const plan = (g, i) => ({ keep: keepOf.get(i), remove: g.copies.filter((c) => c.id !== keepOf.get(i)).map((c) => c.id),
    size: g.copies.filter((c) => c.id !== keepOf.get(i)).reduce((n, c) => n + c.size, 0) });
  const paint = () => body.replaceChildren(...(d.groups.length ? [] : [h("p", { class: "muted" }, "Nothing is on the drive twice now.")]),
    ...d.groups.map((g, i) => h("div", { class: "panel dupe" },
    h("div", { class: "row" }, h("div", { style: "flex:1" }, h("b", {}, g.title), h("span", { class: "muted" }, ` · ${g.author}`),
      h("div", { class: "muted small" }, g.kind === "copies" ? "The same book twice: one copy can go."
        : "Different editions (other recordings, other lengths): keep both, or choose one.")),
      h("button", { class: g.kind === "copies" ? "primary" : "", onclick: () => remove([plan(g, i)]) },
        g.kind === "copies" ? `Remove the other cop${g.copies.length > 2 ? "ies" : "y"}` : "Keep only the ticked one")),
    ...g.copies.map((c) => h("label", { class: "dupe-copy" + (c.id === keepOf.get(i) ? " keep" : "") },
      h("input", { type: "radio", name: `dupe${i}`, checked: c.id === keepOf.get(i), onchange: () => { keepOf.set(i, c.id); paint(); } }),
      h("div", { style: "flex:1;min-width:0" },
        h("div", { class: "dupe-path" }, c.relpath),
        h("div", { class: "muted small" }, [gb(c.size), hrsMin(c.duration_s), c.asin ? `Audible ${c.asin}` : "",
          c.places ? `${c.places} listening` : "", c.bookmarks ? `${c.bookmarks} bookmark${c.bookmarks === 1 ? "" : "s"}` : "",
          c.people.length ? `for ${c.people.join(", ")}` : ""].filter(Boolean).join(" · "))),
      h("span", { class: "small " + (c.id === keepOf.get(i) ? "ok" : "muted") }, c.id === keepOf.get(i) ? "Keep" : "Remove"))))));
  const copies = d.groups.map((g, i) => [g, i]).filter(([g]) => g.kind === "copies");
  const box = modal("Duplicates", h("p", { class: "muted small" },
      "Books that are in your audiobooks folder more than once. Tick the copy to keep: Dielify suggests the one someone is "
      + "listening to, else the one in a tidy Author folder. Removed copies go to the Recycle Bin."),
    copies.length ? h("div", { class: "row", style: "margin:6px 0 10px" },
      h("button", { class: "primary", onclick: () => remove(copies.map(([g, i]) => plan(g, i))) },
        `Remove all the extra copies (${gb(copies.reduce((n, [g, i]) => n + plan(g, i).size, 0))})`),
      h("span", { class: "muted small" }, "Editions are never included.")) : null,
    body);
  box.classList.add("wide");
  paint();
}

// --- who is this for, every book at once (Josh, 2 Dec 2026: Settings > Audiobooks) ---------------------------------
async function sharingDialog(newOnly = false) {
  let data;
  try { data = await api("/api/books/sharing"); } catch (e) { return toast(e.message, 6000); }
  const people = data.people;
  let showNew = newOnly && data.waiting > 0, query = "";
  const list = h("div", { class: "share-list", style: `--n:${people.length}` });
  const count = h("span", { class: "muted small" });
  const send = async (changes, answered = []) => {
    try { data = await api("/api/books/sharing", { method: "PUT", body: { changes, answered } }); }
    catch (e) { toast(e.message, 6000); }
    paint();
  };
  const seriesOf = (b) => (b.series[0] && b.series[0].name) || "";
  const label = (b) => [b.authors.join(", "), b.series[0] ? `${b.series[0].name}${b.series[0].seq ? " #" + b.series[0].seq : ""}` : ""].filter(Boolean).join(" · ");
  const head = h("div", { class: "share-row share-head" }, h("div", { class: "share-book" }, "Book"),
    ...people.map((p) => h("div", { class: "share-cell", title: p.role === "child" ? "kids account" : "" }, p.name, p.role === "child" ? h("div", { class: "muted small" }, "kid") : null)));
  function paint() {
    const q = query.trim().toLowerCase();
    const shown = data.books.filter((b) => (!showNew || b.new) &&
      (!q || [b.title, ...b.authors, seriesOf(b)].some((x) => x.toLowerCase().includes(q))));
    count.textContent = `${shown.length} book${shown.length === 1 ? "" : "s"}${data.waiting ? ` · ${data.waiting} new` : ""}`;
    newBtn.textContent = showNew ? "Show all books" : `New books only (${data.waiting})`;
    newBtn.hidden = !data.waiting && !showNew;
    const rows = [];
    let group = null;
    for (const b of shown) {
      const g = seriesOf(b) || (b.authors[0] ? `${b.authors[0]} (not in a series)` : "Other books");
      if (g !== group) {   // a whole series (or an author's other books) for one person at once
        group = g;
        const inGroup = shown.filter((x) => (seriesOf(x) || (x.authors[0] ? `${x.authors[0]} (not in a series)` : "Other books")) === g);
        rows.push(h("div", { class: "share-row share-group" }, h("div", { class: "share-book" }, g, h("span", { class: "muted small" }, ` · ${inGroup.length}`)),
          ...people.map((p) => {
            const all = inGroup.every((x) => x.people.includes(p.name));
            return h("div", { class: "share-cell" }, h("button", { class: "link small", title: `${all ? "Take all of these off" : "Give all of these to"} ${p.name}`,
              onclick: () => send(inGroup.filter((x) => x.people.includes(p.name) === all).map((x) => ({ book_id: x.id, person: p.name, on: !all }))) },
              all ? "untick all" : "tick all"));
          })));
      }
      rows.push(h("div", { class: "share-row" + (b.new ? " share-new" : "") },
        h("div", { class: "share-book" }, b.cover_url ? h("img", { src: media(b.cover_url, 80), class: "share-cover" }) : h("div", { class: "share-cover" }),
          h("div", { style: "min-width:0" }, h("div", { class: "t" }, b.title, b.new ? h("span", { class: "tag" }, "new") : null,
            b.explicit ? h("span", { class: "tag warn" }, "explicit") : null), h("div", { class: "muted small" }, label(b))),
          b.new ? h("button", { class: "link small", title: "Keep it as it is and stop asking", onclick: () => send([], [b.id]) }, "Keep as is") : null),
        ...people.map((p) => h("div", { class: "share-cell" }, h("input", { type: "checkbox", checked: b.people.includes(p.name),
          title: p.role === "child" && b.explicit ? `${p.name} only sees it if her controls allow explicit` : `${p.name}`,
          onchange: (e) => send([{ book_id: b.id, person: p.name, on: e.target.checked }]) })))));
    }
    list.replaceChildren(head, ...(rows.length ? rows : [h("p", { class: "muted", style: "padding:12px" }, showNew ? "No new books waiting." : "No books match.")]));
  }
  const search = h("input", { type: "search", placeholder: "Find a book, author or series", style: "max-width:320px" });
  search.addEventListener("input", () => { query = search.value; paint(); });
  const newBtn = h("button", { onclick: () => { showNew = !showNew; paint(); } });
  const box = modal("Who is this for?", h("p", { class: "muted small" },
    "Tick a book for each person it's for. Kids only ever see their own books (and only those their controls allow). Changes save at once."),
    h("div", { class: "row", style: "margin:8px 0" }, search, newBtn, count), list);
  box.classList.add("wide");
  paint();
}

// --- who is this for (Josh: a parent ticks each person; a kid's import is theirs only) ---
function whoForDialog(p, importing = false) {
  return new Promise((resolve) => {
    const close = () => { box.remove(); resolve(); };
    const ticks = p.shared_with.map((x) => h("label", { class: "chk who-row" },
      h("input", { type: "checkbox", value: x.name, ...(x.has_it ? { checked: true } : {}) }),
      x.name, x.role === "child" ? h("span", { class: "muted small" }, p.book.explicit ? " (kid · marked explicit: hidden unless allowed)" : " (kid)") : null));
    const box = h("div", { class: "modal" },
      h("div", { class: "panel" }, h("h2", {}, `Who is “${p.book.title}” for?`),
        h("p", { class: "muted small" }, "It goes on the shelf of everyone ticked. You can change this later on the book's page."),
        ...ticks,
        h("div", { class: "row", style: "margin-top:10px" },
          h("button", { class: "primary", onclick: async () => {
            const people = ticks.map((t) => t.querySelector("input")).filter((i) => i.checked).map((i) => i.value);
            try { await api(`/api/books/${p.book.id}/shelf`, { method: "PUT", body: { people } }); toast("Saved"); close(); if (!importing) viewBook(p.book.id); }
            catch (e) { toast(e.message, 6000); }
          } }, "Save"),
          h("button", { onclick: async () => {
            if (importing) {   // "Just me" answers the question (it stops asking)
              const me = (p.shared_with.find((x) => x.has_it) || p.shared_with[0] || {}).name;
              try { await api(`/api/books/${p.book.id}/shelf`, { method: "PUT", body: { people: me ? [me] : [] } }); } catch { /* asked again later */ }
            }
            close();
          } }, importing ? "Just me" : "Cancel"))));
    document.body.append(box);
  });
}

// --- library -----------------------------------------------------------------------------
function welcome() {
  const p = status.profiles.find((x) => x.name === status.active_profile);
  if (p && p.youtube_signed_in && p.tracks > 0) return null;
  return h("div", { class: "panel welcome" },
    h("h2", {}, "Welcome to Dielify"),
    h("ol", { class: "steps" },
      h("li", {}, "Music is saved in ", h("b", {}, p ? p.library_path : status.library_root), ". ",
        h("button", { class: "link", onclick: () => go("settings") }, "Change folder")),
      h("li", {}, p && p.youtube_signed_in
        ? h("span", { class: "ok" }, "Signed in to YouTube Music ✓")
        : h("span", {}, h("button", { class: "primary", onclick: () => signIn(false) }, "Sign in to YouTube Music"))),
      h("li", {}, "Find music in ", h("button", { class: "link", onclick: () => go("discover") }, "Discover"),
        " and press Download. It plays here, even with no internet.")));
}

async function viewLibrary(tab = libTab) {
  libTab = tab;
  enter(`library:${tab}`, "Library", () => viewLibrary(tab));
  try {
    await refreshStatus();
    const shared = (status.people || []).length > 1;
    if (tab === "household" && !shared) tab = libTab = "albums";
    const tabs = h("div", { class: "tabs" },
      ["albums", "artists", "playlists", "radio", "recent", ...(shared ? ["household"] : [])].map((t) => h("button", { class: t === tab ? "active" : "", onclick: () => viewLibrary(t) },
        { albums: "Albums", artists: "Artists", playlists: "Playlists", radio: "Radio", recent: "Recently played", household: "Household" }[t])));
    let body;
    if (tab === "radio") {
      show(welcome(), h("h1", {}, "Library"), tabs, skeleton());
      body = await radioBody();
      if (view !== "library" || libTab !== "radio") return;
    } else if (tab === "household") {
      body = await householdBody();
      if (view !== "library" || libTab !== "household") return;
    } else if (tab === "playlists") {
      show(welcome(), h("h1", {}, "Library"), tabs, skeleton());
      const [{ playlists: all }, yt, mixStatus] = await Promise.all([api("/api/playlists"),
        api("/api/yt/my-playlists").catch(() => ({ items: [] })), api("/api/mixes").catch(() => null)]);
      const playlists = all.filter((p) => p.kind !== "mix");
      const blendBox = h("div", {});
      fillBlend(blendBox);
      const mixList = all.filter((p) => p.kind === "mix");
      const synced = new Set(playlists.map((p) => p.yt_id).filter(Boolean));
      const notSynced = yt.items.filter((i) => !synced.has(i.id));
      body = [
        h("h2", {}, "Dielify mixes"),
        mixList.length ? h("div", { class: "grid" }, mixList.map(playlistCard))
          : h("p", { class: "muted small" }, mixStatus && mixStatus.artists && mixStatus.looked_up < mixStatus.artists
            ? `Dielify is learning your genres (${mixStatus.looked_up} of ${mixStatus.artists} artists looked up). Your genre, decade and vibe mixes appear when it's done.`
            : "Your genre, decade and vibe mixes appear here once your library has enough songs."),
        blendBox,
        h("div", { class: "row" }, h("h2", { style: "flex:1" }, "Your playlists"),
          h("button", { onclick: () => importLink() }, icon("link", "ico lead"), "From a link"),
          h("button", { onclick: () => smartEditor() }, icon("add", "ico lead"), "Smart playlist"),
          h("button", { class: "primary", onclick: () => newPlaylist([]) }, "New playlist")),
        playlists.length ? h("div", { class: "grid" }, playlists.map(playlistCard))
          : h("p", { class: "muted" }, "None yet. Make one, or sync one of your YouTube Music playlists below."),
        notSynced.length ? [h("h2", {}, "On YouTube Music, not synced"),
          h("p", { class: "muted small" }, "Sync one to keep it in Dielify: its songs download to this PC, and changes go both ways."),
          h("div", { class: "grid" }, notSynced.map((it) => h("div", { class: "card" },
            h("div", { onclick: () => viewCollection("playlist", it.id, "library") }, art(it.thumbnail),
              h("div", { class: "t" }, it.title), h("div", { class: "s" }, it.subtitle || "")),
            h("button", { style: "margin-top:6px", onclick: async () => {
              toast(`Syncing “${it.title}”…`);
              try { const d = await api("/api/playlists/import", { method: "POST", body: { yt_id: it.id } });
                toast(`Syncing “${d.playlist.name}”: its songs are downloading`); viewPlaylist(d.playlist.id);
              } catch (e) { toast(e.message, 6000); }
            } }, "Sync"))))] : null,
      ];
      if (view !== "library" || libTab !== "playlists") return;
    } else if (tab === "artists") {
      const { artists } = await api("/api/library/artists");
      body = artists.length ? h("div", { class: "grid" }, artists.map(artistCard)) : empty();
    } else {
      const sort = tab === "recent" ? "recent" : "newest";
      const { albums } = await api(`/api/library/albums?sort=${sort}&limit=500`);
      body = albums.length ? h("div", { class: "grid" }, albums.map(albumCard)) : empty(tab === "recent" ? "Nothing played yet." : null);
    }
    show(welcome(), h("h1", {}, "Library"), tabs, body);
  } catch (e) { failed(e); }
}
const empty = (msg) => h("p", { class: "muted" }, msg || "No music yet. Find some in Discover.");

// --- live radio (radio_api.py): stations from radio-browser.info, played through the PC ------------------------------
const stationTrack = (st) => ({ id: null, video_id: null, radio: st.id, kind: "station", title: st.name,
  artist: "Live radio", album: "", stream_url: st.stream_url || `/api/radio/stations/${st.id}/stream`, cover_url: null,
  thumb: st.favicon || null, duration_s: null, gain_db: null, favourite: !!st.favourite });
const isStation = () => !elsewhere() && player.current && player.current.kind === "station";
function playStations(list, i) { playList(list.map(stationTrack), i); }
async function setFavouriteStation(st, on) {
  try {
    await api(`/api/radio/stations/${st.id}/favourite`, { method: "PUT", body: { favourite: on } });
    st.favourite = on;
    if (player.current && player.current.radio === st.id) player.current.favourite = on;
    toast(on ? `${st.name}: in your stations` : `${st.name}: taken out of your stations`);
  } catch (e) { toast(e.message, 6000); }
}
function stationCard(st, list, i) {
  const heart = ib(st.favourite ? "heart" : "heartOutline", st.favourite ? "Take out of your stations" : "Add to your stations",
    async (e) => { e.stopPropagation(); await setFavouriteStation(st, !st.favourite); heart.replaceChildren(icon(st.favourite ? "heart" : "heartOutline")); heart.classList.toggle("on", st.favourite); });
  heart.classList.add("card-heart"); heart.classList.toggle("on", st.favourite);
  const pic = st.favicon ? art(st.favicon, "📻") : h("div", { class: "art station-art" }, icon("radio"));
  return h("div", { class: "card station", onclick: () => playStations(list, i) },
    cardPlay(() => playStations(list, i)), heart, pic,
    h("div", { class: "t" }, st.name),
    h("div", { class: "s" }, [st.tags.slice(0, 2).join(", "), st.countrycode].filter(Boolean).join(" · ") || "Live radio"));
}
const stationGrid = (list) => h("div", { class: "grid" }, list.map((st, i) => stationCard(st, list, i)));
async function radioBody() {
  const r = await api("/api/radio/home");
  const results = h("div", {});
  const find = async (params, label) => {
    results.replaceChildren(h("h2", {}, label), skeleton());
    try {
      const { stations } = await api(`/api/radio/search?${new URLSearchParams(params)}`);
      results.replaceChildren(h("h2", {}, label), stations.length ? stationGrid(stations) : h("p", { class: "muted" }, "No stations found."));
    } catch (e) { results.replaceChildren(h("h2", {}, label), h("p", { class: "muted" }, e.message)); }
  };
  const input = h("input", { type: "search", placeholder: r.kid ? "Find one of your stations" : "Find a station by name", style: "max-width:360px" });
  let timer = null;
  input.addEventListener("input", () => { clearTimeout(timer); const q = input.value.trim();
    timer = setTimeout(() => q ? find({ q }, `Stations called “${q}”`) : results.replaceChildren(), 350); });
  const section = (title, list, note) => list.length ? [h("h2", {}, title), note ? h("p", { class: "muted small" }, note) : null, stationGrid(list)] : null;
  return [
    h("p", { class: "muted small" }, r.kid ? "The radio stations picked for you." :
      "Live radio from around the world, played through this PC. Heart a station to keep it in your stations (and in the car)."),
    input, results,
    section("Your stations", r.favourites),
    section("Recently played", r.recent.filter((x) => !r.favourites.some((f) => f.id === x.id))),
    r.genres.length ? [h("h2", {}, "Genres"), h("div", { class: "chips" }, r.genres.map((g) =>
      h("button", { class: "chip", onclick: () => find({ tag: g, ...(r.country ? {} : {}) }, `${g[0].toUpperCase()}${g.slice(1)} stations`) }, g)))] : null,
    section(r.kid ? "Your stations" : r.country ? "Popular near you" : "Popular", r.near_you),
    r.country ? section("Popular everywhere", r.popular) : null,
    !r.favourites.length && !r.near_you.length && !r.popular.length
      ? h("p", { class: "muted" }, r.kid ? "No stations yet: ask a parent to pick some." : "The radio directory isn't answering right now.") : null,
  ];
}
// --- music videos (videos_api.py): streamed through the PC, never saved ----------------------------------------------
// The PC window plays picture + sound joined by the PC (/watch); a seek starts it again from there (?t=).
const videoRefs = (items) => items.filter((i) => i.type === "song" || i.type === "video")
  .map((i) => ({ id: i.id, title: i.title, artist: (i.artists || []).join(", "), song: i.type === "song", duration_s: i.duration_s || null }));
async function findSongVideo(ref) {
  if (!ref.song) return ref.id;
  const q = new URLSearchParams({ title: ref.title, artist: ref.artist || "", ...(ref.duration_s ? { duration_s: ref.duration_s } : {}) });
  const r = await api(`/api/videos/for/${encodeURIComponent(ref.id)}?${q}`);
  return r.video ? r.video.id : null;
}
async function watchSongVideo(song) {
  if (!song) return toast("Nothing playing");
  if (!song.video_id) return toast("Only songs from YouTube Music have videos");
  watchVideos([{ id: song.video_id, title: song.title, artist: song.artist || "", song: true, duration_s: song.duration_s || null }], 0);
}
const vid = { box: null, el: null, queue: [], i: 0, info: null, base: 0, seeking: false };
function closeVideo() {
  if (!vid.box) return;
  vid.el.pause(); vid.el.removeAttribute("src"); vid.el.load();
  vid.box.remove(); vid.box = null;
  document.removeEventListener("keydown", videoKeys, true);
}
function videoKeys(e) {
  if (!vid.box) return;
  const k = e.key;
  const stop = () => { e.preventDefault(); e.stopPropagation(); };
  if (k === "Escape") { stop(); closeVideo(); }
  else if (k === " ") { stop(); vid.el.paused ? vid.el.play() : vid.el.pause(); }
  else if (k === "ArrowRight") { stop(); videoSeek(videoPos() + 10); }
  else if (k === "ArrowLeft") { stop(); videoSeek(videoPos() - 10); }
}
const videoPos = () => vid.base + (vid.el ? vid.el.currentTime : 0);
function videoSeek(t) {
  if (!vid.info) return;
  const end = (vid.info.duration_s || 1e9) - 2;
  vid.base = Math.max(0, Math.min(t, end));
  vid.el.src = media(`${vid.info.watch_url}?t=${vid.base.toFixed(1)}`);
  vid.el.play().catch(() => {});
}
async function videoAt(i) {
  vid.i = i; vid.info = null; vid.base = 0;
  const ref = vid.queue[i];
  const title = vid.box.querySelector(".v-title"), sub = vid.box.querySelector(".v-sub"), msg = vid.box.querySelector(".v-msg");
  title.textContent = ref.title; sub.textContent = [ref.artist, vid.queue.length > 1 ? `${i + 1} of ${vid.queue.length}` : ""].filter(Boolean).join(" · ");
  msg.textContent = "Loading the video…"; msg.hidden = false;
  try {
    const id = await findSongVideo(ref);
    if (vid.i !== i || !vid.box) return;
    if (!id) {
      if (i < vid.queue.length - 1) { toast(`No music video for “${ref.title}”: on to the next`); return videoAt(i + 1); }
      msg.textContent = `No music video for “${ref.title}”`; return;
    }
    vid.info = await api(`/api/videos/${encodeURIComponent(id)}`);
    if (vid.i !== i || !vid.box) return;
    msg.hidden = true;
    vid.el.src = media(vid.info.watch_url);
    vid.el.play().catch(() => {});
  } catch (e) { if (vid.box) msg.textContent = e.message; }
}
function watchVideos(queue, i) {
  if (!queue.length) return;
  if (player.current && !audio.paused) audio.pause();   // the music waits while a video plays
  else if (elsewhere()) control({ action: "pause" });
  closeVideo();
  vid.queue = queue;
  const seek = h("input", { type: "range", min: 0, max: 1000, value: 0, class: "v-seek" });
  const time = h("span", { class: "v-time" }, "0:00");
  const play = ib("pause", "Play / pause", () => (vid.el.paused ? vid.el.play() : vid.el.pause()));
  vid.el = h("video", { class: "v-el", autoplay: true, playsinline: true });
  vid.box = h("div", { class: "video-box" },
    vid.el,
    h("div", { class: "v-top" }, h("div", { style: "flex:1;min-width:0" }, h("div", { class: "v-title" }), h("div", { class: "v-sub" })),
      ib("close", "Close (Esc)", closeVideo)),
    h("div", { class: "v-msg" }),
    h("div", { class: "v-bar" },
      ib("prev", "Previous video", () => { if (vid.i > 0) videoAt(vid.i - 1); }), play,
      ib("next", "Next video", () => { if (vid.i < vid.queue.length - 1) videoAt(vid.i + 1); }), time, seek));
  seek.addEventListener("input", () => (vid.seeking = true));
  seek.addEventListener("change", () => { vid.seeking = false; if (vid.info && vid.info.duration_s) videoSeek(seek.value / 1000 * vid.info.duration_s); });
  vid.el.addEventListener("timeupdate", () => {
    const d = (vid.info && vid.info.duration_s) || 0, t = videoPos();
    time.textContent = `${dur(t) || "0:00"} / ${dur(d) || "0:00"}`;
    if (!vid.seeking && d) seek.value = Math.round(t / d * 1000);
  });
  vid.el.addEventListener("play", () => play.replaceChildren(icon("pause")));
  vid.el.addEventListener("pause", () => play.replaceChildren(icon("play")));
  vid.el.addEventListener("ended", () => { if (vid.i < vid.queue.length - 1) videoAt(vid.i + 1); });
  vid.el.addEventListener("error", () => { if (vid.box && vid.info) { const m = vid.box.querySelector(".v-msg"); m.hidden = false; m.textContent = "The video stopped: try again in a moment."; } });
  document.body.append(vid.box);
  document.addEventListener("keydown", videoKeys, true);
  videoAt(i);
}

// What's on air: the song name, every 15 s while a station plays here.
async function pollOnAir() {
  const t = player.current;
  if (!t || t.kind !== "station" || elsewhere() || audio.paused) return;
  try {
    const now = await api(`/api/radio/stations/${t.radio}/now`);
    const text = now.title ? [now.title, now.artist].filter(Boolean).join(" · ") : "Live radio";
    if (player.current === t && t.artist !== text) { t.artist = text; t.on_air = now; paintBar(); }
  } catch { /* keep the last one */ }
}
setInterval(pollOnAir, 15000);
async function saveOnAir() {
  const t = player.current;
  if (!t || t.kind !== "station") return toast("No radio station is playing");
  try {
    const r = await api(`/api/radio/stations/${t.radio}/save`, { method: "POST" });
    toast(r.message, 5000);
  } catch (e) { toast(e.message, 6000); }
}

// Household: songs already on this PC that someone else in the household has and you don't.
// Adding one puts it in your library straight away (no download).
async function householdBody(q = "") {
  const box = h("div", {});
  const input = h("input", { type: "search", placeholder: "Search the household's songs", value: q, style: "max-width:360px" });
  let timer = null;
  input.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => fill(input.value), 300); });
  const fill = async (query) => {
    const { tracks } = await api(`/api/library/household?limit=300&q=${encodeURIComponent(query)}`);
    const add = async (ids, msg) => {
      const r = await api("/api/library/add", { method: "POST", body: { track_ids: ids } });
      toast(msg || `Added ${r.added} song${r.added === 1 ? "" : "s"} to your library`); fill(input.value);
    };
    box.replaceChildren(...(tracks.length
      ? [h("div", { class: "row", style: "margin:8px 0" }, h("span", { class: "muted small", style: "flex:1" },
            `${tracks.length}${tracks.length === 300 ? "+" : ""} song${tracks.length === 1 ? "" : "s"} on this PC that aren't in your library`),
          h("button", { onclick: () => add(tracks.map((t) => t.id)) }, icon("add", "ico lead"), "Add all shown")),
        h("table", { class: "tracks" }, h("tbody", {}, tracks.map((t, i) => h("tr", {},
          h("td", { class: "title", onclick: () => playList(tracks, i) }, t.title,
            h("div", { class: "muted small" }, t.artist, ` · ${t.album}`)),
          h("td", { class: "d" }, dur(t.duration_s)),
          h("td", { class: "a" }, ib("add", "Add to your library", () => add([t.id], `Added “${t.title}” to your library`)))))))]
      : [h("p", { class: "muted" }, query ? "No household songs match." : "Everything on this PC is already in your library.")]));
  };
  await fill(q);
  return [h("p", { class: "muted small" }, "Songs someone else in your household has on this PC. Add them to your library: no download needed."),
    input, box];
}
const cardPlay = (play) => h("button", { class: "card-play", title: "Play", onclick: (e) => { e.stopPropagation(); play(); } }, icon("play"));
const albumCard = (a) => h("div", { class: "card", onclick: () => viewAlbum(a.id) },
  cardPlay(async () => playList((await api(`/api/library/albums/${a.id}`)).tracks, 0)),
  art(media(a.cover_url, 320)), h("div", { class: "t" }, a.name), h("div", { class: "s" }, a.artist, a.year ? ` · ${a.year}` : ""));
const artistCard = (r) => h("div", { class: "card round", onclick: () => viewArtist(r.id) },
  art(media(r.image_url || r.cover_url, 320), "👤"), h("div", { class: "t" }, r.name),
  h("div", { class: "s" }, `${r.album_count} album${r.album_count === 1 ? "" : "s"}`));

async function viewArtist(id) {
  try {
    const { artist, albums } = await api(`/api/library/artists/${id}`);
    enter(`artist:${id}`, artist.name, () => viewArtist(id), true);
    const about = h("div", { class: "about" });
    show(backButton("Artists", () => { go("library"); viewLibrary("artists"); }),
      h("div", { class: "hero round", style: tintStyle(artist.colors) }, art(media(artist.image_url || artist.cover_url, 480), "👤", ""),
        h("div", {}, h("div", { class: "muted small" }, "Artist"), h("h1", {}, artist.name),
          h("div", { class: "muted" }, `${albums.length} album${albums.length === 1 ? "" : "s"} in your library`),
          h("div", { class: "row" },
            ibtn("radio", "Artist radio", { class: "primary", title: "Artist radio", onclick: () => startRadio({ artist: artist.name }, `${artist.name} radio`) }),
            followButton(artist.name), artistThumbs(artist.name)))),
      about,
      h("h2", {}, "Albums"),
      h("div", { class: "grid" }, albums.map(albumCard)));
    fillAbout(about, artist.name);
  } catch (e) { failed(e); }
}

// A YouTube Music artist (Josh, 21 Nov 2026: clicking one only started their radio): top songs,
// radio, like / less / never play, follow, albums, singles, fans also like.
async function viewYtArtist(id, name = "Artist") {
  enter(`ytartist:${id}`, name, () => viewYtArtist(id, name), true);
  show(h("h1", {}, name), skeleton("list"));
  try {
    const a = await api(`/api/yt/artist/${encodeURIComponent(id)}`);
    if (!here || here.key !== `ytartist:${id}`) return;  // moved on while it loaded
    const about = a.description ? h("div", { class: "about" }, h("h2", {}, "About"),
      h("p", { class: "bio clamp" }, a.description),
      a.description.length > 280 ? h("button", { class: "link", onclick: (e) => {
        const p = e.target.previousSibling; p.classList.toggle("clamp"); e.target.textContent = p.classList.contains("clamp") ? "More" : "Less";
      } }, "More") : null) : null;
    const songs = a.top_songs;
    show(backButton("Discover", () => go("discover")),
      h("div", { class: "hero round" }, art(a.thumbnail, "👤", ""),
        h("div", {}, h("div", { class: "muted small" }, "Artist"), h("h1", {}, a.name),
          h("div", { class: "row" },
            songs.length ? ibtn("play", "Play top songs", { class: "primary", onclick: () => playList(songs.map(ytAsTrack), 0) }) : null,
            a.has_radio ? ibtn("radio", "Artist radio", { onclick: () => startRadio({ artist_id: a.id }, `${a.name} radio`) }) : null,
            followButton(a.name, a.id), artistThumbs(a.name),
            a.library_artist_id ? h("button", { onclick: () => viewArtist(a.library_artist_id) }, "In your library") : null))),
      songs.length ? h("div", { class: "row" }, h("h2", { style: "flex:1" }, "Top songs"),
        a.all_songs_playlist ? h("button", { class: "link", onclick: () => viewCollection("playlist", a.all_songs_playlist) }, "See all") : null) : null,
      songs.length ? ytTrackTable(songs) : null,
      a.albums.length ? [h("h2", {}, "Albums"), h("div", { class: "grid" }, a.albums.map((x) => ytCard(x)))] : null,
      a.singles.length ? [h("h2", {}, "Singles and EPs"), h("div", { class: "grid" }, a.singles.map((x) => ytCard(x)))] : null,
      about,
      a.related.length ? [h("h2", {}, "Fans also like"), h("div", { class: "grid" }, a.related.map((x) => ytCard(x)))] : null);
  } catch (e) { failed(e); }
}

// Follow: their new releases show in Discover's "New for you".
function followButton(name, channelId = null) {
  const b = h("button", {});
  let on = false;
  const paint = () => b.replaceChildren(icon(on ? "check" : "personAdd", "ico lead"), on ? "Following" : "Follow");
  b.onclick = async () => {
    try {
      await api("/api/follows", { method: "PUT", body: { name, channel_id: channelId, follow: !on } });
      on = !on; paint();
      toast(on ? `Following ${name}: their new releases show in Discover` : `Stopped following ${name}`);
    } catch (e) { toast(e.message, 6000); }
  };
  paint();
  api("/api/follows").then((r) => { on = r.follows.some((f) => artistKey(f.name) === artistKey(name)); paint(); }).catch(() => {});
  return b;
}
// The artist's About: bio (first lines, "More" for the rest) and links (open in the browser).
async function fillAbout(box, name) {
  box.replaceChildren(h("p", { class: "muted small" }, "Loading About…"));
  try {
    const a = await api(`/api/artists/about?name=${encodeURIComponent(name)}`);
    if (!a.description && !a.links.length) return box.replaceChildren();
    const text = h("p", { class: "bio clamp" }, a.description || "");
    const more = a.description && a.description.length > 280
      ? h("button", { class: "link", onclick: () => { text.classList.toggle("clamp"); more.textContent = text.classList.contains("clamp") ? "More" : "Less"; } }, "More") : null;
    box.replaceChildren(h("h2", {}, "About"), a.description ? text : null, more,
      a.links.length ? h("div", { class: "row links" }, a.links.map((l) =>
        h("a", { href: l.url, target: "_blank", rel: "noopener noreferrer", class: "chip" }, l.label))) : null);
  } catch { box.replaceChildren(); }
}

async function viewAlbum(id) {
  try {
    const { album, tracks } = await api(`/api/library/albums/${id}`);
    enter(`album:${id}`, album.name, () => viewAlbum(id), true);
    show(backButton("Library", () => { go("library"); viewLibrary(); }),
      h("div", { class: "hero", style: tintStyle(album.colors) }, art(media(album.cover_url, 480), "♪", ""),
        h("div", {},
          h("div", { class: "muted small" }, "ALBUM"), h("h1", {}, album.name),
          h("div", { class: "muted" }, album.artist, album.year ? ` · ${album.year}` : "", ` · ${tracks.length} songs`),
          h("div", { class: "row", style: "margin-top:12px" },
            ibtn("play", "Play", { class: "primary", onclick: () => playList(tracks, 0) }),
            ibtn("shuffle", "Shuffle", { onclick: () => playList(shuffle(tracks), 0) }),
            ibtn("queueAdd", "Add to queue", { onclick: () => addToQueue(tracks, false) }),
            moreButton([["remove", "Remove from your library", () => removeFromLibrary({ album: album.id, name: album.name, count: tracks.length })]])))),
      trackTable(tracks, false, () => viewAlbum(id)));
  } catch (e) { failed(e); }
}

async function viewLibrarySearch(q) {
  enter(`lsearch:${q}`, `“${q}”`, () => viewLibrarySearch(q));
  try {
    const r = await api(`/api/library/search?q=${encodeURIComponent(q)}`);
    show(h("h1", {}, `“${q}” in your library`),
      r.tracks.length ? trackTable(r.tracks, true) : h("p", { class: "muted" }, "No songs found."),
      r.albums.length ? [h("h2", {}, "Albums"), h("div", { class: "grid" }, r.albums.map(albumCard))] : null,
      h("p", {}, h("button", { class: "link", onclick: () => { go("discover"); viewYtSearch(q); } }, "Search YouTube Music instead →")));
  } catch (e) { failed(e); }
}

// Take songs out of your library (the file goes too, unless someone else in the household has it).
async function removeFromLibrary({ track, album, name, count = 1 }, after) {
  const what = album ? `the album “${name}” (${count} song${count === 1 ? "" : "s"})` : `“${name}”`;
  if (!confirm(`Remove ${what} from your library?\n\nThe music file is deleted from this PC too, unless someone else in your household has it.`)) return;
  try {
    const r = await api(album ? `/api/library/albums/${album}` : `/api/library/tracks/${track}`, { method: "DELETE" });
    toast(`Removed ${r.removed} song${r.removed === 1 ? "" : "s"}${r.deleted < r.removed ? " (kept on the PC for others in your household)" : ""}`);
    if (album) { if (backAction) backAction(); else { go("library"); viewLibrary(); } }
    else if (after) after();
  } catch (e) { toast(e.message, 6000); }
}

function trackTable(tracks, showAlbum = false, after = null) {
  return h("table", { class: "tracks" }, h("tbody", {}, tracks.map((t, i) =>
    h("tr", { "data-track": t.id, class: player.current && player.current.id === t.id ? "playing" : "" },
      h("td", { class: "n" }, t.track_no || i + 1),
      h("td", { class: "title", onclick: () => playList(tracks, i) }, t.title,
        h("div", { class: "muted small" }, t.artist, showAlbum ? ` · ${t.album}` : "")),
      h("td", { class: "d" }, dur(t.duration_s)),
      h("td", { class: "a" }, queueBtn(() => [t]), t.video_id ? ib("playlistAdd", "Add to playlist", () => addToPlaylist(
        [{ type: "song", id: t.video_id, title: t.title, artists: t.artist ? [t.artist] : [], album: t.album || null }])) : null,
        ib("remove", "Remove from your library", () => removeFromLibrary({ track: t.id, name: t.title },
          after || (() => main.querySelector(`tr[data-track="${t.id}"]`)?.remove()))))))));
}
const shuffle = (xs) => xs.map((x) => [Math.random(), x]).sort((a, b) => a[0] - b[0]).map((x) => x[1]);

// --- discover (YouTube) ---------------------------------------------------------------------
function offlineNotice() {
  return h("div", { class: "panel" }, h("h2", {}, "Offline mode is on"),
    h("p", { class: "muted" }, "Dielify isn't contacting YouTube, so Discover and downloads are paused. Your library still plays."),
    h("button", { onclick: async () => { await api("/api/desktop/settings", { method: "PUT", body: { offline: false } }); go("discover"); } }, "Go online"));
}
function needsSignIn() {
  const p = status.profiles.find((x) => x.name === status.active_profile);
  return !(p && p.youtube_signed_in);
}

// Home (was Discover, Josh 1 Dec): carry on with an album, an episode or a book first, then what's made for you and
// YouTube Music's own shelves.
function carryCard(x) {
  if (x.episode) return continueCard(x.episode);
  const card = (cover, kind, title, sub, extra, open, play) => h("div", { class: "cont-card", onclick: open },
    cover, h("div", { class: "cont-body" }, h("div", { class: "muted small one" }, kind), h("div", { class: "cont-title" }, title),
      h("div", { class: "muted small one" }, sub), extra),
    h("button", { class: "round-play", title: "Play", onclick: (ev) => { ev.stopPropagation(); play(); } }, icon("play")));
  if (x.album) {
    const a = x.album;
    return card(art(media(a.cover_url, 200), "♪", "cont-art"), "Album", a.name, a.artist, null, () => viewAlbum(a.id),
      async () => { try { playList((await api(`/api/library/albums/${a.id}`)).tracks, 0); } catch (e) { toast(e.message); } });
  }
  const b = x.book;
  const pct = b.duration_s ? Math.min(100, Math.round(100 * b.position_s / b.duration_s)) : 0;
  return card(art(b.cover_url ? media(b.cover_url) : null, "📖", "cont-art"), "Audiobook", b.title, b.authors.join(", "),
    h("span", { class: "ep-bar wide" }, h("span", { style: `width:${pct}%` })), () => viewBook(b.id),
    async () => { try { playBook(await api(`/api/books/${b.id}`)); } catch (e) { toast(e.message); } });
}
async function viewDiscover() {
  enter("discover", "Home", viewDiscover);
  try {
    await refreshStatus();
    const cont = await api("/api/home/continue").catch(() => null);
    const carry = cont && cont.items.length ? [h("h2", {}, "Continue listening"), h("div", { class: "cont-row" }, cont.items.map(carryCard))] : null;
    if (status.offline) return show(h("h1", {}, "Home"), carry, offlineNotice());
    if (needsSignIn()) return show(h("h1", {}, "Home"), carry, welcome());
    show(skeleton());
    const [home, charts, forYou, mixStatus, fresh, stations] = await Promise.all([api("/api/discover/home?shelves=8"),
      api("/api/discover/charts").catch(() => null), api("/api/discover/for-you").catch(() => null),
      api("/api/mixes").catch(() => null), api("/api/discover/new").catch(() => null),
      api("/api/radio/favourites").catch(() => null)]);
    const stationShelf = stations && stations.stations.length ? [h("h2", {}, "Your radio stations"),
      h("div", { class: "shelf" }, stations.stations.map((st, i) => stationCard(st, stations.stations, i)))] : null;
    const newShelf = fresh && fresh.items.length ? [h("h2", {}, "New for you",
      h("span", { class: "muted small" }, ` · from the ${fresh.watching === 1 ? "artist" : fresh.watching + " artists"} you follow or play most`)),
    h("div", { class: "shelf" }, fresh.items.map((it) =>
      ytCard({ ...it, artists: [it.artists.join(", ") + (it.subtitle ? ` · ${it.subtitle}` : "") + (it.year ? ` · ${it.year}` : "")] })))] : null;
    const madeForYou = mixStatus && mixStatus.mixes.length
      ? [h("h2", {}, "Made for you"), h("div", { class: "shelf" }, mixStatus.mixes.map(playlistCard))] : null;
    const shelves = home.shelves.filter((s) => s.items.length).map((s) =>
      [h("h2", {}, s.title), h("div", { class: "shelf" }, s.items.map(ytCard))]);
    const chartShelf = charts && charts.playlists.length
      ? [h("h2", {}, `Charts · ${charts.country}`), h("div", { class: "shelf" }, charts.playlists.map(ytCard))] : null;
    const trackShelf = (title, tracks) => tracks.length ? [h("h2", {}, title), h("div", { class: "shelf" },
      tracks.map((t, i) => h("div", { class: "card", onclick: () => playList(tracks, i) },
        art(media(t.cover_url, 320)), h("div", { class: "t" }, t.title), h("div", { class: "s" }, t.artist))))] : null;
    // (no "On repeat": YouTube's home feed already has its own)
    const nowMix = forYou && forYou.now_mix && forYou.now_mix.tracks.length ? [h("h2", {}, forYou.now_mix.title, " ",
      h("button", { class: "link small", onclick: () => playList(forYou.now_mix.tracks, 0) }, "▶ Play all")),
    h("div", { class: "muted small", style: "margin:-6px 0 8px" }, forYou.now_mix.description),
    trackShelf("", forYou.now_mix.tracks)[1]] : null;
    const mine = forYou ? [forYou.more_like.length ? [h("h2", {}, "More like your top songs"), h("div", { class: "shelf" }, forYou.more_like.map(ytCard))] : null,
      trackShelf("Forgotten favourites", forYou.forgotten)] : null;
    const endless = h("div", { class: "row", style: "margin:4px 0 8px" },
      h("button", { onclick: () => startEndless() }, icon("shuffle", "ico lead"), "Never-ending discovery"),
      h("span", { class: "muted small" }, "New songs like yours. Thumbs down removes one."));
    if (view === "discover") show(discoverHero(forYou, fresh), carry, endless, forYou && forYou.now_mix ? null : nowMix, newShelf, madeForYou, stationShelf, mine, shelves, chartShelf);
  } catch (e) { failed(e); }
}

// The banner at the top of Discover: the time-of-day mix (or the newest release), big.
function discoverHero(forYou, fresh) {
  const mix = forYou && forYou.now_mix && forYou.now_mix.tracks.length ? forYou.now_mix : null;
  if (mix) {
    const covers = [...new Map(mix.tracks.map((t) => [t.album, t])).values()].slice(0, 4);
    return h("div", { class: "d-hero", style: tintStyle(mix.tracks[0].colors) },
      h("div", {}, h("div", { class: "kicker" }, "Made for right now"), h("h1", {}, mix.title), h("p", {}, mix.description),
        h("div", { class: "row" }, h("button", { class: "primary", onclick: () => playList(mix.tracks, 0) }, icon("play", "ico lead"), "Play"),
          h("button", { onclick: () => playList(shuffle(mix.tracks), 0) }, icon("shuffle", "ico lead"), "Shuffle"))),
      covers.length >= 4 ? h("div", { class: "covers" }, covers.map((t) => h("img", { src: media(t.cover_url, 220), alt: "" }))) : null);
  }
  const r = fresh && fresh.items[0];
  if (r) {
    return h("div", { class: "d-hero" },
      h("div", {}, h("div", { class: "kicker" }, `New from ${r.artists.join(", ")}`), h("h1", {}, r.title),
        h("p", {}, [r.subtitle, r.year].filter(Boolean).join(" · ")),
        h("div", { class: "row" }, h("button", { class: "primary", onclick: () => viewCollection("album", r.id) }, icon("play", "ico lead"), "Open"))),
      r.thumbnail ? h("div", { class: "covers", style: "grid-template-columns:200px" }, h("img", { src: r.thumbnail, alt: "", style: "width:200px;height:200px" })) : null);
  }
  return h("h1", {}, "Home");
}

// --- Search: one box for your music, YouTube Music, podcasts and your books (Josh, 1 Dec) -------------------------
async function viewSearch(q = "") {
  q = (q || $("search-input").value || "").trim();
  enter(`search:${q}`, q ? `“${q}”` : "Search", () => viewSearch(q));
  if (!q) {
    $("search-input").focus();
    return show(h("h1", {}, "Search"), h("p", { class: "muted" },
      "Type in the box at the top. Dielify looks through your music, YouTube Music, podcasts and your audiobooks at once."));
  }
  show(h("h1", {}, `“${q}”`), skeleton());
  try {
    const r = await api(`/api/home/search?q=${encodeURIComponent(q)}`);
    if (view !== "search") return;
    const sec = (title, more, body) => [h("h2", {}, title, more ? h("button", { class: "link small", style: "margin-left:12px", onclick: more }, "See all") : null), body];
    const lib = r.library;
    const parts = [
      lib.tracks.length || lib.albums.length ? sec("Your music", () => viewLibrarySearch(q), [
        lib.tracks.length ? trackTable(lib.tracks.slice(0, 5), true) : null,
        lib.albums.length ? h("div", { class: "shelf" }, lib.albums.map(albumCard)) : null]) : null,
      r.books.length ? sec("Your audiobooks", () => go("books", q), h("div", { class: "shelf" }, r.books.map(bookCard))) : null,
      r.shows.length ? sec("Podcasts", () => go("podcasts", q), h("div", { class: "shelf" }, r.shows.map(showTile))) : null,
      (r.videos || []).length ? sec("Music videos", null, h("div", { class: "shelf" }, r.videos.map((v, i) =>
        h("div", { class: "card video", onclick: () => watchVideos(videoRefs(r.videos), i) },
          art(v.thumbnail, "▶"), h("div", { class: "t" }, v.title), h("div", { class: "s" }, (v.artists || []).join(", ")))))) : null,
      (r.stations || []).length ? sec("Radio stations", null, h("div", { class: "shelf" }, r.stations.map((st, i) => stationCard(st, r.stations, i)))) : null,
      r.songs.length ? sec("Songs on YouTube Music", () => viewYtSearch(q), h("div", { class: "shelf" }, r.songs.map(ytCard))) : null,
      r.albums.length ? sec("Albums on YouTube Music", () => viewYtSearch(q, "album"), h("div", { class: "shelf" }, r.albums.map(ytCard))) : null,
      r.artists.length ? sec("Artists", () => viewYtSearch(q, "artist"), h("div", { class: "shelf" }, r.artists.map(ytCard))) : null,
    ].filter(Boolean);
    show(h("h1", {}, `“${q}”`), parts.length ? parts : h("p", { class: "muted" }, "Nothing found. Try fewer or different words."));
  } catch (e) { failed(e); }
}

function ytCard(item, from, list) {  // also used as .map(ytCard): (item, index, array)
  const origin = from === "library" ? "library" : "discover";
  const sub = item.artists.length ? item.artists.join(", ") : item.subtitle || "";
  const open = () => {
    if (item.type === "album" || item.type === "playlist") return viewCollection(item.type, item.id, origin);
    if (item.type === "song" || item.type === "video") return songActions(item, Array.isArray(list) ? list : [item]);
    if (item.type === "artist") return viewYtArtist(item.id, item.title);
  };
  return h("div", { class: "card", onclick: open, title: `${item.title}${sub ? " — " + sub : ""}` },
    art(item.thumbnail, item.type === "artist" ? "👤" : "♪"),
    h("div", { class: "t" }, item.title),
    h("div", { class: "s" }, item.library_track_id ? "✓ In library · " : "", sub));
}

// A YouTube item as something the player can play: from the library if it's there,
// otherwise relayed by Dielify from YouTube (which also downloads it next in line).
function ytAsTrack(item) {
  const lib = item.library_track_id;
  return {
    id: lib || null, video_id: item.id, title: item.title, artist: item.artists.join(", "), album: item.album || "",
    stream_url: lib ? `/api/library/tracks/${lib}/stream` : `/api/yt/stream/${encodeURIComponent(item.id)}`,
    cover_url: lib ? `/api/library/tracks/${lib}/cover` : null,
    thumb: lib ? null : item.thumbnail,  // YouTube's own picture: loaded without our key
  };
}

function songActions(item, list = [item]) {
  const songs = list.filter((i) => i.type === "song" || i.type === "video");
  const start = Math.max(0, songs.findIndex((i) => i.id === item.id));
  playList(songs.map(ytAsTrack), start);
  if (!item.library_track_id) toast(`Playing “${item.title}”, and saving it to your library`);
}

async function requestDownload(body) {
  try {
    const r = await api("/api/downloads", { method: "POST", body });
    const n = r.downloads.filter((d) => d.status !== "done").length;
    toast(n ? `Downloading ${n} song${n === 1 ? "" : "s"}… (see Downloads)` : "Already in your library");
    pollDownloads();
  } catch (e) { toast(e.message, 6000); }
}

async function viewCollection(type, id, from = "discover") {
  try {
    if (!restoring && here) backStack.push({ ...here, scroll: main.scrollTop }), (here = null);  // before "Loading…"
    show(skeleton("list"));
    const { info, tracks } = await api(`/api/yt/${type}/${encodeURIComponent(id)}`);
    const missing = tracks.filter((t) => !t.library_track_id).length;
    const have = tracks.filter((t) => t.library_track_id).map((t) => t.library_track_id);
    enter(`yt:${type}:${id}`, info.title, () => viewCollection(type, id, from), true);
    const back = from === "library"
      ? backButton("Playlists", () => { go("library"); viewLibrary("playlists"); })
      : backButton("Discover", () => go("discover"));
    show(back,
      h("div", { class: "hero" }, art(info.thumbnail, "♪", ""),
        h("div", {},
          h("div", { class: "muted small" }, type.toUpperCase()), h("h1", {}, info.title),
          h("div", { class: "muted" }, info.artists.join(", ") || info.subtitle || "", ` · ${tracks.length} songs`),
          h("div", { class: "row", style: "margin-top:12px" },
            // Play everything: downloaded songs from the library, the rest streamed through the PC
            // (Josh, 29 Nov: the round button here was "Download missing" with its words hidden)
            ibtn("play", "Play", { class: "primary", title: "Play", disabled: !tracks.length,
              onclick: () => playList(tracks.map(ytAsTrack), 0) }),
            ibtn("shuffle", "Shuffle", { disabled: !tracks.length, onclick: () => playList(shuffle(tracks.map(ytAsTrack)), 0) }),
            ibtn("video", "Watch the videos", { disabled: !tracks.length, onclick: () => watchVideos(videoRefs(tracks), 0) }),
            ibtn("download", missing ? `Download ${missing === tracks.length ? "all" : missing + " missing"}` : "All in library",
              { disabled: !missing, onclick: () => requestDownload({ type, id }) })))),
      ytTrackTable(tracks));
  } catch (e) { failed(e); }
}

function ytTrackTable(items) {
  return h("table", { class: "tracks" }, h("tbody", {}, items.map((t, i) =>
    h("tr", {},
      h("td", { class: "n" }, i + 1),
      h("td", { class: "title", onclick: () => songActions(t, items) }, t.title,
        h("div", { class: "muted small" }, t.artists.join(", "), t.album ? ` · ${t.album}` : "")),
      h("td", { class: "d" }, dur(t.duration_s)),
      h("td", { class: "a" }, queueBtn(() => [ytAsTrack(t)]), ib("playlistAdd", "Add to playlist", () => addToPlaylist([t])),
        t.library_track_id
          ? h("span", { class: "ib in-lib", title: "In your library" }, icon("check"))
          : ib("download", "Download", () => requestDownload(
            { type: t.type, id: t.id, title: t.title, artists: t.artists, album: t.album, next: true })))))));
}

const searchCache = new Map();  // "type:q" -> [time, items]: going back shows the results at once
async function viewYtSearch(q, type = "song") {
  enter(`search:${type}:${q}`, `“${q}”`, () => viewYtSearch(q, type));
  try {
    await refreshStatus();
    if (status.offline) return show(h("h1", {}, "Search"), offlineNotice());
    const tabs = h("div", { class: "tabs" }, ["song", "artist", "album", "playlist", "video"].map((t) =>
      h("button", { class: t === type ? "active" : "", onclick: () => viewYtSearch(q, t) }, t[0].toUpperCase() + t.slice(1) + "s")));
    const cached = searchCache.get(`${type}:${q}`);
    let items;
    if (cached && Date.now() - cached[0] < 10 * 60 * 1000) items = cached[1];
    else {
      show(h("h1", {}, `“${q}” on YouTube Music`), tabs, h("p", { class: "muted" }, "Searching…"));
      ({ items } = await api(`/api/yt/search?q=${encodeURIComponent(q)}&type=${type}`));
      searchCache.set(`${type}:${q}`, [Date.now(), items]);
      if (searchCache.size > 30) searchCache.delete(searchCache.keys().next().value);
    }
    const body = !items.length ? h("p", { class: "muted" }, "No results.")
      : (type === "song" || type === "video") ? ytTrackTable(items) : h("div", { class: "grid" }, items.map(ytCard));
    show(h("h1", {}, `“${q}” on YouTube Music`), tabs, body);
  } catch (e) { failed(e); }
}

// --- downloads ------------------------------------------------------------------------------
let dlTimer = null;
async function pollDownloads() {
  clearTimeout(dlTimer);
  try {
    const active = await api("/api/downloads?active=true&limit=300");
    const badge = $("dl-badge");
    badge.hidden = !active.active_total; badge.textContent = active.active_total;
    if (view === "downloads") await renderDownloads(active);
    if (active.active_total || view === "downloads") dlTimer = setTimeout(pollDownloads, 1500);
  } catch { dlTimer = setTimeout(pollDownloads, 5000); }
}
async function viewDownloads() {
  enter("downloads", "Downloads", viewDownloads);
  show(h("h1", {}, "Downloads"), skeleton("list"));
  pollDownloads();
}
const minutes = (s) => (s < 90 ? "about a minute" : s < 5400 ? `about ${Math.round(s / 60)} min` : `about ${(s / 3600).toFixed(1)} hours`);

async function renderDownloads(active) {
  const { downloads: finished } = await api("/api/downloads?finished=true&limit=40");
  const { approvals } = (status.people || []).some((p) => p.role === "child")
    ? await api("/api/desktop/approvals").catch(() => ({ approvals: [] })) : { approvals: [] };
  const decide = async (ids, allow) => {
    await api("/api/desktop/approvals", { method: "POST", body: { ids, allow } });
    toast(allow ? "Allowed: it's downloading" : "Said no"); pollDownloads();
  };
  const asks = approvals.length ? [h("h2", {}, `Waiting for your OK (${approvals.length})`,
      approvals.length > 1 ? h("button", { style: "margin-left:12px; font-size:13px", onclick: () => decide(approvals.map((a) => a.id), true) }, "Allow all") : null),
    approvals.map((a) => h("div", { class: "job" },
      h("div", {}, h("div", {}, a.title), h("div", { class: "muted small" }, `${a.artist || ""} · asked by ${a.person}`)),
      h("div", { class: "row" }, h("button", { class: "primary", onclick: () => decide([a.id], true) }, "Allow"),
        h("button", { onclick: () => decide([a.id], false) }, "No"))))] : null;
  const label = { done: "Done", failed: "Failed", cancelled: "Cancelled" };
  const running = active.downloads.find((d) => d.status === "downloading" || d.status === "processing");
  const waiting = active.downloads.filter((d) => d.status === "queued" || d.status === "approval");
  const waitingTotal = active.active_total - (running ? 1 : 0);
  const pace = active.seconds_per_song || 20;
  const cancel = (d) => ib("close", "Cancel", async () => { await api(`/api/downloads/${d.id}`, { method: "DELETE" }); pollDownloads(); });
  const who = (d) => h("div", {}, h("div", {}, d.title),
    h("div", { class: "muted small" }, d.artist || "", d.error ? h("div", { class: "warn" }, d.error) : null));

  const summary = active.active_total
    ? h("p", { class: "muted" }, running ? `Downloading 1 song` : "Starting…",
        waitingTotal ? ` · ${waitingTotal} waiting · ${minutes(active.active_total * pace)} left` : "",
        " · one at a time, so YouTube doesn't mind")
    : h("p", { class: "muted" }, "Nothing waiting.");
  const now = running ? [h("h2", {}, "Now"), h("div", { class: "job" }, who(running),
    h("div", { class: "bar" }, h("div", { style: `width:${Math.round(running.progress * 100)}%` })), cancel(running))] : null;
  const cancelAll = h("button", { style: "margin-left:12px; font-size:13px", onclick: async () => {
    if (!confirm(`Cancel all ${active.active_total} downloads? Playlist sync won't add these songs again; `
      + "you can still download any of them yourself.")) return;
    const r = await api("/api/downloads/cancel-all", { method: "POST" });
    toast(`Cancelled ${r.removed} download${r.removed === 1 ? "" : "s"}`);
    pollDownloads();
  } }, "Cancel all");
  const line = waiting.length ? [h("h2", {}, `Waiting in line (${waitingTotal})`, cancelAll), waiting.map((d, i) => h("div", { class: "job" },
    who(d), h("div", { class: "small muted" }, `#${i + 1} in line · ${minutes((i + 1 + (running ? 1 : 0)) * pace)}`),
    h("div", {}, d.next || i === 0 ? null : ib("up", "Download this next", async () => { await api(`/api/downloads/${d.id}/next`, { method: "POST" }); pollDownloads(); }), cancel(d)))),
    waitingTotal > waiting.length ? h("p", { class: "muted small" }, `…and ${waitingTotal - waiting.length} more`) : null] : null;
  const clear = h("button", { style: "margin-left:12px; font-size:13px", onclick: async () => {
    const r = await api("/api/downloads/clear-finished", { method: "POST" });
    toast(`Cleared ${r.removed} finished download${r.removed === 1 ? "" : "s"}`);
    pollDownloads();
  } }, "Clear finished");
  const anyFailed = finished.some((d) => d.status === "failed");
  const clearFailed = anyFailed ? h("button", { style: "margin-left:8px; font-size:13px", onclick: async () => {
    const r = await api("/api/downloads/clear-failed", { method: "POST" });
    toast(`Cleared ${r.removed} failed download${r.removed === 1 ? "" : "s"}`);
    pollDownloads();
  } }, "Clear failed") : null;
  const done = finished.length ? [h("h2", {}, "Finished", clear, clearFailed), finished.map((d) => h("div", { class: "job" }, who(d),
    h("div", { class: `small status-${d.status}` }, label[d.status]),
    d.track_id ? ib("play", "Play", async () => playList([await api(`/api/library/tracks/${d.track_id}`)], 0)) : h("span")))] : null;

  if (view !== "downloads") return;
  const keep = main.scrollTop;  // re-drawn every 1.5 s: don't jump back to the top
  show(h("h1", {}, "Downloads"), asks, summary, now, line, done);
  main.scrollTop = keep;
}

// --- notifications (21 Nov 2026): things the household should know, e.g. YouTube Premium lapsed ---
async function pollNotices() {
  try {
    const r = await api("/api/notifications");
    $("note-badge").hidden = !r.unread;
    $("note-badge").textContent = r.unread;
    return r;
  } catch { return null; }
}
setInterval(pollNotices, 60000);
setTimeout(pollNotices, 2000);

async function viewNotices() {
  enter("notices", "Notifications", viewNotices);
  const r = await pollNotices();
  if (view !== "notices") return;
  const when = (t) => new Date(t * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
  const list = r && r.notifications.length ? r.notifications.map((n) => h("div", { class: `notice ${n.level}${n.read ? "" : " unread"}` },
    h("div", { class: "notice-head" }, h("b", {}, n.title), h("span", { class: "muted small" }, when(n.created_at))),
    h("p", {}, n.body),
    n.can_dismiss ? h("button", { onclick: async () => {
      try { await api(`/api/notifications/${encodeURIComponent(n.key)}`, { method: "DELETE" }); viewNotices(); } catch (e) { toast(e.message, 6000); }
    } }, "Dismiss") : h("p", { class: "muted small" }, "This stays here while it's true.")))
    : [h("p", { class: "muted" }, "Nothing to tell you right now.")];
  show(h("h1", {}, "Notifications"), list);
  if (r && r.unread) { await api("/api/notifications/read", { method: "POST" }).catch(() => {}); pollNotices(); }
}

// --- playlists ---------------------------------------------------------------------------------
function describePlaylist(p) {
  if (p.kind === "mix") return `${p.count} songs · ${p.description || "Dielify mix"} · new every week`;
  if (p.kind === "smart") return `${p.count} songs · smart: ${p.description || ""}`;
  if (p.kind === "blend") return `${p.count} songs · Blend · new every week`;
  if (p.shared) return `${p.count} songs · ${p.mine ? "shared with the household" : `shared by ${p.owner}`}`;
  return [`${p.count} songs`, p.read_only ? "from YouTube Music (one way)" : p.yt_id ? "synced with YouTube Music" : "only in Dielify",
    p.pending ? `${p.pending} change${p.pending === 1 ? "" : "s"} waiting` : null].filter(Boolean).join(" · ");
}
const playlistCard = (p) => h("div", { class: "card", onclick: () => viewPlaylist(p.id) },
  p.id && p.count !== "" ? cardPlay(async () => { const d = await api(`/api/playlists/${p.id}`); const songs = d.entries.map((e) => e.item); if (songs.length) songActions(songs[0], songs); }) : null,
  art(p.cover_url ? media(p.cover_url, 360) : p.thumbnail),
  h("div", { class: "t" }, p.name), h("div", { class: "s" }, describePlaylist(p)));
const songIn = (i) => ({ id: i.id, type: i.type === "video" ? "video" : "song", title: i.title, artists: i.artists,
  album: i.album, duration_s: i.duration_s, thumbnail: i.thumbnail });

async function playlistAction(fn, done) {
  try { const r = await fn(); if (done) toast(done); paintSide(); return r; } catch (e) { toast(e.message, 6000); return null; }
}

// --- Blend: a weekly playlist with someone in the household (blend.py) --------------------------
async function fillBlend(box) {
  let b;
  try { b = await api("/api/blend"); } catch { return; }
  if (!b.partners.length && !b.waiting_for.length) return;  // nobody else in the household
  const toggle = async () => {
    try { await api("/api/blend", { method: "PUT", body: { on: !b.on } }); viewLibrary("playlists"); } catch (e) { toast(e.message, 6000); }
  };
  box.replaceChildren(h("div", { class: "row" }, h("h2", { style: "flex:1" }, "Blend"),
    b.allowed ? h("button", { class: b.on ? "" : "primary", onclick: toggle }, b.on ? "Turn Blend off" : "Turn Blend on") : null),
  h("p", { class: "muted small" }, !b.allowed ? "A parent needs to allow Blend for this account first."
    : !b.on ? `A weekly playlist with each person in your household who turns it on too: songs you both play, and each other's favourites.`
      : b.partners.length ? `You have a Blend with ${b.partners.join(", ")}. New every week.`
        : `Waiting for ${b.waiting_for.join(", ")} to turn Blend on.`),
  b.playlists.length ? h("div", { class: "grid" }, b.playlists.map((x) => playlistCard({ ...x, kind: "blend", count: "", thumbnail: null }))) : null);
}

// --- Jam: one shared queue for the household (jam.py) ------------------------------------------
// Every few seconds the app looks for a Jam. The host's player plays the Jam's songs and picks up
// new ones as people add them; guests see the queue and add songs.
const jamState = { jam: null, version: -1, busy: false };
async function pollJam() {
  if (jamState.busy) return;
  jamState.busy = true;
  try {
    const j = await api("/api/jam");
    const changed = (j ? j.version : -1) !== jamState.version || !!j !== !!jamState.jam;
    jamState.jam = j; jamState.version = j ? j.version : -1;
    paintJamNav();
    if (j && j.you_host && changed) hostJamSync(j);
    if (changed && view === "jam") viewJam();
  } catch { /* the server is busy or gone: try again shortly */ }
  jamState.busy = false;
}
setInterval(pollJam, 5000);
setTimeout(pollJam, 1500);
function paintJamNav() {
  const b = $("btn-jam");
  const j = jamState.jam;
  b.classList.toggle("jam-on", !!j);
  $("jam-badge").hidden = !j;
  $("jam-badge").textContent = j ? String(j.members.length) : "";
}
const jamTrack = (s) => ({ ...ytAsTrack(s.item), jamId: s.id });
// The host: the player's list is the Jam's songs, kept on the song that's playing.
function hostJamSync(j) {
  const tracks = j.songs.map(jamTrack);
  if (!tracks.length) return;
  const cur = player.current && player.current.jamId;
  const at = cur ? tracks.findIndex((t) => t.jamId === cur) : -1;
  if (at >= 0) { player.list = tracks; player.index = at; player.endless = false; upnext.sig = ""; renderUpnext(); return; }
  if (!player.current || audio.paused || !player.jamHost) {  // start playing the Jam
    player.jamHost = true;
    player.list = tracks; player.endless = false; player.radio = null;
    playAt(Math.max(0, j.index));
  }
}
function reportJamPlaying(i) {
  const j = jamState.jam;
  if (!j || !j.you_host || !player.jamHost) return;
  api("/api/jam/playing", { method: "POST", body: { index: i } }).catch(() => {});
}
async function addToJam(tracks) {
  const songs = tracks.filter((t) => t.video_id).map((t) => ({ type: "song", id: t.video_id, title: t.title,
    artists: t.artist ? splitArtists(t.artist) : [], album: t.album || null }));
  if (!songs.length) return toast("Only songs from YouTube Music can go in a Jam");
  try {
    const j = await api("/api/jam/songs", { method: "POST", body: { songs } });
    toast(j.left_out.length ? `Added, but not: ${j.left_out.join("; ")}` : `Added to ${j.host}'s Jam`, j.left_out.length ? 7000 : 3000);
    pollJam();
  } catch (e) { toast(e.message, 6000); }
}
async function viewJam() {
  view = "jam";
  document.querySelectorAll(".side button[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === "jam"));
  enter("jam", "Jam", viewJam);
  const j = jamState.jam;
  if (!j) {
    return show(h("h1", {}, "Jam"),
      h("p", { class: "muted" }, "One queue for everyone at home or in the car. This PC plays the music; everyone in your household can add songs from their phone or here."),
      h("button", { class: "primary", onclick: async () => {
        try {
          const keep = player.current && player.current.video_id ? [{ type: "song", id: player.current.video_id, title: player.current.title,
            artists: splitArtists(player.current.artist), album: player.current.album || null }] : [];
          jamState.jam = await api("/api/jam", { method: "POST", body: { device: (remote.devices.find((d) => d.device === remote.you) || {}).name || "the PC", songs: keep } });
          jamState.version = -1; player.jamHost = true; pollJam(); viewJam();
        } catch (e) { toast(e.message, 6000); }
      } }, "Start a Jam on this PC"));
  }
  const now = j.songs[j.index];
  const leave = async () => {
    try { await api(j.you_host ? "/api/jam" : "/api/jam/leave", { method: j.you_host ? "DELETE" : "POST" }); } catch (e) { toast(e.message, 6000); }
    player.jamHost = false; jamState.jam = null; jamState.version = -1; paintJamNav(); viewJam();
  };
  show(h("h1", {}, j.you_host ? "Your Jam" : `${j.host}'s Jam`),
    h("p", { class: "muted" }, `Playing on ${j.device} · ${j.members.join(", ")}`),
    h("div", { class: "row" },
      !j.you_host && !j.members.includes(status.active_profile) ? h("button", { class: "primary", onclick: async () => {
        try { const r = await api("/api/jam/join", { method: "POST" }); if (r.left_out.length) toast(`Taken out for the kids: ${r.left_out.join("; ")}`, 7000); pollJam(); } catch (e) { toast(e.message, 6000); }
      } }, "Join") : null,
      h("button", { onclick: leave }, j.you_host ? "End the Jam" : "Leave")),
    h("p", { class: "muted small" }, "Add songs from any song's queue menu (Add to Jam), on the PC or a phone."),
    now ? [h("h2", {}, "Playing now"), h("p", {}, h("b", {}, now.item.title), " · ", now.item.artists.join(", "), h("span", { class: "muted small" }, ` · added by ${now.added_by}`))] : null,
    h("h2", {}, "Up next"),
    h("table", { class: "tracks" }, h("tbody", {}, j.songs.slice(j.index + 1).map((x, i) => h("tr", {},
      h("td", { class: "n" }, i + 1),
      h("td", { class: "title" }, x.item.title, h("div", { class: "muted small" }, x.item.artists.join(", "), ` · added by ${x.added_by}`)),
      h("td", { class: "d" }, dur(x.item.duration_s)),
      h("td", { class: "a" }, j.you_host || x.added_by === status.active_profile ? ib("remove", "Take it out", async () => {
        try { await api(`/api/jam/songs/${x.id}`, { method: "DELETE" }); pollJam(); } catch (e) { toast(e.message, 6000); }
      }) : null))))),
    j.songs.length <= j.index + 1 ? h("p", { class: "muted" }, "Nothing queued yet.") : null);
}

// --- smart playlists (smart.py): the rule builder ---------------------------------------------
const SMART_FIELDS = {
  genre: ["Genre", "text"], artist: ["Artist", "text"], album: ["Album", "text"], title: ["Title", "text"],
  plays: ["Plays", "number"], year: ["Year", "number"], length_s: ["Length (seconds)", "number"],
  last_played: ["Last played", "days"], added: ["Added", "days"], rating: ["Rating", "rating"],
};
const SMART_OPS = {
  text: [["contains", "contains"], ["not_contains", "doesn't contain"], ["is", "is"], ["is_not", "is not"]],
  number: [["gt", "more than"], ["lt", "less than"], ["eq", "exactly"]],
  days: [["within", "in the last … days"], ["not_within", "not in the last … days"]],
  rating: [["is", "is"]],
};
const SMART_SORTS = [["random", "Shuffled (new order daily)"], ["most_played", "Most played"], ["least_played", "Least played"],
  ["recently_added", "Recently added"], ["recently_played", "Recently played"], ["title", "Title"], ["artist", "Artist"], ["year", "Year"]];
const select = (pairs, value) => {
  const el = h("select", {}, pairs.map(([v, l]) => h("option", { value: v }, l)));
  el.value = value;
  return el;
};
// New smart playlist (id = null) or change one's rules.
async function smartEditor(id = null) {
  let data = { name: "", rules: { match: "all", sort: "random", limit: 100, rules: [{ field: "genre", op: "contains", value: "" }] } };
  if (id) { try { data = await api(`/api/playlists/${id}/rules`); } catch (e) { return toast(e.message, 6000); } }
  const close = () => box.remove();
  const name = h("input", { type: "text", placeholder: "e.g. Rock I play a lot", value: data.name });
  const match = select([["all", "every rule"], ["any", "any rule"]], data.rules.match);
  const sort = select(SMART_SORTS, data.rules.sort);
  const limit = h("input", { type: "number", min: "1", max: "1000", value: String(data.rules.limit), style: "width:90px" });
  const rows = h("div", { class: "smart-rules" });
  const addRow = (r) => {
    const field = select(Object.entries(SMART_FIELDS).map(([k, [l]]) => [k, l]), r.field);
    const opBox = h("span", {}), valBox = h("span", {});
    let op, val;
    const paint = (keepOp, keepVal) => {
      const kind = SMART_FIELDS[field.value][1];
      op = select(SMART_OPS[kind], keepOp && SMART_OPS[kind].some(([v]) => v === keepOp) ? keepOp : SMART_OPS[kind][0][0]);
      val = kind === "rating" ? select([["up", "thumbs up"], ["down", "thumbs down"], ["none", "not rated"]], keepVal || "up")
        : h("input", { type: kind === "text" ? "text" : "number", value: keepVal ?? "", style: "width:160px",
          placeholder: kind === "days" ? "days" : kind === "number" ? "number" : "" });
      opBox.replaceChildren(op); valBox.replaceChildren(val);
    };
    field.addEventListener("change", () => paint());
    paint(r.op, r.value === "" || r.value == null ? "" : String(r.value));
    const row = h("div", { class: "row smart-rule" }, field, opBox, valBox,
      ib("remove", "Remove this rule", () => { row.remove(); }));
    row.read = () => ({ field: field.value, op: op.value, value: val.value });
    rows.append(row);
  };
  data.rules.rules.forEach(addRow);
  const save = async () => {
    const body = { name: name.value.trim(), rules: { match: match.value, sort: sort.value, limit: Number(limit.value) || 100,
      rules: [...rows.children].map((r) => r.read()) } };
    if (!body.name) return toast("Give it a name");
    try {
      const d = await api(id ? `/api/playlists/${id}/rules` : "/api/playlists/smart", { method: id ? "PUT" : "POST", body });
      close();
      toast(`${body.name}: ${d.entries.length} song${d.entries.length === 1 ? "" : "s"}`);
      viewPlaylist(d.playlist.id);
    } catch (e) { toast(e.message, 6000); }
  };
  const box = h("div", { class: "modal", onclick: (e) => { if (e.target === box) close(); } },
    h("div", { class: "panel smart-editor" }, h("h2", {}, id ? "Edit smart playlist" : "New smart playlist"),
      h("p", { class: "muted small" }, "Songs from your library that match the rules. The list keeps itself up to date."),
      h("label", {}, "Name ", name),
      h("div", { class: "row", style: "margin:10px 0 6px" }, "Songs that match ", match),
      rows,
      h("button", { class: "link", onclick: () => addRow({ field: "artist", op: "contains", value: "" }) }, "+ Add a rule"),
      h("div", { class: "row", style: "margin-top:10px" }, "Order ", sort, " At most ", limit, " songs"),
      h("div", { class: "row", style: "margin-top:14px" },
        h("button", { class: "primary", onclick: save }, id ? "Save" : "Create"), h("button", { onclick: close }, "Cancel"))));
  document.body.append(box);
  name.focus();
}

async function newPlaylist(items) {
  const name = (prompt("Name of the new playlist:") || "").trim();
  if (!name) return;
  const onYoutube = confirm("Also make it on YouTube Music (private), and keep the two the same?\n\nOK: on YouTube Music too\nCancel: only in Dielify");
  const d = await playlistAction(() => api("/api/playlists", { method: "POST", body: { name, on_youtube: onYoutube } }), `Created “${name}”`);
  if (d && items.length) await playlistAction(() => api(`/api/playlists/${d.playlist.id}/songs`, { method: "POST", body: { songs: items.map(songIn) } }),
    `Added to “${name}”`);
  if (d && view === "library") viewLibrary("playlists");
}

// A Dielify playlist from a Spotify or YouTube link: the server reads it, makes the playlist at once
// and fills it in the background (Spotify songs are looked up on YouTube Music one by one).
function importLink() {
  const close = () => { stopped = true; box.remove(); };
  let stopped = false;
  const url = h("input", { type: "url", placeholder: "https://open.spotify.com/playlist/…", style: "width:100%" });
  const status = h("div", { class: "muted small", style: "margin-top:10px" });
  const extra = h("div", {});
  const go = h("button", { class: "primary" }, "Import");
  const cancel = h("button", { onclick: close }, "Close");
  const show = (j) => {
    const from = j.source === "spotify" ? "Spotify" : "YouTube";
    if (j.state === "working") {
      status.textContent = !j.total ? `Reading the ${from} link…`
        : j.source === "spotify" ? `Finding the songs on YouTube Music: ${j.checked} of ${j.total} (${j.added} added)…`
        : `Adding ${j.total} songs…`;
      return;
    }
    if (j.state === "failed") { status.textContent = j.error || "That didn't work"; go.disabled = false; return; }
    status.textContent = `“${j.name}”: ${j.added} of ${j.total} songs added. Songs not in your library are downloading.`;
    extra.replaceChildren(
      j.note ? h("p", { class: "muted small" }, j.note + ".") : "",
      j.missing.length ? h("details", { style: "margin-top:8px" },
        h("summary", {}, `${j.missing.length} not on YouTube Music`),
        h("ul", { class: "small" }, j.missing.map((m) => h("li", {}, m)))) : "");
    go.textContent = "Open the playlist";
    go.disabled = false;
    go.onclick = () => { close(); viewPlaylist(j.playlist_id); };
  };
  go.onclick = async () => {
    const link = url.value.trim();
    if (!link) return url.focus();
    go.disabled = true;
    status.textContent = "Reading the link…";
    try {
      let j = await api("/api/playlists/from-link", { method: "POST", body: { url: link } });
      while (j.state === "working" && !stopped) {
        show(j);
        await new Promise((r) => setTimeout(r, 1000));
        j = await api(`/api/playlists/from-link/${j.id}`);
      }
      if (!stopped) show(j);
      if (view === "library") viewLibrary("playlists");
    } catch (e) { status.textContent = e.message; go.disabled = false; }
  };
  url.addEventListener("keydown", (e) => { if (e.key === "Enter" && !go.disabled && go.textContent === "Import") go.onclick(); });
  const box = h("div", { class: "modal", onclick: (e) => { if (e.target === box) close(); } },
    h("div", { class: "panel" }, h("h2", {}, "Playlist from a link"),
      h("p", { class: "muted small" }, "Paste a Spotify or YouTube playlist or album link. Dielify makes its own playlist of those songs, and the ones you don't have download. From Spotify it takes the first 100 songs."),
      url, status, extra,
      h("div", { class: "row", style: "margin-top:14px" }, go, cancel)));
  document.body.append(box);
  url.focus();
}

// "Add to playlist" chooser (a small pop-up over the current screen)
async function addToPlaylist(items) {
  const songs = items.filter((i) => i.type === "song" || i.type === "video");
  if (!songs.length) return;
  const { playlists } = await api("/api/playlists");
  const close = () => box.remove();
  const box = h("div", { class: "modal", onclick: (e) => { if (e.target === box) close(); } },
    h("div", { class: "panel" }, h("h2", {}, songs.length === 1 ? `Add “${songs[0].title}” to…` : `Add ${songs.length} songs to…`),
      h("button", { class: "primary", onclick: () => { close(); newPlaylist(songs); } }, "+ New playlist"),
      h("div", { class: "pick" }, playlists.filter((p) => !p.read_only).map((p) => h("button", { class: "pick-row", onclick: async () => {
        close();
        await playlistAction(() => api(`/api/playlists/${p.id}/songs`, { method: "POST", body: { songs: songs.map(songIn) } }), `Added to “${p.name}”`);
      } }, h("div", {}, p.name), h("div", { class: "muted small" }, describePlaylist(p))))),
      h("div", { class: "row", style: "margin-top:10px" }, h("button", { onclick: close }, "Cancel"))));
  document.body.append(box);
}

async function viewPlaylist(id) {
  try {
    const { playlist: p, entries } = await api(`/api/playlists/${id}`);
    enter(`playlist:${id}`, p.name, () => viewPlaylist(id), true);
    const songs = entries.map((e) => e.item);
    const have = songs.filter((s) => s.library_track_id).length;
    const rename = async () => {
      const name = (prompt("New name:", p.name) || "").trim();
      if (name && await playlistAction(() => api(`/api/playlists/${id}`, { method: "PATCH", body: { name } }), "Renamed")) viewPlaylist(id);
    };
    const del = async () => {
      if (!confirm(`Delete “${p.name}” from Dielify? Your downloaded songs are kept.`)) return;
      const both = p.yt_id && !p.read_only && confirm(`Also delete it on YouTube Music?\n\nOK: delete it there too\nCancel: keep it on YouTube Music (it stops syncing)`);
      if (await playlistAction(() => api(`/api/playlists/${id}?on_youtube=${!!both}`, { method: "DELETE" }), "Deleted") !== null) {
        go("library"); viewLibrary("playlists");
      }
    };
    const remove = async (e) => {
      if (p.yt_id && !confirm(`Remove “${e.item.title}”? This playlist is synced, so it's also removed on YouTube Music. The song stays in your library.`)) return;
      if (await playlistAction(() => api(`/api/playlists/${id}/entries/${e.entry_id}?on_youtube=${!!p.yt_id}`, { method: "DELETE" }), "Removed")) viewPlaylist(id);
    };
    // put it in your own order (1.0.12): drag a song; synced playlists change on YouTube Music too
    const canMove = p.kind === "user" && !p.read_only && entries.length > 1;
    let dragFrom = -1;
    const movable = (tr, i) => {
      if (!canMove) return tr;
      tr.draggable = true;
      tr.title = "Drag to move";
      tr.addEventListener("dragstart", (ev) => { dragFrom = i; ev.dataTransfer.effectAllowed = "move"; tr.classList.add("dragging"); });
      tr.addEventListener("dragend", () => { dragFrom = -1; tr.classList.remove("dragging"); });
      tr.addEventListener("dragover", (ev) => { if (dragFrom >= 0 && dragFrom !== i) { ev.preventDefault(); tr.classList.add(dragFrom < i ? "over-after" : "over"); } });
      tr.addEventListener("dragleave", () => tr.classList.remove("over", "over-after"));
      tr.addEventListener("drop", async (ev) => {
        ev.preventDefault(); tr.classList.remove("over", "over-after");
        const from = dragFrom;
        if (from < 0 || from === i) return;
        const order = entries.slice(); const [m] = order.splice(from, 1); order.splice(i, 0, m);  // lands where it was dropped
        const before = order[i + 1] ? order[i + 1].entry_id : null;
        if (await playlistAction(() => api(`/api/playlists/${id}/entries/${m.entry_id}/move`, { method: "PUT", body: { before } }),
          p.yt_id ? "Moved (also on YouTube Music)" : "Moved")) viewPlaylist(id);
      });
      return tr;
    };
    show(backButton("Playlists", () => { go("library"); viewLibrary("playlists"); }),
      h("div", { class: "hero", style: tintStyle(p.colors) }, art(media(p.cover_url, 480) || p.thumbnail, "♪", ""),
        h("div", {}, h("div", { class: "muted small" }, "PLAYLIST"), h("h1", {}, p.name),
          h("div", { class: "muted" }, describePlaylist(p)),
          p.sync_error ? h("div", { class: "warn small" }, `Couldn't reach YouTube: ${p.sync_error}`) : null,
          have < songs.length ? h("div", { class: "muted small" }, `${songs.length - have} not on this PC yet: they're downloading. Play works anyway.`) : null,
          h("div", { class: "row", style: "margin-top:12px" },
            ibtn("play", "Play", { class: "primary", disabled: !songs.length, onclick: () => songActions(songs[0], songs) }),
            ibtn("shuffle", "Shuffle", { disabled: !songs.length, onclick: () => { const s = shuffle(songs); songActions(s[0], s); } }),
            ibtn("queueAdd", "Add to queue", { disabled: !songs.length, onclick: () => addToQueue(songs.map(ytAsTrack), false) }),
            p.yt_id ? ibtn("sync", "Sync now", { onclick: async () => { if (await playlistAction(() => api(`/api/playlists/${id}/sync`, { method: "POST" }), "Synced")) viewPlaylist(id); } }) : null,
            p.kind === "smart" ? ibtn("edit", "Edit rules", { onclick: () => smartEditor(p.id) }) : null,
            moreButton([
              p.read_only || !p.mine ? null : ["edit", "Rename", rename],
              p.mine && p.kind === "user" && !p.yt_id ? ["person", p.shared ? "Stop sharing" : "Share with household", async () => {
                if (await playlistAction(() => api(`/api/playlists/${id}/share`, { method: "PUT", body: { shared: !p.shared } }),
                  p.shared ? "Not shared any more" : "Shared with the household")) viewPlaylist(id); }] : null,
              p.kind === "mix" ? null : ["noTaste", isLeftOut("playlist", p.id) ? "Count in my taste again" : "Leave out of my taste",
                async () => { await setTaste("playlist", p.id, p.name, !isLeftOut("playlist", p.id)); viewPlaylist(id); }],
              p.kind === "mix" || p.kind === "blend" || !p.mine ? null : ["remove", "Delete playlist", del],
            ])),
          isLeftOut("playlist", p.id) ? h("div", { class: "muted small", style: "margin-top:6px" }, "Left out of your taste") : null)),
      h("table", { class: "tracks" }, h("tbody", {}, entries.map((e, i) => movable(h("tr", {},
        h("td", { class: "n" }, canMove ? h("span", { class: "grip" }, icon("drag")) : null, h("span", { class: "num" }, i + 1)),
        h("td", { class: "title", onclick: () => songActions(e.item, songs) }, e.item.title,
          h("div", { class: "muted small" }, e.item.artists.join(", "), e.item.album ? ` · ${e.item.album}` : "",
            p.shared && e.added_by ? ` · added by ${e.added_by}` : "")),
        h("td", { class: "d" }, dur(e.item.duration_s)),
        h("td", { class: "a" }, queueBtn(() => [ytAsTrack(e.item)]), e.item.library_track_id ? h("span", { class: "ib in-lib", title: "In your library" }, icon("check")) : null,
          p.read_only ? null : ib("remove", "Remove from this playlist", () => remove(e)))), i)))));
  } catch (e) { failed(e); }
}

// --- stats -------------------------------------------------------------------------------------
let statsPeriod = "month";
// One Stats page (Josh, 1 Dec): Music, Podcasts and Books, each kept apart.
let statsKind = "music";
function statsKinds(who, kind) {
  if (who) return null;
  return h("div", { class: "tabs kinds" }, [["music", "Music"], ["podcasts", "Podcasts"], ["books", "Books"]].map(([k, l]) =>
    h("button", { class: k === kind ? "active" : "", onclick: () => viewStats(statsPeriod, null, k) }, l)));
}
async function viewStats(period = statsPeriod, who = null, kind = who ? "music" : statsKind) {
  statsPeriod = period;
  if (!who) statsKind = kind;
  enter(`stats:${who || ""}:${period}:${kind}`, who ? `${who}'s stats` : "Stats", () => viewStats(period, who, kind));
  if (kind === "books") {
    try { return show(h("h1", {}, "Your stats"), statsKinds(who, kind), await bookStatsBody()); } catch (e) { return failed(e); }
  }
  if (kind === "podcasts") {
    try { return show(h("h1", {}, "Your stats"), statsKinds(who, kind), await podcastStatsBody()); } catch (e) { return failed(e); }
  }
  try {
    const st = await api(who ? `/api/desktop/people/${encodeURIComponent(who)}/stats?period=${period}&limit=25`
      : `/api/stats?period=${period}&limit=25`);
    const title = who ? `${who}'s stats` : "Your stats";
    const tabs = h("div", { class: "tabs" }, [["week", "This week"], ["month", "This month"], ["year", "This year"], ["all", "All time"]]
      .map(([p, l]) => h("button", { class: p === period ? "active" : "", onclick: () => viewStats(p, who) }, l)),
      who ? null : h("button", { onclick: () => viewRecap() }, "Recaps"));
    // a kid's audiobooks (1.2 step 4): shown to a parent with the rest of their stats (kept apart from music)
    const kb = who ? await api(`/api/desktop/people/${encodeURIComponent(who)}/book-stats`).catch(() => null) : null;
    const kidBooks = kb && kb.total_s ? [h("h2", {}, "Audiobooks"),
      h("p", { class: "muted small" }, `${hrsMin(kb.total_s)} listened in all · ${hrsMin(kb.week_s)} in the last 7 days · ${kb.finished_count} finished`),
      h("table", { class: "tracks" }, h("tbody", {}, kb.books.map((b, i) => h("tr", {},
        h("td", { class: "n" }, i + 1), h("td", {}, b.title), h("td", { class: "d" }, hrsMin(b.seconds))))))] : null;
    if (!st.plays) {
      return show(h("h1", {}, title), statsKinds(who, kind), tabs, h("p", { class: "muted" }, st.history_starts
        ? "Nothing played in this period." : "No plays recorded yet. Your history starts with the next song you play."), kidBooks);
    }
    const time = st.minutes < 120 ? `${st.minutes} min` : `${Math.round(st.minutes / 60)} hours`;
    const max = Math.max(1, ...st.by_hour);
    const chart = h("div", { class: "hours" }, st.by_hour.map((n, hr) =>
      h("div", { class: "bar", title: `${hr}:00 · ${n} plays`, style: `height:${Math.max(2, (n / max) * 100)}%` })));
    const songItems = st.top_songs.filter((s) => s.video_id).map((s) => ({ type: "song", id: s.video_id, title: s.title,
      artists: s.artist ? [s.artist] : [], album: s.album, thumbnail: s.thumbnail, library_track_id: s.track_id }));
    const row = (i, img, title, sub, count, onclick) => h("tr", { onclick, style: onclick ? "cursor:pointer" : "" },
      h("td", { class: "n" }, i + 1), h("td", { style: "width:52px" }, img),
      h("td", {}, title, h("div", { class: "muted small" }, sub)), h("td", { class: "d" }, count));
    const pic = (cover, thumb) => cover ? art(media(cover, 96), "♪", "mini") : thumb ? art(thumb, "♪", "mini") : art(null, "♪", "mini");
    show(h("h1", {}, title), statsKinds(who, kind), tabs,
      h("div", { class: "stat-cards" }, [[time, "listened"], [st.plays, "plays"], [st.songs, "songs"], [st.artists, "artists"]]
        .map(([v, l]) => h("div", { class: "panel stat" }, h("div", { class: "big" }, String(v)), h("div", { class: "muted small" }, l)))),
      h("h2", {}, "When you listen"), chart,
      h("div", { class: "muted small hours-axis" }, h("span", {}, "12am"), h("span", {}, "6am"), h("span", {}, "12pm"), h("span", {}, "6pm"), h("span", {}, "")),
      h("h2", {}, "Top songs"), h("table", { class: "tracks" }, h("tbody", {}, st.top_songs.map((s, i) =>
        row(i, pic(s.cover_url, s.thumbnail), s.title, [s.artist, s.album].filter(Boolean).join(" · "), `${s.plays}×`,
          s.video_id ? () => songActions(songItems.find((x) => x.id === s.video_id), songItems) : null)))),
      h("h2", {}, "Top artists"), h("table", { class: "tracks" }, h("tbody", {}, st.top_artists.map((a, i) =>
        row(i, pic(a.cover_url), a.name, `${a.minutes} min`, `${a.plays}×`, a.artist_id ? () => { go("library"); viewArtist(a.artist_id); } : null)))),
      h("h2", {}, "Top albums"), h("table", { class: "tracks" }, h("tbody", {}, st.top_albums.map((a, i) =>
        row(i, pic(a.cover_url), a.name, a.artist || "", `${a.plays}×`, null)))),
      h("p", { class: "muted small" }, `${st.skips} skipped (under half a song) not counted.`,
        st.history_starts ? ` History since ${new Date(st.history_starts * 1000).toLocaleDateString()}.` : ""), kidBooks);
  } catch (e) { failed(e); }
}

// --- recap: year in review (December edition) and any month (recap.py) ----------------------------
async function viewRecap(period = null) {
  enter(`recap:${period || ""}`, "Recap", () => viewRecap(period));
  try {
    const { periods } = await api("/api/recap/periods");
    if (!periods.length) return show(h("h1", {}, "Recaps"), h("p", { class: "muted" }, "Play some music first: recaps come from your play history."));
    period = period || periods[0].period;
    const r = await api(`/api/recap?period=${period}`);
    const pick = select(periods.map((p) => [p.period, p.title]), period);
    pick.addEventListener("change", () => viewRecap(pick.value));
    const pic = (cover, thumb) => cover ? art(media(cover, 96), "♪", "mini") : thumb ? art(thumb, "♪", "mini") : art(null, "♪", "mini");
    const hours = r.minutes < 120 ? `${r.minutes} minutes` : `${Math.round(r.minutes / 60).toLocaleString()} hours`;
    const hr = (x) => x == null ? "" : `${x % 12 || 12}${x < 12 ? "am" : "pm"}`;
    const list = (items, line) => h("ol", { class: "recap-list" }, items.map((x) => h("li", {}, ...line(x))));
    show(h("div", { class: "row" }, backButton("Stats", () => viewStats()), pick),
      h("h1", { class: "recap-title" }, r.title),
      h("div", { class: "stat-cards" }, [[hours, "of music"], [r.plays.toLocaleString(), "plays"], [r.songs, "songs"],
        [r.artists, "artists"], [r.days_listened, "days with music"], [r.longest_streak_days, "days in a row (best)"]]
        .map(([v, l]) => h("div", { class: "panel stat" }, h("div", { class: "big" }, String(v)), h("div", { class: "muted small" }, l)))),
      r.top_songs.length ? [h("h2", {}, "Your top songs"), list(r.top_songs, (s) =>
        [pic(s.cover_url, s.thumbnail), h("span", {}, h("b", {}, s.title), h("div", { class: "muted small" }, `${s.artist || ""} · ${s.plays} plays`))])] : null,
      r.top_artists.length ? [h("h2", {}, "Your top artists"), list(r.top_artists, (a) =>
        [pic(a.cover_url), h("span", {}, h("b", {}, a.name), h("div", { class: "muted small" }, `${a.plays} plays · ${a.minutes} min`))])] : null,
      r.top_genres.length ? [h("h2", {}, "Your genres"), h("div", { class: "row chips" }, r.top_genres.map((g) => h("span", { class: "chip" }, g.name)))] : null,
      r.top_albums.length ? [h("h2", {}, "Albums on repeat"), list(r.top_albums, (a) =>
        [pic(a.cover_url), h("span", {}, h("b", {}, a.name), h("div", { class: "muted small" }, `${a.artist || ""} · ${a.plays} plays`))])] : null,
      h("h2", {}, "Moments"),
      h("ul", { class: "recap-moments" },
        r.first_song ? h("li", {}, `First song: ${r.first_song.title}${r.first_song.artist ? " by " + r.first_song.artist : ""}, ${new Date(r.first_song.started_at * 1000).toLocaleDateString()}`) : null,
        r.busiest_day ? h("li", {}, `Biggest day: ${new Date(r.busiest_day.date + "T12:00").toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}, ${r.busiest_day.minutes} minutes`) : null,
        r.favourite_hour != null ? h("li", {}, `Favourite time: around ${hr(r.favourite_hour)}`) : null,
        r.new_artists ? h("li", {}, `${r.new_artists} new artist${r.new_artists === 1 ? "" : "s"}${r.top_new_artists.length ? ", most of all " + r.top_new_artists.slice(0, 3).map((a) => a.name).join(", ") : ""}`) : null));
  } catch (e) { failed(e); }
}

// --- settings --------------------------------------------------------------------------------
async function saveSettings(body, msg = "Saved") {
  try { await api("/api/desktop/settings", { method: "PUT", body }); toast(msg); } catch (e) { toast(e.message, 6000); }
  viewSettings();
}

async function signIn(fresh) {
  const app = desktopApp();
  if (!app) return toast("Sign in from the Dielify app on the PC, not from a browser.");
  toast("A sign-in window has opened. Sign in there.", 6000);
  const r = await app.sign_in(status.active_profile, fresh);
  if (r.ok) toast(`Signed in as ${r.account}`);
  else if (r.error) toast(r.error, 8000);
  go(view);
}

let settingsTab = 0;
async function viewSettings() {
  enter("settings", "Settings", viewSettings);
  try {
    const s = await refreshStatus();
    const p = s.profiles.find((x) => x.name === s.active_profile) || { library_path: s.library_root, youtube_signed_in: false };
    const app = desktopApp();
    const setting = (label, value, ...controls) => h("div", { class: "setting" }, h("div", { class: "label" }, label),
      h("div", { class: "value" }, value), ...controls);
    const select = (key, options, current) => h("select", { onchange: (e) => saveSettings({ [key]: e.target.value }) },
      Object.entries(options).map(([v, l]) => h("option", { value: v, selected: v === current }, l)));
    const toggle = (key, on, msgOn, msgOff) => h("input", { type: "checkbox", checked: on,
      onchange: (e) => saveSettings({ [key]: e.target.checked }, e.target.checked ? msgOn : msgOff) });

    const youtube = h("div", { class: "panel" }, h("h2", {}, "YouTube Music"),
      setting("Profile", s.active_profile,
        s.profiles.length > 1 ? select("active_profile", Object.fromEntries(s.profiles.map((x) => [x.name, x.name])), s.active_profile) : null,
        h("button", { onclick: addProfile }, "New profile")),
      setting("Sign-in", p.youtube_signed_in ? h("span", { class: "ok" }, "Signed in ✓") : h("span", { class: "warn" }, "Not signed in"),
        h("button", { class: p.youtube_signed_in ? "" : "primary", onclick: () => signIn(false) }, p.youtube_signed_in ? "Sign in again" : "Sign in"),
        p.youtube_signed_in ? h("button", { onclick: async () => {
          if (!confirm("Sign this profile out of YouTube Music on this PC?")) return;
          await api(`/api/desktop/youtube/${encodeURIComponent(s.active_profile)}`, { method: "DELETE" });
          if (app) await app.clear_sign_in();
          viewSettings();
        } }, "Sign out") : null),
      setting("Offline mode", s.offline ? "On: Dielify doesn't contact YouTube" : "Off",
        toggle("offline", s.offline, "Offline mode on", "Offline mode off")));

    const music = h("div", { class: "panel" }, h("h2", {}, "Music"),
      setting("Music folder", p.library_path,
        app ? h("button", { onclick: async () => {
          const dir = await app.pick_folder();
          if (dir) saveSettings({ library_root: dir }, "Music folder changed");
        } }, "Change…") : null,
        app ? h("button", { onclick: () => app.open_library() }, "Open") : null,
        h("button", { onclick: async () => {
          let r = await api("/api/desktop/scan", { method: "POST" });
          // missing files are only removed after asking (a drive that isn't ready looks the same)
          if (r.kept_missing && confirm(`${r.missing_reason}.\n\nRemove these ${r.kept_missing} songs from Dielify? `
              + "Their play counts and stars go too. If the drive just isn't connected, choose Cancel.")) {
            r = await api("/api/desktop/scan?remove_missing=true", { method: "POST" });
          }
          toast(`Scanned: ${r.added} added, ${r.removed} removed${r.kept_missing ? `, ${r.kept_missing} missing kept` : ""}`);
          viewSettings();
        } }, "Rescan")),
      // Podcasts have a folder of their own, never inside the music folder (no bleed-over into music apps)
      setting("Podcasts folder", s.podcasts_root,
        app ? h("button", { onclick: async () => {
          const dir = await app.pick_folder();
          if (dir) saveSettings({ podcasts_root: dir }, "Podcasts folder changed: episodes moved there");
        } }, "Change…") : null,
        app ? h("button", { onclick: () => app.open_podcasts() }, "Open") : null),
      setting("Quality", "", select("quality", { auto: "Best available (Premium: ~256 kbps)", high: "High", standard: "Standard (up to ~160 kbps)" }, s.quality)),
      setting("Format", "", select("preferred_format", { auto: "Automatic (kept as YouTube sends it)", opus: "Prefer Opus", m4a: "Prefer AAC (.m4a)" }, s.preferred_format)));

    // Audiobooks (Josh, 2 Dec 2026): the folder, and who each book is for, all books at once
    let sharingInfo = null, dupes = null;
    try { sharingInfo = await api("/api/books/sharing"); } catch { /* fine: no books yet */ }
    try { dupes = await api("/api/books/duplicates"); } catch { /* fine */ }
    let review = null, rebuildNow = null;
    try { review = await api("/api/books/matching"); } catch { /* fine */ }
    try { rebuildNow = await api("/api/books/rebuild"); } catch { /* fine */ }
    const twice = dupes ? dupes.groups.filter((g) => g.kind === "copies") : [];
    const audiobooks = h("div", { class: "panel" }, h("h2", {}, "Audiobooks"),
      // Author/Series/Book inside, or however another app (Libation) keeps them; new books show up by themselves
      setting("Audiobooks folder", s.books_root,
        app ? h("button", { onclick: async () => {
          const dir = await app.pick_folder();
          if (dir) saveSettings({ books_root: dir }, "Audiobooks folder changed: your books moved there");
        } }, "Change…") : null,
        app ? h("button", { onclick: () => app.open_books() }, "Open") : null),
      sharingInfo && sharingInfo.people.length > 1 ? setting("Who is this for?",
        sharingInfo.waiting ? `${sharingInfo.waiting} new book${sharingInfo.waiting === 1 ? "" : "s"} waiting for an answer. `
          + "Tick each book for the people it's for: kids see only their own." : "Tick each book for the people it's for: kids see only their own.",
        h("button", { class: sharingInfo.waiting ? "primary" : "", onclick: () => sharingDialog(!!sharingInfo.waiting) },
          sharingInfo.waiting ? "Choose for the new books" : "Choose…")) : null,
      // which book is it (2 Dec 2026)
      review ? setting("Matching", review.needs.length || review.check.length
        ? `${review.needs.length} book${review.needs.length === 1 ? " needs" : "s need"} a match`
          + (review.check.length ? ` · ${review.check.length} matched by itself but worth a look` : "")
        : "Every book has its details.",
        review.needs.length || review.check.length ? h("button", { class: "primary", onclick: () => reviewMatches() }, "Review…") : null) : null,
      setting("Rebuild", rebuildNow && rebuildNow.running
        ? `${rebuildNow.message} ${rebuildNow.total ? `(${rebuildNow.done} of ${rebuildNow.total})` : ""}`
        : (rebuildNow && rebuildNow.message ? `${rebuildNow.message}. ` : "") + "Read every book again from its files and look each one up again. "
          + "Who each book is for, places, bookmarks and collections stay.",
        rebuildNow && rebuildNow.running ? null : h("button", { onclick: () => rebuildBooks() }, "Rebuild…")),
      // books on the drive twice (Josh, 2 Dec 2026)
      dupes && dupes.groups.length ? setting("Duplicates",
        twice.length ? `${twice.length} book${twice.length === 1 ? " is" : "s are"} on the drive twice: ${gb(dupes.can_free)} can be freed.`
          + (dupes.groups.length > twice.length ? " Some books also come in more than one edition." : "")
          : "Some books come in more than one edition (other recordings). Nothing is on the drive twice.",
        h("button", { class: twice.length ? "primary" : "", onclick: () => dupesDialog() }, "Review…"))
        : setting("Duplicates", "No book is on the drive twice."));

    const windows = h("div", { class: "panel" }, h("h2", {}, "Windows"),
      setting("Start with Windows", s.start_with_windows ? "On: Dielify starts in the tray when you sign in" : "Off",
        toggle("start_with_windows", s.start_with_windows, "Dielify will start with Windows", "Dielify won't start with Windows")),
      setting("Keep this PC awake", s.keep_awake
        ? "On: Windows won't sleep when idle, so your phone can always reach it (the screen can still turn off)"
        : "Off: if the PC sleeps, phones can't reach it",
        toggle("keep_awake", s.keep_awake, "The PC will stay awake", "The PC may sleep again")));

    const phones = h("div", { class: "panel" }, h("h2", {}, "Phone apps"),
      h("p", { class: "muted" }, "Phones and TVs play your library with the Dielify app (or Symfonium). This PC's address:"),
      s.addresses.length
        ? s.addresses.map((a) => h("div", { class: "setting" },
            h("div", { class: "label" }, /^http:\/\/100\./.test(a) ? "Away from home (Tailscale)" : "On home Wi-Fi"),
            h("div", { class: "value secret" }, a)))
        : h("p", { class: "warn" }, "No network address found."),
      s.addresses.some((a) => /^http:\/\/100\./.test(a)) || s.reach === "home" ? null
        : h("p", { class: "muted small" }, "Away from home: install Tailscale on this PC and your phone (see Phase 5 in the README)."),
      // 1.0.14: which networks may reach this PC (this window always can)
      setting("Who can connect", {
        both: "Phones and TVs at home, and anywhere through Tailscale",
        home: "Only at home: phones away from home can't reach this PC",
        tailscale: "Only through Tailscale: TVs, and phones without Tailscale (such as a kids' phone used at home), can't reach it",
      }[s.reach || "both"],
        select("reach", { both: "Home network and Tailscale", home: "Home network only", tailscale: "Tailscale only" }, s.reach || "both")),
      s.phone_users.map((u) => h("div", { class: "setting" },
        h("div", { class: "label" }, u.name),
        h("div", { class: "value" }, `${u.profile}'s library`,
          u.devices.map((d) => h("div", { class: "small muted" }, `${d.device_name} · last used ${d.last_used_at ? new Date(d.last_used_at * 1000).toLocaleString() : "never"} `,
            h("button", { class: "link", onclick: async () => { await api(`/api/desktop/devices/${d.id}`, { method: "DELETE" }); viewSettings(); } }, "Sign out")))),
        h("button", { onclick: async () => {
          if (!confirm(`Make a new password for ${u.name}? The old one stops working.`)) return;
          showPassword(await api(`/api/desktop/phone-users/${encodeURIComponent(u.name)}/password`, { method: "POST" }));
        } }, "New password"),
        h("button", { onclick: async () => {
          if (!confirm(`Remove the phone login ${u.name}? Its phones are signed out.`)) return;
          await api(`/api/desktop/phone-users/${encodeURIComponent(u.name)}`, { method: "DELETE" }); viewSettings();
        } }, "Remove"))),
      h("div", { class: "row", style: "margin-top:10px" }, h("button", { onclick: addPhoneUser }, "Add phone login")));

    const when = (t) => new Date(t * 1000).toLocaleString();
    const backups = h("div", { class: "panel" }, h("h2", {}, "Backups"),
      h("p", { class: "muted small" }, "A daily copy of Dielify's own data: play counts, stars, the download list, settings and logins (the logins stay encrypted, readable only by your Windows account). Not the music itself: your music files carry their own tags. The last 14 are kept."),
      s.backup_folder
        ? [setting("Folder", s.backup_folder,
            app ? h("button", { onclick: async () => {
              const dir = await app.pick_folder();
              if (dir) saveSettings({ backup_folder: dir }, "Backup folder changed");
            } }, "Change…") : null,
            h("button", { onclick: () => saveSettings({ backup_folder: "" }, "Backups off") }, "Turn off")),
          setting("Last backup", s.last_backup_at ? when(s.last_backup_at) : "None yet",
            h("button", { onclick: async () => {
              try { await api("/api/desktop/backup", { method: "POST" }); toast("Backup written"); } catch (e) { toast(e.message, 6000); }
              viewSettings();
            } }, "Back up now")),
          s.backup_error ? h("p", { class: "warn" }, `Last backup failed: ${s.backup_error}`) : null,
          h("p", { class: "muted small" }, "To restore: quit Dielify (tray icon > Quit), then run dielify-cli backup restore \"<backup file>\".")]
        : setting("Backups", "Off",
            h("button", { class: "primary", onclick: () => saveSettings({ backup_folder: s.backup_suggested }, "Backups on") },
              `Turn on (${s.backup_suggested})`),
            app ? h("button", { onclick: async () => {
              const dir = await app.pick_folder();
              if (dir) saveSettings({ backup_folder: dir }, "Backups on");
            } }, "Choose folder…") : null));

    const about = h("div", { class: "panel" }, h("h2", {}, "About"), setting("Version", `Dielify ${s.version}`),
      setting("Data folder", s.data_folder), setting("Log file", s.log_file));
    const dielifyUpdates = h("div", { class: "panel" }, h("h2", {}, "Dielify"), await updateSetting(setting));
    await refreshRatings();
    const sections = [
      ["Playback", [playbackPanel()]],
      ["Music & YouTube", [youtube, music]],
      ["Audiobooks", [audiobooks]],
      ["People & phones", [peoplePanel(s), phones, tvsPanel()]],
      ["Your taste", [ratingsPanel(), tastePanel(), await newReleasesPanel()]],
      ["This PC", [windows, backups, about]],
      ["Maintenance", [dielifyUpdates, ...maintenancePanels(setting)]],
    ];
    // each kids account has its own tab with all of their controls (Josh, 10 Nov)
    for (const p of (s.people || []).filter((x) => x.role === "child")) sections.push([p.name, await kidTab(p.name)]);
    const body = h("div", {});
    const tabs = h("div", { class: "tabs settings-tabs" });
    const pick = (i) => {
      settingsTab = sections[i][0];
      tabs.querySelectorAll("button").forEach((b, k) => b.classList.toggle("active", k === i));
      body.replaceChildren(...sections[i][1].filter(Boolean));
    };
    tabs.replaceChildren(...sections.map(([label], i) => h("button", { onclick: () => pick(i) }, label)));
    show(h("h1", {}, "Settings"), tabs, body);
    const start = typeof settingsTab === "string" ? sections.findIndex(([label]) => label === settingsTab) : settingsTab;
    pick(Math.max(0, Math.min(start, sections.length - 1)));
  } catch (e) { failed(e); }
}

// --- Maintenance (Josh, 29 Nov): YouTube parts that update themselves, and how the PC side is doing ---
// deps.py keeps yt-dlp, its challenge solver, ytmusicapi and Deno current without a new Dielify build.
function maintenancePanels(setting) {
  const parts = h("div", { class: "panel" }, h("h2", {}, "YouTube parts"), h("p", { class: "muted" }, "Loading…"));
  const health = h("div", { class: "panel" }, h("h2", {}, "Health"), h("p", { class: "muted" }, "Loading…"));
  const when = (t) => (t ? new Date(t * 1000).toLocaleString() : "never");
  const age = (t) => {
    const hrs = (Date.now() / 1000 - t) / 3600;
    return hrs < 1 ? "released less than an hour ago" : hrs < 48 ? `released ${Math.round(hrs)} hours ago`
      : `released ${Math.round(hrs / 24)} days ago`;
  };
  const act = async (path, opts, msg) => {
    try { await api(path, opts); if (msg) toast(msg); } catch (e) { toast(e.message, 7000); }
    load();
  };
  let timer = null;
  const paint = (m) => {
    const d = m.deps;
    const busy = d.working || d.checking;
    const test = d.last_test;
    const upd = d.last_update;
    const anyNewer = d.items.some((i) => i.newer);
    parts.replaceChildren(...[h("h2", {}, "YouTube parts"),
      h("p", { class: "muted small" }, "These follow YouTube's changes, so Dielify keeps them up to date by itself: it "
        + "downloads a new version from PyPI, checks its fingerprint, tests it on your sign-in, and only uses it if "
        + "YouTube works. Updates are taken once they're a day old (3 hours while YouTube is broken)."),
      d.broken_since ? h("p", { class: "warn" }, `YouTube changed something on ${when(d.broken_since)}: songs that aren't `
        + "downloaded can't play and downloads are on hold. Dielify is looking for a fix by itself.") : null,
      d.note ? h("p", { class: "warn" }, d.note) : null,
      d.restart_needed ? h("p", { class: "warn" }, "New versions passed the test and are used from Dielify's next start "
        + "(something was still downloading). Restart Dielify below to use them now.") : null,
      busy ? h("p", { class: "ok" }, `${d.working || "Checking for new versions"}…`) : null,
      ...d.items.map((i) => setting(i.label,
        h("span", {}, i.running || "not found", h("span", { class: "muted small" }, i.source === "downloaded" ? " (updated by Dielify)" : " (built in)"),
          i.newer ? h("span", { class: "badge", style: "margin-left:8px" }, `${i.latest} available`) : null,
          i.newer && i.latest_uploaded ? h("div", { class: "muted small" }, `${i.latest}: ${age(i.latest_uploaded)}`) : null))),
      setting("Update by itself", d.auto ? "On: checks every day (every hour while YouTube is broken)" : "Off: only when you press Update now",
        h("input", { type: "checkbox", checked: d.auto, onchange: (e) => act("/api/desktop/maintenance",
          { method: "PUT", body: { auto: e.target.checked } }, e.target.checked ? "Dielify will keep them up to date" : "Automatic updates off") })),
      setting("Last check", d.checked_at ? when(d.checked_at) : "Not yet", d.error ? h("div", { class: "warn small" }, d.error) : null),
      upd ? setting("Last update", h("span", { class: upd.ok ? "ok" : "warn" }, upd.text), h("div", { class: "muted small" }, when(upd.at))) : null,
      test ? setting("Last YouTube test", h("span", {},
        h("span", { class: test.ok ? "ok" : "warn" }, test.ok ? "Works" : (test.detail || "Failed")),
        h("div", { class: "muted small" }, `${when(test.at)} · ${test.of || ""}`),
        ...(test.checks || []).map((c) => h("div", { class: "small " + (c.ok ? "muted" : "warn") }, `${c.name}: ${c.detail}`)))) : null,
      h("div", { class: "row", style: "margin-top:12px;flex-wrap:wrap" },
        h("button", { disabled: busy, onclick: () => act("/api/desktop/maintenance/check", { method: "POST" }) }, "Check now"),
        h("button", { class: anyNewer ? "primary" : "", disabled: busy, onclick: () => act("/api/desktop/maintenance/update",
          { method: "POST", body: {} }, "Downloading and testing…") }, "Update now"),
        h("button", { disabled: busy, onclick: () => act("/api/desktop/maintenance/test", { method: "POST" }, "Testing YouTube…") }, "Test YouTube now"),
        d.has_previous ? h("button", { disabled: busy, onclick: () => {
          if (confirm("Go back to the versions used before? Dielify tests them first.")) act("/api/desktop/maintenance/back", { method: "POST", body: { builtin: false } });
        } }, "Go back") : null,
        d.using_downloaded ? h("button", { disabled: busy, onclick: () => {
          if (confirm("Use the versions built into this Dielify again?")) act("/api/desktop/maintenance/back", { method: "POST", body: { builtin: true } });
        } }, "Use built-in versions") : null)].filter(Boolean));

    const q = m.queue;
    const app = desktopApp();
    const held = q.held.map((x) => x.reason).filter((v, i, a) => a.indexOf(v) === i);
    health.replaceChildren(h("h2", {}, "Health"),
      setting("Downloads", h("span", {},
        h("span", { class: q.running ? "ok" : "warn" }, q.running ? "Running" : "Stopped (Dielify starts it again within a minute)"),
        ` · ${q.waiting} waiting${q.downloading ? ` · ${q.downloading} downloading` : ""}`,
        ...held.map((r) => h("div", { class: "warn small" }, r)))),
      setting("Failed downloads", String(q.failed), q.failed ? h("button", { onclick: async () => {
        try { const r = await api("/api/desktop/maintenance/retry-failed", { method: "POST" }); toast(`${r.requeued} songs back in the queue`); } catch (e) { toast(e.message, 6000); }
        load();
      } }, "Try them again") : null),
      setting("YouTube sign-in", m.youtube_signed_in ? h("span", { class: "ok" }, "Saved on this PC") : h("span", { class: "warn" }, "Not signed in")),
      setting("YouTube Music Premium", m.premium === null ? "Not known yet" : m.premium ? h("span", { class: "ok" }, "Yes: full quality") : h("span", { class: "warn" }, "Not offered: standard quality")),
      setting("Music drive", m.disk ? `${m.disk.free_gb} GB free of ${m.disk.total_gb} GB` : "Can't read it",
        m.disk && m.disk.free_gb < 10 ? h("div", { class: "warn small" }, "Almost full: downloads will fail") : null),
      setting("Logs", `${m.logs.mb} MB`, app ? h("button", { onclick: () => app.open_logs() }, "Open folder") : null),
      setting("Running since", when(m.started_at),
        app ? h("button", { onclick: async () => {
          if (!confirm("Restart Dielify? Phones lose the connection for a few seconds.")) return;
          await app.restart_app();
        } }, "Restart Dielify") : null));
    clearTimeout(timer);
    if (busy && document.body.contains(parts)) timer = setTimeout(load, 2000);
  };
  const load = async () => {
    try { paint(await api("/api/desktop/maintenance")); } catch (e) {
      parts.replaceChildren(h("h2", {}, "YouTube parts"), h("p", { class: "warn" }, e.message));
    }
  };
  load();
  return [parts, health];
}

// --- updates ----------------------------------------------------------------------------------
function showUpdatePill(u) {
  const pill = $("update-pill");
  pill.hidden = !(u && u.available && !u.installing);
  if (u && u.latest) pill.textContent = `Update ${u.latest}`;
}

async function updateSetting(setting) {
  const u = await api("/api/desktop/update").catch(() => null);
  if (!u) return null;
  showUpdatePill(u);
  const checked = u.checked_at ? ` (checked ${new Date(u.checked_at * 1000).toLocaleString()})` : "";
  let text;
  if (!u.configured) text = h("span", { class: "muted" }, "Updates aren't set up yet.");
  else if (u.installing) text = "Installing the update… Dielify will close and reopen.";
  else if (u.available) text = h("span", { class: "ok" }, `Dielify ${u.latest} is available`,
    u.size ? ` (${Math.round(u.size / 1e6)} MB)` : "", u.notes ? h("div", { class: "muted small" }, u.notes) : null);
  else if (u.error) text = h("span", { class: "muted" }, u.error);
  else if (u.latest) text = `Up to date${checked}`;
  else text = "Not checked yet";
  const check = h("button", { disabled: !u.configured || u.installing, onclick: async (e) => {
    e.target.disabled = true; e.target.textContent = "Checking…";
    await api("/api/desktop/update/check", { method: "POST" }).catch((err) => toast(err.message, 6000));
    viewSettings();
  } }, "Check for updates");
  const install = u.available && !u.installing ? h("button", { class: "primary", onclick: async (e) => {
    if (!confirm(`Install Dielify ${u.latest}? Dielify closes, updates and opens again. Phones lose the connection for a minute.`)) return;
    e.target.disabled = true; e.target.textContent = "Downloading…";
    try {
      await api("/api/desktop/update/install", { method: "POST" });
      show(h("div", { class: "panel" }, h("h2", {}, "Installing the update"),
        h("p", {}, "Dielify will close now and open again in a minute.")));
    } catch (err) { toast(err.message, 8000); viewSettings(); }
  } }, "Install update") : null;
  return setting("Updates", text, check, install);
}

// People sharing this PC's music: you (parent) and kids accounts. A kids account uses this
// PC's music folder and YouTube sign-in behind the scenes, has its own library, and never
// sees your YouTube (home feed, charts, your playlists).
// TVs: the PC installs Dielify's updates on them (tvupdate.py): a kids profile on Josh's TV stops it
// installing them itself. Needs the TV's USB debugging on and the Android tools (adb) on this PC.
function tvsPanel() {
  const box = h("div", { class: "panel" }, h("h2", {}, "TVs"), h("p", { class: "muted" }, "Loading…"));
  const when = (t) => (t ? new Date(t * 1000).toLocaleString() : "never");
  const paint = (r) => box.replaceChildren(h("h2", {}, "TVs"),
    h("p", { class: "muted" }, "This PC installs Dielify's updates on your TVs by itself (a few minutes after it updates, then every "
      + "6 hours; not while a TV is playing). The TV needs USB debugging on: Settings > System > Developer options."),
    ...(r.adb ? [] : [h("p", { class: "warn" }, "The Android tools (adb) aren't on this PC, so it can't update TVs.")]),
    ...(r.tvs.length ? r.tvs.map((tv) => h("div", { class: "setting" },
      h("div", { class: "label" }, tv.name),
      h("div", { class: "value" }, `${tv.address} · seen ${when(tv.last_seen)}`,
        h("div", { class: "small muted" }, tv.result ? `${tv.result} (${when(tv.checked)})` : "Not checked yet")),
      h("button", { class: "link", onclick: async () => {
        if (!confirm(`Forget ${tv.name}? The PC stops updating it (it's remembered again when it next connects).`)) return;
        await api(`/api/desktop/tvs/${encodeURIComponent(tv.address)}`, { method: "DELETE" }); load();
      } }, "Forget")))
      : [h("p", { class: "muted" }, "No TVs yet. Open Dielify on a TV, then press Add a TV below.")]),
    h("div", { class: "row", style: "margin-top:10px" },
      h("button", { onclick: () => addTv() }, icon("tv", "ico lead"), "Add a TV"),
      r.tvs.length ? h("button", { onclick: async (e) => {
        e.target.disabled = true; e.target.textContent = "Updating…";
        try { paint(await api("/api/desktop/tvs/update", { method: "POST" })); } catch (err) { toast(err.message, 6000); load(); }
      } }, "Update TVs now") : null,
      r.app_version ? h("span", { class: "muted small" }, `This PC carries the TV app ${r.app_version}`) : null));
  const load = () => api("/api/desktop/tvs").then(paint).catch((e) => box.replaceChildren(h("h2", {}, "TVs"), h("p", { class: "warn" }, e.message)));
  load();
  return box;
}

function peoplePanel(s) {
  const people = s.people || [];
  const songs = (n) => `${n.toLocaleString()} song${n === 1 ? "" : "s"}`;
  return h("div", { class: "panel" }, h("h2", {}, "People"),
    h("p", { class: "muted small" }, "Everyone here shares this PC's music files. Each person has their own library, play history, likes and playlists."),
    people.map((p) => h("div", { class: "setting" },
      h("div", { class: "label" }, icon("person", "ico lead"), p.name),
      h("div", { class: "value" }, p.role === "child" ? `Kids account · ${songs(p.tracks)}` : `Parent · ${songs(p.tracks)}`,
        p.waiting ? h("div", { class: "warn small" }, `${p.waiting} download${p.waiting === 1 ? "" : "s"} waiting for your OK (Downloads)`) : null,
        p.role === "child" ? h("div", { class: "small muted" },
          `Uses ${p.store}'s music folder and YouTube sign-in. Phone login: ${p.logins.join(", ") || "none"}`) : null),
      p.role === "child" ? [
        h("button", { class: "primary", onclick: () => { settingsTab = p.name; viewSettings(); } }, `${p.name}'s controls`),
        h("button", { onclick: async () => {
          const login = p.logins[0];
          if (!login) return toast("No phone login for this account", 5000);
          if (!confirm(`Make a new password for ${p.name}? The old one stops working.`)) return;
          showPassword(await api(`/api/desktop/phone-users/${encodeURIComponent(login)}/password`, { method: "POST" }));
        } }, "New password"),
        h("button", { onclick: async () => {
          if (!confirm(`Remove ${p.name}'s account? Their phone is signed out and their library, history and playlists are deleted. Music files stay on this PC.`)) return;
          try { await api(`/api/desktop/people/${encodeURIComponent(p.name)}`, { method: "DELETE" }); toast(`Removed ${p.name}`); }
          catch (e) { toast(e.message, 6000); }
          viewSettings();
        } }, "Remove")] : null)),
    h("div", { class: "row", style: "margin-top:10px" }, h("button", { onclick: addChild }, icon("add", "ico lead"), "Add a kids account")));
}
// A kids account's controls: its own tab in Settings (PC only). Every change saves at once.
function viewKidControls(name) { settingsTab = name; viewSettings(); }
async function kidTab(name) {
  let c;
  try { c = await api(`/api/desktop/people/${encodeURIComponent(name)}/controls`); }
  catch (e) { return [h("div", { class: "panel" }, h("p", { class: "warn" }, e.message))]; }
  const save = async (changes, msg) => {
    try { c = await api(`/api/desktop/people/${encodeURIComponent(name)}/controls`, { method: "PUT", body: { ...c, ...changes } });
      if (msg) toast(msg); }
    catch (e) { toast(e.message, 6000); }
    const keep = main.scrollTop;  // stay where you were on the page
    settingsTab = name;
    await viewSettings();
    main.scrollTop = keep;
  };
  const row = (label, help, ...controls) => h("div", { class: "setting" },
    h("div", { class: "label" }, label), h("div", { class: "value" }, help ? h("span", { class: "small muted" }, help) : ""), ...controls);
  const check = (key, label, help) => row(label, help, h("input", { type: "checkbox", checked: c[key],
    onchange: (e) => save({ [key]: e.target.checked }, `${label}: ${e.target.checked ? "on" : "off"}`) }));
  const select = (key, options) => h("select", { onchange: (e) => save({ [key]: e.target.value }) },
    Object.entries(options).map(([v, l]) => h("option", { value: v, selected: v === c[key] }, l)));
  const list = (key, label, help, placeholder) => {
    const input = h("input", { type: "text", placeholder, style: "max-width:240px" });
    const add = () => { const v = input.value.trim(); if (v) save({ [key]: [...c[key], v] }, `Added “${v}”`); };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") add(); });
    return h("div", { class: "setting" }, h("div", { class: "label" }, label),
      h("div", { class: "value" }, h("div", { class: "small muted" }, help),
        h("div", { class: "chips" }, c[key].map((v, i) => h("span", { class: "chip" }, v,
          h("button", { class: "link", title: "Remove", onclick: () => save({ [key]: c[key].filter((_, j) => j !== i) }) }, " ✕"))))),
      input, h("button", { onclick: add }, "Add"));
  };

  const content = h("div", { class: "panel" }, h("h2", {}, "Songs"),
    row("Allow explicit songs", `YouTube Music marks explicit songs. While this is off, songs without a mark are checked before ${name} gets them.`,
      h("input", { type: "checkbox", checked: c.explicit === "allow",
        onchange: (e) => save({ explicit: e.target.checked ? "allow" : "block" }, `Explicit songs: ${e.target.checked ? "allowed" : "not allowed"}`) })),
    c.explicit === "block" ? check("clean_versions", "Offer clean versions", `When a song is explicit, give ${name} the clean version if YouTube has one`) : null,
    check("lyrics_check", "Check words", "Also block songs whose title uses strong language (a built-in list, plus your words below)"),
    c.lyrics_check ? list("extra_words", "Your words", "Extra words to block", "a word") : null,
    list("blocked_artists", "Blocked artists", `${name} never gets these artists`, "artist name"),
    c.blocked_songs.length ? h("div", { class: "setting" }, h("div", { class: "label" }, "Blocked songs"),
      h("div", { class: "value" }, h("div", { class: "chips" }, c.blocked_songs.map((b, i) => h("span", { class: "chip" }, b.title || b.id,
        h("button", { class: "link", onclick: () => save({ blocked_songs: c.blocked_songs.filter((_, j) => j !== i) }) }, " ✕")))))) : null);

  const getting = h("div", { class: "panel" }, h("h2", {}, "Getting music"),
    row("New downloads", null, select("downloads", { auto: "Download straight away", approve: "Wait for my OK (Downloads page)" })),
    row("Download limit", "New songs per day (0 = none)", h("input", { type: "number", min: 0, max: 1000, value: c.daily_limit, style: "width:90px",
      onchange: (e) => save({ daily_limit: Math.max(0, Math.min(1000, Number(e.target.value) || 0)) }, "Limit saved") })),
    check("youtube_search", "YouTube search", `Off: ${name} only gets the household's songs and your picks`),
    check("discovery_play", "Never-ending discovery", `New songs like the ones ${name} plays (filtered like everything else)`));

  const time = (key) => h("input", { type: "time", value: c[key], onchange: (e) => save({ [key]: e.target.value }, "Quiet hours saved") });
  const when = h("div", { class: "panel" }, h("h2", {}, "Listening"),
    check("quiet_hours", "Quiet hours", `No music for ${name} at these times, in Dielify and in other music apps (songs saved on the phone still play)`),
    c.quiet_hours ? row("From", null, time("quiet_from"), h("span", { class: "muted" }, " to "), time("quiet_to")) : null,
    check("blend", "Blend", `${name} may make a weekly Blend playlist with someone in the household (filtered for them)`),
    check("jam", "Jams", `${name} may join a Jam (every song in it then has to pass these controls)`),
    check("parent_sees_stats", `You can see ${name}'s stats`, "Top songs and listening time, on this PC"),
    c.parent_sees_stats ? h("div", { class: "row" }, h("button", { onclick: () => viewStats("month", name) }, `See ${name}'s stats`)) : null);

  // Picked for her: a shelf on her Discover page
  const results = h("div", {});
  const q = h("input", { type: "search", placeholder: "Search YouTube Music: an album, artist or playlist", style: "max-width:360px" });
  const kind = h("select", {}, [["album", "Albums"], ["artist", "Artists"], ["playlist", "Playlists"], ["song", "Songs"]].map(([v, l]) => h("option", { value: v }, l)));
  const find = async () => {
    if (!q.value.trim()) return;
    results.replaceChildren(h("p", { class: "muted" }, "Searching…"));
    try {
      const { items } = await api(`/api/yt/search?type=${kind.value}&limit=12&q=${encodeURIComponent(q.value.trim())}`);
      const picked = new Set(c.picks.map((x) => x.id));
      results.replaceChildren(...items.map((it) => h("div", { class: "job" },
        h("div", {}, h("div", {}, it.title, it.explicit ? h("span", { class: "warn small" }, " · explicit") : null),
          h("div", { class: "muted small" }, (it.artists || []).join(", ") || it.subtitle || "")),
        picked.has(it.id) ? h("span", { class: "muted small" }, "Picked")
          : h("button", { onclick: () => save({ picks: [...c.picks, it] }, `Picked “${it.title}” for ${name}`) }, "Pick"))));
    } catch (e) { results.replaceChildren(h("p", { class: "warn" }, e.message)); }
  };
  q.addEventListener("keydown", (e) => { if (e.key === "Enter") find(); });
  const picks = h("div", { class: "panel" }, h("h2", {}, `Picked for ${name}`),
    h("p", { class: "muted small" }, `These show at the top of ${name}'s Discover page. Explicit ones are still filtered out.`),
    c.picks.length ? c.picks.map((it, i) => h("div", { class: "job" },
      h("div", {}, h("div", {}, it.title), h("div", { class: "muted small" }, `${it.type} · ${(it.artists || []).join(", ") || it.subtitle || ""}`)),
      h("button", { onclick: () => save({ picks: c.picks.filter((_, j) => j !== i) }, "Removed") }, "Remove")))
      : h("p", { class: "muted" }, "Nothing picked yet."),
    h("div", { class: "row", style: "margin-top:10px" }, q, kind, h("button", { onclick: find }, "Search")), results);

  // Live radio: only the stations picked here
  const stationResults = h("div", {});
  const sq = h("input", { type: "search", placeholder: "Find a radio station by name", style: "max-width:360px" });
  const findStation = async () => {
    if (!sq.value.trim()) return;
    stationResults.replaceChildren(h("p", { class: "muted" }, "Searching…"));
    try {
      const { stations } = await api(`/api/radio/search?q=${encodeURIComponent(sq.value.trim())}`);
      stationResults.replaceChildren(...(stations.length ? stations.slice(0, 15).map((st) => h("div", { class: "job" },
        h("div", {}, h("div", {}, st.name), h("div", { class: "muted small" }, [st.tags.slice(0, 3).join(", "), st.country].filter(Boolean).join(" · "))),
        c.radio_stations.includes(st.id) ? h("span", { class: "muted small" }, "Picked")
          : h("button", { onclick: () => save({ radio_stations: [...c.radio_stations, st.id] }, `${name} can listen to ${st.name}`) }, "Allow")))
        : [h("p", { class: "muted" }, "No stations found.")]));
    } catch (e) { stationResults.replaceChildren(h("p", { class: "warn" }, e.message)); }
  };
  sq.addEventListener("keydown", (e) => { if (e.key === "Enter") findStation(); });
  const pickedStations = await Promise.all(c.radio_stations.map((id) => api(`/api/radio/stations/${id}`).catch(() => ({ id, name: "A station" }))));
  const radioPanel = h("div", { class: "panel" }, h("h2", {}, "Radio"),
    h("p", { class: "muted small" }, `${name} can only listen to the stations you allow here (none = no radio), never in quiet hours.`),
    pickedStations.length ? pickedStations.map((st) => h("div", { class: "job" }, h("div", {}, st.name),
      h("button", { onclick: () => save({ radio_stations: c.radio_stations.filter((x) => x !== st.id) }, "Removed") }, "Remove")))
      : h("p", { class: "muted" }, "No stations allowed yet."),
    h("div", { class: "row", style: "margin-top:10px" }, sq, h("button", { onclick: findStation }, "Search")), stationResults);

  const intro = h("div", { class: "panel" }, h("h2", {}, `${name}'s controls`),
    h("p", { class: "muted" }, `${name} uses this PC's music and your YouTube sign-in behind the scenes, but never sees your YouTube. `
      + "Everything they get goes through these controls. Changes apply at once."));
  return [intro, content, getting, when, picks, radioPanel];
}

async function addChild() {
  const name = prompt("Name for the kids account (letters and numbers, e.g. emma). It's also the name they sign in with on their phone:");
  if (!name) return;
  try { showPassword(await api("/api/desktop/people", { method: "POST", body: { name: name.trim() } })); }
  catch (e) { toast(e.message, 6000); }
}

async function addProfile() {
  const name = prompt("Name for the new profile (letters and numbers, e.g. emma):");
  if (!name) return;
  try { await api("/api/desktop/profiles", { method: "POST", body: { name: name.trim() } }); toast(`Switched to ${name}`); }
  catch (e) { toast(e.message, 6000); }
  viewSettings();
}
async function addPhoneUser() {
  const name = prompt("Name for this phone login (e.g. josh):", status.active_profile);
  if (!name) return;
  try { showPassword(await api("/api/desktop/phone-users", { method: "POST", body: { name: name.trim() } })); }
  catch (e) { toast(e.message, 6000); }
}
// A TV shows a code (and a QR code for phones): type it here to sign the TV in (pair_api.py).
async function addTv(code) {
  code = code || prompt("The code on the TV (e.g. KDW7-RT3P):");
  if (!code) return;
  let info;
  try { info = await api(`/api/pair/${encodeURIComponent(code.trim())}`); } catch (e) { return toast(e.message, 6000); }
  const pick = h("select", {}, info.people.map((p) => h("option", { value: p.name, disabled: !p.can_sign_in,
    selected: p.name === info.suggested }, `${p.name}${p.role === "child" ? " (kids account)" : ""}${p.can_sign_in ? "" : " (no phone login yet)"}`)));
  show(h("h1", {}, "Sign in a TV"), h("div", { class: "panel" },
    h("p", {}, "Only allow a TV you can see showing this code."),
    h("div", { class: "setting" }, h("div", { class: "label" }, "TV"), h("div", { class: "value" }, info.device_name)),
    h("div", { class: "setting" }, h("div", { class: "label" }, "Its address"), h("div", { class: "value" }, info.address)),
    h("div", { class: "setting" }, h("div", { class: "label" }, "Code"), h("div", { class: "value" }, info.code)),
    h("div", { class: "setting" }, h("div", { class: "label" }, "Whose music it plays"), h("div", { class: "value" }, pick)),
    h("div", { class: "row", style: "margin-top:12px" },
      h("button", { class: "primary", onclick: async () => {
        try {
          const r = await api(`/api/pair/${encodeURIComponent(info.code)}/approve`, { method: "POST", body: { person: pick.value } });
          toast(`${r.device_name} is signed in for ${r.person}`);
          viewSettings();
        } catch (e) { toast(e.message, 6000); }
      } }, "Allow"),
      h("button", { onclick: async () => {
        await api(`/api/pair/${encodeURIComponent(info.code)}/refuse`, { method: "POST" }).catch(() => {});
        viewSettings();
      } }, "Don't allow"))));
}
function showPassword(login) {
  show(h("h1", {}, "Phone login"), h("div", { class: "panel" },
    h("p", {}, "Type these into the phone app now. The password is shown only this once."),
    (status.addresses || []).map((a) => h("div", { class: "setting" },
      h("div", { class: "label" }, /^http:\/\/100\./.test(a) ? "PC address away from home (Tailscale)" : "PC address on home Wi-Fi"),
      h("div", { class: "value" }, a))),
    h("div", { class: "setting" }, h("div", { class: "label" }, "Phone login name"), h("div", { class: "value secret" }, login.name)),
    h("div", { class: "setting" }, h("div", { class: "label" }, "Password"), h("div", { class: "value secret" }, login.password)),
    h("div", { class: "row", style: "margin-top:12px" }, h("button", { class: "primary", onclick: viewSettings }, "Done"))));
}

// --- player ------------------------------------------------------------------------------------
// Like Spotify Connect: the player bar shows and controls the *active* device, which may be
// this PC or a phone. Songs started here play on the active device; the device button in the
// bar moves the music between devices.
// Two audio elements: the next song loads in the spare one near the end of this one, so it
// starts without a gap (gapless albums, no loading pause). `audio` is the one playing.
const audios = [$("audio"), new Audio()];
audios[1].preload = "auto";
let audio = audios[0];
const onAudio = (ev, fn) => audios.forEach((a) => a.addEventListener(ev, (e) => { if (e.target === audio) fn(e); }));
[["btn-prev", "prev"], ["btn-play", "play"], ["btn-next", "next"], ["btn-devices", "devices"], ["btn-more", "more"]]
  .forEach(([id, name]) => $(id).replaceChildren(icon(name)));
$("btn-addpl").replaceChildren(icon("playlistAdd"), "Add to a playlist");
$("btn-eq").replaceChildren(icon("equalizer"), "Equaliser");
$("btn-np").replaceChildren(icon("expand"), "Now playing");
$("btn-bookmark").replaceChildren(icon("bookmark"), "Bookmark this place");
$("btn-bookmark").addEventListener("click", () => { if (isBook()) addBookmark(player.current.book_id, bookPos()); });
$("btn-saveair").replaceChildren(icon("download"), "Save the song on air");
$("btn-video").replaceChildren(icon("video"), "Watch the video");
$("btn-video").addEventListener("click", () => watchSongVideo(playingSong()));
$("btn-saveair").addEventListener("click", () => saveOnAir());
document.querySelector(".vol-ico").replaceChildren(icon("volume"));
$("side-new").replaceChildren(icon("add"));
$("side-new").addEventListener("click", () => newPlaylist([]));
// "More" in the player bar: add to playlist, sleep timer, equaliser, Now playing
$("btn-more").addEventListener("click", (e) => { e.stopPropagation(); $("btn-bookmark").hidden = !isBook(); $("btn-saveair").hidden = !isStation(); $("btn-video").hidden = !playingSong() || isStation() || isEpisode(); $("more-menu").hidden = !$("more-menu").hidden; });
$("more-menu").addEventListener("click", () => setTimeout(() => { $("more-menu").hidden = true; }));
document.addEventListener("mousedown", (e) => { if (!$("more-menu").contains(e.target) && e.target !== $("btn-more") && !$("btn-more").contains(e.target)) $("more-menu").hidden = true; });
$("btn-eq").addEventListener("click", () => { settingsTab = 0; go("settings"); });
$("btn-np").addEventListener("click", () => openNowPlaying());
$("np-cover").addEventListener("click", () => openNowPlaying());
document.querySelector(".np-text").addEventListener("click", () => openNowPlaying());
// sliders show how far along they are
function fill(el) { el.style.setProperty("--fill", `${(el.value - el.min) / (el.max - el.min) * 100}%`); }
["seek", "volume"].forEach((id) => { $(id).addEventListener("input", () => fill($(id))); fill($(id)); });
const player = { list: [], index: -1, current: null, counted: false, endless: false, fetching: false };
// Shuffle and repeat (Josh, 29 Nov: they belong in the player bar). Remembered on this PC.
// unshuffled = the list in its own order while shuffle is on, so turning it off goes back to it.
player.shuffle = false; player.repeat = "off"; player.unshuffled = null;
try {
  player.shuffle = localStorage.getItem("shuffle") === "1";
  player.repeat = ["all", "one"].includes(localStorage.getItem("repeat")) ? localStorage.getItem("repeat") : "off";
} catch { /* fine: off */ }
player.vol = 0.8;  // the volume slider; the element's volume also has levelling and fades in it

const remote = { ws: null, you: null, active: null, devices: [], at: 0, retry: 1000, timer: null, picker: null };
// The active device, if it's another one and in use (playing, or paused under 10 minutes ago).
const elsewhere = () => {
  if (!remote.active || remote.active === remote.you) return null;
  const d = remote.devices.find((x) => x.device === remote.active);
  if (!d) return null;
  const idle = (d.idle_s || 0) + (d.state && d.state.playing ? 0 : (Date.now() - remote.at) / 1000);
  return idle < 600 ? d : null;
};

function playList(list, index) {
  const d = elsewhere();
  if (d && list.some((t) => t.kind === "book")) toast(`Audiobooks play on this PC for now (not yet on ${d.name})`);
  else if (d) {
    const first = list[index] || {};  // an episode starts where you stopped it, on that device too
    const at = first.kind === "episode" ? Math.round((first.position_s || 0) * 1000) : 0;
    remoteSend({ type: "command", to: d.device, command: { action: "load", queue: list.map(songOut), index, position_ms: at, playing: true } });
    return;
  }
  player.endless = false; player.radio = null;
  // the song picked plays first, the rest in a random order (never audiobooks: their parts and a series go in order)
  if (player.shuffle && list.length > 1 && !list.some((t) => t.kind === "book")) {
    player.unshuffled = list;
    list = [list[index], ...shuffle(list.filter((_, i) => i !== index))];
    index = 0;
  } else player.unshuffled = null;
  player.list = list; playAt(index);
}
function setShuffle(on) {
  player.shuffle = on;
  try { localStorage.setItem("shuffle", on ? "1" : "0"); } catch { /* fine */ }
  if (on && player.current && !player.jamHost && !player.list.some((t) => t.kind === "book")) {  // what's still to come plays in a random order
    player.unshuffled = player.list;
    player.list = [...player.list.slice(0, player.index + 1), ...shuffle(player.list.slice(player.index + 1))];
  } else if (!on && player.unshuffled && player.current) {  // back to the list's own order, from this song
    const at = player.unshuffled.indexOf(player.current);
    if (at >= 0) { player.list = player.unshuffled; player.index = at; }
    player.unshuffled = null;
  }
  forgetPreload(); sendState(true); upnext.sig = ""; renderUpnext(); paintModes();
}
function setRepeat(mode) {
  player.repeat = mode;
  try { localStorage.setItem("repeat", mode); } catch { /* fine */ }
  forgetPreload(); sendState(true); paintModes();
}
// The spare audio element may hold a song that's no longer next.
function forgetPreload() {
  const spare = audios.find((a) => a !== audio);
  if (spare.dataset.key) { spare.removeAttribute("src"); spare.dataset.key = ""; spare.load(); }
}
// Shuffle / repeat buttons show this PC's modes, or the active device's while it plays elsewhere.
function paintModes() {
  const d = elsewhere();
  const st = d ? (d.state || {}) : null;
  const sh = st ? !!st.shuffle : player.shuffle;
  const rp = st ? (st.repeat || "off") : player.repeat;
  const b = $("btn-shuffle"), r = $("btn-repeat");
  b.classList.toggle("on", sh); b.setAttribute("aria-pressed", String(sh));
  b.title = sh ? "Shuffle: on" : "Shuffle: off";
  r.classList.toggle("on", rp !== "off"); r.setAttribute("aria-pressed", String(rp !== "off"));
  r.title = { off: "Repeat: off", all: "Repeat: the whole list", one: "Repeat: this song" }[rp];
  r.replaceChildren(icon(rp === "one" ? "repeatOne" : "repeat"));
}
const NEXT_REPEAT = { off: "all", all: "one", one: "off" };
$("btn-shuffle").replaceChildren(icon("shuffle"));
$("btn-shuffle").addEventListener("click", () => {
  const d = elsewhere();
  if (d) return control({ action: "shuffle", on: !(d.state && d.state.shuffle) });
  setShuffle(!player.shuffle);
  toast(player.shuffle ? "Shuffle on" : "Shuffle off");
});
$("btn-repeat").addEventListener("click", () => {
  const d = elsewhere();
  if (d) return control({ action: "repeat", mode: NEXT_REPEAT[(d.state && d.state.repeat) || "off"] });
  setRepeat(NEXT_REPEAT[player.repeat]);
  toast({ off: "Repeat off", all: "Repeating the whole list", one: "Repeating this song" }[player.repeat]);
});

// --- never-ending discovery play (explore.py) ----------------------------------------------------
async function endlessBatch(count) {
  const ids = player.list.map((t) => t.video_id).filter(Boolean);
  const heard = player.list.slice(0, player.index + 1).map((t) => t.video_id).filter(Boolean);
  const seeds = heard.length ? heard.slice(-20) : (player.current && player.current.video_id ? [player.current.video_id] : []);
  const r = player.radio  // radio: more like the last few songs heard (library songs welcome, nothing downloaded)
    ? await api("/api/radio", { method: "POST", body: { seeds: seeds.slice(-5), exclude: ids.slice(-2000), count } })
    : await api("/api/discover/endless", { method: "POST", body: { seeds, exclude: ids.slice(-2000), count } });
  return r.items.map(ytAsTrack);
}
// Song radio / artist radio: plays at once, then keeps going with songs like it.
async function startRadio(source, label, first = null) {
  try {
    toast(`Starting ${label}…`);
    const r = await api("/api/radio", { method: "POST", body: { ...source, count: 25 } });
    const list = [...(first ? [first] : []), ...r.items.map(ytAsTrack)];
    if (!list.length) return toast("Couldn't find songs for this radio right now");
    if (elsewhere()) return playList(list, 0);  // the other device plays this batch (it doesn't top up)
    player.list = list; player.endless = true; player.radio = label;
    playAt(0);
  } catch (e) { toast(e.message, 6000); }
}
async function startEndless() {
  try {
    toast("Finding new songs…");
    const keep = player.current && !elsewhere() ? [player.current] : [];
    player.list = keep; player.index = keep.length - 1;
    const more = await endlessBatch(10);
    if (!more.length) return toast("Couldn't find new songs right now");
    if (elsewhere()) return playList(more, 0);  // the other device plays this batch (it doesn't top up)
    player.list = [...keep, ...more]; player.endless = true; player.radio = null;
    playAt(keep.length);
  } catch (e) { toast(e.message); }
}
async function topUpEndless() {
  if (!player.endless || player.fetching || player.list.length - player.index > 3) return;
  player.fetching = true;
  try { player.list.push(...await endlessBatch(10)); } catch { /* try again at the next song */ }
  player.fetching = false;
}
// Play history: how long the current song was actually heard (seeking doesn't count).
let heard = 0, lastTick = null, startedAt = null;
function reportPlay() {
  const t = player.current;
  if (!t || startedAt === null || heard < 1) return;
  if (t.kind === "episode" || t.kind === "book" || t.kind === "station") return;  // podcasts, books, radio: no stats, history or recaps
  const play = { track_id: t.id || null, video_id: t.video_id || null, title: t.title,
    artist: t.artist || null, album: t.album || null, duration_s: Math.round(audio.duration) || null,
    played_s: Math.round(heard), started_at: startedAt,
    client_id: `pc-${Math.round(startedAt * 1000)}-${Math.random().toString(36).slice(2, 8)}` };
  startedAt = null; heard = 0;
  api("/api/plays", { method: "POST", body: { plays: [play] } }).catch(() => {});
}
window.addEventListener("beforeunload", reportPlay);

// --- volume: slider x levelling (leveller.py) x sleep-timer fade --------------------------------
let fade = 1;
const levelOn = () => { try { return localStorage.getItem("level") !== "off"; } catch { return true; } };
function levelFactor(t) {  // only turns loud songs down (an <audio> can't go above 100%)
  const g = t && typeof t.gain_db === "number" && levelOn() ? t.gain_db : 0;
  return Math.min(1, Math.pow(10, g / 20));
}
function applyVolume() {
  audio.volume = Math.max(0, Math.min(1, player.vol * levelFactor(player.current) * fade));
}
const keyOf = (t) => t && (t.book_id ? `bk-${t.book_id}-${t.part}` : t.id ? `tr-${t.id}` : t.video_id);

// --- equaliser: presets + bass + treble, on this PC only (Web Audio) ---------------------------
// The audio only goes through Web Audio once the equaliser is used (not Flat), so playback
// for everyone else is exactly as before. Boosts are matched by turning the whole signal
// down, so a boosted song can't distort.
const EQ_BANDS = [60, 230, 910, 3600, 14000];
const EQ_PRESETS = {
  flat: ["Flat", [0, 0, 0, 0, 0]], bass: ["Bass boost", [6, 4, 1, 0, 0]], treble: ["Treble boost", [0, 0, 0, 3, 6]],
  vocal: ["Vocal", [-2, -1, 4, 3, 0]], rock: ["Rock", [4, 2, -2, 2, 4]], pop: ["Pop", [-1, 2, 4, 2, -1]],
  hiphop: ["Hip-hop", [5, 3, 0, 1, 2]], electronic: ["Electronic", [4, 2, 0, 2, 4]], jazz: ["Jazz", [3, 1, -1, 1, 3]],
  classical: ["Classical", [3, 2, -1, 2, 3]], acoustic: ["Acoustic", [2, 1, 1, 2, 2]], late: ["Late night (quieter bass)", [-4, -2, 0, 0, -1]],
};
const eq = { ctx: null, bands: [], bass: null, treble: null, pre: null };
function eqSettings() {
  try { return { preset: "flat", bass: 0, treble: 0, ...JSON.parse(localStorage.getItem("eq") || "{}") }; }
  catch { return { preset: "flat", bass: 0, treble: 0 }; }
}
function saveEq(st) {
  try { localStorage.setItem("eq", JSON.stringify(st)); } catch { /* private mode: this session only */ }
  applyEq(st);
}
function buildEq() {
  const ctx = new AudioContext();
  const node = (type, freq) => { const f = ctx.createBiquadFilter(); f.type = type; f.frequency.value = freq; return f; };
  eq.bass = node("lowshelf", 120);
  eq.bands = EQ_BANDS.map((f) => { const b = node("peaking", f); b.Q.value = 1.0; return b; });
  eq.treble = node("highshelf", 8000);
  eq.pre = ctx.createGain();
  const chain = [eq.pre, eq.bass, ...eq.bands, eq.treble];
  chain.reduce((a, b) => (a.connect(b), b)).connect(ctx.destination);
  audios.forEach((a) => ctx.createMediaElementSource(a).connect(eq.pre));
  eq.ctx = ctx;
}
function applyEq(st = eqSettings()) {
  const gains = (EQ_PRESETS[st.preset] || EQ_PRESETS.flat)[1];
  const flat = gains.every((g) => g === 0) && !st.bass && !st.treble;
  if (!eq.ctx) { if (flat) return; buildEq(); }
  gains.forEach((g, i) => { eq.bands[i].gain.value = g; });
  eq.bass.gain.value = st.bass; eq.treble.gain.value = st.treble;
  const peak = Math.max(0, ...gains.map((g, i) => g + (i < 2 ? st.bass : 0) + (i > 2 ? st.treble : 0)));
  eq.pre.gain.value = Math.pow(10, -peak / 20);
  if (eq.ctx.state === "suspended") eq.ctx.resume().catch(() => {});
}
applyEq();
// Near the end of a song: load the next one in the spare element.
function preloadNext() {
  if (elsewhere() || !player.current || !audio.duration || audio.duration - audio.currentTime > 25) return;
  if (player.repeat === "one") return;
  const n = nextPlayable(player.index);
  const t = player.list[n];
  const spare = audios.find((a) => a !== audio);
  if (!t || spare.dataset.key === keyOf(t)) return;
  spare.dataset.key = keyOf(t);
  spare.src = media(t.stream_url);
  spare.load();
}

function playAt(i) {
  if (i >= 0 && i < player.list.length && banned(player.list[i])) {  // banned: never plays, wherever it is
    toast(`Skipped “${player.list[i].title}”: it's banned (Settings > Ratings)`);
    i = nextPlayable(i);
  }
  if (i < 0 || i >= player.list.length) return;
  reportPlay();
  saveEpisode(true);  // leaving an episode: keep the place
  saveBook(true);     // ... or a book
  let t = player.list[i];
  const prev = player.current;
  if (t.kind === "book" && !("start_at" in t) && t.resume_s > 5 && (!prev || prev.book_id !== t.book_id)) {
    // entering a book you'd started (Play series): at your place in it
    const j = player.list.findIndex((x) => x.book_id === t.book_id && t.resume_s >= x.offset_s && t.resume_s < x.offset_s + x.duration_s);
    if (j >= 0) { player.list[j].start_at = t.resume_s - player.list[j].offset_s; i = j; t = player.list[j]; }
  }
  shownChapter = null;
  player.index = i; player.current = t; player.counted = false;
  heard = 0; lastTick = null; startedAt = Date.now() / 1000;
  const spare = audios.find((a) => a !== audio);
  if (spare.dataset.key && spare.dataset.key === keyOf(t)) {  // already loaded: switch, no gap
    const old = audio;
    audio = spare;
    old.pause(); old.removeAttribute("src"); old.load(); delete old.dataset.key;
  } else {
    audio.src = media(t.stream_url);
    if (spare.dataset.key) { spare.removeAttribute("src"); spare.load(); delete spare.dataset.key; }
  }
  delete audio.dataset.key;
  applyVolume();
  if (t.kind === "episode" || t.kind === "book") {  // where you stopped (on any device), at your listening speed
    const at = t.kind === "book" ? (t.start_at || 0) : (t.position_s || 0);
    delete t.start_at;
    const el = audio;
    const place = () => {
      if (t.kind === "book" ? at > 0.5 : at > 5 && (!el.duration || at < el.duration - 10)) el.currentTime = at;
      el.playbackRate = podSpeed();
    };
    if (el.readyState >= 1) place(); else el.addEventListener("loadedmetadata", place, { once: true });  // preloaded: now
  } else audio.playbackRate = 1;
  // AbortError = another song was started before this one began (e.g. a double click, or
  // Next pressed quickly): the newer one plays, so it's not an error worth showing.
  audio.play().catch((e) => { if (e.name !== "AbortError") toast(e.name === "NotSupportedError" ? "Can't play this song: the PC couldn't send it. Try again in a moment." : `Can't play this song: ${e.message}`); });
  if (t.jamId) reportJamPlaying(i); else player.jamHost = false;  // something else started: not the Jam any more
  paintBar();
  topUpEndless();
}

// --- the player bar: what's playing on the active device ---------------------------------------
let seeking = false;
// The playing song's album / artist (Josh, 29 Nov: parity). Library songs open their own pages; others are
// looked up on YouTube Music.
function playingSong() {
  const d = elsewhere();
  if (d) {
    const st = d.state || {};
    const s = st.queue && st.index >= 0 ? st.queue[st.index] : null;
    return s && { id: s.track_id, video_id: s.video_id, title: s.title, artist: s.artist, album: s.album };
  }
  return player.current;
}
// Show the Library tab as the current one without drawing the Library list over the page we open.
function inLibraryTab() {
  view = "library";
  document.querySelectorAll(".side button[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === "library"));
}
async function libraryIds(song) {
  if (song.album_id || !song.id) return song;
  try { return { ...song, ...(await api(`/api/library/tracks/${song.id}`)) }; } catch { return song; }
}
async function goAlbum(song = playingSong()) {
  if (!song) return;
  closeNowPlaying();
  const s = await libraryIds(song);
  if (s.album_id) { inLibraryTab(); return viewAlbum(s.album_id); }
  if (s.album) try {  // the album may be in the library already
    const r = await api(`/api/library/search?q=${encodeURIComponent(s.album)}`);
    const mine = (r.albums || []).find((a) => a.name.toLowerCase() === s.album.toLowerCase());
    if (mine) { inLibraryTab(); return viewAlbum(mine.id); }
  } catch { /* look on YouTube */ }
  try {
    const q = [s.album || s.title, (s.artist || "").split(",")[0]].filter(Boolean).join(" ");
    const { items } = await api(`/api/yt/search?type=album&limit=5&q=${encodeURIComponent(q)}`);
    if (items.length) return viewCollection("album", items[0].id);
  } catch (e) { return toast(e.message, 6000); }
  toast("Couldn't find its album");
}
async function goArtist(song = playingSong()) {
  if (!song) return;
  closeNowPlaying();
  const s = await libraryIds(song);
  if (s.artist_id) { inLibraryTab(); return viewArtist(s.artist_id); }
  const name = (s.artist || "").split(",")[0].trim();
  try {  // the artist may be in the library already (a YouTube song by an artist you have)
    const r = await api(`/api/library/search?q=${encodeURIComponent(name)}`);
    const mine = (r.artists || []).find((a) => a.name.toLowerCase() === name.toLowerCase());
    if (mine) { inLibraryTab(); return viewArtist(mine.id); }
  } catch { /* look on YouTube */ }
  try {
    const { items } = await api(`/api/yt/search?type=artist&limit=3&q=${encodeURIComponent(name)}`);
    if (items.length) return viewYtArtist(items[0].id, items[0].title);
  } catch (e) { return toast(e.message, 6000); }
  toast("Couldn't find the artist");
}
$("np-title").addEventListener("click", () => goAlbum());
$("np-artist").addEventListener("click", () => goArtist());
$("np-title").title = "Go to the album"; $("np-artist").title = "Go to the artist";

function showSong(song) {  // song: {title, artist, album, cover (our cover url), thumb (YouTube picture)}
  $("np-title").textContent = song ? song.title : "Nothing playing";
  $("np-artist").textContent = song ? [song.artist, song.album].filter(Boolean).join(" · ") : "";
  const cover = $("np-cover");
  cover.hidden = !song || (!song.cover && !song.thumb);
  if (song && song.cover) cover.src = media(song.cover, 112);
  else if (song && song.thumb) cover.src = song.thumb;
}
function showTime(posS, durS, playing) {
  const live = isStation() || (elsewhere() && nowSong() && liveElsewhere());
  document.body.classList.toggle("live", !!live);
  if (live) { durS = 0; posS = 0; }
  const want = playing ? "pause" : "play";
  if ($("btn-play").dataset.icon !== want) { $("btn-play").replaceChildren(icon(want)); $("btn-play").dataset.icon = want; }
  $("btn-play").title = playing ? "Pause" : "Play";
  $("t-cur").textContent = dur(posS) || "0:00";
  $("t-dur").textContent = live ? "LIVE" : dur(durS) || "0:00";
  if (!seeking) $("seek").value = durS ? Math.round((posS / durS) * 1000) : 0;
  fill($("seek"));
  document.body.classList.toggle("paused", !playing);
}
function paintBar() {
  paintEpPills();
  const d = elsewhere();
  const strip = $("connect-strip");
  strip.hidden = !d;
  $("btn-devices").classList.toggle("on", !!d);
  if (d) {
    strip.textContent = `${d.kind === "pc" ? "💻" : d.kind === "tv" ? "📺" : "📱"} Playing on ${d.name}`;
    const st = d.state || {};
    const s = st.queue && st.index >= 0 ? st.queue[st.index] : null;
    showSong(s && { title: s.title, artist: s.artist, album: s.album,
      cover: s.track_id ? `/api/library/tracks/${s.track_id}/cover` : null, thumb: s.track_id ? null : s.thumbnail });
    showTime(nowPos(st) / 1000, (st.duration_ms || 0) / 1000, !!st.playing);
    if (document.activeElement !== $("volume")) $("volume").value = Math.round((st.volume ?? 1) * 100);
    document.querySelectorAll("tr[data-track]").forEach((r) => r.classList.toggle("playing", !!s && Number(r.dataset.track) === s.track_id));
    paintThumbs(); paintModes(); renderUpnext();
    systemMedia(s && { title: s.title, artist: s.artist, album: s.album,
      cover: s.track_id ? `/api/library/tracks/${s.track_id}/cover` : null, thumb: s.track_id ? null : s.thumbnail },
      !!st.playing, nowPos(st) / 1000, (st.duration_ms || 0) / 1000);
    paintEpisodeControls();
    return;
  }
  const t = player.current;
  showSong(t && { title: t.title, artist: t.artist, album: t.album, cover: t.cover_url, thumb: t.thumb });
  showTime(audio.currentTime, audio.duration || 0, !!t && !audio.paused);
  if (document.activeElement !== $("volume")) { $("volume").value = Math.round(player.vol * 100); fill($("volume")); }
  paintNowPlaying();
  document.querySelectorAll("tr[data-track]").forEach((r) => r.classList.toggle("playing", !!t && Number(r.dataset.track) === t.id));
  paintThumbs(); paintModes(); renderUpnext();
  systemMedia(t && { title: t.title, artist: t.artist, album: t.album, cover: t.cover_url, thumb: t.thumb },
    !!t && !audio.paused, audio.currentTime, audio.duration || 0);
  paintEpisodeControls();
  saveSession();
}

// --- Windows' media controls + the keyboard's media keys + headphone buttons (Josh, 29 Nov: parity) --------
// WebView2 hands navigator.mediaSession to Windows: the volume overlay shows the song and its buttons, and the
// play/pause/next/previous keys work even when Dielify isn't in front. It follows whichever device is playing.
const sys = { key: null, playing: null, last: 0 };
function systemMedia(song, playing, posS, durS) {
  if (!("mediaSession" in navigator)) return;
  const key = song ? `${song.title}|${song.artist}|${song.cover || song.thumb || ""}` : "";
  if (key !== sys.key) {
    sys.key = key;
    navigator.mediaSession.metadata = song ? new MediaMetadata({
      title: song.title || "", artist: song.artist || "", album: song.album || "",
      artwork: song.cover ? [{ src: new URL(media(song.cover, 512), location.href).href, sizes: "512x512", type: "image/jpeg" }]
        : song.thumb ? [{ src: song.thumb, sizes: "512x512" }] : [],
    }) : null;
    tray(song ? `${song.title}${song.artist ? " - " + song.artist : ""}` : "", playing);
  }
  if (playing !== sys.playing) { sys.playing = playing; tray(null, playing); }
  navigator.mediaSession.playbackState = song ? (playing ? "playing" : "paused") : "none";
  if (durS > 0 && Date.now() - sys.last > 1000) {
    sys.last = Date.now();
    try { navigator.mediaSession.setPositionState({ duration: durS, position: Math.min(posS, durS), playbackRate: 1 }); } catch { /* fine */ }
  }
}
function liveElsewhere() {
  const st = (elsewhere() || {}).state || {};
  const s = st.queue && st.index >= 0 ? st.queue[st.index] : null;
  return !!(s && s.radio);
}
function seekTo(s) {
  if (isStation()) return;
  const d = elsewhere();
  if (d) return control({ action: "seek", position_ms: Math.max(0, Math.round(s * 1000)) });
  if (player.current && audio.duration) audio.currentTime = Math.max(0, Math.min(s, audio.duration - 0.5));
}
const positionNow = () => { const d = elsewhere(); return d ? nowPos(d.state || {}) / 1000 : audio.currentTime; };
// What the tray menu, the keyboard and Windows' buttons ask for (desktop.py calls window.dielifyControl too).
window.dielifyControl = (action) => {
  const playing = elsewhere() ? !!(elsewhere().state || {}).playing : !!player.current && !audio.paused;
  if (action === "toggle" || (action === "play" && !playing) || (action === "pause" && playing)) $("btn-play").click();
  else if (action === "next") $("btn-next").click();
  else if (action === "previous") $("btn-prev").click();
};
if ("mediaSession" in navigator) {
  const on = (a, fn) => { try { navigator.mediaSession.setActionHandler(a, fn); } catch { /* not supported */ } };
  on("play", () => window.dielifyControl("play"));
  on("pause", () => window.dielifyControl("pause"));
  on("stop", () => window.dielifyControl("pause"));
  on("nexttrack", () => window.dielifyControl("next"));
  on("previoustrack", () => window.dielifyControl("previous"));
  on("seekto", (d) => seekTo(d.seekTime));
  on("seekforward", (d) => seekTo(positionNow() + (d.seekOffset || 10)));
  on("seekbackward", (d) => seekTo(positionNow() - (d.seekOffset || 10)));
}
// The tray icon shows the song and its menu has play/pause, next, previous (desktop.py Bridge.now_playing).
function tray(title, playing) {
  const app = desktopApp();
  if (title !== null) tray.title = title;
  if (app && app.now_playing) app.now_playing(tray.title || "", !!playing).catch(() => {});
}

// --- pick up where you left off: the list and the place in the song come back after a restart ----------
// Nothing loads until Play: a YouTube song would otherwise start downloading by itself.
function saveSession(force) {
  if (!player.current || player.jamHost || player.endless) return;
  const now = Date.now();
  if (!force && now - (saveSession.last || 0) < 5000) return;
  saveSession.last = now;
  try {
    localStorage.setItem("session", JSON.stringify({ list: player.list.slice(0, 1000), index: player.index,
      position: audio.currentTime || player.resumeAt || 0, at: now }));
  } catch { /* full or unavailable: fine */ }
}
function restoreSession() {
  let s = null;
  try { s = JSON.parse(localStorage.getItem("session") || "null"); } catch { /* fine */ }
  if (!s || !Array.isArray(s.list) || !s.list[s.index] || player.current) return;
  player.list = s.list; player.index = s.index; player.current = s.list[s.index];
  player.resumeAt = s.position || 0;
  paintBar();
  showTime(player.resumeAt, player.current.duration_s || 0, false);
}
window.addEventListener("beforeunload", () => saveSession(true));
onAudio("pause", () => saveSession(true));
onAudio("pause", () => { saveEpisode(true); saveBook(true); });  // podcasts and books: keep your place when you pause
setInterval(() => { if (elsewhere()) paintBar(); }, 500);
setTimeout(() => { if (!elsewhere()) restoreSession(); }, 800);

const control = (command) => {
  const d = elsewhere();
  if (d) { remoteSend({ type: "command", to: d.device, command }); return true; }
  return false;
};
$("btn-play").addEventListener("click", () => {
  const d = elsewhere();
  if (d) return control({ action: d.state && d.state.playing ? "pause" : "play" });
  if (!player.current) return;
  if (player.resumeAt !== undefined && !audio.getAttribute("src")) {  // restored after a restart: load it now
    const at = player.resumeAt;
    player.resumeAt = undefined;
    playAt(player.index);
    audio.addEventListener("loadedmetadata", () => { if (at > 1 && at < audio.duration - 2) audio.currentTime = at; }, { once: true });
    return;
  }
  audio.paused ? audio.play() : audio.pause();
});
$("btn-next").addEventListener("click", () => control({ action: "next" }) || (isBook() ? nextChapter() : playAt(nextPlayable(player.index))));
$("btn-prev").addEventListener("click", () => control({ action: "previous" }) || (isBook() ? prevChapter() : null)
  || (isBook() ? null : audio.currentTime > 3 ? (audio.currentTime = 0)
    : playAt(player.index > 0 ? player.index - 1 : player.repeat === "all" ? player.list.length - 1 : 0)));
$("btn-addpl").addEventListener("click", () => {
  const d = elsewhere();
  const st = d && d.state;
  const s = st && st.queue && st.index >= 0 ? st.queue[st.index] : null;
  const t = d ? (s && { video_id: s.video_id, title: s.title, artist: s.artist, album: s.album, kind: s.episode ? "episode" : null })
    : player.current;
  if (t && (t.kind === "station" || (d && s && s.radio))) return toast("Radio stations can't go in playlists: heart them instead.");
  if (t && (t.kind === "episode" || t.kind === "book")) return toast(`${t.kind === "book" ? "Audiobooks" : "Podcast episodes"} can't go in playlists.`);
  if (!t || !t.video_id) return toast(t ? "Only songs from YouTube Music can go in a playlist." : "Nothing playing");
  addToPlaylist([{ type: "song", id: t.video_id, title: t.title, artists: t.artist ? [t.artist] : [], album: t.album || null }]);
});
onAudio("play", () => { if (eq.ctx && eq.ctx.state === "suspended") eq.ctx.resume().catch(() => {}); if (!elsewhere()) paintBar(); });
onAudio("pause", () => { if (!elsewhere()) paintBar(); });
onAudio("ended", () => {
  if (isStation()) {  // a live station never ends: the connection dropped, so join it again (3 tries)
    const t = player.current;
    t.retries = (t.retries || 0) + 1;
    if (t.retries <= 3) { setTimeout(() => { if (player.current === t) playAt(player.index); }, 2000); return; }
    toast(`${t.title} stopped sending: try again later`, 6000);
  }
  reportPlay();
  saveEpisode(true, true);
  saveBook(true, true);  // the last part of a book: finished
  if (sleepAtSongEnd()) return;
  if (player.repeat === "one" && player.current) {
    player.counted = false; heard = 0; lastTick = null; startedAt = Date.now() / 1000;
    audio.currentTime = 0;
    audio.play().catch(() => {});
    return;
  }
  playAt(nextPlayable(player.index));
});
onAudio("timeupdate", () => {
  saveEpisode(false);
  saveBook(false);
  bookTick();
  preloadNext();
  const now = audio.currentTime;
  if (lastTick !== null && !audio.paused && now > lastTick && now - lastTick < 2) heard += now - lastTick;
  lastTick = now;
  if (!elsewhere()) showTime(now, audio.duration || 0, !audio.paused);
});
$("seek").addEventListener("input", () => (seeking = true));
$("seek").addEventListener("change", (e) => {
  seeking = false;
  const d = elsewhere();
  if (d) {
    const st = d.state || {};
    if (st.duration_ms) control({ action: "seek", position_ms: Math.round((e.target.value / 1000) * st.duration_ms) });
  } else if (audio.duration && isFinite(audio.duration) && !isStation()) audio.currentTime = (e.target.value / 1000) * audio.duration;
});
$("volume").addEventListener("input", (e) => {
  const v = e.target.value / 100;
  if (elsewhere()) { clearTimeout(remote.vol); remote.vol = setTimeout(() => control({ action: "volume", value: v }), 150); }
  else { player.vol = v; applyVolume(); }
});
// Keyboard shortcuts (Josh, 29 Nov: parity), the same as most music apps. Not while typing.
const SHORTCUTS = [
  ["Space", "Play / pause"], ["Ctrl + →  /  Ctrl + ←", "Next / previous song"], ["Shift + →  /  Shift + ←", "Forward / back 10 seconds"],
  ["Ctrl + ↑  /  Ctrl + ↓", "Volume up / down"], ["Ctrl + S", "Shuffle on / off"], ["Ctrl + R", "Repeat: off, all, one"],
  ["Ctrl + L  or  /", "Search"], ["Ctrl + Q", "Up next"], ["Ctrl + P", "Now playing"], ["Esc", "Close Now playing"],
];
document.addEventListener("keydown", (e) => {
  if (["INPUT", "SELECT", "TEXTAREA"].includes(document.activeElement.tagName)) return;
  const k = e.key, ctrl = e.ctrlKey || e.metaKey;
  const act = (fn) => { e.preventDefault(); fn(); };
  if (e.code === "Space" && !ctrl) return act(() => $("btn-play").click());
  if (ctrl && k === "ArrowRight") return act(() => $("btn-next").click());
  if (ctrl && k === "ArrowLeft") return act(() => $("btn-prev").click());
  if (e.shiftKey && k === "ArrowRight") return act(() => seekTo(positionNow() + (isEpisode() ? 30 : 10)));
  if (e.shiftKey && k === "ArrowLeft") return act(() => seekTo(positionNow() - (isEpisode() ? 15 : 10)));
  if (ctrl && (k === "ArrowUp" || k === "ArrowDown")) return act(() => {
    const v = $("volume");
    v.value = Math.max(0, Math.min(100, Number(v.value) + (k === "ArrowUp" ? 5 : -5)));
    v.dispatchEvent(new Event("input"));
  });
  if (ctrl && k.toLowerCase() === "s") return act(() => $("btn-shuffle").click());
  if (ctrl && k.toLowerCase() === "r") return act(() => $("btn-repeat").click());
  if ((ctrl && k.toLowerCase() === "l") || (!ctrl && k === "/")) return act(() => $("search-input").focus());
  if (ctrl && k.toLowerCase() === "q") return act(() => $("btn-queue").click());
  if (ctrl && k.toLowerCase() === "p") return act(() => openNowPlaying());
});

// --- the connection to the other devices (dielify/remote.py) -----------------------------------
function songOut(t) {
  return { track_id: t.id || undefined, video_id: t.video_id || undefined, title: t.title,
    artist: t.artist || undefined, album: t.album || undefined, thumbnail: t.thumb || undefined,
    gain_db: typeof t.gain_db === "number" ? t.gain_db : undefined,
    duration_s: t.duration_s || undefined, episode: t.kind === "episode" || undefined,
    book_id: t.book_id || undefined, part: t.book_id ? t.part : undefined, radio: t.radio || undefined };
}
function remoteTrack(s) {
  if (s.radio) return stationTrack({ id: s.radio, name: s.title || "Radio", favicon: s.thumbnail || null });
  if (s.episode) {  // a podcast episode: its own stream, your place in it, never a music play
    return { id: null, video_id: s.video_id, title: s.title || "", artist: s.artist || "", album: s.album || "",
      stream_url: `/api/podcasts/episodes/${encodeURIComponent(s.video_id)}/stream`, cover_url: null,
      thumb: s.thumbnail || null, kind: "episode", duration_s: s.duration_s || null, gain_db: null };
  }
  const lib = s.track_id;
  return { id: lib || null, video_id: s.video_id || null, title: s.title || "", artist: s.artist || "", album: s.album || "",
    stream_url: lib ? `/api/library/tracks/${lib}/stream` : `/api/yt/stream/${encodeURIComponent(s.video_id)}`,
    cover_url: lib ? `/api/library/tracks/${lib}/cover` : null, thumb: lib ? null : (s.thumbnail || null),
    gain_db: typeof s.gain_db === "number" ? s.gain_db : null };
}
function myState() {
  const on = !!player.current;
  return { playing: on && !audio.paused, position_ms: Math.round(audio.currentTime * 1000),
    duration_ms: Math.round((audio.duration || 0) * 1000) || null, volume: player.vol,
    index: on ? player.index : -1, queue: on ? player.list.map(songOut) : [],
    shuffle: player.shuffle, repeat: player.repeat };
}
function remoteSend(msg) {
  if (remote.ws && remote.ws.readyState === WebSocket.OPEN) remote.ws.send(JSON.stringify(msg));
}
function sendState(now) {
  clearTimeout(remote.timer);
  remote.timer = setTimeout(() => remoteSend({ type: "state", state: myState() }), now === true ? 0 : 150);
}
["play", "pause", "seeked", "volumechange", "loadedmetadata", "ended"].forEach((e) => onAudio(e, sendState));
setInterval(() => sendState(true), 10000);

function remoteConnect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/api/remote?token=${encodeURIComponent(KEY)}`);
  remote.ws = ws;
  ws.onopen = () => {
    remote.retry = 1000;
    ws.send(JSON.stringify({ type: "hello", device: "pc-desktop", kind: "pc", state: myState() }));
  };
  ws.onmessage = (e) => {
    let m;
    try { m = JSON.parse(e.data); } catch { return; }
    if (m.type === "devices") {
      remote.you = m.you; remote.active = m.active; remote.devices = m.devices; remote.kids = m.kids || []; remote.at = Date.now();
      paintBar(); renderPicker();
    } else if (m.type === "command") runCommand(m.command, m.from);
    else if (m.type === "error") toast(m.message);
  };
  ws.onclose = () => {
    if (remote.ws !== ws) return;
    remote.ws = null; remote.devices = []; remote.active = null;
    paintBar(); renderPicker();
    setTimeout(remoteConnect, remote.retry);
    remote.retry = Math.min(remote.retry * 2, 30000);
  };
}

function runCommand(c, from) {
  switch (c.action) {
    case "play": if (player.current) audio.play().catch(() => {}); break;
    case "pause": audio.pause(); break;
    case "next": playAt(nextPlayable(player.index)); break;
    case "previous": if (audio.currentTime > 3) audio.currentTime = 0; else playAt(player.index - 1); break;
    case "seek": audio.currentTime = c.position_ms / 1000; break;
    case "volume": player.vol = c.value; applyVolume(); sendState(true); break;
    case "shuffle": setShuffle(!!c.on); break;
    case "repeat": setRepeat(c.mode); break;
    case "queue": {  // Up next edited on another device: new list around the song playing here
      if (!player.current || !c.queue[c.index]) break;
      const list = c.queue.map(remoteTrack);
      list[c.index] = player.current;
      player.list = list; player.index = c.index; player.unshuffled = null;
      sendState(true); upnext.sig = ""; renderUpnext();
      break;
    }
    case "jump": case "load": {
      if (c.action === "load") {
        player.list = c.queue.map(remoteTrack); player.unshuffled = null;
        if (player.shuffle && player.list.length > 1) {  // shuffle is on here: what follows plays in a random order
          player.unshuffled = player.list;
          player.list = [...player.list.slice(0, c.index + 1), ...shuffle(player.list.slice(c.index + 1))];
        }
      }
      playAt(c.index);
      const pos = c.position_ms / 1000;
      audio.addEventListener("loadedmetadata", () => {
        if (pos > 1) audio.currentTime = pos;
        if (c.playing === false) audio.pause();
      }, { once: true });
      break;
    }
  }
}

const nowPos = (st) => Math.min(st.position_ms + (st.playing ? Date.now() - remote.at : 0), st.duration_ms || Infinity);

// The device list: a small pop-up above the device button. Picking one moves the music there.
function renderPicker() {
  const box = remote.picker;
  if (!box) return;
  const mine = remote.devices.find((d) => d.device === remote.you);
  const rows = [...(mine ? [mine] : []), ...remote.devices.filter((d) => d.device !== remote.you)];
  box.replaceChildren(...[h("div", { class: "picker-title" }, "Play on"),
    !remote.ws ? h("p", { class: "muted small" }, "Connecting…") : rows.map((d) => {
      const st = d.state || {};
      const s = st.queue && st.index >= 0 ? st.queue[st.index] : null;
      const on = d.device === remote.active || (!remote.active && d.device === remote.you);
      return h("button", { class: `picker-row${on ? " on" : ""}`, onclick: () => {
        closePicker();
        if (!on) remoteSend({ type: "select", device: d.device });
      } },
      h("span", { class: "picker-icon" }, d.kind === "pc" ? "💻" : d.kind === "tv" ? "📺" : "📱"),
      h("span", {}, h("div", {}, d.device === remote.you ? `This computer (${d.name})` : d.name),
        h("div", { class: "muted small" }, on ? (st.playing ? "Playing" : "Selected") : s ? `Paused: ${s.title}` : "")),
      on ? h("span", { class: "picker-tick" }, "✓") : null);
    }),
    remote.ws && rows.length < 2 ? h("p", { class: "muted small" }, "Your phone shows up here while Dielify is open or playing on it.") : null,
    kidRows()]
    .flat(Infinity).filter(Boolean));
}
// A parent sees what plays on their kids' devices and can pause, skip or turn it down (remote.py:
// never put songs there, so their controls still decide what they hear).
function kidRows() {
  const kids = remote.kids || [];
  if (!kids.length) return null;
  const tell = (d, command) => remoteSend({ type: "command", to: d.device, command });
  return [...new Set(kids.map((d) => d.person))].map((person) => [
    h("div", { class: "picker-title", style: "margin-top:12px" }, `${person}'s devices`),
    kids.filter((d) => d.person === person).map((d) => {
      const st = d.state || {};
      const s = st.queue && st.index >= 0 ? st.queue[st.index] : null;
      const vol = h("input", { type: "range", min: 0, max: 100, value: Math.round((st.volume ?? 1) * 100), style: "width:90px",
        onchange: (e) => tell(d, { action: "volume", value: Number(e.target.value) / 100 }) });
      return h("div", { class: "picker-row" },
        h("span", { class: "picker-icon" }, d.kind === "pc" ? "💻" : d.kind === "tv" ? "📺" : "📱"),
        h("span", { style: "flex:1;min-width:0" }, h("div", {}, d.name),
          h("div", { class: "muted small" }, s ? `${st.playing ? "Playing" : "Paused"}: ${s.title}${s.artist ? " · " + s.artist : ""}` : "Nothing playing")),
        s ? ib(st.playing ? "pause" : "play", st.playing ? "Pause" : "Play", () => tell(d, { action: st.playing ? "pause" : "play" })) : null,
        s ? ib("next", "Next song", () => tell(d, { action: "next" })) : null,
        s ? vol : null);
    })]);
}
function closePicker() {
  if (remote.picker) { remote.picker.remove(); remote.picker = null; }
  document.removeEventListener("mousedown", pickerOutside, true);
}
function pickerOutside(e) {
  if (remote.picker && !remote.picker.contains(e.target) && e.target !== $("btn-devices")) closePicker();
}
$("btn-devices").addEventListener("click", () => {
  if (remote.picker) return closePicker();
  closeUpnext();
  remote.picker = h("div", { class: "picker" });
  document.body.append(remote.picker);
  renderPicker();
  document.addEventListener("mousedown", pickerOutside, true);
});

// --- ratings: thumbs up / down, hold thumbs down to ban (dielify/ratings.py) ----------------
const rated = { songs: new Map(), artists: new Map(), list: [] };
const UP = 1, DOWN = -1, BAN = -2;
// Same rules as ratings.py: artist_key and split_artists.
const artistKey = (name) => (name || "").normalize("NFKC").toLowerCase().replace(/&/g, "and").replace(/\s+/g, " ").trim();
const splitArtists = (text) => (text || "").split(/,|;| & | x | feat\.? | ft\.? | featuring | with /i).map((s) => s.trim()).filter(Boolean);
function loadRatings(list) {
  rated.list = list; rated.songs.clear(); rated.artists.clear();
  for (const r of list) (r.kind === "song" ? rated.songs : rated.artists).set(r.key, r.value);
}
async function refreshRatings() {
  try { loadRatings((await api("/api/ratings")).ratings); } catch { /* offline from the server: keep what we had */ }
  paintThumbs();
  refreshTaste();
}

// --- leave out of my taste (dielify/taste.py) -------------------------------------------------
const taste = { list: [], keys: new Set() };
const tasteKey = (kind, key) => `${kind}:${key}`;
function loadTaste(items) {
  taste.list = items;
  taste.keys = new Set(items.map((t) => tasteKey(t.kind, t.key)));
}
async function refreshTaste() {
  try { loadTaste((await api("/api/taste")).items); } catch { /* keep what we had */ }
}
const songTasteKey = (t) => t.video_id || (t.id ? `tr-${t.id}` : null);
const isLeftOut = (kind, key) => key != null && taste.keys.has(tasteKey(kind, String(key)));
async function setTaste(kind, key, name, out) {
  try {
    loadTaste((await api("/api/taste", { method: "PUT", body: { kind, key: String(key), name, out } })).items);
    toast(out ? `“${name}” won't shape your recommendations` : `“${name}” counts in your taste again`);
  } catch (e) { toast(e.message, 6000); }
}
// song: { video_id, id (library track id), artist }
function ratingOf(song) {
  if (!song) return 0;
  const s = rated.songs.get(song.video_id || (song.id ? `tr-${song.id}` : "")) || 0;
  const a = splitArtists(song.artist).map((n) => rated.artists.get(artistKey(n)) || 0);
  if (s === BAN || a.includes(BAN)) return BAN;
  if (s) return s;
  return a.includes(DOWN) ? DOWN : Math.max(0, ...a);
}
const banned = (song) => ratingOf(song) === BAN;
async function rate(kind, body, value, msg) {
  try {
    const res = await api("/api/ratings", { method: "PUT", body: { kind, value, ...body } });
    loadRatings(res.ratings);
    if (res.removed) {
      toast(`Thumbs down: “${res.removed}” is gone from your PC`);
      if (player.endless && !elsewhere() && player.current && player.current.video_id === body.video_id) skipNow();
    } else if (msg) toast(msg);
  } catch (e) { toast(e.message); }
  paintThumbs();
}
const songBody = (s) => ({ name: [s.title, s.artist].filter(Boolean).join(" - "), video_id: s.video_id || null, track_id: s.id || null });

// What's playing now, here or on the active device.
function nowSong() {
  const d = elsewhere();
  if (d) {
    const st = d.state || {};
    const s = st.queue && st.index >= 0 ? st.queue[st.index] : null;
    return s && { video_id: s.video_id || null, id: s.track_id || null, title: s.title, artist: s.artist || "",
      episode: !!s.episode || !!s.radio };
  }
  const t = player.current;
  return t && { video_id: t.video_id || null, id: t.id || null, title: t.title, artist: t.artist || "",
    episode: t.kind === "episode" || t.kind === "book" || t.kind === "station" };
}
// Thumbs are for music: off while a podcast episode plays (here or on the active device).
function paintThumbs() {
  const s = nowSong();
  const own = s ? (rated.songs.get(s.video_id || (s.id ? `tr-${s.id}` : "")) || 0) : 0;
  $("btn-up").classList.toggle("on", own === UP);
  $("btn-down").classList.toggle("on", own === DOWN);
  $("btn-up").disabled = $("btn-down").disabled = !s || s.episode;
}
function skipNow() {
  if (!control({ action: "next" })) playAt(nextPlayable(player.index));
}
// The next song in the list that isn't banned (or past the end).
function nextPlayable(from) {
  let i = from + 1;
  while (i < player.list.length && banned(player.list[i])) i++;
  if (i >= player.list.length && player.repeat === "all" && !player.endless && !player.jamHost) {
    i = 0;  // repeating the list: back to the start
    while (i <= from && banned(player.list[i])) i++;
    if (i > from) return player.list.length;  // everything else is banned
  }
  return i;
}

$("btn-up").replaceChildren(icon("thumbUp"));
$("btn-down").replaceChildren(icon("thumbDown"));
$("btn-up").addEventListener("click", () => {
  const s = nowSong();
  if (s) rate("song", songBody(s), $("btn-up").classList.contains("on") ? 0 : UP);
});
// Thumbs down: a click rates the song; holding it for 0.7 s offers a ban.
let holdTimer = null, held = false;
$("btn-down").addEventListener("pointerdown", () => {
  held = false;
  holdTimer = setTimeout(() => { held = true; banChooser(); }, 700);
});
["pointerup", "pointerleave"].forEach((e) => $("btn-down").addEventListener(e, () => clearTimeout(holdTimer)));
$("btn-down").addEventListener("click", () => {
  if (held) return;
  const s = nowSong();
  if (s) rate("song", songBody(s), $("btn-down").classList.contains("on") ? 0 : DOWN);
});
function banChooser() {
  const s = nowSong();
  if (!s) return;
  const close = () => box.remove();
  const artists = splitArtists(s.artist);
  const box = h("div", { class: "modal", onclick: (e) => { if (e.target === box) close(); } },
    h("div", { class: "panel" }, h("h2", {}, "Never play again?"),
      h("div", { class: "pick" },
        h("button", { class: "pick-row", onclick: async () => { close(); await rate("song", songBody(s), BAN, `Banned “${s.title}”`); skipNow(); } },
          h("div", {}, `This song: ${s.title}`), h("div", { class: "muted small" }, "Skipped in every list, left out of discovery and mixes")),
        artists.map((a) => h("button", { class: "pick-row", onclick: async () => { close(); await rate("artist", { name: a }, BAN, `Banned ${a}`); skipNow(); } },
          h("div", {}, `The artist: ${a}`), h("div", { class: "muted small" }, "All their songs, everywhere")))),
      h("p", { class: "muted small" }, "Undo in Settings > Ratings."),
      h("div", { class: "row", style: "margin-top:10px" }, h("button", { onclick: close }, "Cancel"))));
  document.body.append(box);
}
// Thumbs on an artist's page (hold thumbs down to ban the artist).
function artistThumbs(name) {
  const key = artistKey(name);
  const box = h("span", { class: "thumbs" });
  const paint = () => {
    const v = rated.artists.get(key) || 0;
    box.replaceChildren(
      ib("thumbUp", v === UP ? "You like this artist (click to undo)" : "Like this artist",
        async () => { await rate("artist", { name }, v === UP ? 0 : UP); paint(); }, { class: `ib${v === UP ? " on" : ""}` }),
      ib("thumbDown", v === DOWN ? "Less of this artist (click to undo)" : "Less of this artist (hold to ban)",
        async () => { if (!heldA) { await rate("artist", { name }, v === DOWN ? 0 : DOWN); paint(); } }, { class: `ib${v === DOWN ? " on" : ""}` }),
      v === BAN ? h("span", { class: "muted small" }, " Never played · ",
        h("button", { class: "link", onclick: async () => { await rate("artist", { name }, 0, `${name} can play again`); paint(); } }, "undo"))
        : h("button", { class: "link small", style: "margin-left:8px", title: "Never play this artist anywhere in Dielify",
          onclick: async () => { await rate("artist", { name }, BAN, `${name} won't play any more`); paint(); } }, "Never play"));
    const down = box.children[1];
    let t = null, heldA = false;
    down.addEventListener("pointerdown", () => { heldA = false; t = setTimeout(async () => { heldA = true; await rate("artist", { name }, BAN, `Banned ${name}`); paint(); }, 700); });
    ["pointerup", "pointerleave"].forEach((e) => down.addEventListener(e, () => clearTimeout(t)));
  };
  paint();
  return box;
}
function playbackPanel() {
  const box = h("input", { type: "checkbox", id: "level-on" });
  box.checked = levelOn();
  box.addEventListener("change", () => {
    try { localStorage.setItem("level", box.checked ? "on" : "off"); } catch { /* private mode: this session only */ }
    applyVolume();
  });
  const st = eqSettings();
  const preset = select(Object.entries(EQ_PRESETS).map(([k, [l]]) => [k, l]), st.preset);
  const slider = (key) => {
    const out = h("span", { class: "muted small", style: "width:52px" }, `${st[key] > 0 ? "+" : ""}${st[key]} dB`);
    const r = h("input", { type: "range", min: "-12", max: "12", step: "1", value: String(st[key]), style: "flex:1" });
    r.addEventListener("input", () => {
      const now = { ...eqSettings(), [key]: Number(r.value) };
      out.textContent = `${now[key] > 0 ? "+" : ""}${now[key]} dB`;
      saveEq(now);
    });
    return [r, out];
  };
  preset.addEventListener("change", () => saveEq({ ...eqSettings(), preset: preset.value }));
  const reset = h("button", { class: "link", onclick: () => { saveEq({ preset: "flat", bass: 0, treble: 0 }); viewSettings(); } }, "Reset");
  return h("div", { class: "panel" }, h("h2", {}, "Playback on this PC"),
    h("label", { class: "row", style: "gap:8px" }, box, "Even out volume"),
    h("p", { class: "muted small" }, "Loud songs are turned down to match the rest, so the volume doesn't jump between songs. "
      + "Each song is measured once, in the background."),
    h("h3", {}, "Equaliser"),
    h("div", { class: "row", style: "gap:8px" }, "Sound ", preset, reset),
    h("div", { class: "row", style: "gap:8px;margin-top:6px" }, h("span", { style: "width:60px" }, "Bass"), ...slider("bass")),
    h("div", { class: "row", style: "gap:8px" }, h("span", { style: "width:60px" }, "Treble"), ...slider("treble")),
    h("p", { class: "muted small" }, "On this PC only. Changes are heard straight away."));
}
function tastePanel() {
  return h("div", { class: "panel" }, h("h2", {}, "Left out of your taste"),
    h("p", { class: "muted small" }, "These still play, but don't shape For you, mixes, the time-of-day mix or new releases. "
      + "Leave a song out from its queue menu, a playlist from its page."),
    taste.list.length ? taste.list.map((t) => h("div", { class: "setting" },
      h("div", { class: "label" }, t.kind === "playlist" ? "Playlist" : "Song"), h("div", { class: "value" }, t.name),
      h("button", { onclick: async () => { await setTaste(t.kind, t.key, t.name, false); viewSettings(); } }, "Count again")))
      : h("p", { class: "muted small" }, "Nothing left out."));
}
async function newReleasesPanel() {
  let r, follows;
  try { [r, follows] = await Promise.all([api("/api/discover/new"), api("/api/follows")]); } catch { return null; }
  const box = h("input", { type: "checkbox" });
  box.checked = r.auto_download;
  box.addEventListener("change", async () => {
    try { await api("/api/discover/new/settings", { method: "PUT", body: { auto_download: box.checked } }); }
    catch (e) { box.checked = !box.checked; toast(e.message, 6000); }
  });
  return h("div", { class: "panel" }, h("h2", {}, "New releases"),
    h("p", { class: "muted small" }, `Dielify checks ${r.watching} artist${r.watching === 1 ? "" : "s"} once a day: the ones you follow and your 20 most played. `
      + "What's new shows in Discover > New for you."),
    h("label", { class: "row", style: "gap:8px" }, box, "Download new albums automatically"),
    h("p", { class: "muted small" }, "Only albums that come out from now on, never an artist's older music."),
    h("h3", {}, "Following"),
    follows.follows.length ? follows.follows.map((f) => h("div", { class: "setting" }, h("div", { class: "value" }, f.name),
      h("button", { onclick: async () => { await api("/api/follows", { method: "PUT", body: { name: f.name, follow: false } }); viewSettings(); } }, "Unfollow")))
      : h("p", { class: "muted small" }, "Nobody yet. Follow an artist from their page."));
}
function ratingsPanel() {
  const bans = rated.list.filter((r) => r.value === BAN);
  const ups = rated.list.filter((r) => r.value === UP).length, downs = rated.list.filter((r) => r.value === DOWN).length;
  return h("div", { class: "panel" }, h("h2", {}, "Ratings"),
    h("p", { class: "muted small" }, `${ups} thumbs up · ${downs} thumbs down. Thumbs up: mixes play it more. `
      + "Thumbs down: it goes to the back of discovery. Banned: never played, never suggested."),
    bans.length ? bans.map((r) => h("div", { class: "setting" }, h("div", { class: "label" }, r.kind === "artist" ? "Artist" : "Song"),
      h("div", { class: "value" }, r.name),
      h("button", { onclick: async () => { await rate(r.kind, r.kind === "artist" ? { name: r.name } : { name: r.name, video_id: r.key.startsWith("tr-") ? null : r.key, track_id: r.key.startsWith("tr-") ? Number(r.key.slice(3)) : null }, 0, `Unbanned ${r.name}`); viewSettings(); } }, "Unban")))
      : h("p", { class: "muted small" }, "Nothing banned. Hold thumbs down (player bar, or an artist's page) to ban."));
}

// --- Up next: the songs coming up (here, or on the active device) ------------------------------
// The list being played and where we are in it: { list (player tracks), index, d (other device or null) }.
function queueNow() {
  const d = elsewhere();
  if (d) {
    const st = d.state || {};
    return { list: (st.queue || []).map(remoteTrack), index: st.index ?? -1, d };
  }
  return { list: player.list, index: player.current ? player.index : -1, d: null };
}
// Change the list around the song playing now (it keeps playing). index = its place in `list`.
function setQueue(list, index) {
  const d = elsewhere();
  if (d) remoteSend({ type: "command", to: d.device, command: { action: "queue", queue: list.map(songOut), index } });
  else { player.list = list; player.index = index; player.unshuffled = null; sendState(true); }
  upnext.sig = ""; renderUpnext();
}
function jumpTo(i) {
  if (!control({ action: "jump", index: i, position_ms: 0 })) playAt(i);
}
// Play next / Add to queue. Nothing playing: just plays them.
function addToQueue(tracks, next) {
  if (!tracks.length) return;
  const q = queueNow();
  if (q.index < 0 || !q.list.length) { playList(tracks, 0); return; }
  const at = next ? q.index + 1 : q.list.length;
  setQueue([...q.list.slice(0, at), ...tracks, ...q.list.slice(at)], q.index);
  const what = tracks.length === 1 ? `“${tracks[0].title}”` : `${tracks.length} songs`;
  toast(next ? `${what} will play next` : `Added ${what} to the queue`);
}
// The small "Play next / Add to queue" menu for a song row's queue button.
function queueMenu(btn, tracks) {
  closeMenu();
  const r = btn.getBoundingClientRect();
  const m = h("div", { class: "menu", style: `right:${Math.max(8, innerWidth - r.right)}px;top:${r.bottom + 4}px` },
    h("button", { onclick: () => { closeMenu(); addToQueue(tracks, true); } }, icon("playNext", "ico lead"), "Play next"),
    h("button", { onclick: () => { closeMenu(); addToQueue(tracks, false); } }, icon("queueAdd", "ico lead"), "Add to queue"),
    tracks.length === 1 && tracks[0].video_id
      ? h("button", { onclick: () => { closeMenu(); startRadio({ video_id: tracks[0].video_id }, `Radio: ${tracks[0].title}`, tracks[0]); } },
        icon("radio", "ico lead"), "Start radio") : null,
    jamState.jam ? h("button", { onclick: () => { closeMenu(); addToJam(tracks); } }, icon("queueAdd", "ico lead"),
      `Add to ${jamState.jam.you_host ? "your" : jamState.jam.host + "'s"} Jam`) : null,
    tracks.length === 1 && songTasteKey(tracks[0]) ? tasteMenuItem(tracks[0]) : null);
  document.body.append(m);
  if (r.bottom + 4 + m.offsetHeight > innerHeight - 90) m.style.top = `${r.top - m.offsetHeight - 4}px`;
  menuOpen = m;
  setTimeout(() => document.addEventListener("mousedown", menuOutside, true));
}
function tasteMenuItem(t) {
  const key = songTasteKey(t), out = isLeftOut("song", key);
  return h("button", { title: "It still plays; it just doesn't shape For you, mixes and new releases",
    onclick: () => { closeMenu(); setTaste("song", key, `${t.title}${t.artist ? " - " + t.artist : ""}`, !out); } },
    icon("noTaste", "ico lead"), out ? "Count in my taste again" : "Leave out of my taste");
}
let menuOpen = null;
function closeMenu() {
  if (menuOpen) { menuOpen.remove(); menuOpen = null; }
  document.removeEventListener("mousedown", menuOutside, true);
}
function menuOutside(e) { if (menuOpen && !menuOpen.contains(e.target)) closeMenu(); }
const queueBtn = (tracks) => ib("queueAdd", "Play next / add to queue", (e) => queueMenu(e.currentTarget, tracks()));

const upnext = { box: null, sig: "", drag: -1 };
function renderUpnext() {
  const box = upnext.box;
  if (!box) return;
  const q = queueNow();
  const sig = `${q.d ? q.d.device : ""}|${q.index}|${q.list.map((t) => t.video_id || t.id).join(",")}`;
  if (sig === upnext.sig) return;
  upnext.sig = sig;
  const cur = q.index >= 0 ? q.list[q.index] : null;
  const coming = q.list.map((t, i) => [t, i]).slice(q.index + 1);
  const row = (t, i, isNow) => {
    const el = h("div", { class: `uq-row${isNow ? " now" : ""}${banned(t) ? " banned" : ""}`, draggable: !isNow,
      title: isNow ? "" : "Click to play. Drag to move." },
      isNow ? h("span", { class: "uq-grip" }, icon("play")) : h("span", { class: "uq-grip" }, icon("drag")),
      h("div", { class: "uq-t", onclick: isNow ? null : () => jumpTo(i) },
        h("div", { class: "t" }, t.title), h("div", { class: "muted small" }, t.artist || "")),
      isNow ? null : ib("playNext", "Play next", () => {
        const l = q.list.slice(); const [s] = l.splice(i, 1); l.splice(q.index + 1, 0, s); setQueue(l, q.index);
      }),
      isNow ? null : ib("close", "Remove from the queue", () => {
        const l = q.list.slice(); l.splice(i, 1); setQueue(l, q.index);
      }));
    if (!isNow) {
      el.addEventListener("dragstart", (e) => { upnext.drag = i; e.dataTransfer.effectAllowed = "move"; el.classList.add("dragging"); });
      el.addEventListener("dragend", () => { upnext.drag = -1; el.classList.remove("dragging"); });
      el.addEventListener("dragover", (e) => { if (upnext.drag >= 0) { e.preventDefault(); el.classList.add("over"); } });
      el.addEventListener("dragleave", () => el.classList.remove("over"));
      el.addEventListener("drop", (e) => {
        e.preventDefault(); el.classList.remove("over");
        const from = upnext.drag;
        if (from < 0 || from === i) return;
        const l = q.list.slice(); const [s] = l.splice(from, 1); l.splice(i, 0, s);  // lands where it was dropped
        setQueue(l, q.index);
      });
    }
    return el;
  };
  box.replaceChildren(...[
    h("div", { class: "uq-head" }, h("b", {}, "Up next"),
      q.d ? h("span", { class: "muted small" }, ` on ${q.d.name}`) : null,
      h("span", { style: "flex:1" }),
      coming.length ? h("button", { class: "link", onclick: () => setQueue(q.list.slice(0, q.index + 1), q.index) }, "Clear") : null,
      ib("close", "Close", closeUpnext)),
    cur ? [h("div", { class: "uq-label" }, "Now playing"), row(cur, q.index, true)] : h("p", { class: "muted small" }, "Nothing playing."),
    coming.length ? [h("div", { class: "uq-label" }, `Next · ${coming.length} song${coming.length === 1 ? "" : "s"}`),
      h("div", { class: "uq-list" }, coming.map(([t, i]) => row(t, i, false)))]
      : cur ? h("p", { class: "muted small" }, player.endless && !q.d ? (player.radio ? `${player.radio}: finding more…` : "Finding more new songs…")
        : "Nothing after this song. Use the queue button on any song to add it.") : null,
  ].flat().filter(Boolean));
}
function closeUpnext() {
  if (upnext.box) { upnext.box.remove(); upnext.box = null; }
  $("btn-queue").classList.remove("on");
}
$("btn-queue").replaceChildren(icon("queueMusic"));
$("btn-queue").addEventListener("click", () => {
  if (upnext.box) return closeUpnext();
  closePicker();
  upnext.box = h("div", { class: "upnext" }); upnext.sig = "";
  document.body.append(upnext.box);
  $("btn-queue").classList.add("on");
  renderUpnext();
});

// --- Now playing: the whole window, in the song's colours, with what plays next ---------------------
var np = { box: null, key: "" };  // var: the player bar may paint before this line runs
function nowShown() {
  const d = elsewhere();
  if (d) {
    const st = d.state || {};
    const x = st.queue && st.index >= 0 ? st.queue[st.index] : null;
    return x && { title: x.title, artist: x.artist, album: x.album, cover: x.track_id ? `/api/library/tracks/${x.track_id}/cover` : null,
      thumb: x.track_id ? null : x.thumbnail, colors: null, key: `${x.track_id || x.video_id}` };
  }
  const t = player.current;
  return t && { title: t.title, artist: t.artist, album: t.album, cover: t.cover_url, thumb: t.thumb, colors: t.colors || null, key: keyOf(t) };
}
function openNowPlaying() {
  if (np.box) return;
  np.box = h("div", { class: "nowplaying" });
  document.body.append(np.box);
  np.key = ""; np.sig = "";
  paintNowPlaying();
  np.timer = setInterval(paintNowPlaying, 1000);
}
function closeNowPlaying() {
  if (!np.box) return;
  clearInterval(np.timer);
  np.box.remove(); np.box = null;
}
function paintNowPlaying() {
  if (!np.box) return;
  const s = nowShown();
  const key = s ? s.key : "-";
  if (key === np.key) return paintNpNext();
  np.key = key;
  np.box.setAttribute("style", tintStyle(s && s.colors));
  const right = np.box.querySelector(".np-right") || h("div", { class: "np-right" });
  np.box.replaceChildren(
    h("button", { class: "np-close", onclick: closeNowPlaying }, icon("collapse", "ico lead"), "Close"),
    h("div", { class: "np-left" },
      s ? h("img", { class: "np-art", alt: "", src: s.cover ? media(s.cover, 1000) : s.thumb || "" }) : h("div", { class: "np-art" }),
      h("div", { class: "np-name" }, s ? s.title : "Nothing playing"),
      h("div", { class: "np-by" }, s ? [s.artist, s.album].filter(Boolean).join(" · ") : ""),
      s ? h("div", { class: "row np-go" }, ibtn("album", "Go to album", { onclick: () => goAlbum() }),
        ibtn("person", "Go to artist", { onclick: () => goArtist() })) : null),
    right);
  np.sig = "";
  paintNpNext();
}
// The right half of Now playing: the next songs (click one to play it).
function paintNpNext() {
  const right = np.box && np.box.querySelector(".np-right");
  if (!right) return;
  const q = queueNow();
  const coming = q.list.map((t, i) => [t, i]).slice(q.index + 1, q.index + 13);
  const sig = `${q.index}|${coming.map(([t]) => t.video_id || t.id).join(",")}`;
  if (sig === np.sig) return;
  np.sig = sig;
  right.replaceChildren(h("div", { class: "np-next" },
    h("div", { class: "np-next-label" }, "Up next"),
    coming.length ? coming.map(([t, i]) => h("button", { class: "np-next-row", onclick: () => jumpTo(i) },
      h("b", {}, t.title), h("span", {}, t.artist || "")))
      : h("p", { class: "muted" }, "Nothing after this song.")));
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeNowPlaying(); });
// --- sleep timer: pause after N minutes (fading out over the last 15 s) or at the end of the song --
const sleep = { at: 0, songEnd: false, songKey: null, timer: null };
const FADE_S = 15;
function nowKey() {
  const d = elsewhere();
  if (d) { const st = d.state || {}; const s = st.queue && st.index >= 0 ? st.queue[st.index] : null; return s ? `${d.device}|${st.index}|${s.track_id || s.video_id}` : null; }
  return player.current ? `here|${player.index}|${keyOf(player.current)}` : null;
}
function stopForSleep() {
  if (!control({ action: "pause" })) audio.pause();
  clearSleep();
  toast("Sleep timer: paused. Good night 🌙");
}
function clearSleep() {
  sleep.at = 0; sleep.songEnd = false; sleep.songKey = null;
  clearInterval(sleep.timer); sleep.timer = null;
  if (fade !== 1) { fade = 1; applyVolume(); }
  paintSleep();
}
// The "ended" event: true = the timer stopped the music here instead of the next song.
function sleepAtSongEnd() {
  if (!sleep.songEnd || elsewhere()) return false;
  clearSleep();
  toast("Sleep timer: stopped at the end of the song. Good night 🌙");
  return true;
}
function tickSleep() {
  if (sleep.songEnd) {  // on another device: stop once it moves on to the next song
    if (elsewhere() && nowKey() !== sleep.songKey) stopForSleep();
    return;
  }
  const left = (sleep.at - Date.now()) / 1000;
  if (left <= 0) return stopForSleep();
  if (!elsewhere()) {
    const f = left < FADE_S ? Math.max(0.05, left / FADE_S) : 1;
    if (f !== fade) { fade = f; applyVolume(); }
  }
  paintSleep();
}
function setSleep(minutes) {
  clearSleep();
  if (minutes === "song") {
    if (!nowKey()) return toast("Nothing playing");
    sleep.songEnd = true; sleep.songKey = nowKey();
    toast(`Sleep timer: stops at the end of this ${isBook() ? "chapter" : isEpisode() ? "episode" : "song"}`);
  } else if (minutes) {
    sleep.at = Date.now() + minutes * 60000;
    toast(`Sleep timer: pauses in ${minutes} minutes`);
  } else return toast("Sleep timer off");
  sleep.timer = setInterval(tickSleep, 1000);
  paintSleep();
}
function paintSleep() {
  const b = $("btn-sleep");
  const on = !!(sleep.at || sleep.songEnd);
  b.classList.toggle("on", on);
  b.title = !on ? "Sleep timer" : sleep.songEnd ? "Sleep timer: end of this song"
    : `Sleep timer: ${Math.max(1, Math.ceil((sleep.at - Date.now()) / 60000))} min left`;
}
$("btn-sleep").replaceChildren(icon("bedtime", "ico"), "Sleep timer");
$("btn-sleep").addEventListener("click", (e) => {
  closeMenu();
  const btn = e.currentTarget, r = btn.getBoundingClientRect();
  const opt = (label, v) => h("button", { onclick: () => { closeMenu(); setSleep(v); } }, label);
  const on = sleep.at || sleep.songEnd;
  const m = h("div", { class: "menu", style: `right:${Math.max(8, innerWidth - r.right)}px;bottom:${innerHeight - r.top + 6}px` },
    h("div", { class: "muted small", style: "padding:6px 10px" }, on ? btn.title : "Sleep timer"),
    opt("15 minutes", 15), opt("30 minutes", 30), opt("45 minutes", 45), opt("1 hour", 60), opt(isBook() ? "End of this chapter" : isEpisode() ? "End of this episode" : "End of this song", "song"),
    on ? opt("Turn off", 0) : null);
  document.body.append(m);
  menuOpen = m;
  setTimeout(() => document.addEventListener("mousedown", menuOutside, true));
});

// A screen by name: discover, library, library:artists, album:<id>, artist:<id>, playlist:<id>, stats,
// recap, settings, downloads, jam, nowplaying.
async function demoPlay() {
  const { albums } = await api("/api/library/albums");
  const a = albums.find((x) => x.name === "Afterglow Avenue") || albums[0];
  if (a) playList((await api(`/api/library/albums/${a.id}`)).tracks, 1);
}
function openRoute(r) {
  if (PLAYING) demoPlay().catch(() => {});
  const [what, arg] = r.split(":");
  const id = Number(arg);
  const inLibrary = () => { view = "library"; document.querySelectorAll(".side button[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === "library")); };
  if (what === "album") { inLibrary(); return viewAlbum(id); }
  if (what === "artist") { inLibrary(); return viewArtist(id); }
  if (what === "playlist") { inLibrary(); return viewPlaylist(id); }
  if (what === "library") return go("library", arg || undefined);
  if (what === "recap") { view = "stats"; document.querySelectorAll(".side button[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === "stats")); return viewRecap(); }
  if (what === "jam") return viewJam();
  if (what === "podcasts") return go("podcasts");
  if (what === "show") { go("podcasts"); return viewShow(arg); }
  if (what === "books") return go("books");
  if (what === "book") { go("books"); return viewBook(arg); }
  if (what === "bookstab") { go("books"); return viewBooks(null, arg); }
  if (what === "author") { go("books"); return viewAuthor(decodeURIComponent(r.slice(7))); }
  if (what === "collection") { go("books"); return viewBookCollection(arg); }
  if (what === "nowplaying") { go("discover"); return setTimeout(openNowPlaying, 1500); }
  if (what === "help") return viewHelp(arg);
  return go(["discover", "stats", "settings", "downloads"].includes(what) ? what : "discover");
}

// --- first start: the setup wizard (0.9.11) ---------------------------------------------------
// Shown over the whole window on a new install (status.setup_needed), or after a restore
// (go=restored). Every step saves at once, so closing the window halfway loses nothing.
const SETUP_STEPS = ["Welcome", "Your name", "YouTube Music", "Music folder", "Backups", "This PC", "Phones & TVs", "Done"];
function setupShell(step, ...body) {
  let box = $("setup");
  if (!box) { box = h("div", { id: "setup", class: "setup" }); document.body.append(box); }
  const dots = step === null ? null : h("div", { class: "setup-dots" },
    SETUP_STEPS.map((label, i) => h("span", { class: i < step ? "done" : i === step ? "on" : "", title: label })));
  box.replaceChildren(h("div", { class: "setup-card" },
    h("div", { class: "setup-brand" }, h("img", { src: "logo.svg", alt: "" }), "Dielify"), dots, ...body));
  box.scrollTop = 0;
  const first = box.querySelector("input[type=text]");
  if (first) first.focus();
}
function closeSetup() { const box = $("setup"); if (box) box.remove(); }
const setupNav = (back, next, nextLabel = "Next", plain = false) => h("div", { class: "setup-nav" },
  back ? h("button", { onclick: back }, icon("back", "ico lead"), "Back") : h("span"),
  h("button", { class: plain ? "" : "primary", onclick: next }, nextLabel));
const setupHelp = (id, label = "More help") => h("button", { class: "link", onclick: () => viewHelp(id, true) }, label);
const setupSave = async (body) => { try { await api("/api/desktop/settings", { method: "PUT", body }); } catch (e) { toast(e.message, 6000); } };

async function setupStep(step) {
  const s = await refreshStatus();
  const app = desktopApp();
  const next = () => setupStep(step + 1);
  const back = () => setupStep(step - 1);
  const p = s.profiles.find((x) => x.name === s.active_profile) || { youtube_signed_in: false, library_path: s.library_root };
  if (step === 0) return setupShell(0,
    h("h1", {}, "Welcome to Dielify"),
    h("p", { class: "lead" }, "Your music from YouTube Music, kept on this PC: it plays here, on your phones and on your TVs, even with no internet."),
    h("p", { class: "muted" }, "Setting up takes about five minutes. You need your Google account with YouTube Music Premium."),
    h("div", { class: "setup-choices" },
      h("button", { class: "choice primary", onclick: next }, h("b", {}, "Set up Dielify"), h("span", {}, "A fresh start on this PC")),
      h("button", { class: "choice", onclick: setupRestore }, h("b", {}, "Restore from a backup"),
        h("span", {}, "Moving to a new PC, or starting again? Bring back your people, playlists and history"))));
  if (step === 1 && !s.setup_needed) return setupShell(1, h("h1", {}, "Your name"),
    h("p", { class: "muted" }, `Dielify is set up for ${s.active_profile}. Add more people in Settings > People & phones.`), setupNav(back, next));
  if (step === 1) {
    const input = h("input", { type: "text", value: s.active_profile === "default" ? "" : s.active_profile, placeholder: "e.g. sam", maxlength: 40 });
    const save = async () => {
      const name = input.value.trim();
      if (!name) return toast("Type a name first");
      try { await api("/api/desktop/setup/name", { method: "POST", body: { name } }); next(); }
      catch (e) { toast(e.message, 6000); }
    };
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") save(); });
    return setupShell(1, h("h1", {}, "What's your name?"),
      h("p", { class: "muted" }, "Your music, likes and playlists go under this name. Letters and numbers, no spaces. Other people can be added later, each with their own library."),
      input, setupNav(back, save));
  }
  if (step === 2) {
    const signIn = async (e) => {
      if (!app) return toast("Sign in from the Dielify app on the PC, not from a browser.");
      e.target.disabled = true;
      toast("A sign-in window has opened. Sign in there.", 6000);
      const r = await app.sign_in(s.active_profile, false);
      if (r.ok) toast(`Signed in as ${r.account}`);
      else if (r.error) toast(r.error, 8000);
      setupStep(2);
    };
    return setupShell(2, h("h1", {}, "Sign in to YouTube Music"),
      p.youtube_signed_in
        ? h("p", { class: "ok big" }, "Signed in ✓")
        : h("ol", { class: "setup-steps" },
            h("li", {}, "Press Sign in. A window opens on YouTube Music."),
            h("li", {}, "Sign in with your Google account as usual."),
            h("li", {}, "When your YouTube Music home page shows, press the ", h("b", {}, "Use this account"), " bar at the top.")),
      h("div", { class: "row" }, h("button", { class: p.youtube_signed_in ? "" : "primary", onclick: signIn }, p.youtube_signed_in ? "Sign in again" : "Sign in")),
      h("p", { class: "muted small" }, "Dielify keeps the sign-in encrypted on this PC, readable only by your Windows account. It never leaves this PC."),
      setupNav(back, next, p.youtube_signed_in ? "Next" : "Skip for now", !p.youtube_signed_in));
  }
  if (step === 3) return setupShell(3, h("h1", {}, "Where your music goes"),
    h("p", { class: "muted" }, "Songs are saved as normal music files with their covers, in folders by artist and album. A big drive is best: a thousand songs take about 8 GB."),
    h("div", { class: "setup-value" }, s.library_root),
    app ? h("div", { class: "row" }, h("button", { onclick: async () => {
      const dir = await app.pick_folder();
      if (dir) { await setupSave({ library_root: dir }); setupStep(3); }
    } }, "Choose another folder…")) : null,
    setupNav(back, next));
  if (step === 4) return setupShell(4, h("h1", {}, "Backups"),
    h("p", { class: "muted" }, "Once a day Dielify copies its own data: people, likes, playlists, history, settings and logins. Not the music files themselves, which carry their own details. The last 14 copies are kept."),
    s.backup_folder
      ? [h("div", { class: "setup-value" }, s.backup_folder),
         h("div", { class: "row" },
           app ? h("button", { onclick: async () => {
             const dir = await app.pick_folder();
             if (dir) { await setupSave({ backup_folder: dir }); setupStep(4); }
           } }, "Choose another folder…") : null,
           h("button", { class: "link", onclick: async () => { await setupSave({ backup_folder: "" }); setupStep(4); } }, "Turn backups off")),
         h("p", { class: "muted small" }, "Tip: a folder on another drive (or a cloud folder like OneDrive) keeps the backups safe if this drive fails.")]
      : [h("p", { class: "warn" }, "Backups are off."),
         h("div", { class: "row" }, h("button", { class: "primary", onclick: async () => { await setupSave({ backup_folder: s.backup_suggested }); setupStep(4); } },
           `Turn on (${s.backup_suggested})`))],
    setupNav(back, next));
  if (step === 5) {
    const tick = (key, on, label, help) => h("label", { class: "setup-tick" },
      h("input", { type: "checkbox", checked: on, onchange: async (e) => { await setupSave({ [key]: e.target.checked }); } }),
      h("span", {}, h("b", {}, label), h("span", { class: "muted small" }, help)));
    return setupShell(5, h("h1", {}, "This PC"),
      h("p", { class: "muted" }, "Phones and TVs play from this PC, so it helps if Dielify is always running."),
      tick("start_with_windows", s.start_with_windows, "Start with Windows", "Dielify waits in the tray (by the clock) when you sign in to Windows."),
      tick("keep_awake", s.keep_awake, "Keep this PC awake", "Windows won't sleep while idle, so your phone can always reach it. The screen can still turn off."),
      setupNav(back, next));
  }
  if (step === 6) return setupShell(6, h("h1", {}, "Phones and TVs"),
    h("p", { class: "muted" }, "Each phone signs in with a phone login made here. You can do this now or later in Settings > People & phones."),
    h("div", { class: "setup-choices" },
      h("button", { class: "choice", onclick: async () => {
        const name = prompt("Name for this phone login (e.g. your first name):", s.active_profile);
        if (!name) return;
        try { setupPassword(await api("/api/desktop/phone-users", { method: "POST", body: { name: name.trim() } })); }
        catch (e) { toast(e.message, 6000); }
      } }, h("b", {}, "Add a phone"), h("span", {}, "Make a phone login, then install the app on the phone")),
      h("button", { class: "choice", onclick: () => viewHelp("tv", true) }, h("b", {}, "Add a TV"), h("span", {}, "How to put Dielify on a Google TV"))),
    h("p", { class: "muted small" }, "Away from home, phones reach this PC through Tailscale. ", setupHelp("away", "How to set it up")),
    setupNav(back, next));
  return setupShell(7, h("h1", {}, "All set"),
    h("p", { class: "lead" }, p.youtube_signed_in
      ? "Discover shows your YouTube Music home. Search at the top for any song, album or artist: press play to listen, or the download button to keep it."
      : "Sign in to YouTube Music in Settings > Music & YouTube when you're ready: until then Dielify plays the music already in your folder."),
    h("p", { class: "muted" }, "Help is in the side bar whenever you need it: adding people and kids accounts, phones, TVs, backups."),
    setupNav(back, finishSetup, "Start listening"));
}

// the password page, inside the wizard (showPassword's Done would leave it)
function setupPassword(login) {
  setupShell(6, h("h1", {}, "Phone login"),
    h("p", {}, "Install Dielify on the phone, then type these into it. The password is shown only this once."),
    h("ol", { class: "setup-steps" },
      h("li", {}, "On the phone, open the web browser at ", h("b", {}, "github.com/dielman/dielify-releases/releases/latest"), "."),
      h("li", {}, "Under Assets, tap the Dielify .apk file, open it and allow installing. If Play Protect offers to scan it, let it."),
      h("li", {}, "Open Dielify, type the details below and Sign in. Allow Nearby devices when asked.")),
    [...(status.addresses || [])].sort((x, y) => /\/\/100\./.test(x) - /\/\/100\./.test(y)).map((a) => h("div", { class: "setting" },
      h("div", { class: "label" }, /^http:\/\/100\./.test(a) ? "Tailscale address" : "Home address"), h("div", { class: "value" }, a.replace(/^http:\/\//, "")))),
    h("div", { class: "setting" }, h("div", { class: "label" }, "Phone login name"), h("div", { class: "value secret" }, login.name)),
    h("div", { class: "setting" }, h("div", { class: "label" }, "Password"), h("div", { class: "value secret" }, login.password)),
    setupNav(null, () => setupStep(6), "Done"));
}

async function finishSetup() {
  try { await api("/api/desktop/setup/done", { method: "POST" }); } catch (e) { return toast(e.message, 6000); }
  closeSetup();
  await refreshStatus();
  go(status.offline ? "library" : "discover");
}

async function setupRestore() {
  const app = desktopApp();
  let file = null;
  const paint = () => setupShell(0, h("h1", {}, "Restore from a backup"),
    h("p", { class: "muted" }, "Choose a Dielify backup (a file named dielify-backup-… .zip). Dielify restarts, puts the backup back, and shows what came back."),
    status.setup_needed ? null : h("p", { class: "warn" }, "This replaces Dielify's data on this PC with the backup's. A copy of today's data is kept next to the backup."),
    h("ol", { class: "setup-steps" },
      h("li", {}, "Copy your backup folder to this PC first if it's on a stick or another drive (or choose it there)."),
      h("li", {}, "Put your music folder where it was, or choose its new place after the restore.")),
    file ? h("div", { class: "setup-value" }, file) : null,
    h("div", { class: "row" }, app
      ? h("button", { class: file ? "" : "primary", onclick: async () => { file = await app.pick_backup() || file; paint(); } }, file ? "Choose another…" : "Choose backup file…")
      : h("p", { class: "warn" }, "Restore from the Dielify app on the PC.")),
    setupNav(() => setupStep(0), async (e) => {
      if (!file) return toast("Choose a backup file first");
      e.target.disabled = true;
      const r = await app.restore_backup(file);
      if (!r.ok) { e.target.disabled = false; return toast(r.error, 8000); }
      setupShell(null, h("h1", {}, "Restoring…"), h("p", { class: "muted" }, "Dielify closes and opens again by itself in a few seconds."));
    }, "Restore and restart"));
  paint();
}

// after a restore: what came back, and what needs doing on this PC
async function setupRestored() {
  let r;
  try { r = await api("/api/desktop/setup/restored"); } catch (e) { return setupShell(null, h("h1", {}, "Restored"), h("p", { class: "warn" }, e.message), setupNav(null, finishSetup, "Continue")); }
  const s = await refreshStatus();
  const app = desktopApp();
  const missing = r.songs - r.files_found;
  const line = (ok, text, ...more) => h("div", { class: "setup-check" }, h("span", { class: ok ? "ok" : "warn" }, ok ? "✓" : "!"), h("div", {}, text, ...more));
  const n = (x, one) => `${x.toLocaleString()} ${one}${x === 1 ? "" : "s"}`;
  setupShell(null, h("h1", {}, "Your backup is back"),
    line(true, `${n(r.people.length, "person")}: ${r.people.map((p) => p.name + (p.role === "child" ? " (kids account)" : "")).join(", ")}`),
    line(true, `${n(r.songs, "song")}, ${n(r.playlists, "playlist")}, ${n(r.plays, "play")} of history`),
    line(!missing, missing
      ? `${n(missing, "song")} aren't in the music folder (${r.library_root}). If the music is somewhere else on this PC, choose that folder.`
      : `All the music files are in ${r.library_root}`,
      missing && app ? h("div", {}, h("button", { onclick: async () => {
        const dir = await app.pick_folder();
        if (dir) { await setupSave({ library_root: dir }); setupRestored(); }
      } }, "Choose the music folder…")) : null),
    ...r.people.filter((p) => p.youtube !== null).map((p) => line(p.youtube, p.youtube
      ? `${p.name}'s YouTube sign-in works`
      : `${p.name} needs to sign in to YouTube again (sign-ins only move with the same Windows account)`,
      !p.youtube && app && p.name === s.active_profile ? h("div", {}, h("button", { class: "primary", onclick: async () => {
        toast("A sign-in window has opened. Sign in there.", 6000);
        const res = await app.sign_in(p.name, false);
        if (!res.ok && res.error) toast(res.error, 8000);
        setupRestored();
      } }, "Sign in")) : null)),
    r.phone_logins ? line(r.phone_logins_readable === r.phone_logins, r.phone_logins_readable === r.phone_logins
      ? `${n(r.phone_logins, "phone login")} still work${r.phone_logins === 1 ? "s" : ""}`
      : `Phone logins don't work on this PC: make new ones in Settings > People & phones, and sign the phones in again`) : null,
    setupNav(null, finishSetup, "Start listening"));
}

// --- help pages ----------------------------------------------------------------------------------
function viewHelp(topic, fromSetup = false) {
  const t = HELP.find((x) => x.id === topic);
  const draw = (block) => {
    if (typeof block === "string") return h("p", {}, block);
    const [kind, ...rest] = block;
    if (kind === "steps") return h("ol", { class: "help-steps" }, rest.map((x) => h("li", {}, x)));
    if (kind === "need") return h("div", { class: "help-need" }, h("b", {}, "You need"), h("ul", {}, rest.map((x) => h("li", {}, x))));
    if (kind === "note") return h("div", { class: "help-note" }, rest[0]);
    if (kind === "go") return fromSetup ? null : h("div", { class: "row" }, h("button", { onclick: () => {
      const [what, tab] = rest[1].split(":");
      if (what === "settings") { settingsTab = tab || 0; go("settings"); } else openRoute(rest[1]);
    } }, rest[0]));
    return null;
  };
  if (fromSetup) {  // inside the wizard: the page, then back to where you were
    const step = SETUP_STEPS.indexOf("Phones & TVs");
    return setupShell(step, h("h1", {}, t.title), h("div", { class: "help" }, t.blocks.map(draw)), setupNav(() => setupStep(step), () => setupStep(step), "Back to setup"));
  }
  view = "help";
  document.querySelectorAll(".side button[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === "help"));
  if (!t) {
    enter("help", "Help", () => viewHelp());
    return show(h("h1", {}, "Help"),
      h("div", { class: "help-list" }, HELP.map((x) => h("button", { class: "help-topic", onclick: () => viewHelp(x.id) },
        h("b", {}, x.title), h("span", { class: "muted" }, x.short)))),
      h("div", { class: "row", style: "margin-top:16px" }, h("button", { onclick: () => setupStep(0) }, "Run the setup again")));
  }
  enter(`help:${t.id}`, t.title, () => viewHelp(t.id), true);
  show(h("div", { class: "row" }, backButton("Help", () => viewHelp())), h("h1", {}, t.title), h("div", { class: "help" }, t.blocks.map(draw)));
}

// --- start ----------------------------------------------------------------------------------------
if (!KEY) show(h("p", { class: "pad warn" }, "Open Dielify from its desktop app."));
else {
  // opens on Discover; in offline mode (no YouTube) on your library instead
  refreshStatus().then(() => {
    if (GO !== "restored") GO ? openRoute(GO) : go(status.offline ? "library" : "discover");
    else go("library");
    if (GO === "restored") setupRestored();           // the wizard restarted Dielify into a restore
    else if (GO && GO.startsWith("setup")) setupStep(Number(GO.split(":")[1]) || 0);  // screenshots
    else if (status.setup_needed) setupStep(0);       // a new install
  }).catch(() => go("library"));
  pollDownloads(); remoteConnect(); refreshRatings(); paintSide();
  $("update-pill").addEventListener("click", () => go("settings"));
  // the app checks in the background shortly after starting; pick up the result
  setTimeout(() => api("/api/desktop/update").then(showUpdatePill).catch(() => {}), 45000);
}
