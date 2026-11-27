"""Render the README images from mockups.html and logo.svg.

    pip install playwright pillow
    python assets/src/render.py            # uses installed Chrome; or: playwright install chromium

Writes assets/*.png and the desktop-shortcut icons in skills/phone-connector/assets/.
"""
import pathlib

from PIL import Image
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
ASSETS = HERE.parent
SKILL_ASSETS = ASSETS.parent / "skills" / "phone-connector" / "assets"
SCENES = {"banner": "banner.png", "setup": "screen-setup.png", "desktop": "screen-desktop.png",
          "inbox": "screen-inbox.png", "social": "screen-social.png", "realphone": "screen-realphone.png",
          "how": "how-it-works.png"}


def launch(pw):
    for channel in (None, "chrome", "msedge"):
        try:
            return pw.chromium.launch(channel=channel) if channel else pw.chromium.launch()
        except Exception:
            continue
    raise SystemExit("No Chromium found. Run: playwright install chromium")


def main():
    with sync_playwright() as pw:
        browser = launch(pw)
        page = browser.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
        page.goto((HERE / "mockups.html").as_uri())
        page.wait_for_timeout(800)
        for scene, name in SCENES.items():
            page.locator(f"#{scene}").screenshot(path=str(ASSETS / name), omit_background=True)
            print("wrote", name)
        apps = ASSETS / "apps"
        apps.mkdir(exist_ok=True)
        for tile in ("email", "linkedin", "instagram", "facebook", "x", "youtube", "android"):
            page.locator(f"#t-{tile}").screenshot(path=str(apps / f"{tile}.png"), omit_background=True)
        print("wrote apps/*.png")
        logo = browser.new_page(viewport={"width": 512, "height": 512}, device_scale_factor=1)
        logo.goto((ASSETS / "logo.svg").as_uri())
        logo.wait_for_timeout(300)
        logo.screenshot(path=str(ASSETS / "logo.png"), omit_background=True)
        browser.close()

    img = Image.open(ASSETS / "logo.png").convert("RGBA")
    SKILL_ASSETS.mkdir(parents=True, exist_ok=True)
    img.resize((256, 256), Image.LANCZOS).save(SKILL_ASSETS / "phone.png")
    img.save(SKILL_ASSETS / "phone.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("wrote logo.png, phone.png, phone.ico")


if __name__ == "__main__":
    main()
