import os
import re
import time
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE_URL = "https://aion2maps.com/guides/"
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
STATE_FILE = "last_patch.txt"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}


def clean_text(text):
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([.,:;!?)])", r"\1", text)
    text = re.sub(r"(\()\s+", r"\1", text)
    return text


def get_latest_patch_url():
    res = requests.get(BASE_URL, headers=HEADERS, timeout=15)
    res.raise_for_status()
    res.encoding = "utf-8"
    soup = BeautifulSoup(res.text, "html.parser")

    patch_links = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if re.search(r"/guides/patch-\d{4}-\d{2}-\d{2}", href):
            patch_links.add(urljoin(BASE_URL, href))

    if not patch_links:
        return None
    return sorted(patch_links)[-1]


def extract_changelog(url):
    res = requests.get(url, headers=HEADERS, timeout=15)
    res.raise_for_status()
    res.encoding = "utf-8"
    soup = BeautifulSoup(res.text, "html.parser")

    title = clean_text(soup.find("h1").get_text()) if soup.find("h1") else "Patch Notes Terbaru"
    container = soup.find("article") or soup.find("main") or soup.body

    for tag in container(["script", "style", "nav", "footer", "sup"]):
        tag.decompose()

    for tag in container.find_all(["span", "button", "a"]):
        if tag.get_text(strip=True).lower() in ["datamine", "inference"]:
            tag.decompose()

    output = []

    for elem in container.find_all(["h2", "h3", "p", "ul", "ol", "table"], recursive=True):
        if elem.find_parent(["ul", "ol", "table"]):
            continue

        tag_name = elem.name
        raw_text = clean_text(elem.get_text(" "))

        # Berhenti sebelum bagian referensi / Sources yang sering bocor
        if raw_text.lower() == "sources" or "an entry is either a research note" in raw_text.lower():
            break

        if tag_name == "h2":
            if raw_text:
                output.append(f"\n### 📌 {raw_text}")

        elif tag_name == "h3":
            if raw_text:
                output.append(f"\n**{raw_text}**")

        elif tag_name == "p":
            if raw_text:
                output.append(raw_text)

        elif tag_name in ["ul", "ol"]:
            for li in elem.find_all("li", recursive=False):
                text = clean_text(li.get_text(" "))
                if text:
                    output.append(f"• {text}")

        elif tag_name == "table":
            rows = elem.find_all("tr")
            for idx, row in enumerate(rows):
                cols = [clean_text(c.get_text(" ")) for c in row.find_all(["th", "td"])]
                cols = [c for c in cols if c]
                if not cols:
                    continue
                if idx == 0 and row.find("th"):
                    output.append(f"> **{' | '.join(cols)}**")
                else:
                    if len(cols) > 1:
                        output.append(f"> • **{cols[0]}** | {' | '.join(cols[1:])}")
                    else:
                        output.append(f"> • {cols[0]}")

    content = "\n".join(output)
    return title, content


def generate_tldr(content):
    if not GEMINI_API_KEY:
        return None

    try:
        models_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={GEMINI_API_KEY}"
        m_resp = requests.get(models_url, timeout=15)
        m_resp.raise_for_status()
        models = m_resp.json().get("models", [])

        valid_models = [
            m["name"] for m in models
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]
        exclude_keywords = ("tts", "image", "audio", "live", "computer", "robotics")
        text_models = [
            m for m in valid_models
            if not any(k in m.lower() for k in exclude_keywords)
        ]
        # Urutkan model flash di depan, sisanya sebagai cadangan
        candidates = [m for m in text_models if "flash" in m.lower()] + [
            m for m in text_models if "flash" not in m.lower()
        ]

        if not candidates:
            print("Tidak ada model Gemini yang tersedia di API Key ini.")
            return None

        prompt = (
            "Buatkan ringkasan TL;DR yang singkat, padat, dan mudah dibaca dalam bahasa Indonesia "
            "(maksimal 5 poin bullet menggunakan tanda '•') dari patch notes game Aion 2 berikut ini. "
            "Fokus pada perubahan paling berdampak untuk pemain (event, reward, dungeon, shop, class). "
            "Langsung tulis poin-poinnya tanpa kalimat pembuka atau penutup.\n\n"
            f"{content[:8000]}"
        )

        # Coba hingga 3 model cadangan jika model pertama sedang sibuk (503)
        for chosen_model in candidates[:3]:
            print(f"Mencoba model AI: {chosen_model}")
            endpoint = f"https://generativelanguage.googleapis.com/v1beta/{chosen_model}:generateContent?key={GEMINI_API_KEY}"
            try:
                resp = requests.post(
                    endpoint,
                    json={"contents": [{"parts": [{"text": prompt}]}]},
                    timeout=30,
                )
                resp.raise_for_status()
                data = resp.json()
                return data["candidates"][0]["content"]["parts"][0]["text"].strip()
            except Exception as e:
                print(f"Model {chosen_model} gagal ({e}), mencoba cadangan...")
                time.sleep(2)

        return None
    except Exception as e:
        print(f"Gagal membuat TL;DR AI: {e}")
        return None


def send_to_discord(title, url, content, tldr=None):
    role_mention = "<@&1566792170386755726>"
    header = f"{role_mention}\n## 📢 {title}\n🔗 <{url}>\n\n"
    if tldr:
        header += f"### ✨ TL;DR (Ringkasan)\n{tldr}\n\n---\n\n"

    full_text = header + content

    chunks = []
    current_chunk = ""
    for line in full_text.splitlines(keepends=True):
        if len(current_chunk) + len(line) > 1900:
            chunks.append(current_chunk)
            current_chunk = line
        else:
            current_chunk += line
    if current_chunk:
        chunks.append(current_chunk)

    for chunk in chunks:
        resp = requests.post(WEBHOOK_URL, json={"content": chunk}, timeout=15)
        resp.raise_for_status()
        time.sleep(1)


def main():
    if not WEBHOOK_URL:
        raise ValueError("Environment variable DISCORD_WEBHOOK_URL belum diatur.")

    latest_url = get_latest_patch_url()
    if not latest_url:
        print("Tidak ditemukan link patch di halaman guides.")
        return

    last_sent = ""
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            last_sent = f.read().strip()

    if latest_url == last_sent:
        print(f"Belum ada patch baru. Terakhir dikirim: {last_sent}")
        return

    print(f"Patch baru ditemukan: {latest_url}")
    title, content = extract_changelog(latest_url)
    tldr = generate_tldr(content)
    send_to_discord(title, latest_url, content, tldr)

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        f.write(latest_url)
    print("Berhasil dikirim ke Discord dan state diperbarui.")


if __name__ == "__main__":
    main()
