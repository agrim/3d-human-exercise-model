export const initial = 'squat-and-curl';

export function inspect(panel, doc, clip, model, atlas, label) {
  const selector = document.createElement('select');
  selector.id = 'group';
  selector.add(new Option('Show exercise roles', ''));
  selector.add(new Option('No highlights', 'none'));
  for (const group of (model?.groups || []).filter(g => !['neutral','bone','tendon','shell'].includes(g)).sort()) {
    selector.add(new Option(label(group), group));
  }
  selector.disabled = !atlas;
  const heading = document.createElement('label');
  heading.htmlFor = 'group';
  heading.textContent = 'Isolate a muscle group';
  const note = document.createElement('p');
  selector.onchange = () => {
    const group = selector.value;
    const roles = {primary: group === 'none' ? [] : [group], secondary: []};
    atlas.clip = group ? {...clip, muscles: roles, sideFocus: null,
      frames: clip.frames.map(frame => ({...frame, muscles: roles, sideGroups: []}))} : clip;
    atlas.draw();
    note.textContent = group && group !== 'none' ? label(group) + ' shown in red on both sides.' : '';
  };
  const link = document.createElement('a');
  link.className = 'download';
  link.href = 'recipes/' + doc.id + '.json';
  link.download = doc.id + '.json';
  link.textContent = 'Download EML ↓';
  panel.replaceChildren(heading, selector, note, link);
}
