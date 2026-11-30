// Panel del complemento de Word. Se sirve desde el mismo origen que la API (/addin/), así que no hay CORS ni
// secretos en el navegador: la identidad es el token de Office SSO (Entra ID) que valida el gateway.
"use strict";

const LABELS = { linea_roja: "Línea roja", negociar: "Negociar", aceptable: "Aceptable" };
let lastRedline = null;

function setStatus(text, isError) {
  const el = document.getElementById("status");
  el.textContent = text;
  el.className = isError ? "error" : "";
}

function readDocumentBase64() {
  // Office.FileType.Compressed devuelve el .docx completo en porciones (sliceSize máximo 4 MB).
  return new Promise((resolve, reject) => {
    Office.context.document.getFileAsync(Office.FileType.Compressed, { sliceSize: 4194304 }, (res) => {
      if (res.status !== Office.AsyncResultStatus.Succeeded) { reject(new Error(res.error.message)); return; }
      const file = res.value;
      const parts = [];
      let index = 0;
      const next = () => file.getSliceAsync(index, (slice) => {
        if (slice.status !== Office.AsyncResultStatus.Succeeded) { file.closeAsync(); reject(new Error(slice.error.message)); return; }
        parts.push(slice.value.data);
        index += 1;
        if (index < file.sliceCount) { next(); return; }
        file.closeAsync();
        const bytes = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
        let offset = 0;
        for (const p of parts) { bytes.set(p, offset); offset += p.length; }
        let binary = "";
        for (let i = 0; i < bytes.length; i += 32768) { binary += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768)); }
        resolve(btoa(binary));
      });
      next();
    });
  });
}

function documentName() {
  const url = Office.context.document.url || "contrato.docx";
  return decodeURIComponent(url.split(/[\\/]/).pop() || "contrato.docx");
}

async function getToken() {
  // Office SSO: el token tiene como audiencia la aplicación del complemento (api://<host>/<client-id>).
  return Office.auth.getAccessToken({ allowSignInPrompt: true, allowConsentPrompt: true, forMSGraphAccess: false });
}

function render(out) {
  document.getElementById("result").hidden = false;
  const status = out.status === "escalado" ? "Requiere abogado senior" : "Pendiente de revisión del abogado";
  document.getElementById("summary").textContent =
    `${status}. Playbook ${out.playbook_version || "-"}. Cambios propuestos: ${out.changes ?? 0}. Faltantes: ${(out.missing || []).join(", ") || "ninguna"}.`;
  const esc = document.getElementById("escalate");
  esc.replaceChildren(...(out.escalate || []).map((r) => { const li = document.createElement("li"); li.textContent = r; return li; }));
  const body = document.getElementById("clauses");
  body.replaceChildren(...(out.clauses || []).map((c) => {
    const tr = document.createElement("tr");
    for (const [text, cls] of [[c.clause_id, ""], [LABELS[c.rating] || c.rating, c.rating], [c.method, ""]]) {
      const td = document.createElement("td");
      td.textContent = text;
      if (cls) td.className = cls;
      tr.appendChild(td);
    }
    return tr;
  }));
  document.getElementById("cid").textContent = `Identificador para registrar decisiones: ${out.contract_id}`;
  lastRedline = out.redline_b64 || null;
  document.getElementById("open").disabled = !lastRedline;
}

async function review(event) {
  event.preventDefault();
  const button = document.getElementById("run");
  button.disabled = true;
  try {
    setStatus("Leyendo el documento...");
    const docx = await readDocumentBase64();
    setStatus("Autenticando...");
    const token = await getToken();
    setStatus("Revisando contra el playbook. Puede tardar hasta dos minutos...");
    const resp = await fetch("../api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
      body: JSON.stringify({
        filename: documentName(),
        docx_b64: docx,
        counterparty: document.getElementById("counterparty").value.trim(),
        amount: document.getElementById("amount").value || null,
        contract_type: document.getElementById("ctype").value || null,
        team: document.getElementById("team").value.trim() || null,
      }),
    });
    const out = await resp.json().catch(() => ({ error: `HTTP ${resp.status}` }));
    if (!resp.ok) throw new Error(out.error || `HTTP ${resp.status}`);
    if (out.status === "escalado" && !out.redline_b64) {
      setStatus(out.reason || "Escalado a un abogado.");
      render(out);
      return;
    }
    setStatus("Listo. Abra el redline para revisar los cambios.");
    render(out);
  } catch (err) {
    setStatus(`No se pudo revisar: ${err.message || err}`, true);
  } finally {
    button.disabled = false;
  }
}

async function openRedline() {
  if (!lastRedline) return;
  try {
    // Requiere WordApi 1.3. Abre una ventana nueva con la copia revisada; el original queda intacto.
    await Word.run(async (context) => { context.application.createDocument(lastRedline).open(); await context.sync(); });
  } catch (err) {
    setStatus(`No se pudo abrir el redline: ${err.message || err}`, true);
  }
}

Office.onReady((info) => {
  if (info.host !== Office.HostType.Word) { setStatus("Este complemento funciona solo en Word.", true); return; }
  document.getElementById("form").addEventListener("submit", review);
  document.getElementById("open").addEventListener("click", openRedline);
  document.getElementById("open").disabled = true;
});
