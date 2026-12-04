/**
 * AI Year Report 离线音频引擎（100% 本地离线，零第三方依赖，零网络请求）。
 *
 * 从全局注入的 `window.__AI_WRAPPED_BGM_URI__`（或显式传入的 base64 data URI）
 * 本地解码成品配乐，提供两大能力：
 * 1. 9:16 短视频离线录制音视频双轨混流（`createVideoAudioSession` + `pickVideoMimeWithAudio`）
 * 2. 6 幕 Story 剧场循环背景音乐控制（`StoryBgmController`）
 */
(function (global) {
  "use strict";

  const DEFAULT_VIDEO_TOTAL_MS = 17400;
  const DEFAULT_VIDEO_GAIN = 0.85;
  const DEFAULT_VIDEO_FADE_IN_SEC = 0.35;
  const DEFAULT_VIDEO_FADE_OUT_SEC = 1.2;
  const DEFAULT_STORY_VOLUME = 0.72;

  // 单条 base64 解码缓存，避免重复对数 MB 音频字符串执行 atob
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
      comp.threshold.setValueAtTime(-2, ctx.currentTime);
      comp.knee.setValueAtTime(6, ctx.currentTime);
      comp.ratio.setValueAtTime(4, ctx.currentTime);
      comp.attack.setValueAtTime(0.005, ctx.currentTime);
      comp.release.setValueAtTime(0.1, ctx.currentTime);
      return comp;
    } catch (_) {
      return null;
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
      { mime: "video/mp4;codecs=avc1.42E01E,mp4a.40.2", ext: "mp4", hasAudioCodec: true },
      { mime: "video/mp4", ext: "mp4", hasAudioCodec: true },
      { mime: "video/webm;codecs=vp9,opus", ext: "webm", hasAudioCodec: true },
      { mime: "video/webm;codecs=vp8,opus", ext: "webm", hasAudioCodec: true },
      { mime: "video/webm", ext: "webm", hasAudioCodec: true }
    ];
    const videoOnlyCandidates = [
      { mime: "video/mp4;codecs=avc1.42E01E", ext: "mp4", hasAudioCodec: false },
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
      stop() {}
    };
  }

  /**
   * 创建 9:16 短视频导出专用音频会话（async）。
   *
   * 返回：{ stream, audioTracks, hasAudio, start(), stop() }
   * - 无有效音频或浏览器不支持 Web Audio / MediaStreamDestination 时，平滑降级返回 hasAudio: false。
   * - 调用 `start()` 与 `recorder.start()` 同步起播，前 0.35s 淡入、末尾 1.2s 淡出。
   * - 导出完成或取消时必须调用 `stop()` 释放音频轨道并关闭 AudioContext。
   */
  async function createVideoAudioSession(bgmUri, totalMs) {
    let uriArg = bgmUri;
    let durationMs = totalMs;
    if (typeof bgmUri === "number" && typeof totalMs === "undefined") {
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
      let gainNode = null;
      let limiterNode = null;
      let started = false;
      let stopped = false;

      function start() {
        if (started || stopped || !ctx || ctx.state === "closed") return;
        started = true;
        try {
          tryResumeContext(ctx);

          source = ctx.createBufferSource();
          source.buffer = audioBuffer;
          if (audioBuffer.duration < totalSec) {
            source.loop = true;
            source.loopStart = 0;
            source.loopEnd = audioBuffer.duration;
          } else {
            source.loop = false;
          }

          gainNode = ctx.createGain();
          limiterNode = createGentleLimiter(ctx);

          source.connect(gainNode);
          if (limiterNode) {
            gainNode.connect(limiterNode);
            limiterNode.connect(dest);
          } else {
            gainNode.connect(dest);
          }

          const t0 = ctx.currentTime;
          const fadeInSec = Math.min(DEFAULT_VIDEO_FADE_IN_SEC, totalSec * 0.25);
          const fadeOutSec = Math.min(DEFAULT_VIDEO_FADE_OUT_SEC, totalSec * 0.4);
          const fadeOutStart = Math.max(t0 + fadeInSec, t0 + totalSec - fadeOutSec);
          const tEnd = t0 + totalSec;

          gainNode.gain.cancelScheduledValues(t0);
          gainNode.gain.setValueAtTime(0.0001, t0);
          gainNode.gain.linearRampToValueAtTime(DEFAULT_VIDEO_GAIN, t0 + fadeInSec);
          gainNode.gain.setValueAtTime(DEFAULT_VIDEO_GAIN, fadeOutStart);
          gainNode.gain.linearRampToValueAtTime(0.0001, tEnd);

          source.start(t0, 0);
          source.stop(tEnd + 0.05);
        } catch (_) {
          // 排程失败时不抛出未捕获异常，保证视频录制继续完成
        }
      }

      function stop() {
        if (stopped) return;
        stopped = true;
        safeStopSource(source);
        source = null;
        if (gainNode) {
          try { gainNode.disconnect(); } catch (_) {}
          gainNode = null;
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
        stop
      };
    } catch (_) {
      safeCloseContext(ctx);
      return createNoopVideoSession();
    }
  }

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

      const source = this._ctx.createBufferSource();
      source.buffer = this._buffer;
      source.loop = true;
      source.loopStart = 0;
      source.loopEnd = this._buffer.duration;
      source.connect(this._gain);

      const dur = this._buffer.duration || 1;
      const offset = ((this._offsetSec % dur) + dur) % dur;
      const now = this._ctx.currentTime;
      const targetVol = this._muted ? 0.0001 : this._volume;

      this._gain.gain.cancelScheduledValues(now);
      this._gain.gain.setValueAtTime(0.0001, now);
      this._gain.gain.linearRampToValueAtTime(targetVol, now + Math.max(0.05, fadeInSec));

      source.start(now, offset);
      this._source = source;
      this._startedAtCtxTime = now - offset;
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

    if (this._activeUri !== uri) {
      this._buffer = null;
      this._offsetSec = 0;
      if (this._audioEl) {
        try {
          this._audioEl.pause();
          this._audioEl.src = "";
        } catch (_) {}
        this._audioEl = null;
      }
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
        // 在用户手势调用栈内立即尝试解锁 AudioContext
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

    // 立即解绑实例引用，避免关闭淡出期间再次调用 start() 产生竞争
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
   * 返回当前是否正在播放（未暂停且未停止）。
   */
  StoryBgmController.prototype.isPlaying = function () {
    return Boolean(this._playing && !this._paused);
  };

  global.AIYearReportAudio = {
    hasBgm,
    decodeBase64DataUri,
    pickVideoMimeWithAudio,
    createVideoAudioSession,
    StoryBgmController
  };
})(typeof window !== "undefined" ? window : globalThis);
