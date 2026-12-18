"""Gmail MIME decoding and conservative reader presentation."""

import base64
import hashlib
import re
from email.utils import getaddresses, parsedate_to_datetime
from urllib.parse import unquote

import nh3
from bs4 import BeautifulSoup, Tag
from icalendar import Calendar


def decode(data):
    return base64.urlsafe_b64decode(data + "===")


def parts(root):
    yield root
    for part in root.get("parts", []):
        yield from parts(part)


def header_map(part):
    return {h["name"].lower(): h["value"] for h in part.get("headers", [])}


def addresses(s):
    return [{"name": n, "email": e.lower()} for n, e in getaddresses([s], strict=False) if e]


def quoted_images(html):
    """Only exclude images used exclusively inside quoted replies."""
    if "cid:" not in html.lower():
        return set()
    doc = BeautifulSoup(html, "html.parser")
    quoted, current = set(), set()
    for tag in doc.find_all(["img", "a"]):
        url = str(tag.get("src" if tag.name == "img" else "href", "")).strip()
        if url.lower().startswith("cid:"):
            cid = unquote(url[4:]).strip("<>")
            # Gmail wraps forwards in .gmail_quote too, without a blockquote.
            if tag.name == "img" and tag.find_parent("blockquote"):
                quoted.add(cid)
            else:
                current.add(cid)
    return quoted - current


def metadata(m, html=""):
    root = m.get("payload", {})
    h = header_map(root)
    sender = (addresses(h.get("from", "")) or [{"name": h.get("from", ""), "email": ""}])[0]
    try:
        date = int(parsedate_to_datetime(h["date"]).timestamp() * 1000)
    except ValueError, TypeError, KeyError, OverflowError:
        date = None
    files = []
    quoted = quoted_images(html)
    for part in parts(root):
        body = part.get("body", {})
        headers = header_map(part)
        cid = headers.get("content-id", "").strip().strip("<>")
        if cid and cid in quoted and part.get("mimeType", "").lower().startswith("image/"):
            continue
        if part.get("filename") and not headers.get("content-disposition", "").lower().startswith(
            "inline"
        ):
            files.append(
                {
                    "name": part["filename"],
                    "size": body.get("size", 0),
                    "part": part.get("partId", ""),
                    "attachment": body.get("attachmentId", ""),
                }
            )
    return {
        "external_id": m["id"],
        "rfc_message_id": h.get("message-id", ""),
        "in_reply_to": h.get("in-reply-to", ""),
        "reference_ids": h.get("references", "").split(),
        "subject": h.get("subject", ""),
        "sender_email": sender["email"],
        "sender_name": sender["name"],
        "recipients": {k: addresses(h.get(k, "")) for k in ("to", "cc", "bcc")},
        "internal_date": int(m["internalDate"]),
        "sent_at": date,
        "labels": m.get("labelIds", []),
        "attachments": files if "body" in root or "parts" in root else None,
        "gone": False,
    }


def calendar_card(data):
    try:
        calendar = Calendar.from_ical(data)
        event = calendar.walk("VEVENT")[0]

        def field(key):
            return str(event.get(key, ""))

        method = str(calendar.get("method", "")).upper()
        people = event.get("attendee", [])
        if not isinstance(people, list):
            people = [people]
        response = ""
        if method == "REPLY" and len(people) == 1:
            response = str(people[0].params.get("PARTSTAT", "")).upper()

        def person(value):
            email = re.sub("^mailto:", "", str(value), flags=re.I)
            return {"email": email, "name": str(getattr(value, "params", {}).get("CN", ""))}

        return {
            "title": field("summary"),
            "start": event.decoded("dtstart").isoformat(),
            "end": event.decoded("dtend").isoformat() if "dtend" in event else "",
            "location": field("location"),
            "organizer": field("organizer"),
            "description": field("description"),
            "status": "CANCELLED" if method == "CANCEL" else field("status"),
            "conference": field("x-google-conference") or field("url"),
            "attendees": [str(v) for v in people],
            "people": [person(v) for v in [event.get("organizer"), *people] if v],
            "response": response,
            "method": method,
        }
    except Exception:
        return None


def bodies(root):
    out = {"plain_text": "", "html": "", "event": None}
    for p in parts(root):
        data = p.get("body", {}).get("data")
        mime = p.get("mimeType")
        if not data:
            continue
        if mime == "text/calendar" or p.get("filename", "").lower().endswith(".ics"):
            out["event"] = out["event"] or calendar_card(decode(data))
            continue
        if mime not in ("text/plain", "text/html") or p.get("filename"):
            continue
        raw = decode(data)
        match = re.search(
            r'charset=["\x27]?([\w.-]+)', header_map(p).get("content-type", ""), re.IGNORECASE
        )
        try:
            value = raw.decode(match[1] if match else "utf8")
        except UnicodeError, LookupError:
            value = raw.decode("utf8", "replace")
        out["html" if mime.endswith("html") else "plain_text"] += value + "\n"
    return out


def repair_lists(soup):
    # Some mail generators emit bare list items separated by whitespace.
    for li in soup.find_all("li"):
        if li.parent.name in ("ol", "ul"):
            continue
        previous = li.previous_sibling
        while isinstance(previous, str) and not previous.strip():
            previous = previous.previous_sibling
        if isinstance(previous, Tag) and previous.name == "ul" and previous.get("repaired"):
            previous.append(li.extract())
        else:
            group = soup.new_tag("ul")
            group["repaired"] = True
            li.wrap(group)


def normalize_layout(soup):
    # Count each table's own cells. Nested columns don't turn a wrapper into data.
    for table in soup.find_all("table"):
        rows = [row for row in table.find_all("tr") if row.find_parent("table") is table]
        if table.get("role") not in ("presentation", "none") and (
            table.find("caption", recursive=False)
            or any(row.find("th", recursive=False) for row in rows)
            or sum(len(row.find_all("td", recursive=False)) >= 2 for row in rows) >= 2
        ):
            continue
        for node in table.find_all(["tr", "td", "th", "tbody", "thead", "tfoot"]):
            if node.find_parent("table") is table:
                node.name = "div"
        table.name = "div"

    # A layout table can wrap each paragraph in its own stack of blocks.
    # Restore sibling paragraphs so Reader spacing applies between them.
    for block in reversed(soup.find_all("div")):
        if block.find_parent("pre"):
            continue
        children = [n for n in block.children if isinstance(n, Tag) or n.strip()]
        if all(
            isinstance(n, Tag) and n.name == "span" and not n.find() and not n.get_text(strip=True)
            for n in children
        ):
            block.decompose()
        elif (
            len(children) == 1
            and isinstance(children[0], Tag)
            and children[0].name in ("div", "p")
            and not block.get("dir")
            and not block.get("style")
        ):
            block.unwrap()

    repair_lists(soup)

    for parent in soup.find_all(["div", "td", "span", "p", "center"]):
        if parent.find_parent("pre"):
            continue
        breaks = 2 if parent.name == "div" else 0
        for child in list(parent.children):
            if isinstance(child, str) and not child.strip():
                continue
            if isinstance(child, Tag) and child.name == "br":
                breaks += 1
                if breaks > 2:
                    child.decompose()
            else:
                breaks = 2 if isinstance(child, Tag) and child.name in ("ul", "ol", "img") else 0


def inline_key(cid):
    return hashlib.sha256(cid.strip().strip("<>").encode()).hexdigest()


def stylesheet_layout(doc):
    """Recognize a styled message wrapper without evaluating arbitrary CSS selectors."""
    wrappers = set()
    for style in doc.find_all("style"):
        css = re.sub(r"/\*.*?\*/", "", style.get_text(), flags=re.S)
        for rule in css.split("}"):
            selectors, _, declarations = rule.rpartition("{")
            if not re.search(
                r"(?:^|;)\s*(?:max-)?width\s*:\s*(?:[3-9]\d{2}px|[2-9]\d(?:r?em))\b", declarations, re.I
            ):
                continue
            for selector in selectors.split(","):
                selector = selector.strip()
                if re.fullmatch(r"(?:div|section|main|table|td)?[.#][\w-]+", selector):
                    wrappers.add(selector)
    if not wrappers:
        return False

    # Look for distinct content inside the wrapper, not just a styled signature image.
    for node in doc.find_all(["div", "section", "main", "table", "td"]):
        keys = ["." + name for name in node.get("class", [])]
        if node.get("id"):
            keys.append("#" + node["id"])
        if not any(key in wrappers or node.name + key in wrappers for key in keys):
            continue
        if node.find(["img", "h1", "h2"]) and len(node.find_all("a", href=True, limit=2)) == 2:
            return True
    return False


def original_layout(raw, tags, mid, github=False):
    """For sandboxed srcdoc only. Never insert this markup into the app DOM."""
    if not raw or len(raw) > 1_000_000:
        return "", False
    doc = BeautifulSoup(raw, "html.parser")
    if github:
        # Preserve task state without passing interactive form controls through.
        for box in doc.select('input[type="checkbox"][disabled]'):
            box.replace_with("☑" if box.has_attr("checked") else "☐")
        for a in doc.select("a[href]"):
            if re.match(r"^/[\w.-]+/[\w.-]+/", str(a["href"])):
                a["href"] = "https://github.com" + str(a["href"])
    repair_lists(doc)
    # nh3 strips document wrappers. Preserve the body background and direction.
    if doc.body:
        doc.body.name = "div"
    # Both views receive HTTPS image URLs. Keep navigation links unchanged
    # and leave loading decisions to the reader's remote image policy.
    for node in doc.find_all(background=True):
        node["background"] = re.sub(r"^http://", "https://", str(node["background"]).strip(), flags=re.I)
    local_images = set()
    for img in doc.find_all("img"):
        src = str(img.get("src", "")).strip()
        if src.lower().startswith("cid:"):
            url = f"/api/inline/{mid}/{inline_key(unquote(src[4:]))}"
            local_images.add(url)
            img["src"] = url
        elif src.lower().startswith("http://"):
            img["src"] = "https://" + src[7:]
        style = str(img.get("style", "")).lower()
        if re.search(r"(?:^|;)\s*display\s*:\s*none(?:\s*!important)?\s*(?:;|$)", style):
            img.decompose()
            continue

        # Thin images can reserve a gap in a table. Keep the box without
        # requesting the image, and discard tracking pixels entirely.
        dimensions = [(key, str(img.get(key, "")).strip().lower()) for key in ("width", "height")]
        dimensions.extend(
            re.findall(
                r"(?:^|;)\s*(width|height)\s*:\s*([0-9]+(?:px)?)\s*(?:!important)?(?=\s*;|\s*$)", style
            )
        )
        if not any(re.fullmatch(r"[012](?:px)?", value) for _, value in dimensions):
            continue
        sizes = dict(dimensions)
        if all(re.fullmatch(r"[1-9][0-9]{0,3}(?:px)?", value) for value in sizes.values()):
            width, height = (int(value.removesuffix("px")) for value in sizes.values())
            if min(width, height) <= 2 < max(width, height):
                spacer = doc.new_tag("span")
                spacer["style"] = f"display:inline-block;width:{width}px;height:{height}px"
                img.replace_with(spacer)
                continue
        img.decompose()

    # Keep replies in the conversation reader even if they quote a newsletter.
    tables = len(doc.find_all("table", limit=5))
    designed = not doc.select_one("blockquote, .gmail_quote") and (
        (tables >= 3 and (doc.img or tables >= 5))
        or (doc.img and doc.find(style=re.compile(r"max-width\s*:", re.I)) and doc.a)
        or (doc.a and stylesheet_layout(doc))
    )
    layout = nh3.clean(
        str(doc),
        tags=tags | {"style", "font"},
        clean_content_tags={
            "script",
            "title",
            "iframe",
            "object",
            "svg",
            "form",
            "template",
            "noscript",
        },
        attributes={
            "*": {
                "dir",
                "lang",
                "class",
                "data-smartmail",
                "id",
                "style",
                "width",
                "height",
                "align",
                "valign",
                "bgcolor",
                "background",
                "border",
            },
            "a": {"href", "title"},
            "img": {"src", "alt"},
            "table": {"cellpadding", "cellspacing", "role"},
            "td": {"colspan", "rowspan"},
            "th": {"colspan", "rowspan"},
            "font": {"face", "size", "color"},
            "style": {"media"},
        },
        set_tag_attribute_values={"a": {"target": "_blank"}},
        link_rel="noopener noreferrer",
        url_schemes={"https", "http", "mailto"},
        url_relative=lambda url: url if url in local_images else None,
    )
    return layout, bool(designed)


def structured(safe, signature, quote, *, activity=False):
    if (
        not safe
        or len(safe) > 600000
        or not activity
        and not re.search(r"<(?:table|img|ul|ol|pre|h[1-6]|strong|b|em|i|a)(?:\s|>)", safe, re.I)
    ):
        return None
    soup = BeautifulSoup(safe, "html.parser")
    if quote:
        tail = soup.find("blockquote")
        # Avoid removing an unrelated inline quotation.
        if not tail or " ".join(tail.stripped_strings)[:60] not in " ".join(quote.split()):
            return None
        # Gmail puts the attribution in a sibling just before the blockquote.
        header = tail.find_previous_sibling()
        if header and quote.lower().startswith("on "):
            attribution = " ".join(header.get_text().split())
            if attribution.endswith("wrote:") and "".join(quote.split()).startswith(
                "".join(attribution.split())
            ):
                header.decompose()
        tail.decompose()
    if signature:
        return None
    if len(soup.find_all(True, limit=3001)) > 3000:
        return None

    def pixels(image, key):
        value = str(image.get(key, "")).lower().removesuffix("px")
        return int(value) if re.fullmatch(r"[0-9]{1,5}", value) else None

    for image in soup.find_all("img"):
        style = str(image.get("style", ""))
        if re.search(
            r"(?:^|;)\s*(?:display\s*:\s*none|(?:width|height)\s*:\s*[012](?:px)?\s*(?:;|$))",
            style,
            re.I,
        ):
            image.decompose()
            continue
        if any(pixels(image, k) in (0, 1, 2) for k in ("width", "height")):
            image.decompose()
        elif not str(image.get("src", "")).startswith(("https://", "/api/inline/")):
            image.replace_with(str(image.get("alt", "")))
    if not soup.get_text(strip=True) and not soup.find("img"):
        return None
    normalize_layout(soup)
    if not activity and not soup.find(
        ["table", "img", "ul", "ol", "pre", "h1", "h2", "h3", "strong", "b", "em", "i", "a"]
    ):
        return None

    def convert(node, depth):
        if not isinstance(node, Tag) or depth > 48:
            return node.get_text() if isinstance(node, Tag) else str(node)
        item = {"tag": node.name, "children": [convert(child, depth + 1) for child in node.children]}
        if activity and node.name == "li" and node.get_text(strip=True).startswith(("☑", "☐")):
            item["tag"] = "task"
        if node.name == "img":
            item.update(src=node["src"], alt=node.get("alt", ""), width=pixels(node, "width"))
        if node.name == "div" and re.search(r"text-align:\s*center", str(node.get("style", "")), re.I):
            item["center"] = True
        if node.name == "a":
            item["href"] = str(node.get("href", ""))
        if node.get("dir") in ("ltr", "rtl", "auto"):
            item["dir"] = node.get("dir")
        if node.name in ("td", "th"):
            for key in ("colspan", "rowspan"):
                n = str(node.get(key, ""))
                if re.fullmatch("[1-9][0-9]?", n):
                    item[key] = int(n)
        return item

    return [convert(child, 0) for child in soup.children]


ORIGINAL_MESSAGE = r"[ \t]*-{3,}[ \t]*Original[ \t]+Message[ \t]*-{3,}[ \t]*"


def trailing_contact_block(reference, sender):
    """Only fold a separate, trailing contact card belonging to this sender."""
    tail = reference.find_next_sibling()
    if not sender or not tail or tail.name not in ("div", "table") or tail.find_next_sibling():
        return None
    text = tail.get_text(" ", strip=True)
    if len(text) > 2000 or re.search(r"\bp\.?s\.?\s*:", text, re.I):
        return None
    contact = tail.find("a", href=re.compile(r"^mailto:" + re.escape(sender) + r"(?:\?|$)", re.I))
    if contact and tail.img and re.search(r"(?:\d[ ().+-]*){9,}", text):
        return tail
    return None


def paired_quote(attribution):
    """Match an attribution-only blockquote followed by a separate quoted body."""
    label = " ".join(attribution.stripped_strings)
    if not re.fullmatch(r"On .{3,350} wrote:", label, re.I | re.S):
        return None
    header = attribution
    parent = attribution.parent
    if (
        parent
        and parent.name in ("div", "p")
        and parent.get_text(strip=True) == attribution.get_text(strip=True)
        and not parent.img
    ):
        header = parent
    cited = header.find_next_sibling()
    if cited and cited.name == "blockquote" and cited.get_text(strip=True):
        return header, cited
    return None


def split_marked_blocks(layout, sender="", subject="", in_reply_to=""):
    """Separate explicit signatures and quoted replies without changing original layout."""
    if not re.search(
        r"signature|gmail_attr|mail-editor-reference-message-container|wrote:|original[ \t]+message",
        layout,
        re.I,
    ):
        return None
    soup = BeautifulSoup(layout, "html.parser")

    # Ignore markers inside quoted replies, including forwarded Gmail messages.
    def in_history(node):
        return any(
            parent.name == "blockquote"
            or parent.get("id") == "mail-editor-reference-message-container"
            or {"gmail_quote", "gmail_quote_container", "moz-cite-prefix"}.intersection(
                parent.get("class", [])
            )
            for parent in node.parents
        )

    own = []
    for node in soup.select(
        '.gmail_signature, [data-smartmail="gmail_signature"], .moz-signature, .AppleMailSignature, [id="signature" i], #signature_old, #divRplyFwdMsg'
    ):
        if in_history(node):
            continue
        if node.get("id") == "divRplyFwdMsg":
            break
        own.append(node)
    # Modern Outlook wraps both the attribution and cited body. The same
    # markup occurs in forwards and nested copies inside later replies.
    history = ""
    reference = soup.find(id="mail-editor-reference-message-container")
    if (
        reference
        and not in_history(reference)
        and (in_reply_to or re.match(r"^\s*re:", subject, re.I))
        and not re.match(r"^\s*fw(?:d)?:", subject, re.I)
    ):
        cited = reference.find(id="mail-editor-reference-message-body")
        if cited and cited.get_text(strip=True):
            if not own and (contact := trailing_contact_block(reference, sender)):
                own.append(contact)
            history = str(reference.extract())
    if not history and (attribution := soup.find("blockquote")) and not in_history(attribution):
        if pair := paired_quote(attribution):
            header, cited = pair
            if not own and (contact := trailing_contact_block(cited, sender)):
                own.append(contact)
            history = str(header.extract()) + str(cited.extract())
    sig = own[0] if len(own) == 1 else None
    if sig and (sig.get_text(strip=True) or sig.img):
        sig.extract()
    else:
        sig = None
    # Gmail may place the signature after the entire quoted conversation.
    # Only fold a paired attribution and quote. Preserve forwards and later text.
    outlook = soup.select_one("#divRplyFwdMsg")
    if (
        not history
        and sig
        and outlook
        and not in_history(outlook)
        and re.search(r"Subject:\s*Re:", outlook.get_text(" ", strip=True), re.I)
    ):
        divider = outlook.find_previous_sibling()
        if divider and divider.name == "hr":
            divider.decompose()
        history = "".join(str(node.extract()) for node in [outlook, *outlook.next_siblings])
    # Some clients put the original message headers and the cited body
    # in separate containers, with blank spacer elements between them.
    if not history:
        divider = soup.find(string=re.compile(rf"^{ORIGINAL_MESSAGE}$", re.I))
        if divider and not in_history(divider):
            header = divider.find_parent(["div", "p"])
            if header and header.get_text(strip=True) == divider.strip():
                header = header.parent
            if header and re.match(rf"{ORIGINAL_MESSAGE}From\b", header.get_text(" ", strip=True), re.I):
                tail = header.find_next_sibling()
                while (
                    tail
                    and tail.name in ("br", "div")
                    and not tail.get_text(strip=True)
                    and not tail.img
                ):
                    tail = tail.find_next_sibling()
                if tail:
                    cite = tail if tail.name == "blockquote" else tail.find("blockquote")
                    if cite and cite.get_text(strip=True) == tail.get_text(strip=True):
                        history = str(header.extract()) + str(cite.extract())
    # Gmail localizes the attribution. The adjacent quote has the same
    # markup in every language, unlike a forwarded message's header.
    header = soup.select_one(".gmail_attr")
    if (
        not history
        and header
        and not header.find_parent("blockquote")
        and not header.find_parent(id="mail-editor-reference-message-container")
    ):
        tail = header.find_next_sibling()
        english = re.fullmatch(r"On .+wrote:", header.get_text(" ", strip=True))
        if (
            tail
            and tail.name == "blockquote"
            and ("gmail_quote" in tail.get_attribute_list("class") or english)
        ):
            if not sig and english:
                return None  # Keep the existing plain-text split for ordinary English replies.
            history = str(header.extract()) + str(tail.extract())
    if not sig and not history:
        return None
    for prefix in soup.select(".gmail_signature_prefix"):
        if prefix.get_text(strip=True) == "--" and not in_history(prefix):
            prefix.decompose()
    return str(soup), str(sig) if sig else "", history


def as_text(safe):
    soup = BeautifulSoup(safe, "html.parser")
    for link in soup.find_all("a", href=True):
        href = str(link["href"])
        if href.startswith(("https://", "http://")) and href != link.get_text().strip():
            link.insert_after(" " + href + " ")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(["p", "div", "li", "tr", "blockquote"]):
        tag.insert_after("\n")
    return soup.get_text().strip()


def github_activity(layout):
    """Keep the authored markup, separating GitHub's action and notification footer."""
    soup = BeautifulSoup(layout, "html.parser")
    for style in soup.find_all("style"):
        style.decompose()
    view = next(
        (
            a
            for a in reversed(soup.select('a[href^="https://github.com/"]'))
            if a.get_text(strip=True).lower() == "view it on github"
        ),
        None,
    )
    if not view:
        return None
    footer = view.find_parent("p")
    if not footer or not footer.get_text(strip=True).startswith("—"):
        return None
    url = re.sub(r"\?[^#]*", "", str(view["href"]))
    for node in list(footer.next_siblings):
        node.extract()
    footer.decompose()
    for p in soup.select("p:empty"):
        p.decompose()
    # Full HTML emails have a body wrapper after sanitization. Fragments don't.
    if len(soup.find_all(recursive=False)) == 1 and soup.div and soup.div.parent is soup and soup.div.p:
        soup.div.unwrap()
    first = soup.find()
    if not first:
        return None
    intro = first.get_text(" ", strip=True)
    verb = "commented"
    if re.fullmatch(r"@[\w-]+ (approved|commented on|requested changes to) this pull request\.", intro):
        verb = (
            "approved"
            if " approved " in intro
            else "requested changes"
            if " requested " in intro
            else verb
        )
        first.decompose()
    elif match := re.fullmatch(r"@[\w-]+ (pushed \d+ commits?)\.", intro):
        verb = match[1]
        first.decompose()
    elif match := re.fullmatch(r"Merged (#\d+ into \S+?)\.?", intro):
        verb = "merged " + match[1]
        first.decompose()
    elif re.match(r"@[\w-]+ requested your review on:", intro):
        verb = "requested your review"
        first.decompose()
    elif re.fullmatch(r"[\w-]+ left a comment\s*\(.*#\d+\)", intro):
        first.decompose()
    elif heading := soup.find(
        "h4", string=re.compile("^You can view, comment on, or merge this pull request")
    ):
        verb = "opened a pull request"
        # Omit unfilled Markdown template sections, keeping any linked content.
        for title in soup.find_all("h2"):
            following = title.find_next_sibling()
            if not following or title.find(["a", "img"]) or following.name not in ("h2", "p"):
                continue
            if following.name == "h2":
                title.decompose()
            elif not following.find() and following.get_text(strip=True).lower() in {
                "none",
                "none.",
                "n/a",
            }:
                following.decompose()
                title.decompose()
        link = heading.find_next_sibling()
        if link and link.name == "p" and link.get_text(strip=True) == url:
            link.decompose()
        heading.decompose()
        for a in soup.select('a[href^="https://github.com/"]'):
            if a.get_text(strip=True) == a["href"]:
                for ext in ("patch", "diff"):
                    if a["href"] == url + "." + ext:
                        a.string = "Download " + ext
    if verb == "approved" and soup.get_text(strip=True) == "👍":
        verb += " 👍"
        soup.clear()
    if (leading := soup.find()) and leading.name == "hr":
        leading.decompose()
    nodes = structured(str(soup), "", "", activity=True)
    if not nodes and (soup.get_text(strip=True) or soup.img):
        return None
    return {"verb": verb, "url": url, "nodes": nodes or []}


def present(body, *, include_quote_html=False):
    raw = body["html"]
    plain = body["plain_text"].strip()
    tags = set(nh3.ALLOWED_TAGS) - {"video", "audio", "source", "picture"}

    def clean(raw, allowed):
        return nh3.clean(
            raw,
            attributes={**nh3.ALLOWED_ATTRIBUTES, "*": {"dir"}, "table": {"role", "style"}},
            filter_style_properties={"text-align"},
            url_schemes={"https", "http", "mailto"},
            clean_content_tags={"script", "style", "title", "iframe", "object", "svg", "form"},
            tags=allowed,
            link_rel="noreferrer noopener",
        )

    github = body.get("sender_email", "").endswith("@github.com")
    layout, designed = original_layout(raw, tags, body["id"], github)
    # Use the same pixel-filtered content for both views. Only the sandbox
    # receives stylesheets. Keep oversized messages on the lean reader path.
    marked = (
        split_marked_blocks(
            layout, body.get("sender_email", ""), body.get("subject", ""), body.get("in_reply_to", "")
        )
        if layout and not body["event"]
        else None
    )
    folded_quote = ""
    quote_rich = None
    if marked:
        content, block, history = marked
        safe = clean(content, tags)
        text = as_text(safe).strip(" \n\t\u200bᐧ")
        text = re.sub(r"\n{3,}", "\n\n", text)
        sig_safe = clean(block, tags)
        signature = as_text(sig_safe)
        signature_rich = structured(sig_safe, "", "")
        history_safe = clean(history, tags) if history else ""
        if include_quote_html and history_safe:
            quote_rich = structured(history_safe, "", "")
        if text.strip("-– ") and not block:
            folded_quote = as_text(history_safe)
            if folded_quote:
                plain = text
        elif text.strip("-– ") and (signature or signature_rich):
            return {
                "body": text,
                "rich": structured(safe, "", ""),
                "signature": signature,
                "signature_rich": signature_rich,
                "quote": as_text(history_safe) if history_safe else "",
                "quote_rich": quote_rich,
                "use_layout": False,
                "html": layout,
                "event": None,
            }
    if not folded_quote:
        safe = clean(layout or raw, tags) if raw else ""
    plain = plain.replace("\r\n", "\n")
    if not plain and safe:
        plain = as_text(safe)
    # Keep uncertain content accessible. Never drop the only visible text.
    signature = quote = ""
    # Gmail may wrap "wrote:" or the sender address onto a continuation line.
    match = re.search(
        r"(?im)^(?:On .{3,350}(?:\n[ \t]*(?:<?[^<>\s@]+@[^<>\s@]+>[ \t]*)?)?wrote:[ \t]*$"
        rf"|{ORIGINAL_MESSAGE}$|> .+)",
        plain,
    )
    if not folded_quote and match and plain[: match.start()].strip():
        reply, history = plain[: match.start()].rstrip(), plain[match.start() :]
        # A forward inside quoted history is common in long threads. Keep actual
        # forwards and mixed inline responses visible when the boundary is unclear.
        if "forwarded message" not in plain.lower() or (
            "forwarded message" not in reply.lower()
            and all(
                line.startswith(">") or not line.strip() for line in plain[match.end() :].splitlines()
            )
        ):
            plain, quote = reply, history
    match = re.search(
        r"(?im)^(?:-- ?$|sent from my (?:iphone|ipad|android)\b|confidentiality notice\b|"
        r"disclaimer and confidentiality note:|this e-?mail and any attachments|this message is intended only)",
        plain,
    )
    if (
        match
        and plain[: match.start()].strip()
        and not re.search(
            r"(?im)^(?:-+\s*(?:forwarded message|original message)|> )", plain[: match.start()]
        )
    ):
        plain, signature = plain[: match.start()].rstrip(), plain[match.start() :]
        postscript = re.search(r"(?im)^[ \t]*p\.?s[.:\s]", signature)
        if postscript:
            plain += "\n\n" + signature[postscript.start() :]
            signature = signature[: postscript.start()].rstrip()
    return {
        "activity": github_activity(layout) if github and layout else None,
        "rich": structured(safe, signature, quote),
        "use_layout": bool(
            layout and designed and not (folded_quote or quote or signature or body["event"])
        ),
        "body": plain,
        "signature": signature,
        "quote": folded_quote or quote,
        "quote_rich": quote_rich if folded_quote else None,
        "html": layout or (clean(safe, tags - {"img"}) if "<img" in safe else safe),
        "event": body["event"],
    }
