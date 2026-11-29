const WASTE = { huu_co: "Hữu cơ", tai_che: "Tái chế", khac: "Khác" };
const BIN = { huu_co: "xanh", tai_che: "vàng", khac: "đỏ" };

const answer = document.querySelector("#answer");
const finding = document.querySelector("#finding");
const lcd1 = document.querySelector("#lcd1");
const lcd2 = document.querySelector("#lcd2");
const buzzer = document.querySelector("#buzzer");
const brokerEl = document.querySelector("#broker");
const linkEl = document.querySelector("#link");
const seqEl = document.querySelector("#seq");
const rssiEl = document.querySelector("#rssi");
const rssiUnit = document.querySelector("#rssi-unit");
const rttEl = document.querySelector("#rtt");
const rttUnit = document.querySelector("#rtt-unit");
const lossEl = document.querySelector("#loss");
const lossSub = document.querySelector("#loss-sub");
const runEl = document.querySelector("#run");
const sessionMeta = document.querySelector("#session-meta");
const eventsBody = document.querySelector("#events");
const bins = document.querySelectorAll(".bin");

function dash(node) {
  node.textContent = "—";
}

function figure(node, text) {
  node.textContent = text;
}

function fixed(value, digits) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return null;
  return Number(value).toFixed(digits);
}

function headline(edge) {
  if (!edge || !edge.waste_type) return "Chưa có vật trong vùng nhận";
  const full = edge.bin_status === "full" ? " đầy" : "";
  return `${WASTE[edge.waste_type]}, thùng ${BIN[edge.waste_type]}${full}`;
}

function lossPct(sent, received) {
  if (!sent) return null;
  return ((sent - received) / sent) * 100;
}

function apply(snap) {
  document.body.dataset.state = "live";
  const edge = snap.edge;
  const latest = snap.latest;
  const session = snap.session || {};
  answer.textContent = headline(edge);

  const broker = snap.broker_alive ? "sống" : "chết";
  brokerEl.textContent = broker;
  brokerEl.classList.toggle("is-live", snap.broker_alive);
  brokerEl.classList.toggle("is-dead", !snap.broker_alive);

  if (!edge) {
    dash(linkEl);
    dash(seqEl);
    dash(rssiEl);
    rssiUnit.textContent = "";
    dash(rttEl);
    rttUnit.textContent = "";
    lcd1.textContent = "SAN SANG        ";
    lcd2.textContent = "DANG NOI MQTT   ";
    buzzer.innerHTML = "Còi <strong>tắt</strong>. Chưa thấy nút biên.";
  } else {
    linkEl.textContent = edge.link === "up" ? "nối" : (edge.wifi_up === false ? "mất Wi-Fi" : "mất broker");
    figure(seqEl, edge.seq ? String(edge.seq) : "—");
    if (edge.rssi === null || edge.rssi === undefined) {
      dash(rssiEl);
      rssiUnit.textContent = "";
    } else {
      figure(rssiEl, String(edge.rssi));
      rssiUnit.textContent = "dBm";
    }
    const rtt = fixed(edge.last_rtt_ms, 2);
    if (rtt === null) {
      dash(rttEl);
      rttUnit.textContent = "";
    } else {
      figure(rttEl, rtt);
      rttUnit.textContent = "ms";
    }
    lcd1.textContent = edge.lcd1 || "SAN SANG        ";
    lcd2.textContent = edge.lcd2 || "DANG NOI MQTT   ";
    const horn = edge.buzzer ? "bật" : "tắt";
    buzzer.innerHTML = `Còi <strong>${horn}</strong>. Nhánh cục bộ không đợi broker.`;
  }

  const sent = edge && edge.sent ? edge.sent : 0;
  const received = snap.received_unique || 0;
  const loss = lossPct(sent, received);
  if (loss === null) {
    dash(lossEl);
    lossSub.textContent = "chưa phát";
  } else {
    figure(lossEl, `${loss.toFixed(2)}%`);
    lossSub.textContent = `${sent} đã phát · ${received} logger giữ`;
  }

  figure(runEl, session.run_id || "—");
  const distance = session.distance_m === null || session.distance_m === undefined
    ? "chưa gán cự ly"
    : `cự ly ${session.distance_m} m`;
  sessionMeta.textContent = `${distance} · QoS ${session.qos ?? "—"}`;

  const localName = edge && edge.waste_type ? WASTE[edge.waste_type] : null;
  const loggedName = latest ? WASTE[latest.waste_type] : null;
  if (edge && edge.run_id && session.run_id && edge.run_id !== session.run_id) {
    finding.textContent = `Nút biên đang ở phiên ${edge.run_id}. Logger đang ghi phiên ${session.run_id}.`;
  } else if (localName && loggedName && (latest.waste_type !== edge.waste_type || latest.seq !== edge.seq)) {
    finding.textContent = `Cục bộ vừa xếp ${localName}. Logger chưa ghi bản tin mới. Broker ${broker}.`;
  } else if (loggedName) {
    finding.textContent = `Lần logger ghi là ${loggedName}, thùng ${BIN[latest.waste_type]}. Broker ${broker}.`;
  } else if (localName) {
    finding.textContent = `Nút biên xếp ${localName}. Chưa có bản tin trên logger. Broker ${broker}.`;
  } else {
    finding.textContent = `Sẵn sàng nhận vật. Broker ${broker}.`;
  }

  bins.forEach((bin) => {
    const on = edge && edge.waste_type === bin.dataset.bin;
    bin.classList.toggle("is-on", Boolean(on));
    const state = bin.querySelector(".bin-state");
    if (!edge || !edge.waste_type) state.textContent = "Đứng ngoài";
    else if (on && edge.bin_status === "full") state.textContent = "Đang nhận · đầy";
    else if (on) state.textContent = "Đang nhận";
    else state.textContent = "Đứng ngoài";
  });

  const rows = snap.events || [];
  if (!rows.length) {
    eventsBody.innerHTML = '<tr class="empty-row"><td colspan="7">Chưa có vật nào vào vùng nhận.</td></tr>';
    return;
  }
  eventsBody.replaceChildren(...rows.map((row) => {
    const tr = document.createElement("tr");
    const cells = [
      WASTE[row.waste_type] || "—",
      row.waste_type ? `Thùng ${BIN[row.waste_type]}` : "—",
      row.alarm ? "Bật" : "Tắt",
      row.ts_server || "—",
      row.seq ?? "—",
      row.rssi === null || row.rssi === undefined ? "—" : String(row.rssi),
      row.qos === null || row.qos === undefined ? "—" : String(row.qos),
    ];
    cells.forEach((value, index) => {
      const td = document.createElement("td");
      td.textContent = value;
      if (index === 0) td.className = "name";
      if (index >= 4) td.className = "num";
      tr.appendChild(td);
    });
    return tr;
  }));
}

async function poll() {
  try {
    const response = await fetch("/api/snapshot", { cache: "no-store" });
    if (!response.ok) throw new Error(String(response.status));
    apply(await response.json());
  } catch (error) {
    document.body.dataset.state = "error";
    finding.textContent = "Logger không trả lời trên cổng 8080.";
  }
}

poll();
setInterval(poll, 1000);
