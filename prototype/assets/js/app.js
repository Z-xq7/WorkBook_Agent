/* ============================================================
   个性化练习册系统 · 前端视觉稿 公共脚本 (v2.0)
   顶栏导航 / 头像弹出菜单 / 主题 / Toast / Modal / SVG 图表
   ============================================================ */
(function () {
  'use strict';

  /* ---------- 图标 ---------- */
  var ICON = {
    home: '<path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 22V12h6v10"/>',
    zap: '<path d="M13 2L3 14h9l-1 8 10-12h-9l1-8z"/>',
    book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/>',
    chart: '<path d="M18 20V10"/><path d="M12 20V4"/><path d="M6 20v-6"/>',
    file: '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M9 13h6"/><path d="M9 17h4"/>',
    sliders: '<path d="M4 21v-7"/><path d="M4 10V3"/><path d="M12 21v-9"/><path d="M12 8V3"/><path d="M20 21v-5"/><path d="M20 12V3"/><path d="M1 14h6"/><path d="M9 8h6"/><path d="M17 16h6"/>',
    shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    check: '<path d="M20 6L9 17l-5-5"/>',
    x: '<path d="M18 6L6 18"/><path d="M6 6l12 12"/>',
    checkCircle: '<circle cx="12" cy="12" r="10"/><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="M22 4L12 14.01l-3-3"/>',
    alert: '<circle cx="12" cy="12" r="10"/><path d="M12 8v4"/><path d="M12 16h.01"/>',
    clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    target: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="12" r="6"/><circle cx="12" cy="12" r="2"/>',
    layers: '<path d="M12 2L2 7l10 5 10-5-10-5z"/><path d="M2 17l10 5 10-5"/><path d="M2 12l10 5 10-5"/>',
    download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><path d="M7 10l5 5 5-5"/><path d="M12 15V3"/>',
    refresh: '<path d="M23 4v6h-6"/><path d="M1 20v-6h6"/><path d="M20.49 9A9 9 0 0 0 5.64 5.64L1 10"/><path d="M3.51 15a9 9 0 0 0 14.85 3.36L23 14"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="M4.9 4.9l1.4 1.4"/><path d="M17.7 17.7l1.4 1.4"/><path d="M2 12h2"/><path d="M20 12h2"/><path d="M4.9 19.1l1.4-1.4"/><path d="M17.7 6.3l1.4-1.4"/>',
    moon: '<path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"/>',
    star: '<path d="M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"/>',
    flag: '<path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z"/><path d="M4 22v-7"/>',
    edit: '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.12 2.12 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    arrowRight: '<path d="M5 12h14"/><path d="M12 5l7 7-7 7"/>',
    chevronRight: '<path d="M9 18l6-6-6-6"/>',
    chevronDown: '<path d="M6 9l6 6 6-6"/>',
    search: '<circle cx="11" cy="11" r="8"/><path d="M21 21l-4.35-4.35"/>',
    bell: '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
    flame: '<path d="M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.072-2.143-.224-4.054 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.153.433-2.294 1-3a2.5 2.5 0 0 0 2.5 2.5z"/>',
    plus: '<path d="M12 5v14"/><path d="M5 12h14"/>',
    minus: '<path d="M5 12h18"/>',
    sparkles: '<path d="M12 3l1.9 4.6L18.5 9.5 13.9 11.4 12 16l-1.9-4.6L5.5 9.5l4.6-1.9L12 3z"/><path d="M19 15l.9 2.1 2.1.9-2.1.9L19 21l-.9-2.1-2.1-.9 2.1-.9L19 15z"/>',
    msg: '<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>',
    calendar: '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 10h18"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5"/><path d="M21 12H9"/>',
    user: '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>',
    play: '<polygon points="6 3 20 12 6 21 6 3"/>',
    send: '<path d="M22 2L11 13"/><path d="M22 2l-7 20-4-9-9-4 22-7z"/>',
    bookmark: '<path d="M19 21l-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/>',
    compass: '<circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/>',
    info: '<circle cx="12" cy="12" r="10"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    robot: '<rect x="4" y="8" width="16" height="12" rx="3"/><path d="M12 8V4"/><circle cx="12" cy="3" r="1"/><circle cx="9" cy="13" r="1" fill="currentColor" stroke="none"/><circle cx="15" cy="13" r="1" fill="currentColor" stroke="none"/><path d="M9 17h6"/><path d="M2 13v3"/><path d="M22 13v3"/>',
    trash: '<path d="M3 6h18"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6"/><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>',
    award: '<circle cx="12" cy="8" r="7"/><path d="M8.21 13.89L7 23l5-3 5 3-1.21-9.12"/>'
  };

  function svg(name, cls) {
    return '<svg class="' + (cls || '') + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + (ICON[name] || '') + '</svg>';
  }

  /* ---------- 导航配置 ---------- */
  var NAV = [
    { key: 'home', href: 'home.html', label: '首页' },
    { key: 'practice', href: 'practice.html', label: '练习' },
    { key: 'assistant', href: 'assistant.html', label: 'AI 助教' },
    { key: 'wrong', href: 'wrong.html', label: '错题本' },
    { key: 'mastery', href: 'mastery.html', label: '学情' },
    { key: 'workbook', href: 'workbook.html', label: '组卷' }
  ];
  /* 练习配置页 / 流程页都归属到「练习」高亮 */
  var ALIAS = { 'practice-new': 'practice', progress: 'practice', exercise: 'practice', result: 'practice' };

  var TOUR = [
    { key: 'home', href: 'home.html', t: '今日任务首页', d: '待办聚合 · 薄弱考点 · 学习热力' },
    { key: 'practice', href: 'practice.html', t: '练习入口', d: '专项练习册 + 自定义练习入口' },
    { key: 'practice-new', href: 'practice-new.html', t: '自定义练习配置', d: '考点 · 题型 · 题量 · 难度' },
    { key: 'progress', href: 'progress.html', t: '生成进度', d: '八步出题管线实时进度' },
    { key: 'exercise', href: 'exercise.html', t: '在线作答', d: '六种题型 · 草稿暂存' },
    { key: 'result', href: 'result.html', t: '判分与反馈', d: '分层解析 · AI 追问 · 错因标注' },
    { key: 'assistant', href: 'assistant.html', t: 'AI 助教', d: '对话式找题 · 讲题 · 答疑' },
    { key: 'wrong', href: 'wrong.html', d: '错题驱动变式 · 间隔重练', t: '错题本' },
    { key: 'mastery', href: 'mastery.html', t: '掌握度与学情', d: '考点掌握度 · 质量指标' },
    { key: 'workbook', href: 'workbook.html', t: '组卷与导出', d: '题目卷 / 答案卷双卷分离' },
    { key: 'settings', href: 'settings.html', t: '个人设置', d: '用户级配置覆盖系统默认' },
    { key: 'admin', href: 'admin.html', t: '管理端', d: '题库 · 复核 · 用量 · 配置中心' }
  ];

  /* ---------- 主题 ---------- */
  function applyTheme(t) {
    document.documentElement.setAttribute('data-theme', t);
    try { localStorage.setItem('wb-theme', t); } catch (e) {}
    document.querySelectorAll('.theme-toggle').forEach(function (btn) {
      btn.innerHTML = svg(t === 'dark' ? 'sun' : 'moon');
    });
    var lbl = document.getElementById('themeLabel');
    if (lbl) lbl.textContent = t === 'dark' ? '浅色模式' : '深色模式';
  }
  function toggleTheme() {
    var cur = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyTheme(cur);
  }
  function initTheme() {
    var t = 'light';
    try { t = localStorage.getItem('wb-theme') || 'light'; } catch (e) {}
    applyTheme(t);
  }

  /* ---------- Toast ---------- */
  function toast(msg, icon) {
    var wrap = document.getElementById('toast-wrap');
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.id = 'toast-wrap';
      document.body.appendChild(wrap);
    }
    var el = document.createElement('div');
    el.className = 'toast';
    el.innerHTML = svg(icon || 'checkCircle') + '<span>' + msg + '</span>';
    wrap.appendChild(el);
    setTimeout(function () {
      el.style.transition = 'opacity .3s, transform .3s';
      el.style.opacity = '0';
      el.style.transform = 'translateY(-6px)';
      setTimeout(function () { el.remove(); }, 320);
    }, 2200);
  }

  /* ---------- Modal ---------- */
  function openModal(id) {
    var m = document.getElementById(id);
    if (m) m.classList.add('open');
  }
  function closeModal(el) {
    var m = el.closest('.mask');
    if (m) m.classList.remove('open');
  }

  /* ---------- 顶栏 ---------- */
  function renderShell() {
    var page = document.body.getAttribute('data-page');
    if (!page) return;
    var active = ALIAS[page] || page;

    var bar = document.querySelector('.topbar');
    if (!bar) return;

    var navHtml = NAV.map(function (n) {
      return '<a href="' + n.href + '" class="' + (n.key === active ? 'on' : '') + '">' + n.label + '</a>';
    }).join('');

    bar.innerHTML =
      '<a class="brand" href="home.html">' +
        '<span class="brand-logo">' + svg('book') + '</span>' +
        '<span class="brand-name">个性化练习册</span>' +
      '</a>' +
      '<nav class="topnav">' + navHtml + '</nav>' +
      '<div class="topbar-right">' +
        '<div class="top-search" onclick="WB.toast(\'搜索为演示占位\',\'search\')">' + svg('search') + '<input placeholder="搜索题目 / 考点"></div>' +
        '<a class="streak-chip" href="mastery.html" title="连续学习">' + svg('flame') + '8</a>' +
        '<button class="icon-btn" onclick="WB.toast(\'暂无新通知\',\'bell\')" title="通知">' + svg('bell') + '</button>' +
        '<button class="icon-btn theme-toggle" onclick="WB.toggleTheme()" title="切换主题"></button>' +
        '<div class="avatar" id="avatarBtn">曾</div>' +
      '</div>';

    applyTheme(document.documentElement.getAttribute('data-theme') || 'light');
    bindUserPop();
    renderTour(active);
  }

  /* ---------- 头像弹出菜单（参考力扣） ---------- */
  function bindUserPop() {
    var btn = document.getElementById('avatarBtn');
    if (!btn) return;

    var pop = document.createElement('div');
    pop.className = 'user-pop';
    pop.id = 'userPop';
    pop.innerHTML =
      '<div class="up-head">' +
        '<div class="avatar">曾</div>' +
        '<div><div class="up-name">曾同学</div><div class="up-sub">Python 程序设计 · 2026 春</div></div>' +
      '</div>' +
      '<div class="up-grid">' +
        '<a class="up-cell" href="workbook.html"><span class="up-ic tile indigo">' + svg('file') + '</span>我的组卷</a>' +
        '<a class="up-cell" href="wrong.html"><span class="up-ic tile red">' + svg('bookmark') + '</span>错题本</a>' +
        '<a class="up-cell" href="mastery.html"><span class="up-ic tile green">' + svg('chart') + '</span>学情报告</a>' +
      '</div>' +
      '<div class="up-menu">' +
        '<a class="up-item" href="settings.html">' + svg('sliders') + '个人设置</a>' +
        '<a class="up-item" href="admin.html">' + svg('shield') + '管理端<span class="up-right">演示账号</span></a>' +
        '<button class="up-item" onclick="WB.toggleTheme()">' + svg('moon') + '外观<span class="up-right" id="themeLabel">深色模式</span></button>' +
        '<hr class="hr" style="margin:6px 0">' +
        '<a class="up-item danger" href="index.html">' + svg('logout') + '退出登录</a>' +
      '</div>';
    document.body.appendChild(pop);

    function place() {
      var r = btn.getBoundingClientRect();
      pop.style.top = (r.bottom + 10) + 'px';
      pop.style.right = Math.max(12, window.innerWidth - r.right - 4) + 'px';
    }
    btn.addEventListener('click', function (e) {
      e.stopPropagation();
      place();
      pop.classList.toggle('open');
      if (pop.classList.contains('open')) {
        var lbl = document.getElementById('themeLabel');
        if (lbl) lbl.textContent = document.documentElement.getAttribute('data-theme') === 'dark' ? '浅色模式' : '深色模式';
      }
    });
    document.addEventListener('click', function (e) {
      if (!pop.contains(e.target) && e.target !== btn) pop.classList.remove('open');
    });
    window.addEventListener('resize', function () { pop.classList.remove('open'); });
  }

  /* ---------- 演示导览 ---------- */
  function renderTour(active) {
    if (document.body.hasAttribute('data-no-tour')) return;
    var fab = document.createElement('button');
    fab.id = 'tourFab';
    fab.innerHTML = svg('compass') + '演示导览';
    document.body.appendChild(fab);

    var panel = document.createElement('div');
    panel.id = 'tourPanel';
    panel.innerHTML = '<div class="b small" style="padding:2px 10px 10px">答辩演示路线</div>' +
      TOUR.map(function (s, i) {
        return '<a class="tour-step ' + (s.key === active ? 'here' : '') + '" href="' + s.href + '">' +
          '<span class="n">' + (i + 1) + '</span>' +
          '<span class="grow"><span class="t">' + s.t + '</span><br><span class="d">' + s.d + '</span></span>' +
          svg('chevronRight') +
        '</a>';
      }).join('');
    document.body.appendChild(panel);

    fab.addEventListener('click', function (e) {
      e.stopPropagation();
      panel.classList.toggle('open');
    });
    document.addEventListener('click', function (e) {
      if (!panel.contains(e.target)) panel.classList.remove('open');
    });
  }

  /* ---------- SVG 图表助手 ---------- */
  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;'); }

  /* 环形进度：ring(el, percent, size, color, label) */
  function ring(el, pct, size, color, label) {
    if (!el) return;
    var r = (size - 10) / 2, c = 2 * Math.PI * r;
    var off = c * (1 - Math.min(100, Math.max(0, pct)) / 100);
    el.innerHTML =
      '<svg width="' + size + '" height="' + size + '" viewBox="0 0 ' + size + ' ' + size + '">' +
        '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="var(--c-bg-2)" stroke-width="8"/>' +
        '<circle cx="' + size / 2 + '" cy="' + size / 2 + '" r="' + r + '" fill="none" stroke="' + color + '" stroke-width="8" stroke-linecap="round" stroke-dasharray="' + c + '" stroke-dashoffset="' + off + '" transform="rotate(-90 ' + size / 2 + ' ' + size / 2 + ')" style="transition:stroke-dashoffset .8s cubic-bezier(.2,.7,.3,1)"/>' +
        '<text x="50%" y="47%" text-anchor="middle" dominant-baseline="middle" font-size="' + size / 4.4 + '" font-weight="800" fill="var(--c-text)">' + pct + '<tspan font-size="' + size / 9 + '" fill="var(--c-text-3)" font-weight="500">%</tspan></text>' +
        (label ? '<text x="50%" y="66%" text-anchor="middle" font-size="10.5" fill="var(--c-text-3)">' + esc(label) + '</text>' : '') +
      '</svg>';
  }

  /* 柱状图：bars(el, data[{l,v,color?}], opts{h,fmt}) */
  function bars(el, data, opts) {
    if (!el) return;
    opts = opts || {};
    var h = opts.h || 140, w = el.clientWidth || 560;
    var max = Math.max.apply(null, data.map(function (d) { return d.v; })) || 1;
    var bw = Math.min(34, (w - 40) / data.length - 14);
    var gap = (w - 40 - bw * data.length) / Math.max(1, data.length - 1);
    var s = '<svg width="100%" height="' + (h + 26) + '" viewBox="0 0 ' + w + ' ' + (h + 26) + '">';
    [0.25, 0.5, 0.75, 1].forEach(function (f) {
      var y = h - h * f;
      s += '<line x1="30" y1="' + y + '" x2="' + (w - 6) + '" y2="' + y + '" stroke="var(--c-border)" stroke-dasharray="3 4"/>';
    });
    data.forEach(function (d, i) {
      var x = 34 + i * (bw + gap);
      var bh = Math.max(3, (d.v / max) * (h - 14));
      var y = h - bh;
      s += '<rect x="' + x + '" y="' + y + '" width="' + bw + '" height="' + bh + '" rx="5" fill="' + (d.color || 'var(--c-primary)') + '" opacity="' + (d.dim ? .35 : 1) + '"><title>' + esc(d.l) + '：' + d.v + '</title></rect>';
      s += '<text x="' + (x + bw / 2) + '" y="' + (y - 6) + '" text-anchor="middle" font-size="10.5" fill="var(--c-text-3)">' + d.v + '</text>';
      s += '<text x="' + (x + bw / 2) + '" y="' + (h + 16) + '" text-anchor="middle" font-size="10.5" fill="var(--c-text-3)">' + esc(d.l) + '</text>';
    });
    el.innerHTML = s + '</svg>';
  }

  /* 雷达图：radar(el, axes[{l,v}], size)  v: 0-100 */
  function radar(el, axes, size) {
    if (!el) return;
    size = size || 230;
    var cx = size / 2, cy = size / 2, R = size / 2 - 38;
    function pt(i, f) {
      var a = -Math.PI / 2 + i * 2 * Math.PI / axes.length;
      return [cx + Math.cos(a) * R * f, cy + Math.sin(a) * R * f];
    }
    var s = '<svg width="' + size + '" height="' + size + '" viewBox="0 0 ' + size + ' ' + size + '">';
    [0.33, 0.66, 1].forEach(function (f) {
      var pts = axes.map(function (_, i) { return pt(i, f).join(','); }).join(' ');
      s += '<polygon points="' + pts + '" fill="none" stroke="var(--c-border-2)" stroke-width="1"/>';
    });
    axes.forEach(function (_, i) {
      var p = pt(i, 1);
      s += '<line x1="' + cx + '" y1="' + cy + '" x2="' + p[0] + '" y2="' + p[1] + '" stroke="var(--c-border)"/>';
    });
    var vp = axes.map(function (a, i) { return pt(i, a.v / 100).join(','); }).join(' ');
    s += '<polygon points="' + vp + '" fill="rgba(99,91,255,.14)" stroke="var(--c-primary)" stroke-width="2" stroke-linejoin="round"/>';
    axes.forEach(function (a, i) {
      var p = pt(i, a.v / 100);
      s += '<circle cx="' + p[0] + '" cy="' + p[1] + '" r="3" fill="var(--c-primary)"/>';
      var lp = pt(i, 1.22);
      s += '<text x="' + lp[0] + '" y="' + lp[1] + '" text-anchor="middle" dominant-baseline="middle" font-size="10.5" fill="var(--c-text-2)">' + esc(a.l) + '</text>';
    });
    el.innerHTML = s + '</svg>';
  }

  /* 学习热力图：heatmap(el, weeks)  7 x weeks，数值 0-4 */
  function heatmap(el, weeks) {
    if (!el) return;
    weeks = weeks || 18;
    var data = [];
    var seed = 7;
    function rnd() { seed = (seed * 16807) % 2147483647; return seed / 2147483647; }
    for (var w = 0; w < weeks; w++) {
      for (var d = 0; d < 7; d++) {
        var recent = w > weeks - 3;
        var v = rnd();
        data.push(v < (recent ? 0.12 : 0.3) ? 0 : v < 0.5 ? 1 : v < 0.72 ? 2 : v < 0.9 ? 3 : 4);
      }
    }
    var cell = 11, gap = 3, step = cell + gap;
    var W = weeks * step + 4, H = 7 * step + 4;
    var colors = ['var(--c-bg-2)', 'var(--c-primary-soft)', '#b7b2f7', '#8d84f0', 'var(--c-primary)'];
    var s = '<svg width="' + W + '" height="' + H + '" viewBox="0 0 ' + W + ' ' + H + '">';
    data.forEach(function (v, i) {
      var x = 2 + Math.floor(i / 7) * step, y = 2 + (i % 7) * step;
      s += '<rect x="' + x + '" y="' + y + '" width="' + cell + '" height="' + cell + '" rx="3" fill="' + colors[v] + '"/>';
    });
    el.innerHTML = s + '</svg>';
  }

  /* 折线/面积图：line(el, points, opts{h,color,fill}) */
  function line(el, pts, opts) {
    if (!el) return;
    opts = opts || {};
    var h = opts.h || 150, w = el.clientWidth || 560;
    var max = Math.max.apply(null, pts) * 1.15 || 1;
    var min = Math.min.apply(null, pts) * 0.85;
    var X = function (i) { return 8 + i * (w - 16) / (pts.length - 1); };
    var Y = function (v) { return h - 8 - (v - min) / (max - min) * (h - 24); };
    var path = pts.map(function (v, i) { return (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(v).toFixed(1); }).join(' ');
    var area = path + ' L' + X(pts.length - 1) + ' ' + (h - 8) + ' L8 ' + (h - 8) + ' Z';
    var color = opts.color || 'var(--c-primary)';
    el.innerHTML =
      '<svg width="100%" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '">' +
        '<defs><linearGradient id="lg' + Math.random().toString(36).slice(2, 7) + '" x1="0" y1="0" x2="0" y2="1">' +
        '<stop offset="0" stop-color="' + color + '" stop-opacity=".18"/><stop offset="1" stop-color="' + color + '" stop-opacity="0"/></linearGradient></defs>' +
        '<path d="' + area + '" fill="' + color + '" opacity=".1"/>' +
        '<path d="' + path + '" fill="none" stroke="' + color + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>' +
        pts.map(function (v, i) { return '<circle cx="' + X(i) + '" cy="' + Y(v) + '" r="3" fill="var(--c-card)" stroke="' + color + '" stroke-width="2"><title>' + v + '</title></circle>'; }).join('') +
      '</svg>';
  }

  /* ---------- 启动 ---------- */
  document.addEventListener('DOMContentLoaded', function () {
    initTheme();
    renderShell();
    document.querySelectorAll('.mask').forEach(function (m) {
      m.addEventListener('click', function (e) { if (e.target === m) m.classList.remove('open'); });
    });
  });

  /* ---------- 导出 ---------- */
  window.WB = {
    svg: svg,
    toast: toast,
    openModal: openModal,
    closeModal: closeModal,
    toggleTheme: toggleTheme,
    ring: ring,
    bars: bars,
    radar: radar,
    heatmap: heatmap,
    line: line
  };
})();
