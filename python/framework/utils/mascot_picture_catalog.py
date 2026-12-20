"""
The pictures of the Finiex mascot set this repository carries — read once, found by id.

The folder `docs/assets/mascot/` holds copies, unchanged, of pictures from the set the RAG engine
serves at `GET /v1/mascot`, with their entries from that set's index. The API serves them, and an
account names one as its profile picture; both ask here, so there is one answer to "which
pictures exist".
"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict, Optional

from python.framework.types.api.mascot_picture_types import MascotPicture, MascotPictureIndex

# Shipped with the code, like the served documents beside it: a new picture is a deployment.
MASCOT_ROOT = Path(__file__).resolve().parents[3] / 'docs' / 'assets' / 'mascot'
MASCOT_INDEX_FILE = 'index.json'


@lru_cache(maxsize=4)
def load_mascot_index(root: Path = MASCOT_ROOT) -> MascotPictureIndex:
    """
    Read the index of the pictures in one mascot folder.

    Read once per folder and kept: the folder ships with the code, so it changes only with a
    deployment, which restarts the process.

    Args:
        root: The mascot folder

    Returns:
        The rights and one entry per picture
    """
    raw = json.loads((root / MASCOT_INDEX_FILE).read_text(encoding='utf-8'))
    raw.pop('_comment', None)
    return MascotPictureIndex(**raw)


def find_mascot_picture(picture_id: str, root: Path = MASCOT_ROOT) -> Optional[MascotPicture]:
    """
    The picture with this id, if the folder carries it.

    Args:
        picture_id: The set's id, such as `brand.signet-round`
        root: The mascot folder

    Returns:
        Its entry, or None when the folder holds no picture by that id
    """
    return mascot_picture_ids(root).get(picture_id)


def mascot_picture_ids(root: Path = MASCOT_ROOT) -> Dict[str, MascotPicture]:
    """
    Every picture the folder carries, by id.

    Args:
        root: The mascot folder

    Returns:
        Picture id → entry, in the index's order
    """
    return {picture.picture_id: picture for picture in load_mascot_index(root).pictures}


def mascot_picture_path(picture: MascotPicture, root: Path = MASCOT_ROOT) -> Path:
    """
    Where a picture's file lies.

    Args:
        picture: Its entry
        root: The mascot folder

    Returns:
        The file's path
    """
    return root / picture.file
