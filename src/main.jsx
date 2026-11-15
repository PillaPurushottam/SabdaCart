import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowRight, AudioLines, Check, ChevronDown, CircleHelp, Clock3, CreditCard, Download, Headphones, Languages, Mic, Minus, Phone, Plus, Printer, RotateCcw, Search, Send, ShoppingBag, Sparkles, Utensils, Volume2, X } from 'lucide-react';
import './style.css';
import './premium.css';

const PHOTO = {
  'dum-biryani': '/images/dum-biryani.jpg',
  'veg-dum-biryani': '/images/veg-dum-biryani.jpg',
  'mutton-biryani': '/images/mutton-biryani.jpg',
  'egg-biryani': '/images/egg-biryani.jpg',
  'veg-pulao': '/images/veg-pulao.jpg',
  'paneer-butter-masala': '/images/paneer-butter-masala.jpg',
  'butter-chicken': '/images/butter-chicken.jpg',
  'fish-curry': '/images/fish-curry.jpg',
  'prawn-masala': '/images/prawn-masala.jpg',
  'paneer-tikka': '/images/paneer-tikka.jpg',
  'pepper-chicken': '/images/pepper-chicken.jpg',
  'chicken-tikka': '/images/chicken-tikka.jpg',
  'chicken-65': '/images/chicken-65.jpg',
  'gobi-manchurian': '/images/gobi-manchurian.jpg',
  'veg-samosa': '/images/veg-samosa.jpg',
  'onion-pakoda': '/images/onion-pakoda.jpg',
  'butter-naan': '/images/butter-naan.jpg',
  'tandoori-roti': '/images/tandoori-roti.jpg',
  'garlic-naan': '/images/garlic-naan.jpg',
  'jeera-rice': '/images/jeera-rice.jpg',
  'dal-tadka': '/images/dal-tadka.jpg',
  'curd-rice': '/images/curd-rice.jpg',
  'plain-raita': '/images/plain-raita.jpg',
  'masala-papad': '/images/masala-papad.jpg',
  'gulab-jamun': '/images/gulab-jamun.jpg',
  'rasmalai': '/images/rasmalai.jpg',
  'double-ka-meetha': '/images/double-ka-meetha.jpg',
  'mango-lassi': '/images/mango-lassi.jpg',
  'sweet-lassi': '/images/sweet-lassi.jpg',
  'filter-coffee': '/images/filter-coffee.jpg',
};
const CATEGORY_PHOTO = {
  Mains: PHOTO['dum-biryani'],
  Starters: PHOTO['paneer-tikka'],
  Sides: PHOTO['butter-naan'],
  Desserts: PHOTO['gulab-jamun'],
  Beverages: PHOTO['mango-lassi'],
};
const money = value => `₹${Number(value || 0).toLocaleString('en-IN')}`;
const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
const fallbackMenu = [
  { id: 'dum-biryani', name: 'Chicken Dum Biryani', name_te: 'చికెన్ దమ్ బిర్యానీ', price: 289, category: 'Mains', available: true, description: 'Aromatic basmati · dum cooked' },
  { id: 'paneer-tikka', name: 'Paneer Tikka', name_te: 'పనీర్ టిక్కా', price: 249, category: 'Mains', available: true, description: 'Chargrilled · mint yoghurt' },
  { id: 'pepper-chicken', name: 'Andhra Pepper Chicken', name_te: 'ఆంధ్ర పెప్పర్ చికెన్', price: 319, category: 'Mains', available: true, description: 'Local spices · curry leaf' },
  { id: 'butter-naan', name: 'Butter Naan', name_te: 'బట్టర్ నాన్', price: 59, category: 'Sides', available: true, description: 'Freshly baked · brushed with butter' },
  { id: 'gulab-jamun', name: 'Gulab Jamun', name_te: 'గులాబ్ జామూన్', price: 99, category: 'Desserts', available: true, description: 'Warm · cardamom syrup' },
  { id: 'mango-lassi', name: 'Mango Lassi', name_te: 'మ్యాంగో లస్సీ', price: 119, category: 'Beverages', available: true, description: 'Alphonso mango · chilled' },
];

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

async function api(path, body, method = 'POST') {
  const isForm = body instanceof FormData;

  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers: isForm
      ? {}
      : body
        ? { 'Content-Type': 'application/json' }
        : {},
    body: isForm
      ? body
      : body
        ? JSON.stringify(body)
        : undefined
  });

  const raw = await response.text();

  let data = {};
  try {
    data = raw ? JSON.parse(raw) : {};
  } catch {
    throw new Error(`Invalid API response (${response.status}).`);
  }

  if (!response.ok) {
    throw new Error(data.detail || data.error || 'Something went wrong.');
  }

  if (!raw.trim()) {
    throw new Error('Backend returned an empty response.');
  }

  return data;
}

function toWavBlob(chunks, sourceRate) {
  const length = chunks.reduce((sum, chunk) => sum + chunk.length, 0);
  const samples = new Float32Array(length);
  let offset = 0;
  for (const chunk of chunks) { samples.set(chunk, offset); offset += chunk.length; }
  const ratio = sourceRate / 16000;
  const outputLength = Math.floor(samples.length / ratio);
  const buffer = new ArrayBuffer(44 + outputLength * 2);
  const view = new DataView(buffer);
  const write = (position, value) => [...value].forEach((char, index) => view.setUint8(position + index, char.charCodeAt(0)));
  write(0, 'RIFF'); view.setUint32(4, 36 + outputLength * 2, true); write(8, 'WAVE'); write(12, 'fmt ');
  view.setUint32(16, 16, true); view.setUint16(20, 1, true); view.setUint16(22, 1, true);
  view.setUint32(24, 16000, true); view.setUint32(28, 32000, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  write(36, 'data'); view.setUint32(40, outputLength * 2, true);
  for (let index = 0; index < outputLength; index++) {
    const sample = Math.max(-1, Math.min(1, samples[Math.floor(index * ratio)]));
    view.setInt16(44 + index * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true);
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

function Barcode({ value }) {
  let seed = 0;
  for (const char of value) seed = (seed * 31 + char.charCodeAt(0)) >>> 0;
  const bars = Array.from({ length: 76 }, (_, index) => {
    seed = (seed * 1664525 + 1013904223) >>> 0;
    return { x: index * 3, width: (seed & 3) === 0 ? 2 : 1, height: index % 13 === 0 ? 42 : 34 };
  });
  return <svg className="ticket-barcode" viewBox="0 0 228 48" role="img" aria-label={`Order barcode ${value}`}>{bars.map((bar, index) => <rect key={index} x={bar.x} y="0" width={bar.width} height={bar.height} />)}<text x="114" y="47" textAnchor="middle">{value}</text></svg>;
}

function App() {
  const [menu, setMenu] = useState(fallbackMenu);
  const [promotions, setPromotions] = useState([]);
  const [cart, setCart] = useState([]);
  const [summary, setSummary] = useState(null);
  const [category, setCategory] = useState('All');
  const [menuSearch, setMenuSearch] = useState('');
  const [services, setServices] = useState(null);
  const [languageMode, setLanguageMode] = useState(() => localStorage.getItem('sabda-language') || 'tenglish');
  const [conversationId, setConversationId] = useState(() => {
    let id = sessionStorage.getItem('sabda-conversation-id');
    if (!id) { id = crypto.randomUUID(); sessionStorage.setItem('sabda-conversation-id', id); }
    return id;
  });
  const [messages, setMessages] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem(`sabda-chat-${sessionStorage.getItem('sabda-conversation-id')}`)) || [{ from: 'bot', text: 'Namaskaram! Spice Republic ki welcome. What are you craving today?' }]; }
    catch { return [{ from: 'bot', text: 'Namaskaram! Spice Republic ki welcome. What are you craving today?' }]; }
  });
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [status, setStatus] = useState('Ready when you are');
  const [transcript, setTranscript] = useState('');
  const [showPay, setShowPay] = useState(false);
  const [customerName, setCustomerName] = useState('');
  const [phone, setPhone] = useState('');
  const [order, setOrder] = useState(null);
  const [liveRoom, setLiveRoom] = useState(null);
  const [callOpen, setCallOpen] = useState(false);
  const [callState, setCallState] = useState('');
  const [audioBlocked, setAudioBlocked] = useState(false);
  const [muted, setMuted] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [modelLabel, setModelLabel] = useState('');
  const streamRef = useRef(null);
  const recorderRef = useRef(null);
  const chunksRef = useRef([]);
  const messagesEndRef = useRef(null);
  const menuSearchRef = useRef(null);
  const audioRef = useRef(null);
  const liveRoomRef = useRef(null);
  const remoteAudioTracksRef = useRef(new Map());
  const quoteSequence = useRef(0);

  const menuById = useMemo(() => Object.fromEntries(menu.map(item => [item.id, item])), [menu]);
  const cartItems = useMemo(() => cart.map(line => ({ ...menuById[line.id], ...line })).filter(item => item.id), [cart, menuById]);
  const subtotal = summary?.subtotal ?? 0;
  const discount = summary?.discount ?? 0;
  const total = summary?.total ?? subtotal;
  const categories = ['All', ...new Set(menu.map(item => item.category).filter(Boolean))];
  const searchTerm = menuSearch.trim().toLocaleLowerCase();
  const visibleMenu = menu.filter(item => item.available && (category === 'All' || item.category === category) && (!searchTerm || `${item.name} ${item.name_te || ''} ${item.category || ''}`.toLocaleLowerCase().includes(searchTerm)));
  const count = cartItems.reduce((sum, item) => sum + item.qty, 0);
  const nextPromo = summary?.next_promotion;
  const promoText = nextPromo
    ? `${money(summary.amount_to_next)} to go for ${nextPromo.label}`
    : (discount ? 'Your best available offer is unlocked' : 'Offers show as your basket grows');

  useEffect(() => { api('/api/menu', undefined, 'GET').then(data => { if (data.items?.length) { setMenu(data.items); setPromotions(data.promotions || []); } }).catch(() => {}); }, []);
  useEffect(() => { api('/api/health', undefined, 'GET').then(setServices).catch(() => setServices(null)); }, []);
  useEffect(() => { localStorage.setItem('sabda-language', languageMode); }, [languageMode]);
  useEffect(() => { sessionStorage.setItem(`sabda-chat-${conversationId}`, JSON.stringify(messages.slice(-36))); messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages, conversationId]);
  useEffect(() => {
    const sequence = ++quoteSequence.current;
    if (!cart.length) { setSummary({ items: [], subtotal: 0, discount: 0, total: 0, next_promotion: promotions[0] || null, amount_to_next: promotions[0]?.threshold || 699 }); return; }
    const timer = setTimeout(() => api('/api/quote', { items: cart }).then(data => { if (quoteSequence.current === sequence) setSummary(data); }).catch(err => setError(err.message)), 120);
    return () => clearTimeout(timer);
  }, [cart, promotions]);
  useEffect(() => { if (!toast) return undefined; const timer = setTimeout(() => setToast(''), 2800); return () => clearTimeout(timer); }, [toast]);
  useEffect(() => {
    const onShortcut = event => {
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || ['INPUT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
      event.preventDefault(); menuSearchRef.current?.focus();
    };
    window.addEventListener('keydown', onShortcut);
    return () => window.removeEventListener('keydown', onShortcut);
  }, []);

  function adjustCart(id, delta) {
    setCart(current => {
      const found = current.find(item => item.id === id);
      if (!found && delta > 0) return [...current, { id, qty: 1, notes: [], unit_notes: [[]] }];
      return current.map(item => {
        if (item.id !== id) return item;
        const qty = Math.max(0, Math.min(20, item.qty + delta));
        const unitNotes = (item.unit_notes || []).slice(0, qty);
        while (unitNotes.length < qty) unitNotes.push([]);
        return { ...item, qty, unit_notes: unitNotes };
      }).filter(item => item.qty > 0);
    });
  }

  function applyServerOrder(serverOrder) {
    if (!Array.isArray(serverOrder?.items)) return;
    setCart(serverOrder.items.map(item => ({ id: item.id, qty: item.qty, notes: item.notes || [], unit_notes: item.unit_notes || Array.from({ length: item.qty }, () => []) })));
    setSummary(serverOrder);
  }

  async function speak(text) {
    try {
      const data = await api('/api/tts', { text, language_mode: languageMode });
      if (data.audio) { const audio = new Audio(`data:${data.content_type || 'audio/wav'};base64,${data.audio}`); audioRef.current = audio; await audio.play(); }
    } catch (err) { setStatus('Voice reply unavailable; you can still read the response.'); }
  }

  async function sendMessage(text = input, fromVoice = false) {
    if (!text.trim() || (busy && !fromVoice)) return;
    setError(''); setInput(''); setMessages(current => [...current, { from: 'you', text }]); setBusy(true); setStatus('Thinking through your order…');
    try {
      const response = await api('/api/chat', { message: text, conversation_id: conversationId, language_mode: languageMode, cart });
      applyServerOrder(response.order);
      setModelLabel(`${response.provider} · ${response.model}`);
      const reply = response.reply || 'Got it. What else can I help with?';
      setMessages(current => [...current, { from: 'bot', text: reply }]);
      setStatus('Ready when you are');
      if (response.should_checkout) setShowPay(true);
      if (!liveRoom) speak(reply);
    } catch (err) {
      setError(err.message);
      setMessages(current => [...current, { from: 'bot', text: 'I could not reach the order assistant just now. You can still add items from the menu or try again.' }]);
      setStatus('Assistant unavailable');
    } finally { setBusy(false); }
  }

  async function startRecording() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      streamRef.current = stream;
      const context = new AudioContext();
      const source = context.createMediaStreamSource(stream);
      const processor = context.createScriptProcessor(4096, 1, 1);
      const mute = context.createGain(); mute.gain.value = 0;
      chunksRef.current = [];
      source.connect(processor); processor.connect(mute); mute.connect(context.destination);
      processor.onaudioprocess = event => chunksRef.current.push(new Float32Array(event.inputBuffer.getChannelData(0)));
      recorderRef.current = { stream, context, source, processor, mute };
      setRecording(true); setStatus('Listening… tap again when you are done');
      setTimeout(() => { if (recorderRef.current) stopRecording(); }, 30000);
    } catch { setError('Allow microphone access to place an order by voice.'); }
  }

  async function stopRecording() {
    const recordingState = recorderRef.current;
    if (!recordingState) return;
    recorderRef.current = null;
    recordingState.processor.disconnect(); recordingState.mute.disconnect(); recordingState.source.disconnect();
    recordingState.stream.getTracks().forEach(track => track.stop());
    const wav = toWavBlob(chunksRef.current, recordingState.context.sampleRate);
    await recordingState.context.close(); setRecording(false);
    if (wav.size < 1200) { setStatus('I did not hear enough audio. Try again.'); return; }
    setBusy(true); setStatus('Prisma is transcribing…');
    try {
      const form = new FormData(); form.append('audio_file', wav, 'order.wav'); form.append('language_mode', languageMode);
      const result = await api('/api/transcribe', form);
      setTranscript(result.transcript || ''); setStatus('Transcript ready');
      if (result.transcript) await sendMessage(result.transcript, true); else { setBusy(false); setStatus('I could not make out that clip. Please try again.'); }
    } catch (err) { setBusy(false); setError(err.message); setStatus('Transcription unavailable'); }
  }

  async function startCall() {
    setError(''); setAudioBlocked(false); setCallState('Connecting securely…');
    try {
      const { Room, RoomEvent, Track } = await import('livekit-client');
      const data = await api('/api/livekit/token', { name: customerName || 'Guest', conversation_id: conversationId, language_mode: languageMode });
      const room = new Room({ adaptiveStream: true, dynacast: true });
      liveRoomRef.current = room;
      const cleanupRemoteAudio = () => {
        for (const [track, element] of remoteAudioTracksRef.current) {
          track.detach(element);
          element.remove();
        }
        remoteAudioTracksRef.current.clear();
      };
      room.on(RoomEvent.TrackSubscribed, (track, _publication, participant) => {
        if (track.kind !== Track.Kind.Audio || remoteAudioTracksRef.current.has(track)) return;
        const element = track.attach();
        element.autoplay = true;
        element.playsInline = true;
        element.setAttribute('aria-label', `Audio from ${participant.identity}`);
        document.body.appendChild(element);
        remoteAudioTracksRef.current.set(track, element);
        element.play().then(() => setAudioBlocked(false)).catch(() => {
          setAudioBlocked(true);
          setCallState('Tap “Enable assistant audio” to hear the assistant');
        });
      });
      room.on(RoomEvent.TrackUnsubscribed, track => {
        const element = remoteAudioTracksRef.current.get(track);
        if (element) {
          track.detach(element);
          element.remove();
          remoteAudioTracksRef.current.delete(track);
        }
      });
      room.on(RoomEvent.AudioPlaybackStatusChanged, () => {
        setAudioBlocked(!room.canPlaybackAudio);
        if (!room.canPlaybackAudio) setCallState('Tap “Enable assistant audio” to hear the assistant');
      });
      room.on(RoomEvent.Disconnected, () => {
        cleanupRemoteAudio();
        if (liveRoomRef.current === room) liveRoomRef.current = null;
        setLiveRoom(null); setAudioBlocked(false); setCallState('Call ended');
      });
      room.on(RoomEvent.ActiveSpeakersChanged, speakers => {
        const localIsSpeaking = speakers.some(participant => participant.identity === room.localParticipant.identity);
        if (localIsSpeaking) setCallState('You are speaking…'); else if (liveRoom) setCallState('Listening…');
      });
      room.on(RoomEvent.DataReceived, payload => {
        try {
          const event = JSON.parse(new TextDecoder().decode(payload));
          if (event.type !== 'assistant_turn') return;
          setCallState('Assistant is speaking…');
          if (event.user_text) setMessages(current => [...current, { from: 'you', text: event.user_text, source: 'call' }, { from: 'bot', text: event.reply || '', source: 'call' }]);
          applyServerOrder(event.order);
          setModelLabel(`${event.provider} · ${event.model}`);
          if (event.should_checkout) setShowPay(true);
        } catch { /* Ignore unrelated room data. */ }
      });
      await room.connect(data.url, data.token);
      await room.localParticipant.setMicrophoneEnabled(true);
      setLiveRoom(room); setCallState('Connected · assistant is joining');
    } catch (err) {
      if (liveRoomRef.current) {
        await liveRoomRef.current.disconnect().catch(() => {});
        liveRoomRef.current = null;
      }
      for (const [track, element] of remoteAudioTracksRef.current) { track.detach(element); element.remove(); }
      remoteAudioTracksRef.current.clear();
      setLiveRoom(null); setAudioBlocked(false); setCallState('Could not connect'); setError(err.message);
    }
  }

  async function endCall() {
    const room = liveRoomRef.current || liveRoom;
    if (room) await room.disconnect();
    for (const [track, element] of remoteAudioTracksRef.current) { track.detach(element); element.remove(); }
    remoteAudioTracksRef.current.clear();
    liveRoomRef.current = null;
    setLiveRoom(null); setAudioBlocked(false);
    setCallOpen(false); setCallState('Call ended'); setMuted(false);
  }

  async function resetSession() {
    if (busy) return;
    const activeRecording = recorderRef.current;
    if (activeRecording) {
      recorderRef.current = null;
      activeRecording.processor.disconnect(); activeRecording.mute.disconnect(); activeRecording.source.disconnect();
      activeRecording.stream.getTracks().forEach(track => track.stop());
      await activeRecording.context.close().catch(() => {});
      setRecording(false);
    }
    await endCall();
    const nextId = crypto.randomUUID();
    sessionStorage.setItem('sabda-conversation-id', nextId);
    setConversationId(nextId);
    setMessages([{ from: 'bot', text: 'Namaskaram! Spice Republic ki welcome. What are you craving today?' }]);
    setCart([]); setSummary(null); setInput(''); setTranscript(''); setShowPay(false); setOrder(null);
    setPhone(''); setCustomerName(''); setError(''); setToast(''); setModelLabel(''); setCallState(''); setStatus('Ready when you are');
  }

  async function enableAssistantAudio() {
    const room = liveRoomRef.current;
    if (!room) return;
    try {
      await room.startAudio();
      setAudioBlocked(false);
      setCallState('Listening…');
    } catch (err) {
      setError(`Could not enable assistant audio: ${err.message}`);
    }
  }

  async function toggleMute() {
    if (!liveRoom) return;
    const next = !muted;
    await liveRoom.localParticipant.setMicrophoneEnabled(!next);
    setMuted(next);
  }

  async function placeOrder() {
    if (!cart.length) { setError('Add an item before checkout.'); return; }
    if (!phone.trim()) { setError('Enter a WhatsApp number to prepare your receipt.'); return; }
    setBusy(true); setError('');
    try {
      const result = await api('/api/orders', { customer_name: customerName || 'Guest', phone, items: cart, payment_method: 'Demo UPI' });
      setOrder(result); setSummary(result); setShowPay(false); setToast('Demo payment complete · order confirmed');
      setMessages(current => [...current, { from: 'bot', text: `Order ${result.order_id} is confirmed. Your total is ${money(result.total)}.` }]);
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  function receiptText(receipt) {
    const itemLines = receipt.items.map(item => {
      const customization = [...(item.notes || []), ...(item.unit_notes || []).flat()].filter(Boolean);
      return `${item.qty} × ${item.name}${customization.length ? ` — ${[...new Set(customization)].join(', ')}` : ''}: ${money(item.price * item.qty)}`;
    }).join('\n');
    const freeLines = (receipt.free_items || []).map(item => `${item.qty} × ${item.name} · FREE (${item.promotion_note})`).join('\n');
    return `SabdaCart · Spice Republic\nOrder ${receipt.order_id}\n${new Date(receipt.created_at).toLocaleString('en-IN')}\n\n${itemLines}${freeLines ? `\n${freeLines}` : ''}\n\nSubtotal: ${money(receipt.subtotal)}\nDiscount: −${money(receipt.discount)}\nTotal paid (demo): ${money(receipt.total)}\nPayment: ${receipt.payment_method} · ${receipt.payment_status}\nReady in about 25–35 minutes.`;
  }

  function downloadReceipt() {
    if (!order) return;
    const items = order.items.map(item => `<li><b>${item.qty} × ${escapeHtml(item.name)}</b><span>${money(item.price * item.qty)}</span><small>${[...(item.notes || []), ...(item.unit_notes || []).flat()].map(escapeHtml).map(note => `✦ ${note}`).join('<br>')}</small></li>`).join('');
    const html = `<!doctype html><html><meta charset="utf-8"><title>${escapeHtml(order.order_id)} · Spice Republic receipt</title><style>body{margin:0;padding:36px;background:#f4f3f8;color:#1e2030;font:15px Arial,sans-serif}.ticket{max-width:440px;margin:24px auto;background:#fff;border-radius:22px;box-shadow:0 18px 60px #211a3820;overflow:hidden}.main{padding:38px 34px}.center{text-align:center}.emoji{font-size:42px}.eyebrow,small{color:#838391;font-size:11px;letter-spacing:1px}.center h1{margin:9px 0 3px}.center p{color:#898996}.dash{border-top:2px dashed #dedde7;margin:25px 0}.meta{display:flex;justify-content:space-between;margin:17px 0}.meta div{display:grid;gap:7px}.items{padding:0;list-style:none}.items li{display:grid;grid-template-columns:1fr auto;gap:8px;padding:12px 0;border-bottom:1px solid #eee}.items li small{grid-column:1/-1;letter-spacing:0}.total{display:flex;justify-content:space-between;font-size:18px;padding-top:16px}.stub{border-top:2px dashed #dedde7;padding:22px;text-align:center;background:#faf9fc}.stub b{letter-spacing:3px}.muted{color:#777}</style><div class="ticket"><div class="main"><div class="center"><div class="emoji">🎉</div><small>SPICE REPUBLIC · VISAKHAPATNAM</small><h1>Thank you!</h1><p>Your order has been confirmed</p></div><div class="dash"></div><div class="meta"><div><small>ORDER ID</small><b>${escapeHtml(order.order_id)}</b></div><div><small>AMOUNT · DEMO</small><b>${money(order.total)}</b></div></div><div class="meta"><div><small>DATE & TIME</small><b>${new Date(order.created_at).toLocaleString('en-IN')}</b></div></div><p><b>${escapeHtml(order.customer_name || 'Guest')}</b><br><span class="muted">${escapeHtml(order.payment_method)} · demo payment successful</span></p><ul class="items">${items}</ul><div class="total"><b>Total</b><b>${money(order.total)}</b></div><p class="muted">Subtotal ${money(order.subtotal)} · Discount −${money(order.discount)}</p><p class="muted">Estimated preparation: 25–35 minutes</p></div><div class="stub"><b>${escapeHtml(order.order_id)}</b><p class="muted">Order reference</p></div></div></html>`;
    const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
    const url = URL.createObjectURL(blob); const link = document.createElement('a');
    link.href = url; link.download = `${order.order_id}-receipt.html`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const receiptItems = order?.items || [];
  const waNumber = order?.phone?.replace(/\D/g, '') || '';
  const waRecipient = waNumber.length === 10 ? `91${waNumber}` : waNumber;
  const whatsappUrl = order ? `https://wa.me/${waRecipient}?text=${encodeURIComponent(receiptText(order))}` : '#';

  return <div className="app-shell" id="top">
    <header className="topbar">
      <a href="#top" className="brand"><span className="brand-mark" aria-hidden="true">{'\u015a'}</span><span className="brand-copy"><span className="brand-title">SabdaCart</span><span className="brand-pill"><Sparkles size={12} /> AI Voice Ordering</span><small>Indic Voice-First Food Ordering Platform</small></span></a>
      <div className="top-actions"><span className={`service-live ${services?.models?.livekit ? 'is-live' : ''}`}><i /> Prisma &middot; Timbre <small>{services?.models?.livekit ? 'Live' : 'Voice setup'}</small><ChevronDown size={14} /></span><button className="outline-btn reset-session" disabled={busy} onClick={resetSession}><RotateCcw size={15} /> Reset session</button></div>
    </header>

    <div className="service-strip"><span className={services?.models?.prisma ? 'ready' : 'needs-setup'}><i /> Prisma STT &middot; Tenglish + Hinglish {services?.models?.prisma ? 'ready' : 'setup needed'}</span><span className={services?.models?.timbre ? 'ready' : 'needs-setup'}><Sparkles size={14} /> Timbre TTS &middot; Telugu voice {services?.models?.timbre ? 'ready' : 'setup needed'}</span><small>Session synced &middot; Menu + basket{services?.models?.livekit ? ' + LiveKit voice ready' : ' · LiveKit setup required for calls'}</small></div>

    <main>
      <section className="hero">
        <div className="hero-copy"><div className="eyebrow"><span className="eyebrow-line" /> YOUR VOICE. YOUR ORDER. YOUR TABLE.</div>
          <h1>Ordering, just<br /><em>got a voice.</em></h1>
          <p>Talk naturally, make it your way, discover offers, and check out — all through a conversation.</p>
          <div className="hero-actions"><a className="primary-btn" href="#order">Meet your concierge <ArrowRight size={16} /></a><span className="language-proof"><Languages size={15} /> Tenglish · Hinglish</span></div>
          <div className="hero-trust"><span><span className="avatar-stack"><i>R</i><i>A</i><i>S</i></span> Made for how India speaks</span><span className="rating">● LIVE VOICE</span></div>
        </div>
        <div className="hero-visual"><div className="hero-product">
          <div className="product-top"><span><i className="live-dot" /> SABDACART CONCIERGE</span><span>SPICE REPUBLIC <ChevronDown size={13} /></span></div>
          <div className="product-greeting"><span className="hero-bot"><AudioLines size={22} /></span><div><small>YOUR ORDERING ASSISTANT</small><b>Namaskaram! What sounds good?</b></div></div>
          <div className="hero-bubble customer-bubble">One biryani, konchem less spicy.</div>
          <div className="hero-bubble assistant-bubble"><span>✓</span> Got it. One Chicken Dum Biryani, less spicy.</div>
          <div className="hero-wave" aria-label="Animated voice waveform">{Array.from({ length: 42 }, (_, i) => <i key={i} style={{ '--i': i }} />)}</div>
          <div className="product-bottom"><span><span className="secure-dot" /> Prisma listening</span><span>TELUGU + ENGLISH</span></div>
          <div className="hero-float"><Sparkles size={15} /><span><b>₹75 offer unlocked</b><small>Offer details, calculated by the app</small></span></div>
        </div><span className="hero-orbit" /></div>
      </section>

      <section className="benefits"><div><span className="benefit-icon"><AudioLines /></span><span><b>Speak naturally</b><small>Tenglish or Hinglish</small></span></div><div><span className="benefit-icon"><Sparkles /></span><span><b>Made your way</b><small>Notes on the right dish</small></span></div><div><span className="benefit-icon"><CreditCard /></span><span><b>Know the total</b><small>Offers checked for you</small></span></div><div><span className="benefit-icon"><Check /></span><span><b>Receipt ready</b><small>Print, download, or share</small></span></div></section>

      <section className="workspace">
        <div className="menu-panel" id="menu"><div className="section-head menu-panel-title"><div><h2>Restaurant Menu</h2><p>Spice Republic &middot; Visakhapatnam</p></div><span className="menu-count">{menu.length} items</span></div>
          <label className="menu-search"><Search size={17} /><input ref={menuSearchRef} value={menuSearch} onChange={event => setMenuSearch(event.target.value)} placeholder="Search biryani, kebab..." aria-label="Search menu" /><kbd>/</kbd></label>
          <div className="menu-tabs">{categories.map(item => <button key={item} className={category === item ? 'active' : ''} onClick={() => setCategory(item)}>{item}</button>)}</div>
          <div className="food-grid" role="region" aria-label="Scrollable restaurant menu" tabIndex="0">{visibleMenu.map(item => <article className="food-card" key={item.id}>
            <div className="food-photo"><img loading="lazy" decoding="async" src={PHOTO[item.id] || '/images/dum-biryani.jpg'} alt={item.name} /></div>
            <div className="food-info"><h3>{item.name}</h3><span className="food-category">{item.category}</span><p>{item.name_te}</p><b>{money(item.price)}</b></div>
            <button className="add-btn" disabled={!item.available} onClick={() => adjustCart(item.id, 1)} aria-label={`Add ${item.name} to basket`}>{cart.find(line => line.id === item.id) ? <><Check size={14} /> {cart.find(line => line.id === item.id).qty}</> : <Plus size={17} />}</button>
          </article>)}{!visibleMenu.length && <div className="empty-menu">No dishes match that search. Try another name or category.</div>}</div>
          <div className="menu-foot"><span>Demo menu · prices in Indian rupees</span><span>Availability checked by Spice Republic</span></div>
        </div>

        <section className="chat-panel order-panel" id="order">
          <div className="assistant-toolbar">
            <div className="assistant-title"><i className={busy ? 'working' : ''} /><b>AI Assistant</b><span title={status} className={`assistant-state ${busy ? 'thinking' : liveRoom ? 'speaking' : ''}`}>{busy ? 'Thinking' : recording ? 'Listening' : liveRoom ? 'Live' : 'Ready'}</span></div>
            <div className="assistant-controls">
              <div className="language-toggle" role="group" aria-label="Conversation language"><button className={languageMode === 'tenglish' ? 'active' : ''} onClick={() => setLanguageMode('tenglish')}>Tenglish</button><button className={languageMode === 'hinglish' ? 'active' : ''} onClick={() => setLanguageMode('hinglish')}>Hinglish</button></div>
              <button className="livekit-button" onClick={() => { setCallOpen(true); startCall(); }}><Phone size={15} /> LiveKit call</button>
            </div>
          </div>
          <div className="chat-window">
            <div className="chat-top"><span>Today &middot; Spice Republic, Visakhapatnam</span></div>
            <div className="chat-messages">{messages.map((message, index) => <div className={`message ${message.from}`} key={`${index}-${message.text}`}><div>{message.text}</div><span>{message.from === 'bot' ? (message.source === 'call' ? 'VOICE CONCIERGE' : 'SABDACART') : message.source === 'call' ? 'LIVEKIT CALL' : 'YOU'}</span></div>)}{busy && <div className="typing"><i /><i /><i /></div>}<div ref={messagesEndRef} /></div>
            {(recording || liveRoom) && <div className={`listening-indicator ${recording ? 'recording-now' : ''}`}><i /><span className="listening-wave">{Array.from({ length: 16 }, (_, index) => <b key={index} style={{ '--bar': index }} />)}</span><strong>{recording ? 'Prisma listening \u00b7 tap mic when done' : 'LiveKit connected \u00b7 speak now'}</strong></div>}
            {transcript && <div className="transcript"><Mic size={14} /><span>{transcript}</span><b>Prisma</b><button onClick={() => setTranscript('')} aria-label="Clear transcript"><X size={12} /></button></div>}
            <div className="chat-input"><button className={`mic-btn ${recording ? 'recording' : ''}`} disabled={busy && !recording} onClick={recording ? stopRecording : startRecording} title={recording ? 'Stop recording' : 'Speak an order'}>{recording ? <AudioLines size={18} /> : <Mic size={18} />}</button><input value={input} onChange={event => setInput(event.target.value)} onKeyDown={event => event.key === 'Enter' && sendMessage()} placeholder="Type or speak - e.g., Naku oka family pack kavali" /><button className="send-btn" disabled={!input.trim() || busy} onClick={() => sendMessage()} aria-label="Send message"><Send size={17} /></button></div>
            <div className="composer-hint"><span><i className={!busy && !recording ? 'idle' : ''} /> Idle</span><span className={recording ? 'active' : ''}><Mic size={12} /> Listening</span><span className={busy ? 'active' : ''}><Sparkles size={12} /> Processing</span><span className={liveRoom ? 'active' : ''}><AudioLines size={12} /> Speaking</span><small>Enter to send &middot; mic to speak</small></div>
          </div>
          {modelLabel && <div className="model-label">Conversation model: {modelLabel}</div>}
        </section>

        <aside className="basket-panel" aria-label="Your order basket">
          <div className="basket-heading"><span className="basket-icon">{order ? <Check size={20} /> : <ShoppingBag size={18} />}</span><div><b>{order ? 'Order Confirmed!' : 'SPICE REPUBLIC'}</b><small>{order ? 'Your meal is being prepared' : 'Beach Road, Visakhapatnam'}</small></div><span className="order-number">{order ? order.order_id : `${count} ${count === 1 ? 'item' : 'items'}`}</span></div>
          {order && <div className="order-confirmed-meta"><div><small>AMOUNT</small><b>{money(order.total)}</b></div><div><small>DATE &amp; TIME</small><b>{new Date(order.created_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}</b></div></div>}
          <div className="cart-box"><div className="cart-head"><b><ShoppingBag size={15} /> Your basket</b><span>{count} {count === 1 ? 'item' : 'items'}</span></div>
            {cartItems.length ? cartItems.map(item => <div className="cart-row" key={item.id}><div className="cart-item-name"><b>{item.name}</b><small>{item.name_te}</small>{(item.notes || []).map((note, idx) => <small className="custom-note" key={`note-${idx}`}>✦ {note}</small>)}{(item.unit_notes || []).map((notes, idx) => notes.length > 0 && <small className="custom-note" key={`unit-${idx}`}>✦ Unit {idx + 1}: {notes.join(', ')}</small>)}</div><div className="qty-control"><button aria-label={`Remove one ${item.name}`} onClick={() => adjustCart(item.id, -1)}><Minus size={12} /></button><span>{item.qty}</span><button aria-label={`Add one ${item.name}`} onClick={() => adjustCart(item.id, 1)}><Plus size={12} /></button></div><strong>{money(item.price * item.qty)}</strong></div>) : <div className="empty-cart">Your basket is ready for something delicious.</div>}
            {cart.length > 0 && <><div className={`discount-hint ${discount ? 'unlocked' : ''}`}><Sparkles size={14} /><span>{promoText}</span><div className="progress"><i style={{ width: `${nextPromo ? Math.min(100, (subtotal / nextPromo.threshold) * 100) : 100}%` }} /></div></div><div className="bill-line"><span>Subtotal</span><span>{money(subtotal)}</span></div>{discount > 0 && <div className="bill-line savings"><span>{summary?.promotion?.label || 'Discount unlocked'}</span><span>− {money(discount)}</span></div>}{(summary?.free_items || []).map(item => <div className="bill-line savings" key={`free-${item.id}`}><span>{item.qty} &times; {item.name} &middot; FREE</span><span>{item.promotion_note}</span></div>)}<div className="bill-line total"><b>Payable total</b><b>{money(total)}</b></div><button className="checkout-btn" onClick={() => setShowPay(true)}>Review order & checkout <ArrowRight size={16} /></button><div className="payment-note"><CreditCard size={12} /> Demo payment · no charge is made</div></>}
          </div>

          <div className="order-panel-foot"><span><Clock3 size={13} /> About 25–35 min</span><span>Final amount confirmed by server</span></div>
        </aside>
      </section>

      <section className="bottom-note" id="how"><div className="bottom-mark"><AudioLines /></div><div><span className="eyebrow">A MORE NATURAL WAY TO ORDER</span><h2>Speak naturally. <em>We’ll get it.</em></h2><p>Prisma listens, language model reasons, and Timbre replies. The backend validates every basket and total.</p></div><a href="#order" className="outline-btn">Try SabdaCart <ArrowRight size={14} /></a></section>
    </main>

    <footer><div className="brand footer-brand"><span className="brand-mark"><Utensils size={16} /></span><span>SABDA<span className="brand-light">CART</span><small>SPICE REPUBLIC · VISAKHAPATNAM</small></span></div><span>Made by Purushottam<span className="footer-heart"></span></span><span className="footer-models">PRISMA · GROK · GEMINI · TIMBRE · LIVEKIT</span></footer>

    {error && <div className="error-toast"><span>{error}</span><button onClick={() => setError('')}><X size={15} /></button></div>}{toast && <div className="success-toast"><Check size={15} />{toast}</div>}

    {showPay && <div className="modal-backdrop" onMouseDown={event => event.target === event.currentTarget && setShowPay(false)}><div className="payment-modal"><button className="modal-close" onClick={() => setShowPay(false)}><X size={18} /></button><span className="modal-icon"><CreditCard /></span><div className="eyebrow">ORDER REVIEW · DEMO PAYMENT</div><h2>Ready to make it <em>official?</em></h2><div className="payment-items">{cartItems.map(item => <div key={item.id}><span>{item.qty} × {item.name}{[...(item.notes || []), ...(item.unit_notes || []).flat()].length ? <small>{[...(item.notes || []), ...(item.unit_notes || []).flat()].join(' · ')}</small> : null}</span><b>{money(item.price * item.qty)}</b></div>)}</div><div className="bill-line"><span>Subtotal</span><span>{money(subtotal)}</span></div>{discount > 0 && <div className="bill-line savings"><span>Discount</span><span>− {money(discount)}</span></div>}{(summary?.free_items || []).map(item => <div className="bill-line savings" key={`free-${item.id}`}><span>{item.qty} &times; {item.name} &middot; FREE</span><span>{item.promotion_note}</span></div>)}<div className="bill-line total"><b>Payable total</b><b>{money(total)}</b></div><label>Your name<input value={customerName} onChange={event => setCustomerName(event.target.value)} placeholder="e.g. Ananya Rao" /></label><label>WhatsApp number<input value={phone} onChange={event => setPhone(event.target.value)} placeholder="+91 98765 43210" inputMode="tel" /></label><div className="payment-choice"><span className="upi-icon">UPI</span><span><b>Demo UPI payment</b><small>Simulated only · no real money</small></span><Check size={16} /></div><button className="checkout-btn" onClick={placeOrder} disabled={busy}>{busy ? 'Confirming demo payment…' : `Complete demo payment · ${money(total)}`}<ArrowRight size={15} /></button><div className="payment-note"><Volume2 size={12} /> A ticket receipt appears after confirmation</div></div></div>}

    {order && <div className="modal-backdrop receipt-backdrop"><div className="ticket-modal"><button className="modal-close" onClick={() => setOrder(null)}><X size={18} /></button><div className="confetti" aria-hidden="true">{Array.from({ length: 24 }, (_, i) => <i key={i} style={{ '--i': i }} />)}</div><article className="ticket"><section className="ticket-main"><div className="ticket-success-icon">🎉</div><div className="eyebrow">SPICE REPUBLIC · VISAKHAPATNAM</div><h2>Thank you!</h2><p className="ticket-subtitle">Your order has been confirmed</p><div className="ticket-dash" /><div className="ticket-meta"><div><small>ORDER ID</small><b>{order.order_id}</b></div><div className="ticket-amount"><small>AMOUNT PAID · DEMO</small><b>{money(order.total)}</b></div><div><small>DATE & TIME</small><b>{new Date(order.created_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })}</b></div></div><div className="ticket-customer"><span className="ticket-avatar">{(order.customer_name || 'G').charAt(0).toUpperCase()}</span><span><b>{order.customer_name || 'Guest'}</b><small>{order.payment_method} · demo payment successful</small></span><Check size={16} /></div><div className="ticket-items">{receiptItems.map(item => <div className="ticket-item" key={item.id}><div><b>{item.qty} × {item.name}</b>{(item.notes || []).map((note, idx) => <small key={`n-${idx}`}>✦ {note}</small>)}{(item.unit_notes || []).map((notes, idx) => notes.map((note, noteIndex) => <small key={`${idx}-${noteIndex}`}>✦ Unit {idx + 1}: {note}</small>))}</div><span>{money(item.price * item.qty)}</span></div>)}</div>{(order.free_items || []).map(item => <div className="ticket-item savings" key={`free-${item.id}`}><div><b>{item.qty} &times; {item.name} &middot; FREE</b><small>{item.promotion_note}</small></div><span>FREE</span></div>)}<div className="ticket-totals"><div><span>Subtotal</span><span>{money(order.subtotal)}</span></div>{order.discount > 0 && <div className="savings"><span>{order.promotion?.label || 'Discount'}</span><span>− {money(order.discount)}</span></div>}<div className="ticket-grand-total"><b>Total</b><b>{money(order.total)}</b></div></div><p className="prep-time"><Clock3 size={13} /> Estimated preparation: 25–35 minutes</p></section><section className="ticket-stub"><Barcode value={order.order_id} /><small>KEEP THIS ORDER REFERENCE</small></section></article><div className="receipt-actions"><button onClick={downloadReceipt}><Download size={15} /> Download receipt</button><button onClick={() => window.print()}><Printer size={15} /> Print / Save PDF</button><a href={whatsappUrl} target="_blank" rel="noreferrer"><Send size={15} /> Share on WhatsApp</a></div><p className="fine-print">WhatsApp opens with the receipt ready to send. You press Send.</p><button className="done-btn" onClick={resetSession}>Start a new order</button></div></div>}

    {callOpen && <div className="modal-backdrop"><div className="call-modal"><button className="modal-close" onClick={endCall}><X size={18} /></button><span className={`call-orb ${liveRoom ? 'connected' : ''}`}><AudioLines size={29} /></span><div className="eyebrow">SABDACART · LIVEKIT VOICE</div><h2>{liveRoom ? 'I’m listening.' : 'Connecting your call…'}</h2><p>{callState || 'Your conversation continues with the same basket and assistant.'}</p><div className="call-wave">{Array.from({ length: 38 }, (_, index) => <i key={index} style={{ '--i': index }} />)}</div><div className="call-detail"><span className="live-dot" />{languageMode === 'hinglish' ? 'HINGLISH · हिंदी + English' : 'TENGLISH · తెలుగు + English'}</div>{audioBlocked && <button className="audio-recovery-btn" onClick={enableAssistantAudio}><Volume2 size={15} /> Enable assistant audio</button>}<div className="call-controls"><button className={muted ? 'muted' : ''} onClick={toggleMute} disabled={!liveRoom}><Mic size={17} />{muted ? 'Unmute' : 'Mute'}</button><button className="end-call" onClick={endCall}><Phone size={16} /> End call</button></div><small className="fine-print">Browser audio call · no SIM or phone number needed</small></div></div>}
  </div>;
}

createRoot(document.getElementById('root')).render(<App />);
