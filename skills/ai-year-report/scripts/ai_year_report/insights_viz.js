/* 详细数据洞察 6 宫格可视化模块（纯 2D Canvas，严格 ES6，100% 本地离线，零外部依赖） */
(function (global) {
  "use strict";

  const EN_MONTHS_SHORT = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  const RADAR_EN = {
    "熬夜指数": "Night Owl",
    "礼貌指数": "Politeness",
    "指挥欲": "Tooling",
    "死磕度": "Persistence",
    "专一度": "Focus"
  };

  const PROMPT_STYLE_EN = {
    "惜字如金派": "Concise",
    "精准指令官": "Focused",
    "小作文大师": "Detailed"
  };

  const FALLBACK_SOURCE_PALETTE = ["#38bdf8", "#10b981", "#f97316", "#a855f7", "#eab308"];

  function fallbackRR(ctx, x, y, w, h, r) {
    if (!(w > 0 && h > 0)) {
      ctx.beginPath();
      return;
    }
    const rad = Math.max(0, Math.min(r || 0, w / 2, h / 2));
    ctx.beginPath();
    ctx.moveTo(x + rad, y);
    ctx.arcTo(x + w, y, x + w, y + h, rad);
    ctx.arcTo(x + w, y + h, x, y + h, rad);
    ctx.arcTo(x, y + h, x, y, rad);
    ctx.arcTo(x, y, x + w, y, rad);
    ctx.closePath();
  }

  function fallbackFitFontSize(ctx, text, maxW, maxSize, minSize, font, weight) {
    const w = weight || 900;
    const str = String(text == null ? "" : text);
    for (let sz = maxSize; sz >= minSize; sz -= 1) {
      ctx.font = `${w} ${sz}px ${font}`;
      if (ctx.measureText(str).width <= maxW) return sz;
    }
    return minSize;
  }

  function parseColorRgb(col) {
    if (typeof col !== "string") return null;
    const s = col.trim();
    if (s.startsWith("#")) {
      const hex = s.slice(1);
      if (hex.length === 3) {
        const r = parseInt(hex[0] + hex[0], 16);
        const g = parseInt(hex[1] + hex[1], 16);
        const b = parseInt(hex[2] + hex[2], 16);
        if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b)) return [r, g, b];
      } else if (hex.length === 6) {
        const r = parseInt(hex.slice(0, 2), 16);
        const g = parseInt(hex.slice(2, 4), 16);
        const b = parseInt(hex.slice(4, 6), 16);
        if (!Number.isNaN(r) && !Number.isNaN(g) && !Number.isNaN(b)) return [r, g, b];
      }
      return null;
    }
    const m = s.match(/rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)/i);
    if (m) {
      return [Number(m[1]), Number(m[2]), Number(m[3])];
    }
    return null;
  }

  function colorWithAlpha(col, alpha) {
    const a = Math.max(0, Math.min(1, Number.isFinite(alpha) ? alpha : 1));
    const rgb = parseColorRgb(col);
    if (!rgb) return col || `rgba(148,163,184,${a})`;
    return `rgba(${Math.round(rgb[0])},${Math.round(rgb[1])},${Math.round(rgb[2])},${a.toFixed(3)})`;
  }

  function isLightPalette(P) {
    const rgb = parseColorRgb((P && (P.card || P.bg1)) || "#0f1628");
    if (!rgb) return false;
    const lum = (0.299 * rgb[0] + 0.587 * rgb[1] + 0.114 * rgb[2]) / 255;
    return lum > 0.65;
  }

  function truncateWithEllipsis(ctx, text, maxW) {
    const str = String(text == null ? "" : text);
    if (!str || maxW <= 0) return "";
    if (ctx.measureText(str).width <= maxW) return str;
    const ell = "…";
    const ellW = ctx.measureText(ell).width;
    if (ellW >= maxW) return "";
    const chars = Array.from(str);
    let lo = 0;
    let hi = chars.length;
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      const cand = chars.slice(0, mid).join("");
      if (ctx.measureText(cand).width + ellW <= maxW) {
        lo = mid;
      } else {
        hi = mid - 1;
      }
    }
    return lo > 0 ? chars.slice(0, lo).join("") + ell : ell;
  }

  function localizeAchievementProof(proof, isEn) {
    const raw = String(proof || "").trim();
    if (!raw || !isEn) return raw;
    let m;
    if ((m = raw.match(/最晚\s*(\d{2}:\d{2})/))) return `Latest at ${m[1]}`;
    if ((m = raw.match(/([\d.]+)%\s*极高礼貌率/))) return `${m[1]}% polite rate`;
    if ((m = raw.match(/纠偏\s*AI\s*([\d,]+)\s*次/))) return `${m[1]} course corrections`;
    if ((m = raw.match(/消耗\s*([\d.]+)\s*亿\s*Token/i))) {
      const yi = Number(m[1]);
      return yi >= 10 ? `${(yi / 10).toFixed(2)}B tokens` : `${Math.round(yi * 100)}M+ tokens`;
    }
    if ((m = raw.match(/消耗\s*([\d.]+M)\s*Token/i))) return `${m[1]} tokens`;
    if ((m = raw.match(/调度工具\s*([\d,]+)\s*次/))) return `${m[1]} tool calls`;
    if ((m = raw.match(/单次连战\s*([\d,]+)\s*轮/))) return `${m[1]}-turn streak`;
    if ((m = raw.match(/^(.+?)\s*\+\s*(.+?)\s*双修$/))) return `${m[1]} + ${m[2]}`;
    if ((m = raw.match(/最长连续\s*([\d,]+)\s*天/))) return `${m[1]}-day streak`;
    if ((m = raw.match(/([\d.]+)%\s*互动献给周末/))) return `${m[1]}% on weekends`;
    return raw;
  }

  function formatCompactCount(val) {
    const n = Number(val || 0);
    if (n >= 100000) return `${(n / 1000).toFixed(0)}k`;
    if (n >= 10000) return `${(n / 1000).toFixed(1)}k`;
    if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
    return String(Math.round(n));
  }

  function formatMonthAxis(monthStr, enMode) {
    const s = String(monthStr || "");
    const parts = s.split("-");
    const mNum = Number(parts.length >= 2 ? parts[1] : s);
    if (Number.isFinite(mNum) && mNum >= 1 && mNum <= 12) {
      return enMode ? (EN_MONTHS_SHORT[mNum] || `M${mNum}`) : `${mNum}月`;
    }
    return s.slice(-2) || "";
  }

  function drawEmptyPlaceholder(ctx, cx, cy, cw, ch, text, P, font) {
    ctx.save();
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = P.muted;
    ctx.font = `700 17px ${font}`;
    ctx.fillText(text, cx + cw / 2, cy + 48 + (ch - 56) / 2);
    ctx.restore();
  }

  /**
   * 绘制平滑单调三次曲线（Fritsch-Carlson），避免折线插值过冲低于基线或高于峰值。
   */
  function traceMonotonePath(ctx, points) {
    const n = points.length;
    if (n === 0) return;
    ctx.moveTo(points[0].x, points[0].y);
    if (n === 1) return;
    if (n === 2) {
      ctx.lineTo(points[1].x, points[1].y);
      return;
    }
    const dx = new Array(n - 1);
    const dy = new Array(n - 1);
    const slope = new Array(n - 1);
    for (let i = 0; i < n - 1; i++) {
      dx[i] = points[i + 1].x - points[i].x;
      dy[i] = points[i + 1].y - points[i].y;
      slope[i] = dx[i] !== 0 ? dy[i] / dx[i] : 0;
    }
    const tangents = new Array(n);
    tangents[0] = slope[0];
    tangents[n - 1] = slope[n - 2];
    for (let i = 1; i < n - 1; i++) {
      if (slope[i - 1] * slope[i] <= 0) {
        tangents[i] = 0;
      } else {
        const w1 = 2 * dx[i] + dx[i - 1];
        const w2 = dx[i] + 2 * dx[i - 1];
        tangents[i] = (w1 + w2) / (w1 / slope[i - 1] + w2 / slope[i]);
      }
    }
    for (let i = 0; i < n - 1; i++) {
      const seg = dx[i] / 3;
      const cp1x = points[i].x + seg;
      const cp1y = points[i].y + tangents[i] * seg;
      const cp2x = points[i + 1].x - seg;
      const cp2y = points[i + 1].y - tangents[i + 1] * seg;
      ctx.bezierCurveTo(cp1x, cp1y, cp2x, cp2y, points[i + 1].x, points[i + 1].y);
    }
  }

  /**
   * 卡片 1：五维能力雷达（正五边形蛛网雷达图）
   */
  function drawRadarCard(ctx, cx, cy, cw, ch, P, font, isWide, isLight, fun, enMode, L, fitFontSize) {
    const rawRadar = Array.isArray(fun.radar) ? fun.radar.slice(0, 5) : [];
    const radar = rawRadar.filter(r => r && r.label != null);
    if (radar.length < 3) {
      drawEmptyPlaceholder(ctx, cx, cy, cw, ch, L("暂无五维能力数据", "No 5-axis profile data"), P, font);
      return;
    }

    const n = radar.length;
    const isLarge = ch >= 400;
    const areaTop = cy + (isLarge ? 56 : 50);
    const areaBot = cy + ch - (isLarge ? 18 : 12);
    const areaH = Math.max(40, areaBot - areaTop);

    // 针对独立放大页、16:9 宽扁卡片与紧凑竖版卡片分别计算最优雷达半径与中心
    const topLabelBand = isLarge ? 36 : (isWide ? 24 : 30);
    const botLabelBand = isLarge ? 40 : (isWide ? 20 : 34);
    const sideLabelReserve = isLarge ? 148 : (isWide ? 140 : (cw < 425 ? 112 : 118));

    const maxRv = Math.max(24, (areaH - topLabelBand - botLabelBand) / 1.81);
    const maxRh = Math.max(24, (cw / 2 - sideLabelReserve) / 0.96);
    const rCap = isLarge ? 152 : (isWide ? 78 : 84);
    const R = Math.max(30, Math.min(rCap, maxRv, maxRh));

    const centerX = cx + cw / 2;
    const verticalSlack = Math.max(0, areaH - topLabelBand - botLabelBand - R * 1.81);
    const centerY = areaTop + topLabelBand + verticalSlack * 0.48 + R;

    const angles = [];
    for (let i = 0; i < n; i++) {
      angles.push(-Math.PI / 2 + (i * Math.PI * 2) / n);
    }

    ctx.save();

    // 1. 最外层微弱底色多边形 + 4 层同心正五边形蛛网
    const rings = [0.25, 0.5, 0.75, 1.0];
    for (let ri = rings.length - 1; ri >= 0; ri--) {
      const rCur = R * rings[ri];
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const px = centerX + Math.cos(angles[i]) * rCur;
        const py = centerY + Math.sin(angles[i]) * rCur;
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.closePath();
      if (ri === rings.length - 1) {
        ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.045 : 0.055);
        ctx.fill();
      } else if (ri === 1) {
        ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.035 : 0.04);
        ctx.fill();
      }
      ctx.strokeStyle = ri === rings.length - 1
        ? colorWithAlpha(P.sub, isLight ? 0.28 : 0.26)
        : colorWithAlpha(P.muted, isLight ? 0.22 : 0.18);
      ctx.lineWidth = ri === rings.length - 1 ? 1.4 : 1.0;
      ctx.stroke();
    }

    // 2. 中心辐射轴线
    ctx.strokeStyle = colorWithAlpha(P.muted, isLight ? 0.24 : 0.20);
    ctx.lineWidth = 1.0;
    for (let i = 0; i < n; i++) {
      ctx.beginPath();
      ctx.moveTo(centerX, centerY);
      ctx.lineTo(centerX + Math.cos(angles[i]) * R, centerY + Math.sin(angles[i]) * R);
      ctx.stroke();
    }

    // 3. 数据多边形（渐变半透明填充 + 亮色发光描边）
    const dataPts = radar.map((item, i) => {
      const sc = Math.max(0, Math.min(100, Number(item.score || 0)));
      const ratio = Math.max(0.10, sc / 100);
      return {
        x: centerX + Math.cos(angles[i]) * R * ratio,
        y: centerY + Math.sin(angles[i]) * R * ratio,
        score: Math.round(sc),
        label: enMode ? (RADAR_EN[item.label] || String(item.label)) : String(item.label)
      };
    });

    const polyGrad = ctx.createLinearGradient(centerX - R, centerY - R, centerX + R, centerY + R);
    polyGrad.addColorStop(0, colorWithAlpha(P.a1, isLight ? 0.34 : 0.42));
    polyGrad.addColorStop(1, colorWithAlpha(P.a2, isLight ? 0.20 : 0.26));

    ctx.beginPath();
    dataPts.forEach((pt, i) => {
      if (i === 0) ctx.moveTo(pt.x, pt.y);
      else ctx.lineTo(pt.x, pt.y);
    });
    ctx.closePath();
    ctx.fillStyle = polyGrad;
    ctx.fill();

    ctx.save();
    ctx.strokeStyle = P.a1;
    ctx.lineWidth = 2.5;
    ctx.lineJoin = "round";
    ctx.shadowColor = colorWithAlpha(P.a1, isLight ? 0.28 : 0.65);
    ctx.shadowBlur = isLight ? 4 : 10;
    ctx.stroke();
    ctx.restore();

    // 4. 顶点发光圆点
    dataPts.forEach(pt => {
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 6.5, 0, Math.PI * 2);
      ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.22 : 0.28);
      ctx.fill();

      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 3.6, 0, Math.PI * 2);
      ctx.fillStyle = P.a1;
      ctx.fill();

      ctx.beginPath();
      ctx.arc(pt.x, pt.y, 1.5, 0, Math.PI * 2);
      ctx.fillStyle = isLight ? "#ffffff" : P.text;
      ctx.fill();
    });

    // 5. 外围五维标签与分值（严格防碰撞）
    const baseLabelFs = isLarge ? 20 : 15;
    const baseScoreFs = isLarge ? 21 : 16;

    function drawInlineLabelScore(ax, ay, align, lbl, scStr, maxW) {
      const combined = `${lbl} ${scStr}`;
      const fs = fitFontSize(ctx, combined, maxW, baseLabelFs, 12, font, 800);
      ctx.font = `700 ${fs}px ${font}`;
      const lblW = ctx.measureText(lbl).width;
      ctx.font = `900 ${fs + 1}px ${font}`;
      const scW = ctx.measureText(scStr).width;
      const sp = 5;
      const totalW = lblW + sp + scW;

      let startX = ax;
      if (align === "center") startX = ax - totalW / 2;
      else if (align === "right") startX = ax - totalW;

      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillStyle = P.sub;
      ctx.font = `700 ${fs}px ${font}`;
      ctx.fillText(lbl, startX, ay);

      ctx.fillStyle = P.a1;
      ctx.font = `900 ${fs + 1}px ${font}`;
      ctx.fillText(scStr, startX + lblW + sp, ay);
    }

    function drawStackedLabelScore(ax, ay, align, lbl, scStr, maxW) {
      const fs = fitFontSize(ctx, lbl, maxW, baseLabelFs, 11.5, font, 700);
      ctx.textAlign = align;
      ctx.textBaseline = "middle";
      ctx.fillStyle = P.sub;
      ctx.font = `700 ${fs}px ${font}`;
      ctx.fillText(lbl, ax, ay - 9);

      ctx.fillStyle = P.a1;
      ctx.font = `900 ${baseScoreFs}px ${font}`;
      ctx.fillText(scStr, ax, ay + 10);
    }

    const safeMarginX = 14;
    for (let i = 0; i < n; i++) {
      const a = angles[i];
      const cosA = Math.cos(a);
      const sinA = Math.sin(a);
      const vx = centerX + cosA * R;
      const vy = centerY + sinA * R;
      const lbl = dataPts[i].label;
      const scStr = String(dataPts[i].score);

      if (i === 0) {
        // 顶部顶点：单行居中置于顶点正上方，绝不触碰卡片标题
        const ly = Math.max(cy + 58, vy - 15);
        drawInlineLabelScore(centerX, ly, "center", lbl, scStr, cw - safeMarginX * 2);
      } else if (n === 5 && (i === 2 || i === 3)) {
        // 底部两顶点
        if (isWide) {
          // 16:9 宽卡左右两侧空间充裕，单行横向外置避免压低底部
          const isRight = i === 2;
          const lx = isRight ? vx + 14 : vx - 14;
          const ly = Math.min(cy + ch - 18, vy + 4);
          const availW = isRight ? (cx + cw - safeMarginX - lx) : (lx - (cx + safeMarginX));
          drawInlineLabelScore(lx, ly, isRight ? "left" : "right", lbl, scStr, Math.max(60, availW));
        } else {
          // 3:4 / 9:16 竖卡：下方左右对称外置，中线留足间距不互撞
          const isRight = i === 2;
          const lx = isRight ? Math.max(centerX + 12, vx - 10) : Math.min(centerX - 12, vx + 10);
          const ly = Math.min(cy + ch - 16, vy + 20);
          const availW = isRight ? (cx + cw - safeMarginX - lx) : (lx - (cx + safeMarginX));
          drawInlineLabelScore(lx, ly, isRight ? "left" : "right", lbl, scStr, Math.max(60, availW));
        }
      } else {
        // 左右两侧顶点（或非五边形其余顶点）
        const isRight = cosA >= 0;
        const lx = isRight ? vx + 12 : vx - 12;
        const ly = Math.max(cy + 66, Math.min(cy + ch - 22, vy + (sinA > 0.3 ? 6 : 0)));
        const availW = Math.max(54, isRight ? (cx + cw - safeMarginX - lx) : (lx - (cx + safeMarginX)));
        if (isWide) {
          drawInlineLabelScore(lx, ly, isRight ? "left" : "right", lbl, scStr, availW);
        } else {
          drawStackedLabelScore(lx, ly, isRight ? "left" : "right", lbl, scStr, availW);
        }
      }
    }

    ctx.restore();
  }

  /**
   * 卡片 2：已解锁成就勋章（视觉层次升级：主题色竖条 + 图标徽章 + 加粗标题 + 右对齐依据）
   */
  function drawAchievementsCard(ctx, cx, cy, cw, ch, P, font, isWide, isLight, cardPad, fun, enMode, L, rr, EN_ACH_MAP) {
    const achs = (Array.isArray(fun.achievements) ? fun.achievements : []).slice(0, 5);
    if (!achs.length) {
      drawEmptyPlaceholder(ctx, cx, cy, cw, ch, L("继续探索即可解锁成就", "Keep collaborating to unlock badges"), P, font);
      return;
    }

    const isLarge = ch >= 400;
    const accentCycle = [P.a1, P.a2, P.dayC || P.a1, P.eveC || P.a2, P.lateC || P.a1];
    const areaTop = cy + (isLarge ? 64 : (isWide ? 52 : 56));
    const areaBot = cy + ch - (isLarge ? 22 : (isWide ? 14 : 16));
    const availH = Math.max(40, areaBot - areaTop);
    const n = achs.length;
    const rowGap = isLarge ? 14 : (isWide ? 7 : 9);
    const rowH = Math.max(26, Math.min(isLarge ? 72 : (isWide ? 36 : 42), Math.floor((availH - rowGap * Math.max(0, n - 1)) / n)));
    const blockH = n * rowH + Math.max(0, n - 1) * rowGap;
    const startY = areaTop + Math.floor((availH - blockH) / 2);

    const rx = cx + cardPad;
    const rw = Math.max(80, cw - cardPad * 2);

    ctx.save();
    achs.forEach((a, idx) => {
      const ry = startY + idx * (rowH + rowGap);
      const accent = accentCycle[idx % accentCycle.length];

      // 勋章柔和底卡
      rr(ctx, rx, ry, rw, rowH, 11);
      ctx.fillStyle = P.subCard;
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = colorWithAlpha(P.border, isLight ? 0.9 : 0.75);
      ctx.stroke();

      // 左侧主题色竖条（内缩留出圆角呼吸感）
      rr(ctx, rx + 3, ry + 7, 3.5, Math.max(8, rowH - 14), 2);
      ctx.fillStyle = accent;
      ctx.fill();

      // 左侧图标徽章圆底
      const badgeR = Math.max(10, Math.min(13.5, Math.floor((rowH - 10) / 2)));
      const badgeCx = rx + 15 + badgeR;
      const badgeCy = ry + rowH / 2;
      ctx.beginPath();
      ctx.arc(badgeCx, badgeCy, badgeR, 0, Math.PI * 2);
      ctx.fillStyle = colorWithAlpha(accent, isLight ? 0.14 : 0.18);
      ctx.fill();

      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = `700 ${Math.max(13, Math.round(badgeR * 1.15))}px ${font}`;
      ctx.fillStyle = accent;
      ctx.fillText(String(a.icon || "✦"), badgeCx, badgeCy + 1);

      // 主标题（加粗高对比）
      const titleRaw = String(a.title || "");
      const titleTxt = enMode ? (EN_ACH_MAP[titleRaw] || titleRaw) : titleRaw;
      const proofRaw = localizeAchievementProof(a.proof, enMode);

      const titleX = badgeCx + badgeR + (isLarge ? 14 : 10);
      const rightEdge = rx + rw - (isLarge ? 18 : 12);
      const titleFs = isLarge ? 22 : 17;
      const proofFs = isLarge ? 18 : (isWide ? 15 : 14.5);

      ctx.font = `800 ${titleFs}px ${font}`;
      const rawTitleW = ctx.measureText(titleTxt).width;
      const maxTitleW = proofRaw ? Math.min(rawTitleW, (rightEdge - titleX) * 0.54) : (rightEdge - titleX);
      const dispTitle = truncateWithEllipsis(ctx, titleTxt, Math.max(40, maxTitleW));
      const actualTitleW = ctx.measureText(dispTitle).width;

      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillStyle = P.text;
      ctx.fillText(dispTitle, titleX, badgeCy + 0.5);

      // 右侧达成依据（清晰对齐）
      if (proofRaw) {
        const availProofW = Math.max(32, rightEdge - (titleX + actualTitleW + 10));
        ctx.textAlign = "right";
        ctx.fillStyle = P.muted;
        ctx.font = `700 ${proofFs}px ${font}`;
        const dispProof = truncateWithEllipsis(ctx, proofRaw, availProofW);
        ctx.fillText(dispProof, rightEdge, badgeCy + 0.5);
      }
    });
    ctx.restore();
  }

  /**
   * 卡片 3：本地数据源明细（完整工具名不截断 + 右侧明细 + 极简细微占比进度条）
   */
  function drawSourcesCard(ctx, cx, cy, cw, ch, P, font, isWide, isLight, cardPad, sources, enMode, L, rr, fitFontSize, fmtNum, SOURCE_COLORS) {
    const srcRows = (Array.isArray(sources) ? sources : []).slice(0, 5);
    if (!srcRows.length) {
      drawEmptyPlaceholder(ctx, cx, cy, cw, ch, L("暂无本地数据源明细", "No local source records"), P, font);
      return;
    }

    const isLarge = ch >= 400;
    const areaTop = cy + (isLarge ? 68 : (isWide ? 52 : 56));
    const areaBot = cy + ch - (isLarge ? 24 : (isWide ? 14 : 16));
    const availH = Math.max(40, areaBot - areaTop);
    const n = srcRows.length;
    const rowStep = Math.max(30, Math.min(isLarge ? 82 : (isWide ? 39 : 48), Math.floor(availH / n)));
    const blockH = n * rowStep;
    const startY = areaTop + Math.floor((availH - blockH) / 2);

    const rx = cx + cardPad;
    const rw = Math.max(80, cw - cardPad * 2);

    ctx.save();
    srcRows.forEach((s, idx) => {
      const ry = startY + idx * rowStep;
      const col = SOURCE_COLORS[s.source] || FALLBACK_SOURCE_PALETTE[idx % FALLBACK_SOURCE_PALETTE.length] || P.a1;
      const pct = Math.max(0, Math.min(100, Number(s.pct || 0)));
      const labelStr = String(s.label || s.source || "AI");
      const pctStr = `${pct.toFixed(1)}%`;
      const metaFull = enMode
        ? `${fmtNum(s.sessions)}s · ${fmtNum(s.turns)}t `
        : `${fmtNum(s.sessions)}会话 · ${fmtNum(s.turns)}轮 `;
      const metaCompact = enMode
        ? `${fmtNum(s.sessions)}s·${fmtNum(s.turns)}t `
        : `${fmtNum(s.sessions)}会·${fmtNum(s.turns)}轮 `;

      const textY = ry + Math.round(rowStep * 0.36);
      const dotR = 4.5;
      const nameX = rx + 16;
      const rightX = rx + rw;
      const minGap = 10;

      // 优先保持工具名完整显示（如 DeepSeek Harness 绝不截断），动态调节字号
      let nameFs = isLarge ? 23 : (isWide ? 18 : 17);
      let detailFs = isLarge ? 19 : (isWide ? 15.5 : 14.5);
      let metaStr = metaFull;

      const measurePair = (nFs, dFs, mStr) => {
        ctx.font = `800 ${nFs}px ${font}`;
        const nw = ctx.measureText(labelStr).width;
        ctx.font = `700 ${dFs}px ${font}`;
        const mw = ctx.measureText(mStr).width;
        ctx.font = `800 ${dFs}px ${font}`;
        const pw = ctx.measureText(pctStr).width;
        return { nw, mw, pw, total: nw + minGap + mw + pw };
      };

      const innerSpan = Math.max(60, rightX - nameX);
      let m = measurePair(nameFs, detailFs, metaStr);
      if (m.total > innerSpan) {
        detailFs = 13.5;
        m = measurePair(nameFs, detailFs, metaStr);
      }
      if (m.total > innerSpan) {
        metaStr = metaCompact;
        detailFs = 13;
        m = measurePair(nameFs, detailFs, metaStr);
      }
      if (m.total > innerSpan) {
        const availNameW = Math.max(70, innerSpan - minGap - m.mw - m.pw);
        nameFs = fitFontSize(ctx, labelStr, availNameW, nameFs, 13, font, 800);
        m = measurePair(nameFs, detailFs, metaStr);
      }

      // 彩色圆点
      ctx.beginPath();
      ctx.arc(rx + dotR + 1, textY, dotR, 0, Math.PI * 2);
      ctx.fillStyle = col;
      ctx.fill();

      // 完整工具名
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillStyle = P.text;
      ctx.font = `800 ${nameFs}px ${font}`;
      const maxNameW = Math.max(60, innerSpan - minGap - m.mw - m.pw);
      const finalName = m.nw <= maxNameW ? labelStr : truncateWithEllipsis(ctx, labelStr, maxNameW);
      ctx.fillText(finalName, nameX, textY);

      // 右侧明细 + 高亮百分比
      ctx.textAlign = "right";
      ctx.fillStyle = col;
      ctx.font = `800 ${detailFs}px ${font}`;
      ctx.fillText(pctStr, rightX, textY);

      ctx.fillStyle = P.muted;
      ctx.font = `700 ${detailFs}px ${font}`;
      ctx.fillText(metaStr, rightX - m.pw, textY);

      // 下方极简细微占比进度条
      const barY = ry + Math.round(rowStep * 0.72);
      const barH = isWide ? 4.5 : 5;
      const trackW = Math.max(40, rightX - nameX);

      rr(ctx, nameX, barY, trackW, barH, barH / 2);
      ctx.fillStyle = colorWithAlpha(P.muted, isLight ? 0.16 : 0.14);
      ctx.fill();

      if (pct > 0) {
        const fillW = Math.max(8, Math.round(trackW * (pct / 100)));
        const barGrad = ctx.createLinearGradient(nameX, barY, nameX + fillW, barY);
        barGrad.addColorStop(0, col);
        barGrad.addColorStop(1, colorWithAlpha(col, 0.72));
        rr(ctx, nameX, barY, Math.min(trackW, fillW), barH, barH / 2);
        ctx.fillStyle = barGrad;
        ctx.fill();
      }
    });
    ctx.restore();
  }

  /**
   * 卡片 4：活跃月份走势（渐变面积 + 平滑折线 + 引导柱 + 峰值光圈高亮 + 单月优雅展示）
   */
  function drawMonthlyTrendCard(ctx, cx, cy, cw, ch, P, font, isWide, isLight, cardPad, REPORT, enMode, L, rr, fmtNum) {
    const rawMonthly = Array.isArray(REPORT.monthly) ? REPORT.monthly : [];
    let firstActive = -1;
    let lastActive = -1;
    rawMonthly.forEach((m, idx) => {
      if (Number((m && m.turns) || 0) > 0) {
        if (firstActive === -1) firstActive = idx;
        lastActive = idx;
      }
    });

    if (firstActive === -1) {
      drawEmptyPlaceholder(ctx, cx, cy, cw, ch, L("暂无活跃月份数据", "No monthly activity yet"), P, font);
      return;
    }

    const series = rawMonthly.slice(firstActive, lastActive + 1).map(m => ({
      month: String((m && m.month) || ""),
      turns: Math.max(0, Number((m && m.turns) || 0)),
      sessions: Math.max(0, Number((m && m.sessions) || 0))
    }));

    let peakIdx = 0;
    for (let i = 1; i < series.length; i++) {
      if (series[i].turns > series[peakIdx].turns) peakIdx = i;
    }
    const maxTurns = Math.max(1, series[peakIdx].turns);
    const peakItem = series[peakIdx];

    // 卡片右上角显示峰值月份摘要
    ctx.save();
    ctx.textAlign = "right";
    ctx.textBaseline = "alphabetic";
    ctx.fillStyle = P.a1;
    ctx.font = `800 15px ${font}`;
    const peakMonthLbl = formatMonthAxis(peakItem.month, enMode);
    ctx.fillText(
      enMode ? `Peak ${peakMonthLbl} · ${formatCompactCount(peakItem.turns)}` : `峰值 ${peakMonthLbl} · ${fmtNum(peakItem.turns)} 轮`,
      cx + cw - cardPad,
      cy + 36
    );

    const plotL = cx + cardPad + 8;
    const plotR = cx + cw - cardPad - 8;
    const plotW = Math.max(40, plotR - plotL);
    const plotT = cy + (isWide ? 78 : 88);
    const plotB = cy + ch - (isWide ? 36 : 42);
    const plotH = Math.max(36, plotB - plotT);

    // 轻量水平虚线参考网格 + 实线底轴
    [0, 0.5, 1].forEach(frac => {
      const gy = plotB - frac * plotH;
      ctx.beginPath();
      if (frac > 0) ctx.setLineDash([4, 5]);
      else ctx.setLineDash([]);
      ctx.moveTo(plotL, gy);
      ctx.lineTo(plotR, gy);
      ctx.strokeStyle = frac === 0
        ? colorWithAlpha(P.sub, isLight ? 0.22 : 0.20)
        : colorWithAlpha(P.muted, isLight ? 0.18 : 0.14);
      ctx.lineWidth = frac === 0 ? 1.4 : 1.0;
      ctx.stroke();
    });
    ctx.setLineDash([]);

    // 单月数据优雅展示：柔和波峰光晕 + 居中引导柱 + 峰值光圈与数值标签
    if (series.length === 1) {
      const mx = plotL + plotW / 2;
      const my = plotT + plotH * 0.16;

      // 柔和钟形面积光晕
      const bellW = Math.min(plotW * 0.72, isWide ? 240 : 180);
      const areaG = ctx.createLinearGradient(mx, my, mx, plotB);
      areaG.addColorStop(0, colorWithAlpha(P.a1, isLight ? 0.28 : 0.34));
      areaG.addColorStop(1, colorWithAlpha(P.a1, 0.0));
      ctx.beginPath();
      ctx.moveTo(mx - bellW / 2, plotB);
      ctx.bezierCurveTo(mx - bellW * 0.24, plotB, mx - bellW * 0.18, my, mx, my);
      ctx.bezierCurveTo(mx + bellW * 0.18, my, mx + bellW * 0.24, plotB, mx + bellW / 2, plotB);
      ctx.closePath();
      ctx.fillStyle = areaG;
      ctx.fill();

      // 柔和包络线
      ctx.beginPath();
      ctx.moveTo(mx - bellW / 2, plotB);
      ctx.bezierCurveTo(mx - bellW * 0.24, plotB, mx - bellW * 0.18, my, mx, my);
      ctx.bezierCurveTo(mx + bellW * 0.18, my, mx + bellW * 0.24, plotB, mx + bellW / 2, plotB);
      ctx.strokeStyle = colorWithAlpha(P.a1, 0.75);
      ctx.lineWidth = 2.2;
      ctx.stroke();

      // 居中竖向引导柱
      const colW = 24;
      const colG = ctx.createLinearGradient(mx, my, mx, plotB);
      colG.addColorStop(0, colorWithAlpha(P.a1, 0.55));
      colG.addColorStop(1, colorWithAlpha(P.a1, 0.08));
      rr(ctx, mx - colW / 2, my, colW, plotB - my, 8);
      ctx.fillStyle = colG;
      ctx.fill();

      // 峰值发光光圈
      ctx.beginPath();
      ctx.arc(mx, my, 12, 0, Math.PI * 2);
      ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.18 : 0.24);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(mx, my, 7, 0, Math.PI * 2);
      ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.35 : 0.45);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(mx, my, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = P.a1;
      ctx.fill();
      ctx.beginPath();
      ctx.arc(mx, my, 1.8, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();

      // 数值与月份标签
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = P.text;
      ctx.font = `900 18px ${font}`;
      ctx.fillText(L(`${fmtNum(peakItem.turns)} 轮`, `${fmtNum(peakItem.turns)} turns`), mx, my - 22);

      ctx.fillStyle = P.a1;
      ctx.font = `800 16px ${font}`;
      ctx.fillText(peakItem.month || peakMonthLbl, mx, plotB + 20);
      ctx.restore();
      return;
    }

    // 多月数据坐标映射
    const n = series.length;
    const insetX = Math.min(26, Math.max(10, plotW / (n * 2.4)));
    const spanW = Math.max(10, plotW - insetX * 2);
    const stepX = spanW / Math.max(1, n - 1);

    const pts = series.map((item, i) => {
      const px = plotL + insetX + i * stepX;
      const norm = item.turns / maxTurns;
      const py = plotB - Math.max(item.turns > 0 ? 6 : 0, norm * (plotH - 4));
      return { x: px, y: py, turns: item.turns, month: item.month, isPeak: i === peakIdx };
    });

    // 1. 轻量竖向引导柱
    const guideW = Math.min(18, Math.max(4, Math.floor(stepX * 0.28)));
    pts.forEach(pt => {
      const bh = Math.max(0, plotB - pt.y);
      if (bh <= 1) return;
      const gCol = pt.isPeak ? P.a1 : (P.hm && P.hm[3] ? P.hm[3] : P.a1);
      const barGrad = ctx.createLinearGradient(pt.x, pt.y, pt.x, plotB);
      barGrad.addColorStop(0, colorWithAlpha(gCol, pt.isPeak ? (isLight ? 0.28 : 0.34) : (isLight ? 0.14 : 0.16)));
      barGrad.addColorStop(1, colorWithAlpha(gCol, 0.02));
      rr(ctx, pt.x - guideW / 2, pt.y, guideW, bh, Math.min(5, guideW / 2));
      ctx.fillStyle = barGrad;
      ctx.fill();
    });

    // 2. 柔和渐变面积填充
    const areaGrad = ctx.createLinearGradient(0, plotT, 0, plotB);
    areaGrad.addColorStop(0, colorWithAlpha(P.a1, isLight ? 0.28 : 0.34));
    areaGrad.addColorStop(0.75, colorWithAlpha(P.a1, isLight ? 0.08 : 0.10));
    areaGrad.addColorStop(1, colorWithAlpha(P.a1, 0.0));

    ctx.beginPath();
    traceMonotonePath(ctx, pts);
    ctx.lineTo(pts[n - 1].x, plotB);
    ctx.lineTo(pts[0].x, plotB);
    ctx.closePath();
    ctx.fillStyle = areaGrad;
    ctx.fill();

    // 3. 折线（带柔光）
    ctx.save();
    const lineGrad = ctx.createLinearGradient(pts[0].x, 0, pts[n - 1].x, 0);
    lineGrad.addColorStop(0, colorWithAlpha(P.a1, 0.85));
    lineGrad.addColorStop(0.55, P.a1);
    lineGrad.addColorStop(1, P.a2 || P.a1);
    ctx.beginPath();
    traceMonotonePath(ctx, pts);
    ctx.strokeStyle = lineGrad;
    ctx.lineWidth = 2.6;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.shadowColor = colorWithAlpha(P.a1, isLight ? 0.25 : 0.55);
    ctx.shadowBlur = isLight ? 3 : 8;
    ctx.stroke();
    ctx.restore();

    // 4. 节点圆点 + 峰值光圈高亮
    pts.forEach(pt => {
      if (pt.isPeak) {
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 11.5, 0, Math.PI * 2);
        ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.18 : 0.24);
        ctx.fill();

        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 6.8, 0, Math.PI * 2);
        ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.36 : 0.44);
        ctx.fill();

        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 4.4, 0, Math.PI * 2);
        ctx.fillStyle = P.a1;
        ctx.fill();

        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 1.8, 0, Math.PI * 2);
        ctx.fillStyle = "#ffffff";
        ctx.fill();
      } else {
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 3.6, 0, Math.PI * 2);
        ctx.fillStyle = P.card;
        ctx.fill();
        ctx.lineWidth = 2.0;
        ctx.strokeStyle = P.a1;
        ctx.stroke();
      }
    });

    // 5. 峰值数值标签（自动水平防越界）
    const peakPt = pts[peakIdx];
    const peakValStr = formatCompactCount(peakPt.turns);
    ctx.font = `900 15px ${font}`;
    const pillTextW = ctx.measureText(peakValStr).width;
    const pillW = pillTextW + 16;
    const pillH = 22;
    const pillX = Math.max(plotL, Math.min(plotR - pillW, peakPt.x - pillW / 2));
    const pillY = Math.max(cy + 50, peakPt.y - pillH - 12);

    rr(ctx, pillX, pillY, pillW, pillH, 11);
    ctx.fillStyle = colorWithAlpha(P.a1, isLight ? 0.14 : 0.22);
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = colorWithAlpha(P.a1, isLight ? 0.45 : 0.55);
    ctx.stroke();

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = P.a1;
    ctx.font = `900 14px ${font}`;
    ctx.fillText(peakValStr, pillX + pillW / 2, pillY + pillH / 2 + 0.5);

    // 6. 底部月份横轴标签（智能防重叠）
    const axisFs = n > 8 && !isWide ? 13 : 14.5;
    ctx.font = `700 ${axisFs}px ${font}`;
    const minLblDist = enMode ? 34 : 36;
    let lastLblX = -9999;

    pts.forEach((pt, i) => {
      const mText = formatMonthAxis(pt.month, enMode);
      const mustShow = pt.isPeak || i === 0 || i === n - 1;
      const farFromLast = (pt.x - lastLblX) >= minLblDist;
      const closeToPeak = !pt.isPeak && Math.abs(pt.x - peakPt.x) < minLblDist * 0.85;
      const closeToEnd = i !== n - 1 && (pts[n - 1].x - pt.x) < minLblDist * 0.85;

      if (pt.isPeak || (mustShow && !closeToPeak) || (!mustShow && farFromLast && !closeToPeak && !closeToEnd)) {
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillStyle = pt.isPeak ? P.a1 : P.muted;
        ctx.font = `${pt.isPeak ? 900 : 700} ${axisFs}px ${font}`;
        ctx.fillText(mText, pt.x, plotB + (isWide ? 18 : 21));
        lastLblX = pt.x;
      }
    });

    ctx.restore();
  }

  /**
   * 卡片 5：高频技术词云（椭圆阿基米德螺旋 + AABB 碰撞检测，零重叠不越界）
   */
  function drawWordCloudCard(ctx, cx, cy, cw, ch, P, font, isWide, isLight, REPORT, L) {
    const rawKws = Array.isArray(REPORT.top_keywords) ? REPORT.top_keywords : [];
    const kws = rawKws
      .filter(k => k && String(k.word || "").trim().length > 0)
      .map(k => ({
        word: String(k.word).trim(),
        count: Math.max(1, Number(k.count || 1))
      }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 20);

    if (!kws.length) {
      drawEmptyPlaceholder(ctx, cx, cy, cw, ch, L("暂无高频技术词", "No tech keywords yet"), P, font);
      return;
    }

    const padX = isWide ? 20 : 14;
    const padTop = isWide ? 48 : 50;
    const padBot = isWide ? 14 : 14;
    const boxX = cx + padX;
    const boxY = cy + padTop;
    const boxW = Math.max(40, cw - padX * 2);
    const boxH = Math.max(40, ch - padTop - padBot);
    const originX = boxX + boxW / 2;
    const originY = boxY + boxH / 2;

    // 椭圆纵横比系数，使 16:9 宽卡与 3:4/9:16 竖卡都能均匀铺满安全区域
    const aspectScale = Math.min(3.2, Math.max(1.2, (boxW / Math.max(1, boxH)) * 0.94));
    // 动态计算螺旋覆盖半径，确保搜索完整覆盖整个卡片安全区域（含四角）
    const maxSpiralR = Math.hypot(boxW / (2 * aspectScale), boxH / 2) + 8;

    const maxC = Math.max(1, kws[0].count);
    const minC = Math.max(1, kws[kws.length - 1].count);
    const logMax = Math.log(maxC + 1);
    const logMin = Math.log(minC + 1);

    const isLarge = ch >= 400;
    const maxFs = isLarge ? 56 : (isWide ? 40 : 37);
    const minFs = isLarge ? 18 : (isWide ? 13.5 : 12.5);

    // 多层次主题调色板：大词高对比，中词多色呼应，小词柔和补白
    const midColors = [P.text, P.dayC || P.a1, P.eveC || P.a2, P.a1, P.a2];
    const subColors = [P.sub, P.muted, P.a1, P.eveC || P.sub, P.dayC || P.sub];

    const placed = [];

    function overlapsAny(cand) {
      for (let j = 0; j < placed.length; j++) {
        const b = placed[j];
        if (!(cand.right <= b.left || cand.left >= b.right || cand.bottom <= b.top || cand.top >= b.bottom)) {
          return true;
        }
      }
      return false;
    }

    function insideBounds(cand) {
      return cand.left >= boxX && cand.right <= boxX + boxW && cand.top >= boxY && cand.bottom <= boxY + boxH;
    }

    function measureWordBox(word, fs, weight, padBx, padBy) {
      ctx.font = `${weight} ${fs}px ${font}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const metrics = ctx.measureText(word);
      const tw = Math.ceil(metrics.width);
      const mAsc = Number.isFinite(metrics.actualBoundingBoxAscent) ? metrics.actualBoundingBoxAscent : fs * 0.50;
      const mDesc = Number.isFinite(metrics.actualBoundingBoxDescent) ? metrics.actualBoundingBoxDescent : fs * 0.50;
      const th = Math.max(Math.ceil(fs * 0.92), Math.ceil(mAsc + mDesc));
      return {
        halfW: tw / 2 + padBx,
        halfH: th / 2 + padBy
      };
    }

    function tryPlaceWord(word, fs, weight, idx) {
      const padBx = idx < 3 ? 6 : 4;
      const padBy = idx < 3 ? 3 : 2.5;
      const dim = measureWordBox(word, fs, weight, padBx, padBy);
      if (dim.halfW * 2 > boxW || dim.halfH * 2 > boxH) return null;

      // 首词直接居正中（若可行）
      if (idx === 0) {
        const c0 = {
          cx: originX,
          cy: originY,
          left: originX - dim.halfW,
          right: originX + dim.halfW,
          top: originY - dim.halfH,
          bottom: originY + dim.halfH
        };
        if (insideBounds(c0) && !overlapsAny(c0)) return c0;
      }

      // 椭圆阿基米德螺旋 + 黄金角分散象限，确定性可复现，完整扫描卡片安全区
      const startTheta = idx * 2.399963229728653;
      const maxSteps = 960;
      const dTheta = 0.22;

      for (let step = 1; step <= maxSteps; step++) {
        const frac = step / maxSteps;
        const r = frac * maxSpiralR;
        const theta = startTheta + step * dTheta;
        const wx = originX + Math.cos(theta) * r * aspectScale;
        const wy = originY + Math.sin(theta) * r;
        const cand = {
          cx: wx,
          cy: wy,
          left: wx - dim.halfW,
          right: wx + dim.halfW,
          top: wy - dim.halfH,
          bottom: wy + dim.halfH
        };
        if (insideBounds(cand) && !overlapsAny(cand)) {
          return cand;
        }
      }
      return null;
    }

    ctx.save();
    for (let i = 0; i < kws.length; i++) {
      const item = kws[i];
      const normFreq = logMax > logMin
        ? Math.sqrt((Math.log(item.count + 1) - logMin) / Math.max(1e-6, logMax - logMin))
        : Math.max(0, 1 - (i / Math.max(1, kws.length)) * 0.85);
      const rankFactor = 1 - Math.pow(i / Math.max(1, kws.length), 0.72) * 0.55;
      const weightRatio = Math.max(0, Math.min(1, normFreq * 0.65 + rankFactor * 0.35));

      const fontWeight = i === 0 ? 900 : (i < 4 ? 800 : (i < 11 ? 700 : 600));
      let fs = Math.round(minFs + Math.pow(weightRatio, 1.18) * (maxFs - minFs));

      // 超长词安全限宽，避免单行放不下
      ctx.font = `${fontWeight} ${fs}px ${font}`;
      const maxSingleW = boxW * (i === 0 ? 0.72 : 0.56);
      const rawW = ctx.measureText(item.word).width;
      if (rawW > maxSingleW && rawW > 0) {
        fs = Math.max(12, Math.floor(fs * (maxSingleW / rawW)));
      }

      let rect = tryPlaceWord(item.word, fs, fontWeight, i);
      if (!rect && fs > 12) {
        fs = Math.max(12, Math.round(fs * 0.82));
        rect = tryPlaceWord(item.word, fs, fontWeight, i);
      }
      if (!rect && fs > 11.5) {
        fs = 11.5;
        rect = tryPlaceWord(item.word, fs, 600, i);
      }
      if (!rect) continue;

      let color = P.text;
      let alpha = 1;
      if (i === 0) {
        color = P.a1;
        alpha = 1.0;
      } else if (i === 1) {
        color = P.a2;
        alpha = 0.98;
      } else if (i < 5) {
        color = midColors[(i - 2) % midColors.length];
        alpha = isLight ? 0.95 : 0.94;
      } else if (i < 12) {
        color = midColors[i % midColors.length];
        alpha = isLight ? 0.84 : 0.82;
      } else {
        color = subColors[i % subColors.length];
        alpha = isLight ? 0.76 : 0.68;
      }

      placed.push({
        left: rect.left,
        right: rect.right,
        top: rect.top,
        bottom: rect.bottom,
        cx: rect.cx,
        cy: rect.cy,
        word: item.word,
        fs,
        weight: fontWeight,
        color,
        alpha,
        isHero: i === 0
      });
    }

    // 严格裁剪在安全边界内渲染
    ctx.beginPath();
    ctx.rect(boxX, boxY, boxW, boxH);
    ctx.clip();

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    placed.forEach(p => {
      ctx.save();
      ctx.font = `${p.weight} ${p.fs}px ${font}`;
      ctx.fillStyle = p.color;
      ctx.globalAlpha = p.alpha;
      if (p.isHero && !isLight) {
        ctx.shadowColor = colorWithAlpha(P.a1, 0.45);
        ctx.shadowBlur = 10;
      }
      ctx.fillText(p.word, p.cx, p.cy);
      ctx.restore();
    });

    ctx.restore();
  }

  /**
   * 卡片 6：更多统计参考（2×2 精致数字指标宫格）
   */
  function drawMoreStatsCard(ctx, cx, cy, cw, ch, P, font, isWide, isLight, cardPad, d, fun, ov, maskSensitive, enMode, L, rr, fitFontSize, fmtNum) {
    const styleZh = String(fun.prompt_style || "").trim();
    const styleDisp = enMode ? (PROMPT_STYLE_EN[styleZh] || styleZh) : styleZh;
    const avgCharsVal = Math.max(0, Math.round(Number(fun.avg_user_chars || 0)));
    const promptVal = enMode ? `${fmtNum(avgCharsVal)} chars` : `${fmtNum(avgCharsVal)}字`;

    const booksNum = Math.max(0, Number(ov.books_equivalent || 0));
    const booksVal = enMode ? `${booksNum.toFixed(1)}×` : `${booksNum.toFixed(1)}套`;

    const savedHrs = Math.max(0, Math.round(Number(fun.saved_hours || 0)));
    const savedVal = `${fmtNum(savedHrs)}h`;

    const fallbackCost = `$${Math.round(Math.max(0, Number(ov.estimated_cost_usd || 0))).toLocaleString("en-US")}`;
    const billVal = maskSensitive ? L("已隐藏", "Hidden") : String((d && d.costDisplay) || fallbackCost);

    const tiles = [
      {
        label: L("提问中位数", "Median Prompt"),
        tag: styleDisp,
        value: promptVal,
        valColor: P.text,
        accent: P.a1
      },
      {
        label: L("等效《三体》", "Three-Body Eq."),
        tag: "",
        value: booksVal,
        valColor: P.a1,
        accent: P.eveC || P.a1
      },
      {
        label: L("节省工时", "Time Saved"),
        tag: "",
        value: savedVal,
        valColor: P.text,
        accent: P.dayC || P.a1
      },
      {
        label: L("估算账单", "Est. API Cost"),
        tag: maskSensitive ? L("脱敏", "Masked") : "",
        value: billVal,
        valColor: maskSensitive ? P.muted : (P.a2 || P.text),
        accent: maskSensitive ? P.muted : (P.a2 || P.a1)
      }
    ];

    const isLarge = ch >= 400;
    const gx = cx + cardPad;
    const gy = cy + (isLarge ? 66 : (isWide ? 52 : 56));
    const gw = Math.max(80, cw - cardPad * 2);
    const gh = Math.max(60, ch - (isLarge ? 66 : (isWide ? 52 : 56)) - (isLarge ? 24 : (isWide ? 16 : 18)));
    const tileGap = isLarge ? 18 : (isWide ? 14 : 12);
    const tw = Math.floor((gw - tileGap) / 2);
    const th = Math.floor((gh - tileGap) / 2);
    if (!(tw > 0 && th > 0)) return;

    ctx.save();
    tiles.forEach((tile, idx) => {
      const col = idx % 2;
      const row = Math.floor(idx / 2);
      const tx = gx + col * (tw + tileGap);
      const ty = gy + row * (th + tileGap);

      // 宫格底卡
      rr(ctx, tx, ty, tw, th, 14);
      ctx.fillStyle = P.subCard;
      ctx.fill();
      ctx.lineWidth = 1.1;
      ctx.strokeStyle = colorWithAlpha(P.border, isLight ? 0.95 : 0.78);
      ctx.stroke();

      // 左上角微强调色条
      rr(ctx, tx + 14, ty + 11, 22, 3, 1.5);
      ctx.fillStyle = tile.accent;
      ctx.fill();

      // 上方小号退灰标签（保持单一清晰标签，绝不与副标签在窄卡里拥挤碰撞）
      const labelY = ty + (isLarge ? 44 : (isWide ? 30 : 33));
      const labelFs = isLarge ? 20 : 15;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillStyle = P.muted;
      ctx.font = `700 ${labelFs}px ${font}`;
      ctx.fillText(truncateWithEllipsis(ctx, tile.label, tw - 28), tx + (isLarge ? 20 : 14), labelY);

      // 右上角副标签：仅在宽屏且留白充裕时放右上，窄卡则移至大号数值右下角呼吸留白处
      let tagPlacedTop = false;
      if (tile.tag && (isWide || isLarge)) {
        const lblW = ctx.measureText(tile.label).width;
        ctx.font = `700 ${isLarge ? 16 : 13}px ${font}`;
        const tagW = ctx.measureText(tile.tag).width;
        if ((isLarge ? 20 : 14) + lblW + 18 + tagW + 14 <= tw) {
          ctx.textAlign = "right";
          ctx.fillStyle = colorWithAlpha(P.muted, 0.85);
          ctx.fillText(tile.tag, tx + tw - (isLarge ? 18 : 14), labelY);
          ctx.textAlign = "left";
          tagPlacedTop = true;
        }
      }

      // 下方大号加粗高对比数值
      const valMaxW = Math.max(40, tw - (isLarge ? 40 : 28));
      const valMaxFs = isLarge ? 46 : (isWide ? 30 : 31);
      const valFs = fitFontSize(ctx, tile.value, valMaxW, valMaxFs, 17, font, 900);
      const valY = ty + th - (isLarge ? 42 : (isWide ? 22 : 27));
      ctx.fillStyle = tile.valColor;
      ctx.font = `900 ${valFs}px ${font}`;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(tile.value, tx + (isLarge ? 20 : 14), valY);

      if (tile.tag && !tagPlacedTop) {
        const valW = ctx.measureText(tile.value).width;
        ctx.font = `700 12.5px ${font}`;
        const tagW = ctx.measureText(tile.tag).width;
        if (14 + valW + 10 + tagW + 12 <= tw) {
          ctx.textAlign = "right";
          ctx.fillStyle = colorWithAlpha(P.muted, 0.88);
          ctx.fillText(tile.tag, tx + tw - 12, valY + 3);
          ctx.textAlign = "left";
        }
      }
    });
    ctx.restore();
  }

  /**
   * 导出全局函数：绘制主海报底部「详细数据洞察」6 宫格可视化区
   */
  function drawInsightsSection(ctx, x, y, w, h, P, font, d, isWide, helpers) {
    if (!ctx || !Number.isFinite(w) || !Number.isFinite(h) || w <= 0 || h <= 0) return;

    const H = helpers && typeof helpers === "object" ? helpers : {};
    const REPORT = H.REPORT && typeof H.REPORT === "object" ? H.REPORT : {};
    const fun = H.fun && typeof H.fun === "object" ? H.fun : (REPORT.fun_stats || {});
    const ov = H.ov && typeof H.ov === "object" ? H.ov : (REPORT.overview || {});
    const sources = Array.isArray(H.sources) ? H.sources : (Array.isArray(REPORT.sources) ? REPORT.sources : []);
    const maskSensitive = Boolean(H.maskSensitive);
    const isEnFn = typeof H.isEn === "function" ? H.isEn : () => false;
    const enMode = Boolean(isEnFn());
    const L = typeof H.L === "function" ? H.L : (zh, en) => (enMode ? en : zh);
    const rr = typeof H.rr === "function" ? H.rr : fallbackRR;
    const fitFontSize = typeof H.fitFontSize === "function" ? H.fitFontSize : fallbackFitFontSize;
    const fmtNum = typeof H.fmtNum === "function"
      ? H.fmtNum
      : n => Number(n || 0).toLocaleString(enMode ? "en-US" : "zh-CN");
    const SOURCE_COLORS = H.SOURCE_COLORS && typeof H.SOURCE_COLORS === "object" ? H.SOURCE_COLORS : {};
    const EN_ACH_MAP = H.EN_ACH_MAP && typeof H.EN_ACH_MAP === "object" ? H.EN_ACH_MAP : {};

    const palette = P || {
      card: "#0f1628", subCard: "rgba(255,255,255,0.05)", border: "rgba(148,163,184,0.20)",
      topLight: "rgba(255,255,255,0.12)", divider: "rgba(148,163,184,0.16)",
      text: "#ffffff", sub: "#cbd5e1", muted: "#8c9eb8",
      a1: "#38bdf8", a2: "#fb7185", dayC: "#f59e0b", eveC: "#818cf8", lateC: "#f472b6",
      hm: ["rgba(255,255,255,0.075)", "#1e3a5f", "#0369a1", "#0284c7", "#38bdf8"]
    };
    const safeFont = font || '-apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif';
    const isLight = isLightPalette(palette);

    const gap = H.cols === 2 ? 24 : 20;
    const cols = H.cols === 2 ? 2 : 3;
    const rows = cols === 2 ? 3 : 2;
    const showHeading = H.showHeading !== false;
    const headH = showHeading ? 44 : 0;
    const cw = Math.floor((w - gap * (cols - 1)) / cols);
    const ch = Math.floor((h - headH - gap * (rows - 1)) / rows);
    if (cw <= 0 || ch <= 0) return;

    ctx.save();
    ctx.textAlign = "left";
    ctx.textBaseline = "alphabetic";
    ctx.globalAlpha = 1;

    // 统一小节标题（独立 P2 页自带刊头，可传 showHeading: false 省略）
    if (showHeading) {
      rr(ctx, x, y + 6, 6, 26, 3);
      ctx.fillStyle = palette.a1;
      ctx.fill();
      ctx.fillStyle = palette.text;
      ctx.font = `900 26px ${safeFont}`;
      ctx.fillText(L("详细数据洞察", "Detailed Insights"), x + 16, y + 28);
    }

    const gridY0 = y + headH;
    const isLargeCard = ch >= 400;
    const cardPad = isLargeCard ? 30 : (isWide ? 26 : 22);

    function drawCardShell(cx, cy, title, accentCol) {
      rr(ctx, cx, cy, cw, ch, isLargeCard ? 28 : 24);
      ctx.fillStyle = palette.card;
      ctx.fill();
      ctx.lineWidth = 1.6;
      ctx.strokeStyle = palette.border;
      ctx.stroke();

      ctx.beginPath();
      ctx.moveTo(cx + 24, cy + 1);
      ctx.lineTo(cx + cw - 24, cy + 1);
      ctx.strokeStyle = palette.topLight;
      ctx.lineWidth = 1.4;
      ctx.stroke();

      // 标题前精致短竖条
      rr(ctx, cx + cardPad, cy + (isLargeCard ? 24 : 20), 5, isLargeCard ? 22 : 18, 2.5);
      ctx.fillStyle = accentCol || palette.a1;
      ctx.fill();

      ctx.textAlign = "left";
      ctx.textBaseline = "alphabetic";
      ctx.fillStyle = palette.sub;
      ctx.font = `800 ${isLargeCard ? 25 : 21}px ${safeFont}`;
      ctx.fillText(title, cx + cardPad + 14, cy + (isLargeCard ? 44 : 37));
    }

    const cellOrigin = (idx) => ({
      cx: x + (idx % cols) * (cw + gap),
      cy: gridY0 + Math.floor(idx / cols) * (ch + gap)
    });

    // 2 列 3 行（独立 3:4 P2 精装页）按视觉焦点配对：雷达+词云 / 趋势+勋章 / 数据源+统计
    // 3 列 2 行（一体长图 / 16:9 宽屏）保持：雷达+勋章+数据源 / 趋势+词云+统计
    const order = cols === 2
      ? ["radar", "wordcloud", "monthly", "achievements", "sources", "stats"]
      : ["radar", "achievements", "sources", "monthly", "wordcloud", "stats"];

    order.forEach((kind, idx) => {
      const { cx, cy } = cellOrigin(idx);
      if (kind === "radar") {
        drawCardShell(cx, cy, L("五维能力雷达", "5-Axis Profile"), palette.a1);
        drawRadarCard(ctx, cx, cy, cw, ch, palette, safeFont, isWide, isLight, fun, enMode, L, fitFontSize);
      } else if (kind === "achievements") {
        drawCardShell(cx, cy, L("已解锁成就勋章", "Achievements"), palette.a2);
        drawAchievementsCard(ctx, cx, cy, cw, ch, palette, safeFont, isWide, isLight, cardPad, fun, enMode, L, rr, EN_ACH_MAP);
      } else if (kind === "sources") {
        drawCardShell(cx, cy, L("本地数据源明细", "Local Sources"), palette.a1);
        drawSourcesCard(ctx, cx, cy, cw, ch, palette, safeFont, isWide, isLight, cardPad, sources, enMode, L, rr, fitFontSize, fmtNum, SOURCE_COLORS);
      } else if (kind === "monthly") {
        drawCardShell(cx, cy, L("活跃月份走势", "Monthly Trend"), palette.a1);
        drawMonthlyTrendCard(ctx, cx, cy, cw, ch, palette, safeFont, isWide, isLight, cardPad, REPORT, enMode, L, rr, fmtNum);
      } else if (kind === "wordcloud") {
        drawCardShell(cx, cy, L("高频技术词云", "Tech Word Cloud"), palette.a2);
        drawWordCloudCard(ctx, cx, cy, cw, ch, palette, safeFont, isWide, isLight, REPORT, L);
      } else if (kind === "stats") {
        drawCardShell(cx, cy, L("更多统计参考", "More Stats"), palette.a1);
        drawMoreStatsCard(ctx, cx, cy, cw, ch, palette, safeFont, isWide, isLight, cardPad, d, fun, ov, maskSensitive, enMode, L, rr, fitFontSize, fmtNum);
      }
    });

    ctx.restore();
  }

  global.drawInsightsSection = drawInsightsSection;
})(typeof window !== "undefined" ? window : globalThis);
