// Only the selected exercise is fetched. The embedding page receives status, never model data.
const $ = selector => document.querySelector(selector);
const embedded = parent !== window;
const params = new URLSearchParams(location.search);
const id = params.get('movekit');
const slug = params.get('slug');
const canvas = $('canvas');
const time = $('#time');
const phase = $('#phase');
const play = $('#play');
let atlas, duration, raf = 0, last;
const label = word => word.replace(/([a-z])([A-Z])/g, '$1 $2').replaceAll('-', ' ')
  .replace(/^./, c => c.toUpperCase());

function notify(state) {
  if (embedded) parent.postMessage('3d-hem:' + state, '*');
}

async function read(path, binary = false) {
  const response = await fetch(path, { credentials: 'omit', referrerPolicy: 'no-referrer' });
  if (!response.ok) throw new Error(path);
  return binary ? response.arrayBuffer() : response.json();
}

async function resolveRecipe() {
  if (params.getAll('movekit').length !== 1 || params.getAll('slug').length !== 1) return;
  const { entries } = await read('crosswalk.json');
  const links = entries.filter(row => row.id === id);
  if (links.length !== 1 || links[0].slug !== slug) return;
  return /^(?:exercises|integrations\/movekit\/recipes)\/([a-z0-9-]+)\.json$/.exec(links[0].recipe)?.[1];
}

function pause() {
  cancelAnimationFrame(raf);
  raf = 0;
  play.textContent = 'Play';
}

function unavailable(message) {
  pause();
  $('#player').hidden = true;
  $('#status').textContent = message;
  $('#status').hidden = false;
  atlas?.dispose();
  atlas = null;
  notify('unavailable');
}

function draw(t) {
  atlas.time = t;
  atlas.draw();
  time.value = t;
  const frame = atlas.frame;
  phase.value = frame.phase;
  $('#clock').textContent = t.toFixed(1) + ' / ' + duration.toFixed(1) + 's';
  time.setAttribute('aria-valuetext', label(frame.phase) + ', ' + t.toFixed(1) + ' seconds');
  const groups = (frame.muscles || atlas.clip.muscles).primary;
  const roles = groups.length ? 'Primary · ' + groups.map(label).join(', ') : 'Full body';
  if ($('#roles').textContent !== roles) $('#roles').textContent = roles;
}

function tick(now) {
  const t = Math.min(duration, atlas.time + Math.max(0, now - last) * Number($('#rate').value) / 1000);
  last = now;
  draw(t);
  if (t >= duration) pause();
  else raf = requestAnimationFrame(tick);
}

function showPage(clip) {
  document.body.classList.add('standalone');
  $('header').hidden = $('footer').hidden = false;
  $('h1').textContent = clip.title;
  const query = '?' + new URLSearchParams({ movekit: id, slug });
  $('#studio').href = './' + query;
  $('#recipe').href = 'https://agrim.github.io/exercise-markup-language/' + query;
  const src = new URL('embed.html' + query, location.href).href.replaceAll('&', '&amp;');
  const box = $('textarea');
  box.value = [
    '<iframe title="Interactive 3D Human Exercise Model #' + id + '"',
    '  src="' + src + '"',
    '  width="100%" height="420" loading="lazy"',
    '  sandbox="allow-scripts" referrerpolicy="no-referrer"></iframe>',
    '<p><a href="https://github.com/agrim/exercise-markup-language">EML</a> ·',
    '<a href="https://github.com/agrim/3d-human-exercise-model">3D Human Exercise Model</a> ·',
    'Exercise ID from <a href="https://movekit.com">MoveKit</a>',
    '(<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>) linked to EML.</p>'
  ].join('\n');
  $('#copy').onclick = async () => {
    try {
      await navigator.clipboard.writeText(box.value);
      $('#copied').textContent = 'Copied';
    } catch {
      box.select();
      $('#copied').textContent = 'HTML selected. Copy it from the text field.';
    }
  };
}

async function start() {
  const key = await resolveRecipe();
  if (!key) return unavailable('No exercise matches this MoveKit ID and slug.');
  const [clip, { Atlas }, { adjustCamera }, ...assets] = await Promise.all([
    read('clips/' + key + '.json'), import('./mesh.js'), import('./camera-controls.js'),
    read('model.json'), read('vertices.bin', true), read('indices.bin', true), read('equipment.json')
  ]);
  if (clip.id !== key || clip.eml !== '1.1' || !(clip.duration > 0)) {
    return unavailable('The movement does not match the linked recipe.');
  }
  document.title = clip.title + ' · Interactive 3D Human Exercise Model';
  if (!embedded) showPage(clip);
  $('#credit').textContent = 'EML · MoveKit #' + id;
  $('#status').hidden = true;
  $('#player').hidden = false;
  canvas.setAttribute('aria-label', clip.title + '. Drag to rotate or use the camera buttons.');
  atlas = new Atlas(canvas, ...assets);
  atlas.setClip(clip);
  duration = clip.duration;
  time.max = duration;
  const endpoints = new Map(clip.frames.map(frame => [frame.phase, frame.time]));
  for (const name of endpoints.keys()) phase.add(new Option(label(name), name));
  phase.onchange = () => { pause(); draw(endpoints.get(phase.value)); };
  time.oninput = () => { pause(); draw(Number(time.value)); };
  play.onclick = () => {
    if (raf) return pause();
    if (atlas.time >= duration) draw(0);
    play.textContent = 'Pause';
    last = performance.now();
    raf = requestAnimationFrame(tick);
  };
  for (const button of document.querySelectorAll('[data-view]')) {
    button.onclick = () => atlas.camera(button.dataset.view);
  }
  for (const button of document.querySelectorAll('[data-zoom]')) {
    button.onclick = () => adjustCamera(atlas, button.dataset.zoom);
  }
  canvas.addEventListener('webglcontextlost', () => unavailable('3D graphics interrupted. Reload to retry.'));
  document.addEventListener('visibilitychange', pause);
  window.addEventListener('pagehide', pause);
  matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', pause);
  new IntersectionObserver(entries => {
    if (!entries.at(-1).isIntersecting) pause();
  }).observe(canvas);
  draw(0);
  notify('ready');
}

start().catch(() => unavailable('Could not load this view. Check the connection and WebGL 2 support.'));
