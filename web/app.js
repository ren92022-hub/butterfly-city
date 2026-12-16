import {CityView, nameOf} from './city.js';
import {chartPosition, clock, drawChart, series} from './chart.js';

const $ = id => document.getElementById(id);
const icon = id => `<svg class="icon" aria-hidden="true"><use href="./icons.svg#${id}"/></svg>`;
const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
const fmt = x => Number(x).toFixed(1);
const change = (a, b) => a ? 100 * (b - a) / a : 0;
const percent = v => `${v > 0 ? '+' : ''}${v.toFixed(v && Math.abs(v) < .05 ? 2 : 1)}%`;
let zh = false;
try { zh = localStorage.getItem('butterfly-language') === 'zh'; } catch { /* Embedded preview. */ }
const t = (en, cn) => zh ? cn : en;
const questions = () => [
  t('What is the smallest signal change that can clear this traffic jam?', '只改一盏红绿灯，怎样用最小的代价缓解全城拥堵？'),
  t('What if we give east-west traffic 7s more green at F6?', '如果 F6 路口东西向绿灯延长 7 秒，结果会怎样？'),
  t('Can we clear the jam with a change of at most 5 seconds?', '最多只调整 5 秒，能解决拥堵吗？'),
  t('Find the lowest delay using only signal offsets.', '只调整相位偏移量，怎样达到最低延误？'),
];
const engineName = mode => mode === 'modal' ? 'Modal' : t('Local CPU', '本地 CPU');
const direction = delta => delta < 0 ? t('east-west', '东西向') : t('north-south', '南北向');
const setting = kind => kind === 'offset' ? t('offset', '偏移') : t('cycle', '周期');
const adjustment = a => a.type === 'green_shift' ? `+${Math.abs(a.delta)}s` : `${a.delta > 0 ? '+' : ''}${a.delta}s`;
const describe = a => !a ? t('Keep the current signals.', '保持信号灯原配时。') :
  a.type === 'green_shift'
    ? t(`Extend ${direction(a.delta)} green at <b>${nameOf(a.node)}</b> by <b>${Math.abs(a.delta)} ${Math.abs(a.delta) === 1 ? 'second' : 'seconds'}</b>.`,
        `将 <b>${nameOf(a.node)}</b> 路口${direction(a.delta)}绿灯延长 <b>${Math.abs(a.delta)} 秒</b>。`)
    : t(`Change the ${setting(a.type)} at <b>${nameOf(a.node)}</b> by <b>${adjustment(a)}</b>.`,
        `将 <b>${nameOf(a.node)}</b> 路口的${setting(a.type)}调整 <b>${adjustment(a)}</b>。`);

let config, executor, planner, saved, trial, run, controller, view, staticMode = false;
let now = 2650, playing = !matchMedia('(prefers-reduced-motion: reduce)').matches;
let chartTime, curves = [], lastPaint = 0, dirty = true;
const empty = () => ({rounds: [], notes: [], worlds: 0, containers: 0, recorded: false});

function button(id, symbol, title) {
  $(id).innerHTML = icon(symbol);
  $(id).title = title;
  $(id).setAttribute('aria-label', title);
}

function controls() {
  button('play', playing ? 'pause' : 'play', playing ? t('Pause', '暂停') : t('Play', '播放'));
  button('restart', 'reset', t('Restart at 00:00', '从头回放'));
  button('out', 'minus', t('Zoom out', '缩小'));
  button('in', 'plus', t('Zoom in', '放大'));
  button('center', 'target', t('Centre both maps', '地图复位'));
  button('suggest', 'down', t('Example questions', '示例问题'));
  $('suggest').insertAdjacentHTML('afterbegin', `<span>${t('Examples', '示例问题')}</span>`);
  $('engine').innerHTML = staticMode ? icon('play') + t('Replay only', '仅回放') :
    icon(executor === 'modal' ? 'cloud' : 'cpu') + engineName(executor) + icon('down');
  $('engine').title = t('Configure Modal and the planner', '配置 Modal 和规划器');
  $('about').innerHTML = icon('info') + `<span>${t('How it works', '运行原理')}</span>`;
  $('about').ariaLabel = t('How it works', '运行原理');
  $('language').textContent = zh ? 'EN' : '中文';
  $('language').title = zh ? 'English' : '切换为中文';
  $('question-label').textContent = t('Agent question', '向智能体提问');
  $('q').placeholder = t('Ask about a signal, timing limit or goal...', '输入路口、秒数限制或优化目标…');
  $('go').innerHTML = controller ? t('Stop', '停止') + icon('close') :
    (staticMode ? t('Play demo', '演示') : executor === 'modal' ? t('Run on Modal', '在 Modal 运行') :
      t('Run agent', '运行智能体')) + icon('right');
  for (const id of ['suggest', 'engine', 'replay', 'trial', 'q']) $(id).disabled = Boolean(controller);
  $('q').readOnly = staticMode;
  $('examples').innerHTML = questions().slice(0, staticMode ? 2 : undefined).map(q => `<button type="button">${q}</button>`).join('');
  $('sync').innerHTML = icon('link') + t('Synced', '同步');
  $('replay').hidden = staticMode;
  $('replay').innerHTML = icon('play') + t('Watch 50s demo', '播放 50 秒演示');
  $('trial').innerHTML = icon('reset') + (run.recorded && run.final?.reason !== 'trial' ?
    t('Compare +7s', '对比 +7 秒') : t('Agent replay', '智能体回放'));
  $('legend').innerHTML = `<span>${t('Original', '原始')}</span><span>${t('Intervention', '干预')}</span>`;
  $('evidence').innerHTML = t('View experiment', '查看实验详情') + icon('up');
  $('activity').innerHTML = icon('spark') + t('Agent activity', '智能体进程');
  $('map-key').innerHTML = `<span>${t('Free flow', '畅通')}</span><span>${t('Slow', '缓行')}</span><span>${t('Jammed', '拥堵')}</span>
    <button type="button" id="choose">${t('Inspect a junction', '查看路口')}${icon('up')}</button>`;
  $('choose').onclick = () => inspectJunction(run.city.scenario.incident.node);
  $('choose').disabled = Boolean(controller);
  $('close').ariaLabel = t('Close', '关闭');
  $('scrub').ariaLabel = t('Simulation time', '模拟进度');
  $('speed').ariaLabel = t('Playback speed', '播放速度');
  $('measure').ariaLabel = t('Chart metric', '图表指标');
  $('incident').ariaLabel = t('Jump to incident', '跳转至事故');
}

function createMaps() {
  $('worlds').innerHTML = ['base', 'alt'].map(kind => `
    <article class="panel world ${kind}">
      <div class="map">
        <canvas role="img"></canvas>
        <div class="world-heading"><h2></h2><button class="icon-btn expand">${icon('expand')}</button></div>
        <button class="pin" hidden></button><span class="hover" hidden></span>
        <span class="pending" hidden></span>
      </div>
      <div class="metrics"></div>
    </article>`).join('');
  view = new CityView($('worlds'), inspectJunction);
  for (const btn of document.querySelectorAll('.expand')) btn.onclick = () => {
    const card = btn.closest('article');
    const focus = card.classList.toggle('focus');
    btn.innerHTML = icon(focus ? 'close' : 'expand');
    btn.title = btn.ariaLabel = focus ? t('Compare worlds', '对照显示') : t('Expand map', '展开地图');
    dirty = true;
  };
}

function layout() {
  document.documentElement.lang = zh ? 'zh-CN' : 'en';
  controls();
  const city = run.city;
  const sc = city.scenario;
  $('scenario').innerHTML = `<span>${icon('car')}${sc.fleet.toLocaleString('en')} ${t('vehicles', '辆车')}</span>
    <span>${icon('grid')}${city.n ** 2} ${t('signals', '个路口')}</span>
    <span>${icon('clock')}${sc.duration / 60} ${t('min', '分钟')}</span>`;
  $('end').textContent = clock(sc.duration);
  $('scrub').max = sc.duration;
  $('incident').title = t('Incident starts', '事故发生') + ' · ' + clock(sc.incident.start);
  $('incident').style.left = `${sc.incident.start / sc.duration * 100}%`;
  const metric = $('measure').value;
  $('measure').innerHTML = `<option value="rate">${t('City throughput', '全城通行量')}</option>
    <option value="jammed">${t('Jammed roads', '拥堵路段')}</option>
    <option value="waiting">${t('Waiting to enter', '等待上路')}</option>
    <option value="on_road">${t('On the road', '在途车辆')}</option>`;
  if (metric) $('measure').value = metric;
  maps();
  report();
}

function updateChart() {
  const metric = $('measure').value;
  $('unit').textContent = metric === 'rate' ? t('trips / min', '趟 / 分钟') :
    metric === 'jammed' ? t('segments', '路段') : t('vehicles', '辆车');
  curves = [series(run.base, metric), series(run.alt, metric)];
  dirty = true;
}

function maps() {
  for (const [i, el] of [...document.querySelectorAll('.world')].entries()) {
    const name = i ? t('Intervention', '干预世界') : t('Original world', '原始世界');
    el.querySelector('h2').textContent = el.querySelector('canvas').ariaLabel = name;
    el.querySelector('.pending').textContent = t('Testing alternatives...', '正在测试方案…');
    const expand = el.querySelector('.expand');
    expand.title = expand.ariaLabel = el.classList.contains('focus') ? t('Compare worlds', '对照显示') : t('Expand map', '展开地图');
    const data = i === 0 ? run.base : run.alt;
    const action = data?.plan?.[0];
    const node = action?.node ?? run.city.scenario.incident.node;
    const pin = el.querySelector('.pin');
    pin.innerHTML = `${icon(action ? 'signal' : 'alert')}${nameOf(node)} <span>${action ? adjustment(action) : t('Incident', '事故')}</span>`;
    pin.onclick = () => inspectJunction(node);
    el.querySelector('.pending').hidden = Boolean(data);
    const m = data?.metrics;
    const stats = [
      [t('Avg. delay', '平均延误'), m && fmt(m.mean_delay), 's'],
      [t('Trips/min', '趟 / 分钟'), m && fmt(m.throughput_end), ''],
      [t('Jammed at end', '终局拥堵'), m && fmt(m.jammed_end * 100), '%'],
    ];
    el.querySelector('.metrics').title = t('Three-seed means: full-run delay, last five minutes of throughput, final share of jammed roads.',
      '三组车流的全程平均延误、末五分钟平均通行量和终局拥堵路段占比。');
    el.querySelector('.metrics').innerHTML = stats.map(([name, value, suffix]) =>
      `<div><span>${name}</span><strong>${value ?? '&ndash;'}<small>${value ? suffix : ''}</small></strong></div>`).join('');
  }
  updateChart();
}

function updateStats() {
  $('stats').innerHTML = [[run.worlds, t('Worlds', '平行世界')],
    [run.containers, run.city.executor === 'modal' ? t('Containers', '容器') : t('Workers', '本地进程')],
    [run.rounds.length, t('Rounds', '搜索轮次')]].map(([num, label]) =>
    `<div><strong>${num}</strong><span>${label}</span></div>`).join('');
}

function dotColour(delay) {
  const base = run.base.metrics.mean_delay;
  const gain = (base - delay) / Math.max(1, base - run.base.clean.mean_delay);
  return gain > .75 ? '#4fe6b6' : gain > .38 ? '#409f98' : gain > .1 ? '#659bcb' :
    gain > -.1 ? '#45617f' : gain > -.55 ? '#b07c63' : '#ea7565';
}

function dots(round) {
  const rows = new Map(round.rows?.map(row => [row.label, row]));
  return round.labels.map((label, i) => {
    const row = rows.get(label);
    return Array.from({length: round.seeds}, (_, s) => {
      const delay = row?.delays[s] ?? round.delays[`${i}:${s}`];
      const title = row ? `${describe(row.plan[0]).replace(/<\/?b>/g, '')} · ${delay}s` : label;
      return `<i id="w${round.round}-${i}-${s}" title="${esc(title)}" style="background:${delay ? dotColour(delay) : 'var(--line)'}"></i>`;
    }).join('');
  }).join('');
}

function step(symbol, title, body, current = false) {
  return `<div class="step${current ? ' current' : ''}"><div>${icon(symbol)}</div>
    <div><h3>${title}</h3><p>${body}</p></div></div>`;
}

function report() {
  updateStats();
  const final = run.final;
  const badge = run.recorded ? t('Replay', '回放') : final ? t('Complete', '已完成') : t('Running', '运行中');
  $('status').className = final ? 'ready' : 'running';
  if ($('status').textContent !== badge) {
    $('status').innerHTML = (final ? icon(run.recorded ? 'play' : 'check') : '<i></i>') + badge;
  }
  const first = run.base?.chain[0], last = run.rounds.at(-1);
  const engine = engineName(run.city.executor);
  const plannerName = run.planner?.model || (run.planner?.kind === 'trial' ? t('Manual trial', '指定实验') : t('Adaptive search', '自适应搜索'));
  let text = step('search', t('Locate the bottleneck', '定位瓶颈'), first?.first_full >= 0
    ? t(`${first.from} &rarr; ${first.to} filled at ${clock(first.first_full)}. The queue spread upstream.`,
        `${first.from} &rarr; ${first.to} 在 ${clock(first.first_full)} 达到饱和，车队向上游蔓延。`)
    : run.base ? t('Measured the incident and its upstream queues.', '已测量事故和上游的拥堵情况。') :
      t('Comparing the incident with normal traffic...', '正在对照事故组和无事故组…'), !run.base);
  const plans = run.rounds.reduce((n, r) => n + r.plans, 0);
  if (last) {
    text += step('layers', t('Simulate parallel worlds', '并行模拟'), t(
      `${plans} ${plans === 1 ? 'plan' : 'plans'} &times; ${last.seeds} seeds &middot; ${engine}`,
      `${engine} 并行测试 ${plans} 种方案 &times; ${last.seeds} 组车流。`), !last.rows);
    text += `<div class="dots" role="img" aria-label="${t('Search outcomes', '搜索结果')}">${run.rounds.map(dots).join('')}</div>`;
  }
  if (final?.holdout) {
    const {base, alt} = final.holdout;
    const n = alt.delays.filter((v, i) => v < base.delays[i]).length;
    const delta = percent(change(base.mean_delay, alt.mean_delay));
    text += step('check', run.rounds.length > 1 ? t('Refine & verify', '细化与复验') : t('Verify', '独立复验'),
      t(`${n}/${base.delays.length} new seeds improved &middot; ${delta} delay`,
        `${n}/${base.delays.length} 组新车流改善，延误 ${delta}`));
  } else if (!final && run.base && last?.rows) {
    text += step('target', t('Evaluate the results', '评估模拟结果'), esc(run.notes.at(-1) || run.status), true);
  }
  $('feed').innerHTML = text;
  $('evidence').disabled = !final;
  if (final) {
    const diff = change(final.baseline.mean_delay, final.metrics.mean_delay);
    const label = {trial: t('Trial result', '指定试验'), partial: t('Partial recovery', '部分改善'),
      unchanged: t('No improvement', '未发现改善'), fastest: t('Lowest delay', '最低延误')}[final.reason];
    $('result').classList.toggle('worse', diff > 0);
    $('result').innerHTML = `<div class="verdict">${icon('signal')}${label || t('Recommended change', '推荐干预')}</div>
      <h3>${describe(final.plan[0])}</h3><div class="impact">
      <strong>${percent(diff)}</strong><span>${t('mean delay', '平均延误')}</span></div>
      <div class="origin">${esc(plannerName)} &middot; ${engine} &middot; ${final.seconds}s</div>`;
  } else {
    $('result').classList.remove('worse');
    $('result').innerHTML = `<div class="verdict">${icon('spark')}${esc(plannerName)}</div>
      <p>${esc(last && !last.rows ? hypothesis(last) : run.status || t('Starting experiment...', '正在启动实验…'))}</p>
      <div class="loading"></div>`;
  }
}

function receive(ev) {
  if (ev.type === 'world') {
    const round = run.rounds[ev.round - 1];
    round.delays[ev.job_id] = ev.delay;
    const dot = $(`w${ev.round}-${ev.job_id.replace(':', '-')}`);
    if (dot) dot.style.background = dotColour(ev.delay);
    run.worlds = ev.worlds; run.containers = ev.containers;
    updateStats();
    return;
  }
  switch (ev.type) {
    case 'city': run.city = ev; break;
    case 'status': run.status = ev.text; break;
    case 'baseline': run.base = ev; break;
    case 'planner': run.planner = ev; break;
    case 'thought': run.notes.push(ev.text); break;
    case 'round_start': run.rounds.push({...ev, delays: {}}); break;
    case 'round_done': Object.assign(run.rounds[ev.round - 1], {rows: ev.rows, seconds: ev.seconds}); break;
    case 'candidate': run.alt = ev; break;
    case 'final': run.final = ev; run.alt = ev; break;
    case 'error': throw Error(ev.text);
  }
  if (['baseline', 'round_done', 'final'].includes(ev.type)) {
    run.worlds = ev.worlds; run.containers = ev.containers;
  }
  if (!run.recorded) {
    if (['baseline', 'candidate', 'final'].includes(ev.type)) maps();
    report();
  }
}

function demo(seven = false) {
  run = {...empty(), recorded: true};
  if (seven) run.base = saved.find(ev => ev.type === 'baseline');
  (seven ? trial : saved).forEach(receive);
  $('q').value = questions()[seven ? 1 : 0];
  $('notice').hidden = true;
  layout();
}

async function compare(seven) {
  try {
    if (seven) trial ??= await readRecording('trial');
    if (!controller) demo(seven);
  } catch {
    $('notice').textContent = t('Could not load the recorded trial.', '无法载入指定试验。');
    $('notice').hidden = false;
  }
}

function playDemo() {
  document.querySelector('.focus .expand')?.click();
  view.reset();
  $('measure').value = 'rate';
  updateChart();
  $('speed').value = '60';
  playing = true;
  seek(0);
  controls();
}

async function start() {
  if (controller) return controller.abort();
  if (staticMode) return playDemo();
  const question = $('q').value.trim();
  if (!question) {
    $('q').value = '';
    $('q').reportValidity();
    return;
  }
  $('notice').hidden = true;
  examples(false);
  const previous = run;
  controller = new AbortController();
  run = {...empty(), city: {...previous.city, executor}, base: previous.base,
    status: t('Preparing the two reference simulations...', '正在启动对照组…')};
  controls(); report(); maps();
  try {
    // Read SSE with fetch: a disconnected client must not auto-retry a paid run.
    const response = await fetch('./api/run', {
      method: 'POST', signal: controller.signal, headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question, executor, planner}),
    });
    if (!response.ok) {
      const {detail} = await response.json();
      throw Error(typeof detail === 'string' ? detail : t('Check your experiment settings.', '请检查实验设置。'));
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let partial = '', final;
    while (true) {
      const {done, value} = await reader.read();
      if (done) break;
      const messages = (partial + value).split('\n\n');
      partial = messages.pop();
      for (const msg of messages) {
        if (!msg.startsWith('data: ')) continue;
        const event = JSON.parse(msg.slice(6));
        // The executor may still be shutting down after it produces its result.
        if (event.type === 'final') final = event;
        else receive(event);
      }
    }
    if (!final) throw Error(t('The experiment ended early.', '实验意外中断。'));
    receive(final);
    if (now < run.city.scenario.incident.start || now >= run.city.scenario.duration) seek(2650);
  } catch (err) {
    run = previous;
    $('notice').textContent = err.name === 'AbortError'
      ? t('Stopped. In-flight workers may take a moment to finish. Showing the previous result.', '已停止。正在运行的任务需要片刻结束，当前显示上次结果。')
      : err.message + t(' Showing the previous experiment.', ' 仍显示上次实验结果。');
    $('notice').hidden = false;
    maps(); report();
  } finally {
    controller = null; controls();
  }
}

function examples(open) {
  $('examples').hidden = !open;
  $('suggest').setAttribute('aria-expanded', String(open));
}

function popup(title, body) {
  $('title').textContent = title;
  $('content').innerHTML = body;
  $('dialog').showModal();
  $('content').scrollTop = 0;
}

function inspectJunction(node) {
  if (controller) return;
  view.mark(null);
  const {n, signals} = run.city;
  popup(t('Inspect a signal', '查看信号灯'), `
    <label>${t('Junction', '路口')}<select id="junction">${signals.map((_,i) =>
      `<option value="${i}">${nameOf([Math.floor(i / n), i % n])}</option>`).join('')}</select></label>
    <p id="timing"></p>
    <label>${t('Extend green for', '延长绿灯方向')}
      <select id="axis"><option value="-1">${t('East-west', '东西向')}</option><option value="1">${t('North-south', '南北向')}</option></select></label>
    <label for="delta">${t('Extra seconds', '延长秒数')}<span id="extra"></span></label>
    <input type="range" value="7" min="1" id="delta">
    <p>${t('The other direction loses the same number of seconds. The cycle stays fixed.', '另一方向绿灯减少相同秒数，总周期不变。')}</p>
    ${staticMode ? `<p>${t('Run the Python server to test custom plans.', '启动 Python 服务即可测试自定义方案。')}</p>` :
      `<button class="primary" id="use">${t('Use in question', '填入问题')}${icon('right')}</button>`}`);
  $('junction').value = node[0] * n + node[1];
  const update = () => {
    const signal = signals[+$('junction').value];
    $('timing').textContent = `${t('Original timing', '原始配时')}: ${signal.cycle}s ${t('cycle', '周期')} · ` +
      `${signal.cycle - signal.g_ns}s ${t('east-west', '东西向')} · ${signal.g_ns}s ${t('north-south', '南北向')}`;
    const other = $('axis').value === '-1' ? signal.g_ns : signal.cycle - signal.g_ns;
    $('delta').max = Math.min(30, other - 8);
    $('extra').textContent = `${$('delta').value}s`;
  };
  $('junction').onchange = $('axis').onchange = $('delta').oninput = update;
  update();
  if (staticMode) return;
  $('use').onclick = () => {
    const dir = direction(+$('axis').value), secs = $('delta').value, id = $('junction').selectedOptions[0].text;
    $('q').value = t(`Test ${secs}s more ${dir} green at ${id}.`, `测试 ${id} 路口${dir}绿灯延长 ${secs} 秒。`);
    $('dialog').close(); $('go').focus();
  };
}

function settings() {
  if (staticMode) return popup(t('Recorded experiments', '实验回放'),
    `<p>${t('Both replays were computed locally. To run new experiments or use Modal, start the server from the repository.', '这两个实验均在本地算出。运行新实验或接入 Modal，请从仓库启动 Python 服务。')}</p>
     <a href="https://github.com/ren92022-hub/butterfly-city#run-locally" target="_blank" rel="noopener">GitHub ${icon('up')}</a>`);
  const status = config.modal ? t('SDK profile detected', '已检测到 SDK 配置') : t('Sign-in needed', '需要授权');
  popup(t('Compute settings', '计算设置'), `
    <p>${t('Choose where the next experiment runs. Opening a replay uses no API credits.', '选择下次实验的计算方式。回放不会消耗云端额度。')}</p>
    <label>${t('Simulation', '仿真环境')}<select id="backend">
      <option value="local" ${config.hosted ? 'disabled' : ''}>${engineName('local')}</option>
      <option value="modal" ${config.modal ? '' : 'disabled'}>Modal &middot; ${status}</option></select></label>
    <label>${t('Planner', '规划器')}<select id="planner">
      <option value="adaptive">${t('Adaptive search', '自适应搜索')}</option>
      <option value="claude" ${config.claude ? '' : 'disabled'}>Claude${config.claude ? '' : ' · API key required'}</option>
    </select></label>
    <h3>Modal</h3><p>${t('Each world is a separate Modal function input. A cloud run uses credits and starts only when you choose Run on Modal.', '每个平行世界独立提交给 Modal 函数。仅在点击「在 Modal 运行」时使用云端额度。')}</p>
    ${config.modal ? '' : `<p>${t('From the project folder, authorise in Chrome, then restart the server:', '在项目目录执行命令，在 Chrome 中授权后重启服务：')}</p>
      <code>.venv/bin/modal token new --expires-in 8h</code>`}
    ${config.claude ? '' : `<p>${t('For free-form questions, set ANTHROPIC_API_KEY on the server. Adaptive search works without a key.', '自由提问可在服务器配置 ANTHROPIC_API_KEY。自适应搜索不需要密钥。')}</p>`}
    <button class="primary" id="apply">${t('Done', '确定')}${icon('check')}</button>`);
  $('backend').value = executor;
  $('planner').value = planner;
  $('apply').onclick = () => {
    executor = $('backend').value; planner = $('planner').value;
    controls(); $('dialog').close();
  };
}

function explain() {
  popup(t('How it works', '运行原理'), `
    <h3>${t('One change, two worlds', '一个变量，两个世界')}</h3>
    <p>${t('5,000 drivers share 144 signalised junctions over 50 simulated minutes.', '在 50 分钟的模拟中，5,000 名司机在 144 个路口之间出行。')}</p>
    <p>${t('At 04:00 the eastbound approach to F6 loses 75% of its discharge capacity. The incident stays in both cities. Only one signal can change. Both cities use the same driver-specific trip and dwell sequences.', '第 4 分钟，F6 东向入口通行能力下降 75%。两边都保留事故，只有一个路口的配时可以不同。每名司机在两个世界都使用相同的行程和停留随机序列。')}</p>
    <h3>${t('What is the smallest change?', '如何衡量最小代价？')}</h3>
    <p>${t('The agent tests green splits, offsets and cycle lengths. Cost is seconds changed, with offsets weighted by half. It seeks the cheapest tested plan removing at least 85% of incident-induced delay without worsening any of the three search seeds. Three new seeds check the result.', '测试绿灯分配、相位偏移和周期长度。代价按改动秒数计算，偏移量权重为一半。在试过的方案中，选择消除至少 85% 事故额外延误且三组搜索车流均无恶化的最低代价方案，再用三组新车流复验。')}</p>
    <h3>${t('Reading the replay', '如何读图')}</h3>
    <p>${t('The maps and chart replay seed 0. Traffic marks interpolate 10-second occupancy and crossing samples, not GPS positions. Cards show three-seed means: accrued delay per started trip, completions per minute in the final five minutes and share of links at least 90% full at the end. Throughput on the chart uses a rolling 90-second window.', '地图和曲线回放第 0 组车流，车流依据每 10 秒采样的占用和通过数插值，并非 GPS 轨迹。卡片为三组车流平均值：每次出行累计延误、末 5 分钟每分钟完成行程、末时刻占用率至少 90% 的路段比例。通行曲线为 90 秒滑动窗口。')}</p>
    <p>${t('Pick a junction or use an example question. Drag either map to pan both, click the chart to seek, or press Space to pause. This is a synthetic model, not real-world traffic advice.', '点击路口或选择示例问题。拖动任一地图同步平移，点击曲线跳转，空格暂停。模型使用合成数据，不用于真实交通决策。')}</p>`);
}

function hypothesis(round) {
  if (!zh || run.planner?.kind === 'llm') return round.hypothesis;
  if (run.planner?.kind === 'trial') return '测试指定的信号灯改动';
  return round.round === 1 ? '沿实测排队路径比较单点改动' : '对前两类方案逐秒细化';
}

function evidence() {
  const f = run.final, rows = run.rounds.flatMap(r => r.rows).sort((a, b) => a.mean_delay - b.mean_delay);
  const held = f.holdout;
  const decisions = run.rounds.map(r => `<p><b>${t('Round', '轮次')} ${r.round} &middot; ${r.plans} &times; ${r.seeds} &middot; ${r.seconds}s</b><br>
    ${esc(hypothesis(r))}. ${t('Best mean delay', '最低平均延误')}: ${r.rows[0].mean_delay}s.
    ${describe(r.rows[0].plan[0])}</p>`).join('');
  const link = run.city.dashboard;
  const seven = rows.find(r => r.plan[0].type === 'green_shift' && r.plan[0].delta === -7 && nameOf(r.plan[0].node) === 'F6');
  const seedRows = (group, a, b) => a.delays.map((v, i) => `<tr><td>${group} ${i + 1}</td><td>${fmt(v)}s</td>
    <td>${fmt(b.delays[i])}s</td><td>${percent(change(v, b.delays[i]))}</td></tr>`).join('');
  const reason = {trial: '这是指定条件的对照试验，不是自动优化的推荐。', partial: '未达到恢复目标。此方案为已测试方案中平均延误最低的一种。',
    cheapest: '在三组搜索车流均无恶化，且平均消除至少 85% 事故额外延误的已测试方案中，选择代价最低的方案。',
    fastest: '该方案是已测试方案中平均延误最低的一种。', unchanged: '未发现比原始世界平均延误更低的方案。'};
  popup(t('Experiment results', '实验详情'), `
    <p>${esc(run.recorded ? questions()[f.reason === 'trial' ? 1 : 0] : run.city.question)}</p>
    <h3>${describe(f.plan[0])}</h3><p>${esc(zh && run.planner?.kind !== 'llm' ? reason[f.reason] : f.explanation)}</p>
    <p>${t('Mean delay without the incident', '无事故平均延误')}: ${fmt(f.clean.mean_delay)}s &middot; ${t('Cost', '代价')}: ${f.cost}</p>
    ${seven && f.metrics.label !== seven.label ? `<p class="callout">${t('What about +7s at F6?', 'F6 只延长 7 秒呢？')} ${fmt(seven.mean_delay)}s ${t('mean delay', '平均延误')} (${percent(change(f.baseline.mean_delay, seven.mean_delay))}).
      <button id="seven">${t('Replay +7s', '回放 +7 秒')}${icon('right')}</button></p>` : ''}
    <table aria-label="${t('Mean delay per demand seed', '各组车流平均延误')}"><thead><tr><th>${t('Demand', '车流')}</th><th>${t('Original', '原始')}</th><th>${t('Intervention', '干预')}</th><th>${t('Change', '变化')}</th></tr></thead>
    <tbody>${seedRows(t('Search', '搜索'), f.baseline, f.metrics)}${held ? seedRows(t('Unseen', '复验'), held.base, held.alt) : ''}</tbody></table>
    <h3>${engineName(run.city.executor)} &middot; ${f.worlds} ${t('worlds', '个世界')}</h3>
    ${link?.startsWith('https://modal.com/') ? `<a href="${esc(link)}" target="_blank" rel="noopener">Modal dashboard ${icon('up')}</a>` : ''}
    <p>${t('Six reference worlds and three per candidate. The selected change gets six more worlds for verification. Map replays do not count.', '六个基准世界，每个方案三组车流，最终改动另有三对复验。回放不重复计数。')}</p>${decisions}
    ${run.notes.map(note => `<p>${esc(note)}</p>`).join('')}
    <button class="secondary" id="download">${icon('download')}${t('Download all results', '下载完整实验结果')}</button>
    <h3 id="tested">${rows.length} ${t(rows.length === 1 ? 'tested plan' : 'tested plans', '种已测试方案')}</h3>
    <table aria-labelledby="tested"><thead><tr><th>${t('Change', '改动')}</th><th>${t('Cost', '代价')}</th><th>${t('Delay', '延误')}</th><th>${t('Worst', '最差')}</th></tr></thead>
    <tbody>${rows.map(r => {
      const a = r.plan[0];
      return `<tr ${r.label === f.label ? 'class="selected"' : ''}><td>${nameOf(a.node)} ${a.type === 'green_shift' ? direction(a.delta) : setting(a.type)} ${adjustment(a)}</td>
        <td>${r.cost}</td><td>${fmt(r.mean_delay)}s</td><td>${fmt(r.worst_delay)}s</td></tr>`;
    }).join('')}</tbody></table>`);
  if ($('seven')) $('seven').onclick = () => {
    $('dialog').close(); compare(true);
  };
  $('download').onclick = () => {
    const json = JSON.stringify({question: run.city.question, scenario: run.city.scenario, executor: run.city.executor,
      planner: run.planner, recorded: run.recorded, plan: f.plan, baseline: f.baseline, clean: f.clean, chosen: f.metrics,
      holdout: held, rounds: run.rounds, worlds: f.worlds, upstream: run.base.chain}, null, 2);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([json], {type: 'application/json'}));
    a.download = 'butterfly-experiment.json';
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
}

function seek(time) {
  now = Math.min(run.city.scenario.duration, Math.max(0, time));
  dirty = true;
}

function tick(ts) {
  requestAnimationFrame(tick);
  if (!run?.base || document.hidden || $('dialog').open) { lastPaint = ts; return; }
  if (ts - lastPaint < 30 && !dirty) return;
  const duration = run.city.scenario.duration;
  if (playing) {
    now += Math.min(120, ts - lastPaint) / 1000 * Number($('speed').value);
    if (now >= duration) {
      seek(duration); playing = false; controls();
    }
  }
  lastPaint = ts;
  if (!playing && !dirty) return;
  dirty = false;
  const time = clock(now);
  if ($('clock').textContent !== time) {
    $('clock').textContent = time;
    $('scrub').value = Math.floor(now);
    $('scrub').setAttribute('aria-valuetext', time);
  }
  $('scrub').style.setProperty('--progress', `${now / duration * 100}%`);
  view.draw(run.city, run.base, run.alt, now);
  drawChart($('chart'), curves, run.city.scenario, chartTime ?? now, t('Incident', '事故'));
  const i = Math.round(now / run.city.scenario.frame_every);
  $('chart').ariaLabel = `${$('measure').selectedOptions[0].text} ${time}: ${curves[0][i]} / ${curves[1][i] ?? '-'}`;
}

function events() {
  $('ask').onsubmit = e => { e.preventDefault(); start(); };
  $('q').onkeydown = e => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
      e.preventDefault();
      $('ask').requestSubmit();
    }
  };
  $('suggest').onclick = () => examples($('examples').hidden);
  $('examples').onclick = e => {
    if (!e.target.matches('button')) return;
    if (staticMode) {
      examples(false);
      return compare(e.target.textContent === questions()[1]);
    }
    $('q').value = e.target.textContent;
    examples(false); $('q').focus();
  };
  document.addEventListener('click', e => {
    if (!e.target.closest('#examples, #suggest')) examples(false);
  });
  $('language').onclick = () => {
    const i = questions().indexOf($('q').value);
    zh = !zh;
    try { localStorage.setItem('butterfly-language', zh ? 'zh' : 'en'); } catch { /* Session only. */ }
    if (i !== -1) $('q').value = questions()[i];
    layout();
  };
  $('engine').onclick = settings;
  $('about').onclick = explain;
  $('close').onclick = () => $('dialog').close();
  $('dialog').onclick = e => { if (e.target === $('dialog')) $('dialog').close(); };
  $('evidence').onclick = evidence;
  $('replay').onclick = () => { demo(); playDemo(); };
  $('trial').onclick = () => compare(run.recorded && run.final.reason !== 'trial');
  $('play').onclick = () => {
    if (now >= run.city.scenario.duration) seek(0);
    playing = !playing; controls();
  };
  $('restart').onclick = () => seek(0);
  $('scrub').oninput = e => seek(+e.target.value);
  $('incident').onclick = () => seek(run.city.scenario.incident.start);
  $('measure').onchange = updateChart;
  $('in').onclick = () => { view.zoom = Math.min(3, view.zoom * 1.32); dirty = true; };
  $('out').onclick = () => { view.zoom = Math.max(.62, view.zoom / 1.32); dirty = true; };
  $('center').onclick = () => { view.reset(); dirty = true; };
  $('worlds').addEventListener('pointermove', () => { dirty = true; });
  new ResizeObserver(() => { dirty = true; }).observe($('worlds'));
  $('chart').onclick = e => seek(chartPosition($('chart'), e.offsetX) * run.city.scenario.duration);
  $('chart').onpointermove = e => {
    const sc = run.city.scenario;
    chartTime = Math.round(chartPosition($('chart'), e.offsetX) * sc.duration / sc.frame_every) * sc.frame_every;
    const i = chartTime / sc.frame_every;
    const tip = $('tooltip');
    tip.innerHTML = `${clock(chartTime)} <b>${curves[0][i]}</b> <b>${curves[1][i] ?? '&ndash;'}</b>`;
    tip.style.left = `${Math.min($('chart').clientWidth - 142, Math.max(0, e.offsetX - 65))}px`;
    tip.hidden = false; dirty = true;
  };
  $('chart').onpointerleave = () => { chartTime = null; $('tooltip').hidden = true; dirty = true; };
  document.onkeydown = e => {
    if ($('dialog').open) return;
    if (e.key === 'Escape') { examples(false); document.querySelector('.focus .expand')?.click(); }
    if (e.target !== document.body) return;
    if (e.code === 'Space') { e.preventDefault(); $('play').click(); }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') seek(now + (e.key === 'ArrowRight' ? 30 : -30));
  };
}

async function readRecording(name) {
  const data = await fetch(`./${name}.json.gz`).then(r => r.arrayBuffer());
  const raw = new Uint8Array(data);
  return raw[0] === 31 && raw[1] === 139
    ? await new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'))).json()
    : JSON.parse(new TextDecoder().decode(data));
}

async function load() {
  const replayOnly = new URLSearchParams(location.search).has('replay');
  [config, saved] = await Promise.all([
    replayOnly ? null : fetch('./api/config').then(r => r.ok ? r.json() : null).catch(() => null),
    readRecording('replay'),
  ]);
  staticMode = !config;
  executor = config?.executor ?? 'local'; planner = config?.claude ? 'claude' : 'adaptive';
  createMaps(); events(); demo();
  $('go').disabled = false;
  requestAnimationFrame(tick);
}

load().catch(err => {
  $('notice').hidden = false;
  $('notice').textContent = `Unable to open replay: ${err.message}`;
});
