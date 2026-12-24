# Optimus Prime Bot

Python ile yazılmış Discord botu. `/ping` komutu Discord bağlantı gecikmesini, botun yanıt süresini, internet durumunu, indirme/yükleme hızını ve lag durumunu gösterir.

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

Sunucuda `/ping` yaz. İlk yanıt hemen gelir; hız ölçümü tamamlanınca aynı mesajda sonuçlar gösterilir. İnternet hız testi dış Speedtest.net sunucularına bağlanır. Test 45 saniyede tamamlanmazsa komut Discord gecikmesini yine gösterir ve internet kontrolünün zaman aşımına uğradığını bildirir.

## Komutlar

- `/botbilgi`: Bot kimliği, oluşturulma zamanı, sunucu sayısı, çalışma süresi, Discord gecikmesi, Python ve discord.py sürümlerini gösterir.
- `/yardim`: Yardım sistemi henüz tamamlanmadığı için kullanıcıyı yetkililere yönlendirir.
- `/komutlar`: Kayıtlı slash komutlarını ve prefix komutlarını listeler.
- `/uptime`: Botun mevcut süreçte ne kadar süredir çalıştığını gösterir. Bot yeniden başlatılırsa sayaç sıfırlanır.
- `/sunucubilgi`: Bulunduğun sunucunun sahibi, üye/rol/kanal sayısı, oluşturulma zamanı ve temel ayarlarını gösterir.
- `/kullanici_bilgi kisi`: Seçilen üyenin hesap açılışını, sunucuya katılımını ve rollerini gösterir.
- `/profil kisi`: Seçilen kişinin profil fotoğrafını gösterir.
- `/hesapyasi kisi`: Seçilen kişinin Discord hesabını ne zaman açtığını gösterir.
- `/katilim kisi`: Seçilen kişinin sunucuya katılım tarihini gösterir.
- `/rolerim kisi`: Seçilen kişinin sunucudaki tüm rollerini listeler.
- `/madalyalarim kisi`: Yalnızca özel madalya listesindeki rolleri gösterir; başka roller gösterilmez.
- `/xp kisi`: Seçilen kişinin toplam XP’sini ve mevcut XP rolünü gösterir.
- `/siralamaxp`: Sunucunun XP sıralamasını gösterir.
- `/ilk10`: XP sıralamasındaki ilk 10 kişiyi gösterir.
- `/xp-ver kisi miktar`: Sunucu yönetme yetkisi olan kişilerin seçilen kullanıcıya XP vermesini sağlar.
- `/xp-kapat kisi`: Seçilen kişinin mesajlardan XP kazanmasını kapatır.
- `/xp-sifirlama kisi`: Seçilen kişinin XP’sini sıfırlar ve sohbet XP rollerini kaldırır.
- `/sustur kisi saat`: Kişiye belirtilen saat kadar Discord zaman aşımı uygular. Süre 1–672 saat olabilir.
- `/sustur-kaldir kisi`: Kişinin zaman aşımını kaldırır.
- `/tam-yasakla kisi`: Kişiyi sunucudan kalıcı olarak yasaklar.
- `/tam-yasakla-kaldir kisi`: Yasaklı bir kullanıcının sunucu yasağını kaldırır.
- `/sureli-yasakla kisi sure`: Kişiyi belirtilen saat kadar yasaklar; süre dolunca bot otomatik olarak yasağı kaldırır.
- `/at kisi`: Kişiyi sunucudan atar.
- `/sil miktar`: Mevcut kanaldan 1–100 arası mesajı siler.
- `/tam-sil`: Mevcut kanaldaki erişilebilir mesajları temizler. Discord’un 14 günden eski mesaj toplu silme kısıtları geçerlidir.
- `/kilitle`: Sunucudaki yazı kanallarını yöneticiler dışındaki kullanıcılara kapatır.
- `/kilit-ac`: Sunucudaki yazı kanallarının kilidini kaldırır ve önceki yazma ayarlarını geri yükler.
- `/duyuru metin`: Sunucuda embed biçiminde duyuru yayımlar.
- `/cekilis-ac xp miktar`: Seçilen miktarda XP ödüllü çekiliş başlatır. Miktar seçenekleri 100, 500, 1.000, 2.500, 5.000, 10.000 ve 25.000 XP’dir.
- `/cekilis-ac prime`: Yalnızca mevcut `🔥 Prime Adayı` rolü ödüllü çekiliş başlatır; XP miktarı sormaz ve rol yoksa yeni rol oluşturmaz.
- `/cekilis-yenile`: Devam eden çekilişi kapatıp aynı tür ve ödülle yenisini başlatır; çekiliş bittiyse aynı katılımcılar arasından yeni kazanan seçer.
- `/oylama metin`: Onay ve Red butonlarıyla oylama başlatır.
- `/uye-sayisi`: Sunucudaki toplam üye, insan ve bot sayılarını gösterir.
- `/rolbilgi rol`: Rolün rengini, sırasını, etiketleme ayarlarını ve izinlerini gösterir.
- `/kanalbilgi kanal`: Seçilen kanalın türünü, kategorisini ve desteklenen kanal ayarlarını gösterir.
- `/davet`: Botu başka bir sunucuya eklemek için OAuth davet bağlantısı verir.
- `/yazitura`: İki kişinin Yazı veya Tura seçerek oynadığı yazı tura oyununu başlatır. İlk oyuncudan sonra ikinci kişi seçimini yapınca sonuç açıklanır.
- `/rastgele`: Varsayılan olarak 1 ile 100 arasında rastgele sayı üretir. İstersen başlangıç ve bitiş aralığı verebilirsin.
- `/ship kisi1 kisi2`: İki kişiyi tamamen şaka amaçlı bir uyum yüzdesiyle shipler ve profil bilgilerini gösterir.
- `/8ball soru`: Soruyu gerçek bir yapay zekâ cevabı olmadan rastgele yanıtlar.
- `/ters metin`: Metni ters çevirir.
- `/saka`: Rastgele komik bir şaka gönderir.
- `/soz`: Rastgele güzel ve havalı bir söz gönderir.

Bot aynı kanalda iki kişinin kısa süre içinde karşılıklı konuştuğunu algılarsa, spam yapmamak için sınırlı aralıklarla otomatik bir ship sonucu da gönderebilir. Bu özellik yalnızca eğlence amaçlıdır.

## Bot komut yetkileri

`👑 Primus`, `🔱 Lord Megatron`, `💠 Ultra Magnus`, `🧨 Ironhide` veya `🎧 Jazz` rolüne sahip üyeler botun yetki isteyen tüm komutlarını kullanabilir. Bu rol kontrolü yalnızca botun komut kontrolünü etkiler; Discord’un gerçek rol hiyerarşisi, botun izinleri ve hedef kişinin üst rol kuralları yine geçerlidir.

`🔥 Prime Adayı` ve `🗡️ Moderatör Adayı` rolleri normal moderatör seviyesinde tutulur. Bu role sahip üyeler susturma, yasaklama, atma, mesaj silme ve kanal kilitleme gibi moderasyon işlemlerini kullanabilir; XP yönetimi, duyuru, çekiliş ve oylama gibi sunucu yönetimi komutlarını kullanamaz.

`🛡️ Moderatör` rolü bir üst moderatör seviyesidir. Normal moderasyon komutlarına ek olarak XP yönetimi, duyuru, çekiliş ve oylama komutlarını da kullanabilir. Bu yetki bot içinde sınırlıdır; Discord’da role otomatik olarak Yönetici veya tüm izinler verilmez.

Yeni bir kişi sunucuya katıldığında bot `sohbet` kanalına kişiyi etiketleyerek `Hoşgeldin!` mesajı gönderir ve kişiye `🔩 Protoform` rolünü verir. Bu özellik için Discord Developer Portal’da **Server Members Intent** açık olmalı; botun ayrıca **Rolleri Yönet** ve `sohbet` kanalında mesaj gönderme yetkisi bulunmalıdır.

## XP sistemi

Bot, bot olmayan kullanıcıların sunucudaki her mesajına **17 XP** verir. XP verileri `xp.sqlite3` dosyasında sunucu ve kullanıcı bazında saklanır. XP eşikleri ve otomatik verilen sohbet rolleri şöyledir:

- 2.500 XP — `Sohbet 5+`
- 8.500 XP — `Sohbet 10+`
- 25.000 XP — `Sohbet 20+`
- 45.000 XP — `📶 Sohbet 25+`
- 200.000 XP — `⚔️ Sohbet 60+`
- 550.000 XP — `⚡ Sohbet 100+`
- 1.200.000 XP — `🔥 Sohbet 150+`
- 2.200.000 XP — `🌌 Sohbet 200+`
- 3.500.000 XP — `🏆 Sohbet Patronu`

Yeni bir XP seviyesi alınca eski sohbet XP rolleri kaldırılır ve yalnızca en yüksek seviye bırakılır. Botun **Rolleri Yönet** yetkisi olmalı ve bot rolü verilecek sohbet rollerinin üstünde bulunmalıdır; roller yoksa bot ilk ihtiyaç olduğunda oluşturmayı dener.

`👑 Primus` rolüne sahip kullanıcılar sohbet mesajlarından XP kazanmaz, sohbet XP rolü almaz ve `seviye-log` kanalına seviye bildirimi gönderilmez.

Slash komutları bot açıldığında Discord ile eşitlenir. Global komutların Discord arayüzünde görünmesi kısa bir süre alabilir.

## Render ve sağlık kontrolü

Bot açılırken ayrı bir daemon thread içinde `0.0.0.0:$PORT` adresinde HTTP sunucusu başlatır. `PORT` tanımlı değilse `10000` kullanılır. Gelen tüm GET istekleri `200 OK` ve `Optimus Prime Aktif!` metnini döndürür. Render'da servis türü **Web Service** olmalıdır; UptimeRobot'a Render servis URL'sini `https://.../health` biçiminde ekleyebilirsin.

## Gösterilen ölçümler

- **Discord gecikmesi:** Discord Gateway bağlantısının gecikmesi.
- **Komut yanıt süresi:** Botun ilk yanıt mesajını gönderene kadar geçen süre.
- **İndirme ve yükleme hızı:** Botun çalıştığı bilgisayarın ölçülen internet hızı.
- **Test sunucusu ping'i:** Speedtest.net test sunucusuna ölçülen gecikme.
