"""Outgoing web access rules: which addresses may be opened and what each site allows."""
import ipaddress
import socket
from urllib.parse import urlparse

from .config import get_config

# Sites whose terms do not allow automated searching or applying. The app links to them, accepts
# internships you paste from them, and gives you ready answers to copy. It never drives them.
MANUAL_ONLY = {"linkedin.com": "LinkedIn", "indeed.com": "Indeed", "naukri.com": "Naukri", "internshala.com": "Internshala", "wellfound.com": "Wellfound",
               "unstop.com": "Unstop", "foundit.in": "foundit", "glassdoor.com": "Glassdoor", "glassdoor.co.in": "Glassdoor", "instahyre.com": "Instahyre",
               "himalayas.app": "Himalayas", "adzuna.in": "Adzuna", "adzuna.com": "Adzuna"}
# One address shared by many employers: trust is given per employer, never to the whole site.
SHARED_HOSTS = {"job-boards.greenhouse.io", "boards.greenhouse.io", "jobs.lever.co", "jobs.eu.lever.co", "jobs.ashbyhq.com", "apply.workable.com"}
NEVER_TRUST = {"docs.google.com", "forms.gle"}  # anyone can publish a Google Form


class UnsafeURL(ValueError):
    pass


def host(url: str) -> str:
    return (urlparse(url).hostname or "").lower().removeprefix("www.")


def manual_only(url: str) -> str | None:
    h = host(url)
    return next((name for d, name in MANUAL_ONLY.items() if h == d or h.endswith("." + d)), None)


def trust_key(url: str) -> str | None:
    """What a 'trusted site' entry refers to. None means the site can never be trusted for auto-submit."""
    h = host(url)
    if not h or h in NEVER_TRUST or manual_only(url):
        return None
    if h in SHARED_HOSTS:
        first = urlparse(url).path.strip("/").split("/")[0].lower()
        return f"{h}/{first}" if first and first != "embed" else None
    return h


def check_url(url: str) -> str:
    """Reject anything that is not a public web page (local files, routers, cloud metadata...)."""
    u = urlparse(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname or u.username:
        raise UnsafeURL("Enter a full web address starting with https://")
    if get_config().allow_private_urls:
        return url.strip()
    try:
        addresses = {i[4][0] for i in socket.getaddrinfo(u.hostname, u.port or 443)}
    except OSError as e:
        raise UnsafeURL(f"Could not find {u.hostname}. Check the address and your connection.") from e
    if any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in addresses):
        raise UnsafeURL("That address points to a private network, so it will not be opened.")
    return url.strip()
