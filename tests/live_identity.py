"""Exercise the pinned local realm's login forms without collecting a browser recording."""

from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

import httpx

LOCAL_ISSUER = "http://127.0.0.1:58080/realms/idp"


class Forms(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form":
            self.current = {
                "action": attributes.get("action", ""),
                "id": attributes.get("id"),
                "fields": {},
                "buttons": {},
            }
            self.forms.append(self.current)
        if self.current is not None and tag in {"input", "button"} and "name" in attributes:
            target = "buttons" if tag == "button" or attributes.get("type") == "submit" else "fields"
            self.current[target][attributes["name"]] = attributes.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


def approve_local_device(uri: str, username: str, root: Path) -> None:
    if not uri.startswith(LOCAL_ISSUER + "/device?"):
        raise ValueError("Automated form submission is restricted to the local demonstration realm")
    password = (root / ".local/secrets" / f"{username}-password").read_text().strip()
    with httpx.Client(follow_redirects=True, trust_env=False, timeout=10) as browser:

        def loopback_cookies(response):
            # Keycloak treats loopback HTTP as a secure context. cookiejar does not.
            # This exception emulates that behavior only in this local test helper.
            if urlparse(str(response.url)).hostname != "127.0.0.1":
                raise ValueError("Local login redirected to an unexpected host")
            for cookie in browser.cookies.jar:
                if cookie.domain == "127.0.0.1":
                    cookie.secure = False

        browser.event_hooks["response"] = [loopback_cookies]
        page = browser.get(uri)
        for _ in range(6):
            if page.status_code != 200:
                raise RuntimeError(f"Local verification page returned {page.status_code}")
            parser = Forms()
            parser.feed(page.text)
            if not parser.forms:
                if (
                    "You may close this browser window" in page.text
                    or "You have successfully verified" in page.text
                ):
                    return
                raise RuntimeError("Local verification did not display a completion page")
            form = next((item for item in parser.forms if "password" in item["fields"]), parser.forms[0])
            fields = dict(form["fields"])
            if "password" in fields:
                fields.update(username=username, password=password)
            elif "user_code" in fields:
                fields["user_code"] = parse_qs(urlparse(uri).query)["user_code"][0]
            elif "accept" in form["buttons"]:
                fields["accept"] = form["buttons"]["accept"]
            else:
                raise RuntimeError(f"Unexpected local verification form: {form['id']}")
            action = urljoin(str(page.url), form["action"])
            if urlparse(action).netloc != urlparse(LOCAL_ISSUER).netloc:
                raise ValueError("Local login form points to an unexpected host")
            page = browser.post(action, data=fields)
    raise RuntimeError("Local device verification exceeded its form limit")
