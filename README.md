# Ders İçeriklerinden Otomatik Çoktan Seçmeli Soru Oluşturma Sistemi

React + TypeScript + Vite arayüzü ve FastAPI backend altyapısı ile hazırlanmış proje iskeleti.

## Gerekenler

- Node.js (npm ile birlikte gelir)
- Python 3.10+ (projede `backend/.venv` sanal ortamı ile kullanılır)

## Kurulum ve Çalıştırma

### 1. Veritabanı (PostgreSQL)

Proje kökünde Docker üzerinden PostgreSQL başlatmak için:

```powershell
docker compose up -d
```

Veya yerel PostgreSQL (port `5432`) kullanıyorsanız `dersmatik` veritabanını oluşturup `backend\.env` içinde `DATABASE_URL` değerini ayarlayın (bkz. `backend\.env.example`). Ardından tabloları oluşturun:

```powershell
backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

### 2. Backend (FastAPI)

Proje kök klasöründe Python sanal ortamını oluşturup bağımlılıkları kurun:

```powershell
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

FastAPI sunucusunu başlatın (`http://127.0.0.1:8000`):

```powershell
backend\.venv\Scripts\uvicorn.exe app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

Swagger API dokümantasyonunu görmek için tarayıcıda `http://127.0.0.1:8000/docs` adresini açabilirsiniz.

### 3. Frontend (React + Vite)

Yeni bir terminalde proje kök klasöründe şu komutları çalıştırın:

```powershell
npm.cmd install
npm.cmd run dev
```

Tarayıcıda `http://localhost:5173` adresini açın. Vite geliştirme sunucusu `/api` isteklerini otomatik olarak `http://127.0.0.1:8000` adresindeki FastAPI sunucusuna yönlendirir.

## LLM API Ayarları (Soru Üretimi)

Sistem gerçek sorular üretmek için LLM API kullanır. `backend/.env` dosyasını düzenleyin:

### OpenAI (Önerilen)
```env
OPENAI_API_KEY=sk-your-openai-api-key-here
```

### Ollama (Yerel LLM - Ücretsiz)
```env
OLLAMA_BASE_URL=http://localhost:11434
```
Önce Ollama'yı indirip kurun: https://ollama.com

**Not:** API key eklenmezse sistem mock (test) sorular üretir.

## Bu Sürümde

- PDF, DOCX ve PPTX dosyaları için sürükle-bırak ve dosya seçme alanı, soru sayısı (`5/10/15/20`) ve zorluk (`Kolay/Orta/Zor`) seçimi çalışır.
- Üst çubuktaki durum rozeti `/api/health` üzerinden FastAPI sunucusunun bağlantı durumunu gösterir ve tıklandığında bağlantıyı yeniden kontrol eder.
- Dosya yüklendiğinde otomatik konu tespiti yapılır ve kullanıcı konu seçebilir.
- **Soru Oluştur** butonuna basıldığında seçilen konulara göre RAG (Retrieval-Augmented Generation) ile sorular üretilir.
- LLM entegrasyonu: OpenAI veya Ollama API kullanarak gerçek sorular üretir (Mock mod da mevcut).
- Vektör tabanlı anlamsal arama (Qdrant + sentence-transformers) ile ilgili içerik bulunur.
