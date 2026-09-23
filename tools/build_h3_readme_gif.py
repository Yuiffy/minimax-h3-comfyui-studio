from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


DEMO = Path(__file__).resolve().parents[1] / "docs" / "demo"
STEPS = (
    ("studio.png", "1  Open the studio"),
    ("compose.png", "2  Add a reference and describe your idea"),
    ("queue.png", "3  Follow the queue and ETA"),
)


def main() -> None:
    title_font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 30)
    label_font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 18)
    frames = []
    for filename, title in STEPS:
        screenshot = Image.open(DEMO / filename).convert("RGB")
        screenshot.thumbnail((960, 600))
        frame = Image.new("RGB", (960, 662), (12, 14, 22))
        frame.paste(screenshot, (0, 62))
        draw = ImageDraw.Draw(frame)
        draw.rounded_rectangle((12, 10, 948, 55), radius=14, fill=(32, 34, 53))
        draw.text((28, 15), title, font=title_font, fill=(242, 242, 252))
        draw.text((725, 25), "SYNTHETIC DEMO", font=label_font, fill=(168, 163, 222))
        frames.append(frame)
    frames[0].save(
        DEMO / "walkthrough.gif",
        save_all=True,
        append_images=[frames[1], frames[2], frames[1]],
        duration=[1300, 1850, 2100, 1250],
        loop=0,
        optimize=True,
    )


if __name__ == "__main__":
    main()
