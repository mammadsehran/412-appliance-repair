# 412 Appliance Repair: PythonAnywhere-də yerləşdirmə (addım-addım)

> Mən sizin PythonAnywhere hesabına daxil ola bilmirəm, buna görə bütün hazır paketi verirəm. Aşağıdakı addımlar təxminən 15 dəqiqə çəkir.

## 0. Plan haqqında
- **Pulsuz (Beginner) plan**: sayt `istifadəçiadı.pythonanywhere.com` ünvanında işləyir, HTTPS avtomatikdir. **Öz domeniniz qoşulmur.**
- **Ödənişli plan (Hacker, ayda ~$5)**: öz domeniniz (məsələn `412appliancerepair.com`) qoşulur. Real biznes üçün bunu tövsiyə edirəm.
- Pulsuz planda veb-tətbiq hər 3 ayda bir "Run until 3 months from today" düyməsi ilə uzadılmalıdır.

## 1. Hesab
1. https://www.pythonanywhere.com → **Pricing & signup** → hesab yaradın (e-poçtu təsdiqləyin).
2. Qeyd: aşağıda `USERNAME` sizin PythonAnywhere istifadəçi adınızdır.

## 2. Faylları yükləyin
1. **Files** tabı → `appliance-medic-py.zip` faylını **Upload a file** ilə yükləyin (ev qovluğuna).
2. **Consoles** → **Bash** açın və yazın:
   ```bash
   unzip appliance-medic-py.zip -d ~/appliance-medic
   cd ~/appliance-medic
   ```
   (Zip içində `appliance-medic-py` qovluğu varsa: `mv ~/appliance-medic/appliance-medic-py/* ~/appliance-medic/` etməli ola bilərsiniz. `ls ~/appliance-medic` nəticəsində `wsgi.py` görünməlidir.)

## 3. Virtual mühit və paketlər
Eyni Bash konsolunda:
```bash
mkvirtualenv am --python=python3.12     # 3.12 yoxdursa: python3.11 və ya 3.10
pip install -r ~/appliance-medic/requirements.txt
```

## 4. Gizli açar və biznes məlumatı (.env)
```bash
cd ~/appliance-medic
cp .env.example .env
python -c "import secrets;print(secrets.token_hex(32))"     # çıxan sətri kopyalayın
nano .env
```
`.env` içində mütləq doldurun:
- `SESSION_SECRET=` ← yuxarıda çıxan uzun sətir
- `SITE_URL=` ← saytın real ünvanı (`https://USERNAME.pythonanywhere.com` və ya öz domeniniz)
- `ADMIN_EMAIL=` ← sizin e-poçt (admin girişi bununla olacaq)
- `BIZ_PHONE=`, `BIZ_EMAIL=` ← **real** telefon və e-poçt

Saxlamaq: `Ctrl+O`, `Enter`, `Ctrl+X`. Fayl məxfidir, `chmod 600 .env` edin.

## 5. Veb-tətbiqi yaradın
1. **Web** tabı → **Add a new web app** → **Next** → **Manual configuration** (Flask yox!) → Python versiyası (virtualenv-dəki ilə eyni, məs. 3.12) → **Next**.
2. **Virtualenv** bölməsində yolu yazın: `/home/USERNAME/.virtualenvs/am`
3. **Code** bölməsində **Source code**: `/home/USERNAME/appliance-medic`
4. **WSGI configuration file** linkinə basın, bütün məzmunu silin və bunu yazın (`USERNAME`-i dəyişin):
   ```python
   import sys
   path = '/home/USERNAME/appliance-medic'
   if path not in sys.path:
       sys.path.insert(0, path)
   from wsgi import application
   ```
   **Save**.
5. **Static files** bölməsində **Enter URL** = `/static/`, **Enter path** = `/home/USERNAME/appliance-medic/static`
6. Yuxarıda yaşıl **Reload** düyməsinə basın.

## 6. İlk giriş
1. Bash konsolunda: `cat ~/appliance-medic/data/FIRST-LOGIN.txt` → admin e-poçtu və **birdəfəlik parol** orada yazılıb.
2. Brauzerdə `https://SAYTINIZ/admin` açın, daxil olun. Sistem sizi məcburən: (a) parolu dəyişməyə, (b) telefonda Google Authenticator / Microsoft Authenticator ilə 2FA qurmağa yönləndirəcək.
3. Giriş işləyəndən sonra faylı silin: `rm ~/appliance-medic/data/FIRST-LOGIN.txt`

## 7. Öz domeniniz (ödənişli plan)
1. **Web** tabı → **Add a new domain** (və ya domen DNS-ində) → domeninizi yazın.
2. Domeni aldığınız yerdə (Namecheap, GoDaddy, Cloudflare...) **CNAME** qeydi yaradın: `www` → PythonAnywhere-in göstərdiyi `webapp-XXXX.pythonanywhere.com` ünvanı. Boş (apex) domen üçün registrator ALIAS/ANAME dəstəkləyirsə ondan istifadə edin, yoxdursa `www`-ya yönləndirin.
3. **Web** tabında domen üçün **Enable HTTPS** (pulsuz Let's Encrypt sertifikatı) və **Force HTTPS** işə salın.
4. `.env`-də `SITE_URL=https://www.sizin-domen.com` yazın → **Reload**.
> Diqqət: sizin verdiyiniz ad `412appliancerepair.com` idi. Bu çox güman `412appliancerepair.com` yazılışında səhv kimi görünür. Domen yazılışını alınmazdan əvvəl yoxlayın.

## 8. Google üçün (mütləq)
1. Google Search Console-da saytı əlavə edin və `https://SAYTINIZ/sitemap.xml` göndərin.
2. Google Business Profile yaradın (ad, telefon, xidmət sahəsi saytdakı ilə eyni olsun).
3. Real müştəri rəyləri toplayın (admin → Reviews).

## 9. Yayımdan əvvəl yoxlama siyahısı
- [ ] Real telefon və e-poçt (`.env`)
- [ ] Real şəkillər: `static/img/photos/hero.jpg`, `about.jpg`, `work-1.jpg ... work-6.jpg` (Files tabından yükləyin; saxta/stock şəkil qoymayın)
- [ ] `/privacy` və `/terms` mətnlərini hüquqşünasa göstərin (qaralamadır)
- [ ] Yalnız doğru iddialar: `.env` (`BIZ_LICENSED`, `BIZ_YEARS`, `BIZ_DIAG_FEE`) və `app/config.py` (`claims`)
- [ ] "412 Appliance Repair" adı başqa ştatlarda işlənir: USPTO və Pennsylvania ad reyestrində yoxlayın
- [ ] `data/app.db` faylının nüsxəsini vaxtaşırı yükləyin (sorğular, rəylər, istifadəçilər orada saxlanılır)

## 10. Problem olarsa
- **Error log** (Web tabında link): "SESSION_SECRET" xətası → `.env` doldurulmayıb. "No module named flask/qrcode" → virtualenv yolu səhvdir.
- **Admin parolu/2FA itib**: Bash konsolunda
  ```bash
  workon am && cd ~/appliance-medic
  python scripts/admin.py list
  python scripts/admin.py reset-password email@sizin.com
  python scripts/admin.py reset-2fa email@sizin.com
  python scripts/admin.py unlock email@sizin.com
  ```
- Dəyişiklikdən sonra həmişə Web tabında **Reload** edin.
