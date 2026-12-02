import os
import re
import time
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin

BASE_URL = "https://aion2maps.com/guides/"
WEBHOOK_URL = os.environ.get("DISCORD_WEBHOOK_URL")
STATE_FILE = "last_patch.txt"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}


def clean_text(text):
    # Rapikan spasi berlebih dan spasi sebelum tanda baca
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
    res.encoding = "utf-8"  # Fix karakter rusak seperti â€"
    soup = BeautifulSoup(res.text, "html.parser")

    title = clean_text(soup.find("h1").get_text()) if soup.find("h1") else "Patch Notes Terbaru"
    container = soup.find("article") or soup.find("main") or soup.body

    # Hapus elemen yang bikin berantakan (script, nav, angka catatan kaki <sup>)
    for tag in container(["script", "style", "nav", "footer", "sup"]):
        tag.decompose()

    # Hapus badge "Datamine" / "Inference" jika ada di dalam span/button
    for tag in container.find_all(["span", "button", "a"]):
        if tag.get_text(strip=True).lower() in ["datamine", "inference"]:
            tag.decompose()

    output = []

    for elem in container.find_all(["h2", "h3", "p", "ul", "ol", "table"], recursive=True):
        # Hindari duplikasi elemen yang berada di dalam list atau tabel
        if elem.find_parent(["ul", "ol", "table"]):
            continue

        tag_name = elem.name

        if tag_name == "h2":
            text = clean_text(elem.get_text(" "))
            if text.lower() == "sources":
                break  # Berhenti sebelum bagian Sources/referensi
            if text:
                output.append(f"\n### 📌 {text}")

        elif tag_name == "h3":
            text = clean_text(elem.get_text(" "))
            if text:
                output.append(f"\n**{text}**")

        elif tag_name == "p":
            text = clean_text(elem.get_text(" "))
            if text:
                output.append(text)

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
                    output.append(f"> • {' — '.join(cols)}")

    content = "\n".join(output)
    return title, content


def send_to_discord(title, url, content):
    header = f"## 📢 {title}\n🔗 <{url}>\n"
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
    send_to_discord(title, latest_url, content)

    with open(STATE_FILE, "w", encoding="utf-8") as f:
        f.write(latest_url)
    print("Berhasil dikirim ke Discord dan state diperbarui.")


if __name__ == "__main__":
    main()
