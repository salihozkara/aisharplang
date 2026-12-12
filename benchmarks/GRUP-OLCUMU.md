# Grup referanslarıyla görev başarısı ve token tüketimi

[Ölçüm rehberi](README.tr.md)

**AISharp’ta 28/36 olan başarı 36/36’ya çıktı ve toplam model tokenı %56,2 azaldı.** Aynı araçları verdiğimiz C# + Roslyn de 36/36’ya ulaştı. Yeni arayüzler arasında AISharp’ın tüketimi %1,1 daha düşük. Bu deneydeki büyük kazanç araç tasarımından geliyor.

| Ölçüm | AISharp önce → sonra | C# + Roslyn önce → sonra |
|---|---:|---:|
| Bağımsız kabul testini geçti | 28/36 → 36/36 | 27/36 → 36/36 |
| İlk sorguda doğru hedefi seçti | 15/36 → 33/36 | 18/36 → 36/36 |
| Kabul ve doğru kapanış | 22/36 → 36/36 | 23/36 → 36/36 |
| Toplam model tokenı | 54.346 → 23.820 | 50.745 → 24.086 |
| Başarı başına token, başarısız denemeler dahil | 1.941 → 662 | 1.879 → 669 |
| Ortalama tepe girdi | 438,0 → 270,8 | 427,2 → 273,7 |
| Model turu | 138 → 96 | 131 → 96 |

Her satırda dil başına üç görev ve üç seed kullanıldı.

| Küme | Model | AISharp başarı | AISharp token | Roslyn başarı | Roslyn token |
|---|---|---:|---:|---:|---:|
| Özgün | 3B | 6/9 → 9/9 | 12.900 → 5.739 | 6/9 → 9/9 | 12.936 → 5.775 |
| Özgün | 4B | 9/9 → 9/9 | 11.971 → 5.520 | 9/9 → 9/9 | 11.067 → 5.544 |
| Yeni | 3B | 6/9 → 9/9 | 16.050 → 6.369 | 6/9 → 9/9 | 13.347 → 6.392 |
| Yeni | 4B | 7/9 → 9/9 | 13.425 → 6.192 | 6/9 → 9/9 | 13.395 → 6.375 |

En belirgin düzeltme 3B modeldeki ödeme süresi görevinde görüldü. AISharp’ta üç denemenin üçü de önceden başarısızdı. Yeni sürüm üçünde de geçti ve bu görevin toplamı 7.615’ten 2.478 tokena indi. Yeni kuyruk örneğinde de 3B model 0/3’ten 3/3’e çıktı.

Özgün izin görevinde 3B model AISharp’ta üç kez `Lookup` yerine onun çağırdığı `Load` metodunu inceledi. İki metodun etki kümesi aynı olduğu için kurulan politika doğrulandı. Yeni örnekte iki farklı okuma gerektiğinde model üç kez de doğrudan `Quote` ile başladı.

**Sınırlar.** Altı küçük görev ve tekrarlanan seed değerleri genel başarı oranını belirlemeye yetmez. AISharp’ın önceki arayüzüne göre tepe girdi %38,2 düştü. Aynı arayüzü kullanan Roslyn’e göre fark yaklaşık %1. Bu deney C# karşısında %50 daha kısa kaynak, %70 daha az gerekli bağlam veya iki kat görev başarısını göstermiyor. [Kaynak token ölçümü](tokens.py) ayrı tutuldu. Roslyn tarafı örneklerin kullandığı çağrı biçimleriyle sınırlı ve iki taraf da dış metotların bildirdiği etki etiketlerine güveniyor.

## Toplu değişiklikte ölçek

[Ölçek deneyi](group_scale.py) her iki motorda aynı sonucu verdi. Önceki arayüz için eski değer filtresi kullanıldı. Yeni arayüz için modelin eski değer seçeneklerini görmesinin maliyeti de sayıldı. Her koşuda hedefler, farklı değer ve farklı kaynak içeren tüm dosya beklenen içerikle bayt düzeyinde karşılaştırıldı.

| Değişen çağrı | Önce | Sonra | Araç tokenı değişimi |
|---:|---:|---:|---:|
| 1 | 73 | 89 | %21,9 artış |
| 8 | 248 | 131 | %47,2 azalma |
| 32 | 848 | 131 | %84,6 azalma |
| 128 | 3.248 | 131 | %96,0 azalma |

Bu yan deneyde model çalıştırılmadı. `o200k_base` ile yalnızca iki araç isteği ve iki yanıt ölçüldü. Sekiz çağrıdan sonra aynı değere ait önizleme büyümüyor. Farklı değer veya belirsiz çağrı sayısı artarsa mesajlar büyüyebilir. Sonuçlar yukarıdaki model toplamlarına eklenmez.

## Değişiklik

Önceki `grounded` arayüzünde ajan değer filtresini atlayabiliyor ve tek tek çağrı referansları seçiyordu. `grouped` arayüzünde `find_argument` gerçek parametre bağlarını çözüyor ve aynı ifadeye sahip çağrıları grupluyor. Ajan `apply` için bir grup, kaynakta gördüğü eski değer ve yeni ifade seçiyor. Aynı etkiye sahip diğer değerler korunuyor. Birden fazla çağrı tek işlemde güncelleniyor.

İlk istekte metot ve etki kataloğu kılavuza ekleniyor. Geçerli işlemler her turda oturumdan alınıyor. Metot incelemesinden sonra ajan izinleri veya tek bir tam çağrı yolunu seçebiliyor. Gözlenen yollardan herhangi biri biçim olarak geçerli. Hangi yolun görevi karşıladığını ayrı kabul testi denetliyor. İzin yazarken incelenen metot dışındaki etiketler ve belirsiz etkiler reddediliyor. Aynı protokol her iki dilde de çalışıyor.

## Deney düzeni

- İlk üç bakım görevi arayüz geliştirilirken kullanıldı. Yeni üç örnek bağımsız hazırlandı. Deney arayüzü sabitlenene kadar yeni görev metinleri ve kaynakları açılmadı. Bu örnekler aynı üç işlem türünün farklı uygulamalarıdır.
- Özgün görevler için [önceki deneyin](ETKI-KESFI.md) adlandırılmış protokolle alınan 36 kaydı korundu. Yeni arayüzle aynı 36 koşu tekrarlandı. Yeni görevlerde iki arayüz için toplam 72 ek koşu yapıldı. Her koşuda geçici bir kopya ve boş konuşma kullanıldı.
- [Model dosyaları ve sunucu sürümü](AGENT-BENCH.md), 8.192 bağlam, 0,2 sıcaklık, 17/29/43 seed değerleri, altı tur sınırı, tur başına 160 çıktı tokenı ve dönüşümlü dil sırası korundu. Her iki tarafta JSON Schema ile kısıtlı üretim kullanıldı. Şemaya görev yanıtı konmadı.
- Toplam model tokenı sunucunun her turda raporladığı giriş ve çıkışların toplamıdır. Yeniden gönderilen geçmiş ve yeni başlangıç kataloğu dahildir. Sunucunun üretimi kısıtlamak için kullandığı şemanın JSON metni ayrıca giriş olarak sayılmaz. Tepe girdi her denemenin en uzun model girdisidir. Bunun ortalaması, başarıyı koruyan asgari bağlam boyutunu ölçmez.
- Birincil başarı, önceki deneyle aynı bağımsız kabul koşuludur. Yazma görevlerinde dosya ve davranış kontrol edilir. Ek kapanış ölçümü ayrıca yazma sonrasında yalnızca `done`, yol görevinde istenen tanıkla `done` arar. İlk hedef ölçümü ilk çağrıda doğrudan doğru etki ve parametreye veya istenen metoda gidilip gidilmediğini denetler.

| Görev türü | Özgün örnek | Yeni doğrulama örneği |
|---|---|---|
| Argüman | Ödemede iki süreyi 30’dan 45’e çıkar. Hızlı çağrı ve diğer kaynak değişmesin. | Aynı kuyruktaki üç `batchSize` argümanını 8’den 24’e çıkar. Bir çağrıda iki farklı parametre de 8. Diğer kuyruk ve farklı boyut korunmalı. |
| İzin | `Lookup` için tek okuma izni tanı. | `Quote` için iki yardımcı metodun gerektirdiği iki okuma iznini tanı. |
| Çağrı yolu | `Checkout → Evaluate → Probe` | `Export → Mix → Decode → Render` |

Argüman görevlerinde üretilen .NET modülü kayıt tutan bir host ile çalıştırılır. İzin kontrolü yeni okuma yolunu kabul etmeli ve sonradan eklenen dolaylı yazmayı doğru çağrı yoluyla reddetmelidir. Yol görevlerinde dosya değişmeden kalmalıdır. Kabul kodu [özgün görevlerde](agent_bench.py) ve [ek görevlerde](holdout.py) incelenebilir.

## Tekrarlama

Her model için ayrı bir boş loopback portunda [deney ayarlarıyla](AGENT-BENCH.md) sunucuyu başlatın. Sonuç yollarının her biri yeni olmalıdır.

```powershell
python.exe benchmarks/agent_bench.py --self-test
python.exe benchmarks/agent_bench.py --suite holdout --self-test
python.exe benchmarks/agent_bench.py --url $serverUrl --protocol named --interface grouped --result $tasksFile
python.exe benchmarks/agent_bench.py --url $serverUrl --protocol named --suite holdout --interface grounded --result $beforeFile
python.exe benchmarks/agent_bench.py --url $serverUrl --protocol named --suite holdout --interface grouped --result $afterFile
python.exe -X utf8 benchmarks/compare_discovery.py --stage grouped
python.exe benchmarks/group_scale.py
```

Karşılaştırıcı bu dizindeki aşağıda bağlantısı verilen kayıtları okur. Model ayarlarını, koşu çiftlerini, görev kaynaklarının SHA-256 değerlerini ve tur bazındaki token toplamlarını doğrular. Yeni kayıtlarda görev metninin de SHA-256 değeri bulunur. Özgün eski kayıtlarda bu son alan bulunmuyordu.

| Küme | Model | Önce | Sonra |
|---|---|---|---|
| Özgün | 3B | [Kayıt](grounded-qwen25.json) | [Kayıt](grouped-qwen25.json) |
| Özgün | 4B | [Kayıt](grounded-qwen3.json) | [Kayıt](grouped-qwen3.json) |
| Yeni | 3B | [Kayıt](holdout-grounded-qwen25.json) | [Kayıt](holdout-grouped-qwen25.json) |
| Yeni | 4B | [Kayıt](holdout-grounded-qwen3.json) | [Kayıt](holdout-grouped-qwen3.json) |
