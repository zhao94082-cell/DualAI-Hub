'use strict'
const $ = id => document.getElementById(id)
const post = (op, data = {}) => chrome.webview.postMessage({ op, ...data })
const paths = {
  plus: 'M12 5v14M5 12h14', close: 'M6 6l12 12M18 6L6 18', down: 'M5 10l7 7 7-7M12 4v12', chev: 'M6 9l6 6 6-6',
  arrow: 'M12 20V4M5 11l7-7 7 7', check: 'M4 13l5 5L20 6', search: 'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5',
  folder: 'M2 7a2 2 0 0 1 2-2h5l2 2h9a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2ZM2 10h20',
  sliders: 'M3 7h5m6 0h7M3 17h9m6 0h3M8 7a3 3 0 1 0 6 0a3 3 0 1 0-6 0M12 17a3 3 0 1 0 6 0a3 3 0 1 0-6 0',
  export: 'M12 3v12m-5-5 5 5 5-5M4 15v4a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-4',
  clip: 'M20 11L11 20A6 6 0 0 1 3 12L13 2a4 4 0 1 1 6 6l-10 10a2 2 0 1 1-3-3l9-9',
  edit: 'M5 15 16 4l4 4-11 11-5 1zM14 6l4 4',
  codex: 'M8 6 2 12l6 6m8-12 6 6-6 6M14 4l-4 16',
  agy: 'M12 2C11 9 9 11 2 12c7 1 9 3 10 10 1-7 3-9 10-10-7-1-9-3-10-10Z',
  paper: 'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h5',
  split: 'M4 20v-3q0-4 4-4h8q4 0 4-4V4m-4 4 4-4 3 4M4 4v4q0 5 4 5m8 0q4 0 4 4v3m-4-4 4 4 3-4',
  user: 'M8 8a4 4 0 1 0 8 0a4 4 0 1 0-8 0M4 21v-2a8 6 0 0 1 16 0v2',
  copy: 'M9 9h12v12H9zM15 6V3H3v12h3', pause: 'M8 5v14m8-14v14', play: 'M6 4l13 8-13 8z', stop: 'M5 5h14v14H5Z',
  shield: 'M12 3l7 3v5c0 5-3.2 8.5-7 10-3.8-1.5-7-5-7-10V6l7-3Z',
  plug: 'M9 3v5m6-5v5M7 8h10v3a5 5 0 0 1-10 0V8Zm5 8v5',
  brain: 'M9 4a3 3 0 0 0-3 3v1a3 3 0 0 0 0 6v1a3 3 0 0 0 3 3h1V4H9Zm6 0h-1v14h1a3 3 0 0 0 3-3v-1a3 3 0 0 0 0-6V7a3 3 0 0 0-3-3Z',
  history: 'M3 12a9 9 0 1 0 3-6.7L3 8m0-5v5h5m4-1v5l3 2',
  chat: 'M4 4h16v13h-9l-5 4v-4H4zM8 9h8m-8 4h5',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  trash: 'M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2m2 0v14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2V6h12ZM10 11v6M14 11v6'
}
const svg = k => '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="' + (paths[k] || paths.paper) + '"/></svg>'
const logo = '<svg viewBox="0 0 50 50"><rect x="1" y="1" width="48" height="48" rx="13" fill="#103d38"/><path fill="#9cead3" d="M17 11h7a8 8 0 0 1 0 16h-6l-7 6v-9a8 8 0 0 1 6-13"/><path stroke="#103d38" stroke-width="2" fill="#e4f9af" d="M28 20h6a8 8 0 0 1 7 12v10l-7-5h-6a8.5 8.5 0 0 1 0-17"/><g fill="#103d38"><circle cx="26" cy="29" r="1.2"/><circle cx="31" cy="29" r="1.2"/><circle cx="36" cy="29" r="1.2"/></g></svg>'
$('mark').innerHTML = logo
document.querySelectorAll('[data-i]').forEach(b => b.insertAdjacentHTML('afterbegin', svg(b.dataset.i)))
document.querySelectorAll('[data-icon]').forEach(b => b.innerHTML = svg(b.dataset.icon))

const esc = t => String(t ?? '').replace(/[&<>"']/g, x => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[x]))
const modes = {
  E: ['自由群聊', '三方自由讨论，支持 @点名、并行执行、分别派发不同任务'],
  A: ['Codex 主导', 'Codex 规划执行与写入 → 反重力独立审查 → Codex 修订定稿'],
  B: ['反重力主导', '反重力规划执行与写入 → Codex 独立审查 → 反重力修订定稿'],
  C: ['独立讨论', '背靠背并行独立提案 → 交叉质疑核查 → 保留共识与分歧'],
  D: ['智能分工', '基于任务理解动态路由 A/B/C，或拆分为互补并行子任务']
}
const permModeNames = { chat: '仅聊天', project_rw: '项目读写', autonomous: '自主工作', custom: '自定义权限' }
const permModeDescs = {
  chat: '禁止修改文件和执行外部操作，通过空目录隔离项目',
  project_rw: '允许读写授权项目内文件；禁止终端命令与目录外访问',
  autonomous: '项目内可读写、运行代码与调用工具，审批取决于客户端',
  custom: '由你逐项设置 18 项权限（自动允许 / 每次询问 / 禁止）'
}
const av = w => w === 'Codex' ? '<span class="av co">' + svg('codex') + '</span>' : w === 'Antigravity' ? '<span class="av ag">' + svg('agy') + '</span>' : '<span class="av user">' + svg('user') + '</span>'
const speaker = w => w === 'user' ? '我' : w === 'Antigravity' ? '反重力' : w

const dlg = $('dialog'), permDlg = $('permDialog'), log = $('log'), draft = $('draft'), scr = $('scroll')
let state = null, opts = {}, libs = {}, matches = null, session = '', files = [], pending = false
let toastTimer, notifyOnce = false, queryTimer, refreshing = false, splitMode = false
let liveWorkers = {}, permQueue = [], currentPermReq = null, capsReport = null
let batchMode = false, selectedIds = new Set(), openMenuId = ''

function toast(s, long = false) {
  clearTimeout(toastTimer)
  $('toast').textContent = s
  $('toast').hidden = false
  toastTimer = setTimeout(() => $('toast').hidden = true, long ? 6500 : 3200)
}
function modal(title, html, cls = '') {
  dlg.className = cls
  dlg.innerHTML = '<div class="dialogHead"><h2>' + esc(title) + '</h2><button aria-label="关闭" id="dlgClose">' + svg('close') + '</button></div>' + html
  $('dlgClose').onclick = () => dlg.close()
  if (!dlg.open) dlg.showModal()
}
dlg.onclick = e => { if (e.target === dlg) { const r = dlg.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dlg.close() } }

function fmt(t) {
  return String(t || '').split('```').map((s, i) => i % 2
    ? '<pre>' + esc(s.replace(/^[\w-]*\n/, '')) + '</pre>'
    : esc(s).replace(/^#{1,4} (.+)$/gm, '<span class="heading">$1</span>').replace(/\*\*([^*\n]{1,800})\*\*/g, '<strong>$1</strong>').replace(/`([^`\n]+)`/g, '<code>$1</code>')
  ).join('')
}

function modelLabel(id) {
  if (!id) return '跟随 Codex 默认'
  return (libs.names?.[id] || id).replace(/\s+\((Low|Medium|High|XHigh)\)$/i, ' · $1')
}

function effectiveModeBadge() {
  const p = state?.chat?.permissions
  if (!p) return '仅聊天'
  if (p.unified && p.mode === 'custom' && p.rules?.file_read === 'deny') return '仅聊天'
  if (p.unified) return permModeNames[p.mode] || '仅聊天'
  return '独立配置'
}

// ── Mode Picker ──
function chooseMode() {
  modal('选择协作模式', Object.entries(modes).map(([k, [title, desc]]) =>
    '<button data-mode="' + k + '" class="choice ' + (opts.mode === k ? 'checked' : '') + '"><span class="badge">' + k + '</span><span class="stack"><b>' + title + '</b><span class="small">' + desc + '</span></span>' + (opts.mode === k ? svg('check') : '') + '</button>'
  ).join('') + '<p>切换将在下一次发送时生效。双方均保留各自原生持久会话上下文。</p>')
  dlg.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => {
    opts.mode = b.dataset.mode
    if (opts.mode !== 'E') splitMode = false
    dlg.close(); controls()
    if (!state.chat.messages.length) welcome()
    draft.focus()
  })
}

// ── Permission Management Panel (4 modes + 18 items + unified/split) ──
function openPermissionsModal() {
  if (!state) return
  const pc = JSON.parse(JSON.stringify(state.chat.permissions))
  const items = state.permissionItems || []
  const busy = state.active || state.chat.pending.length > 0
  let editScope = pc.unified ? 'unified' : 'codex'

  function getTarget() {
    if (pc.unified) return pc
    return pc[editScope]
  }
  function preset(m) {
    const out = {}
    for (const it of items) out[it.id] = 'deny'
    if (m === 'project_rw') {
      Object.assign(out, { file_read: 'allow', file_create: 'allow', file_modify: 'allow', file_delete: 'ask', file_move: 'ask', outside_dir: 'deny', skills_invoke: 'allow' })
    } else if (m === 'autonomous' || m === 'custom') {
      Object.assign(out, { file_read: 'allow', file_create: 'allow', file_modify: 'allow', file_delete: 'ask', file_move: 'allow', outside_dir: 'ask', shell_exec: 'allow', runtime_exec: 'allow', install_deps: 'ask', web_search: 'allow', web_download: 'ask', browser_ops: 'ask', skills_invoke: 'allow', mcp_invoke: 'allow', subagent_invoke: 'allow', git_ops: 'allow', system_settings: 'ask', clipboard_apps: 'ask' })
    }
    return out
  }

  function renderBody() {
    const tgt = getTarget()
    const supTag = s => s === 'native' ? '<span class="tag green">原生控制</span>' : s === 'guarded' ? '<span class="tag blue">命令拦截</span>' : '<span class="tag warn">部分受限</span>'
    const groups = [...new Set(items.map(x => x.group))]
    const rows = groups.map(g =>
      '<tr><th colspan="4">' + esc(g) + '</th></tr>' +
      items.filter(x => x.group === g).map(it => {
        const val = tgt.rules[it.id] || 'ask'
        const dis = tgt.mode !== 'custom' ? 'disabled' : ''
        return '<tr><td><b>' + esc(it.label) + '</b><div class="small">' + esc(it.note) + '</div></td>' +
          '<td>' + supTag(it.codexSupport) + '</td><td>' + supTag(it.agySupport) + '</td>' +
          '<td><select data-pid="' + it.id + '" ' + dis + '>' +
          '<option value="allow"' + (val === 'allow' ? ' selected' : '') + '>自动允许</option>' +
          '<option value="ask"' + (val === 'ask' ? ' selected' : '') + '>每次询问</option>' +
          '<option value="deny"' + (val === 'deny' ? ' selected' : '') + '>禁止</option></select></td></tr>'
      }).join('')
    ).join('')

    const html = `
      <div class="row spread wrap" style="margin-bottom:8px">
        <div class="tabBar" style="margin:0">
          <button id="scopeUnified" class="${pc.unified ? 'on' : ''}">统一配置双 AI</button>
          <button id="scopeSplit" class="${!pc.unified ? 'on' : ''}">分别配置 Codex / 反重力</button>
        </div>
        ${!pc.unified ? `<div class="tabBar" style="margin:0">
          <button id="tabCodex" class="${editScope === 'codex' ? 'on' : ''}">Codex 权限</button>
          <button id="tabAgy" class="${editScope === 'agy' ? 'on' : ''}">反重力权限</button>
        </div>` : ''}
      </div>
      <div class="permModes">
        ${['chat', 'project_rw', 'autonomous', 'custom'].map(m =>
          `<button class="permModeBtn ${tgt.mode === m ? 'on' : ''}" data-pmode="${m}"><b>${permModeNames[m]}</b><small>${permModeDescs[m]}</small></button>`
        ).join('')}
      </div>
      <div style="border:1px solid var(--line);border-radius:11px;padding:10px 12px;background:#f8fbf9;margin:10px 0">
        <div class="row spread wrap">
          <div class="stack grow"><b>授权项目工作目录</b><span class="small" style="white-space:normal;overflow-wrap:anywhere">${esc(state.chat.project)}</span></div>
          <div class="row">
            <button id="chooseFolder" class="border" ${busy ? 'disabled' : ''}>更换目录</button>
            <button id="resetFolder" class="border" ${busy ? 'disabled' : ''}>默认目录</button>
            <button id="seeFolder" class="border">打开</button>
            <button id="seeBackup" class="border">查看备份</button>
          </div>
        </div>
      </div>
      <div style="max-height:36vh;overflow:auto;border:1px solid var(--line);border-radius:10px">
        <table class="permTable"><thead><tr><th>权限项目（共 18 项）</th><th>Codex 支持</th><th>反重力支持</th><th>策略</th></tr></thead><tbody>${rows}</tbody></table>
      </div>
      <p>自定义权限中，禁止读取文件时该客户端按仅聊天运行。读取设为询问时，将先请求工作目录快照授权。协作中心只能审批客户端转交的请求。请使用测试目录并另做备份。更改权限将重建客户端会话，保留本地对话。</p>
      <div class="row spread" style="margin-top:12px">
        <label class="row" style="margin:0;cursor:pointer"><input type="checkbox" id="permAsDefault" style="width:auto"> 设为后续新对话默认权限</label>
        <button id="savePermBtn" class="primary" ${state.active ? "disabled" : ""}>${state.active ? "请先停止任务" : "保存并生效"}</button>
      </div>`
    modal('权限管理（双 AI 2.0）', html, 'xwide')

    $('scopeUnified').onclick = () => { pc.unified = true; editScope = 'unified'; renderBody() }
    $('scopeSplit').onclick = () => { pc.unified = false; editScope = 'codex'; renderBody() }
    if ($('tabCodex')) $('tabCodex').onclick = () => { editScope = 'codex'; renderBody() }
    if ($('tabAgy')) $('tabAgy').onclick = () => { editScope = 'agy'; renderBody() }
    dlg.querySelectorAll('[data-pmode]').forEach(b => b.onclick = () => {
      const m = b.dataset.pmode
      tgt.mode = m
      if (m !== 'custom') tgt.rules = preset(m)
      renderBody()
    })
    dlg.querySelectorAll('select[data-pid]').forEach(sel => sel.onchange = () => {
      tgt.rules[sel.dataset.pid] = sel.value
    })
    $('chooseFolder').onclick = () => { dlg.close(); post('project') }
    $('resetFolder').onclick = () => { dlg.close(); post('defaultProject') }
    $('seeFolder').onclick = () => post('openProject')
    $('seeBackup').onclick = () => post('openBackup')
    $('savePermBtn').onclick = () => {
      post('savePermissions', { permissions: pc, asDefault: $('permAsDefault').checked })
      dlg.close()
    }
  }
  renderBody()
}

// ── Interactive Authorization Popup (High-Impact Operations) ──
function showNextPermPrompt() {
  if (currentPermReq || !permQueue.length) return
  currentPermReq = permQueue.shift()
  const r = currentPermReq
  const pathsHtml = (r.paths && r.paths.length) ? r.paths.map(p => '<div>' + esc(p) + '</div>').join('') : '<span class="small">（未指定特定路径）</span>'
  permDlg.innerHTML = `
    <div class="dialogHead"><h2>需要你的操作授权</h2><span class="tag ${r.highImpact ? 'red' : 'warn'}">${r.highImpact ? '高影响操作' : '权限确认'}</span></div>
    <div class="permBanner">${av(r.who)}<span><b>${esc(speaker(r.who))}</b> 请求执行：${esc(r.title)}</span></div>
    <div class="permField"><label>对应权限类别</label><div class="row wrap">${(r.permLabels || []).map(l => '<span class="tag blue">' + esc(l) + '</span>').join('')}</div></div>
    <div class="permField"><label>操作目的</label><div>${esc(r.purpose)}</div></div>
    <div class="permField"><label>可能产生的影响</label><div style="color:var(--warn);font-weight:500">${esc(r.impact)}</div></div>
    <div class="permField"><label>涉及文件路径</label><div style="font-family:Consolas,monospace;font-size:12px;background:#f5f8f6;padding:7px 9px;border-radius:8px;overflow-wrap:anywhere">${pathsHtml}</div></div>
    ${r.command ? `<div class="permField"><label>即将执行的命令</label><div class="permCode">${esc(r.command)}</div></div>` : ''}
    <div class="permActions">
      <button id="permOnce" class="primary">允许一次</button>
      <button id="permSession" class="border" style="border-color:var(--green);color:var(--green);font-weight:600">本次会话允许</button>
      <button id="permDeny" class="danger">拒绝</button>
    </div>`
  const reply = dec => {
    const id = r.id
    currentPermReq = null
    permDlg.close()
    post('permissionReply', { id, decision: dec })
    setTimeout(showNextPermPrompt, 50)
  }
  $('permOnce').onclick = () => reply('allow_once')
  $('permSession').onclick = () => reply('allow_session')
  $('permDeny').onclick = () => reply('deny')
  permDlg.oncancel = e => { e.preventDefault(); reply('deny') }
  if (!permDlg.open) permDlg.showModal()
}

// ── Capabilities & Tools Panel ──
function openCapabilitiesModal() {
  modal('能力与工具生态（实时检测）', '<div id="capsBody"><p>正在实时探测 Codex App Server、Antigravity ACP、Skills、MCP 与本地工具链…</p></div>', 'xwide')
  if (capsReport) renderCapsReport(capsReport)
  post('getCapabilities')
}
function renderCapsReport(rep) {
  const el = $('capsBody')
  if (!el) return
  if (rep.error) { el.innerHTML = '<p style="color:var(--red)">探测失败：' + esc(rep.error) + '</p>'; return }
  const c = rep.codex || {}, a = rep.agy || {}
  const chips = (arr, fn) => arr.length ? '<div class="capList">' + arr.map(fn).join('') + '</div>' : '<div class="small">暂无</div>'
  el.innerHTML = `
    <div class="row spread"><span class="small">更新时间：${esc(rep.updated || '')}</span><button id="recheckCaps" class="border">重新检测</button></div>
    <div class="capGrid">
      <div class="capCard">
        <h3>${av('Codex')} Codex <span class="tag ${c.connected ? 'green' : 'red'}">${c.connected ? 'App Server 已连接' : '未连接'}</span></h3>
        <div class="small">路径：${esc(c.exe || '未找到')}</div>
        <div class="small">Windows 沙箱：${esc(c.sandbox?.status || '未知')}</div>
        <p><b>原生工具</b></p>${chips(c.nativeTools || [], t => '<span class="tag">' + esc(t) + '</span>')}
        <p><b>已加载 Skills（${(c.skills || []).length}）</b></p>${chips((c.skills || []).slice(0, 24), s => '<span class="tag green" title="' + esc(s.desc || '') + '">' + esc(s.name) + '</span>')}
        <p><b>MCP 服务（${(c.mcpServers || []).length}）</b></p>${chips(c.mcpServers || [], m => '<span class="tag blue">' + esc(m.name) + ' · ' + esc(m.status) + '</span>')}
        <p><b>官方插件（${(c.plugins || []).length}）</b></p>${chips(c.plugins || [], p => '<span class="tag">' + esc(p.name) + (p.enabled ? ' ✓' : '') + '</span>')}
      </div>
      <div class="capCard">
        <h3>${av('Antigravity')} 反重力 (Antigravity) <span class="tag ${a.connected ? 'green' : 'red'}">${a.connected ? 'ACP 已连接' : '未连接'}</span></h3>
        <div class="small">路径：${esc(a.exe || '未找到')}</div>
        <div class="small">本地数据目录：${esc(a.dataDir || '')}</div>
        <div class="small">原生多模态：图片 ${a.promptCapabilities?.image ? '✓' : '✗'} · 音频 ${a.promptCapabilities?.audio ? '✓' : '✗'}</div>
        <p><b>原生工具</b></p>${chips(a.nativeTools || [], t => '<span class="tag">' + esc(t) + '</span>')}
        <p><b>可用 Skills（${(a.skills || []).length}，跨端自动同步已关闭）</b></p>${chips((a.skills || []).slice(0, 24), s => '<span class="tag blue">' + esc(s.name) + '</span>')}
        <p><b>ACP 执行模式</b></p>${chips(a.modes || [], m => '<span class="tag">' + esc(m.name || m.id) + '</span>')}
      </div>
    </div>
    <p><b>与两个独立客户端的已知差异及授权说明（如实标注）</b></p>
    <div style="display:grid;gap:6px;margin-top:6px">
      ${(rep.differences || []).map(d => '<div class="verRow"><div><b>' + esc(d.item) + '</b><div class="small">' + esc(d.detail) + '</div></div><span class="tag warn">' + esc(d.status) + '</span></div>').join('')}
    </div>`
  if ($('recheckCaps')) $('recheckCaps').onclick = () => { el.innerHTML = '<p>正在重新探测…</p>'; post('getCapabilities') }
}

// ── Model, Reasoning Effort & Timeout Panel ──
function clientStatus(side, index) {
  if (side === 'codex' && libs.codexAccount === false) return '<span class="tag warn">未检测到登录账号</span>'
  if (libs.live?.[side]) return '<span class="tag green">已获取模型列表</span>'
  if (!libs.available?.[index]) return '<span class="tag red">未找到客户端</span>'
  if (libs.refreshed) return '<span class="tag warn">刷新失败，请检查登录与网络</span>'
  return '<span class="tag">已检测到客户端，待刷新</span>'
}

function openModelsModal() {
  if (!state) return
  const coModels = libs.codex || []
  const agModels = libs.agy || []
  const curCo = opts.codex || ''
  const curCoEff = opts.codexEffort || 'high'
  const curAg = opts.agy || ''
  const curAgTh = opts.agyThought || 'high'
  const curTimeout = Number(opts.timeoutSeconds ?? 0)
  const agThoughts = libs.agyThoughts || ['low', 'medium', 'high', 'xhigh']

  const html = `
    <div class="stack" style="gap:12px">
      <p class="small">刷新会连接本机客户端，列表可能来自缓存。请用非敏感示例验证推理权限。反重力使用独立用户目录。</p>
      <div class="capCard">
        <div class="row spread"><label class="row" style="margin:0;font-weight:600">${av('Codex')} Codex 模型与推理强度</label><span class="small">${clientStatus('codex', 0)} · ${coModels.length} 项</span></div>
        <select id="mcodex" style="margin-top:8px">
          <option value="">跟随 Codex 默认模型</option>
          ${coModels.map(m => '<option value="' + esc(m) + '"' + (m === curCo ? ' selected' : '') + '>' + esc(modelLabel(m)) + '</option>').join('')}
          ${curCo && !coModels.includes(curCo) ? '<option value="' + esc(curCo) + '" selected>' + esc(curCo) + '</option>' : ''}
        </select>
        <div class="row" style="margin-top:8px"><span class="small" style="min-width:74px">推理强度：</span><select id="mcodexEff"></select></div>
      </div>
      <div class="capCard">
        <div class="row spread"><label class="row" style="margin:0;font-weight:600">${av('Antigravity')} 反重力 (Antigravity) 模型与思考等级</label><span class="small">${clientStatus('agy', 1)} · ${agModels.length} 项</span></div>
        <select id="magy" style="margin-top:8px"><option value="">跟随 Antigravity 默认</option>
          ${agModels.map(m => '<option value="' + esc(m) + '"' + (m === curAg ? ' selected' : '') + '>' + esc(modelLabel(m)) + '</option>').join('')}
          ${curAg && !agModels.includes(curAg) ? '<option value="' + esc(curAg) + '" selected>' + esc(curAg) + '</option>' : ''}
        </select>
        <div class="row" style="margin-top:8px"><span class="small" style="min-width:74px">思考等级：</span>
          <select id="magyTh">
            <option value="default"${curAgTh === 'default' ? ' selected' : ''}>跟随模型默认</option>
            ${agThoughts.map(t => '<option value="' + esc(t) + '"' + (t === curAgTh ? ' selected' : '') + '>' + esc(t) + '</option>').join('')}
          </select>
        </div>
      </div>
      <div class="capCard">
        <label style="font-weight:600;margin:0 0 6px;display:block">单次任务时限（解决旧版 5 分钟超时限制）</label>
        <select id="mtimeout">
          <option value="0"${curTimeout === 0 ? ' selected' : ''}>不设置应用层固定超时（推荐，适合长任务）</option>
          <option value="300"${curTimeout === 300 ? ' selected' : ''}>5 分钟</option>
          <option value="1800"${curTimeout === 1800 ? ' selected' : ''}>30 分钟</option>
          <option value="3600"${curTimeout === 3600 ? ' selected' : ''}>1 小时</option>
          <option value="10800"${curTimeout === 10800 ? ' selected' : ''}>3 小时</option>
        </select>
      </div>
      <div class="row spread">
        <button id="refreshModels"  class="border">${refreshing ? '正在刷新…' : '刷新模型列表'}</button>
        <button id="saveModelsBtn" class="primary">保存设置</button>
      </div>
    </div>`
  modal('模型、推理强度与任务时限', html, 'wide')

  function fillCodexEfforts() {
    const mid = $('mcodex').value || coModels[0] || ''
    const effs = (libs.codexEfforts && libs.codexEfforts[mid]) || ['low', 'medium', 'high', 'xhigh']
    $('mcodexEff').innerHTML = '<option value="default">默认</option>' + effs.map(e => '<option value="' + esc(e) + '"' + (e === curCoEff ? ' selected' : '') + '>' + esc(e) + '</option>').join('')
  }
  fillCodexEfforts()
  $('mcodex').onchange = fillCodexEfforts
  $('refreshModels').onclick = () => { if (refreshing) return; refreshing = true; $('refreshModels').textContent = '正在刷新…'; $('refreshModels').disabled = true; post('refreshModels') }
  $('saveModelsBtn').onclick = () => {
    const st = {
      codexModel: $('mcodex').value,
      codexEffort: $('mcodexEff').value,
      agyModel: $('magy').value,
      agyThought: $('magyTh').value,
      timeoutSeconds: Number($('mtimeout').value)
    }
    opts.codex = st.codexModel; opts.codexEffort = st.codexEffort
    opts.agy = st.agyModel; opts.agyThought = st.agyThought
    opts.timeoutSeconds = st.timeoutSeconds
    post('saveSettings', { settings: st })
    dlg.close()
  }
}

// ── Shared Research Memory & Compaction Panel ──
function openMemoryModal() {
  if (!state) return
  const mem = state.chat.sharedMemory || ''
  const sum = state.chat.summary || ''
  modal('研究背景、工作偏好与上下文记忆', `
    <p>填写你的研究领域、代码规范、写作风格或常用偏好，两位 AI 都会在协作时共享并遵循。</p>
    <textarea id="memInput" rows="6" placeholder="例如：我在做定量金融与医疗政策实证研究，Python 默认用 UTF-8 与 pandas，中文论文要求学术严谨且避免 AI 套话…">${esc(mem)}</textarea>
    <div class="row spread" style="margin-top:8px">
      <label class="row" style="margin:0"><input type="checkbox" id="memDefault" checked style="width:auto"> 同时设为新对话默认背景</label>
      <button id="saveMemBtn" class="primary">保存记忆</button>
    </div>
    <hr style="border:0;border-top:1px solid var(--line);margin:14px 0">
    <div class="row spread">
      <div><b>长对话上下文压缩</b><div class="small">整理早期需求与产出清单，并触发 Codex 原生压缩，避免长会话截断丢要求。</div></div>
      <button id="compactNowBtn" class="border" ${state.active ? 'disabled' : ''}>立即压缩上下文</button>
    </div>
    ${sum ? '<pre style="margin-top:8px;max-height:140px;overflow:auto;background:#f5f8f6;padding:8px;border-radius:8px;font-size:12px;white-space:pre-wrap">' + esc(sum) + '</pre>' : ''}
  `, 'wide')
  $('saveMemBtn').onclick = () => { post('saveMemory', { memory: $('memInput').value, asDefault: $('memDefault').checked }); dlg.close() }
  $('compactNowBtn').onclick = () => { post('compact'); dlg.close() }
}

// ── Diff Viewer & File Versions Restore ──
function openDiffModal(change) {
  const lines = String(change.diff || '（二进制文件或无文本差异预览；请查看版本记录）').split('\n').map(l => {
    if (l.startsWith('+++') || l.startsWith('---') || l.startsWith('@@')) return '<span class="diffHunk">' + esc(l) + '</span>'
    if (l.startsWith('+')) return '<span class="diffAdd">' + esc(l) + '</span>'
    if (l.startsWith('-')) return '<span class="diffDel">' + esc(l) + '</span>'
    return esc(l)
  }).join('\n')
  modal('文件变更差异 · ' + (change.rel || change.path), `
    <div class="row spread wrap" style="margin-bottom:8px">
      <span class="small" style="overflow-wrap:anywhere">${esc(change.path)}</span>
      <div class="row">
        <button id="diffLocate" class="border">定位文件</button>
        <button id="diffOpen" class="border">打开文件</button>
        ${change.beforeSha ? '<button id="diffRestore" class="danger">恢复至修改前版本</button>' : ''}
      </div>
    </div>
    <div class="diffPre">${lines}</div>`, 'xwide')
  $('diffLocate').onclick = () => post('locate', { path: change.path })
  $('diffOpen').onclick = () => post('openFile', { path: change.path })
  if ($('diffRestore')) {
    $('diffRestore').onclick = () => {
      if (!confirm('确认将文件恢复至修改前版本吗？\n' + change.path + '\n（恢复前系统会自动备份当前文件，确保可撤销）')) return
      post('restoreVersion', { path: change.path, sha: change.beforeSha, expectedCurrentSha: change.afterSha || '' })
      dlg.close()
    }
  }
}

function openVersionsModal(filePath = '') {
  modal(filePath ? '文件历史版本' : '项目文件历史版本记录', '<div id="verBody"><p>正在加载版本记录…</p></div>', 'xwide')
  post('listVersions', { path: filePath || null })
}
function renderVersionsList(pathStr, list) {
  const el = $('verBody')
  if (!el) return
  if (!list.length) { el.innerHTML = '<p>暂无历史版本记录。AI 修改项目文件后会自动生成内容寻址备份。</p>'; return }
  el.innerHTML = list.map((v, idx) => `
    <div class="verRow">
      <div class="stack grow">
        <div><span class="tag ${v.type === '新建' ? 'green' : v.type === '删除' ? 'red' : 'blue'}">${esc(v.type)}</span> <b>${esc(v.rel || v.path)}</b></div>
        <div class="small">${esc(v.who)} · ${esc((v.time || '').replace('T', ' ').slice(0, 19))} · ${esc(v.path)}</div>
      </div>
      <div class="row">
        <button class="border" data-vopen="${idx}">打开</button>
        ${typeof v.currentSha === 'string' && v.beforeSha ? '<button class="border" data-vrest-before="' + idx + '">恢复改前</button>' : ''}
        ${typeof v.currentSha === 'string' && v.afterSha ? '<button class="border" data-vrest-after="' + idx + '">恢复此版</button>' : ''}
      </div>
    </div>`).join('')
  el.querySelectorAll('[data-vopen]').forEach(b => b.onclick = () => post('openFile', { path: list[+b.dataset.vopen].path }))
  el.querySelectorAll('[data-vrest-before]').forEach(b => b.onclick = () => {
    const v = list[+b.dataset.vrestBefore]
    if (confirm('确认恢复至修改前版本？\n' + v.path)) { post('restoreVersion', { path: v.path, sha: v.beforeSha, expectedCurrentSha: v.currentSha }); dlg.close() }
  })
  el.querySelectorAll('[data-vrest-after]').forEach(b => b.onclick = () => {
    const v = list[+b.dataset.vrestAfter]
    if (confirm('确认恢复至此历史版本？\n' + v.path)) { post('restoreVersion', { path: v.path, sha: v.afterSha, expectedCurrentSha: v.currentSha }); dlg.close() }
  })
}

// ── Rendering Messages, Tools & Live Workers ──
function renderToolsBox(tools, openByDefault = false) {
  if (!tools || !tools.length) return ''
  return '<details class="toolBox"' + (openByDefault ? ' open' : '') + '><summary>工作过程与工具调用（' + tools.length + ' 项）</summary><div class="toolList">' +
    tools.map(t => {
      const stTag = t.status === 'completed' ? '<span class="tag green">已完成</span>' : t.status === 'failed' ? '<span class="tag red">失败</span>' : t.status === 'waiting' ? '<span class="tag warn">等待授权</span>' : '<span class="tag blue">执行中</span>'
      return '<div class="toolRow"><div class="row spread"><b>' + esc(t.title || t.name) + '</b>' + stTag + '</div>' +
        (t.command ? '<pre>$ ' + esc(t.command) + '</pre>' : '') +
        (t.paths?.length ? '<div class="small" style="margin-top:3px">路径：' + t.paths.map(esc).join('、') + '</div>' : '') +
        (t.output ? '<pre>' + esc(t.output.slice(-1500)) + '</pre>' : '') + '</div>'
    }).join('') + '</div></details>'
}

function renderFileCards(m, i, offset = 0) {
  if (!m.changes?.length) return ''
  const renderOne = (c, j) => `
    <div class="fileCard">
      ${svg('paper')}
      <div class="fileMeta">
        <b class="cut">${esc(c.rel || c.path.split(/[\\/]/).at(-1))}</b>
        <small class="cut" title="${esc(c.path)}">${esc(c.path)}</small>
      </div>
      <span class="tag ${c.type === '新建' ? 'green' : c.type === '删除' ? 'red' : 'blue'}">${esc(c.type)}${c.backup ? ' · 已备份' : ''}</span>
      <div class="fileBtns">
        <button data-diff="${i},${j}">差异</button>
        <button data-locate="${i},${j}">定位</button>
        <button data-open="${i},${j}">打开</button>
        <button data-hist="${i},${j}">历史</button>
      </div>
    </div>`
  const end = Math.min(offset + 12, m.changes.length)
  const cards = m.changes.slice(offset, end).map((c, k) => renderOne(c, offset + k)).join('')
  const nav = m.changes.length > 12 ? `
    <div class="row">
      <button class="border" data-page="${i},${offset - 12}" ${offset === 0 ? 'disabled' : ''}>上一页</button>
      <span class="small">文件变更 ${offset + 1}–${end} / ${m.changes.length}</span>
      <button class="border" data-page="${i},${end}" ${end === m.changes.length ? 'disabled' : ''}>下一页</button>
    </div>` : ''
  return '<div class="changeList">' + cards + nav + '</div>'
}

function renderMessage(m, i) {
  if (m.who === 'note') return '<div class="note">' + esc(m.text) + '</div>'
  const me = m.who === 'user'
  const tm = new Date(m.time).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  const protoTag = m.protocol ? '<span class="tag">' + esc(m.protocol === 'codex-app-server' ? 'App Server' : m.protocol === 'agy-acp' ? 'ACP' : 'CLI 回退') + '</span>' : ''
  return '<article class="msg ' + (me ? 'me' : '') + '">' + av(m.who) + '<div class="grow">' +
    '<div class="meta"><b title="' + esc(m.model || '') + '">' + esc(speaker(m.who)) + '</b><span>' + esc(m.tag || '') + '</span>' + protoTag + '<time>' + tm + '</time><button class="copy" title="复制原文" data-copy="' + i + '">' + svg('copy') + '</button></div>' +
    (m.files?.length ? '<div class="small" style="margin-bottom:5px">' + svg('clip') + ' ' + m.files.map(esc).join('、') + '</div>' : '') +
    renderToolsBox(m.tools, false) +
    '<div class="content">' + (me ? esc(m.text) : fmt(m.text)) + '</div>' +
    renderFileCards(m, i) + '</div></article>'
}

function renderLiveWorkers() {
  let host = $('liveHost')
  const names = Object.keys(liveWorkers)
  if (!names.length) { if (host) host.remove(); return }
  if (!host) { host = document.createElement('div'); host.id = 'liveHost'; log.appendChild(host) }
  host.className = 'liveGrid' + (names.length > 1 ? ' dual' : '')
  host.innerHTML = names.map(who => {
    const w = liveWorkers[who]
    const sec = Math.max(0, Math.floor((Date.now() / 1000) - (w.started || Date.now() / 1000)))
    const planHtml = (w.plan && w.plan.length) ? '<div class="planBox">' + w.plan.map(p => '<div>' + (p.status === 'completed' ? '☑ ' : p.status === 'in_progress' ? '▶ ' : '☐ ') + esc(p.step) + '</div>').join('') + '</div>' : ''
    return `<div class="workerCard ${who === 'Antigravity' ? 'agCard' : ''}">
      <div class="row spread">
        <div class="row">${av(who)}<div class="stack"><b>${esc(speaker(who))} <span class="small">${esc(w.tag || '')}</span></b><span class="workerStatus"><span class="pulseDot"></span>${esc(w.status || '正在工作')} · ${sec}s</span></div></div>
        <button class="danger" style="padding:4px 8px;font-size:11.5px" data-stop-one="${esc(who)}">仅停止${esc(speaker(who))}</button>
      </div>
      ${planHtml}
      ${renderToolsBox(w.tools, true)}
      <div class="content">${w.stream ? fmt(w.stream) : '<span class="small">等待模型流式输出…</span>'}</div>
    </div>`
  }).join('')
  host.querySelectorAll('[data-stop-one]').forEach(b => b.onclick = () => post('stopOne', { who: b.dataset.stopOne }))
}

const prompts = [
  ['split', '比较两种计费方案', '双方独立计算，再核对临界点', '甲方案每月固定 100 元，乙方案每次 3 元。每月使用 20 到 50 次。请独立计算临界点，再核对对方是否考虑了整数次数和用量波动。', 'C'],
  ['paper', '审查一段论证', '反重力起草，Codex 复核证据', '一项调查只访问了 20 名活跃用户，其中 16 人满意。请评估“所有用户的满意率是 80%”这一结论，并给出准确表述。', 'B'],
  ['codex', '设计代码测试', 'Codex 设计用例，反重力查漏', '函数输入整数分数，0 到 100 为有效范围，60 分及以上及格。请用文字设计边界测试并复核遗漏，仅在对话中回答。', 'A']
]
function welcome() {
  scr.className = 'blank'
  const ready = libs.live?.codex && libs.live?.agy && libs.codexAccount !== false
  log.innerHTML = `<div class="welcome">
    <div class="portrait">${av('Codex')}${av('Antigravity')}</div>
    <h1>让两个 AI 互相审查</h1>
    <p class="subtitle">先各自提出方案，再交换意见。你可以跟进每一步，也可以随时打断。</p>
    <div class="startRow">
      <span>${ready ? '已获取双方模型列表' : '首次使用，请先检查两个客户端'}</span>
      <button id="setupModels" class="border">${svg('sliders')} 模型与推理</button>
    </div>
    <div class="suggest">${prompts.map(([i, h, s, , mode], n) =>
      '<button data-template="' + n + '"><span class="row">' + svg(i) + '<span class="small">' + mode + ' · ' + modes[mode][0] + '</span></span><b>' + h + '</b><small>' + s + '</small></button>').join('')}</div>
    <p class="hint">点击示例只会填入草稿并切换模式。发送后可能消耗双方额度，C 模式通常调用 6 次。</p>
  </div>`
  $('setupModels').onclick = openModelsModal
}

function visibleHistory() {
  if (!state) return []
  return state.history.filter(h => !matches || matches.includes(h.id))
}

function closeItemMenu() {
  openMenuId = ''
  const menu = $('itemMenu')
  if (menu) menu.hidden = true
  document.querySelectorAll('.histItem.menuOpen').forEach(el => el.classList.remove('menuOpen'))
}

function updateBatchBar() {
  const list = visibleHistory()
  const hasFilter = matches !== null && $('query').value.trim() !== ''
  const validAllIds = new Set((state?.history || []).map(h => h.id))
  for (const id of [...selectedIds]) {
    if (!validAllIds.has(id)) selectedIds.delete(id)
  }
  const visIds = list.map(h => h.id)
  const visSelectedCount = visIds.filter(id => selectedIds.has(id)).length
  const totalSelected = selectedIds.size
  const allVisSelected = visIds.length > 0 && visSelectedCount === visIds.length

  $('batchBtn').disabled = !(state?.history?.length)
  $('batchBtn').classList.toggle('on', batchMode)
  $('batchBtn').textContent = batchMode ? '管理中' : '批量管理'
  $('batchBar').hidden = !batchMode
  if (!batchMode) return

  if (hasFilter) {
    $('batchScopeInfo').textContent = '当前筛选 ' + visIds.length + ' 条 · 筛选内已选 ' + visSelectedCount + ' 条' + (totalSelected > visSelectedCount ? '（共已选 ' + totalSelected + ' 条）' : '')
    $('batchSelectAll').textContent = allVisSelected ? '取消全选当前筛选' : '全选当前筛选'
  } else {
    $('batchScopeInfo').textContent = '共 ' + visIds.length + ' 条对话 · 已选 ' + totalSelected + ' 条'
    $('batchSelectAll').textContent = allVisSelected ? '取消全选' : '全选'
  }
  $('batchSelectAll').disabled = visIds.length === 0
  $('batchDelete').disabled = totalSelected === 0
  $('batchDelete').textContent = totalSelected > 0 ? '删除选中对话（' + totalSelected + '）' : '删除选中对话'
}

function openRenameModal(chatId, curTitle) {
  modal('重命名对话', '<input id="newtitle" maxlength="60" value="' + esc(curTitle) + '"><div class="confirmActions"><button id="cancelRename" class="border" type="button">取消</button><button id="confirmRename" class="primary" type="button">保存</button></div>')
  $('cancelRename').onclick = () => dlg.close()
  $('confirmRename').onclick = () => { post('rename', { id: chatId || '', title: $('newtitle').value }); dlg.close() }
  $('newtitle').onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); $('confirmRename').click() } }
  $('newtitle').select()
}

function confirmDeleteSingle(chatItem) {
  if (!chatItem) return
  if (chatItem.protected || (state?.active && chatItem.id === session)) {
    toast('该对话正在运行、排队或等待授权，请先停止任务后再删除。', true)
    return
  }
  modal('永久删除对话', `
    <div class="confirmTitle">${esc(chatItem.title || '未命名对话')}</div>
    <p style="color:#435751">确定永久删除此对话吗？删除后无法恢复，已生成的项目文件和产出文件将保留。</p>
    <div class="confirmActions">
      <button id="cancelDel" class="border" type="button">取消</button>
      <button id="confirmDel" class="dangerSolid" type="button">永久删除</button>
    </div>`)
  $('cancelDel').onclick = () => dlg.close()
  $('confirmDel').onclick = () => { dlg.close(); post('deleteChat', { id: chatItem.id }) }
}

function confirmDeleteBatch() {
  const ids = [...selectedIds]
  if (!ids.length) return
  const hasFilter = matches !== null && $('query').value.trim() !== ''
  const scopeHint = hasFilter ? '<div class="small" style="margin-top:4px">当前处于搜索筛选状态，将永久删除你已勾选的 ' + ids.length + ' 条对话。</div>' : ''
  modal('批量永久删除对话', `
    <div class="confirmTitle">即将永久删除 <b>${ids.length}</b> 条对话${scopeHint}</div>
    <p style="color:#435751">确定永久删除选中的 ${ids.length} 条对话吗？删除后无法恢复，已生成的项目文件和产出文件将保留。</p>
    <div class="confirmActions">
      <button id="cancelBatchDel" class="border" type="button">取消</button>
      <button id="confirmBatchDel" class="dangerSolid" type="button">永久删除（${ids.length}）</button>
    </div>`)
  $('cancelBatchDel').onclick = () => dlg.close()
  $('confirmBatchDel').onclick = () => { dlg.close(); post('deleteChats', { ids }) }
}

function showItemMenu(btn, chatItem) {
  const menu = $('itemMenu')
  if (openMenuId === chatItem.id && !menu.hidden) { closeItemMenu(); return }
  closeItemMenu()
  openMenuId = chatItem.id
  const rowEl = btn.closest('.histItem')
  if (rowEl) rowEl.classList.add('menuOpen')

  menu.innerHTML =
    (!chatItem.legacy ? '<button type="button" id="menuRename">' + svg('edit') + '<span>重命名</span></button>' : '') +
    '<button type="button" id="menuDelete" class="dangerItem">' + svg('trash') + '<span>删除对话</span></button>'
  menu.hidden = false

  const rect = btn.getBoundingClientRect()
  const mw = menu.offsetWidth || 140
  const mh = menu.offsetHeight || 82
  let left = Math.min(rect.right - mw + 6, window.innerWidth - mw - 10)
  left = Math.max(8, left)
  let top = rect.bottom + 4
  if (top + mh > window.innerHeight - 10) top = Math.max(8, rect.top - mh - 4)
  menu.style.left = left + 'px'
  menu.style.top = top + 'px'

  if ($('menuRename')) {
    $('menuRename').onclick = () => { closeItemMenu(); openRenameModal(chatItem.id, chatItem.title) }
  }
  $('menuDelete').onclick = () => { closeItemMenu(); confirmDeleteSingle(chatItem) }
}

function historyList() {
  const list = visibleHistory()
  $('total').textContent = list.length + ' 条'
  if (openMenuId && !list.some(h => h.id === openMenuId)) closeItemMenu()
  $('hist').innerHTML = list.map(h => {
    const isSel = selectedIds.has(h.id)
    const isCur = h.id === session
    const subText = new Date(h.updated).toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' }) + ' · ' +
      (h.protected ? '运行/排队中' : h.paused ? '已暂停可恢复' : h.legacy ? '历史任务' : modes[h.mode]?.[0] || h.mode)
    return '<div class="histItem' + (isCur ? ' on' : '') + (batchMode ? ' batchMode' : '') + (isSel ? ' selected' : '') + (openMenuId === h.id ? ' menuOpen' : '') + '" data-item="' + esc(h.id) + '">' +
      (batchMode ? '<input type="checkbox" class="histCheck" data-check="' + esc(h.id) + '"' + (isSel ? ' checked' : '') + ' aria-label="选择对话 ' + esc(h.title) + '">' : '') +
      '<button type="button" class="histMain" data-id="' + esc(h.id) + '" title="' + esc(h.title) + '"><span class="badge">' + esc(h.mode) + '</span><span class="stack grow"><span class="cut">' + esc(h.title) + '</span><span class="small">' + esc(subText) + '</span></span></button>' +
      (!batchMode ? '<button type="button" class="histMore" data-more="' + esc(h.id) + '" title="更多操作" aria-label="更多操作">' + svg('more') + '</button>' : '') +
      '</div>'
  }).join('') || '<div class="emptylist">' + (matches ? '没有匹配的对话' : '发送第一条消息后，对话会出现在这里。') + '</div>'
  updateBatchBar()
}

function bottom() { scr.scrollTop = scr.scrollHeight }
function near() { return scr.scrollHeight - scr.scrollTop - scr.clientHeight < 120 }

function controls() {
  if (!state) return
  const { chat: c, active } = state, e = opts.mode === 'E', paused = c.paused && !active
  const badge = effectiveModeBadge()
  $('permBadge').textContent = badge
  $('access').classList.toggle('enabled', badge !== '仅聊天')
  $('access').innerHTML = svg('shield') + esc(badge) + svg('chev')
  const dir = c.project || '文件工作区'
  $('location').textContent = dir.split(/[\\/]/).at(-1)
  $('location').title = '打开工作目录：' + dir
  $('dirLine').hidden = (badge === '仅聊天')

  $('mode').innerHTML = esc(opts.mode) + '　' + esc(modes[opts.mode]?.[0] || opts.mode) + svg('chev')
  $('targets').innerHTML = e
    ? Object.entries({ all: '双方', co: 'Codex', ag: '反重力' }).map(([k, l]) => '<button data-t="' + k + '" class="' + (k === opts.target && !splitMode ? 'on' : '') + '">@' + l + '</button>').join('')
    : '<span class="small">' + (modes[opts.mode]?.[1] || '') + '</span>'
  $('eExtras').hidden = !e
  $('parallelToggle').classList.toggle('blueOn', !!opts.parallel)
  $('splitToggle').classList.toggle('blueOn', splitMode)
  $('splitPane').hidden = !splitMode
  $('draft').hidden = splitMode
  $('rounds').hidden = !e || opts.target !== 'all' || splitMode
  $('rounds').value = String(opts.rounds || 1)

  const tLabel = opts.timeoutSeconds ? Math.round(opts.timeoutSeconds / 60) + 'm' : '无超时'
  $('sub').textContent = 'Codex · ' + modelLabel(opts.codex) + ' (' + (opts.codexEffort || 'high') + ')  /  反重力 · ' + (opts.agy ? modelLabel(opts.agy) : '客户端默认') + ' (' + (opts.agyThought || 'high') + ')  ·  ' + tLabel
  $('rename').hidden = c.legacy || !c.messages.length
  $('export').disabled = !c.messages.length

  $('progress').hidden = !active && !paused
  $('steerBtn').hidden = !active || !liveWorkers.Codex
  $('pause').innerHTML = svg(!active || c.paused ? 'play' : 'pause') + (!active ? '继续恢复' : c.paused ? '取消暂停' : '本步后暂停')
  $('stop').innerHTML = svg('stop') + (active ? '全部打断' : '清空排队')
  $('breakSend').hidden = !active
  $('send').innerHTML = (active ? '插话' : splitMode ? '并行派发' : '发送') + svg('arrow')
  const hasInput = splitMode ? ($('splitCodex').value.trim() || $('splitAgy').value.trim()) : draft.value.trim()
  $('send').disabled = $('breakSend').disabled = pending || !hasInput
  $('tip').textContent = files.some(f => f.type.startsWith('image/')) ? '双 AI 均接收原生原图' : (files.length ? files.length + ' 个附件已就绪' : '')
  chrome.webview.postMessage(active ? 'busy:1' : 'busy:0')
  tick()
}

function tick() {
  if (!state) return
  const { active, chat: c } = state
  if (active) {
    const names = Object.keys(liveWorkers)
    const parts = names.map(w => {
      const lw = liveWorkers[w]
      const sec = Math.max(0, Math.floor(Date.now() / 1000 - (lw.started || Date.now() / 1000)))
      return speaker(w) + '：' + (lw.status || '工作中') + ' (' + sec + 's)'
    })
    $('activity').textContent = parts.join('  |  ') + '  ·  后续 ' + Math.max(0, (c.pending?.length || 1) - 1) + ' 步'
    renderLiveWorkers()
  } else if (c.paused && c.pending?.length) {
    $('activity').textContent = '已暂停（支持重启恢复），剩余 ' + c.pending.length + ' 步任务'
  }
}
setInterval(tick, 1000)

function render(s) {
  const changed = session !== s.chat.id
  const follow = changed || near() || !state?.active
  if (changed) {
    opts = { ...s.chat.options }
    draft.value = ''; $('splitCodex').value = ''; $('splitAgy').value = ''
    files = []; fileList(); resize(); session = s.chat.id; splitMode = false
  }
  state = s
  liveWorkers = s.workers || {}
  draft.disabled = false
  $('title').textContent = s.chat.title
  controls(); historyList()
  if (!s.chat.messages.length && !s.active) welcome()
  else {
    scr.className = ''
    log.innerHTML = s.chat.messages.map(renderMessage).join('')
    if (s.active) renderLiveWorkers()
  }
  if (follow) bottom()
  if (!notifyOnce) {
    notifyOnce = true
    chrome.webview.postMessage('testReady')
  }
}

function fileList() {
  $('files').innerHTML = files.map((f, i) => '<button data-remove="' + i + '" title="移除附件"><span class="cut">' + esc(f.name) + '</span>' + svg('close') + '</button>').join('')
}
function resize() { draft.style.height = 'auto'; draft.style.height = Math.min(draft.scrollHeight + 4, 145) + 'px' }

function send(interrupt = false) {
  if (pending) return
  let text = draft.value.trim(), o = { ...opts }, splitTasks = null
  if (splitMode) {
    const cTask = $('splitCodex').value.trim(), aTask = $('splitAgy').value.trim()
    if (!cTask && !aTask) return
    splitTasks = { codex: cTask, agy: aTask }
    text = ''
  } else {
    if (!text) return
    const m = text.match(/^@(codex|反重力|antigravity|所有人|双方|all)(?:\s+|[，,:：])/i)
    if (m) {
      o.mode = 'E'
      o.target = /codex/i.test(m[1]) ? 'co' : /反重力|antigravity/i.test(m[1]) ? 'ag' : 'all'
      text = text.slice(m[0].length).trim()
      if (!text) return toast('请在 @ 后输入具体消息。')
      opts = o
    }
  }
  if (libs.codexAccount === false && !(o.mode === 'E' && (splitTasks ? !splitTasks.codex : o.target === 'ag'))) {
    if (!confirm('未检测到 Codex 登录账号。若使用独立提供商可继续，否则请先登录并刷新模型列表。仍要发送吗？')) return
  }
  pending = true; controls()
  post('send', { options: o, text, interrupt, splitTasks, files: files.map(f => ({ name: f.name, data: f.data })) })
}

function leave(op, id) {
  if (state?.active) return toast('请先停止或打断当前运行中的任务，再切换对话。')
  post(op, { id })
}

// ── Event Bindings ──
$('new').onclick = () => { closeItemMenu(); leave('new') }
$('batchBtn').onclick = () => {
  closeItemMenu()
  if (batchMode) { batchMode = false; selectedIds.clear() }
  else { batchMode = true; selectedIds.clear() }
  historyList()
}
$('batchExit').onclick = () => { batchMode = false; selectedIds.clear(); historyList() }
$('batchSelectAll').onclick = () => {
  const visIds = visibleHistory().map(h => h.id)
  const allVisSelected = visIds.length > 0 && visIds.every(id => selectedIds.has(id))
  if (allVisSelected) visIds.forEach(id => selectedIds.delete(id))
  else visIds.forEach(id => selectedIds.add(id))
  historyList()
}
$('batchDelete').onclick = confirmDeleteBatch
$('hist').onscroll = () => { if (openMenuId) closeItemMenu() }
$('hist').onclick = e => {
  const moreBtn = e.target.closest('[data-more]')
  if (moreBtn) {
    e.stopPropagation()
    const cid = moreBtn.dataset.more
    const item = (state?.history || []).find(h => h.id === cid)
    if (item) showItemMenu(moreBtn, item)
    return
  }
  const chk = e.target.closest('[data-check]')
  if (chk) {
    e.stopPropagation()
    const cid = chk.dataset.check
    if (chk.checked) selectedIds.add(cid)
    else selectedIds.delete(cid)
    historyList()
    return
  }
  const mainBtn = e.target.closest('[data-id]')
  if (!mainBtn) return
  const id = mainBtn.dataset.id
  if (batchMode) {
    if (selectedIds.has(id)) selectedIds.delete(id)
    else selectedIds.add(id)
    historyList()
    return
  }
  closeItemMenu()
  if (id && id !== session) leave('load', id)
}
document.addEventListener('click', e => {
  if (openMenuId && !e.target.closest('#itemMenu') && !e.target.closest('[data-more]')) closeItemMenu()
})
$('query').oninput = e => { clearTimeout(queryTimer); if (!e.target.value) { matches = null; historyList() } else queryTimer = setTimeout(() => post('search', { query: e.target.value }), 150) }
$('mode').onclick = chooseMode
$('workarea').onclick = openPermissionsModal
$('access').onclick = openPermissionsModal
$('capsBtn').onclick = openCapabilitiesModal
$('models').onclick = openModelsModal
$('sub').onclick = openModelsModal
$('memoryBtn').onclick = openMemoryModal
$('versionsBtn').onclick = () => openVersionsModal('')
$('location').onclick = () => post('openProject')
$('rename').onclick = () => openRenameModal(state.chat.id, state.chat.title)
$('export').onclick = () => {
  modal('导出对话', '<p>导出文件统一保存在 %LOCALAPPDATA%\\DualAI-Hub\\outputs\\chats。</p><button class="choice" id="expWord">' + svg('paper') + 'Word 文档（.docx）</button><button class="choice" id="expMd">' + svg('paper') + 'Markdown（.md）</button>')
  $('expWord').onclick = () => { post('export', { format: 'docx' }); dlg.close() }
  $('expMd').onclick = () => { post('export', { format: 'md' }); dlg.close() }
}
$('data').onclick = () => {
  modal('本地文件', '<p>所有聊天记录、过程日志、文件备份与默认产出均保存在 %LOCALAPPDATA%\\DualAI-Hub。</p><button id="d1" class="choice">' + svg('folder') + '聊天记录 · chats</button><button id="d2" class="choice">' + svg('folder') + '导出文件 · outputs\\chats</button><button id="d3" class="choice">' + svg('folder') + '文件版本备份 · work\\desktop\\文件备份</button><button id="d4" class="choice">' + svg('folder') + '协作主目录 · %LOCALAPPDATA%\\DualAI-Hub</button>')
  $('d1').onclick = () => { chrome.webview.postMessage('openData'); dlg.close() }
  $('d2').onclick = () => { chrome.webview.postMessage('openExports'); dlg.close() }
  $('d3').onclick = () => { post('openBackup'); dlg.close() }
  $('d4').onclick = () => { chrome.webview.postMessage('openHome'); dlg.close() }
}
$('targets').onclick = e => { const t = e.target.closest('[data-t]')?.dataset.t; if (t) { splitMode = false; opts.target = t; controls(); draft.focus() } }
$('parallelToggle').onclick = () => { opts.parallel = !opts.parallel; controls() }
$('splitToggle').onclick = () => { splitMode = !splitMode; controls() }
$('rounds').onchange = e => { opts.rounds = Number(e.target.value) }
$('stop').onclick = () => post('stop')
$('pause').onclick = () => post(state.active ? 'pause' : 'resume')
$('steerBtn').onclick = () => {
  modal('向运行中的 Codex 实时追加指令', '<p>不中断当前思路，直接通过官方 turn/steer 接口注入补充要求。</p><textarea id="steerTxt" rows="4" placeholder="输入补充要求…"></textarea><button id="steerSend" class="primary" style="margin-top:10px;width:100%">立即追加</button>')
  $('steerSend').onclick = () => { const t = $('steerTxt').value.trim(); if (t) { post('steer', { who: 'Codex', text: t }); dlg.close() } }
}
$('attach').onclick = () => $('picker').click()
$('picker').onchange = async e => {
  const selected = [...e.target.files]; e.target.value = ''
  if (files.length + selected.length > 32) return toast('单次最多添加 32 个附件。')
  if ([...files, ...selected].reduce((n, f) => n + f.size, 0) > 48 * 1024 * 1024) return toast('单次上传附件合计上限 48 MB；更大文件请直接放入授权项目目录。', true)
  for (const f of selected) {
    const r = new FileReader()
    try {
      const data = await new Promise((ok, fail) => { r.onload = () => ok(r.result.split(',')[1]); r.onerror = fail; r.readAsDataURL(f) })
      files.push({ name: f.name, size: f.size, type: f.type, data })
    } catch { toast('无法读取附件：' + f.name) }
  }
  fileList(); controls()
}
$('files').onclick = e => { const n = e.target.closest('[data-remove]')?.dataset.remove; if (n != null) { files.splice(+n, 1); fileList(); controls() } }
$('send').onclick = () => send(false)
$('breakSend').onclick = () => send(true)
draft.oninput = () => { resize(); controls() }
$('splitCodex').oninput = $('splitAgy').oninput = () => controls()
draft.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(false) } }
document.onkeydown = e => {
  if (e.key === 'Escape' && openMenuId) { closeItemMenu(); return }
  if (dlg.open || permDlg.open || e.isComposing) return
  if (e.key === 'Escape' && state?.active) post('stop')
  if (e.ctrlKey && e.key === 'f') { e.preventDefault(); $('query').focus() }
}
$('jump').onclick = bottom
scr.onscroll = () => { $('jump').hidden = near() }

log.onclick = e => {
  const btn = e.target.closest('button')
  if (!btn) return
  const d = btn.dataset
  if (d.template != null) {
    if ((draft.value.trim() || splitMode) && !confirm('切换模式并用示例替换当前草稿？')) return
    const example = prompts[+d.template]
    opts.mode = example[4]
    splitMode = false
    draft.value = example[3]
    controls(); resize(); draft.focus()
    return
  }
  if (d.copy != null) {
    const el = document.createElement('textarea'); el.value = state.chat.messages[+d.copy].text; document.body.append(el); el.select()
    toast(document.execCommand('copy') ? '已复制' : '请手动复制'); el.remove(); return
  }
  if (d.page) {
    const [i, start] = d.page.split(',').map(Number)
    const m = state.chat.messages[i]
    if (start >= 0 && start < (m?.changes?.length || 0)) {
      btn.closest('.changeList').outerHTML = renderFileCards(m, i, start)
    }
    return
  }
  if (d.diff || d.locate || d.open || d.hist) {
    const key = d.diff || d.locate || d.open || d.hist
    const [i, j] = key.split(',').map(Number)
    const ch = state.chat.messages[i]?.changes?.[j]
    if (!ch) return
    if (d.diff) openDiffModal(ch)
    else if (d.locate) post('locate', { path: ch.path })
    else if (d.open) post('openFile', { path: ch.path })
    else if (d.hist) openVersionsModal(ch.path)
  }
}

// ── Backend Message Listener ──
chrome.webview.addEventListener('message', e => {
  const x = e.data
  if (x.event === 'models') {
    libs = { ...libs, ...x }
    if (x.refreshed) {
      if (libs.codexAccount === false) toast('Codex 未返回登录账号，请检查客户端登录状态。', true)
      refreshing = false
      if (dlg.open && $('mcodex')) openModelsModal()
      if (state) {
        controls()
        if (!state.chat.messages.length && !state.active) welcome()
      }
    }
  }
  if (x.event === 'state') render(x)
  if (x.event === 'accepted') {
    draft.value = ''; $('splitCodex').value = ''; $('splitAgy').value = ''
    files = []; pending = false; resize(); fileList(); bottom()
  }
  if (x.event === 'workerEvent') {
    const stick = near()
    const w = liveWorkers[x.who]
    if (w) {
      const ev = x.payload || {}
      if (ev.type === 'delta') w.stream = ev.text || ''
      else if (ev.type === 'status' || ev.type === 'started') w.status = ev.status || w.status
      else if (ev.type === 'tool') {
        if (ev.status) w.status = ev.status
        const idx = (w.tools || []).findIndex(t => t.id === ev.tool.id)
        if (idx < 0) w.tools.push(ev.tool)
        else w.tools[idx] = ev.tool
      } else if (ev.type === 'plan') w.plan = ev.plan || []
      renderLiveWorkers()
      if (stick) bottom()
    }
  }
  if (x.event === 'permissionRequest') {
    permQueue.push(x.request)
    showNextPermPrompt()
  }
  if (x.event === 'permissionResolved') {
    permQueue = permQueue.filter(q => q.id !== x.id)
    if (currentPermReq && currentPermReq.id === x.id) {
      currentPermReq = null
      if (permDlg.open) permDlg.close()
      setTimeout(showNextPermPrompt, 50)
    }
  }
  if (x.event === 'capabilities') { capsReport = x.report; renderCapsReport(x.report) }
  if (x.event === 'versionsList') renderVersionsList(x.path, x.versions || [])
  if (x.event === 'versionRestored') toast('已恢复文件版本：' + x.result.path, true)
  if (x.event === 'protocolFallback') toast('协议回退提示：' + x.reason, true)
  if (x.event === 'projectChanged') toast('工作目录已切换至：' + x.path, true)
  if (x.event === 'saved') toast('已导出到：\n' + x.path, true)
  if (x.event === 'chatsDeleted') {
    const delIds = x.deletedIds || []
    const failed = x.failed || []
    delIds.forEach(id => selectedIds.delete(id))
    if (x.batch && !failed.length) { batchMode = false; selectedIds.clear() }
    if (delIds.length && !failed.length) {
      toast(x.batch ? ('已永久删除 ' + delIds.length + ' 条对话') : '已永久删除对话')
    } else if (delIds.length && failed.length) {
      toast('已永久删除 ' + delIds.length + ' 条，' + failed.length + ' 条未删除：\n' + failed.map(f => f.title + '（' + f.reason + '）').join('\n'), true)
    } else if (failed.length) {
      toast('删除未完成：' + failed.map(f => f.reason).join('；'), true)
    }
    if (state) historyList()
  }
  if (x.event === 'notice') toast(x.text)
  if (x.event === 'matches' && x.query === $('query').value) { matches = x.ids; historyList() }
  if (x.event === 'error') { pending = false; toast(x.text, true); if (state) controls() }
})

// Automated UI verification hooks for Desktop.cs --ui-test
window.verifyUi = () => {
  const info = { version: '2.0', mode: opts.mode, permMode: state.chat.permissions?.mode, historyCount: state.history.length, folder: state.chat.project }
  const demo = { changes: Array.from({length: 600}, (_, i) => ({ path: 'example-' + i, type: '新建' })) }
  const sample = document.createElement('div')
  sample.innerHTML = renderFileCards(demo, 3)
  info.pageSize = sample.querySelectorAll('.fileCard').length
  sample.innerHTML = renderFileCards(demo, 3, 588)
  info.lastIndex = sample.querySelector('[data-diff="3,599"]') !== null
  info.setup = !!$('setupModels')
  document.querySelector('[data-template="0"]').click()
  info.draftOnly = opts.mode === 'C' && draft.value.includes('100 元') && !pending && !state.chat.messages.length
  $('workarea').click()
  info.persistOptIn = !$('permAsDefault').checked
  info.permModesCount = dlg.querySelectorAll('[data-pmode]').length
  info.permRowsCount = dlg.querySelectorAll('select[data-pid]').length
  return info
}
window.verifyHistory = () => {
  dlg.close()
  $('models').click()
  const res = {
    clientStatus: dlg.querySelectorAll('.capCard .tag').length,
    codexModels: $('mcodex')?.options?.length || 0,
    agyModels: $('magy')?.options?.length || 0,
    timeoutOptions: $('mtimeout')?.options?.length || 0,
    historyBefore: state.history.length,
    moreBtns: document.querySelectorAll('[data-more]').length,
    batchBtnExists: !!$('batchBtn')
  }
  dlg.close()
  // Test single-item "..." menu -> delete confirm dialog -> CANCEL (never deletes real chats!)
  const firstMore = document.querySelector('[data-more]')
  if (firstMore) {
    firstMore.click()
    res.menuVisible = !$('itemMenu').hidden
    res.hasMenuDelete = !!$('menuDelete')
    $('menuDelete').click()
    res.confirmOpen = dlg.open
    res.confirmTextOk = dlg.textContent.includes('确定永久删除此对话吗？删除后无法恢复，已生成的项目文件和产出文件将保留。')
    $('cancelDel').click()
    res.cancelKeptAll = !dlg.open && state.history.length === res.historyBefore
  }
  // Test batch management mode: checkboxes, disabled when empty, select all, deselect all, exit
  $('batchBtn').click()
  res.batchBarVisible = !$('batchBar').hidden
  res.checkboxes = document.querySelectorAll('[data-check]').length
  res.deleteDisabledInitially = $('batchDelete').disabled
  $('batchSelectAll').click()
  res.selectedAfterAll = selectedIds.size
  res.deleteEnabledAfterAll = !$('batchDelete').disabled
  $('batchSelectAll').click()
  res.selectedAfterDeselect = selectedIds.size
  res.deleteDisabledAfterDeselect = $('batchDelete').disabled
  // Keep batch bar open briefly for screenshot? Exit cleanly after recording
  $('batchExit').click()
  res.batchExited = $('batchBar').hidden
  openModelsModal()
  return res
}

post('hello')
