/**
 * Contoh integrasi Node.js (v18+) ke OCR On-Premise API menggunakan X-API-Key.
 * Jalankan: node integrations/node_client.js contoh_invoice.jpg invoice
 */

const fs = require("fs");
const path = require("path");

const OCR_BASE_URL = process.env.OCR_BASE_URL || "http://localhost:8000";
const API_KEY = process.env.OCR_API_KEY || "ocrk_GANTI_DENGAN_API_KEY_ANDA";

async function runOcr(filePath, docType = "general") {
  const buffer = fs.readFileSync(filePath);
  const blob = new Blob([buffer]);
  const form = new FormData();
  form.append("file", blob, path.basename(filePath));
  form.append("doc_type", docType);
  form.append("include_preview", "false");

  const res = await fetch(`${OCR_BASE_URL}/api/ocr`, {
    method: "POST",
    headers: { "X-API-Key": API_KEY },
    body: form,
  });

  if (!res.ok) {
    throw new Error(`OCR API error ${res.status}: ${await res.text()}`);
  }
  return res.json();
}

const [, , fileArg, docTypeArg = "invoice"] = process.argv;
if (!fileArg) {
  console.log("Usage: node integrations/node_client.js <path_file> [ktp|invoice|table|general]");
  process.exit(0);
}

runOcr(fileArg, docTypeArg)
  .then((data) => {
    console.log("Document ID:", data.document_id);
    console.log("Structured:", JSON.stringify(data.pages[0]?.structured, null, 2));
  })
  .catch(console.error);
