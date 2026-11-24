import logging
import os
import random
import re
import urllib.parse

import orjson
import requests
from bs4 import BeautifulSoup

from shelfhelp_api.models import HEADERS, USER_AGENTS, Book, BookDict

logging.basicConfig(format="%(asctime)s %(message)s", level=logging.INFO)

# NOTE: Goodreads now requires an authenticated session to view shelf pages (both the HTML
# list view and the old list_rss feed return a "Sign in" response otherwise). As a stopgap
# until this is refactored further, set the GOODREADS_COOKIE env var to a valid "Cookie" header
GOODREADS_COOKIE = os.environ.get("GOODREADS_COOKIE", "")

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


def fetch_shelf_page(url: str) -> BeautifulSoup:
    headers = {"user-agent": random.choice(USER_AGENTS)}
    if GOODREADS_COOKIE:
        headers["cookie"] = GOODREADS_COOKIE

    logging.info(f"Fetching Shelf Page: {url}")
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")

    if soup.title and soup.title.get_text(strip=True).lower() == "sign in":
        raise RuntimeError("Goodreads returned a sign-in page instead of the shelf. Set a valid GOODREADS_COOKIE")

    return soup


def retrieve_books_from_shelf_pages(shelf_url: str, max_items: int = TOTAL_BOOKS_MAX) -> BookDict:
    page = 1
    not_complete = True
    book_data_list: list[Book] = []
    while not_complete:
        soup = fetch_shelf_page(build_shelf_page_url(shelf_url, page))
        books_body = soup.select_one("#booksBody")
        results = books_body.select("tr") if books_body else []
        if len(results) == 0 or len(results) + len(book_data_list) >= max_items:
            not_complete = False
        else:
            book_data_list.extend(list(map(convert_row_to_book, results)))
            page += 1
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
