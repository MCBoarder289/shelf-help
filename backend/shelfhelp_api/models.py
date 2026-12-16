from pydantic import BaseModel, ConfigDict

from shelfhelp_api.libraryEnum import LibraryEnum

MAX_PAGES = 10  # If List of Pages is so big, then randomly reduce it down to this number

HEADERS = {
    "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36}"  # noqa: E501
}

BORROWABLE_GET_HEADERS = {
    "user-agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",  # noqa: E501
    "Referer": "https://borrowable.app/",
}

USER_AGENTS = [
    # Chrome 150 - Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
    # Chrome 150 - macOS
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",  # noqa: E501
    # Chrome 150 - Linux
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36",
    # Edge 150 (Chromium-based) - Windows
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36 Edg/150.0.0.0",  # noqa: E501
    # Safari 19 - macOS 14 Sonoma
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Safari/605.1.15",  # noqa: E501
    # Safari 19 - macOS 15 Sequoia
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 15_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.0 Safari/605.1.15",  # noqa: E501
]


class Book(BaseModel):
    """DataClass for holding book information"""

    title: str
    author: str
    isbn: str | None
    avg_rating: float | None
    date_added: str | None
    link: str
    searchable_title: str
    image_link: str
    goodreads_id: str


class BookList(BaseModel):
    books: list[Book]
    book_keys: list[str]


class BookDict(BaseModel):
    books: dict[str, Book]


class GetBooksRequest(BaseModel):
    num_books: int
    gr_url: str
    book_keys: list[str] | None = None

    model_config = ConfigDict(extra="forbid")


class LibraryStatusRequest(BaseModel):
    is_libby: bool
    library: LibraryEnum
    book: Book

    model_config = ConfigDict(extra="forbid")


class LibraryStatusResponse(BaseModel):
    is_available: bool
    msg: str
    link: str
