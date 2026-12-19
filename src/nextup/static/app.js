(() => {
  const form = document.getElementById('plan-form');
  const errorBox = document.getElementById('error');
  const result = document.getElementById('result');
  const button = form.querySelector('button');

  const fmtDate = iso => new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  const fmtNum = n => n.toLocaleString();
  const resourceName = { gold: 'gold', elixir: 'elixir', dark_elixir: 'dark elixir' };

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  }

  function cell(text) {
    const td = document.createElement('td');
    td.textContent = text;
    return td;
  }

  function render(plan) {
    const summary = document.getElementById('summary');
    summary.textContent = plan.finish_at
      ? `Everything finishes ${fmtDate(plan.finish_at)}, in about ${plan.days} days.`
      : 'Nothing left to upgrade for this goal.';
    if (plan.unfinished) {
      summary.textContent += plan.out_of_loot
        ? ` ${plan.unfinished} upgrades can't be afforded without more income: add play time, or the loot you have now.`
        : ` ${plan.unfinished} upgrades couldn't be fitted in within 10 years: try more play time.`;
    }

    const notes = [`Planned for ${plan.builders} builders.`, `Game data from ${fmtDate(plan.data_loaded_at)}.`,
      'Loot per hour is a rough estimate.'];
    if (plan.unknown_items) notes.push(`${plan.unknown_items} items in your export aren't in the game data yet and were skipped.`);
    document.getElementById('notes').textContent = notes.join(' ');

    const container = document.getElementById('builders');
    container.replaceChildren();
    const byBuilder = new Map();
    for (const step of plan.steps) {
      if (!byBuilder.has(step.builder)) byBuilder.set(step.builder, []);
      byBuilder.get(step.builder).push(step);
    }
    for (const [builder, steps] of [...byBuilder.entries()].sort((a, b) => a[0] - b[0])) {
      const details = document.createElement('details');
      details.open = builder === 1;
      const summaryEl = document.createElement('summary');
      summaryEl.textContent = `Builder ${builder} · ${steps.length} upgrades`;
      const table = document.createElement('table');
      const head = table.createTHead().insertRow();
      for (const h of ['Upgrade', 'Start', 'Done', 'Cost']) {
        const th = document.createElement('th');
        th.scope = 'col';
        th.textContent = h;
        head.appendChild(th);
      }
      const body = table.createTBody();
      for (const s of steps) {
        const row = body.insertRow();
        row.append(
          cell(`${s.name} ${s.from_level === 0 ? 'build' : s.from_level} → ${s.to_level}`),
          cell(fmtDate(s.start_at)),
          cell(fmtDate(s.end_at)),
          cell(s.cost ? `${fmtNum(s.cost)} ${resourceName[s.resource]}` : 'free'),
        );
      }
      details.append(summaryEl, table);
      container.appendChild(details);
    }
    result.hidden = false;
  }

  form.addEventListener('submit', async event => {
    event.preventDefault();
    errorBox.hidden = true;
    const f = new FormData(form);
    let exported;
    try {
      exported = JSON.parse(f.get('export'));
    } catch {
      showError("That doesn't look like a village export. Paste the JSON exactly as the game copies it.");
      return;
    }
    const num = name => Number(f.get(name) || 0);
    const payload = {
      export: exported,
      builders: f.get('builders') ? num('builders') : null,
      play_minutes_per_day: num('play_minutes_per_day'),
      checkins_per_day: num('checkins_per_day'),
      goal: f.get('goal'),
      resources: { gold: num('gold'), elixir: num('elixir'), dark_elixir: num('dark_elixir') },
      gold_pass: f.get('gold_pass') === 'on',
    };
    button.disabled = true;
    button.textContent = 'Planning…';
    try {
      const res = await fetch('/api/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showError(typeof data.detail === 'string' ? data.detail : 'Something went wrong. Please try again.');
        return;
      }
      render(data);
      result.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch {
      showError("Couldn't reach the planner. Please try again.");
    } finally {
      button.disabled = false;
      button.textContent = 'Make my plan';
    }
  });
})();
