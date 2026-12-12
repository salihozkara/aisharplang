# Etki keşfi ve görev başarısı

[Ölçüm rehberi](README.tr.md)

## Ölçülen değişim

Adlandırılmış komutlarla, önceden başarısız olan **modül politikası** ve **bilinmeyen çağrı** görevlerinde iki model de her iki dilde 0/3’ten 3/3’e çıktı. Qwen3’te üç görevin tamamı iki dilde de geçti. Qwen2.5’te ödeme düzenlemesi hâlâ 0/3 kaldı. Dizi protokolünde Qwen2.5 politika görevini geçti, bilinmeyen çağrı görevini tamamlayamadı.

Oklar önceki ölçümden son sürüme geçişi gösterir. Token sayıları modelin giriş ve çıkışlarının üç seed üzerindeki toplamıdır.

| Model ve protokol | Görev | AISharp başarı | Roslyn başarı | AISharp model tokenı | Roslyn model tokenı |
|---|---|---:|---:|---:|---:|
| Qwen3, adlandırılmış | Ödeme süresi | 3/3 → 3/3 | 3/3 → 3/3 | 2.712 → 5.970 | 2.721 → 5.199 |
| | Modül politikası | 0/3 → 3/3 | 0/3 → 3/3 | 2.979 → 4.152 | 2.991 → 4.035 |
| | Bilinmeyen çağrı | 0/3 → 3/3 | 0/3 → 3/3 | 3.672 → 1.849 | 4.914 → 1.833 |
| Qwen2.5, adlandırılmış | Ödeme süresi | 0/3 → 0/3 | 0/3 → 0/3 | 3.634 → 7.615 | 5.338 → 7.573 |
| | Modül politikası | 0/3 → 3/3 | 0/3 → 3/3 | 5.043 → 3.377 | 5.124 → 3.449 |
| | Bilinmeyen çağrı | 0/3 → 3/3 | 0/3 → 3/3 | 4.164 → 1.908 | 4.601 → 1.914 |
| Qwen2.5, dizi | Ödeme süresi | 0/3 → 0/3 | 0/3 → 0/3 | 5.764 → 7.365 | 6.771 → 7.383 |
| | Modül politikası | 0/3 → 3/3 | 0/3 → 3/3 | 5.179 → 4.242 | 5.388 → 4.254 |
| | Bilinmeyen çağrı | 0/3 → 0/3 | 0/3 → 0/3 | 649 → 2.392 | 656 → 2.805 |

| Dokuz koşunun toplamı | Dil | Başarı | Model tokenı | Araç trafiği |
|---|---|---:|---:|---:|
| Qwen3, adlandırılmış | AISharp | 3/9 → 9/9 | 9.363 → 11.971 | 962 → 1.002 |
| | C# + Roslyn | 3/9 → 9/9 | 10.626 → 11.067 | 1.077 → 927 |
| Qwen2.5, adlandırılmış | AISharp | 0/9 → 6/9 | 12.841 → 12.900 | 1.169 → 1.143 |
| | C# + Roslyn | 0/9 → 6/9 | 15.063 → 12.936 | 1.463 → 1.139 |
| Qwen2.5, dizi | AISharp | 0/9 → 3/9 | 11.592 → 13.999 | 854 → 926 |
| | C# + Roslyn | 0/9 → 3/9 | 12.815 → 14.442 | 1.104 → 984 |

Qwen3/AISharp’ta bütün denemelerin tokenını başarı sayısına böldüğümüzde maliyet **3.121’den 1.330’a** indi (%57,4). Dokuz denemenin toplam tokenı ise %27,9 arttı. Ödeme görevi önce de geçiyordu. Yeni akışta model bazı koşularda verilen etki adını kullanmadan önce katalog ve metot bilgisi okudu. Bu görevde maliyet %120 arttı. Bilinmeyen çağrı görevinde yol doğrudan okunabildi ve token maliyeti %49,6 azaldı. Son sürümde Qwen3 ile aynı 9/9 başarıya C# + Roslyn toplamda 904 daha az tokenla ulaştı.

Qwen2.5’in adlandırılmış protokolündeki başarısız ödeme örneklerinden birinde model, mevcut değer filtresini atladı ve 15 saniyelik çağrıyı da 45’e çekti. Kabul testi bunu yakaladı. Etki ve yol keşfindeki kazanç iki dilde de görüldü.

## Karşılaştırma yöntemi

Her yeni koşu eski kayıttaki aynı dil, görev ve seed ile eşleştirildi. Aynı model dosyaları, llama.cpp sürümü, 8192 tokenlık bağlam, 0,2 sıcaklık, altı tur ve tur başına 160 çıktı tokenı kullanıldı. Görev metinleri, örnek modüller ve kabul koşulları korundu. Her deneme yeni bir modül kopyası ve boş bir konuşmayla başladı. Önceden katalog veya görev yanıtı yüklenmedi.

Deneyde değiştirilenler araçlar, ajan kılavuzu ve sunulan araç şemasıdır. AISharp ve Roslyn'e aynı işlemler açıldı. Katalog ve yol yanıtları çalışılan modülün gerçek çağrı grafiğinden üretildi. Model, politika uygulamak için bir etki listesi seçti. Uygulamada korunacak sipariş okumalarını ve sonradan eklenen dolaylı yazma girişimini ayrı kabul testleri kontrol etti.

Üç arayüz sırasıyla ölçüldü. Her biri 54 koşu içerir. Ara sonuçlar tutulan görevler üzerinde sonraki tasarımı etkiledi. Bu nedenle ölçümler bu üç bakım görevi için geliştirme sonuçlarıdır.

| Arayüz | Değişiklik | Qwen2.5 dizi | Qwen2.5 adlandırılmış | Qwen3 adlandırılmış |
|---|---|---|---|---|
| Önceki | Özgün araçlar ve talimatlar | [Kayıt](effects-pilot.json) | [Kayıt](effects-qwen25.json) | [Kayıt](effects-qwen3.json) |
| Etki keşfi | Metot etkileri ve tanık yolları, etiket listesiyle modül politikası | [Kayıt](discovery-pilot.json) | [Kayıt](discovery-qwen25.json) | [Kayıt](discovery-qwen3.json) |
| Değer filtresi | Argüman aramasında mevcut ifade ile eşleştirme ve güncellenmiş araç kılavuzu | [Kayıt](filtered-pilot.json) | [Kayıt](filtered-qwen25.json) | [Kayıt](filtered-qwen3.json) |
| Son sürüm | Oturumdaki geçerli referanslara göre düzenleme aracının sunulması ve kılavuzun güncellenmesi | [Kayıt](grounded-pilot.json) | [Kayıt](grounded-qwen25.json) | [Kayıt](grounded-qwen3.json) |

Son sürümde adlandırılmış protokol, araç şemasında `set` işlemini ilk eşleşme döndükten sonra sunar. Geçerli referanslar şemada seçilebilir değerlerdir. Dizi protokolünde aynı önkoşul komut işlenirken denetlenir. İki tarafta da bu bilgi yalnızca modelin önceki araç yanıtlarından gelir. Yazma sonrasında referanslar sıfırlanır. Değişiklikler birlikte ölçüldüğü için her birinin bağımsız katkısı bu deneyden çıkarılamaz.

## Tekrarlama

Önceki sunucu ayarları ve model sürümleri [ilk deneyin açıklamasında](AGENT-BENCH.md) yer alır. Her model ve protokol için yeni bir sonuç dosyası seçin.

```powershell
python.exe benchmarks/agent_bench.py --self-test
python.exe benchmarks/agent_bench.py --url $serverUrl --protocol named --interface grounded --result $resultFile
python.exe -X utf8 benchmarks/compare_discovery.py
```

Karşılaştırma komutu her görev için giriş, çıkış, toplam model tokenı ve araç trafiğini verir. Model toplamı tüm turlarda raporlanan giriş ve çıkışların toplamıdır. Araç trafiği modelin gönderdiği araç istekleri ile yanıtlarının tokenizer ile ölçülen hacmidir. Bu iki sayı birbirine eklenmez. Karşılaştırıcı model ayarlarını, eksiksiz deneme çiftlerini, kaynak parmak izlerini ve giriş/çıktı toplamlarını doğrular. Ara sürümler için `--stage discovery` veya `--stage filtered` kullanılır.
