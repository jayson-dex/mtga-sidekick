"""Draws a line with a card: color strip, name, note, mana cost and, in a draft, its win rate."""

from PIL import Image, ImageDraw, ImageTk

from sidekick.render import Rating

PANEL, TEXT, DIM, GOLD = "#1C2331", "#EDE6D6", "#8C93A3", "#D9B45B"
INK = "#1C2330"  # letters on mana symbols; not PANEL, which Windows doesn't draw
MANA = {"W": "#F3E9C6", "U": "#6FA8DC", "B": "#A99BB0", "R": "#E07A5F", "G": "#6DB07A", "*": GOLD}
COLORLESS = "#B9BEC9"
FULL_BAR = 8  # percentage points from the average that fill half of the bar column


def pip(symbol, size, cache):
    """Image of a mana symbol's circle; hybrid ones are split in two."""
    if (symbol, size) not in cache:
        colors = [MANA.get(s, COLORLESS) for s in symbol.strip("()").split("/") if s != "P"]
        big = 4 * size  # drawn large and scaled down: tkinter's own circles have jagged edges
        image = Image.new("RGB", (big, big), PANEL)
        draw = ImageDraw.Draw(image)
        draw.ellipse((0, 0, big - 1, big - 1), fill=colors[0])
        if len(colors) > 1:
            draw.pieslice((0, 0, big - 1, big - 1), -45, 135, fill=colors[1])
        cache[symbol, size] = ImageTk.PhotoImage(image.resize((size, size), Image.LANCZOS))
    return cache[symbol, size]


def fit(text, font, width):
    """The text, cut off with ... if it is wider than width."""
    if font.measure(text) <= width:
        return text
    while text and font.measure(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def draw_rating(canvas, rating, right, height, font, color):
    """Win rate and its bar from the set's average. -> where the space left of them ends"""
    line = font.metrics("linespace")
    middle, gap = height // 2, line // 2
    if right > 18 * line:  # otherwise the name needs the room
        half = 2 * line
        center = right - half
        if rating.gain is not None:
            end = center + round(half * max(-1, min(rating.gain / FULL_BAR, 1)))
            thick = max(2, line // 6)
            canvas.create_rectangle(
                min(center, end), middle - thick, max(center, end), middle + thick, fill=color, width=0
            )
        canvas.create_line(center, 3, center, height - 3, fill=DIM)
        right = center - half - gap
    canvas.create_text(
        right, middle, anchor="e", font=font, fill=color, text=f"{rating.rate:.1f}" if rating.rate else "–"
    )
    return right - font.measure("00.0") - gap


def draw_row(canvas, row, card, font, small, cache):
    """row: Rating or Row. font and small: for the text and for the letters in mana symbols.
    cache: dict that keeps the symbols."""
    line = font.metrics("linespace")
    height, left, right = round(line * 1.4), 0, canvas.winfo_width()
    middle, gap, size = height // 2, line // 2, round(line * 0.95)
    canvas.delete("all")
    if isinstance(row, Rating):
        name, note, symbols = card.name, "", card.symbols
        color = GOLD if row.best else DIM if row.gain is not None and row.gain < 0 else TEXT
        right = draw_rating(canvas, row, right, height, font, color)
    else:
        name, note, symbols, color = row.name, row.note, row.symbols, TEXT
        if card:
            left = font.measure("00")
            canvas.create_text(left, middle, anchor="e", font=font, fill=DIM, text=row.lead)
            left += gap
        elif font.measure(name) + gap + len(symbols) * (size + 2) > right:
            symbols = ()  # the opponent's mana: the text already says how much

    if card:
        strip = max(3, line // 4)
        fill = GOLD if len(card.colors) > 1 else MANA.get("".join(card.colors), COLORLESS)
        canvas.create_rectangle(left, 2, left + strip, height - 2, fill=fill, width=0, tags="strip")
        strip_left, left = left, left + strip + gap

    for symbol in reversed(symbols):
        canvas.create_image(right, middle, anchor="e", image=pip(symbol, size, cache))
        if "/" not in symbol:  # two letters don't fit; the two colors say it
            canvas.create_text(right - size / 2, middle, font=small, fill=INK, text=symbol)
        right -= size + 2
    right -= gap * bool(symbols)

    name = fit(name, font, right - left)
    canvas.create_text(left, middle, anchor="w", font=font, fill=color, text=name)
    if note:
        after = left + font.measure(name) + gap
        if after + font.measure(note) <= right:
            canvas.create_text(after, middle, anchor="w", font=font, fill=DIM, text=note)
        else:
            below = canvas.create_text(
                left,
                middle + line // 2,
                anchor="nw",
                font=font,
                fill=DIM,
                text=note,
                width=max(1, canvas.winfo_width() - left),
            )
            height = canvas.bbox(below)[3] + line // 5
            canvas.coords("strip", strip_left, 2, strip_left + strip, height - 2)
    canvas.configure(height=height)
