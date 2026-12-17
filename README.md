# Syosetsu → Discord yeni bölüm bildirimi

Syosetsu'daki (小説家になろう) romanlara yeni bölüm geldiğinde Discord kanalına
mesaj atar. Bot hesabı gerekmez, Discord webhook'u kullanır.
Sadece Python standart kütüphanesini kullanır, `pip install` gerekmez.

## Dosyalar

| Dosya | Ne işe yarar |
|---|---|
| `syosetsu_notify.py` | Kontrol betiği |
| `config.json` | Takip edilecek romanlar ve isteğe bağlı rol etiketi |
| `state.json` | Her romanın bilinen son bölüm sayısı (otomatik oluşur) |
| `.github/workflows/syosetsu.yml` | GitHub Actions'ta 15 dakikada bir çalıştırır |

## 1. Discord webhook'u oluştur

1. Discord'da kanal → **Kanalı Düzenle** → **Entegrasyonlar** → **Webhook'lar** → **Yeni Webhook**.
2. İstersen ad/avatar ver, **Webhook URL'sini Kopyala**.
3. Bu URL bir şifre gibidir: kimseyle paylaşma, repoya yazma.

## 2. Romanları ayarla

`config.json`:

```json
{
  "novels": ["n9669bk", "https://ncode.syosetu.com/n1234ab/"],
  "mention": "<@&ROL_ID>"
}
```

- `novels`: ncode ya da roman linki. Nocturne/Moonlight (R18) romanları da otomatik bulunur.
- `mention`: Boş bırakılabilir. Rol etiketlemek için `<@&ROL_ID>` yaz
  (Discord'da Geliştirici Modu açıkken role sağ tık → **ID'yi Kopyala**). `@everyone` de olur.

İlk çalıştırmada romanlar sadece kaydedilir, eski bölümler için mesaj atılmaz.
Sonraki çalıştırmalarda yeni bölüm varsa her biri için bir mesaj gider
(tek seferde en fazla 10).

## 3a. GitHub Actions ile çalıştırma (bilgisayarın kapalıyken de çalışır)

1. GitHub'da yeni bir repo aç ve bu dosyaları yükle (`.github` klasörü dahil).
   **Public repo önerilir:** Public repolarda Actions ücretsiz ve sınırsız.
   Private repoda aylık 2000 dakika sınırı var; 15 dakikada bir çalışmak bunu aşar,
   o durumda `syosetsu.yml` içindeki cron'u `*/30 * * * *` yap.
   Public olması sorun değil: webhook URL'si gizli "secret" olarak saklanır, kodda görünmez.
2. Repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**
   - Name: `DISCORD_WEBHOOK_URL`
   - Secret: kopyaladığın webhook URL'si
3. **Actions** sekmesi → "Syosetsu bölüm kontrolü" → **Run workflow** ile bir kez elle çalıştır.
   Bu ilk çalıştırma `state.json`'u oluşturup repoya kaydeder.

Notlar:
- GitHub zamanlanmış işleri birkaç dakika (yoğun saatlerde daha fazla) geciktirebilir.
- Public repolarda 60 gün boyunca hiç commit olmazsa GitHub zamanlanmış işleri durdurur.
  Bölüm geldikçe `state.json` commit'lendiği için genelde sorun olmaz. Roman uzun süre
  güncellenmezse Actions sekmesinden yeniden etkinleştirmen gerekebilir.

## 3b. Kendi bilgisayarında çalıştırma (Windows)

Webhook URL'sini kullanıcı ortam değişkeni olarak kaydet (bir kere):

```powershell
setx DISCORD_WEBHOOK_URL "https://discord.com/api/webhooks/..."
```

Yeni bir PowerShell penceresi açıp test et (klasör yolunu kendine göre değiştir):

```powershell
python C:\syosetsu-bot\syosetsu_notify.py --test
```

15 dakikada bir çalışacak zamanlanmış görev oluştur:

```powershell
schtasks /Create /SC MINUTE /MO 15 /TN "SyosetsuBildirim" /TR "pythonw C:\syosetsu-bot\syosetsu_notify.py"
```

Görevi kaldırmak için:

```powershell
schtasks /Delete /TN "SyosetsuBildirim" /F
```

## Faydalı komutlar

- `python syosetsu_notify.py --dry-run`: Discord'a göndermeden ne gönderileceğini yazdırır.
- `python syosetsu_notify.py --test`: Her romanın son bölümünü "test bildirimi" olarak gönderir.
  Webhook'un çalıştığını görmek için kullanılır.
- Bir romanı takipten çıkarmak için `config.json`'dan silmen yeterli.
