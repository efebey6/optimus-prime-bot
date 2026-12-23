# Optimus Prime Bot

Python ile yazılmış Discord botu. İlk komut `!ping`; Discord bağlantı gecikmesini, botun komuta ilk yanıt süresini ve botun çalıştığı makinenin indirme/yükleme hızını gösterir.

## Kurulum

1. Python 3.10 veya daha yenisini kur.
2. Proje klasöründe bağımlılıkları kur:

   ```bash
   pip install -r requirements.txt
   ```

3. `.env.example` dosyasını `.env` olarak kopyala ve `DISCORD_TOKEN` değerine Discord bot tokenini yaz. Gerçek tokeni GitHub'a yükleme.
4. Discord Developer Portal'da bot için **Message Content Intent** seçeneğini aç. Botu sunucuya **Mesajları Görüntüle**, **Mesaj Geçmişini Oku** ve **Mesaj Gönder** izinleriyle ekle.
5. Botu başlat:

   ```bash
   python bot.py
   ```

Sunucuda `!ping` yaz. İlk yanıt hemen gelir; hız ölçümü tamamlanınca aynı mesajda sonuçlar gösterilir. İnternet hız testi dış Speedtest.net sunucularına bağlanır. Test 45 saniyede tamamlanmazsa komut Discord gecikmesini yine gösterir ve hız testi zaman aşımını bildirir.

## Gösterilen ölçümler

- **Discord gecikmesi:** Discord Gateway bağlantısının gecikmesi.
- **Komut yanıt süresi:** Botun ilk yanıt mesajını gönderene kadar geçen süre.
- **İndirme ve yükleme hızı:** Botun çalıştığı bilgisayarın ölçülen internet hızı.
- **Test sunucusu ping'i:** Speedtest.net test sunucusuna ölçülen gecikme.
