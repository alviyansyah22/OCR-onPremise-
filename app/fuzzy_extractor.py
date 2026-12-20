"""Universal Typo-Tolerant Fuzzy Label-to-Schema Rescue Engine (100% Offline, <5ms CPU).

Solves the #1 real-world OCR structured-extraction gap across ALL document types:
when OCR accurately reads the field VALUE, but introduces a 1-3 character typo or missing space
in the field LABEL (e.g. 'Termpat/TgiLahir : TAPIR, 10-12-1989', 'StatPerkawinan : KAWIN',
'Invoce No : INV-001', 'Alarnat : JL ...', 'Jurnlah Total : 1.500.000').
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

try:
    from rapidfuzz import fuzz as _rf_fuzz
except Exception:
    _rf_fuzz = None


# Rich bilingual aliases for standard fields across KTP, NPWP, KK, Paspor, Invoice, Kwitansi, Faktur Pajak, Kontrak, Surat
_FIELD_ALIASES: Dict[str, List[str]] = {
    # KTP
    "nik": ["nik", "nomor induk kependudukan", "no nik"],
    "nama": ["nama", "nama lengkap", "full name"],
    "tempat_tgl_lahir": ["tempat tgl lahir", "tempat tanggal lahir", "tmpt tgl lahir", "ttl"],
    "jenis_kelamin": ["jenis kelamin", "kelamin", "sex"],
    "gol_darah": ["gol darah", "golongan darah", "goldarah"],
    "alamat": ["alamat", "alamat kantor", "alamat wajib pajak", "address"],
    "rt_rw": ["rt rw", "rtrw"],
    "kel_desa": ["kel desa", "desa kel", "kelurahan desa", "desa kelurahan", "keldesa"],
    "kecamatan": ["kecamatan", "kec"],
    "agama": ["agama", "religion"],
    "status_perkawinan": ["status perkawinan", "status kawin", "stat perkawinan", "perkawinan"],
    "pekerjaan": ["pekerjaan", "occupation"],
    "kewarganegaraan": ["kewarganegaraan", "nationality", "warga negara"],
    "berlaku_hingga": ["berlaku hingga", "berlaku sampai", "valid until"],
    # NPWP & KK
    "no_npwp": ["npwp", "nomor npwp", "no npwp"],
    "nama_wajib_pajak": ["nama wajib pajak", "nama wp", "nama"],
    "kpp": ["kpp", "kpp terdaftar", "kpp pratama"],
    "tanggal_terdaftar": ["tanggal terdaftar", "tgl terdaftar", "terdaftar"],
    "no_kk": ["no kk", "nomor kk", "kartu keluarga"],
    "nama_kepala_keluarga": ["nama kepala keluarga", "kepala keluarga"],
    "kode_pos": ["kode pos", "kodepos"],
    "desa_kelurahan": ["desa kelurahan", "kelurahan desa", "kel desa"],
    "kabupaten_kota": ["kabupaten kota", "kab kota", "kota kabupaten"],
    "provinsi": ["provinsi", "propinsi"],
    "tanggal_dikeluarkan": ["tanggal dikeluarkan", "tgl dikeluarkan", "dikeluarkan tanggal"],
    "status_wp": ["status wp", "jenis wp", "status wajib pajak"],
    # Paspor
    "jenis_paspor": ["jenis", "type", "jenis type", "jenis paspor"],
    "kode_negara": ["kode negara", "country code"],
    "no_paspor": ["no paspor", "nomor paspor", "passport no", "passport number"],
    "nama_lengkap": ["nama lengkap", "full name", "nama"],
    "tempat_lahir": ["tempat lahir", "place of birth", "tmpt lahir"],
    "tanggal_lahir": ["tanggal lahir", "tgl lahir", "date of birth", "dob"],
    "tanggal_pengeluaran": ["tgl pengeluaran", "tanggal pengeluaran", "date of issue"],
    "tanggal_habis_berlaku": ["tgl habis berlaku", "tanggal habis berlaku", "date of expiry"],
    "no_reg": ["no reg", "reg no", "nomor registrasi"],
    "kantor_imigrasi": ["kantor yang mengeluarkan", "issuing office", "kantor imigrasi"],
    # Invoice
    "merchant_or_header": ["nama perusahaan", "company name", "nama perusahaan company name", "pembayaran dialamatkan ke"],
    "vendor_address": ["alamat npwp", "tax id address", "alamat npwp tax id address"],
    "vendor_npwp": ["npwp", "n p w p", "npwp tax id", "nomor pokok wajib pajak"],
    "invoice_number": [
        "invoice no", "no invoice", "invoice number", "no faktur", "no tagihan",
        "no tagihan invoice no", "nomor nota", "no nota", "proforma", "proforma no",
        "inv no", "bill no", "nomor",
    ],
    "po_number": ["po no", "no po", "po number", "purchase order", "no p o", "no kontrak", "contract no", "nomor d o", "nomor b l"],
    "faktur_pajak_no": ["faktur pajak no", "no faktur pajak", "nomor faktur pajak", "nomor seri", "kode dan nomor seri"],
    "date": ["tanggal", "tgl", "date", "invoice date", "tanggal invoice", "tgl invoice", "tanggal tagihan", "tanggal tagihan invoice date", "tanggal penyerahan"],
    "due_date": ["jatuh tempo", "due date", "tanggal jatuh tempo", "tgl jatuh tempo", "tgl pembayaran", "payment due", "terms of payment due date"],
    "payment_terms": ["payment term", "credit term", "syarat pembayaran", "terms", "top"],
    "buyer_name": [
        "kepada", "kepada to", "bill to", "customer", "customer name", "pembeli",
        "nama pembeli", "sold to", "untuk perusahaan", "perusahaan", "pengguna jasa",
        "nama pelanggan", "nama account", "account name",
    ],
    "subtotal": [
        "subtotal", "sub total", "dpp", "dasar pengenaan pajak", "dasar pengenaan pajak dpp",
        "jumlah harga", "jumlah sebelum ppn", "jumlah sebelum ppn 10",
    ],
    "discount": ["diskon", "discount", "potongan", "potongan harga"],
    "tax": ["ppn", "ppn 10", "ppn 11", "jumlah ppn", "jumlah ppn 10", "vat", "vat 10", "tax", "pajak"],
    "pph": ["pph", "pph 23", "withholding tax"],
    "materai": ["materai", "meterai", "stamp duty", "bea meterai", "bea meterai lunas", "biaya materai", "biaya materai awal"],
    "total": [
        "grand total", "total", "total bayar", "total tagihan", "total tagihan total amount",
        "total harus dibayar", "total harus dibayar amount due", "tagihan bulan ini",
        "amount due", "jumlah bayar", "jumlah pembayaran", "jumlah dibayarkan", "jumlah",
    ],
    "terbilang": ["terbilang", "terbilang in words", "uang sejumlah", "in words", "amount received in writing", "the sum of"],
    # Kwitansi
    "no_kwitansi": ["no kwitansi", "no kuitansi", "nomor kwitansi", "nomor"],
    "telah_terima_dari": ["telah terima dari", "sudah terima dari", "diterima dari"],
    "uang_sejumlah_terbilang": ["uang sejumlah", "banyaknya uang", "terbilang"],
    "untuk_pembayaran": ["untuk pembayaran", "guna pembayaran", "keterangan"],
    "nominal": ["jumlah", "nominal", "rp", "total"],
    # Faktur Pajak
    "kode_nomor_seri": ["kode dan nomor seri faktur pajak", "nomor seri faktur pajak", "nomor seri"],
    "dasar_pengenaan_pajak": ["dasar pengenaan pajak", "dpp"],
    "total_ppn": ["total ppn", "ppn"],
    "total_ppnbm": ["total ppnbm", "ppnbm"],
    "referensi": ["referensi", "ref"],
    # Kontrak & Surat
    "no_kontrak": ["nomor kontrak", "no kontrak", "no perjanjian", "nomor"],
    "no_surat": ["nomor surat", "no surat", "nomor"],
    "perihal": ["perihal", "hal", "subject"],
    "lampiran": ["lampiran", "attachment"],
    # STNK
    "no_registrasi": ["nomor registrasi", "no registrasi", "nomor polisi", "no pol"],
    "nama_pemilik": ["nama pemilik", "pemilik"],
    "merk": ["merk", "merek"],
    "type": ["type", "tipe"],
    "jenis": ["jenis", "jenis kendaraan"],
    "model": ["model"],
    "tahun_pembuatan": ["tahun pembuatan", "thn pembuatan"],
    "isi_silinder": ["isi silinder", "silinder", "cc"],
    "nomor_rangka": ["nomor rangka", "nomor rangka nik vin", "no rangka"],
    "nomor_mesin": ["nomor mesin", "no mesin"],
    "warna": ["warna", "warna kendaraan"],
    "bahan_bakar": ["bahan bakar", "bbm"],
    "warna_tnkb": ["warna tnkb"],
    "tahun_registrasi": ["tahun registrasi", "thn registrasi"],
    "nomor_bpkb": ["nomor bpkb", "no bpkb"],
    "berlaku_sampai": ["berlaku sampai", "masa berlaku"],
    # Slip Gaji
    "nik_karyawan": ["nik", "nip", "id karyawan", "no pegawai"],
    "nama_karyawan": ["nama", "nama karyawan", "nama pegawai"],
    "jabatan": ["jabatan", "posisi", "position"],
    "status_karyawan": ["status", "status karyawan"],
    "gaji_pokok": ["gaji pokok", "basic salary"],
    "total_penghasilan": ["total a", "total penghasilan", "jumlah penghasilan"],
    "pph21": ["pph 21", "pph21"],
    "total_potongan": ["total b", "total potongan", "jumlah potongan"],
    "penerimaan_bersih": ["penerimaan bersih", "penerimaan bersih a b", "take home pay", "gaji bersih"],
    "nama_perusahaan": ["nama perusahaan", "perusahaan", "company", "pt", "cv"],
    "periode": ["periode", "periode gaji", "bulan", "pay period"],
    "tanggal": ["tanggal", "tgl", "date", "tanggal dokumen"],
    # KTP & NPWP & KK & Paspor extras
    "tanggal_penerbitan": ["tanggal penerbitan", "tgl terbit", "dikeluarkan tanggal"],
    "nik_npwp16": ["nik", "npwp16", "npwp 16", "nik npwp16", "nomor induk kependudukan"],
    "jumlah_anggota": ["jumlah anggota", "total anggota", "jml anggota"],
    "daftar_nik_anggota": ["nik anggota", "daftar nik", "nik"],
    "daftar_nama_anggota": ["nama anggota", "nama lengkap"],
    "kepala_dinas_dukcapil": ["kepala dinas", "kadis dukcapil", "pejabat dukcapil"],
    "mrz_line_1": ["mrz 1", "mrz line 1"],
    "mrz_line_2": ["mrz 2", "mrz line 2"],
    # Invoice extras
    "buyer_address": ["alamat pembeli", "alamat pelanggan", "bill to address", "ship to"],
    "currency": ["mata uang", "currency", "valuta"],
    "bank_account": ["rekening bank", "no rekening", "account no", "bank account", "transfer ke"],
    # Surat Jalan / DO
    "no_surat_jalan": ["no surat jalan", "nomor surat jalan", "no sj", "no do", "delivery order no"],
    "no_po": ["no po", "nomor po", "po no", "purchase order"],
    "pengirim": ["pengirim", "dikirim oleh", "dari", "shipper", "sender"],
    "penerima": ["penerima", "kepada", "diterima oleh", "consignee", "receiver"],
    # Kwitansi extras
    "kota_tempat": ["kota", "tempat", "lokasi"],
    "mata_uang": ["mata uang", "currency", "valuta"],
    "metode_pembayaran": ["metode pembayaran", "cara bayar", "pembayaran", "payment method", "tunai", "qris", "debit"],
    # Faktur Pajak
    "tanggal_faktur": ["tanggal faktur", "tgl faktur", "tanggal"],
    "nama_pkp_penjual": ["nama pkp", "nama penjual", "pengusaha kena pajak", "nama"],
    "alamat_pkp_penjual": ["alamat pkp", "alamat penjual", "alamat"],
    "npwp_pkp_penjual": ["npwp pkp", "npwp penjual", "npwp"],
    "nama_pembeli": ["nama pembeli", "pembeli bkp", "penerima jkp", "nama"],
    "alamat_pembeli": ["alamat pembeli", "alamat penerima", "alamat"],
    "npwp_pembeli": ["npwp pembeli", "npwp penerima", "npwp"],
    "harga_jual_penggantian": ["harga jual", "harga jual penggantian", "penggantian", "uang muka"],
    "dikurangi_potongan_harga": ["dikurangi potongan harga", "potongan harga", "diskon"],
    "dikurangi_uang_muka": ["dikurangi uang muka", "uang muka yang telah diterima", "uang muka"],
    "penandatangan": ["penandatangan", "ditandatangani oleh", "hormat kami", "pejabat"],
    # Kontrak / PKS
    "judul_perjanjian": ["judul perjanjian", "perjanjian kerja sama", "kontrak", "perjanjian"],
    "tanggal_perjanjian": ["tanggal perjanjian", "tgl perjanjian", "tanggal kontrak", "pada hari ini"],
    "pihak_pertama": ["pihak pertama", "pihak kesatu", "pihak i"],
    "pihak_kedua": ["pihak kedua", "pihak ii"],
    "nilai_kontrak": ["nilai kontrak", "nilai perjanjian", "nilai pekerjaan", "harga kontrak"],
    "masa_berlaku": ["masa berlaku", "jangka waktu", "periode kontrak", "berlaku sampai"],
    "lokasi_penandatanganan": ["lokasi penandatanganan", "ditandatangani di", "tempat"],
    "daftar_pasal": ["pasal", "daftar pasal"],
    "ringkasan": ["ringkasan", "uraian", "keterangan"],
    # Surat Resmi / Memo
    "tanggal_surat": ["tanggal surat", "tgl surat", "tanggal"],
    "pengirim_instansi": ["pengirim", "instansi", "dari", "unit kerja"],
    "penerima_tujuan": ["kepada", "kepada yth", "yth", "penerima", "tujuan"],
    "tembusan": ["tembusan", "cc"],
    "nominal_terkait": ["nominal", "jumlah", "nilai", "sebesar"],
    # SIM
    "golongan_sim": ["golongan sim", "gol sim", "sim", "golongan"],
    "no_sim": ["no sim", "nomor sim", "sim no"],
    "polda_penerbit": ["polda", "satpas", "polres", "penerbit"],
    # Akta Notaris / Kelahiran / Pendirian
    "jenis_akta": ["jenis akta", "akta pendirian", "akta kelahiran", "akta perubahan", "akta"],
    "no_akta": ["no akta", "nomor akta", "nomor"],
    "tanggal_akta": ["tanggal akta", "tgl akta", "tanggal"],
    "nama_notaris_pejabat": ["notaris", "nama notaris", "pejabat", "ppat"],
    "nama_subjek_pihak": ["nama subjek", "nama perusahaan", "nama anak", "nama pihak", "penghadap"],
    "tempat_terbit": ["tempat terbit", "kedudukan", "di kota", "kota"],
    "nik_atau_identitas": ["nik", "no identitas", "ktp", "identitas"],
    "uraian_ringkas": ["uraian", "ringkasan", "tentang"],
    # Struk Belanja / POS / EDC
    "nama_toko": ["nama toko", "merchant", "outlet", "toko", "spbu"],
    "alamat_toko": ["alamat toko", "cabang", "lokasi", "alamat"],
    "tanggal_waktu": ["tanggal", "tgl", "waktu", "date", "time"],
    "no_struk": ["no struk", "no bon", "no transaksi", "receipt no", "trx", "ref"],
    "kasir": ["kasir", "cashier", "operator", "staff"],
    "diskon": ["diskon", "hemat", "potongan", "discount"],
    "ppn": ["ppn", "pb1", "pajak", "tax"],
    "total_bayar": ["total bayar", "grand total", "total", "jumlah bayar", "nett", "tunai"],
    "kembalian": ["kembalian", "kembali", "change"],
    # Bond / Bank Garansi
    "jenis_bond": ["jenis bond", "bank garansi", "jaminan pelaksanaan", "performance bond", "bid bond"],
    "no_bond": ["no bond", "nomor garansi", "no jaminan", "bond no", "no bg"],
    "penerbit_bank_asuransi": ["penerbit", "bank penerbit", "asuransi", "surety"],
    "principal_terjamin": ["terjamin", "principal", "kontraktor", "pemohon"],
    "beneficiary_penerima": ["penerima jaminan", "beneficiary", "obligee", "pemilik proyek"],
    "nilai_jaminan": ["nilai jaminan", "nominal jaminan", "sebesar", "amount"],
    "tanggal_terbit": ["tanggal terbit", "tgl terbit", "diterbitkan tanggal", "issue date"],
    "tanggal_jatuh_tempo": ["tanggal berakhir", "jatuh tempo", "berlaku sampai", "expiry date"],
    "proyek_kontrak_ref": ["proyek", "referensi kontrak", "no kontrak", "pekerjaan"],
    # Rekening Koran
    "nama_bank": ["nama bank", "bank"],
    "no_rekening": ["no rekening", "nomor rekening", "account number", "no rek", "a c no"],
    "periode_mutasi": ["periode", "periode mutasi", "statement period", "tanggal"],
    "saldo_awal": ["saldo awal", "opening balance", "beginning balance"],
    "total_kredit": ["total kredit", "mutasi kredit", "mutasi cr", "total credit"],
    "total_debet": ["total debet", "mutasi debet", "mutasi db", "total debit"],
    "saldo_akhir": ["saldo akhir", "closing balance", "ending balance"],
    "cabang_bank": ["cabang", "kcp", "kcu", "branch"],
    # Resep Obat / Medis
    "nama_faskes_klinik": ["rumah sakit", "klinik", "apotek", "faskes", "puskesmas"],
    "nama_dokter": ["dokter", "nama dokter", "dr", "pemeriksa"],
    "no_sip_dokter": ["no sip", "sip", "str", "no str"],
    "tanggal_resep": ["tanggal resep", "tgl resep", "tanggal"],
    "nama_pasien": ["nama pasien", "pasien", "pro", "nama"],
    "umur_tgl_lahir": ["umur", "usia", "tgl lahir", "umur tgl lahir"],
    "daftar_obat_dosis": ["obat", "r/", "daftar obat", "dosis"],
    "aturan_pakai": ["aturan pakai", "signa", "cara pakai"],
    "catatan_dokter": ["catatan", "alergi", "catatan dokter"],
    # Hasil Laboratorium Medis
    "nama_lab_rs": ["laboratorium", "nama lab", "rumah sakit", "klinik"],
    "no_lab_rm": ["no lab", "no rm", "rekam medis", "no reg"],
    "tanggal_periksa": ["tanggal periksa", "tgl periksa", "tanggal sampling", "tanggal"],
    "jenis_kelamin_umur": ["jenis kelamin", "kelamin umur", "sex age", "umur"],
    "dokter_pengirim": ["dokter pengirim", "pengirim", "penanggung jawab", "dr pengirim"],
    "jenis_pemeriksaan": ["jenis pemeriksaan", "pemeriksaan", "parameter", "test"],
    "hasil_abnormal_catatan": ["hasil", "catatan", "kesan", "abnormal"],
    "kesimpulan_dokter": ["kesimpulan", "saran", "catatan dokter"],
    # Manual Teknis / SOP / Datasheet
    "judul_dokumen": ["judul dokumen", "judul", "sop", "manual", "datasheet"],
    "kode_dokumen": ["kode dokumen", "no dokumen", "doc no", "nomor sop"],
    "versi_revisi": ["versi", "revisi", "rev", "edition"],
    "tanggal_efektif": ["tanggal efektif", "tanggal berlaku", "effective date", "berlaku"],
    "model_perangkat": ["model", "tipe perangkat", "part number", "series"],
    "pabrikan_pembuat": ["pabrikan", "departemen", "divisi", "manufacturer", "dibuat oleh"],
    "spesifikasi_utama": ["spesifikasi", "specifications", "spek"],
    "peringatan_keselamatan": ["peringatan", "keselamatan", "warning", "caution", "safety"],
    # STNK extra
    "total_pajak_skpd": ["jumlah", "total pajak", "total skpd", "pkb", "swdkllj"],
    # BPJS / Kartu Indonesia Sehat (KIS)
    "nomor_kartu": ["nomor kartu", "no kartu", "no bpjs", "no kis", "id peserta"],
    "faskes_tingkat_i": ["faskes tingkat i", "faskes tingkat 1", "faskes tk 1", "faskes"],
    "www_bpjs_kesehatan_go_id": ["bpjs kesehatan", "website"],
}


_LEARNED_ALIAS_CACHE: Dict[str, Dict[str, List[str]]] = {}


def invalidate_learned_aliases_cache() -> None:
    _LEARNED_ALIAS_CACHE.clear()


def _get_learned_aliases_for_doc_type(doc_type: str) -> Dict[str, List[str]]:
    dt = (doc_type or "general").strip().lower()
    if dt in _LEARNED_ALIAS_CACHE:
        return _LEARNED_ALIAS_CACHE[dt]
    mapping: Dict[str, List[str]] = {}
    try:
        from app.db import list_learned_field_aliases

        for row in list_learned_field_aliases(doc_type=dt):
            fn = str(row.get("field_name") or "").strip().lower()
            al = str(row.get("alias_label") or "").strip().lower()
            if fn and al:
                mapping.setdefault(fn, []).append(al)
    except Exception:
        pass
    _LEARNED_ALIAS_CACHE[dt] = mapping
    return mapping


_OCR_LABEL_TRANS = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "6": "g", "8": "b"})


def _norm_key(s: str) -> str:
    raw = re.sub(r"[^a-z0-9]", "", (s or "").lower())
    return raw.translate(_OCR_LABEL_TRANS)


def _extract_label_value_pairs(full_text: str) -> List[Tuple[str, str]]:
    """Extract (label, value) pairs from OCR text, including lines with 2 pairs like 'Jenis Kelamin : LAKI-LAKI Gol. Darah : -'."""
    pairs: List[Tuple[str, str]] = []
    if not full_text:
        return pairs

    for raw_line in full_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        # Also support "LABEL = VALUE" lines (e.g. TPK KOJA: "JUMLAH DIBAYARKAN = 525,074")
        if ":" not in line and "=" in line:
            eq_idx = line.find("=")
            lbl = line[:eq_idx].strip(" -|.")
            val = line[eq_idx + 1:].strip()
            if lbl and val and len(lbl) <= 48:
                pairs.append((lbl, val))
            continue

        if ":" not in line:
            continue

        # Handle 2-column lines containing 2 colons (e.g. "Jenis kelamin : LAKI-LAKI Gol. Darah : -")
        # Avoid splitting time strings like "09:05:17"
        colons = [m.start() for m in re.finditer(r"(?<!\d):(?!\d)", line)]
        if not colons:
            continue

        if len(colons) == 1:
            idx = colons[0]
            lbl = line[:idx].strip(" -|.")
            val = line[idx + 1:].strip()
            if lbl and val:
                pairs.append((lbl, val))
        else:
            # Split multi-colon line into segments cleanly
            segments: List[Tuple[str, str]] = []
            prev_start = 0
            for i, cpos in enumerate(colons):
                left = line[prev_start:cpos].strip()
                if i == 0:
                    lbl = left
                else:
                    # Last 1-3 words before colon form the new label; earlier words belong to previous value
                    tokens = left.split()
                    split_k = min(2, max(1, len(tokens) - 1))
                    if len(tokens) >= 3 and tokens[-2].lower().rstrip(".") in ("gol", "tgl", "no", "kode", "status", "jenis", "dasar"):
                        split_k = 2
                    elif len(tokens) >= 2:
                        split_k = 2 if len(tokens[-1]) <= 6 and len(tokens[-2]) <= 6 else 1
                    else:
                        split_k = 1
                    prev_val = " ".join(tokens[:-split_k]).strip()
                    lbl = " ".join(tokens[-split_k:]).strip()
                    if segments:
                        segments[-1] = (segments[-1][0], prev_val)
                segments.append((lbl.strip(" -|."), ""))
                prev_start = cpos + 1

            tail = line[prev_start:].strip()
            if segments:
                segments[-1] = (segments[-1][0], tail)
            for l_seg, v_seg in segments:
                if l_seg and v_seg:
                    pairs.append((l_seg, v_seg))

    return pairs


def _similarity(a: str, b: str) -> float:
    na, nb = _norm_key(a), _norm_key(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    # Guard against very short strings matching long ones accidentally
    if min(len(na), len(nb)) < 3:
        return 0.0
    if _rf_fuzz is not None:
        return float(_rf_fuzz.ratio(na, nb)) / 100.0
    return SequenceMatcher(None, na, nb).ratio()


# Common Indonesian document label words across all 24 classes that must NEVER be accepted as field values
_UNIVERSAL_LABEL_WORDS: Tuple[str, ...] = (
    "keluarga", "kepala", "alamat", "kecamatan", "kelurahan", "kabupaten", "kota",
    "provinsi", "propinsi", "kodepos", "kode pos", "tanggal", "dikeluarkan", "berlaku",
    "pekerjaan", "perkawinan", "kewarganegaraan", "agama", "kelamin", "tempat", "lahir",
    "paspor", "passport", "negara", "imigrasi", "pengeluaran", "mengeluarkan",
    "nomor", "invoice", "faktur", "tagihan", "subtotal", "jumlah", "total", "terbilang",
    "penerima", "pengirim", "pembeli", "wajib pajak", "terdaftar", "registrasi",
    "rangka", "mesin", "silinder", "bpkb", "pemilik", "jabatan", "penghasilan", "potongan",
    "rekening", "saldo", "mutasi", "periode", "cabang", "jaminan", "garansi", "terjamin",
    "notaris", "perjanjian", "kontrak", "pihak", "pasal", "perihal", "lampiran", "tembusan",
    "pasien", "dokter", "pemeriksaan", "laboratorium", "faskes", "kartu", "kasir", "struk",
    "kembalian", "diskon", "spesifikasi", "revisi", "efektif", "satpas", "polda",
)


def is_label_bleed_value(value: str, candidates_names: List[str]) -> bool:
    """Layer 3 — Universal Anti-Label-Bleed Fuzzy Guard.

    Detects when an extracted value is actually a typo'd fragment of the field's own label
    or a multi-word bilingual header/label row (e.g. 'Kekarga', 'KODE PES', 'ERTH KALAMIN SEX TEMPAT LAHIR PLACE OF BIRTH').
    """
    v = re.sub(r"\s+", " ", (value or "")).strip(" :;-|.,/")
    if not v:
        return False
    # Never flag valid numeric IDs, dates, or blood types
    if re.search(r"\d{4,}", v) or re.fullmatch(r"(?:A|B|AB|O|-|WNI|WNA)", v.upper()):
        return False

    words = [w.strip(" :;-|.,/") for w in v.split() if len(w.strip(" :;-|.,/")) >= 3]
    _EN_LABEL_WORDS = (
        "place", "birth", "date", "issue", "expiry", "sex", "name", "full",
        "type", "country", "code", "office", "issuing", "nationality", "passport",
    )
    if len(words) >= 3:
        lbl_hits = sum(
            1 for w in words
            if any(_similarity(w, lw) >= 0.78 for lw in _UNIVERSAL_LABEL_WORDS)
            or any(_similarity(w, ew) >= 0.80 for ew in _EN_LABEL_WORDS)
        )
        if (lbl_hits / len(words)) >= 0.50:
            return True

    if len(v.split()) > 3:
        return False

    # Build label tokens from this field's aliases + universal label vocabulary
    label_targets: List[str] = list(_UNIVERSAL_LABEL_WORDS)
    for cname in candidates_names:
        label_targets.append(cname)
        for tok in re.split(r"[\s/_-]+", cname):
            if len(tok) >= 4:
                label_targets.append(tok)

    for target in label_targets:
        sim = _similarity(v, target)
        # Strict enough not to reject real short names, strong enough to catch Kekarga/Kekara (86%), KODE PES (86%), SATER/KOTA (78%)
        if sim >= 0.76:
            return True
    return False


def _strip_leading_label_bleed(value: str, candidates_names: List[str]) -> str:
    """Strip a stray typo'd tail-word of the field's label from the start of a value (e.g. 'Kekara SUHAIMI' -> 'SUHAIMI')."""
    v = re.sub(r"\s+", " ", (value or "")).strip(" :;-|.")
    if not v:
        return ""
    tokens = v.split()
    if len(tokens) < 2:
        return v
    tail_label_words = set()
    for cname in candidates_names:
        parts = [p for p in re.split(r"[\s/_-]+", cname) if len(p) >= 4]
        if parts:
            tail_label_words.add(parts[-1])
            for p in parts:
                tail_label_words.add(p)
    # Strip up to 2 leading tokens if they fuzzy-match a label word AND are not all-caps value words when followed by all-caps
    idx = 0
    while idx < min(2, len(tokens) - 1):
        tok = tokens[idx].strip(" :;.,/")
        if len(tok) >= 4 and any(_similarity(tok, lw) >= 0.75 for lw in tail_label_words):
            idx += 1
        else:
            break
    return " ".join(tokens[idx:]).strip(" :;-|.")


def _extract_colon_free_fuzzy(
    lines: List[str],
    candidates_names: List[str],
    used_line_indices: set,
) -> Tuple[float, int, Optional[str]]:
    """Layer 1 & 2 — Colon-Free Fuzzy Sliding-Window Anchor Matching + TitleCase->CAPS Boundary.

    Handles lines where ':' was dropped by OCR AND the anchor label has typos:
    e.g. 'Nama Kepala Kekara SUHAIMI' -> matches 'Nama Kepala Keluarga' (90%) -> returns 'SUHAIMI'!
    """
    best_score = 0.0
    best_line_idx = -1
    best_val: Optional[str] = None

    for l_idx, raw_line in enumerate(lines):
        if l_idx in used_line_indices:
            continue
        line = raw_line.strip()
        if not line or ":" in line:
            continue
        tokens = line.split()
        if len(tokens) < 2:
            continue

        max_k = min(5, len(tokens) - 1)
        for k in range(1, max_k + 1):
            prefix = " ".join(tokens[:k])
            rest = " ".join(tokens[k:]).strip(" :;-|.")
            if not rest:
                continue
            sim = max((_similarity(prefix, cand) for cand in candidates_names), default=0.0)
            if sim < 0.74:
                continue

            # Layer 2 bonus: TitleCase anchor ending -> UPPERCASE value transition (e.g. 'Kekara' -> 'SUHAIMI')
            prev_tok = tokens[k - 1]
            next_tok = tokens[k]
            is_title_to_caps = (
                len(prev_tok) >= 2
                and len(next_tok) >= 2
                and prev_tok[0].isupper()
                and any(ch.islower() for ch in prev_tok[1:])
                and (next_tok.isupper() or next_tok[0].isdigit())
            )
            # Prefer full multi-word anchor matches (e.g. 3 words 'Faskes Tingkat I' over 1 word 'Faskes')
            eff_score = sim + (0.04 if is_title_to_caps else 0.0) + (0.03 * min(k, 4))
            if eff_score > best_score and not is_label_bleed_value(rest, candidates_names):
                best_score = eff_score
                best_line_idx = l_idx
                best_val = rest

    return best_score, best_line_idx, best_val


def _clean_rescued_value(field_name: str, val: str) -> Optional[str]:
    v = re.sub(r"\s+", " ", (val or "")).strip()
    if not v:
        return None
    if field_name == "gol_darah":
        m = re.search(r"(AB|A|B|O|-)", v.upper())
        return m.group(1) if m else v[:3]
    v = v.strip(" :;.,")
    if not v:
        return None
    if field_name == "status_perkawinan":
        up = v.upper()
        if "BELUM" in up:
            return "BELUM KAWIN"
        if "CERAI HIDUP" in up:
            return "CERAI HIDUP"
        if "CERAI MATI" in up:
            return "CERAI MATI"
        if "KAWIN" in up:
            return "KAWIN"
    if field_name == "jenis_kelamin":
        up = v.upper()
        if "LAK" in up:
            return "LAKI-LAKI"
        if "PEREMPUAN" in up or "WANITA" in up:
            return "PEREMPUAN"
    return v


def rescue_missing_fields_fuzzy(
    doc_type: str,
    schema: List[Dict[str, Any]],
    fields: Dict[str, Any],
    field_sources: Dict[str, str],
    full_text: str,
) -> int:
    """Fill empty OR label-bleed-corrupted schema fields using 3-Layer Fuzzy Anchor Engine.

    Layer 1: Fuzzy Sliding-Window Anchor Matching on both 'Label : Value' and colon-free lines
             (e.g. 'Nama Kepala Kekara SUHAIMI' -> 'SUHAIMI').
    Layer 2: TitleCase -> UPPERCASE boundary detection.
    Layer 3: Universal Anti-Label-Bleed Guard (clears corrupted values like 'Kekarga'/'KODE PES'
             and re-extracts the true value across ALL 24+ classes).
    """
    if not schema or not full_text:
        return 0

    pairs = _extract_label_value_pairs(full_text)
    lines = [ln.strip() for ln in full_text.splitlines() if ln.strip()]

    rescued = 0
    used_pair_indices = set()
    used_line_indices = set()
    learned_aliases_map = _get_learned_aliases_for_doc_type(doc_type)

    for field_def in schema:
        fname = str(field_def.get("name") or "").strip()
        if not fname:
            continue

        label = str(field_def.get("label") or fname).strip()
        # Skip purely derived sub-fields here (handled after parent field rescue below)
        if doc_type == "ktp" and fname in ("tempat_lahir", "tanggal_lahir"):
            continue

        candidates_names = (
            [label, fname.replace("_", " ")]
            + _FIELD_ALIASES.get(fname, [])
            + learned_aliases_map.get(fname.lower(), [])
        )

        # Layer 3: Check if existing value is actually a label-bleed typo (e.g. 'Kekarga', 'KODE PES')
        cur_val = str(fields.get(fname) or "").strip()
        if cur_val:
            if is_label_bleed_value(cur_val, candidates_names):
                fields[fname] = ""
                cur_val = ""
            else:
                cleaned_cur = _strip_leading_label_bleed(cur_val, candidates_names)
                if is_label_bleed_value(cleaned_cur, candidates_names):
                    fields[fname] = ""
                    cur_val = ""
                elif cleaned_cur != cur_val and cleaned_cur:
                    fields[fname] = cleaned_cur
                    field_sources[fname] = "anti_label_bleed"
                    cur_val = cleaned_cur
                    rescued += 1

        if cur_val:
            continue  # Already cleanly filled!

        best_score = 0.0
        best_idx = -1
        best_val = None

        # Pass A: Colon / '=' separated pairs
        for p_idx, (raw_lbl, raw_val) in enumerate(pairs):
            if p_idx in used_pair_indices:
                continue
            score = max(_similarity(raw_lbl, cand) for cand in candidates_names)
            if score > best_score and not is_label_bleed_value(raw_val, candidates_names):
                best_score = score
                best_idx = p_idx
                best_val = raw_val

        # Threshold 0.74 catches 1-3 char OCR typos like Termpat/TgiLahir (0.86), StatPerkawinan (0.93), KelDesa (1.0)
        if best_score >= 0.74 and best_idx >= 0 and best_val:
            cleaned = _clean_rescued_value(fname, _strip_leading_label_bleed(best_val, candidates_names))
            if cleaned and not is_label_bleed_value(cleaned, candidates_names):
                fields[fname] = cleaned
                field_sources[fname] = f"fuzzy_rescue ({int(best_score * 100)}%)"
                used_pair_indices.add(best_idx)
                rescued += 1
                continue

        # Pass B: Colon-free Fuzzy Sliding-Window Anchor Match (e.g. 'Nama Kepala Kekara SUHAIMI')
        cf_score, cf_idx, cf_val = _extract_colon_free_fuzzy(lines, candidates_names, used_line_indices)
        if cf_score >= 0.75 and cf_idx >= 0 and cf_val:
            cleaned = _clean_rescued_value(fname, _strip_leading_label_bleed(cf_val, candidates_names))
            if cleaned and not is_label_bleed_value(cleaned, candidates_names):
                fields[fname] = cleaned
                field_sources[fname] = f"fuzzy_anchor ({min(99, int(cf_score * 100))}%)"
                used_line_indices.add(cf_idx)
                rescued += 1

    # Derived KTP split: if tempat_tgl_lahir was rescued, automatically fill tempat_lahir & tanggal_lahir!
    if doc_type == "ktp" and fields.get("tempat_tgl_lahir"):
        ttl = str(fields["tempat_tgl_lahir"]).strip()
        ttl_m = re.search(r"^(.*?)[,\s]+(\d{2}[-/]\d{2}[-/]\d{4})$", ttl)
        if ttl_m:
            if not str(fields.get("tempat_lahir") or "").strip():
                fields["tempat_lahir"] = ttl_m.group(1).strip(" ,:-")
                field_sources["tempat_lahir"] = "derived_ttl"
                rescued += 1
            if not str(fields.get("tanggal_lahir") or "").strip():
                fields["tanggal_lahir"] = ttl_m.group(2).strip()
                field_sources["tanggal_lahir"] = "derived_ttl"
                rescued += 1

    return rescued
