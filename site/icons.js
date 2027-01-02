// The icons beside the words of buttons and links (D-250): lines on 24 units, in the colour of the text around them. Each stands beside its
// word and never instead of it. They are the project's own drawings, so there is no file to load and no licence to name.
"use strict";

const ICONS = {
  bike: '<circle cx="5.5" cy="16" r="3.5"/><circle cx="18.5" cy="16" r="3.5"/><path d="M5.5 16L9 8.5h6.5l3 7.5M9 8.5l3.5 7.5h-7M12.5 16l3-7.5M14.5 6h2M7.5 6.5h3"/>',
  boat: '<path d="M3 14.5h18L18 19.5H6zM6.5 14.5V10h11v4.5M12 10V4.5M9 7h6"/>',
  bulb: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.5 1 2.5h6c0-1 .3-1.8 1-2.5A6 6 0 0 0 12 3z"/>',
  calendar: '<path d="M4 6h16v14H4zM4 10.5h16M8.5 3.5V8M15.5 3.5V8"/>',
  bus: '<path d="M4 5h16v12H4zM4 11.5h16M12 5v6.5M7.5 14.3h.01M16.5 14.3h.01M7 17v2.5M17 17v2.5"/>',
  car: '<path d="M3 17v-4.5h18V17zM5 12.5l2-5.5h10l2 5.5M6.5 14.8h.01M17.5 14.8h.01M5.5 17v2.5M18.5 17v2.5"/>',
  chart: '<path d="M4 20h16M7 20v-7M12 20V5M17 20v-10"/>',
  check: '<path d="M4.5 12.5l5 5L19.5 7"/>',
  copy: '<path d="M8 8h12v12H8zM16 8V4H4v12h4"/>',
  down: '<path d="M6 9.5l6 6 6-6"/>',
  feed: '<path d="M5 11a8 8 0 0 1 8 8M5 5a14 14 0 0 1 14 14M5.5 18.5h.01"/>',
  film: '<path d="M3 4h18v16H3zM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>',
  filter: '<path d="M3 5h18l-7 8v6l-4 2v-8z"/>',
  flag: '<path d="M5.5 21V4h13l-2.5 4.5 2.5 4.5h-13"/>',
  foot: '<circle cx="13" cy="4.5" r="1.8"/><path d="M12.5 8.5l-1 6.5 3.5 6M11.5 15l-3 6M12.5 8.5L8.5 11v3.5M12.5 8.5l3 3.5 3 .5"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c3 3 3 14 0 17M12 3.5c-3 3-3 14 0 17"/>',
  image: '<path d="M3 4h18v16H3zM8.5 9.5h.01M21 16l-5-5-9 9"/>',
  info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 7.5v.2"/>',
  list: '<path d="M5 6h.01M5 12h.01M5 18h.01M9 6h11M9 12h11M9 18h11"/>',
  mark: '<path d="M6.5 3.5h11V20L12 15.5 6.5 20z"/>',
  people: '<circle cx="9" cy="8.5" r="3.5"/><path d="M2.5 20c0-4 3-5.5 6.5-5.5s6.5 1.5 6.5 5.5M15.5 5.3a3.4 3.4 0 0 1 0 6.4M17.5 14.8c2.5.7 4 2.2 4 5.2"/>',
  plane: '<path d="M21 15.5v-2L13.5 9V4.5a1.5 1.5 0 0 0-3 0V9L3 13.5v2l7.5-2.3V18l-2 1.5V21l3.5-1 3.5 1v-1.5l-2-1.5v-4.8z"/>',
  play: '<path d="M7 4.5l12.5 7.5L7 19.5z"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  route: '<circle cx="6" cy="18" r="2.5"/><circle cx="18" cy="6" r="2.5"/><path d="M8.5 18H15a3 3 0 0 0 0-6H9a3 3 0 0 1 0-6h6.5"/>',
  scooter: '<circle cx="6" cy="17.5" r="2.5"/><circle cx="18" cy="17.5" r="2.5"/><path d="M14 5h3l1 10M8.5 17.5h5.5c0-3.5 1.5-5 3.600-5.5M4 11.5h6l1 6"/>',
  search: '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.3-4.3"/>',
  send: '<path d="M20.5 3.5L3.5 10.5l6.5 3 3 6.5zM20.5 3.5L10 13.5"/>',
  speech: '<path d="M4 5h16v11h-8.5L7 20v-4H4zM8 9h8M8 12h5"/>',
  star: '<path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1.1 5.9-5.3-2.9-5.3 2.9 1.1-5.9L3.5 9.7l5.9-.8z"/>',
  swap: '<path d="M8 20V4.5M4.5 8L8 4.5 11.5 8M16 4v15.5M12.5 16l3.5 3.5 3.5-3.5"/>',
  train: '<path d="M6 4h12v11.5a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2zM6 10.5h12M9 14h.01M15 14h.01M9 17.5L6.5 21M15 17.5l2.5 3.5"/>',
  again: '<path d="M19.5 12a7.5 7.5 0 1 1-2.3-5.4M19.5 3.5v4h-4"/>',
};

// The element with the icon before its words.
function iconed(el, name) {
  const box = document.createElement("span");
  box.innerHTML = `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name]}</svg>`;
  el.prepend(box.firstChild);
  return el;
}

// The signs of the places in their own colours, each only as a link to the channel (D-248) or to the code (D-254) there. The shapes are those of Simple Icons
// (CC0); the signs belong to the companies, and the frog to zabagit. Kick's is green on black, as they show it.
const PLACE_SIGNS = {
  twitch: '<path fill="#9146FF" d="M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714Z"></path>',
  kick: '<rect width="24" height="24" rx="4" fill="#000"></rect><path fill="#53FC18" transform="translate(4.8 4.8) scale(.6)" d="M1.333 0h8v5.333H12V2.667h2.667V0h8v8H20v2.667h-2.667v2.666H20V16h2.667v8h-8v-2.667H12v-2.666H9.333V24h-8Z"></path>',
  youtube: '<path fill="#fff" d="M8 7h9v10H8z"></path><path fill="#FF0000" d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"></path>',
  github: '<path fill="currentColor" d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12"></path>',          // black or white, as they allow it
  zabagit: '<g transform="scale(.75)"><ellipse cx="16" cy="20" rx="14" ry="10.5" fill="#3f9b3f"></ellipse><circle cx="9.5" cy="10.5" r="6.5" fill="#3f9b3f"></circle><circle cx="22.5" cy="10.5" r="6.5" fill="#3f9b3f"></circle><circle cx="9.5" cy="10.5" r="4.5" fill="#f4f4e8"></circle><circle cx="22.5" cy="10.5" r="4.5" fill="#f4f4e8"></circle><circle cx="10.5" cy="11" r="2.2" fill="#161616"></circle><circle cx="21.5" cy="11" r="2.2" fill="#161616"></circle><path d="M7 22 Q16 29 25 22" fill="none" stroke="#161616" stroke-width="2" stroke-linecap="round"></path></g>',
};

function signOf(place) {
  const s = document.createElement("span");
  s.className = "live-sign";
  s.innerHTML = `<svg width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">${PLACE_SIGNS[place]}</svg>`;
  return s;
}

// A link or a button to a place, with its sign before the words.
function signed(el, place) {
  if (el) el.prepend(signOf(place));
  return el;
}
