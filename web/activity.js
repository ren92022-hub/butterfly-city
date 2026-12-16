import {clock} from './chart.js';
import {nameOf} from './city.js';
import {$, icon, esc, fmt, t, change, percent, adjustment, shortPlan, dashboard, engineName} from './labels.js';

function diagnosis(run) {
  const incident = run.city.scenario.incident, link = run.base?.chain[0];
  const site = nameOf(incident.node), loss = Math.round((1 - incident.capacity_factor) * 100);
  const title = t(`${site} lost ${loss}% of eastbound capacity`, `${site} 东向通行能力下降 ${loss}%`);
  const detail = link?.first_full >= 0
    ? t(`The queue reached ${link.from} at ${clock(link.first_full)}.`, `${clock(link.first_full)} 排队蔓延至上游 ${link.from}。`)
    : run.base ? t('The approach never filled in seed 0.', '第 0 组车流中，该路段未饱和。')
      : t('Compare traffic with and without the incident.', '对比事故和无事故车流。');
  return {title, detail};
}

function proposal(run, round) {
  const refine = round.round > 1 && run.planner?.kind === 'adaptive';
  const question = run.city.request?.fastest ? t('Can we cut delay further?', '还能降低延误吗？') :
    t('Can a smaller change work?', '改动能否更小？');
  const title = refine ? question :
    t(`Round ${round.round} · ${round.worlds} jobs`, `第 ${round.round} 轮 · ${round.worlds} 个任务`);
  const batch = t(`${round.plans} ${round.plans === 1 ? 'plan' : 'plans'} × ${round.seeds} patterns`,
    `${round.plans} 种方案 × ${round.seeds} 组车流`);
  const detail = refine ? t(`Round ${round.round} · ${round.plans} × ${round.seeds} = ${round.worlds} jobs in 1s steps`,
    `第 ${round.round} 轮逐秒细化：${round.plans} × ${round.seeds} = ${round.worlds} 个任务`) : batch;
  return {title, detail};
}

function winner(run, round) {
  const best = round.rows[0], label = shortPlan(best.plan[0]);
  const delay = `${fmt(run.base.metrics.mean_delay)}s → ${fmt(best.mean_delay)}s`;
  return {title: t(`Round ${round.round} result · ${label}`, `第 ${round.round} 轮结果 · ${label}`),
    detail: t(`${label}: ${delay}`, `${label}：${delay}`), best};
}

function choice(run) {
  const f = run.decision, action = f.plan[0], target = run.base.target;
  const leader = run.rounds[0].rows[0];
  const sameFamily = a => a.type === action.type && nameOf(a.node) === nameOf(action.node) &&
    Math.sign(a.delta) === Math.sign(action.delta);
  if (f.reason === 'cheapest') {
    const swap = sameFamily(leader.plan[0]) && leader.cost > f.cost;
    const title = swap ? t(`Choose ${adjustment(action)} over ${adjustment(leader.plan[0])}`,
      `选 ${adjustment(action)}，而非 ${adjustment(leader.plan[0])}`) : t('Lowest qualifying cost', '代价最低的达标方案');
    const less = run.rounds.flatMap(r => r.rows).find(({plan: [a]}) =>
      sameFamily(a) && Math.abs(a.delta) === Math.abs(action.delta) - 1);
    const detail = less && less.mean_delay > target
      ? t(`${adjustment(less.plan[0])} missed the ${fmt(target)}s limit at ${fmt(less.mean_delay)}s.`,
        `${adjustment(less.plan[0])} 延误 ${fmt(less.mean_delay)}s，高于 ${fmt(target)}s 上限。`)
      : t(`Delay ≤ ${fmt(target)}s. No search pattern got worse.`, `延误不超过 ${fmt(target)}s，搜索车流均无恶化。`);
    return {title, detail, less};
  }
  const title = {
    trial: t('Requested trial', '指定实验'), fastest: t('Lowest measured delay', '实测延误最低'),
    unchanged: t('Keep the current timing', '维持原配时'), partial: t('Recovery target missed', '未达恢复目标'),
  }[f.reason];
  return {title, detail: `${shortPlan(action)} · ${fmt(f.metrics.mean_delay)}s`};
}

function validation({base, alt}) {
  const n = alt.delays.filter((v, i) => v < base.delays[i]).length, pairs = base.delays.length;
  const delta = percent(change(base.mean_delay, alt.mean_delay));
  return {title: t(`${n}/${pairs} unseen patterns improved`, `${n}/${pairs} 组未见车流改善`),
    detail: `${pairs * 2} ${t('jobs', '个任务')} · ${fmt(base.mean_delay)}s → ${fmt(alt.mean_delay)}s (${delta})`};
}

export function activity(run) {
  const steps = [];
  const add = (symbol, {title, detail}, active = false) => steps.push(
    `<li class="step${active ? ' current' : ''}"><div>${icon(symbol)}</div><div><h3>${esc(title)}</h3><p>${esc(detail)}</p></div></li>`);
  add('search', diagnosis(run), !run.base);
  for (const round of run.rounds) {
    const step = proposal(run, round);
    if (round.rows && (round.round === 1 || run.planner.kind === 'llm')) {
      step.title = t(`Round ${round.round} · ${step.detail} = ${round.worlds} jobs`,
        `第 ${round.round} 轮 · ${step.detail} = ${round.worlds} 个任务`);
      step.detail = winner(run, round).detail;
    }
    add(round.round === 1 ? 'layers' : 'target', step, !round.rows);
  }
  if (run.decision) add('signal', choice(run));
  if (run.final?.holdout) add('check', validation(run.final.holdout));
  return steps.join('');
}

export function measurements(base, alt, label, reference = t('Original', '原始')) {
  const data = [
    [t('Mean delay', '平均延误'), r => `${fmt(r.mean_delay)}s`],
    [t('Trips/min · last 5 min', '末 5 分钟每分钟行程'), r => fmt(r.throughput_end)],
    [t('Jammed roads at end', '终局拥堵路段'), r => `${fmt(100 * r.jammed_end)}%`],
    [t('Completed trips', '完成行程'), r => r.completed.toLocaleString('en')],
  ];
  return `<table class="measurements"><thead><tr><th scope="col">${t('Three-pattern mean', '三组车流均值')}</th>
    <th scope="col">${reference}</th><th scope="col">${esc(label)}</th></tr></thead>
    <tbody>${data.map(([title, metric]) => `<tr><th scope="row">${title}</th><td>${metric(base)}</td><td>${metric(alt)}</td></tr>`).join('')}</tbody></table>`;
}

export function benchmark(run) {
  const f = run.final;
  const b = run.city.benchmark;
  if (!b || !run.recorded) {
    const link = dashboard(run.city, t('Open Modal dashboard', '打开 Modal 控制台'));
    if (f.total_seconds == null) return link;
    const timings = run.jobs.map(job => job.sim_seconds).filter(Number.isFinite);
    const mean = timings.length === f.worlds && timings.length ?
      (timings.reduce((sum, seconds) => sum + seconds, 0) / timings.length).toFixed(3) : null;
    return `${link}<h3>${t('Execution time', '运行时间')}</h3>
      <p>${t(`Executor setup: ${f.startup_seconds}s · Agent: ${f.seconds}s · Total with shutdown: ${f.total_seconds}s.`,
        `启动执行器 ${f.startup_seconds}s · 实验 ${f.seconds}s · 含收尾全程 ${f.total_seconds}s。`)}<br>
        ${t(`Agent time includes ${f.batch_seconds}s waiting for scored batches and ${f.render_seconds}s for ${f.render_calls} map renders. Batches include worker startup and transfer.`,
          `实验包含计分批次 ${f.batch_seconds}s 和 ${f.render_calls} 次地图生成 ${f.render_seconds}s。批次用时包含工作进程启动和传输。`)}
        ${mean ? t(`Simulation alone averaged ${mean}s per scored world on its worker. These times overlap.`,
          `单个计分世界在工作进程内的平均仿真耗时为 ${mean}s。并行任务的耗时不能直接相加。`) : ''}</p>`;
  }
  const local = b.local;
  const speedup = (local.total_seconds / b.total_seconds).toFixed(2);
  const cpu = (b.container_seconds * b.cpu_per_container * b.approx_cpu_rate_usd).toFixed(4);
  const shots = [
    ['metrics', t('Container scale-up and concurrent calls', '容器扩缩与并发调用'), 2010, 1152],
    ['calls', t('Individual function calls and execution times', '逐条调用与耗时'), 1608, 939],
    ['app', t('Finished app with zero live containers', '应用已停止，存活容器为零'), 2141, 633],
  ];
  return `<h3 id="modal-receipt" tabindex="-1">${t('Modal dashboard history', 'Modal 控制台历史记录')}</h3>
    <p>${esc(b.started_utc.slice(0, 19).replace('T', ' '))} UTC · ${esc(b.commit.slice(0, 7))}<br>
      ${esc(b.app_id)} · ${dashboard(run.city, t('Open in Modal', '打开 Modal'))}</p>
    <p>${t(`${b.function_calls} calls: ${f.worlds} scored worlds + ${f.render_calls} map renders. ${f.containers} of ${b.container_records} containers processed inputs. The others started but took no jobs.`,
      `${b.function_calls} 次调用：${f.worlds} 个计分世界，另有 ${f.render_calls} 次地图重绘。${b.container_records} 条容器记录中有 ${f.containers} 个实际处理任务，其余未收到输入。`)}</p>
    <div class="captures">${shots.map(([id, label, w, h]) => `<a href="./modal-${id}.webp" target="_blank" rel="noopener">
      <img src="./modal-${id}.webp" width="${w}" height="${h}" alt=""><span>${label}${icon('up')}</span></a>`).join('')}</div>
    <h3>${t('Same experiment, two backends', '同一实验，两种计算环境')}</h3>
    <table><thead><tr><th scope="col">${t('Measured time', '实测耗时')}</th><th scope="col">${esc(local.cpu)} · ${local.workers} ${t('workers', '进程')}</th><th scope="col">Modal</th></tr></thead>
    <tbody>${[[t('Executor setup', '启动执行器'), local.startup_seconds, b.startup_seconds],
      ...run.rounds.map((r, i) => [t(`Round ${r.round}`, `第 ${r.round} 轮`), local.round_seconds[i], r.seconds]),
      [t('Agent incl. both rounds', '智能体（含两轮）'), local.agent_seconds, f.seconds],
      [t('Save and shut down', '保存与收尾'), (local.total_seconds - local.agent_seconds - local.startup_seconds).toFixed(2),
        (b.total_seconds - f.seconds - b.startup_seconds).toFixed(2)],
      [t('End to end', '全流程'), local.total_seconds, b.total_seconds]].map(([label, a, c]) =>
      `<tr><th scope="row">${label}</th><td>${a}s</td><td>${c}s</td></tr>`).join('')}</tbody></table>
    <p>${t(`Local / Modal: ${speedup}× end to end in this one pair, including setup and teardown. Lazy worker startup counts towards agent time. All ${f.plans} plans, holdouts and replay frames matched.`,
      `单次配对全程耗时比（本地 / Modal）：${speedup} 倍，含启动和收尾。按需启动工作进程计入实验时间。${f.plans} 个方案、复验和回放帧完全一致。`)}</p>
    <p>${t(`CPU-only estimate: $${cpu} for about ${b.container_seconds} container-seconds at $${b.approx_cpu_rate_usd}/core/s. Excludes memory, network and credits. Not a bill.`,
      `仅估算 CPU：约 ${b.container_seconds} 容器秒 × $${b.approx_cpu_rate_usd}/核秒 ≈ $${cpu}。不含内存、网络和赠金，不是账单。`)}
      <a href="https://modal.com/pricing" target="_blank" rel="noopener">${t('Rates', '定价')}${icon('up')}</a></p>`;
}

export function jobLabel(run, job) {
  const [index, seed] = job.job_id.split(':');
  const action = job.round && run.rounds[job.round - 1].actions?.[index];
  const plan = action ? shortPlan(action) : {base: t('Original', '原始'), clean: t('No incident', '无事故'),
    alt: t('Intervention', '干预')}[index] ?? job.job_id;
  const worker = (run.city.executor === 'modal' ? 'C' : 'P') + String(job.worker).padStart(2, '0');
  return `${worker} · ${plan} · ${t('seed', '车流')} ${seed} · ${fmt(job.delay)}s`;
}

// Only search jobs have individual receipts in the original cloud recording.
// Pause at decisions; never infer a wall-clock time from a job's position.
function stages(run) {
  const base = run.base, f = run.final;
  const list = [{...diagnosis(run), worlds: base.worlds, workers: base.containers,
    body: measurements(base.clean, base.metrics, t('Incident', '事故'), t('No incident', '无事故'))}];
  for (const r of run.rounds) {
    const jobs = run.jobs.filter(j => j.round === r.round);
    const result = winner(run, r);
    if (jobs.length) list.push({...proposal(run, r), jobs, worlds: r.returned - jobs.length, workers: list.at(-1).workers});
    list.push({...result, worlds: r.returned, workers: r.containers,
      detail: t(`${r.worlds} results in ${r.seconds}s. Lowest mean delay: ${fmt(result.best.mean_delay)}s.`,
        `${r.seconds}s 内收到 ${r.worlds} 个结果，最低平均延误 ${fmt(result.best.mean_delay)}s。`),
      body: measurements(f.baseline, result.best, shortPlan(result.best.plan[0]))});
  }
  const pick = choice(run);
  let body = measurements(f.baseline, f.metrics, shortPlan(f.plan[0]));
  if (f.reason === 'cheapest') {
    // Compare the measured leaders with the nearest smaller change, not a hand-picked answer.
    const options = new Map();
    for (const row of [...run.rounds.map(r => r.rows[0]), f.metrics, pick.less]) {
      if (row) options.set(row.label, row);
    }
    body = `<table class="alternatives"><thead><tr><th scope="col">${t('Change', '方案')}</th>
      <th scope="col">${t('Cost', '代价')}</th><th scope="col">${t('Delay', '延误')}</th>
      <th scope="col">${t('Target', '达标')}</th></tr></thead>
      <tbody>${[...options.values()].map(row => {
        const passes = row.mean_delay <= base.target && row.mean_delay < f.baseline.mean_delay &&
          row.delays.every((delay, i) => delay <= f.baseline.delays[i]);
        return `<tr${row.label === f.label ? ' class="selected"' : ''}><th scope="row">${shortPlan(row.plan[0])}</th>
          <td>${row.cost}</td><td>${fmt(row.mean_delay)}s</td>
          <td>${row.label === f.label ? t('Chosen', '选中') : passes ? t('Pass', '通过') : t('Miss', '未达标')}</td></tr>`;
      }).join('')}</tbody></table>
      <p>${t(`Minimise cost while removing ≥${run.city.recovery * 100}% of extra delay. No search pattern can get worse.`,
        `消除至少 ${run.city.recovery * 100}% 的事故额外延误，各组搜索车流均无恶化，并使代价最小。`)}</p>`;
  }
  list.push({...pick, body, worlds: list.at(-1).worlds, workers: list.at(-1).workers});
  if (f.holdout) list.push({...validation(f.holdout), worlds: f.worlds, workers: f.containers,
    body: measurements(f.holdout.base, f.holdout.alt, t('Unseen · change', '复验 · 干预'))});
  let index = 0;
  for (const stage of list) {
    stage.start = index;
    index += (stage.jobs?.length ?? 0) + 1;
    stage.end = index - 1;
  }
  return list;
}

export function searchReplay(run, popup) {
  const steps = stages(run), last = steps.at(-1).end, cloud = run.city.executor === 'modal';
  const engine = engineName(run.city.executor);
  popup(t(`${engine} · Search replay`, `${engine} · 搜索回放`), `
    <div class="trace-head"><span>${run.jobs.length ? t('Recorded return order · edited pace', '按实际返回顺序回放 · 非原速') :
      t('Round summaries · no individual returns recorded', '按轮次回放 · 未记录逐条返回')}</span>
      ${dashboard(run.city, t('Dashboard', '控制台'))}</div>
    <div class="trace-controls">
      <button class="icon-btn" id="trace-prev" aria-label="${t('Previous stage', '上一步')}">${icon('right')}</button>
      <button class="icon-btn" id="trace-play"></button>
      <button class="icon-btn" id="trace-next" aria-label="${t('Next stage', '下一步')}">${icon('right')}</button>
      <input id="trace-seek" aria-label="${t('Search events', '搜索事件')}" type="range" min="0" max="${last}" value="0">
      <span id="trace-stage"></span>
    </div>
    <div id="trace-body">
      <h3 id="trace-title" aria-live="polite" aria-atomic="true"></h3><p id="trace-detail"></p>
      <div id="trace-data"></div>
    </div>
    <div class="trace-foot"><strong id="trace-count"></strong><span>${t('Agent time', '实验用时')} ${run.final.seconds}s</span></div>`);
  const slider = $('trace-seek'), play = $('trace-play');
  let stage, cursor, timer;

  function seek(position) {
    cursor = Math.min(last, Math.max(0, position));
    slider.value = cursor;
    const step = steps.find(item => cursor <= item.end);
    const i = steps.indexOf(step), n = cursor - step.start;
    if (step !== stage) {
      stage = step;
      $('trace-stage').textContent = `${i + 1}/${steps.length}`;
      $('trace-prev').disabled = !i;
      $('trace-next').disabled = i === steps.length - 1;
      $('trace-title').textContent = step.title;
      $('trace-detail').textContent = step.detail;
      $('trace-data').innerHTML = step.body ?? `
        <label for="trace-progress">${engine} · ${cloud ? 'simulate_world' : 'simulate'} <strong id="trace-total"></strong></label>
        <progress id="trace-progress" max="${step.jobs.length}" value="0"></progress>
        <p>${t('Latest returns · delay per trip', '最新返回 · 每次出行延误')}</p>
        <ol id="receipts"></ol>`;
    }
    let receipt;
    if (step.jobs) {
      receipt = step.jobs[n - 1];
      $('trace-total').textContent = `${n} / ${step.jobs.length}`;
      $('trace-progress').value = n;
      $('receipts').innerHTML = step.jobs.slice(Math.max(0, n - 4), n).reverse().map(j =>
        `<li><span>${esc(j.job_id)}</span>${esc(jobLabel(run, j))}</li>`).join('') ||
        `<li>${t('Batch submitted. Waiting for results.', '批次已提交，等待返回。')}</li>`;
    }
    const units = cloud ? t('containers seen', '个容器已返回') : t('workers seen', '个本地进程已返回');
    $('trace-count').textContent = `${receipt?.worlds ?? step.worlds} ${t('worlds', '个世界')} · ${receipt?.containers ?? step.workers} ${units}`;
    slider.setAttribute('aria-valuetext', `${step.title}, ${$('trace-count').textContent}`);
  }

  function pause() {
    clearTimeout(timer);
    timer = null;
    play.innerHTML = icon('play');
    play.ariaLabel = t('Play search', '播放搜索');
  }
  function advance() {
    if (cursor === last || document.hidden) return pause();
    const duration = stage.jobs ? 6500 / stage.jobs.length : 3500;
    timer = setTimeout(() => { seek(cursor + 1); advance(); }, duration);
  }
  play.onclick = () => {
    if (timer) return pause();
    if (cursor === last) seek(0);
    play.innerHTML = icon('pause');
    play.ariaLabel = t('Pause search', '暂停搜索');
    advance();
  };
  slider.oninput = () => { pause(); seek(+slider.value); };
  $('trace-prev').onclick = () => { pause(); seek(steps[steps.indexOf(stage) - 1].start); };
  $('trace-next').onclick = () => { pause(); seek(stage.end + 1); };
  $('dialog').addEventListener('close', pause, {once: true});
  seek(0);
  pause();
  if (!matchMedia('(prefers-reduced-motion: reduce)').matches) play.click();
}
