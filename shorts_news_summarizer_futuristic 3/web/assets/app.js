(() => {
  const $ = (id) => document.getElementById(id);
  const HISTORY_KEY = 'shortsInBrief.history.v1';
  let sourceMode = 'link';
  let currentResult = null;
  let selectedFile = null;
  const languageNames = { en: 'English', hi: 'Hindi', es: 'Spanish', fr: 'French', de: 'German', pt: 'Portuguese', it: 'Italian', ru: 'Russian', ja: 'Japanese', ko: 'Korean', zh: 'Chinese', ar: 'Arabic', bn: 'Bengali', pa: 'Punjabi', ta: 'Tamil', te: 'Telugu', ur: 'Urdu', unknown: 'Unidentified' };

  function showError(message) { $('errorBox').textContent = message; $('errorBox').classList.remove('hidden'); }
  function clearError() { $('errorBox').textContent = ''; $('errorBox').classList.add('hidden'); }
  function setMode(mode) {
    sourceMode = mode;
    $('linkTab').classList.toggle('active', mode === 'link'); $('uploadTab').classList.toggle('active', mode === 'upload');
    $('linkTab').setAttribute('aria-selected', String(mode === 'link')); $('uploadTab').setAttribute('aria-selected', String(mode === 'upload'));
    $('linkPane').classList.toggle('hidden', mode !== 'link'); $('uploadPane').classList.toggle('hidden', mode !== 'upload'); clearError();
  }
  $('linkTab').addEventListener('click', () => setMode('link'));
  $('uploadTab').addEventListener('click', () => setMode('upload'));
  $('summaryLength').addEventListener('input', e => $('lengthValue').textContent = `${e.target.value} words`);
  $('mediaFile').addEventListener('change', e => { selectedFile = e.target.files[0] || null; $('fileName').textContent = selectedFile ? `${selectedFile.name} · ${formatBytes(selectedFile.size)}` : 'No file selected'; clearError(); });
  $('pasteButton').addEventListener('click', async () => { try { $('videoUrl').value = await navigator.clipboard.readText(); } catch { $('videoUrl').focus(); showError('Clipboard access was blocked. Paste your link directly into the field.'); } });
  const dropzone = $('dropzone');
  ['dragenter', 'dragover'].forEach(name => dropzone.addEventListener(name, e => { e.preventDefault(); dropzone.classList.add('dragover'); }));
  ['dragleave', 'drop'].forEach(name => dropzone.addEventListener(name, e => { e.preventDefault(); dropzone.classList.remove('dragover'); }));
  dropzone.addEventListener('drop', e => { const file = e.dataTransfer.files[0]; if (file) { selectedFile = file; $('fileName').textContent = `${file.name} · ${formatBytes(file.size)}`; } });

  function formatBytes(bytes) { if (bytes < 1024) return `${bytes} B`; if (bytes < 1048576) return `${(bytes / 1024).toFixed(0)} KB`; return `${(bytes / 1048576).toFixed(1)} MB`; }
  function showLoading() { $('emptyState').classList.add('hidden'); $('resultsState').classList.add('hidden'); $('loadingState').classList.remove('hidden'); $('resultBadge').textContent = 'PROCESSING'; $('summarizeButton').disabled = true; $('summarizeButton').innerHTML = '<span class="button-icon">◌</span> Processing source…'; }
  function hideLoading() { $('loadingState').classList.add('hidden'); $('summarizeButton').disabled = false; $('summarizeButton').innerHTML = '<span class="button-icon">✳</span> Generate my briefing <span class="button-arrow">↗</span>'; }
  async function summarize() {
    clearError();
    const modelSize = $('modelSize').value;
    const maxWords = Number($('summaryLength').value);
    let endpoint, body, links = [];
    if (sourceMode === 'link') {
      links = $('videoUrl').value.split(/\n+/).map(value => value.trim()).filter(Boolean);
      if (!links.length) return showError('Paste at least one video URL to get started.');
      if (links.length > 10) return showError('You can process up to 10 links at once.');
      for (const link of links) {
        try { const parsed = new URL(link); if (!['http:', 'https:'].includes(parsed.protocol)) throw new Error(); }
        catch { return showError(`This does not look like a valid URL: ${link}`); }
      }
      if (links.length === 1) {
        endpoint = '/api/summarize-link';
        body = JSON.stringify({ url: links[0], model_size: modelSize, max_words: maxWords });
      } else {
        endpoint = '/api/summarize-links';
        body = JSON.stringify({ urls: links, model_size: modelSize, max_words: maxWords });
      }
    } else {
      if (!selectedFile) return showError('Choose a video or audio file first.');
      if (selectedFile.size > 200 * 1024 * 1024) return showError('This file exceeds the 200 MB upload limit.');
      endpoint = '/api/summarize-upload'; body = new FormData(); body.append('file', selectedFile); body.append('model_size', modelSize); body.append('max_words', String(maxWords));
    }
    showLoading(); $('workspace').scrollIntoView({ behavior: 'smooth', block: 'start' });
    $('loadingTitle').textContent = sourceMode === 'link' ? (links.length > 1 ? `Processing ${links.length} videos…` : 'Fetching the source…') : 'Preparing your media…';
    $('loadingMessage').textContent = 'Each video is transcribed and summarized in its detected spoken language. Multiple videos are processed one by one.';
    const loadingMessages = [ ['Listening for the signal…', 'Converting spoken audio into a transcript.'], ['Finding the important parts…', 'Building a concise briefing in the detected spoken language.'], ['Putting your briefing together…', 'Preparing key takeaways and the full transcript.'] ];
    let messageIndex = 0; const ticker = setInterval(() => { messageIndex = (messageIndex + 1) % loadingMessages.length; $('loadingTitle').textContent = loadingMessages[messageIndex][0]; $('loadingMessage').textContent = loadingMessages[messageIndex][1]; }, 6500);
    try {
      const response = await fetch(endpoint, { method: 'POST', headers: sourceMode === 'link' ? { 'Content-Type': 'application/json' } : undefined, body });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || 'The source could not be processed. Please try another file or link.');
      if (data.error) throw new Error(data.error);
      if (Array.isArray(data.results)) {
        const successful = data.results.filter(item => item.ok && !item.error);
        successful.forEach(saveHistory);
        renderBatchResults(data.results);
        $('resultsState').classList.remove('hidden'); $('emptyState').classList.add('hidden');
        $('resultBadge').textContent = `${successful.length}/${data.total} BRIEFINGS READY`;
        const failed = data.total - successful.length;
        if (failed) showError(`${failed} of ${data.total} link(s) could not be processed. The other results are shown below.`);
      } else {
        if (data.error) throw new Error(data.error);
        currentResult = data; renderResult(data); saveHistory(data);
        $('resultsState').classList.remove('hidden'); $('emptyState').classList.add('hidden'); $('resultBadge').textContent = 'BRIEFING READY';
      }
      $('resultHeading').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    } catch (error) { $('emptyState').classList.remove('hidden'); showError(error.message || 'Something went wrong. Please try again.'); $('resultBadge').textContent = 'NEEDS ATTENTION'; }
    finally { clearInterval(ticker); hideLoading(); }
  }
  $('summarizeButton').addEventListener('click', summarize);

  function renderBatchResults(results) {
    currentResult = null;
    $('singleResult').classList.add('hidden');
    const host = $('batchResults'); host.classList.remove('hidden'); host.replaceChildren();
    results.forEach((item, index) => {
      const card = document.createElement('article'); card.className = 'batch-result-card';
      const meta = document.createElement('div'); meta.className = 'batch-meta';
      const lang = item.language_code || 'unknown';
      meta.textContent = item.ok && !item.error ? `SOURCE ${String(index + 1).padStart(2, '0')} · ${(languageNames[lang] || lang).toUpperCase()}` : `SOURCE ${String(index + 1).padStart(2, '0')} · NEEDS ATTENTION`;
      const title = document.createElement('h4'); title.textContent = item.title || item.source || `Video ${index + 1}`;
      card.append(meta, title);
      if (!item.ok || item.error) {
        const err = document.createElement('p'); err.className = 'batch-error'; err.textContent = item.error || 'This link could not be processed.'; card.append(err);
      } else {
        const label = document.createElement('div'); label.className = 'result-section-label'; label.textContent = 'THE SHORT VERSION'; card.append(label);
        const summary = document.createElement('p'); summary.textContent = item.summary || 'No summary was produced.'; card.append(summary);
        const kpLabel = document.createElement('div'); kpLabel.className = 'result-section-label'; kpLabel.textContent = 'KEY TAKEAWAYS'; card.append(kpLabel);
        const points = document.createElement('ol'); points.className = 'batch-points';
        (item.key_points || []).forEach(point => { const li = document.createElement('li'); li.textContent = point; points.append(li); }); card.append(points);
        const details = document.createElement('details'); const summaryToggle = document.createElement('summary'); summaryToggle.textContent = 'VIEW FULL TRANSCRIPT'; const transcript = document.createElement('p'); transcript.textContent = item.transcript || 'No transcript available.'; details.append(summaryToggle, transcript); card.append(details);
        const actions = document.createElement('div'); actions.className = 'batch-card-actions';
        const copy = document.createElement('button'); copy.type = 'button'; copy.textContent = 'Copy summary'; copy.addEventListener('click', async () => { try { await navigator.clipboard.writeText(item.summary || ''); copy.textContent = 'Copied'; setTimeout(() => copy.textContent = 'Copy summary', 1200); } catch { showError('Clipboard access was blocked. Select and copy the summary manually.'); } });
        const download = document.createElement('button'); download.type = 'button'; download.textContent = 'Download briefing'; download.addEventListener('click', () => downloadBriefing(item));
        actions.append(copy, download); card.append(actions);
      }
      host.append(card);
    });
  }
  function downloadBriefing(data) {
    const content = `${data.title || data.source || 'News briefing'}\nAudio language: ${languageNames[data.language_code] || data.language_code || 'Unknown'}\n\nSUMMARY\n${data.summary || ''}\n\nKEY TAKEAWAYS\n${(data.key_points || []).map(p => `• ${p}`).join('\n')}\n\nFULL TRANSCRIPT\n${data.transcript || ''}\n`;
    const blob = new Blob([content], { type: 'text/plain;charset=utf-8' }); const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = `news-summarisation-using-shorts-${Date.now()}.txt`; a.click(); URL.revokeObjectURL(url);
  }
  function renderResult(data) {
    $('singleResult').classList.remove('hidden'); $('batchResults').classList.add('hidden'); $('batchResults').replaceChildren();
    $('summaryText').textContent = data.summary || 'No summary was produced.';
    $('keyPoints').replaceChildren();
    (data.key_points || []).forEach(point => { const li = document.createElement('li'); li.textContent = point; $('keyPoints').appendChild(li); });
    if (!(data.key_points || []).length) { const li = document.createElement('li'); li.textContent = 'No key points were extracted from this transcript.'; $('keyPoints').appendChild(li); }
    $('transcriptText').textContent = data.transcript || 'No transcript available.'; $('transcriptText').classList.add('hidden'); $('transcriptToggle').setAttribute('aria-expanded', 'false'); $('transcriptToggle').querySelector('span:last-child').textContent = '＋';
    const lang = data.language_code || 'unknown'; $('resultLanguage').textContent = `AUDIO LANGUAGE · ${(languageNames[lang] || lang.toUpperCase()).toUpperCase()}`;
    $('resultSource').textContent = data.title || data.source || 'News source';
  }
  $('transcriptToggle').addEventListener('click', () => { const opening = $('transcriptText').classList.contains('hidden'); $('transcriptText').classList.toggle('hidden', !opening); $('transcriptToggle').setAttribute('aria-expanded', String(opening)); $('transcriptToggle').querySelector('span:last-child').textContent = opening ? '−' : '＋'; });
  $('copySummary').addEventListener('click', async () => { try { await navigator.clipboard.writeText($('summaryText').textContent); $('copySummary').textContent = '✓'; setTimeout(() => $('copySummary').textContent = '▢', 1400); } catch { showError('Could not copy automatically. Select the summary text and copy it.'); } });
  $('downloadTxt').addEventListener('click', () => { if (!currentResult) return; const data = currentResult; const content = `${data.title || data.source || 'News briefing'}\nAudio language: ${languageNames[data.language_code] || data.language_code || 'Unknown'}\n\nSUMMARY\n${data.summary || ''}\n\nKEY TAKEAWAYS\n${(data.key_points || []).map(p => `• ${p}`).join('\n')}\n\nFULL TRANSCRIPT\n${data.transcript || ''}\n`; const blob = new Blob([content], { type: 'text/plain;charset=utf-8' }); const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = `news-summarisation-using-shorts-${Date.now()}.txt`; a.click(); URL.revokeObjectURL(url); });
  $('newBriefing').addEventListener('click', () => { currentResult = null; $('singleResult').classList.remove('hidden'); $('batchResults').classList.add('hidden'); $('batchResults').replaceChildren(); $('resultsState').classList.add('hidden'); $('emptyState').classList.remove('hidden'); $('resultBadge').textContent = 'AWAITING SOURCE'; $('videoUrl').value = ''; selectedFile = null; $('mediaFile').value = ''; $('fileName').textContent = 'No file selected'; clearError(); $('workspace').scrollIntoView({ behavior: 'smooth' }); });

  function getHistory() { try { const value = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]'); return Array.isArray(value) ? value : []; } catch { return []; } }
  function saveHistory(data) { const history = getHistory(); history.unshift({ ...data, savedAt: new Date().toISOString() }); try { localStorage.setItem(HISTORY_KEY, JSON.stringify(history.slice(0, 18))); } catch { showError('The browser could not save history. You can still download this briefing.'); } renderHistory(); }
  function renderHistory() {
    const history = getHistory(); const list = $('historyList'); list.replaceChildren();
    if (!history.length) { const empty = document.createElement('div'); empty.className = 'history-empty'; empty.textContent = 'Your recent briefings will appear here on this device.'; list.appendChild(empty); return; }
    history.slice(0, 6).forEach((item, index) => { const card = document.createElement('button'); card.type = 'button'; card.className = 'history-card'; const date = document.createElement('div'); date.className = 'history-date'; date.textContent = `${String(index + 1).padStart(2, '0')} / ${new Date(item.savedAt || Date.now()).toLocaleDateString()}`; const title = document.createElement('h3'); title.textContent = item.title || item.source || 'News briefing'; const summary = document.createElement('p'); summary.textContent = item.summary || 'No summary available.'; card.append(date, title, summary); card.addEventListener('click', () => { currentResult = item; renderResult(item); $('emptyState').classList.add('hidden'); $('resultsState').classList.remove('hidden'); $('resultBadge').textContent = 'FROM HISTORY'; $('workspace').scrollIntoView({ behavior: 'smooth' }); }); list.appendChild(card); });
  }
  $('clearHistory').addEventListener('click', () => { if (!getHistory().length) return; if (confirm('Clear saved briefing history from this browser?')) { localStorage.removeItem(HISTORY_KEY); renderHistory(); } });
  document.querySelector('.menu-toggle').addEventListener('click', () => document.querySelector('.nav-links').classList.toggle('open'));
  document.querySelectorAll('.nav-links a').forEach(a => a.addEventListener('click', () => document.querySelector('.nav-links').classList.remove('open')));
  const observer = new IntersectionObserver(entries => entries.forEach(entry => { if (entry.isIntersecting) { entry.target.classList.add('visible'); observer.unobserve(entry.target); } }), { threshold: .12 });
  document.querySelectorAll('.reveal').forEach(el => observer.observe(el));
  renderHistory();
})();
