# Supabase kurulumu (kalıcı hesaplar ve puanlar)

Supabase bağlanmadan da uygulama çalışır, ama puanlar ve hesaplar uygulama her yeniden başladığında silinir
(sayfada "Deneme modu" yazar). Kalıcı olması için bir kere şu adımlar yapılır (~5 dakika):

1. **Hesap ve proje**
   - https://supabase.com → **Start your project** → **Continue with GitHub**.
   - **New project**: ad `ayristir`, bir veritabanı şifresi belirle (bir yere not et, uygulamada kullanılmıyor),
     bölge olarak **Central EU (Frankfurt)** seç → **Create new project**. Hazırlanması 1–2 dakika sürer.

2. **Tabloları oluştur**
   - Sol menüde **SQL Editor** → **New query**.
   - Bu depodaki `supabase_kurulum.sql` dosyasının tamamını yapıştır → **Run**. "Success. No rows returned" görünmeli.

3. **İki bilgiyi kopyala**
   - Sol altta **Project Settings** → **Data API**: **Project URL** (`https://....supabase.co`).
   - **Project Settings** → **API Keys**: **Secret key** (`sb_secret_...` ile başlar; görmek için Reveal).
     Eski projelerde bunun adı **service_role** anahtarıdır (`eyJ...` ile başlar).
   - ⚠️ Bu anahtar gizlidir: GitHub'a, sohbete ya da ekran görüntüsüne koyma. Yalnızca 4. adımdaki kutuya yapıştır.

4. **Streamlit'e ekle**
   - https://share.streamlit.io → ayristir uygulamasının yanındaki **⋮** → **Settings** → **Secrets**.
   - Şunu yapıştır (tırnaklar dahil) → **Save**:
     ```toml
     SUPABASE_URL = "https://....supabase.co"
     SUPABASE_SERVICE_KEY = "sb_secret_..."
     ```
   - Uygulama kendiliğinden yeniden başlar. "Kampüs ormanı" bölümündeki "Deneme modu" yazısı kaybolduysa bağlantı tamamdır.

## Nerede ne tutulur?
| Tablo | İçerik |
|---|---|
| `kullanicilar` | takma ad, PIN'in tuzlu özeti (PBKDF2-SHA256, 200.000 tur), isteğe bağlı fakülte, tema |
| `atislar` | "kutuya attım" kayıtları: sınıf, güven, puan, fotoğrafın özeti (aynı fotoğraf iki kez sayılmasın diye) |
| `geri_bildirimler` | yalnızca hesabı olanların "doğru / yanlış" cevapları |
| Storage `geri-bildirim` | yalnızca "yanlış" denip **izin verilen** fotoğraflar (gizli kova, EXIF silinmiş) |

E-posta, ad-soyad, telefon, konum tutulmaz. Tablolarda RLS açık ve politika yok; veritabanına yalnızca uygulama
sunucusu gizli anahtarla erişir, tarayıcıya hiçbir anahtar gitmez.
