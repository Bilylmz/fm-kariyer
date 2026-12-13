# FM Kariyer

Football Manager 26 kayıt dosyasını salt okunur açan yerel scouting ve kariyer aracı. Arayüz [ILAI Studios](https://studios.ilaisec.com) temasını kullanır.

- **Genel bakış:** en iyi on bir, yedekler, mevki derinliği, yaş ve maaş dağılımı, gerekçeli transfer öncelikleri
- **Kadro ve oyuncu arama:** ülke, lig, uyruk, mevki, yaş, CA, PA, değer, maaş, sözleşme, ayak ve özellik filtreleri
- **Akıllı scout:** kalitesine göre bedeli ve tahmini maaşı düşük oyuncular, elit fırsat taraması dahil dokuz sıralama, gelme olasılığı tahmini, kadrondaki bir oyuncudan daha iyisini bulma
- **Karşılaştırma, transfer listeleri, finans ve maliyet hesabı, CSV ve JSON dışa aktarma**

Her şey bu bilgisayarda çalışır; internet, hesap ya da yapay zekâ servisi kullanılmaz. Puanlar FM Kariyer'in kendi hesabıdır, oyunun resmî puanı değildir. Nasıl hesaplandıkları ve kayıttan okunamayan bilgiler: [docs/PUANLAMA.md](docs/PUANLAMA.md).

## Kurulum

[FM-Kariyer-Kur.exe dosyasını indir](https://github.com/Bilylmz/fm-kariyer/releases/latest/download/FM-Kariyer-Kur.exe) ve çift tıkla. Uygulama kurulur, masaüstüne kısayol eklenir ve pencere açılır; Python ya da başka bir şey indirmek gerekmez. İlk açılışta sağ üstteki "Kayıt aç" ile kayıt dosyanı seç, sonraki açılışlarda aynı kayıt kendiliğinden yüklenir.

GitHub yükleyicisi dijital imzasızdır ve Windows SmartScreen uyarı gösterebilir. Kurulum yönetici izni istemez. Windows 10/11 (64 bit) ve Windows'taki WebView2 bileşenini kullanır. Ayarlar > Uygulamalar > FM Kariyer üzerinden kaldırılabilir. İmzalama ve MSIX durumu [Windows dağıtımı](docs/WINDOWS-DAGITIM.md) belgesindedir.

## Geliştirme

```
python app.py
python -X utf8 -m unittest discover tests
python kurulum/derle.py
```

İlk komut uygulamayı açar, ikincisi testleri çalıştırır, üçüncüsü `kurulum/FM Kariyer Kur.exe` dosyasını üretir (Python 3.14, Windows). Sunucu `app.py`, hesaplar `core/`, arayüz `index.html` ve `arayuz/`, puanlama ağırlıkları `veri/puanlama.json` içindedir. Listeler ve ayarlar `%LOCALAPPDATA%\FM Kariyer` klasöründe tutulur. Uygulama kendi penceresinde, internetsiz ve hesapsız çalışır; pencere kapanınca uygulama da kapanır. Pencerenin kaynağı `pencere/Pencere.cs`, kurulumun kaynağı `kurulum/Kur.cs` dosyasıdır. `Baslat.vbs` içindeki Python yolu geliştirme bilgisayarına göredir.

Kayıt okuyucu: `vendor/fmsave` (MIT, bkz. `vendor/FMSAVE-LICENSE.txt`). Kurulumdaki Python'un lisansı `python/LICENSE.txt` dosyasındadır.
