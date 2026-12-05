/**
 * AI Year Report 离线音频与电影级音效引擎（100% 本地离线，零第三方依赖，零网络请求）。
 *
 * 从全局注入的 `window.__AI_WRAPPED_BGM_URI__`（或显式传入的 base64 data URI）
 * 本地解码温情回顾配乐（D 大调 75 BPM，每小节 3.2s），提供三大核心能力：
 * 1. 9:16 短视频离线录制双层混流（`createVideoAudioSession` + `pickVideoMimeWithAudio`）：
 *    将温情钢琴弦乐 BGM 与 7 幕帧级卡点转场/结晶/终幕音效混音后直接烤入 MP4/WebM 音轨。
 * 2. 6 幕 Story 剧场循环背景音乐控制（`StoryBgmController`）：
 *    支持无缝循环、平滑淡入淡出、暂停续播与优雅降级 `<audio>`。
 * 3. D 大调同调电影级交互与动效音效引擎（`StorySfxEngine`）：
 *    覆盖按钮轻触、开关确认、滑屏微风转场、核心大字聚形落定钟琴、数字滚动微滴答、
 *    图表展开涟漪与终幕竖琴绽放，与温情 BGM 和声高度融洽。
 */
(function (global) {
  "use strict";

  const DEFAULT_VIDEO_SCENES_MS = [3200, 3200, 3200, 3200, 3200, 3200, 4000];
  const DEFAULT_VIDEO_TOTAL_MS = 23200;
  const DEFAULT_VIDEO_BGM_GAIN = 0.82;
  const DEFAULT_VIDEO_SFX_GAIN = 0.62;
  const DEFAULT_VIDEO_FADE_IN_SEC = 0.28;
  const DEFAULT_VIDEO_FADE_OUT_SEC = 1.65;
  const DEFAULT_STORY_VOLUME = 0.70;
  const DEFAULT_SFX_VOLUME = 0.68;

  // D 大调和声音阶频率表（与 75 BPM D Major 温情配乐 100% 同调和谐）
  const D_MAJOR = {
    D2: 73.42,
    D3: 146.83,
    A3: 220.0,
    D4: 293.66,
    E4: 329.63,
    Fs4: 369.99,
    A4: 440.0,
    B4: 493.88,
    D5: 587.33,
    E5: 659.25,
    Fs5: 739.99,
    G5: 783.99,
    A5: 880.0,
    B5: 987.77,
    Cs6: 1108.73,
    D6: 1174.66,
    E6: 1318.51,
    Fs6: 1479.98
  };

  // 每幕核心大字聚形落定的递进音程（温暖由低到高，第 6 幕呈现丰满 Dmaj9 绽放）
  const HERO_REVEAL_VOICINGS = [
    [D_MAJOR.D5, D_MAJOR.A5],
    [D_MAJOR.E5, D_MAJOR.B5],
    [D_MAJOR.Fs5, D_MAJOR.Cs6],
    [D_MAJOR.G5, D_MAJOR.D6, D_MAJOR.Fs6],
    [D_MAJOR.A5, D_MAJOR.E6],
    [D_MAJOR.D5, D_MAJOR.Fs5, D_MAJOR.A5, D_MAJOR.Cs6, D_MAJOR.E6]
  ];

  // 单条 base64 解码缓存，避免重复对音频字符串执行 atob
  let cachedUriKey = "";
  let cachedBytes = null;

  function getAudioContextCtor() {
    return global.AudioContext || global.webkitAudioContext || null;
  }

  function resolveBgmUri(bgmUri) {
    if (typeof bgmUri === "string" && bgmUri.trim()) {
      return bgmUri.trim();
    }
    if (typeof global.__AI_WRAPPED_BGM_URI__ === "string" && global.__AI_WRAPPED_BGM_URI__.trim()) {
      return global.__AI_WRAPPED_BGM_URI__.trim();
    }
    return "";
  }

  function parseAudioDataUri(uri) {
    if (typeof uri !== "string") return null;
    const trimmed = uri.trim();
    if (!trimmed) return null;
    const commaIdx = trimmed.indexOf(",");
    if (commaIdx <= 0) return null;
    const header = trimmed.slice(0, commaIdx).toLowerCase();
    if (!header.startsWith("data:audio/") || !header.includes(";base64")) {
      return null;
    }
    const b64 = trimmed.slice(commaIdx + 1).replace(/\s+/g, "");
    if (!b64 || b64.length < 4) return null;
    return { header, b64, uri: trimmed };
  }

  /**
   * 判断是否存在有效内嵌 base64 音频 data URI。
   */
  function hasBgm(bgmUri) {
    return Boolean(parseAudioDataUri(resolveBgmUri(bgmUri)));
  }

  /**
   * 纯本地将 base64 音频 data URI 转为全新 ArrayBuffer（零网络请求，兼容 file://）。
   * 每次返回独立副本，防止 decodeAudioData detach 共享缓冲区。
   */
  function decodeBase64DataUri(bgmUri) {
    const resolved = resolveBgmUri(bgmUri);
    const parsed = parseAudioDataUri(resolved);
    if (!parsed) return null;
    if (typeof global.atob !== "function") return null;

    try {
      if (cachedUriKey === parsed.uri && cachedBytes) {
        return cachedBytes.slice().buffer;
      }
      const binStr = global.atob(parsed.b64);
      const len = binStr.length;
      if (!len) return null;
      const bytes = new Uint8Array(len);
      for (let i = 0; i < len; i++) {
        bytes[i] = binStr.charCodeAt(i);
      }
      cachedUriKey = parsed.uri;
      cachedBytes = bytes;
      return bytes.slice().buffer;
    } catch (_) {
      return null;
    }
  }

  /**
   * 兼容 Promise 与旧版回调签名的 AudioContext.decodeAudioData 封装。
   */
  function decodeAudioBuffer(ctx, arrayBuffer) {
    return new Promise((resolve, reject) => {
      if (!ctx || !arrayBuffer) {
        reject(new Error("Invalid audio context or buffer"));
        return;
      }
      let settled = false;
      const onSuccess = (decoded) => {
        if (settled) return;
        settled = true;
        resolve(decoded);
      };
      const onError = (err) => {
        if (settled) return;
        settled = true;
        reject(err || new Error("Audio decode failed"));
      };
      try {
        const ret = ctx.decodeAudioData(arrayBuffer, onSuccess, onError);
        if (ret && typeof ret.then === "function") {
          ret.then(onSuccess, onError);
        }
      } catch (err) {
        onError(err);
      }
    });
  }

  /**
   * 尝试非阻塞解锁 AudioContext，避免无头浏览器或未解锁策略下挂起。
   */
  function tryResumeContext(ctx) {
    if (!ctx || ctx.state !== "suspended" || typeof ctx.resume !== "function") {
      return;
    }
    try {
      const p = ctx.resume();
      if (p && typeof p.catch === "function") {
        p.catch(() => {});
      }
    } catch (_) {}
  }

  function safeCloseContext(ctx) {
    if (!ctx || ctx.state === "closed" || typeof ctx.close !== "function") return;
    try {
      const p = ctx.close();
      if (p && typeof p.catch === "function") {
        p.catch(() => {});
      }
    } catch (_) {}
  }

  function safeStopSource(source) {
    if (!source) return;
    try { source.stop(); } catch (_) {}
    try { source.disconnect(); } catch (_) {}
  }

  function createGentleLimiter(ctx) {
    if (!ctx || typeof ctx.createDynamicsCompressor !== "function") return null;
    try {
      const comp = ctx.createDynamicsCompressor();
      comp.threshold.setValueAtTime(-2.5, ctx.currentTime);
      comp.knee.setValueAtTime(8, ctx.currentTime);
      comp.ratio.setValueAtTime(4, ctx.currentTime);
      comp.attack.setValueAtTime(0.005, ctx.currentTime);
      comp.release.setValueAtTime(0.12, ctx.currentTime);
      return comp;
    } catch (_) {
      return null;
    }
  }

  /**
   * 裁去 AAC/M4A 编解码器首尾 priming 静音填充帧，并尽量对齐 8 小节（25.600s）整数拍，
   * 避免 Story 循环接缝出现轻微停顿或咔哒声。
   */
  function computeSeamlessLoopBounds(audioBuffer) {
    const dur = audioBuffer && Number.isFinite(audioBuffer.duration) ? audioBuffer.duration : 0;
    if (dur <= 0.2) return { start: 0, end: Math.max(0.1, dur) };
    let start = 0;
    try {
      const sr = audioBuffer.sampleRate || 44100;
      const ch = audioBuffer.getChannelData(0);
      const maxProbe = Math.min(ch.length, Math.floor(sr * 0.06));
      let firstNonSilent = 0;
      for (let i = 0; i < maxProbe; i++) {
        if (Math.abs(ch[i]) > 0.0008) {
          firstNonSilent = i;
          break;
        }
      }
      // 仅去除编解码前导静音（通常 ~1024 samples ≈ 23.2ms），保留原曲渐入
      if (firstNonSilent > 64 && firstNonSilent < maxProbe) {
        start = Math.max(0, (firstNonSilent - 32) / sr);
      }
    } catch (_) {
      start = 0;
    }
    let end = dur;
    const rem = dur - start;
    // 内置 75 BPM 8 小节配乐净时长为 25.600s，对齐整小节循环更丝滑
    if (rem >= 25.55 && rem <= 25.85) {
      end = Math.min(dur, start + 25.6);
    }
    if (end - start < 0.5) {
      return { start: 0, end: dur };
    }
    return { start, end };
  }

  // ===== 离线物理/声学建模 SFX 合成基元（实时交互与短视频离线渲染共用） =====

  function createNoiseBuffer(ctx, durationSec) {
    const sr = ctx.sampleRate || 44100;
    const len = Math.max(256, Math.floor(sr * durationSec));
    const buf = ctx.createBuffer(1, len, sr);
    const data = buf.getChannelData(0);
    // 轻柔粉红化白噪声，避免尖锐嘶声
    let b0 = 0, b1 = 0, b2 = 0;
    let seed = 20260517;
    for (let i = 0; i < len; i++) {
      seed = (seed * 1664525 + 1013904223) >>> 0;
      const white = (seed / 2147483648) - 1;
      b0 = 0.997 * b0 + white * 0.029;
      b1 = 0.985 * b1 + white * 0.032;
      b2 = 0.950 * b2 + white * 0.048;
      data[i] = Math.max(-1, Math.min(1, (b0 + b1 + b2 + white * 0.14) * 1.45));
    }
    return buf;
  }

  /**
   * 轻量级温润大厅空间母线（双延迟交叉反馈 + 2.8kHz 暖色低通阻尼），
   * 让所有钟琴、竖琴与微风转场自然融入温情钢琴弦乐的同一声场。
   */
  function createWarmAmbienceBus(ctx, destination, masterVolume) {
    const input = ctx.createGain();
    input.gain.setValueAtTime(1.0, ctx.currentTime);

    const out = ctx.createGain();
    out.gain.setValueAtTime(masterVolume, ctx.currentTime);
    out.connect(destination);

    // 干声直通
    const dry = ctx.createGain();
    dry.gain.setValueAtTime(0.84, ctx.currentTime);
    input.connect(dry);
    dry.connect(out);

    // 温润双延迟空间反射
    let nodesToDisconnect = [input, out, dry];
    try {
      if (typeof ctx.createDelay === "function" && typeof ctx.createBiquadFilter === "function") {
        const d1 = ctx.createDelay(0.5);
        const d2 = ctx.createDelay(0.5);
        d1.delayTime.setValueAtTime(0.068, ctx.currentTime);
        d2.delayTime.setValueAtTime(0.112, ctx.currentTime);

        const damp1 = ctx.createBiquadFilter();
        damp1.type = "lowpass";
        damp1.frequency.setValueAtTime(2700, ctx.currentTime);
        const damp2 = ctx.createBiquadFilter();
        damp2.type = "lowpass";
        damp2.frequency.setValueAtTime(2200, ctx.currentTime);

        const fb1 = ctx.createGain();
        const fb2 = ctx.createGain();
        fb1.gain.setValueAtTime(0.26, ctx.currentTime);
        fb2.gain.setValueAtTime(0.24, ctx.currentTime);

        const wet = ctx.createGain();
        wet.gain.setValueAtTime(0.32, ctx.currentTime);

        input.connect(d1);
        input.connect(d2);
        d1.connect(damp1);
        d2.connect(damp2);
        damp1.connect(wet);
        damp2.connect(wet);
        damp1.connect(fb1);
        fb1.connect(d2);
        damp2.connect(fb2);
        fb2.connect(d1);
        wet.connect(out);

        nodesToDisconnect.push(d1, d2, damp1, damp2, fb1, fb2, wet);
      }
    } catch (_) {}

    return {
      input,
      out,
      dispose() {
        for (let i = 0; i < nodesToDisconnect.length; i++) {
          try { nodesToDisconnect[i].disconnect(); } catch (_) {}
        }
        nodesToDisconnect = [];
      }
    };
  }

  /**
   * 琉璃钟琴 / 温润竖琴单音（基频正弦 + 柔和泛音 + 可选立体声声像展开）。
   */
  function scheduleBellNote(ctx, dest, when, freq, gainPeak, decaySec, brightness, pan) {
    if (!ctx || !dest || !Number.isFinite(freq) || freq <= 20) return;
    const t = Math.max(ctx.currentTime, when);
    const dur = Math.max(0.08, decaySec || 0.75);
    const peak = Math.max(0.001, gainPeak || 0.08);
    const bright = Number.isFinite(brightness) ? brightness : 0.25;

    let noteOut = dest;
    if (Number.isFinite(pan) && Math.abs(pan) > 0.01 && typeof ctx.createStereoPanner === "function") {
      try {
        const panner = ctx.createStereoPanner();
        panner.pan.setValueAtTime(Math.max(-1, Math.min(1, pan)), t);
        panner.connect(dest);
        noteOut = panner;
      } catch (_) {}
    }

    // 1) 主基频（温润正弦）
    const osc1 = ctx.createOscillator();
    const g1 = ctx.createGain();
    osc1.type = "sine";
    osc1.frequency.setValueAtTime(freq, t);
    g1.gain.setValueAtTime(0.0001, t);
    g1.gain.linearRampToValueAtTime(peak, t + 0.012);
    g1.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc1.connect(g1);
    g1.connect(noteOut);
    osc1.start(t);
    osc1.stop(t + dur + 0.04);

    // 2) 柔和八度泛音（增加晶莹透明感，更快衰减避免刺耳）
    if (bright > 0.02 && freq * 2 < 9500) {
      const osc2 = ctx.createOscillator();
      const g2 = ctx.createGain();
      osc2.type = "triangle";
      osc2.frequency.setValueAtTime(freq * 2, t);
      g2.gain.setValueAtTime(0.0001, t);
      g2.gain.linearRampToValueAtTime(peak * bright, t + 0.008);
      g2.gain.exponentialRampToValueAtTime(0.0001, t + dur * 0.42);
      osc2.connect(g2);
      g2.connect(noteOut);
      osc2.start(t);
      osc2.stop(t + dur * 0.45 + 0.03);
    }
  }

  /**
   * 极克制的电影级温润低频空气托底（用于核心大字落定与终幕海报展开）。
   */
  function scheduleWarmSubBloom(ctx, dest, when, freq, gainPeak, decaySec) {
    if (!ctx || !dest) return;
    const t = Math.max(ctx.currentTime, when);
    const dur = Math.max(0.18, decaySec || 0.65);
    const osc = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = "sine";
    osc.frequency.setValueAtTime(freq * 1.12, t);
    osc.frequency.exponentialRampToValueAtTime(Math.max(40, freq), t + 0.14);
    g.gain.setValueAtTime(0.0001, t);
    g.gain.linearRampToValueAtTime(gainPeak || 0.08, t + 0.035);
    g.gain.exponentialRampToValueAtTime(0.0001, t + dur);
    osc.connect(g);
    g.connect(dest);
    osc.start(t);
    osc.stop(t + dur + 0.05);
  }

  /**
   * 丝滑空气感微风转场（滤波粉红噪声扫描 + 极轻风铃泛音）。
   */
  function scheduleAirWhoosh(ctx, dest, noiseBuf, when, direction, intensity) {
    if (!ctx || !dest || !noiseBuf) return;
    const t = Math.max(ctx.currentTime, when);
    const dur = 0.36;
    const dir = direction < 0 ? -1 : 1;
    const gainLvl = Math.max(0.02, Math.min(0.32, (intensity || 1) * 0.11));

    try {
      const src = ctx.createBufferSource();
      src.buffer = noiseBuf;

      const bp = ctx.createBiquadFilter();
      bp.type = "bandpass";
      bp.Q.setValueAtTime(1.8, t);
      if (dir > 0) {
        bp.frequency.setValueAtTime(340, t);
        bp.frequency.exponentialRampToValueAtTime(1650, t + 0.15);
        bp.frequency.exponentialRampToValueAtTime(480, t + dur);
      } else {
        bp.frequency.setValueAtTime(1350, t);
        bp.frequency.exponentialRampToValueAtTime(420, t + dur);
      }

      const g = ctx.createGain();
      g.gain.setValueAtTime(0.0001, t);
      g.gain.linearRampToValueAtTime(gainLvl, t + 0.10);
      g.gain.exponentialRampToValueAtTime(0.0001, t + dur);

      src.connect(bp);
      bp.connect(g);
      g.connect(dest);
      src.start(t, 0, dur + 0.05);
      src.stop(t + dur + 0.06);
    } catch (_) {}

    // 极轻柔的星尘泛音尾韵
    const shimmerFreq = dir > 0 ? D_MAJOR.A5 : D_MAJOR.Fs5;
    scheduleBellNote(ctx, dest, t + 0.05, shimmerFreq, 0.026 * (intensity || 1), 0.38, 0.18);
  }

  /**
   * 温润高级交互轻触音效（木质/琉璃短促瞬态 + 极轻谐波确认）。
   */
  function scheduleTactileClick(ctx, dest, noiseBuf, when, kind) {
    if (!ctx || !dest) return;
    const t = Math.max(ctx.currentTime, when);
    const mode = kind || "tap";

    // 短促有机触感瞬态（14ms 高通/带通柔和敲击）
    if (noiseBuf) {
      try {
        const src = ctx.createBufferSource();
        src.buffer = noiseBuf;
        const bp = ctx.createBiquadFilter();
        bp.type = "bandpass";
        bp.frequency.setValueAtTime(mode === "soft" ? 1500 : 2100, t);
        bp.Q.setValueAtTime(2.6, t);
        const g = ctx.createGain();
        g.gain.setValueAtTime(0.0001, t);
        g.gain.linearRampToValueAtTime(mode === "soft" ? 0.036 : 0.058, t + 0.003);
        g.gain.exponentialRampToValueAtTime(0.0001, t + 0.024);
        src.connect(bp);
        bp.connect(g);
        g.connect(dest);
        src.start(t, 0.02, 0.03);
        src.stop(t + 0.032);
      } catch (_) {}
    }

    // 温润 D 大调微型音色回响
    if (mode === "toggle-on") {
      scheduleBellNote(ctx, dest, t, D_MAJOR.Fs5, 0.042, 0.16, 0.15);
      scheduleBellNote(ctx, dest, t + 0.045, D_MAJOR.A5, 0.052, 0.24, 0.20);
    } else if (mode === "toggle-off") {
      scheduleBellNote(ctx, dest, t, D_MAJOR.A5, 0.042, 0.14, 0.12);
      scheduleBellNote(ctx, dest, t + 0.045, D_MAJOR.Fs5, 0.044, 0.22, 0.12);
    } else if (mode === "open") {
      scheduleBellNote(ctx, dest, t, D_MAJOR.D5, 0.055, 0.36, 0.18);
      scheduleBellNote(ctx, dest, t + 0.055, D_MAJOR.A5, 0.062, 0.48, 0.24);
    } else if (mode === "tick") {
      scheduleBellNote(ctx, dest, t, D_MAJOR.D6, 0.018, 0.045, 0.08);
    } else {
      scheduleBellNote(ctx, dest, t, mode === "soft" ? D_MAJOR.A5 : D_MAJOR.D6, 0.038, 0.13, 0.14);
    }
  }

  /**
   * 每一幕核心大字聚形落定音效（粒子融墨 + 光学扫光瞬间触发）。
   */
  function scheduleHeroReveal(ctx, dest, when, sceneIdx, gainScale) {
    if (!ctx || !dest) return;
    const t = Math.max(ctx.currentTime, when);
    const idx = Math.max(0, Math.min(HERO_REVEAL_VOICINGS.length - 1, Number(sceneIdx) || 0));
    const notes = HERO_REVEAL_VOICINGS[idx];
    const scale = Number.isFinite(gainScale) ? gainScale : 1.0;
    const isClimax = idx === 5;

    for (let i = 0; i < notes.length; i++) {
      const delay = isClimax ? (i * 0.048) : (i * 0.055);
      const decay = isClimax ? (1.25 - i * 0.06) : (0.88 - i * 0.08);
      const peak = (isClimax ? 0.072 : 0.064) * (1 - i * 0.08) * scale;
      const pan = notes.length > 1 ? (-0.26 + (0.52 * i) / (notes.length - 1)) : 0;
      scheduleBellNote(ctx, dest, t + delay, notes[i], peak, decay, isClimax ? 0.30 : 0.22, pan);
    }
    // 极其克制的温润低频托底，让大字落地既有高级感又有空间冲击力
    scheduleWarmSubBloom(
      ctx,
      dest,
      t,
      isClimax ? D_MAJOR.D3 : D_MAJOR.A3 * 0.5,
      (isClimax ? 0.11 : 0.065) * scale,
      isClimax ? 0.92 : 0.48
    );
  }

  /**
   * 图表 / 柱状图展开时的轻柔五声音阶涟漪。
   */
  function scheduleChartRipple(ctx, dest, when, gainScale) {
    if (!ctx || !dest) return;
    const t = Math.max(ctx.currentTime, when);
    const sc = Number.isFinite(gainScale) ? gainScale : 1.0;
    const seq = [D_MAJOR.D5, D_MAJOR.Fs5, D_MAJOR.A5];
    const pans = [-0.22, 0, 0.22];
    for (let i = 0; i < seq.length; i++) {
      scheduleBellNote(ctx, dest, t + i * 0.058, seq[i], 0.028 * sc, 0.34, 0.16, pans[i]);
    }
  }

  /**
   * 终幕海报定格 / 展开完整高清海报时的电影级竖琴绽放。
   */
  function scheduleFinaleBloom(ctx, dest, noiseBuf, when, gainScale) {
    if (!ctx || !dest) return;
    const t = Math.max(ctx.currentTime, when);
    const sc = Number.isFinite(gainScale) ? gainScale : 1.0;

    scheduleAirWhoosh(ctx, dest, noiseBuf, t, 1, 1.15 * sc);
    const arp = [D_MAJOR.D4, D_MAJOR.A4, D_MAJOR.E5, D_MAJOR.Fs5, D_MAJOR.A5, D_MAJOR.D6];
    for (let i = 0; i < arp.length; i++) {
      const pan = -0.36 + (0.72 * i) / (arp.length - 1);
      scheduleBellNote(ctx, dest, t + 0.05 + i * 0.052, arp[i], (0.066 - i * 0.005) * sc, 1.45, 0.28, pan);
    }
    scheduleWarmSubBloom(ctx, dest, t + 0.04, D_MAJOR.D2 * 2, 0.12 * sc, 1.25);
  }

  /**
   * 在短视频高潮 SFX 瞬间对 BGM 施加轻柔动态闪避（约 -2.1 dB），保持音色通透不闷糊。
   */
  function scheduleVideoBgmDucking(gainParam, baseGain, t0, fadeInEnd, fadeOutStart, sceneDurationsMs) {
    if (!gainParam) return;
    const scenes = Array.isArray(sceneDurationsMs) && sceneDurationsMs.length >= 6
      ? sceneDurationsMs
      : DEFAULT_VIDEO_SCENES_MS;
    const hits = [];
    let accSec = 0;
    for (let i = 0; i < scenes.length; i++) {
      const durSec = Math.max(0.5, Number(scenes[i]) / 1000);
      if (i < 6) {
        hits.push({ t: t0 + accSec + 0.56, depth: i === 5 ? 0.74 : 0.80, hold: 0.14, rel: 0.46 });
      } else {
        hits.push({ t: t0 + accSec, depth: 0.72, hold: 0.20, rel: 0.58 });
      }
      accSec += durSec;
    }
    for (let i = 0; i < hits.length; i++) {
      const h = hits[i];
      const dipStart = h.t - 0.03;
      const dipEnd = h.t + h.hold + h.rel;
      if (dipStart <= fadeInEnd + 0.04 || dipEnd >= fadeOutStart - 0.05) continue;
      try {
        gainParam.setValueAtTime(baseGain, dipStart);
        gainParam.linearRampToValueAtTime(baseGain * h.depth, h.t + 0.02);
        gainParam.setValueAtTime(baseGain * h.depth, h.t + h.hold);
        gainParam.linearRampToValueAtTime(baseGain, dipEnd);
      } catch (_) {}
    }
  }

  /**
   * 为 9:16 离线短视频按精确场景时间轴排程全套同调电影音效。
   */
  function scheduleVideoTimelineSfx(ctx, sfxDest, noiseBuf, t0, sceneDurationsMs) {
    const scenes = Array.isArray(sceneDurationsMs) && sceneDurationsMs.length >= 6
      ? sceneDurationsMs
      : DEFAULT_VIDEO_SCENES_MS;
    let accSec = 0;

    // 开场丝滑微风呼吸
    scheduleAirWhoosh(ctx, sfxDest, noiseBuf, t0 + 0.04, 1, 0.85);

    for (let i = 0; i < scenes.length; i++) {
      const durSec = Math.max(0.5, Number(scenes[i]) / 1000);
      const sceneStart = t0 + accSec;

      if (i > 0 && i < 6) {
        // 切幕瞬间丝滑微风转场
        scheduleAirWhoosh(ctx, sfxDest, noiseBuf, sceneStart, 1, i === 5 ? 1.15 : 0.92);
      }

      if (i < 6) {
        // 0.56s 处与 WebGL 粒子结晶 + 光学扫光 1:1 帧级卡点
        scheduleHeroReveal(ctx, sfxDest, sceneStart + 0.56, i, i === 5 ? 1.12 : 0.92);
        // 第 2 幕模型条形图 & 第 3 幕 24h 频谱图展开涟漪
        if (i === 2 || i === 3) {
          scheduleChartRipple(ctx, sfxDest, sceneStart + 0.90, 0.85);
        }
      } else {
        // 第 7 幕（终极海报定格）：在音乐主和弦温暖落点同步竖琴绽放
        scheduleFinaleBloom(ctx, sfxDest, noiseBuf, sceneStart, 1.05);
      }

      accSec += durSec;
    }
  }

  /**
   * 优先选择支持音视频双轨录制的 MediaRecorder MIME 类型。
   * 当 `withAudio` 显式为 false 时，回退为纯视频 MIME 优先级。
   */
  function pickVideoMimeWithAudio(withAudio) {
    if (typeof global.MediaRecorder === "undefined") return null;
    const isSupported = typeof global.MediaRecorder.isTypeSupported === "function"
      ? (m) => {
          try { return Boolean(global.MediaRecorder.isTypeSupported(m)); } catch (_) { return false; }
        }
      : () => false;

    const wantAudio = withAudio !== false;
    const audioCandidates = [
      { mime: "video/mp4;codecs=avc1.640028,mp4a.40.2", ext: "mp4", hasAudioCodec: true },
      { mime: "video/mp4;codecs=avc1.4d002a,mp4a.40.2", ext: "mp4", hasAudioCodec: true },
      { mime: "video/mp4;codecs=avc1.42E01E,mp4a.40.2", ext: "mp4", hasAudioCodec: true },
      { mime: "video/mp4;codecs=h264,aac", ext: "mp4", hasAudioCodec: true },
      { mime: "video/mp4", ext: "mp4", hasAudioCodec: true },
      { mime: "video/webm;codecs=vp9,opus", ext: "webm", hasAudioCodec: true },
      { mime: "video/webm;codecs=vp8,opus", ext: "webm", hasAudioCodec: true },
      { mime: "video/webm", ext: "webm", hasAudioCodec: true }
    ];
    const videoOnlyCandidates = [
      { mime: "video/mp4;codecs=avc1.640028", ext: "mp4", hasAudioCodec: false },
      { mime: "video/mp4;codecs=avc1.4d002a", ext: "mp4", hasAudioCodec: false },
      { mime: "video/mp4;codecs=avc1.42E01E", ext: "mp4", hasAudioCodec: false },
      { mime: "video/mp4;codecs=h264", ext: "mp4", hasAudioCodec: false },
      { mime: "video/mp4", ext: "mp4", hasAudioCodec: false },
      { mime: "video/webm;codecs=vp9", ext: "webm", hasAudioCodec: false },
      { mime: "video/webm;codecs=vp8", ext: "webm", hasAudioCodec: false },
      { mime: "video/webm", ext: "webm", hasAudioCodec: false }
    ];

    const list = wantAudio ? audioCandidates.concat(videoOnlyCandidates) : videoOnlyCandidates;
    for (let i = 0; i < list.length; i++) {
      if (isSupported(list[i].mime)) {
        return {
          mime: list[i].mime,
          ext: list[i].ext,
          hasAudioCodec: list[i].hasAudioCodec
        };
      }
    }
    return { mime: "", ext: "webm", hasAudioCodec: false };
  }

  function createNoopVideoSession() {
    return {
      stream: null,
      audioTracks: [],
      hasAudio: false,
      start() {},
      stop() {},
      setMonitor() {},
      getLevels(barCount) {
        return new Array(Math.max(1, Number(barCount) || 8)).fill(0);
      }
    };
  }

  /**
   * 创建 9:16 短视频导出专用音画同步双层混音会话（async）：
   * - 底层：温情 D 大调钢琴弦乐配乐（前 0.28s 淡入，末尾 1.65s 柔和淡出）
   * - 顶层：7 幕帧级卡点同调电影音效（转场微风 + 大字结晶钟琴 + 图表涟漪 + 终幕竖琴绽放）
   *
   * 返回：{ stream, audioTracks, hasAudio, start(), stop() }
   */
  async function createVideoAudioSession(bgmUri, totalMs, options) {
    let uriArg = bgmUri;
    let durationMs = totalMs;
    let opts = options;
    if (typeof bgmUri === "number" && typeof totalMs !== "number") {
      opts = totalMs;
      durationMs = bgmUri;
      uriArg = undefined;
    }

    const resolvedUri = resolveBgmUri(uriArg);
    if (!hasBgm(resolvedUri)) {
      return createNoopVideoSession();
    }

    const AC = getAudioContextCtor();
    if (!AC) {
      return createNoopVideoSession();
    }

    const rawBuffer = decodeBase64DataUri(resolvedUri);
    if (!rawBuffer) {
      return createNoopVideoSession();
    }

    const sceneDurationsMs = (opts && Array.isArray(opts.sceneDurationsMs) && opts.sceneDurationsMs.length >= 6)
      ? opts.sceneDurationsMs
      : DEFAULT_VIDEO_SCENES_MS;
    const enableSfx = !(opts && opts.enableSfx === false);
    const isMotionPoster = Boolean(opts && opts.mode === "motion-poster");

    const totalSec = Number.isFinite(Number(durationMs)) && Number(durationMs) > 0
      ? Math.max(0.5, Number(durationMs) / 1000)
      : DEFAULT_VIDEO_TOTAL_MS / 1000;

    let ctx = null;
    try {
      ctx = new AC();
      if (typeof ctx.createMediaStreamDestination !== "function") {
        safeCloseContext(ctx);
        return createNoopVideoSession();
      }
      tryResumeContext(ctx);

      const audioBuffer = await decodeAudioBuffer(ctx, rawBuffer);
      if (!audioBuffer || !Number.isFinite(audioBuffer.duration) || audioBuffer.duration <= 0) {
        safeCloseContext(ctx);
        return createNoopVideoSession();
      }

      const dest = ctx.createMediaStreamDestination();
      const audioTracks = dest && dest.stream ? dest.stream.getAudioTracks() : [];
      if (!audioTracks || audioTracks.length === 0) {
        safeCloseContext(ctx);
        return createNoopVideoSession();
      }

      let source = null;
      let bgmGainNode = null;
      let sfxBus = null;
      let limiterNode = null;
      let analyserNode = null;
      let freqBuf = null;
      let monitorGainNode = null;
      let monitorEnabled = false;
      let started = false;
      let stopped = false;

      function setMonitor(on) {
        monitorEnabled = Boolean(on);
        if (monitorGainNode && ctx && ctx.state !== "closed") {
          try {
            const now = ctx.currentTime;
            monitorGainNode.gain.cancelScheduledValues(now);
            monitorGainNode.gain.setTargetAtTime(monitorEnabled ? 0.85 : 0.0001, now, 0.03);
          } catch (_) {}
        }
      }

      function getLevels(barCount) {
        const count = Math.max(1, Math.min(16, Number(barCount) || 8));
        const out = new Array(count).fill(0);
        if (!analyserNode || !freqBuf || stopped || !started) return out;
        try {
          analyserNode.getByteFrequencyData(freqBuf);
          const usable = Math.max(count, Math.floor(freqBuf.length * 0.72));
          const step = Math.max(1, Math.floor(usable / count));
          for (let i = 0; i < count; i++) {
            let sum = 0;
            for (let j = 0; j < step; j++) {
              sum += freqBuf[Math.min(freqBuf.length - 1, i * step + j)] || 0;
            }
            out[i] = Math.min(1, (sum / step) / 210);
          }
        } catch (_) {}
        return out;
      }

      function start() {
        if (started || stopped || !ctx || ctx.state === "closed") return;
        started = true;
        try {
          tryResumeContext(ctx);

          limiterNode = createGentleLimiter(ctx);
          const masterTarget = limiterNode || dest;
          if (limiterNode) {
            limiterNode.connect(dest);
          }

          // 并联轻量实时频谱分析与默认静音的监听支路（供录制弹窗音波条 + 可选边录边听）
          try {
            if (typeof ctx.createAnalyser === "function") {
              analyserNode = ctx.createAnalyser();
              analyserNode.fftSize = 64;
              analyserNode.smoothingTimeConstant = 0.72;
              freqBuf = new Uint8Array(analyserNode.frequencyBinCount);
              masterTarget.connect(analyserNode);
            }
            monitorGainNode = ctx.createGain();
            monitorGainNode.gain.setValueAtTime(monitorEnabled ? 0.85 : 0.0001, ctx.currentTime);
            masterTarget.connect(monitorGainNode);
            monitorGainNode.connect(ctx.destination);
          } catch (_) {}

          // 1) 温情回顾配乐轨（跳过 AAC priming 前导静音，首帧即精确落拍）
          const loopBounds = computeSeamlessLoopBounds(audioBuffer);
          const usableDur = loopBounds.end - loopBounds.start;
          source = ctx.createBufferSource();
          source.buffer = audioBuffer;
          if (usableDur < totalSec) {
            source.loop = true;
            source.loopStart = loopBounds.start;
            source.loopEnd = loopBounds.end;
          } else {
            source.loop = false;
          }

          bgmGainNode = ctx.createGain();
          source.connect(bgmGainNode);
          bgmGainNode.connect(masterTarget);

          const t0 = ctx.currentTime;
          const fadeInSec = Math.min(DEFAULT_VIDEO_FADE_IN_SEC, totalSec * 0.25);
          const fadeOutSec = Math.min(DEFAULT_VIDEO_FADE_OUT_SEC, totalSec * 0.42);
          const fadeOutStart = Math.max(t0 + fadeInSec, t0 + totalSec - fadeOutSec);
          const tEnd = t0 + totalSec;

          bgmGainNode.gain.cancelScheduledValues(t0);
          bgmGainNode.gain.setValueAtTime(0.0001, t0);
          bgmGainNode.gain.linearRampToValueAtTime(DEFAULT_VIDEO_BGM_GAIN, t0 + fadeInSec);
          if (enableSfx && !isMotionPoster) {
            scheduleVideoBgmDucking(bgmGainNode.gain, DEFAULT_VIDEO_BGM_GAIN, t0, t0 + fadeInSec, fadeOutStart, sceneDurationsMs);
          } else if (enableSfx && isMotionPoster && fadeOutStart > t0 + 1.1) {
            // 动态海报 0.35s 竖琴绽放瞬间轻柔闪避 BGM
            bgmGainNode.gain.setValueAtTime(DEFAULT_VIDEO_BGM_GAIN, t0 + 0.30);
            bgmGainNode.gain.linearRampToValueAtTime(DEFAULT_VIDEO_BGM_GAIN * 0.76, t0 + 0.38);
            bgmGainNode.gain.setValueAtTime(DEFAULT_VIDEO_BGM_GAIN * 0.76, t0 + 0.56);
            bgmGainNode.gain.linearRampToValueAtTime(DEFAULT_VIDEO_BGM_GAIN, t0 + 1.05);
          }
          bgmGainNode.gain.setValueAtTime(DEFAULT_VIDEO_BGM_GAIN, fadeOutStart);
          bgmGainNode.gain.linearRampToValueAtTime(0.0001, tEnd);

          source.start(t0, loopBounds.start);
          source.stop(tEnd + 0.08);

          // 2) 同调电影级转场/结晶/终幕音效轨（同步混流进入导出视频）
          if (enableSfx) {
            sfxBus = createWarmAmbienceBus(ctx, masterTarget, DEFAULT_VIDEO_SFX_GAIN);
            const noiseBuf = createNoiseBuffer(ctx, 0.55);
            if (isMotionPoster) {
              scheduleFinaleBloom(ctx, sfxBus.input, noiseBuf, t0 + 0.32, 0.95);
            } else {
              scheduleVideoTimelineSfx(ctx, sfxBus.input, noiseBuf, t0, sceneDurationsMs);
            }
          }
        } catch (_) {
          // 排程失败时不抛出未捕获异常，保证视频录制继续完成
        }
      }

      function stop() {
        if (stopped) return;
        stopped = true;
        safeStopSource(source);
        source = null;
        if (bgmGainNode) {
          try { bgmGainNode.disconnect(); } catch (_) {}
          bgmGainNode = null;
        }
        if (sfxBus) {
          try { sfxBus.dispose(); } catch (_) {}
          sfxBus = null;
        }
        if (analyserNode) {
          try { analyserNode.disconnect(); } catch (_) {}
          analyserNode = null;
          freqBuf = null;
        }
        if (monitorGainNode) {
          try { monitorGainNode.disconnect(); } catch (_) {}
          monitorGainNode = null;
        }
        if (limiterNode) {
          try { limiterNode.disconnect(); } catch (_) {}
          limiterNode = null;
        }
        for (let i = 0; i < audioTracks.length; i++) {
          try { audioTracks[i].stop(); } catch (_) {}
        }
        safeCloseContext(ctx);
        ctx = null;
      }

      return {
        stream: dest.stream,
        audioTracks,
        hasAudio: true,
        start,
        stop,
        setMonitor,
        getLevels
      };
    } catch (_) {
      safeCloseContext(ctx);
      return createNoopVideoSession();
    }
  }

  /**
   * D 大调离线交互与动效音效引擎（Story 实时剧场 & 工作台交互共用）。
   * 零外部资源文件，全 Web Audio API 物理/声学建模，静音与异常状态下绝对静默不报错。
   */
  function StorySfxEngine() {
    if (!(this instanceof StorySfxEngine)) {
      return new StorySfxEngine();
    }
    this._ctx = null;
    this._bus = null;
    this._limiter = null;
    this._noiseBuf = null;
    this._muted = false;
    this._volume = DEFAULT_SFX_VOLUME;
    this._lastTickAt = 0;
  }

  StorySfxEngine.prototype._ensureReady = function () {
    if (this._muted) return false;
    const AC = getAudioContextCtor();
    if (!AC) return false;
    try {
      if (!this._ctx || this._ctx.state === "closed") {
        this._ctx = new AC();
        this._limiter = createGentleLimiter(this._ctx);
        const target = this._limiter || this._ctx.destination;
        if (this._limiter) this._limiter.connect(this._ctx.destination);
        this._bus = createWarmAmbienceBus(this._ctx, target, this._volume);
        this._noiseBuf = createNoiseBuffer(this._ctx, 0.55);
      }
      tryResumeContext(this._ctx);
      return Boolean(this._ctx && this._bus);
    } catch (_) {
      return false;
    }
  };

  StorySfxEngine.prototype.setMuted = function (muted) {
    this._muted = Boolean(muted);
    if (this._bus && this._ctx && this._ctx.state !== "closed") {
      try {
        const now = this._ctx.currentTime;
        this._bus.out.gain.cancelScheduledValues(now);
        this._bus.out.gain.setTargetAtTime(this._muted ? 0.0001 : this._volume, now, 0.03);
      } catch (_) {}
    }
  };

  StorySfxEngine.prototype.isMuted = function () {
    return Boolean(this._muted);
  };

  StorySfxEngine.prototype.setVolume = function (volume) {
    const v = Number(volume);
    if (!Number.isFinite(v)) return;
    this._volume = Math.max(0.0001, Math.min(1, v));
    if (!this._muted && this._bus && this._ctx && this._ctx.state !== "closed") {
      try {
        this._bus.out.gain.setTargetAtTime(this._volume, this._ctx.currentTime, 0.03);
      } catch (_) {}
    }
  };

  StorySfxEngine.prototype.playClick = function (kind) {
    if (!this._ensureReady()) return;
    try {
      scheduleTactileClick(this._ctx, this._bus.input, this._noiseBuf, this._ctx.currentTime, kind || "tap");
    } catch (_) {}
  };

  StorySfxEngine.prototype.playTransition = function (direction, intensity) {
    if (!this._ensureReady()) return;
    try {
      scheduleAirWhoosh(this._ctx, this._bus.input, this._noiseBuf, this._ctx.currentTime, direction >= 0 ? 1 : -1, intensity || 1.0);
    } catch (_) {}
  };

  StorySfxEngine.prototype.playHeroReveal = function (sceneIdx) {
    if (!this._ensureReady()) return;
    try {
      scheduleHeroReveal(this._ctx, this._bus.input, this._ctx.currentTime, sceneIdx, 1.0);
    } catch (_) {}
  };

  StorySfxEngine.prototype.playChartReveal = function () {
    if (!this._ensureReady()) return;
    try {
      scheduleChartRipple(this._ctx, this._bus.input, this._ctx.currentTime, 0.9);
    } catch (_) {}
  };

  StorySfxEngine.prototype.playCountTick = function () {
    if (!this._ensureReady()) return;
    const nowMs = Date.now();
    if (nowMs - this._lastTickAt < 72) return;
    this._lastTickAt = nowMs;
    try {
      scheduleTactileClick(this._ctx, this._bus.input, this._noiseBuf, this._ctx.currentTime, "tick");
    } catch (_) {}
  };

  StorySfxEngine.prototype.playFinalePoster = function () {
    if (!this._ensureReady()) return;
    try {
      scheduleFinaleBloom(this._ctx, this._bus.input, this._noiseBuf, this._ctx.currentTime, 1.0);
    } catch (_) {}
  };

  StorySfxEngine.prototype.dispose = function () {
    if (this._bus) {
      try { this._bus.dispose(); } catch (_) {}
      this._bus = null;
    }
    if (this._limiter) {
      try { this._limiter.disconnect(); } catch (_) {}
      this._limiter = null;
    }
    safeCloseContext(this._ctx);
    this._ctx = null;
    this._noiseBuf = null;
  };

  /**
   * 6 幕 Story 剧场背景音乐控制器。
   * 支持 `new StoryBgmController(bgmUri)` 或直接调用 `StoryBgmController(bgmUri)`。
   * 优先使用 Web Audio API（精准循环 + 无咔哒声淡入淡出），不支持时优雅回退 `<audio>` 元素。
   */
  function StoryBgmController(bgmUri) {
    if (!(this instanceof StoryBgmController)) {
      return new StoryBgmController(bgmUri);
    }
    this._explicitUri = typeof bgmUri === "string" && bgmUri.trim() ? bgmUri.trim() : null;
    this._activeUri = "";
    this._ctx = null;
    this._buffer = null;
    this._source = null;
    this._gain = null;
    this._limiter = null;
    this._audioEl = null;
    this._playing = false;
    this._paused = false;
    this._muted = false;
    this._volume = DEFAULT_STORY_VOLUME;
    this._offsetSec = 0;
    this._startedAtCtxTime = 0;
    this._opToken = 0;
    this._pauseTimer = null;
    this._fadeTimer = null;
  }

  StoryBgmController.prototype._getUri = function () {
    return resolveBgmUri(this._explicitUri);
  };

  StoryBgmController.prototype._clearTimers = function () {
    if (this._pauseTimer) {
      clearTimeout(this._pauseTimer);
      this._pauseTimer = null;
    }
    if (this._fadeTimer) {
      clearInterval(this._fadeTimer);
      this._fadeTimer = null;
    }
  };

  StoryBgmController.prototype._rampGain = function (target, durationSec) {
    if (!this._gain || !this._ctx || this._ctx.state === "closed") return;
    try {
      const now = this._ctx.currentTime;
      const safeTarget = Math.max(0.0001, Number(target) || 0.0001);
      const cur = Math.max(0.0001, this._gain.gain.value || 0.0001);
      this._gain.gain.cancelScheduledValues(now);
      this._gain.gain.setValueAtTime(cur, now);
      if (durationSec > 0.005) {
        this._gain.gain.linearRampToValueAtTime(safeTarget, now + durationSec);
      } else {
        this._gain.gain.setValueAtTime(safeTarget, now);
      }
    } catch (_) {}
  };

  StoryBgmController.prototype._startWebAudioSource = function (fadeInSec) {
    if (!this._ctx || !this._buffer || this._ctx.state === "closed") return false;
    try {
      safeStopSource(this._source);
      this._source = null;

      if (!this._gain) {
        this._gain = this._ctx.createGain();
        this._limiter = createGentleLimiter(this._ctx);
        if (this._limiter) {
          this._gain.connect(this._limiter);
          this._limiter.connect(this._ctx.destination);
        } else {
          this._gain.connect(this._ctx.destination);
        }
      }

      const loopBounds = computeSeamlessLoopBounds(this._buffer);
      const source = this._ctx.createBufferSource();
      source.buffer = this._buffer;
      source.loop = true;
      source.loopStart = loopBounds.start;
      source.loopEnd = loopBounds.end;
      source.connect(this._gain);

      const span = Math.max(0.5, loopBounds.end - loopBounds.start);
      const relOff = ((this._offsetSec % span) + span) % span;
      const offset = loopBounds.start + relOff;
      const now = this._ctx.currentTime;
      const targetVol = this._muted ? 0.0001 : this._volume;

      this._gain.gain.cancelScheduledValues(now);
      this._gain.gain.setValueAtTime(0.0001, now);
      this._gain.gain.linearRampToValueAtTime(targetVol, now + Math.max(0.05, fadeInSec));

      source.start(now, offset);
      this._source = source;
      this._startedAtCtxTime = now - relOff;
      return true;
    } catch (_) {
      return false;
    }
  };

  StoryBgmController.prototype._startHtmlAudioFallback = function (uri, token) {
    if (typeof global.Audio !== "function" && (!global.document || typeof global.document.createElement !== "function")) {
      this._playing = false;
      return Promise.resolve(false);
    }
    try {
      let el = this._audioEl;
      if (!el || el.src !== uri) {
        if (el) {
          try { el.pause(); } catch (_) {}
        }
        el = typeof global.Audio === "function" ? new global.Audio(uri) : global.document.createElement("audio");
        el.src = uri;
        el.loop = true;
        el.preload = "auto";
        this._audioEl = el;
      }
      el.muted = this._muted;
      el.volume = 0.02;
      const playRet = el.play();
      const rampUp = () => {
        if (token !== this._opToken || !this._playing || this._paused || !this._audioEl) return true;
        this._clearTimers();
        const target = this._volume;
        let step = 0;
        const steps = 10;
        this._fadeTimer = setInterval(() => {
          step += 1;
          if (!this._audioEl || !this._playing || this._paused) {
            this._clearTimers();
            return;
          }
          this._audioEl.volume = Math.min(target, 0.02 + ((target - 0.02) * step) / steps);
          if (step >= steps) this._clearTimers();
        }, 35);
        return true;
      };
      if (playRet && typeof playRet.then === "function") {
        return playRet.then(
          () => rampUp(),
          () => {
            if (token === this._opToken) this._playing = false;
            return false;
          }
        );
      }
      return Promise.resolve(rampUp());
    } catch (_) {
      if (token === this._opToken) this._playing = false;
      return Promise.resolve(false);
    }
  };

  /**
   * 开始播放（支持可选传入新 bgmUri 覆盖）。
   */
  StoryBgmController.prototype.start = async function (bgmUriOverride) {
    if (typeof bgmUriOverride === "string" && hasBgm(bgmUriOverride)) {
      const nextUri = bgmUriOverride.trim();
      if (nextUri !== this._explicitUri) {
        this._explicitUri = nextUri;
        this._buffer = null;
        this._offsetSec = 0;
      }
    }

    const uri = this._getUri();
    if (!hasBgm(uri)) {
      return false;
    }

    this._clearTimers();

    if (this._playing && !this._paused && this._activeUri === uri) {
      tryResumeContext(this._ctx);
      this._rampGain(this._muted ? 0.0001 : this._volume, 0.2);
      return true;
    }

    if (this._paused && this._activeUri === uri && (this._buffer || this._audioEl)) {
      return this.resume();
    }

    const token = ++this._opToken;
    this._activeUri = uri;
    this._playing = true;
    this._paused = false;

    const AC = getAudioContextCtor();
    if (AC) {
      try {
        if (!this._ctx || this._ctx.state === "closed") {
          this._ctx = new AC();
          this._gain = null;
          this._limiter = null;
          this._buffer = null;
        }
        tryResumeContext(this._ctx);

        if (!this._buffer) {
          const rawBuf = decodeBase64DataUri(uri);
          if (!rawBuf) {
            return this._startHtmlAudioFallback(uri, token);
          }
          const decoded = await decodeAudioBuffer(this._ctx, rawBuf);
          if (token !== this._opToken || !this._playing || this._paused) {
            return false;
          }
          if (!decoded || !Number.isFinite(decoded.duration) || decoded.duration <= 0) {
            return this._startHtmlAudioFallback(uri, token);
          }
          this._buffer = decoded;
        }

        tryResumeContext(this._ctx);
        if (token !== this._opToken || !this._playing || this._paused) {
          return false;
        }

        if (this._startWebAudioSource(0.45)) {
          return true;
        }
      } catch (_) {
        // Web Audio 路径失败时自动回退至 <audio> 元素
      }
    }

    if (token !== this._opToken || !this._playing || this._paused) {
      return false;
    }
    return this._startHtmlAudioFallback(uri, token);
  };

  /**
   * 暂停播放（平滑淡出并记录播放进度，供 resume 无缝续播）。
   */
  StoryBgmController.prototype.pause = function () {
    if (!this._playing || this._paused) return;
    this._clearTimers();
    const token = ++this._opToken;
    this._paused = true;
    this._playing = false;

    if (this._ctx && this._source) {
      if (this._buffer && this._buffer.duration > 0) {
        const dur = this._buffer.duration;
        this._offsetSec = (((this._ctx.currentTime - this._startedAtCtxTime) % dur) + dur) % dur;
      }
      const srcToStop = this._source;
      this._source = null;
      if (this._gain && this._ctx.state === "running") {
        this._rampGain(0.0001, 0.18);
        this._pauseTimer = setTimeout(() => {
          this._pauseTimer = null;
          safeStopSource(srcToStop);
          if (token === this._opToken && this._paused && this._ctx && this._ctx.state === "running") {
            try {
              const sp = this._ctx.suspend();
              if (sp && typeof sp.catch === "function") sp.catch(() => {});
            } catch (_) {}
          }
        }, 200);
      } else {
        safeStopSource(srcToStop);
      }
      return;
    }

    if (this._audioEl) {
      try { this._audioEl.pause(); } catch (_) {}
    }
  };

  /**
   * 从暂停位置恢复播放（平滑淡入）。
   */
  StoryBgmController.prototype.resume = async function () {
    if (this._playing && !this._paused) return true;
    if (!this._paused && !this._buffer && !this._audioEl) {
      return this.start();
    }

    this._clearTimers();
    const token = ++this._opToken;
    this._paused = false;
    this._playing = true;

    if (this._ctx && this._ctx.state !== "closed" && this._buffer) {
      tryResumeContext(this._ctx);
      if (token !== this._opToken || !this._playing || this._paused) return false;
      return this._startWebAudioSource(0.28);
    }

    if (this._audioEl) {
      try {
        this._audioEl.muted = this._muted;
        this._audioEl.volume = this._volume;
        const p = this._audioEl.play();
        if (p && typeof p.then === "function") {
          await p.catch(() => {
            if (token === this._opToken) this._playing = false;
          });
        }
        return this._playing;
      } catch (_) {
        this._playing = false;
        return false;
      }
    }

    return this.start();
  };

  /**
   * 停止播放并干净释放音频上下文与节点（支持平滑淡出）。
   */
  StoryBgmController.prototype.stop = function (fadeOutMs) {
    this._clearTimers();
    this._opToken += 1;
    this._playing = false;
    this._paused = false;
    this._offsetSec = 0;

    const fadeSec = typeof fadeOutMs === "number" && Number.isFinite(fadeOutMs)
      ? Math.max(0, Math.min(1.5, fadeOutMs / 1000))
      : 0.28;

    const ctx = this._ctx;
    const src = this._source;
    const gain = this._gain;
    const limiter = this._limiter;

    this._ctx = null;
    this._source = null;
    this._gain = null;
    this._limiter = null;
    this._buffer = null;

    if (ctx) {
      const cleanup = () => {
        safeStopSource(src);
        if (gain) {
          try { gain.disconnect(); } catch (_) {}
        }
        if (limiter) {
          try { limiter.disconnect(); } catch (_) {}
        }
        safeCloseContext(ctx);
      };
      if (src && gain && fadeSec > 0.01 && ctx.state === "running") {
        try {
          const now = ctx.currentTime;
          const cur = Math.max(0.0001, gain.gain.value || 0.0001);
          gain.gain.cancelScheduledValues(now);
          gain.gain.setValueAtTime(cur, now);
          gain.gain.linearRampToValueAtTime(0.0001, now + fadeSec);
          setTimeout(cleanup, Math.round(fadeSec * 1000) + 40);
        } catch (_) {
          cleanup();
        }
      } else {
        cleanup();
      }
    }

    if (this._audioEl) {
      const el = this._audioEl;
      this._audioEl = null;
      try {
        el.pause();
        el.currentTime = 0;
        el.removeAttribute("src");
        el.load();
      } catch (_) {}
    }
  };

  /**
   * 静音 / 取消静音（平滑过渡，不中断播放进度）。
   */
  StoryBgmController.prototype.setMuted = function (muted) {
    this._muted = Boolean(muted);
    if (this._gain && this._ctx && this._ctx.state !== "closed") {
      this._rampGain(this._muted ? 0.0001 : this._volume, 0.12);
    }
    if (this._audioEl) {
      try { this._audioEl.muted = this._muted; } catch (_) {}
    }
  };

  StoryBgmController.prototype.isMuted = function () {
    return Boolean(this._muted);
  };

  /**
   * 设置背景音乐音量（0.0 ~ 1.0）。
   */
  StoryBgmController.prototype.setVolume = function (volume) {
    const v = Number(volume);
    if (!Number.isFinite(v)) return;
    this._volume = Math.max(0.0001, Math.min(1, v));
    if (!this._muted && this._playing && !this._paused) {
      this._rampGain(this._volume, 0.12);
    }
    if (this._audioEl) {
      try { this._audioEl.volume = this._volume; } catch (_) {}
    }
  };

  /**
   * 播放高潮音效时平滑短时闪避 BGM，让钟琴与竖琴泛音更通透清晰。
   */
  StoryBgmController.prototype.duck = function (depth, holdSec, releaseSec) {
    if (this._muted || !this._playing || this._paused) return;
    if (!this._gain || !this._ctx || this._ctx.state !== "running") return;
    try {
      const now = this._ctx.currentTime;
      const d = Math.max(0.45, Math.min(0.95, Number(depth) || 0.78));
      const hold = Math.max(0.05, Number(holdSec) || 0.14);
      const rel = Math.max(0.15, Number(releaseSec) || 0.45);
      const base = this._volume;
      const dipped = Math.max(0.0001, base * d);
      this._gain.gain.cancelScheduledValues(now);
      this._gain.gain.setValueAtTime(Math.max(0.0001, this._gain.gain.value || base), now);
      this._gain.gain.linearRampToValueAtTime(dipped, now + 0.035);
      this._gain.gain.setValueAtTime(dipped, now + 0.035 + hold);
      this._gain.gain.linearRampToValueAtTime(base, now + 0.035 + hold + rel);
    } catch (_) {}
  };

  /**
   * 返回当前是否正在播放（未暂停且未停止）。
   */
  StoryBgmController.prototype.isPlaying = function () {
    return Boolean(this._playing && !this._paused);
  };

  global.AIYearReportAudio = {
    DEFAULT_VIDEO_SCENES_MS,
    DEFAULT_VIDEO_TOTAL_MS,
    hasBgm,
    decodeBase64DataUri,
    pickVideoMimeWithAudio,
    createVideoAudioSession,
    StoryBgmController,
    StorySfxEngine
  };
})(typeof window !== "undefined" ? window : globalThis);
