# AISharp’a katkıda bulunma

[AISharp ana sayfası](README.tr.md)

Bir hata bulduysanız [hata bildirim formuna](https://github.com/salihozkara/aisharplang/issues/new?template=hata-bildir.yml) sorunu gösteren küçük bir modül ve çalıştırdığınız komutu ekleyin. Dilin söz dizimini, etki modelini veya oturum protokolünü değiştirmek istiyorsanız önce önerinizi depoda bir konu açarak tartışın.

AISharp ile bir araç, deney veya kendi sürümünüzü geliştirdiyseniz [projenizi paylaşabilirsiniz](https://github.com/salihozkara/aisharplang/issues/new?template=proje-paylas.yml). Kısa bir açıklama yeterli. Paylaşım herkese açıktır ve tamamen isteğe bağlıdır.

## Geliştirme ve test

Kararlı bir .NET 10 SDK sürümü ve Python 3.10 veya üzeri gerekir. Aşağıdaki komutları proje kökünde çalıştırın. Bu kontroller için model dosyalarına veya hesap bilgilerine ihtiyacınız yoktur.

```sh
dotnet build AISharp.slnx -c Release
dotnet run --project src/AISharp -c Release --no-build -- demo
python -m unittest discover -s tests -p "test_*.py" -v
python benchmarks/agent_bench.py --self-test
python benchmarks/agent_bench.py --suite holdout --self-test
```

Paket testi, yeni derlenen aracı geçici bir paket kaynağından geçici bir dizine kurar. Sistem genelinde kurulu araçlara dokunmaz. Token sayımı ve model deneyleri için [ölçüm rehberine](benchmarks/README.tr.md) bakın.

## Değişiklik gönderme

- Hangi davranışı neden değiştirdiğinizi açıklayın. Hatayı yakalayan bir test ekleyin. Bir yazma işlemi başarısız olabiliyorsa özgün dosyanın korunduğunu da sınayın.
- Etki keşfini değiştiriyorsanız hem izin verilen bir yolu hem de engellenen veya etkisi bilinmeyen bir yolu test edin. Örnekleri ve [CLI kılavuzunu](docs/CLI.tr.md) güncel tutun.
- Mevcut ölçüm kayıtlarını koruyun. Yeni sonuçları ayrı dosyalara yazın. Girdileri belirtin ve başarısız denemeleri de raporlayın.
- Yapay örnek veriler kullanın. Derleme çıktılarını, model dosyalarını, kişisel dizin yollarını veya erişim bilgilerini göndermeyin.

Katkılar [Apache 2.0 lisansı](docs/LISANS.md) kapsamındadır.
