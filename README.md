# FM Kariyer

Football Manager 26 kayıt dosyasını salt okunur açan yerel kariyer ve oyuncu arama aracı. Kadro, oyuncu arama, karşılaştırma ve yıllık finans geçmişi ekranları vardır. Arayüz [ILAI Studios](https://studios.ilaisec.com) temasını kullanır.

## Çalıştırma

```
python app.py
```

Uygulama kendi penceresinde, internetsiz ve hesapsız çalışır; pencere kapanınca uygulama da kapanır. Pencerenin kaynağı `pencere/Pencere.cs` dosyasıdır, `pencere/derle.ps1` ile yeniden derlenir. Windows'taki WebView2 bileşenini kullanır; ek Python paketi gerekmez. `Baslat.vbs` konsol penceresi açmadan başlatır; içindeki Python yolu ve `app.py` içindeki `DEFAULT_SAVE` bu bilgisayara göredir.

Kayıt okuyucu: `vendor/fmsave` (MIT, bkz. `vendor/FMSAVE-LICENSE.txt`).
