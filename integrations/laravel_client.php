<?php
/**
 * Contoh Service Laravel untuk integrasi ke OCR On-Premise API.
 * Tambahkan di .env Laravel:
 *   OCR_ONPREM_URL=http://localhost:8000
 *   OCR_ONPREM_API_KEY=ocrk_GANTI_DENGAN_API_KEY_ANDA
 */

namespace App\Services;

use Illuminate\Support\Facades\Http;

class OcrOnPremiseService
{
    public function extractDocument(string $filePath, string $docType = 'ktp'): array
    {
        $response = Http::timeout(120)
            ->withHeaders([
                'X-API-Key' => config('services.ocr_onprem.api_key', env('OCR_ONPREM_API_KEY')),
            ])
            ->attach('file', file_get_contents($filePath), basename($filePath))
            ->post(rtrim(env('OCR_ONPREM_URL', 'http://localhost:8000'), '/') . '/api/ocr', [
                'doc_type' => $docType,
                'include_preview' => 'false',
            ]);

        $response->throw();
        return $response->json();
    }
}
