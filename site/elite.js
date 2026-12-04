"use strict";

const el = id => document.getElementById(id);
const stamp = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/Chicago", month: "short", day: "numeric", hour: "numeric",
  minute: "2-digit", timeZoneName: "short"
});
const leagues = {
  "mens-college-basketball": "Men’s College Basketball",
  "womens-college-basketball": "Women’s College Basketball",
  nba: "NBA"
};

function add(parent, tag, value) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  parent.append(node);
  return node;
}

function link(parent, url, label) {
  if (!url?.startsWith("https://")) return;
  const node = add(parent, "a", label);
  node.href = url;
}

function evidence(container, row) {
  for (const [category, item] of Object.entries(row.evidence)) {
    const line = add(container, "li", `${category} · ${item.points} · ${item.finding} `);
    item.sources.forEach((url, i) => {
      if (i) line.append(" · ");
      link(line, url, `Source ${i + 1}`);
    });
  }
}

function showReceipts(data) {
  const day = el("day").value;
  const rows = data.receipts.filter(row => row.day === day)
    .sort((a, b) => (b.pick.expected_return ?? 0) - (a.pick.expected_return ?? 0) || b.score - a.score || a.tip.localeCompare(b.tip));
  const wins = rows.filter(row => row.grade === "Win").length;
  const losses = rows.filter(row => row.grade === "Loss").length;
  const pushes = rows.filter(row => row.grade === "Push").length;
  const winRate = wins + losses ? ` · ${(100 * wins / (wins + losses)).toFixed(1)}% settled win rate` : "";
  const count = label => rows.filter(row => row.tier === label).length;
  el("record").textContent = `${day} · ${rows.length} qualified · ${count("Elite")} Elite · ${count("Strong")} Strong · ${wins} W · ${losses} L · ${pushes} P${winRate}`;
  const cards = el("shortlist");
  cards.replaceChildren();
  if (!rows.length) add(cards, "p", "No pregame receipts qualified for this slate.");
  for (const [i, row] of rows.entries()) {
    const card = add(cards, "article");
    add(card, "h3", `${i + 1}. ${row.away} at ${row.home}`);
    add(card, "p", `${row.tier} · ${row.score}/100 · ${row.pick.name} (${row.pick.odds}, ${row.pick.provider})`);
    add(card, "p", `Saved ${stamp.format(new Date(row.captured))} · Tip ${stamp.format(new Date(row.tip))}`);
    add(card, "p", row.grade ? `${row.grade} · Final ${row.final.away}–${row.final.home}` : "Grade pending");
    evidence(add(card, "ul"), row);
  }
}

function showScan(data) {
  el("scan-date").textContent = data.today;
  const receipts = new Map(data.receipts.map(row => [row.id, row]));
  const scan = data.scan.filter(row => row.day === data.today);
  for (const [league, label] of Object.entries(leagues)) {
    const games = scan.filter(row => row.league === league).sort((a, b) => a.tip.localeCompare(b.tip));
    add(el("scan"), "h3", `${label} · ${games.length}`);
    if (!games.length) add(el("scan"), "p", "No fixtures available from this feed.");
    for (const row of games) {
      const saved = receipts.get(row.id);
      const item = add(el("scan"), "details");
      const time = stamp.format(new Date(row.tip));
      const state = saved ? `${saved.tier} · ${saved.score}/100 · Receipt saved` :
        row.eligible ? `${row.tier} · ${row.score}/100` : row.status.replace("STATUS_", "").replaceAll("_", " ");
      add(item, "summary", `${time} · ${row.away} at ${row.home} · ${state}`);
      link(item, row.source, "ESPN game page");
      if (row.pick) add(item, "p", `War Room forecast · ${row.pick.name}`);
      if (row.eligible) {
        const missing = saved ? [] : [...row.flags, ...row.missing];
        if (missing.length) add(item, "p", missing.join(" · "));
        evidence(add(item, "ul"), saved || row);
        if (row.form) {
          for (const side of ["away", "home"]) {
            const form = row.form[side];
            add(item, "p", form.games.length ?
              `${row[side]} · ${form.games.length} games · ${form.scored} scored · ${form.allowed} allowed · scoring SD ${form.scoring_sd ?? "—"} · days since last game ${form.calendar_days_since_last}`
              : `${row[side]} · Recent results unavailable`);
            const games = add(item, "ul");
            for (const game of form.games) link(add(games, "li"), game.source,
              `${game.scored}–${game.allowed} vs ${game.opponent}`);
          }
          add(item, "p", `Shared recent opponents · ${row.form.common_opponents.join(", ") || "None in sample"} · ${row.venue}`);
        }
        if (row.injuries) {
          link(item, row.injuries.url, "Official NBA availability report");
          const entries = add(item, "ul");
          for (const entry of row.injuries.entries) add(entries, "li",
            [entry.team, entry.player, entry.status].filter(Boolean).join(" · "));
        }
      }
    }
  }
}

async function main() {
  const response = await fetch("data/elite.json", {cache: "no-cache"});
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const data = await response.json();
  const count = data.scan.filter(row => row.day === data.today).length;
  const failures = data.failures.filter(item => item.day === data.today).length;
  el("status").textContent = `${count} games scanned · Updated ${stamp.format(new Date(data.generated))}` +
    (failures ? ` · ${failures} schedule feeds failed` : "");
  for (const date of [...new Set([data.today, ...data.receipts.map(row => row.day)])].sort().reverse()) {
    add(el("day"), "option", date).value = date;
  }
  el("day").value = data.today;
  el("day").addEventListener("change", () => showReceipts(data));
  el("print").addEventListener("click", () => window.print());
  showReceipts(data);
  showScan(data);
  el("print-receipts").hidden = false;
  el("scan-section").hidden = false;
}

main().catch(error => {
  el("status").textContent = `ELITE 10 data could not be loaded. ${error.message}`;
});
