"""Generate Professional PDF & JSON Documentation for All Document Classes & Metadata Schemas.

Reads live document_classes directly from PostgreSQL (OCR_Onpremises_db) and generates:
  1. docs/Dokumentasi_Metadata_Class_OCR.pdf  (Executive styled PDF with tables + JSON examples)
  2. docs/metadata_classes_schema.json        (Machine-readable full JSON catalog)
100% Offline via PyMuPDF Story/DocumentWriter.
"""

from __future__ import annotations

import html
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import list_document_classes

# Realistic Indonesian sample values per field key for JSON examples
SAMPLE_VALUES: Dict[str, Any] = {
    # KTP
    "provinsi": "DKI JAKARTA",
    "kabupaten_kota": "JAKARTA UTARA",
    "nik": "3172021012890003",
    "nama": "BUDI SANTOSO",
    "tempat_lahir": "JAKARTA",
    "tanggal_lahir": "10-12-1989",
    "tempat_tgl_lahir": "JAKARTA, 10-12-1989",
    "jenis_kelamin": "LAKI-LAKI",
    "gol_darah": "O",
    "alamat": "JL. GAYA MOTOR III NO. 5",
    "rt_rw": "002/008",
    "kel_desa": "SUNGAI BAMBU",
    "kecamatan": "TANJUNG PRIOK",
    "agama": "ISLAM",
    "status_perkawinan": "KAWIN",
    "pekerjaan": "KARYAWAN SWASTA",
    "kewarganegaraan": "WNI",
    "berlaku_hingga": "SEUMUR HIDUP",
    "tanggal_terbit": "15-05-2020",
    # NPWP
    "no_npwp": "01.000.571.8-092.000",
    "nik_npwp16": "3172021012890003",
    "nama_wajib_pajak": "PT. ASTRA DAIHATSU MOTOR",
    "kpp": "KPP PRATAMA JAKARTA TANJUNG PRIOK",
    "tanggal_terdaftar": "10-02-2012",
    "status_wp": "WAJIB PAJAK BADAN",
    # KK
    "no_kk": "3172071604130001",
    "nama_kepala_keluarga": "ANDI TANTU",
    "kode_pos": "14330",
    "desa_kelurahan": "SUNGAI BAMBU",
    "tanggal_dikeluarkan": "21-05-2021",
    "jumlah_anggota": "4",
    "daftar_nik_anggota": "3172070107720001, 3172074107750002",
    "daftar_nama_anggota": "ANDI TANTU, DARNA",
    "kepala_dinas_dukcapil": "Drs. ANDI DARMAWAN",
    # Paspor
    "jenis_paspor": "P",
    "kode_negara": "IDN",
    "no_paspor": "C1234567",
    "nama_lengkap": "BUDI SANTOSO",
    "tanggal_pengeluaran": "12-01-2022",
    "tanggal_habis_berlaku": "12-01-2032",
    "no_reg": "1A11AA1234-ABC",
    "kantor_imigrasi": "KANIM KELAS I KHUSUS JAKARTA UTARA",
    "mrz_line_1": "P<IDNSANTOSO<<BUDI<<<<<<<<<<<<<<<<<<<<<<<<<<",
    "mrz_line_2": "C1234567<4IDN8912101M3201125<<<<<<<<<<<<<<04",
    # Invoice
    "merchant_or_header": "PT. HITACHI ASTEMO BEKASI MANUFACTURING",
    "vendor_address": "JL. Jababeka VI Kav. 28-36, Cikarang, Bekasi 17530",
    "vendor_npwp": "01.061.190.3-051.000",
    "buyer_name": "PT. ASTRA DAIHATSU MOTOR",
    "buyer_address": "JL. GAYA MOTOR III NO. 5 SUNTER II, JAKARTA UTARA",
    "invoice_number": "CD2022001047",
    "po_number": "4142242676",
    "faktur_pajak_no": "010.004-22.73728719",
    "date": "25-04-2022",
    "due_date": "10-06-2022",
    "payment_terms": "30 Days",
    "currency": "IDR",
    "subtotal": "80.616.060",
    "discount": "0",
    "tax": "8.867.766",
    "pph": "0",
    "materai": "10.000",
    "total": "89.493.826",
    "terbilang": "Delapan Puluh Sembilan Juta Empat Ratus Sembilan Puluh Tiga Ribu Delapan Ratus Dua Puluh Enam Rupiah",
    "bank_account": "BANK MANDIRI A/C: 121-00-3773-777-6",
    # Kwitansi
    "no_kwitansi": "KWT00002380",
    "tanggal": "13-04-2022",
    "kota_tempat": "Jakarta",
    "telah_terima_dari": "PT. ASTRA DAIHATSU MOTOR",
    "uang_sejumlah_terbilang": "Sepuluh Juta Lima Ratus Ribu Rupiah",
    "nominal": "10.500.000",
    "mata_uang": "IDR",
    "untuk_pembayaran": "Pelunasan Invoice No. ADM20220581",
    "penerima": "PRANITI",
    "metode_pembayaran": "Transfer Bank",
    # Faktur Pajak
    "kode_nomor_seri": "010.001-22.87280211",
    "tanggal_faktur": "06 Januari 2022",
    "nama_pkp_penjual": "PT AFIXKOGYO INDONESIA",
    "alamat_pkp_penjual": "JL. TENJOAYU NO. 47, KAB. SUKABUMI",
    "npwp_pkp_penjual": "01.451.192.7-052.000",
    "nama_pembeli": "PT. ASTRA DAIHATSU MOTOR",
    "alamat_pembeli": "JL. GAYA MOTOR III SUNTER II NO. 5, JAKARTA UTARA 14330",
    "npwp_pembeli": "01.000.571.8-092.000",
    "harga_jual_penggantian": "5.000.000,00",
    "dikurangi_potongan_harga": "0,00",
    "dikurangi_uang_muka": "0,00",
    "dasar_pengenaan_pajak": "5.000.000,00",
    "total_ppn": "550.000,00",
    "total_ppnbm": "0,00",
    "referensi": "FP22000021",
    "penandatangan": "Krisdiana Ginanti",
    # STNK
    "no_registrasi": "B 0910 S",
    "nama_pemilik": "TRISNA YUDHIANTO PRAKOSO",
    "merk": "CHEVROLET",
    "type": "FUK 52 S",
    "jenis": "MOBIL PENUMPANG",
    "model": "JEEP L.C.HDTP",
    "tahun_pembuatan": "2018",
    "isi_silinder": "2238",
    "nomor_rangka": "UB352CUN4469891",
    "nomor_mesin": "790603",
    "warna": "HITAM METALIK",
    "bahan_bakar": "SOLAR",
    "warna_tnkb": "HITAM",
    "tahun_registrasi": "2020",
    "nomor_bpkb": "6480573B",
    "berlaku_sampai": "16-05-2025",
    "total_pajak_skpd": "657.200",
    # Slip Gaji
    "nama_perusahaan": "PT. ALFARIAN TRIKUSUMA",
    "periode": "1 Juni 2026 - 30 Juni 2026",
    "nik_karyawan": "AT-1243",
    "nama_karyawan": "SULISTIAWATI NINGRUM",
    "jabatan": "Staf Operasional",
    "status_karyawan": "Karyawan Tetap",
    "gaji_pokok": "4.500.000",
    "total_penghasilan": "5.675.000",
    "pph21": "250.000",
    "total_potongan": "350.000",
    "penerimaan_bersih": "5.325.000",
    # Kontrak / Surat / Surat Jalan / Lainnya
    "no_kontrak": "PKS/2026/088/LEGAL",
    "judul_kontrak": "PERJANJIAN KERJASAMA PENGADAAN KOMPONEN",
    "pihak_pertama": "PT. ASTRA DAIHATSU MOTOR",
    "pihak_kedua": "PT. SYNCRUM LOGISTICS",
    "nilai_kontrak": "250.000.000",
    "tanggal_mulai": "01-01-2026",
    "tanggal_berakhir": "31-12-2026",
    "no_surat": "045/DIR/VI/2026",
    "perihal": "Pemberitahuan Jadwal Pengiriman Barang",
    "lampiran": "1 Berkas",
    "pengirim": "PT. SYNCRUM LOGISTICS",
    "no_surat_jalan": "SJ/2026/04/0091",
    "no_do": "DO-502210007038",
    "no_kendaraan": "B 9123 TXU",
    "nama_sopir": "HENDRA WIJAYA",
}


def _sample_for_field(f: Dict[str, Any]) -> str:
    fname = str(f.get("name") or "").strip().lower()
    if fname in SAMPLE_VALUES:
        return str(SAMPLE_VALUES[fname])
    ftype = str(f.get("type") or f.get("field_type") or "text").lower()
    if ftype == "date" or "tgl" in fname or "tanggal" in fname or "date" in fname:
        return "15-05-2026"
    if ftype == "number" or any(k in fname for k in ("total", "jumlah", "nominal", "harga", "saldo", "nilai", "biaya", "dosis")):
        return "1.500.000"
    if "no_" in fname or "nomor" in fname or "kode" in fname:
        return "DOC-2026-001"
    if "nama" in fname:
        return "BUDI SANTOSO"
    return f"Contoh {f.get('label') or fname}"


def build_json_example(cls: Dict[str, Any]) -> Dict[str, Any]:
    code = cls["code"]
    schema = cls.get("metadata_schema") or []
    if code == "table":
        return {
            "document_type": "table",
            "headers": ["No", "Nama Barang", "Qty", "Harga Satuan", "Total"],
            "rows": [
                ["1", "PANEL COWL TOP SIDE RH", "120", "9.265", "1.111.800"],
                ["2", "BRACKET WIPER MOTOR", "60", "9.135", "548.100"],
            ],
            "column_count": 5,
            "row_count": 2,
        }
    if not schema:
        return {
            "document_type": code,
            "full_text": "Contoh teks hasil ekstraksi OCR dokumen umum / tulisan tangan...",
            "entities": {
                "dates": ["15-05-2026"],
                "amounts": ["Rp 1.500.000"],
                "emails": ["admin@perusahaan.co.id"],
            },
        }
    fields = {str(f["name"]): _sample_for_field(f) for f in schema if f.get("name")}
    out: Dict[str, Any] = {
        "document_type": code,
        "class_name": cls["name"],
        "fields": fields,
    }
    if code == "invoice":
        out["math_check"] = {
            "checked": True,
            "verified": True,
            "formula": "Subtotal(80,616,060) - Diskon(0) + PPN(8,867,766) - PPh(0) + Materai(10,000) = 89,493,826",
        }
    return out


def generate_docs() -> None:
    classes = list_document_classes(active_only=False)
    docs_dir = ROOT / "docs"
    docs_dir.mkdir(parents=True, exist_ok=True)

    # 1. Export full machine-readable JSON catalog
    catalog = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "database": "OCR_Onpremises_db",
        "total_classes": len(classes),
        "classes": [],
    }
    for c in classes:
        catalog["classes"].append(
            {
                "code": c["code"],
                "name": c["name"],
                "description": c.get("description") or "",
                "retention_days": c.get("retention_days"),
                "min_confidence": c.get("min_confidence"),
                "auto_keywords": c.get("auto_keywords") or [],
                "metadata_schema": c.get("metadata_schema") or [],
                "example_json": build_json_example(c),
            }
        )

    json_path = docs_dir / "metadata_classes_schema.json"
    json_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8")

    # 2. Build styled HTML for PyMuPDF Story -> PDF
    now_str = datetime.now().strftime("%d %B %Y, %H:%M WIB")
    summary_rows = []
    for i, c in enumerate(classes, 1):
        sch = c.get("metadata_schema") or []
        ret = f"{c['retention_days']} hari" if c.get("retention_days") else "Global"
        conf = f"{int(round(float(c.get('min_confidence') or 0.8) * 100))}%"
        summary_rows.append(
            f"<tr>"
            f"<td style='text-align:center'>{i}</td>"
            f"<td><b>{html.escape(c['name'])}</b></td>"
            f"<td><code>{html.escape(c['code'])}</code></td>"
            f"<td style='text-align:center'>{len(sch)}</td>"
            f"<td style='text-align:center'>{ret}</td>"
            f"<td style='text-align:center'>{conf}</td>"
            f"</tr>"
        )

    class_sections = []
    for idx, c in enumerate(classes, 1):
        sch = c.get("metadata_schema") or []
        kws = c.get("auto_keywords") or []
        ret = f"{c['retention_days']} hari" if c.get("retention_days") else "Mengikuti Retensi Global"
        conf = f"{int(round(float(c.get('min_confidence') or 0.8) * 100))}%"
        desc = html.escape(c.get("description") or "-")
        kw_str = html.escape(", ".join(kws)) if kws else "-"

        if sch:
            f_rows = []
            for f in sch:
                fn = html.escape(str(f.get("name") or ""))
                fl = html.escape(str(f.get("label") or fn))
                ft = html.escape(str(f.get("type") or f.get("field_type") or "text"))
                req = "Wajib" if f.get("required") else "Opsional"
                rx = html.escape(str(f.get("regex") or "-"))
                f_rows.append(
                    f"<tr>"
                    f"<td><code>{fn}</code></td>"
                    f"<td>{fl}</td>"
                    f"<td style='text-align:center'>{ft}</td>"
                    f"<td style='text-align:center'>{req}</td>"
                    f"<td><code>{rx}</code></td>"
                    f"</tr>"
                )
            schema_html = (
                "<table>"
                "<thead><tr>"
                "<th style='width:24%'>Field Key</th>"
                "<th style='width:28%'>Label Tampilan</th>"
                "<th style='width:12%'>Tipe</th>"
                "<th style='width:12%'>Status</th>"
                "<th style='width:24%'>Regex Validasi</th>"
                "</tr></thead>"
                "<tbody>" + "".join(f_rows) + "</tbody></table>"
            )
        else:
            schema_html = "<p class='muted'>Class ini mengekstrak teks/tabel bebas tanpa skema field tetap.</p>"

        ex_json_str = html.escape(json.dumps(build_json_example(c), indent=2, ensure_ascii=False))
        class_sections.append(
            f"<div class='class-block'>"
            f"<h2>{idx}. {html.escape(c['name'])} <span class='code-pill'>{html.escape(c['code'])}</span></h2>"
            f"<p class='meta-line'><b>Deskripsi:</b> {desc}<br/>"
            f"<b>Retensi:</b> {ret} &nbsp;|&nbsp; <b>Min. Akurasi:</b> {conf} &nbsp;|&nbsp; <b>Jumlah Field:</b> {len(sch)}<br/>"
            f"<b>Auto-Keywords:</b> <span class='kw'>{kw_str}</span></p>"
            f"<h3>Daftar Field Metadata</h3>"
            f"{schema_html}"
            f"<h3>Contoh Output JSON</h3>"
            f"<pre>{ex_json_str}</pre>"
            f"</div>"
        )

    html_doc = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8"/>
<style>
  body {{
    font-family: Helvetica, Arial, sans-serif;
    font-size: 9pt;
    color: #1e293b;
    line-height: 1.4;
  }}
  .cover-banner {{
    background-color: #1e1b4b;
    color: #ffffff;
    padding: 16px 20px;
    border-radius: 6px;
    margin-bottom: 14px;
  }}
  .cover-banner h1 {{
    margin: 0 0 4px 0;
    font-size: 16pt;
    color: #ffffff;
  }}
  .cover-banner p {{
    margin: 0;
    font-size: 9pt;
    color: #c7d2fe;
  }}
  h2 {{
    font-size: 12pt;
    color: #312e81;
    border-bottom: 1.5px solid #4f46e5;
    padding-bottom: 3px;
    margin: 14px 0 6px 0;
  }}
  h3 {{
    font-size: 9.5pt;
    color: #334155;
    margin: 8px 0 4px 0;
  }}
  .code-pill {{
    font-family: Courier, monospace;
    font-size: 9pt;
    background-color: #e0e7ff;
    color: #3730a3;
    padding: 1px 6px;
  }}
  .meta-line {{
    font-size: 8.5pt;
    color: #475569;
    margin: 4px 0 8px 0;
  }}
  .kw {{
    color: #0f172a;
  }}
  .muted {{
    color: #64748b;
    font-style: italic;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 4px 0 8px 0;
    font-size: 8pt;
  }}
  th {{
    background-color: #eef2ff;
    color: #1e1b4b;
    text-align: left;
    padding: 4px 6px;
    border: 0.5px solid #cbd5e1;
  }}
  td {{
    padding: 3.5px 6px;
    border: 0.5px solid #e2e8f0;
    vertical-align: top;
  }}
  code {{
    font-family: Courier, monospace;
    font-size: 7.8pt;
    color: #4338ca;
  }}
  pre {{
    font-family: Courier, monospace;
    font-size: 7.4pt;
    background-color: #f8fafc;
    border: 0.6px solid #cbd5e1;
    padding: 8px 10px;
    margin: 4px 0 10px 0;
    color: #0f172a;
    white-space: pre-wrap;
    line-height: 1.3;
  }}
  .class-block {{
    page-break-inside: avoid;
    margin-bottom: 12px;
  }}
</style>
</head>
<body>
  <div class="cover-banner">
    <h1>Dokumentasi Metadata &amp; Skema JSON — OCR On-Premise</h1>
    <p>Total {len(classes)} Document Classes Aktif (PostgreSQL: OCR_Onpremises_db) &nbsp;|&nbsp; Dibuat: {now_str}</p>
  </div>

  <h2>Ringkasan Seluruh Class Dokumen ({len(classes)} Class)</h2>
  <table>
    <thead>
      <tr>
        <th style="width:6%;text-align:center">No</th>
        <th style="width:32%">Nama Class</th>
        <th style="width:20%">Kode Class</th>
        <th style="width:12%;text-align:center">Jumlah Field</th>
        <th style="width:15%;text-align:center">Retensi</th>
        <th style="width:15%;text-align:center">Min. Akurasi</th>
      </tr>
    </thead>
    <tbody>
      {"".join(summary_rows)}
    </tbody>
  </table>

  {"".join(class_sections)}
</body>
</html>"""

    pdf_path = docs_dir / "Dokumentasi_Metadata_Class_OCR.pdf"
    raw_pdf_path = docs_dir / "_raw_meta.pdf"
    story = pymupdf.Story(html=html_doc)
    writer = pymupdf.DocumentWriter(str(raw_pdf_path))
    mediabox = pymupdf.paper_rect("a4")
    where = mediabox + (36, 36, -36, -42)  # Margins

    page_num = 0
    more = True
    while more:
        page_num += 1
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()
    del writer

    # Add clean page numbers in footer and save directly to final pdf_path
    doc = pymupdf.open(str(raw_pdf_path))
    total_pages = len(doc)
    for idx_p, pg in enumerate(doc, 1):
        footer_rect = pymupdf.Rect(36, mediabox.height - 28, mediabox.width - 36, mediabox.height - 10)
        pg.insert_textbox(
            footer_rect,
            f"OCR On-Premise — Dokumentasi Metadata & Skema JSON ({len(classes)} Class)    |    Halaman {idx_p} / {total_pages}",
            fontsize=7.5,
            fontname="helv",
            color=(0.4, 0.45, 0.52),
            align=pymupdf.TEXT_ALIGN_CENTER,
        )
    doc.save(str(pdf_path), deflate=True)
    doc.close()
    try:
        raw_pdf_path.unlink(missing_ok=True)
    except Exception:
        pass

    print(f"SUCCESS: Generated {pdf_path} ({total_pages} pages, {pdf_path.stat().st_size:,} bytes)")
    print(f"SUCCESS: Generated {json_path} ({json_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    generate_docs()
