import logging
import re
import time
import urllib.parse

import orjson
import requests

from shelfhelp_api.models import BORROWABLE_GET_HEADERS, Book, BookDict

logging.basicConfig(format="%(asctime)s %(message)s", level=logging.INFO)


def get_goodreads_user_id_and_shelf(shelf_url: str) -> dict[str, str]:
    parsed = urllib.parse.urlparse(shelf_url)

    if not re.search(r"/review/list/\d+", parsed.path):
        raise ValueError("Could not extract Goodreads shelf path from URL")

    query_params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
    flattened_params = {key: values[0] for key, values in query_params.items()}
    user_id_match = re.search(r"\d+", parsed.path)
    user_id = user_id_match.group(0) if user_id_match else None

    if not user_id:
        raise ValueError("Could not extract Goodreads user id from URL")
    if "shelf" not in flattened_params:
        flattened_params["shelf"] = "ALL"

    return {"shelf": flattened_params["shelf"], "user_id": user_id}


def convert_borrowable_response_to_book(response_json: list[dict]) -> list[Book]:
    books = []
    for book in response_json["books"]:
        title = book["title"].strip()
        searchable_title = title.partition("(")[0].strip() if "(" in title else title
        new_book = Book(
            title=title,
            author=book.get("author", "Author Not Found"),
            isbn=None,
            avg_rating=None,
            date_added=None,
            link=book["goodreadsUrl"],
            searchable_title=searchable_title,
            image_link=book["coverUrl"],
            goodreads_id=book["goodreadsBookId"],
        )
        books.append(new_book)
    return books


def retrieve_goodreads_shelf_data(shelf_url: str) -> BookDict:
    logging.info("Retrieving Shelf Data")
    goodreads_info = get_goodreads_user_id_and_shelf(shelf_url)
    borrowable_url = f"https://borrowable.app/api/goodreads?userId={goodreads_info['user_id']}&shelf={goodreads_info['shelf']}&refresh=1&_t={time.time_ns() // 1_000_000}"  # noqa: E501
    response = requests.get(borrowable_url, headers=BORROWABLE_GET_HEADERS, timeout=15)
    try:
        response.raise_for_status()
    except requests.exceptions.HTTPError as err:
        res = err.response
        try:
            detail = res.json()
        except ValueError:
            detail = res.text

        raise RuntimeError(f"HTTP {res.status_code}: {detail}") from err
    response_json = orjson.loads(response.text)
    book_list = convert_borrowable_response_to_book(response_json)
    return BookDict(books={f"{book.searchable_title} - {book.author}": book for book in book_list})


if __name__ == "__main__":
    shelf_url = "https://www.goodreads.com/review/list/158747789-michael-chapman?shelf=to-read"
    test = retrieve_goodreads_shelf_data(shelf_url)
    print(test)
