"""Full-screen "story" view: one slide per highlight, tap to continue."""

from html import escape

STYLE = """
#story{position:fixed;inset:0;z-index:10;display:flex;justify-content:center;background:#000}
#story[hidden]{display:none}
.frame{position:relative;width:100%;max-width:480px;height:100%}
.slide{position:absolute;inset:0;display:none;flex-direction:column;justify-content:center;gap:14px;
  padding:64px 26px 32px;overflow-y:auto;text-align:center;overflow-wrap:anywhere;
  background:linear-gradient(160deg,#4a1d96,#9d174d 60%,#c2410c)}
.slide:nth-of-type(3n+2){background:linear-gradient(160deg,#0f766e,#1e3a8a)}
.slide:nth-of-type(3n){background:linear-gradient(160deg,#831843,#312e81)}
.slide.on{display:flex}
.slide p{margin:0;font-size:1.15rem}
.slide .big{font-size:clamp(2.2rem,12vw,3.6rem);font-weight:800;line-height:1.1}
.slide ol{text-align:left}
.slide li,.slide li small,.slide li::before{color:#fff;border-color:#ffffff33}
.slide img{max-height:75%;max-width:100%;margin:0 auto;border-radius:14px}
#story-bars{position:absolute;top:10px;left:12px;right:12px;z-index:2;display:flex;gap:4px}
#story-bars i{flex:1;height:4px;border-radius:2px;background:#ffffff4d}
#story-bars i.done{background:#fff}
#story-close{position:absolute;top:22px;right:8px;z-index:2;border:0;background:none;color:#fff;
  font-size:2rem;cursor:pointer;padding:4px 12px}
#story-start{display:block;width:100%;margin-top:14px;border:0;border-radius:99px;padding:14px;
  background:#f4f4f6;color:#0f0f12;font:700 1.05rem system-ui,sans-serif;cursor:pointer}
"""

SCRIPT = """
(() => {
  const story = document.getElementById("story"), frame = story.querySelector(".frame");
  const slides = [...story.querySelectorAll(".slide")];
  const bars = document.getElementById("story-bars");
  slides.forEach(() => bars.appendChild(document.createElement("i")));
  let index = 0;
  function show(next) {
    if (next >= slides.length) return close();
    index = Math.max(next, 0);
    slides.forEach((s, i) => s.classList.toggle("on", i === index));
    [...bars.children].forEach((b, i) => b.classList.toggle("done", i <= index));
  }
  function open() {
    const image = document.getElementById("story-card");
    image.src = document.getElementById("card").toDataURL("image/png");
    story.hidden = false;
    document.body.style.overflow = "hidden";
    show(0);
  }
  function close() {
    story.hidden = true;
    document.body.style.overflow = "";
  }
  document.getElementById("story-start").addEventListener("click", open);
  document.getElementById("story-close").addEventListener("click", close);
  // Left third goes back, the rest goes forward.
  frame.addEventListener("click", event => {
    if (event.target.closest("button, a, img")) return;
    const box = frame.getBoundingClientRect();
    show(index + (event.clientX - box.left < box.width / 3 ? -1 : 1));
  });
  document.addEventListener("keydown", event => {
    if (story.hidden) return;
    if (event.key === "Escape") close();
    if (event.key === "ArrowRight" || event.key === " ") { event.preventDefault(); show(index + 1); }
    if (event.key === "ArrowLeft") show(index - 1);
  });
})();
"""

START_BUTTON = '<button id="story-start" type="button">▶ Story starten</button>'


def text(value):
    return f"<p>{escape(value)}</p>"


def big(value):
    return f'<p class="big">{escape(value)}</p>'


def overlay(slides):
    """slides: list of HTML strings (already escaped)."""
    body = "".join(f'<div class="slide">{slide}</div>' for slide in slides)
    return (
        '<div id="story" role="dialog" aria-label="Story" hidden><div class="frame">'
        '<div id="story-bars"></div>'
        '<button id="story-close" type="button" aria-label="Schließen">×</button>'
        f"{body}</div></div>"
    )
