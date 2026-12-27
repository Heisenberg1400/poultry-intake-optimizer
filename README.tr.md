# Canlı Kabul Çizelgeleme ve Rotalama Optimizasyonu (`poultry-intake-optimizer`)

> 🇬🇧 [English Documentation (README.md)](README.md)

Bu proje, canlı kanatlı kabul operasyonlarında **saha yakalama ekiplerinin kümes rotalarını** ve **tesis kesim hatlarının araç çizelgesini** tek bir matematiksel modelde eşzamanlı olarak optimize eden **Google OR-Tools CP-SAT** tabanlı bir karar destek sistemidir.

Aynı doğrulanmış çekirdek motor üzerinde 4 farklı kullanım katmanı sunar:
- **FastAPI REST Servisi** (`/api/v1/optimize`, `/api/v1/optimize/excel`, Swagger `/docs`)
- **Komut Satırı (CLI)** ve otomatik **Gantt şeması** (`.png`) çıktısı
- **Çevrimdışı Masaüstü Arayüzü** (Tkinter + Windows sürükle-bırak desteği)
- **Genişletilebilir Python API** (`extra_constraints` ile park kapasitesi vb. özel kaynak kısıtları)

---

## Örnek Optimizasyon Çıktısı

`samples/sample_input.xlsx` (3 kümes, 7 sefer, 19.600 piliç, 2 hat, 2 ekip) üzerindeki çözüm:

![Örnek Çizelge Gantt Şeması](docs/sample_schedule_gantt.png)

- **Durum:** `OPTIMAL`
- **Amaç Değeri:** `367.212 puan`
- **Son Kesim Bitişi:** `112. dakika` (0 dk fazla mesai)
- **Toplam Kapı Beklemesi:** `48 araç-dakika`
- **Yumuşak Kota Aşımı (`H02`):** `5.300 adet`

---

## Matematiksel Model Özeti

| Bileşen | CP-SAT Uygulaması |
| --- | --- |
| **Ekip Rotalama** | `add_multiple_circuit` ile yapay depo merkezli ekip turları; zaman penceresiyle imkânsız geçişler baştan elenir. |
| **Hat Çizelgeleme** | Her uygun sefer–hat çifti için `new_optional_interval_var` ve hat bazında `add_no_overlap` (Big-M sıra değişkeni gerekmez). |
| **Termal Stres** | Zamanla değişen stres katsayıları, kümülatif parçalı doğrusal fonksiyon ile kayan nokta hatası olmadan tam sayı olarak hesaplanır. |
| **Amaç Fonksiyonu** | Ağırlıklı stres ($\lambda_1$), bekleme eşiği aşımı ($\lambda_2$), fazla mesai ($\lambda_3$), yumuşak kota aşımı ($\lambda_4$) ve bitiş zamanı ($\varepsilon$) en aza indirilir. |
| **Bağımsız Doğrulama** | `verify.py`, çözücünün ürettiği her planı sıfırdan yeniden hesaplayarak rotaları, geçişleri, hat çakışmalarını ve amaç değerini denetler. |

---

## Hızlı Başlangıç

```bash
pip install -e ".[api,viz,dev]"

# Komut satırından Excel planı + Gantt görseli üretme
python app.py samples/sample_input.xlsx -o plan.xlsx --chart schedule.png

# FastAPI servisini başlatma (Swagger: http://127.0.0.1:8000/docs)
uvicorn intake_optimizer.api:app --reload

# Testleri çalıştırma
pytest
```

> Not: `samples/` klasöründeki tüm veriler tamamen sentetiktir; gerçek bir işletmeye ait gizli veri içermez.
