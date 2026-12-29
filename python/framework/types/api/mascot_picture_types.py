"""
The pictures of the Finiex mascot set this repository carries, and how the API serves them.

One model reads an entry of `docs/assets/mascot/index.json` and serves it as a row of
`GET /api/v1/pictures`: the index keeps the set's own key `id`, the served row names it
`picture_id`, the name an account's `profile_picture` and the file route take.
"""

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field

from python.framework.types.served_model import ServedModel


class MascotPicture(ServedModel):
    """
    One picture, as the mascot set's index describes it.

    Args:
        picture_id: The set's id, such as `brand.signet-round` — what an account names
        file: Its path below the mascot folder
        size: Width and height in pixels
        bytes: The file's size
        category: Where it goes in the set — `brand`, `avatar`, ...
        character: Whose figure it is (`pip`, `pipette`); None for a mark with no figure
        use: The set's own sentence on what it is for
        reads_on: The grounds it reads on — `light`, `dark`
        sha256: The file's hash, the same as in the set: it says the copy is unchanged
    """
    model_config = ConfigDict(extra='forbid', frozen=True, populate_by_name=True)

    picture_id: str = Field(validation_alias='id')
    file: str
    size: List[int]
    bytes: int
    category: str
    character: Optional[str] = None
    use: str
    reads_on: List[str]
    sha256: str


class MascotRights(BaseModel):
    """
    Who holds the pictures, as the set states it.

    Args:
        notice: The rights sentence, to show beside a picture where one is credited
        terms: The file beside the index that holds the full terms
    """
    model_config = ConfigDict(extra='forbid', frozen=True)

    notice: str
    terms: str


class TracedMark(BaseModel):
    """
    A vector copy of one mark, drawn from the set's PNG. Not served: the README shows it.

    Args:
        file: Its path below the mascot folder
        traced_from: The id of the picture it was drawn from
        bytes: The file's size
        sha256: The file's hash
    """
    model_config = ConfigDict(extra='forbid', frozen=True)

    file: str
    traced_from: str
    bytes: int
    sha256: str


class MascotPictureIndex(BaseModel):
    """
    The index of the pictures this repository carries.

    Args:
        rights: Who holds them
        pictures: One entry per picture copied from the set, in the order the index lists them
        traced: The vector copies drawn from some of them
    """
    model_config = ConfigDict(extra='forbid', frozen=True)

    rights: MascotRights
    pictures: List[MascotPicture]
    traced: List[TracedMark] = []


class PictureListResponse(ServedModel):
    """
    The pictures the server can serve: the Finiex marks, and what an account may name.

    Args:
        key: What makes one row unique
        pictures: One row per picture; its file is `GET /api/v1/pictures/file?picture_id=<id>`
        rights_notice: Who holds them — every picture is all rights reserved
    """
    key: list[str] = ['picture_id']
    pictures: List[MascotPicture]
    rights_notice: str
