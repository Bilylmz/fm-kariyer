# FM Kariyer

Football Manager 26 kayıt dosyasını salt okunur açan yerel kariyer ve oyuncu arama aracı. Kadro, oyuncu arama, karşılaştırma ve yıllık finans geçmişi ekranları vardır. Arayüz [ILAI Studios](https://studios.ilaisec.com) temasını kullanır.

## Kurulum

[FM-Kariyer-Kur.exe dosyasını indir](https://github.com/Bilylmz/fm-kariyer/releases/latest/download/FM-Kariyer-Kur.exe) ve çift tıkla. Uygulama kurulur, masaüstüne kısayol eklenir ve pencere açılır; Python ya da başka bir şey indirmek gerekmez. İlk açılışta sağ üstteki "Kayıt aç" ile kayıt dosyanı seç, sonraki açılışlarda aynı kayıt kendiliğinden yüklenir.

Dosya dijital imzalı olmadığı için Windows uyarı gösterebilir: "Ek bilgi" > "Yine de çalıştır". Yönetici izni istemez. Windows 10/11 (64 bit) ve Windows'taki WebView2 bileşenini kullanır. Kaldırmak için: Ayarlar > Uygulamalar > FM Kariyer.

## Geliştirme

```
python app.py
python kurulum/derle.py
```

İlk komut uygulamayı açar, ikincisi `kurulum/FM Kariyer Kur.exe` dosyasını üretir (Python 3.14, Windows). Uygulama kendi penceresinde, internetsiz ve hesapsız çalışır; pencere kapanınca uygulama da kapanır. Pencerenin kaynağı `pencere/Pencere.cs`, kurulumun kaynağı `kurulum/Kur.cs` dosyasıdır. `Baslat.vbs` içindeki Python yolu geliştirme bilgisayarına göredir.

Kayıt okuyucu: `vendor/fmsave` (MIT, bkz. `vendor/FMSAVE-LICENSE.txt`). Kurulumdaki Python'un lisansı `python/LICENSE.txt` dosyasındadır.
