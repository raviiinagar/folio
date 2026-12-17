const $ = (id) => document.getElementById(id);
let active = null;
let objectURL = null;
let lastFile = null;
function status(message, isError = false) {
  $('status').textContent = message;
  $('status').classList.toggle('error', isError);
}
function clearOutput() {
  $('preview').removeAttribute('src');
  $('download').removeAttribute('href');
  if (objectURL) URL.revokeObjectURL(objectURL);
  objectURL = null;
  $('result').hidden = true;
}
function setBusy(value) {
  document.body.classList.toggle('busy', value);
  $('dropzone').setAttribute('aria-busy', String(value));
  for (const id of ['choose', 'sample', 'retry']) $(id).disabled = value;
}
async function generate(file, sample = false) {
  if (active) return;
  active = new AbortController();
  const { signal } = active;
  clearOutput();
  $('welcome').hidden = false;
  $('retry').hidden = true;
  $('reset').hidden = false;
  lastFile = file;
  setBusy(true);
  status(sample ? 'Loading the sample resume…' : 'Reading your PDF and composing your portfolio…');
  try {
    if (sample) {
      const response = await fetch($('sample').dataset.pdf, { cache: 'no-store', signal });
      if (!response.ok) throw new Error('The sample could not be loaded. Please try again.');
      const pdf = await response.blob();
      if (signal.aborted) return;
      file = new File([pdf], 'resume.pdf', { type: 'application/pdf' });
      lastFile = file;
      status('Reading the sample PDF and composing its portfolio…');
    }
    if (!file) throw new Error('Choose one PDF resume to continue.');
    if (file.size > 5 * 1024 * 1024) throw new Error('Your PDF exceeds 5 MiB. Choose a smaller copy.');
    const form = new FormData();
    form.append('file', file);
    const response = await fetch('/api/portfolio', { method: 'POST', body: form, cache: 'no-store', signal });
    const data = await response.json();
    if (signal.aborted) return;
    if (!response.ok) throw new Error(data.error || 'Your PDF could not be processed. Please try again.');
    if (typeof data.html !== 'string') throw new Error('The portfolio could not be loaded. Please try again.');
    // A srcdoc fragment resolves against the upload page. A Blob has its own URL.
    objectURL = URL.createObjectURL(new Blob([data.html], { type: 'text/html;charset=utf-8' }));
    $('preview').src = objectURL;
    $('download').href = objectURL;
    $('actions').prepend($('reset'));
    $('sample').hidden = true;
    $('welcome').hidden = true;
    $('result').hidden = false;
    lastFile = null;
    status('');
    window.scrollTo(0, 0);
    $('download').focus();
  } catch (error) {
    if (signal.aborted) return;
    const message = error instanceof TypeError ? 'Could not reach the server. Check your connection and try again.'
      : error instanceof SyntaxError ? 'Could not read the response. Please try again.' : error.message;
    status(message, true);
    $('retry').hidden = false;
  } finally {
    if (!signal.aborted) {
      active = null;
      setBusy(false);
      $('file').value = '';
    }
  }
}
$('choose').addEventListener('click', () => $('file').click());
$('file').addEventListener('change', () => {
  if ($('file').files.length) generate($('file').files[0]);
});
$('sample').addEventListener('click', () => generate(null, true));
$('retry').addEventListener('click', () => generate(lastFile, !lastFile));
for (const event of ['dragenter', 'dragover']) $('dropzone').addEventListener(event, (e) => {
  e.preventDefault();
  if (!active) $('dropzone').classList.add('dragging');
});
for (const event of ['dragleave', 'drop']) $('dropzone').addEventListener(event, (e) => {
  e.preventDefault();
  $('dropzone').classList.remove('dragging');
});
$('dropzone').addEventListener('drop', (e) => {
  if (active) return;
  if (e.dataTransfer.files.length !== 1) return status('Drop one PDF resume at a time.', true);
  generate(e.dataTransfer.files[0]);
});
// Avoid navigating away if a file lands just outside the drop zone.
window.addEventListener('dragover', (e) => e.preventDefault());
window.addEventListener('drop', (e) => e.preventDefault());
$('reset').addEventListener('click', () => {
  active?.abort();
  active = null;
  setBusy(false);
  clearOutput();
  lastFile = null;
  $('file').value = '';
  $('retry').hidden = true;
  $('reset').hidden = true;
  $('feedback').append($('reset'));
  $('sample').hidden = !$('sample').dataset.pdf;
  $('welcome').hidden = false;
  status('');
  $('choose').focus();
});
window.addEventListener('pagehide', (event) => {
  if (!event.persisted && objectURL) URL.revokeObjectURL(objectURL);
});
