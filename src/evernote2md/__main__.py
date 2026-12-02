"""Main utility code."""

##############################################################################
# Allow future magic.
from __future__ import annotations

##############################################################################
# Python imports.
import re
from argparse import ArgumentParser, Namespace
from datetime import datetime
from pathlib import Path
from typing import Final, NamedTuple

##############################################################################
# Markdownift imports.
from bs4.element import Tag
from markdownify import MarkdownConverter  # type: ignore

##############################################################################
# Timezime help.
from pytz import timezone


##############################################################################
_IMAGE_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tiff", ".tif", ".heic", ".heif"}
)
_AUDIO_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".wma", ".opus", ".amr"}
)
_VIDEO_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {".mp4", ".mov", ".avi", ".mkv", ".webm", ".wmv", ".m4v"}
)


def attachment_type_label(ext: str) -> str:
    """Return a type label for an attachment based on its file extension."""
    ext = ext.lower()
    if ext in _IMAGE_EXTENSIONS:
        return "image"
    if ext in _AUDIO_EXTENSIONS:
        return "audio"
    if ext in _VIDEO_EXTENSIONS:
        return "video"
    if ext == ".pdf":
        return "pdf"
    return "attachment"


##############################################################################
def safe_filename(name: str) -> str:
    """Convert a string to a safe filename by replacing problematic characters."""
    return re.sub(r'[/\\:*?"<>|]', "-", name).strip() or "untitled"


##############################################################################
def clean_img_name(image: Path) -> Path:
    """Clean up the name of an image.

    Args:
        image: The name of the image.

    Returns:
        The cleaned name of the image.

    Notes:
        Evernote sometimes has an image with no extension, called
        `Evernote`. I suspect this came about when an image was pasted in,
        or shared into the application in some way. This code ensures there
        is an extension.

        In every instance in my files it's always been a PNG.
    """
    return image if image.suffix else image.with_suffix(".png")


##############################################################################
class EvernoteConverter(MarkdownConverter):  # type: ignore
    """Markdownify class for pulling data out of Evernote HTML files."""

    def __init__(self) -> None:
        """Initialise the object."""
        super().__init__()
        self.found_title = ""
        self.found_tags: set[str] = set()
        self.time_created = ""
        self.time_updated = ""
        self.latitide = ""
        self.longitude = ""
        self.altitude = ""
        self.photos: list[str] = []
        self.extra_metadata: dict[str, str] = {}

    # Fields handled explicitly and therefore excluded from extra_metadata.
    _KNOWN_IPROPS: Final[frozenset[str]] = frozenset(
        {"tag", "title", "created", "updated", "latitude", "longitude", "altitude"}
    )

    def convert_meta(self, el: Tag, text: str, **kwargs: object) -> str:
        """Handle meta tags."""
        del text
        if not isinstance(item_property := el.get("itemprop"), str) or not isinstance(
            content := el.get("content"), str
        ):
            return ""
        if item_property == "tag":
            self.found_tags.add(content)
        elif item_property == "title":
            self.found_title = content
        elif item_property == "created":
            self.time_created = content
        elif item_property == "updated":
            self.time_updated = content
        elif item_property == "latitude":
            self.latitide = content
        elif item_property == "longitude":
            self.longitude = content
        elif item_property == "altitude":
            self.altitude = content
        elif item_property not in self._KNOWN_IPROPS:
            self.extra_metadata[item_property] = content
        return ""

    def convert_h1(self, el: Tag, text: str, **kwargs: object) -> str:
        """Handle h1 tags."""
        del text
        return ""

    def convert_div(self, el: Tag, text: str, **kwargs: object) -> str:
        """Handle div tags."""
        try:
            if "para" in el["class"]:
                return f"{text.strip()}\n"
        except KeyError:
            pass
        return ""

    def convert_img(self, el: Tag, text: str, **kwargs: object) -> str:
        """Handle img tags."""
        try:
            if isinstance(photo := el["src"], str):
                if photo.startswith("data:"):
                    return ""  # Skip embedded data URIs (e.g. web clipper logos)
                self.photos += [photo]
                # Use a placeholder — the final reference is rewritten in EvernoteEntry.markdown
                return f"![[{clean_img_name(Path(photo)).name}]]"
        except KeyError:
            pass
        return str(super().convert_img(el, text, **kwargs))


##############################################################################
TIMEZONE: Final[str] = "Europe/London"
"""The timezone to use when presenting times."""


##############################################################################
class EvernoteEntry(NamedTuple):
    """Holds all the details of a journal entry in Evernote."""

    title: str
    """The title for the journal entry."""
    text: str
    """The text of the journal entry."""
    tags: set[str]
    """The tags for the journal entry."""
    time_created: datetime
    """The time the journal entry was created."""
    time_updated: datetime
    """The time the journal entry was last updated."""
    latitude: float | None
    """The latitude of the journal entry."""
    longitude: float | None
    """The longitude of the journal entry."""
    altitude: float | None
    """The altitude of the journal entry."""
    photos: list[str]
    """The list of photos associated with the journal entry."""
    extra_metadata: dict[str, str]
    """Any additional Evernote metadata not covered by the standard fields (e.g. source-url)."""

    @classmethod
    def from_html(cls, html: str) -> EvernoteEntry:
        """Create the Evernote entry from some HTML.

        Args:
            html: The HTML that contains the Evernote journal entry.

        Returns:
            A populated `EvernoteEntry` instance.
        """
        data_parser = EvernoteConverter()
        markdown = data_parser.convert(html).strip()
        return cls(
            data_parser.found_title,
            markdown,
            data_parser.found_tags,
            datetime.strptime(data_parser.time_created, "%Y%m%dT%H%M%S%z").astimezone(
                timezone(TIMEZONE)
            ),
            datetime.strptime(data_parser.time_updated, "%Y%m%dT%H%M%S%z").astimezone(
                timezone(TIMEZONE)
            ),
            float(data_parser.latitide) if data_parser.latitide else None,
            float(data_parser.longitude) if data_parser.longitude else None,
            float(data_parser.altitude) if data_parser.altitude else None,
            data_parser.photos,
            data_parser.extra_metadata,
        )

    @property
    def markdown_directory(self) -> Path:
        """The directory that this entry should be created in."""
        return Path(".")

    @property
    def markdown_attachment_directory(self) -> Path:
        """The location of the attachment directory associated with this journal entry."""
        return Path("attachments")

    @property
    def markdown_file(self) -> Path:
        """The path to the Markdown file that should be made for this journal."""
        date_str = self.time_created.strftime("%Y-%m-%d")
        safe_title = safe_filename(self.title) if self.title else "untitled"
        return Path(f"{date_str} - {safe_title}.md")

    def attachment_name(self, photo: str, index: int) -> str:
        """Return the renamed attachment filename for a given photo."""
        stem = self.markdown_file.stem
        ext = clean_img_name(Path(photo)).suffix
        label = attachment_type_label(ext)
        # Collect all indices for attachments sharing the same type label.
        same_type = [
            i for i, p in enumerate(self.photos)
            if attachment_type_label(clean_img_name(Path(p)).suffix) == label
        ]
        if len(same_type) == 1:
            return f"{stem}_{label}{ext}"
        return f"{stem}_{label}-{same_type.index(index) + 1}{ext}"

    @property
    def markdown(self) -> str:
        """The Evernote journal entry as a markdown document."""

        def clean_tag(tag: str) -> str:
            # TODO: Make the tag conversion configurable.
            return {"sl": "secondlife"}.get(tag, tag).replace(" ", "-").replace("&", "")

        title = self.title or "Untitled"
        parts = [
            f"title: {title}",
            "source: evernote",
            f"created: {self.time_created.strftime('%Y-%m-%d')}",
            f"modified: {self.time_updated.strftime('%Y-%m-%d')}",
        ]
        if self.tags:
            tag_lines = "\n  - ".join(clean_tag(t) for t in self.tags)
            parts.append(f"tags:\n  - {tag_lines}")
        parts.append("related:")

        # Append any extra Evernote metadata (e.g. source-url from web clipper).
        # Keys that would collide with standard frontmatter fields are prefixed with "evernote-".
        _standard_keys = {"title", "source", "created", "modified", "tags", "related"}
        for key, value in self.extra_metadata.items():
            safe_key = f"evernote-{key}" if key in _standard_keys else key
            parts.append(f"{safe_key}: {value}")

        front_matter = "\n".join(parts)

        # Replace Obsidian-style placeholders with standard markdown attachment refs.
        text = self.text
        for i, photo in enumerate(self.photos):
            orig_name = clean_img_name(Path(photo)).name
            new_name = self.attachment_name(photo, i)
            text = text.replace(f"![[{orig_name}]]", f"![](./attachments/{new_name})")

        return f"---\n{front_matter}\n---\n\n# {title}\n\n{text}"


##############################################################################
def get_args() -> Namespace:
    """Get the command line arguments.

    Returns:
        The command line arguments.
    """
    parser = ArgumentParser(
        prog="evernote2md",
        description="A tool for converting an Evernote export file into a daily-note Markdown collection",
    )

    parser.add_argument(
        "evernote_files",
        help="The directory that contains the unzipped Evernote export",
    )
    parser.add_argument(
        "target_directory",
        help="The directory where the Markdown files will be created",
    )

    return parser.parse_args()


##############################################################################
def _clean_notebook_path(notebook: Path) -> Path:
    """Strip trailing periods and spaces from each component of a notebook path.

    Evernote's HTML export appends a trailing period to folder names (e.g. "01. INBOX.").
    """
    if not notebook.parts:
        return notebook
    return Path(*[part.rstrip(". ") or part for part in notebook.parts])


##############################################################################
def _orphan_attachments(source: Path, entry: "EvernoteEntry") -> list[tuple[Path, str]]:
    """Return (source_path, new_filename) pairs for files in the *files/ directory
    that are not already referenced via <img> tags in the HTML.

    Evernote stores attached PDFs and other files in a sibling directory named
    "{note-stem} files/" without any <img> reference in the HTML body, so they
    are invisible to the HTML parser. This function discovers them.
    """
    files_dir = source.parent / (source.stem + " files")
    if not files_dir.is_dir():
        return []

    handled_names = {Path(p).name for p in entry.photos}
    orphans = sorted(
        f for f in files_dir.iterdir()
        if f.is_file() and f.name not in handled_names
    )
    if not orphans:
        return []

    stem = entry.markdown_file.stem
    type_counts: dict[str, int] = {}
    for f in orphans:
        label = attachment_type_label(f.suffix.lower())
        type_counts[label] = type_counts.get(label, 0) + 1

    type_seen: dict[str, int] = {}
    result = []
    for f in orphans:
        label = attachment_type_label(f.suffix.lower())
        type_seen[label] = type_seen.get(label, 0) + 1
        if type_counts[label] == 1:
            new_name = f"{stem}_{label}{f.suffix}"
        else:
            new_name = f"{stem}_{label}-{type_seen[label]}{f.suffix}"
        result.append((f, new_name))
    return result


##############################################################################
def export(evernote: Path, daily: Path) -> None:
    """Export the Evernote files to Markdown-based daily notes.

    Args:
        evernote: The source Evernote location.
        daily: The target daily location.
    """
    for source in evernote.rglob("*.html"):
        if source.name != "Evernote_index.html":
            # Get the entry from the Evernote export.
            entry = EvernoteEntry.from_html(source.read_text())
            # Preserve the notebook folder structure, stripping trailing periods
            # that Evernote appends to exported folder names.
            notebook = _clean_notebook_path(source.parent.relative_to(evernote))
            # Find files in the *files/ directory not referenced in the HTML.
            orphans = _orphan_attachments(source, entry)
            # Build the note content, appending links to any orphan attachments.
            content = entry.markdown
            if orphans:
                links = []
                for _, new_name in orphans:
                    label = attachment_type_label(Path(new_name).suffix.lower())
                    if label == "image":
                        links.append(f"![](./attachments/{new_name})")
                    else:
                        links.append(f"[{new_name}](./attachments/{new_name})")
                content = content + "\n\n" + "\n\n".join(links)
            # Figure out the path to the output file and write it.
            markdown = daily / notebook / entry.markdown_file
            markdown.parent.mkdir(parents=True, exist_ok=True)
            markdown.write_text(content)
            print(f"Exported {markdown.relative_to(daily)}")
            if entry.photos or orphans:
                (attachments := (daily / notebook / entry.markdown_attachment_directory)).mkdir(
                    parents=True, exist_ok=True
                )
                for i, photo in enumerate(entry.photos):
                    new_name = entry.attachment_name(photo, i)
                    print(f"\tAttaching {new_name}")
                    # Photos are referenced relative to the source HTML file's directory.
                    (attachments / new_name).write_bytes(
                        (source.parent / photo).read_bytes()
                    )
                for orphan_path, new_name in orphans:
                    print(f"\tAttaching {new_name}")
                    (attachments / new_name).write_bytes(orphan_path.read_bytes())


##############################################################################
def main() -> None:
    """Main entry point for the utility."""
    arguments = get_args()
    if not (evernote := Path(arguments.evernote_files)).is_dir():
        print("Evernote source needs to be a directory")
        exit(1)
    if not (daily := Path(arguments.target_directory)).is_dir():
        print("The target needs to be an existing directory")
        exit(1)
    export(evernote, daily)


##############################################################################
if __name__ == "__main__":
    main()

### __main__.py ends here
