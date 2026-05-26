from dataclasses import dataclass
from pathlib import Path

from httpx import Response
from textual.message import Message


@dataclass
class HttpResponseReceived(Message):
    response: Response


@dataclass
class CollectionReorganized(Message):
    collection_path: Path
    moved_count: int
