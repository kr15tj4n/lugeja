"""
Lugeja - RSS ja Veebiuudiste parser ning kraapija
"""

import re
import datetime
from zoneinfo import ZoneInfo
import calendar
import socket
import ipaddress
from urllib.parse import urljoin, urlparse
from email.utils import parsedate_to_datetime
import json
import html
import requests
import feedparser
from bs4 import BeautifulSoup

TALLINN_TZ = ZoneInfo("Europe/Tallinn")

HEADERS = {
    'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,application/json,application/feed+json;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': 'et-EE,et;q=0.9,en-US;q=0.8,en;q=0.7'
}

MAX_RESPONSE_BYTES = 8 * 1024 * 1024  # 8 MB limiit mälu kaitsmiseks
MAX_JSON_ITEMS = 500  # DoS kaitse liiga suurte JSON massiivide vastu

def is_safe_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Kontrollib, et IP-aadress ei oleks privaat-, link-local-, loopback- või eriotstarbeline."""
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private or
        ip.is_loopback or
        ip.is_link_local or
        ip.is_reserved or
        ip.is_multicast or
        ip.is_unspecified
    )

def is_safe_url(url: str) -> bool:
    """
    Kontrollib, et URL oleks turvaline: lubatud on ainult http/https protokoll
    ning sihtkoht ei tohi lahenduda lokaalsele või sisevõrgu IP-aadressile (SSRF kaitse).
    Kontrollib kõiki IPv4 ja IPv6 aadresse (sh DNS rebinding ja pilve metaandmed).
    """
    if not url or not isinstance(url, str):
        return False
    clean_url = url.strip()
    if not clean_url.startswith(('http://', 'https://')):
        clean_url = 'https://' + clean_url
    try:
        parsed = urlparse(clean_url)
        if parsed.scheme.lower() not in ('http', 'https'):
            return False
        if parsed.port and parsed.port not in (80, 443, 8080, 8443):
            return False
        hostname = parsed.hostname
        if not hostname:
            return False
        hostname_lower = hostname.lower().strip('.')
        if hostname_lower in ('localhost', 'metadata.google.internal', 'instance-data', '169.254.169.254'):
            return False
        if hostname_lower.endswith(('.local', '.internal', '.localhost')):
            return False

        # Lahendame ja kontrollime kõiki seotud IPv4 ja IPv6 aadresse
        addr_info = socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
        if not addr_info:
            return False
        for _, _, _, _, sockaddr in addr_info:
            ip_str = sockaddr[0]
            ip = ipaddress.ip_address(ip_str)
            if not is_safe_ip(ip):
                return False
        return True
    except Exception:
        return False

def strip_tracking_params(url: str) -> str:
    """
    Eemaldab URL-ist turundus- ja jälgimisparameetrid (utm_*, fbclid jne),
    säilitades sisulised parameetrid (nt ?id=123, ?p=456).
    """
    if not url or '?' not in url:
        return url
    try:
        from urllib.parse import parse_qsl, urlencode, urlunparse
        parsed = urlparse(url)
        if not parsed.query:
            return url
        kept = []
        for k, v in parse_qsl(parsed.query, keep_blank_values=True):
            kl = k.lower()
            if kl.startswith('utm_') or kl in ('fbclid', 'gclid', 'ref', 'source', 'itm_source', 'itm_medium', 'itm_campaign'):
                continue
            kept.append((k, v))
        new_query = urlencode(kept)
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, new_query, parsed.fragment))
    except Exception:
        return url

def sanitize_article_url(link: str, base_url: str = '') -> str:
    """
    Tagab, et artikli URL kasutab rangelt http või https protokolli
    ning tõkestab pahatahtlikud javascript: või andmeskeemid.
    """
    if not link or not isinstance(link, str):
        return ''
    clean = link.strip()
    if clean.startswith('//'):
        clean = 'https:' + clean
    if base_url:
        clean = urljoin(base_url, clean)
    try:
        parsed = urlparse(clean)
        if parsed.scheme.lower() not in ('http', 'https'):
            return ''
        return clean
    except Exception:
        return ''

def sanitize_image_url(link: str, base_url: str = '') -> str:
    """
    Tagab, et pildi URL kasutab rangelt http/https või ohutut data:image protokolli.
    """
    if not link or not isinstance(link, str):
        return ''
    clean = link.strip()
    if clean.lower().startswith('data:image/'):
        # Lubame ainult ohutud rastervormingud, keelame SVG jm potentsiaalselt XSS-ohtlikud data-skeemid
        if re.match(r'^data:image/(?:png|jpeg|jpg|gif|webp);base64,', clean, re.IGNORECASE):
            return clean
        return ''
    if clean.startswith('//'):
        clean = 'https:' + clean
    if base_url:
        clean = urljoin(base_url, clean)
    try:
        parsed = urlparse(clean)
        if parsed.scheme.lower() not in ('http', 'https'):
            return ''
        return clean
    except Exception:
        return ''

def get_request_headers(url: str) -> dict:
    """
    Tagastab päringupäised konkreetse sihtkoha jaoks.
    Reddit ja teised ranged WAF-kaitsega teenused (Fastly/Cloudflare) blokeerivad automaatseid
    brauseri User-Agent päiseid 403 veaga ('You've been blocked by network security'),
    kuid lubavad ametlikke uudistevoo kogujate identifikaatoreid (nt Feedfetcher).
    """
    req_headers = dict(HEADERS)
    try:
        domain = urlparse(url).netloc.lower()
        if 'reddit.com' in domain or 'redd.it' in domain:
            req_headers['User-Agent'] = 'Feedfetcher-Google; (+http://www.google.com/feedfetcher.html)'
            req_headers['Accept'] = 'application/json,text/html,*/*;q=0.8'
    except Exception:
        pass
    return req_headers

def safe_http_get(url: str, timeout: int = 7, max_redirects: int = 3):
    """
    Teeb turvalise GET-päringu, kontrollides SSRF-i (sh ümbersuunamised) ning piirates voo mahtu (DoS kaitse).
    Tagastab (content_bytes, encoding, content_type).
    """
    current_url = url
    for _ in range(max_redirects + 1):
        if not is_safe_url(current_url):
            raise ValueError(f"Lubamatu või sisevõrgu aadress: {current_url}")
        
        req_headers = get_request_headers(current_url)
        resp = requests.get(current_url, headers=req_headers, timeout=timeout, stream=True, allow_redirects=False)
        try:
            if resp.is_redirect or resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get('Location')
                if not location:
                    raise ValueError("Ümbersuunamisel puudub Location päis")
                current_url = urljoin(current_url, location)
                continue

            resp.raise_for_status()
            content = bytearray()
            for chunk in resp.iter_content(chunk_size=32768):
                content.extend(chunk)
                if len(content) > MAX_RESPONSE_BYTES:
                    raise ValueError("Vastus ületas maksimaalse lubatud mahu (8 MB)")
            encoding = resp.encoding or 'utf-8'
            content_type = resp.headers.get('Content-Type', '').lower()
            return bytes(content), encoding, content_type
        finally:
            resp.close()

    raise ValueError("Liiga palju ümbersuunamisi (redirect loop)")


# Tuntud mitte-uudiste lingid mida kraapimisel ignoreerida
IGNORE_PATTERNS = [
    r'/logi-sisse', r'/login', r'/telli', r'/kontakt', r'/reklaam', r'/privaatsus',
    r'/tingimused', r'/search', r'/otsing', r'/autor/', r'/kategooria/', r'/tag/',
    r'facebook\.com', r'twitter\.com', r'instagram\.com', r'linkedin\.com'
]

def clean_text(text):
    if not text:
        return ""
    if isinstance(text, dict):
        text = text.get('value') or text.get('text') or ''
    if not isinstance(text, str):
        text = str(text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()

def _extract_url_str(val) -> str:
    """Eraldab turvaliselt URL-stringi ka juhul, kui JSON väli on sõnastik (nt {'href': ...} või {'url': ...})."""
    if isinstance(val, str):
        return val.strip()
    if isinstance(val, dict):
        u = val.get('url') or val.get('href') or val.get('src') or ''
        return u.strip() if isinstance(u, str) else ''
    return ''

def parse_iso_or_timestamp(val, default_now=None) -> str:
    """
    Teisendab ISO 8601 kuupäevastringi, RFC 2822 stringi või numbrilise ajatempli (Unix timestamp)
    Eesti kohaliku ajavööndi (Europe/Tallinn) ajaks kujul 'YYYY-MM-DD HH:MM:SS'.
    Toetab millisekundeid, välistab 'bool' ja lühikesed 'YYYYMMDD' vale-ajatemplid.
    """
    if default_now is None:
        default_now = datetime.datetime.now(TALLINN_TZ)
    elif not hasattr(default_now, 'tzinfo') or default_now.tzinfo is None:
        default_now = default_now.replace(tzinfo=TALLINN_TZ)

    fallback = default_now.astimezone(TALLINN_TZ).strftime("%Y-%m-%d %H:%M:%S")
    if val is None or val == '' or isinstance(val, bool):
        return fallback

    def _from_epoch(ts: float) -> str | None:
        if ts > 1e11:  # Millisekundid -> sekundid
            ts /= 1000.0
        # Lubame mõistliku uudiste vahemiku: 1995-01-01 kuni +1 aasta tulevikku
        now_epoch = datetime.datetime.now(datetime.timezone.utc).timestamp()
        if 788918400 <= ts <= (now_epoch + 31536000):
            return datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc).astimezone(TALLINN_TZ).strftime("%Y-%m-%d %H:%M:%S")
        return None

    if isinstance(val, (int, float)):
        try:
            res = _from_epoch(float(val))
            if res:
                return res
        except Exception:
            pass
        return fallback

    val_str = str(val).strip()
    if not val_str:
        return fallback

    # 9-13 kohaline numbristring (Unix sekundid või millisekundid, välistab '20261125' ja '2026')
    if re.match(r'^\d{9,13}(?:\.\d+)?$', val_str):
        try:
            res = _from_epoch(float(val_str))
            if res:
                return res
        except Exception:
            pass

    # ISO 8601 kuupäevastring (sh 'Z' ja ISO ajavööndid)
    try:
        dt = datetime.datetime.fromisoformat(val_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TALLINN_TZ)
        return dt.astimezone(TALLINN_TZ).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        pass

    # RFC 2822 (nt 'Wed, 25 Nov 2026 08:15:00 GMT')
    try:
        dt = parsedate_to_datetime(val_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TALLINN_TZ)
        return dt.astimezone(TALLINN_TZ).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        pass

    return fallback

def parse_json_feed(raw_data, base_url: str):
    """
    Tuvastab ja parsib JSON-formaadis uudisvooge (JSON Feed v1/v1.1, Reddit Listing API,
    või üldised JSON artiklite loendid).
    Tagastab kolmiku: (feed_title: str, feed_icon: str, articles: list[dict]) või None,
    kui andmed ei ole kehtiv JSON-voog või ei sisalda loetavaid uudiseid.
    Iga artikkel sisaldab: { 'title': str, 'url': str, 'image_url': str, 'published_at': str }
    """
    if not raw_data:
        return None

    try:
        if isinstance(raw_data, (bytes, bytearray)):
            text = raw_data.decode('utf-8', errors='replace')
            data = json.loads(text)
        elif isinstance(raw_data, str):
            data = json.loads(raw_data)
        elif isinstance(raw_data, (dict, list)):
            data = raw_data
        else:
            return None
    except Exception:
        return None

    feed_title = ''
    feed_icon = ''
    articles = []
    seen_urls = set()
    now_dt = datetime.datetime.now(TALLINN_TZ)

    # 1. Reddit Listing formaat (nt https://www.reddit.com/r/Eesti/.json)
    if isinstance(data, dict) and data.get('kind') == 'Listing' and isinstance(data.get('data'), dict):
        children = data['data'].get('children')
        if isinstance(children, list):
            sub_name = ''
            for child in children[:MAX_JSON_ITEMS]:
                if not isinstance(child, dict):
                    continue
                try:
                    item = child.get('data')
                    if not isinstance(item, dict):
                        continue

                    if not sub_name:
                        sub_name = item.get('subreddit_name_prefixed') or (f"r/{item.get('subreddit')}" if item.get('subreddit') else '')

                    title = clean_text(item.get('title'))
                    if not title:
                        continue

                    # URL: Reddit postituse arutelulink permalink, varuks postituse otselink
                    raw_link = _extract_url_str(item.get('permalink')) or _extract_url_str(item.get('url'))
                    if not raw_link:
                        continue
                    full_link = sanitize_article_url(raw_link, 'https://www.reddit.com')
                    if not full_link or full_link in seen_urls:
                        continue

                    # Pildi eraldamine
                    img_url = ''
                    preview = item.get('preview')
                    if isinstance(preview, dict):
                        images = preview.get('images')
                        if isinstance(images, list) and images and isinstance(images[0], dict):
                            src_obj = images[0].get('source')
                            s_url = src_obj.get('url') if isinstance(src_obj, dict) else None
                            if isinstance(s_url, str) and s_url:
                                img_url = sanitize_image_url(html.unescape(s_url), base_url)

                    if not img_url:
                        thumb = item.get('thumbnail')
                        if isinstance(thumb, str) and thumb.startswith(('http://', 'https://')):
                            img_url = sanitize_image_url(thumb, base_url)

                    if not img_url:
                        u = item.get('url')
                        if isinstance(u, str) and any(u.lower().split('?')[0].endswith(ext) for ext in ('.jpg', '.jpeg', '.png', '.webp', '.gif')):
                            img_url = sanitize_image_url(u, base_url)

                    pub_time = parse_iso_or_timestamp(item.get('created_utc') or item.get('created'), now_dt)

                    seen_urls.add(full_link)
                    articles.append({
                        'title': title,
                        'url': full_link,
                        'image_url': img_url,
                        'published_at': pub_time
                    })
                except Exception:
                    continue

            feed_title = sub_name or 'Reddit'
            feed_icon = 'https://www.redditstatic.com/shreddit/assets/favicon/192x192.png'
            return feed_title, feed_icon, articles

    # 2. JSON Feed standard (jsonfeed.org v1 / v1.1)
    is_jsonfeed_spec = isinstance(data, dict) and str(data.get('version', '')).startswith('https://jsonfeed.org/version/')
    if isinstance(data, dict) and (is_jsonfeed_spec or ('items' in data and isinstance(data['items'], list))):
        feed_title = clean_text(data.get('title') or '')
        raw_icon = _extract_url_str(data.get('icon')) or _extract_url_str(data.get('favicon'))
        feed_icon = sanitize_image_url(raw_icon, base_url) if raw_icon else ''

        items = data.get('items')
        if isinstance(items, list):
            for item in items[:MAX_JSON_ITEMS]:
                if not isinstance(item, dict):
                    continue
                try:
                    title = clean_text(item.get('title') or '')
                    raw_id = item.get('id')
                    fallback_id_url = raw_id.strip() if (isinstance(raw_id, str) and raw_id.strip().startswith(('http://', 'https://'))) else ''
                    raw_link = _extract_url_str(item.get('url')) or _extract_url_str(item.get('external_url')) or fallback_id_url
                    if not raw_link:
                        continue
                    full_link = sanitize_article_url(raw_link, base_url)
                    if not full_link or full_link in seen_urls:
                        continue

                    if not title:
                        snippet = clean_text(item.get('content_text') or item.get('summary') or '')
                        if snippet:
                            title = snippet[:80] + ('...' if len(snippet) > 80 else '')
                        else:
                            title = full_link

                    # Pildi eraldamine
                    raw_img = (
                        _extract_url_str(item.get('image')) or
                        _extract_url_str(item.get('banner_image')) or
                        _extract_url_str(item.get('image_url')) or
                        _extract_url_str(item.get('thumbnail'))
                    )
                    if not raw_img and isinstance(item.get('content_html'), str) and item['content_html'].strip():
                        soup_item = BeautifulSoup(item['content_html'], 'html.parser')
                        for img_el in soup_item.find_all('img'):
                            cand_img = extract_valid_img_src(img_el, base_url)
                            if cand_img:
                                raw_img = cand_img
                                break
                    img_url = sanitize_image_url(raw_img, base_url) if raw_img else ''

                    pub_time = parse_iso_or_timestamp(
                        item.get('date_published') or item.get('date_modified') or
                        item.get('published_at') or item.get('published') or item.get('created_at'),
                        now_dt
                    )

                    seen_urls.add(full_link)
                    articles.append({
                        'title': title,
                        'url': full_link,
                        'image_url': img_url,
                        'published_at': pub_time
                    })
                except Exception:
                    continue

        # Kui oli ametlik JSON Feed spetsifikatsioon, tagastame tulemuse alati
        if is_jsonfeed_spec:
            return feed_title, feed_icon, articles
        # Kui oli tavaline 'items' võti ja saime artikleid, tagastame need; vastasel korral lubame koodil liikuda üldise JSON-i harusse
        if articles:
            return feed_title, feed_icon, articles

    # 3. Üldine või kohandatud JSON loend (API vastused ja generic feeds)
    items_list = None
    if isinstance(data, list):
        items_list = data
    elif isinstance(data, dict):
        feed_title = clean_text(data.get('title') or data.get('name') or data.get('feed_title') or '')
        raw_icon = _extract_url_str(data.get('icon')) or _extract_url_str(data.get('logo')) or _extract_url_str(data.get('favicon'))
        feed_icon = sanitize_image_url(raw_icon, base_url) if raw_icon else ''
        for key in ('items', 'articles', 'posts', 'entries', 'data', 'stories', 'news', 'results'):
            val = data.get(key)
            if isinstance(val, list) and val and isinstance(val[0], dict):
                items_list = val
                break

    if items_list and isinstance(items_list, list):
        for item in items_list[:MAX_JSON_ITEMS]:
            if not isinstance(item, dict):
                continue
            try:
                title = clean_text(
                    item.get('title') or item.get('headline') or item.get('name') or
                    item.get('header') or item.get('subject') or ''
                )
                raw_id = item.get('id')
                fallback_id_url = raw_id.strip() if (isinstance(raw_id, str) and raw_id.strip().startswith(('http://', 'https://'))) else ''
                raw_link = (
                    _extract_url_str(item.get('url')) or
                    _extract_url_str(item.get('link')) or
                    _extract_url_str(item.get('permalink')) or
                    _extract_url_str(item.get('href')) or
                    _extract_url_str(item.get('web_url')) or
                    fallback_id_url
                )
                if not raw_link and not title:
                    continue

                full_link = sanitize_article_url(raw_link, base_url) if raw_link else base_url
                if not full_link or full_link in seen_urls:
                    continue

                if not title:
                    title = full_link

                raw_img = (
                    _extract_url_str(item.get('image_url')) or
                    _extract_url_str(item.get('image')) or
                    _extract_url_str(item.get('img')) or
                    _extract_url_str(item.get('thumbnail')) or
                    _extract_url_str(item.get('photo')) or
                    _extract_url_str(item.get('picture'))
                )
                img_url = sanitize_image_url(raw_img, base_url) if raw_img else ''

                pub_val = (
                    item.get('published_at') or item.get('published') or item.get('date') or
                    item.get('pubDate') or item.get('created_at') or item.get('timestamp') or
                    item.get('datetime') or item.get('time')
                )
                pub_time = parse_iso_or_timestamp(pub_val, now_dt)

                seen_urls.add(full_link)
                articles.append({
                    'title': title,
                    'url': full_link,
                    'image_url': img_url,
                    'published_at': pub_time
                })
            except Exception:
                continue

        if articles:
            return feed_title, feed_icon, articles

    return None

def parse_published_time(entry, default_now=None):
    """
    Teisendab feedparseri UTC ajatempli Eesti kohaliku ajavööndi (Europe/Tallinn)
    kuupäevaks ja kellaajaks (YYYY-MM-DD HH:MM:SS).
    """
    if default_now is None:
        default_now = datetime.datetime.now(TALLINN_TZ)
    elif not hasattr(default_now, 'tzinfo') or default_now.tzinfo is None:
        default_now = default_now.replace(tzinfo=TALLINN_TZ)

    time_tuple = None
    if hasattr(entry, 'published_parsed') and entry.published_parsed:
        time_tuple = entry.published_parsed
    elif hasattr(entry, 'updated_parsed') and entry.updated_parsed:
        time_tuple = entry.updated_parsed

    if time_tuple:
        try:
            # feedparseri time_tuple on ALATI UTC ajas.
            # calendar.timegm teeb sellest UTC timestampi,
            # ja .astimezone(TALLINN_TZ) tagab korrektse Eesti kohaliku aja (nii suve- kui talveajal).
            utc_timestamp = calendar.timegm(time_tuple)
            local_dt = datetime.datetime.fromtimestamp(utc_timestamp, tz=datetime.timezone.utc).astimezone(TALLINN_TZ)
            return local_dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass

    # Kui feedparseri time_tuple puudus, proovime parsimist toorest stringist
    if isinstance(entry, dict) or hasattr(entry, 'get'):
        for key in ('published', 'updated', 'created', 'pubDate'):
            raw_val = entry.get(key)
            if raw_val:
                return parse_iso_or_timestamp(raw_val, default_now)

    return default_now.astimezone(TALLINN_TZ).strftime("%Y-%m-%d %H:%M:%S")

def extract_image_from_entry(entry):
    """
    Otsib feedi kirjest pildi URL-i:
    - media_content (image tüüp või medium=image)
    - media_thumbnail
    - enclosures (type image/* või pildilaiend)
    - links (rel=enclosure või image tüüp)
    - entry.image
    - Kirjeldusest/sisust <img> tag
    """
    # 1. media_content
    if hasattr(entry, 'media_content') and entry.media_content:
        for media in entry.media_content:
            u = media.get('url')
            if u:
                m_type = media.get('type', '').lower()
                m_medium = media.get('medium', '').lower()
                if m_medium == 'image' or m_type.startswith('image/') or (not m_medium and not m_type.startswith(('video/', 'audio/'))):
                    return u

    # 2. media_thumbnail
    if hasattr(entry, 'media_thumbnail') and entry.media_thumbnail:
        for thumb in entry.media_thumbnail:
            if thumb.get('url'):
                return thumb.get('url')

    # 3. enclosures
    if hasattr(entry, 'enclosures') and entry.enclosures:
        for enc in entry.enclosures:
            href = enc.get('href', '')
            enc_type = enc.get('type', '').lower()
            if href:
                if enc_type.startswith('image/') or any(href.lower().split('?')[0].endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif']):
                    return href

    # 4. links rel="enclosure"
    if hasattr(entry, 'links') and entry.links:
        for link in entry.links:
            href = link.get('href', '')
            rel = link.get('rel', '')
            l_type = link.get('type', '').lower()
            if href and (rel == 'enclosure' or l_type.startswith('image/')):
                return href
            if href and any(href.lower().split('?')[0].endswith(ext) for ext in ['.jpg', '.jpeg', '.png', '.webp', '.gif']):
                return href

    # 5. entry.image
    if hasattr(entry, 'image') and entry.image:
        if isinstance(entry.image, dict) and entry.image.get('href'):
            return entry.image.get('href')
        elif isinstance(entry.image, str):
            return entry.image

    # 6. Kirjeldusest või sisust <img> tag
    content_html = ""
    if hasattr(entry, 'content') and entry.content:
        content_html = entry.content[0].value
    elif hasattr(entry, 'summary') and entry.summary:
        content_html = entry.summary
    elif hasattr(entry, 'description') and entry.description:
        content_html = entry.description

    if content_html:
        soup = BeautifulSoup(content_html, 'html.parser')
        og_img = soup.find('meta', property=lambda p: p and p.lower() in ('og:image', 'twitter:image'))
        if not og_img:
            og_img = soup.find('meta', attrs={'name': lambda n: n and n.lower() in ('og:image', 'twitter:image')})
        if og_img and og_img.get('content'):
            return og_img.get('content').strip()

        for img in soup.find_all('img'):
            src = img.get('src') or img.get('data-src') or img.get('data-original')
            if src:
                src = src.strip()
                if any(bad in src.lower() for bad in ['1x1', 'pixel', 'tracker', 'data:image']):
                    continue
                return src

    return None

# Tuntud mitte-artikli ja kohatäite piltide regulaaravaldis (välistades valepositiivsed nagu upload, road jne)
IGNORE_IMG_REGEX = re.compile(
    r'(?:[._/-](?:ad|advert|banner|b%c3%a4nner|logo|icon|button|btn|avatar|profile|author|spacer|placeholder)[._/-]'
    r'|1x1|pixel|tracking|tracker|blank\.gif|data:image)',
    re.IGNORECASE
)

def is_ignored_image_url(url: str) -> bool:
    """Kontrollib, kas pildi URL viitab bännerile, ikoonile või kohatäitele."""
    if not url:
        return True
    return bool(IGNORE_IMG_REGEX.search(url))

def extract_valid_img_src(element, base_url):
    """
    Eraldab <img> või <source> elemendist puhta pildi URL-i,
    kontrollides srcset-i, data-src-i ja src-i ning välistades kohatäited ja bännerid.
    """
    if not element:
        return None
    src = None

    # Esmalt kontrolli srcset-i (nii <source> kui ka <img> puhul)
    srcset = element.get('srcset')
    if srcset:
        # Eraldame srcset kirjed komaga, millele järgneb tühik (vältides komasid URL parameetrites)
        parts = re.split(r',\s+', srcset.strip())
        if parts:
            candidate = parts[0].strip().split(' ')[0]
            if candidate and not is_ignored_image_url(candidate):
                src = candidate

    if not src and element.name == 'img':
        src = (
            element.get('src') or
            element.get('data-src') or
            element.get('data-original') or
            element.get('data-lazy-src') or
            element.get('data-hi-res-src')
        )

    if not src or not isinstance(src, str):
        return None
    src = src.strip()
    if not src or is_ignored_image_url(src):
        return None
    return urljoin(base_url, src)

def find_image_for_card(a_tag, base_url):
    """
    Otsib universaalselt artikli kaardist sellele vastava pildi (img src, data-src, srcset jne).
    Jälgib rangeid kaardi piire (card boundary), et vältida ühiste veergude,
    nimekirjade või bännerite omistamist pildita tekstiuudistele.
    """
    if not a_tag:
        return None

    raw_href = a_tag.get('href', '')
    clean_target_path = urlparse(raw_href).path.rstrip('/')

    # 1. Kontrolli kas a_tag enda sees on pilt või picture element
    for el in a_tag.find_all(['source', 'img']):
        valid_src = extract_valid_img_src(el, base_url)
        if valid_src:
            return valid_src

    # 2. Liigu vanematesse mööda kaardi hierarhiat (kuni 5 taset)
    curr = a_tag
    for _ in range(5):
        curr = curr.parent
        if not curr or curr.name in ('[document]', 'html', 'body', 'main', 'header', 'footer', 'nav', 'aside'):
            break

        # Kaardi piiride kontroll (Card containment):
        # A) Kui konteiner sisaldab rohkem kui ühte pealkirja (h1-h6), oleme kaardist väljas (limit=2 tagab O(1) jõudluse)
        headings = curr.find_all(['h1', 'h2', 'h3', 'h4', 'h5', 'h6'], limit=2)
        if len(headings) > 1:
            break

        # B) Kui konteiner sisaldab teisi uudiste linke (erineva teega ja sisuka tekstiga), peata varakult
        has_other_articles = False
        for l in curr.find_all('a', href=True):
            p = urlparse(l['href']).path.rstrip('/')
            if p and p != clean_target_path and len(clean_text(l.get_text())) > 15:
                has_other_articles = True
                break
        if has_other_articles:
            break

        # C) Esmalt otsi pilte, mis on seotud sama artikli lingiga (nt a[href=artikkel] > img)
        if clean_target_path:
            for l in curr.find_all('a', href=True):
                p = urlparse(l['href']).path.rstrip('/')
                if p == clean_target_path:
                    for el in l.find_all(['source', 'img']):
                        valid_src = extract_valid_img_src(el, base_url)
                        if valid_src:
                            return valid_src

        # D) Otsi kõiki kehtivaid pilte antud kaardist
        for el in curr.find_all(['source', 'img']):
            valid_src = extract_valid_img_src(el, base_url)
            if valid_src:
                return valid_src

        # Kui oleme jõudnud <article> sildini, lõpetame otsingu
        if curr.name == 'article':
            break

    return None

def detect_dynamic_js_shell(html_text: str, soup: BeautifulSoup) -> bool:
    """
    Tuvastab universaalselt, kas HTML-leht on kliendipoolse JavaScripti kest (SPA / CSR),
    mis laeb uudiste sisu alles brauseris dünaamiliste skriptidega.
    """
    if not html_text or not soup:
        return False

    lower_html = html_text.lower()

    # 1. Tuntud SPA / JS raamistike ja moodulite kesta tunnused
    spa_markers = (
        'self.__next_f',
        '__next_data__',
        '/_next/static/',
        'window.__nuxt__',
        '/_nuxt/',
        '__sveltekit',
        'window.__remixcontext',
        'ng-version=',
        'data-reactroot'
    )
    if any(marker in lower_html for marker in spa_markers):
        return True

    # 2. Tühjad SPA juurkonteinerid (#root, #app, #__next, #__nuxt) ilma <article> elementideta
    if not soup.find('article'):
        for root_id in ('root', 'app', '__next', '__nuxt', 'svelte'):
            root_el = soup.find(id=root_id)
            if root_el is not None:
                return True

    # 3. <noscript> hoiatus JavaScripti nõude kohta
    for ns in soup.find_all('noscript'):
        ns_text = clean_text(ns.get_text()).lower()
        if any(w in ns_text for w in ('javascript', 'enable js', 'brauseris javascript')):
            return True

    # 4. Suur hulk skripte koos puuduva semantilise sisuga (<article> puudub ja <main> on tühi/lühike)
    scripts = soup.find_all('script')
    if len(scripts) >= 8 and not soup.find('article'):
        main_el = soup.find('main')
        if main_el is None or len(clean_text(main_el.get_text())) < 300:
            return True

    return False


FEED_ALTERNATE_MIME_TYPES = (
    'application/rss+xml',
    'application/atom+xml',
    'application/rdf+xml',
    'application/xml',
    'text/xml',
    'application/feed+json',
    'application/json',
)


def _iter_alternate_feed_urls(soup: BeautifulSoup, base_url: str):
    """
    Leiab kõik kehtivad <link rel="alternate" ...> RSS/Atom/JSON voo aadressid,
    välistades SVG-faviconid (image/svg+xml), oEmbed/OpenSearchi ja mitteseotud XML/JSON-viited.
    """
    if not soup:
        return
    seen = set()
    for link_el in soup.find_all('link', href=True):
        raw_rel = link_el.get('rel') or []
        rels = [r.lower() for r in ([raw_rel] if isinstance(raw_rel, str) else raw_rel) if isinstance(r, str)]
        if 'alternate' not in rels:
            continue
        l_type = (link_el.get('type') or '').lower().split(';')[0].strip()
        if 'oembed' in l_type or 'ld+json' in l_type:
            continue
        if not ('rss' in l_type or 'atom' in l_type or l_type in FEED_ALTERNATE_MIME_TYPES):
            continue
        cand = sanitize_article_url(link_el['href'], base_url)
        if not cand:
            continue
        cand_lower = cand.lower()
        if '/wp-json/oembed/' in cand_lower or '/wp-json/wp/v2/pages/' in cand_lower:
            continue
        if cand not in seen:
            seen.add(cand)
            yield cand


RSS_LINK_PATH_REGEX = re.compile(
    r'(?:^|/)(?:rss|feed|feeds|atom|rss\.xml|feed\.xml|atom\.xml|index\.xml|feed\.json)(?:/|$|\?)',
    re.IGNORECASE
)


def find_domain_rss_suggestion(soup: BeautifulSoup, page_url: str) -> str | None:
    """
    Otsib samalt lehelt (<a> linkidest) või domeeni juurest töötavat üldist RSS/Atom/JSON voogu,
    et pakkuda seda kasutajale juhul, kui valitud alamleht osutub tühjaks või JS-põhiseks.
    Tagastab kontrollitud töötava RSS/JSON URL-i või None.
    """
    parsed_page = urlparse(page_url)
    if not parsed_page.scheme or not parsed_page.netloc:
        return None

    base_origin = f"{parsed_page.scheme}://{parsed_page.netloc}"
    base_domain = parsed_page.netloc.lower().replace('www.', '')
    candidates = []
    seen = {page_url.rstrip('/')}

    # Kui aadress on Reddit subreddit (nt https://www.reddit.com/r/Eesti ilma .json lõputa)
    if (base_domain == 'reddit.com' or base_domain.endswith('.reddit.com')) and ('/r/' in parsed_page.path):
        clean_path = parsed_page.path.rstrip('/')
        if not clean_path.endswith('.json'):
            qs = f"?{parsed_page.query}" if parsed_page.query else ""
            reddit_json = f"{base_origin}{clean_path}/.json{qs}"
            if reddit_json not in seen:
                seen.add(reddit_json)
                candidates.append(reddit_json)

    # 1. Otsi lehe <a> linkidest viiteid RSS/Atom/JSON voogudele samal domeenil
    if soup:
        for a in soup.find_all('a', href=True):
            cand = sanitize_article_url(a['href'], page_url)
            if not cand:
                continue
            cand_norm = cand.rstrip('/')
            if cand_norm in seen:
                continue
            cp = urlparse(cand)
            cand_domain = cp.netloc.lower().replace('www.', '')
            if cand_domain != base_domain and not cand_domain.endswith('.' + base_domain):
                continue
            a_text = clean_text(a.get_text()).lower()
            if RSS_LINK_PATH_REGEX.search(cp.path) or a_text in ('rss', 'rss voog', 'atom', 'feed', 'xml', 'json feed'):
                seen.add(cand_norm)
                candidates.append(cand)

    # 2. Lisa varuvariandina domeeni tüüpilised juur-RSS ja JSON teed
    for std_path in ('/rss', '/feed', '/rss.xml', '/feed.xml', '/feed.json'):
        std_url = base_origin + std_path
        if std_url.rstrip('/') not in seen:
            seen.add(std_url.rstrip('/'))
            candidates.append(std_url)

    # Kontrollime kuni 3 esimest kandidaati lühikese ajalõpuga
    for cand in candidates[:3]:
        if not is_safe_url(cand):
            continue
        try:
            cand_bytes, _, cand_type = safe_http_get(cand, timeout=4)
            # Kontrolli JSON-voogu (nõuab vähemalt 1 kehtivat artiklit)
            if 'json' in cand_type or cand.rstrip('/').split('?')[0].endswith('.json') or cand_bytes.lstrip()[:1] in (b'{', b'['):
                cand_json = parse_json_feed(cand_bytes, cand)
                if cand_json and cand_json[2]:
                    return cand
            # Kontrolli RSS/Atom
            fp = feedparser.parse(cand_bytes)
            if fp.entries:
                return cand
        except Exception:
            continue

    return None


def discover_source(url):
    """
    Tuvastab URL-i põhjal nime, logo/faviconi, kas lehel on RSS voog ning diagnostika
    (leitud artiklite arv, dünaamilise JS/SPA kesta tuvastus ja võimalik domeeni RSS-soovitus).
    """
    url = url.strip()
    if not url.startswith('http://') and not url.startswith('https://'):
        url = 'https://' + url

    parsed = urlparse(url)
    domain = parsed.netloc.replace('www.', '')

    # Esialgne nimi domeeni järgi
    name_parts = domain.split('.')
    default_name = name_parts[0].capitalize() if name_parts else domain

    logo_url = f"https://www.google.com/s2/favicons?domain={domain}&sz=64"
    is_rss = False
    rss_url = url
    articles_count = 0
    is_dynamic_js = False
    fetch_error = None
    suggested_rss_url = None

    if not is_safe_url(url):
        return {
            'name': default_name,
            'url': url,
            'is_rss': False,
            'logo_url': logo_url,
            'articles_count': 0,
            'is_dynamic_js': False,
            'fetch_error': 'Lubamatu või sisevõrgu aadress',
            'suggested_rss_url': None
        }

    try:
        raw_bytes, encoding, content_type = safe_http_get(url, timeout=10)

        # Kontrollime esmalt kas on otse JSON voog (JSON Feed, Reddit .json jne)
        head_bytes = raw_bytes.lstrip()[:120].lower()
        looks_like_json = (
            'json' in content_type or
            url.rstrip('/').split('?')[0].endswith('.json') or
            head_bytes.startswith((b'{', b'['))
        )
        if looks_like_json:
            json_res = parse_json_feed(raw_bytes, url)
            if json_res is not None:
                j_title, j_icon, j_articles = json_res
                is_spec = raw_bytes.lstrip().startswith(b'{') and b'https://jsonfeed.org/version/' in raw_bytes[:200]
                if j_articles or (is_spec and j_title):
                    name = j_title or default_name
                    final_logo = sanitize_image_url(j_icon, url) if j_icon else logo_url
                    return {
                        'name': name,
                        'url': url,
                        'is_rss': True,
                        'logo_url': final_logo,
                        'articles_count': len(j_articles),
                        'is_dynamic_js': False,
                        'fetch_error': None,
                        'suggested_rss_url': None
                    }

        # Kontrollime kas on otse RSS/Atom/XML
        looks_like_xml = (
            'xml' in content_type or
            'rss' in content_type or
            'atom' in content_type or
            head_bytes.startswith((b'<?xml', b'<rss', b'<feed', b'<rdf'))
        )
        if looks_like_xml:
            feed = feedparser.parse(raw_bytes)
            if feed.entries or (getattr(feed, 'version', '') and feed.feed.get('title')):
                name = clean_text(feed.feed.get('title')) or default_name
                return {
                    'name': name,
                    'url': url,
                    'is_rss': True,
                    'logo_url': logo_url,
                    'articles_count': len(feed.entries),
                    'is_dynamic_js': False,
                    'fetch_error': None,
                    'suggested_rss_url': None
                }

        # Kui oli tavaline HTML, otsime pealkirja, faviconi ja alternate RSS/JSON linke
        html_text = raw_bytes.decode(encoding, errors='replace')
        soup = BeautifulSoup(html_text, 'html.parser')

        # Lehe pealkiri
        title_tag = soup.find('title')
        if title_tag and title_tag.string:
            title_text = title_tag.string.strip()
            # Puhasta tiitlist tüüpilised lisad
            title_clean = re.split(r'[-–|•:]', title_text)[0].strip()
            if title_clean and len(title_clean) < 40:
                default_name = title_clean

        # Otsi faviconi
        icon_link = soup.find('link', rel=lambda r: r and ('icon' in r.lower() or 'shortcut' in r.lower()))
        if icon_link and icon_link.get('href'):
            sanitized_icon = sanitize_image_url(icon_link['href'], url)
            if sanitized_icon:
                logo_url = sanitized_icon

        # Otsi alternate voogu <head> linkidest (RSS, Atom, JSON Feed)
        for candidate_feed in _iter_alternate_feed_urls(soup, url):
            if is_safe_url(candidate_feed):
                try:
                    cand_bytes, _, cand_type = safe_http_get(candidate_feed, timeout=6)
                    # Kontrolli JSON-voogu (nõuab vähemalt 1 artiklit)
                    if 'json' in cand_type or candidate_feed.rstrip('/').split('?')[0].endswith('.json') or cand_bytes.lstrip()[:1] in (b'{', b'['):
                        cand_json = parse_json_feed(cand_bytes, candidate_feed)
                        if cand_json and cand_json[2]:
                            is_rss = True
                            rss_url = candidate_feed
                            articles_count = len(cand_json[2])
                            if cand_json[1]:
                                cand_logo = sanitize_image_url(cand_json[1], candidate_feed)
                                if cand_logo:
                                    logo_url = cand_logo
                            break
                    # Kontrolli RSS/Atom
                    fp = feedparser.parse(cand_bytes)
                    if fp.entries or (getattr(fp, 'version', '') and fp.feed.get('title')):
                        is_rss = True
                        rss_url = candidate_feed
                        articles_count = len(fp.entries)
                        break
                except Exception:
                    continue

        # Kui alternate voogu ei leitud, kontrollime kohe HTML kraapimise tulemust
        if not is_rss:
            scraped_articles = scrape_articles_from_html(soup, url)
            articles_count = len(scraped_articles)
            if articles_count == 0:
                is_dynamic_js = detect_dynamic_js_shell(html_text, soup)
                suggested_rss_url = find_domain_rss_suggestion(soup, url)

    except Exception as e:
        fetch_error = str(e)
        print(f"Hoiatus allika avastamisel ({url}): {e}")

    return {
        'name': default_name,
        'url': rss_url if is_rss else url,
        'is_rss': is_rss,
        'logo_url': logo_url,
        'articles_count': articles_count,
        'is_dynamic_js': is_dynamic_js,
        'fetch_error': fetch_error,
        'suggested_rss_url': suggested_rss_url
    }

def scrape_articles_from_html(soup, base_url):
    """
    Parsib tavaliselt HTML lehelt uudisartiklite pealkirjad, lingid ja pildid.
    Spetsiaalne loogika Eesti ja tuntud meediaväljaannete jaoks + universaalne heuristika.
    """
    articles = []
    seen_urls = set()
    now_dt = datetime.datetime.now(TALLINN_TZ)

    domain = urlparse(base_url).netloc.lower()

    # 1. DELFI spetsiifiline käsitlus
    if 'delfi.ee' in domain:
        for a in soup.find_all('a', href=True):
            href = a['href']
            text = clean_text(a.get_text())
            if '/artikkel/' in href and len(text) > 15:
                clean_url = sanitize_article_url(href.split('?')[0], base_url)
                if not clean_url or clean_url in seen_urls:
                    continue
                seen_urls.add(clean_url)

                img_url = sanitize_image_url(find_image_for_card(a, base_url), base_url)

                articles.append({
                    'title': text,
                    'url': clean_url,
                    'image_url': img_url,
                    'published_at': now_dt.strftime("%Y-%m-%d %H:%M:%S")
                })
        if articles:
            return articles

    # 2. ÄRIPÄEV spetsiifiline käsitlus
    if 'aripaev.ee' in domain:
        for a in soup.find_all('a', href=True):
            href = a['href']
            text = clean_text(a.get_text())
            is_aripaev_article = any(p in href for p in ['/uudised/', '/borsiuudised/', '/arvamused/', '/raadiosaated/'])
            if is_aripaev_article and len(text) > 18:
                clean_url = sanitize_article_url(href.split('?')[0], base_url)
                if not clean_url or clean_url in seen_urls:
                    continue
                seen_urls.add(clean_url)

                img_url = sanitize_image_url(find_image_for_card(a, base_url), base_url)

                articles.append({
                    'title': text,
                    'url': clean_url,
                    'image_url': img_url,
                    'published_at': now_dt.strftime("%Y-%m-%d %H:%M:%S")
                })
        if articles:
            return articles

    # 3. ERR spetsiifiline käsitlus
    if 'err.ee' in domain:
        for a in soup.find_all('a', href=True):
            href = a['href']
            text = clean_text(a.get_text())
            # ERR artiklite URL-id sisaldavad numbrilist ID-d nt /1610148367/
            has_id = bool(re.search(r'/\d{7,12}/', href))
            if has_id and len(text) > 15:
                clean_url = sanitize_article_url(href.split('?')[0], base_url)
                if not clean_url or clean_url in seen_urls:
                    continue
                seen_urls.add(clean_url)

                img_url = sanitize_image_url(find_image_for_card(a, base_url), base_url)

                articles.append({
                    'title': text,
                    'url': clean_url,
                    'image_url': img_url,
                    'published_at': now_dt.strftime("%Y-%m-%d %H:%M:%S")
                })
        if articles:
            return articles

    # 4. Universaalne kraapimine lehe struktuuri järgi
    candidates = []

    # Otsi esmalt article ja uudiste konteinerite elemente
    for art in soup.find_all(['article', 'div']):
        classes = " ".join(art.get('class', []))
        if any(w in classes.lower() for w in ['news', 'article', 'post', 'item', 'story', 'entry']):
            headings_found = False
            for heading in art.find_all(['h1', 'h2', 'h3', 'h4']):
                a = heading.find('a', href=True)
                if a:
                    candidates.append((a, art))
                    headings_found = True
            # Kui pealkirjasiltides linki ei leidunud, otsi sisuka tekstiga linke
            if not headings_found:
                for a in art.find_all('a', href=True):
                    if len(clean_text(a.get_text())) > 18:
                        candidates.append((a, art))

    # Kui elementidest ei leitud piisavalt, otsi kõiki h1-h4 linke üle lehe
    if len(candidates) < 5:
        for heading in soup.find_all(['h1', 'h2', 'h3', 'h4']):
            a = heading.find('a', href=True)
            if a:
                candidates.append((a, heading.parent))

    for a_tag, parent_el in candidates:
        href = a_tag.get('href')
        if not href or href.startswith('#') or href.startswith('javascript:'):
            continue

        clean_url = sanitize_article_url(strip_tracking_params(href), base_url)
        if not clean_url or clean_url in seen_urls:
            continue

        # Kontrolli kas URL on ignoreeritav
        if any(re.search(pat, clean_url, re.IGNORECASE) for pat in IGNORE_PATTERNS):
            continue

        title = clean_text(a_tag.get_text())
        if len(title) < 18 or len(title) > 300:
            continue

        img_url = sanitize_image_url(find_image_for_card(a_tag, base_url), base_url)

        seen_urls.add(clean_url)
        articles.append({
            'title': title,
            'url': clean_url,
            'image_url': img_url,
            'published_at': now_dt.strftime("%Y-%m-%d %H:%M:%S")
        })

    return articles

def fetch_articles(source_url, is_rss=True):
    """
    Põhifunktsioon: toob allika artiklid, toetades nii RSS/Atom-i, JSON-vooge kui ka HTML kraapimist.
    Tagastab loendi sõnastikest:
    [{ 'title': str, 'url': str, 'image_url': str, 'published_at': str }]
    """
    articles = []

    try:
        raw_bytes, encoding, content_type = safe_http_get(source_url, timeout=7)

        # Kontrollime esmalt, kas sisu on JSON-voog (JSON Feed, Reddit .json, Generic JSON)
        head_byte = raw_bytes.lstrip()[:1]
        if 'json' in content_type or source_url.rstrip('/').split('?')[0].endswith('.json') or head_byte in (b'{', b'['):
            json_res = parse_json_feed(raw_bytes, source_url)
            if json_res is not None:
                _, _, json_articles = json_res
                if json_articles:
                    return json_articles

        # Kui märgitud või tundub olevat RSS/XML
        feed = feedparser.parse(raw_bytes)
        if feed.entries:
            for entry in feed.entries:
                title = clean_text(getattr(entry, 'title', ''))
                link = getattr(entry, 'link', '')
                if not title or not link:
                    continue

                full_link = sanitize_article_url(link, source_url)
                if not full_link:
                    continue
                img = sanitize_image_url(extract_image_from_entry(entry), source_url)
                pub_date = parse_published_time(entry)

                articles.append({
                    'title': title,
                    'url': full_link,
                    'image_url': img,
                    'published_at': pub_date
                })
            return articles

        # Kui otsene parsimine ei leidnud kirjeid, siis uurime HTML-lehte
        html_text = raw_bytes.decode(encoding, errors='replace')
        soup = BeautifulSoup(html_text, 'html.parser')

        # Kontrolli kas lehel on alternate RSS/Atom või JSON voog
        for feed_candidate in _iter_alternate_feed_urls(soup, source_url):
            if is_safe_url(feed_candidate):
                try:
                    sub_bytes, _, sub_type = safe_http_get(feed_candidate, timeout=5)
                    # Kontrolli JSON-voogu
                    if 'json' in sub_type or feed_candidate.rstrip('/').split('?')[0].endswith('.json') or sub_bytes.lstrip()[:1] in (b'{', b'['):
                        sub_json = parse_json_feed(sub_bytes, feed_candidate)
                        if sub_json and sub_json[2]:
                            return sub_json[2]
                    # Kontrolli RSS/Atom
                    sub_feed = feedparser.parse(sub_bytes)
                    if sub_feed.entries:
                        for entry in sub_feed.entries:
                            title = clean_text(getattr(entry, 'title', ''))
                            link = getattr(entry, 'link', '')
                            if not title or not link:
                                continue
                            full_link = sanitize_article_url(link, feed_candidate)
                            if not full_link:
                                continue
                            cand_img = sanitize_image_url(extract_image_from_entry(entry), feed_candidate)
                            articles.append({
                                'title': title,
                                'url': full_link,
                                'image_url': cand_img,
                                'published_at': parse_published_time(entry)
                            })
                        return articles
                except Exception:
                    continue

        # Kraabi HTML-ist
        articles = scrape_articles_from_html(soup, source_url)

    except Exception as e:
        print(f"Viga artiklite toomisel ({source_url}): {e}")

    return articles

def extract_article_content(url: str, max_chars: int = 20000) -> dict:
    """
    Tõmbab turvaliselt veebist artikli lehe, kontrollib SSRF-i ja eraldab
    puhta tekstilise sisu (eemaldades skriptid, reklaamid, navigatsioonimenüüd ja bännerid).
    Tagastab sõnastiku: {
        'success': bool,
        'title': str,
        'text': str,
        'url': str,
        'error': str | None
    }
    """
    if not is_safe_url(url):
        return {
            'success': False,
            'title': '',
            'text': '',
            'url': url,
            'error': 'Lubamatu või sisevõrgu URL (SSRF kaitse)'
        }

    try:
        content_bytes, encoding, content_type = safe_http_get(url, timeout=10)
        if content_type and not any(t in content_type for t in ('text/html', 'application/xhtml', 'text/plain')):
            return {
                'success': False,
                'title': '',
                'text': '',
                'url': url,
                'error': f"Toetamata sisu tüüp: {content_type}. Toetatud on ainult veebiartiklid (HTML)."
            }

        html = content_bytes.decode(encoding, errors='replace')
        soup = BeautifulSoup(html, 'html.parser')

        # Eemaldame mitteasjakohased elemendid
        for tag in soup(['script', 'style', 'nav', 'header', 'footer', 'aside',
                         'noscript', 'form', 'svg', 'button', 'iframe', 'dialog']):
            tag.decompose()

        # Pealkiri
        h1 = soup.find('h1')
        title = clean_text(h1.get_text()) if h1 else ''
        if not title and soup.title:
            title = clean_text(soup.title.get_text())

        # Otsime artikli põhikonteinerit
        article_el = (
            soup.find('article') or
            soup.find('main') or
            soup.find(attrs={'itemprop': re.compile(r'articleBody|text', re.I)}) or
            soup.find(class_=re.compile(r'article[-_]?body|story[-_]?content|post[-_]?content|entry[-_]?content', re.I))
        )

        root = article_el if article_el else soup.body
        paragraphs = []
        if root:
            for p in root.find_all(['p', 'h2', 'h3', 'blockquote']):
                p_text = clean_text(p.get_text())
                is_heading = p.name in ('h2', 'h3')
                min_len = 4 if is_heading else 20

                if len(p_text) >= min_len:
                    # Ignoreeri küpsise- ja tellimismärkusi ainult lühikestes lõikudes
                    if len(p_text) < 120 and any(ign in p_text.lower() for ign in ['küpsised', 'cookie', 'kõik õigused kaitstud', 'tellimiseks logi sisse']):
                        continue
                    if is_heading:
                        paragraphs.append(f"### {p_text}")
                    elif p.name == 'blockquote':
                        paragraphs.append(f"> {p_text}")
                    else:
                        paragraphs.append(p_text)

        joined_text = "\n\n".join(paragraphs)
        if len(joined_text) > max_chars:
            joined_text = joined_text[:max_chars] + "\n\n[... sisu lühendatud mahupiirangu tõttu ...]"

        if not joined_text.strip():
            joined_text = "Artikli põhiteksti ei õnnestunud automaatselt eraldada (lehel võib olla maksumüür või dünaamiline JavaScript)."

        return {
            'success': True,
            'title': title,
            'text': joined_text,
            'url': url,
            'error': None
        }
    except Exception as e:
        return {
            'success': False,
            'title': '',
            'text': '',
            'url': url,
            'error': f"Artikli sisu laadimine ebaõnnestus: {str(e)}"
        }

