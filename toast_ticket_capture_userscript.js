// ==UserScript==
// @name         Toast Ticket Capture Helper
// @namespace    https://toasttab.com/
// @version      1.1.0
// @description  Capture one ticket at a time from Toast admin and export local CSV/JSON for fraud review.
// @match        https://www.toasttab.com/restaurants/admin/*
// @grant        none
// ==/UserScript==

(function () {
  "use strict";

  const STORAGE_KEY = "toastTicketCapturesV1";
  const PANEL_ID = "toast-ticket-capture-panel";

  function getAllText() {
    return (document.body && document.body.innerText) ? document.body.innerText : "";
  }

  function parseMoney(text) {
    if (!text) return "";
    const cleaned = String(text).replace(/[$,]/g, "").trim();
    const m = cleaned.match(/-?\d+(?:\.\d{1,2})?/);
    return m ? Number(m[0]).toFixed(2) : "";
  }

  function firstGroup(patterns, sourceText) {
    for (const pattern of patterns) {
      const match = sourceText.match(pattern);
      if (match && match[1]) {
        return String(match[1]).trim();
      }
    }
    return "";
  }

  function getLabelValue(sourceText, label) {
    const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const r = new RegExp(`${escaped}\\s*:\\s*([^\\n]+)`, "i");
    const m = sourceText.match(r);
    return m && m[1] ? String(m[1]).trim() : "";
  }

  function getCheckIdFromUrl(url) {
    const patterns = [
      /[?&]checkId=([^&#]+)/i,
      /[?&]checkid=([^&#]+)/i,
      /\/checks?\/([^/?#]+)/i,
      /[?&]ticketId=([^&#]+)/i,
    ];
    for (const p of patterns) {
      const m = url.match(p);
      if (m && m[1]) return decodeURIComponent(m[1]);
    }
    return "";
  }

  function extractTicketRecord() {
    const text = getAllText();
    const url = window.location.href;
    const checkIdFromUrl = getCheckIdFromUrl(url);

    const orderId = firstGroup([
      /Order\s*#\s*(\d+)/i,
      /Check\s*#\s*(\d+)/i,
      /Ticket\s*#\s*(\d+)/i,
    ], text);

    const employee = firstGroup([
      /(?:Server|Employee|Cashier|Closed\s*By|Created\s*By)\s*[:\-]\s*([^\n]+)/i,
      /Created\s*by[^:\n]*[:\-]\s*([^\n]+)/i,
    ], text);

    const checkIdFromText = firstGroup([
      /(?:Check\s*#|Check\s*ID|Ticket\s*#|Order\s*#)\s*[:\-]\s*([^\n]+)/i,
    ], text);

    const dateTime = firstGroup([
      /(?:Time\s*Opened|Opened\s*At)\s*[:\-]\s*([^\n]+)/i,
      /(?:Closed\s*At|Closed|Completed\s*At|Date\s*Time|Timestamp)\s*[:\-]\s*([^\n]+)/i,
      /(?:Opened\s*At|Opened)\s*[:\-]\s*([^\n]+)/i,
    ], text);

    const location = firstGroup([
      /(?:Location|Restaurant|Store)\s*[:\-]\s*([^\n]+)/i,
    ], text);

    // Prefer TOTAL from the order details modal; avoid accidental Subtotal matches.
    const amount = parseMoney(firstGroup([
      /(?:^|\n)\s*TOTAL\s*[:\-]\s*\$?([^\n]+)/i,
      /(?:Check\s*Total|Net\s*Total|Amount)\s*[:\-]?\s*\$?([^\n]+)/i,
      /(?:^|\n)\s*Total\s*[:\-]\s*\$?([^\n]+)/i,
    ], text));

    const voidAmount = parseMoney(firstGroup([
      /(?:Void\s*Total|Void\s*Amount|Voids?)\s*[:\-]?\s*\$?([^\n]+)/i,
    ], text));

    const discountAmount = parseMoney(firstGroup([
      /(?:Discount\s*Total|Discount\s*Amount|Discounts?)\s*[:\-]?\s*\$?([^\n]+)/i,
    ], text));

    const compAmount = parseMoney(firstGroup([
      /(?:Comp\s*Total|Comp\s*Amount|Comps?)\s*[:\-]?\s*\$?([^\n]+)/i,
    ], text));

    const refundAmount = parseMoney(firstGroup([
      /(?:Refund\s*Total|Refund\s*Amount|Refunds?)\s*[:\-]?\s*\$?([^\n]+)/i,
    ], text));

    const reason = firstGroup([
      /(?:Reason|Comp\s*Reason|Void\s*Reason|Note|Notes|Comment)\s*[:\-]\s*([^\n]+)/i,
    ], text);

    const paymentType = getLabelValue(text, "Payment Type");
    const balanceDue = parseMoney(getLabelValue(text, "Balance Due"));
    const tips = parseMoney(getLabelValue(text, "Tip"));
    const status = firstGroup([
      /Order\s*#\s*\d+\s*\(([^)]+)\)/i,
      /Check\s*#\s*\d+\s*\(([^)]+)\)/i,
    ], text);

    const actionKeywords = ["void", "comp", "discount", "refund", "no sale", "open item", "override"];
    const lower = text.toLowerCase();
    const hits = actionKeywords.filter((kw) => lower.includes(kw));

    if (status) {
      hits.push(`status:${status.toLowerCase()}`);
    }

    return {
      captured_at: new Date().toISOString(),
      page_title: document.title || "",
      url,
      check_id: orderId || checkIdFromText || checkIdFromUrl,
      employee,
      datetime: dateTime,
      location,
      action: hits.join("; "),
      reason,
      status,
      payment_type: paymentType,
      balance_due: balanceDue || "0.00",
      tip_amount: tips || "0.00",
      amount,
      void_amount: voidAmount || "0.00",
      discount_amount: discountAmount || "0.00",
      comp_amount: compAmount || "0.00",
      refund_amount: refundAmount || "0.00",
    };
  }

  function loadRecords() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed) ? parsed : [];
    } catch (e) {
      console.error("Failed to load records", e);
      return [];
    }
  }

  function saveRecords(records) {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
  }

  function mergeUniqueRecords(existing, incoming) {
    const seen = new Set(existing.map((r) => `${r.check_id}|${r.datetime}|${r.amount}|${r.url}`));
    let added = 0;

    for (const row of incoming) {
      const key = `${row.check_id}|${row.datetime}|${row.amount}|${row.url}`;
      if (seen.has(key)) {
        continue;
      }
      existing.push(row);
      seen.add(key);
      added += 1;
    }

    return added;
  }

  function extractVisibleListRecords() {
    const records = [];

    // Matches rows like "#36 (Open) ... 3/7/2026, 1:10 PM ... $19.25"
    const links = Array.from(document.querySelectorAll("a"));
    for (const link of links) {
      const label = (link.textContent || "").trim();
      const checkMatch = label.match(/#\s*(\d+)\s*\(\s*open\s*\)/i);
      if (!checkMatch) {
        continue;
      }

      const checkId = checkMatch[1];
      const card = link.closest("div,article,li,section") || link.parentElement;
      const blockText = (card && card.innerText ? card.innerText : "").replace(/\s+/g, " ").trim();
      const dtMatch = blockText.match(/(\d{1,2}\/\d{1,2}\/\d{4},\s*\d{1,2}:\d{2}\s*[AP]M)/i);
      const amountMatch = blockText.match(/\$(\d{1,3}(?:,\d{3})*(?:\.\d{2})?)/);

      records.push({
        captured_at: new Date().toISOString(),
        page_title: document.title || "",
        url: link.href || window.location.href,
        check_id: checkId,
        employee: "",
        datetime: dtMatch ? dtMatch[1] : "",
        location: "",
        action: "open",
        reason: "Captured from check list before opening ticket",
        amount: amountMatch ? parseMoney(amountMatch[1]) : "",
        void_amount: "0.00",
        discount_amount: "0.00",
        comp_amount: "0.00",
        refund_amount: "0.00",
      });
    }

    return records;
  }

  function asCsv(records) {
    const headers = [
      "captured_at",
      "page_title",
      "url",
      "check_id",
      "employee",
      "datetime",
      "location",
      "action",
      "reason",
      "status",
      "payment_type",
      "balance_due",
      "tip_amount",
      "amount",
      "void_amount",
      "discount_amount",
      "comp_amount",
      "refund_amount",
    ];

    const escapeCsv = (value) => {
      const s = value == null ? "" : String(value);
      if (/[",\n]/.test(s)) {
        return '"' + s.replace(/"/g, '""') + '"';
      }
      return s;
    };

    const lines = [headers.join(",")];
    for (const row of records) {
      lines.push(headers.map((h) => escapeCsv(row[h] || "")).join(","));
    }
    return lines.join("\n");
  }

  function downloadFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function updateCount() {
    const panel = document.getElementById(PANEL_ID);
    if (!panel) return;
    const count = loadRecords().length;
    const node = panel.querySelector("[data-role='count']");
    if (node) node.textContent = String(count);
  }

  function saveCurrentTicket() {
    const record = extractTicketRecord();
    const records = loadRecords();
    mergeUniqueRecords(records, [record]);
    saveRecords(records);
    updateCount();
    alert("Ticket captured. Total saved: " + records.length);
  }

  function saveVisibleChecks() {
    const candidates = extractVisibleListRecords();
    if (!candidates.length) {
      alert("No visible open checks found on this page.");
      return;
    }

    const records = loadRecords();
    const added = mergeUniqueRecords(records, candidates);
    saveRecords(records);
    updateCount();
    alert(`Visible checks captured: ${added} new, ${candidates.length - added} duplicates skipped.`);
  }

  function exportCsv() {
    const records = loadRecords();
    if (!records.length) {
      alert("No captured tickets to export.");
      return;
    }
    downloadFile("toast_ticket_capture.csv", asCsv(records), "text/csv;charset=utf-8");
  }

  function exportJson() {
    const records = loadRecords();
    if (!records.length) {
      alert("No captured tickets to export.");
      return;
    }
    downloadFile("toast_ticket_capture.json", JSON.stringify(records, null, 2), "application/json;charset=utf-8");
  }

  function clearAll() {
    if (!confirm("Clear all captured ticket records from this browser?")) return;
    saveRecords([]);
    updateCount();
  }

  function ensurePanel() {
    if (document.getElementById(PANEL_ID)) return;

    const panel = document.createElement("div");
    panel.id = PANEL_ID;
    panel.style.position = "fixed";
    panel.style.right = "14px";
    panel.style.bottom = "14px";
    panel.style.zIndex = "999999";
    panel.style.background = "#111";
    panel.style.color = "#fff";
    panel.style.padding = "10px";
    panel.style.borderRadius = "10px";
    panel.style.boxShadow = "0 6px 18px rgba(0,0,0,.35)";
    panel.style.fontFamily = "Segoe UI, sans-serif";
    panel.style.width = "260px";
    panel.innerHTML = `
      <div style="font-weight:700; margin-bottom:8px;">Toast Ticket Capture</div>
      <div style="font-size:12px; margin-bottom:10px;">Captured: <span data-role="count">0</span></div>
      <button data-action="save-list" style="width:100%; margin-bottom:6px;">Save Visible Open Checks</button>
      <button data-action="save" style="width:100%; margin-bottom:6px;">Save This Ticket</button>
      <button data-action="csv" style="width:100%; margin-bottom:6px;">Export CSV</button>
      <button data-action="json" style="width:100%; margin-bottom:6px;">Export JSON</button>
      <button data-action="clear" style="width:100%;">Clear Local Data</button>
    `;

    panel.querySelector("[data-action='save-list']").addEventListener("click", saveVisibleChecks);
    panel.querySelector("[data-action='save']").addEventListener("click", saveCurrentTicket);
    panel.querySelector("[data-action='csv']").addEventListener("click", exportCsv);
    panel.querySelector("[data-action='json']").addEventListener("click", exportJson);
    panel.querySelector("[data-action='clear']").addEventListener("click", clearAll);

    document.body.appendChild(panel);
    updateCount();
  }

  ensurePanel();
})();
