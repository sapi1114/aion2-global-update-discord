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


def get_latest_patch_url():
    res = requests.get(BASE_URL, headers=HEADERS, timeout=15)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    # Cari semua link yang mengandung pola /guides/patch-YYYY-MM-DD
    patch_links = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if re.search(r"/guides/patch-\d{4}-\d{2}-\d{2}", href):
            patch_links.add(urljoin(BASE_URL, href))

    if not patch_links:
        return None

    # Urutkan secara alfabetis (format YYYY-MM-DD otomatis menempatkan yang terbaru di akhir)
    return sorted(patch_links)[-1]


def extract_changelog(url):
    res = requests.get(url, headers=HEADERS, timeout=15)
    res.raise_for_status()
    soup = BeautifulSoup(res.text, "html.parser")

    title = soup.find("h1").get_text(strip=True) if soup.find("h1") else "Patch Notes Terbaru"

    # Ambil konten utama dari <article> atau <main>
    container = soup.find("article") or soup.find("main") or soup.body

    # Hapus elemen navigasi/script yang tidak perlu
    for tag in container(["script", "style", "nav", "footer"]):
        tag.decompose()

    lines = [line.strip() for line in container.get_text("\n").splitlines() if line.strip()]
    content = "\n".join(lines)
    return title, content


def send_to_discord(title, url, content):
    header = f"## 📢 {title}\n🔗 {url}\n\n"
    full_text = header + content

    # Pecah teks per maksimal 1900 karakter (limit Discord adalah 2000 karakter)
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
        time.sleep(1)  # Jeda 1 detik untuk menghindari rate limit Discord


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
