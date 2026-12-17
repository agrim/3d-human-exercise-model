import { Atlas } from './mesh.js';
import { adjustCamera } from './camera-controls.js';
import { initial, inspect } from './project.js';

const $ = id => document.getElementById(id);
const label = value => value.replace(/([a-z])([A-Z])/g,'$1 $2').replaceAll('-', ' ')
  .replace(/^./, c => c.toUpperCase());
const normalize = text => text.normalize('NFD').replace(/\p{Mark}/gu,'').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim();
const element = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
const on = (id, fn) => $(id).addEventListener('click', fn);

$('workspace').innerHTML = `
  <aside aria-label="Exercise library">
    <button id="mobile" aria-expanded="false">Browse exercises ▾</button>
    <div class="controls">
      <div class="row"><small>Exercises</small><span id="count" role="status"></span></div>
      <input id="search" type="search" aria-label="Search exercises" placeholder="Name, muscle or gear">
      <label><input type="checkbox" id="linked"> MoveKit matches only</label>
    </div>
    <div id="results"></div>
  </aside>
  <section class="stage" aria-label="3D exercise viewer">
    <div class="row"><h2 id="title"></h2><span id="phase"></span></div>
    <canvas id="canvas" role="img" aria-describedby="instructions"></canvas>
    <div id="message" role="status">Loading the model…</div>
    <div class="tools">
      <button data-camera="front">Front</button><button data-camera="side">Side</button>
      <button data-camera="back">Back</button><button data-camera="recipe">Reset</button>
      <button data-camera="out" aria-label="Zoom out">−</button><button data-camera="in" aria-label="Zoom in">+</button>
    </div>
    <div class="transport"><button id="play" disabled>Play</button>
      <input type="range" id="time" aria-label="Movement time" min="0" step="0.01" value="0" disabled>
      <span id="clock"></span></div>
  </section>
  <article aria-label="Exercise details">
    <small id="number"></small>
    <p id="instructions"></p>
    <div><h3>Movement phases</h3><div id="steps"></div></div>
    <div><h3>Muscle roles</h3><div class="muscle"><span id="primary"></span></div><div class="muscle"><span id="secondary"></span></div></div>
    <div id="inspect"></div>
    <div id="links"></div>
  </article>`;
document.querySelector('footer').innerHTML = `
  <a href="ATTRIBUTION.md">V3 model credits</a> · <a href="LICENSE">EML license</a> ·
  <a href="crosswalk.json" download>Download ID crosswalk</a><br>
  Exercise data by <a href="https://movekit.com">MoveKit</a>, licensed under
  <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.
  Names, aliases and IDs are linked to independently authored EML movements.
  <a href="https://github.com/movekit-dev/exercise-database">Source database</a>.`;

async function get(path, binary = false) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(path);
  return binary ? response.arrayBuffer() : response.json();
}

let library, atlas, model, selected, clip, request = 0, raf = 0, started, visible = true;
const sibling = $('sibling').href;
const player = $('canvas');
const range = $('time');
function pause() {
  cancelAnimationFrame(raf);
  raf = 0;
  $('play').textContent = 'Play';
}
function showRoles(roles) {
  for (const key of ['primary','secondary']) {
    const text = (roles[key] || []).map(label).join(', ') || 'None';
    if ($(key).dataset.text !== text) {
      $(key).dataset.text = text;
      $(key).replaceChildren(element('b', label(key)), text);
    }
  }
}
function draw(t) {
  if (!clip || !atlas) return;
  atlas.time = t;
  atlas.draw();
  range.value = t;
  const phase = atlas.frame.phase;
  $('phase').textContent = label(phase);
  $('clock').textContent = t.toFixed(1) + ' / ' + clip.duration.toFixed(1) + ' s';
  range.setAttribute('aria-valuetext', label(phase) + ', ' + t.toFixed(1) + ' seconds');
  for (const button of $('steps').children) button.setAttribute('aria-pressed', button.dataset.phase === phase);
  showRoles(clip.frames.find(f => f.phase === phase)?.muscles || clip.muscles);
}
function tick(now) {
  if (document.hidden || !visible) return pause();
  const t = Math.min(clip.duration, (now - started) / 1000);
  draw(t);
  if (t === clip.duration) pause();
  else raf = requestAnimationFrame(tick);
}
on('play', () => {
  if (raf) return pause();
  if (atlas.time >= clip.duration || range.dataset.initial) draw(0);
  delete range.dataset.initial;
  started = performance.now() - atlas.time * 1000;
  $('play').textContent = 'Pause';
  raf = requestAnimationFrame(tick);
});
range.oninput = () => { delete range.dataset.initial; pause(); draw(Number(range.value)); };
for (const button of document.querySelectorAll('[data-camera]')) {
  button.onclick = () => {
    if (!clip || !atlas) return;
    const action = button.dataset.camera;
    if (['out','in'].includes(action)) adjustCamera(atlas, action);
    else atlas.camera(action);
  };
}
function unavailable() {
  pause();
  $('play').disabled = range.disabled = true;
  $('message').textContent = '3D view unavailable. You can still read the exercise and download its recipe.';
  player.style.visibility = 'hidden';
  document.querySelector('.tools').hidden = true;
  atlas?.dispose();
  atlas = null;
}
player.addEventListener('webglcontextlost', unavailable);
document.addEventListener('visibilitychange', pause);
window.addEventListener('pagehide', pause);
matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', pause);
new IntersectionObserver(entries => {
  visible = entries.at(-1).isIntersecting;
  if (!visible) pause();
}).observe(player);

function filter() {
  const tokens = normalize($('search').value).split(' ');
  const results = library.filter(r => (!$('linked').checked || r.movekit.length) &&
    tokens.every(t => r.search.includes(t)));
  $('count').textContent = results.length + ' / ' + library.length;
  $('results').replaceChildren(...results.map(r => {
    const a = element('a', r.title);
    a.href = '?id=' + r.id;
    if (r === selected) a.setAttribute('aria-current','true');
    a.append(element('span', r.muscles.primary.slice(0,2).map(label).join(' · ')));
    a.onclick = event => {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      history.pushState({}, '', a.href);
      $('mobile').setAttribute('aria-expanded','false');
      select();
    };
    return a;
  }));
  if (!results.length) $('results').append(element('p','No matches. Try another name or clear the filter.'));
}
$('search').oninput = $('linked').onchange = () => { if (library) filter(); };
on('mobile', () => {
  const open = $('mobile').getAttribute('aria-expanded') !== 'true';
  $('mobile').setAttribute('aria-expanded', open);
  if (open) $('search').focus();
});
async function select() {
  const token = ++request;
  pause();
  const params = new URLSearchParams(location.search);
  const key = params.get('movekit');
  const slug = params.get('slug');
  selected = key !== null ? library.find(r => r.movekit.some(m =>
    m.id === key && (slug === null || m.slug === slug))) :
    library.find(r => r.id === (params.get('id') ?? initial));
  filter();
  const current = $('results').querySelector('[aria-current]');
  if (current) $('results').scrollTop = current.offsetTop - $('results').clientHeight / 2;
  if (!selected) {
    $('phase').textContent = $('clock').textContent = "";
    $('title').textContent = 'No linked recipe';
    $('message').textContent = 'Choose another exercise from the library.';
    player.style.visibility = 'hidden';
    document.querySelector('article').hidden = true;
    $('play').disabled = range.disabled = true;
    clip = null;
    return;
  }
  const r = selected;
  $('sibling').href = sibling + (r.id === 'squat-and-curl' ? '' : '?id=' + r.id);
  $('title').textContent = r.title;
  player.setAttribute('aria-label', r.title);
  $('number').textContent = 'EML 1.1 / ' + r.id;
  $('instructions').textContent = r.instructions;
  $('inspect').replaceChildren();
  $('steps').replaceChildren();
  $('links').replaceChildren();
  for (const match of r.movekit) {
    const a = element('a', 'MoveKit #' + match.id + ' · ' + match.name + ' ↗');
    a.href = 'https://movekit.com/exercises/' + encodeURIComponent(match.slug);
    const embed = element('a', 'Preview player and copy embed HTML ↗');
    const query = new URLSearchParams({ movekit: match.id, slug: match.slug });
    embed.href = 'https://agrim.github.io/3d-human-exercise-model/embed.html?' + query;
    const p = element('p','');
    p.append(a, document.createElement('br'), embed);
    $('links').append(p);
  }
  showRoles(r.muscles);
  document.querySelector('article').hidden = false;
  document.querySelector('article').scrollTop = 0;
  $('phase').textContent = $('clock').textContent = '';
  $('play').disabled = range.disabled = true;
  $('message').textContent = 'Loading movement…';
  player.style.visibility = 'hidden';
  clip = null;
  try {
    const [doc, motion] = await Promise.all([get('recipes/' + r.id + '.json'), get('clips/' + r.id + '.json')]);
    if (token !== request) return;
    if (doc.id !== r.id || motion.id !== r.id) throw new Error('Unexpected exercise');
    clip = motion;
    for (const phase of doc.phases) {
      const samples = motion.frames.filter(f => f.phase === phase.id);
      const time = samples.at(-1).time;
      const button = element('button',label(phase.id));
      button.dataset.phase = phase.id;
      button.disabled = !atlas;
      button.onclick = () => { delete range.dataset.initial; pause(); draw(time); };
      $('steps').append(button);
    }
    inspect($('inspect'), doc, clip, model, atlas, label);
    if (!atlas) return unavailable();
    atlas.setClip(clip);
    range.max = clip.duration;
    $('play').disabled = range.disabled = false;
    $('message').textContent = '';
    player.style.visibility = 'visible';
    range.dataset.initial = "true";
    draw(clip.frames.filter(f => f.phase === doc.phases[0].id).at(-1).time);
  } catch (error) {
    if (token !== request) return;
    $('message').textContent = 'Could not load this movement. Reload to retry.';
    console.error(error);
  }
}

try {
  library = await get('catalog.json');
  for (const r of library) r.search = normalize([r.title,r.id,...r.equipment,
    ...[...r.muscles.primary,...(r.muscles.secondary || [])].map(label),
    ...r.movekit.flatMap(m => [m.id,m.name,...m.aliases])].join(' '));
  filter();
  try {
    const assets = await Promise.all([get('model.json'),get('vertices.bin',true),get('indices.bin',true),get('equipment.json')]);
    model = assets[0];
    atlas = new Atlas(player,...assets);
  } catch { unavailable(); }
  window.addEventListener('popstate', select);
  await select();
} catch {
  $('message').textContent = 'Could not load the exercise library. Reload to retry.';
}
