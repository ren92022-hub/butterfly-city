import {nameOf} from './city.js';

export const $ = id => document.getElementById(id);
export const icon = id => `<svg class="icon" aria-hidden="true"><use href="./icons.svg#${id}"/></svg>`;
export const esc = value => String(value).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
export const fmt = x => Number(x).toFixed(1);
export const change = (a, b) => a ? 100 * (b - a) / a : 0;
export const percent = v => `${v > 0 ? '+' : ''}${v.toFixed(v && Math.abs(v) < .05 ? 2 : 1)}%`;
export let zh = false;
try { zh = localStorage.getItem('butterfly-language') === 'zh'; } catch { /* Embedded preview. */ }
export const t = (en, cn) => zh ? cn : en;

export function switchLanguage() {
  zh = !zh;
  try { localStorage.setItem('butterfly-language', zh ? 'zh' : 'en'); } catch { /* Session only. */ }
}

export const engineName = mode => mode === 'modal' ? 'Modal' : t('Local CPU', '本地 CPU');
export const direction = delta => delta < 0 ? t('east-west', '东西向') : t('north-south', '南北向');
export const setting = kind => kind === 'offset' ? t('offset', '偏移') : t('cycle', '周期');
export const adjustment = a => a.type === 'green_shift' ? `+${Math.abs(a.delta)}s` : `${a.delta > 0 ? '+' : ''}${a.delta}s`;
export const shortPlan = a => !a ? t('No change', '不调整') :
  `${nameOf(a.node)} ${a.type === 'green_shift' ? direction(a.delta) : setting(a.type)} ${adjustment(a)}`;

export function dashboard(city, label) {
  return city.executor === 'modal' && city.dashboard?.startsWith('https://modal.com/')
    ? `<a href="${esc(city.dashboard)}" target="_blank" rel="noopener">${label}${icon('up')}</a>` : '';
}
