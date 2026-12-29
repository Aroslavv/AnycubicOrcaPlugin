"""Self-contained Secure-Context (http://127.0.0.1) HTML5 camera player for Anycubic Cloud WebRTC & LAN FLV."""

# Address on the plugin's own server: file in _vendor/js
PLAYER_SCRIPTS = {"/js/agora.js": "agora-rtc-sdk-ng-4.22.0.js", "/js/flv.js": "flv-1.6.2.min.js"}

CAMERA_PLAYER_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>Anycubic Camera Player</title>
<style>
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    background: #0d0f14;
    overflow: hidden;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  body { display: flex; flex-direction: column; }
  #stage { position: relative; flex: 1; min-height: 0; }
  video {
    width: 100%;
    height: 100%;
    object-fit: contain;
    display: block;
    background: #0d0f14;
  }
  canvas { display: none; }
  #note {
    display: none;
    position: absolute;
    inset: 0;
    overflow: auto;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 24px;
    text-align: center;
    color: #e6eaf2;
    background: #0d0f14;
  }
  #noteHint { color: #9aa4b5; max-width: 620px; line-height: 1.5; white-space: pre-line; }
  #info { display: none; padding: 10px 16px 12px; color: #e6eaf2; background: #161920; border-top: 1px solid #2a2f3a; font-size: 14px; }
  #infoHead { display: flex; gap: 12px; align-items: baseline; }
  #infoJob { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #9aa4b5; }
  #infoState { text-transform: uppercase; font-size: 12px; font-weight: 600; color: #2bbfa4; }
  #infoTrack { height: 6px; margin: 8px 0 10px; border-radius: 3px; background: #2a2f3a; overflow: hidden; }
  #infoBar { height: 100%; width: 0; background: #2bbfa4; }
  #infoStats { display: flex; flex-wrap: wrap; gap: 6px 28px; }
  #infoStats span { color: #9aa4b5; margin-right: 6px; }
  #note button { font: inherit; padding: 8px 18px; cursor: pointer; }
</style>
</head>
<body>
<div id="stage">
<video id="vid" autoplay muted playsinline controls></video>
<div id="note" role="status"><strong id="noteTitle"></strong><span id="noteHint"></span><button id="noteBtn">Try again</button></div>
</div>
<div id="info">
  <div id="infoHead"><strong id="infoName"></strong><span id="infoJob"></span><span id="infoState"></span></div>
  <div id="infoTrack"><div id="infoBar"></div></div>
  <div id="infoStats"></div>
</div>
<canvas id="snapCanvas" width="480" height="270"></canvas>
<script>
const vid = document.getElementById('vid');
const canvas = document.getElementById('snapCanvas');
let sessionSeq = 0;
let kvsWs = null;
let kvsPc = null;
let flvPlayer = null;
let agoraClient = null;
let frameTimer = null;
let awsClockOffsetMs = 0;

// Opened in the user's own browser, not inside the Workbench: then the page shows its messages itself.
const standalone = window.parent === window;

function notifyParent(type, payload) {
  if (standalone) { showOwnState(type, payload || {}); return; }
  try {
    window.parent.postMessage(Object.assign({ source: 'anycubic-cam-player', type }, payload || {}), '*');
  } catch (_) {}
}

function stopFrameForwarder() {
  if (frameTimer) { clearInterval(frameTimer); frameTimer = null; }
}

function startFrameForwarder() {
  stopFrameForwarder();
  if (standalone) return;
  const ctx = canvas.getContext('2d');
  frameTimer = setInterval(() => {
    if (vid.readyState < 2 || !vid.videoWidth || !vid.videoHeight) return;
    try {
      canvas.width = 480;
      canvas.height = Math.max(180, Math.round(480 * (vid.videoHeight / vid.videoWidth)));
      ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
      canvas.toBlob((blob) => {
        if (!blob) return;
        fetch('/frame', { method: 'POST', body: blob }).catch(() => {});
      }, 'image/jpeg', 0.68);
    } catch (_) {}
  }, 380);
}

// Shows the picture only when a frame has arrived, and gives up when none comes or the picture stands still.
const FIRST_FRAME_MS = 30000;
const STALL_MS = 15000;
let watchTimer = null;
function fail(title, hint, retry = true) {
  teardown();
  notifyParent('error', { title, hint, retry });
}
function watchPicture(label) {
  let live = false;
  let position = -1;
  let since = Date.now();
  watchTimer = setInterval(() => {
    const now = Date.now();
    if (!live) {
      if (vid.readyState >= 2 && vid.videoWidth) {
        live = true;
        since = now;
        notifyParent('live', { label });
        startFrameForwarder();
      } else if (now - since > FIRST_FRAME_MS) {
        fail('No camera picture', 'The printer sent no picture. Close the camera in other programs and check that the printer is online.');
      }
      return;
    }
    if (vid.currentTime !== position || vid.paused || document.hidden) {
      position = vid.currentTime;
      since = now;
    } else if (now - since > STALL_MS) {
      fail('Camera picture stopped', 'The printer stopped sending the picture.');
    }
  }, 250);
}

function teardown() {
  sessionSeq++;
  if (watchTimer) { clearInterval(watchTimer); watchTimer = null; }
  stopFrameForwarder();
  if (kvsWs) {
    try { kvsWs.onopen = kvsWs.onmessage = kvsWs.onerror = kvsWs.onclose = null; kvsWs.close(); } catch (_) {}
    kvsWs = null;
  }
  if (kvsPc) {
    try { kvsPc.ontrack = kvsPc.onicecandidate = kvsPc.onconnectionstatechange = null; kvsPc.close(); } catch (_) {}
    kvsPc = null;
  }
  if (flvPlayer) {
    try { flvPlayer.pause(); flvPlayer.unload(); flvPlayer.detachMediaElement(); flvPlayer.destroy(); } catch (_) {}
    flvPlayer = null;
  }
  if (agoraClient) {
    const c = agoraClient;
    agoraClient = null;
    try { c.leave(); } catch (_) {}
  }
  try { vid.pause(); } catch (_) {}
  vid.srcObject = null;
  vid.removeAttribute('src');
  vid.load();
}

function loadScript(url, globalName) {
  if (window[globalName]) return Promise.resolve(window[globalName]);
  return new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = url;
    s.async = true;
    s.onload = () => window[globalName] ? resolve(window[globalName]) : reject(new Error(globalName + ' failed to initialize'));
    s.onerror = () => reject(new Error('Could not load ' + url));
    document.head.appendChild(s);
  });
}

// --- AWS SigV4 + Kinesis Video Streams WebRTC ---
function awsUriEncode(str) {
  return encodeURIComponent(String(str)).replace(/[!'()*]/g, (c) => '%' + c.charCodeAt(0).toString(16).toUpperCase());
}
function toHex(buf) {
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, '0')).join('');
}
async function sha256Hex(text) {
  return toHex(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text)));
}
async function hmacSha256(keyBytes, msgText) {
  const ck = await crypto.subtle.importKey('raw', keyBytes, { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return new Uint8Array(await crypto.subtle.sign('HMAC', ck, new TextEncoder().encode(msgText)));
}
async function deriveAwsSigningKey(secretKey, dateStamp, region, service) {
  const kDate = await hmacSha256(new TextEncoder().encode('AWS4' + secretKey), dateStamp);
  const kRegion = await hmacSha256(kDate, region);
  const kService = await hmacSha256(kRegion, service);
  return hmacSha256(kService, 'aws4_request');
}
function getAwsTimestamps() {
  const iso = new Date(Date.now() + awsClockOffsetMs).toISOString().replace(/[:-]|\.\d{3}/g, '');
  return { amzDate: iso, dateStamp: iso.slice(0, 8) };
}
async function awsKvsPost(endpointUrl, region, creds, bodyObj, allowSkewRetry = true) {
  const u = new URL(endpointUrl);
  const bodyStr = JSON.stringify(bodyObj);
  const { amzDate, dateStamp } = getAwsTimestamps();
  const service = 'kinesisvideo';
  const scope = `${dateStamp}/${region}/${service}/aws4_request`;
  const payloadHash = await sha256Hex(bodyStr);
  const canonicalHeaders =
    `content-type:application/json\n` +
    `host:${u.host}\n` +
    `x-amz-date:${amzDate}\n` +
    `x-amz-security-token:${creds.session_token}\n`;
  const signedHeaders = 'content-type;host;x-amz-date;x-amz-security-token';
  const canonicalReq = ['POST', u.pathname || '/', '', canonicalHeaders, signedHeaders, payloadHash].join('\n');
  const stringToSign = ['AWS4-HMAC-SHA256', amzDate, scope, await sha256Hex(canonicalReq)].join('\n');
  const sigKey = await deriveAwsSigningKey(creds.secret_access_key, dateStamp, region, service);
  const signature = toHex(await hmacSha256(sigKey, stringToSign));
  const authHeader = `AWS4-HMAC-SHA256 Credential=${creds.access_key_id}/${scope}, SignedHeaders=${signedHeaders}, Signature=${signature}`;
  const resp = await fetch(endpointUrl, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Amz-Date': amzDate,
      'X-Amz-Security-Token': creds.session_token,
      'Authorization': authHeader,
    },
    body: bodyStr,
  });
  if (!resp.ok) {
    const srvDate = resp.headers.get('date');
    if (resp.status === 403 && allowSkewRetry && srvDate) {
      const parsed = Date.parse(srvDate);
      if (!Number.isNaN(parsed)) {
        awsClockOffsetMs = parsed - Date.now();
        return awsKvsPost(endpointUrl, region, creds, bodyObj, false);
      }
    }
    const errTxt = await resp.text().catch(() => '');
    throw new Error(`KVS HTTP ${resp.status}: ${errTxt.slice(0, 160)}`);
  }
  return resp.json();
}
async function buildSignedKvsWssUrl(wssEndpoint, region, creds, channelARN, clientId) {
  const u = new URL(wssEndpoint.replace(/^wss:/i, 'https:'));
  const { amzDate, dateStamp } = getAwsTimestamps();
  const service = 'kinesisvideo';
  const scope = `${dateStamp}/${region}/${service}/aws4_request`;
  const params = {
    'X-Amz-Algorithm': 'AWS4-HMAC-SHA256',
    'X-Amz-ChannelARN': channelARN,
    'X-Amz-ClientId': clientId,
    'X-Amz-Credential': `${creds.access_key_id}/${scope}`,
    'X-Amz-Date': amzDate,
    'X-Amz-Expires': '299',
    'X-Amz-Security-Token': creds.session_token,
    'X-Amz-SignedHeaders': 'host',
  };
  const canonicalQs = Object.keys(params).sort().map((k) => `${awsUriEncode(k)}=${awsUriEncode(params[k])}`).join('&');
  const emptyHash = await sha256Hex('');
  const canonicalReq = ['GET', u.pathname || '/', canonicalQs, `host:${u.host}\n`, 'host', emptyHash].join('\n');
  const stringToSign = ['AWS4-HMAC-SHA256', amzDate, scope, await sha256Hex(canonicalReq)].join('\n');
  const sigKey = await deriveAwsSigningKey(creds.secret_access_key, dateStamp, region, service);
  const signature = toHex(await hmacSha256(sigKey, stringToSign));
  return `wss://${u.host}${u.pathname || '/'}?${canonicalQs}&X-Amz-Signature=${signature}`;
}

async function startAwsKvsWebRtc(creds, seq) {
  const region = creds.region;
  const kvsBase = `https://kinesisvideo.${region}.amazonaws.com`;
  notifyParent('status', { state: 'connecting', title: 'Connecting to Cloud Camera...', hint: 'Resolving AWS Kinesis WebRTC channel...' });
  const desc = await awsKvsPost(`${kvsBase}/describeSignalingChannel`, region, creds, { ChannelName: creds.channel_name });
  if (seq !== sessionSeq) return;
  const channelARN = desc && desc.ChannelInfo && desc.ChannelInfo.ChannelARN;
  if (!channelARN) throw new Error('Signaling channel ARN missing');
  const epRes = await awsKvsPost(`${kvsBase}/getSignalingChannelEndpoint`, region, creds, {
    ChannelARN: channelARN,
    SingleMasterChannelEndpointConfiguration: { Protocols: ['WSS', 'HTTPS'], Role: 'VIEWER' },
  });
  if (seq !== sessionSeq) return;
  const endpoints = {};
  (epRes.ResourceEndpointList || []).forEach((e) => { endpoints[e.Protocol] = e.ResourceEndpoint; });
  if (!endpoints.WSS || !endpoints.HTTPS) throw new Error('Incomplete KVS endpoints');
  const iceRes = await awsKvsPost(`${endpoints.HTTPS}/v1/get-ice-server-config`, region, creds, { ChannelARN: channelARN });
  if (seq !== sessionSeq) return;
  const iceServers = [
    { urls: `stun:stun.kinesisvideo.${region}.amazonaws.com:443` },
    { urls: ['stun:stun.l.google.com:19302', 'stun:stun.cloudflare.com:3478'] },
  ];
  (iceRes.IceServerList || []).forEach((s) => {
    iceServers.push({ urls: s.Uris, username: s.Username, credential: s.Password });
  });
  const clientId = 'orca_' + Math.random().toString(36).slice(2, 10);
  const wssUrl = await buildSignedKvsWssUrl(endpoints.WSS, region, creds, channelARN, clientId);
  if (seq !== sessionSeq) return;

  notifyParent('status', { state: 'connecting', title: 'Negotiating WebRTC...', hint: 'Connecting peer-to-peer stream to printer...' });
  const pc = new RTCPeerConnection({ iceServers, iceTransportPolicy: 'all' });
  kvsPc = pc;
  pc.addTransceiver('video', { direction: 'recvonly' });
  pc.addTransceiver('audio', { direction: 'recvonly' });
  pc.ontrack = (ev) => {
    if (seq !== sessionSeq) return;
    const stream = (ev.streams && ev.streams[0]) ? ev.streams[0] : new MediaStream([ev.track]);
    vid.srcObject = stream;
    vid.play().catch(() => {});
  };
  pc.onconnectionstatechange = () => {
    if (seq !== sessionSeq) return;
    if (pc.connectionState === 'failed') fail('Camera connection lost', 'The connection to the printer broke off.');
  };
  let remoteDescSet = false;
  const pendingCandidates = [];
  const ws = new WebSocket(wssUrl);
  kvsWs = ws;
  pc.onicecandidate = (ev) => {
    if (ev.candidate && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ action: 'ICE_CANDIDATE', messagePayload: btoa(JSON.stringify(ev.candidate)) }));
    }
  };
  ws.onopen = async () => {
    if (seq !== sessionSeq) return;
    try {
      const offer = await pc.createOffer({ offerToReceiveVideo: true, offerToReceiveAudio: true });
      await pc.setLocalDescription(offer);
      ws.send(JSON.stringify({ action: 'SDP_OFFER', messagePayload: btoa(JSON.stringify(pc.localDescription)) }));
    } catch (err) {
      if (seq === sessionSeq) fail('Camera failed', String(err && err.message || err));
    }
  };
  ws.onmessage = async (ev) => {
    if (seq !== sessionSeq || !ev.data || !String(ev.data).trim()) return;
    let msg;
    try { msg = JSON.parse(ev.data); } catch (_) { return; }
    let payload = null;
    if (msg.messagePayload) { try { payload = JSON.parse(atob(msg.messagePayload)); } catch (_) {} }
    if (msg.messageType === 'SDP_ANSWER' && payload) {
      await pc.setRemoteDescription(new RTCSessionDescription(payload));
      remoteDescSet = true;
      while (pendingCandidates.length) {
        const c = pendingCandidates.shift();
        await pc.addIceCandidate(new RTCIceCandidate(c)).catch(() => {});
      }
    } else if (msg.messageType === 'ICE_CANDIDATE' && payload) {
      if (remoteDescSet) pc.addIceCandidate(new RTCIceCandidate(payload)).catch(() => {});
      else pendingCandidates.push(payload);
    }
  };
  ws.onerror = () => {
    if (seq !== sessionSeq) return;
    if (!remoteDescSet) fail('Camera failed', 'Could not reach the camera service.');
  };
}

async function startAgoraCloudRtc(creds, seq) {
  notifyParent('status', { state: 'connecting', title: 'Loading Agora WebRTC...', hint: 'Initializing Shengwang/Agora cloud camera...' });
  const AgoraRTC = await loadScript('/js/agora.js', 'AgoraRTC');
  if (seq !== sessionSeq) return;
  AgoraRTC.setLogLevel(4);
  const client = AgoraRTC.createClient({ mode: 'live', codec: 'h264', role: 'host' });
  agoraClient = client;
  if (creds.encryption_mode && creds.encryption_key) {
    const rawMode = String(creds.encryption_mode).trim().toLowerCase().replace(/_/g, '-');
    const modeMap = {
      '1': 'aes-128-xts', '2': 'aes-128-ecb', '3': 'aes-256-xts', '4': 'sm4-128-ecb',
      '5': 'aes-128-gcm', '6': 'aes-256-gcm', '7': 'aes-128-gcm2', '8': 'aes-256-gcm2',
    };
    const encMode = modeMap[rawMode] || rawMode;
    const needsSalt = encMode === 'aes-128-gcm2' || encMode === 'aes-256-gcm2';
    let salt = undefined;
    if (needsSalt && creds.encryption_kdf_salt) {
      try {
        const raw = atob(creds.encryption_kdf_salt);
        salt = new Uint8Array(new ArrayBuffer(raw.length));
        for (let i = 0; i < raw.length; i++) salt[i] = raw.charCodeAt(i);
      } catch (_) {}
    }
    if (encMode && encMode !== 'none') {
      await client.setEncryptionConfig(encMode, String(creds.encryption_key), salt);
    }
  }
  let cameraUid = null;
  client.on('user-published', async (user, mediaType) => {
    if (seq !== sessionSeq) return;
    try {
      await client.subscribe(user, mediaType);
    } catch (err) {
      if (seq === sessionSeq && mediaType === 'video') fail('Camera failed', String(err && err.message || err));
      return;
    }
    if (seq !== sessionSeq) return;
    if (mediaType === 'video' && user.videoTrack) {
      vid.srcObject = new MediaStream([user.videoTrack.getMediaStreamTrack()]);
      vid.play().catch(() => {});
      cameraUid = user.uid;
    }
  });
  client.on('user-unpublished', (user, mediaType) => {
    if (seq === sessionSeq && mediaType === 'video' && user.uid === cameraUid) fail('Camera picture stopped', 'The printer stopped the camera.');
  });
  client.on('user-left', (user) => {
    if (seq === sessionSeq && user.uid === cameraUid) fail('Camera picture stopped', 'The printer left the camera channel.');
  });
  client.on('token-privilege-did-expire', () => {
    if (seq === sessionSeq) fail('Camera access expired', 'The camera needs new access data.');
  });
  client.on('connection-state-change', (state) => {
    if (seq === sessionSeq && state === 'DISCONNECTED') fail('Camera connection lost', 'The connection to the camera service broke off.');
  });
  await client.join(creds.appid, creds.channel, creds.rtc_token || null, creds.client_uid || null);
}

async function startLanFlvStream(url, seq) {
  notifyParent('status', { state: 'connecting', title: 'Connecting to LAN Camera...', hint: url });
  const flvjs = await loadScript('/js/flv.js', 'flvjs');
  if (seq !== sessionSeq) return;
  if (!flvjs.isSupported()) {
    fail('LAN camera not supported', 'This system cannot play H.264 video in OrcaSlicer. On Linux, installing the GStreamer plugins (gst-libav) may help.', false);
    return;
  }
  flvPlayer = flvjs.createPlayer(
    { type: 'flv', isLive: true, url, cors: true, hasAudio: false },
    { enableWorker: false, enableStashBuffer: false, stashInitialSize: 128, autoCleanupSourceBuffer: true }
  );
  flvPlayer.attachMediaElement(vid);
  flvPlayer.on(flvjs.Events.ERROR, (errType, errDetail) => {
    if (seq !== sessionSeq) return;
    fail('LAN camera failed', `${errType}: ${errDetail}.`);
  });
  flvPlayer.on(flvjs.Events.LOADING_COMPLETE, () => {
    if (seq === sessionSeq) fail('Camera picture stopped', 'The printer closed the stream.');
  });
  flvPlayer.load();
  await flvPlayer.play();
}

window.addEventListener('message', (ev) => {
  const msg = ev.data || {};
  if (msg.target !== 'anycubic-cam-player') return;
  if (msg.action === 'stop') {
    teardown();
    return;
  }
  if (msg.action === 'play') play(msg);
});

function play(msg) {
  teardown();
  const seq = sessionSeq;
  if (msg.mode === 'cloud_webrtc' && typeof RTCPeerConnection === 'undefined') {
    fail('Cloud camera not supported', 'WebRTC is missing or turned off here. Use another web browser, LAN Mode or the Anycubic app for the camera.', false);
    return;
  }
  watchPicture(msg.mode === 'cloud_webrtc' ? 'LIVE (Cloud)' : 'LIVE (LAN)');
  const p = msg.mode === 'cloud_webrtc'
    ? (msg.creds && msg.creds.provider === 'agora' ? startAgoraCloudRtc(msg.creds, seq) : startAwsKvsWebRtc(msg.creds, seq))
    : startLanFlvStream(msg.url, seq);
  p.catch((err) => {
    if (seq !== sessionSeq) return;
    fail('Camera failed', String(err && err.message || err));
  });
}

// --- In the user's own browser: the camera is on from Play to Stop in the Workbench ---
const RETRY_MS = [2000, 5000, 10000];
let printer = null; // whose camera is on, 0 = off
let unanswered = 0;
let retries = 0;
let retryTimer = null;
let liveSince = 0;

function showNote(title, hint, button) {
  document.getElementById('note').style.display = 'flex';
  document.getElementById('noteTitle').textContent = title;
  document.getElementById('noteHint').textContent = hint || '';
  document.getElementById('noteBtn').style.display = button ? '' : 'none';
}
function showOwnState(type, info) {
  if (type === 'status') showNote(info.title, info.hint, false);
  else if (type === 'live') {
    liveSince = Date.now();
    document.getElementById('note').style.display = 'none';
  } else if (type === 'error') {
    if (liveSince && Date.now() - liveSince > 60000) retries = 0;
    liveSince = 0;
    if (info.retry === false || retries >= RETRY_MS.length) {
      showNote(info.title, info.hint, info.retry !== false);
      return;
    }
    const wait = RETRY_MS[retries++];
    showNote(info.title, `${info.hint} Trying again (${retries} of ${RETRY_MS.length})...`, false);
    retryTimer = setTimeout(openCamera, wait);
  }
}
// The printers send H.264. Firefox needs an extra codec for it, which some Linux systems (Debian) turn off.
function cannotPlayH264() {
  try {
    return !RTCRtpReceiver.getCapabilities('video').codecs.some((c) => c.mimeType.toLowerCase() === 'video/h264');
  } catch (_) { return false; }
}
function showPrint(p) {
  const box = document.getElementById('info');
  if (!p || !p.state) { box.style.display = 'none'; return; }
  const text = (id, value) => { document.getElementById(id).textContent = value; };
  const temp = (now, target) => `${Number(now || 0).toFixed(0)} / ${Number(target || 0).toFixed(0)} \u00B0C`;
  const percent = Math.max(0, Math.min(100, Number(p.progress) || 0));
  const left = Number(p.remain_time) || 0;
  const minutes = Math.floor((left % 3600) / 60);
  text('infoName', p.device_name || '');
  text('infoJob', p.job_name || '');
  text('infoState', p.state);
  document.getElementById('infoBar').style.width = `${percent}%`;
  const stats = [
    ['Progress', `${percent}%`],
    ['Layer', `${p.curr_layer || 0} / ${p.total_layers || 0}`],
    ['Remaining', left <= 0 ? '--' : left >= 3600 ? `${Math.floor(left / 3600)}h ${minutes}m` : `${minutes}m`],
    ['Nozzle', temp(p.nozzle_temp, p.target_nozzle_temp)],
    ['Bed', temp(p.bed_temp, p.target_bed_temp)],
    ['Fan', `${Number(p.fan) || 0}%`],
    ['Speed', { 1: 'Quiet', 2: 'Standard', 3: 'Sport', 4: 'Ludicrous' }[p.speed_mode] || '--'],
  ];
  document.getElementById('infoStats').replaceChildren(...stats.map(([name, value]) => {
    const item = document.createElement('div');
    const label = document.createElement('span');
    label.textContent = name;
    item.append(label, value);
    return item;
  }));
  box.style.display = 'block';
}
async function askOrca(question) {
  const res = await fetch('/camera', { method: 'POST', body: question });
  return res.json();
}
// Follows Play and Stop in the Workbench, also when another printer is selected or OrcaSlicer is closed.
async function watchOrca() {
  let now = printer;
  try {
    const answer = await askOrca('state');
    now = answer.printer;
    unanswered = 0;
    showPrint(answer.print);
  } catch (_) {
    if (++unanswered >= 3) { now = -1; showPrint(null); }
  }
  if (now !== printer) {
    printer = now;
    clearTimeout(retryTimer);
    teardown();
    retries = 0;
    liveSince = 0;
    if (now > 0) openCamera();
    else if (now < 0) showNote('OrcaSlicer is closed', 'The camera works only while OrcaSlicer is open.', false);
    else showNote('The camera is off', 'Click Play in the Anycubic Workbench to turn it on.', false);
  }
  setTimeout(watchOrca, 2000);
}
async function openCamera() {
  clearTimeout(retryTimer);
  if (typeof RTCPeerConnection !== 'undefined' && cannotPlayH264()) {
    showNote('This browser cannot play the camera', `The H.264 video codec is missing or turned off here.

Recommended: open this address in Chromium or Chrome:
${location.href}` + (/firefox/i.test(navigator.userAgent) ? `

To use Firefox instead, open about:config and:
1. Reset media.gmp-manager.lastCheck
2. Set media.gmp-gmpopenh264.enabled to true (if it already is, turn it off and on)
3. Wait about 10 seconds and click "Try again"` : ''), true);
    return;
  }
  showNote('Starting camera...', 'Requesting access from Anycubic Cloud...', false);
  const wanted = printer;
  let answer;
  try {
    answer = await askOrca('start');
  } catch (_) {
    if (printer === wanted) fail('OrcaSlicer does not answer', 'The camera works only while OrcaSlicer is open.');
    return;
  }
  if (printer !== wanted || answer.printer !== wanted) return;
  if (!answer.creds) {
    fail('Camera unavailable', answer.error || 'Anycubic Cloud gave no access to the camera.');
    return;
  }
  play({ mode: 'cloud_webrtc', creds: answer.creds });
}

if (standalone) {
  document.title = 'Anycubic camera';
  document.getElementById('noteBtn').onclick = () => { retries = 0; openCamera(); };
  watchOrca();
} else {
  notifyParent('ready');
}
</script>
</body>
</html>
"""
