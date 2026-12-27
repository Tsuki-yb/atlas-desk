const icons = {
  help:'M21 12A9 9 0 1 1 3 12a9 9 0 0 1 18 0 M9.5 9a2.6 2.6 0 0 1 5.1.6c0 2.2-2.6 2.2-2.6 4m0 2.7v.1',
  rail:'M3 4h18v16H3zM9 4v16', back:'M19 12H4m7-7-7 7 7 7', up:'m6 15 6-6 6 6',
  eye:'M2 12s3-7 10-7 10 7 10 7-3 7-10 7S2 12 2 12 M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  rays:'M12 2v20M2 12h20M5 5l14 14m0-14L5 19M8 3l8 18M3 8l18 8M3 16l18-8M8 21l8-18',
  trend:'M3 20h18M6 15V9m6 6V4m6 11v-3',
  atom:'M14 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M3 3c5-5 23 13 18 18S-2 8 3 3 M21 3C16-2-2 16 3 21S26 8 21 3',
  book:'M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15',
  flask:'M8 3h8m-6 0v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3M7 14q3-2 6 0 2 1 4 0',
  sun:'M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5M17.5 17.5 19 19M5 19l1.5-1.5M17.5 6.5 19 5',
  moon:'M20 15A9 9 0 0 1 9 3a9 9 0 1 0 11 12Z',
  cube:'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5',
  layers:'M12 3 2 8l10 5 10-5z M2 12l10 5 10-5 M2 16l10 5 10-5',
  switch:'m8 9 4-4 4 4m-8 6 4 4 4-4', right:'m9 6 6 6-6 6', down:'m6 9 6 6 6-6',
  grid:'M5 3h3q2 0 2 2v3q0 2-2 2H5q-2 0-2-2V5q0-2 2-2Z M16 3h3q2 0 2 2v3q0 2-2 2h-3q-2 0-2-2V5q0-2 2-2Z M5 14h3q2 0 2 2v3q0 2-2 2H5q-2 0-2-2v-3q0-2 2-2Z M16 14h3q2 0 2 2v3q0 2-2 2h-3q-2 0-2-2v-3q0-2 2-2Z',
  projects:'M3 10V6a2 2 0 0 1 2-2h5l3 3h6a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 11h18',
  terminal:'M5 4h14q3 0 3 3v10q0 3-3 3H5q-3 0-3-3V7q0-3 3-3Z M6.5 9l3.5 3-3.5 3m6 0h5',
  play:'M6 5a1.5 1.5 0 0 1 2.3-1.3l12 7a1.5 1.5 0 0 1 0 2.6l-12 7A1.5 1.5 0 0 1 6 19Z',
  folder:'M3 7V5q0-1 1-1h5l2 3h9q1 0 1 1v10q0 2-2 2H5q-2 0-2-2z M3 10h18',
  work:'M4 7h16q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V9q0-2 2-2 M8 7V4h8v3M2 12q10 4 20 0M12 12v4',
  code:'m8 7-5 5 5 5m8-10 5 5-5 5M14 4l-4 16', out:'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5m-9 5v10M7.5 4.5l9 5',
  asset:'M6 4h12q3 0 3 3v10q0 3-3 3H6q-3 0-3-3V7q0-3 3-3Z M3 16l5-5 4 4 3-3 6 6 M17 8.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0',
  star:'m12 2 3.1 6.4 7 1-5 5 1.2 7-6.3-3.3-6.3 3.3 1.2-7-5-5 7-1Z',
  archive:'M3 4h18v5H3z M5 9v11h14V9M10 13h4', diagonal:'M6 18 18 6M7 6h11v11',
  spark:'M10 3q1 8 9 9-8 1-9 9-1-8-9-9 8-1 9-9Z M19 2v6M16 5h6M20 16v4M18 18h4',
  gear:'M10 3h4l.6 2.3 2 .9 2.4-1 2 3.5-1.8 1.7v3.2l1.8 1.7-2 3.5-2.4-1-2 .9L14 21h-4l-.6-2.3-2-.9-2.4 1-2-3.5 1.8-1.7v-3.2L3 8.7l2-3.5 2.4 1 2-.9z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
  shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5z M8 12l3 3 5-6',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M16 16l5 5',
  refresh:'M20 10a8 8 0 0 0-14-4L3 9m0-6v6h6M4 14a8 8 0 0 0 14 4l3-3m-6 0h6v6',
  plus:'M5 12h14M12 5v14', filter:'M3 7h4m4 0h10M3 17h10m4 0h4M11 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0', close:'m6 6 12 12m0-12L6 18',
  sort:'M4 6h11M4 11h8M4 16h5M18 6v14m-4-4 4 4 4-4',
  copy:'M11 9h8q2 0 2 2v8q0 2-2 2h-8q-2 0-2-2v-8q0-2 2-2Z M15 5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2', edit:'M4 16 17 3l4 4L8 20l-5 1z M14 6l4 4',
  open:'M3 17V5h7l2 3h7v3M3 19l3-8h16l-3 8z',
  link:'m10 14 4-4m-6 2-2 2a4 4 0 0 0 6 6l3-3m1-5 2-2a4 4 0 0 0-6-6L9 7',
  file:'M5 3h9l5 5v13H5zM14 3v6h5M9 13h6m-6 4h5',
  clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
  check:'m5 12 4 4 10-10', list:'M4 6h1m4 0h11M4 12h1m4 0h11M4 18h1m4 0h11',
  alert:'M12 3 2 20h20zM12 9v4m0 3v.2', box:'M3 8h18v12H3z M3 8l3-4h12l3 4M9 12h6'
};
function icon(name, size=18, solid=false) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="${solid?'currentColor':'none'}" stroke="currentColor" stroke-width="${size < 17 ? 1.9 : 1.75}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[name]||icons.folder}"/></svg>`;
}
function mountain(){
  return '';
}

function folio(kind){
  const id = 'folio-' + kind;
  return `<div class="folio ${kind}"><svg viewBox="0 0 220 125" aria-hidden="true">
    <defs>
      <linearGradient id="${id}-cover" x1=".12" y1="0" x2=".72" y2="1">
        <stop stop-color="var(--shine)"/><stop offset=".55" stop-color="var(--tone)"/><stop offset="1" stop-color="var(--depth)"/>
      </linearGradient>
      <linearGradient id="${id}-edge" x2=".8" y2="1">
        <stop stop-color="#fff" stop-opacity=".84"/><stop offset="1" stop-color="#cfd5ff" stop-opacity=".15"/>
      </linearGradient>
      <radialGradient id="${id}-shadow">
        <stop stop-color="#0a0a30" stop-opacity=".36"/><stop offset="1" stop-color="#0a0a30" stop-opacity="0"/>
      </radialGradient>
    </defs>
    <ellipse cx="112" cy="107" rx="75" ry="9" fill="url(#${id}-shadow)"/>
    <g transform="translate(51 10) rotate(-6 58 49)">
      <path d="M4 17Q4 9 12 9H40Q44 9 47 12L54 19H106Q114 19 114 27V81Q114 89 106 89H12Q4 89 4 81Z" fill="var(--depth)" stroke="var(--tone)"/>
      <g transform="rotate(13 62 51)">
        <rect x="24" y="7" width="80" height="64" rx="6" fill="#f6f8ff"/>
        <path d="M34 16h22m-22 6h51m-51 6h43" stroke="#bdc7f6" stroke-width="2.5" stroke-linecap="round"/>
      </g>
      <rect x="12" y="25" width="95" height="54" rx="5" fill="#d8deff"/>
      <path d="M1 40Q0 33 8 33H44Q48 33 53 30T62 27H114Q122 27 121 35L115 85Q114 93 106 93H14Q6 93 6 85Z" fill="url(#${id}-cover)" stroke="url(#${id}-edge)" stroke-width="1.4"/>
      <path d="M12 89Q85 74 119 30L115 85Q114 93 106 93H14Z" fill="#adb8ff" opacity=".17"/>
      <path d="M15 44H40" stroke="#fff" stroke-opacity=".87" stroke-width="3" stroke-linecap="round"/>
      <g transform="translate(78 57)" stroke="#fff" stroke-opacity=".95" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[kind]||icons.folder}"/></g>
    </g>
  </svg></div>`;
}
