async function startTask() {
  const goal = document.getElementById('goal').value.trim();
  const hours = parseFloat(document.getElementById('hours').value || '0.5');
  const target = parseInt(document.getElementById('target').value || '20');
  const years_back = parseInt(document.getElementById('years_back').value || '5');
  const allowed_types = document.getElementById('allowed_types').value.trim();
  const out_root = document.getElementById('out_root').value.trim() || './outputs';
  const openai_key = document.getElementById('openai_key').value.trim();
  const s2_key = document.getElementById('s2_key').value.trim();
  const mailto = document.getElementById('mailto').value.trim();
  const sources = Array.from(document.querySelectorAll('.src:checked')).map(x => x.value);
  const res = await fetch('/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ goal, hours, target, years_back, allowed_types, out_root, openai_key, s2_key, mailto, sources })
  });
  const data = await res.json();
  if (!data.ok) {
    document.getElementById('status').innerText = '启动失败: ' + (data.error || 'unknown');
    return;
  }
  const taskId = data.task_id;
  document.getElementById('status').innerText = '任务已启动: ' + taskId;
  pollStatus(taskId);
}

async function pollStatus(taskId) {
  const el = document.getElementById('status');
  const timer = setInterval(async () => {
    const r = await fetch('/status/' + taskId);
    const s = await r.json();
    if (!s.ok) {
      el.innerText = '查询失败';
      clearInterval(timer);
      return;
    }
    const info = s;
    let base = `状态: ${info.status}, 下载: ${info.downloaded || 0}, 层级: ${info.tier_idx ?? '-'}\n目录: ${info.task_dir || ''}`;
    if (info.translated_goal) {
      base += `\n翻译后主题: ${info.translated_goal}`;
    }
    if (info.message) {
      base += `\n提示: ${info.message}`;
    }
    if (info.error) {
      base += `\n错误: ${info.error}`;
    }
    if (info.trace) {
      base += `\n堆栈: ${info.trace}`;
    }
    if (info.last_event) {
      base += `\n最近事件: ${info.last_event}`;
    }
    if (info.pool_size !== undefined) {
      base += `\n候选池: ${info.pool_size}`;
    }
    if (info.logs_tail && info.logs_tail.length) {
      base += `\n最近日志:\n - ` + info.logs_tail.join(`\n - `);
    }
    el.innerText = base;
    if (info.status === 'done' || info.status === 'error') {
      clearInterval(timer);
    }
  }, 2000);
}

document.getElementById('start').addEventListener('click', startTask);

