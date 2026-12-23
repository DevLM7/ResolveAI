const form = document.querySelector('#composer');
const input = document.querySelector('#message');
const chat = document.querySelector('#chat');
const messages = document.querySelector('#messages');
const welcome = document.querySelector('#welcome');
const statusLine = document.querySelector('#composer-status');
const mic = document.querySelector('#microphone');
const micOptions = document.querySelector('#microphone-options');
const micDevice = document.querySelector('#microphone-device');
const micSignal = document.querySelector('#microphone-signal');
const micLevel = document.querySelector('#microphone-level');
const send = document.querySelector('#send');
const voice = document.querySelector('#voice');
const voiceLabel = document.querySelector('#voice-label');
const autoVoice = document.querySelector('#auto-voice');
const assistantMic = document.querySelector('#assistant-mic');
const newChat = document.querySelector('#new-chat');
const suggestions = document.querySelectorAll('[data-prompt]');
const speech = window.speechSynthesis;
const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
const canCaptureAudio = !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder && window.OfflineAudioContext);
const sampleRate = 16000;
const recordingLimitSeconds = 20;
const defaultStatus = 'Enter to send · Shift + Enter for a new line';
const noSpeech = 'No speech was captured. Try again or type your question.';
const recognitionUnavailable = 'Speech recognition is unavailable. You can type your question.';

let requestPending = false;
let voiceEnabled = Boolean(speech && window.SpeechSynthesisUtterance) && readPreference('voice') !== 'off';
let recording = false;
let localSpeech = false;
let checkingSpeech = true;
let stopRecording = null;
let activeDraft = null;
let offeredDraft = null;

async function workspaceFetch(url, options) {
  const response = await fetch(url, options);
  if (response.status === 401) {
    location.replace('/login');
    throw new Error('Sign in to continue.');
  }
  return response;
}

function readPreference(key) {
  try { return localStorage.getItem(`resolveai-${key}`); } catch { return null; }
}

function savePreference(key, value) {
  try { localStorage.setItem(`resolveai-${key}`, value); } catch { /* Browser storage is optional. */ }
}

function element(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function appendMessage(who, text, state = '') {
  const item = element('article', undefined, `message ${who} ${state}`);
  const bubble = element('div', undefined, 'bubble');
  const heading = element('h3', who === 'user' ? 'You' : 'ResolveAI');
  const now = new Date();
  const timestamp = element('time', now.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }));
  timestamp.dateTime = now.toISOString();
  heading.append(timestamp);
  if (state === 'refusal') bubble.append(element('span', 'Request declined', 'badge refusal'));
  if (text) bubble.append(element('p', text));
  item.append(heading, bubble);
  messages.append(item);
  chat.scrollTop = chat.scrollHeight;
  return { item, bubble };
}

function showAnswer(result) {
  const { item, bubble } = appendMessage('assistant', result.citations?.length ? '' : result.answer, result.category);
  if (result.citations?.length) {
    const sources = element('details');
    const list = element('ol');
    const lines = result.answer.split('\n').map((line) => element('p', line, 'answer-line'));
    bubble.append(...lines);
    sources.append(element('summary', `Sources (${result.citations.length})`), list);
    for (const [index, source] of result.citations.entries()) {
      const citation = element('li');
      const link = element('a', `${source.title} · ${source.section}`);
      link.href = `#knowledge/${encodeURIComponent(source.chunk_id)}`;
      citation.append(link, element('small', source.source));
      list.append(citation);
      loadPolicies().then((policies) => {
        const policy = policies.find((entry) => entry.chunk_id === source.chunk_id);
        if (!policy) return;
        const original = policy.body.split('\n').map((line) => line.trim());
        const supported = new Set();
        for (const line of lines) {
          const answer = line.firstChild.textContent;
          if (!original.includes(answer)) continue;
          const reference = element('a', `[${index + 1}]`, 'source-ref');
          reference.href = link.href;
          reference.setAttribute('aria-label', `Read source ${index + 1}`);
          line.append(reference);
          supported.add(answer);
        }
        if (supported.size) citation.append(element('p', [...supported].join('\n'), 'source-excerpt'));
      }).catch(() => {});
    }
    bubble.append(sources);
  }
  if (result.leave_balances?.length) {
    const table = element('table', undefined, 'balance-table');
    table.setAttribute('aria-label', 'Leave balances in days');
    const heading = table.createTHead().insertRow();
    for (const title of ['Leave', 'Entitled', 'Used', 'Remaining']) {
      const cell = element('th', title);
      cell.scope = 'col';
      heading.append(cell);
    }
    const body = table.createTBody();
    for (const balance of result.leave_balances) {
      const row = body.insertRow();
      for (const value of [balance.leave_type, balance.entitlement, balance.used, balance.remaining]) {
        row.insertCell().textContent = value;
      }
    }
    bubble.append(table);
  }
  if (result.ticket) {
    const ticket = result.ticket;
    const time = new Date(ticket.created_at).toLocaleString();
    const link = element('a', 'View support tickets ↗');
    link.href = '#tickets';
    bubble.append(element('p', `${ticket.ticket_id}\n${ticket.category} · ${ticket.status} · ${time}`), link);
  }
  if (result.assets?.length) {
    const list = element('ul');
    for (const asset of result.assets) list.append(element('li', `${asset.name} · ${asset.asset_tag}`));
    bubble.append(list);
  }
  if (result.ticket_draft) addTicketReview(bubble, result.ticket_draft);
  if (result.offer_ticket) {
    const draft = result.offer_ticket;
    const actions = element('div', undefined, 'ticket-actions');
    offeredDraft = { draft, actions };
    actions.append(actionButton('Review support ticket', () => {
      if (offeredDraft?.draft !== draft || requestPending) return;
      closeTicketOffer();
      const review = appendMessage('assistant', 'Review the ticket details before submitting.');
      addTicketReview(review.bubble, draft);
    }), actionButton('Dismiss', closeTicketOffer));
    bubble.append(actions);
  }
  const actions = element('div', undefined, 'message-actions');
  const copy = actionButton('Copy', async () => {
    try {
      await navigator.clipboard.writeText(result.answer);
      copy.textContent = 'Copied';
    } catch {
      statusLine.textContent = 'Copy is unavailable in this browser.';
    }
  });
  const listen = actionButton('Listen', () => { speech.cancel(); speakAnswer(result.answer); });
  listen.disabled = !speech || !window.SpeechSynthesisUtterance;
  actions.append(copy, listen);
  item.append(actions);
  chat.scrollTop = chat.scrollHeight;
}

function actionButton(label, onClick, className = 'button') {
  const button = element('button', label, className);
  button.type = 'button';
  button.addEventListener('click', onClick);
  return button;
}

function closeTicketOffer() {
  offeredDraft?.actions.remove();
  offeredDraft = null;
}

function addTicketReview(bubble, draft) {
  closeTicketReview();
  const preview = element('div', undefined, 'ticket-preview');
  const category = draft.topic === 'General' ? draft.category : `${draft.category} · ${draft.topic}`;
  preview.append(element('strong', draft.subject),
    element('p', `${category} · ${draft.priority} priority\n${draft.description}`));
  const actions = element('div', undefined, 'ticket-actions');
  actions.append(actionButton('Confirm ticket', () => confirmChatTicket(), 'primary'),
    actionButton('Cancel', () => closeTicketReview(true)));
  bubble.append(preview, actions);
  activeDraft = { draft, actions };
  chat.scrollTop = chat.scrollHeight;
}

function closeTicketReview(canceled = false) {
  if (!activeDraft) return;
  activeDraft.actions.remove();
  activeDraft = null;
  if (canceled) appendMessage('assistant', 'Ticket canceled.');
}

async function confirmChatTicket() {
  if (!activeDraft || requestPending || recording) return;
  requestPending = true;
  const controls = activeDraft.actions.querySelectorAll('button');
  for (const button of controls) button.disabled = true;
  updateButtons();
  try {
    const ticket = await saveTicket(activeDraft.draft);
    closeTicketReview();
    const answer = `Your ${ticket.category} support ticket is open.`;
    showAnswer({ category: 'ticket', answer, ticket });
    if (voiceEnabled) speakAnswer(answer);
  } catch (error) {
    statusLine.textContent = error.message;
    for (const button of controls) button.disabled = false;
  } finally {
    requestPending = false;
    updateButtons();
  }
}

function updateButtons() {
  const locked = recording || requestPending;
  const micLabel = recording ? 'Stop recording' : 'Start recording';
  const micAvailable = localSpeech || Recognition;
  input.readOnly = locked;
  send.disabled = locked;
  mic.disabled = checkingSpeech || requestPending || !micAvailable || (recording && !stopRecording);
  assistantMic.disabled = mic.disabled;
  assistantMic.textContent = recording ? 'Stop recording' : 'Voice input';
  micDevice.disabled = locked;
  mic.classList.toggle('recording', recording);
  mic.setAttribute('aria-label', micLabel);
  mic.title = localSpeech && !recording ? 'Start local recording' : micAvailable ? micLabel : recognitionUnavailable;
  newChat.disabled = locked;
  for (const button of suggestions) button.disabled = locked;
}

function updateVoice() {
  voice.disabled = !speech || !window.SpeechSynthesisUtterance;
  voiceLabel.textContent = voice.disabled ? 'Voice unavailable' : voiceEnabled ? 'Voice on' : 'Voice off';
  voice.setAttribute('aria-pressed', String(voiceEnabled));
  autoVoice.disabled = voice.disabled;
  autoVoice.checked = voiceEnabled;
}

function speakAnswer(answer) {
  const showPlaybackError = () => {
    statusLine.textContent = 'Voice playback is unavailable. You can read the answer above.';
  };
  try {
    const utterance = new SpeechSynthesisUtterance(answer);
    utterance.lang = 'en-IN';
    utterance.onerror = (event) => {
      if (!['canceled', 'interrupted'].includes(event.error)) showPlaybackError();
    };
    speech.speak(utterance);
  } catch {
    showPlaybackError();
  }
}

async function submit(text) {
  const message = text.trim();
  if (!message || requestPending || recording) return;
  navigateTo('assistant');
  speech?.cancel();
  welcome.hidden = true;
  input.value = '';
  statusLine.textContent = defaultStatus;
  if (activeDraft && /^confirm(?: ticket)?[.!]?$/i.test(message)) return confirmChatTicket();
  if (activeDraft && /^cancel(?: ticket)?[.!]?$/i.test(message)) return closeTicketReview(true);
  if (offeredDraft && /^(?:yes(?:,? please)?|review ticket)[.!]?$/i.test(message)) {
    const { draft } = offeredDraft;
    closeTicketOffer();
    addTicketReview(appendMessage('assistant', 'Review the ticket details before submitting.').bubble, draft);
    return;
  }
  closeTicketReview();
  closeTicketOffer();
  requestPending = true;
  updateButtons();
  appendMessage('user', message);
  const pending = appendMessage('assistant', 'Looking into your request…', 'pending');
  try {
    const response = await workspaceFetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message }),
    });
    const result = await response.json();
    if (typeof result.answer !== 'string') throw new Error('Invalid response');
    pending.item.remove();
    showAnswer(result);
    if (voiceEnabled && response.ok) speakAnswer(result.answer);
  } catch {
    pending.item.remove();
    showAnswer({ answer: 'The helpdesk could not be reached. Please try again.', category: 'error' });
  } finally {
    requestPending = false;
    updateButtons();
  }
}

form.addEventListener('submit', (event) => {
  event.preventDefault();
  submit(input.value);
});
input.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    form.requestSubmit();
  }
});
for (const button of suggestions) {
  button.addEventListener('click', () => submit(button.dataset.prompt));
}
newChat.addEventListener('click', () => {
  speech?.cancel();
  closeTicketReview();
  closeTicketOffer();
  messages.replaceChildren();
  welcome.hidden = false;
  input.value = '';
  chat.scrollTop = 0;
  statusLine.textContent = defaultStatus;
  input.focus();
});
function configureVoice(enabled) {
  voiceEnabled = enabled;
  savePreference('voice', enabled ? 'on' : 'off');
  if (!voiceEnabled) speech.cancel();
  updateVoice();
}
voice.addEventListener('click', () => configureVoice(!voiceEnabled));
autoVoice.addEventListener('change', () => configureVoice(autoVoice.checked));
assistantMic.addEventListener('click', () => mic.click());

function finishSpeech(draft, transcript = '', status = noSpeech) {
  recording = false;
  stopRecording = null;
  updateButtons();
  input.value = transcript || draft;
  if (transcript.trim()) submit(transcript);
  else statusLine.textContent = status;
}

async function recordingToPcm(chunks, mimeType) {
  const audio = new OfflineAudioContext(1, sampleRate, sampleRate);
  const blob = new Blob(chunks, { type: mimeType });
  const decoded = await audio.decodeAudioData(await blob.arrayBuffer());
  const samples = decoded.getChannelData(0).subarray(0, sampleRate * recordingLimitSeconds);
  let peak = 0;
  for (const sample of samples) peak = Math.max(peak, Math.abs(sample));
  if (peak < 0.002) return null;
  const gain = Math.min(4, Math.max(1, 0.3 / peak));
  const pcm = new DataView(new ArrayBuffer(samples.length * 2));
  for (let index = 0; index < samples.length; index++) {
    const sample = Math.max(-1, Math.min(1, samples[index] * gain));
    pcm.setInt16(index * 2, sample * (sample < 0 ? 32768 : 32767), true);
  }
  return pcm.buffer;
}

async function listMicrophones() {
  try {
    const selected = micDevice.value;
    const devices = await navigator.mediaDevices.enumerateDevices();
    const inputs = devices.filter(({ kind, deviceId }) =>
      kind === 'audioinput' && deviceId && !['default', 'communications'].includes(deviceId));
    micDevice.replaceChildren(new Option('System default', ''), ...inputs.map(
      ({ label, deviceId }, index) => new Option(label || `Microphone ${index + 1}`, deviceId)));
    if (inputs.some(({ deviceId }) => deviceId === selected)) micDevice.value = selected;
    micOptions.hidden = inputs.length < 2;
  } catch {
    micOptions.hidden = true;
  }
}

function showInputLevel(stream) {
  let context;
  try {
    context = new AudioContext();
    const analyser = context.createAnalyser();
    context.createMediaStreamSource(stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    micLevel.value = 0;
    micSignal.hidden = false;
    context.resume().catch(() => {});
    const interval = setInterval(() => {
      analyser.getFloatTimeDomainData(samples);
      const energy = samples.reduce((sum, sample) => sum + sample * sample, 0);
      micLevel.value = Math.min(1, 8 * Math.sqrt(energy / samples.length));
    }, 80);
    return () => {
      clearInterval(interval);
      micSignal.hidden = true;
      context.close().catch(() => {});
    };
  } catch {
    context?.close().catch(() => {});
  }
}

async function startLocalRecognition(draft) {
  let stream;
  let timer;
  let hideInputLevel;
  let failed = false;
  const chunks = [];
  const release = () => {
    clearTimeout(timer);
    hideInputLevel?.();
    hideInputLevel = null;
    stream?.getTracks().forEach((track) => track.stop());
  };
  try {
    const audio = { channelCount: 1 };
    if (micDevice.value) audio.deviceId = { exact: micDevice.value };
    stream = await navigator.mediaDevices.getUserMedia({ audio });
    void listMicrophones();
    const recorder = new MediaRecorder(stream);
    recorder.ondataavailable = ({ data }) => { if (data.size) chunks.push(data); };
    recorder.onerror = () => {
      failed = true;
      release();
      finishSpeech(draft, '', 'The microphone could not finish recording. You can type your question.');
    };
    recorder.onstop = async () => {
      release();
      if (failed) return;
      stopRecording = null;
      updateButtons();
      statusLine.textContent = 'Transcribing your question…';
      if (!chunks.length) { finishSpeech(draft); return; }
      try {
        const body = await recordingToPcm(chunks, recorder.mimeType);
        if (!body) {
          finishSpeech(draft, '', 'No microphone signal. Check the mute switch or select a different input.');
          return;
        }
        const response = await fetch('/api/transcribe', {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream' },
          body,
          signal: window.AbortSignal?.timeout?.(20000),
        });
        const result = await response.json();
        if (!response.ok) { finishSpeech(draft, '', result.error); return; }
        finishSpeech(draft, result.transcript, 'Audio was received, but no words were recognized. Try speaking closer to the microphone.');
      } catch {
        finishSpeech(draft, '', 'Speech could not be transcribed. Try again or type your question.');
      }
    };
    recorder.start();
    hideInputLevel = showInputLevel(stream);
    stopRecording = () => { if (recorder.state === 'recording') recorder.stop(); };
    timer = setTimeout(stopRecording, recordingLimitSeconds * 1000);
    updateButtons();
    statusLine.textContent = 'Listening locally… Select the microphone again when finished.';
  } catch (error) {
    release();
    const errors = {
      NotAllowedError: 'Microphone access was blocked. Allow it in the browser’s site permissions.',
      NotFoundError: 'The browser found no microphone. Connect one or check Windows Sound input settings.',
      NotReadableError: 'The browser could not read the microphone. Check Windows microphone access and other apps.',
      OverconstrainedError: 'The selected microphone is unavailable. Choose another input and try again.',
    };
    finishSpeech(draft, '', errors[error.name] || 'The microphone could not start. You can type your question.');
  }
}

function startBrowserRecognition(draft) {
  let transcript = '';
  let speechError = false;
  const recognition = new Recognition();
  recognition.lang = 'en-IN';
  recognition.interimResults = true;
  recognition.onstart = () => { statusLine.textContent = 'Listening… Select the microphone again to stop.'; };
  recognition.onresult = (event) => {
    const results = Array.from(event.results);
    transcript = results.filter((result) => result.isFinal).map((result) => result[0].transcript).join(' ').slice(0, 2000);
    input.value = results.map((result) => result[0].transcript).join(' ').slice(0, 2000);
  };
  recognition.onerror = (event) => {
    speechError = true;
    const errors = {
      'not-allowed': 'Microphone permission was denied. You can type your question.',
      'audio-capture': 'The browser could not open a microphone. Check that it is connected and available.',
      'network': 'The browser could not reach its speech service. You can type your question.',
      'service-not-allowed': 'This browser blocked its speech service. Try desktop Chrome or type your question.',
      'no-speech': noSpeech,
    };
    finishSpeech(draft, '', errors[event.error] || 'Speech recognition could not finish. You can type your question.');
  };
  recognition.onend = () => {
    if (!speechError) finishSpeech(draft, transcript);
  };
  try {
    stopRecording = () => recognition.stop();
    updateButtons();
    recognition.start();
  } catch {
    finishSpeech(draft, '', 'The microphone could not start. You can type your question.');
  }
}

mic.addEventListener('click', () => {
  if (recording) {
    statusLine.textContent = 'Finishing transcription…';
    stopRecording?.();
    return;
  }
  speech?.cancel();
  const draft = input.value;
  recording = true;
  statusLine.textContent = 'Starting microphone…';
  updateButtons();
  if (localSpeech) startLocalRecognition(draft);
  else startBrowserRecognition(draft);
});

if (!Recognition) statusLine.textContent = recognitionUnavailable;
fetch('/api/transcribe', { method: 'HEAD', signal: window.AbortSignal?.timeout?.(3000) })
  .then((response) => {
    localSpeech = response.ok && canCaptureAudio;
    if (localSpeech && statusLine.textContent === recognitionUnavailable) statusLine.textContent = defaultStatus;
    if (response.ok && !canCaptureAudio && !requestPending) {
      statusLine.textContent = 'This browser cannot record local audio. Open ResolveAI in desktop Chrome to use your microphone.';
    }
  })
  .catch(() => {})
  .finally(() => {
    checkingSpeech = false;
    updateButtons();
  });
updateVoice();
updateButtons();
