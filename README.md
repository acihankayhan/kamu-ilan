# Kamu İlan Takip (Telegram + GitHub Actions)

Bu proje, belirlediğiniz kriterlere uyan **kamu personeli ilanlarını** günlük olarak tarar ve **sadece yeni** ilanları Telegram üzerinden bildirir.

Planınıza göre varsayılan kurulum:
- Çalışma: **GitHub Actions** (PC açık olmak zorunda değil)
- Saat: **11:00 TRT** (workflow: `08:00 UTC`)
- Bildirim: **Telegram bot**
- Sadece yeni ilanlar: **Evet** (`state.json` ile takip)
- KPSS kuralı: **Sadece P94** ilanları, min P94 şartı **<= 62.17696** olanlar bildirilir

## Takip edilen kaynaklar
- https://kariyerkapisi.gov.tr/isealim (resmî API: `api.kariyerkapisi.gov.tr` üzerinden tam ilan metni + alt ilan/kontenjan okunur)
- https://kamuilan.sbb.gov.tr (SBB kamu ilanları; detay PDF'leri session ile indirilip metin çıkarılır)
- https://www.ilan.gov.tr/ilan/kategori/8/kamu-akademik-personel (+ kategori 9/12) (SPA; statik tarama sınırlı)
- https://www.iskur.gov.tr/ilanlar/kamu-memur-alim-ilanlari/ (bazı ortamlarda erişim/timeout olabilir)
- https://www.resmigazete.gov.tr
- https://yerelyonetimler.csb.gov.tr (duyuru + detay sayfası okunur)

> Not: Bazı kaynakların sayfa yapısı dinamik/değişken olabilir. Tarayıcı erişemediğinde veya yapı değiştiğinde kaynak raporda "erişilemedi/ayrıştırılamadı" olarak görünür; diğer kaynaklar taranmaya devam eder.

## Filtreler (varsayılan)
`config.json` içinde tanımlıdır:
- Şehirler: Konya, Ankara, Karaman, Eskişehir, Isparta, Kırıkkale, Kırşehir, Aksaray, Niğde, Antalya, İzmir, Afyon, Kayseri, Burdur
- Anahtar kelimeler: makine teknolojileri, endüstriyel kalıp, usta, teknisyen, şoför, destek personeli, memur, sözleşmeli personel (vb.)
- KPSS: sadece P94, `max_min_score = 62.17696`

Kriterleri değiştirmek için `config.json` dosyasını düzenleyin.

## Son güncelleme (detay özeti + yurt dışı erişim)
GitHub'a yeniden yüklenecek dosyalar:
- `main.py`
- `notify_telegram.py`
- `config.json`
- `.github/workflows/daily.yml`
- `sources/common.py`
- `sources/kariyerkapisi.py`
- `sources/yerelyonetimler.py`
- `sources/ilan_gov_tr.py`, `sources/kamuilan.py`, `sources/iskur.py`, `sources/resmigazete.py`
- `README.md`

İsteğe bağlı yeni secret: `PROXY_URL` (Türkiye çıkışlı proxy gerekirse).

## 1) Telegram bot hazırlığı
1. Telegram'da **@BotFather** ile konuşun.
2. `/newbot` komutunu çalıştırın, bot adı ve kullanıcı adını verin.
3. BotFather'ın verdiği token'ı alın (`TELEGRAM_BOT_TOKEN`).
4. Botunuza bir mesaj gönderin (grupsa bota grupta mesaj gönderin).
5. Tarayıcıda açın: `https://api.telegram.org/bot<TOKEN>/getUpdates`
6. JSON içindeki `chat.id` değerini alın (`TELEGRAM_CHAT_ID`).

**Güvenlik:** Token'ı koda yazmayın. GitHub Secrets kullanın.

## 2) GitHub repo kurulumu
1. Bu klasörü bir GitHub reposuna yükleyin.
2. GitHub repo ayarlarına gidin: **Settings > Secrets and variables > Actions**
3. Şu iki secret'ı ekleyin:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
4. Repo'da **Actions** sekmesini açın ve workflow'un etkin olduğundan emin olun.

## 3) Manuel test (önerilir)
GitHub Actions > **Kamu Ilan Takip (Gunluk)** workflow > **Run workflow**:
- `dry_run = true` seçerseniz Telegram'a mesaj göndermez, sadece log üretir.
- `dry_run = false` ile gerçek Telegram mesajı gönderir.

> İlk gerçek çalıştırmada uygun ilanlar "yeni" sayılabilir ve bildirim gelebilir.

## Yerelde test (isteğe bağlı)
Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:TELEGRAM_BOT_TOKEN="..."
$env:TELEGRAM_CHAT_ID="..."
$env:DRY_RUN="1"   # mesaj gondermeden test
python main.py
```

`DRY_RUN=1` kaldırılırsa Telegram'a gerçek mesaj gönderilir.

## Nasıl çalışır?
- `main.py` kaynaklardan ilanları toplar.
- `config.json` filtrelerini uygular (şehir, anahtar kelime, P94 + puan kuralı).
- `state.json` içindeki daha önce görülen ilan ID'leriyle karşılaştırır.
- Yalnızca yeni ilanları Telegram'a gönderir.
- Workflow, `state.json` değiştiyse repoya geri commit eder (tekrar bildirimleri önlemek için).

## Yurt dışı IP kısıtlarına karşı önlemler
1. **Doğru adresler ve resmî API'ler kullanılır:** Kariyer Kapısı için `api.kariyerkapisi.gov.tr/api/ilan/GetIseAlimPage` + `GetIlanPreviewPublic` + `GetAltIlanInfoByIlanIdPublic` çağrılır. `kamuilan.gov.tr` alan adı yoktur, devre dışıdır.
2. **Tekrar deneme + uzun zaman aşımı:** Her istek 3 kez denenir (bağlantı 15 sn / okuma 60 sn).
3. **İsteğe bağlı Türkiye çıkışlı proxy (`PROXY_URL`):** Bazı kurum siteleri GitHub'ın yurt dışı IP'sini engelleyebilir. Böyle bir durumda:
   - Türkiye lokasyonlu bir VPS / proxy edinip (örn. `http://KULLANICI:SIFRE@SUNUCU:8080`),
   - GitHub **Settings > Secrets and variables > Actions** bölümüne `PROXY_URL` secret'ı olarak ekleyin.
   - Sistem otomatik olarak tüm kaynak isteklerini bu proxy üzerinden yapar; koda hiçbir şey yazmanız gerekmez.
4. **Alternatif (PC açıkken, ücretsiz):** Taramayı bilgisayarınızda çalıştırıp yine Telegram'a göndermek isterseniz `python main.py` komutunu Windows Görev Zamanlayıcı ile 11:00'de çalıştırabilirsiniz. Bu durumda çıkış IP'si Türkiye olur.

## Detaylı ilan okuma ve özet
- Kariyer Kapısı'nda **her aktif ilanın tam metni** (`ilanMetni`) ve alt ilan/kontenjan bilgileri okunur.
- Yerel Yönetimler duyurularında **her duyurunun detay sayfası** açılır.
- Telegram mesajında her ilan için şu başlıklarda kısa özet üretilir: **KPSS/puan şartı, Eğitim/bölüm, Özel şartlar (yaş, deneyim, ehliyet, belge...), Kadro/kontenjan/unvan, Şehir(ler), Son başvuru, Başvuru linki**.

## Önemli notlar
- "Puanınızın yettiği ilanlar" kuralı: min P94 şartı **62.17696'dan büyükse** ilan bildirilmez.
- İlan metninde P94/min puan açık yazmıyorsa kaynak ayrıştırması bunu kaçırabilir; bu nedenle kaynak bazlı doğruluk zamanla iyileştirilebilir.
- `state.json` dosyasını silerseniz sistem eski ilanları yeniden "yeni" sayabilir.

## Zamanlama
- Workflow cron: `0 8 * * *` (UTC) = **11:00 TRT**
- Yaz/kış saati uygulamalarında UTC sabit kaldığı için Türkiye saatinde kayma yaşanabilir. Gerekirse cron UTC değerini güncelleyin.
