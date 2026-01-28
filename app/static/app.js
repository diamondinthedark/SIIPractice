function $(id){ return document.getElementById(id); }
function nowTime(){ return new Date().toLocaleTimeString(); }
function clamp(n, a, b){ return Math.max(a, Math.min(b, n)); }

function setBadge(alert){
  const badge = $("statusBadge");
  if (!badge) return;
  if (alert){
    badge.textContent = "ТРЕВОГА";
    badge.classList.add("badgeAlert");
    badge.classList.remove("badgeSafe");
  } else {
    badge.textContent = "БЕЗОПАСНО";
    badge.classList.add("badgeSafe");
    badge.classList.remove("badgeAlert");
  }
}

function addLog(kind, text){
  const log = $("eventLog");
  if (!log) return;
  const row = document.createElement("div");
  row.className = `logRow ${kind === "ALERT" ? "logAlert" : "logSafe"}`;
  const k = (kind === "ALERT") ? "ТРЕВОГА" : "ОК";
  row.innerHTML = `<b>${nowTime()}</b> | ${k} | ${text}`;
  log.prepend(row);
  while (log.children.length > 15) log.removeChild(log.lastChild);
}

function renderDetTable(dets){
  const tb = $("detTable");
  if (!tb) return;
  if (!dets || dets.length === 0){
    tb.innerHTML = `<tr><td colspan="3" class="muted">Нет детекций</td></tr>`;
    return;
  }
  tb.innerHTML = dets.map(d => {
    const bb = d.bbox_xyxy.map(v => Math.round(v)).join(", ");
    return `<tr>
      <td>${d.class_name}</td>
      <td>${d.confidence.toFixed(2)}</td>
      <td>${bb}</td>
    </tr>`;
  }).join("");
}

function setKPIs({latency, count, fps}){
  $("kpiLatency").textContent = latency != null ? `${latency.toFixed(1)} мс` : "—";
  $("kpiCount").textContent   = count   != null ? `${count}` : "—";
  $("kpiFps").textContent     = fps     != null ? `${fps.toFixed(1)}` : "—";
}

async function postFormData(url, fd){
  const res = await fetch(url, { method:"POST", body: fd });
  if (!res.ok) throw new Error(await res.text());
  return await res.json();
}

  //Режимы

let mode = "image";

document.querySelectorAll(".modeBtn").forEach(btn => {
  btn.addEventListener("click", () => setMode(btn.dataset.mode));
});

function setMode(m){
  mode = m;

  document.querySelectorAll(".modeBtn").forEach(b => b.classList.toggle("active", b.dataset.mode === m));

  $("sourceFileBox").classList.toggle("hidden", m === "camera");
  $("sourceCamBox").classList.toggle("hidden", m !== "camera");

  $("viewImage").classList.toggle("hidden", m !== "image");
  $("viewVideo").classList.toggle("hidden", m !== "video");
  $("viewCamera").classList.toggle("hidden", m !== "camera");

  if (m === "image"){
    $("viewerTitle").textContent = "Просмотр фото";
    $("viewerSub").textContent = "Выберите изображение слева и нажмите «Запуск».";
    $("actionHint").textContent = "Фото: запустить обработку выбранного изображения.";
    $("imgMultiscaleWrap").classList.remove("hidden");
    $("liveSettingsCard").classList.add("hidden");
  } else if (m === "video"){
    $("viewerTitle").textContent = "Видео (кадры с оружием)";
    $("viewerSub").textContent = "После обработки будут показаны только кадры, где найдено оружие.";
    $("actionHint").textContent = "Видео: обработать файл и вывести кадры с детекцией.";
    $("imgMultiscaleWrap").classList.add("hidden");
    $("liveSettingsCard").classList.add("hidden");
  } else {
    $("viewerTitle").textContent = "Камера (live)";
    $("viewerSub").textContent = "Нажмите «Запуск» для начала анализа с камеры.";
    $("actionHint").textContent = "Камера: запуск/остановка live-детекции.";
    $("imgMultiscaleWrap").classList.add("hidden");
    $("liveSettingsCard").classList.remove("hidden");
  }

  setKPIs({latency:null, count:null, fps:null});
  renderDetTable([]);
  setBadge(false);
}

setMode("image");

  //Файлы

const dropZone = $("dropZone");
const fileImage = $("fileImage");
const fileVideo = $("fileVideo");
const pickedName = $("pickedFileName");

let pickedFile = null;

function setPickedFile(f){
  pickedFile = f;
  pickedName.textContent = f ? `${f.name} (${Math.round(f.size/1024)} КБ)` : "Файл не выбран";
}

dropZone.addEventListener("click", () => {
  if (mode === "image") fileImage.click();
  if (mode === "video") fileVideo.click();
});

fileImage.addEventListener("change", () => setPickedFile(fileImage.files?.[0] || null));
fileVideo.addEventListener("change", () => setPickedFile(fileVideo.files?.[0] || null));

dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.classList.add("drag"); });
dropZone.addEventListener("dragleave", () => dropZone.classList.remove("drag"));
dropZone.addEventListener("drop", (e) => {
  e.preventDefault();
  dropZone.classList.remove("drag");
  const f = e.dataTransfer.files?.[0];
  if (!f) return;
  if (mode === "image" && f.type.startsWith("image/")) setPickedFile(f);
  else if (mode === "video" && (f.type.startsWith("video/") || f.name.toLowerCase().endsWith(".mov"))) setPickedFile(f);
  else addLog("SAFE", "Тип файла не подходит для выбранного режима.");
});


function bindRangeToNumber(rangeId, numId){
  const r = $(rangeId);
  const n = $(numId);
  const sync = (fromRange) => {
    const v = parseFloat(fromRange ? r.value : n.value);
    const vv = clamp(isNaN(v) ? 0 : v, 0, 1);
    r.value = String(vv);
    n.value = String(vv);
  };
  r.addEventListener("input", () => sync(true));
  n.addEventListener("input", () => sync(false));
  sync(true);
}
bindRangeToNumber("conf", "confNum");
bindRangeToNumber("iou", "iouNum");


  //Кнопки
$("btnRun").addEventListener("click", async () => {
  if (mode === "image") return runImage();
  if (mode === "video") return runVideoFramesOnly();
  if (mode === "camera") return startLive();
});

$("btnStop").addEventListener("click", () => {
  if (mode === "camera") stopLive();
  else addLog("SAFE", "Стоп: в этом режиме нет длительной задачи.");
});

$("btnClearLog").addEventListener("click", () => $("eventLog").innerHTML = "");


async function runImage(){
  if (!pickedFile){
    addLog("SAFE", "Сначала выберите изображение.");
    return;
  }

  $("imgPlaceholder").classList.add("hidden");
  $("imgResult").classList.add("hidden");
  setBadge(false);
  setKPIs({latency:null, count:null, fps:null});
  renderDetTable([]);

  const fd = new FormData();
  fd.append("file", pickedFile);
  fd.append("conf", $("confNum").value);
  fd.append("iou", $("iouNum").value);
  fd.append("multiscale", $("multiscale").checked ? "true" : "false");

  addLog("SAFE", `Фото: обработка «${pickedFile.name}»...`);

  try{
    const data = await postFormData("/api/detect/image", fd);
    const dets = data.detections || [];
    const alert = dets.length > 0;

    $("imgResult").src = `${data.result_url}?t=${Date.now()}`;
    $("imgResult").classList.remove("hidden");
    setBadge(alert);

    setKPIs({latency: data.latency_ms, count: dets.length, fps: null});
    renderDetTable(dets);

    addLog(alert ? "ALERT" : "SAFE",
      `Фото готово | детекций=${dets.length} | задержка=${data.latency_ms.toFixed(1)} мс`
    );
  } catch(e){
    addLog("SAFE", `Ошибка фото: ${e.message}`);
  }
}


async function runVideoFramesOnly(){
  if (!pickedFile){
    addLog("SAFE", "Сначала выберите видео.");
    return;
  }

  // очистка UI
  $("hitFrames").innerHTML = "";
  $("noHitFrames").textContent = "";
  $("videoFileName").textContent = pickedFile.name;
  $("videoFramesProcessed").textContent = "—";
  $("videoDetTotal").textContent = "—";
  $("videoHitCount").textContent = "—";
  $("videoAvgLatency").textContent = "—";

  setBadge(false);
  setKPIs({latency:null, count:null, fps:null});
  renderDetTable([]);

  const fd = new FormData();
  fd.append("file", pickedFile);
  fd.append("conf", $("confNum").value);
  fd.append("iou", $("iouNum").value);
  fd.append("max_frames", "600");
  fd.append("frame_step", "2");
  fd.append("save_hit_frames", "60");

  addLog("SAFE", `Видео: обработка «${pickedFile.name}» (выводим только кадры с оружием)...`);

  try{
    const data = await postFormData("/api/detect/video", fd);

    const hitFrames = data.hit_frames || [];
    const alert = hitFrames.length > 0 || (data.detections_total || 0) > 0;
    setBadge(alert);

    // сводка
    $("videoFramesProcessed").textContent = (data.frames_processed ?? "—");
    $("videoDetTotal").textContent = (data.detections_total ?? "—");
    $("videoHitCount").textContent = hitFrames.length;
    $("videoAvgLatency").textContent = data.avg_latency_ms != null ? `${data.avg_latency_ms.toFixed(1)} мс` : "—";

    // KPI справа
    setKPIs({latency: data.avg_latency_ms, count: data.detections_total, fps: null});

    //сводка по классам 
    const rows = [];
    const by = data.detections_by_class || {};
    for (const k of Object.keys(by)){
      rows.push({class_name: k, confidence: 1.0, bbox_xyxy: [by[k], 0, 0, 0]});
    }
    renderDetTable(rows);

    if (hitFrames.length === 0){
      $("noHitFrames").textContent = "Оружие не обнаружено — кадры не сохранены.";
      $("hitFrames").innerHTML = `<div class="muted">Нет кадров с оружием.</div>`;
    } else {
      $("hitFrames").innerHTML = hitFrames.map(f => {
        const top = f.detections?.[0]
          ? `${f.detections[0].class_name} ${f.detections[0].confidence.toFixed(2)}`
          : "оружие";
        return `
          <div class="hitThumb">
            <a href="${f.url}" target="_blank"><img src="${f.url}" alt="hit"></a>
            <div class="hitMeta">#${f.frame_index} • ${f.timestamp_s.toFixed(2)}с • ${top}</div>
          </div>
        `;
      }).join("");
    }

    addLog(alert ? "ALERT" : "SAFE",
      `Видео готово | кадров=${data.frames_processed} | детекций=${data.detections_total} | hit=${hitFrames.length}`
    );

  } catch(e){
    addLog("SAFE", `Ошибка видео: ${e.message}`);
  }
}


const cam = $("cam");
const camCanvas = $("camCanvas");
const overlay = $("overlay");
const octx = overlay.getContext("2d");
const cameraSelect = $("cameraSelect");

let stream = null;
let liveTimer = null;
let inFlight = false;

let hitHistory = [];
let holdUntil = 0;
let lastGoodDets = [];
let lastTick = null;

$("btnPickCam").addEventListener("click", async () => { await refreshCameras(); });

async function refreshCameras(){
  try { await navigator.mediaDevices.getUserMedia({video:true, audio:false}); } catch {}
  const devices = await navigator.mediaDevices.enumerateDevices();
  const cams = devices.filter(d => d.kind === "videoinput");
  cameraSelect.innerHTML = cams.map((c,i) =>
    `<option value="${c.deviceId}">${c.label || ("Камера " + (i+1))}</option>`
  ).join("");
  addLog("SAFE", `Список камер обновлён: ${cams.length}`);
}

function clearOverlay(){ octx.clearRect(0, 0, overlay.width, overlay.height); }

function drawOverlay(dets, srcW, srcH){
  const vw = cam.videoWidth || 640;
  const vh = cam.videoHeight || 480;

  overlay.width = vw;
  overlay.height = vh;
  clearOverlay();

  const sx = vw / srcW;
  const sy = vh / srcH;

  octx.lineWidth = 3;
  octx.font = "16px system-ui";
  octx.strokeStyle = "lime";
  octx.fillStyle = "lime";

  for (const d of dets){
    const [x1,y1,x2,y2] = d.bbox_xyxy;
    const X1 = x1 * sx, Y1 = y1 * sy, X2 = x2 * sx, Y2 = y2 * sy;
    octx.strokeRect(X1, Y1, X2 - X1, Y2 - Y1);
    octx.fillText(`${d.class_name} ${d.confidence.toFixed(2)}`, X1 + 4, Math.max(18, Y1 - 6));
  }
}

function getLiveParams(){
  const N = clamp(parseInt($("winN").value || "8", 10), 3, 30);
  const K = clamp(parseInt($("needK").value || "4", 10), 1, 30);
  const holdMs = clamp(parseInt($("holdMs").value || "1500", 10), 0, 10000);
  const intervalMs = clamp(parseInt($("intervalMs").value || "33", 10), 33, 2000);
  const liveMode = $("liveMode").value || "sensitive";
  return {N, K, holdMs, intervalMs, liveMode};
}

function pushHit(hit, cls){
  const {N} = getLiveParams();
  hitHistory.push({hit, cls: cls || null});
  if (hitHistory.length > N) hitHistory.shift();
}

function countHits(){
  let c = 0;
  const by = {};
  for (const h of hitHistory){
    if (h.hit){
      c += 1;
      const k = h.cls || "оружие";
      by[k] = (by[k] || 0) + 1;
    }
  }
  let dom = null, domCnt = 0;
  for (const k of Object.keys(by)){
    if (by[k] > domCnt){ domCnt = by[k]; dom = k; }
  }
  return {total: c, dominant: dom};
}

function restartLiveTimerIfRunning(){
  if (!liveTimer) return;
  clearInterval(liveTimer);
  const {intervalMs} = getLiveParams();
  liveTimer = setInterval(sendLiveFrame, intervalMs);
  addLog("SAFE", `Live: интервал обновлён → ${intervalMs} мс`);
}
$("intervalMs").addEventListener("change", restartLiveTimerIfRunning);

async function startLive(){
  if (liveTimer){
    addLog("SAFE", "Live уже запущен.");
    return;
  }
  if (mode !== "camera") setMode("camera");

  await refreshCameras().catch(()=>{});
  const deviceId = cameraSelect.value;

  try{
    stream = await navigator.mediaDevices.getUserMedia({
      video: deviceId ? { deviceId: { exact: deviceId } } : true,
      audio: false
    });
    cam.srcObject = stream;
    await cam.play();

    hitHistory = [];
    holdUntil = 0;
    lastGoodDets = [];
    lastTick = null;

    const {intervalMs} = getLiveParams();
    liveTimer = setInterval(sendLiveFrame, intervalMs);
    addLog("SAFE", `Камера запущена (интервал ${intervalMs} мс).`);
  } catch(e){
    addLog("SAFE", `Ошибка камеры: ${e.message}`);
  }
}

function stopLive(){
  if (liveTimer) clearInterval(liveTimer);
  liveTimer = null;

  if (stream){
    stream.getTracks().forEach(t => t.stop());
    stream = null;
  }
  cam.srcObject = null;
  clearOverlay();

  setKPIs({latency:null, count:null, fps:null});
  renderDetTable([]);
  setBadge(false);

  addLog("SAFE", "Камера остановлена.");
}

async function sendLiveFrame(){
  if (!stream || inFlight) return;
  inFlight = true;

  try{
    const vw = cam.videoWidth || 640;
    const vh = cam.videoHeight || 480;

    const targetW = 640;
    const targetH = Math.round((vh / vw) * targetW);

    camCanvas.width = targetW;
    camCanvas.height = targetH;

    const ctx = camCanvas.getContext("2d");
    ctx.drawImage(cam, 0, 0, targetW, targetH);

    const dataUrl = camCanvas.toDataURL("image/jpeg", 0.9);
    const {K, holdMs, N, liveMode} = getLiveParams();

    const fd = new FormData();
    fd.append("image_base64", dataUrl);
    fd.append("mode", liveMode);

    const data = await postFormData("/api/detect/frame_json", fd);

    const dets = data.detections || [];
    const hit = dets.length > 0;
    const cls = hit ? dets[0].class_name : null;

    pushHit(hit, cls);
    if (hit) lastGoodDets = dets;

    const hits = countHits();
    const now = Date.now();

    if (hits.total >= K) holdUntil = Math.max(holdUntil, now + holdMs);
    const detected = now < holdUntil;

    if (dets.length > 0) drawOverlay(dets, data.w, data.h);
    else if (detected && lastGoodDets.length > 0) drawOverlay(lastGoodDets, data.w, data.h);
    else clearOverlay();

    setBadge(detected);

    let fps = null;
    if (lastTick != null){
      const dt = (performance.now() - lastTick) / 1000.0;
      if (dt > 0) fps = 1.0 / dt;
    }
    lastTick = performance.now();

    setKPIs({latency: data.latency_ms, count: dets.length, fps});
    renderDetTable(dets);

    // лог не спамим
    if (detected && hits.total === K){
      addLog("ALERT", `LIVE: обнаружено — ${hits.dominant || "оружие"} | окно ${hits.total}/${N} | режим=${liveMode}`);
    }

  } catch(e){
    addLog("SAFE", `Ошибка live: ${e.message}`);
  } finally {
    inFlight = false;
  }
}

/* init */
setBadge(false);
renderDetTable([]);
setKPIs({latency:null, count:null, fps:null});
