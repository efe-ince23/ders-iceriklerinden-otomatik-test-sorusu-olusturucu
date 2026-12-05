# Dersmatik — Ders İçeriklerinden Otomatik Çoktan Seçmeli Soru Oluşturma Sistemi

> Yapay zekâ destekli, PDF/DOCX/PPTX ders materyallerinden otomatik çoktan seçmeli sınav soruları üreten web uygulaması.

---

## 1. Proje Nedir?

**Dersmatik**, öğretmenlerin ve öğrencilerin ders notlarını, slaytlarını veya dokümanlarını yükleyerek saniyeler içinde çoktan seçmeli sınav soruları üretmesini sağlayan bir web uygulamasıdır.

Geleneksel soru hazırlama süreci saatler sürer: konuları belirlemek, önemli noktaları çıkarmak, soru yazmak, şıkları hazırlamak, cevap anahtarını kontrol etmek. Dersmatik bu süreci **tamamen otomatikleştirir**:

1. Kullanıcı ders dosyasını yükler (PDF, DOCX veya PPTX)
2. Sistem dosyadan metni çıkarır ve yapay zekâ ile konu başlıklarını tespit eder
3. Kullanıcı soru üretmek istediği konuları seçer
4. RAG (Retrieval-Augmented Generation) mimarisi ile yapay zekâ yalnızca ilgili içerikten sorular üretir
5. Üretilen sorular doğrulanır, veritabanına kaydedilir
6. Öğrenci test çözer, puanı anında öğrenir, sonuçlar geçmişte saklanır

---

## 2. Temel Özellikler

### 📄 Dosya Yükleme ve Doğrulama
- PDF, DOCX ve PPTX formatları desteklenir
- Sürükle-bırak veya dosya seçme ile yükleme
- 20 MB boyut sınırı
- Dosya uzantısı, boyutu, arşiv bütünlüğü ve metin okunabilirliği doğrulanır
- Bozuk veya desteklenmeyen dosyalar otomatik reddedilir

### 🧠 Otomatik Konu Tespiti
- Yapay zekâ (Google Gemini) ile anlamsal konu analizi
- Ana konu ve alt konu hiyerarşisi
- Kural tabanlı yedek sistem (AI erişilemezse)
- Kullanıcı arayüzünden konu/alt konu seçimi

### 🤖 Yapay Zekâ ile Soru Üretimi (RAG)
- **RAG mimarisi**: Sorular yalnızca ders içeriğinden üretilir, uydurma bilgi içermez
- Seçilen konuya göre **anlamsal arama** ile ilgili metin parçaları bulunur
- Soru sayısı seçimi: 5 / 10 / 15 / 20
- Zorluk seviyesi seçimi: Kolay / Orta / Zor
- Her soru 4 şıklı, doğru cevap ve açıklamalı
- Otomatik soru doğrulama (format, tekrar, içerik uygunluğu)

### 📝 Test Çözme ve Puanlama
- Oluşturulan soruları test formatında çözme
- Anında cevap kontrolü ve puan hesaplama
- Doğru / yanlış / boş sayıları
- Harf notu sistemi: Mükemmel / İyi / Orta / Başarısız
- Soru açıklamalarını görüntüleme

### 👤 Kullanıcı Sistemi ve Geçmiş
- E-posta ile kayıt ve güvenli giriş
- PBKDF2 şifreleme (tuzlu, 200.000 iterasyon)
- Oturum token'ları (7 gün geçerli)
- Kişisel test geçmişi: puanlar, notlar, tarihler
- Ortalama başarı takibi

---

## 3. Kullanılan Teknolojiler

### Frontend
| Teknoloji | Görevi |
|-----------|--------|
| **React + TypeScript** | Modern, tip güvenli kullanıcı arayüzü |
| **Vite** | Hızlı geliştirme sunucusu ve build aracı |
| **Lucide React** | İkon kütüphanesi |

### Backend
| Teknoloji | Görevi |
|-----------|--------|
| **FastAPI (Python)** | REST API sunucusu |
| **SQLAlchemy + Alembic** | ORM ve veritabanı migration yönetimi |
| **PyMuPDF** | PDF metin çıkarma |
| **python-docx** | DOCX metin çıkarma |
| **python-pptx** | PPTX metin çıkarma |
| **google-genai** | Google Gemini yapay zekâ entegrasyonu |
| **sentence-transformers** | Metinleri vektöre (embedding) dönüştürme |

### Veritabanları ve Altyapı
| Teknoloji | Görevi |
|-----------|--------|
| **PostgreSQL 16** | İlişkisel veri: kullanıcılar, dosyalar, konular, sorular, testler, sonuçlar |
| **Qdrant** | Vektör veritabanı: anlamsal benzerlik araması için |
| **Docker + Docker Compose** | Tek komutla tüm altyapının ayağa kalkması |

---

## 4. Sistem Mimarisi

```
┌─────────────┐         ┌──────────────┐         ┌─────────────────┐
│   React     │  HTTP   │   FastAPI    │         │   PostgreSQL    │
│  (Frontend) │ ──────> │   (Backend)  │ ──────> │  (İlişkisel DB) │
│  localhost  │  /api   │  :8000       │         │   :5432         │
│   :5173     │         └──────┬───────┘         └─────────────────┘
└─────────────┘                │
                               │
              ┌────────────────┼────────────────┐
              ▼                ▼                ▼
        ┌──────────┐   ┌───────────┐   ┌──────────────┐
        │  Gemini  │   │ Qdrant    │   │ sentence-    │
        │   API    │   │ (Vektör)  │   │ transformers │
        │ (LLM)    │   │  :6333    │   │ (Embedding)  │
        └──────────┘   └───────────┘   └──────────────┘
```

### RAG (Retrieval-Augmented Generation) Akışı

Soru üretimi iki aşamalı çalışır:

**1. Retrieval (Getirme) Aşaması:**
- Doküman metni 1000 karakterlik parçalara bölünür (chunking)
- Her parça embedding modeline gönderilir → sayısal vektör
- Vektörler Qdrant'a metaverileriyle (doküman, konu, sayfa) kaydedilir
- Kullanıcının seçtiği konu başlıkları sorgu olarak vektörlenir
- Qdrant'ta en benzer metin parçaları bulunur (anlamsal arama)

**2. Generation (Üretim) Aşaması:**
- Bulunan ilgili parçalar + konu + soru sayısı + zorluk seviyesi
- Yapılandırılmış prompt ile Gemini'ye gönderilir
- Gemini yalnızca verilen içerikten soruları JSON formatında üretir
- Üretilen sorular otomatik doğrulama sisteminden geçer
- Geçerli sorular PostgreSQL'e kaydedilir

Bu mimari sayesinde sorular **ders içeriğine sadık** kalır ve halüsinasyon (uydurma bilgi) riski en aza iner.

---

## 5. Veritabanı Tasarımı

### İlişkisel Tablolar (PostgreSQL)

| Tablo | İçerik |
|-------|--------|
| `users` | Kullanıcı hesapları (ad, e-posta, şifre hash, rol) |
| `user_sessions` | Oturum token'ları |
| `courses` | Ders bilgileri |
| `documents` | Yüklenen dosyalar (ad, yol, boyut, çıkarılan metin, durum) |
| `topics` | Dokümandan tespit edilen konular ve alt konular |
| `questions` | Üretilen sorular (metin, zorluk, açıklama) |
| `options` | Soru şıkları (A/B/C/D, doğru cevap işareti) |
| `tests` | Oluşturulan test oturumları |
| `test_questions` | Test-soru ilişkisi (sıralı) |
| `test_results` | Test sonuçları (puan, doğru/yanlış/boş, not, cevaplar) |
| `document_text_chunks` | Embedding için bölünmüş metin parçaları |
| `document_embeddings` | Doküman vektörleri |
| `question_embeddings` | Soru vektörleri |

### Vektör Veritabanı (Qdrant)

- `documents` koleksiyonu: metin parçalarının 384 boyutlu vektörleri
- Cosine similarity ile anlamsal benzerlik araması
- Her vektörle birlikte doküman ID, parça metni, sıra bilgisi saklanır

---

## 6. Güvenlik Önlemleri

- **Şifre güvenliği**: PBKDF2-HMAC-SHA256, 200.000 iterasyon, rastgele tuz
- **Oturum yönetimi**: Kriptografik rastgele token'lar, 7 günlük süre
- **Dosya güvenliği**: Boyut limiti, uzantı kontrolü, arşiv bütünlüğü testi, zip-bomb koruması
- **SQL injection koruması**: Parametreli sorgular (SQLAlchemy `text()`)
- **CORS yapılandırması**: Sadece izin verilen origin'ler
- **Hassas veriler**: `.env` dosyası Git'e commit'lenmez, API key'ler korumalı

---

## 7. Kullanılan Yapay Zekâ Modelleri

| Bileşen | Model / Servis | Görevi |
|---------|---------------|--------|
| Soru üretimi | Google Gemini 3.5 Flash Lite | Konuya uygun MCQ üretimi |
| Konu tespiti | Google Gemini API | Anlamsal konu analizi |
| Embedding | paraphrase-multilingual-MiniLM-L12-v2 | Çok dilli metin vektörleştirme |
| Anlamsal arama | Qdrant + cosine similarity | Benzer içerik bulma |

Alternatif LLM desteği de mevcut: OpenAI ve yerel Ollama modelleri.

---

## 8. Kurulum ve Çalıştırma

### Gereksinimler
- Node.js (frontend)
- Python 3.10+ (backend)
- Docker Desktop (PostgreSQL + Qdrant)

### Adımlar
```bash
# 1. Veritabanlarını başlat
docker compose up -d

# 2. Backend kurulum
python -m venv backend/.venv
backend/.venv/Scripts/pip install -r backend/requirements.txt
backend/.venv/Scripts/alembic -c backend/alembic.ini upgrade head

# 3. Backend'i çalıştır
backend/.venv/Scripts/uvicorn app.main:app --app-dir backend --port 8000

# 4. Frontend'i çalıştır
npm install
npm run dev
```

Uygulama `http://localhost:5173` adresinde açılır.

### Yapay Zekâ Ayarı (`backend/.env`)
```env
GEMINI_API_KEY=your-api-key-here
GEMINI_MODEL=gemini-3.5-flash-lite
DATABASE_URL=postgresql+psycopg://postgres:postgres@127.0.0.1:5432/dersmatik
```

---

## 9. Proje Durumu ve Yol Haritası

### ✅ Tamamlanan Özellikler
- [x] FastAPI backend altyapısı
- [x] React frontend arayüzü
- [x] Dosya yükleme ve doğrulama (PDF/DOCX/PPTX)
- [x] Metin çıkarma ve temizleme
- [x] AI destekli konu tespiti
- [x] Metin chunking ve embedding
- [x] Qdrant vektör veritabanı entegrasyonu
- [x] Anlamsal arama (RAG retrieval)
- [x] LLM entegrasyonu (Gemini/OpenAI/Ollama)
- [x] Soru üretimi ve doğrulama
- [x] Test çözme ve puanlama
- [x] Test sonuçlarının veritabanına kaydı
- [x] Kullanıcı kayıt/giriş sistemi
- [x] Test geçmişi ve istatistikler

### 🔜 Geliştirme Adayları
- [ ] Tüm endpoint'lere zorunlu kimlik doğrulama (JWT middleware)
- [ ] Admin paneli ve kullanıcı yönetimi
- [ ] Soru düzenleme ve favorilere ekleme
- [ ] Test süre sınırı ve anti-kopya önlemleri
- [ ] PDF rapor indirme (sonuç belgesi)
- [ ] Çoklu dil desteği
- [ ] Mobil uygulama (React Native)
- [ ] Öğretmen paneli: sınıf yönetimi, toplu test atama
- [ ] Analytics: zor soru analizi, konu bazlı başarı raporu

---

## 10. Projenin Eğitimdeki Yeri

Dersmatik, eğitim teknolojileri (EdTech) alanında **içerik üretimini otomatikleştiren** bir çözümdür:

- **Öğretmenler** için: saatler süren soru hazırlama işini dakikalara indirger
- **Öğrenciler** için: kendi çalışma materyallerinden kişisel testler oluşturabilir
- **Kurumlar** için: ölçeklenebilir, veritabanlı sınav sistemi

RAG mimarisi sayesinde sorular her zaman **güncel ve kaynağa dayalı** içerikten üretilir — bu, eğitimde güvenilir yapay zekâ kullanımının en doğru yoludur.

---

*Proje ekibi tarafından geliştirilmiştir. Tüm hakları saklıdır.*
