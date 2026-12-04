"""Where a video goes decides its shape. The agent asks the person, and `place` brings the answer here:

    reels, story, tiktok, shorts    9:16, 1080×1920     the phone's whole screen, under the app's own buttons
    post                            4:5, 1080×1350      an Instagram post in the feed
    youtube                         16:9, 1920×1080     the words beside the speaker, as on a wide screen

A Frame is everything the picture, the words and the cards need to fit one shape: what the app's buttons leave free and how big things are.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Optional, Tuple


@dataclass(frozen=True)
class Frame:
    name: str
    w: int
    h: int
    shape: str                          # what a person calls it
    model_ratio: str                    # the nearest a video model makes; 4:5 is cropped from it afterwards
    margin: int                         # the left edge everything hangs from
    top: int                            # where a headline may start and text must end: above and below them the app's own bars sit
    bottom: int
    text_left: int
    text_top: int                       # the words' block hangs from here
    text_bottom: int
    text_right: int
    wrap: int                           # small text is kept in short lines: the eye takes them in at once
    small_em: int
    bold_em: int
    serif_em: int
    big_em: int
    tag_x: int                          # a tag and the brand's chip, above the words
    tag_y: int
    recap_y: int
    mark_y: int                         # the account's name
    strip_y: int                        # where the whole wide shot's middle sits, when it does not fill the frame
    caption_y: int                      # a talking video's subtitles
    close_zoom: float
    medium_zoom: float
    face_at: float                      # where across the frame the speaker's face is held
    headline_em: int                    # a title card's headline at most
    two_lines_em: int
    tiles: Tuple[Tuple[int, int], Tuple[int, int], Tuple[int, int]]     # width and height of one, two and three tiles
    list_em: int
    row_w: int
    row_h: int
    row_pitch: int
    stat_em: int
    stat_top: int
    end_em: int
    end_mark: int                       # the logo's size on the last card
    most: Optional[int] = None          # the platform's longest video, in seconds

    @property
    def landscape(self) -> bool:
        return self.w > self.h

    @property
    def words_on_left(self) -> bool:
        return self.text_left < self.w * 0.4

    def mirrored(self) -> "Frame":
        """The words on the other side, for a speaker sitting on the left of a wide picture."""
        return replace(self, text_left=self.w - self.text_right, text_right=self.w - self.text_left, tag_x=self.w - self.text_right, face_at=1 - self.face_at)


VERTICAL = Frame("vertical", 1080, 1920, "9:16", "9:16", margin=56, top=214, bottom=1570, text_left=72, text_top=1090, text_bottom=1570, text_right=950, wrap=780,
                 small_em=50, bold_em=58, serif_em=74, big_em=300, tag_x=56, tag_y=1000, recap_y=350, mark_y=212, strip_y=660, caption_y=1344,
                 close_zoom=1.6, medium_zoom=1.0, face_at=0.5, headline_em=560, two_lines_em=340, tiles=((620, 820), (470, 680), (306, 500)),
                 list_em=340, row_w=840, row_h=150, row_pitch=180, stat_em=900, stat_top=330, end_em=340, end_mark=230)
PORTRAIT = Frame("portrait", 1080, 1350, "4:5", "3:4", margin=56, top=64, bottom=1290, text_left=72, text_top=830, text_bottom=1270, text_right=1010, wrap=820,
                 small_em=48, bold_em=56, serif_em=70, big_em=240, tag_x=56, tag_y=745, recap_y=165, mark_y=48, strip_y=370, caption_y=1010,
                 close_zoom=1.4, medium_zoom=1.0, face_at=0.5, headline_em=420, two_lines_em=250, tiles=((520, 640), (470, 620), (306, 470)),
                 list_em=260, row_w=840, row_h=120, row_pitch=144, stat_em=640, stat_top=120, end_em=220, end_mark=170)
WIDE = Frame("wide", 1920, 1080, "16:9", "16:9", margin=110, top=70, bottom=1010, text_left=110, text_top=330, text_bottom=930, text_right=1000, wrap=780,
             small_em=50, bold_em=58, serif_em=74, big_em=300, tag_x=110, tag_y=240, recap_y=140, mark_y=48, strip_y=540, caption_y=930,
             close_zoom=1.7, medium_zoom=1.25, face_at=0.68, headline_em=380, two_lines_em=240, tiles=((440, 600), (420, 600), (420, 600)),
             list_em=300, row_w=760, row_h=130, row_pitch=158, stat_em=620, stat_top=110, end_em=240, end_mark=170)
SHORTS = replace(VERTICAL, most=180)    # longer than 3 minutes, YouTube makes it an ordinary video


@dataclass(frozen=True)
class Place:
    frame: Frame
    label: str                          # the same in every language: names of the platforms
    what: str                           # how the editing model is told


PLACES: Dict[str, Place] = {
    "reels": Place(VERTICAL, "Instagram Reels", "one Instagram Reel"),
    "story": Place(VERTICAL, "Instagram Story", "one Instagram Story"),
    "post": Place(PORTRAIT, "Instagram post", "one video for an Instagram post in the feed"),
    "tiktok": Place(VERTICAL, "TikTok", "one TikTok video"),
    "shorts": Place(SHORTS, "YouTube Shorts", "one YouTube Short"),
    "youtube": Place(WIDE, "YouTube", "one YouTube video"),
}


def place_of(place: Optional[str]) -> Optional[Place]:
    return PLACES.get(str(place or "").strip().lower())


def describe(place: str) -> str:
    """What a person reads about the format."""
    known = PLACES[place]
    return f"{known.label} · {known.frame.shape} · {known.frame.w}×{known.frame.h}"
