# Ikki server: kod bizda, kompaniya ma'lumoti ularda

Sotuvdagi va'damiz: *"Ma'lumotingiz faqat sizning serveringizda turadi. Biz undan faqat savolga javob berish uchun
foydalanamiz va hech qayerda saqlamaymiz. Dastur kodini sizga bermaymiz."* To'liq matn inglizcha:
[../two-servers.md](../two-servers.md); qaror: [../decisions/016-two-server-installs.md](../decisions/016-two-server-installs.md).

| | Kompaniya serveri (ularning VPS hisobi) | Bizning server |
|---|---|---|
| Nima turadi | PostgreSQL: barcha jadvallar, kompaniya fayllari (company.yaml, company.private.yaml, litsenziya, `knowledge/`, `sheets/`, `quotes/`), kalitlari; tungi zaxira nusxalar | platforma, mijoz paketlari va promptlari, faqat `DATABASE_URL` va `AGENTCO_DATA` yozilgan `.env` |
| Nima ishlaydi | PostgreSQL, WireGuard, tungi `pg_dump`: bizning koddan hech narsa | runtime va veb sahifalar, kompaniya ma'lumotining **xotiradagi** nusxasida |
| Biz kiramizmi | hech qachon: faqat tunnel orqali bitta baza logini | ha |

Bizning serverda kompaniya papkasi RAM'da (`/dev/shm/agentco/…`) turadi. Dastur birinchi marta kerak bo'lganda u
kompaniya bazasidan yaratiladi (har qayta ishga tushganda), o'zgarsa bazaga qaytib saqlanadi: company.yaml va
kalitlar darhol, yuklangan fayllar 2 soniya ichida.

## Boshlashdan oldin

- **Ikki Ubuntu 24.04 (yoki 22.04) server bitta shaharda, iloji bo'lsa bitta provayderda.** Har bir javob bazaga
  34–44 marta ketma-ket borib keladi: 5 ms gacha sezilmaydi, 20 ms taxminan 1 soniya qo'shadi, undan ko'pi juda sekin.
- **Bizniki:** KVM, 2 vCPU, 4 GB, 40 GB, ochiq (public) IP, provayder firewall'ida **UDP 51820** ochiq. Unda
  PostgreSQL bo'lmaydi: `./install.sh` so'raganda "yo'q" deng. Swap o'chiq bo'lsin (`sudo swapoff -a` va
  `/etc/fstab` dagi swap qatorini olib tashlang).
- **Ularniki:** root huquqi bor istalgan kichik VPS, hujjatlari va 14 kunlik zaxira nusxalarga yetadigan disk bilan.

## O'rnatish

1. **Bizning serverda:** platformani o'rnating va tunnelning bizdagi uchini oching:
   ```bash
   ./install.sh --no-setup                  # PostgreSQL? yo'q
   sudo scripts/app-tunnel.sh init          # ularning serveri uchun buyruqni chiqaradi
   ```
2. **Ularning serverida:** faqat `scripts/data-server.sh` faylini ko'chiring
   (`scp scripts/data-server.sh root@<ularning IP>:`) va 1-qadam chiqargan buyruqni kompaniya id'si bilan ishga tushiring:
   ```bash
   sudo bash data-server.sh --company shifo --peer-key <bizning kalit> --endpoint <bizning IP>:51820
   ```
   U PostgreSQL, WireGuard, bazani va tungi zaxira nusxani o'rnatadi, keyin **ularning kalitini** va bir marta
   kompaniyaning **DATABASE_URL** manzilini chiqaradi. Manzilni boshqa hech qayerda saqlamang.
3. **Bizning serverda:** ularning kalitini bering; u tunnelni kutadi va ping vaqtini ko'rsatadi:
   ```bash
   sudo scripts/app-tunnel.sh peer <ularning kalit>
   ```
4. **Bizning serverda:** odatdagi sozlash (`./bin/agentco setup` yoki `--web`). Baza qadamida *Kompaniya bazasi
   qayerda?* deb so'raydi: **Kompaniyaning o'z serverida** ni tanlang va DATABASE_URL ni joylashtiring (ko'rinmaydi).
   Shu paytgacha yozilgan hamma narsa ularning bazasiga ko'chadi, tekshiriladi va shundan keyingina bizning diskdan
   o'chiriladi.
5. `./bin/agentco doctor`: *hammasi saqlangan*, *borib-kelish … ms*, ertasi kundan *zaxira nusxa … oldin olingan*.

Bitta serverda ishlab turgan kompaniya: `./bin/agentco stop`, `./bin/agentco data connect --company <papka>`
(DATABASE_URL ni so'raydi), `./bin/agentco start`.

## Har kuni

- `./bin/agentco data`: ma'lumot qayerda, hammasi saqlanganmi.
- `./bin/agentco data save`: hozir saqlash.
- `./bin/agentco data history`: company.yaml va company.private.yaml ning saqlangan versiyalari (har biridan 200 tasi).
- `./bin/agentco data restore <raqam>`: o'sha versiyani qaytarish (o'zi ham yangi versiya: uni ham qaytarsa bo'ladi).
- `./bin/agentco data reload`: ular o'z serverida zaxira nusxani tiklaganidan keyin bazadan yangi nusxa.
- `./bin/agentco backup`: rad etiladi; zaxira nusxalar ularniki, har kecha 03:30 da, 14 kun `/var/backups/agentco` da.

**Bizning server ishdan chiqsa:** yangisini o'rnating (1 va 3-qadamlar; ularning serverida `data-server.sh` ni yangi
kalit va manzil bilan qayta ishga tushiring: baza qoladi, parol yangilanadi), keyin `./bin/agentco data connect`.

**Bizning o'z kalitlarimiz** (masalan, biz sotadigan Claude kaliti): ulangandan keyin asosiy papkadagi `.env` ga
yozing. U yerdagi kalitlar bizniki, ularning bazasiga hech qachon tushmaydi.
