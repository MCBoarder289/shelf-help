import contextlib
import logging
import os
import random
import re
import urllib.parse

import orjson
import requests
from bs4 import BeautifulSoup
from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from shelfhelp_api.models import HEADERS, USER_AGENTS, Book, BookDict

logging.basicConfig(format="%(asctime)s %(message)s", level=logging.INFO)

# NOTE: Goodreads now requires an authenticated session to view shelf pages, AND puts the shelf
# endpoint (/review/list/...) behind an AWS WAF JS challenge that plain HTTP clients (e.g.
# `requests`) can never solve (it returns an empty HTTP 202 instead of the real page). We use a
# real headless browser (Playwright/Chromium) so the challenge JS actually executes, then inject
# the GOODREADS_COOKIE env var (a valid "Cookie" header copied from a logged-in browser session)
# so the resulting page is the authenticated shelf rather than a sign-in redirect.
GOODREADS_COOKIE = os.environ.get("GOODREADS_COOKIE", "")
PLAYWRIGHT_NAV_TIMEOUT_MS = 30000

PER_PAGE_MAX = 100
TOTAL_BOOKS_MAX = 800

# Shelf-list cover thumbnails have a resize/crop suffix (e.g. "._SY75_.jpg", "._SX318_SY475_.jpg",
# "._UY200_CR76,0,200,200_.jpg") appended to the underlying full-size image URL. Stripping it
# recovers the original, uncropped cover image (same one Goodreads exposes as a book's og:image).
IMAGE_SIZE_SUFFIX_RE = re.compile(r"\._[A-Za-z]{2}\d+(?:_[A-Za-z]{2}\d+)?(?:_CR[\d,]+)?_(?=\.[A-Za-z0-9]+$)")


def get_full_size_image_link(image_link: str) -> str:
    return IMAGE_SIZE_SUFFIX_RE.sub("", image_link) if image_link else image_link


def retrieve_goodreads_shelf_data(shelf_url: str) -> BookDict:
    logging.info("Retrieving Shelf Data")
    return retrieve_books_from_shelf_pages(shelf_url)


def build_shelf_page_url(shelf_url: str, page: int) -> str:
    parsed = urllib.parse.urlparse(shelf_url)

    if not re.search(r"/review/list/\d+", parsed.path):
        raise ValueError("Could not extract Goodreads shelf path from URL")

    query_params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    flattened_params = {key: values[0] for key, values in query_params.items()}
    flattened_params["per_page"] = str(PER_PAGE_MAX)
    flattened_params["page"] = str(page)

    return urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(flattened_params)))


def parse_cookie_header(cookie_header: str) -> list[dict]:
    """Convert a raw "Cookie" header string (as copied from browser devtools) into the list of
    cookie dicts Playwright's BrowserContext.add_cookies expects."""
    cookies = []
    for part in cookie_header.split(";"):
        part = part.strip()
        if not part or "=" not in part:
            continue
        name, _, value = part.partition("=")
        cookies.append({"name": name.strip(), "value": value.strip(), "domain": ".goodreads.com", "path": "/"})
    return cookies


@contextlib.contextmanager
def goodreads_browser_page():
    """Launch a headless Chromium browser so Goodreads' AWS WAF JS challenge on /review/list/...
    (which returns an empty HTTP 202 to plain HTTP clients like `requests`) actually gets solved,
    then yield a single authenticated Page reused across every shelf page in this shelf fetch."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            context = browser.new_context(user_agent=random.choice(USER_AGENTS))
            if GOODREADS_COOKIE:
                context.add_cookies(parse_cookie_header(GOODREADS_COOKIE))
            yield context.new_page()
        finally:
            browser.close()


def fetch_shelf_page(page: Page, url: str) -> BeautifulSoup:
    logging.info(f"Fetching Shelf Page: {url}")
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=PLAYWRIGHT_NAV_TIMEOUT_MS)
        # The initial response here is an AWS WAF JS challenge page; Chromium executes it and
        # then reloads automatically, landing on either the shelf table or (if the cookie is
        # missing/expired) a sign-in redirect. Wait for whichever shows up first instead of a
        # fixed/"networkidle" timeout, since background analytics calls keep the page from ever
        # going fully idle.
        # Use state="attached" rather than the default "visible": the last (possibly empty) shelf
        # page can render an empty <tbody id="booksBody"> with no rows, which has no bounding box
        # and is therefore never considered "visible".
        page.wait_for_selector("#booksBody", state="attached", timeout=PLAYWRIGHT_NAV_TIMEOUT_MS)
    except PlaywrightTimeoutError as e:
        if (page.title() or "").strip().lower() == "sign in":
            raise RuntimeError(
                "Goodreads returned a sign-in page instead of the shelf. Set a valid GOODREADS_COOKIE"
            ) from e
        raise RuntimeError(f"Timed out loading Goodreads shelf page: {url}") from e

    return BeautifulSoup(page.content(), "html.parser")


def retrieve_books_from_shelf_pages(shelf_url: str, max_items: int = TOTAL_BOOKS_MAX) -> BookDict:
    page_num = 1
    not_complete = True
    book_data_list: list[Book] = []
    with goodreads_browser_page() as browser_page:
        while not_complete:
            soup = fetch_shelf_page(browser_page, build_shelf_page_url(shelf_url, page_num))
            books_body = soup.select_one("#booksBody")
            results = books_body.select("tr") if books_body else []
            if len(results) == 0 or len(results) + len(book_data_list) >= max_items:
                not_complete = False
            else:
                book_data_list.extend(list(map(convert_row_to_book, results)))
                page_num += 1
    return BookDict(books={f"{book.searchable_title} - {book.author}": book for book in book_data_list})


def convert_row_to_book(row_soup) -> Book:
    title_link = row_soup.select_one(".title .value a")
    title = title_link["title"].strip()
    searchable_title = title.partition("(")[0].strip() if "(" in title else title
    author = " ".join(row_soup.select_one(".author .value a").get_text().split())  # TODO: lastname, first vs. not
    isbn = get_isbn(row_soup.select_one(".isbn .value").get_text(strip=True), title, author)

    href = title_link["href"]
    book_id_match = re.search(r"/show/(\d+)", href)
    goodreads_id = book_id_match.group(1) if book_id_match else ""

    cover_img = row_soup.select_one(".cover .value img")
    image_link = get_full_size_image_link(cover_img["src"]) if cover_img and cover_img.has_attr("src") else ""

    avg_rating_text = row_soup.select_one(".avg_rating .value").get_text(strip=True)

    return Book(
        title=title,
        author=author,
        isbn=isbn,
        avg_rating=float(avg_rating_text) if avg_rating_text else 0.0,
        date_added=row_soup.select_one(".date_added .value").get_text(strip=True),
        link=f"https://www.goodreads.com{href}" if href.startswith("/") else href,
        searchable_title=searchable_title,
        image_link=image_link,
        goodreads_id=goodreads_id,
    )


def get_isbn(isbn, title, author, skip_isbn_check=True):
    if isbn != "" or skip_isbn_check:
        return isbn
    else:
        logging.info("ISBN Not Found... Attempting to Discover")
        new_isbn = ""
        query_response = requests.get(
            f"https://openlibrary.org/search.json?q=title:{urllib.parse.quote_plus(title.lower())}+author:{urllib.parse.quote_plus(author.lower())}",
            headers=HEADERS,
        )
        if query_response.ok:
            response_json = orjson.loads(query_response.text)
            if response_json["num_found"] > 0:
                isbn_list = response_json["docs"][0].get("isbn", [])
                if isbn_list:
                    new_isbn = isbn_list[0]

        return new_isbn


if __name__ == "__main__":
    # TODO: Refactor these into actual tests
    logging.basicConfig(format="%(asctime)s %(message)s", level=logging.INFO)
    # multi-page examples:
    multi_page = "https://www.goodreads.com/review/list/158747789-michael-chapman?shelf=to-read"
    many_page = "https://www.goodreads.com/review/list/73257606-cole?ref=nav_mybooks&shelf=to-read"
    # single-page example:
    single_page = "https://www.goodreads.com/review/list/158747789-michael-chapman?shelf=currently-reading"

    retrieved_book_data = retrieve_goodreads_shelf_data(many_page)
