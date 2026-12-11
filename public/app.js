const $ = (selector) => document.querySelector(selector);
const view = $("#view");
let jobs = [];
let catalog = { engines: [], agents: [] };
let providerHealth = {};
let pollTimer;
let providersLoaded = false;
let assets = [];
const titles = { command: "Command Center", create: "Create Project", projects: "Project History", engines: "Production Engines", assets: "Asset Library", agents: "AI Agent Manager", publishing: "Publishing Center", rights: "Rights & Monetization", settings: "Settings & Costs" };
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
async function api(url, options = {}) {
  const response = await fetch(url, { ...options, headers: { ...(options.body ? { "content-type": "application/json" } : {}), ...options.headers } });
  const body = response.headers.get("content-type")?.includes("json") ? await response.json() : response;
  if (!response.ok) throw new Error(body.error || `Request failed: ${response.status}`);
  return body;
}
function notify(message, type = "success") {
  const box = $("#notice");
  box.className = `notice ${type}`;
  box.textContent = message;
  setTimeout(() => { box.textContent = ""; box.className = ""; }, 5000);
}
function statusLabel(status) {
  return ({ completed: "SELESAI", failed: "GAGAL", rendering: "RENDERING", quality_check: "QC", queued: "ANTRE", paused: "DIJEDA" })[status] || status.toUpperCase();
}
function shortDate(value) {
  return new Date(value).toLocaleString("id-ID", { dateStyle: "medium", timeStyle: "short" });
}
function jobCards(list = jobs) {
  if (!list.length) return '<div class="empty">Belum ada proyek. Buat produksi lokal pertama Anda.</div>';
  return list.slice(0, 6).map((job) => `<div class="job-row"><div><div class="job-title">${esc(job.idea)}</div><div class="job-meta">${esc(job.engine)} · ${esc(job.aspectRatio)} · ${shortDate(job.createdAt)}</div></div><span class="status ${esc(job.status)}">${statusLabel(job.status)}</span></div>`).join("");
}
function renderCommand() {
  const done = jobs.filter((job) => job.status === "completed").length;
  const active = jobs.filter((job) => ["queued", "rendering", "quality_check"].includes(job.status)).length;
  view.innerHTML = `<div class="welcome"><div><span class="eyebrow">YOUR CREATIVE WORKSPACE</span><h2>Selamat datang, Creator.</h2><p>Dari ide singkat menjadi motion video, dengan anggaran provider tetap Rp0.</p></div><span class="badge">● ADAPTIVE PRO ACTIVE</span></div>
    <section class="hero"><h2>Ubah ide menjadi cerita bergerak.</h2><p>Produksi motion-card MP4 sederhana secara lokal. Tidak ada API berbayar yang dipanggil.</p>
      <textarea class="idea-input" id="idea" maxlength="500" placeholder="Contoh: Cerita singkat tentang buah mangga yang menjelajahi kota malam..."></textarea>
      <div class="form-row"><select id="engine" class="engine-select">${catalog.engines.map((engine) => `<option>${esc(engine)}</option>`).join("")}</select><select id="ratio"><option>16:9</option><option>9:16</option><option>1:1</option></select><select id="resolution"><option value="1080p">1080p</option><option value="720p">720p</option></select><select id="duration" class="duration-select"><option value="12">12 detik</option><option value="18">18 detik</option><option value="24">24 detik</option><option value="30">30 detik</option></select><button class="primary" id="produce">✦ &nbsp; PRODUKSI MOTION MP4</button><span class="form-hint">Biaya provider: $0.00</span></div>
    </section>
    <div class="grid stats"><div class="card stat"><span class="stat-icon">▤</span><div><strong>${jobs.length}</strong><small>Total proyek</small></div></div><div class="card stat"><span class="stat-icon">▶</span><div><strong>${done}</strong><small>Video selesai</small></div></div><div class="card stat"><span class="stat-icon">◷</span><div><strong>${active}</strong><small>Pekerjaan aktif</small></div></div><div class="card stat"><span class="stat-icon">$</span><div><strong>$0.00</strong><small>Provider spend</small></div></div></div>
    <div class="grid split"><section class="card"><h3 class="section-title">Proyek terbaru</h3>${jobCards()}</section><section class="card"><h3 class="section-title">Provider policy</h3>${providerLine("OpenAI", providerHealth.openai)}${providerLine("Google Gemini", providerHealth.gemini)}<div class="note gap-top-small">Panggilan provider dan pemeriksaan jaringan dinonaktifkan untuk menjaga biaya API tetap $0. Tidak perlu API key.</div></section></div>
    <div class="note gap-top"><b>Transparansi hasil:</b> renderer membuat motion-card tipografi dengan garis grafis bergerak dan audio AAC hening. Ini bukan generasi footage AI, animasi karakter, voice-over, atau musik.</div>`;
  $("#produce").addEventListener("click", createJob);
}
function providerLine(label, info) {
  const ok = info?.reachable;
  const text = info?.message || "Memeriksa...";
  return `<div class="health-row"><span>${label}</span><span class="health-state ${ok ? "ok" : ""}">${esc(info?.configured ? text : "Secret belum dikonfigurasi")}</span></div>`;
}
async function createJob() {
  const button = $("#produce");
  button.disabled = true;
  try {
    const job = await api("/api/jobs", { method: "POST", body: JSON.stringify({ idea: $("#idea").value, engine: $("#engine").value, aspectRatio: $("#ratio").value, resolution: $("#resolution").value, durationSeconds: $("#duration").value }) });
    notify("Proyek tersimpan. Render berjalan dengan biaya provider $0.");
    await refresh();
    openJob(job.id);
  } catch (error) { notify(error.message, "error"); }
  finally { button.disabled = false; }
}
async function refresh() {
  try {
    [jobs, catalog, assets] = await Promise.all([api("/api/jobs"), api("/api/catalog"), api("/api/assets")]);
    if (!providersLoaded) {
      providerHealth = await api("/api/providers");
      providersLoaded = true;
    }
    const status = await api("/api/status");
    render();
    if (!status.tools.ffmpeg) notify("FFmpeg belum tersedia di server. Instal FFmpeg + ffprobe agar render MP4 dapat berjalan.", "error");
  } catch (error) { notify(error.message, "error"); }
  clearTimeout(pollTimer);
  if (jobs.some((job) => ["queued", "rendering", "quality_check"].includes(job.status))) pollTimer = setTimeout(refresh, 1800);
}
function renderProjects() {
  view.innerHTML = `<div class="page-head"><div><h2>Project History</h2><p class="muted">Checkpoint dan hasil pekerjaan tersimpan pada server ini.</p></div><button class="primary" id="newProject">+ Proyek baru</button></div>${jobs.length ? jobs.map((job) => projectCard(job)).join("") : '<div class="card empty">Belum ada proyek.</div>'}`;
  $("#newProject").onclick = () => navigate("command");
}
function projectCard(job) {
  const result = job.qc ? `<div class="grid split gap-top-small"><div><b class="qc-label">QC ${esc(job.qc.status)}</b><ul class="list">${job.qc.checks.map((check) => `<li>${check.severity === "WARNING" ? "⚠" : check.passed ? "✓" : "✗"} ${esc(check.name)}${check.details ? ` — ${esc(check.details)}` : ""}</li>`).join("")}</ul></div><div class="note">${esc(job.videoType || "Belum ada hasil.")}</div></div>` : job.error ? `<div class="notice error">${esc(job.error)}</div>` : `<p class="muted">${esc(job.currentStep || "Memproses...")}</p>`;
  const progress = Math.max(0, Math.min(100, Math.round((Number(job.progress) || 0) / 10) * 10));
  const controls = ["queued", "rendering", "quality_check"].includes(job.status)
    ? `<button class="small-button" data-action="pause" data-action-job="${esc(job.id)}">Jeda</button>`
    : job.status === "paused"
      ? `<button class="small-button" data-action="resume" data-action-job="${esc(job.id)}">Lanjutkan</button><button class="small-button" data-action="retry" data-action-job="${esc(job.id)}">Ulangi</button>`
      : job.status === "failed"
        ? `<button class="small-button" data-action="retry" data-action-job="${esc(job.id)}">Ulangi</button>`
        : "";
  const projectId = encodeURIComponent(job.id);
  const contactSheet = job.contactSheet
    ? `<a href="/api/jobs/${projectId}/contact-sheet" aria-label="Buka contact sheet proyek"><img class="job-contact-sheet" src="/api/jobs/${projectId}/contact-sheet" alt="Contact sheet hasil QC"></a>`
    : "";
  const qcReports = [
    job.visualQcReportFile && `<a class="small-button" href="/api/jobs/${projectId}/visual-report">Laporan visual QC</a>`,
    job.audioReportFile && `<a class="small-button" href="/api/jobs/${projectId}/audio-report">Laporan audio QC</a>`
  ].filter(Boolean).join("");
  return `<article class="card project"><div class="project-head"><div><h3>${esc(job.idea)}</h3><span class="job-meta">${esc(job.engine)} · ${esc(job.resolution || "720p")} · ${esc(job.aspectRatio)} · ${shortDate(job.createdAt)}</span></div><span class="status ${esc(job.status)}">${statusLabel(job.status)}</span></div><div class="progress"><span class="progress-${progress}"></span></div><div class="muted">${esc(job.currentStep || "")} · ${Number(job.progress)||0}% · provider $0.00</div>${result}${job.status === "completed" ? `${job.thumbnail ? `<img class="job-thumbnail" src="/api/jobs/${projectId}/thumbnail" alt="Thumbnail proyek">` : ""}${contactSheet}<video controls preload="metadata" playsinline src="/api/jobs/${projectId}/video"></video>` : ""}<div class="actions">${controls}${job.status === "completed" ? `<a class="small-button" href="/api/jobs/${projectId}/video">Download MP4</a><a class="small-button" href="/api/jobs/${projectId}/thumbnail">Download thumbnail</a><a class="small-button" href="/api/jobs/${projectId}/package">Download ZIP</a>${qcReports}<button class="small-button" data-job="${esc(job.id)}">Laporan publishing & monetisasi</button>` : ""}</div></article>`;
}
function render() {
  const panel = document.querySelector(".nav-item.active")?.dataset.panel || "command";
  $("#pageTitle").textContent = titles[panel] || "Command Center";
  if (panel === "command" || panel === "create") renderCommand();
  if (panel === "projects") renderProjects();
  if (panel === "engines") view.innerHTML = `<div class="page-head"><div><h2>Production Engines</h2><p class="muted">Semua dua belas label engine tersedia; renderer saat ini memakai satu motion-card pipeline.</p></div></div><div class="grid card-grid">${catalog.engines.map((name, index) => `<article class="card engine-card"><span class="stat-icon">${["◈","◉","▣","◌"][index%4]}</span><h3>${esc(name)}</h3><p>${esc(engineDescriptions[index])}</p><span class="status">TEMPLATE · MOTION-CARD</span></article>`).join("")}</div>`;
  if (panel === "assets") view.innerHTML = `<div class="page-head"><div><h2>Asset Library</h2><p class="muted">Unggah aset berlisensi. Aset tanpa izin komersial diblokir otomatis dari paket.</p></div></div><article class="card"><div class="grid split"><div><label class="field">File aset<input id="assetFile" type="file" accept="image/*,audio/*,application/pdf"></label><label class="field">Lisensi<input id="assetLicense" type="text" placeholder="Contoh: Unsplash License"></label><label class="field">Atribusi<input id="assetAttribution" type="text" placeholder="Nama sumber / pembuat"></label></div><div><label class="field"><input id="assetCommercial" type="checkbox"> Dikonfirmasi penggunaan komersial</label><button class="primary gap-top" id="uploadAsset">Unggah aset</button></div></div></article><div class="grid card-grid gap-top">${assets.length ? assets.map((asset) => `<article class="card engine-card"><h3>${esc(asset.name)}</h3><p>${esc(asset.contentType)} · ${Math.round(asset.sizeBytes/1024)} KB</p><p>${esc(asset.status)}<br>SHA-256: ${esc(asset.sha256.slice(0,16))}…</p><span class="status ${asset.blocked ? "failed" : "completed"}">${esc(asset.status)}</span></article>`).join("") : '<article class="card empty">Belum ada aset.</article>'}</div>`;
  if (panel === "agents") view.innerHTML = `<div class="page-head"><div><h2>AI Agent Manager</h2><p class="muted">Peran kerja tercatat pada setiap proyek; bukan klaim agen AI otonom yang berjalan.</p></div></div><div class="grid card-grid">${catalog.agents.map((agent) => `<article class="card agent-card"><span class="agent-icon">◎</span><h3>${esc(agent.name)}</h3><p>${esc(agent.task)}</p><span class="status">RULE-BASED · PROVIDER OFF</span></article>`).join("")}</div>`;
  if (panel === "publishing") view.innerHTML = `<div class="page-head"><div><h2>Publishing Center</h2><p class="muted">Paket metadata dan format ekspor per proyek tersedia.</p></div></div><div class="grid card-grid">${["YouTube", "YouTube Shorts", "TikTok", "Instagram Reels", "Facebook", "X", "Pinterest", "LinkedIn"].map((item) => `<article class="card engine-card"><span class="stat-icon">↗</span><h3>${item}</h3><p>Ekspor file MP4 dan metadata untuk upload manual. Integrasi publikasi otomatis tidak tersedia.</p><span class="status">MANUAL PACKAGE</span></article>`).join("")}</div>`;
  if (panel === "rights") view.innerHTML = `<div class="page-head"><div><h2>Rights & Monetization</h2><p class="muted">Pemeriksaan heuristik bukan nasihat hukum atau jaminan penerimaan platform.</p></div></div><div class="grid split"><article class="card"><h3 class="section-title">Commercial Rights Ledger</h3><p class="muted">Setiap proyek mencatat sumber aset lokal, lisensi dan catatan penggunaan. Output tipografi prosedural tidak memuat aset pihak ketiga. Status hak tetap harus ditinjau pengguna.</p></article><article class="card"><h3 class="section-title">Monetization readiness</h3><div class="note">UPLOAD WITH WARNINGS<br><br>Tidak dapat memverifikasi orisinalitas channel, kebijakan yang terbaru, disclosure wajib, atau status akun. Tidak ada jaminan monetisasi.</div></article></div><div class="card gap-top"><h3 class="section-title">Laporan tiap proyek</h3>${jobCards(jobs)}</div>`;
  if (panel === "settings") view.innerHTML = `<div class="page-head"><div><h2>Settings & Cost Monitor</h2><p class="muted">Panggilan provider jarak jauh dinonaktifkan; API key tidak dibutuhkan.</p></div></div><div class="grid split"><article class="card"><h3 class="section-title">Cost guard</h3><div class="health-row"><span>Anggaran generasi provider</span><b>$0.00</b></div><div class="health-row"><span>Panggilan jaringan provider</span><b>Disabled</b></div><div class="health-row"><span>Biaya lokal render</span><b>$0.00*</b></div><p class="muted">*Tidak termasuk biaya infrastruktur server yang Anda pilih. Fallback rencana dan render berjalan lokal.</p></article><article class="card"><h3 class="section-title">Provider availability</h3><p class="muted">OpenAI dan Gemini tidak dihubungi, termasuk untuk health check, sehingga kredensial tidak diperlukan maupun digunakan.</p><div class="health-row"><span>OpenAI</span><span class="health-state">${esc(providerHealth.openai?.message || "Panggilan provider dinonaktifkan")}</span></div><div class="health-row"><span>Gemini</span><span class="health-state">${esc(providerHealth.gemini?.message || "Panggilan provider dinonaktifkan")}</span></div></article></div><div class="card gap-top"><h3 class="section-title">Server capabilities</h3><div id="capabilities" class="muted">Sedang memeriksa...</div></div>`;
  if (panel === "settings") api("/api/status").then((status) => { const el=$("#capabilities"); if(el) el.textContent = `FFmpeg: ${status.tools.ffmpeg ? "tersedia" : "tidak tersedia"} · ffprobe: ${status.tools.ffprobe ? "tersedia" : "tidak tersedia"}`; });
  if (panel === "assets") {
    const upload = $("#uploadAsset");
    if (upload) upload.onclick = uploadAsset;
  }
  if (panel === "projects") {
    view.querySelectorAll("[data-job]").forEach((button) => button.onclick = () => showJobReport(button.dataset.job));
    view.querySelectorAll("[data-action]").forEach((button) => button.onclick = () => runJobAction(button.dataset.actionJob, button.dataset.action));
  }
}
const engineDescriptions = ["Karakter dan lingkungan 3D tidak dirender.","Storytelling tipografi dan framing sederhana.","Template promosi berbasis teks.","Tidak ada karakter atau lip-sync.","Kartu edukasi teks sederhana.","Rasio vertikal untuk format sosial.","Tidak ada ilustrasi/anime generatif.","Tidak menghasilkan footage realistis.","Tidak ada musik atau sinkronisasi beat.","Narasi teks, tanpa footage dokumenter.","Adegan ringkas dengan tiga kartu.","Assembly dan encoding MP4 lokal."];
function navigate(panel) {
  document.querySelectorAll(".nav-item").forEach((button) => button.classList.toggle("active", button.dataset.panel === panel));
  $(".sidebar").classList.remove("open");
  render();
}
async function openJob(id) {
  const job = await api(`/api/jobs/${encodeURIComponent(id)}`);
  if (job.status === "completed" || job.status === "failed") {
    navigate("projects");
    const node = [...view.querySelectorAll(".project")].find((item) => item.querySelector(".project-head h3")?.textContent === job.idea);
    if (node) node.scrollIntoView({ behavior: "smooth", block: "center" });
  } else navigate("projects");
}
async function showJobReport(id) {
  try {
    const job = await api(`/api/jobs/${encodeURIComponent(id)}`);
    const dialog = document.createElement("dialog");
    dialog.className = "report-dialog";
    dialog.innerHTML = `<form method="dialog"><button class="small-button close-dialog">Tutup</button></form><h2>${esc(job.idea)}</h2><p class="muted">${esc(job.publishedReadiness || "Belum siap")} · Status QC ${esc(job.qc?.status || "belum tersedia")}</p><h3>Publishing metadata</h3><pre>${esc(JSON.stringify(job.publishingPackage || {}, null, 2))}</pre><h3>Rights ledger</h3><pre>${esc(JSON.stringify(job.rightsLedger || [], null, 2))}</pre><h3>Monetization report</h3><ul class="list">${(job.monetization || ["Laporan belum tersedia."]).map((item) => `<li>${esc(item)}</li>`).join("")}</ul><p class="note">Pemeriksaan otomatis bukan jaminan hak komersial, kelulusan kebijakan, atau monetisasi.</p>`;
    document.body.append(dialog);
    dialog.addEventListener("close", () => dialog.remove(), { once: true });
    dialog.showModal();
  } catch (error) { notify(error.message, "error"); }
}
async function runJobAction(id, action) {
  try {
    await api(`/api/jobs/${encodeURIComponent(id)}/${encodeURIComponent(action)}`, { method: "POST" });
    notify(action === "pause" ? "Pekerjaan dijeda." : action === "resume" ? "Pekerjaan dilanjutkan." : "Pekerjaan ulang dimulai.");
    await refresh();
  } catch (error) { notify(error.message, "error"); }
}
async function uploadAsset() {
  const input = $("#assetFile");
  const file = input?.files?.[0];
  if (!file) return notify("Pilih file aset terlebih dahulu.", "error");
  if (file.size > 20 * 1024 * 1024) return notify("Ukuran aset maksimal 20 MB.", "error");
  try {
    await api("/api/assets", { method: "POST",
      headers: { "content-type": file.type || "application/octet-stream", "x-filename": file.name,
        "x-license": $("#assetLicense").value || "unverified", "x-commercial": String($("#assetCommercial").checked),
        "x-attribution": $("#assetAttribution").value },
      body: file });
    notify("Aset dicatat pada commercial rights ledger.");
    await refresh();
  } catch (error) { notify(error.message, "error"); }
}
$("#navigation").addEventListener("click", (event) => {
  const button = event.target.closest("[data-panel]");
  if (button) navigate(button.dataset.panel);
});
$("#menuToggle").addEventListener("click", () => $(".sidebar").classList.toggle("open"));
if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
refresh();
