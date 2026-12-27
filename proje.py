import os
import re
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
import requests

# --- Telegram Ayarları ---
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "1910664923")

# --- Takip ve İzleme Ayarları ---
HEDEF_URL = "https://e-yaygin.meb.gov.tr/pageKurslar.aspx"
ARANAN_KELIMELER = [
    "havuz suyu",
    "sıvı ve doğalgaz",
]
ETIKETLER = {
    "havuz suyu": "Havuz",
    "sıvı ve doğalgaz": "Sıvı ve Doğalgaz",
}
MAKS_SAYFA = 10

# Bulut/sunucu ortamında her zaman True olmalı
HEADLESS = True
SLOW_MO = 0


def normalize_tr(metin: str) -> str:
    return (
        metin.replace("İ", "i")
        .replace("I", "ı")
        .replace("ı", "i")
        .replace("ğ", "g")
        .replace("ü", "u")
        .replace("ş", "s")
        .replace("ö", "o")
        .replace("ç", "c")
        .lower()
        .strip()
    )


def telegram_bildirim_gonder(mesaj: str) -> None:
    if not TELEGRAM_BOT_TOKEN:
        raise ValueError("TELEGRAM_BOT_TOKEN tanımlı değil.")
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    parca_boyutu = 3800
    for i in range(0, len(mesaj), parca_boyutu):
        parca = mesaj[i : i + parca_boyutu]
        resp = requests.post(
            url,
            data={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": parca,
                "disable_web_page_preview": True,
            },
            timeout=15,
        )
        resp.raise_for_status()


def kontenjan_bos_mu(kontenjan_metni: str) -> bool:
    eslesme = re.search(r"(\d+)\s*/\s*(\d+)", kontenjan_metni)
    if not eslesme:
        return False
    mevcut = int(eslesme.group(1))
    toplam = int(eslesme.group(2))
    return toplam > 0 and mevcut < toplam


def sayfayi_asagi_kaydir(page) -> None:
    try:
        onceki_yukseklik = page.evaluate(
            "() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)"
        )
        adim = 700
        mevcut_y = 0
        while mevcut_y < onceki_yukseklik + adim:
            mevcut_y += adim
            page.evaluate("(y) => window.scrollTo(0, y)", mevcut_y)
            page.wait_for_timeout(200)
            yeni_yukseklik = page.evaluate(
                "() => Math.max(document.body.scrollHeight, document.documentElement.scrollHeight)"
            )
            if yeni_yukseklik > onceki_yukseklik:
                onceki_yukseklik = yeni_yukseklik

        page.evaluate(
            """() => {
                const adaylar = document.querySelectorAll('div, section, main, table');
                for (const el of adaylar) {
                    const style = window.getComputedStyle(el);
                    if ((style.overflowY === 'auto' || style.overflowY === 'scroll') && el.scrollHeight > el.clientHeight) {
                        el.scrollTop = el.scrollHeight;
                    }
                }
            }"""
        )
        page.wait_for_timeout(350)
    except Exception:
        pass


def bursa_sec(page) -> None:
    page.goto(HEDEF_URL, wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(2000)

    rcb_tetikleyici = page.locator(
        ".rcbInput:visible, .rcbArrowCell:visible, .rcbReadOnly:visible"
    ).first
    if rcb_tetikleyici.count() > 0:
        rcb_tetikleyici.click(timeout=10000)
        page.wait_for_timeout(700)

    rcb_input = page.locator("input.rcbInput:visible").first
    try:
        if rcb_input.count() > 0 and rcb_input.is_editable():
            rcb_input.fill("Bursa", timeout=3000)
            page.wait_for_timeout(700)
    except Exception:
        pass

    bursa_item = page.locator("li.rcbItem:visible", has_text="Bursa").first
    bursa_item.wait_for(state="visible", timeout=10000)
    bursa_item.click(timeout=10000)
    page.wait_for_timeout(1200)


def listele_butonuna_bas(page) -> None:
    adaylar = page.locator(
        "a:visible, button:visible, input:visible, div:visible, span:visible"
    )
    adet = adaylar.count()
    for i in range(adet):
        el = adaylar.nth(i)
        try:
            icerik = " ".join(
                [
                    el.inner_text(timeout=500) or "",
                    el.get_attribute("value") or "",
                    el.get_attribute("title") or "",
                    el.get_attribute("alt") or "",
                ]
            ).strip()
            if "listele" in normalize_tr(icerik) and len(icerik) < 80:
                el.scroll_into_view_if_needed(timeout=3000)
                el.click(timeout=5000)
                page.wait_for_timeout(4000)
                return
        except Exception:
            continue


def sonraki_sayfaya_gec(page, mevcut_sayfa_no: int) -> bool:
    sayfayi_asagi_kaydir(page)
    hedef_no = str(mevcut_sayfa_no + 1)

    sayfa_linki = (
        page.locator("a:visible, button:visible, span:visible")
        .filter(has_text=re.compile(rf"^\s*{re.escape(hedef_no)}\s*$"))
        .first
    )
    if sayfa_linki.count() > 0:
        try:
            sayfa_linki.scroll_into_view_if_needed(timeout=2000)
            sayfa_linki.click(timeout=5000)
            page.wait_for_timeout(2500)
            return True
        except Exception:
            pass

    sonraki_btn = (
        page.locator(
            ".rgPager .rgNextPage:visible, .rgPageNext:visible, a:visible, button:visible, input:visible"
        )
        .filter(has_text=re.compile(r"^(sonraki|next|>|»|›)$", re.IGNORECASE))
        .first
    )
    if sonraki_btn.count() > 0:
        try:
            disabled = sonraki_btn.get_attribute("disabled")
            cls = normalize_tr(sonraki_btn.get_attribute("class") or "")
            if not disabled and "disabled" not in cls:
                sonraki_btn.scroll_into_view_if_needed(timeout=2000)
                sonraki_btn.click(timeout=5000)
                page.wait_for_timeout(2500)
                return True
        except Exception:
            pass

    return False


def kayit_anahtari_ve_imza(
    kurs_adi: str, ilce: str, kontenjan: str
) -> tuple[str, str]:
    anahtar = normalize_tr(f"{kurs_adi}||{ilce}")
    imza = normalize_tr(f"{kurs_adi}||{ilce}||{kontenjan}")
    return anahtar, imza


def hucrelerden_kayit_cikar(
    hucreler: list[str], kelime: str
) -> tuple[str, str, str, bool, str, str] | None:
    norm_kelime = normalize_tr(kelime)
    satir_birlesik = " ".join(hucreler)
    if norm_kelime not in normalize_tr(satir_birlesik):
        return None

    kurs_adi = ""
    for h in hucreler:
        if norm_kelime in normalize_tr(h) and len(h) > 3:
            kurs_adi = h
            break
    if not kurs_adi:
        return None

    kontenjan = "Belirtilmemiş"
    for h in hucreler:
        h_temiz = h.strip()
        if re.fullmatch(r"\d+\s*/\s*\d+", h_temiz):
            kontenjan = h_temiz.replace(" ", "")
            break

    ilce = "Belirtilmemiş"
    for idx, h in enumerate(hucreler):
        if "bursa" in normalize_tr(h) and idx + 1 < len(hucreler):
            aday_ilce = hucreler[idx + 1]
            if aday_ilce and not re.search(r"\d", aday_ilce):
                ilce = aday_ilce
                break

    anahtar, imza = kayit_anahtari_ve_imza(kurs_adi, ilce, kontenjan)
    return kurs_adi, ilce, kontenjan, kontenjan_bos_mu(kontenjan), anahtar, imza


def tablodan_kurslari_oku(
    html_icerik: str, kelime: str
) -> list[tuple[str, str, str, bool, str, str]]:
    soup = BeautifulSoup(html_icerik, "html.parser")
    sonuclar: list[tuple[str, str, str, bool, str, str]] = []
    gorulen_anahtarlar: set[str] = set()

    for tr in soup.find_all("tr"):
        hucreler = [
            " ".join(td.get_text(" ", strip=True).split())
            for td in tr.find_all("td")
        ]
        if len(hucreler) < 3:
            continue

        kayit = hucrelerden_kayit_cikar(hucreler, kelime)
        if kayit:
            kurs_adi, ilce, kontenjan, bos_mu, anahtar, imza = kayit
            if anahtar not in gorulen_anahtarlar:
                gorulen_anahtarlar.add(anahtar)
                sonuclar.append((kurs_adi, ilce, kontenjan, bos_mu, anahtar, imza))

    return sonuclar


def kelime_icin_tum_sayfalari_tara(
    page, kelime: str
) -> tuple[list[tuple[str, str, str, str]], int]:
    text_inputs = page.locator("input[type='text']:visible")
    kurs_input = text_inputs.nth(2) if text_inputs.count() >= 3 else text_inputs.last

    kurs_input.click(timeout=10000)
    kurs_input.fill("")
    page.wait_for_timeout(300)
    kurs_input.fill(kelime)
    page.wait_for_timeout(400)

    listele_butonuna_bas(page)

    bos_kurslar: list[tuple[str, str, str, str]] = []
    tum_anahtarlar: set[str] = set()

    for sayfa_no in range(1, MAKS_SAYFA + 1):
        sayfayi_asagi_kaydir(page)
        sayfa_kayitlari = tablodan_kurslari_oku(page.content(), kelime)
        yeni_eklenen = 0

        for kurs_adi, ilce, kontenjan, bos_mu, anahtar, imza in sayfa_kayitlari:
            if anahtar not in tum_anahtarlar:
                tum_anahtarlar.add(anahtar)
                yeni_eklenen += 1
                if bos_mu:
                    bos_kurslar.append((kurs_adi, ilce, kontenjan, imza))

        if sayfa_no > 1 and yeni_eklenen == 0:
            break
        if not sonraki_sayfaya_gec(page, sayfa_no):
            break

    return bos_kurslar, len(tum_anahtarlar)


def main() -> None:
    gruplu_bos_kurslar: dict[str, list[tuple[str, str, str]]] = {
        kelime: [] for kelime in ARANAN_KELIMELER
    }
    ozet_satirlari: list[str] = []
    genel_bos_sayisi = 0
    genel_toplam_sayisi = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS, slow_mo=SLOW_MO)
        try:
            page = browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
            )
            bursa_sec(page)

            for kelime in ARANAN_KELIMELER:
                bos_kurslar, toplam_kurs = kelime_icin_tum_sayfalari_tara(page, kelime)
                bos_adet = len(bos_kurslar)
                etiket = ETIKETLER.get(kelime, kelime)

                genel_bos_sayisi += bos_adet
                genel_toplam_sayisi += toplam_kurs

                ozet_satirlari.append(
                    f"{etiket}: {bos_adet} boş / {toplam_kurs} toplam kurs"
                )
                print(ozet_satirlari[-1])

                for kurs_adi, ilce, kontenjan, imza in bos_kurslar:
                    gruplu_bos_kurslar[kelime].append((ilce, kontenjan, kurs_adi))
        finally:
            browser.close()

    acik_bolumler: list[str] = []
    for kelime in ARANAN_KELIMELER:
        kayitlar = gruplu_bos_kurslar[kelime]
        if kayitlar:
            etiket = ETIKETLER.get(kelime, kelime)
            satirlar = "\n".join(
                f"{idx}. {ilce} — Kontenjan: {kontenjan} ({kurs_adi})"
                for idx, (ilce, kontenjan, kurs_adi) in enumerate(kayitlar, start=1)
            )
            acik_bolumler.append(f"{etiket}\n{satirlar}")

    if acik_bolumler:
        ozet_metni = "\n".join(f"• {s}" for s in ozet_satirlari)
        genel_ozet = (
            f"Genel: {genel_bos_sayisi} boş / {genel_toplam_sayisi} toplam kurs"
        )
        acik_metni = "\n\n".join(acik_bolumler)
        mesaj = (
            f"{ozet_metni}\n"
            f"{genel_ozet}\n\n"
            f"Açık Kontenjanlar:\n\n"
            f"{acik_metni}\n\n"
            f"{HEDEF_URL}"
        )
        telegram_bildirim_gonder(mesaj)
        print("Boş kontenjan bulundu, Telegram bildirimi gönderildi.")
    else:
        print("Boş kontenjan bulunamadı, bildirim gönderilmedi.")


if __name__ == "__main__":
    main()